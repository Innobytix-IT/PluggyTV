"""Aufnahme: Sendungen mitschneiden, sofort oder nach Programm.

Aufgenommen wird mit ffmpeg und **ohne Neukodierung** (`-c copy`). Gemessen
an ARD Das Erste: 20 Sekunden in 20,5 Sekunden, 7,3 MB, 1920x1080 h264 mit
AAC - also rund 1,3 GB je Stunde und praktisch keine Rechenlast. Neu zu
kodieren waere hier Unsinn: es kostete ein Vielfaches an Rechenzeit und
brächte nur Verlust.

**Warum ffmpeg und nicht selbst gebaut.** Einen HLS-Strom mitzuschneiden
heisst: Spurliste zyklisch neu holen, Segmente in der richtigen Reihenfolge
sammeln, Werbeeinschuebe und Diskontinuitaeten verkraften, den Zeitstempel
fortschreiben und am Ende einen gueltigen Container schreiben. Das ist genau
das, was ffmpeg seit zwanzig Jahren tut. Es selbst zu schreiben hiesse, es
schlechter zu schreiben.

**Drei Arten von Aufnahme**, und sie unterscheiden sich nur am Ende:

* *geplant* - aus der Programmuebersicht: Sender, Beginn, Ende. Startet von
  selbst, auch wenn niemand davorsitzt, und hoert von selbst wieder auf.
* *bis zum Sendungsende* - die Sendung laeuft schon. Dann faengt die
  Aufnahme sofort an und endet trotzdem mit der Sendung: der Anfang fehlt,
  das Ende sitzt.
* *frei* - laeuft, bis jemand sie beendet. Fuer alles, was im Programm nicht
  steht, und fuer Sendungen, die sich erfahrungsgemaess verspaeten.

Die mittlere Art fehlte bis zum 23.10.2026, und das kostete einen Film. Die
Oberflaeche verwarf bei einer laufenden Sendung Anfang UND Ende - der Anfang
war ja vorbei - und schickte nur den Sendernamen. Daraus wurde eine freie
Aufnahme, die lief, bis jemand sie von Hand beendete.

**Wodurch eine Aufnahme aufhoert**, in dieser Reihenfolge:

1. ``-t``, die Spielzeit. Der Normalfall, und der sauberste: ffmpeg schreibt
   selbst zu Ende.
2. Die Uhr an der Wand (``UEBERZIEHEN_SEKUNDEN``). Noetig, weil ``-t`` die
   SPIELZEIT begrenzt: steht der Strom still, vergeht in der Aufnahme keine
   Zeit mehr, und ``-t`` greift nie.
3. Die Stillstandswache (``STILLSTAND_SEKUNDEN``). Waechst die Datei nicht
   mehr, liefert der Sender nichts mehr - dann ist die Aufnahme tot, egal
   was die Liste behauptet.
4. Jemand drueckt Stopp (``stoppen``). Dann wird gedraengt, nicht gebeten:
   erst ``q``, dann Signale, siehe ``STUFEN``.

Geplante Aufnahmen ueberleben einen Neustart des Servers, weil sie in einer
Datei liegen und nicht nur im Arbeitsspeicher. Ein Aufnahmewunsch, der beim
Neustart verschwindet, ist schlimmer als keiner - man verlaesst sich darauf.

**Vor- und Nachlauf** sind Absicht: Sendungen fangen selten auf die Sekunde
an, und das Ende verschiebt sich noch oefter. Lieber zwei Minuten zu frueh
und fuenf zu spaet als die letzten Minuten des Films zu verpassen.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)

#: Wie oft nachgesehen wird, ob eine geplante Aufnahme faellig ist.
TAKT_SEKUNDEN = 15.0

#: Vorlauf und Nachlauf in Minuten.
VORLAUF_MIN = 2
NACHLAUF_MIN = 5

#: Wie lange die Datei nicht wachsen darf, bevor die Aufnahme als tot gilt.
#:
#: Das ist die Lehre aus dem 22.10.2026: "Die Bruecke am Kwai" lief acht
#: Stunden und 38 Minuten als "laeuft" in der Liste - der Sender hatte nach
#: 61 Minuten aufgehoert zu liefern, und niemand merkte es. ffmpeg wartete
#: stumm weiter, die Datei wuchs nicht mehr, die Anzeige log.
#:
#: Zwei Minuten sind lang genug, dass eine Stoerung sie nicht ausloest - das
#: Umschalten von Kabel auf WLAN dauert rund zehn Sekunden - und kurz genug,
#: dass niemand mehr einen Abend lang auf eine tote Aufnahme vertraut.
STILLSTAND_SEKUNDEN = 120.0

#: Wieviel eine Aufnahme ihr Ende nach der UHR ueberziehen darf.
#:
#: "-t" begrenzt die SPIELZEIT, nicht die Uhrzeit. Steht der Strom still,
#: vergeht in ihm keine Zeit, und ein gesetztes Ende greift nie. Deshalb
#: zaehlt zusaetzlich die Wanduhr mit.
UEBERZIEHEN_SEKUNDEN = 90.0

#: Zeichen, die in Dateinamen nichts verloren haben.
_VERBOTEN = '<>:"/\\|?*'

#: Wie eine laufende Aufnahme beendet wird - Stufe fuer Stufe.
#:
#: (Name fuers Protokoll, Wartefrist in Sekunden, Signal oder None)
#:
#: "q" erreicht ffmpeg nur, wenn es seine Standardeingabe auch liest, und
#: das tut es nicht, waehrend es auf Daten aus dem Netz wartet. Ein Signal
#: kommt auch dann an - es bricht den haengenden Systemaufruf ab. SIGINT
#: behandelt ffmpeg wie ein "q": es schreibt den Index noch zu Ende.
#:
#: Unter Windows gibt es kein brauchbares SIGINT fuer einen fremden Prozess;
#: dort bleibt nach dem "q" nur das harte Beenden, dafuer mit laengerer
#: Frist.
STUFEN = ((("q", 8.0, None), ("Beenden", 5.0, signal.SIGTERM))
          if os.name == "nt" else
          (("q", 5.0, None), ("SIGINT", 8.0, signal.SIGINT),
           ("SIGTERM", 5.0, signal.SIGTERM)))

STATUS_GEPLANT = "geplant"
STATUS_LAEUFT = "laeuft"
STATUS_FERTIG = "fertig"
STATUS_FEHLER = "fehler"
STATUS_ABGEBROCHEN = "abgebrochen"


def ffmpeg_pfad() -> str:
    """Wo ffmpeg liegt - oder leer, wenn es fehlt."""
    return shutil.which("ffmpeg") or ""


def _pruefen(datei) -> tuple[bool, float]:
    """Laesst sich die Aufnahme oeffnen, und wie lang ist sie?

    Ein kurzer Blick mit ffprobe - er kostet Millisekunden und ist der
    Unterschied zwischen "fertig" und einer Behauptung.
    """
    pfad = shutil.which("ffprobe")
    if not pfad or datei is None or not datei.exists():
        return False, 0.0
    try:
        aus = subprocess.run(
            [pfad, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(datei)],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False, 0.0
    if aus.returncode != 0:
        return False, 0.0
    try:
        return True, float((aus.stdout or "0").strip() or 0)
    except ValueError:
        return True, 0.0


def _umpacken(datei) -> bool:
    """Fragmentiertes MP4 in ein gewoehnliches mit Index vorn verwandeln.

    Ohne Neukodierung - es werden nur die Kaesten umsortiert. Geht es schief,
    bleibt die Aufnahme wie sie war: zaeh abzuspielen, aber vollstaendig. Eine
    Aufnahme zu verlieren, weil das Aufraeumen misslang, waere der schlechteste
    aller Ausgaenge.
    """
    return _neu_schreiben(datei, ["-c", "copy"],
                          "umgepackt - Index steht jetzt vorn")


def _neu_schreiben(datei, wandlung: list[str], was: str) -> bool:
    """Die Datei neu schreiben - und nur bei Erfolg ersetzen.

    Der gemeinsame Kern von Umpacken und Tonrichten. Geschrieben wird
    immer erst daneben; die Aufnahme wird nur ersetzt, wenn die neue
    Datei sich auch oeffnen laesst. Eine Aufnahme zu verlieren, weil das
    Aufraeumen misslang, waere der schlechteste aller Ausgaenge.
    """
    pfad = ffmpeg_pfad()
    if not pfad or datei is None or not datei.exists():
        return False

    zwischen = datei.with_suffix(".neu.mp4")
    try:
        ergebnis = subprocess.run(
            [pfad, "-hide_banner", "-loglevel", "error", "-i", str(datei)]
            + wandlung + ["-movflags", "+faststart", "-y", str(zwischen)],
            capture_output=True, timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("%s nicht moeglich (%s) - Aufnahme bleibt, wie sie war",
                    was, type(exc).__name__)
        zwischen.unlink(missing_ok=True)
        return False

    spielbar, _ = _pruefen(zwischen)
    if ergebnis.returncode != 0 or not spielbar:
        log.warning("%s fehlgeschlagen - Aufnahme bleibt, wie sie war", was)
        zwischen.unlink(missing_ok=True)
        return False

    try:
        zwischen.replace(datei)
    except OSError as exc:
        log.warning("Neue Datei nicht ersetzbar: %s", exc)
        zwischen.unlink(missing_ok=True)
        return False

    log.info("%s %s", datei.name, was)
    return True


def ton_richten(datei) -> bool:
    """Eine Aufnahme retten, deren Tonspur mitten drin die Form wechselt.

    Es gibt Aufnahmen, die vollkommen gesund aussehen - ffprobe meldet
    Dauer, Groesse und Spuren ohne Beanstandung - und trotzdem nach ein paar
    Minuten abbrechen. Der Abspieler sagt dann, woran es liegt:

        PIPELINE_ERROR_DECODE: Unsupported midstream configuration change!
        Sample Rate: 192000 vs 96000

    Der Sender hat im laufenden Betrieb die Tonkonfiguration gewechselt, und
    eine reine Kopie traegt diesen Bruch in die Datei. Wird der Ton neu
    kodiert, liegt danach eine einzige Konfiguration vor.

    Das Bild bleibt unangetastet - es wird nur durchgereicht. Geht etwas
    schief, bleibt die Aufnahme, wie sie war.
    """
    return _neu_schreiben(
        Path(datei),
        ["-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"],
        "Ton vereinheitlicht")


def repariere(datei) -> bool:
    """Eine vorhandene Aufnahme in Ordnung bringen.

    Erst umpacken - das ist billig und behebt den haeufigen Fall eines
    Index am Dateiende. Hilft das nicht, wird der Ton neu geschrieben.
    """
    pfad = Path(datei)
    if _umpacken(pfad):
        return True
    return ton_richten(pfad)


def _sauber(text: str, laenge: int = 60) -> str:
    """Aus einem Sendungstitel einen brauchbaren Dateinamen machen."""
    for zeichen in _VERBOTEN:
        text = text.replace(zeichen, "")
    text = " ".join(text.split())
    return text[:laenge].strip(" .") or "Aufnahme"


#: Hoechstlaenge einer Fehlermeldung, die der Zuschauer zu sehen bekommt.
#:
#: Keine Geschmacksfrage, sondern der Platz: die Aufnahmeliste am Fernseher
#: schneidet bei 60 Zeichen ab (tv.js, renderAufnahmen). Die alte Meldung
#: "Beendet, bevor der Sender Daten geliefert hat - HLS braucht ein paar
#: Sekunden Vorlauf" kam dort als "... HLS braucht" an - mitten im Wort,
#: und der eigentliche Rat fehlte. Gemeldet am 22.10.2026.
FEHLER_LAENGE = 60

#: Was ffmpeg meldet und was der Zuschauer stattdessen lesen soll.
#:
#: Von oben nach unten geprueft, der erste Treffer gewinnt - deshalb steht
#: das Genauere vor dem Allgemeineren. Die Suchbegriffe sind absichtlich
#: eng: eine blosse "403" trifft auch Bildgroessen und Zeitstempel, ein
#: "error 403" nicht.
#:
#: Kein Umlaut in den Texten. Das ganze Projekt haelt es in .py so, und
#: ein "Zeitueberschreitung" auf dem Fernseher waere genau die Art von
#: Holprigkeit, die hier beseitigt werden soll - also Woerter waehlen, die
#: ohne auskommen.
FEHLERTEXTE: tuple[tuple[tuple[str, ...], str], ...] = (
    # Erst das, was am Geraet liegt: das kann der Besitzer selbst abstellen.
    (("no space left",), "Kein Platz mehr auf der Platte"),
    (("permission denied", "operation not permitted"),
     "Keine Schreibrechte im Aufnahmeordner"),
    # Dann das, was der Sender sagt.
    (("error 403", "returned 403", "forbidden"),
     "Sender verweigert den Zugriff (403)"),
    (("protocol not found", "unknown protocol"),
     "Diese Art von Sender ist nicht aufnehmbar"),
    (("name or service not known", "failed to resolve", "no address"),
     "Name des Senders nicht aufzuloesen"),
    # Kein blosses "not found": das steckt auch in "Protocol not found"
    # und in "Could not find codec" - beides etwas ganz anderes. Beim
    # Probelauf am 22.10.2026 fing diese Zeile genau den falschen Fall.
    (("error 404", "returned 404"), "Sender nicht gefunden (404)"),
    (("error 5", "returned 5"), "Sender meldet einen Serverfehler"),
    (("connection refused",), "Sender nimmt keine Verbindung an"),
    (("timed out", "timeout"), "Sender antwortet nicht - Zeit abgelaufen"),
    (("invalid data found", "could not find codec"),
     "Sender lieferte unbrauchbare Daten"),
    (("connection reset", "broken pipe", "end of file"),
     "Verbindung zum Sender abgebrochen"),
)


def _klartext(roh: str, groesse: int) -> str:
    """Aus ffmpegs Ausgabe einen Satz machen, den ein Zuschauer versteht.

    Vorher landete hier bei jedem unbekannten Fehler einfach der rohe
    Schwanz der Ausgabe - 300 Zeichen englischer Werkzeugmeldungen, in
    einer Zeile, die 60 Zeichen breit ist. Das war nicht nur haesslich,
    es war auch unbrauchbar: das Entscheidende stand meist vorn und wurde
    abgeschnitten.

    Was hier NICHT passiert: die rohe Ausgabe wegwerfen. Sie geht
    vollstaendig ins Protokoll, denn bei einem unbekannten Fehler ist sie
    das Einzige, woran man noch etwas ablesen kann. Der Zuschauer sieht
    den kurzen Satz, der Betreiber findet die Einzelheiten.
    """
    # Erst nachsehen, ob ffmpeg selbst etwas Brauchbares gesagt hat.
    #
    # Die Reihenfolge war bis zum 23.10.2026 umgekehrt, und das log: eine
    # stumme Quelle, bei der ffmpeg nach einer Minute aufgab, wurde als "Zu
    # kurz - der Sender braucht Vorlauf" gemeldet. Die Datei war ja leer.
    # Dem Zuschauer wurde damit Ungeduld unterstellt, waehrend in Wahrheit
    # der Sender nicht antwortete. Eine genaue Auskunft schlaegt eine
    # plausible Vermutung.
    unten = (roh or "").lower()
    for begriffe, text in FEHLERTEXTE:
        if any(b in unten for b in begriffe):
            return text

    if not groesse:
        # Sagt ffmpeg nichts und ist die Datei leer, ist der haeufigste
        # Grund kein Fehler, sondern Ungeduld: ein HLS-Sender braucht
        # mehrere Sekunden, bis die ersten Daten fliessen. Gemessen: aus
        # zwoelf Sekunden Aufnahme wurden drei bis acht Sekunden Material.
        # Wer vorher stoppt, hat eine leere Datei - und "Datei nicht
        # abspielbar" schickt einen auf die falsche Faehrte.
        return "Zu kurz - der Sender braucht einige Sekunden Vorlauf"
    return "Aufnahme fehlgeschlagen"


@dataclass
class Auftrag:
    """Eine Aufnahme - geplant, laufend oder abgeschlossen."""

    id: str
    channel: str
    url: str
    title: str = ""
    start: str = ""          # ISO, mit Zeitzone; leer heisst sofort
    stop: str = ""
    status: str = STATUS_GEPLANT
    file: str = ""
    size: int = 0
    seconds: float = 0.0
    error: str = ""
    created: str = ""

    #: Laeuft gerade das Aufraeumen nach dem Stopp?
    #:
    #: Zwischen "Stopp gedrueckt" und "fertig" liegt echte Arbeit: ffmpeg
    #: muss zu Ende schreiben, danach wird die Datei umgepackt, damit der
    #: Index vorn steht. Bei 1,3 GB dauerte das am 22.10.2026 26 Sekunden,
    #: und die Liste zeigte derweil unveraendert "nimmt auf". Gemeldet als
    #: "dann dauert es eine Weile, wo scheinbar nichts passiert".
    #:
    #: Bewusst ein eigenes Merkmal und kein neuer Status: "laeuft" wird an
    #: einem Dutzend Stellen abgefragt, und ein dreizehnter Zustand haette
    #: dort ueberall mitgepflegt werden muessen.
    abschluss: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


class Recorder:
    """Nimmt auf und behaelt den Ueberblick."""

    def __init__(self, ordner: Path, vorlauf: int = VORLAUF_MIN,
                 nachlauf: int = NACHLAUF_MIN) -> None:
        self._vorlauf = max(0, vorlauf)
        self._nachlauf = max(0, nachlauf)
        self._ordner = ordner
        self._ordner.mkdir(parents=True, exist_ok=True)
        self._plan_datei = self._ordner / "geplant.json"

        #: Wandelt die gespeicherte Adresse in eine Quelle um, aus der
        #: ffmpeg wirklich lesen kann. Gesetzt vom Server, siehe dort.
        #:
        #: Noetig fuer Antennensender: deren Adresse lautet
        #: "/dvb/<kennung>/index.m3u8" und zeigt auf das Portal selbst.
        #: ffmpeg las sie als Dateipfad, und die Aufnahme scheiterte am
        #: 24.10.2026 mit "No such file or directory" - Antennensender
        #: liessen sich ueberhaupt nicht aufnehmen.
        #:
        #: Aufgeloest wird beim START, nicht beim Planen: der Arbeits-
        #: ordner eines Senders entsteht erst beim Abstimmen, und eine
        #: Aufnahme kann Stunden vorher vorgemerkt werden.
        self.quelle_aufloesen = None

        self._lock = threading.Lock()
        self._auftraege: dict[str, Auftrag] = {}
        self._prozesse: dict[str, subprocess.Popen] = {}
        #: Auftraege, die gerade angeworfen werden. Siehe _anwerfen.
        self._anlaufend: set[str] = set()
        #: Kennung -> (zuletzt gesehene Groesse, wann sie zuletzt wuchs).
        #: Grundlage der Stillstandswache, siehe STILLSTAND_SEKUNDEN.
        self._wachstum: dict[str, tuple[int, float]] = {}
        self._stop = threading.Event()
        self._wache: threading.Thread | None = None

        self._laden()

    # --- Aussenseite --------------------------------------------------------

    @property
    def ordner(self) -> Path:
        return self._ordner

    @property
    def nachlauf(self) -> int:
        """Minuten, die eine Aufnahme ueber das Sendungsende hinauslaeuft.

        Nach aussen lesbar, damit der Server denselben Wert benutzt und ihn
        nicht noch einmal irgendwo hinschreibt. Sender halten ihre Zeiten
        nicht auf die Minute - ohne Nachlauf fehlt regelmaessig der Schluss.
        """
        return self._nachlauf

    def ordner_wechseln(self, neuer: str) -> tuple[bool, str]:
        """Woanders hin aufnehmen.

        Geprueft wird vorher, ob sich dort ueberhaupt schreiben laesst - eine
        Aufnahme, die um 20:15 an einem unbeschreibbaren Pfad scheitert, ist
        die aergerlichste Art des Fehlschlags. Laufende Aufnahmen bleiben, wo
        sie sind; mittendrin den Zielort zu wechseln ginge nicht gut.
        """
        ziel = Path(neuer).expanduser()
        try:
            ziel.mkdir(parents=True, exist_ok=True)
            probe = ziel / ".pluggytv-schreibprobe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            return False, f"Dort laesst sich nicht schreiben: {exc}"

        with self._lock:
            laufende = bool(self._prozesse)
        if laufende:
            return False, "Erst die laufende Aufnahme beenden"

        self._ordner = ziel
        self._plan_datei = ziel / "geplant.json"
        self._sichern()
        log.info("Aufnahmen liegen jetzt in %s", ziel)
        return True, ""

    def verfuegbar(self) -> tuple[bool, str]:
        """Kann ueberhaupt aufgenommen werden?"""
        if not ffmpeg_pfad():
            return False, ("ffmpeg nicht gefunden - ohne das geht keine "
                           "Aufnahme. Unter Windows etwa: winget install "
                           "Gyan.FFmpeg")
        return True, ""

    def status(self) -> dict:
        ok, meldung = self.verfuegbar()
        with self._lock:
            auftraege = [a.as_dict() for a in self._auftraege.values()]

        # Bei laufenden Aufnahmen die Datei nachmessen.
        #
        # Die gemerkte Groesse wird erst am Ende gesetzt; waehrend der
        # Aufnahme stand deshalb "0 MB" in der Liste, als schriebe da nichts.
        # Ein Blick auf die Datei kostet nichts und zeigt, dass es waechst.
        for eintrag in auftraege:
            if eintrag["status"] != STATUS_LAEUFT or not eintrag["file"]:
                continue
            try:
                eintrag["size"] = Path(eintrag["file"]).stat().st_size
            except OSError:
                pass
        frei = 0
        try:
            frei = shutil.disk_usage(self._ordner).free
        except OSError:
            pass
        return {
            "available": ok,
            "message": meldung,
            "folder": str(self._ordner),
            "pre_minutes": self._vorlauf,
            "post_minutes": self._nachlauf,
            "free_bytes": frei,
            "jobs": sorted(auftraege, key=lambda a: a["created"], reverse=True),
        }

    def starten(self) -> None:
        """Die Wache anwerfen, die geplante Aufnahmen ausloest."""
        if self._wache is not None:
            return
        self._wache = threading.Thread(target=self._wachen, name="aufnahme",
                                       daemon=True)
        self._wache.start()

    def beenden(self) -> None:
        self._stop.set()
        with self._lock:
            laufende = list(self._prozesse.keys())
        for kennung in laufende:
            self.stoppen(kennung)

    # --- Auftraege ----------------------------------------------------------

    def sofort(self, kanal: str, url: str, titel: str = "",
               minuten: int = 0,
               bis: datetime | None = None) -> tuple[Auftrag | None, str]:
        """Jetzt anfangen.

        Ohne Ende laeuft die Aufnahme, bis jemand sie beendet - das ist das
        freie Mitschneiden.

        Mit ``bis`` laeuft sie bis zu diesem Zeitpunkt. Das ist der Fall
        "diese Sendung aufnehmen", wenn die Sendung schon angefangen hat:
        der Anfang fehlt dann, aber das Ende sitzt. Bis zum 23.10.2026 gab
        es diesen Fall nicht - eine laufende Sendung wurde immer offen
        aufgenommen, und das Ende der Sendung ging dabei verloren.

        ``minuten`` ist die aeltere, einfachere Form von ``bis``.
        """
        ok, meldung = self.verfuegbar()
        if not ok:
            return None, meldung

        jetzt = datetime.now(timezone.utc)
        if bis is not None:
            ende = bis
        elif minuten:
            ende = jetzt + timedelta(minutes=minuten)
        else:
            ende = None
        if ende is not None and ende <= jetzt:
            return None, "Die Sendung ist bereits vorbei"

        auftrag = Auftrag(
            id=uuid.uuid4().hex[:12],
            channel=kanal, url=url,
            title=titel or kanal,
            start=jetzt.isoformat(),
            stop=ende.isoformat() if ende is not None else "",
            created=jetzt.isoformat(),
        )
        with self._lock:
            self._auftraege[auftrag.id] = auftrag
        self._anwerfen(auftrag)
        return auftrag, ""

    def planen(self, kanal: str, url: str, titel: str,
               beginn: datetime, ende: datetime) -> tuple[Auftrag | None, str]:
        """Eine Sendung vormerken - mit Vor- und Nachlauf."""
        ok, meldung = self.verfuegbar()
        if not ok:
            return None, meldung

        von = beginn - timedelta(minutes=self._vorlauf)
        bis = ende + timedelta(minutes=self._nachlauf)
        if bis <= datetime.now(timezone.utc):
            return None, "Die Sendung ist bereits vorbei"

        auftrag = Auftrag(
            id=uuid.uuid4().hex[:12],
            channel=kanal, url=url, title=titel or kanal,
            start=von.isoformat(), stop=bis.isoformat(),
            created=datetime.now(timezone.utc).isoformat(),
        )
        with self._lock:
            self._auftraege[auftrag.id] = auftrag
        self._sichern()
        log.info("Aufnahme vorgemerkt: %s, %s bis %s", titel,
                 von.strftime("%d.%m. %H:%M"), bis.strftime("%H:%M"))
        return auftrag, ""

    def stoppen(self, kennung: str) -> tuple[bool, str]:
        """Eine laufende Aufnahme sauber beenden oder eine geplante streichen."""
        with self._lock:
            auftrag = self._auftraege.get(kennung)
            prozess = self._prozesse.get(kennung)

        if auftrag is None:
            return False, "Unbekannte Aufnahme"

        if prozess is None:
            if auftrag.status == STATUS_GEPLANT:
                with self._lock:
                    auftrag.status = STATUS_ABGEBROCHEN
                self._sichern()
                return True, ""
            return False, "Diese Aufnahme laeuft nicht"

        # ffmpeg mit "q" beenden, nicht abschiessen.
        #
        # Ein abgeschossener Prozess hinterlaesst eine MP4-Datei ohne
        # Abspann - der Index steht am Ende, und ohne ihn ist die Aufnahme
        # unbrauchbar. Mit "q" schreibt ffmpeg ihn noch.
        try:
            if prozess.stdin:
                # Mit Zeilenumbruch. Ohne ihn wartet ffmpeg weiter auf
                # Eingabe und der Stopp lief in die Zeitueberschreitung -
                # danach half nur noch Abschiessen, und genau das zerstoerte
                # die Datei.
                prozess.stdin.write(b"q\n")
                prozess.stdin.flush()
        except (OSError, ValueError):
            pass
        # Nicht hier auf das Ende warten.
        #
        # Vorher stand an dieser Stelle prozess.wait(timeout=15), und die
        # HTTP-Anfrage haing genau so lange. An der Oberflaeche passierte
        # derweil nichts, also klickte man noch einmal - und noch einmal.
        # Genau so wurde es gemeldet: "beim ersten Klick keine Reaktion,
        # erst nach mehrfachen Versuchen".
        #
        # Das "q" ist geschrieben, der Rest ist Aufraeumen und braucht
        # niemanden, der zusieht. Der Begleitfaden merkt das Ende ohnehin
        # und traegt den Zustand nach.
        def nachfassen():
            # Draengen statt gleich abschiessen.
            #
            # Vorher stand hier ein einziges wait(timeout=15) und danach
            # kill(). Genau so endete die Aufnahme vom 22.10.2026: ffmpeg
            # hing in einem Lesevorgang am Netz, las seine Standardeingabe
            # also gar nicht, das "q" kam nie an - und nach fuenfzehn
            # Sekunden wurde es abgeschossen. Der Abspann der MP4-Datei
            # fehlte danach, und gerettet hat nur das Umpacken.
            for name, frist, zeichen in STUFEN:
                if zeichen is not None:
                    try:
                        prozess.send_signal(zeichen)
                    except (OSError, ValueError):
                        continue
                try:
                    prozess.wait(timeout=frist)
                    log.info("Aufnahme %s nach \"%s\" beendet", kennung, name)
                    return
                except subprocess.TimeoutExpired:
                    log.warning("ffmpeg reagiert nicht auf \"%s\"", name)
            log.warning("ffmpeg haengt weiter und wird abgeschossen - "
                        "die Datei kann unvollstaendig sein")
            prozess.kill()

        with self._lock:
            auftrag.abschluss = True
        self._sichern()

        threading.Thread(target=nachfassen, name="aufnahme-stopp",
                         daemon=True).start()
        return True, ""

    def entfernen(self, kennung: str, datei_auch: bool = False) -> tuple[bool, str]:
        """Einen Eintrag aus der Liste nehmen.

        Die Datei wird nur auf ausdruecklichen Wunsch geloescht - eine
        Aufnahme, die beim Aufraeumen der Liste verschwindet, waere eine
        boese Ueberraschung.
        """
        with self._lock:
            auftrag = self._auftraege.pop(kennung, None)
        if auftrag is None:
            return False, "Unbekannte Aufnahme"
        if datei_auch and auftrag.file:
            try:
                Path(auftrag.file).unlink(missing_ok=True)
            except OSError as exc:
                return True, f"Eintrag entfernt, Datei nicht: {exc}"
        self._sichern()
        # Ins Protokoll, wie Vormerken und Beenden auch.
        #
        # Am 22.12.2026 fehlte diese Zeile, und eine verschwundene
        # Vormerkung war nicht mehr aufzuklaeren: planen() schreibt
        # "Aufnahme vorgemerkt", _beenden() schreibt "Aufnahme
        # beendet", nur das Streichen hinterliess nichts. Die Liste
        # war von 12 auf 10 auf 9 gesunken, und das Protokoll
        # schwieg dazu - erst der Anwender konnte sagen, dass er es
        # selbst getan hatte.
        log.info("Aufnahme gestrichen: %s (%s)%s", auftrag.title,
                 auftrag.status, " samt Datei" if datei_auch else "")
        return True, ""

    # --- Innenleben ---------------------------------------------------------

    def _dateiname(self, auftrag: Auftrag) -> Path:
        wann = datetime.now().strftime("%Y-%m-%d_%H%M")
        name = f"{wann}_{_sauber(auftrag.channel, 30)}_{_sauber(auftrag.title)}.mp4"
        return self._ordner / name

    def laufende_quellen(self) -> list[str]:
        """Die Adressen aller gerade laufenden Aufnahmen.

        Damit kann der Tuner entscheiden, ob er einen Strom halten muss.
        Abgefragt statt gemeldet: ein gemeldeter Zustand veraltet, sobald
        eine Aufnahme auf ungewoehnlichem Weg endet - ein abgefragter
        nie.
        """
        with self._lock:
            return [a.url for a in self._auftraege.values()
                    if a.status == STATUS_LAEUFT]

    def _anwerfen(self, auftrag: Auftrag) -> None:
        """Eine Aufnahme anwerfen - aber nur einmal gleichzeitig.

        Zwischen "faellig" und "laeuft" liegt echte Zeit. Bei einem
        Antennensender wartet das Aufloesen der Quelle, bis der Tuner
        eingerastet ist und das erste Segment geschrieben wurde -
        gemessen neun Sekunden. In dieser Spanne steht der Auftrag
        weiterhin auf "geplant", und der Zeitgeber warf ihn ein zweites
        Mal an: am 24.10.2026 schrieben dadurch ZWEI ffmpeg in dieselbe
        Datei.

        Die Sperre haengt an der Auftragskennung, nicht am Zustand - der
        wird ja erst am Ende gesetzt, und genau das ist das Problem.
        """
        with self._lock:
            if auftrag.id in self._anlaufend:
                log.debug("Auftrag %s laeuft schon an", auftrag.id)
                return
            self._anlaufend.add(auftrag.id)
        try:
            self._anwerfen_jetzt(auftrag)
        finally:
            with self._lock:
                self._anlaufend.discard(auftrag.id)

    def _anwerfen_jetzt(self, auftrag: Auftrag) -> None:
        ziel = self._dateiname(auftrag)

        quelle = auftrag.url
        if self.quelle_aufloesen is not None:
            quelle, hindernis = self.quelle_aufloesen(auftrag.url)
            if not quelle:
                with self._lock:
                    auftrag.status = STATUS_FEHLER
                    auftrag.error = hindernis or "Quelle nicht verfuegbar"
                log.warning("Aufnahme \"%s\" ohne Quelle: %s",
                            auftrag.title, auftrag.error)
                self._sichern()
                return
        # Netzquellen bekommen ein Lesezeitlimit und duerfen sich neu
        # verbinden.
        #
        # Ohne das wartet ffmpeg unbegrenzt auf Daten, die nie kommen: am
        # 22.10.2026 acht Stunden lang, ohne eine einzige Meldung. Mit
        # "-reconnect" uebersteht die Aufnahme kurze Stoerungen, statt an
        # ihnen zu enden; mit "-rw_timeout" gibt sie nach einer Minute
        # Stille auf, statt zu haengen.
        #
        # Nur fuer http(s): bei einer oertlichen Datei oder einem DVB-Geraet
        # waeren die Schalter sinnlos, und ein Schalter, den das Protokoll
        # nicht kennt, laesst ffmpeg gar nicht erst anlaufen. Gegen ffmpeg
        # 5.1.9 auf der Box einzeln an einem echten Sender geprueft.
        #
        # Der Browserausweis gehoert in dieselbe Klammer. Er ist eine
        # HTTP-Einstellung, und an einer oertlichen Datei bricht ffmpeg
        # damit ab: "Option user_agent not found." Aufgefallen am
        # 24.10.2026, als Antennensender erstmals aufnehmbar wurden -
        # deren Quelle ist eine Datei im Arbeitsordner, keine Adresse.
        # "-reconnect_on_network_error" kam am 09.12.2026 dazu, und der
        # Anlass war der Entflechter: der starb nach 40 Sekunden an
        #
        #     Connection to tcp://wer.hopslan.com:443 failed:
        #     Connection refused
        #
        # Ein einziger abgewiesener Verbindungsversuch; die Quelle
        # antwortete unmittelbar danach dreimal mit HTTP 200.
        # "-reconnect" allein deckt das nicht ab - es greift beim
        # Abbruch eines laufenden Transfers, nicht bei einem
        # Verbindungsaufbau, der abgewiesen wird.
        #
        # Hier wiegt es schwerer als dort: eine abgebrochene Umwandlung
        # kostet Sekunden, eine abgebrochene Aufnahme den Rest der
        # Sendung.
        netz = (["-user_agent",
                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PluggyTV/10",
                 "-rw_timeout", "60000000",
                 "-reconnect", "1", "-reconnect_streamed", "1",
                 "-reconnect_on_network_error", "1",
                 "-reconnect_delay_max", "30"]
                if quelle.lower().startswith(("http://", "https://"))
                else [])

        # KEIN groesseres Analysefenster, obwohl ffmpeg selbst danach ruft.
        #
        # Bei HLS meldet es regelmaessig "Could not find codec parameters"
        # und raet dazu, "analyzeduration" und "probesize" zu erhoehen. Das
        # sieht nach der Ursache aus, ist aber eine falsche Faehrte -
        # am 24.10.2026 durchgemessen:
        #
        #   * Die Warnung kommt bei ARTE auch dann, wenn die Aufnahme
        #     einwandfrei laeuft, und sie bleibt mit erhoehten Werten
        #     bestehen (ffmpeg bestaetigt dabei, dass es sie uebernommen
        #     hat: "analyzeduration (10000000) ... probesize (20000000)").
        #   * Dafuer faengt es SPAETER an zu schreiben: erstes Byte nach
        #     6,2 s statt 4,7 s, zweimal gemessen. Es schoepft das groessere
        #     Fenster aus, findet trotzdem nichts, und die Aufnahme verliert
        #     anderthalb Sekunden Sendung.
        #
        # Eine Aufnahme, die unter Last gar nicht erst anlaeuft, faengt
        # stattdessen die Stillstandswache ab - siehe STILLSTAND_SEKUNDEN.
        # Die meldet wenigstens ehrlich, dass nichts kam.
        befehl = [ffmpeg_pfad(), "-hide_banner", "-loglevel", "error",
                  *netz,
                  "-i", quelle,
                  # Bild wird durchgereicht, Ton neu kodiert.
                  #
                  # Der teure Teil - das Bild - bleibt eine reine Kopie. Beim
                  # Ton geht das nicht, und der Grund kostete eine ganze
                  # Aufnahme: Welt wechselte mitten in einer 37-Minuten-Aufnahme
                  # die Tonkonfiguration, und Chrome brach an dieser Stelle ab:
                  #
                  #   PIPELINE_ERROR_DECODE: Unsupported midstream
                  #   configuration change! Sample Rate: 192000 vs 96000
                  #
                  # Bei "-c copy" wandert so ein Bruch unveraendert in die
                  # Datei. Die ersten Minuten laufen, dann ist Schluss - und
                  # die Datei sieht dabei vollkommen gesund aus: ffprobe
                  # meldet Dauer, Groesse und Spuren ohne Beanstandung.
                  #
                  # Neu kodiert liegt eine einzige, feste Konfiguration vor;
                  # jeder Wechsel in der Quelle wird dabei eingeebnet. AAC in
                  # Stereo kostet einen Bruchteil eines Rechenkerns - auf
                  # einem Raspberry Pi ebenso.
                  "-c:v", "copy",
                  "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                  # Kein aac_adtstoasc mehr: der Filter packt kopierten AAC
                  # aus ADTS-Rahmen in die MP4-Form um. Wer neu kodiert,
                  # bekommt die richtige Form ohnehin - und der Filter waere
                  # auf einen selbst erzeugten Datenstrom angewandt schlicht
                  # falsch.
                  "-movflags", "+frag_keyframe+empty_moov+default_base_moof"]

        if auftrag.stop:
            ende = datetime.fromisoformat(auftrag.stop)
            uebrig = int((ende - datetime.now(timezone.utc)).total_seconds())

            # War der Rechner zur Sendezeit aus, ist die Sendung vorbei, bevor
            # die Wache das erste Mal hinsieht. Ohne diese Pruefung nahm
            # PluggyTV dann fuenf Sekunden vom laufenden Programm auf - der
            # Mindestwert unten - und trug das als "fertig" ein. Eine
            # verpasste Sendung als erledigt zu melden ist schlimmer, als sie
            # zu verpassen: man merkt es erst beim Ansehen.
            if uebrig <= 0:
                with self._lock:
                    auftrag.status = STATUS_ABGEBROCHEN
                    auftrag.error = "Sendung war schon vorbei"
                self._sichern()
                log.warning("Aufnahme verpasst: %s endete %s",
                            auftrag.title or auftrag.channel,
                            ende.astimezone().strftime("%d.%m. %H:%M"))
                return

            befehl += ["-t", str(max(5, uebrig))]
        befehl += ["-y", str(ziel)]

        try:
            prozess = subprocess.Popen(
                befehl, stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except OSError as exc:
            # str(exc) ergaebe "[Errno 2] No such file or directory:
            # 'ffmpeg'" - richtig, aber fuer einen Zuschauer wertlos, und
            # in der Aufnahmeliste ohnehin nach 60 Zeichen abgeschnitten.
            # Praktisch kommt hier nur eines vor: ffmpeg fehlt oder laesst
            # sich nicht ausfuehren.
            with self._lock:
                auftrag.status = STATUS_FEHLER
                auftrag.error = ("Aufnahmewerkzeug ffmpeg nicht gefunden"
                                 if isinstance(exc, FileNotFoundError)
                                 else "Aufnahme liess sich nicht starten")
            log.warning("Aufnahme \"%s\" nicht startbar: %s",
                        auftrag.title, exc)
            self._sichern()
            return

        with self._lock:
            auftrag.status = STATUS_LAEUFT
            auftrag.file = str(ziel)
            self._prozesse[auftrag.id] = prozess
        self._sichern()
        log.info("Aufnahme laeuft: %s -> %s", auftrag.title, ziel.name)

        threading.Thread(target=self._begleiten, args=(auftrag, prozess),
                         name=f"aufnahme-{auftrag.id}", daemon=True).start()

    def _begleiten(self, auftrag: Auftrag, prozess: subprocess.Popen) -> None:
        """Auf das Ende warten und den Ausgang festhalten.

        Bewusst NICHT mit communicate(): das schliesst die Standardeingabe
        sofort mit, und danach kann stoppen() sein "q" nirgends mehr
        hinschreiben. Der saubere Stopp lief deshalb jedes Mal in die
        Zeitueberschreitung und endete im Abschuss - gemessen 19 Sekunden.
        Nur das Fehlerband zu lesen genuegt: es endet, wenn der Prozess
        endet.
        """
        fehler = b""
        try:
            if prozess.stderr:
                fehler = prozess.stderr.read()
        except (OSError, ValueError):
            pass
        prozess.wait()
        # Ab hier wird nur noch aufgeraeumt - sichtbar machen, damit die
        # Liste nicht weiter "nimmt auf" behauptet.
        with self._lock:
            auftrag.abschluss = True
        self._sichern()
        datei = Path(auftrag.file) if auftrag.file else None
        groesse = datei.stat().st_size if datei and datei.exists() else 0
        log.info("Aufnahme %s: ffmpeg endete mit %s, Datei %s, %d Byte",
                 auftrag.id, prozess.returncode,
                 "vorhanden" if datei and datei.exists() else "FEHLT", groesse)

        # Fertige Aufnahme neu verpacken.
        #
        # Waehrend der Aufnahme ist das fragmentierte Format richtig: der
        # Index waechst mit, ein Absturz kostet nur den Rest. Danach ist es
        # falsch. Es fehlt die Sprungtabelle, und der Browser muss jedes
        # einzelne Fragment durchgehen, um Dauer und Sprungpunkte zu finden -
        # bei 158 MB und mehreren hundert Fragmenten dauert das ewig.
        # Gemeldet als: "meine Aufnahme laesst sich nicht abspielen".
        #
        # Umpacken kostet 0,5 Sekunden fuer 158 MB und aendert an den Daten
        # nichts; danach steht der Index vorn und die Wiedergabe faengt
        # sofort an.
        if groesse:
            _umpacken(datei)
            groesse = datei.stat().st_size if datei.exists() else 0

        # Nachsehen, ob die Datei wirklich etwas taugt.
        #
        # Die Groesse allein sagt nichts: eine abgebrochene Aufnahme im alten
        # Format war 5 MB gross und trotzdem restlos unlesbar - gemeldet
        # wurde sie als "fertig". Wer sich darauf verlaesst, merkt es erst,
        # wenn er den Film sehen will.
        spielbar, laenge = _pruefen(datei) if groesse else (False, 0.0)

        with self._lock:
            self._prozesse.pop(auftrag.id, None)
            self._wachstum.pop(auftrag.id, None)
            auftrag.abschluss = False
            auftrag.size = groesse
            auftrag.seconds = round(laenge, 1)
            if spielbar:
                auftrag.status = STATUS_FERTIG
            else:
                auftrag.status = STATUS_FEHLER
                roh = (fehler or b"").decode("utf-8", "replace").strip()
                # Hat die Stillstandswache schon gesagt, warum sie
                # eingegriffen hat, bleibt ihr Satz stehen. Sie weiss es
                # genauer als ffmpegs letzte Zeile: die lautet nach einem
                # abgebrochenen Lauf nur noch "Immediate exit requested" -
                # also die Folge unseres eigenen Signals, nicht die
                # Ursache. Genau so gemessen am 23.10.2026.
                auftrag.error = (auftrag.error
                                 or _klartext(roh, groesse)[:FEHLER_LAENGE])
                # Das Vollstaendige ins Protokoll: der kurze Satz oben ist
                # fuer den Zuschauer, hier steht, was wirklich passiert ist.
                if roh:
                    log.warning("Aufnahme \"%s\" gescheitert: %s",
                                auftrag.title, roh[-800:])
        self._sichern()
        log.info("Aufnahme beendet: %s (%s, %.1f MB)", auftrag.title,
                 auftrag.status, groesse / 1048576)

    def _wachen(self) -> None:
        while not self._stop.wait(TAKT_SEKUNDEN):
            jetzt = datetime.now(timezone.utc)
            faellig = []
            with self._lock:
                for auftrag in self._auftraege.values():
                    if auftrag.status != STATUS_GEPLANT or not auftrag.start:
                        continue
                    try:
                        beginn = datetime.fromisoformat(auftrag.start)
                    except ValueError:
                        continue
                    if beginn <= jetzt:
                        faellig.append(auftrag)
            for auftrag in faellig:
                self._anwerfen(auftrag)
            self._laufende_pruefen(jetzt)

    def _laufende_pruefen(self, jetzt: datetime) -> None:
        """Laufende Aufnahmen auf Stillstand und ueberzogenes Ende pruefen.

        Beides kann "-t" nicht abfangen. Der Schalter begrenzt die
        SPIELZEIT, und wenn der Sender nichts mehr schickt, vergeht in der
        Aufnahme keine Zeit mehr - ein gesetztes Ende greift dann nie. Die
        Uhr an der Wand laeuft trotzdem weiter, und nur sie merkt es.

        Am 22.10.2026 stand deshalb acht Stunden und 38 Minuten lang
        "laeuft" in der Liste, waehrend die Datei seit 61 Minuten nicht mehr
        gewachsen war.
        """
        for kennung, pfad, ende, name in self._laufende():
            if self._ende_erreicht(kennung, ende, name, jetzt):
                continue
            self._stillstand_pruefen(kennung, pfad, name)

    def _laufende(self) -> list[tuple[str, str, str, str]]:
        """Was gerade wirklich laeuft - als Abzug, damit die Sperre frei wird.

        stoppen() nimmt dieselbe Sperre; wer sie beim Aufrufen noch haelt,
        bringt den Dienst zum Stillstand.
        """
        with self._lock:
            return [(a.id, a.file, a.stop, a.title or a.channel)
                    for a in self._auftraege.values()
                    if a.status == STATUS_LAEUFT and a.id in self._prozesse]

    def _ende_erreicht(self, kennung: str, ende: str, name: str,
                       jetzt: datetime) -> bool:
        """Ist die Uhrzeit ueberschritten? Dann beenden."""
        if not ende:
            return False
        try:
            bis = datetime.fromisoformat(ende)
        except ValueError:
            return False
        if jetzt <= bis + timedelta(seconds=UEBERZIEHEN_SEKUNDEN):
            return False
        log.info("Aufnahme \"%s\": Ende erreicht, wird beendet", name)
        self.stoppen(kennung)
        return True

    def _stillstand_pruefen(self, kennung: str, pfad: str, name: str) -> None:
        """Waechst die Datei noch? Sonst liefert der Sender nichts mehr."""
        groesse = 0
        if pfad:
            try:
                groesse = Path(pfad).stat().st_size
            except OSError:
                groesse = 0

        vorher = self._wachstum.get(kennung)
        if vorher is None or groesse > vorher[0]:
            self._wachstum[kennung] = (groesse, time.monotonic())
            return
        stille = time.monotonic() - vorher[1]
        if stille < STILLSTAND_SEKUNDEN:
            return

        # Der Hinweis bleibt am Auftrag stehen, auch wenn die Aufnahme
        # danach als "fertig" gilt: das Stueck, das da liegt, ist brauchbar,
        # es ist nur frueher zu Ende als bestellt. Ohne diesen Satz sieht
        # man einer kurzen Aufnahme nicht an, warum sie kurz ist.
        grund = ("Sender lieferte nie Daten" if not groesse
                 else "Sender lieferte nichts mehr")
        log.warning("Aufnahme \"%s\": seit %d s kein Wachstum (%d Byte) - "
                    "wird beendet", name, int(stille), groesse)
        with self._lock:
            auftrag = self._auftraege.get(kennung)
            if auftrag is not None:
                auftrag.error = grund
        self.stoppen(kennung)

    # --- Halten und Laden ---------------------------------------------------

    def _sichern(self) -> None:
        with self._lock:
            daten = [a.as_dict() for a in self._auftraege.values()]
        try:
            self._plan_datei.write_text(
                json.dumps(daten, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
        except OSError as exc:
            log.warning("Aufnahmeliste nicht schreibbar: %s", exc)

    def _laden(self) -> None:
        if not self._plan_datei.exists():
            return
        try:
            daten = json.loads(self._plan_datei.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Aufnahmeliste unlesbar (%s)", exc)
            return

        gueltig = set(Auftrag.__dataclass_fields__)
        for eintrag in daten:
            if not isinstance(eintrag, dict) or not eintrag.get("id"):
                continue
            auftrag = Auftrag(**{k: v for k, v in eintrag.items() if k in gueltig})
            # Was beim Beenden lief, laeuft jetzt nicht mehr. Vorlaeufig
            # abgebrochen - was wirklich auf der Platte liegt, sieht gleich
            # _abgebrochene_pruefen nach.
            if auftrag.status == STATUS_LAEUFT:
                auftrag.status = STATUS_ABGEBROCHEN
            self._auftraege[auftrag.id] = auftrag
        log.info("%d Aufnahmen aus der Liste gelesen", len(self._auftraege))
        self._abgebrochene_pruefen()

    def _abgebrochene_pruefen(self) -> None:
        """Nach einem Absturz nachsehen, was wirklich auf der Platte liegt.

        Fragmentiertes MP4 ist genau dafuer gemacht: eine unterbrochene
        Aufnahme ist bis zur letzten geschriebenen Sekunde brauchbar. Nur
        wusste die Liste davon nichts. Sie glaubte dem Feld "size", und das
        steht waehrend einer laufenden Aufnahme auf null - geschrieben wird
        es erst am Ende. Nach einem Neustart des Rechners standen so 1183
        Megabyte als "abgebrochen, 0 MB" in der Liste, ohne Abspielknopf.
        Die Aufnahme war da, sie war nur nicht zu finden.

        Nachgesehen wird nebenher: das Umpacken einer Gigabyte-Datei dauert
        seine Sekunden, und der Start soll nicht darauf warten.
        """
        offen = [a for a in self._auftraege.values()
                 if a.status == STATUS_ABGEBROCHEN and a.file
                 and Path(a.file).exists()]
        if not offen:
            return

        def nachsehen() -> None:
            gerettet = 0
            for auftrag in offen:
                datei = Path(auftrag.file)
                try:
                    if datei.stat().st_size < 100_000:
                        continue          # ein paar Kilobyte sind kein Film
                except OSError:
                    continue

                spielbar, sekunden = _pruefen(datei)
                if not spielbar or sekunden <= 1.0:
                    continue

                # Die Datei ist noch fragmentiert - ohne Umpacken waere sie
                # zwar abspielbar, aber zaeh.
                _umpacken(datei)
                spielbar, sekunden = _pruefen(datei)
                if not spielbar:
                    continue

                with self._lock:
                    auftrag.size = datei.stat().st_size
                    auftrag.seconds = sekunden
                    auftrag.status = STATUS_FERTIG
                gerettet += 1
                log.info("Nach Abbruch gerettet: %s (%.0f Min., %.0f MB)",
                         auftrag.title or auftrag.channel,
                         sekunden / 60, auftrag.size / 1048576)

            if gerettet:
                self._sichern()

        threading.Thread(target=nachsehen, name="aufnahmen-nachsehen",
                         daemon=True).start()
