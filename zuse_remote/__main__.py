"""Startpunkt: python -m zuse_remote

Kuemmert sich um Protokollierung, Konfiguration, den Startbildschirm in der
Konsole und das saubere Beenden.
"""

from __future__ import annotations

import argparse
import logging
import signal
import socket
import sys
from pathlib import Path

from . import __version__
from .config import Config, app_dir, generate_pin

log = logging.getLogger("zuse_remote")


def local_addresses(port: int) -> list[str]:
    """Adressen ermitteln, unter denen der Dienst im Netz erreichbar ist."""
    addresses: list[str] = []

    # Der zuverlaessigste Weg, die im LAN benutzte Adresse zu finden: einen
    # UDP-Socket "verbinden" (es fliessen dabei keine Daten) und nachsehen,
    # welche Quelladresse das Betriebssystem dafuer waehlt.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        addresses.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = info[4][0]
            if address not in addresses and not address.startswith("127."):
                addresses.append(address)
    except socket.gaierror:
        pass

    return [f"http://{a}:{port}" for a in addresses] or [f"http://localhost:{port}"]


def print_banner(config: Config, urls: list[str], show_qr: bool) -> None:
    """Startbildschirm mit Adresse, PIN und QR-Code."""
    line = "=" * 62
    print(f"\n{line}")
    print(f"  ZuseRemote {__version__}")
    print(line)
    print("\n  Adresse im Handy-Browser:")
    for url in urls:
        print(f"      {url}")
    print(f"\n  PIN:  {config.security.pin}")
    print(f"\n  TV-Portal auf diesem PC:  {urls[0]}/tv")
    print(f"  Einstellungen:            {app_dir() / 'config.json'}")

    if show_qr:
        try:
            import qrcode

            qr = qrcode.QRCode(border=1)
            qr.add_data(urls[0])
            qr.make(fit=True)
            print()
            qr.print_ascii(invert=True)
        except ImportError:
            pass
        except Exception as exc:  # pragma: no cover
            log.debug("QR-Code nicht darstellbar: %s", exc)

    print(f"\n  Beenden mit Strg+C")
    print(f"{line}\n")


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]

    # Zusaetzlich in eine Datei neben dem Programm - beim Betrieb als .exe
    # gibt es sonst keinerlei Spur, wenn etwas schiefgeht.
    try:
        handlers.append(logging.FileHandler(app_dir() / "zuse_remote.log",
                                            encoding="utf-8"))
    except OSError:
        pass

    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)-22s %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
    )
    # Werkzeug meldet jede einzelne Anfrage - bei einem Bildstrom unbrauchbar.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="zuse_remote",
        description="Fernsteuerung fuer Windows, macOS und Linux ueber den Handy-Browser.",
    )
    parser.add_argument("--port", type=int, help="Port (Standard 5000)")
    parser.add_argument("--host", help="Adresse, an der gelauscht wird (Standard 0.0.0.0)")
    parser.add_argument("--pin", help="PIN fuer diesen Start festlegen")
    parser.add_argument("--new-pin", action="store_true",
                        help="Neue zufaellige PIN erzeugen und dauerhaft speichern")
    parser.add_argument("--backend", choices=["auto", "dxgi", "mss"],
                        help="Aufnahmeverfahren erzwingen")
    parser.add_argument("--no-qr", action="store_true", help="Keinen QR-Code anzeigen")
    parser.add_argument("--verbose", "-v", action="store_true", help="Ausfuehrliche Meldungen")
    parser.add_argument("--config", type=Path, help="Andere Konfigurationsdatei")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    setup_logging(args.verbose)

    config = Config.load(args.config)

    if args.new_pin:
        config.security.pin = generate_pin()
        config.save(args.config)
        log.info("Neue PIN erzeugt und gespeichert")
    if args.pin:
        config.security.pin = args.pin
    if args.port:
        config.server.port = args.port
    if args.host:
        config.server.host = args.host
    if args.backend:
        config.capture.backend = args.backend
    config.validate()

    # Erst jetzt importieren: der Import zieht Flask und die Aufnahme nach,
    # und bei einem Fehler soll die Protokollierung schon stehen.
    from .server import create_app

    app, capture, tv = create_app(config)
    capture.start()

    urls = local_addresses(config.server.port)
    print_banner(config, urls, show_qr=not args.no_qr)

    def shutdown(signum, frame):
        log.info("Beende…")
        capture.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    try:
        signal.signal(signal.SIGTERM, shutdown)
    except (AttributeError, ValueError):
        pass  # unter Windows nicht in jedem Kontext verfuegbar

    try:
        # threaded=True ist Pflicht: flask-sock braucht pro WebSocket einen
        # eigenen Thread, und der Bildstrom darf die Bedienung nicht blockieren.
        app.run(host=config.server.host, port=config.server.port,
                threaded=True, debug=False, use_reloader=False)
    except OSError as exc:
        log.error("Server konnte nicht starten: %s", exc)
        if getattr(exc, "errno", None) in (48, 98, 10048):
            log.error("Port %d ist belegt. Mit --port einen anderen waehlen.",
                      config.server.port)
        return 1
    finally:
        capture.stop()

    return 0


if __name__ == "__main__":
    sys.exit(main())
