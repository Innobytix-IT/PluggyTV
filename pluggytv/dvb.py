"""Antenne und Kabel: Tuner finden, Signal messen, Sender suchen.

PluggyTV spielt Internetstroeme. Dieses Modul bringt die zweite Quelle
dazu - DVB-T2 ueber die Antenne und DVB-C ueber das Kabel - und zwar so,
dass beide in derselben Senderliste landen und sich hinterher nicht mehr
unterscheiden lassen. Ein Sender ist bei uns nur {name, url, group,
tvg_id}; alles, was einem DVB-Dienst eine URL gibt, passt hinein.

Gearbeitet wird ueber die Werkzeuge aus dvb-tools (dvbv5-zap, dvbv5-scan)
statt ueber die Kernschnittstelle direkt. Das spart hunderte Zeilen
ioctl-Hantierung, und diese Programme sind seit Jahren im Einsatz.

**Warum hier so viel gemessen wird.** Beim ersten Aufbau am 20.10.2026
rastete der Tuner auf zwei Frequenzen ein - und fand trotzdem keinen
einzigen Sender. Der Grund stand in einer Zahl, die ein blosses
"eingerastet / nicht eingerastet" verschweigt:

    Lock (0x1f)   Signal= 60 %   C/N= 4,5 dB   UCB= 1.769.445

Deutsches DVB-T2 HD faehrt 256QAM und braucht etwa 17 bis 20 dB. Bei 4,5
hoert der Tuner jemanden sprechen und versteht kein Wort. Wer dem Anwender
nur "keine Sender gefunden" zeigt, laesst ihn das Geraet verdaechtigen
statt die Antenne - und bekommt den Anruf. Deshalb gibt signal_messen()
jede Frequenz mit Urteil zurueck, und der Einrichtungsassistent kann damit
beim Ausrichten der Antenne live mitlaufen.
"""

from __future__ import annotations

import dataclasses
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

#: Wie lange ein Abstimmversuch je Frequenz hoechstens dauern darf.
#: Sechs Sekunden reichen zum Einrasten; laenger zu warten verlaengert nur
#: den Suchlauf ueber 28 Frequenzen ins Unertraegliche.
# Wie lange auf einer Frequenz gemessen wird.
#
# Sechs Sekunden waren zu wenig, und zwar aus einem Grund, den man nur
# durch Hinsehen findet: dvbv5-zap schreibt seine Statuszeile nur etwa
# alle sieben Sekunden. In sechs Sekunden kommt oft nur EINE - und aus
# einer einzigen Zeile laesst sich weder der schlechteste Moment noch ein
# Blockverlust ablesen. Zwoelf Sekunden geben zwei bis drei Zeilen.
#
# Das verlangsamt den Suchlauf, und das ist der Preis. Ein Suchlauf laeuft
# einmal bei der Einrichtung; ein falsch bewerteter Sender aergert jeden
# Abend.
ABSTIMM_SEKUNDEN = 12
ABSTIMM_DECKEL = 25

#: Ab hier traegt deutsches DVB-T2 HD (256QAM) ein stabiles Bild.
CN_GUT = 17.0

#: Unkorrigierbare Bloecke je Sekunde, ab denen ein Sender unbrauchbar ist.
#: Darunter, aber ueber null, gibt es sichtbare Aussetzer - mehr nicht.
#: Am 24.10.2026 an derselben Antenne gemessen: 482 MHz verlor 0,6 Bloecke
#: je Sekunde (gelegentliches Stocken), 506 MHz 30 und 650 MHz 637 - das
#: letzte ist kein Fernsehbild mehr, sondern Rauschen mit Struktur.
UCB_GRENZE_JE_SEKUNDE = 1.0

#: Darunter rastet der Tuner zwar ein, liest aber keine Sendertabelle.
CN_GRENZE = 10.0

