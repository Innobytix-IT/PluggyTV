"""Den Tuner teilen: abstimmen, umpacken, ausliefern.

Waehrend dvb.py Sender *findet*, bringt dieses Modul sie zum Spielen. Zwei
Dinge liegen dazwischen, und beide sind nicht offensichtlich.

**Der Browser kann kein MPEG-TS.** Das Portal spielt HLS ueber hls.js; ein
Tuner liefert einen Transportstrom. Dazwischen packt ffmpeg um - mit
"-c copy", also ohne neu zu kodieren, genau wie der Rekorder es tut. Das
kostet kaum Rechenzeit: gemessen blieben auf der Fernsehbox beim reinen
Fernsehen 45 Prozent Prozessor uebrig.

**Und es gibt nur ein Empfangsteil.** Daraus folgt alles Weitere:

  * Sender DESSELBEN Multiplexes laufen gleichzeitig - ein Abstimmvorgang
    liefert den ganzen Strom, aus dem mehrere Dienste geschnitten werden.
  * Sender eines ANDEREN Multiplexes verlangen ein Umstimmen, und das
    beendet alles Laufende.
  * Eine Aufnahme hat Vorrang vor einem Umschaltwunsch. Wer aufzeichnet
    und dabei die Frequenz verliert, hat eine halbe Datei.

Deshalb verwaltet eine einzige Stelle den Tuner und beantwortet jede
Anfrage mit "geht" oder mit einem Satz, der erklaert warum nicht. Lieber
eine klare Absage als ein schwarzes Bild.

**Warum dvbv5-zap und nicht ffmpeg allein:** ffmpeg kann nicht abstimmen.
Es liest einen fertigen Strom. Das Abstimmen samt Dienstauswahl erledigt
dvbv5-zap anhand der Datei, die der Suchlauf geschrieben hat - dieselbe
Datei, in der auch die Frequenzen stehen.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import re
import shutil
import signal
import io
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

#: So lange nach dem letzten Segmentabruf laeuft ein Strom weiter, bevor
#: er den Tuner freigibt. Grosszuegig genug, dass ein kurzes Stocken der
#: Leitung nicht gleich die Wiedergabe abwuergt, und knapp genug, dass ein
#: vergessener Browser den Tuner nicht stundenlang blockiert.
LEERLAUF_SEKUNDEN = 45

#: Laenge eines HLS-Segments. Kuerzer heisst schneller am Bild nach dem
#: Umschalten, aber mehr Dateien je Minute. Zwei Sekunden ist der Wert,
#: den auch die oeffentlich-rechtlichen Streams verwenden.
SEGMENT_SEKUNDEN = 2

#: So viele Segmente stehen in der Abspielliste. Sechs ergeben zwoelf
#: Sekunden Rueckschau - genug, dass ein Abspieler nicht leerlaeuft.
SEGMENTE_IN_LISTE = 6

#: So lange darf das Abstimmen dauern, bevor wir aufgeben.
ABSTIMM_DECKEL = 25


#: Die Grafikeinheit, die das Umwandeln uebernimmt.
GRAFIK = Path("/dev/dri/renderD128")

#: Datenrate des umgewandelten Bildes. Vier Megabit tragen 1080p
#: sauber; mehr lohnt nicht, weil die Vorlage aus der Luft selten
#: besser ist.
BILDRATE = "4M"


def grafik_da() -> bool:
    """Steht eine Grafikeinheit zum Umwandeln bereit?"""
    try:
        return GRAFIK.exists()
    except OSError:
        return False


#: Das allererste Segment eines frisch angeworfenen Stroms - unabhaengig
#: von der Dateiendung, denn die haengt am Segmenttyp. Siehe
#: liste_ohne_vorlauf.
VORLAUF = "s00000."

#: Die Endungen, die ein Segment tragen kann. ".ts" beim blossen
#: Durchreichen, ".m4s" beim Umwandeln.
SEGMENTENDUNGEN = (".ts", ".m4s")


def ist_segment(zeile: str) -> bool:
    """Nennt diese Zeile eine Segmentdatei?"""
    roh = zeile.strip()
    return bool(roh) and not roh.startswith("#") \
        and roh.endswith(SEGMENTENDUNGEN)


def ist_vorlauf(zeile: str) -> bool:
    return zeile.strip().startswith(VORLAUF)


def liste_ohne_vorlauf(text: str) -> str:
    """Das allererste Segment aus der Abspielliste nehmen.

    ffmpeg faengt an zu schreiben, sobald Daten kommen - also mitten in
    einer Bildgruppe. Das erste Segment beginnt deshalb NICHT mit einem
    Schluesselbild, und ohne eines kann kein Dekodierer anfangen.

    Am 24.10.2026 an TF1 gemessen: s00000.ts war 1,2 MB gross, und
    ffprobe fand darin kein einziges dekodierbares Bild. s00001.ts
    dagegen begann mit "1,I" - einem Schluesselbild. Im Mitschnitt des
    Browsers sah man die Folge davon: hls.js holte s00000 und s00001,
    verwarf beide, holte sie wieder, viermal - und gab auf. Auf dem
    Fernseher stand derweil ein grauer Schirm mit Ladekreis.

    Ab dem zweiten Segment splittet ffmpeg nur noch an Schluesselbildern,
    dort ist also nichts zu tun. Der Preis sind rund zwei Sekunden Bild
    beim Umschalten - die bemerkt niemand, der ohnehin auf den Tuner
    wartet.

    Faellt der Vorlauf irgendwann aus dem rollenden Fenster, findet diese
    Funktion ihn nicht mehr und laesst die Liste unveraendert.
    """
    zeilen = text.splitlines()
    try:
        stelle = next(i for i, z in enumerate(zeilen)
                      if ist_segment(z) and ist_vorlauf(z))
    except StopIteration:
        return text

    anfang = stelle - 1 if (stelle and
                            zeilen[stelle - 1].startswith("#EXTINF")) else stelle
    del zeilen[anfang:stelle + 1]

    # Die laufende Nummer muss mitwandern, sonst haelt der Abspieler das
    # erste ausgelieferte Segment fuer das geloeschte und rechnet mit
    # einer Luecke.
    for i, z in enumerate(zeilen):
        if z.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            try:
                nummer = int(z.split(":", 1)[1])
            except ValueError:
                break
            zeilen[i] = "#EXT-X-MEDIA-SEQUENCE:%d" % (nummer + 1)
            break

    return "\n".join(zeilen) + "\n"


def liste_tragfaehig(liste: Path) -> bool:
    """Nennt diese Abspielliste schon ein BRAUCHBARES Segment?

    Die Kopfzeilen allein genuegen nicht: ein Abspieler braucht einen
    #EXTINF-Eintrag, sonst hat er nichts zu holen.

    Und der Vorlauf zaehlt nicht mit. Er steht zwar in der Liste, taugt
    aber nicht zum Anfangen - er hat kein Schluesselbild. Wer ihn
    mitzaehlt, liefert eine Liste aus, die nur ein unbrauchbares Segment
    nennt, und der Abspieler gibt nach vier Versuchen auf.
    """
    try:
        text = liste.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return any(ist_segment(z) and not ist_vorlauf(z)
               for z in text.splitlines())


def kennung(name: str) -> str:
    """Aus einem Sendernamen eine URL-taugliche Kennung machen.

    Muss mit dvb._kennung uebereinstimmen - die Senderliste wird dort
    geschrieben und hier wieder aufgeloest.
    """
    sauber = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return sauber or "sender"


@dataclasses.dataclass(frozen=True)
class DvbSender:
    """Ein Sender, wie ihn der Suchlauf hinterlassen hat."""

    kennung: str
    name: str
    frequenz_hz: int

    @property
    def mhz(self) -> int:
        return round(self.frequenz_hz / 1_000_000)


def sender_laden(datei: Path) -> list[DvbSender]:
    """Die Kanaldatei des Suchlaufs lesen.

    dvbv5-scan schreibt je Sender einen Abschnitt in eckigen Klammern und
    darunter die Parameter. Uns interessieren Name und Frequenz: der Name,
    weil dvbv5-zap den Sender daran erkennt, und die Frequenz, weil sich
    daran entscheidet, welche Sender gleichzeitig laufen koennen.
    """
    if not datei.exists():
        return []

    sender: list[DvbSender] = []
    gesehen: set[str] = set()
    doppelt = 0

    def merken(roher_name: str, frequenz: int) -> None:
        """Den ersten Eintrag je Name gelten lassen.

        Die Datei kann denselben Sender mehrfach nennen: dvbv5-scan
        findet einen Dienst ueber mehrere Transponder, und im Grenzgebiet
        kommen zwei Suchlaeufe zusammen - DVB-T2 und DVB-T. Am 24.10.2026
        standen die franzoesischen Sender dreifach darin, 78 Abschnitte
        fuer 39 Sender.

        Das ist nicht harmlos: dvbv5-zap sucht sich bei mehreren
        gleichnamigen Abschnitten einen aus, und der kann auf einer
        Frequenz liegen, die hier gar nichts traegt. Der Zuschauer sieht
        dann grau, und niemand weiss warum.
        """
        nonlocal doppelt
        schluessel = kennung(roher_name)
        if schluessel in gesehen:
            doppelt += 1
            return
        gesehen.add(schluessel)
        sender.append(DvbSender(schluessel, roher_name, frequenz))

    name = ""
    frequenz = 0
    for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
        roh = zeile.strip()
        if roh.startswith("[") and roh.endswith("]"):
            if name and frequenz:
                merken(name, frequenz)
            name = roh[1:-1].strip()
            frequenz = 0
            continue
        treffer = re.match(r"FREQUENCY\s*=\s*(\d+)", roh)
        if treffer:
            frequenz = int(treffer.group(1))
    if name and frequenz:
        merken(name, frequenz)

    if doppelt:
        log.info("Kanaldatei: %d doppelte Eintraege uebergangen, %d Sender "
                 "bleiben", doppelt, len(sender))
    return sender


class _Strom:
    """Ein laufendes Gespann aus dvbv5-zap und ffmpeg.

    dvbv5-zap stimmt ab und schiebt den Transportstrom in eine Rohrleitung,
    ffmpeg packt ihn ohne Neukodierung nach HLS. Beide Prozesse haengen
    aneinander wie in einer Shell-Pipeline - das spart eine benannte
    Rohrdatei samt ihrer Aufraeumerei.
    """

    def __init__(self, sender: DvbSender, conf: Path, ordner: Path,
                 adapter: int) -> None:
        self.sender = sender
        self.ordner = ordner
        self._conf = conf
        self._adapter = adapter
        self._zap: subprocess.Popen | None = None
        self._ffmpeg: subprocess.Popen | None = None
        #: Wohin dvbv5-zap und ffmpeg ihre Fehler schreiben.
        #:
        #: NEBEN den Arbeitsordner, nicht hinein: die Segment-Route liefert
        #: jede Datei aus, die dort liegt.
        self._fehlerdatei = ordner.parent / (ordner.name + ".fehler.log")
        self._fehlerziel = None
        self.beruehrt = time.monotonic()

    # --- Leben und Sterben --------------------------------------------------

    def starten(self) -> str:
        """Anwerfen. Leerer Rueckgabewert heisst: laeuft."""
        self.ordner.mkdir(parents=True, exist_ok=True)
        for alt in self.ordner.glob("*"):
            alt.unlink(missing_ok=True)

        # Beide Prozesse schreiben ihre Fehler in DIESELBE Datei.
        #
        # Vorher ging beides nach /dev/null. Am 24.10.2026 brach der Strom
        # von "ONE HD" zweimal nach 15 bis 25 Sekunden ab, und im Protokoll
        # stand nur "unerwartet beendet" - kein Wort darueber, woran. Das
        # ist derselbe Fehler, der am selben Tag schon beim Recorder eine
        # Diagnose gekostet hat: wer die Fehlerausgabe wegwirft, sucht
        # hinterher im Dunkeln.
        #
        # Gemeinsame Datei mit Absicht: die beiden haengen in einer
        # Rohrleitung, und ihre Meldungen gehoeren in der Reihenfolge
        # gelesen, in der sie entstanden sind.
        try:
            self._fehlerziel = io.open(self._fehlerdatei, "wb")
        except OSError:
            self._fehlerziel = None
        fehler_hin = self._fehlerziel or subprocess.DEVNULL

        try:
            self._zap = subprocess.Popen(
                # Kleines -p, nicht grosses -P. Der Unterschied ist der
                # ganze Multiplex gegen einen Sender:
                #
                #   -P, --all-pids   don't filter any pids
                #   -p, --pat        add pat and pmt to TS recording
                #
                # Mit -P lief am 24.10.2026 das komplette Buendel durch die
                # Leitung. ffmpeg sah ueber zwanzig Spuren, darunter eine
                # ohne brauchbare Tonparameter, und brach beim Dateikopf ab:
                # "sample rate not set ... Error initializing output stream
                # 0:20". Schlimmer noch waere der stille Fall gewesen - die
                # erste Bildspur im Buendel muss nicht die des gewaehlten
                # Senders sein.
                #
                # -p filtert auf den Dienst und legt PAT und PMT bei, damit
                # ffmpeg die Programmstruktur ueberhaupt lesen kann.
                ["dvbv5-zap", "-a", str(self._adapter), "-c", str(self._conf),
                 "-o", "-", "-p", self.sender.name],
                stdout=subprocess.PIPE, stderr=fehler_hin)
        except (OSError, subprocess.SubprocessError) as exc:
            return f"Abstimmen nicht moeglich: {exc}"

        try:
            # Entflechten und neu kodieren - in der Grafikeinheit.
            #
            # Durchreichen mit -c:v copy ging nicht. Franzoesisches
            # TNT HD sendet 1080i25, also im Zeilensprungverfahren
            # (ffprobe: field_order=tt, r_frame_rate=50/1), und Chromes
            # H.264-Dekodierer kann Halbbilder nicht. Am 24.10.2026 im
            # Browser mitgeschnitten, nachdem alles andere sauber war:
            #
            #   Spuren: video=avc1.640028, audio=mp4a.40.5
            #   gepuffert sn=94, sn=95
            #   PIPELINE_ERROR_DECODE: Failed to send video packet
            #
            # Der Anwender sah dazu zwei gepufferte Segmente lang ein
            # Bild - "es ist ein kurzes Bild zu sehen" - und dann nichts.
            #
            # Software scheidet aus. Auf dieser Box gemessen:
            #
            #   x264 veryfast + yadif   speed=0.40x   9,3 B/s
            #   VAAPI, Hardware         speed=1.84x    43 B/s
            #
            # 0,4-fach heisst: der Rueckstand waechst mit jeder
            # Sekunde, da hilft auch kein Puffer. 1,84-fach traegt mit
            # 84 Prozent Luft.
            #
            # deinterlace_vaapi mit auto=1 fasst nur an, was wirklich
            # als Halbbild markiert ist - ein progressiver Sender geht
            # unveraendert durch den Filter.
            #
            # Ohne Grafikeinheit bleibt es beim Durchreichen. Das
            # liefert dann zwar kein Bild im Browser, aber einen
            # Strom, den Aufnahme und ffmpeg weiterhin verstehen -
            # besser als gar nichts zu starten.
            if grafik_da():
                vorne = ["-hwaccel", "vaapi",
                         "-hwaccel_device", str(GRAFIK),
                         "-hwaccel_output_format", "vaapi"]
                bild = ["-vf", "deinterlace_vaapi=auto=1",
                        "-c:v", "h264_vaapi", "-b:v", BILDRATE,
                        "-g", str(SEGMENT_SEKUNDEN * 25)]
            else:
                log.warning("Keine Grafikeinheit (%s) - Bild wird nur "
                            "durchgereicht", GRAFIK)
                vorne = []
                bild = ["-c:v", "copy"]

            # Beim Umwandeln fragmentiertes MP4, beim Durchreichen
            # Transportstrom.
            #
            # Der Grund sind die Bildparameter (SPS/PPS). Im
            # Transportstrom muss sie JEDES Segment selbst mitbringen,
            # sonst kann ein Abspieler dort nicht einsteigen. Beim
            # blossen Durchreichen liefert der Sender sie laufend mit -
            # kein Problem. Ein Kodierer schreibt sie dagegen nur einmal
            # an den Anfang des Stroms, und dann steht in jedem Segment
            # danach:
            #
            #   profile=unknown  width=0  height=0  level=-99
            #
            # hls.js meldete dazu "Found no media in msn 5" und baute gar
            # keine Videospur auf. "-bsf:v dump_extra" half nicht.
            #
            # Fragmentiertes MP4 loest das an der Wurzel: die Parameter
            # stehen EINMAL in init.mp4, und die Abspielliste verweist
            # mit #EXT-X-MAP darauf. Gemessen: init.mp4 plus ein Segment
            # ergeben zusammen h264 High 1920x1080 progressive.
            if grafik_da():
                behaelter = ["-hls_segment_type", "fmp4",
                             "-hls_fmp4_init_filename", "init.mp4"]
                segmentname = "s%05d.m4s"
            else:
                behaelter = []
                segmentname = "s%05d.ts"

            self._ffmpeg = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error",
                 *vorne,
                 "-fflags", "+genpts", "-i", "pipe:0",
                 # Nur Bild und Ton uebernehmen - keine Untertitel, keine
                 # Datenspuren.
                 #
                 # Ohne diese Zeile stirbt der Strom, BEVOR ein einziges
                 # Bild fliesst. Ein deutscher DVB-T2-Multiplex fuehrt
                 # Untertitel mit; ffmpeg versucht sie beim Umpacken als
                 # WebVTT in die HLS-Ausgabe zu schreiben und scheitert am
                 # Dateikopf. Am 24.10.2026 aufgezeichnet:
                 #
                 #   [webvtt] Exactly one WebVTT stream is needed.
                 #   Could not write header for output file #0
                 #   (incorrect codec parameters ?): Invalid argument
                 #   Error initializing output stream 0:2
                 #
                 # Das betrifft jeden Sender mit Untertiteln, auch bei
                 # bestem Empfang - und erklaert, warum die DVB-Wiedergabe
                 # nie abgenommen werden konnte.
                 #
                 # Nur die ERSTE Tonspur - 0:a:0, nicht 0:a.
                 #
                 # Hier stand zuerst "alle Tonspuren, Mehrsprachigkeit ist
                 # bei Antennenfernsehen die Regel". Die Messung vom
                 # 24.10.2026 hat das widerlegt: TF1 fuehrt drei
                 # E-AC-3-Spuren mit, und eine davon liefert nichts
                 # Dekodierbares. ffmpeg bleibt daran haengen, und die
                 # ganze Ausgabe steht - in 42 Sekunden entstand kein
                 # einziges Segment. Drei Varianten gegeneinander gemessen:
                 #
                 #   alle Tonspuren   ->  0 Segmente
                 #   nur die erste    ->  7 Segmente
                 #
                 # Eine Sprache, die laeuft, ist besser als drei, die
                 # stehen. Mehrsprachigkeit braucht eine Spurauswahl, die
                 # defekte Spuren ueberspringt - das ist eigene Arbeit und
                 # gehoert nicht in diese Zeile.
                 "-map", "0:v:0", "-map", "0:a:0", "-sn", "-dn",
                 # Bild durchreichen, Ton neu kodieren - dieselbe
                 # Entscheidung wie im Recorder, aus einem zweiten Grund.
                 #
                 # DVB liefert den Ton als "aac_latm", also AAC in
                 # LATM-Rahmen. Das ist im Transportstrom ueblich, im
                 # Browser aber unspielbar: HLS erwartet ADTS. Am
                 # 24.10.2026 an einem echten Segment nachgemessen:
                 #
                 #   codec_name=hevc      1920x1080
                 #   codec_name=aac_latm  48000 Hz
                 #
                 # Neu kodiert liegt eine feste, spielbare Form vor - und
                 # jeder Wechsel der Tonkonfiguration mitten im Programm
                 # wird dabei eingeebnet, was im Recorder schon einmal eine
                 # ganze Aufnahme gekostet hat.
                 #
                 # Beim BILD bleibt es bei "copy": neu zu kodieren waere auf
                 # dieser Hardware unbezahlbar. Sendet der Multiplex HEVC,
                 # braucht die Box eine Grafik, die HEVC dekodiert.
                 *bild,
                 "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                 "-f", "hls",
                 "-hls_time", str(SEGMENT_SEKUNDEN),
                 "-hls_list_size", str(SEGMENTE_IN_LISTE),
                 *behaelter,
                 "-hls_flags", "delete_segments+append_list+omit_endlist",
                 "-hls_segment_filename", str(self.ordner / segmentname),
                 str(self.ordner / "index.m3u8")],
                stdin=self._zap.stdout, stdout=subprocess.DEVNULL,
                stderr=fehler_hin)
        except (OSError, subprocess.SubprocessError) as exc:
            self.stoppen()
            return f"Umpacken nicht moeglich: {exc}"

        # Das eigene Ende der Rohrleitung schliessen, sonst merkt ffmpeg
        # nie, dass dvbv5-zap aufgehoert hat.
        if self._zap.stdout is not None:
            self._zap.stdout.close()

        log.info("DVB-Strom laeuft: %s auf %d MHz",
                 self.sender.name, self.sender.mhz)
        return ""

    def fehlertext(self, zeilen: int = 4) -> str:
        """Die letzten Worte von dvbv5-zap und ffmpeg.

        Wird gelesen, BEVOR stoppen() aufraeumt - danach ist die Datei
        weg. Ein Strom, der von selbst endet, hat fast immer hier
        hinterlassen, warum.
        """
        try:
            roh = self._fehlerdatei.read_text(encoding="utf-8",
                                              errors="replace")
        except OSError:
            return ""
        zeilenliste = [z.strip() for z in roh.splitlines() if z.strip()]
        return " | ".join(zeilenliste[-zeilen:])

    def stoppen(self) -> None:
        for prozess in (self._ffmpeg, self._zap):
            if prozess is None or prozess.poll() is not None:
                continue
            prozess.terminate()
            try:
                prozess.wait(timeout=5)
            except subprocess.TimeoutExpired:
                prozess.kill()
        self._ffmpeg = self._zap = None
        if self._fehlerziel is not None:
            try:
                self._fehlerziel.close()
            except OSError:
                pass
            self._fehlerziel = None
        self._fehlerdatei.unlink(missing_ok=True)
        shutil.rmtree(self.ordner, ignore_errors=True)
        log.info("DVB-Strom beendet: %s", self.sender.name)

    def lebt(self) -> bool:
        return (self._zap is not None and self._zap.poll() is None
                and self._ffmpeg is not None and self._ffmpeg.poll() is None)

    def bereit(self) -> bool:
        """Liegt schon eine *tragfaehige* Abspielliste vor?

        Nicht blosses Vorhandensein - das war ein Fehler, der vier
        Fehlersuchen gekostet hat. ffmpeg schreibt die Kopfzeilen der
        Liste, sobald der Muxer anlaeuft, lange vor dem ersten Segment.
        Gemessen bei TF1: 8,8 s nach dem Anfordern kam eine Liste von
        122 Byte - fuenf Kopfzeilen, kein einziger Eintrag. hls.js findet
        darin nichts zum Holen, gibt mit "level empty" auf und zeigt
        grau, waehrend die Segmente eine Sekunde spaeter tatsaechlich im
        Ordner lagen. Weil niemand ein Segment abholte, hielt die Wache
        den Strom fuer unbeachtet und beendete ihn nach 50 s.

        Darum zaehlt erst ein fertiges Segment als bereit.
        """
        return liste_tragfaehig(self.ordner / "index.m3u8")

    def leerlauf(self) -> float:
        return time.monotonic() - self.beruehrt


class Tunerverwaltung:
    """Die einzige Stelle, die den Tuner anfasst.

    **Ein Sender gleichzeitig.** Das ist eine bewusste Einschraenkung der
    ersten Fassung, keine Eigenschaft der Hardware: Sender desselben
    Multiplexes koennten sich einen Abstimmvorgang teilen, dafuer muesste
    aber ein Prozess den ganzen Strom halten und mehrere ffmpeg daraus
    schneiden. Das ist machbar und lohnt sich, sobald jemand zwei
    Antennensender gleichzeitig braucht - heute braucht das niemand: am
    Fernseher laeuft einer, und das Handy zeigt die Senderliste.

    Was dagegen sofort noetig ist, ist eine ehrliche Absage. Wer
    umschalten will, waehrend eine Aufnahme laeuft, bekommt einen Satz,
    der das erklaert - nicht ein schwarzes Bild und eine halbe Datei.
    """

    def __init__(self, conf_datei: Path, arbeitsordner: Path,
                 adapter: int = 0) -> None:
        self._conf = conf_datei
        self._ordner = arbeitsordner
        self._adapter = adapter
        self._sperre = threading.RLock()
        self._strom: _Strom | None = None
        self._aufnahme_laeuft = False
        #: Fragt nach, ob auf diesen Sender gerade aufgenommen wird.
        #: Gesetzt vom Server. Ohne sie gilt die gemeldete Fassung.
        self.aufnahme_prueferin = None
        self._wache: threading.Thread | None = None
        self._sender: list[DvbSender] = []
        self.neu_laden()
        self.verwaiste_loesen()

    def verwaiste_loesen(self) -> int:
        """Prozesse beenden, die den Tuner aus einem frueheren Lauf halten.

        Stirbt das Portal hart - Absturz, Stromausfall, ein Neustart, der
        nur den Python-Prozess trifft -, laufen dvbv5-zap und ffmpeg
        weiter. Sie halten das Empfangsteil geoeffnet, und ab da scheitert
        jedes Abstimmen an "Device or resource busy". Am 24.10.2026 hat
        das einen Suchlauf des Anwenders lautlos ins Leere laufen lassen:
        auf jeder Frequenz war das Geraet belegt, gefunden wurde nichts,
        und im Protokoll stand kein Wort darueber. Auf einem verkauften
        Geraet waere der Tuner damit bis zum naechsten Neustart tot.

        **Erkannt wird nicht am Namen, sondern am offenen Geraet.** Ein
        Prozess, der eine Datei unter /dev/dvb/adapter<N>/ offen hat,
        haelt den Tuner - das ist nicht zu verwechseln. Nach Namen zu
        suchen waere gefaehrlich: dieselbe Zeichenkette steht auch in
        Kommandozeilen, die nur zufaellig danach aussehen, und hat in
        diesem Projekt schon einmal die falsche Sitzung erwischt.

        Nur eigene Prozesse: was einem anderen Benutzer gehoert, geht uns
        nichts an, und ohne Rechte daran scheitert es ohnehin.
        """
        gefunden = self._halter_suchen()
        if not gefunden:
            return 0

        for pid, name in gefunden:
            log.warning("Verwaister Tunerprozess %s (PID %d) haelt "
                        "Adapter %d - wird beendet", name, pid, self._adapter)
            try:
                os.kill(pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError) as exc:
                log.debug("SIGTERM an %d: %s", pid, exc)

        # Kurz Zeit zum geordneten Aufhoeren, dann hart.
        ende = time.monotonic() + 5.0
        while time.monotonic() < ende and self._halter_suchen():
            time.sleep(0.25)
        for pid, name in self._halter_suchen():
            log.warning("%s (PID %d) reagiert nicht - SIGKILL", name, pid)
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError) as exc:
                log.debug("SIGKILL an %d: %s", pid, exc)
        return len(gefunden)

    def _halter_suchen(self) -> list[tuple[int, str]]:
        """Eigene Prozesse, die eine Datei dieses Adapters offen haben."""
        wurzel = Path("/proc")
        if not wurzel.is_dir():
            return []                       # kein Linux - nichts zu tun
        gesucht = "/dev/dvb/adapter%d/" % self._adapter
        eigen = os.getuid() if hasattr(os, "getuid") else None
        ich = os.getpid()
        halter: list[tuple[int, str]] = []

        for eintrag in wurzel.iterdir():
            if not eintrag.name.isdigit():
                continue
            pid = int(eintrag.name)
            if pid == ich:
                continue
            try:
                if eigen is not None and eintrag.stat().st_uid != eigen:
                    continue
                offen = list((eintrag / "fd").iterdir())
            except OSError:
                continue                    # schon weg oder nicht einsehbar
            for fd in offen:
                try:
                    ziel = os.readlink(fd)
                except OSError:
                    continue
                if ziel.startswith(gesucht):
                    try:
                        name = (eintrag / "comm").read_text().strip()
                    except OSError:
                        name = "?"
                    halter.append((pid, name))
                    break
        return halter

    # --- Senderliste --------------------------------------------------------

    def neu_laden(self) -> int:
        """Die Kanaldatei des letzten Suchlaufs einlesen."""
        with self._sperre:
            self._sender = sender_laden(self._conf)
            return len(self._sender)

    @property
    def sender(self) -> list[DvbSender]:
        with self._sperre:
            return list(self._sender)

    def finden(self, kennung_gesucht: str) -> DvbSender | None:
        with self._sperre:
            for s in self._sender:
                if s.kennung == kennung_gesucht:
                    return s
        return None

    # --- Den Tuner vergeben -------------------------------------------------

    def anfordern(self, kennung_gesucht: str) -> tuple[Path | None, str]:
        """Einen Sender anfordern.

        Liefert (ordner, grund). Ist der Ordner None, steht in grund ein
        Satz fuer den Anwender.
        """
        with self._sperre:
            gesucht = self.finden(kennung_gesucht)
            if gesucht is None:
                return None, ("Diesen Sender kennt der Tuner nicht. Wurde "
                              "der Suchlauf schon durchgefuehrt?")

            if self._strom is not None and self._strom.lebt():
                if self._strom.sender.kennung == kennung_gesucht:
                    self._strom.beruehrt = time.monotonic()
                    return self._strom.ordner, ""
                if self._nimmt_auf(self._strom.sender.kennung):
                    return None, (
                        f"Der Tuner nimmt gerade {self._strom.sender.name} "
                        f"auf. Umschalten wuerde die Aufnahme abbrechen.")
                self._strom.stoppen()
                self._strom = None

            strom = _Strom(gesucht, self._conf,
                           self._ordner / gesucht.kennung, self._adapter)
            fehler = strom.starten()
            if fehler:
                return None, fehler
            self._strom = strom
            self._wache_starten()
            return strom.ordner, ""

    def ordner_von(self, kennung_gesucht: str) -> tuple[Path | None, str]:
        """Wo die Segmente dieses Senders liegen - wenn er gerade laeuft.

        Getrennt von anfordern(), weil ein Segmentabruf den Tuner niemals
        umstimmen darf. Wer ein Segment holt, dessen Sender nicht mehr
        laeuft, bekommt eine Absage - nicht einen Umschaltvorgang, der
        einem anderen Zuschauer das Bild wegnimmt.
        """
        with self._sperre:
            if (self._strom is not None and self._strom.lebt()
                    and self._strom.sender.kennung == kennung_gesucht):
                return self._strom.ordner, ""
            return None, "Dieser Sender laeuft gerade nicht."

    def beruehren(self, kennung_gesucht: str) -> None:
        """Merken, dass gerade jemand zusieht."""
        with self._sperre:
            if self._strom is not None and self._strom.sender.kennung == kennung_gesucht:
                self._strom.beruehrt = time.monotonic()

    def _nimmt_auf(self, kennung: str) -> bool:
        """Laeuft auf diesem Sender gerade eine Aufnahme?

        Gefragt wird beim Rekorder, nicht in einem gemerkten Schalter.
        Der Unterschied zaehlt, wenn eine Aufnahme ungewoehnlich endet:
        ein gemerkter Schalter bliebe stehen und wuerde den Tuner fuer
        immer festhalten. Eine Frage kann nicht veralten.
        """
        if self.aufnahme_prueferin is None:
            return self._aufnahme_laeuft
        try:
            return bool(self.aufnahme_prueferin(kennung))
        except Exception as exc:          # nie den Tuner daran haengen
            log.debug("Aufnahmefrage fehlgeschlagen: %s", exc)
            return False

    def aufnahme_melden(self, laeuft: bool) -> None:
        """Dem Tuner sagen, dass aufgezeichnet wird.

        Solange das gesetzt ist, verweigert anfordern() das Umschalten auf
        einen anderen Sender. Eine abgebrochene Aufnahme aergert laenger
        als ein nicht erfuellter Umschaltwunsch.
        """
        with self._sperre:
            self._aufnahme_laeuft = laeuft

    def freigeben(self) -> None:
        with self._sperre:
            if self._strom is not None:
                self._strom.stoppen()
                self._strom = None

    def status(self) -> dict:
        with self._sperre:
            laeuft = self._strom is not None and self._strom.lebt()
            return {
                "sender_bekannt": len(self._sender),
                "laeuft": laeuft,
                "aktueller_sender": self._strom.sender.name if laeuft else "",
                "frequenz_mhz": self._strom.sender.mhz if laeuft else 0,
                # Gefragt, nicht gemerkt. Seit die Wache nachfragt,
                # steht _aufnahme_laeuft immer auf False - die
                # Auskunft meldete also stets "keine Aufnahme". Und
                # genau an dieser Zahl haengt der Satz, den der
                # Zuschauer beim Umschaltversuch zu sehen bekommt.
                "aufnahme": bool(
                    laeuft and self._nimmt_auf(self._strom.sender.kennung)),
                "leerlauf_s": round(self._strom.leerlauf(), 1) if laeuft else 0,
            }

    # --- Leerlauf abraeumen -------------------------------------------------

    def _wache_starten(self) -> None:
        if self._wache is not None and self._wache.is_alive():
            return
        self._wache = threading.Thread(target=self._wache_laufen,
                                       name="dvb-wache", daemon=True)
        self._wache.start()

    def _wache_laufen(self) -> None:
        """Einen Strom beenden, den niemand mehr abholt.

        Ohne das haelt ein vergessener Browserreiter den Tuner stundenlang
        besetzt - und die naechste Aufnahme scheitert an etwas, das
        niemand mehr ansieht.
        """
        while True:
            time.sleep(5)
            with self._sperre:
                strom = self._strom
                if strom is None:
                    return
                if not strom.lebt():
                    # Erst lesen, dann stoppen: stoppen() raeumt die
                    # Fehlerdatei weg.
                    grund = strom.fehlertext()
                    log.warning("DVB-Strom %s ist unerwartet beendet%s",
                                strom.sender.name,
                                (" - " + grund) if grund
                                else " (keine Fehlerausgabe)")
                    strom.stoppen()
                    self._strom = None
                    return
                if self._nimmt_auf(strom.sender.kennung):
                    continue
                if strom.leerlauf() > LEERLAUF_SEKUNDEN:
                    log.info("DVB-Strom %s seit %.0f s unbeachtet - beendet",
                             strom.sender.name, strom.leerlauf())
                    strom.stoppen()
                    self._strom = None
                    return
