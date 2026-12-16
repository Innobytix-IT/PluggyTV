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
import subprocess

log = logging.getLogger(__name__)

#: Wo der Kern den Zustand der Anschluesse fuehrt. Als Name, damit die
#: Pruefung die echte Funktion durchspielen kann statt eine Nachbildung -
#: unter Windows gibt es dieses Verzeichnis nicht.
SYS_NETZ = "/sys/class/net"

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


def _anschluss_unten(name: str) -> bool:
    """Ist dieser Anschluss nachweislich unten?

    WARUM DAS NOETIG WURDE (16.12.2026)

    Die Box traegt seit der Proxmox-Zeit eine Bruecke vmbr0 mit der festen
    Adresse 192.168.152.40. Steckt kein Kabel, ist sie tot - aber sie steht
    weiter in "ip addr", und so kuendigte die Box eine Adresse an, unter der
    sie nicht zu erreichen war. Gemessen: /api/pairing bot

        ["http://192.168.152.43:5000", "http://192.168.152.40:5000"]

    Wer den zweiten Eintrag nahm, wartete zwoelf Sekunden ins Leere.

    NUR EIN AUSDRUECKLICHES "down" ZAEHLT

    "ip ... show up" hilft hier nicht: Die Bruecke ist verwaltungsseitig oben
    (die UP-Flagge ist gesetzt), nur betrieblich tot - <NO-CARRIER,...,UP>.
    Gefragt ist also operstate, nicht die Flagge.

    Und operstate kennt mehr als up und down. Auf dieser Box meldet lo
    "unknown", und manche Tunnel und WLAN-Treiber tun das auch, obwohl sie
    arbeiten. Wer alles verwirft, was nicht "up" sagt, wirft davon die
    Haelfte weg. Darum: kein Befund ist kein Defekt.
    """
    if not name or "/" in name:
        return False
    try:
        with open("%s/%s/operstate" % (SYS_NETZ, name),
                  encoding="ascii") as datei:
            return datei.read().strip() == "down"
    except OSError:
        return False          # keine Auskunft ist keine Anklage


def _anschluesse_und_adressen() -> list[tuple[str, str]]:
    """Welche Adresse sitzt auf welchem Anschluss - so wie "ip addr" es fuehrt.

    Ohne das Werkzeug ``ip``, etwa unter Windows, bleibt die Liste leer; die
    uebrigen Wege in :func:`adressen` greifen dann weiter.
    """
    try:
        lauf = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            capture_output=True, text=True, timeout=5.0,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if lauf.returncode != 0:
        return []

    paare: list[tuple[str, str]] = []
    for zeile in lauf.stdout.splitlines():
        felder = zeile.split()
        # Aufbau: "2: vmbr0    inet 192.168.152.40/24 brd ... scope global ..."
        if len(felder) < 4 or felder[2] != "inet":
            continue
        adresse = felder[3].split("/")[0]
        if not adresse.startswith("127."):
            paare.append((felder[1], adresse))
    return paare


def _tote_unter(paare: list[tuple[str, str]]) -> set[str]:
    """Von diesen Paaren: welche Adressen sitzen nur auf toten Anschluessen?

    Der Abzug am Ende ist noetig, weil dieselbe Adresse auf zwei Anschluessen
    stehen kann. Lebt einer davon, ist die Adresse erreichbar.
    """
    tot: set[str] = set()
    lebend: set[str] = set()
    for anschluss, adresse in paare:
        (tot if _anschluss_unten(anschluss) else lebend).add(adresse)
    return tot - lebend