#: Ab welcher Paketfehlerrate das Bild aufbricht.
#:
#: Das C/N allein luegt. Am 24.10.2026 in Offenburg gemessen, TF1 auf
#: 506 MHz:
#:
#:     Lock (0x1f) Quality= Poor Signal= 63,44% C/N= 19,09dB
#:                 UCB= 658594  PER= 58,6x10^-3
#:
#: 19 dB sehen gut aus, und der Einrichtungsassistent urteilte denn auch
#: "gut - traegt ein stabiles Bild". Tatsaechlich waren 5,9 Prozent der
#: Pakete kaputt: ffmpeg fand nicht einmal einen vollstaendigen Bildkopf
#: ("non-existing PPS 0 referenced"), in zwanzig Sekunden entstand kein
#: einziges Segment, und am Fernseher blieb es grau.
#:
#: Nach der Fehlerkorrektur gehoert die Paketfehlerrate auf null. Alles
#: darueber bricht sichtbar auf - daher die Schwelle dicht am Nullpunkt.
PER_GRENZE = 0.001

#: Die deutschen DVB-T2-Kanaele. Oberhalb 694 MHz wurde das Band dem
#: Mobilfunk zugeschlagen; was darueber liegt, braucht niemand mehr zu
#: durchsuchen.
FREQUENZEN_T2 = [f * 1_000_000 for f in range(474, 698, 8)]

#: Kabel liegt dichter und beginnt tiefer, 8-MHz-Raster wie ueblich.
FREQUENZEN_C = [f * 1_000_000 for f in range(114, 450, 8)]

#: Was in der Senderliste als Gruppe erscheint.
GRUPPE = {"DVBT2": "Antenne", "DVBT": "Antenne", "DVBC/ANNEX_A": "Kabel"}

#: Welches Paket die fehlende Firmware bringt. Bewusst keine Datei im
#: Lieferumfang: ein Binaerbaustein in verkaufter Software ist eine
#: Lizenzfrage, ein nachinstalliertes Paket ist keine.
FIRMWARE_PAKETE = """Debian:  non-free-firmware in die Paketquellen aufnehmen, dann
         sudo apt install firmware-misc-nonfree
Ubuntu:  sudo apt install linux-firmware
Proxmox: bringt sie als pve-firmware bereits mit"""

#: Derselbe Text, aber mit der Erklaerung davor - fuer Stellen, die dem
#: Anwender erst sagen muessen, warum ihn das ueberhaupt betrifft.
FIRMWARE_HINWEIS = """Der Tuner wird erkannt, kann ohne diese Datei aber nicht abstimmen.
Der Suchlauf bliebe wortlos leer.

""" + FIRMWARE_PAKETE


def _komma(wert: float, stellen: int = 1) -> str:
    """Dezimalkomma statt Punkt.

    Die Hinweise aus diesem Modul landen unveraendert in der Oberflaeche.
    Ohne das stand dort "9.4 von 17 dB" direkt unter dem "9,4 dB" aus dem
    Fortschrittsbalken, der die Umwandlung selbst erledigt.
    """
    return f"{wert:.{stellen}f}".replace(".", ",")


@dataclasses.dataclass
class Tuner:
    """Ein gefundenes Empfangsteil."""

    adapter: int
    name: str
    systeme: list[str]

    @property
    def kann_t2(self) -> bool:
        return any("DVBT2" in s for s in self.systeme)

    @property
    def kann_kabel(self) -> bool:
        return any("DVBC" in s for s in self.systeme)


