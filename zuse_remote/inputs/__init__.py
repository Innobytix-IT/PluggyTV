"""Maus-, Tastatur- und Zwischenablagesteuerung, plattformunabhaengig.

Der Server spricht ausschliesslich mit dem hier zurueckgegebenen Backend und
weiss nicht, auf welchem Betriebssystem er laeuft. Die Auswahl:

    Windows          win32.py     - direkte SendInput-Aufrufe, ohne Bibliothek
    macOS und Linux  portable.py  - ueber pynput

Warum unter Windows ein eigener Weg: pyautogui, das Vorgaengerprojekt setzte
darauf, legt nach jedem Aufruf eine Zwangspause von 0,1 Sekunden ein und kann
keine Umlaute tippen. Beides faellt bei einer Fernbedienung unmittelbar auf.
"""

from __future__ import annotations

import logging
import sys

from .base import KEY_NAMES, InputBackend

log = logging.getLogger(__name__)

_backend: InputBackend | None = None


def get_backend() -> InputBackend:
    """Das Eingabe-Backend dieser Plattform holen; wird einmal erzeugt."""
    global _backend
    if _backend is None:
        _backend = _create_backend()
        log.info("Eingabe-Backend: %s", _backend.name)
    return _backend


def _create_backend() -> InputBackend:
    if sys.platform == "win32":
        try:
            from .win32 import Win32Backend

            return Win32Backend()
        except Exception as exc:
            # Sollte praktisch nie passieren; wenn doch, ist pynput unter
            # Windows ebenfalls lauffaehig und rettet den Start.
            log.warning("Windows-Backend nicht nutzbar (%s) - weiche auf pynput aus", exc)

    from .portable import PortableBackend

    return PortableBackend()


# --- Zwischenablage ---------------------------------------------------------

def get_clipboard() -> str:
    """Text aus der Zwischenablage des Rechners lesen."""
    try:
        import pyperclip

        return pyperclip.paste() or ""
    except Exception as exc:
        log.warning("Zwischenablage nicht lesbar: %s", exc)
        return ""


def set_clipboard(text: str) -> bool:
    """Text in die Zwischenablage des Rechners schreiben."""
    try:
        import pyperclip

        pyperclip.copy(text)
        return True
    except Exception as exc:
        # Unter Linux braucht pyperclip xclip oder xsel. Fehlt beides, ist das
        # die Meldung, die dem Anwender tatsaechlich weiterhilft.
        log.warning("Zwischenablage nicht beschreibbar: %s "
                    "(unter Linux xclip oder xsel installieren)", exc)
        return False


__all__ = ["InputBackend", "KEY_NAMES", "get_backend", "get_clipboard", "set_clipboard"]
