"""Eingabe-Backend fuer Windows ueber SendInput.

Auf der Hauptplattform des Projekts - dem Surface - wird die Windows-API
direkt angesprochen statt ueber eine Bibliothek. Die Gruende:

* pyautogui legt nach jedem Aufruf eine Zwangspause ein (PAUSE = 0.1 s). Bei
  einer Fernsteuerung, die pro Sekunde dutzende Mausereignisse verarbeitet,
  war das im Vorgaengerprojekt der eigentliche Bremsklotz.
* pyautogui.write() kann keine Umlaute. Der Weg ueber KEYEVENTF_UNICODE hier
  tippt jedes Zeichen, das sich in UTF-16 darstellen laesst - auch Emoji.
* Ohne pyautogui und dessen Abhaengigkeiten schrumpft die fertige .exe
  deutlich.
"""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

from .base import InputBackend

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)

# --- Konstanten der Windows-API ---------------------------------------------

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

WHEEL_DELTA = 120

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

ULONG_PTR = wintypes.WPARAM  # zeigergross: 32 oder 64 Bit


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUTunion(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTunion)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT

# --- Tastenzuordnung --------------------------------------------------------

VK: dict[str, int] = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "shift": 0x10, "ctrl": 0x11,
    "alt": 0x12, "capslock": 0x14, "esc": 0x1B, "space": 0x20,
    "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E,
    "win": 0x5B, "cmd": 0x5B, "apps": 0x5D,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF,
    "medianext": 0xB0, "mediaprev": 0xB1, "mediastop": 0xB2, "mediaplaypause": 0xB3,
    "browserback": 0xA6, "browserforward": 0xA7, "browserrefresh": 0xA8,
}
# Buchstaben und Ziffern tragen in Windows den Code ihres Grossbuchstabens.
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})

#: Tasten, die das Bit fuer "erweitert" brauchen. Ohne dieses Bit verwechseln
#: manche Programme die Pfeiltasten mit denen des Ziffernblocks.
EXTENDED_KEYS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,   # Bild/Pos1/Ende/Pfeile
    0x2C, 0x2D, 0x2E,                                  # Druck/Einfg/Entf
    0x5B, 0x5C, 0x5D,                                  # Windows-Tasten
    0xA6, 0xA7, 0xA8,                                  # Browser-Tasten
    0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3,          # Medientasten
}

_BUTTON_FLAGS = {
    ("left", True): MOUSEEVENTF_LEFTDOWN,
    ("left", False): MOUSEEVENTF_LEFTUP,
    ("right", True): MOUSEEVENTF_RIGHTDOWN,
    ("right", False): MOUSEEVENTF_RIGHTUP,
    ("middle", True): MOUSEEVENTF_MIDDLEDOWN,
    ("middle", False): MOUSEEVENTF_MIDDLEUP,
}


def enable_dpi_awareness() -> None:
    """Dem Prozess echte Pixelkoordinaten geben.

    Ohne diesen Aufruf liefert Windows einem nicht DPI-bewussten Programm
    hochskalierte Fantasiewerte. Auf einem Surface mit 200 Prozent Skalierung
    landet der Zeiger dann an der falschen Stelle und die Bildschirmaufnahme
    zeigt nur einen Ausschnitt. Muss vor dem ersten Fenster- oder
    Aufnahmezugriff erfolgen.
    """
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE, ab Windows 8.1
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        try:
            user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            log.warning("DPI-Bewusstsein konnte nicht gesetzt werden")


