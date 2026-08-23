"""Selbsttest: python -m zuse_remote check

Geht der Reihe nach durch, was ZuseRemote zum Laufen braucht, und sagt bei
jedem Punkt, ob er in Ordnung ist. Gedacht vor allem fuer die Inbetriebnahme
auf einem neuen Geraet - dem Surface an der Wand etwa, wo kein Konsolenfenster
offen ist und man sonst nur raten kann, warum nichts passiert.

Die Ausgabe nennt bei jedem Punkt auch die gemessene Zahl, nicht nur "OK".
Ein "Bildschirmaufnahme funktioniert" hilft wenig, wenn sie 27 Millisekunden
je Bild braucht, obwohl 6 moeglich waeren.
"""

from __future__ import annotations

import importlib
import io
import platform
import socket
import sys
import time
from dataclasses import dataclass, field

OK = "OK"
WARN = "HINWEIS"
FAIL = "FEHLER"
INFO = "INFO"

#: Zeichen vor jeder Zeile. Bewusst ASCII: nicht jede Konsole kann mehr.
MARKER = {OK: "[ok]  ", WARN: "[hm]  ", FAIL: "[!!]  ", INFO: "[..]  "}


@dataclass
class Result:
    status: str
    name: str
    detail: str = ""
    hint: str = ""


@dataclass
class Section:
    title: str
    results: list[Result] = field(default_factory=list)

    def add(self, status: str, name: str, detail: str = "", hint: str = "") -> None:
        self.results.append(Result(status, name, detail, hint))


# --- Einzelne Pruefungen ----------------------------------------------------

def check_environment() -> Section:
    s = Section("Umgebung")
    version = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info >= (3, 10):
        s.add(OK, "Python", f"{version} auf {platform.system()} {platform.release()}")
    else:
        s.add(FAIL, "Python", f"{version} ist zu alt",
              "ZuseRemote braucht 3.10 oder neuer (benutzt neuere Typangaben).")

    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    if getattr(sys, "frozen", False):
        s.add(OK, "Ausfuehrung", "als gebaute .exe")
    elif in_venv:
        s.add(OK, "Virtuelle Umgebung", sys.prefix)
    else:
        s.add(WARN, "Virtuelle Umgebung", "keine aktiv",
              "Laeuft mit dem System-Python. start.bat legt eine eigene an.")
    return s


def check_dependencies() -> Section:
    s = Section("Abhaengigkeiten")

    pflicht = [("flask", "Webserver"), ("flask_sock", "WebSocket"),
               ("PIL", "JPEG-Kodierung"), ("mss", "Bildschirmaufnahme")]
    for modul, wofuer in pflicht:
        vorhanden, version = _import_version(modul)
        if vorhanden:
            s.add(OK, modul, f"{version}   ({wofuer})")
        else:
            s.add(FAIL, modul, "fehlt", f"Wird gebraucht fuer: {wofuer}. "
                                        f"Nachinstallieren: pip install -r requirements.txt")

    optional = [
        ("dxcam", "schnelle Aufnahme unter Windows",
         "Ohne dxcam wird mss benutzt: 26,6 statt 6,2 ms je Bild."),
        ("qrcode", "QR-Code in der Konsole", "Ohne qrcode Adresse von Hand eintippen."),
        ("pyperclip", "Zwischenablage", "Ohne pyperclip bleibt die Zwischenablage leer."),
        ("pynput", "Eingaben auf macOS und Linux",
         "Unter Windows nicht noetig, dort laeuft SendInput direkt."),
        ("tkinter", "schwebender Umschaltknopf",
         "Ohne tkinter kein Knopf. Unter Linux: python3-tk nachinstallieren."),
    ]
    for modul, wofuer, hinweis in optional:
        vorhanden, version = _import_version(modul)
        if vorhanden:
            s.add(OK, modul, f"{version}   ({wofuer})")
        else:
            s.add(WARN, modul, f"fehlt   ({wofuer})", hinweis)
    return s