@dataclasses.dataclass
class Messwert:
    """Was auf einer Frequenz zu empfangen ist."""

    frequenz_hz: int
    eingerastet: bool
    signal_prozent: float | None = None
    cn_db: float | None = None
    #: Paketfehlerrate NACH der Fehlerkorrektur, als Bruchteil
    #: (0,0586 = 5,86 %). Die ehrlichste Zahl von allen, siehe PER_GRENZE.
    per: float | None = None
    #: Unkorrigierbare Bloecke seit dem Einrasten.
    ucb: int | None = None
    #: Das Urteil, das dvbv5-zap selbst faellt: "Good", "Ok", "Poor".
    qualitaet: str | None = None
    #: Wie viele unkorrigierbare Bloecke WAEHREND der Messung dazukamen.
    #: Der absolute UCB-Stand sagt nichts - er laeuft seit dem Einrasten
    #: weiter. Der Zuwachs sagt alles: jeder Block ist ein Loch im Bild.
    ucb_zuwachs: int | None = None
    #: Das BESTE C/N der Messung. Getrennt vom schlechtesten, weil zwei
    #: verschiedene Fragen daran haengen: ob es sich lohnt, hier nach
    #: Sendern zu suchen (dafuer zaehlt der beste Moment), und wie gut
    #: der Empfang ist (dafuer der schlechteste).
    cn_db_hoch: float | None = None
    #: Wie viele Statuszeilen die Messung umfasste - nur zur Einordnung.
    proben: int | None = None
    #: Wie lange gemessen wurde, in Sekunden.
    sekunden: float | None = None

    @property
    def ucb_je_sekunde(self) -> float | None:
        """Verlorene Bloecke je Sekunde, oder None ohne Messdauer.

        Gerechnet wird ueber die Uhr, nicht ueber die Zahl der
        Statuszeilen. Der Unterschied ist kein Feinschliff: dvbv5-zap
        schrieb am 24.10.2026 in zwoelf Sekunden genau VIER Zeilen. Wer
        durch die Zeilen teilt, vervierfacht jede Rate - und erklaert
        einen brauchbaren Sender fuer unbrauchbar.
        """
        if self.ucb_zuwachs is None or not self.sekunden:
            return None
        return self.ucb_zuwachs / self.sekunden

    @property
    def mhz(self) -> int:
        return round(self.frequenz_hz / 1_000_000)

    @property
    def urteil(self) -> str:
        """Ein Satz, den man einem Anwender zeigen kann."""
        if not self.eingerastet:
            return "nichts empfangen"
        # Stoerung schlaegt gutes C/N. Wer hier nur aufs C/N sieht,
        # schickt den Anwender mit einem "gut" vor einen grauen Schirm.
        if self.per is not None and self.per > PER_GRENZE:
            return "gestoert - Signal da, Daten unbrauchbar"
        # Auch wenn PER noch null meldet: sagt das Werkzeug selbst "Poor",
        # taugt der Empfang nicht.
        if (self.qualitaet or "").lower() == "poor":
            return "gestoert - Signal da, Daten unbrauchbar"
        # UCB waechst nur, wenn Bloecke verloren gingen, die keine
        # Fehlerkorrektur mehr retten konnte. Jeder einzelne ist ein
        # sichtbarer Aussetzer - und anders als PER laesst sich das nicht
        # durch eine guenstige Stichprobe wegmitteln.
        rate = self.ucb_je_sekunde
        if rate is not None and rate >= UCB_GRENZE_JE_SEKUNDE:
            return "gestoert - Signal da, Daten unbrauchbar"
        if self.cn_db is None:
            return "eingerastet, Guete unbekannt"
        if self.cn_db >= CN_GUT:
            # Ein paar verlorene Bloecke reichen nicht fuer "unbrauchbar",
            # aber sie verbieten ein "stabil": man sieht sie.
            if rate:
                return "grenzwertig - Aussetzer moeglich"
            return "gut - traegt ein stabiles Bild"
        if self.cn_db >= CN_GRENZE:
            return "grenzwertig - Aussetzer moeglich"
        return "zu schwach - Antenne hoeher oder ans Fenster"

    @property
    def kurz(self) -> str:
        """Dasselbe Urteil in einem Wort.

        Der Fortschrittsbalken ist 22 Pixel hoch und steht auf einem
        Fernseher, den man aus drei Metern ansieht. Ein Satz wie
        "grenzwertig - Aussetzer moeglich" wird dort zu einem grauen
        Strich. Waehrend des Durchlaufs zaehlt ohnehin nur, ob die Zahl
        steigt oder faellt - die Begruendung kann am Ende stehen.
        """
        if not self.eingerastet:
            return "nichts"
        if self.cn_db is None:
            return "unbekannt"
        if self.cn_db >= CN_GUT:
            return "gut"
        if self.cn_db >= CN_GRENZE:
            return "grenzwertig"
        return "zu schwach"

    @property
    def taugt(self) -> bool:
        """Lohnt es sich, auf dieser Frequenz nach Sendern zu suchen?

        Bewusst der BESTE gemessene Wert, nicht der schlechteste. Das ist
        kein Widerspruch zum Urteil, sondern die Trennung zweier Fragen:
        hier geht es darum, ob ueberhaupt etwas da ist, das sich
        auslesen laesst - das Urteil sagt danach, wie gut es ankommt.

        Waeren beide an denselben Wert gebunden, wuerde die ehrlichere
        Bewertung vom 24.10.2026 Sender KOSTEN: ein einziger Einbruch
        unter 10 dB haette einen Multiplex verworfen, der sonst tadellos
        traegt, und der Anwender saehe die Sender darauf nie wieder.
        """
        bestes = self.cn_db_hoch if self.cn_db_hoch is not None else self.cn_db
        return self.eingerastet and (bestes or 0) >= CN_GRENZE