class Win32Backend(InputBackend):
    """Eingaben ueber SendInput."""

    name = "Windows (SendInput)"

    def __init__(self) -> None:
        super().__init__()
        enable_dpi_awareness()

    # --- Zeiger -------------------------------------------------------------

    def cursor_pos(self) -> tuple[int, int]:
        point = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(point)):
            return (0, 0)
        return (point.x, point.y)

    def set_cursor_pos(self, x: int, y: int) -> None:
        user32.SetCursorPos(int(x), int(y))

    def screen_bounds(self) -> tuple[int, int, int, int]:
        return (
            user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
            user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
            user32.GetSystemMetrics(SM_CXVIRTUALSCREEN),
            user32.GetSystemMetrics(SM_CYVIRTUALSCREEN),
        )

    # --- Maus ---------------------------------------------------------------

    def _press_button(self, button: str, down: bool) -> None:
        flag = _BUTTON_FLAGS.get((button, down))
        if flag is not None:
            _send(_mouse_event(flag))

    def _wheel(self, notches: int, horizontal: bool) -> None:
        flag = MOUSEEVENTF_HWHEEL if horizontal else MOUSEEVENTF_WHEEL
        _send(_mouse_event(flag, mouse_data=notches * WHEEL_DELTA))

    # --- Tastatur -----------------------------------------------------------

    def _tap_key(self, name: str, down: bool) -> bool:
        vk = VK.get(name)
        if vk is None:
            log.warning("Taste unter Windows nicht zugeordnet: %r", name)
            return False
        return _send(_key_event(vk, keyup=not down))

    def type_text(self, text: str) -> None:
        """Text zeichenweise tippen - unabhaengig vom Tastaturlayout.

        Ueber KEYEVENTF_UNICODE wird das Zeichen selbst uebergeben statt einer
        Taste. Damit funktionieren Umlaute, Anfuehrungszeichen und alles
        weitere, woran pyautogui.write() gescheitert ist. Zeichen ausserhalb
        der Basic Multilingual Plane, etwa Emoji, bestehen in UTF-16 aus zwei
        Ersatzzeichen; beide muessen gesendet werden.
        """
        if not text:
            return

        events: list[INPUT] = []
        for char in text:
            if char in ("\n", "\r"):
                events += [_key_event(VK["enter"]), _key_event(VK["enter"], keyup=True)]
                continue
            if char == "\t":
                events += [_key_event(VK["tab"]), _key_event(VK["tab"], keyup=True)]
                continue
            for unit in _utf16_units(char):
                events.append(_unicode_event(unit))
                events.append(_unicode_event(unit, keyup=True))

        # In Haeppchen senden: sehr lange Ketten blockieren die
        # Eingabewarteschlange von Windows spuerbar.
        for start in range(0, len(events), 64):
            _send(*events[start:start + 64])


# --- Hilfsfunktionen --------------------------------------------------------

def _send(*inputs: INPUT) -> bool:
    """Ereignisse an Windows uebergeben.

    Anders als im Vorgaengerprojekt wird ein Fehlschlag protokolliert statt
    von einem nackten "except: pass" verschluckt. Haeufigste Ursache ist ein
    Programm mit Administratorrechten im Vordergrund: Windows blockiert dann
    die Eingabe (UIPI), und ohne diese Meldung sucht man den Fehler stundenlang
    an der falschen Stelle.
    """
    count = len(inputs)
    array = (INPUT * count)(*inputs)
    sent = user32.SendInput(count, array, ctypes.sizeof(INPUT))
    if sent != count:
        err = ctypes.get_last_error()
        hint = (" - vermutlich hat ein Programm mit Administratorrechten den Fokus"
                if err == 5 else "")
        log.warning("SendInput nahm nur %d von %d Ereignissen an (Fehler %d)%s",
                    sent, count, err, hint)
        return False
    return True


def _mouse_event(flags: int, mouse_data: int = 0) -> INPUT:
    return INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(dx=0, dy=0, mouseData=mouse_data & 0xFFFFFFFF,
                      dwFlags=flags, time=0, dwExtraInfo=0),
    )


def _key_event(vk: int, keyup: bool = False) -> INPUT:
    flags = KEYEVENTF_KEYUP if keyup else 0
    if vk in EXTENDED_KEYS:
        flags |= KEYEVENTF_EXTENDEDKEY
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0),
    )


def _unicode_event(unit: int, keyup: bool = False) -> INPUT:
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if keyup else 0)
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(wVk=0, wScan=unit, dwFlags=flags, time=0, dwExtraInfo=0),
    )


def _utf16_units(char: str) -> list[int]:
    """Zeichen in seine UTF-16-Einheiten zerlegen."""
    encoded = char.encode("utf-16-le")
    return [int.from_bytes(encoded[i:i + 2], "little")
            for i in range(0, len(encoded), 2)]