def adressen_toter_anschluesse() -> set[str]:
    """Adressen, unter denen diese Box nachweislich nicht zu erreichen ist.

    Gebraucht, weil :func:`adressen` aus DREI Quellen schoepft und nur eine
    davon den Anschluss kennt. Am 16.12.2026 fiel das so auf: Der Filter sass
    in :func:`adressen_vom_system` - und bewirkte nichts, weil
    ``/etc/hosts`` auf dieser Box

        192.168.152.40 pve.fritz.box pve

    sagt und ``getaddrinfo(gethostname())`` die tote Adresse gleich dreimal
    zurueckgab. Ein Filter hilft nur dort, wo alle Quellen zusammenlaufen.
    """
    return _tote_unter(_anschluesse_und_adressen())


def adressen_vom_system() -> list[str]:
    """Alle IPv4-Adressen dieses Rechners, so wie der Kernel sie fuehrt.

    Noetig, weil die beiden bisherigen Wege auf einer Box mit Kabel UND WLAN
    beide nur eine einzige Adresse liefern:

    * Der UDP-Testsocket liefert die Quelladresse der Standardroute. Stehen
      zwei Anschluesse zur Verfuegung, gewinnt immer derselbe - der andere
      bleibt unsichtbar.
    * ``getaddrinfo(gethostname())`` funktioniert unter Windows, unter Debian
      aber nicht: dort zeigt der Rechnername in ``/etc/hosts`` auf 127.0.1.1,
      und das filtern wir (zu Recht) weg. Es bleibt nichts uebrig.

    Am 22.10.2026 gemessen: die Box war unter 192.168.152.40 (Kabel) und
    192.168.152.43 (WLAN) erreichbar, angezeigt wurde nur die erste. Zog man
    das Kabel, verschwand genau die Adresse, die das Handy offen hatte.

    ``ip`` statt eines weiteren Pakets - PluggyTV ruft auch sonst
    Systemwerkzeuge auf (siehe wlan.py). Fehlt das Werkzeug, etwa unter
    Windows, liefert die Funktion einfach nichts und die anderen Wege
    greifen weiter.
    """
    paare = _anschluesse_und_adressen()
    tot = _tote_unter(paare)

    alle: list[str] = []
    for _anschluss, adresse in paare:
        if adresse not in alle:
            alle.append(adresse)
    gefunden = [a for a in alle if a not in tot]

    if alle and not gefunden:
        # Sicherheitsnetz. Irrte sich die Pruefung, bliebe sonst GAR keine
        # Adresse uebrig - und die Kopplungsanzeige waere leer. Eine
        # zweifelhafte Adresse anzubieten ist schlecht, keine ist schlimmer.
        log.warning("Alle Anschluesse melden sich als unten (%s) - "
                    "ich kuendige sie trotzdem an, sonst steht nichts da",
                    ", ".join(alle))
        return alle
    if tot:
        log.debug("Adressen toter Anschluesse weggelassen: %s",
                  ", ".join(sorted(tot)))
    return gefunden


def adressen(port: int) -> list[str]:
    """Adressen ermitteln, unter denen der Dienst im Netz erreichbar ist.

    Die Reihenfolge ist Absicht: zuerst die Adresse der Standardroute, denn
    die trifft im Normalfall zu und gehoert deshalb in den QR-Code. Danach
    alle weiteren - sie sind der Heimweg, wenn der erste ausfaellt.
    """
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

    for adresse in adressen_vom_system():
        if adresse not in gefunden:
            gefunden.append(adresse)

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            adresse = info[4][0]
            if adresse not in gefunden and not adresse.startswith("127."):
                gefunden.append(adresse)
    except socket.gaierror:
        pass

    # Erst hier filtern, nicht je Quelle: der Weg ueber getaddrinfo kennt
    # nur die Adresse, nicht den Anschluss. Siehe adressen_toter_anschluesse.
    tot = adressen_toter_anschluesse()
    lebende = [a for a in gefunden if a not in tot]
    if lebende:
        gefunden = lebende
    elif gefunden:
        log.warning("Keine der gefundenen Adressen sitzt auf einem lebenden "
                    "Anschluss (%s) - ich biete sie trotzdem an",
                    ", ".join(gefunden))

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