def werkzeuge_da() -> tuple[bool, str]:
    """Sind dvbv5-zap und dvbv5-scan vorhanden?"""
    fehlend = [w for w in ("dvbv5-zap", "dvbv5-scan") if not shutil.which(w)]
    if fehlend:
        return False, ("Es fehlt: " + ", ".join(fehlend)
                       + "  -  sudo apt install dvb-tools")
    return True, ""


def tuner_finden() -> list[Tuner]:
    """Alle angeschlossenen Empfangsteile auflisten."""
    gefunden: list[Tuner] = []
    wurzel = Path("/dev/dvb")
    if not wurzel.is_dir():
        return gefunden

    for eintrag in sorted(wurzel.glob("adapter*")):
        try:
            nummer = int(eintrag.name.removeprefix("adapter"))
        except ValueError:
            continue
        name, systeme = _frontend_befragen(nummer)
        gefunden.append(Tuner(adapter=nummer, name=name, systeme=systeme))
    return gefunden


def _frontend_befragen(adapter: int) -> tuple[str, list[str]]:
    """Namen und Uebertragungsverfahren aus dvb-fe-tool lesen."""
    if not shutil.which("dvb-fe-tool"):
        return f"Adapter {adapter}", []
    try:
        lauf = subprocess.run(["dvb-fe-tool", "-a", str(adapter)],
                              capture_output=True, text=True, timeout=15)
    except (subprocess.SubprocessError, OSError) as exc:
        log.debug("dvb-fe-tool nicht ansprechbar: %s", exc)
        return f"Adapter {adapter}", []

    text = (lauf.stdout or "") + (lauf.stderr or "")
    name = f"Adapter {adapter}"
    treffer = re.search(r"Device (.+?) \(", text)
    if treffer:
        name = treffer.group(1).strip()
    systeme = re.findall(r"\b(DVBT2?|DVBC/ANNEX_[AC]|DVBS2?|ATSC)\b", text)
    return name, sorted(set(systeme))


def firmware_fehlt() -> str:
    """Welche Firmware der Treiber vergeblich angefordert hat.

    Der Treiber laedt sie nicht beim Anstecken, sondern beim ersten
    Abstimmen - deshalb sieht beim blossen Einstecken alles gut aus und
    der Suchlauf scheitert spaeter wortlos. Gelesen wird deshalb das
    Kernprotokoll, nicht der Geraetezustand.

    Gibt den Dateinamen zurueck, oder "" wenn nichts fehlt.
    """
    try:
        lauf = subprocess.run(["dmesg"], capture_output=True, text=True,
                              timeout=15)
    except (subprocess.SubprocessError, OSError, PermissionError):
        return ""   # ohne Protokoll keine Aussage - lieber schweigen
    for zeile in reversed((lauf.stdout or "").splitlines()):
        treffer = re.search(r"Direct firmware load for (\S+) failed", zeile)
        if treffer and "dvb" in treffer.group(1):
            return treffer.group(1)
    return ""


def _kanaldatei(frequenz_hz: int, system: str,
                bandbreite: int = 8_000_000) -> str:
    return ("[x]\n"
            f"\tDELIVERY_SYSTEM = {system}\n"
            f"\tFREQUENCY = {frequenz_hz}\n"
            f"\tBANDWIDTH_HZ = {bandbreite}\n"
            "\tINVERSION = AUTO\n")


def signal_messen(frequenzen: list[int], system: str = "DVBT2",
                  adapter: int = 0, on_progress=None) -> list[Messwert]:
    """Jede Frequenz anstimmen und Guete zurueckgeben.

    Das ist der Einrichtungsassistent in seiner nuetzlichsten Form: Wer
    die Antenne ausrichtet und dabei zusieht, wie C/N von 8 auf 17 steigt,
    findet die richtige Stelle in Minuten statt in Stunden.
    """
    ergebnis: list[Messwert] = []
    with tempfile.TemporaryDirectory(prefix="pluggytv-dvb-") as ordner:
        datei = Path(ordner) / "kanal.conf"
        for nr, frequenz in enumerate(frequenzen, 1):
            datei.write_text(_kanaldatei(frequenz, system), encoding="utf-8")
            wert = _eine_frequenz(datei, adapter, frequenz)
            ergebnis.append(wert)
            if on_progress:
                on_progress(wert, nr, len(frequenzen))
    return ergebnis


