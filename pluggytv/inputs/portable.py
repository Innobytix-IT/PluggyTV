"""Eingabe-Backend fuer macOS und Linux auf Basis von pynput.

Fuer Windows gibt es mit win32.py einen schnelleren, abhaengigkeitsfreien Weg.
Auf den anderen Plattformen waere dieselbe Uebung deutlich aufwendiger - unter
macOS ueber Quartz-Events, unter Linux ueber XTest beziehungsweise uinput -,
und genau diese Arbeit nimmt einem pynput ab.

Was auf diesen Plattformen zusaetzlich noetig ist, damit ueberhaupt etwas
passiert:

macOS
    Systemeinstellungen > Datenschutz & Sicherheit > Bedienungshilfen: das
    Programm (bzw. das Terminal, aus dem es gestartet wird) freischalten.
    Fuer die Bildschirmaufnahme zusaetzlich "Bildschirmaufnahme".

Linux
    Setzt eine X11-Sitzung voraus. Unter Wayland ist das Einspeisen von
    Eingaben aus Sicherheitsgruenden gesperrt; dort hilft nur, sich in einer
    Xorg-Sitzung anzumelden oder den Dienst auf uinput umzustellen.
"""

from __future__ import annotations

import logging
import threading
import time

from .base import InputBackend

log = logging.getLogger(__name__)

try:
    from pynput.keyboard import Controller as KeyboardController, Key, KeyCode
    from pynput.mouse import Button, Controller as MouseController
except ModuleNotFoundError as exc:  # pragma: no cover
    raise RuntimeError(
        "pynput fehlt - fuer macOS und Linux erforderlich: pip install pynput"
    ) from exc
except ImportError as exc:  # pragma: no cover
    # pynput ist da, laesst sich aber nicht laden. Unter Linux heisst das
    # fast immer: keine erreichbare X11-Sitzung. pynput meldet das als
    # ImportError ("failed to acquire X connection"), und ImportError ist
    # auch die Oberklasse von ModuleNotFoundError - die erste Fassung warf
    # deshalb beide Faelle in einen Topf und riet zu "pip install pynput".
    #
    # Auf dem Linux-Pruefstand war pynput in Fassung 1.8.2 installiert und
    # bekam trotzdem diesen Rat. Wer ihm folgt, installiert etwas
    # Vorhandenes neu, sieht dieselbe Meldung und sucht die Ursache danach
    # an der falschen Stelle. Die Reihenfolge der beiden Zweige ist Absicht:
    # der engere zuerst.
    raise RuntimeError(
        f"pynput ist installiert, laesst sich aber nicht laden: {exc}. "
        "Unter Linux braucht es eine erreichbare X11-Sitzung - DISPLAY muss "
        "gesetzt sein. Unter Wayland ist das Einspeisen von Eingaben "
        "gesperrt."
    ) from exc


def _build_key_map() -> dict[str, object]:
    """Kanonische Namen auf pynput-Tasten abbilden.

    Bewusst ueber getattr: pynput kennt je nach Plattform nicht jede Taste.
    Unter macOS fehlen zum Beispiel Einfg und Druck. Ein fehlender Eintrag
    fuehrt dann zu einer sauberen Meldung statt zu einem Absturz beim Import.
    """
    mapping: dict[str, object] = {}

    simple = {
        "backspace": "backspace", "tab": "tab", "enter": "enter",
        "shift": "shift", "ctrl": "ctrl", "alt": "alt", "cmd": "cmd",
        "win": "cmd",  # Windows-Taste und Command-Taste sind dieselbe Rolle
        "esc": "esc", "space": "space",
        "pageup": "page_up", "pagedown": "page_down",
        "end": "end", "home": "home",
        "left": "left", "up": "up", "right": "right", "down": "down",
        "insert": "insert", "delete": "delete", "printscreen": "print_screen",
        "capslock": "caps_lock", "apps": "menu",
        "volumeup": "media_volume_up", "volumedown": "media_volume_down",
        "volumemute": "media_volume_mute",
        "medianext": "media_next", "mediaprev": "media_previous",
        "mediaplaypause": "media_play_pause",
    }
    for name, attr in simple.items():
        key = getattr(Key, attr, None)
        if key is not None:
            mapping[name] = key

    for i in range(1, 13):
        key = getattr(Key, f"f{i}", None)
        if key is not None:
            mapping[f"f{i}"] = key

    for char in "abcdefghijklmnopqrstuvwxyz0123456789":
        mapping[char] = KeyCode.from_char(char)

    return mapping


