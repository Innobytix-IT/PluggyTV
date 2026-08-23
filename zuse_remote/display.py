"""Umschalten zwischen Notebook-Bildschirm und Fernseher.

Das gab es im Vorgaengerprojekt schon, unter
``Zusatzscripte\\Scripts\\Monitor_Toggle_Worker.ps1``: ein Klick schaltete mit
``DisplaySwitch.exe /external`` das Surface-Display aus, ein weiterer mit
``/clone`` wieder an.

Die automatische Rueckschaltung, wenn der Fernseher ausgeht, funktionierte
dort allerdings nie. Im mitgeschriebenen Protokoll steht der Grund
unmissverstaendlich::

    00:53:32  Display auf EXTERNAL geschaltet
    00:53:33  POLLING: Gefundene Monitore = 1
    00:53:33  ERKENNUNG: Nur noch ein Monitor erkannt. Schalte zurueck.
    00:53:34  Display auf CLONE geschaltet

Die Umschaltung sprang also jede Sekunde von selbst zurueck. Der Fehler: nach
``/external`` meldet Windows genau einen Monitor - das ist der *erwartete*
Zustand, nicht "Fernseher weg". Verglichen wurde aber gegen die feste Zahl 1.
Die letzte Fassung des Skripts endet konsequenterweise mit dem Eintrag
"Polling-Logik ist unzuverlaessig. Breche ab."

Hier wird es anders gemacht - und zwar an der Stelle, an der es schiefging:

* Verglichen wird gegen den Zustand **nach** dem Umschalten, nicht gegen eine
  feste Zahl. Zurueckgeschaltet wird erst, wenn ein Anschluss verschwindet,
  der beim Einschalten des Fernsehmodus noch da war.
* Verglichen werden **Namen von Anschluessen**, nicht deren Anzahl. Ob gerade
  einer oder drei Bildschirme aktiv sind, ist voellig unerheblich; wichtig ist
  allein, ob genau der Ausgang weg ist, an dem der Fernseher haengt.
* Abgefragt wird ueber ``EnumDisplayDevices``. Das alte
  ``Win32_DesktopMonitor`` aus WMI zaehlt je nach Treiber ganz
  unterschiedliche Dinge und ist dafuer schlicht ungeeignet.

Nachgesehen wird weiterhin in regelmaessigen Abstaenden (siehe watcher.py) -
das Pollen an sich war nie das Problem, sondern die Frage, die dabei gestellt
wurde. ``EnumDisplayDevices`` kostet Bruchteile einer Millisekunde.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from enum import Enum

log = logging.getLogger(__name__)


class Mode(str, Enum):
    """Anzeigemodus."""

    CLONE = "clone"          # beide Bildschirme zeigen dasselbe
    EXTERNAL = "external"    # nur der Fernseher, Notebook-Display aus
    EXTEND = "extend"        # erweiterter Desktop
    INTERNAL = "internal"    # nur das Notebook-Display

    @property
    def label(self) -> str:
        return {
            Mode.CLONE: "Beide (dupliziert)",
            Mode.EXTERNAL: "Nur Fernseher",
            Mode.EXTEND: "Erweitert",
            Mode.INTERNAL: "Nur Notebook",
        }[self]


@dataclass(frozen=True)
class DisplayDevice:
    """Ein aktives Anzeigegeraet."""

    name: str          # z. B. "\\\\.\\DISPLAY1"
    description: str   # z. B. "Intel(R) Iris(R) Xe Graphics"
    primary: bool


# --- Windows ----------------------------------------------------------------

def _windows_devices() -> list[DisplayDevice]:
    """Aktive Anzeigegeraete ueber EnumDisplayDevices auflisten."""
    import ctypes
    from ctypes import wintypes

    class DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("DeviceName", wintypes.WCHAR * 32),
            ("DeviceString", wintypes.WCHAR * 128),
            ("StateFlags", wintypes.DWORD),
            ("DeviceID", wintypes.WCHAR * 128),
            ("DeviceKey", wintypes.WCHAR * 128),
        ]

    DISPLAY_DEVICE_ACTIVE = 0x00000001
    DISPLAY_DEVICE_PRIMARY_DEVICE = 0x00000004

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    devices: list[DisplayDevice] = []

    index = 0
    while True:
        device = DISPLAY_DEVICEW()
        device.cb = ctypes.sizeof(DISPLAY_DEVICEW)
        if not user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
            break
        index += 1
        # Nur was tatsaechlich zum Desktop gehoert. Ohne diese Pruefung
        # tauchen auch abgemeldete und virtuelle Geraete auf - der Grund,
        # warum die alte WMI-Zaehlung nie stabile Werte lieferte.
        if device.StateFlags & DISPLAY_DEVICE_ACTIVE:
            devices.append(DisplayDevice(
                name=device.DeviceName,
                description=device.DeviceString,
                primary=bool(device.StateFlags & DISPLAY_DEVICE_PRIMARY_DEVICE),
            ))

    return devices


def _windows_layout() -> list[tuple[str, int, int, int, int]]:
    """Lage und Groesse jeder aktiven Anzeige: (Name, x, y, Breite, Hoehe)."""
    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * 32),
            ("dmSpecVersion", wintypes.WORD),
            ("dmDriverVersion", wintypes.WORD),
            ("dmSize", wintypes.WORD),
            ("dmDriverExtra", wintypes.WORD),
            ("dmFields", wintypes.DWORD),
            ("dmPositionX", ctypes.c_long),
            ("dmPositionY", ctypes.c_long),
            ("dmDisplayOrientation", wintypes.DWORD),
            ("dmDisplayFixedOutput", wintypes.DWORD),
            ("dmColor", ctypes.c_short),
            ("dmDuplex", ctypes.c_short),
            ("dmYResolution", ctypes.c_short),
            ("dmTTOption", ctypes.c_short),
            ("dmCollate", ctypes.c_short),
            ("dmFormName", wintypes.WCHAR * 32),
            ("dmLogPixels", wintypes.WORD),
            ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD),
            ("dmPelsHeight", wintypes.DWORD),
            ("dmDisplayFlags", wintypes.DWORD),
            ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD),
            ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD),
            ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD),
            ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD),
            ("dmPanningHeight", wintypes.DWORD),
        ]

    ENUM_CURRENT_SETTINGS = -1
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    layout = []

    for device in _windows_devices():
        mode = DEVMODEW()
        mode.dmSize = ctypes.sizeof(DEVMODEW)
        if user32.EnumDisplaySettingsW(device.name, ENUM_CURRENT_SETTINGS,
                                       ctypes.byref(mode)):
            layout.append((device.name, mode.dmPositionX, mode.dmPositionY,
                           mode.dmPelsWidth, mode.dmPelsHeight))
    return layout


def _windows_detect_mode() -> Mode | None:
    """Erraten, welcher Anzeigemodus gerade eingestellt ist.

    DisplaySwitch.exe kann man nichts fragen, es nimmt nur Befehle entgegen.
    Aus der Lage der Bildschirme laesst sich der Modus aber ablesen: liegen
    alle an derselben Stelle, ist dupliziert; liegen sie nebeneinander, ist
    erweitert.

    Wichtig, weil sonst pauschal auf "dupliziert" zurueckgeschaltet wuerde -
    und wer seine beiden Bildschirme erweitert betreibt, findet sie nach dem
    Fernsehabend anders vor, als er sie verlassen hat.
    """
    layout = _windows_layout()
    if not layout:
        return None
    if len(layout) == 1:
        return None  # nur ein Bildschirm - nicht entscheidbar, also nichts merken

    positionen = {(x, y) for _, x, y, _, _ in layout}
    return Mode.CLONE if len(positionen) == 1 else Mode.EXTEND


def _windows_switch(mode: Mode) -> bool:
    """DisplaySwitch.exe aufrufen."""
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                       "System32", "DisplaySwitch.exe")
    if not os.path.exists(exe):
        log.error("DisplaySwitch.exe nicht gefunden unter %s", exe)
        return False

    try:
        subprocess.run([exe, f"/{mode.value}"], check=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except (subprocess.SubprocessError, OSError) as exc:
        log.error("Umschalten auf %s fehlgeschlagen: %s", mode.value, exc)
        return False


# --- Linux ------------------------------------------------------------------

def _linux_devices() -> list[DisplayDevice]:
    """Angeschlossene Ausgaenge ueber xrandr auflisten."""
    if not shutil.which("xrandr"):
        return []
    try:
        output = subprocess.run(["xrandr", "--query"], capture_output=True,
                                text=True, timeout=10).stdout
    except (subprocess.SubprocessError, OSError):
        return []

    devices = []
    for line in output.splitlines():
        if " connected" not in line:
            continue
        name = line.split()[0]
        devices.append(DisplayDevice(name=name, description=name,
                                     primary="primary" in line))
    return devices


def _linux_switch(mode: Mode) -> bool:
    """Mit xrandr umschalten.

    Absichtlich einfach gehalten: der erste Ausgang gilt als eingebaut, die
    uebrigen als extern. Fuer aufwendigere Aufbauten ist ein eigenes
    xrandr-Profil die bessere Wahl.
    """
    if not shutil.which("xrandr"):
        log.error("xrandr nicht gefunden - Umschalten unter Linux nicht moeglich")
        return False

    devices = _linux_devices()
    if len(devices) < 2:
        log.warning("Weniger als zwei Ausgaenge angeschlossen")
        return False

    internal, externals = devices[0].name, [d.name for d in devices[1:]]
    command = ["xrandr"]

    if mode is Mode.EXTERNAL:
        command += ["--output", internal, "--off"]
        for name in externals:
            command += ["--output", name, "--auto"]
    elif mode is Mode.INTERNAL:
        command += ["--output", internal, "--auto"]
        for name in externals:
            command += ["--output", name, "--off"]
    elif mode is Mode.CLONE:
        command += ["--output", internal, "--auto"]
        for name in externals:
            command += ["--output", name, "--auto", "--same-as", internal]
    else:  # EXTEND
        command += ["--output", internal, "--auto"]
        previous = internal
        for name in externals:
            command += ["--output", name, "--auto", "--right-of", previous]
            previous = name

    try:
        subprocess.run(command, check=True, timeout=15)
        return True
    except (subprocess.SubprocessError, OSError) as exc:
        log.error("xrandr fehlgeschlagen: %s", exc)
        return False


# --- Gemeinsame Schnittstelle -----------------------------------------------

class DisplayController:
    """Schaltet die Anzeige um und merkt sich den Zustand.

    Der Zustand wird im Arbeitsspeicher gehalten, nicht in einer Datei unter
    %TEMP% wie im Vorgaengerprojekt. Dort blieb naemlich eine verwaiste
    Statusdatei liegen, sobald das Skript einmal abstuerzte, und der naechste
    Klick tat dann das Falsche.
    """

    def __init__(self, tv_mode: Mode = Mode.EXTERNAL,
                 normal_mode: Mode = Mode.CLONE) -> None:
        self.tv_mode = tv_mode
        self.normal_mode = normal_mode

        #: Wohin beim Zurueckschalten. Startet mit dem eingestellten Standard
        #: und wird bei jedem Wechsel in den Fernsehmodus durch das ersetzt,
        #: was tatsaechlich vorgefunden wurde.
        self._restore_mode = normal_mode

        self._lock = threading.Lock()
        self._in_tv_mode = False
        #: Geraete, die unmittelbar nach dem Umschalten in den Fernsehmodus
        #: aktiv waren. Genau das ist der Vergleichswert, der der alten
        #: Fassung fehlte.
        self._baseline: set[str] = set()
        self._listeners: list = []

    # --- Abfragen -----------------------------------------------------------

    @property
    def supported(self) -> bool:
        if sys.platform == "win32":
            return True
        if sys.platform.startswith("linux"):
            return bool(shutil.which("xrandr"))
        return False

    @property
    def in_tv_mode(self) -> bool:
        with self._lock:
            return self._in_tv_mode

    def devices(self) -> list[DisplayDevice]:
        if sys.platform == "win32":
            return _windows_devices()
        if sys.platform.startswith("linux"):
            return _linux_devices()
        return []

    def status(self) -> dict:
        devices = self.devices()
        return {
            "supported": self.supported,
            "tv_mode": self.in_tv_mode,
            "mode_label": (self.tv_mode if self.in_tv_mode else self.normal_mode).label,
            "devices": [d.description for d in devices],
            "device_count": len(devices),
        }

    # --- Schalten -----------------------------------------------------------

    def _switch(self, mode: Mode) -> bool:
        if sys.platform == "win32":
            return _windows_switch(mode)
        if sys.platform.startswith("linux"):
            return _linux_switch(mode)
        log.warning("Anzeigeumschaltung auf %s nicht unterstuetzt", sys.platform)
        return False

    def detect_mode(self) -> Mode | None:
        """Aktuell eingestellten Modus ermitteln, soweit erkennbar."""
        if sys.platform == "win32":
            return _windows_detect_mode()
        return None

    def to_tv(self) -> bool:
        """In den Fernsehmodus schalten (eigenes Display aus).

        Verweigert den Dienst, wenn es gar keinen zweiten Bildschirm gibt.
        Ohne diese Sperre schaltet ein versehentlicher Tipp den einzigen
        vorhandenen Bildschirm ab - und danach sieht man den Knopf nicht mehr,
        mit dem man es rueckgaengig machen koennte. Auf dem Surface an der
        Wand haengt der Fernseher dran und alles ist gut; auf einem Geraet
        ohne zweiten Ausgang waere es eine Falle.
        """
        geraete = self.devices()
        if self.tv_mode is Mode.EXTERNAL and len(geraete) < 2:
            log.warning("Nur ein Bildschirm aktiv - Fernsehmodus waere ein "
                        "schwarzer Schirm ohne Rueckweg. Nicht umgeschaltet.")
            return False

        # Vorher merken, wie es eingerichtet war. Sonst landet man nach dem
        # Zurueckschalten pauschal bei "dupliziert", auch wenn die beiden
        # Bildschirme vorher erweitert nebeneinander lagen.
        vorher = self.detect_mode()

        if not self._switch(self.tv_mode):
            return False

        # Nachsehen, ob wirklich noch etwas an ist. Bleibt nichts uebrig,
        # sofort zurueck - lieber eine wirkungslose Umschaltung als ein
        # Rechner, den man nur noch blind bedienen kann.
        time.sleep(1.5)
        if not self.devices():
            log.error("Nach dem Umschalten ist kein Bildschirm mehr aktiv - "
                      "schalte sofort zurueck")
            self._switch(vorher or self.normal_mode)
            return False

        with self._lock:
            self._in_tv_mode = True
            if vorher is not None:
                self._restore_mode = vorher
            # Vergleichswert erst jetzt aufnehmen: was nach dem Umschalten
            # aktiv ist, ist der Normalzustand des Fernsehmodus.
            self._baseline = {d.name for d in self.devices()}

        log.info("Fernsehmodus an (%s), aktive Anzeigen: %s, Rueckweg: %s",
                 self.tv_mode.label, ", ".join(sorted(self._baseline)) or "keine",
                 self._restore_mode.label)
        self._notify()
        return True

    def to_normal(self, reason: str = "") -> bool:
        """Zurueck in den vorherigen Modus."""
        ziel = self._restore_mode
        if not self._switch(ziel):
            return False
        with self._lock:
            self._in_tv_mode = False
            self._baseline = set()
        log.info("Fernsehmodus aus (%s)%s", ziel.label,
                 f" - {reason}" if reason else "")
        self._notify()
        return True

    def toggle(self) -> bool:
        """Umschalten - das, was der Knopf tut."""
        return self.to_normal("Knopf gedrueckt") if self.in_tv_mode else self.to_tv()

    # --- Automatische Rueckschaltung ----------------------------------------

    def on_display_change(self) -> None:
        """Pruefen, ob der Fernseher verschwunden ist, und ggf. zurueckschalten.

        Wird vom Waechter regelmaessig aufgerufen. Zurueckgeschaltet wird nur,
        wenn tatsaechlich ein Anschluss fehlt, der beim Einschalten des
        Fernsehmodus noch da war - nicht schon dann, wenn die Gesamtzahl der
        Bildschirme 1 betraegt. Genau daran scheiterte die alte Fassung.
        """
        with self._lock:
            if not self._in_tv_mode or not self._baseline:
                return
            baseline = set(self._baseline)

        current = {d.name for d in self.devices()}
        verschwunden = baseline - current

        if verschwunden:
            log.info("Anzeige %s ist verschwunden - schalte zurueck",
                     ", ".join(sorted(verschwunden)))
            self.to_normal("Fernseher ausgeschaltet")
        else:
            log.debug("Anzeigewechsel ohne Verlust (%s) - bleibe im Fernsehmodus",
                      ", ".join(sorted(current)))

    # --- Benachrichtigung ---------------------------------------------------

    def add_listener(self, callback) -> None:
        """Rueckruf bei jeder Zustandsaenderung - fuer Knopf und Handy."""
        self._listeners.append(callback)

    def _notify(self) -> None:
        for callback in list(self._listeners):
            try:
                callback(self.in_tv_mode)
            except Exception as exc:
                log.debug("Rueckruf fehlgeschlagen: %s", exc)
