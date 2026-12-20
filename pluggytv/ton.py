"""Den Systemton der Box an die Fernbedienung geben.

Der Anwender hat es so beschrieben: "man geht vor die Tuer zum Rauchen
oder an den Grill auf den Balkon und kann dann nicht nur bild sehen
sondern auf wunsch auch ton hoeren."

WARUM DER SYSTEMTON UND NICHT DER SENDESTROM
--------------------------------------------
Der naheliegende Weg waere, dem Handy dieselbe HLS-Liste zu geben, die
der Fernseher spielt. Er traegt aus drei Gruenden nicht, alle am
19.12.2026 geprueft:

  * Meistens gibt es sie gar nicht. Nur wenn der Entflechter laeuft,
    liegt auf der Box eine Playlist; ein progressiver Sender ohne
    Zeitversetzung geht unmittelbar vom Sendernetz in den Browser.
  * Bei Antennensendern ist es unmoeglich - die Adresse zeigt auf die
    Box, und der Tuner ist einer. Eine zweite Verbindung bekaeme
    "409 Sender belegt".
  * Netflix und Joyn fielen heraus; die laufen in einer Fremd-App.

Was aus dem HDMI-Ausgang kommt, kommt dagegen immer mit.

WARUM EIN STROM JE ZUHOERER
---------------------------
Gemessen auf dem S920: Abgreifen und Kodieren kosten **8 % eines Kerns**,
unabhaengig von der Bitrate - die Arbeit steckt im Abgreifen. Zwei
Zuhoerer sind also 16 %, und dafuer braucht es keinen gemeinsamen
Zwischenspeicher mit Verteilung. Ein ffmpeg je offener Verbindung ist
ein Dutzend Zeilen statt hundert, und er stirbt von selbst, wenn die
Verbindung schliesst - die Leerlaufwache des Entflechters braucht es
hier gar nicht.

Gedeckelt wird trotzdem: siehe HOECHSTENS.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading

log = logging.getLogger(__name__)

#: Mehr gleichzeitige Zuhoerer nimmt die Box nicht an.
#:
#: Drei waeren 24 % eines Kerns von zweien, neben Chrome und womoeglich
#: einer Entflechtung. Zwei ist die Zahl, die in jeder gemessenen Lage
#: noch Luft laesst.
HOECHSTENS = 2

#: Wie gross die Stuecke sind, die an den Browser gehen.
#:
#: Klein genug, dass der Ton zuegig anlaeuft; gross genug, dass nicht
#: jede Viertelsekunde ein Systemaufruf faellig wird.
BROCKEN = 4096

#: Die beiden Wege. Der Browser sagt selbst, welchen er kann - siehe
#: remote.js. Die Kennung ist zugleich der MIME-Typ der Antwort.
#:
#: Opus ist der kuerzere Weg: weniger Verzoegerung, weniger Bytes. iOS
#: Safari spielt ihn nicht, deshalb gibt es AAC daneben.
# 20 ms, in Mikrosekunden. So lang ist ein Opus-Rahmen ohnehin; kuerzer
# zu packen bringt nichts, laenger kostet genau diese Zeit an Verzug.
SEITE_US = "20000"

# Was PulseAudio am Stueck herausgibt, in Bytes. 48000 Hz, zwei Kanaele,
# zwei Bytes je Wert, 20 ms: 48000 * 2 * 2 * 0,02 = 3840.
HAEPPCHEN = "3840"

WEGE = {
    "opus": {
        # page_duration MUSS hier stehen. Ohne das sammelt der
        # Ogg-Packer eine volle SEKUNDE in eine Seite, bevor er sie
        # herausgibt - gemessen am 20.12.2026: Schuebe im Takt von
        # 1,03 s. Der Standardwert ist 1000000, und er ist fuer Dateien
        # gedacht, nicht fuer einen laufenden Strom.
        "args": ["-c:a", "libopus", "-b:a", "96k",
                 "-f", "ogg", "-page_duration", SEITE_US],
        "mime": "audio/ogg",
    },
    "aac": {
        # ADTS kennt keine Seiten; jeder Rahmen steht fuer sich und ist
        # rund 21 ms lang. Hier war nichts zu bremsen - gemessen floss
        # es gleichmaessig.
        "args": ["-c:a", "aac", "-b:a", "96k", "-f", "adts"],
        "mime": "audio/aac",
    },
}


def ffmpeg_pfad() -> str:
    return shutil.which("ffmpeg") or ""


def monitorquelle() -> str:
    """Die Mithoerquelle des Ausgangs, auf dem der Ton wirklich liegt.

    NICHT fest verdrahtet. Auf der Prototyp-Box heisst sie
    "alsa_output.pci-0000_00_01.1.hdmi-stereo.monitor", auf dem naechsten
    Geraet anders - und wer sie hier eintraegt, baut eine Box, die nur in
    diesem Wohnzimmer Ton hat.

    Gefragt wird nach dem Standardausgang; seine Mithoerquelle heisst
    immer so wie er, mit ".monitor" dahinter. Das gilt fuer PulseAudio
    wie fuer PipeWire.
    """
    if not shutil.which("pactl"):
        return ""
    try:
        aus = subprocess.run(["pactl", "info"], capture_output=True,
                             text=True, timeout=10, errors="replace").stdout
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("pactl nicht ansprechbar: %s", exc)
        return ""
    for zeile in aus.splitlines():
        if zeile.startswith("Default Sink:"):
            return zeile.split(":", 1)[1].strip() + ".monitor"
    return ""


def verfuegbar() -> tuple[bool, str]:
    """Kann diese Box ueberhaupt Ton geben? Mit Begruendung, nicht nur ja/nein."""
    if not ffmpeg_pfad():
        return False, "ffmpeg fehlt"
    if not monitorquelle():
        return False, "keine Mithoerquelle - laeuft PulseAudio?"
    return True, ""


class Tonstrom:
    """Zaehlt die offenen Verbindungen und deckelt sie."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._offen = 0

    @property
    def zuhoerer(self) -> int:
        with self._lock:
            return self._offen

    def status(self) -> dict:
        ok, grund = verfuegbar()
        return {
            "moeglich": ok,
            "grund": grund,
            "zuhoerer": self.zuhoerer,
            "hoechstens": HOECHSTENS,
            "wege": sorted(WEGE),
        }

    def _anmelden(self) -> bool:
        with self._lock:
            if self._offen >= HOECHSTENS:
                return False
            self._offen += 1
            return True

    def _abmelden(self) -> None:
        with self._lock:
            self._offen = max(0, self._offen - 1)

    def stuecke(self, weg: str):
        """Laufender Tongeber. Gibt Brocken aus, bis die Verbindung geht.

        Aufzurufen als Flask-Generator. Der ffmpeg gehoert dieser einen
        Verbindung: schliesst sie, raeumt das finally ihn weg.
        """
        angaben = WEGE.get(weg)
        if angaben is None:
            return
        quelle = monitorquelle()
        pfad = ffmpeg_pfad()
        if not quelle or not pfad:
            log.warning("Ton nicht moeglich: %s", verfuegbar()[1])
            return
        if not self._anmelden():
            log.info("Ton abgelehnt: schon %d Zuhoerer", HOECHSTENS)
            return

        # Drei Dinge gegen den Verzug, von vorn nach hinten:
        #   fragment_size  wie viel PulseAudio sammelt, bevor es etwas
        #                  herausrueckt (ohne Angabe: deutlich mehr)
        #   nobuffer       ffmpeg soll nichts zurueckhalten
        #   flush_packets  jedes Paket sofort hinausschreiben, statt auf
        #                  einen vollen Schreibpuffer zu warten
        befehl = [pfad, "-nostdin", "-hide_banner", "-loglevel", "error",
                  "-fflags", "nobuffer", "-flags", "low_delay",
                  "-f", "pulse", "-fragment_size", HAEPPCHEN,
                  "-i", quelle, "-ac", "2",
                  "-flush_packets", "1",
                  *angaben["args"], "-"]
        prozess = None
        try:
            prozess = subprocess.Popen(befehl, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL)
            log.info("Ton an die Fernbedienung: %s (PID %d, %d Zuhoerer)",
                     weg, prozess.pid, self.zuhoerer)
            while True:
                # read() wartet, BIS die volle Menge da ist - bei
                # 96 kbit/s sind 4096 Bytes ein Drittel einer Sekunde
                # Verzug, den ich selbst eingebaut haette. read1()
                # gibt heraus, was gerade da ist.
                brocken = prozess.stdout.read1(BROCKEN)
                if not brocken:
                    break
                yield brocken
        except (OSError, ValueError) as exc:
            log.warning("Tonstrom abgebrochen: %s", exc)
        finally:
            # Erst beenden, dann einsammeln. Ohne das kill blieb ein
            # ffmpeg stehen, sobald der Browser die Verbindung fallen
            # liess, ohne sie zu schliessen - und griff weiter die
            # Tonkarte ab.
            if prozess is not None:
                try:
                    prozess.kill()
                    prozess.wait(timeout=5)
                except (OSError, subprocess.SubprocessError):
                    pass
                if prozess.stdout:
                    try:
                        prozess.stdout.close()
                    except OSError:
                        pass
            self._abmelden()
            log.info("Ton beendet (%d Zuhoerer uebrig)", self.zuhoerer)


#: Einer fuer die ganze Anwendung, wie beim Entflechter.
DER = Tonstrom()
