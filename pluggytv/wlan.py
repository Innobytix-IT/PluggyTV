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
import os
import re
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


def _iw(*args: str) -> tuple[int, str]:
    """iw aufrufen und Rueckgabe samt Ausgabe liefern.

    Getrennt von _nmcli, weil es eine andere Frage beantwortet:
    nmcli sagt, woran die Box haengt, iw sagt, was das Funkgeraet
    ueberhaupt KANN. Das steht in keiner nmcli-Ausgabe.
    """
    # AUCH IN /sbin SUCHEN.
    #
    # Am 22.12.2026 auf der Box: iw liegt in /sbin und /usr/sbin, und
    # beides steht NICHT im PATH von pluggy - der hat nur
    # /usr/local/bin:/usr/bin:/bin und die Spieleordner. Ausfuehren
    # darf er es (rwxr-xr-x), nur finden nicht. shutil.which("iw")
    # gab deshalb nichts zurueck, und die Erkennung meldete "phy
    # nicht gefunden" statt "iw ist nicht installiert" - eine
    # Fehlersuche in die voellig falsche Richtung.
    werkzeug = shutil.which("iw")
    for ort in ("/usr/sbin/iw", "/sbin/iw"):
        if werkzeug:
            break
        if os.access(ort, os.X_OK):
            werkzeug = ort
    if not werkzeug:
        return 127, ""
    try:
        lauf = subprocess.run([werkzeug, *args], capture_output=True,
                              text=True, timeout=FRIST_KURZ)
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("iw %s gescheitert: %s", " ".join(args), exc)
        return 1, ""
    return lauf.returncode, lauf.stdout


def kann_gleichzeitig(phy: str | None = None) -> dict:
    """Kann dieses Funkgeraet Hotspot UND Netzverbindung zugleich?

    DIE FRAGE DAHINTER

    Der Anwender am 22.12.2026: Die Box soll beides koennen - bei
    Geraeten, die zwei Kanaele gleichzeitig halten, waehrend der
    Einrichtung Hotspot UND WLAN offen; bei den anderen umschalten,
    mit kurzem Blindflug. Welcher Fall vorliegt, muss die Box selbst
    herausfinden, sonst laeuft sie nur mit einem bestimmten Stick.

    WO ES STEHT

    ``iw phy <phy> info`` nennt unter "valid interface combinations",
    welche Betriebsarten zusammen laufen duerfen. Auf dem Stick der
    Prototyp-Box (gemessen am 22.12.2026):

        valid interface combinations:
           * #{ managed, mesh point } <= 1, #{ AP } <= 1,
             #{ P2P-client, P2P-GO } <= 1, #{ P2P-device } <= 1,
             total <= 4, #channels <= 3

    ``managed`` und ``AP`` stehen in GETRENNTEN Gruppen derselben
    Zeile - beide gleichzeitig erlaubt. Stuenden sie in einer Gruppe
    (``#{ managed, AP } <= 1``), waere nur eines von beidem moeglich.
    Genau daran wird unterschieden.

    ``#channels`` zaehlt mit: Ein Geraet, das beides nur auf DEMSELBEN
    Kanal kann, taugt nicht fuer die Einrichtung - der Hotspot muesste
    dem WLAN auf dessen Kanal folgen, und beim Wechsel reisst er ab.

    Liefert ein Woerterbuch; ``gleichzeitig`` ist der Befund, der
    Rest ist da, damit man ihn nachvollziehen kann, ohne sich auf das
    Wort verlassen zu muessen.
    """
    if phy is None:
        dev = geraet()
        if not dev:
            return {"gleichzeitig": False, "grund": "kein Funkgeraet",
                    "phy": "", "kanaele": 0, "zeile": ""}
        code, aus = _iw("dev", dev, "info")
        # Den Rueckgabewert PRUEFEN, nicht nur die Ausgabe durchsuchen.
        # Ohne diese Zeile meldete ein fehlendes iw "phy nicht
        # gefunden" - richtig im Ergebnis, irrefuehrend im Grund.
        if code == 127:
            return {"gleichzeitig": False,
                    "grund": "iw ist nicht installiert",
                    "phy": "", "kanaele": 0, "zeile": ""}
        if code != 0:
            return {"gleichzeitig": False,
                    "grund": f"iw dev {dev} info scheiterte",
                    "phy": "", "kanaele": 0, "zeile": ""}
        phy = ""
        for zeile in aus.splitlines():
            # "\twiphy 0" - die Nummer steht am Ende. Am 22.12.2026
            # an der echten Ausgabe der Box abgenommen.
            if zeile.strip().startswith("wiphy "):
                phy = "phy" + zeile.split()[-1]
                break
        if not phy:
            return {"gleichzeitig": False,
                    "grund": f"keine phy-Nummer fuer {dev}",
                    "phy": "", "kanaele": 0, "zeile": ""}

    code, aus = _iw("phy", phy, "info")
    if code == 127:
        return {"gleichzeitig": False, "grund": "iw ist nicht installiert",
                "phy": phy, "kanaele": 0, "zeile": ""}
    if code != 0:
        return {"gleichzeitig": False, "grund": f"iw phy {phy} info scheiterte",
                "phy": phy, "kanaele": 0, "zeile": ""}

    # Die Kombinationszeilen einsammeln. Sie koennen umbrochen sein,
    # deshalb wird bis zur naechsten Ueberschrift gelesen.
    zeilen, sammeln = [], False
    for roh in aus.splitlines():
        if "valid interface combinations" in roh:
            sammeln = True
            continue
        if sammeln:
            # Eine neue Ueberschrift beginnt auf niedrigerer Einrueckung
            # und ohne fuehrenden Stern oder Klammer.
            blank = roh[:len(roh) - len(roh.lstrip())]
            if roh.strip() and not roh.lstrip().startswith(("*", "#")) \
                    and len(blank) <= 1:
                break
            zeilen.append(roh.strip())

    text = " ".join(z for z in zeilen if z)
    if not text:
        return {"gleichzeitig": False,
                "grund": "keine Kombinationen angegeben",
                "phy": phy, "kanaele": 0, "zeile": ""}

    # Jede Gruppe sieht aus wie "#{ managed, mesh point } <= 1".
    gruppen = re.findall(r"#\{([^}]*)\}", text)
    hat_managed = any("managed" in g for g in gruppen)
    # AP/VLAN ist kein eigener AP-Betrieb - es haengt an einem AP.
    hat_ap = any(re.search(r"\bAP\b(?!/VLAN)", g) for g in gruppen)
    # Stehen sie in DERSELBEN Gruppe, schliessen sie sich aus.
    zusammen = any("managed" in g and re.search(r"\bAP\b(?!/VLAN)", g)
                   for g in gruppen)

    kanal_angabe = re.search(r"#channels\s*<=\s*(\d+)", text)
    kanaele = int(kanal_angabe.group(1)) if kanal_angabe else 1

    if not hat_ap:
        grund = "Geraet kann keinen Hotspot (kein AP-Betrieb)"
        ok = False
    elif not hat_managed:
        grund = "Geraet kann sich nicht in ein Netz einwaehlen"
        ok = False
    elif zusammen:
        grund = "AP und managed in derselben Gruppe - nur eines zugleich"
        ok = False
    elif kanaele < 2:
        grund = f"beides nur auf demselben Kanal (#channels <= {kanaele})"
        ok = False
    else:
        grund = f"AP und managed getrennt erlaubt, bis zu {kanaele} Kanaele"
        ok = True

    return {"gleichzeitig": ok, "grund": grund, "phy": phy,
            "kanaele": kanaele, "zeile": text[:300]}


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
