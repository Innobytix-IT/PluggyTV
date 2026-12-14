"""Selbsttest: python -m pluggytv check

Geht der Reihe nach durch, was PluggyTV zum Laufen braucht, und sagt bei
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
              "PluggyTV braucht 3.10 oder neuer (benutzt neuere Typangaben).")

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
        zustand, version = _import_version(modul)
        if zustand == "ok":
            s.add(OK, modul, f"{version}   ({wofuer})")
        elif zustand == "kaputt":
            s.add(FAIL, modul, f"installiert, laedt aber nicht: {version}",
                  f"Wird gebraucht fuer: {wofuer}. Neu installieren hilft "
                  f"hier nicht - die Ursache steht in der Meldung.")
        else:
            s.add(FAIL, modul, "fehlt", f"Wird gebraucht fuer: {wofuer}. "
                                        f"Nachinstallieren: pip install -r requirements.txt")

    optional = [
        # dxcam gibt es nur unter Windows - es benutzt die
        # Desktop-Duplication-API. Auf der Box danach zu fragen und sein
        # Fehlen zu bemaengeln ist ein Hinweis, den niemand befolgen
        # kann: "pip install dxcam" scheitert dort schon beim Bauen.
        #
        # Ein Gesundheitsbericht, der auf der eigenen Plattform falsche
        # Hinweise gibt, erzieht seinen Leser zum Wegsehen.
        ("dxcam", "schnelle Aufnahme unter Windows",
         "Ohne dxcam wird mss benutzt: 26,6 statt 6,2 ms je Bild.")
        if sys.platform == "win32" else None,
        ("qrcode", "QR-Code in der Konsole", "Ohne qrcode Adresse von Hand eintippen."),
        ("pyperclip", "Zwischenablage", "Ohne pyperclip bleibt die Zwischenablage leer."),
        ("pynput", "Eingaben auf macOS und Linux",
         "Unter Windows nicht noetig, dort laeuft SendInput direkt."),
        ("tkinter", "schwebender Umschaltknopf",
         "Ohne tkinter kein Knopf. Unter Linux: python3-tk nachinstallieren."),
    ]
    for eintrag in optional:
        if eintrag is None:
            continue
        modul, wofuer, hinweis = eintrag
        zustand, version = _import_version(modul)
        if zustand == "ok":
            s.add(OK, modul, f"{version}   ({wofuer})")
        elif zustand == "kaputt":
            s.add(WARN, modul, f"installiert, laedt aber nicht   ({wofuer})",
                  f"{version}. Neu installieren hilft hier nicht.")
        else:
            s.add(WARN, modul, f"fehlt   ({wofuer})", hinweis)
    return s


def _import_version(name: str) -> tuple[str, str]:
    """Drei Antworten statt zwei: da, nicht da, oder da und doch unbrauchbar.

    Vorher gab es nur ja und nein. Auf dem Linux-Pruefstand meldete der
    Selbsttest daraufhin "pynput fehlt" und riet zu "pip install pynput" -
    dabei war pynput in Fassung 1.8.2 installiert. Es wirft beim Import eine
    Ausnahme, wenn kein X-Server erreichbar ist.

    Wer dem Rat folgt, installiert etwas Vorhandenes ein zweites Mal, sieht
    dieselbe Meldung und sucht danach an der falschen Stelle weiter. Genau
    das soll ein Selbsttest verhindern. "Fehlt" und "laesst sich nicht
    laden" sind zwei verschiedene Befunde mit zwei verschiedenen Abhilfen.
    """
    try:
        modul = importlib.import_module(name)
    except ModuleNotFoundError:
        return "fehlt", ""
    except Exception as exc:
        return "kaputt", str(exc).strip().splitlines()[0][:100]
    for attribut in ("__version__", "version", "VERSION"):
        wert = getattr(modul, attribut, None)
        if isinstance(wert, str):
            return "ok", wert
    return "ok", "vorhanden"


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
                      ("Mit dxcam waeren es etwa 6 ms. Installieren: "
                       "pip install dxcam") if sys.platform == "win32"
                      else "Auf dieser Plattform ist mss der schnellste Weg.")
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
        if not geraete:
            # xrandr liegt im Pfad, erreicht aber keine Anzeige. Vorher stand
            # hier [ok] direkt neben "0 Anzeige(n) aktiv" - eine Umschaltung,
            # die nichts umschalten kann, ist keine funktionierende
            # Umschaltung. supported prueft nur, ob das Programm existiert,
            # nicht ob es etwas findet.
            s.add(WARN, "Umschalten", "keine Anzeige erreichbar",
                  "xrandr ist vorhanden, findet aber keinen Bildschirm. Ohne "
                  "gesetztes DISPLAY ist das erwartbar - auf der Fernsehbox "
                  "waere es ein Fehler.")
            return s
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
    # Bewusst nicht ueber get_clipboard() pruefen. Das faengt jeden Fehler
    # ab, schreibt eine Warnung ins Protokoll und liefert "" zurueck - im
    # Betrieb genau richtig, denn eine fehlende Zwischenablage darf die
    # Fernbedienung nicht anhalten.
    #
    # Fuer den Selbsttest ist dieselbe Nachsicht toedlich. Auf dem
    # Linux-Pruefstand fand pyperclip ueberhaupt kein Verfahren zum Lesen,
    # get_clipboard() lieferte brav "", und hier stand daraufhin [ok] neben
    # "0 Zeichen enthalten". Ein Fehlschlag, als Erfolg gemeldet - das ist
    # schlimmer als gar keine Pruefung, weil man ihm glaubt.
    try:
        import pyperclip

        inhalt = pyperclip.paste() or ""
    except Exception as exc:
        s.add(WARN, "Lesen", str(exc).strip().splitlines()[0][:80],
              "Unter Linux fehlt das Hilfsprogramm: sudo apt install xclip")
        return s
    s.add(OK, "Lesen", f"{len(inhalt)} Zeichen enthalten")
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
        s.add(INFO, f"Port {port}", "belegt - vermutlich laeuft PluggyTV bereits")
    else:
        s.add(OK, f"Port {port}", "frei")

    _check_firewall(s, port)
    return s


def _check_firewall(s: Section, port: int) -> None:
    """Kommt das Handy ueberhaupt durch?

    Der haeufigste Fehlerfall beim ersten Verbinden sieht nach einem Fehler
    von PluggyTV aus: auf dem Fernseher laeuft alles, das Handy bekommt
    nichts. Von den drei ueblichen Ursachen - Handy im Mobilfunk statt im
    WLAN, Geraeteisolation im Netz, Paketfilter - ist nur die letzte von
    hier aus pruefbar. Also wird sie geprueft und die anderen beiden werden
    benannt.
    """
    from . import firewall

    b = firewall.pruefen(port)

    # Nur Windows kennt Netzprofile, und nur dort entscheidet mit, ob das
    # Netz als oeffentlich oder privat gilt.
    if b.get("netz"):
        art = {"Public": "oeffentlich", "Private": "privat"}.get(
            b.get("kategorie", ""), b.get("kategorie", ""))
        s.add(INFO, "Aktuelles Netz", f"{b['netz']} ({art})")

    stufe = b.get("stufe")
    text = b.get("was", "")
    # Der Regelname gehoert in die Diagnose, nicht auf den Fernseher: auf
    # einem fremden Rechner kann dort alles Moegliche stehen.
    if b.get("regel"):
        text = f"{text} \u2013 {b['regel']}"

    if stufe == firewall.FREI:
        s.add(OK, "Weg von aussen", text)
    elif stufe == firewall.ENG:
        s.add(WARN, "Weg von aussen", text,
              "Eine Portregel waere haltbarer: " + b.get("rat", ""))
    elif stufe == firewall.ZU:
        s.add(WARN, "Weg von aussen", text,
              "Am Fernseher faellt das nicht auf - nur das Handy bleibt "
              "draussen. Freigeben mit: " + b.get("rat", ""))
    else:
        s.add(INFO, "Weg von aussen", text,
              b.get("rat", "") or None)

    s.add(INFO, "Nicht pruefbar von hier",
          "Handy im selben WLAN? Trennt das Netz seine Geraete voneinander?")


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as pruefer:
        pruefer.settimeout(0.6)
        return pruefer.connect_ex(("127.0.0.1", port)) == 0



# --- Die Oberflaeche selbst -------------------------------------------------

#: Was in jeder Datei vorkommen MUSS, damit sie brauchbar ist.
#:
#: Anlass sind zwei Fehler aus dem Betrieb, die beide lautlos passierten und
#: die beide der Anwender fand, nicht die Werkzeuge:
#:
#: 1. tv.js war nach einem fehlgeschlagenen Schreibvorgang 0 Byte gross.
#:    `node --check` meldete "Syntax ok" - eine leere Datei ist gueltiges
#:    JavaScript. Das Portal lud, zeigte aber nichts.
#: 2. Jinja hielt eine uebersetzte Vorlage im Speicher. remote.html enthielt
#:    data-repeat siebenmal, der Server lieferte es null Mal. Man sucht den
#:    Fehler dann im Browser, wo keiner ist.
#:
#: Gegen beides hilft dasselbe: nachsehen, ob im *Ausgelieferten* steht, was
#: drinstehen muss. Nicht in der Datei - im Ausgelieferten.
PFLICHTINHALTE = {
    "/static/js/tv.js": (30000, [
        "function play(", "const actions = {", "function warteAufPlatz",
        "async function meldeWiedergabe", "function versionsWache",
        "const Programm = {", "const Kopplung = {",
        # Nicht der Baustein, sondern eine seiner Methoden: beim Umbauen
        # habe ich einmal beim Ersetzen zu weit geschnitten und drei
        # Methoden mitgenommen. Der Baustein war noch da, die Marke griff
        # nicht, und "node --check" meldete brav "Syntax ok" - der Knopf tat
        # nur nichts mehr.
        "async beimStart()",
    ]),
    "/static/js/remote.js": (25000, [
        "function versionsWache", "ersatzTaste", "function wiederholStart",
        "const Apps = {",
    ]),
    "/static/css/app.css": (8000, [".btn", ".appact", ".sheet"]),
    "/static/css/tv.css": (8000, [".chan", "body.nohandle", "#linkstate.ok",
                                  ".cnow", "#epgnow", "#pair.sheet"]),
    "/static/vendor/hls.min.js": (300000, ["Hls"]),
}

#: Marken in den Seiten selbst.
SEITEN_INHALTE = {
    "/": (['data-tv="up"', 'data-app="esc"', 'id="apps-open"', "data-repeat"],),
    "/tv": (['name="referrer"', "no-referrer", 'name="pluggytv-assets"',
             'id="channel-list"', 'id="epgnow"', 'id="pair-qr"',
             'id="btn-more"', 'id="btn-suchen"'],),
}


def check_web(config) -> Section:
    """Prueft, ob die Oberflaeche wirklich ausgeliefert wird - und vollstaendig.

    Fragt einen laufenden Server, wenn einer da ist; sonst wird einer im
    Speicher gebaut. Der laufende ist der aussagekraeftigere Fall: nur dort
    faellt auf, wenn der Server eine alte Fassung im Speicher haelt.
    """
    s = Section("Oberflaeche")

    hole, quelle = _web_zugang(config, s)
    if hole is None:
        return s
    s.add(INFO, "Geprueft wird", quelle)

    # 1. Dateien: da, gross genug, und mit dem Noetigen drin
    for pfad, (mindestgroesse, marken) in PFLICHTINHALTE.items():
        code, text = hole(pfad)
        name = pfad.rsplit("/", 1)[-1]
        if code != 200:
            s.add(FAIL, name, f"HTTP {code}",
                  "Datei fehlt oder wird nicht ausgeliefert")
            continue
        if len(text) < mindestgroesse:
            s.add(FAIL, name, f"nur {len(text)} Zeichen, erwartet mindestens "
                              f"{mindestgroesse}",
                  "Datei ist verstuemmelt - beim Schreiben etwas schiefgegangen?")
            continue
        fehlend = [m for m in marken if m not in text]
        if fehlend:
            s.add(FAIL, name, f"{len(text)} Zeichen, aber es fehlt: "
                              + ", ".join(fehlend),
                  "Eine aeltere Fassung wird ausgeliefert")
        else:
            s.add(OK, name, f"{len(text)} Zeichen, alle {len(marken)} Marken da")

    # 2. Seiten
    for pfad, (marken,) in SEITEN_INHALTE.items():
        code, text = hole(pfad)
        name = {"/": "Fernbedienung", "/tv": "TV-Portal"}[pfad]
        if code != 200:
            s.add(FAIL, name, f"HTTP {code}",
                  "Ohne Anmeldung nicht erreichbar? trust_local pruefen")
            continue
        fehlend = [m for m in marken if m not in text]
        if fehlend:
            s.add(FAIL, name, "es fehlt: " + ", ".join(fehlend),
                  "Vorlage veraltet - haelt der Server sie im Speicher?")
        else:
            s.add(OK, name, f"vollstaendig ({len(text)} Zeichen)")

    # 3. Kopplungsdaten - die stehen auf dem Fernseher, nicht im Terminal
    _check_kopplung(s, hole)

    # 4. Knoepfe gegen ihre Gegenstelle
    _check_knoepfe(s, hole)
    return s


def _check_kopplung(s: Section, hole) -> None:
    """Kommen Adresse, QR-Code und PIN wirklich an?

    Der QR-Code haengt am Paket qrcode. Fehlt es, faellt das sonst erst am
    Fernseher auf - dort steht dann eine Adresse zum Abtippen, wo ein Code
    zum Scannen sein sollte.
    """
    import json as _json

    code, text = hole("/api/pairing")
    if code == 404:
        # Kein Fehler in den Dateien, sondern ein aelterer Server: Aenderungen
        # am Python-Teil kommen erst nach einem Neustart an, waehrend die
        # Dateien der Oberflaeche bei jeder Anfrage frisch von der Platte
        # gelesen werden. Als Fehler gemeldet wuerde man an der falschen
        # Stelle suchen.
        s.add(WARN, "Kopplungsdaten", "der laufende Server kennt sie noch nicht",
              "Neustart noetig - die Oberflaeche ist neuer als der Dienst")
        return
    if code != 200:
        s.add(FAIL, "Kopplungsdaten", f"HTTP {code}",
              "Ohne sie zeigt der Fernseher keine Verbindungsdaten")
        return
    try:
        daten = _json.loads(text)
    except ValueError:
        s.add(FAIL, "Kopplungsdaten", "keine gueltige Antwort")
        return

    adressen = daten.get("addresses") or []
    if adressen:
        s.add(OK, "Adresse fuer das Handy", adressen[0]
              + (f"  (auch {daten['name']})" if daten.get("name") else ""))
    else:
        s.add(WARN, "Adresse fuer das Handy", "keine gefunden")

    if daten.get("qr"):
        s.add(OK, "QR-Code", f"{len(daten['qr'])} Zeichen SVG")
    else:
        s.add(WARN, "QR-Code", "wird nicht erzeugt",
              "Paket qrcode fehlt - die Adresse muss abgetippt werden")

    if daten.get("pin"):
        s.add(OK, "PIN auf dem Bildschirm", f"{len(daten['pin'])} Stellen")
    else:
        s.add(WARN, "PIN auf dem Bildschirm", "wird nicht mitgeliefert",
              "Nur das Geraet selbst bekommt sie - trust_local pruefen")


def _web_zugang(config, s: Section):
    """Zugang zur Oberflaeche besorgen: laufender Server oder einer im Speicher."""
    port = config.server.port
    if _port_in_use(port):
        import urllib.error
        import urllib.request

        def hole(pfad: str) -> tuple[int, str]:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{pfad}",
                                            timeout=10) as antwort:
                    return antwort.status, antwort.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as exc:
                return exc.code, ""
            except Exception:
                return 0, ""

        return hole, f"laufender Server auf Port {port}"

    try:
        from .server import create_app

        app, capture, _tv = create_app(config)
        client = app.test_client()

        def hole(pfad: str) -> tuple[int, str]:
            antwort = client.get(pfad, environ_base={"REMOTE_ADDR": "127.0.0.1"})
            return antwort.status_code, antwort.get_data(as_text=True)

        return hole, "frisch gebauter Server (kein laufender gefunden)"
    except Exception as exc:
        s.add(FAIL, "Oberflaeche", f"nicht pruefbar: {type(exc).__name__}: {exc}")
        return None, ""


def _check_knoepfe(s: Section, hole) -> None:
    """Jeden Knopf gegen das pruefen, was ihn empfangen muss.

    Genau daran scheiterten CC, Play/Pause, Hoch, Runter, OK und ESC: der
    Knopf schickte etwas, das niemand entgegennahm, und es passierte
    kommentarlos nichts. Von Hand faellt das erst im Wohnzimmer auf.

    Geprueft wird je Knopf, nicht je Attribut - denn ob ein Befehl
    ankommt, haengt von der Kombination ab. Ein `data-tv`, das die
    Portalseite nicht kennt, ist in Ordnung, sofern der Knopf eine
    Ersatztaste mitbringt: dann lehnt der Server ab und die Taste geht
    ans Betriebssystem. Genau so arbeiten Links und Rechts.
    """
    import re

    code, html = hole("/")
    if code != 200 or not html:
        s.add(WARN, "Knoepfe", "Fernbedienung nicht abrufbar, uebersprungen")
        return

    code, tvjs = hole("/static/js/tv.js")
    code2, remotejs = hole("/static/js/remote.js")
    if code != 200 or code2 != 200:
        s.add(WARN, "Knoepfe", "Skripte nicht abrufbar, uebersprungen")
        return

    from .server import APP_TASTEN, HOTKEYS, ZEIGER

    try:
        from .inputs.win32 import VK as tasten
    except Exception:
        from .inputs.portable import _build_key_map

        tasten = _build_key_map()

    # Nicht .index(): bei einer verstuemmelten tv.js wirft das, und dann
    # zerbricht der ganze Selbsttest an genau dem Fehler, den er melden soll.
    # Statt eines Berichts bekaeme man einen Stacktrace - der Ratloseste aller
    # Ausgaenge. Genau so ist es beim ersten Probelauf passiert.
    beginn = tvjs.find("const actions = {")
    if beginn < 0:
        s.add(FAIL, "Knoepfe", "tv.js enthaelt keine Befehlsliste",
              "Die Datei ist unbrauchbar - siehe den Befund zu tv.js oben")
        return

    # "async" davor muss mitgelesen werden.
    #
    # Ohne das blieb jede Aktion unsichtbar, die auf eine Antwort
    # wartet - und der Selbsttest meldete einen Knopf als tot, den es
    # gibt. Am 12.12.2026 traf es "ruhe", den Ausschaltknopf: "data-tv=
    # ruhe kennt weder tv.js noch gibt es eine Ersatztaste". Er kannte
    # sie sehr wohl, sie heisst nur "async ruhe()".
    #
    # Ein Fehlalarm im eigenen Gesundheitsbericht ist fast schlimmer
    # als ein uebersehener Fehler: Man gewoehnt sich daran, ihn
    # wegzulesen.
    portal_aktionen = set(re.findall(
        r"^    (?:async\s+)?(\w+)\(\)", tvjs[beginn:], re.M)) | {"switch"}
    app_aktionen = set(APP_TASTEN) | {"front", "back", "start"}

    fehler: list[str] = []
    ueber_ersatz = 0
    gepruefte = 0

    for knopf in re.findall(r"<button[^>]*>", html):
        merkmale = dict(re.findall(r'data-([\w-]+)="([^"]*)"', knopf))
        kennung = (re.search(r'id="([^"]+)"', knopf) or [None, ""])[1]
        if not merkmale and not kennung:
            continue
        gepruefte += 1
        ersatz = merkmale.get("fallback-key", "")

        if ersatz and ersatz not in tasten:
            fehler.append(f"Ersatztaste {ersatz} kennt die Tastentabelle nicht")

        if "tv" in merkmale:
            wert = merkmale["tv"]
            if wert in portal_aktionen:
                pass
            elif wert in ZEIGER and ersatz:
                ueber_ersatz += 1      # Zeigermodus, sonst Ersatztaste
            elif ersatz:
                ueber_ersatz += 1
            else:
                fehler.append(f"data-tv={wert} kennt weder tv.js noch gibt es "
                              "eine Ersatztaste")
        elif "key" in merkmale and merkmale["key"] not in tasten:
            fehler.append(f"data-key={merkmale['key']} kennt die Tastentabelle nicht")
        elif "hotkey" in merkmale and merkmale["hotkey"] not in HOTKEYS:
            fehler.append(f"data-hotkey={merkmale['hotkey']} steht nicht in HOTKEYS")
        elif "app" in merkmale and merkmale["app"] not in app_aktionen:
            fehler.append(f"data-app={merkmale['app']} kennt der Server nicht")
        elif "click" in merkmale and merkmale["click"] not in ("left", "right", "middle"):
            fehler.append(f"data-click={merkmale['click']} gibt es nicht")
        elif kennung and not merkmale and f'"#{kennung}"' not in remotejs:
            fehler.append(f"Knopf #{kennung} hat keinen Zuhoerer in remote.js")

    if fehler:
        s.add(FAIL, "Knoepfe",
              f"{len(fehler)} von {gepruefte} ohne Gegenstelle: "
              + "; ".join(fehler[:4]),
              "Der Knopf schickt etwas, das niemand entgegennimmt")
    else:
        detail = f"alle {gepruefte} haben eine Gegenstelle"
        if ueber_ersatz:
            detail += f", davon {ueber_ersatz} ueber die Ersatztaste"
        s.add(OK, "Knoepfe", detail)


def erklaerte_luecken(erklaerungen: dict[str, list[str]],
                      vorhanden: set[str]) -> list[tuple[str, str]]:
    """Welche Firmware erklaert ein gebundener Treiber zu brauchen, und fehlt?

    WARUM ES DIESE ZWEITE QUELLE BRAUCHT

    firmware_luecken() liest, was der Kern vermisst hat - die
    verlaesslichste Quelle, aber zwei Haken: Sie spricht erst, NACHDEM
    jemand abgestimmt hat, und auf dieser Box ist das Kernprotokoll fuer
    den Dienstbenutzer gar nicht lesbar (kernel.dmesg_restrict = 1).

    Diese hier fragt stattdessen die Hardware selbst: Welcher Treiber
    haengt an einem echten Geraet, und welche Firmware erklaert er zu
    brauchen (MODULE_FIRMWARE, lesbar mit "modinfo -F firmware")? Beides
    steht in sysfs und in /lib/modules - fuer jeden lesbar, und schon
    VOR dem ersten Abstimmen.

    "erklaerungen" ist {Treibername: [Dateinamen]}, "vorhanden" die
    Menge der Dateien unter /lib/firmware - volle Namen UND blosse
    Dateinamen, denn ein Treiber nennt "fmacfw.bin", waehrend die Datei
    in "aic8800/fmacfw.bin" liegt. Ohne diese zweite Form meldete die
    Pruefung sechs Treffer fuer einen WLAN-Stick, der nachweislich
    laeuft.

    Gibt (Treiber, Datei) je Luecke zurueck.
    """
    luecken = []
    for treiber, dateien in sorted(erklaerungen.items()):
        for datei in dateien:
            if datei in vorhanden or datei.rsplit("/", 1)[-1] in vorhanden:
                continue
            luecken.append((treiber, datei))
    return luecken


def firmware_luecken(dmesg: str) -> list[str]:
    """Welche Firmware hat der Kern angefordert und NICHT gefunden?

    DER ANLASS

    Am 14.12.2026 stand in dieser Datei ein fest eingetragener Name:
    geprueft wurde auf "dvb-demod-si2168-*.fw". In der Box steckt aber
    ein Panasonic MN88472. Die Pruefung meldete jahrelang
    "Tuner-Firmware: 4 Dateien (si2168)" in Gruen, waehrend der Tuner
    gar nicht abstimmen konnte - die Datei, die ER braucht, fehlte.

    Eine Liste von Namen ist eine Liste dessen, woran jemand gedacht
    hat. Der Kern dagegen sagt selbst, was er vermisst:

        mn88472 12-0018: firmware file 'dvb-demod-mn88472-02.fw' not found
        mn88472 12-0018: Direct firmware load for ... failed with error -2
        mn88472 12-0018: firmware: failed to load ... (-2)

    Und wenn sie spaeter da ist, sagt er auch das:

        mn88472 12-0018: firmware: direct-loading firmware dvb-demod-...

    Darum zaehlt die REIHENFOLGE: Eine Datei, die erst fehlte und dann
    geladen wurde, ist keine Luecke mehr. Sonst meldete diese Pruefung
    nach jeder Reparatur weiter den alten Fehler - dmesg vergisst nicht.

    Gibt die Dateinamen zurueck, die zuletzt gefehlt haben.
    """
    import re

    fehlt = re.compile(
        r"firmware file '([^']+)' not found"
        r"|Direct firmware load for (\S+) failed"
        r"|firmware: failed to load (\S+) \(")
    kam = re.compile(r"firmware: direct-loading firmware (\S+)")

    offen: dict[str, None] = {}
    for zeile in dmesg.splitlines():
        t = kam.search(zeile)
        if t:
            offen.pop(t.group(1), None)
            continue
        t = fehlt.search(zeile)
        if t:
            name = t.group(1) or t.group(2) or t.group(3)
            offen[name] = None
    return sorted(offen)


def dkms_befunde(ausgabe: str, kern: str,
                 vorhanden: list[str] | None = None) -> list[tuple]:
    """Was sagt "dkms status" ueber die Kerne dieser Box?

    Herausgeloest, damit es sich pruefen laesst. Eine Pruefung, die auf
    einer gesunden Box nur "ok" sagen kann, beweist nichts - sie koennte
    genauso gut kaputt sein und es faellt niemandem auf. Die Faelle, auf
    die es ankommt, lassen sich hier vorlegen:
    tests/test_fremdteile.py tut genau das.

    Eine Zeile sieht so aus:

        aic8800/1.0.0, 6.8.12-43-pve, x86_64: installed

    "kern" ist der laufende. "vorhanden" sind alle eingespielten - also
    die Ordner unter /lib/modules.

    WARUM ZWEIERLEI

    Bis zum 14.12.2026 fragte diese Pruefung nur nach dem laufenden
    Kern. Das genuegte, solange "apt-mark hold" auf dem Kern-Metapaket
    lag: es kam gar kein neuer. Seit der Halt gelockert ist, kann ein
    neuer Kern ankommen, OHNE gestartet zu werden - und wenn der Neubau
    dabei scheitert, bliebe diese Pruefung gruen, weil der laufende Kern
    sein Modul ja noch hat. Erst beim naechsten Neustart faellt es auf,
    und dann hat die Box kein Netz mehr, um davon zu erzaehlen.

    Gibt (Stufe, Titel, Text, Rat) je Modul zurueck.
    """
    zeilen = [z.strip() for z in ausgabe.splitlines() if z.strip()]
    if not zeilen:
        return [(INFO, "Keine DKMS-Module", "nichts eingetragen", "")]

    nach_modul: dict[str, list[str]] = {}
    for zeile in zeilen:
        name = zeile.split("/", 1)[0].split(",")[0].strip()
        nach_modul.setdefault(name, []).append(zeile)

    befunde = []
    for name, eintraege in sorted(nach_modul.items()):
        if [z for z in eintraege if kern in z and "installed" in z]:
            befunde.append((OK, "DKMS %s" % name,
                            "gebaut fuer %s" % kern, ""))
            continue
        # Gebaut, aber fuer einen anderen Kern - das ist der stille Fall.
        andere = [z.split(",")[1].strip() for z in eintraege
                  if "," in z] or ["unbekannt"]
        netz = name.startswith("aic")
        befunde.append((
            FAIL if netz else WARN,
            "DKMS %s" % name,
            "NICHT fuer den laufenden Kern gebaut",
            "Laeuft: %s. Gebaut fuer: %s. Nach dem naechsten Neustart "
            "fehlt dieses Modul%s Neu bauen: dkms autoinstall -k %s"
            % (kern, ", ".join(andere),
               " - und damit die einzige Netzverbindung der Box."
               if netz else ".", kern)))

    # Eingespielt, aber nicht gebaut: der Fall, der niemandem auffaellt,
    # weil der laufende Kern sein Modul noch hat.
    for name, eintraege in sorted(nach_modul.items()):
        gebaut = {z.split(",")[1].strip() for z in eintraege
                  if "," in z and "installed" in z}
        offen = [k for k in (vorhanden or []) if k != kern and k not in gebaut]
        if not offen:
            continue
        netz = name.startswith("aic")
        befunde.append((
            WARN,
            "DKMS %s: eingespielter Kern ohne Bau" % name,
            ", ".join(sorted(offen)),
            "Dieser Kern laeuft nicht, liegt aber bereit. Wer auf ihn "
            "umschaltet, startet eine Box ohne dieses Modul%s "
            "Nachbauen: %s"
            % (" - und damit ohne Netz." if netz else ".",
               " ".join("dkms autoinstall -k %s;" % k
                        for k in sorted(offen)).rstrip(";"))))
    return befunde


def check_halbbilder() -> Section:
    """Welche Sender verwobene Halbbilder liefern - und welche ungeprueft sind.

    DER ANLASS

    Am 12.12.2026 fragte der Anwender: "warum muss bibelTV entflochten
    werden und bibel TV impuls nicht?" Die Antwort war, dass Impuls NIE
    GEMESSEN worden war. Von aussen sah das genauso aus wie "gemessen
    und in Ordnung" - bei beiden stand entflechten=False.

    Ein Wahrheitswert kann drei Zustaende nicht tragen. Er behauptet
    Wissen, wo keines ist, und schickt den Suchenden auf eine falsche
    Spur. Deshalb nennt dieser Abschnitt alle drei getrennt.

    Gemessen wird erst, wenn jemand einen Sender zwanzig Sekunden lang
    ansieht - "unbekannt" ist also kein Fehler, sondern der
    Normalzustand fuer alles, was noch niemand geschaut hat.
    """
    from .channels import Channel, ChannelStore

    s = Section("Halbbilder")
    try:
        laden = ChannelStore()
        laden.load()
        kanaele = [k for k in laden.channels if not k.hidden]
    except Exception as fehler:            # noqa: BLE001
        s.add(WARN, "Senderliste", "nicht lesbar: %s" % fehler)
        return s

    if not kanaele:
        s.add(INFO, "Keine Sender", "nichts zu messen")
        return s

    nach_stand = {}
    for k in kanaele:
        nach_stand.setdefault(k.kamm_stand, []).append(k.name)

    verwoben = nach_stand.get(Channel.KAMM_VERWOBEN, [])
    sauber = nach_stand.get(Channel.KAMM_PROGRESSIV, [])
    offen = nach_stand.get(Channel.KAMM_UNBEKANNT, [])

    def kurz(namen, wie_viele=6):
        if len(namen) <= wie_viele:
            return ", ".join(sorted(namen))
        erste = sorted(namen)[:wie_viele]
        return "%s und %d weitere" % (", ".join(erste),
                                      len(namen) - wie_viele)

    if verwoben:
        s.add(INFO, "Werden entflochten",
              "%d: %s" % (len(verwoben), kurz(verwoben)),
              "Kostet Rechenzeit, solange einer davon laeuft.")
    if sauber:
        s.add(OK, "Gemessen, progressiv",
              "%d: %s" % (len(sauber), kurz(sauber)))

    # Der eigentliche Punkt dieses Abschnitts.
    if offen:
        s.add(INFO, "Noch nicht gemessen",
              "%d von %d: %s" % (len(offen), len(kanaele), kurz(offen)),
              "Das heisst NICHT, dass sie sauber sind - nur, dass es "
              "niemand weiss. Gemessen wird nach 20 Sekunden Zusehen.")
    else:
        s.add(OK, "Alle gemessen", "%d Sender" % len(kanaele))

    return s


def check_fremdteile() -> Section:
    """Die Teile, die keinem Paket gehoeren - und deshalb still verschwinden.

    Zwei Dinge dieser Box kommen weder aus Debian noch aus einem Paket:

      * die DVB-Firmware (dvb-demod-si2168-*.fw). Debian paketiert sie
        aus Lizenzgruenden nicht; sie liegt von Hand da.
      * der WLAN-Treiber aic8800, ein DKMS-Modul. Der Stick ist die
        einzige Netzverbindung der Box.
      * alles andere unter /lib/firmware, das keinem Paket gehoert.

    Am 14.12.2026 kam der Grund fuer den dritten Punkt dazu. Beim Umzug
    nach Debian zeigte sich: JEDE Firmware, die diese Box benutzt, gehoerte
    pve-firmware - auch ``radeon/mullins_*``, also das Bild selbst, und
    ``bonaire_uvd/vce``, also die Hardware-Dekodierung. Das Paket ersatzlos
    zu entfernen haette den Fernseher schwarz gemacht, und zwar erst beim
    naechsten Start. Seither liefern die Debian-Pakete sie; aber die Frage
    "wem gehoert diese Datei eigentlich" gehoert seitdem in den Selbsttest.

    Beide koennen durch ein Update nicht geloescht werden - dpkg raeumt
    nur weg, was es selbst installiert hat. Gefaehrlich ist etwas
    anderes: Ein DKMS-Neubau, der nach einem Kernwechsel scheitert,
    faellt niemandem auf. Die Box laeuft weiter, bis jemand neu
    startet, und steht dann ohne Netz da.

    Und die Tuner-Firmware wird erst beim ERSTEN ABSTIMMEN angefordert.
    Ihr Verlust zeigt sich nicht beim Einstecken, sondern Wochen spaeter
    bei einem Suchlauf, der nichts findet.

    Darum fragt der Selbsttest danach. Siehe box/UMZUG-NACH-DEBIAN.md.
    """
    # Oertlich geholt, wie es diese Datei ueberall tut: Der Selbsttest
    # laeuft auch dort, wo es weder /lib/firmware noch dkms gibt.
    import os
    import subprocess
    from pathlib import Path

    s = Section("Fremdteile")
    if not sys.platform.startswith("linux"):
        s.add(INFO, "Nur auf der Box", "diese Pruefung gilt fuer Linux")
        return s

    # --- Die Firmware des Tuners ---------------------------------------
    #
    # Kein fester Name mehr. Hier stand "si2168", und genau daran lag
    # es: die Box hat einen MN88472, die Pruefung war trotzdem gruen.
    firmware = Path("/lib/firmware")
    dvb = sorted(set(firmware.glob("dvb-demod-*.fw"))
                 | set(firmware.glob("dvb-tuner-*.fw")))
    if dvb:
        bausteine = sorted({d.name.split("-")[2] for d in dvb
                            if len(d.name.split("-")) > 2})
        s.add(OK, "Tuner-Firmware",
              "%d Dateien fuer %s" % (len(dvb), ", ".join(bausteine)))
    else:
        s.add(WARN, "Tuner-Firmware fehlt", "kein dvb-demod-/dvb-tuner-*.fw",
              "Ohne sie findet ein Suchlauf nichts - und zwar erst beim "
              "ersten Abstimmen, nicht beim Einstecken. Zurueckspielen: "
              "aus pluggytv-fremdteile.tar.gz.")

    # --- Was der Kern selbst vermisst -----------------------------------
    #
    # Die einzige Quelle, die nicht raet. Vorhandensein beweist nichts:
    # die Datei kann da sein und trotzdem die falsche fuer diesen
    # Baustein. Der Kern dagegen nennt genau die, nach der er gefragt
    # hat.
    try:
        lauf = subprocess.run(["dmesg"], capture_output=True,
                              text=True, timeout=20)
        lesbar = lauf.returncode == 0 and lauf.stdout.strip() != ""
        luecken = firmware_luecken(lauf.stdout) if lesbar else []
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        lesbar, luecken = False, []

    if luecken:
        s.add(FAIL, "Der Kern vermisst Firmware", ", ".join(luecken),
              "Diese Datei hat der Kern angefordert und nicht gefunden. "
              "Sie steckt in pluggytv-fremdteile.tar.gz unter "
              "umzug/dvb-firmware/. Ein Tuner ohne seine Firmware stimmt "
              "nicht ab - und sagt es erst beim Abstimmen, nicht beim "
              "Einstecken.")
    elif not lesbar:
        # NIEMALS schweigen, wenn die Quelle fehlt. Genau daran lag der
        # Fehler vom 14.12.2026: dmesg gibt als Dienstbenutzer Rueckgabe
        # 1 und null Zeichen zurueck - und null Zeichen sahen aus wie
        # "nichts fehlt".
        s.add(INFO, "Kernprotokoll nicht lesbar",
              "dmesg gibt nichts her (kernel.dmesg_restrict)",
              "Nicht geprueft, nicht in Ordnung. Als root nachsehen: "
              "dmesg | grep -i 'firmware.*not found'")

    # --- Was die Hardware selbst erklaert -------------------------------
    #
    # Diese Quelle spricht schon VOR dem ersten Abstimmen und braucht
    # keine Rechte. Betrachtet werden nur Treiber am i2c-Bus
    # (Demodulatoren, Tuner) und solche mit dvb im Namen - der WLAN-Stick
    # haengt an seinem eigenen DKMS-Befund.
    try:
        gebunden = set()
        for bus in ("i2c", "usb"):
            ordner = Path("/sys/bus/%s/devices" % bus)
            if not ordner.is_dir():
                continue
            for geraet in ordner.iterdir():
                verweis = geraet / "driver"
                if not verweis.is_symlink():
                    continue
                name = verweis.resolve().name
                if bus == "i2c" or name.startswith("dvb"):
                    gebunden.add(name)

        erklaerungen = {}
        for treiber in sorted(gebunden):
            lauf = subprocess.run(["modinfo", "-F", "firmware", treiber],
                                  capture_output=True, text=True, timeout=10)
            if lauf.returncode == 0 and lauf.stdout.split():
                erklaerungen[treiber] = lauf.stdout.split()

        da = set()
        for pfad in firmware.rglob("*"):
            if pfad.is_file():
                da.add(str(pfad.relative_to(firmware)).replace("\\", "/"))
                da.add(pfad.name)
        offen = erklaerte_luecken(erklaerungen, da)
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        erklaerungen, offen = {}, []

    if offen:
        s.add(FAIL, "Hardware ohne ihre Firmware",
              ", ".join("%s braucht %s" % (t, d) for t, d in offen[:4]),
              "Dieser Treiber haengt an echter Hardware und erklaert diese "
              "Datei zu brauchen. Sie liegt nirgends unter /lib/firmware. "
              "Nachsehen in pluggytv-fremdteile.tar.gz.")
    elif erklaerungen:
        s.add(OK, "Hardware-Firmware",
              "%d Treiber gefragt, alle versorgt" % len(erklaerungen))

    # --- Die Firmware, ohne die es kein Bild gibt -----------------------
    #
    # Nicht geraten, sondern am 14.12.2026 auf der Box nachgesehen:
    # genau diese Dateien fordert der Kern beim Start an. mullins_* ist
    # die Grafikeinheit, bonaire_* die Video-Einheit darin (sie heisst
    # intern anders als der Chip - deshalb stehen beide Namen hier).
    gebraucht = [
        ("radeon/mullins_ce.bin", "Grafik"),
        ("radeon/mullins_me.bin", "Grafik"),
        ("radeon/mullins_mec.bin", "Grafik"),
        ("radeon/mullins_pfp.bin", "Grafik"),
        ("radeon/mullins_rlc.bin", "Grafik"),
        ("radeon/mullins_sdma.bin", "Grafik"),
        ("radeon/bonaire_uvd.bin", "Dekodierung"),
        ("radeon/BONAIRE_vce.bin", "Kodierung"),
    ]
    fehlend = [(n, w) for n, w in gebraucht if not (firmware / n).exists()]
    if fehlend:
        s.add(FAIL, "Grafik-Firmware fehlt",
              "%d von %d Dateien" % (len(fehlend), len(gebraucht)),
              "Ohne sie bleibt der Fernseher beim naechsten Start schwarz. "
              "Nachholen mit: apt install firmware-amd-graphics")
    else:
        s.add(OK, "Grafik-Firmware", "%d Dateien (radeon)" % len(gebraucht))

    # --- Wem gehoeren sie? ---------------------------------------------
    #
    # Eine Datei ohne Paket ist nicht kaputt - sie ist unsichtbar. Auf
    # Geraet Nummer zwei weiss niemand, dass es sie gibt, und ein Abbild
    # traegt sie mit, ohne sie zu erklaeren. Das ist der eigentliche
    # Mangel, nicht die Gefahr eines Updates.
    herrenlos = []
    for name, _ in gebraucht + [(d.name, "") for d in dvb]:
        pfad = firmware / name
        if not pfad.exists():
            continue
        try:
            lauf = subprocess.run(["dpkg", "-S", str(pfad)],
                                  capture_output=True, text=True, timeout=20)
        except (FileNotFoundError, subprocess.SubprocessError, OSError):
            break                       # kein dpkg - Frage nicht stellbar
        if lauf.returncode != 0:
            herrenlos.append(name)
    if herrenlos:
        s.add(INFO, "Ohne Paket",
              "%d Datei(en): %s" % (len(herrenlos), ", ".join(herrenlos[:3])),
              "Kein Fehler - aber unsichtbar. Ein Update kann sie nicht "
              "loeschen (dpkg raeumt nur Eigenes weg), ein Nachbau aber "
              "auch nicht wiederherstellen. Gesichert in "
              "pluggytv-fremdteile.tar.gz.")

    # --- Der WLAN-Treiber ----------------------------------------------
    kern = os.uname().release
    try:
        lauf = subprocess.run(["dkms", "status"], capture_output=True,
                              text=True, timeout=20)
    except FileNotFoundError:
        s.add(INFO, "Kein DKMS", "dkms ist nicht installiert",
              "Diese Box braucht es fuer den WLAN-Treiber aic8800.")
        return s
    except (subprocess.SubprocessError, OSError) as fehler:
        s.add(WARN, "DKMS nicht abfragbar", str(fehler)[:60])
        return s

    try:
        module = Path("/lib/modules")
        vorhanden = sorted(o.name for o in module.iterdir() if o.is_dir())
    except OSError:
        vorhanden = []

    for stufe, titel, text, rat in dkms_befunde(lauf.stdout, kern, vorhanden):
        s.add(stufe, titel, text, rat)
    return s


def check_autostart() -> Section:
    from . import autostart

    s = Section("Autostart")
    zustand = autostart.status()
    s.add(OK if zustand.ok else WARN, "Eingerichtet" if zustand.ok else "Nicht eingerichtet",
          zustand.detail.replace("\n    ", " | ") if zustand.detail else zustand.message,
          "" if zustand.ok else "Einrichten mit: python -m pluggytv autostart install")

    alt = autostart.find_legacy()
    for eintrag in alt:
        s.add(WARN, "Alter Eintrag gefunden", eintrag,
              "Laeuft die alte Fassung mit, belegt sie den Port und PluggyTV "
              "startet nicht.")
    if not alt:
        s.add(OK, "Keine Altlasten", "keine Autostart-Eintraege frueherer Fassungen")
    return s


# --- Ausgabe ----------------------------------------------------------------

def _sicher(titel: str, pruefung):
    """Eine Pruefung ausfuehren und ihren Absturz in einen Befund verwandeln.

    Ein Selbsttest ist dafuer da, im Fehlerfall zu sprechen. Reisst eine
    einzelne Pruefung den ganzen Bericht mit, ist er genau dann still, wenn
    man ihn braucht - und man sucht den Fehler danach im Selbsttest statt im
    Programm.
    """
    try:
        return pruefung()
    except Exception as exc:
        s = Section(titel)
        s.add(FAIL, "Pruefung abgebrochen", f"{type(exc).__name__}: {exc}",
              "Das ist ein Fehler im Selbsttest selbst - der Befund darunter "
              "fehlt also, nicht das Gepruefte")
        return s


def check_dvb() -> Section:
    """Antenne und Kabel: ist ein Tuner da, und kann er arbeiten?

    Bewusst OHNE Frequenzdurchlauf. Ein Messdurchgang ueber 28 Frequenzen
    dauert zwei Minuten; ein Selbsttest, der so lange braucht, wird nicht
    benutzt. Geprueft wird nur, was in Sekunden feststeht: Werkzeuge,
    Geraet, Faehigkeiten, Firmware. Das Messen hat seinen eigenen Weg
    ueber dvb.signal_messen().
    """
    s = Section("Antenne und Kabel")
    try:
        from . import dvb

        tuner = dvb.tuner_finden()
        if not tuner:
            s.add(INFO, "Kein Tuner", "nichts unter /dev/dvb",
                  "Ohne Tuner spielt PluggyTV nur Internetstroeme - das ist "
                  "kein Fehler, sondern der Normalfall.")
            return s

        gut, meldung = dvb.werkzeuge_da()
        if not gut:
            s.add(FAIL, "Werkzeuge fehlen", meldung)

        for geraet in tuner:
            s.add(OK, f"Adapter {geraet.adapter}", geraet.name)
            kann = []
            if geraet.kann_t2:
                kann.append("Antenne (DVB-T2)")
            if geraet.kann_kabel:
                kann.append("Kabel (DVB-C)")
            s.add(INFO if kann else WARN, "  Empfangsarten",
                  ", ".join(kann) if kann else "keine erkannt")

        fehlt = dvb.firmware_fehlt()
        if fehlt:
            s.add(FAIL, "Firmware fehlt", fehlt,
                  dvb.FIRMWARE_HINWEIS)
        else:
            s.add(OK, "Firmware", "keine Fehlanforderung im Protokoll")

        s.add(INFO, "Suchlauf", "ueber das Portal starten",
              "Dauert einige Minuten: erst wird jede Frequenz gemessen, "
              "dann werden nur die tragfaehigen durchsucht.")
    except Exception as exc:                     # noqa: BLE001
        s.add(FAIL, "Antenne und Kabel", str(exc))
    return s


def run_all(config) -> list[Section]:
    return [
        _sicher("Umgebung", check_environment),
        _sicher("Abhaengigkeiten", check_dependencies),
        _sicher("Eingabe", check_input),
        _sicher("Bildschirmaufnahme", check_capture),
        _sicher("Anzeige", check_display),
        _sicher("Zwischenablage", check_clipboard),
        _sicher("Konfiguration", lambda: check_config(config)),
        _sicher("Senderliste", check_channels),
        _sicher("Antenne und Kabel", check_dvb),
        _sicher("Halbbilder", check_halbbilder),
        _sicher("Fremdteile", check_fremdteile),
        _sicher("Netzwerk", lambda: check_network(config)),
        _sicher("Oberflaeche", lambda: check_web(config)),
        _sicher("Autostart", check_autostart),
    ]


def print_report(sections: list[Section]) -> int:
    """Bericht ausgeben. Rueckgabe ist der Beendigungscode."""
    breite = 74
    print("\n" + "=" * breite)
    print("  PluggyTV - Selbsttest")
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