def _eine_frequenz(datei: Path, adapter: int, frequenz: int) -> Messwert:
    try:
        lauf = subprocess.run(
            ["dvbv5-zap", "-a", str(adapter), "-f", "0", "-c", str(datei),
             "-t", str(ABSTIMM_SEKUNDEN), "-o", "/dev/null", "x"],
            capture_output=True, text=True, timeout=ABSTIMM_DECKEL)
    except subprocess.TimeoutExpired:
        return Messwert(frequenz, False)
    except (subprocess.SubprocessError, OSError) as exc:
        log.debug("dvbv5-zap auf %d Hz: %s", frequenz, exc)
        return Messwert(frequenz, False)

    return messwert_aus_text(frequenz,
                             (lauf.stdout or "") + (lauf.stderr or ""),
                             float(ABSTIMM_SEKUNDEN))


def messwert_aus_text(frequenz: int, text: str,
                      sekunden: float | None = None) -> Messwert:
    """Die Statuszeilen von dvbv5-zap zu einem Urteil verdichten.

    ``sekunden`` ist die Dauer der Messung. Ohne sie laesst sich der
    Blockverlust nicht in eine Rate umrechnen, und das Urteil stuetzt
    sich nur auf Paketfehlerrate und C/N.

    Getrennt vom Abstimmvorgang, damit sich das Urteil pruefen laesst,
    ohne eine Antenne zu brauchen - siehe tests/test_signalurteil.py.
    """
    if "Lock" not in text:
        return Messwert(frequenz, False)

    # Nur eingerastete Statuszeilen auswerten.
    #
    # dvbv5-zap schreibt schon waehrend des Abstimmens Zeilen, und die
    # Zahlen darin sind Unsinn. Weil hier der SCHLECHTESTE Wert zaehlt,
    # greift sich die Auswertung sonst genau diesen Unsinn: am 24.10.2026
    # bekam 690 MHz im ersten Lauf "C/N 2.0 dB - zu schwach" und im
    # zweiten "20.5 dB - gut", bei unveraenderter Antenne. Der Unterschied
    # war keine Schwankung der Luft, sondern eine Zeile aus der
    # Abstimmphase.
    text = "\n".join(z for z in text.splitlines() if "Lock" in z)
    # PER kommt in ZWEI Formen: "PER= 0" bei sauberem Empfang und
    # "PER= 58.6x10^-3" bei Stoerungen. Der erste Versuch am 24.10.2026
    # verlangte die Zehnerpotenz - und schrieb dazu noch einen doppelten
    # Rueckstrich ins Muster, womit es ueberhaupt nichts mehr fand. Die
    # Potenz ist jetzt optional, der Rueckstrich einfach.
    #
    # Genommen wird der SCHLECHTESTE Wert, nicht der letzte. Am
    # 24.10.2026 hat mich das einen halben Tag gekostet: 506 MHz bekam
    # das Urteil "gut - traegt ein stabiles Bild", weil die letzte
    # Statuszeile zufaellig PER= 0 meldete. Im laufenden Betrieb
    # schwankte dieselbe Frequenz zwischen 0 und 109x10^-3 - jedes
    # zehnte Paket unrettbar, der Fernseher blieb grau. Eine Stichprobe
    # am Ende sagt nichts ueber eine Leitung, die zwischendurch
    # einbricht; und gerade der Einbruch ist das, was der Anwender sieht.
    per = None
    werte = []
    for mantisse, potenz in re.findall(
            r"PER= *([0-9.]+)(?:x10\^(-?[0-9]+))?", text):
        try:
            werte.append(float(mantisse) * (10 ** int(potenz) if potenz else 1))
        except ValueError:
            continue
    if werte:
        per = max(werte)

    # Das Urteil, das dvbv5-zap selbst faellt. Steht in jeder Statuszeile
    # und war am 24.10.2026 ehrlicher als jede Einzelzahl: waehrend des
    # laufenden Stroms "Quality= Poor" bei 19 dB C/N. Auch hier zaehlt
    # der schlechteste Moment - ein "Good" am Ende wiegt kein "Poor"
    # dazwischen auf.
    rang = {"poor": 0, "ok": 1, "good": 2}
    gueten = re.findall(r"Quality= *(\w+)", text)
    schlechteste = (min(gueten, key=lambda g: rang.get(g.lower(), 1))
                    if gueten else None)

    # Nur echte Zuwaechse zaehlen.
    #
    # UCB laeuft nicht monoton: beim Neuabstimmen faengt der Zaehler wieder
    # von vorn an. Am 24.10.2026 stand er in einer Sitzung bei 743515 und
    # kurz darauf, nach einem neuen Abstimmvorgang, bei 491. Wer schlicht
    # "letzter minus erster" rechnet, zieht dann Werte aus zwei
    # verschiedenen Zaehlungen voneinander ab und bekommt Unsinn - mal
    # negativ, mal gewaltig. Ein Ruecksprung heisst nicht "Fehler
    # rueckgaengig gemacht", er heisst "neue Zaehlung": er zaehlt als null.
    stand = [int(z) for z in re.findall(r"UCB= *([0-9]+)", text)]
    zuwachs = (sum(max(0, b - a) for a, b in zip(stand, stand[1:]))
               if len(stand) >= 2 else None)
    return Messwert(frequenz, True,
                    _kleinste_zahl(text, r"Signal= *([0-9.]+)%"),
                    _kleinste_zahl(text, r"C/N= *([0-9.]+)dB"),
                    per,
                    stand[-1] if stand else None,
                    schlechteste,
                    zuwachs,
                    _groesste_zahl(text, r"C/N= *([0-9.]+)dB"),
                    len(stand) or None,
                    sekunden)


