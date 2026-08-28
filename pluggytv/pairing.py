"""Kopplung: Adresse, QR-Code und PIN - fuer den Bildschirm statt fuers Terminal.

Das Surface haengt an der Wand. Dort gibt es keine Konsole, sondern einen
Fernseher, und wer ihn einschaltet, soll sein Handy verbinden koennen, ohne
vorher eine Tastatur zu suchen. Deshalb liegen die Kopplungsdaten hier in
einer Form vor, die die Portalseite anzeigen kann.

Was hier absichtlich NICHT passiert: die PIN in den QR-Code schreiben. Das
waere bequem - einmal scannen und angemeldet -, aber die PIN stuende dann in
der Adresszeile, im Verlauf des Browsers und in jedem Protokoll, das
Adressen mitschreibt. Der QR-Code enthaelt nur die Adresse; die PIN wird
gelesen und getippt.
"""

from __future__ import annotations

import logging
import socket

log = logging.getLogger(__name__)

#: Der Name, unter dem der Dienst tatsaechlich angekuendigt wurde.
#:
#: Nicht der gewuenschte, sondern der geglueckte: die Ankuendigung kann
#: scheitern - etwa weil der Name schon vergeben ist -, und dann darf auf dem
#: Fernseher keine Adresse stehen, die niemanden erreicht.
_name = ""


def setze_namen(name: str) -> None:
    """Festhalten, unter welchem Namen der Dienst erreichbar ist ("" = keiner)."""
    global _name
    _name = name or ""


def name() -> str:
    return _name


def adressen(port: int) -> list[str]:
    """Adressen ermitteln, unter denen der Dienst im Netz erreichbar ist."""
    gefunden: list[str] = []

    # Der zuverlaessigste Weg, die im LAN benutzte Adresse zu finden: einen
    # UDP-Socket "verbinden" (es fliessen dabei keine Daten) und nachsehen,
    # welche Quelladresse das Betriebssystem dafuer waehlt.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        gefunden.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            adresse = info[4][0]
            if adresse not in gefunden and not adresse.startswith("127."):
                gefunden.append(adresse)
    except socket.gaierror:
        pass

    return [f"http://{a}:{port}" for a in gefunden] or [f"http://localhost:{port}"]


def qr_svg(text: str, rand: int = 2) -> str:
    """QR-Code als SVG - oder "" , wenn das Paket qrcode fehlt.

    Eigene Ausgabe statt der mitgelieferten: die setzt eine feste Groesse in
    Millimetern, und auf einem Fernseher soll der Code so gross werden wie
    der Platz hergibt. Waagerecht benachbarte Punkte werden zu einem Strich
    zusammengefasst, das halbiert den Pfad etwa.

    Schwarz auf Weiss, unabhaengig vom Erscheinungsbild der Seite. Ein
    umgekehrter QR-Code ist zwar nach Norm zulaessig, wird aber von aelteren
    Kameras oft nicht erkannt - und ausgerechnet beim ersten Verbinden soll
    nichts schiefgehen.
    """
    try:
        import qrcode
    except ImportError:
        return ""

    try:
        code = qrcode.QRCode(border=rand)
        code.add_data(text)
        code.make(fit=True)
        matrix = code.get_matrix()
    except Exception:            # noqa: BLE001 - ohne QR-Code geht es weiter
        log.debug("QR-Code nicht darstellbar", exc_info=True)
        return ""

    kante = len(matrix)
    striche: list[str] = []
    for y, zeile in enumerate(matrix):
        x = 0
        while x < kante:
            if not zeile[x]:
                x += 1
                continue
            breite = 1
            while x + breite < kante and zeile[x + breite]:
                breite += 1
            striche.append(f"M{x} {y}h{breite}v1h-{breite}z")
            x += breite

    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {kante} {kante}"'
            f' shape-rendering="crispEdges" role="img" aria-label="QR-Code">'
            f'<rect width="{kante}" height="{kante}" fill="#ffffff"/>'
            f'<path d="{"".join(striche)}" fill="#000000"/></svg>')


def kopplung(config, mit_pin: bool) -> dict:
    """Alles, was die Portalseite zum Verbinden anzeigen muss.

    ``mit_pin`` entscheidet der Aufrufer anhand der Herkunft der Anfrage.
    Adresse und QR-Code sind kein Geheimnis - die PIN schon: sie gilt, bis
    sie geaendert wird, und sie steckt in jeder Sitzung, die daraus entsteht.
    Deshalb bekommt sie nur das Geraet selbst zu sehen, also der Fernseher.
    """
    port = int(config.server.port)
    liste = adressen(port)
    fester = f"http://{_name}:{port}" if _name else ""
    return {
        "addresses": liste,
        "name": fester,
        "qr": qr_svg(liste[0]) if liste else "",
        "pin": str(config.security.pin) if mit_pin else "",
    }
