"""Fenster nach vorn holen - der Rueckweg aus allem, was das Portal verdeckt.

Dies ist bewusst das erste Stueck der Fremd-App-Anbindung. Wer zuerst das
Starten baut, kann sich auf dem Surface an der Wand aussperren: ein
Kioskfenster liegt ueber allem, die Fernbedienung schickt ins Leere, und vor
Ort steht man mit einem schwarzen Bildschirm. Der Rueckweg muss also da
sein, bevor es einen Hinweg gibt.

Der zweite Anlass ist naeher: der Knopf *Kiosk* schickt F11, und Tasten
landen im Fenster mit dem Tastaturfokus. Liegt der woanders, passiert
nichts - genau das ist im Betrieb aufgefallen. Anders als bei Play/Pause
laesst sich das nicht ueber die Verbindung loesen: `requestFullscreen()`
verlangt eine echte Benutzergeste, und eine Netzwerknachricht ist keine.
Bleibt nur, das Fenster zuerst nach vorn zu holen.

Jedes System macht das anders; die Unterschiede stehen hier an einer Stelle
beisammen, wie in inputs/ und display.py auch.
"""

from __future__ import annotations

import logging
import platform
import shutil
import subprocess

log = logging.getLogger(__name__)

#: Woran das Portalfenster zu erkennen ist - der Titel der Seite.
PORTAL_TITEL = "ZuseRemote"


def bring_to_front(titel_teil: str = PORTAL_TITEL) -> tuple[bool, str]:
    """Ein Fenster mit diesem Text im Titel nach vorn holen.

    Gibt (Erfolg, Meldung) zurueck. Die Meldung ist fuer den Anwender
    gedacht und sagt im Fehlerfall, woran es lag.
    """
    system = platform.system()
    if system == "Windows":
        return _windows_nach_vorn(titel_teil)
    if system == "Darwin":
        return _macos_nach_vorn(titel_teil)
    return _linux_nach_vorn(titel_teil)


# --- Windows ----------------------------------------------------------------

def _windows_nach_vorn(titel_teil: str) -> tuple[bool, str]:
    """Fenster suchen und in den Vordergrund zwingen.

    SetForegroundWindow allein reicht nicht. Windows laesst einen Prozess,
    der gerade nicht im Vordergrund ist, ein fremdes Fenster normalerweise
    nicht nach vorn holen - das soll verhindern, dass Programme sich
    ungefragt vordraengeln. Der uebliche Ausweg: den eigenen Eingabestrang
    kurz an den des aktuellen Vordergrundfensters haengen, dann gilt man als
    berechtigt. Danach wird die Verbindung wieder geloest.
    """
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    SW_RESTORE = 9
    treffer: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def sammeln(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        laenge = user32.GetWindowTextLengthW(hwnd)
        if laenge <= 0:
            return True
        puffer = ctypes.create_unicode_buffer(laenge + 1)
        user32.GetWindowTextW(hwnd, puffer, laenge + 1)
        if titel_teil.lower() in puffer.value.lower():
            treffer.append(hwnd)
        return True

    user32.EnumWindows(sammeln, 0)
    if not treffer:
        return False, f"Kein Fenster mit \u201e{titel_teil}\u201c im Titel gefunden"

    hwnd = treffer[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)

    if user32.SetForegroundWindow(hwnd):
        return True, ""

    # Zweiter Anlauf ueber den angehaengten Eingabestrang.
    vordergrund = user32.GetForegroundWindow()
    fremder = user32.GetWindowThreadProcessId(vordergrund, None)
    eigener = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(eigener, fremder, True)
    try:
        user32.ShowWindow(hwnd, SW_RESTORE)
        geschafft = bool(user32.SetForegroundWindow(hwnd))
        user32.BringWindowToTop(hwnd)
    finally:
        user32.AttachThreadInput(eigener, fremder, False)

    if geschafft:
        return True, ""
    return False, "Windows hat das Nachvornholen abgelehnt"


# --- macOS ------------------------------------------------------------------

def _macos_nach_vorn(titel_teil: str) -> tuple[bool, str]:
    """Ueber AppleScript den Browser aktivieren.

    Ungenauer als unter Windows: macOS bringt die ganze Anwendung nach vorn,
    nicht das einzelne Fenster. Fuer den Zweck genuegt das - auf dem
    Fernsehgeraet laeuft ohnehin nur ein Browserfenster. Ungeprueft, hier
    steht kein Mac.
    """
    for anwendung in ("Google Chrome", "Microsoft Edge", "Chromium", "Safari"):
        skript = f'tell application "{anwendung}" to activate'
        try:
            ergebnis = subprocess.run(["osascript", "-e", skript],
                                      capture_output=True, timeout=6)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if ergebnis.returncode == 0:
            return True, ""
    return False, "Kein Browser liess sich aktivieren"


# --- Linux ------------------------------------------------------------------

def _linux_nach_vorn(titel_teil: str) -> tuple[bool, str]:
    """wmctrl oder xdotool, je nachdem was da ist.

    Beide sind Zusatzpakete und fehlen oft. Dann wird das ehrlich gemeldet,
    statt still nichts zu tun - ein Knopf, der schweigend versagt, ist
    schlimmer als einer, der sagt was fehlt. Unter Wayland gibt es ohnehin
    keinen allgemeinen Weg; dort muss der Anwender selbst umschalten.
    """
    if shutil.which("wmctrl"):
        ergebnis = subprocess.run(["wmctrl", "-a", titel_teil],
                                  capture_output=True, timeout=6)
        if ergebnis.returncode == 0:
            return True, ""
        return False, f"wmctrl fand kein Fenster \u201e{titel_teil}\u201c"

    if shutil.which("xdotool"):
        ergebnis = subprocess.run(
            ["xdotool", "search", "--name", titel_teil, "windowactivate"],
            capture_output=True, timeout=6)
        if ergebnis.returncode == 0:
            return True, ""
        return False, f"xdotool fand kein Fenster \u201e{titel_teil}\u201c"

    return False, "Weder wmctrl noch xdotool installiert"