def _groesste_zahl(text: str, muster: str) -> float | None:
    """Der beste Messwert aus allen Statuszeilen."""
    zahlen = [float(z) for z in re.findall(muster, text)]
    return max(zahlen) if zahlen else None


def _kleinste_zahl(text: str, muster: str) -> float | None:
    """Der schlechteste Messwert aus allen Statuszeilen.

    Fuer C/N: ein Mittelwert oder der letzte Wert verschweigt genau den
    Einbruch, den der Zuschauer als Klotzbildung sieht.
    """
    zahlen = [float(z) for z in re.findall(muster, text)]
    return min(zahlen) if zahlen else None


def _letzte_zahl(text: str, muster: str) -> float | None:
    """Den zuletzt gemeldeten Wert nehmen.

    dvbv5-zap gibt waehrend des Einrastens mehrfach aus, und die ersten
    Zeilen stammen aus der Einschwingphase: dort steht regelmaessig
    "C/N= 2.00dB", auch wenn es am Ende 10 werden. Der letzte Wert ist
    der belastbare. Gemessen am 20.10.2026 auf 594 MHz: 2,00 - 2,00 -
    4,51 - 7,96 - 10,06 dB im selben Durchgang.
    """
    treffer = re.findall(muster, text)
    if not treffer:
        return None
    try:
        return float(treffer[-1])
    except ValueError:
        return None


