"""WLAN einrichten - Netze suchen, verbinden, Zustand melden.

Gesprochen wird mit NetworkManager ueber ``nmcli``. Das ist Absicht: die
Alternative waere, ``wpa_supplicant`` selbst zu steuern und
``/etc/network/interfaces`` zu schreiben, und damit haette PluggyTV die
Netzkonfiguration des ganzen Geraets in der Hand. NetworkManager kann das
seit Jahren besser, merkt sich Zugangsdaten und stellt die Verbindung beim
Hochfahren von selbst wieder her.

VORAUSSETZUNGEN AUF DER BOX

Zwei Dinge muessen eingerichtet sein, sonst scheitert alles hier still:

1. NetworkManager darf nur das Funkgeraet verwalten. Die Kabelverbindung
   der Box laeuft ueber eine von Hand gepflegte Bruecke; wuerde
   NetworkManager sie uebernehmen, waere das Geraet im selben Moment nicht
   mehr erreichbar. Siehe /etc/NetworkManager/conf.d/99-nur-wlan.conf.

2. Der Benutzer, unter dem PluggyTV laeuft, braucht eine polkit-Regel.
   Ohne sie fragt polkit bei jedem Verbindungsversuch nach einer
   Anmeldung - und ein Dienst kann darauf nicht antworten. Der Aufruf
   scheitert dann ohne brauchbare Meldung. Siehe
   /etc/polkit-1/rules.d/50-pluggytv-wlan.rules.

Beides steht in box/README.md beschrieben.
"""

from __future__ import annotations

import logging
import shutil
import subprocess

log = logging.getLogger(__name__)

#: Wie lange ein Verbindungsversuch dauern darf.
#:
#: NetworkManager probiert Zuordnung, Anmeldung und DHCP nacheinander. Bei
#: einem falschen Passwort bricht es frueh ab, bei schwachem Empfang kann es
#: dauern. Eine Minute ist lang genug fuer den Normalfall und kurz genug,
#: dass die Fernbedienung nicht endlos wartet.
FRIST_VERBINDEN = 60.0

#: Suchen und Abfragen gehen schnell oder gar nicht.
FRIST_KURZ = 25.0


def _nmcli(*args: str, frist: float = FRIST_KURZ,
           eingabe: str | None = None) -> tuple[int, str, str]:
    """nmcli aufrufen und Rueckgabe, Ausgabe und Fehlertext liefern."""
    if not shutil.which("nmcli"):
        return 127, "", "nmcli ist nicht installiert"
    try:
        lauf = subprocess.run(
            ["nmcli", *args],
            capture_output=True, text=True, timeout=frist,
            input=eingabe,
        )
    except subprocess.TimeoutExpired:
        return 124, "", "Zeitueberschreitung"
    except OSError as exc:
        return 126, "", str(exc)
    return lauf.returncode, lauf.stdout.strip(), lauf.stderr.strip()


def _zerlegen(zeile: str) -> list[str]:
    """Eine Zeile der knappen nmcli-Ausgabe in ihre Felder trennen.

    Nicht einfach an jedem Doppelpunkt trennen: nmcli schuetzt Doppelpunkte
    und Rueckstriche INNERHALB eines Feldes mit einem Rueckstrich. Ein
    Netzname wie "Bei Meier: Gast" kaeme sonst als zwei Felder an, und die
    ganze Zeile verrutscht.
    """
    felder: list[str] = []
    aktuell: list[str] = []
    schutz = False
    for zeichen in zeile:
        if schutz:
            aktuell.append(zeichen)
            schutz = False
        elif zeichen == "\\":
            schutz = True
        elif zeichen == ":":
            felder.append("".join(aktuell))
            aktuell = []
        else:
            aktuell.append(zeichen)
    felder.append("".join(aktuell))
    return felder


def geraet() -> str:
    """Name des Funkgeraets, oder leer wenn keines da ist."""
    code, aus, _ = _nmcli("-t", "-f", "DEVICE,TYPE", "device", "status")
    if code != 0:
        return ""
    for zeile in aus.splitlines():
        felder = _zerlegen(zeile)
        # p2p-dev-* ist das Gegenstueck fuer Direktverbindungen und taugt
        # nicht zum Verbinden mit einem Netz.
        if len(felder) >= 2 and felder[1] == "wifi" and not felder[0].startswith("p2p-"):
            return felder[0]
    return ""


