"""Startpunkt: python -m pluggytv

Kuemmert sich um Protokollierung, Konfiguration, den Startbildschirm in der
Konsole, den schwebenden Umschaltknopf und das saubere Beenden.

Zur Reihenfolge: der Webserver laeuft in einem Nebenthread, die Fensterschleife
des Knopfes auf dem Hauptthread. Andersherum ginge es nicht - tkinter besteht
unter macOS auf dem Hauptthread, und auch unter Windows ist das der saubere
Weg. Ohne Knopf blockiert einfach der Webserver.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import signal
import socket
import sys
import threading
import time
from pathlib import Path

from . import __version__, autostart
from .config import Config, app_dir, generate_pin

#: Wie lange Protokolle aufgehoben werden, in Wochen.
#:
#: Vom Anwender am 22.12.2026 festgelegt: "alle Protokolle und logs
#: sollen maximal 8 wochen aufgehoben und dann durch den jeweils
#: neusten eintrag ueberschrieben werden". Dieselbe Zahl steht in
#: box/logrotate-pluggytv - wer sie hier aendert, aendert sie dort mit.
WOCHEN_AUFHEBEN = 8

log = logging.getLogger("pluggytv")


def local_addresses(port: int) -> list[str]:
    """Adressen, unter denen der Dienst im Netz erreichbar ist.

    Liegt in pairing.py, weil die Portalseite dieselbe Auskunft braucht - der
    QR-Code auf dem Fernseher zeigt genau diese Adresse.
    """
    from .pairing import adressen

    return adressen(port)


def enable_utf8_console() -> None:
    """Der Konsole Unicode beibringen.

    Eine deutsche Windows-Konsole laeuft standardmaessig auf Codepage 1252.
    Der QR-Code besteht aus Blockzeichen (U+2588 und Verwandte), die es dort
    nicht gibt - das Anzeigen scheitert dann mit einem Kodierungsfehler, und
    im Startbildschirm klafft einfach eine Luecke. Genau das ist passiert.

    Zwei Handgriffe sind noetig: die Ausgabecodepage des Konsolenfensters auf
    UTF-8 stellen und Pythons Ausgabestrom ebenfalls darauf umschalten.
    """
    if sys.platform != "win32" or sys.stdout is None:
        return
    try:
        import ctypes

        ctypes.WinDLL("kernel32").SetConsoleOutputCP(65001)
    except (OSError, AttributeError):
        pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass


def port_is_free(host: str, port: int) -> tuple[bool, str]:
    """Vor dem Start nachsehen, ob der Port ueberhaupt zu haben ist.

    Bisher wurde der Server gestartet und 0,8 Sekunden spaeter nachgesehen, ob
    er noch lebt. Das ist ein Wettlauf, den man verliert: kommt die Meldung
    spaeter, laeuft der Prozess weiter, zeigt womoeglich noch den Umschaltknopf
    - und eine andere, aeltere Instanz beantwortet in Wahrheit alle Anfragen.
    Genau so standen mehrfach zwei Fassungen gleichzeitig im Betrieb, und die
    Aenderungen der einen waren nicht zu sehen.

    Hier wird schlicht vorher versucht, den Port zu belegen - und zwar
    GENAU SO, wie der Server es gleich tun wird.

    MIT SO_REUSEADDR, und das ist der ganze Punkt. Hier stand bis zum
    09.12.2026 das Gegenteil, mit der Begruendung "es soll genau dann
    klappen, wenn wirklich frei ist". Das klingt strenger, beantwortet
    aber die falsche Frage. Gefragt ist nicht "liegt hier noch
    irgendetwas herum", sondern "kann der Server gleich binden" - und
    der bindet ueber Werkzeug mit SO_REUSEADDR.

    Was der Unterschied kostet, wurde an der Box gemessen. Ein
    beendeter Server hinterlaesst die Verbindungen, die Portalseite und
    Fernbedienung offen hatten; die gehen in den Zustand TIME-WAIT und
    bleiben dort 60 Sekunden. Im Protokoll gezaehlt:

        442 von 538 Serverstarts scheiterten an "Port 5000 ist belegt"
        das sind 82 Prozent

    Je Neustart waren es sieben vergebliche Anlaeufe im Abstand von acht
    Sekunden, bis der achte durchkam - rund 65 Sekunden schwarzer
    Bildschirm, bei jedem Neustart und bei jedem Kaltstart der Box.

    Die Falle beim Suchen: TIME-WAIT-Sockets stehen NICHT in "ss -lnt",
    denn das zeigt nur Lauscher. Der Port sah die ganze Zeit frei aus.
    Nachgestellt auf einem leeren Port, mit genau einem TIME-WAIT-Rest
    und ohne jeden Lauscher:

        ohne SO_REUSEADDR  ->  [Errno 98] Address already in use
        mit  SO_REUSEADDR  ->  frei

    Der Schutz, um den es urspruenglich ging, bleibt dabei erhalten: ein
    echter Lauscher laesst unter Linux auch mit SO_REUSEADDR kein
    zweites Binden zu. Abgewiesen wird jetzt die laufende zweite
    Instanz - und nicht mehr der Nachhall der eigenen ersten.

    NUR UNTER UNIX. Windows legt dieselbe Option voellig anders aus:
    dort erlaubt SO_REUSEADDR das Binden auch ueber einen AKTIVEN
    Lauscher hinweg, und genau damit waere der Schutz weg, um den es
    hier geht. Beim Bauen am 09.12.2026 ist die Pruefung sofort
    darueber gestolpert - sie meldete "frei", waehrend auf demselben
    Port gelauscht wurde. Windows braucht die Option auch gar nicht:
    die Box, auf der die 60 Sekunden anfielen, laeuft unter Linux.
    """
    pruefer = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform != "win32":
            pruefer.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        pruefer.bind(("" if host == "0.0.0.0" else host, port))
        return True, ""
    except OSError as exc:
        return False, str(exc)
    finally:
        pruefer.close()


def has_console() -> bool:
    """Gibt es ueberhaupt eine Konsole zum Hineinschreiben?

    Beim Start ueber die Aufgabenplanung laeuft das Programm unter
    pythonw.exe - dann ist sys.stdout unter Windows schlicht None, und jedes
    print() wuerde mit einem AttributeError abbrechen. Der Autostart waere
    damit sofort tot, ohne jede Spur ausser einem stillen Verschwinden.
    """
    return sys.stdout is not None and getattr(sys.stdout, "write", None) is not None


def print_banner(config: Config, urls: list[str], show_qr: bool,
                 name: str = "") -> None:
    """Startbildschirm mit Adresse, PIN und QR-Code."""
    if not has_console():
        # Ohne Konsole steht alles Wichtige im Protokoll und in config.json.
        log.info("Erreichbar unter: %s", ", ".join(urls))
        return

    line = "=" * 62
    print(f"\n{line}")
    print(f"  PluggyTV {__version__}")
    print(line)
    print("\n  Adresse im Handy-Browser:")
    if name:
        # Zuerst der feste Name: der bleibt gleich, egal in welchem Netz.
        print(f"      http://{name}:{config.server.port}   (fester Name)")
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
            print("\n  (Ohne das Paket qrcode gibt es hier keinen QR-Code.)")
        except Exception as exc:
            # Nicht verschlucken: fehlt der QR-Code kommentarlos, sucht man
            # den Fehler an der falschen Stelle. Genau so blieb der Code auf
            # einer Konsole mit Codepage 1252 monatelang unsichtbar.
            print(f"\n  (QR-Code nicht darstellbar: {exc})")
            print(f"  Adresse von Hand eingeben: {urls[0]}")
            log.debug("QR-Code nicht darstellbar", exc_info=True)

    print("\n  Beenden mit Strg+C")
    print(f"{line}\n")


def setup_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO

    # Nur dann in die Konsole schreiben, wenn es eine gibt - siehe has_console().
    handlers: list[logging.Handler] = []
    if sys.stdout is not None and getattr(sys.stdout, "write", None) is not None:
        handlers.append(logging.StreamHandler(sys.stdout))

    # Zusaetzlich in eine Datei neben dem Programm. Beim Start ueber die
    # Aufgabenplanung gibt es kein Konsolenfenster - ohne diese Datei bliebe
    # voellig unsichtbar, warum etwas nicht laeuft.
    #
    # WOECHENTLICH GEDREHT, ACHT WOCHEN BEHALTEN
    #
    # Vorher stand hier ein schlichter FileHandler, und der waechst
    # unbegrenzt. Am 22.12.2026 lagen so 1,1 MB in einer Datei, deren
    # erste Zeile noch "Eingabe-Backend: Windows (SendInput)" meldete -
    # aus der Zeit vor dem Umzug auf die Box. Auf einem Geraet, das
    # jahrelang im Wohnzimmer steht, ist das eine Zeitbombe mit langer
    # Lunte.
    #
    # Die Grenze steht hier und nicht nur in logrotate, weil sie dann
    # auf JEDEM System greift: unter Windows und macOS gibt es kein
    # logrotate, und eine Box, auf der jemand die Konfiguration nicht
    # mitkopiert hat, haette gar keine.
    #
    # when="W0" dreht Montagnachts, backupCount=8 behaelt acht
    # Generationen - also acht Wochen, wie vom Anwender verlangt.
    try:
        datei = logging.handlers.TimedRotatingFileHandler(
            app_dir() / "pluggytv.log", when="W0", interval=1,
            backupCount=WOCHEN_AUFHEBEN, encoding="utf-8")
        # IN DER DATEI STEHT DAS DATUM, in der Konsole nicht.
        #
        # Acht Wochen in einer Datei ohne Datum sind acht Wochen
        # Raetselraten: Am 22.12.2026 habe ich eine Zeile "16:03" mit
        # der Uhrzeit von heute verglichen und 47 Minuten lang eine
        # gesunde Aufnahme fuer haengengeblieben gehalten. In der
        # Konsole sieht man ohnehin nur den laufenden Tag, dort bleibt
        # es kurz.
        datei.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(name)-22s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"))
        handlers.append(datei)
    except OSError:
        pass

    if not handlers:
        handlers.append(logging.NullHandler())

    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-7s %(name)-22s %(message)s",
        datefmt="%H:%M:%S",
        handlers=handlers,
    )
    # Werkzeug meldet jede einzelne Anfrage - bei einem Bildstrom unbrauchbar.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pluggytv",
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
    parser.add_argument("--no-open", action="store_true",
                        help="Das TV-Portal nicht von selbst oeffnen")
    parser.add_argument("--no-preview", action="store_true",
                        help="Keine Bildvorschau aufs Handy (Fernsehbox-Betrieb)")
    parser.add_argument("--no-button", action="store_true",
                        help="Ohne schwebenden Umschaltknopf starten")
    parser.add_argument("--verbose", "-v", action="store_true", help="Ausfuehrliche Meldungen")
    parser.add_argument("--config", type=Path, help="Andere Konfigurationsdatei")

    unter = parser.add_subparsers(dest="command")
    auto = unter.add_parser("autostart", help="Start beim Hochfahren einrichten")
    auto.add_argument("action", choices=["install", "uninstall", "status"])
    unter.add_parser("check", help="Selbsttest: prueft alles Noetige durch")
    rep = unter.add_parser("repair", help="Eine unabspielbare Aufnahme retten")
    rep.add_argument("datei", type=Path, help="Die MP4-Datei, die nicht laeuft")

    return parser


# --- Unterbefehl repair ------------------------------------------------------

def run_repair(datei: Path) -> int:
    """Eine Aufnahme in Ordnung bringen, die sich nicht abspielen laesst.

    Es kommt vor, dass eine Aufnahme gesund aussieht und trotzdem nicht
    laeuft: der Index steht am Dateiende, oder der Sender hat mitten in der
    Sendung die Tonkonfiguration gewechselt. Beides ist zu heilen, aber es
    dauert, und deshalb geschieht es nicht von selbst, sondern auf Zuruf.

    Das Bild bleibt unangetastet. Geht etwas schief, bleibt die Aufnahme so,
    wie sie war - gerettet wird ueber eine Nebendatei, die erst am Ende an
    die Stelle der alten tritt.
    """
    from .recorder import repariere

    if not datei.exists():
        print(f"Es gibt keine Datei {datei}")
        return 1

    print(f"Repariere {datei.name} - das kann ein paar Minuten dauern ...")
    if repariere(datei):
        print("Fertig. Die Aufnahme sollte sich jetzt abspielen lassen.")
        return 0
    print("Das hat nicht geholfen. Die Aufnahme ist unveraendert geblieben.")
    return 1


# --- Unterbefehl autostart ---------------------------------------------------

def run_autostart(action: str, argv: list[str]) -> int:
    """Autostart einrichten, entfernen oder pruefen."""
    if action == "install":
        # Die Startoptionen mit uebernehmen, damit der automatische Start
        # genauso laeuft wie der von Hand.
        durchreichen = [a for a in argv
                        if a not in ("autostart", "install", "uninstall", "status")]
        ergebnis = autostart.install(durchreichen)
    elif action == "uninstall":
        ergebnis = autostart.uninstall()
    else:
        ergebnis = autostart.status()

    if not has_console():
        log.info("autostart %s: %s", action, ergebnis.message)
        return 0 if ergebnis.ok else 1

    print(f"\n  {'OK  ' if ergebnis.ok else 'HINWEIS  '}{ergebnis.message}")
    if ergebnis.detail:
        print(f"    {ergebnis.detail}")

    if action in ("install", "status"):
        alt = autostart.find_legacy()
        if alt:
            print("\n  Gefundene Autostart-Eintraege aus frueheren Fassungen:")
            for eintrag in alt:
                print(f"    - {eintrag}")
            print("\n  Achtung: Laeuft die alte Fassung weiter, belegt sie den Port,")
            print("  und PluggyTV kann nicht starten. Am besten dort deaktivieren.")
    print()
    return 0 if ergebnis.ok else 1


# --- Normaler Start ----------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)
    enable_utf8_console()
    setup_logging(args.verbose)

    if args.command == "autostart":
        return run_autostart(args.action, argv)

    if args.command == "repair":
        return run_repair(args.datei)

    config = Config.load(args.config)

    if args.command == "check":
        # Startoptionen beruecksichtigen, damit der Test dieselbe Lage prueft,
        # unter der spaeter auch gestartet wird.
        if args.port:
            config.server.port = args.port
        if args.backend:
            config.capture.backend = args.backend
        config.validate()
        from .selftest import main as selftest_main

        return selftest_main(config)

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
    if args.no_preview:
        config.capture.enabled = False
    if args.no_button:
        config.ui.floating_button = False
    if args.no_open:
        config.ui.open_portal = False
    config.validate()

    # Erst jetzt importieren: das zieht Flask und die Aufnahme nach, und bei
    # einem Fehler soll die Protokollierung schon stehen.
    from .display import DisplayController, Mode
    from .server import create_app
    from .watcher import DisplayWatcher

    display = DisplayController(Mode(config.display.tv_mode),
                                Mode(config.display.normal_mode))
    watcher = DisplayWatcher(display)

    app, capture, tv = create_app(config, display)
    capture.start()
    if config.display.auto_return:
        watcher.start()

    # Festen Namen ankuendigen, bevor der Bildschirm geschrieben wird - dann
    # steht er dort mit drin oder eben nicht, je nachdem ob es geklappt hat.
    ansage = None
    fester_name = ""
    if config.server.mdns:
        from .discovery import NameImNetz

        ansage = NameImNetz(config.server.port, config.server.mdns_name)
        ok, meldung = ansage.start()
        if ok:
            fester_name = ansage.hostname()
        else:
            ansage = None
            log.info("Fester Name nicht moeglich: %s", meldung)

    # Auch die Portalseite zeigt den Namen an - aber nur, wenn er wirklich
    # angekuendigt werden konnte.
    from .pairing import setze_namen

    setze_namen(fester_name)

    # Programmdaten im Hintergrund holen. Der Start wartet nicht darauf -
    # Fernsehen geht auch ohne Programmzeitschrift, und bei schlechter
    # Verbindung dauert das Laden.
    from .server import EPG

    EPG.laden_im_hintergrund()

    # Und nachsehen, ob das Handy ueberhaupt durchkommen kann. Dauert rund
    # acht Sekunden, laeuft deshalb nebenher - gebraucht wird der Befund
    # erst, wenn jemand auf die Kopplungsanzeige sieht.
    from . import firewall

    firewall.im_hintergrund(config.server.port)

    urls = local_addresses(config.server.port)
    print_banner(config, urls, show_qr=not args.no_qr, name=fester_name)

    # Erst nachsehen, ob der Port frei ist. Alles andere - Aufnahme, Knopf,
    # Waechter - laeuft sonst hoch, obwohl der Dienst gar nicht bedienbar ist.
    frei, grund = port_is_free(config.server.host, config.server.port)
    if not frei:
        capture.stop()
        watcher.stop()
        log.error("Port %d ist belegt (%s)", config.server.port, grund)
        log.error("Vermutlich laeuft PluggyTV bereits. Beenden mit stop.bat, "
                  "oder mit --port einen anderen Port waehlen.")
        if has_console():
            print()
            print(f"  Port {config.server.port} ist bereits belegt.")
            print("  Es laeuft wohl schon eine Instanz - stop.bat beendet sie.")
            print(f"  Oder einen anderen Port waehlen: --port {config.server.port + 1}")
            print()
        return 1

    fehler: list[BaseException] = []

    def serve():
        try:
            # threaded=True ist Pflicht: flask-sock braucht pro WebSocket einen
            # eigenen Thread, und der Bildstrom darf die Bedienung nicht
            # blockieren.
            app.run(host=config.server.host, port=config.server.port,
                    threaded=True, debug=False, use_reloader=False)
        except BaseException as exc:   # noqa: BLE001 - wird unten ausgewertet
            fehler.append(exc)

    server_thread = threading.Thread(target=serve, name="webserver", daemon=True)
    server_thread.start()

    # Kurz warten: startet der Server gar nicht - etwa weil der Port belegt
    # ist, was auf dem Surface neben der alten Fassung passieren kann -, soll
    # das sofort und verstaendlich gemeldet werden.
    time.sleep(0.8)
    if fehler:
        return report_start_failure(fehler[0], config, capture, watcher)

    open_portal(config, tv)

    button = start_button(config, display, watcher)

    def shutdown(signum, frame):
        log.info("Beende…")
        if button is not None:
            button.close()
        watcher.stop()
        capture.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    try:
        signal.signal(signal.SIGTERM, shutdown)
    except (AttributeError, ValueError):
        pass  # unter Windows nicht in jedem Zusammenhang verfuegbar

    # Wachhund: stirbt der Webserver nachtraeglich, muss auch der Knopf weg.
    #
    # Ohne das entsteht der verwirrendste Zustand ueberhaupt: Der Server
    # scheitert - etwa weil der Port schon von einer anderen Instanz belegt
    # ist -, aber die Fensterschleife des Knopfes haelt den Prozess am Leben.
    # Auf dem Bildschirm steht dann ein "TV"-Knopf, es sieht also aus, als
    # liefe alles, und trotzdem antwortet niemand. Die 0,8 Sekunden Wartezeit
    # oben reichen nicht immer, um das rechtzeitig zu bemerken.
    if button is not None:
        def wachhund():
            server_thread.join()
            log.error("Webserver ist beendet - schliesse den Umschaltknopf")
            button.close()

        threading.Thread(target=wachhund, name="server-wachhund",
                         daemon=True).start()

    try:
        if button is not None:
            button.run()          # blockiert auf dem Hauptthread
        else:
            while server_thread.is_alive():
                server_thread.join(timeout=1.0)
    except KeyboardInterrupt:
        log.info("Beende…")
    finally:
        if button is not None:
            button.close()
        watcher.stop()
        capture.stop()

    if fehler:
        return report_start_failure(fehler[0], config, capture, watcher)
    return 0


def open_portal(config, tv) -> None:
    """Das TV-Portal im Standardbrowser oeffnen.

    Ueber 127.0.0.1, nicht ueber die Adresse im LAN. Das ist kein
    Schoenheitsfehler, sondern der Unterschied zwischen "laeuft sofort" und
    "fragt nach der PIN": Anfragen vom Geraet selbst duerfen ohne Anmeldung
    durch (siehe allow_without_pin in security.py), Anfragen von der eigenen
    LAN-Adresse nicht - fuer den Server sind das zwei verschiedene Absender.
    Der Fernseher wuerde sonst nach dem Hochfahren eine PIN-Maske zeigen.

    Vorher wird abgewartet, ob sich eine bereits offene Portalseite von
    selbst zurueckmeldet. Ohne das legt jeder Neustart ein weiteres Fenster
    obendrauf - gemessen nach dem ersten Einbau: zwei vorhandene Seiten
    kamen nach vier Sekunden zurueck, und danach ging trotzdem ein drittes
    auf. Drei Portale heissen drei Bildstroeme und drei Tonspuren
    gleichzeitig.

    Sechs Sekunden, weil die Portalseite ihre Wiederverbindung mit
    wachsenden Abstaenden bis zu fuenf Sekunden versucht (siehe
    scheduleRetry in tv.js). Beim allerersten Start wartet niemand darauf -
    da ist der Rechner ohnehin noch mit Hochfahren beschaeftigt.

    In einem eigenen Thread, weil das Starten eines Browsers eine gute
    Sekunde dauern kann und der Umschaltknopf so lange nicht warten soll.
    """
    if not config.ui.open_portal:
        return

    ziel = f"http://127.0.0.1:{config.server.port}/tv"

    def oeffnen():
        import webbrowser

        frist = time.monotonic() + 6.0
        while time.monotonic() < frist:
            if tv.display_count:
                log.info("Portal ist schon offen (%d Seite(n)) - kein zweites Fenster",
                         tv.display_count)
                return
            time.sleep(0.25)

        try:
            # Erst der Weg, der im Vollbild aufgeht. Klappt der nicht - kein
            # Chromium-Browser da -, tut es auch der gewoehnliche.
            from .apps import portal_oeffnen

            if portal_oeffnen(ziel):
                return
            if webbrowser.open(ziel, new=1):
                log.info("TV-Portal geoeffnet: %s", ziel)
            else:
                # Kommt auf einem Rechner ohne Bildschirm vor, etwa einem
                # Linux-Server ohne DISPLAY. Kein Fehler - nur eben nichts
                # zu oeffnen.
                log.info("Kein Browser gefunden - Portal von Hand: %s", ziel)
        except Exception as exc:      # noqa: BLE001 - darf den Start nie stoppen
            log.info("TV-Portal liess sich nicht oeffnen (%s): %s",
                     type(exc).__name__, ziel)

    threading.Thread(target=oeffnen, name="portal-oeffnen", daemon=True).start()


def start_button(config, display, watcher):
    """Schwebenden Knopf aufbauen, sofern gewuenscht und moeglich."""
    if not config.ui.floating_button:
        return None

    from .floating import FloatingButton, is_available

    if not is_available():
        log.info("Keine grafische Oberflaeche - schwebender Knopf entfaellt")
        return None
    if not display.supported:
        log.info("Anzeigeumschaltung auf dieser Plattform nicht moeglich - "
                 "schwebender Knopf entfaellt")
        return None

    offset = None
    if config.ui.button_x >= 0 and config.ui.button_y >= 0:
        offset = (config.ui.button_x, config.ui.button_y)

    button = FloatingButton(display, watcher,
                            position=config.ui.button_position, offset=offset)
    if not button.build():
        return None

    log.info("Schwebender Umschaltknopf aktiv (%s)", config.ui.button_position)
    return button


def report_start_failure(exc: BaseException, config, capture, watcher) -> int:
    """Startfehler verstaendlich melden."""
    watcher.stop()
    capture.stop()

    log.error("Server konnte nicht starten: %s", exc)
    if isinstance(exc, OSError) and getattr(exc, "errno", None) in (48, 98, 10048):
        log.error("Port %d ist belegt.", config.server.port)
        log.error("Haeufigste Ursache: eine aeltere Fassung der Fernbedienung "
                  "laeuft noch (Aufgabenplanung oder Autostart-Ordner).")
        log.error("Pruefen mit:  python -m pluggytv autostart status")
        log.error("Oder mit --port einen anderen Port waehlen.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
