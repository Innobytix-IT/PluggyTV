"""Bildschirmaufnahme mit einem Aufnahme-Thread fuer alle Zuschauer.

Das Vorgaengerprojekt hatte hier vier Probleme, die zusammen fuer die
schlechte Reaktionszeit und die Akkulaufzeit verantwortlich waren:

1. Die Schleife lief ohne jede Bremse - ein Kern permanent auf Anschlag,
   ohne dass das Handy die Bilder ueberhaupt darstellen konnte.
2. Jeder Client bekam eine eigene Schleife. Zwei Geraete bedeuteten doppelte
   Aufnahme und doppelte Kodierung desselben Bildes.
3. Verkleinert wurde erst ab 1920 Pixeln Breite, auf einem Full-HD-Schirm
   also nie. Kodiert wurde die volle Aufloesung.
4. Ein nacktes "except: pass" machte aus jedem Fehler - etwa dem gesperrten
   Bildschirm - eine heisse Endlosschleife.

Hier laeuft genau ein Thread fuer beliebig viele Zuschauer. Er nimmt nur auf,
wenn jemand zusieht, haelt die eingestellte Bildrate ein und ueberspringt
Verkleinern und Kodieren, wenn sich nichts geaendert hat.

Alle Zeitangaben in den Kommentaren sind auf dem Zielgeraet gemessen
(Intel Iris Xe, 1920x1080).
"""

from __future__ import annotations

import io
import logging
import threading
import time
import zlib
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .config import CaptureConfig
from .grabbers import Grabber, MonitorInfo, create_grabber
from . import timing

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    """Ein fertig kodiertes Einzelbild."""

    data: bytes          # JPEG
    seq: int             # laufende Nummer, damit Clients Neues erkennen
    width: int           # Groesse des uebertragenen Bildes
    height: int
    src_left: int        # Ursprung des Bereichs auf dem Desktop
    src_top: int
    src_width: int       # Originalgroesse vor dem Verkleinern
    src_height: int

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        """Punkt im uebertragenen Bild in eine Desktop-Koordinate umrechnen.

        Damit wird aus einem Tippen ins Videobild ein Klick an der richtigen
        Stelle. Im Vorgaengerprojekt gab es das nicht - dort loeste ein Tippen
        aufs Bild pauschal die Taste "f" aus.
        """
        if self.width <= 0 or self.height <= 0:
            return (self.src_left, self.src_top)
        return (
            int(self.src_left + x * self.src_width / self.width),
            int(self.src_top + y * self.src_height / self.height),
        )


