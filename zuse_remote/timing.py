"""Feineres Zeitraster fuer die Aufnahmeschleife.

Windows weckt wartende Threads standardmaessig nur alle 15,62 Millisekunden.
Jede Wartezeit wird also auf ein Vielfaches davon aufgerundet, und eine
Aufnahmeschleife mit 20 Bildern pro Sekunde - Wartezeit rund 47 ms - landet
tatsaechlich bei 62,5 ms und damit bei 16 Bildern. Gemessen auf dem
Zielgeraet:

    Zielbildrate 20/s, ohne Eingriff   59 ms Wartezeit -> 16,2 Bilder/s
    Zielbildrate 20/s, mit Eingriff    47 ms Wartezeit -> 20,0 Bilder/s

timeBeginPeriod(1) stellt das Raster auf eine Millisekunde. Das gilt fuer den
gesamten Rechner und erhoeht den Stromverbrauch messbar, weshalb es hier
ausschliesslich waehrend einer laufenden Uebertragung aktiv ist: der erste
Zuschauer schaltet es ein, der letzte wieder aus. Auf einem Surface im
Akkubetrieb ist genau das der Unterschied zwischen "kostet nichts, wenn
niemand hinsieht" und "laeuft immer heiss".

Unter macOS und Linux ist das Zeitraster ohnehin fein genug; dort tun die
Funktionen nichts.
"""

from __future__ import annotations

import logging
import sys
import threading

log = logging.getLogger(__name__)

_lock = threading.Lock()
_depth = 0
_winmm = None

if sys.platform == "win32":
    try:
        import ctypes

        _winmm = ctypes.WinDLL("winmm")
    except OSError:  # pragma: no cover
        log.debug("winmm nicht ladbar - Zeitraster bleibt grob")


def acquire() -> None:
    """Feines Zeitraster anfordern. Muss mit release() ausgeglichen werden."""
    global _depth
    if _winmm is None:
        return
    with _lock:
        _depth += 1
        if _depth == 1:
            if _winmm.timeBeginPeriod(1) == 0:
                log.debug("Zeitraster auf 1 ms gestellt")
            else:
                log.debug("Zeitraster liess sich nicht umstellen")


def release() -> None:
    """Feines Zeitraster wieder freigeben."""
    global _depth
    if _winmm is None:
        return
    with _lock:
        if _depth == 0:
            return
        _depth -= 1
        if _depth == 0:
            _winmm.timeEndPeriod(1)
            log.debug("Zeitraster wieder freigegeben")
