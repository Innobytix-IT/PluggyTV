"""Bildschirmaufnahme-Backends.

Zwei Wege, dieselbe Schnittstelle:

``MssGrabber``
    Ueber die Bibliothek mss. Laeuft auf Windows, macOS und Linux und ist
    damit die Rueckfallebene, die immer funktioniert.

``DxgiGrabber``
    Nur Windows, ueber die Desktop-Duplication-API (dxcam). Deutlich
    schneller, und - viel wichtiger - der Grafiktreiber sagt von sich aus
    Bescheid, wenn sich nichts geaendert hat.

Gemessen auf dem Zielgeraet (Intel Iris Xe, 1920x1080):

    ==================================  ===========  ==============
    Vorgang                             mss          DXGI (dxcam)
    ==================================  ===========  ==============
    Bild aufnehmen, veraendert          26,6 ms      6,2 ms
    Bildschirm still, Zeiger bewegt     26,6 ms      5,9 ms
    Bildschirm still, Zeiger still      26,6 ms      0,1 ms
    ==================================  ===========  ==============

Die unteren beiden Zeilen sind der eigentliche Gewinn. mss kopiert stur den
ganzen Bildschirm, egal ob sich etwas getan hat. DXGI liefert stattdessen
None - der Aufrufer weiss dann, dass sein letztes Bild noch gueltig ist, und
spart sich Verkleinern und Kodieren gleich mit.
"""

from __future__ import annotations

import abc
import logging
import sys
from dataclasses import dataclass

from PIL import Image

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class MonitorInfo:
    """Ein waehlbarer Aufnahmebereich."""

    index: int      # 0 = alle Monitore zusammen, ab 1 die einzelnen
    left: int
    top: int
    width: int
    height: int

    @property
    def label(self) -> str:
        if self.index == 0:
            return f"Alle Monitore ({self.width}x{self.height})"
        return f"Monitor {self.index} ({self.width}x{self.height})"

    def as_dict(self) -> dict:
        return {
            "index": self.index, "label": self.label,
            "left": self.left, "top": self.top,
            "width": self.width, "height": self.height,
        }


class Grabber(abc.ABC):
    """Liefert Einzelbilder des Bildschirms."""

    name: str = "unbekannt"

    #: True, wenn grab() von sich aus None liefert, sobald sich nichts geaendert
    #: hat. Dann spart sich die Aufnahmeschleife die eigene Pruefsumme.
    detects_changes: bool = False

    @abc.abstractmethod
    def monitors(self) -> list[MonitorInfo]:
        """Verfuegbare Aufnahmebereiche."""

    @abc.abstractmethod
    def grab(self, monitor: MonitorInfo) -> Image.Image | None:
        """Ein Bild aufnehmen. None bedeutet: unveraendert seit dem letzten Mal."""

    def close(self) -> None:
        """Ressourcen freigeben."""


class MssGrabber(Grabber):
    """Aufnahme ueber mss - funktioniert auf allen drei Plattformen."""

    name = "mss"
    detects_changes = False

    def __init__(self) -> None:
        import mss

        # Die Instanz gehoert dem Thread, der sie erzeugt hat. mss ist nicht
        # threadsicher; deshalb wird der Grabber ausschliesslich im
        # Aufnahme-Thread benutzt.
        self._sct = mss.MSS()
        self._monitors = self._read_monitors()

    def _read_monitors(self) -> list[MonitorInfo]:
        return [
            MonitorInfo(index=i, left=m["left"], top=m["top"],
                        width=m["width"], height=m["height"])
            for i, m in enumerate(self._sct.monitors)
        ]

    def monitors(self) -> list[MonitorInfo]:
        return self._monitors

    def grab(self, monitor: MonitorInfo) -> Image.Image | None:
        shot = self._sct.grab({
            "left": monitor.left, "top": monitor.top,
            "width": monitor.width, "height": monitor.height,
        })
        # Der Umweg ueber "BGRX" laesst das Umsortieren der Farbkanaele in
        # Pillows C-Code laufen statt in Python.
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def close(self) -> None:
        try:
            self._sct.close()
        except Exception:
            pass


class DxgiGrabber(Grabber):
    """Aufnahme ueber die Desktop-Duplication-API von Windows.

    Fuer die Gesamtflaeche mehrerer Monitore ist DXGI nicht zustaendig - eine
    Duplication haengt immer an genau einem Ausgang. Fuer diesen Fall wird
    intern auf mss zurueckgegriffen.
    """

    name = "dxgi (dxcam)"
    detects_changes = True

    def __init__(self) -> None:
        import dxcam  # noqa: F401  - nur pruefen, ob vorhanden

        self._dxcam = dxcam
        self._fallback = MssGrabber()   # liefert auch die Monitorliste
        self._cameras: dict[int, object] = {}

    def monitors(self) -> list[MonitorInfo]:
        # Bewusst die Liste von mss: dieselben Indizes wie in der
        # Rueckfallebene, damit die Auswahl in der Oberflaeche stimmt.
        return self._fallback.monitors()

    def _camera(self, index: int):
        """Kamera fuer einen Ausgang holen; wird beim ersten Mal erzeugt."""
        if index in self._cameras:
            return self._cameras[index]

        try:
            # mss zaehlt Monitore ab 1, dxcam die Ausgaenge ab 0.
            cam = self._dxcam.create(output_idx=index - 1, output_color="BGRA")
        except Exception as exc:
            log.warning("DXGI-Kamera fuer Monitor %d nicht erzeugbar: %s", index, exc)
            cam = None

        if cam is None:
            log.info("Monitor %d wird ueber mss aufgenommen", index)
        self._cameras[index] = cam
        return cam

    def grab(self, monitor: MonitorInfo) -> Image.Image | None:
        if monitor.index == 0:
            return self._fallback.grab(monitor)

        cam = self._camera(monitor.index)
        if cam is None:
            return self._fallback.grab(monitor)

        frame = cam.grab()
        if frame is None:
            return None  # Treiber meldet: unveraendert

        height, width = frame.shape[0], frame.shape[1]
        # frombuffer statt frombytes: dxcam liefert ein zusammenhaengendes
        # numpy-Feld, das Pillow direkt lesen kann. Spart das Kopieren von
        # acht Megabyte pro Bild.
        return Image.frombuffer("RGB", (width, height), frame, "raw", "BGRX", 0, 1)

    def close(self) -> None:
        for cam in self._cameras.values():
            if cam is not None:
                try:
                    cam.release()
                except Exception:
                    pass
        self._cameras.clear()
        self._fallback.close()


def create_grabber(preference: str = "auto") -> Grabber:
    """Aufnahme-Backend waehlen.

    preference: "auto", "dxgi" oder "mss".
    """
    preference = (preference or "auto").lower()

    if preference in ("auto", "dxgi") and sys.platform == "win32":
        try:
            grabber = DxgiGrabber()
            log.info("Aufnahme ueber %s", grabber.name)
            return grabber
        except ImportError:
            if preference == "dxgi":
                log.warning("dxcam ist nicht installiert - benutze mss")
        except Exception as exc:
            log.warning("DXGI nicht verfuegbar (%s) - benutze mss", exc)
    elif preference == "dxgi":
        log.warning("DXGI gibt es nur unter Windows - benutze mss")

    grabber = MssGrabber()
    log.info("Aufnahme ueber %s", grabber.name)
    return grabber