def _import_version(name: str) -> tuple[bool, str]:
    try:
        modul = importlib.import_module(name)
    except Exception:
        return False, ""
    for attribut in ("__version__", "version", "VERSION"):
        wert = getattr(modul, attribut, None)
        if isinstance(wert, str):
            return True, wert
    return True, "vorhanden"


def check_input() -> Section:
    s = Section("Maus und Tastatur")
    try:
        from .inputs import get_backend

        backend = get_backend()
        s.add(OK, "Backend", backend.name)

        x, y = backend.cursor_pos()
        s.add(OK, "Zeigerposition lesbar", f"{x}, {y}")

        left, top, width, height = backend.screen_bounds()
        s.add(OK, "Arbeitsflaeche", f"{width}x{height} ab ({left}, {top})")

        # Ein wirkungsloses Ereignis durch die ganze Kette schicken.
        if sys.platform == "win32":
            from .inputs.win32 import MOUSEEVENTF_WHEEL, _mouse_event, _send

            if _send(_mouse_event(MOUSEEVENTF_WHEEL, 0)):
                s.add(OK, "Ereignisse werden angenommen",
                      "Testereignis ohne Wirkung erfolgreich gesendet")
            else:
                s.add(FAIL, "Ereignisse werden abgewiesen", "SendInput schlug fehl",
                      "Haeufigste Ursache: ein Programm mit Administratorrechten "
                      "hat den Fokus. Windows sperrt dann fremde Eingaben.")
    except Exception as exc:
        s.add(FAIL, "Eingabe-Backend", str(exc))
    return s