class PortableBackend(InputBackend):
    """Eingaben ueber pynput."""

    name = "pynput (macOS/Linux)"

    #: Wie lange die Bildschirmgroesse gueltig bleibt, bevor sie neu ermittelt
    #: wird. Die Abfrage kostet hier deutlich mehr als unter Windows, wird aber
    #: bei jeder Mausbewegung gebraucht - ohne diesen Puffer waere das Touchpad
    #: spuerbar traege.
    BOUNDS_TTL = 5.0

    def __init__(self) -> None:
        super().__init__()
        self._mouse = MouseController()
        self._keyboard = KeyboardController()
        self._key_map = _build_key_map()
        self._bounds: tuple[int, int, int, int] | None = None
        self._bounds_time = 0.0
        self._bounds_lock = threading.Lock()

    # --- Zeiger -------------------------------------------------------------

    def cursor_pos(self) -> tuple[int, int]:
        x, y = self._mouse.position
        return (int(x), int(y))

    def set_cursor_pos(self, x: int, y: int) -> None:
        self._mouse.position = (int(x), int(y))

    def screen_bounds(self) -> tuple[int, int, int, int]:
        now = time.monotonic()
        with self._bounds_lock:
            if self._bounds is not None and now - self._bounds_time < self.BOUNDS_TTL:
                return self._bounds

        bounds = self._query_bounds()
        with self._bounds_lock:
            self._bounds = bounds
            self._bounds_time = now
        return bounds

    def _query_bounds(self) -> tuple[int, int, int, int]:
        """Flaeche aller Monitore ueber mss ermitteln.

        mss ist ohnehin fuer die Bildschirmaufnahme an Bord und liefert die
        Angabe auf allen drei Plattformen einheitlich. Eintrag 0 in der Liste
        ist die Gesamtflaeche.
        """
        try:
            import mss

            with mss.mss() as sct:
                virtual = sct.monitors[0]
                return (virtual["left"], virtual["top"],
                        virtual["width"], virtual["height"])
        except Exception as exc:
            log.warning("Bildschirmgroesse nicht ermittelbar (%s) - nehme 1920x1080", exc)
            return (0, 0, 1920, 1080)

    # --- Maus ---------------------------------------------------------------

    def _press_button(self, button: str, down: bool) -> None:
        btn = {"left": Button.left, "right": Button.right, "middle": Button.middle}[button]
        if down:
            self._mouse.press(btn)
        else:
            self._mouse.release(btn)

    def _wheel(self, notches: int, horizontal: bool) -> None:
        if horizontal:
            self._mouse.scroll(notches, 0)
        else:
            self._mouse.scroll(0, notches)

    # --- Tastatur -----------------------------------------------------------

    def _tap_key(self, name: str, down: bool) -> bool:
        key = self._key_map.get(name)
        if key is None:
            log.warning("Taste auf dieser Plattform nicht verfuegbar: %r", name)
            return False
        try:
            if down:
                self._keyboard.press(key)
            else:
                self._keyboard.release(key)
            return True
        except Exception as exc:
            # Unter macOS ohne Bedienungshilfen-Freigabe und unter Wayland
            # scheitert das Einspeisen. Ein Hinweis ist hier deutlich mehr
            # wert als ein verschlucktes Problem.
            log.warning("Taste %r konnte nicht gesendet werden: %s", name, exc)
            return False

    def type_text(self, text: str) -> None:
        """Text tippen.

        pynput reicht den Text als Unicode an das Betriebssystem weiter, unter
        macOS ueber CGEventKeyboardSetUnicodeString und unter X11 ueber
        voruebergehend umbelegte Keycodes. Umlaute funktionieren damit
        unabhaengig vom eingestellten Tastaturlayout.
        """
        if not text:
            return
        try:
            self._keyboard.type(text)
        except Exception as exc:
            log.warning("Text konnte nicht getippt werden: %s", exc)
