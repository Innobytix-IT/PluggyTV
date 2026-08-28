"""Gemeinsame Grundlage aller Eingabe-Backends.

Hier steht alles, was auf jeder Plattform gleich ist: die kanonischen
Tastennamen, das Aufsummieren von Bruchteilen bei Maus und Mausrad sowie das
Begrenzen des Zeigers auf die tatsaechliche Bildschirmflaeche. Die Backends in
win32.py und portable.py fuellen nur noch die plattformabhaengigen Luecken.
"""

from __future__ import annotations

import abc
import logging
import threading

log = logging.getLogger(__name__)

#: Kanonische Tastennamen. Die Oberflaeche schickt ausschliesslich diese
#: Bezeichner; jedes Backend uebersetzt sie in das, was die Plattform versteht.
#: Buchstaben und Ziffern kommen direkt als "a" bis "z" und "0" bis "9".
KEY_NAMES = frozenset({
    "backspace", "tab", "enter", "shift", "ctrl", "alt", "cmd", "esc", "space",
    "pageup", "pagedown", "end", "home",
    "left", "up", "right", "down",
    "insert", "delete", "printscreen", "capslock", "apps", "win",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "volumeup", "volumedown", "volumemute",
    "medianext", "mediaprev", "mediaplaypause", "mediastop",
    "browserback", "browserforward", "browserrefresh",
} | set("abcdefghijklmnopqrstuvwxyz0123456789"))

#: Pixel Fingerbewegung auf dem Touchpad pro Mausrad-Raste.
SCROLL_PIXELS_PER_NOTCH = 18.0


class Accumulator:
    """Sammelt Nachkommastellen ueber mehrere Aufrufe hinweg.

    Das Touchpad im Browser liefert Bruchteile von Pixeln. Wuerde man jeden
    Wert einzeln runden, ginge langsames Schieben vollstaendig verloren - der
    Zeiger bliebe einfach stehen. Hier summiert sich der Rest auf, bis ein
    ganzer Schritt daraus geworden ist.
    """

    def __init__(self) -> None:
        self._x = 0.0
        self._y = 0.0
        self._lock = threading.Lock()

    def take(self, dx: float, dy: float) -> tuple[int, int]:
        """Bruchteile hinzufuegen und die darin enthaltenen ganzen Schritte
        herausnehmen."""
        with self._lock:
            self._x += dx
            self._y += dy
            whole_x, whole_y = int(self._x), int(self._y)
            self._x -= whole_x
            self._y -= whole_y
            return whole_x, whole_y

    def reset(self) -> None:
        with self._lock:
            self._x = self._y = 0.0


