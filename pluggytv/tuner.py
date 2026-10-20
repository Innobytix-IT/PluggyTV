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
import re
import shutil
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
    name = ""
    frequenz = 0
    for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
        roh = zeile.strip()
        if roh.startswith("[") and roh.endswith("]"):
            if name and frequenz:
                sender.append(DvbSender(kennung(name), name, frequenz))
            name = roh[1:-1].strip()
            frequenz = 0
            continue
        treffer = re.match(r"FREQUENCY\s*=\s*(\d+)", roh)
        if treffer:
            frequenz = int(treffer.group(1))
    if name and frequenz:
        sender.append(DvbSender(kennung(name), name, frequenz))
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
        self.beruehrt = time.monotonic()

    # --- Leben und Sterben --------------------------------------------------

    def starten(self) -> str:
        """Anwerfen. Leerer Rueckgabewert heisst: laeuft."""
        self.ordner.mkdir(parents=True, exist_ok=True)
        for alt in self.ordner.glob("*"):
            alt.unlink(missing_ok=True)

        try:
            self._zap = subprocess.Popen(
                ["dvbv5-zap", "-a", str(self._adapter), "-c", str(self._conf),
                 "-o", "-", "-P", self.sender.name],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            return f"Abstimmen nicht moeglich: {exc}"

        try:
            self._ffmpeg = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error",
                 "-fflags", "+genpts", "-i", "pipe:0",
                 "-c", "copy",
                 "-f", "hls",
                 "-hls_time", str(SEGMENT_SEKUNDEN),
                 "-hls_list_size", str(SEGMENTE_IN_LISTE),
                 "-hls_flags", "delete_segments+append_list+omit_endlist",
                 "-hls_segment_filename", str(self.ordner / "s%05d.ts"),
                 str(self.ordner / "index.m3u8")],
                stdin=self._zap.stdout, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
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
        shutil.rmtree(self.ordner, ignore_errors=True)
        log.info("DVB-Strom beendet: %s", self.sender.name)

    def lebt(self) -> bool:
        return (self._zap is not None and self._zap.poll() is None
                and self._ffmpeg is not None and self._ffmpeg.poll() is None)

    def bereit(self) -> bool:
        """Liegt schon eine Abspielliste vor?

        Zwischen Anwerfen und erstem Segment vergehen einige Sekunden:
        der Tuner muss einrasten, dann sammelt ffmpeg zwei Sekunden Bild.
        Vorher darf das Portal die Liste nicht abholen, sonst bekommt es
        eine leere Datei und gibt auf.
        """
        liste = self.ordner / "index.m3u8"
        return liste.exists() and liste.stat().st_size > 0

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
        self._wache: threading.Thread | None = None
        self._sender: list[DvbSender] = []
        self.neu_laden()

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
                if self._aufnahme_laeuft:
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
                "aufnahme": self._aufnahme_laeuft,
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
                    log.warning("DVB-Strom %s ist unerwartet beendet",
                                strom.sender.name)
                    strom.stoppen()
                    self._strom = None
                    return
                if self._aufnahme_laeuft:
                    continue
                if strom.leerlauf() > LEERLAUF_SEKUNDEN:
                    log.info("DVB-Strom %s seit %.0f s unbeachtet - beendet",
                             strom.sender.name, strom.leerlauf())
                    strom.stoppen()
                    self._strom = None
                    return