def downscale(img: Image.Image, max_width: int) -> Image.Image:
    """Bild verkleinern, moeglichst ueber einen Ganzzahlfaktor.

    Pillow hat fuer ganzzahlige Faktoren in reduce() einen Schnellpfad, der
    ein Vielfaches schneller ist als der allgemeine resize()-Weg:

        1920 -> 1280 mit resize(BOX)   8,35 ms
        1920 ->  960 mit reduce(2)     1,72 ms

    Deshalb wird zuerst geprueft, ob ein Ganzzahlfaktor nahe genug an die
    gewuenschte Breite herankommt. 1920 auf hoechstens 1280 ergibt so 960 -
    etwas kleiner als erlaubt, dafuer fuenfmal billiger. Erst wenn das Ergebnis
    deutlich zu klein waere, wird exakt skaliert.
    """
    if max_width <= 0 or img.width <= max_width:
        return img

    # Kleinster Ganzzahlfaktor, mit dem das Bild unter die Grenze rutscht.
    factor = -(-img.width // max_width)          # aufrunden
    if factor >= 2:
        reduced_width = img.width // factor
        # Mindestens 70 Prozent der erlaubten Breite ausnutzen, sonst lohnt
        # der Qualitaetsverlust den Zeitgewinn nicht.
        if reduced_width >= max_width * 0.70:
            return img.reduce(factor)

    height = max(1, round(img.height * max_width / img.width))
    # BOX mittelt die wegfallenden Pixel und haelt kleine Schrift lesbarer
    # als eine reine Punktabtastung.
    return img.resize((max_width, height), Image.Resampling.BOX)


class ScreenCapture:
    """Nimmt den Bildschirm auf und verteilt die Bilder an alle Zuschauer."""

    #: So lange nach der letzten Aenderung wird noch mit voller Bildrate
    #: aufgenommen. Verhindert, dass die Bildrate staendig hin- und herspringt.
    ACTIVE_GRACE = 1.5

    #: Auch ohne Aenderung wird spaetestens nach dieser Zeit ein Bild erzeugt,
    #: damit ein neu verbundener Client nicht vor Schwarz sitzt.
    KEEPALIVE = 2.0

    #: Schrittweite der Stichprobe fuer die Aenderungserkennung. Eine Primzahl,
    #: damit die Stichproben ueber die Bildzeilen wandern statt immer dieselbe
    #: Spalte zu treffen. Kosten: 0,05 ms statt 8,03 ms fuer eine echte
    #: Pruefsumme ueber das ganze Bild.
    SAMPLE_STRIDE = 97

    def __init__(self, config: CaptureConfig, cursor_provider=None) -> None:
        """
        cursor_provider: Funktion, die die Zeigerposition liefert. Wird
        hereingereicht statt importiert, damit dieses Modul nichts ueber das
        Eingabe-Backend wissen muss.
        """
        self._cfg = config
        self._cursor_provider = cursor_provider

        self._frame: Frame | None = None
        self._frame_time = 0.0
        self._seq = 0
        self._cond = threading.Condition()

        self._viewers = 0
        self._viewer_lock = threading.Lock()
        self._wake = threading.Event()

        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

        self._last_sample: int | None = None
        self._last_cursor: tuple[int, int] | None = None
        # Zuletzt aufgenommenes, bereits verkleinertes Bild ohne Zeiger.
        # Wird wiederverwendet, wenn sich nur der Zeiger bewegt hat.
        self._cache: tuple[Image.Image, tuple[int, int]] | None = None
        self._last_change = 0.0
        self._monitors: list[MonitorInfo] = []
        self._backend_name = "noch nicht gestartet"

    # --- Lebenszyklus -------------------------------------------------------

    def start(self) -> None:
        if not self._cfg.enabled:
            # Nicht drosseln, sondern gar nicht erst anlaufen lassen. Ein
            # schlafender Faden kostet zwar nichts, aber add_viewer() wuerde
            # ihn wecken, sobald sich irgendwo ein Zuschauer anmeldet - und
            # auf der Fernsehbox soll genau das nie passieren.
            log.info("Bildschirmaufnahme ist abgeschaltet (Fernsehbox-Betrieb)")
            return
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="capture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    # --- Zuschauer ----------------------------------------------------------

    def add_viewer(self) -> None:
        """Anmelden. Beim ersten Zuschauer laeuft die Aufnahme an."""
        if not self._cfg.enabled:
            return
        with self._viewer_lock:
            self._viewers += 1
            if self._viewers == 1:
                log.debug("Erster Zuschauer - Aufnahme laeuft an")
                # Feines Zeitraster nur solange jemand zusieht, siehe timing.py
                timing.acquire()
                self._wake.set()

    def remove_viewer(self) -> None:
        """Abmelden. Ohne Zuschauer schlaeft der Aufnahme-Thread vollstaendig.

        Der groesste Unterschied zum Vorgaengerprojekt: dort lief die Aufnahme
        auch dann weiter, wenn niemand hinsah.
        """
        with self._viewer_lock:
            self._viewers = max(0, self._viewers - 1)
            if self._viewers == 0:
                log.debug("Kein Zuschauer mehr - Aufnahme pausiert")
                self._wake.clear()
                timing.release()

    @property
    def viewers(self) -> int:
        with self._viewer_lock:
            return self._viewers

    # --- Abholen ------------------------------------------------------------

    def wait_for_frame(self, last_seq: int, timeout: float = 5.0) -> Frame | None:
        """Auf ein Bild warten, das neuer ist als last_seq."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while not self._stop.is_set():
                frame = self._frame
                if frame is not None and frame.seq != last_seq:
                    return frame
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(remaining)
        return None

    @property
    def latest(self) -> Frame | None:
        with self._cond:
            return self._frame

    # --- Einstellungen zur Laufzeit -----------------------------------------

    def set_quality(self, quality: int) -> None:
        self._cfg.quality = max(10, min(95, int(quality)))
        self._invalidate()

    def set_fps(self, fps: int) -> None:
        self._cfg.fps = max(1, min(60, int(fps)))
        self._cfg.idle_fps = min(self._cfg.idle_fps, self._cfg.fps)

    def set_max_width(self, width: int) -> None:
        self._cfg.max_width = max(320, min(3840, int(width)))
        self._invalidate()

    def set_monitor(self, index: int) -> None:
        self._cfg.monitor = int(index)
        self._invalidate()

    def set_show_cursor(self, show: bool) -> None:
        self._cfg.show_cursor = bool(show)
        self._invalidate()

    def _invalidate(self) -> None:
        """Standbild-Erkennung zuruecksetzen.

        Ohne das wuerde nach einer Qualitaets- oder Monitoraenderung das alte
        Bild als unveraendert gelten und der Client saehe die Umstellung erst
        bei der naechsten Bewegung auf dem Schirm.
        """
        self._last_sample = None
        self._cache = None

    def status(self) -> dict:
        """Zustand fuer die Anzeige in der Oberflaeche."""
        return {
            "backend": self._backend_name,
            "fps": self._cfg.fps,
            "idle_fps": self._cfg.idle_fps,
            "quality": self._cfg.quality,
            "max_width": self._cfg.max_width,
            "monitor": self._cfg.monitor,
            "show_cursor": self._cfg.show_cursor,
            "viewers": self.viewers,
            "monitors": [m.as_dict() for m in self._monitors],
        }

    # --- Aufnahme ------------------------------------------------------------

    def _loop(self) -> None:
        grabber: Grabber | None = None
        error_streak = 0

        try:
            # Der Grabber wird in genau diesem Thread erzeugt und benutzt -
            # weder mss noch dxcam sind threadsicher.
            grabber = create_grabber(self._cfg.backend)
            self._backend_name = grabber.name
            self._monitors = grabber.monitors()
            log.info("Aufnahme bereit: %s | %s", grabber.name,
                     ", ".join(m.label for m in self._monitors))

            while not self._stop.is_set():
                # Ohne Zuschauer nichts tun - kein Aufnehmen, kein Kodieren.
                if not self._wake.wait(timeout=0.5):
                    continue
                if self._stop.is_set():
                    break

                started = time.monotonic()
                try:
                    self._grab_once(grabber)
                    error_streak = 0
                except Exception as exc:
                    error_streak += 1
                    # Nur die ersten Male melden. Ein gesperrter Bildschirm
                    # erzeugt sonst tausende identischer Zeilen.
                    if error_streak <= 3:
                        log.warning("Aufnahme fehlgeschlagen (%d. Mal): %s",
                                    error_streak, exc)
                    elif error_streak == 4:
                        log.warning("Weitere Aufnahmefehler werden nicht mehr gemeldet")
                    # Pause statt heisser Schleife - der entscheidende
                    # Unterschied zum alten "except: pass".
                    self._stop.wait(min(2.0, 0.1 * error_streak))
                    continue

                self._sleep_until_next(started)

        except Exception as exc:
            log.error("Aufnahme-Thread abgebrochen: %s", exc, exc_info=True)
        finally:
            if grabber is not None:
                grabber.close()
            with self._cond:
                self._cond.notify_all()

    def _current_monitor(self, grabber: Grabber) -> MonitorInfo:
        monitors = grabber.monitors()
        index = self._cfg.monitor
        if 0 <= index < len(monitors):
            return monitors[index]
        return monitors[1] if len(monitors) > 1 else monitors[0]

    def _grab_once(self, grabber: Grabber) -> None:
        """Ein Bild aufnehmen und - wenn noetig - kodieren."""
        monitor = self._current_monitor(grabber)
        now = time.monotonic()

        # Die Zeigerposition zaehlt als Aenderung, obwohl der Zeiger erst
        # spaeter gezeichnet wird: sonst gaelte ein Wischen ueber das Touchpad
        # als "nichts passiert" und der rote Punkt am Handy bliebe stehen.
        cursor = self._read_cursor()
        cursor_moved = self._cursor_moved(cursor)

        image = grabber.grab(monitor)

        if image is None:
            # Der Treiber meldet: Bildschirminhalt unveraendert (nur DXGI kann
            # das). Dann ist das zwischengespeicherte Bild noch gueltig - eine
            # neue Aufnahme waere reine Verschwendung. Fuer eine reine
            # Zeigerbewegung kostet dieser Weg rund 2 statt 27 Millisekunden.
            if not cursor_moved and not self._keepalive_due(now):
                return
            if self._cache is None:
                return
            scaled, src_size = self._cache
        else:
            if not grabber.detects_changes:
                # mss liefert immer ein Bild - hier selbst pruefen, ob es neu ist.
                if not self._changed(image, cursor) and not self._keepalive_due(now):
                    return
            src_size = image.size
            scaled = downscale(image, self._cfg.max_width)
            self._cache = (scaled, src_size)

        # Auch eine reine Zeigerbewegung ist Aktivitaet. Ohne diese Zeile
        # haelt _sleep_until_next das Wischen ueber das Touchpad fuer Leerlauf
        # und drosselt auf die Leerlauf-Bildrate - der Zeiger ruckelt dann
        # ausgerechnet waehrend man ihn bewegt.
        if cursor_moved or image is not None:
            self._last_change = now

        # Auf einer Kopie zeichnen, damit der Zwischenspeicher sauber bleibt.
        canvas = scaled.copy() if cursor is not None else scaled
        if cursor is not None:
            self._draw_cursor(canvas, cursor, monitor, *src_size)

        buffer = io.BytesIO()
        canvas.save(buffer, format="JPEG", quality=self._cfg.quality, optimize=False)

        with self._cond:
            self._seq += 1
            self._frame = Frame(
                data=buffer.getvalue(), seq=self._seq,
                width=canvas.width, height=canvas.height,
                src_left=monitor.left, src_top=monitor.top,
                src_width=src_size[0], src_height=src_size[1],
            )
            self._frame_time = now
            self._cond.notify_all()

    def _read_cursor(self) -> tuple[int, int] | None:
        if not self._cfg.show_cursor or self._cursor_provider is None:
            return None
        try:
            return self._cursor_provider()
        except Exception:
            return None

    def _cursor_moved(self, cursor: tuple[int, int] | None) -> bool:
        if cursor is None:
            return False
        moved = cursor != self._last_cursor
        self._last_cursor = cursor
        return moved

    def _keepalive_due(self, now: float) -> bool:
        return self._frame is None or (now - self._frame_time) >= self.KEEPALIVE

    def _changed(self, image: Image.Image, cursor: tuple[int, int] | None) -> bool:
        """Guenstige Aenderungserkennung ueber eine Stichprobe.

        Statt einer Pruefsumme ueber alle acht Megabyte wird nur jedes 97.
        Byte betrachtet. Das kostet 0,05 statt 8,03 Millisekunden. Sehr kleine
        Aenderungen - ein blinkender Textcursor etwa - koennen dabei durch das
        Raster fallen; dagegen steht das Lebenszeichen alle zwei Sekunden.
        """
        raw = image.tobytes()
        sample = zlib.crc32(raw[::self.SAMPLE_STRIDE])
        if cursor is not None:
            sample = zlib.crc32(b"%d,%d" % cursor, sample)

        if sample == self._last_sample:
            return False
        self._last_sample = sample
        return True

    def _draw_cursor(self, img: Image.Image, cursor: tuple[int, int],
                     monitor: MonitorInfo, src_width: int, src_height: int) -> None:
        """Mauszeiger als roten Punkt ins Bild zeichnen.

        Das Betriebssystem liefert den Zeiger bei einer Bildschirmaufnahme
        nicht mit. Ohne diese Markierung sieht man am Handy nicht, wohin man
        gerade zielt.
        """
        rel_x = cursor[0] - monitor.left
        rel_y = cursor[1] - monitor.top
        if not (0 <= rel_x < src_width and 0 <= rel_y < src_height):
            return  # Zeiger auf einem anderen Monitor

        x = rel_x * img.width / src_width
        y = rel_y * img.height / src_height

        draw = ImageDraw.Draw(img)
        r = 7
        draw.ellipse((x - r - 2, y - r - 2, x + r + 2, y + r + 2),
                     outline="white", width=2)
        draw.ellipse((x - r, y - r, x + r, y + r), fill="red")

    def _sleep_until_next(self, started: float) -> None:
        """Bis zum naechsten Aufnahmezeitpunkt warten.

        Aendert sich laengere Zeit nichts, wird auf die Leerlauf-Bildrate
        umgeschaltet. Ein stehendes Bild kostet dann fast keine Rechenzeit.
        """
        idle = (time.monotonic() - self._last_change) > self.ACTIVE_GRACE
        target_fps = self._cfg.idle_fps if idle else self._cfg.fps
        remaining = (1.0 / target_fps) - (time.monotonic() - started)
        if remaining > 0:
            # Ueber das Stop-Event warten, damit ein Beenden sofort greift.
            self._stop.wait(remaining)