def status() -> dict:
    """Woran haengt die Box gerade?"""
    dev = geraet()
    if not dev:
        return {"geraet": "", "verbunden": False, "ssid": "", "adresse": "",
                "hinweis": "kein Funkgeraet gefunden"}

    code, aus, fehler = _nmcli("-t", "-f", "GENERAL.STATE,GENERAL.CONNECTION,IP4.ADDRESS",
                               "device", "show", dev)
    if code != 0:
        return {"geraet": dev, "verbunden": False, "ssid": "", "adresse": "",
                "hinweis": fehler or "Zustand nicht lesbar"}

    werte: dict[str, str] = {}
    for zeile in aus.splitlines():
        felder = _zerlegen(zeile)
        if len(felder) >= 2:
            werte[felder[0]] = felder[1]

    verbindung = werte.get("GENERAL.CONNECTION", "")
    return {
        "geraet": dev,
        # NetworkManager schreibt bei "nicht verbunden" je nach Fassung "--"
        # oder laesst das Feld leer.
        "verbunden": bool(verbindung) and verbindung != "--",
        "ssid": verbindung if verbindung != "--" else "",
        "adresse": werte.get("IP4.ADDRESS[1]", ""),
        "hinweis": "",
    }


def netze(neu_suchen: bool = True) -> list[dict]:
    """Sichtbare Netze, stärkstes zuerst, jeder Name nur einmal.

    Ein Netz mit mehreren Zugangspunkten erscheint bei nmcli mehrfach - in
    der Liste am Handy waere das nur verwirrend. Behalten wird der staerkste
    Eintrag je Name.
    """
    dev = geraet()
    if not dev:
        return []

    args = ["-t", "-f", "SSID,SIGNAL,SECURITY,IN-USE", "device", "wifi", "list",
            "ifname", dev]
    if neu_suchen:
        args += ["--rescan", "yes"]
    code, aus, fehler = _nmcli(*args)
    if code != 0:
        log.warning("Netzsuche fehlgeschlagen: %s", fehler)
        return []

    beste: dict[str, dict] = {}
    for zeile in aus.splitlines():
        felder = _zerlegen(zeile)
        if len(felder) < 3 or not felder[0]:
            continue                       # versteckte Netze haben keinen Namen
        try:
            staerke = int(felder[1])
        except ValueError:
            staerke = 0
        eintrag = {
            "ssid": felder[0],
            "signal": staerke,
            "gesichert": bool(felder[2].strip()),
            "aktiv": len(felder) > 3 and felder[3].strip() == "*",
        }
        vorhanden = beste.get(felder[0])
        if vorhanden is None or staerke > vorhanden["signal"]:
            beste[felder[0]] = eintrag

    return sorted(beste.values(), key=lambda n: -n["signal"])


def verbinden(ssid: str, passwort: str) -> tuple[bool, str]:
    """Mit einem Netz verbinden. Liefert (geklappt, Meldung).

    Das Passwort geht ueber die Standardeingabe, nicht als Argument. Auf der
    Kommandozeile stuende es sonst fuer jeden sichtbar in der Prozessliste -
    eine Sekunde reicht, und `ps` zeigt das WLAN-Passwort des Anwenders.
    Deshalb "--ask": nmcli fragt dann danach und liest es von stdin.
    """
    ssid = (ssid or "").strip()
    if not ssid:
        return False, "Kein Netz angegeben"

    dev = geraet()
    if not dev:
        return False, "Kein Funkgeraet gefunden"

    args = ["--ask", "device", "wifi", "connect", ssid, "ifname", dev]
    code, aus, fehler = _nmcli(*args, frist=FRIST_VERBINDEN,
                               eingabe=(passwort or "") + "\n")

    if code == 0:
        log.info("WLAN verbunden mit %s", ssid)
        return True, aus or f"Verbunden mit {ssid}"

    # Die Meldungen von nmcli sind englisch und technisch. Die zwei Faelle,
    # die ein Anwender wirklich trifft, bekommen deutschen Klartext.
    text = (fehler or aus or "").strip()
    unten = text.lower()
    if "secrets were required" in unten or "802-11-wireless-security" in unten:
        text = "Passwort falsch oder Netz verlangt eine andere Anmeldung"
    elif "no network with ssid" in unten:
        text = f"Netz {ssid} nicht gefunden - zu weit weg?"
    elif code == 124:
        text = "Zeitueberschreitung - Empfang zu schwach?"

    log.warning("WLAN-Verbindung mit %s gescheitert: %s", ssid, text)
    return False, text or "Verbindung gescheitert"


def trennen() -> tuple[bool, str]:
    """Funkverbindung loesen. Die Kabelverbindung bleibt unberuehrt."""
    dev = geraet()
    if not dev:
        return False, "Kein Funkgeraet gefunden"
    code, aus, fehler = _nmcli("device", "disconnect", dev)
    return code == 0, (aus or fehler or "")