def suchlauf(system: str = "DVBT2", frequenzen: list[int] | None = None,
             adapter: int = 0, on_progress=None,
             conf_ziel: Path | None = None) -> tuple[list[dict], str]:
    """Sender suchen und als Eintraege fuer die Senderliste zurueckgeben.

    Erst wird gemessen, dann gesucht. Das ist kein Umweg, sondern spart
    Zeit: ein Suchlauf ueber 28 Frequenzen dauert viele Minuten, ein
    Messdurchgang zwei. Frequenzen, auf denen nichts einrastet, muss
    niemand durchsuchen - und wenn ueberhaupt keine taugt, bekommt der
    Anwender sofort eine brauchbare Auskunft statt nach zehn Minuten ein
    leeres Ergebnis.

    Liefert (sender, hinweis). Der Hinweis ist leer, wenn alles glatt
    lief, und sonst ein Satz, den man dem Anwender zeigen kann.
    """
    gut, meldung = werkzeuge_da()
    if not gut:
        return [], meldung

    if frequenzen is None:
        frequenzen = FREQUENZEN_C if "DVBC" in system else FREQUENZEN_T2

    messwerte = signal_messen(frequenzen, system, adapter, on_progress)
    brauchbar = [m for m in messwerte if m.taugt]
    schwach = [m for m in messwerte if m.eingerastet and not m.taugt]

    if not brauchbar:
        if schwach:
            bester = max(schwach, key=lambda m: m.cn_db or 0)
            # Erste Zeile kurz, Begruendung darunter: die erste landet im
            # Fortschrittsbalken am Fernseher, und der ist 22 Pixel hoch.
            return [], (
                f"""Signal zu schwach: {_komma(bester.cn_db)} von {CN_GUT:.0f} dB
Auf {bester.mhz} MHz ist etwas zu empfangen, aber zu verrauscht. Antenne hoeher stellen, ans Fenster, oder eine verstaerkte verwenden.""")
        fehlt = firmware_fehlt()
        if fehlt:
            return [], (f"Der Treiber vermisst die Datei {fehlt}.\n"
                        f"{FIRMWARE_PAKETE}")
        return [], """Keine Frequenz liefert Empfang
Ist die Antenne angeschlossen? Und gibt es am Ort ueberhaupt DVB-Empfang?"""

    sender = _durchsuchen([m.frequenz_hz for m in brauchbar], system, adapter,
                          conf_ziel)
    if not sender:
        return [], """Sendertabelle nicht lesbar
Signal ist da, reicht aber nicht zum Entziffern. Das deutet auf zu schwachen oder gestoerten Empfang hin."""
    return sender, ""


def _durchsuchen(frequenzen: list[int], system: str, adapter: int,
                 conf_ziel: Path | None = None) -> list[dict]:
    """dvbv5-scan auf den tragfaehigen Frequenzen laufen lassen.

    Das Ergebnis wird nicht nur gelesen, sondern bei Bedarf behalten: in
    der Kanaldatei stehen Frequenz und Dienstkennung jedes Senders, und
    ohne sie kann spaeter niemand abstimmen. tuner.py liest genau diese
    Datei wieder ein.
    """
    gruppe = GRUPPE.get(system, "Antenne")
    with tempfile.TemporaryDirectory(prefix="pluggytv-scan-") as ordner:
        eingabe = Path(ordner) / "start.conf"
        ausgabe = Path(ordner) / "sender.conf"
        eingabe.write_text("".join(_kanaldatei(f, system) for f in frequenzen),
                           encoding="utf-8")
        try:
            subprocess.run(["dvbv5-scan", "-a", str(adapter), "-T", "3",
                            "-o", str(ausgabe), str(eingabe)],
                           capture_output=True, text=True, timeout=600)
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("Suchlauf fehlgeschlagen: %s", exc)
            return []
        if not ausgabe.exists():
            return []
        if conf_ziel is not None:
            conf_ziel.parent.mkdir(parents=True, exist_ok=True)
            conf_ziel.write_bytes(ausgabe.read_bytes())
        return _ergebnis_lesen(ausgabe, gruppe)


def _ergebnis_lesen(datei: Path, gruppe: str) -> list[dict]:
    """Die von dvbv5-scan geschriebene Kanaldatei in Sender uebersetzen.

    Die URL zeigt auf uns selbst: /dvb/<kennung>/index.m3u8 liefert den
    Strom spaeter umgepackt als HLS aus. Damit sieht ein Antennensender in
    der Senderliste genauso aus wie ein Internetstrom - und Portal,
    Programmzeitschrift und Aufnahme merken keinen Unterschied. Genau
    deshalb muss an diesen drei Stellen nichts geaendert werden.
    """
    sender: list[dict] = []
    gesehen: set[str] = set()
    for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
        roh = zeile.strip()
        if not (roh.startswith("[") and roh.endswith("]")):
            continue
        name = roh[1:-1].strip()
        if not name or name in gesehen:
            continue
        gesehen.add(name)
        sender.append({
            "name": name,
            "url": f"/dvb/{_kennung(name)}/index.m3u8",
            "group": gruppe,
            "tvg_id": "",
        })
    return sender


def _kennung(name: str) -> str:
    """Aus einem Sendernamen eine URL-taugliche Kennung machen."""
    sauber = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return sauber or "sender"
