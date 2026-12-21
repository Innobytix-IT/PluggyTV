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
import os
import platform
import shutil
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

#: Woran das Portalfenster zu erkennen ist - der Titel der Seite.
PORTAL_TITEL = "PluggyTV"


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


# --- Fremd-Apps starten und wieder loswerden --------------------------------

#: Browser, die im Kioskmodus in Frage kommen, in der Reihenfolge der Wahl.
#:
#: Edge und Chrome zuerst, weil sie Widevine mitbringen. Ohne das bleibt bei
#: Joyn und Netflix das Bild schwarz - manche Chromium-Pakete unter Linux
#: haben es nicht.
#: Kein "--kiosk". Der Kioskmodus sieht richtig aus, wirft aber beim
#: Schliessen alle Sitzungsdaten weg - die Anmeldung bei Netflix oder Joyn
#: ist danach fort, und man tippt sie jedes Mal neu. Gemessen: derselbe
#: Keks ueberlebt ohne "--kiosk" und ist mit ihm verschwunden.
#:
#: "--app" liefert dasselbe Bild - ein Fenster ohne Adressleiste, ohne
#: Reiter - und "--start-fullscreen" macht es bildschirmfuellend. Gemessen
#: wurde auch das: der Seiteninhalt war genau so hoch wie der Bildschirm,
#: es bleibt also keine Leiste uebrig.
VOLLBILD = ["--app={url}", "--start-fullscreen"]

#: Schalter fuer das Portal selbst - und bewusst andere.
#:
#: Bei den Fremd-Apps ist "--app" richtig: dort will niemand eine
#: Adressleiste sehen. Das Portal dagegen soll zwar im Vollbild aufgehen,
#: aber ein gewoehnliches Fenster bleiben - denn die Kiosk-Taste auf der
#: Fernbedienung schickt F11, und F11 holt die Leisten nur dort zurueck.
#: Ein App-Fenster haette nichts zurueckzuholen.
#:
#: "--start-fullscreen" ist genau das, was F11 beim Start taete. Gemessen:
#: es wirkt auch dann, wenn der Browser schon laeuft - das neue Fenster kam
#: mit 1920x1080 auf einem 1920x1080-Schirm.
PORTAL = ["{url}", "--start-fullscreen"]

#: In dieser Reihenfolge wird gesucht. Edge und Chrome zuerst, weil sie
#: Widevine mitbringen; ohne das bleibt bei Joyn und Netflix das Bild
#: schwarz.
BROWSER = {
    "Windows": ["msedge", "chrome"],
    "Linux": ["google-chrome", "chromium", "chromium-browser"],
}

#: Zusaetzliche Schalter fuer jeden Start.
GEMEINSAM = [
    # Ohne das verlangt der Browser eine Beruehrung, bevor Ton laufen darf.
    "--autoplay-policy=no-user-gesture-required",
    "--no-first-run",
    "--no-default-browser-check",
]


#: Nur fuer die Fremd-Apps - und ausdruecklich NICHT fuer das Portal.
#:
#: Erweiterungen oeffnen eigene Fenster. Beim Anwender lagen sechzehn im
#: Profil (Edge hatte sie ueber sein Konto hineinsynchronisiert), und eine
#: davon stellte beim Start ein zweites Fenster vor Netflix. Solange das
#: dort stand, war das Vollbild keines: gemessen 1920x1079 statt 1920x1080 -
#: der eine fehlende Bildpunkt genuegte, damit Windows die Taskleiste
#: darueber legte.
#:
#: Ohne Erweiterungen: ein Fenster, 1920x1080, Taskleiste weg.
#:
#: Das Portal bekommt diesen Schalter nicht. Es laeuft im gewoehnlichen
#: Profil des Anwenders, und dort ungefragt die Erweiterungen abzuschalten
#: waere ein Uebergriff.
#:
#: AUSNAHME AUF DER BOX, seit dem 21.12.2026
#:
#: Dort soll genau EINE Erweiterung laufen: die, die beim Start einer
#: Wiedergabe die Bildgroesse einblendet (siehe erweiterung.py).
#: "--disable-extensions" schaltet das Erweiterungswesen ganz ab und
#: haette auch sie erwischt - auch die, die Chrome ueber die Richtlinie
#: zwangsweise installiert.
#:
#: Das ist gefahrlos, denn der Grund fuer den Schalter liegt woanders:
#: Die sechzehn Erweiterungen des Anwenders kamen aus einem
#: SYNCHRONISIERTEN Profil unter Windows. Die Box benutzt ein eigenes,
#: leeres Profil (~/.pluggytv-kiosk), in dem nie eines angemeldet war -
#: dort gibt es nichts abzuschalten. Unter Windows bleibt der Schalter
#: deshalb, wo er war.
OHNE_BEIWERK = [] if platform.system() == "Linux" else ["--disable-extensions"]

