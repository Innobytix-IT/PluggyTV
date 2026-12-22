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

import json
import logging
import os
import re
import secrets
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


#: Name der Hotspot-Verbindung in NetworkManager.
#:
#: Fest, damit hotspot_zu() sie wiederfindet, auch nach einem
#: Neustart des Dienstes - eine vergessene Hotspot-Verbindung waere
#: ein offenes Funknetz, das niemand mehr zumacht.
HOTSPOT_VERBINDUNG = "pluggytv-einrichtung"

#: Wo Name und Kennwort des Hotspots liegen.
HOTSPOT_DATEI = "hotspot.json"


def _hotspot_zugangsdaten() -> dict:
    """Name und Kennwort des Einrichtungs-Hotspots, stabil pro Box.

    Beim ersten Mal erzeugt, danach gelesen. Das Kennwort ist
    ZUFAELLIG, nicht aus der MAC abgeleitet: Die MAC funkt das Geraet
    ohnehin heraus, ein daraus gerechnetes Kennwort waere fuer jeden
    lesbar, der in Reichweite steht.

    Der Name traegt die letzten MAC-Stellen, damit sich zwei Boxen in
    einer Wohnung nicht verwechseln lassen.
    """
    from .config import app_dir

    datei = app_dir() / HOTSPOT_DATEI
    try:
        if datei.exists():
            daten = json.loads(datei.read_text(encoding="utf-8"))
            if daten.get("ssid") and daten.get("passwort"):
                return daten
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("hotspot.json unlesbar (%s) - wird neu erzeugt", exc)

    kennung = ""
    dev = geraet()
    if dev:
        code, aus = _iw("dev", dev, "info")
        if code == 0:
            for zeile in aus.splitlines():
                if zeile.strip().startswith("addr "):
                    kennung = zeile.split()[-1].replace(":", "")[-4:]
                    break

    daten = {
        "ssid": f"PluggyTV-{kennung}" if kennung else "PluggyTV",
        # 12 Stellen aus einem Alphabet ohne 0/O und 1/l/I: Wer das
        # Kennwort vom Fernseher abtippen muss, soll sich nicht
        # vertippen koennen.
        "passwort": "".join(secrets.choice("23456789ABCDEFGHJKLMNPQRSTUVWXYZ")
                            for _ in range(12)),
    }
    try:
        datei.write_text(json.dumps(daten, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        log.warning("hotspot.json nicht schreibbar: %s", exc)
    return daten


def _wifi_qr(ssid: str, passwort: str) -> str:
    """Die Zeichenkette, die ein Handy als Netz-Einladung liest.

    Format nach ZXing, das Android und iOS beide verstehen:
    ``WIFI:S:<Name>;T:WPA;P:<Kennwort>;;``

    Semikolon, Komma, Doppelpunkt und Backslash muessen escaped
    werden - sonst bricht ein Name mit Sonderzeichen den Code.
    """
    def sauber(s: str) -> str:
        for zeichen in ("\\", ";", ",", ":", '"'):
            s = s.replace(zeichen, "\\" + zeichen)
        return s

    return f"WIFI:S:{sauber(ssid)};T:WPA;P:{sauber(passwort)};;"


def hotspot_laeuft() -> bool:
    """Ist der Einrichtungs-Hotspot gerade offen?"""
    code, aus, _ = _nmcli("-t", "-f", "NAME", "connection", "show", "--active")
    if code != 0:
        return False
    return any(_zerlegen(z) and _zerlegen(z)[0] == HOTSPOT_VERBINDUNG
               for z in aus.splitlines())


def hotspot_zugang() -> dict:
    """Was auf dem Fernseher stehen muss, damit jemand hereinkommt."""
    daten = _hotspot_zugangsdaten()
    return {
        "ssid": daten["ssid"],
        "passwort": daten["passwort"],
        "qr": _wifi_qr(daten["ssid"], daten["passwort"]),
        "laeuft": hotspot_laeuft(),
    }


def _funkschnittstellen() -> set[str]:
    """Namen aller WLAN-Schnittstellen, die gerade existieren."""
    code, aus = _iw("dev")
    if code != 0:
        return set()
    return {z.split()[-1] for z in aus.splitlines()
            if z.strip().startswith("Interface ")}


def _zweite_schnittstelle(dev: str) -> tuple[str, str]:
    """Eine zweite Schnittstelle im AP-Betrieb anlegen.

    DER NAME IST NICHT DER, DEN MAN ANGIBT

    ``iw dev <dev> interface add ap0 type __ap`` legt sie an, aber
    systemd-udevd benennt sie sofort um - am 22.12.2026 auf der Box
    aus ``ap0`` wurde ``wlx86772b020a4f``: dieselbe MAC wie das
    Funkgeraet, nur mit gesetztem "locally administered"-Bit (86
    statt 8c). Der folgende nmcli-Aufruf auf "ap0" scheiterte dann
    mit *Cannot find device "ap0"*, obwohl die Schnittstelle da war
    und einwandfrei lief.

    Deshalb wird nicht geraten, sondern verglichen: Was nach dem
    Anlegen neu in der Liste steht, ist sie.
    """
    # ERST NACHSEHEN, OB SCHON EINE DALIEGT.
    #
    # pluggytv-ap-schnittstelle.service legt sie beim Hochfahren als
    # root an, weil pluggy das nicht darf ("Operation not permitted").
    # Ein erster Anlauf sprang gleich zum Anlegen - das scheiterte
    # dann als pluggy, und der Code nahm den Umschaltweg, OBWOHL die
    # Schnittstelle bereitlag und nur hätte benutzt werden müssen.
    # Am 22.12.2026 am Gerät gesehen.
    frei = [n for n in _funkschnittstellen()
            if n != dev and not n.startswith("p2p-")]
    if frei:
        name = sorted(frei)[0]
        log.info("Bereitliegende Zweitschnittstelle benutzt: %s", name)
        return name, ""

    vorher = _funkschnittstellen()
    code, _ = _iw("dev", dev, "interface", "add", "ap0", "type", "__ap")
    if code != 0:
        return "", ("Zweite Schnittstelle ließ sich nicht anlegen "
                    "(läuft pluggytv-ap-schnittstelle.service?)")
    nachher = _funkschnittstellen()
    neu = nachher - vorher
    if not neu:
        return "", "Zweite Schnittstelle ist nicht aufgetaucht"
    name = sorted(neu)[0]
    log.info("Zweite Schnittstelle fuer den Hotspot: %s "
             "(angelegt als ap0)", name)
    return name, ""


def _schnittstelle_weg(name: str) -> None:
    """Eine angelegte Schnittstelle wieder entfernen."""
    if not name:
        return
    _iw("dev", name, "del")


def hotspot_auf() -> tuple[bool, str]:
    """Den Einrichtungs-Hotspot oeffnen.

    ZWEI WEGE, JE NACH FUNKGERAET

    Der Anwender am 22.12.2026: Geraete, die zwei Kanaele zugleich
    halten, sollen waehrend der Einrichtung beides offen haben;
    die anderen sollen umschalten, mit kurzem Blindflug.

    Beides am selben Tag auf der Box gemessen:

    * ``nmcli device wifi hotspot ifname <dev>`` SCHALTET UM, auch
      wenn das Geraet mehr koennte. Danach stand die Schnittstelle
      auf ``type AP``, die Verbindung zu MyHome war weg und die
      Adresse lautete 10.42.0.1. Das ist der Blindflug-Weg.
    * Mit einer zweiten Schnittstelle bleibt das WLAN stehen: nach
      ``iw dev <dev> interface add`` liefen ``wlx8c772b020a4f``
      (managed, MyHome, 192.168.152.43) und die neue im AP-Betrieb
      nebeneinander.

    Welcher Weg genommen wird, entscheidet kann_gleichzeitig() -
    nicht eine Annahme ueber die Hardware.
    """
    dev = geraet()
    if not dev:
        return False, "Kein Funkgerät gefunden"
    if hotspot_laeuft():
        return True, ""

    daten = _hotspot_zugangsdaten()
    koennen = kann_gleichzeitig()
    ziel, angelegt = dev, ""

    if koennen["gleichzeitig"]:
        name, fehler = _zweite_schnittstelle(dev)
        if name:
            ziel, angelegt = name, name
        else:
            # Kein Beinbruch: Dann eben umschalten. Die Oberflaeche
            # erfaehrt ueber hotspot_zugang(), dass es diesmal der
            # Blindflug-Weg wird.
            log.warning("Zweite Schnittstelle nicht moeglich (%s) - "
                        "es wird umgeschaltet", fehler)

    code, _, fehler = _nmcli(
        "device", "wifi", "hotspot", "ifname", ziel,
        "con-name", HOTSPOT_VERBINDUNG,
        "ssid", daten["ssid"], "password", daten["passwort"],
        frist=FRIST_VERBINDEN)
    if code != 0:
        _schnittstelle_weg(angelegt)
        return False, fehler or "Hotspot ließ sich nicht öffnen"

    log.info("Einrichtungs-Hotspot offen: %s auf %s (%s)",
             daten["ssid"], ziel,
             "neben dem WLAN" if angelegt else "statt des WLANs")
    return True, ""


def hotspot_zu() -> tuple[bool, str]:
    """Den Einrichtungs-Hotspot schliessen.

    Laeuft er gar nicht, ist das kein Fehler - diese Funktion wird
    auch aufgerufen, wenn das WLAN von selbst zurueckkommt.
    """
    if not hotspot_laeuft():
        # Trotzdem aufraeumen: Eine Schnittstelle kann stehen
        # geblieben sein, wenn der Dienst zwischendurch neu startete.
        _uebrige_schnittstellen_weg()
        return True, ""
    code, _, fehler = _nmcli("connection", "down", HOTSPOT_VERBINDUNG)
    if code != 0:
        return False, fehler or "Hotspot ließ sich nicht schließen"
    _nmcli("connection", "delete", HOTSPOT_VERBINDUNG)
    _uebrige_schnittstellen_weg()
    log.info("Einrichtungs-Hotspot geschlossen")
    return True, ""


def _uebrige_schnittstellen_weg() -> None:
    """Angelegte Zweitschnittstellen entfernen, das Funkgeraet behalten.

    Am 22.12.2026 blieb eine davon stehen, weil das Aufraeumen sie
    unter dem Namen suchte, den es angegeben hatte (ap0), und nicht
    unter dem, den udev vergeben hatte. Deshalb wird hier nach dem
    Ausschlussverfahren geraeumt: alles, was nicht das eigentliche
    Funkgeraet ist.
    """
    # NICHT MEHR ENTFERNEN, NUR NOCH FREIGEBEN.
    #
    # Solange hotspot_auf() die Schnittstelle selbst anlegte, musste
    # hotspot_zu() sie auch abraeumen. Seit sie beim Hochfahren
    # bereitliegt, waere das falsch: Beim naechsten Mal waere sie weg
    # und pluggy duerfte keine neue anlegen. Die Verbindung wird
    # beendet, die Schnittstelle bleibt.
    return


#: Wie lange ohne WLAN vergehen darf, bevor der Hotspot aufgeht.
#:
#: NICHT GERATEN, SONDERN ABGELEITET
#:
#: NetworkManager versucht von selbst, eine verlorene Verbindung
#: wiederherzustellen. Ein Router, der neu startet, ist nach rund
#: einer Minute zurueck; ein Funkloch beim Staubsaugen dauert
#: Sekunden. Drei Minuten liegen darueber und weit unter dem, was
#: jemanden vor dem Fernseher stoeren wuerde - er merkt vom Hotspot
#: ohnehin nichts, solange er nicht danach sucht.
#:
#: Zu kurz waere teurer als zu lang: Ein Hotspot, der bei jedem
#: Aussetzer aufgeht, taucht in der Netzwerkliste der halben
#: Nachbarschaft auf.
FRIST_OHNE_WLAN = 180.0


class Hotspotwache:
    """Entscheidet, wann der Einrichtungs-Hotspot auf- und zugeht.

    DAS GEWUENSCHTE VERHALTEN

    Der Anwender am 22.12.2026: *"solange die box nicht mit einem
    w-lan verbunden ist, sollte sie selbst einen hotspot oeffnen"* und
    *"sobald die box mit wlan verbunden ist, kann sie den hotspot
    wieder abschalten bis sie die verbindung zum w-lan wieder
    verliert."*

    Also ein Zustand, kein Einrichtungsschritt - und er gilt dauerhaft,
    nicht nur beim ersten Start.

    WARUM DIE ENTSCHEIDUNG HIER STEHT UND NICHT IM THREAD

    Eine Wache mit eigenem Takt laesst sich schlecht pruefen: Man
    muesste echte Zeit vergehen lassen oder Threads anhalten.
    ``beurteilen()`` bekommt Zustand und Uhrzeit uebergeben und gibt
    zurueck, was zu tun ist - damit sind alle Faelle in Millisekunden
    durchgespielt. Der Thread im Server tut danach nur noch, was hier
    entschieden wurde.
    """

    def __init__(self, frist: float = FRIST_OHNE_WLAN):
        self.frist = frist
        #: Wann das WLAN zuletzt gestanden hat. None = noch nie.
        self.zuletzt_verbunden: float | None = None
        #: Seit wann es weg ist. None = es steht gerade.
        self.weg_seit: float | None = None

    def beurteilen(self, verbunden: bool, hotspot_offen: bool,
                   jetzt: float) -> tuple[str, str]:
        """Was jetzt zu tun ist.

        Gibt (Handlung, Begruendung) zurueck; Handlung ist "auf",
        "zu" oder "" fuer nichts.
        """
        if verbunden:
            self.zuletzt_verbunden = jetzt
            self.weg_seit = None
            if hotspot_offen:
                return "zu", "WLAN steht wieder"
            return "", ""

        # Ab hier: kein WLAN.
        if self.weg_seit is None:
            self.weg_seit = jetzt

        if hotspot_offen:
            return "", "läuft schon"

        # NOCH NIE VERBUNDEN: sofort, ohne Frist.
        #
        # Eine frisch ausgelieferte Box hat kein Netz, auf das sie
        # warten koennte. Drei Minuten Schwarz vor dem ersten
        # QR-Code waeren drei Minuten, in denen der Anwender denkt,
        # das Geraet sei kaputt.
        if self.zuletzt_verbunden is None:
            return "auf", "noch nie verbunden"

        offen_seit = jetzt - self.weg_seit
        if offen_seit >= self.frist:
            return "auf", f"seit {int(offen_seit)} s kein WLAN"
        return "", f"wartet noch {int(self.frist - offen_seit)} s"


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