def check_capture() -> Section:
    s = Section("Bildschirmaufnahme")
    grabber = None
    try:
        from .capture import downscale
        from .grabbers import create_grabber

        grabber = create_grabber("auto")
        s.add(OK, "Verfahren", grabber.name)

        monitore = grabber.monitors()
        beschreibung = ", ".join(f"{m.index}:{m.width}x{m.height}" for m in monitore)
        s.add(OK, f"{len(monitore)} Aufnahmebereiche", beschreibung)

        ziel = monitore[1] if len(monitore) > 1 else monitore[0]
        grabber.grab(ziel)                       # einmal warmlaufen

        # Mehrfach messen und den Median nehmen. Eine Einzelmessung ist wertlos:
        # der erste Zugriff nach dem Aufwaermen ist regelmaessig ein Ausreisser,
        # und wenn nebenher schon eine Instanz laeuft, teilen sich beide die
        # Aufnahmequelle.
        zeiten, letztes = [], None
        for _ in range(7):
            begonnen = time.perf_counter()
            bild = grabber.grab(ziel)
            zeiten.append((time.perf_counter() - begonnen) * 1000)
            if bild is not None:
                letztes = bild
            time.sleep(0.05)
        zeiten.sort()
        median, bestes = zeiten[len(zeiten) // 2], zeiten[0]

        if letztes is None:
            s.add(OK, "Aufnahme", f"Median {median:.1f} ms - nichts geaendert",
                  "Der Treiber meldet von sich aus, dass sich am Bild nichts "
                  "getan hat. Genau dafuer ist DXGI da.")
        else:
            # Auch hier mehrfach messen. Der erste Durchlauf laedt in Pillow
            # den JPEG-Kodierer nach und ist deshalb um ein Vielfaches
            # langsamer als der Dauerbetrieb.
            nach = []
            for _ in range(5):
                begonnen = time.perf_counter()
                klein = downscale(letztes, 1280)
                puffer = io.BytesIO()
                klein.save(puffer, format="JPEG", quality=65)
                nach.append((time.perf_counter() - begonnen) * 1000)
            nach.sort()
            nachbereitung = nach[len(nach) // 2]

            s.add(OK, "Bild aufgenommen",
                  f"{letztes.width}x{letztes.height} -> {klein.width}x{klein.height}, "
                  f"{puffer.getbuffer().nbytes // 1024} KB")
            s.add(OK, "Aufnahmedauer",
                  f"Median {median:.1f} ms, bester Wert {bestes:.1f} ms")
            s.add(INFO, "Verkleinern und Kodieren", f"{nachbereitung:.1f} ms")

            if _port_in_use(5000):
                s.add(INFO, "Hinweis zur Messung",
                      "Es laeuft bereits eine Instanz",
                      "Beide greifen auf dieselbe Aufnahmequelle zu, die Zeiten "
                      "fallen dadurch hoeher aus als im Alleinbetrieb.")
            elif median > 15 and grabber.name.startswith("mss"):
                s.add(WARN, "Aufnahme ist langsam", f"{median:.1f} ms je Bild",
                      "Mit dxcam waeren es etwa 6 ms. Installieren: pip install dxcam")
    except Exception as exc:
        s.add(FAIL, "Aufnahme", str(exc))
    finally:
        if grabber is not None:
            grabber.close()
    return s


def check_display() -> Section:
    s = Section("Anzeigeumschaltung")
    try:
        from .display import DisplayController, Mode

        regler = DisplayController(Mode.EXTERNAL, Mode.CLONE)
        if not regler.supported:
            s.add(WARN, "Umschalten", f"auf {sys.platform} nicht moeglich",
                  "Unter Linux wird xrandr gebraucht, unter macOS gibt es "
                  "keinen eingebauten Weg.")
            return s

        geraete = regler.devices()
        s.add(OK, "Umschalten moeglich", f"{len(geraete)} Anzeige(n) aktiv")
        for geraet in geraete:
            s.add(INFO, f"  {geraet.name}",
                  geraet.description + (" [primaer]" if geraet.primary else ""))

        modus = regler.detect_mode()
        s.add(OK, "Erkannter Modus", modus.label if modus else "nicht entscheidbar")

        if len(geraete) < 2:
            s.add(WARN, "Fernsehmodus gesperrt", "nur ein Bildschirm aktiv",
                  "Die Sperre ist Absicht: sonst waere der einzige Bildschirm "
                  "aus und der Knopf zum Zuruecknehmen unsichtbar.")
    except Exception as exc:
        s.add(FAIL, "Anzeigeumschaltung", str(exc))
    return s


def check_clipboard() -> Section:
    s = Section("Zwischenablage")
    try:
        from .inputs import get_clipboard

        inhalt = get_clipboard()
        s.add(OK, "Lesen", f"{len(inhalt)} Zeichen enthalten")
    except Exception as exc:
        s.add(WARN, "Zwischenablage", str(exc),
              "Unter Linux xclip oder xsel nachinstallieren.")
    return s


def check_config(config) -> Section:
    from .config import app_dir

    s = Section("Konfiguration")
    pfad = app_dir() / "config.json"
    s.add(OK if pfad.exists() else WARN, "config.json",
          str(pfad) if pfad.exists() else f"{pfad} (wird beim Start angelegt)")
    s.add(OK if config.security.pin else FAIL, "PIN",
          f"{len(config.security.pin)} Stellen gesetzt" if config.security.pin
          else "nicht gesetzt")
    s.add(INFO, "Aufnahme",
          f"{config.capture.fps} Bilder/s, Qualitaet {config.capture.quality}, "
          f"max. {config.capture.max_width} px, Monitor {config.capture.monitor}")
    s.add(INFO, "Knopf",
          f"{'an' if config.ui.floating_button else 'aus'}, {config.ui.button_position}")
    return s


def check_channels() -> Section:
    s = Section("Senderliste")
    try:
        from .channels import STATUS_DEAD, STATUS_OK, STATUS_UNKNOWN, ChannelStore

        laden = ChannelStore()
        kanaele = laden.channels
        s.add(OK, "Geladen", f"{len(kanaele)} Sender")

        lebend = sum(1 for k in kanaele if k.status == STATUS_OK)
        tot = sum(1 for k in kanaele if k.status == STATUS_DEAD)
        unbekannt = sum(1 for k in kanaele if k.status == STATUS_UNKNOWN)

        if unbekannt == len(kanaele):
            s.add(WARN, "Noch nie geprueft", f"{unbekannt} Sender ohne Befund",
                  "Im Portal auf Pruefen tippen - dauert rund eine Sekunde.")
        else:
            s.add(OK if not tot else WARN, "Letzter Prueflauf",
                  f"{lebend} erreichbar, {tot} tot, {unbekannt} ungeprueft")
            for kanal in kanaele:
                if kanal.status == STATUS_DEAD:
                    s.add(INFO, f"  tot: {kanal.name}", kanal.error or "kein Grund vermerkt")

        hd = sum(1 for k in kanaele if k.resolution.endswith("x1080"))
        if hd:
            s.add(INFO, "In 1080p", f"{hd} Sender")
    except Exception as exc:
        s.add(FAIL, "Senderliste", str(exc))
    return s


def check_network(config) -> Section:
    from .__main__ import local_addresses

    s = Section("Netzwerk")
    adressen = local_addresses(config.server.port)
    for adresse in adressen:
        s.add(OK, "Erreichbar unter", adresse)

    port = config.server.port
    belegt = _port_in_use(port)
    if belegt:
        s.add(INFO, f"Port {port}", "belegt - vermutlich laeuft ZuseRemote bereits")
    else:
        s.add(OK, f"Port {port}", "frei")
    return s


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as pruefer:
        pruefer.settimeout(0.6)
        return pruefer.connect_ex(("127.0.0.1", port)) == 0


def check_autostart() -> Section:
    from . import autostart

    s = Section("Autostart")
    zustand = autostart.status()
    s.add(OK if zustand.ok else WARN, "Eingerichtet" if zustand.ok else "Nicht eingerichtet",
          zustand.detail.replace("\n    ", " | ") if zustand.detail else zustand.message,
          "" if zustand.ok else "Einrichten mit: python -m zuse_remote autostart install")

    alt = autostart.find_legacy()
    for eintrag in alt:
        s.add(WARN, "Alter Eintrag gefunden", eintrag,
              "Laeuft die alte Fassung mit, belegt sie den Port und ZuseRemote "
              "startet nicht.")
    if not alt:
        s.add(OK, "Keine Altlasten", "keine Autostart-Eintraege frueherer Fassungen")
    return s


# --- Ausgabe ----------------------------------------------------------------

def run_all(config) -> list[Section]:
    return [
        check_environment(),
        check_dependencies(),
        check_input(),
        check_capture(),
        check_display(),
        check_clipboard(),
        check_config(config),
        check_channels(),
        check_network(config),
        check_autostart(),
    ]


def print_report(sections: list[Section]) -> int:
    """Bericht ausgeben. Rueckgabe ist der Beendigungscode."""
    breite = 74
    print("\n" + "=" * breite)
    print("  ZuseRemote - Selbsttest")
    print("=" * breite)

    fehler = warnungen = 0

    for abschnitt in sections:
        print(f"\n  {abschnitt.title}")
        print("  " + "-" * (breite - 4))
        for e in abschnitt.results:
            if e.status == FAIL:
                fehler += 1
            elif e.status == WARN:
                warnungen += 1

            zeile = f"  {MARKER[e.status]}{e.name}"
            if e.detail:
                fuellung = max(1, 34 - len(e.name))
                zeile += " " * fuellung + e.detail
            print(zeile)
            if e.hint:
                for stueck in _wrap(e.hint, breite - 14):
                    print(f"           {stueck}")

    print("\n" + "=" * breite)
    if fehler:
        print(f"  {fehler} Fehler, {warnungen} Hinweise - so laeuft es nicht.")
    elif warnungen:
        print(f"  Keine Fehler, {warnungen} Hinweise - laeuft, mit Abstrichen.")
    else:
        print("  Alles in Ordnung.")
    print("=" * breite + "\n")

    return 1 if fehler else 0


def _wrap(text: str, breite: int) -> list[str]:
    zeilen, aktuell = [], ""
    for wort in text.split():
        if len(aktuell) + len(wort) + 1 > breite:
            zeilen.append(aktuell)
            aktuell = wort
        else:
            aktuell = f"{aktuell} {wort}".strip()
    if aktuell:
        zeilen.append(aktuell)
    return zeilen


def main(config) -> int:
    return print_report(run_all(config))