class InputBackend(abc.ABC):
    """Schnittstelle, die der Server zur Steuerung von Maus und Tastatur nutzt.

    Die oeffentlichen Methoden sind hier bereits fertig implementiert und
    stuetzen sich auf eine Handvoll abstrakter Bausteine. Ein neues Backend
    muss deshalb nur diese Bausteine liefern, nicht die gesamte Logik.
    """

    #: Klarname fuer Protokoll und Statusanzeige.
    name: str = "unbekannt"

    def __init__(self) -> None:
        self._move_accum = Accumulator()
        self._scroll_accum = Accumulator()

    # --- Von den Backends zu liefern ----------------------------------------

    @abc.abstractmethod
    def cursor_pos(self) -> tuple[int, int]:
        """Aktuelle Zeigerposition in Bildschirmkoordinaten."""

    @abc.abstractmethod
    def set_cursor_pos(self, x: int, y: int) -> None:
        """Zeiger auf eine Bildschirmkoordinate setzen."""

    @abc.abstractmethod
    def screen_bounds(self) -> tuple[int, int, int, int]:
        """Flaeche aller Monitore zusammen: (links, oben, breite, hoehe)."""

    @abc.abstractmethod
    def _press_button(self, button: str, down: bool) -> None:
        """Eine Maustaste druecken oder loslassen."""

    @abc.abstractmethod
    def _wheel(self, notches: int, horizontal: bool) -> None:
        """Mausrad um ganze Rasten drehen. Positiv = hoch beziehungsweise rechts."""

    @abc.abstractmethod
    def _tap_key(self, name: str, down: bool) -> bool:
        """Eine benannte Taste druecken oder loslassen."""

    @abc.abstractmethod
    def type_text(self, text: str) -> None:
        """Text tippen - muss Umlaute und Sonderzeichen beherrschen."""

    # --- Fuer alle Plattformen gleich ---------------------------------------

    def move_relative(self, dx: float, dy: float) -> None:
        """Zeiger um dx/dy verschieben.

        Bewusst ueber Lesen und Setzen der absoluten Position statt ueber ein
        relatives Ereignis: auf relative Bewegungen wendet das Betriebssystem
        seine Zeigerbeschleunigung an. Dieselbe Fingerbewegung landet dann je
        nach Geschwindigkeit woanders, was sich beim Zielen auf einen Schalter
        unbrauchbar anfuehlt.
        """
        step_x, step_y = self._move_accum.take(dx, dy)
        if step_x == 0 and step_y == 0:
            return

        cur_x, cur_y = self.cursor_pos()
        left, top, width, height = self.screen_bounds()
        new_x = max(left, min(left + width - 1, cur_x + step_x))
        new_y = max(top, min(top + height - 1, cur_y + step_y))
        self.set_cursor_pos(int(new_x), int(new_y))

    def move_absolute(self, x: int, y: int) -> None:
        """Zeiger auf eine feste Koordinate setzen - fuer Tippen ins Bild."""
        left, top, width, height = self.screen_bounds()
        self._move_accum.reset()
        self.set_cursor_pos(
            max(left, min(left + width - 1, int(x))),
            max(top, min(top + height - 1, int(y))),
        )

    def click(self, button: str = "left", double: bool = False) -> None:
        """Maustaste antippen."""
        if button not in ("left", "right", "middle"):
            log.warning("Unbekannte Maustaste: %r", button)
            return
        repeats = 2 if double else 1
        for _ in range(repeats):
            self._press_button(button, down=True)
            self._press_button(button, down=False)

    def mouse_down(self, button: str = "left") -> None:
        """Maustaste halten - fuer Ziehen und Markieren."""
        if button in ("left", "right", "middle"):
            self._press_button(button, down=True)

    def mouse_up(self, button: str = "left") -> None:
        """Gehaltene Maustaste loslassen."""
        if button in ("left", "right", "middle"):
            self._press_button(button, down=False)

    def scroll(self, pixels: float, horizontal: bool = False) -> None:
        """Mausrad drehen; uebergeben wird die Fingerbewegung in Pixeln.

        Positiv bedeutet nach oben beziehungsweise nach rechts. Die Oberflaeche
        schickt die rohe Fingerbewegung: zwei Finger nach unten ziehen den
        Inhalt mit nach unten, blaettert also nach oben - dasselbe Verhalten
        wie auf dem Handy selbst.
        """
        notches_x, notches_y = self._scroll_accum.take(
            pixels / SCROLL_PIXELS_PER_NOTCH if horizontal else 0.0,
            0.0 if horizontal else pixels / SCROLL_PIXELS_PER_NOTCH,
        )
        notches = notches_x if horizontal else notches_y
        if notches:
            self._wheel(notches, horizontal)

    def press(self, name: str) -> bool:
        """Eine benannte Taste antippen."""
        name = name.lower()
        if name not in KEY_NAMES:
            log.warning("Unbekannte Taste: %r", name)
            return False
        return self._tap_key(name, down=True) and self._tap_key(name, down=False)

    def hotkey(self, *names: str) -> bool:
        """Tastenkombination, etwa hotkey("ctrl", "shift", "esc").

        Alle Tasten der Reihe nach druecken, dann in umgekehrter Reihenfolge
        loslassen - genau so, wie ein Mensch es tut.
        """
        lowered = [n.lower() for n in names]
        unknown = [n for n in lowered if n not in KEY_NAMES]
        if unknown:
            log.warning("Unbekannte Tasten in Kombination: %s", ", ".join(unknown))
            return False

        pressed: list[str] = []
        try:
            for name in lowered:
                if not self._tap_key(name, down=True):
                    return False
                pressed.append(name)
        finally:
            # Auch bei einem Fehler mittendrin duerfen keine Tasten haengen
            # bleiben - eine klemmende Strg-Taste macht den PC unbedienbar.
            for name in reversed(pressed):
                self._tap_key(name, down=False)
        return True