#: Eigener Profilordner - zugleich das Erkennungsmerkmal unserer Fenster.
PROFIL = Path(os.path.expanduser("~")) / ".pluggytv-kiosk"


class AppLauncher:
    """Startet eine Fremd-App im Kioskmodus - und bringt einen wieder heraus.

    Der Rueckweg ist der eigentliche Zweck. Auf dem Surface an der Wand liegt
    ueber allem ein Kioskfenster; das Portal nur nach vorn zu holen genuegt
    nicht, denn dahinter laeuft der Browser weiter, behaelt den Ton und haelt
    seine Sitzung.

    **Nicht ueber die Prozessnummer.** Der erste Anlauf merkte sie sich aus
    Popen - und sie war nach einer Sekunde tot. Gemessen: der gestartete
    msedge.exe endet mit Rueckgabe 0, waehrend fuenf weitere Prozesse
    weiterlaufen. Chrome und Edge starten sich selbst neu; der aufgerufene
    Prozess ist nur der Anzuender. Ein eigener Profilordner aendert daran
    nichts.

    Erkannt werden die Fenster deshalb am **Profilordner** in ihrer
    Befehlszeile. Der ist unser eigener, also eindeutig. Das hat einen
    zweiten Vorteil: ueberlebt der Kiosk einen Neustart des Servers, findet
    ihn die naechste Fassung trotzdem - eine Nummer im Arbeitsspeicher waere
    verloren, und das Fenster bliebe fuer immer stehen.
    """

    #: So lange gilt die gemerkte Antwort auf "laeuft etwas?".
    #:
    #: Ohne diesen Zwischenspeicher fragt jeder Tastendruck das
    #: Betriebssystem - unter Windows heisst das: PowerShell starten, rund
    #: eine Sekunde. Gemessen: von acht Befehlen im Abstand von 90 ms kamen
    #: zwei durch, der Rest staute sich. Das Steuerkreuz fuehlte sich an, als
    #: haenge es, und das Wiederholen beim Halten waere voellig unbrauchbar
    #: gewesen.
    #:
    #: Zwei Sekunden sind unkritisch: Start und Ende kennen wir selbst und
    #: schreiben sie sofort fest. Die Abfrage dient nur dazu, ein von aussen
    #: geschlossenes Fenster zu bemerken - und dabei kommt es auf eine
    #: Sekunde nicht an.
    ZUSTAND_HALTBAR = 2.0

    def __init__(self) -> None:
        self._name = ""
        self._lock = threading.Lock()
        self._zustand: bool | None = None
        self._zustand_zeit = 0.0

    # --- Zustand ------------------------------------------------------------

    def _merke(self, laeuft: bool) -> None:
        with self._lock:
            self._zustand = laeuft
            self._zustand_zeit = time.monotonic()

    def laeuft(self) -> bool:
        with self._lock:
            zustand, zeit = self._zustand, self._zustand_zeit
        if zustand is not None and time.monotonic() - zeit < self.ZUSTAND_HALTBAR:
            return zustand
        frisch = bool(kiosk_prozesse())
        self._merke(frisch)
        return frisch

    def status(self) -> dict:
        """Ausfuehrlicher Zustand - hier darf die Abfrage etwas kosten.

        Wird nur beim Oeffnen der Auswahl gebraucht, nicht bei jedem
        Tastendruck. Deshalb wird hier wirklich nachgesehen.
        """
        pids = kiosk_prozesse()
        self._merke(bool(pids))
        with self._lock:
            name = self._name
        return {"running": bool(pids), "name": name if pids else "",
                "processes": len(pids)}

    # --- Hinweg -------------------------------------------------------------

    def start(self, url: str, name: str = "") -> tuple[bool, str]:
        """Browser im Kioskmodus auf eine Adresse schicken.

        Mit eigenem Profilordner - der haelt die Anmeldung bei Joyn vom
        gewoehnlichen Browser getrennt und dient zugleich als Erkennung fuer
        den Rueckweg.
        """
        if self.laeuft():
            self.stop()

        if platform.system() == "Darwin":
            return self._macos_start(url, name)

        eintraege = BROWSER.get(platform.system())
        if not eintraege:
            return False, f"Kein Browser fuer {platform.system()} hinterlegt"

        for befehl in eintraege:
            pfad = shutil.which(befehl) or _windows_pfad(befehl)
            if not pfad:
                continue
            argumente = ([pfad] + [a.format(url=url) for a in VOLLBILD]
                         + GEMEINSAM + OHNE_BEIWERK
                         + [f"--user-data-dir={PROFIL}"])
            try:
                subprocess.Popen(argumente)
            except OSError as exc:
                log.warning("%s liess sich nicht starten: %s", befehl, exc)
                continue
            with self._lock:
                self._name = name or url
            self._merke(True)
            log.info("%s gestartet (%s)", name or url, befehl)
            return True, ""

        return False, "Kein geeigneter Browser gefunden"

    def _macos_start(self, url: str, name: str) -> tuple[bool, str]:
        """Ungeprueft - hier steht kein Mac."""
        for anwendung in ("Google Chrome", "Microsoft Edge", "Chromium"):
            try:
                subprocess.Popen(["open", "-na", anwendung, "--args"]
                                 + [a.format(url=url) for a in VOLLBILD]
                                 + [f"--user-data-dir={PROFIL}"]
                                 + GEMEINSAM + OHNE_BEIWERK)
            except OSError:
                continue
            with self._lock:
                self._name = name or url
            return True, ""
        return False, "Kein Browser gefunden"

    # --- Rueckweg -----------------------------------------------------------

    def stop(self) -> tuple[bool, str]:
        """Alle Fenster mit unserem Profil schliessen.

        Erst freundlich, dann bestimmt. Gibt (etwas beendet, Meldung) zurueck;
        False heisst hier nur "es lief nichts", nicht "es ging schief".
        """
        pids = kiosk_prozesse()
        if not pids:
            with self._lock:
                self._name = ""
            self._merke(False)
            return False, ""

        _beenden(pids, hart=False)
        # Nachsehen statt starr warten. Ein leeres Fenster ist in zwei
        # Zehnteln fort; eines, das eine Anmeldung wegzuschreiben hat,
        # braucht laenger. Wer hier zu frueh abschiesst, kostet genau das,
        # was der Anwender behalten wollte.
        uebrig = kiosk_prozesse()
        frist = time.monotonic() + 10
        while uebrig and time.monotonic() < frist:
            time.sleep(0.25)
            uebrig = kiosk_prozesse()
        if uebrig:
            log.info("%d Kioskprozesse reagieren nicht, werden beendet", len(uebrig))
            _beenden(uebrig, hart=True)
            time.sleep(0.6)

        with self._lock:
            name, self._name = self._name, ""
        rest = kiosk_prozesse()
        self._merke(bool(rest))
        if rest:
            return True, f"{len(rest)} Fenster liessen sich nicht schliessen"
        log.info("%s beendet", name or "Kiosk")
        return True, ""

    def back(self) -> tuple[bool, str]:
        """Der ganze Rueckweg: Portal nach vorn, App zu.

        **In dieser Reihenfolge.** Andersherum gemessen: 5,3 Sekunden, bis
        etwas zu sehen war - das Suchen und Schliessen der Prozesse dauert,
        und solange stand der Anwender vor einem unveraenderten Bild und
        drueckte weiter. Das Portal nach vorn zu holen kostet dagegen
        Millisekunden. Also zuerst das Sichtbare, dann das Aufraeumen; das
        erledigt ein eigener Strang hinter dem schon umgeschalteten Bild.

        Auch wenn gar nichts lief, wird das Portal geholt - dann ist es eben
        ein anderes Fenster, das im Weg war. Eine Notbremse, die in der
        Haelfte der Faelle nichts tut, waere keine.
        """
        ok, meldung = bring_to_front()

        if self.laeuft():
            self._merke(False)      # ab jetzt gilt das Portal wieder
            threading.Thread(target=self.stop, name="kiosk-stop",
                             daemon=True).start()
        else:
            with self._lock:
                self._name = ""
        return ok, meldung


