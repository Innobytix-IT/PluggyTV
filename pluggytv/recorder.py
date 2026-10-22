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

**Zwei Arten von Aufnahme:**

* *sofort* - laeuft, bis jemand sie beendet. Praktisch, wenn gerade etwas
  laeuft, das man behalten will.
* *geplant* - aus der Programmuebersicht: Sender, Beginn, Ende. Startet von
  selbst, auch wenn niemand davorsitzt.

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
import shutil
import subprocess
import threading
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

#: Zeichen, die in Dateinamen nichts verloren haben.
_VERBOTEN = '<>:"/\\|?*'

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
    if not groesse:
        # Der haeufigste Grund ist kein Fehler, sondern Ungeduld: ein
        # HLS-Sender braucht mehrere Sekunden, bis die ersten Daten
        # fliessen. Gemessen: aus zwoelf Sekunden Aufnahme wurden drei bis
        # acht Sekunden Material. Wer vorher stoppt, hat eine leere Datei -
        # und "Datei nicht abspielbar" schickt einen auf die falsche
        # Faehrte.
        return "Zu kurz - der Sender braucht einige Sekunden Vorlauf"

    unten = roh.lower()
    for begriffe, text in FEHLERTEXTE:
        if any(b in unten for b in begriffe):
            return text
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

        self._lock = threading.Lock()
        self._auftraege: dict[str, Auftrag] = {}
        self._prozesse: dict[str, subprocess.Popen] = {}
        self._stop = threading.Event()
        self._wache: threading.Thread | None = None

        self._laden()

    # --- Aussenseite --------------------------------------------------------

    @property
    def ordner(self) -> Path:
        return self._ordner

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
               minuten: int = 0) -> tuple[Auftrag | None, str]:
        """Jetzt anfangen. minuten=0 heisst: bis jemand sie beendet."""
        ok, meldung = self.verfuegbar()
        if not ok:
            return None, meldung

        jetzt = datetime.now(timezone.utc)
        auftrag = Auftrag(
            id=uuid.uuid4().hex[:12],
            channel=kanal, url=url,
            title=titel or kanal,
            start=jetzt.isoformat(),
            stop=(jetzt + timedelta(minutes=minuten)).isoformat() if minuten else "",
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
            try:
                prozess.wait(timeout=15)
            except subprocess.TimeoutExpired:
                log.warning("ffmpeg reagiert nicht auf q, wird beendet")
                prozess.kill()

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
        return True, ""

    # --- Innenleben ---------------------------------------------------------

    def _dateiname(self, auftrag: Auftrag) -> Path:
        wann = datetime.now().strftime("%Y-%m-%d_%H%M")
        name = f"{wann}_{_sauber(auftrag.channel, 30)}_{_sauber(auftrag.title)}.mp4"
        return self._ordner / name

    def _anwerfen(self, auftrag: Auftrag) -> None:
        ziel = self._dateiname(auftrag)
        befehl = [ffmpeg_pfad(), "-hide_banner", "-loglevel", "error",
                  "-user_agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PluggyTV/10",
                  "-i", auftrag.url,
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
            auftrag.size = groesse
            auftrag.seconds = round(laenge, 1)
            if spielbar:
                auftrag.status = STATUS_FERTIG
            else:
                auftrag.status = STATUS_FEHLER
                roh = (fehler or b"").decode("utf-8", "replace").strip()
                auftrag.error = _klartext(roh, groesse)[:FEHLER_LAENGE]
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