#: Wo Windows vermerkt, womit Links geoeffnet werden.
REG_STANDARD = r"SOFTWARE\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice"

#: Womit Windows und Linux ihren Standardbrowser benennen.
PROGID_BROWSER = {
    "ChromeHTML": "chrome",
    "MSEdgeHTM": "msedge",
    "MSEdgeDHTML": "msedge",
    "BraveHTML": "brave",
    "VivaldiHTM": "vivaldi",
    "google-chrome.desktop": "google-chrome",
    "chromium.desktop": "chromium",
    "chromium-browser.desktop": "chromium-browser",
    "microsoft-edge.desktop": "msedge",
    "brave-browser.desktop": "brave-browser",
}


def _standardbrowser() -> str:
    """Welchen Browser hat der Anwender eingestellt?

    Bisher ging das Portal ueber webbrowser.open auf, und das nimmt den
    eingestellten Standard. Wer stattdessen eine eigene Reihenfolge
    durchprobiert, wechselt dem Anwender ungefragt den Browser - und dann
    steht auf einmal eine fremde Begruessungsseite vor dem Fernsehbild.
    Genau das ist passiert: die Liste begann mit Edge, eingestellt war
    Chrome.

    Gibt einen leeren Text zurueck, wenn sich nichts ermitteln laesst oder
    der Standard nicht zur Chromium-Familie gehoert. Dann greift die Liste.
    """
    if platform.system() == "Windows":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_STANDARD) as schluessel:
                progid = winreg.QueryValueEx(schluessel, "ProgId")[0]
        except (ImportError, OSError):
            return ""
        return PROGID_BROWSER.get(str(progid), "")

    if platform.system() == "Linux":
        try:
            ergebnis = subprocess.run(["xdg-settings", "get", "default-web-browser"],
                                      capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return PROGID_BROWSER.get(ergebnis.stdout.strip(), "")

    return ""


def portal_oeffnen(url: str) -> bool:
    """Das TV-Portal oeffnen - gleich im Vollbild.

    Ein Fernseher zeigt beim Einschalten ein Bild, keine Adressleiste. Bisher
    ging hier "webbrowser.open" auf, und der Anwender sah zuerst ein
    gewoehnliches Browserfenster mit Reitern, Lesezeichen und allem, was
    sonst noch am Rand steht - und musste erst zur Fernbedienung greifen.

    Wer den Browser doch sehen will, drueckt weiterhin die Kiosk-Taste; sie
    schickt F11 und schaltet in beide Richtungen. Nur die Grundstellung
    aendert sich.

    Gibt False zurueck, wenn kein Browser dieser Familie zu finden war. Dann
    bleibt dem Aufrufer der gewoehnliche Weg - besser ein Fenster mit
    Leisten als gar keins.
    """
    if platform.system() == "Darwin":
        for anwendung in ("Google Chrome", "Microsoft Edge", "Chromium"):
            try:
                subprocess.Popen(["open", "-na", anwendung, "--args"]
                                 + [a.format(url=url) for a in PORTAL]
                                 + GEMEINSAM)
            except OSError:
                continue
            log.info("Portal im Vollbild geoeffnet (%s)", anwendung)
            return True
        return False

    # Der eingestellte Standard zuerst, dann die uebrigen als Rueckfall.
    reihenfolge = []
    for befehl in [_standardbrowser()] + BROWSER.get(platform.system(), []):
        if befehl and befehl not in reihenfolge:
            reihenfolge.append(befehl)

    for befehl in reihenfolge:
        pfad = shutil.which(befehl) or _windows_pfad(befehl)
        if not pfad:
            continue
        try:
            subprocess.Popen([pfad] + [a.format(url=url) for a in PORTAL]
                             + GEMEINSAM)
        except OSError as exc:
            log.warning("%s liess sich nicht starten: %s", befehl, exc)
            continue
        log.info("Portal im Vollbild geoeffnet (%s)", befehl)
        return True
    return False


# --- Prozesse finden und beenden --------------------------------------------

def kiosk_prozesse() -> list[int]:
    """Prozessnummern aller Browser, die mit unserem Profil laufen."""
    if platform.system() == "Windows":
        return _windows_prozesse()
    try:
        ergebnis = subprocess.run(["pgrep", "-f", str(PROFIL)],
                                  capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [int(z) for z in ergebnis.stdout.split() if z.strip().isdigit()]


def _windows_prozesse() -> list[int]:
    """Ueber die Befehlszeile suchen - tasklist kann danach nicht filtern."""
    marke = PROFIL.name
    teile = [
        "Get-CimInstance Win32_Process",
        " | Where-Object { $_.Name -in 'msedge.exe','chrome.exe','chromium.exe' }",
        " | Where-Object { $_.CommandLine -like '*" + marke + "*' }",
        " | ForEach-Object { $_.ProcessId }",
    ]
    try:
        ergebnis = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", "".join(teile)],
            capture_output=True, text=True, timeout=25)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [int(z) for z in ergebnis.stdout.split() if z.strip().isdigit()]


def _fenster_schliessen(pids: list[int]) -> bool:
    """Jedem sichtbaren Fenster dieser Prozesse sagen, es moege zugehen.

    Windows kennt kein SIGTERM. Das Gegenstueck ist WM_CLOSE an das Fenster -
    der Browser raeumt dann selbst auf, schreibt Kekse und Anmeldungen weg
    und beendet seine uebrigen Prozesse mit.

    Entscheidend ist das Wort *jedem*. Ein Browser oeffnet mehr Fenster, als
    man bestellt hat: Edge stellt neben die App noch seine Begruessungsseite,
    und solange irgendein Fenster offen bleibt, laeuft der Browser weiter.
    "taskkill" ohne /F spricht nur ein einziges Hauptfenster an, uebersieht
    das zweite - und dann half nur noch Gewalt, mitten im Wegschreiben.
    Genau daran gingen die Anmeldungen bei Netflix und Joyn verloren.

    Gemessen: an ein Fenster gerichtet blieben 17 Prozesse stehen, an beide
    gerichtet war nach einer halben Sekunde alles zu - und die Anmeldung war
    noch da.
    """
    try:
        import ctypes
        import ctypes.wintypes as wt
    except ImportError:                     # pragma: no cover - nur Windows
        return False

    WM_CLOSE = 0x0010
    gesucht = set(pids)
    getroffen = 0
    try:
        user32 = ctypes.windll.user32
        rueckruf = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

        def sieh(hwnd, _):
            nonlocal getroffen
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in gesucht and user32.IsWindowVisible(hwnd):
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                getroffen += 1
            return True

        user32.EnumWindows(rueckruf(sieh), 0)
    except (AttributeError, OSError):       # pragma: no cover - nur Windows
        return False
    return getroffen > 0


def _wurzeln(pids: list[int]) -> list[int]:
    """Welcher dieser Prozesse fuehrt - Linux, macOS, Raspberry Pi.

    Dieselbe Ordnung wie unter Windows, nur ohne Fenster zum Abfragen: der
    fuehrende Prozess hat die anderen gestartet. Wessen Elternteil nicht in
    der eigenen Liste steht, der fuehrt. Ihn allein anzusprechen ist wichtig -
    ein SIGTERM an einen Zeichenprozess sieht fuer den Browser aus wie ein
    Absturz, und abgestuerzt wird nichts weggeschrieben.
    """
    bekannt = set(pids)
    wurzeln = []
    for pid in pids:
        eltern = 0
        stat = Path(f"/proc/{pid}/stat")
        if stat.exists():                   # Linux, Raspberry Pi
            try:
                eltern = int(stat.read_text().split()[3])
            except (OSError, ValueError, IndexError):
                eltern = 0
        else:                               # macOS und alles Uebrige
            try:
                ergebnis = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)],
                                          capture_output=True, text=True, timeout=8)
                eltern = int(ergebnis.stdout.strip() or 0)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                eltern = 0
        if eltern not in bekannt:
            wurzeln.append(pid)
    return wurzeln or pids


def _beenden(pids: list[int], hart: bool) -> None:
    """Erst bitten, bei hart=True mit Gewalt.

    Die Bitte geht an die Fenster, nicht an die Prozesse. Das ist kein
    Feinsinn: wer einen Browser mitten im Wegschreiben abschiesst, kostet
    den Anwender genau die Anmeldung, die er behalten wollte. Gewalt bleibt
    die letzte Stufe, wenn nach zehn Sekunden noch etwas steht.
    """
    if hart:
        if platform.system() == "Windows":
            befehl = ["taskkill", "/F"]
            for pid in pids:
                befehl += ["/PID", str(pid)]
            subprocess.run(befehl, capture_output=True, timeout=20)
            return
        import signal
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        return

    if platform.system() == "Windows":
        if _fenster_schliessen(pids):
            return
        # Kein Fenster gefunden - dann eben der alte Weg. Besser als nichts.
        befehl = ["taskkill"]
        for pid in pids:
            befehl += ["/PID", str(pid)]
        subprocess.run(befehl, capture_output=True, timeout=20)
        return

    import signal
    for pid in _wurzeln(pids):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def _windows_pfad(befehl: str) -> str:
    """Uebliche Installationsorte, falls der Befehl nicht im Pfad steht."""
    if platform.system() != "Windows":
        return ""
    orte = {
        "msedge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                   r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
        "chrome": [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                   r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"],
    }
    for ort in orte.get(befehl, []):
        if Path(ort).exists():
            return ort
    return ""
