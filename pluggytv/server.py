"""Webserver: Seiten ausliefern, WebSocket bedienen, Befehle ausfuehren.

Der wichtigste Unterschied zum Vorgaengerprojekt steckt in der Uebertragung.

**Vorher:** Ein HTTP-Aufruf pro Mausbewegung (``fetch('/move?x=..&y=..')``) und
ein MJPEG-Dauerstream fuer das Bild. Beides hat je einen eigenen Fehler:

* Pro Bewegung ein kompletter Anfrage-Antwort-Wechsel. Deshalb musste die
  Oberflaeche auf 40 Millisekunden drosseln, sonst staute sich alles.
* Bei MJPEG schiebt der Server Bilder los, ohne zu wissen, ob das Handy
  hinterherkommt. Ist die Verbindung langsamer als die Aufnahme, fuellen sich
  die Puffer und der Rueckstand waechst immer weiter. Genau das Gefuehl von
  "die Maus reagiert Sekunden zu spaet".

**Jetzt:** Eine WebSocket-Verbindung fuer beides. Eingaben gehen ohne
Verbindungsaufbau raus, und fuer das Video gilt eine einfache Regel: der
Server schickt erst dann das naechste Bild, wenn der Client das vorherige
bestaetigt hat. Ist die Leitung langsam, kommen eben weniger Bilder an - aber
immer die aktuellsten, und der Rueckstand kann nicht wachsen.
"""

from __future__ import annotations

import json
import logging
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import flask
from flask_sock import Sock

from . import inputs
from . import abschalten as abschalten_modul
from . import apps
from . import channels
from . import epg as epg_modul
from . import erinnerung as erinnerung_modul
from . import erweiterung as erweiterung_modul
from . import recorder as recorder_modul
from . import ton as ton_modul

from . import stick as stick_modul
from . import entflechter as entflechter_modul
from . import ruhe as ruhe_modul
from . import quellen as quellen_modul
from . import umleiter as umleiter_modul
from . import crawler as crawler_modul
from . import diagnose as diagnose_modul
from .capture import ScreenCapture
from .config import (Config, app_dir, tuner_gesehen_lesen,
                     tuner_gesehen_schreiben)
from .display import DisplayController, Mode
from .security import (COOKIE_NAME, SecurityManager, client_address,
                       require_origin, require_session, same_origin)
from .tuner import Tunerverwaltung, liste_ohne_vorlauf, liste_tragfaehig
from .tv import TvService

log = logging.getLogger(__name__)

#: Zwischengespeicherte Kennung samt Zeitpunkt der letzten Ermittlung.
_asset_stand: tuple[str, float] = ("", 0.0)


def _ordner_waehlen(start: str) -> tuple[str, str]:
    """Dateidialog des Systems oeffnen. Gibt (Pfad, Fehler) zurueck."""
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError:
        return "", "Ohne tkinter gibt es keinen Dialog - Pfad bitte eintippen"

    try:
        wurzel = tkinter.Tk()
        wurzel.withdraw()
        wurzel.attributes("-topmost", True)
        gewaehlt = filedialog.askdirectory(
            title="Ordner fuer Aufnahmen", initialdir=start or None)
        wurzel.destroy()
    except Exception as exc:      # pragma: no cover - haengt am Fenstersystem
        return "", f"Dialog nicht moeglich: {exc}"
    return gewaehlt or "", ""


def asset_version() -> str:

    """Kennung des aktuellen Standes der Oberflaechendateien.


    Anlass: Nach einer Aenderung an tv.js lief die Portalseite des Anwenders
    weiter mit dem Stand von Stunden zuvor. Ein bereits geladenes Skript
    tauscht sich nicht von selbst aus, auch bei "no-cache" nicht - gefragt
    wird nur beim Laden. Am Geraet an der Wand faellt das nicht auf; es sieht
    aus, als sei die Aenderung wirkungslos, und man sucht den Fehler an der
    falschen Stelle. Genau das ist passiert.

    Genommen wird der juengste Zeitstempel aller Dateien, die die Oberflaeche
    ausmachen. Fuenf Sekunden zwischengespeichert, damit die regelmaessige
    Nachfrage nicht jedes Mal den Ordner durchlaeuft.
    """
    global _asset_stand
    jetzt = time.monotonic()
    if _asset_stand[0] and jetzt - _asset_stand[1] < 5.0:
        return _asset_stand[0]

    wurzel = Path(__file__).parent / "web"
    juengste = 0.0
    for pfad in wurzel.rglob("*"):
        if pfad.suffix in (".js", ".css", ".html") and pfad.is_file():
            juengste = max(juengste, pfad.stat().st_mtime)
    _asset_stand = (str(int(juengste)), jetzt)
    return _asset_stand[0]

WEB_DIR = Path(__file__).parent / "web"

#: Abstand der WebSocket-Lebenszeichen in Sekunden.
#:
#: Heimrouter werfen untaetige TCP-Verbindungen ueblicherweise nach fuenf
#: Minuten aus ihrer Tabelle. Zwanzig Sekunden liegen komfortabel darunter und
#: kosten praktisch nichts - ein Ping ist ein paar Byte.
WS_PING_INTERVAL = 20

#: Tastenkombinationen, die die Oberflaeche unter einem Kurznamen anfordert.
#: Tasten, die erst den Fokus brauchen. Siehe _on_app.
#:
#: Beide wirken auf den Browser selbst, nicht auf die Seite: F11 schaltet
#: sein Vollbild um, Escape verlaesst es wieder.
#: Befehle, die bei laufender Fremd-App den Zeiger bewegen statt das Portal.
ZEIGER = ("up", "down", "left", "right", "ok")

#: Grundschritt des Zeigers in Bildpunkten.
ZEIGER_SCHRITT = 38

#: Bis zu diesem Vielfachen waechst der Schritt beim Halten.
ZEIGER_MAX = 6

#: Wie nah am Bildrand als "am Rand" gilt.
#:
#: Zwei Bildpunkte reichen: move_relative begrenzt ohnehin auf den Rand, der
#: Zeiger sitzt dort also genau. Eine grosszuegige Zone waere schaedlich -
#: dann liesse sich nichts mehr anklicken, was unten im Bild steht.
ZEIGER_RANDTOLERANZ = 2

APP_TASTEN = {
    "kiosk": "f11",
    "esc": "esc",
}

#: Eine Fremd-App fuer alle Verbindungen. Es gibt nur einen Bildschirm an der
#: Wand, also auch nur eine App darauf.
APPS = apps.AppLauncher()

#: Eine Programmzeitschrift fuer alle Verbindungen - die Daten sind fuer alle
#: dieselben, und 130000 Sendungen mehrfach im Speicher zu halten waere Unfug.
EPG = epg_modul.EpgStore()

#: Der Aufnehmer. Wird beim Erzeugen der Anwendung eingerichtet, weil er den
#: Ordner aus der Konfiguration braucht.
RECORDER: recorder_modul.Recorder | None = None

#: Der Wecker fuer vorgemerkte Sendungen. Ebenfalls erst beim Erzeugen - er
#: braucht einen Ordner, und er muss dem Portal Bescheid sagen koennen.
#:
#: Seine Liste liegt NICHT im Aufnahmeordner. Der kann auf einem USB-Stick
#: liegen und gewechselt werden (siehe ordner_wechseln im Aufnehmer); eine
#: Erinnerung, die beim Abziehen des Sticks verschwindet, waere eine Falle.
WECKER: erinnerung_modul.Wecker | None = None


def aufnahmeordner(config: Config) -> Path:
    """Wohin aufgenommen wird - aus der Konfiguration oder daneben."""
    gewaehlt = (config.recording.folder or "").strip()
    if gewaehlt:
        return Path(gewaehlt).expanduser()
    return app_dir() / "Aufnahmen"

HOTKEYS = {
    "taskmanager": ("ctrl", "shift", "esc"),
    "copy": ("ctrl", "c"),
    "paste": ("ctrl", "v"),
    "cut": ("ctrl", "x"),
    "selectall": ("ctrl", "a"),
    "undo": ("ctrl", "z"),
    "close": ("alt", "f4"),
    "switch": ("alt", "tab"),
    "desktop": ("win", "d"),
    "lock": ("win", "l"),
}


def create_app(config: Config,
               display: DisplayController | None = None,
               ) -> tuple[flask.Flask, ScreenCapture, TvService]:
    """Flask-Anwendung samt Aufnahme und Fernsehdienst aufbauen.

    display: der gemeinsame Umschalter fuer Notebook-Bildschirm und Fernseher.
    Er wird hereingereicht, weil sich Handy und schwebender Knopf denselben
    Zustand teilen muessen - im Vorgaengerprojekt lag der in einer Datei unter
    %TEMP% und geriet regelmaessig durcheinander.
    """
    app = flask.Flask(
        __name__,
        template_folder=str(WEB_DIR / "templates"),
        static_folder=str(WEB_DIR / "static"),
    )
    app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024

    # Vorlagen bei jeder Aenderung neu einlesen.
    #
    # Jinja uebersetzt eine Vorlage einmal und behaelt sie im Speicher. Eine
    # Aenderung an remote.html wirkt dann erst nach einem Neustart des
    # Servers - und das faellt boesartig spaet auf: die Datei enthaelt das
    # Neue, der Server liefert das Alte, und man sucht den Fehler im
    # Browser. Genau so ist es passiert, bei data-repeat.
    #
    # Schlimmer noch am Geraet an der Wand: dort startet niemand den Server
    # neu. Die Seiten frischen sich inzwischen selbst auf - das nuetzt aber
    # nichts, wenn der Server ihnen weiter die alte Fassung gibt.
    #
    # Der Preis ist ein Zeitstempelvergleich je Anfrage. Bei einer Handvoll
    # Seiten ist das nichts.
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    app.jinja_env.auto_reload = True

    backend = inputs.get_backend()
    capture = ScreenCapture(config.capture, cursor_provider=backend.cursor_pos)
    if display is None:
        display = DisplayController(Mode(config.display.tv_mode),
                                    Mode(config.display.normal_mode))
    security = SecurityManager(config.security, app_dir() / "geraete.json")

    # Antenne und Kabel. Die Verwaltung wird immer angelegt, auch ohne
    # angeschlossenen Tuner - dann ist ihre Senderliste eben leer. So
    # muessen die Routen darunter nicht staendig pruefen, ob es sie gibt.
    tuner_verwaltung = Tunerverwaltung(
        conf_datei=app_dir() / "dvb-sender.conf",
        arbeitsordner=Path(tempfile.gettempdir()) / "pluggytv-dvb")

    def dvb_kennung(adresse: str) -> str:
        """Die Senderkennung aus "/dvb/<kennung>/..." - oder nichts."""
        teile = adresse.split("/")
        return teile[2] if adresse.startswith("/dvb/") and len(teile) > 2 else ""

    def aufnahmequelle(adresse: str) -> tuple[str, str]:
        """Woraus eine Aufnahme liest - und warum es sonst nicht geht.

        Ein Antennensender steht in der Liste mit der Adresse
        "/dvb/<kennung>/index.m3u8". Die zeigt auf das Portal selbst und
        ist fuer ffmpeg kein Pfad: Am 24.10.2026 scheiterte jede Aufnahme
        eines Antennensenders mit "No such file or directory" - sie waren
        schlicht nicht aufnehmbar.

        Genommen wird deshalb der ARBEITSORDNER des laufenden Stroms,
        nicht der Umweg ueber HTTP. Das spart die Anmeldung und haengt
        nicht daran, ob die Ausnahme fuer das eigene Geraet gerade gilt -
        hinter einem Reverse Proxy gilt sie naemlich nicht.

        Der Aufruf von anfordern() ist beabsichtigt: er stimmt den Sender
        ab, falls noch niemand zusieht.
        """
        kennung = dvb_kennung(adresse)
        if not kennung:
            return adresse, ""
        ordner, grund = tuner_verwaltung.anfordern(kennung)
        if ordner is None:
            return "", grund

        # Auf die erste tragfaehige Abspielliste warten.
        #
        # anfordern() stimmt nur ab; bis das erste Segment geschrieben
        # ist, vergehen gemessene neun Sekunden. Ohne diese Schleife
        # startete ffmpeg sofort und scheiterte an einer Datei, die es
        # noch gar nicht gab - derselbe Fehlertext wie vorher, nur mit
        # einem anderen Pfad darin.
        liste = ordner / "index.m3u8"
        for _ in range(100):                 # bis zu 25 Sekunden
            if liste_tragfaehig(liste):
                return str(liste), ""
            time.sleep(0.25)
        return "", "Der Sender liefert kein Bild. Signal zu schwach?"

    def nimmt_auf(kennung: str) -> bool:
        """Laeuft auf diesem Sender gerade eine Aufnahme?

        Die Wache des Tuners fragt das, bevor sie einen unbeachteten
        Strom beendet. Gefragt statt gemeldet: ein gemerkter Schalter
        bliebe stehen, wenn eine Aufnahme ungewoehnlich endet, und wuerde
        den Tuner fuer immer festhalten.
        """
        return any(dvb_kennung(q) == kennung
                   for q in RECORDER.laufende_quellen())

    tuner_verwaltung.aufnahme_prueferin = nimmt_auf

    #: Wann dieser Server angefangen hat - auf ganze Sekunden.
    #:
    #: Die Portalseite merkt sich daran, ob sie die Kopplungseinblendung in
    #: DIESEM Lauf schon einmal weggetippt bekommen hat. So verschwindet sie
    #: fuer Neuladen und Sendersprünge, kommt aber beim naechsten Start des
    #: Servers wieder - genau wie ein Fernseher, der nach dem Einschalten
    #: erneut nach seiner Fernbedienung fragt, solange keine angelernt ist.
    gestartet = int(time.time())
    tv = TvService()

    # --- Antennensender ohne Empfangsteil ---------------------------------
    #
    # Wird der Tuner abgezogen, bleiben seine Sender in der Liste stehen -
    # und jeder Aufruf endet in einer Absage. Der Anwender hat das am
    # 24.10.2026 angemerkt: "falls kein Tunergeraet angeschlossen ist
    # sollen eventuell vorhandene Kabel und Antennen Sender nach 1 Std.
    # automatisch aus der Senderliste fliegen."
    #
    # AUSGEBLENDET, nicht geloescht. Fuer den Anwender ist das dasselbe -
    # sie sind aus der Liste weg -, aber beim Wiederanstecken sind sie
    # sofort zurueck, ohne neuen Suchlauf. Wer sie wirklich los sein will,
    # loescht sie von Hand.
    #
    # Die Stunde ist Absicht: ein Tuner ist beim Hochfahren manchmal ein
    # paar Sekunden nicht da, und ein kurzer Wackler am USB-Stecker soll
    # die Liste nicht umbauen.
    TUNERFRIST_S = 3600.0
    TUNERPRUEFUNG_S = 300.0

    def tunerwache() -> None:
        import time as zeit_modul
        from . import dvb as dvb_pruefer

        # Der Zeitpunkt ueberlebt den Neustart.
        #
        # Vorher lief die Frist ab dem SERVERSTART. Startet die Box
        # oefter als einmal pro Stunde neu - und am 24.10.2026 hat sie
        # das reichlich getan -, wird die Stunde nie voll, und die Sender
        # eines abgezogenen Tuners bleiben fuer immer stehen.
        zuletzt = tuner_gesehen_lesen()
        if not zuletzt:
            # Noch nie etwas gemerkt: nichts behaupten, Frist faengt
            # jetzt an. Ein frisch eingerichtetes Geraet soll seine
            # Senderliste nicht im ersten Moment leerraeumen.
            zuletzt = zeit_modul.time()
            tuner_gesehen_schreiben(zuletzt)

        # Gleich beim Start pruefen, nicht erst in fuenf Minuten: war die
        # Box einen Tag aus und der Tuner ist weg, soll das sofort
        # auffallen.
        while True:
            try:
                da = bool(dvb_pruefer.tuner_finden())
            except Exception as exc:        # nie die Wache daran haengen
                log.debug("Tunersuche fehlgeschlagen: %s", exc)
                zeit_modul.sleep(TUNERPRUEFUNG_S)
                continue

            jetzt = zeit_modul.time()
            if da:
                # Nicht bei jedem Durchgang schreiben - eine Minute
                # Koernung genuegt, und die Platte dankt es.
                if jetzt - zuletzt > 60:
                    tuner_gesehen_schreiben(jetzt)
                zuletzt = jetzt
                if tv.store.dvb_einblenden():
                    _liste_geaendert()
            elif jetzt - zuletzt >= TUNERFRIST_S:
                if tv.store.dvb_ausblenden():
                    _liste_geaendert()

            zeit_modul.sleep(TUNERPRUEFUNG_S)



    # Aufnehmer einrichten. Er braucht den Ordner aus der Konfiguration und
    # muss vor der ersten Anfrage stehen - eine Aufnahme, die scheitert, weil
    # niemand ihn angelegt hat, waere ein alberner Fehler.
    global RECORDER
    if RECORDER is None:
        RECORDER = recorder_modul.Recorder(
            aufnahmeordner(config),
            vorlauf=config.recording.pre_minutes,
            nachlauf=config.recording.post_minutes)
        RECORDER.starten()

    # Erst jetzt: vorher gibt es den Rekorder noch nicht. Ohne diese
    # Zeile bleibt ein Antennensender unaufnehmbar - ffmpeg bekaeme
    # "/dvb/<kennung>/index.m3u8" und laese es als Dateipfad.
    RECORDER.quelle_aufloesen = aufnahmequelle

    # Wecker einrichten. Seine beiden Draehte nach aussen werden hier
    # gelegt, denn nur hier gibt es den Fernsehdienst.
    global WECKER
    if WECKER is None:
        WECKER = erinnerung_modul.Wecker(app_dir())
        WECKER.starten()

    def erinnerung_melden(eintrag, minuten: int, schaltet: bool) -> None:
        """Die Einblendung auf dem Fernseher anstossen.

        Geschickt wird auch, OB umgeschaltet wird. Ein Fernseher, der von
        selbst den Sender wechselt, ist sonst ein Geist in der Maschine -
        die Einblendung muss es vorher ansagen.

        `schaltet` kommt vom Wecker und ist NICHT eintrag.switch: fallen
        zwei Umschaltwuensche auf denselben Augenblick, gewinnt nur einer,
        und die Einblendung der anderen darf nichts versprechen.
        """
        tv.broadcast({
            "t": "erinnerung",
            "titel": eintrag.title,
            "kanal": eintrag.channel,
            "minuten": minuten,
            "umschalten": bool(schaltet),
        })


    WECKER.melder = erinnerung_melden
    WECKER.umschalter = tv.switch_to


    app.extensions["security"] = security

    # Regelmaessige Lebenszeichen auf Protokollebene.
    #
    # Ohne sie stirbt eine untaetige Verbindung leise: Heimrouter werfen
    # TCP-Verbindungen nach einigen Minuten Stille aus ihrer Tabelle, ohne
    # das einer Seite mitzuteilen. Zurueck bleibt eine halboffene Verbindung -
    # das Handy haelt sie fuer intakt, ws.send() gelingt scheinbar, und die
    # Tastendruecke verschwinden spurlos. Der Verbindungspunkt bleibt gruen.
    #
    # Genau das war im Betrieb zu beobachten: nach einigen Minuten ohne
    # Bedienung reagierte nichts mehr. Besonders im Blind-Modus, wo ohnehin
    # keine Bilder fliessen und deshalb gar kein Verkehr entsteht.
    app.config["SOCK_SERVER_OPTIONS"] = {"ping_interval": WS_PING_INTERVAL}

    sock = Sock(app)

    # Offene Fernbedienungsverbindungen. Der Prueflauf laeuft im Hintergrund
    # und muss allen Zusehenden melden koennen, wie weit er ist.
    remotes: set = set()
    remotes_lock = threading.Lock()

    #: Hat sich seit dem Einschalten ueberhaupt schon eine Fernbedienung
    #: gemeldet?
    #:
    #: Daran haengt der Notausgang gegen das Aussperren. Ist ein Handy
    #: angelernt, aber verloren oder kaputt, bleibt sein Eintrag stehen -
    #: die Kopplungsanzeige erschiene nie wieder, und ohne Tastatur am
    #: Geraet kaeme niemand mehr hinein.
    #:
    #: Deshalb zeigt die Portalseite die PIN nach dem Einschalten noch
    #: einige Minuten, solange sich nichts gemeldet hat. Wer den Stecker
    #: ziehen kann, steht im Wohnzimmer - das ist dieselbe Schwelle, die
    #: auch ein Fernseher ansetzt, und eine angemessene.
    #:
    #: Als Behaelter und nicht als blosse Variable, damit die
    #: WebSocket-Funktion weiter unten ihn ohne nonlocal setzen kann.
    seit_start = {"remote_gesehen": False}

    #: Wie lange die PIN notfalls zu sehen ist - gerechnet ab dem ersten
    #: Hinsehen, nicht ab dem Serverstart. Warum, steht in _pin_zeigen().
    #:
    #: Der Notausgang gegen das Aussperren. Ist ein Handy angelernt, aber
    #: verloren oder kaputt, bleibt sein Eintrag stehen - ohne diese Frist
    #: erschiene die Kopplungsanzeige nie wieder, und ohne Tastatur am
    #: Geraet kaeme niemand mehr hinein. Fuenf Minuten reichen zum Koppeln
    #: und sind kurz genug, dass die Nummer nicht den Abend ueber im Bild
    #: steht. Wer den Stecker ziehen kann, steht ohnehin im Wohnzimmer.
    ANLERNFENSTER = 5 * 60

    #: Ob und bis wann die PIN am Fernseher stehen soll. "bis": None heisst
    #: unbefristet - bis sich eine Fernbedienung meldet.
    #:
    #: Dass der SERVER das entscheidet und nicht die Portalseite, ist der
    #: Kern der Sache. Die Seite rechnete es sich frueher aus vier Feldern
    #: zusammen, darunter der Anzahl gespeicherter Sitzungen. Darin ist das
    #: Abmelden nicht zu sehen, denn Abmelden ist ein Ereignis und kein
    #: Zustand: wer sein Handy abmeldete, waehrend noch die Sitzung eines
    #: zweiten Geraets gespeichert war, stand vor einem Fernseher ohne PIN
    #: und kam nicht mehr herein. Genau so ist es am 21.10.2026 passiert.
    pin_fenster = {"offen": True, "bis": None, "frist": ANLERNFENSTER}

    def _pin_zeigen() -> bool:
        """Soll die PIN jetzt am Fernseher stehen?

        Eine Regel: sie steht genau dann, wenn niemand hereinkommt.

        Im laufenden Betrieb - Handy gekoppelt, liegt aber in der Tasche -
        bleibt sie aus. Sonst stuende sie die meiste Zeit im Bild, und das
        waere nicht nur haesslich: die PIN ist nur so vertraulich wie das
        Wohnzimmer.
        """
        with remotes_lock:
            if remotes:
                return False          # jemand ist verbunden, der kommt rein
        if not security.active_sessions():
            return True               # nie gekoppelt, oder alles abgemeldet
        if not pin_fenster["offen"]:
            return False
        if pin_fenster["frist"] is not None:
            # Die Frist laeuft erst, wenn jemand hinsehen KANN - also wenn
            # das Portal die Koppeldaten erstmals abfragt. Ab Serverstart
            # zu zaehlen war falsch: am 21.10.2026 gemessen brauchte das
            # Einlesen der Programmdaten 66,7 Sekunden, und erst danach
            # antwortet das Portal ueberhaupt; dazu die Zeit, bis der
            # Browser das Bild aufgebaut hat. Ein Viertel des Fensters war
            # herum, bevor am Fernseher etwas zu sehen war - und bei einer
            # lahmen Programmquelle (es gab schon einen vier Stunden alten
            # 404 aus dem CDN) waere es ganz vorbei gewesen, ohne dass es
            # je jemand gesehen haette. Das Sicherheitsnetz haette dann nur
            # auf dem Papier bestanden.
            pin_fenster["bis"] = time.time() + pin_fenster["frist"]
            pin_fenster["frist"] = None
        if pin_fenster["bis"] is None:
            return True               # unbefristet, bis sich eine meldet
        return time.time() < pin_fenster["bis"]

    #: Der Knopf auf der Anmeldeseite: "PIN am Fernseher zeigen".
    #:
    #: Der Anwender hat die Luecke gefunden und gleich die Loesung
    #: mitgeliefert (12.12.2026): "man koennte auf der fernbedienung
    #: einen knopf unter dem fenster einbauen wo die pin abgefragt wird.
    #: drueckt man diesen knopf wird am fernsher nur die pin angezeigt
    #: selbt wenn die box ausgeschaltet ist".
    #:
    #: Warum das NICHTS preisgibt: Der Knopf zeigt die PIN auf dem
    #: FERNSEHER. Wer ihn aus der Kueche drueckt, sieht nichts. Die
    #: Vertraulichkeit bleibt genau dort, wo sie ohnehin liegt - im
    #: Wohnzimmer. Darum braucht er auch keine Sitzung: Wer eine haette,
    #: braeuchte ihn nicht.
    PIN_KNOPF_FENSTER = 3 * 60

    #: Fruehestens alle so viele Sekunden. Gegen das Spiel, den Fernseher
    #: aus Langeweile immer wieder aufzuwecken - nicht gegen einen
    #: Angreifer, denn zu sehen bekommt der nichts.
    PIN_KNOPF_SPERRE = 20

    #: "druck" ist die laufende Nummer des Knopfdrucks. Sie muss sein,
    #: weil jeder Druck einen eigenen Zeitgeber startet, "weckte" aber
    #: allen gemeinsam ist - siehe zurueck().
    pin_knopf = {"zuletzt": 0.0, "weckte": False, "druck": 0}

    def _broadcast_all(payload: dict) -> None:
        """An Handys UND Portalseiten schicken.

        Beide haengen an verschiedenen WebSocket-Pfaden - /ws und /ws/tv -,
        und der Prueflauf laesst sich von beiden Seiten anstossen. Wer ihn
        angestossen hat, soll auch zusehen koennen.
        """
        with remotes_lock:
            offene = list(remotes)
        for verbindung in offene:
            verbindung.notify(payload)
        tv.broadcast(payload)

    # --- Seiten -------------------------------------------------------------

    @app.get("/login")
    def login():
        address = client_address(config.security)
        if security.allow_without_pin(flask.request.remote_addr or ""):
            ziel = flask.request.args.get("next") or "/"
            if not ziel.startswith("/") or ziel.startswith("//"):
                ziel = "/"
            return flask.redirect(ziel)
        if security.is_locked(address):
            return flask.render_template(
                "login.html",
                error=f"Zu viele Fehlversuche. Noch {security.lock_expires_in(address)} "
                      f"Sekunden gesperrt.",
                locked=True,
            ), 429
        return flask.render_template("login.html", error=None, locked=False)

    @app.post("/login")
    @require_origin
    def do_login():
        address = client_address(config.security)
        pin = (flask.request.form.get("pin") or "").strip()
        session = security.check_pin(pin, address)

        if session is None:
            if security.is_locked(address):
                message = (f"Zu viele Fehlversuche. Noch "
                           f"{security.lock_expires_in(address)} Sekunden gesperrt.")
            else:
                message = (f"PIN falsch. Noch {security.attempts_left(address)} "
                           f"Versuche.")
            return flask.render_template("login.html", error=message,
                                         locked=security.is_locked(address)), 401

        target = flask.request.args.get("next") or "/"
        # Nur eigene Pfade zulassen - sonst waere das eine offene Weiterleitung.
        if not target.startswith("/") or target.startswith("//"):
            target = "/"

        response = flask.make_response(flask.redirect(target))
        response.set_cookie(
            COOKIE_NAME, session.token,
            # So lange, wie die Anmeldung selbst gilt. Ein Keks, der frueher
            # verfaellt als die Sitzung dahinter, waere die zweite Stelle, an
            # der dieselbe Frage noch einmal gestellt wird.
            max_age=max(60, int(session.expires - time.time())),
            httponly=True,      # kein Zugriff aus JavaScript
            samesite="Strict",  # wird bei Anfragen von fremden Seiten nicht mitgeschickt
        )
        return response

    @app.post("/logout")
    @require_origin
    def logout():
        security.revoke(flask.request.cookies.get(COOKIE_NAME))
        # Abmelden kann aussperren. Ist danach niemand mehr verbunden, muss
        # die PIN am Fernseher stehen - und zwar unbefristet, bis sich
        # wieder eine Fernbedienung meldet. Eine Frist waere hier falsch:
        # wer sich ausgesperrt hat, steht womoeglich erst morgen wieder
        # davor. Die Portalseite erfaehrt es ueber die offene Verbindung,
        # denn sie fragt von sich aus nur nach, solange die Anzeige offen
        # ist - und beim Abmelden ist sie zu.
        with remotes_lock:
            allein = not remotes
        if allein:
            pin_fenster["offen"] = True
            pin_fenster["bis"] = None
            pin_fenster["frist"] = None        # unbefristet, nicht befristet
            seit_start["remote_gesehen"] = False
            tv.broadcast({"t": "abgemeldet"})
        response = flask.make_response(flask.redirect("/login"))
        response.delete_cookie(COOKIE_NAME)
        return response

    @app.after_request
    def seiten_nicht_aufheben(antwort):
        """Gerenderte Seiten duerfen nicht im Browser liegenbleiben.

        Am 22.12.2026 gemeldet: "die Fernbedienung zeigt mir noch die
        selbe fassung von gestern abend." Der Dienst lieferte da laengst
        die neue aus - nachgemessen am HTML, das er herausgab -, aber auf
        dem Handy lag die alte.

        Die Kopfzeilen von "/" waren: Server, Date, Content-Type,
        Content-Length, Connection. KEIN Cache-Control. Ohne diese
        Angabe darf ein Browser nach eigenem Gutduenken aufheben, und ein
        Handy, das die Fernbedienung als App vom Startbildschirm haelt,
        tut das gern und lange.

        Die statischen Dateien waren nie das Problem: Flask schickt
        dafuer "no-cache", und ihre Adressen tragen ohnehin die Fassung
        als Parameter. Nur die gerenderten Seiten fielen durch - und
        genau in ihnen steht das meta-Feld, an dem die Versionswache
        erkennt, dass es etwas Neues gibt. Lag die Seite fest, lag auch
        die Wache fest.

        Zentral statt je Route, damit kuenftige Seiten nicht wieder
        durchfallen. Nur text/html - Bilder und Daten setzen ihre
        Kopfzeilen selbst, wo es darauf ankommt.
        """
        if antwort.mimetype == "text/html":
            antwort.headers.setdefault("Cache-Control",
                                       "no-store, must-revalidate")
        return antwort

    @app.get("/")
    @require_session
    def index():
        return flask.render_template("remote.html")

    @app.get("/tv")
    @require_session
    def tv_page():
        """Fernsehportal - gedacht fuer den Browser auf dem PC."""
        return flask.render_template("tv.html")

    # --- Datenschnittstellen -------------------------------------------------

    @app.context_processor
    def _asset_kennung():
        return {"assets": asset_version()}

    @app.get("/api/apps")
    @require_session
    def api_apps():
        """Welche Fremd-Apps eingerichtet sind - und ob gerade eine laeuft."""
        return flask.jsonify(
            entries=[{"id": e.id, "name": e.name, "symbol": e.symbol}
                     for e in config.apps.entries],
            state=APPS.status(),
        )

    @app.get("/api/recordings")
    @require_session
    def api_recordings():
        """Was aufgenommen wurde, was laeuft und was vorgemerkt ist."""
        return flask.jsonify(RECORDER.status())

    @app.post("/api/recordings")
    @require_origin
    @require_session
    def api_record_start():
        """Aufnahme starten oder vormerken.

        Drei Faelle, und sie unterscheiden sich nur an den Zeitangaben:

        * **"start" und "stop"** - die Sendung kommt erst noch. Sie wird
          vorgemerkt, Vor- und Nachlauf kommen dazu.
        * **nur "stop"** - die Sendung laeuft schon. Dann sofort anfangen
          und am Sendungsende aufhoeren; der Anfang fehlt, das Ende sitzt.
        * **gar keine** - freies Mitschneiden, bis jemand es beendet.

        Der mittlere Fall fehlte bis zum 23.10.2026. Eine laufende Sendung
        wurde als freies Mitschneiden behandelt, und ihr Ende ging dabei
        verloren - die Aufnahme lief dann weiter, bis jemand sie von Hand
        beendete.
        """
        daten = flask.request.get_json(silent=True) or {}
        kanal = tv.store.find(str(daten.get("channel", "")))
        if kanal is None:
            return flask.jsonify(ok=False, error="Unbekannter Sender"), 404

        titel = str(daten.get("title") or kanal.name)
        beginn, ende = daten.get("start"), daten.get("stop")

        try:
            von = datetime.fromisoformat(str(beginn)) if beginn else None
            bis = datetime.fromisoformat(str(ende)) if ende else None
        except ValueError:
            return flask.jsonify(ok=False, error="Zeitangabe unlesbar"), 400

        if von is not None and bis is not None:
            auftrag, fehler = RECORDER.planen(kanal.name, kanal.url, titel, von, bis)
        elif bis is not None:
            auftrag, fehler = RECORDER.sofort(
                kanal.name, kanal.url, titel,
                bis=bis + timedelta(minutes=RECORDER.nachlauf))
        else:
            auftrag, fehler = RECORDER.sofort(kanal.name, kanal.url, titel)

        if auftrag is None:
            return flask.jsonify(ok=False, error=fehler)
        return flask.jsonify(ok=True, job=auftrag.as_dict())

    @app.get("/api/abschalten")
    @require_session
    def api_abschalten_stand():
        """Was ein Abschalten gerade kosten wuerde - bevor jemand drueckt.

        Die Fernbedienung holt das, wenn die Rueckfrage aufgeht, und
        setzt den Satz hinein. Ein allgemeiner Hinweis wird nach dem
        dritten Mal weggeklickt; einer, der "2 Aufnahmen sind
        vorgemerkt" sagt, nicht.

        Der Weg muss MITKOMMEN. Ein Neustart kostet die laufende
        Aufnahme, ein Abschalten alle kuenftigen - am 22.12.2026 stand
        beim Neustart "2 Aufnahmen sind vorgemerkt", und die laufende,
        die gleich abbrechen wuerde, kam in dem Satz gar nicht vor.
        """
        moeglich, grund = abschalten_modul.moeglich()
        weg = flask.request.args.get("weg", "aus")
        if weg not in abschalten_modul.WEGE:
            weg = "aus"
        return flask.jsonify(
            moeglich=moeglich,
            grund=grund,
            weg=weg,
            **abschalten_modul.was_faellt_aus(
                RECORDER.status() if RECORDER else None,
                WECKER.status() if WECKER else None,
                weg=weg),
        )

    @app.post("/api/abschalten")
    @require_origin
    @require_session
    def api_abschalten():
        """Herunterfahren oder neu starten - nur mit ausdruecklicher Zusage.

        "bestaetigt" kommt aus der Rueckfrage und nirgendwo sonst her.
        Ohne das Flag lehnt abschalten.ausfuehren() ab; die Regel steht
        dort und nicht hier, damit sie auch gilt, wenn dieser Weg
        einmal nicht der einzige ist.
        """
        daten = flask.request.get_json(silent=True) or {}
        weg = str(daten.get("weg", ""))
        ok, meldung = abschalten_modul.ausfuehren(
            weg, bool(daten.get("bestaetigt")))
        if ok:
            log.warning("Abschalten %r ausgeloest von %s", weg,
                        flask.request.remote_addr)
        return flask.jsonify(ok=ok, error=meldung)

    @app.post("/api/recordings/stop")
    @require_origin
    @require_session
    def api_record_stop():
        daten = flask.request.get_json(silent=True) or {}
        ok, meldung = RECORDER.stoppen(str(daten.get("id", "")))
        return flask.jsonify(ok=ok, error=meldung)

    @app.post("/api/recordings/delete")
    @require_origin
    @require_session
    def api_record_delete():
        """Eintrag streichen; die Datei nur auf ausdruecklichen Wunsch."""
        daten = flask.request.get_json(silent=True) or {}
        ok, meldung = RECORDER.entfernen(str(daten.get("id", "")),
                                         bool(daten.get("file")))
        return flask.jsonify(ok=ok, error=meldung)

    @app.post("/api/recordings/folder")
    @require_origin
    @require_session
    def api_record_folder():
        """Den Aufnahmeordner wechseln - und die Wahl behalten."""
        daten = flask.request.get_json(silent=True) or {}
        pfad = str(daten.get("folder", "")).strip()
        if not pfad:
            return flask.jsonify(ok=False, error="Kein Pfad angegeben"), 400

        ok, meldung = RECORDER.ordner_wechseln(pfad)
        if not ok:
            return flask.jsonify(ok=False, error=meldung)

        config.recording.folder = str(RECORDER.ordner)
        config.save()
        return flask.jsonify(ok=True, folder=str(RECORDER.ordner))

    @app.post("/api/recordings/browse")
    @require_origin
    @require_session
    def api_record_browse():
        """Einen Ordner mit dem Dateidialog des Betriebssystems waehlen.

        Der Dialog erscheint auf dem Geraet, auf dem PluggyTV laeuft - also auf
        dem Fernseher. Das ist Absicht: einen Pfad dieses Rechners kann ein
        Browser auf dem Handy gar nicht kennen, und abtippen will ihn
        niemand.
        """
        gewaehlt, fehler = _ordner_waehlen(str(RECORDER.ordner))
        if fehler:
            return flask.jsonify(ok=False, error=fehler)
        if not gewaehlt:
            return flask.jsonify(ok=False, error="", cancelled=True)
        return flask.jsonify(ok=True, folder=gewaehlt)

    @app.get("/recordings/<kennung>")
    @require_session
    def recording_file(kennung: str):
        """Eine Aufnahme ausliefern.

        Mit `conditional=True`, damit der Browser springen kann: ohne
        Bereichsanfragen muesste er eine zwei Gigabyte grosse Datei von vorn
        laden, nur um die letzte Viertelstunde zu sehen.

        Ausgeliefert wird nur, was in der Auftragsliste steht - nicht ein
        beliebiger Pfad. Sonst waere das hier ein Fenster in das ganze
        Dateisystem.
        """
        eintrag = next((a for a in RECORDER.status()["jobs"]
                        if a["id"] == kennung), None)
        if eintrag is None or not eintrag.get("file"):
            return flask.jsonify(error="Unbekannte Aufnahme"), 404

        datei = Path(eintrag["file"])
        if not datei.exists():
            return flask.jsonify(error="Datei nicht mehr vorhanden"), 404
        return flask.send_file(datei, mimetype="video/mp4", conditional=True)

    @app.get("/api/epg")
    @require_session
    def api_epg():
        """Was gerade laeuft und was danach kommt - fuer alle Sender.

        Ein Aufruf fuer die ganze Liste statt einer je Sender: die Oberflaeche
        will beides zugleich zeigen, in der Zeile und ueber dem Bild, und 144
        Einzelabfragen waeren Unsinn.

        Sender ohne Programmdaten fehlen im Ergebnis. Das ist der Normalfall
        fuer Buergerkanaele und Radio-Bildschirme; die Oberflaeche zeigt dort
        einfach nichts, statt eine Luecke zu behaupten.
        """
        if EPG.veraltet() and not EPG.status()["loading"]:
            EPG.laden_im_hintergrund()

        stunden = flask.request.args.get("hours", type=float)

        # Fensteranfang fuer die Datums-Reiter. Die Portalseite schickt eine
        # vollstaendige ISO-Zeit MIT Zeitversatz, etwa
        # "2026-12-20T00:00:00+01:00". Damit bleibt die Frage, wann ein Tag
        # anfaengt, dort, wo sie hingehoert: beim Browser, der die Zeitzone
        # des Zuschauers kennt. Der Server rechnet nicht nach.
        von = None
        roh = flask.request.args.get("from")
        if roh:
            try:
                von = datetime.fromisoformat(roh)
            except ValueError:
                return flask.jsonify(error="from ist keine ISO-Zeit"), 400
            if von.tzinfo is None:
                return flask.jsonify(error="from braucht einen Zeitversatz"), 400

        # 26 statt der frueheren 12 Stunden: ein Datums-Reiter zeigt einen
        # ganzen Tag, und der heutige faengt zur halben Stunde vor jetzt an -
        # um 00:05 sind das 24 Stunden plus Rest. Gemessen am 19.12.2026 auf
        # der Box: 12 h waren 1,03 MB und 0,17 s, 4 h waren 0,48 MB. Die
        # Seite holt das von 127.0.0.1, also vom selben Geraet; die rund
        # 1,9 MB eines ganzen Tages kosten keine Leitung, nur Arbeitsspeicher.
        ergebnis = {}
        reichweiten = []
        for kanal in tv.store.channels:
            kennung, guete = EPG.zuordnen(kanal.name, kanal.tvg_id, kanal.epg_id)
            if not kennung:
                continue
            bis = EPG.reicht_bis(kennung)
            if bis:
                reichweiten.append(bis)
            sendungen = (EPG.fenster(kennung, min(stunden, 26.0), von) if stunden
                         else EPG.jetzt_und_danach(kennung, 2))
            if not sendungen:
                continue
            ergebnis[kanal.name] = {"source": kennung, "quality": guete,
                                    "programmes": sendungen}
        return flask.jsonify(epg=ergebnis, state=EPG.status(),
                             days=epg_modul.anzahl_tage(reichweiten))

    @app.get("/api/erinnerungen")
    @require_session
    def api_erinnerungen():
        """Was vorgemerkt ist."""
        return flask.jsonify(WECKER.status())

    @app.post("/api/erinnerungen")
    @require_session
    def api_erinnerung_setzen():
        """Eine Sendung vormerken - nur erinnern oder auch umschalten.

        `switch` ist die Wahl des Zuschauers und der eigentliche Unterschied
        zu einem Merkzettel: ohne sie kommt fuenf Minuten vorher eine
        Einblendung und sonst nichts, mit ihr schaltet die Box zum Beginn
        auch um.

        Der Sender wird gegen die Liste geprueft, nicht nur uebernommen.
        Sonst stuende in der Erinnerung ein Name, den es nicht gibt, und der
        Senderwechsel scheiterte Stunden spaeter - zu einem Zeitpunkt, an
        dem niemand mehr weiss, woher er kommt.
        """
        daten = flask.request.get_json(silent=True) or {}
        kanal = tv.store.find(str(daten.get("channel", "")))
        if kanal is None:
            return flask.jsonify(ok=False, error="Unbekannter Sender"), 404

        roh = str(daten.get("start") or "")
        try:
            beginn = datetime.fromisoformat(roh)
        except ValueError:
            return flask.jsonify(ok=False, error="Zeitangabe unlesbar"), 400
        if beginn.tzinfo is None:
            return flask.jsonify(ok=False,
                                 error="Zeitangabe ohne Zeitversatz"), 400

        eintrag, meldung = WECKER.vormerken(
            kanal.name, str(daten.get("title") or kanal.name), beginn,
            bool(daten.get("switch")))
        if eintrag is None:
            return flask.jsonify(ok=False, error=meldung), 400
        return flask.jsonify(ok=True, reminder=eintrag.as_dict(),
                             note=meldung)

    @app.post("/api/erinnerungen/weg")
    @require_session
    def api_erinnerung_streichen():
        """Eine Erinnerung wieder streichen."""
        daten = flask.request.get_json(silent=True) or {}
        ok, meldung = WECKER.streichen(str(daten.get("id", "")))
        if not ok:
            return flask.jsonify(ok=False, error=meldung), 404
        return flask.jsonify(ok=True)

    @app.post("/api/volume")
    def api_volume():

        """Die Box meldet eine geaenderte Lautstaerke.

        Geaendert wird sie nicht hier, sondern vom Fenstermanager ueber
        pactl - siehe box/lautstaerke.sh und box/openbox-medientasten.xml.
        Die Portalseite erfaehrt davon sonst nichts und koennte keinen
        Balken zeigen; sie regelt ja nicht selbst.

        Nur vom Geraet selbst annehmbar. Von aussen hat niemand etwas
        darueber zu melden, wie laut dieser Fernseher gerade ist.
        """
        if not security.is_local(flask.request.remote_addr or ""):
            return flask.jsonify(error="nur vom Geraet selbst"), 403
        quelle = flask.request.get_json(silent=True) or flask.request.form
        try:
            wert = int(float(quelle.get("level")))
        except (TypeError, ValueError):
            return flask.jsonify(error="level fehlt oder ist keine Zahl"), 400
        if not 0 <= wert <= 100:
            return flask.jsonify(error="level ausserhalb 0..100"), 400
        stumm = str(quelle.get("muted", "")).lower() in ("1", "true", "yes", "ja")
        tv.broadcast({"t": "volume", "level": wert, "muted": stumm})
        return flask.jsonify(ok=True, level=wert, muted=stumm)

    @app.get("/api/wlan")
    @require_session
    def api_wlan():
        """Zustand des Funkgeraets und sichtbare Netze."""
        from . import wlan

        neu = flask.request.args.get("scan") == "1"
        return flask.jsonify(status=wlan.status(),
                             netze=wlan.netze(neu_suchen=neu))

    @app.post("/api/wlan/connect")
    @require_origin
    @require_session
    def api_wlan_connect():
        """Mit einem Funknetz verbinden.

        Das Passwort kommt aus der Fernbedienung und geht unveraendert an
        wlan.verbinden(), das es ueber die Standardeingabe an nmcli
        weiterreicht. Es wird NICHT protokolliert - weder hier noch dort -,
        und es landet auch nicht in der Antwort.
        """
        from . import wlan

        daten = flask.request.get_json(silent=True) or {}
        ok, meldung = wlan.verbinden(str(daten.get("ssid", "")),
                                     str(daten.get("password", "")))
        return flask.jsonify(ok=ok, message=meldung, status=wlan.status())

    @app.post("/api/wlan/disconnect")
    @require_origin
    @require_session
    def api_wlan_disconnect():
        """Funkverbindung loesen. Die Kabelverbindung bleibt unberuehrt."""
        from . import wlan

        ok, meldung = wlan.trennen()
        return flask.jsonify(ok=ok, message=meldung, status=wlan.status())

    @app.get("/api/version")
    def api_version():
        """Damit eine offene Seite merkt, dass sie veraltet ist."""
        return flask.jsonify(assets=asset_version())

    @app.get("/api/pairing")
    @require_session
    def api_pairing():
        """Adresse, QR-Code und PIN fuer die Einblendung auf dem Fernseher.

        Die PIN nur an das Geraet selbst. Ein angemeldetes Handy braucht sie
        nicht - es ist ja schon drin -, und wer eine Sitzung erbeutet hat,
        soll daraus nicht auch noch den Dauerschluessel lesen koennen.
        """
        from .pairing import kopplung

        from .firewall import bericht

        lokal = security.allow_without_pin(flask.request.remote_addr or "")
        daten = kopplung(config, mit_pin=lokal)
        with remotes_lock:
            daten["remotes"] = len(remotes)
        # Wie viele Geraete ueberhaupt gekoppelt sind - auch die gerade
        # ausgeschalteten. Daran entscheidet die Portalseite, ob sie den
        # QR-Code einblendet. Frueher entschied das ein Merker im Browser,
        # und der weiss nichts: er ueberlebt kein neues Browserprofil, und
        # er kennt kein Handy, das an einem anderen Abend gekoppelt wurde.
        daten["bekannt"] = len(security.active_sessions())
        daten["start"] = gestartet
        daten["remote_gesehen"] = seit_start["remote_gesehen"]
        daten["pin_zeigen"] = _pin_zeigen()
        # Der Firewallbefund beschreibt diesen Rechner - er geht denselben
        # Weg wie die PIN und bleibt beim Geraet selbst.
        if lokal:
            daten["firewall"] = bericht()
        return flask.jsonify(daten)

    #: Sollen nicht erreichbare Sender in der Liste stehen?
    #:
    #: Gilt fuer ALLE Ansichten gemeinsam - Fernbedienung wie Fernseher.
    #: Vorher war es ein reiner Merker im Handy: dort verschwanden die
    #: toten Sender, am Fernseher standen sie weiter da. Zwei Geraete,
    #: zwei Wahrheiten ueber dieselbe Liste.
    #:
    #: Der Zustand liegt deshalb im Server und nicht in einer der beiden
    #: Oberflaechen. Er wird nicht gespeichert: "Tote zeigen" ist ein Blick
    #: zum Nachsehen, keine Einstellung, die einen Neustart ueberdauern
    #: soll.
    anzeige = {"tote": False}

    @app.get("/api/channels")
    @require_session
    def api_channels():
        versteckte = flask.request.args.get("all") == "1"
        daten = tv.as_dict(include_hidden=versteckte)
        # Mit der Liste mitgeben, damit eine neu geladene Seite den
        # gemeinsamen Stand kennt und nicht bei ihrer eigenen Vorgabe
        # anfaengt.
        daten["tote"] = anzeige["tote"]
        # Und der Entertain-Modus: die Portalseite muss beim Laden wissen,
        # ob JEDER Sender ueber die Box laufen soll oder nur die
        # verwobenen. Anders als "tote" ueberdauert er den Neustart - er
        # ist eine Einstellung und kein Blick zum Nachsehen.
        daten["zeitversetzung"] = bool(config.zeitversetzung.an)
        return flask.jsonify(daten)

    @app.post("/api/channels/tote")
    @require_origin
    @require_session
    def api_channels_tote():
        """Nicht erreichbare Sender ein- oder ausblenden - ueberall."""
        daten = flask.request.get_json(silent=True) or {}
        anzeige["tote"] = bool(daten.get("on"))
        tv.broadcast({"t": "tote", "on": anzeige["tote"]})
        return flask.jsonify(ok=True, tote=anzeige["tote"])

    def _liste_geaendert() -> None:
        """Den Portalseiten sagen, dass die Senderliste sich geaendert hat.

        Die Oberflaeche am Fernseher laedt ihre Liste beim Seitenaufbau und
        danach nur auf Zuruf. Ohne diesen Zuruf blieb sie stehen: ein am
        Handy gesetzter Favorit stand in der Fernbedienung, am Fernseher
        aber nicht. Der Anwender hat es am 22.10.2026 gemeldet.

        Der Empfaenger gab es dabei laengst - tv.js hoert auf "channels"
        und ruft loadChannels(). Gesendet hat ihn nur nie jemand, und zwar
        in KEINER der sechs Routen, die die Liste aendern. Favoriten waren
        nur der Fall, der auffiel.

        Bewusst nicht bei jeder Aenderung: mark_playback und resolve laufen
        bei JEDEM Senderwechsel und wuerden die Liste staendig neu bauen
        lassen. Die eine Zeile, die sich dabei aendert, frischt das Portal
        selbst auf - siehe die Behandlung in tv.js.
        """
        tv.broadcast({"t": "channels"})

    @app.post("/api/channels/flag")
    @require_origin
    @require_session
    def api_channel_flag():
        """Favorit oder Ausgeblendet setzen."""
        daten = flask.request.get_json(silent=True) or {}
        ok = tv.store.set_flag(str(daten.get("name", "")),
                               str(daten.get("field", "")),
                               bool(daten.get("value")))
        if ok:
            _liste_geaendert()
        return flask.jsonify(ok=ok, channels=tv.as_dict(include_hidden=True))

    @app.post("/api/channels/playback")
    @require_origin
    @require_session
    def api_channel_playback():
        """Der Abspieler meldet, ob ein Sender wirklich laeuft."""
        daten = flask.request.get_json(silent=True) or {}
        geaendert = tv.store.mark_playback(str(daten.get("name", "")),
                                           bool(daten.get("ok")),
                                           str(daten.get("error", "")))
        return flask.jsonify(ok=True, channel=geaendert)

    @app.post("/api/channels/resolve")
    @require_origin
    @require_session
    def api_channel_resolve():
        """Eine abspielbare Adresse besorgen, auch wenn der Anbieter zickt.

        Gedacht fuer Server, die die Master-Playlist meist abweisen und nur
        gelegentlich einen Sitzungsplatz vergeben - siehe resolve_stream in
        channels.py. Der Browser kann das nicht selbst: hls.js gibt nach
        wenigen Fehlversuchen auf, und laenger warten wuerde die Oberflaeche
        blockieren. Hier darf es dauern.
        """
        daten = flask.request.get_json(silent=True) or {}
        kanal = tv.store.find(str(daten.get("name", "")))
        if kanal is None:
            return flask.jsonify(ok=False, error="Unbekannter Sender"), 404

        ziel, versuche, fehler = channels.playable_url(kanal.url)
        if not ziel:
            log.info("%s nicht aufloesbar nach %d Versuchen: %s",
                     kanal.name, versuche, fehler)
            return flask.jsonify(ok=False, error=fehler, attempts=versuche)

        if not kanal.resolve_first:
            tv.store.mark_resolve_first(kanal.name)
        return flask.jsonify(ok=True, url=ziel, attempts=versuche)

    @app.get("/" + entflechter_modul.ORDNER + "/<datei>")
    def api_entflochten(datei: str):
        """Die oertlich entflochtenen Segmente ausliefern.

        KEIN eigener Sitzungsdekorator, mit Absicht und mit Grund: hls.js
        holt Playlist und Segmente laufend nach, und eine abgelaufene
        Sitzung mitten im Film waere ein schwarzes Bild statt einer
        Fehlermeldung. Die mitgelieferten Dateien unter /static liegen
        aus demselben Grund offen. Geschuetzt wird stattdessen der PFAD:
        nur
        "index.m3u8" und "seg-NNNNN.ts" kommen durch (ERLAUBT), sonst
        waere diese Route ein Leseloch in das Datenverzeichnis, in dem
        auch geraete.json liegt.

        Jeder Abruf setzt die Leerlaufuhr zurueck. Das ist die einzige
        Abschaltung, die ohne Mitarbeit der Oberflaeche funktioniert:
        wer den Fernseher ausschaltet, meldet sich nicht ab.
        """
        if not entflechter_modul.ERLAUBT.match(datei):
            flask.abort(404)
        entflechter_modul.DER.beruehrt()
        typ = ("application/vnd.apple.mpegurl" if datei.endswith(".m3u8")
               else "video/mp2t")
        try:
            antwort = flask.send_from_directory(
                str(entflechter_modul.DER.ordner), datei,
                mimetype=typ, max_age=0)
        except Exception:
            flask.abort(404)
        antwort.headers["Cache-Control"] = "no-store"
        return antwort

    def _sender_zu_kennung(kenn: str):
        """Welcher Sender steckt hinter dieser Kennung?

        Von aussen kommt nur ein Kuerzel, nie eine Adresse. Wer die
        Route aufruft, kann also kein Ziel vorgeben - umgeleitet wird
        ausschliesslich, was in der eigenen Senderliste steht.
        """
        if not umleiter_modul.KENNUNG_MUSTER.match(kenn or ""):
            return None
        for kanal in tv.store.channels:
            if umleiter_modul.kennung(kanal.name) == kenn:
                return kanal
        return None

    @app.get("/" + umleiter_modul.ORDNER + "/<kenn>/index.m3u8")
    def api_umleiter_liste(kenn: str):
        """Die Playlist eines Senders ueber den eigenen Server ausliefern.

        KEIN Sitzungsdekorator, aus demselben Grund wie bei
        /entflochten/: hls.js holt laufend nach, und eine abgelaufene
        Sitzung mitten im Film waere ein schwarzes Bild statt einer
        Meldung. Geschuetzt wird der WEG - die Kennung muss zu einem
        Sender der eigenen Liste gehoeren.
        """
        kanal = _sender_zu_kennung(kenn)
        if kanal is None:
            flask.abort(404)

        ziel, _status = umleiter_modul.endgueltige_adresse(kanal.url)
        status, roh, _typ = umleiter_modul.holen(ziel, verweis=ziel)
        if status != 200 or not roh:
            log.info("Umleiter: %s lieferte HTTP %s", kanal.name, status)
            flask.abort(502)
        if not umleiter_modul.ist_playlist(roh):
            log.info("Umleiter: %s lieferte keine Playlist", kanal.name)
            flask.abort(502)

        # Die ENDGUELTIGE Adresse merken: relative Verweise in der
        # Playlist beziehen sich auf sie, nicht auf die erste. Und nur
        # von diesem Rechner werden spaeter Segmente angenommen.
        umleiter_modul.merken(kenn, ziel)
        praefix = "/%s/%s/s/" % (umleiter_modul.ORDNER, kenn)
        text, wirte = umleiter_modul.playlist_umschreiben(
            roh.decode("utf-8", errors="replace"), ziel, praefix)
        # Nur Rechner freischalten, die der Anbieter selbst genannt hat.
        umleiter_modul.wirte_erlauben(kenn, wirte)

        antwort = flask.Response(
            text, mimetype="application/vnd.apple.mpegurl")
        antwort.headers["Cache-Control"] = "no-store"
        return antwort

    @app.get("/" + umleiter_modul.ORDNER + "/<kenn>/s/<paket>")
    def api_umleiter_stueck(kenn: str, paket: str):
        """Ein Segment, einen Schluessel oder eine Unter-Playlist holen.

        Der zweite Riegel sitzt hier: Geliefert wird nur, was auf
        demselben Rechner liegt wie die Playlist des Senders. Ohne
        diese Pruefung waere die Route ein offener Umleiter - jeder im
        Netz koennte sich beliebige Adressen ueber die Box holen lassen.
        """
        if _sender_zu_kennung(kenn) is None:
            flask.abort(404)
        adresse = umleiter_modul.auspacken(paket)
        if not adresse:
            flask.abort(400)
        from urllib.parse import urlsplit as _teilen
        wirt = _teilen(adresse).netloc
        if not umleiter_modul.ist_erlaubt(kenn, wirt):
            # Entweder noch keine Playlist geholt (dann weiss niemand,
            # was erlaubt waere), oder ein Rechner, den der Anbieter nie
            # genannt hat.
            log.warning("Umleiter: %s wollte zu %s - abgelehnt",
                        kenn, wirt[:40])
            flask.abort(403)

        # Erst im Gedaechtnis nachsehen. Am 12.12.2026 ueber LTE
        # gemessen: ein zweiter Abruf desselben Segments kostete 7,72 s,
        # und das Diagnoseprotokoll zeigte vier bis sieben Stockungen je
        # Zwanzigsekundenfenster - hls.js wiederholt viel, wenn die
        # Leitung schwankt. Jeder Versuch lud 356 KB neu bei 0,8 Mbit/s.
        gemerkt = umleiter_modul.aus_gedaechtnis(adresse)
        if gemerkt is not None:
            roh, typ = gemerkt
            antwort = flask.Response(roh, mimetype=typ or "video/mp2t")
            antwort.headers["Cache-Control"] = "no-store"
            return antwort

        status, roh, typ = umleiter_modul.holen(adresse, verweis=adresse)
        if status != 200 or not roh:
            flask.abort(502)

        # Unter-Playlists muessen ebenfalls umgeschrieben werden, sonst
        # zeigen ihre Segmente wieder nach draussen.
        if umleiter_modul.ist_playlist(roh):
            praefix = "/%s/%s/s/" % (umleiter_modul.ORDNER, kenn)
            text, wirte = umleiter_modul.playlist_umschreiben(
                roh.decode("utf-8", errors="replace"), adresse, praefix)
            umleiter_modul.wirte_erlauben(kenn, wirte)
            antwort = flask.Response(
                text, mimetype="application/vnd.apple.mpegurl")
        else:
            # Behalten - aber nur Segmente. ins_gedaechtnis() weist
            # Playlists selbst ab; dieser Zweig ist ohnehin der
            # Nicht-Playlist-Zweig.
            umleiter_modul.ins_gedaechtnis(adresse, roh, typ)
            antwort = flask.Response(roh, mimetype=typ or "video/mp2t")
        antwort.headers["Cache-Control"] = "no-store"
        return antwort

    @app.post("/api/channels/umleiten")
    @require_origin
    @require_session
    def api_channel_umleiten():
        """Messen, ob ein Sender den Umleiter braucht - und es vermerken.

        Entschieden wird am Kopfeintrag Access-Control-Allow-Origin,
        nicht am Namen des Anbieters. Damit gilt dieselbe Regel fuer
        jede Quelle, auch fuer solche, die es heute noch nicht gibt.
        """
        daten = flask.request.get_json(silent=True) or {}
        name = str(daten.get("name") or "")
        kanal = tv.store.find(name)
        if kanal is None:
            return flask.jsonify(ok=False, error="Sender unbekannt"), 404
        if not str(kanal.url).startswith("http"):
            return flask.jsonify(ok=False, error="Kein Netzsender"), 400

        noetig, grund = umleiter_modul.braucht_umleiter(kanal.url)
        tv.store.mark_umleiten(kanal.name, noetig, grund)
        log.info("Umleiter fuer %s: %s (%s)", kanal.name,
                 "noetig" if noetig else "nicht noetig", grund)
        return flask.jsonify(
            ok=True, umleiten=noetig, grund=grund,
            url="/%s/%s/index.m3u8" % (umleiter_modul.ORDNER,
                                       umleiter_modul.kennung(kanal.name)))

    @app.post("/api/channels/entflechten-wahl")
    @require_origin
    @require_session
    def api_channel_entflechten_wahl():
        """Entflechten fuer einen Sender abschalten, erzwingen oder der
        Messung ueberlassen.

        Der Anlass, am 12.12.2026: Bibel TV wurde einmal als "151 von
        151 Bildern verwoben" gemessen und seither entflochten. Der
        Anwender widersprach - zu Recht, zwei spaetere Messungen ergaben
        151 von 151 PROGRESSIVEN Bildern. Das Kennzeichen haftet aber
        absichtlich und war nicht abzuschalten.

        Auf zwei Kernen ist das keine Kleinigkeit: Die Umwandlung lief
        mit 1,00x Echtzeit, also ohne jede Reserve, und das Bild fiel
        regelmaessig aus. Mehr Threads half nicht - zwei waren langsamer
        als einer.
        """
        from .channels import Channel
        daten = flask.request.get_json(silent=True) or {}
        kanal = tv.store.find(str(daten.get("name", "")))
        if kanal is None:
            return flask.jsonify(ok=False, error="Unbekannter Sender"), 404
        wahl = str(daten.get("wahl", "")).strip().lower()
        if wahl not in (Channel.WAHL_AUTO, Channel.WAHL_NIE,
                        Channel.WAHL_IMMER):
            return flask.jsonify(
                ok=False, error="wahl muss auto, nie oder immer sein"), 400

        tv.store.mark_entflechten_wahl(kanal.name, wahl)
        frisch = tv.store.find(kanal.name)

        # Steht die Wahl auf "nie", soll der laufende Umsetzer auch
        # aufhoeren - sonst kodiert er weiter, bis ihn jemand ausbremst.
        if wahl == Channel.WAHL_NIE:
            try:
                entflechter_modul.DER.stoppen(
                    "Entflechten fuer %s abgeschaltet" % kanal.name)
            except Exception as fehler:        # noqa: BLE001
                log.debug("Entflechter nicht zu beenden: %s", fehler)

        _liste_geaendert()
        _broadcast_all({"t": "channels",
                        "channels": tv.store.as_dict(include_hidden=True)})
        return flask.jsonify(ok=True, wahl=wahl,
                             entflechten=bool(frisch.entflechten),
                             kamm_stand=frisch.kamm_stand,
                             befund=frisch.kamm_befund)

    def _zeitversetzung_stand() -> dict:
        """Was von der Zeitversetzung nach aussen sichtbar ist."""
        ordner = entflechter_modul.DER.ordner
        return {
            "an": bool(config.zeitversetzung.an),
            "im_speicher": bool(config.zeitversetzung.im_speicher),
            # Nicht dasselbe wie "im_speicher": gewuenscht ist das eine,
            # geworden das andere. Unter Windows gibt es keinen
            # Arbeitsspeicher-Ordner, und dann liegt es doch auf der
            # Platte - das darf die Oberflaeche nicht verschweigen.
            "liegt_im_speicher": str(ordner).startswith(
                str(entflechter_modul.SPEICHER_WURZEL)),
            "ordner": str(ordner),
            "sekunden": (entflechter_modul.SEGMENT_SEKUNDEN
                         * entflechter_modul.FENSTER_SEGMENTE),
        }

    @app.get("/api/zeitversetzung")
    @require_session
    def api_zeitversetzung_lesen():
        return flask.jsonify(**_zeitversetzung_stand())

    @app.post("/api/zeitversetzung")
    @require_origin
    @require_session
    def api_zeitversetzung_schalten():
        """Den Entertain-Modus ein- oder ausschalten.

        An heisst: die Box schreibt JEDEN Sender mit, nicht nur die zehn
        verwobenen - und damit laesst sich ueberall zurueckspulen. Das
        Bild kommt weiter unmittelbar vom Sendernetz, der Senderwechsel
        bleibt also schnell; der Preis ist die doppelte Bandbreite,
        solange ein Sender laeuft. Begruendung samt Messung in config.py
        bei ZeitversetzungConfig und in tv.js bei SPRUNG_SEKUNDEN.

        Gespeichert wird sofort. Wer den Schalter umlegt, meint ihn auch
        morgen noch so; "Als Standard speichern" waere hier ein zweiter
        Handgriff fuer etwas, das man einmal im Jahr anfasst.
        """
        daten = flask.request.get_json(silent=True) or {}
        vorher = (config.zeitversetzung.an, config.zeitversetzung.im_speicher)

        if "an" in daten:
            config.zeitversetzung.an = bool(daten["an"])
        if "im_speicher" in daten:
            config.zeitversetzung.im_speicher = bool(daten["im_speicher"])

        if (config.zeitversetzung.an, config.zeitversetzung.im_speicher) == vorher:
            return flask.jsonify(ok=True, **_zeitversetzung_stand())

        if config.zeitversetzung.im_speicher != vorher[1]:
            # Das haelt die laufende Umwandlung an: sie schreibt sonst
            # weiter in einen Ordner, den niemand mehr ausliefert.
            entflechter_modul.DER.speicherort_waehlen(
                config.zeitversetzung.im_speicher)

        try:
            config.save()
        except OSError as exc:
            # Nicht scheitern lassen: der Modus gilt trotzdem, nur eben
            # nicht ueber den Neustart hinaus. Das ist besser als ein
            # Schalter, der scheinbar nicht reagiert.
            log.warning("config.json nicht schreibbar: %s", exc)

        stand = _zeitversetzung_stand()
        log.info("Zeitversetzung %s (Segmente in %s, Fenster %d s)",
                 "an" if stand["an"] else "aus",
                 "Arbeitsspeicher" if stand["liegt_im_speicher"] else "Platte",
                 stand["sekunden"])
        # Den Portalseiten sagen, dass ab jetzt ein anderer Weg gilt. Sie
        # starten den laufenden Sender neu - sonst bliebe der Schalter bis
        # zum naechsten Senderwechsel ohne sichtbare Wirkung, und niemand
        # wuesste, ob er gegriffen hat.
        tv.broadcast({"t": "zeitversetzung", **stand})
        return flask.jsonify(ok=True, **stand)

    @app.post("/api/channels/entflechten")
    @require_origin
    @require_session
    def api_channel_entflechten():
        """Die oertliche Umwandlung fuer einen Sender anwerfen.

        Zurueck kommt die Adresse, die der Abspieler statt des Originals
        nehmen soll. Geht es nicht, kommt ``ok: false`` samt Grund - der
        Abspieler nimmt dann das Original. Lieber Kaemme als kein Bild.

        ``vorhalt: true`` heisst: nur mitschreiben, der Abspieler haengt
        noch unmittelbar am Sendernetz. Das ist Weg B. Die Adresse kommt
        trotzdem zurueck - gebraucht wird sie erst, wenn jemand
        zurueckspult, und dann ohne neues Warten.
        """
        daten = flask.request.get_json(silent=True) or {}
        kanal = tv.store.find(str(daten.get("name", "")))
        if kanal is None:
            return flask.jsonify(ok=False, error="Unbekannter Sender"), 404
        if not entflechter_modul.verfuegbar():
            return flask.jsonify(ok=False, error="ffmpeg fehlt")

        # Entflechten oder nur umpacken?
        #
        # Das entscheidet der Sender, nicht der Modus: Wer Kaemme traegt,
        # braucht den Filter und den Kodierer (60 % eines Kerns); wer
        # keine traegt, braucht nur das Umpacken (35-41 %). Im
        # Entertain-Modus kommen hier auch die Sender an, die gar nichts
        # zu entflechten haben - fuer sie waere yadif nicht nur unnoetig,
        # sondern schaedlich: auf progressivem Material weicht er das Bild
        # auf. Siehe _soll_entflechten in channels.py; die eine Stelle,
        # an der das entschieden wird.
        ziel = entflechter_modul.DER.starten(
            kanal.name, kanal.url, entflechten=bool(kanal.entflechten),
            vorhalt=bool(daten.get("vorhalt")))
        if not ziel:
            stand = entflechter_modul.DER.status()
            return flask.jsonify(ok=False,
                                 error=stand.get("error") or "nicht gestartet")
        return flask.jsonify(ok=True, url=ziel,
                             state=entflechter_modul.DER.status())

    @app.post("/api/channels/kamm")
    @require_origin
    @require_session
    def api_channel_kamm():
        """Nachmessen, ob ein Sender verwobene Halbbilder traegt.

        Gemessen wird mit ffmpeg idet, nicht an der Beschriftung des
        Stroms: die stand am 08.12.2026 bei allen sechzehn privaten
        Sendern auf "progressive" und war bei fuenf davon falsch.

        Das Ergebnis wird am Sender vermerkt, auch ein negatives - "
        gemessen und sauber" ist etwas anderes als "nie gemessen".
        """
        daten = flask.request.get_json(silent=True) or {}
        kanal = tv.store.find(str(daten.get("name", "")))
        if kanal is None:
            return flask.jsonify(ok=False, error="Unbekannter Sender"), 404
        if not entflechter_modul.verfuegbar():
            return flask.jsonify(ok=False, error="ffmpeg fehlt")
        if entflechter_modul.DER.laeuft():
            # Eine Messung neben einer laufenden Umwandlung waere eine
            # zweite Verbindung zum selben Anbieter und zusaetzliche Last
            # auf zwei Kernen. Beides unnoetig: gemessen wird einmal.
            return flask.jsonify(ok=False, error="Umwandlung laeuft gerade")

        verwoben, befund = entflechter_modul.kamm_messen(kanal.url)
        tv.store.mark_entflechten(kanal.name, verwoben, befund)
        if verwoben:
            _liste_geaendert()
        return flask.jsonify(ok=True, name=kanal.name,
                             interlaced=verwoben, finding=befund)

    @app.get("/api/ruhe")
    @require_session
    def api_ruhe_lesen():
        """Ist der Fernseher gerade abgeschaltet?

        Die Portalseite fragt das beim Laden: kommt sie nach einem
        Neustart waehrend der Ruhe hoch, soll sie nicht ins Dunkle
        hineinspielen.
        """
        return flask.jsonify(ok=True, **ruhe_modul.zustand())

    @app.post("/api/ruhe")
    @require_origin
    @require_session
    def api_ruhe_schalten():
        """Den Fernseher abschalten oder wieder einschalten.

        Ohne Angabe wird umgeschaltet - der Knopf auf der Fernbedienung
        traegt nur ein Symbol und kennt den Zustand nicht. Wer ihn
        kennt, kann ``on`` mitgeben.

        Abgeschaltet wird das BILDSIGNAL, nicht die Box: der Server
        laeuft weiter, und genau deshalb kann das Telefon wieder
        einschalten. Was der Fernseher daraus macht - "Kein Signal",
        Countdown, irgendwann ganz aus -, entscheidet er selbst.
        """
        daten = flask.request.get_json(silent=True) or {}
        soll = daten.get("on")
        soll = (not ruhe_modul.gilt()) if soll is None else bool(soll)

        gelungen, meldung = ruhe_modul.setzen(soll)

        # Die Umwandlung SOFORT beenden, nicht erst in 45 Sekunden.
        #
        # Am 09.12.2026 beim Messen des Stromverbrauchs aufgefallen: zwoelf
        # Sekunden nach dem Abschalten liefen die ffmpeg-Prozesse noch.
        # Die Portalseite laesst die Wiedergabe zwar los, aber der
        # Entflechter merkt das nur daran, dass niemand mehr die Playlist
        # abholt - und darauf wartet die Leerlaufwache LEERLAUF_SEKUNDEN.
        #
        # Ausgerechnet der teuerste Posten lief also weiter, waehrend der
        # Fernseher dunkel war: gemessen 60 % eines Kerns, Spitze 81 %.
        # Die Leerlaufwache bleibt als Netz fuer den Fall, dass die Seite
        # abstuerzt - sie darf nur nicht der einzige Weg sein.
        if gelungen and soll:
            entflechter_modul.DER.stoppen("Ruhe eingeschaltet")

        # Den Portalseiten sagen, was gilt.
        #
        # Ohne das kann der Zustand auseinanderlaufen, und am 09.12.2026
        # ist genau das passiert: eine Messung rief /api/ruhe direkt auf,
        # die Seite erfuhr nichts und spielte weiter aus dem Ordner der
        # Umwandlung - den dieselbe Anfrage gerade geleert hatte. hls.js
        # lief in lauter 404 und gab auf, auf dem Fernseher stand
        # "Sender liefert kein Bild".
        #
        # Ueber den Knopf faellt das nicht auf, weil die Seite dort
        # selbst drueckt. Aber der Zustand liegt in einer Datei auf dem
        # Server, nicht in der Seite - also muss er auch von dort kommen.
        # Jeder andere Weg, der ihn aendert, ist damit gleich richtig
        # bedient.
        # "ruhe-stand" und NICHT "ruhe".
        #
        # Der Knopf auf der Fernbedienung schickt {t:"tv", action:"ruhe"},
        # und der Server reicht das als {t:"ruhe"} an die Portalseite
        # weiter - dort landet es ueber actions[msg.t] bei actions.ruhe.
        # Hiesse die Zustandsmeldung genauso, verschluckt sie den Befehl:
        # die Seite behandelt {t:"ruhe"} ohne "on" als "Zustand bleibt
        # false" und kehrt wortlos zurueck.
        #
        # Genau das ist am 09.12.2026 passiert. Der Knopf war damit tot,
        # und zwar lautlos: remote.js schickt bei einer Absage die
        # Ersatztaste, und dieser Knopf hat keine.
        if gelungen:
            tv.broadcast({"t": "ruhe-stand", "on": soll})
        if not gelungen:
            return flask.jsonify(ok=False, error=meldung,
                                 **ruhe_modul.zustand())
        log.info("Ruhe %s: %s", "ein" if soll else "aus", meldung)
        return flask.jsonify(ok=True, message=meldung, **ruhe_modul.zustand())

    @app.post("/api/channels/order")
    @require_origin
    @require_session
    def api_channel_order():
        namen = (flask.request.get_json(silent=True) or {}).get("names")
        if not isinstance(namen, list):
            return flask.jsonify(ok=False, error="Liste erwartet"), 400
        ok = tv.store.reorder([str(n) for n in namen])
        if ok:
            _liste_geaendert()
        return flask.jsonify(ok=ok)

    @app.post("/api/channels/import")
    @require_origin
    @require_session
    def api_channel_import():
        """Playlist einlesen - entweder von einer Adresse oder als Text."""
        daten = flask.request.get_json(silent=True) or {}
        gruppe = str(daten.get("group") or "Importiert")
        name = str(daten.get("name") or "")

        if daten.get("url"):
            ergebnis = tv.store.import_from_url(str(daten["url"]), gruppe, name)
        elif daten.get("text"):
            ergebnis = tv.store.import_m3u(str(daten["text"]), gruppe)
        else:
            return flask.jsonify(error="Weder url noch text angegeben"), 400

        if ergebnis.get("added"):
            _liste_geaendert()
        ergebnis["channels"] = tv.as_dict(include_hidden=True)
        return flask.jsonify(ergebnis)

    def _quellenpfad() -> Path:
        """Die Quellenliste liegt neben der Senderliste."""
        return quellen_modul.dateipfad(app_dir())

    def _kurze_adresse(adresse: str) -> str:
        """Fuer die Fernbedienung: der Rechnername und der letzte Teil.

        Ganze Adressen sind auf einem Telefon unlesbar lang, und sie
        wuerden die Zeile sprengen, in der sechs davon stehen sollen.
        """
        ohne = adresse.split("://", 1)[-1].rstrip("/")
        teile = ohne.split("/")
        if len(teile) == 1:
            return teile[0]
        return teile[0] + "/…/" + teile[-1]

    @app.post("/api/pin-am-fernseher")
    @require_origin
    def api_pin_am_fernseher():
        """Die PIN am Fernseher zeigen - auch aus dem Ruhezustand.

        Ohne Sitzung erreichbar, und das ist der ganze Zweck: Gerufen
        wird das von der Anmeldeseite, also genau von jemandem, der
        keine Sitzung hat.

        Ist die Box in Ruhe, wird sie geweckt und nach Ablauf des
        Fensters wieder schlafen gelegt - es sei denn, inzwischen hat
        sich wirklich eine Fernbedienung gemeldet. Dann ist das
        Koppeln geglueckt und niemand will den Fernseher gleich wieder
        dunkel haben.
        """
        jetzt = time.time()
        wartet = PIN_KNOPF_SPERRE - (jetzt - pin_knopf["zuletzt"])
        if wartet > 0:
            return flask.jsonify(
                ok=False, retry_in=int(wartet) + 1,
                error="Gerade eben schon – bitte %d Sekunden warten."
                      % (int(wartet) + 1)), 429
        pin_knopf["zuletzt"] = jetzt

        pin_fenster["offen"] = True
        pin_fenster["bis"] = jetzt + PIN_KNOPF_FENSTER
        pin_fenster["frist"] = None

        schlief = ruhe_modul.gilt()
        if schlief:
            ruhe_modul.setzen(False)
            _broadcast_all({"t": "ruhe-stand", "on": False})
        pin_knopf["weckte"] = schlief

        # STEHT EINE FREMD-APP VORN, MUSS SIE WEG.
        #
        # Der Anwender hat es am 21.12.2026 gemeldet: "solange die App
        # offen und im Vordergrund ist, wird die PIN nicht angezeigt".
        # Und so ist es auch - gezeichnet wird die PIN von der
        # Portalseite, und die liegt dann hinter dem App-Fenster. Der
        # Knopf tat also genau nichts Sichtbares.
        #
        # Netflix zu schliessen ist ein Eingriff, aber der kleinere:
        # Ohne ihn laesst sich ueberhaupt keine Fernbedienung mehr
        # koppeln, solange eine App laeuft. Wer koppeln will, steht
        # ohnehin mit dem Handy da und will gleich darauf zum Portal.
        app_stand = APPS.status()
        app_zu = ""
        if app_stand.get("running"):
            app_zu = app_stand.get("name") or "Die App"
            ok_zu, warum = APPS.stop()
            log.info("PIN am Fernseher: %s geschlossen (%s)",
                     app_zu, "ok" if ok_zu else warum)
            if not ok_zu:
                app_zu = ""

        # Dieser Druck bekommt eine Nummer. Ab hier ist er der juengste,
        # und nur der juengste darf abschalten - siehe zurueck().
        druck = pin_knopf["druck"] = pin_knopf["druck"] + 1

        # Die Portalseite fragt von sich aus nur nach, solange die
        # Anzeige offen ist - im Ruhezustand also gar nicht. Sie muss
        # also angestossen werden.
        tv.broadcast({"t": "pin-zeigen"})

        def zurueck(druck: int) -> None:
            """Zurueck in die Ruhe - aber nur, wenn der Druck ins Leere ging.

            druck: die Nummer des Knopfdrucks, der diesen Zeitgeber
            gestartet hat. Stimmt sie nicht mehr, war jemand seither
            wieder am Knopf und dieser Zeitgeber ist ueberholt.

            WAS AM 15.12.2026 PASSIERTE

            Der Anwender kam von der Arbeit, weckte die Box am Fernseher,
            koppelte sein Handy, schaltete auf Welt - und legte das Handy
            beiseite. Drei Minuten nach dem Weckdruck ging das Bild aus,
            mitten in der Sendung.

            Diese Funktion fragte: "ist JETZT GERADE eine Fernbedienung
            verbunden?" Das Handy hatte seine Verbindung aber laengst
            geschlossen (Bildschirm aus, Browser im Hintergrund), also
            war remotes leer - und der Zeitgeber schloss daraus, es sei
            niemand hereingekommen.

            Die richtige Frage ist nicht "wer ist jetzt da", sondern "war
            der Druck auf den Knopf vergeblich". Und darauf gibt es
            bereits eine Antwort: Beim Koppeln setzt der /ws-Weg
            pin_fenster["offen"] auf False. Steht es noch auf True, hat
            sich niemand gemeldet - nur dann ist Abschalten richtig.

            Der alte Test auf remotes bleibt als zweite Bedingung stehen.
            Zwei Gruende, abzubrechen, sind besser als einer; ein
            schwarzer Fernseher mitten in der Sendung ist teuer, ein
            Bildausgang, der drei Minuten zu lange an bleibt, ist billig.

            WAS AM 18.12.2026 PASSIERTE

            Dieselbe Strafe, anderer Weg hinein. Jeder Druck startet
            einen eigenen Zeitgeber, die Merkstellen oben sind aber allen
            gemeinsam. Ein Zeitgeber aus einem FRUEHEREN Druck urteilte
            deshalb nach dem Zustand eines SPAETEREN:

                22:57:21  PIN angefordert (Box war wach)
                22:58:56  PIN angefordert (Box war in Ruhe)
                23:00:26  PIN-Fenster abgelaufen - zurueck in die Ruhe

            23:00:26 ist 22:57:21 + 185 s, also der Zeitgeber des ERSTEN
            Drucks. Er schaltete ab, obwohl das Fenster des zweiten noch
            bis 23:02 lief: statt 185 Sekunden blieben 90 zum Ablesen.

            Genau dahin fuehrt der haeufigste Fall - jemand vertippt sich
            ("Falsche PIN ... noch 4 Versuche") und drueckt fuer eine
            frische noch einmal. Der alte Zeitgeber nimmt ihm dann mitten
            im Koppeln das Bild.

            Darum traegt jeder Druck eine Nummer und gibt sie seinem
            Zeitgeber mit. Nur der juengste Druck entscheidet; ein
            ueberholter Zeitgeber tut gar nichts mehr. Die Bedingungen
            darunter bleiben davon unberuehrt - sie sind richtig, nur hat
            sie der falsche Zeitgeber gestellt.
            """
            if druck != pin_knopf["druck"]:
                # Nicht abschalten und auch sonst nichts: ueber diesen
                # Zustand urteilt der Zeitgeber des juengsten Drucks.
                log.info("Zeitgeber von PIN-Druck %d ist ueberholt "
                         "(inzwischen %d) - er tut nichts",
                         druck, pin_knopf["druck"])
                return
            if not pin_knopf["weckte"]:
                return
            with remotes_lock:
                jemand_da = bool(remotes)
                gekoppelt = not pin_fenster["offen"]
            if jemand_da or gekoppelt:
                # Das Koppeln hat geklappt. Wer gerade hereingekommen
                # ist, soll nicht nach drei Minuten im Dunkeln sitzen -
                # auch dann nicht, wenn er das Handy weggelegt hat.
                log.info("PIN-Fenster abgelaufen, aber %s - Box bleibt wach",
                         "jemand ist verbunden" if jemand_da
                         else "es hat jemand gekoppelt")
                return
            ruhe_modul.setzen(True)
            _broadcast_all({"t": "ruhe-stand", "on": True})
            log.info("PIN-Fenster abgelaufen, niemand hat gekoppelt "
                     "- zurueck in die Ruhe")

        threading.Timer(PIN_KNOPF_FENSTER + 5, zurueck, args=(druck,)).start()
        log.info("PIN am Fernseher angefordert (Druck %d, Box war %s)",
                 druck, "in Ruhe" if schlief else "wach")
        return flask.jsonify(ok=True, seconds=PIN_KNOPF_FENSTER,
                             woke=schlief, closed=app_zu)

    @app.get("/api/stick")
    @require_session
    def api_stick():
        """Liegt auf einem angesteckten Datentraeger eine Senderdatei?

        Der Anwender hat den Fall am 07.12.2026 beschrieben: "im echten
        leben hat niemand eine Tastatur an der PluggyTV Box." Eine ganze
        Senderliste tippt niemand ab - ein Stick ist in zwei Sekunden
        eingesteckt.

        Dieser Aufruf sieht nur nach und liest die Dateien, um sagen zu
        koennen, WAS hereinkaeme. Uebernommen wird nichts; dafuer gibt es
        den Knopf darunter. Eingehaengt wird ohnehin nicht hier, sondern
        vom System - siehe box/pluggytv-stick.sh.
        """
        funde = []
        for f in stick_modul.gefunden():
            eintrag = f.as_dict()
            try:
                roh = stick_modul.lesen(f.pfad)
            except (ValueError, OSError) as exc:
                # Stick mitten im Lesen gezogen, oder unlesbar. Den Fund
                # trotzdem melden, nur ohne Vorschau.
                log.debug("Vorschau fuer %s nicht moeglich: %s", f.pfad, exc)
                eintrag["sender"] = None
                eintrag["namen"] = []
                eintrag["vergleich"] = None
                funde.append(eintrag)
                continue

            if eintrag.get("art") == "quellen":
                # Eine Quellenliste: Seiten, die abgesucht werden sollen.
                # Nicht zu verwechseln mit fertigen Sendern - deshalb
                # tragen die Zahlen hier auch andere Namen.
                adressen = quellen_modul.aus_text(roh)
                eintrag["quellen"] = len(adressen)
                eintrag["namen"] = [_kurze_adresse(a) for a in adressen[:6]]
                eintrag["vergleich"] = quellen_modul.vergleich(
                    adressen, quellen_modul.lesen(_quellenpfad()))
                eintrag["sender"] = None
            else:
                sender = channels.parse_m3u(roh, "Privat")
                eintrag["sender"] = len(sender)
                eintrag["namen"] = [n for n, _u, _g, _k in sender[:6]]
                # Was wuerde das Einlesen aendern? Vor dem Knopf, nicht
                # danach - siehe ChannelStore.privat_vergleich.
                eintrag["vergleich"] = tv.store.privat_vergleich(sender)
            funde.append(eintrag)
        return flask.jsonify(found=funde, count=len(funde))

    @app.post("/api/stick/import")
    @require_origin
    @require_session
    def api_stick_import():
        """Eine Senderdatei vom Datentraeger uebernehmen.

        Eingelesen wird immer mit ``aktualisieren``: ein Sender, den es dem
        Namen nach schon gibt, bekommt die neue Adresse, und alles andere
        an ihm bleibt stehen. Bis zum 08.12.2026 wurde er stattdessen
        uebersprungen, und eine erneuerte Liste aenderte deshalb nichts.

        ``replace`` entscheidet danach nur noch, was mit den privaten
        Sendern passiert, die auf dem Datentraeger NICHT stehen: ergaenzen
        laesst sie, ersetzen entfernt sie. Vorher warf ersetzen erst die
        ganze private Liste weg - das kostete an der Box 14 Favoriten und
        BILD TV, nur um dieselben 17 Sender wieder einzulesen.

        Geraeumt wird erst nach dem Einlesen und nur, wenn die Datei
        wirklich Sender enthielt. Sonst leerte eine unbrauchbare Datei
        die Liste.
        """
        daten = flask.request.get_json(silent=True) or {}
        pfad = str(daten.get("path") or "")
        if not pfad:
            return flask.jsonify(ok=False, error="Kein Pfad angegeben"), 400

        try:
            text = stick_modul.lesen(Path(pfad))
        except ValueError as exc:
            log.info("Einlesen abgelehnt: %s (%s)", exc, pfad)
            return flask.jsonify(ok=False, error=str(exc)), 400
        except OSError as exc:
            return flask.jsonify(ok=False, error="Nicht lesbar: %s" % exc), 400

        # Welche Art Datei das ist, entscheidet die Datei - nicht der
        # Aufrufer. Sonst koennte eine Anfrage von aussen eine
        # Senderliste als Quellenliste ablegen oder umgekehrt.
        if stick_modul._ist_quellenliste(Path(pfad)):
            adressen = quellen_modul.aus_text(text)
            if not adressen:
                return flask.jsonify(
                    ok=False, error="Keine Adressen in der Datei"), 400
            bericht = quellen_modul.uebernehmen(
                _quellenpfad(), adressen,
                ersetzen=bool(daten.get("replace")), anlass="stick")
            bericht["ok"] = True
            bericht["art"] = "quellen"
            log.info("Quellenliste uebernommen: %d neu, %d bekannt, "
                     "%d entfernt (%s)", len(bericht["neu"]),
                     len(bericht["bekannt"]), bericht["entfernt"],
                     Path(pfad).name)
            return flask.jsonify(bericht)

        ergebnis = tv.store.import_m3u(text, str(daten.get("group") or "Privat"),
                                       privat=True, aktualisieren=True)
        ergebnis["art"] = "sender"

        entfernt: list[str] = []
        if daten.get("replace") and ergebnis.get("names"):
            entfernt = tv.store.privat_aufraeumen(set(ergebnis["names"]))
        ergebnis["removed"] = len(entfernt)
        ergebnis["removed_names"] = entfernt
        ergebnis["ok"] = not ergebnis.get("error")
        if ergebnis.get("added") or ergebnis.get("updated") or entfernt:
            _liste_geaendert()
        log.info("Vom Datentraeger uebernommen: %s neu, %s erneuert, "
                 "%s entfernt (%s)", ergebnis.get("added"),
                 ergebnis.get("updated"), len(entfernt), Path(pfad).name)
        ergebnis["channels"] = tv.as_dict(include_hidden=True)
        return flask.jsonify(ergebnis)

    @app.post("/api/channels/scan")
    @require_origin
    @require_session
    def api_channel_scan():
        """Prueflauf anstossen.

        Laeuft in einem eigenen Thread und meldet den Fortschritt ueber die
        WebSocket-Verbindungen - sonst haenge die Anfrage sekundenlang und die
        Oberflaeche saehe nichts davon.
        """
        if tv.store.scan_status()["running"]:
            return flask.jsonify(ok=False, error="Laeuft bereits"), 409

        # Nicht neben einer laufenden Umwandlung.
        #
        # Am 08.12.2026 gemessen: der Entflechter nimmt 60 % eines Kerns,
        # die Box hat zwei, und Chrome will auch einen. Der Prueflauf
        # fragt zwoelf Sender gleichzeitig - das waere der dritte schwere
        # Auftrag, und dafuer ist kein Platz. Schlimmer noch: unter
        # Ueberlast scheitern Sender am Transport, und genau daraus
        # entstehen die falschen Todesurteile, gegen die die
        # Einzelnachfrage gebaut wurde.
        if entflechter_modul.DER.laeuft():
            return flask.jsonify(
                ok=False,
                error="Es wird gerade entflochten (%s) - ein Prueflauf "
                      "daneben wuerde Sender zu Unrecht fuer tot erklaeren."
                      % (entflechter_modul.DER.sender() or "laufend")), 409

        nur_unbekannte = (flask.request.get_json(silent=True) or {}).get("only_unknown", False)

        def lauf():
            def melden(kanal, fertig, gesamt):
                _broadcast_all({
                    "t": "scan", "phase": "progress",
                    "name": kanal.name, "status": kanal.status,
                    "resolution": kanal.resolution, "error": kanal.error,
                    "done": fertig, "total": gesamt,
                })

            _broadcast_all({"t": "scan", "phase": "start",
                                   "total": len(tv.store.channels)})
            ergebnis = tv.store.scan(on_progress=melden, only_unknown=bool(nur_unbekannte))
            ergebnis["phase"] = "done"
            ergebnis["t"] = "scan"
            ergebnis["channels"] = tv.as_dict(include_hidden=True)
            _broadcast_all(ergebnis)

        threading.Thread(target=lauf, name="channel-scan", daemon=True).start()
        return flask.jsonify(ok=True)

    # --- Quellenliste und Suche --------------------------------------------

    _suche = {"laeuft": False}

    @app.get("/api/quellen")
    @require_session
    def api_quellen():
        """Welche Seiten sollen abgesucht werden?"""
        adressen = quellen_modul.lesen(_quellenpfad())
        return flask.jsonify(ok=True, count=len(adressen),
                             quellen=adressen,
                             kurz=[_kurze_adresse(a) for a in adressen],
                             running=_suche["laeuft"])

    @app.post("/api/quellen/entfernen")
    @require_origin
    @require_session
    def api_quellen_entfernen():
        """Einzelne Seiten aus der Quellenliste nehmen.

        Der Anlass, am 12.12.2026: Die Suche meldete lolmt2.com mit
        "keine Playlist im Quelltext" - eine Abfrage je Durchlauf fuer
        nichts. Entfernen liess sich eine einzelne Zeile vorher nur,
        indem man die ganze Liste vom Stick ersetzte.
        """
        daten = flask.request.get_json(silent=True) or {}
        roh = daten.get("adressen")
        if isinstance(roh, str):
            roh = [roh]
        if not isinstance(roh, list) or not roh:
            return flask.jsonify(ok=False,
                                 error="adressen fehlt"), 400
        weg = [str(a) for a in roh][:200]

        pfad = _quellenpfad()
        bericht = quellen_modul.entfernen(pfad, weg)
        log.info("Quellenliste: %d Seite(n) entfernt, jetzt %d%s",
                 bericht["entfernt"], bericht["nachher"],
                 (" - nicht gefunden: %s"
                  % ", ".join(bericht["nicht_gefunden"][:5]))
                 if bericht["nicht_gefunden"] else "")
        bericht["ok"] = True
        bericht["quellen"] = quellen_modul.lesen(pfad)
        bericht["kurz"] = [_kurze_adresse(a) for a in bericht["quellen"]]
        _broadcast_all({"t": "quellen",
                        "count": bericht["nachher"]})
        return flask.jsonify(**bericht)

    @app.post("/api/quellen/suchen")
    @require_origin
    @require_session
    def api_quellen_suchen():
        """Die Quellenliste abarbeiten und die Funde einlesen.

        Das ist derselbe Vorgang, den das Werkzeug auf dem
        Arbeitsrechner macht - gleiche Logik, gleiches Modul
        (pluggytv/crawler.py). Nur laeuft er hier auf der Box, damit
        niemand dafuer einen Rechner anwerfen muss.

        Der Reihe nach, nicht gleichzeitig: Die Box kann ueber eine
        Mobilfunkstrecke haengen, und dort hat Gleichzeitigkeit am
        10.12.2026 von 24 Abfragen 18 zerstoert.
        """
        if _suche["laeuft"]:
            return flask.jsonify(ok=False, error="Läuft bereits"), 409
        if tv.store.scan_status()["running"]:
            return flask.jsonify(
                ok=False,
                error="Der Prüflauf läuft gerade - beides zusammen "
                      "überlastet die Leitung."), 409

        adressen = quellen_modul.lesen(_quellenpfad())
        if not adressen:
            return flask.jsonify(
                ok=False,
                error="Keine Quellenliste da. Stick mit der Liste "
                      "anstecken und übernehmen."), 400

        _suche["laeuft"] = True

        def lauf():
            gefunden = []
            try:
                def melden(nummer, gesamt, ergebnis):
                    _broadcast_all({
                        "t": "quellensuche", "phase": "progress",
                        "done": nummer, "total": gesamt,
                        "quelle": _kurze_adresse(ergebnis["quelle"]),
                        "name": ergebnis["name"],
                        "gefunden": bool(ergebnis["url"]),
                        "fehler": ergebnis["fehler"],
                    })
                    # Auch ins Protokoll, nicht nur ueber die Funk-
                    # verbindung: Am 12.12.2026 lieferten zwei von 19
                    # Seiten nichts, und hinterher war nicht mehr
                    # festzustellen, welche. Wer auf dem Handy nicht
                    # mitliest, hat die Einzelheiten sonst verloren.
                    if not ergebnis["url"]:
                        # Auch die verworfene Adresse nennen: Sonst
                        # sucht beim naechsten Mal jemand von vorn,
                        # was auf der Seite eigentlich steht.
                        log.info("Quellensuche %d/%d: %s - nichts (%s)%s",
                                 nummer, gesamt, ergebnis["quelle"],
                                 ergebnis["fehler"] or "kein Strom gefunden",
                                 (" - verworfen: %s" % ergebnis["tot"])
                                 if ergebnis.get("tot") else "")

                _broadcast_all({"t": "quellensuche", "phase": "start",
                                "total": len(adressen)})
                ergebnisse = crawler_modul.durchlauf(adressen, melder=melden)
                gefunden = [e for e in ergebnisse if e.get("url")]

                bericht = {"t": "quellensuche", "phase": "done",
                           "total": len(adressen),
                           "gefunden": len(gefunden),
                           "ohne_fund": len(adressen) - len(gefunden)}

                if gefunden:
                    # Derselbe Weg wie beim Stick: Adressen erneuern,
                    # Favoriten und Reihenfolge stehen lassen. Gesichert
                    # wird dabei von import_m3u selbst.
                    eingelesen = tv.store.import_m3u(
                        crawler_modul.als_m3u(gefunden), "Privat",
                        privat=True, aktualisieren=True)
                    bericht.update({
                        "neu": eingelesen.get("added", 0),
                        "erneuert": eingelesen.get("updated", 0),
                        "unveraendert": eingelesen.get("unchanged", 0),
                    })
                    if eingelesen.get("added") or eingelesen.get("updated"):
                        _liste_geaendert()
                    bericht["channels"] = tv.as_dict(include_hidden=True)
                log.info("Quellensuche: %d von %d Seiten lieferten einen "
                         "Strom", len(gefunden), len(adressen))
                _broadcast_all(bericht)
            except Exception as fehler:        # niemals stumm sterben
                log.exception("Quellensuche abgebrochen")
                _broadcast_all({"t": "quellensuche", "phase": "done",
                                "fehler": str(fehler)[:160],
                                "gefunden": len(gefunden)})
            finally:
                _suche["laeuft"] = False

        threading.Thread(target=lauf, name="quellensuche", daemon=True).start()
        return flask.jsonify(ok=True, total=len(adressen))

    # --- Antenne und Kabel -------------------------------------------------

    @app.get("/dvb/<kennung>/index.m3u8")
    @require_session
    def dvb_liste(kennung: str):
        """Die Abspielliste eines Antennen- oder Kabelsenders.

        Hier wird der Tuner angefordert. Das kann dauern: erst muss er
        einrasten, dann sammelt ffmpeg zwei Sekunden Bild, bevor das erste
        Segment fertig ist. Deshalb wird gewartet statt sofort eine leere
        Datei auszuliefern - ein Abspieler, der eine leere Liste bekommt,
        gibt auf und versucht es nicht noch einmal.
        """
        ordner, grund = tuner_verwaltung.anfordern(kennung)
        if ordner is None:
            return flask.jsonify(error=grund), 409

        liste = ordner / "index.m3u8"
        for _ in range(100):         # bis zu 25 Sekunden
            if liste_tragfaehig(liste):
                break
            time.sleep(0.25)
        else:
            return flask.jsonify(
                error="Der Sender liefert kein Bild. Signal zu schwach?"), 504

        # Ohne den Vorlauf ausliefern: das erste Segment eines frisch
        # angeworfenen Stroms beginnt nicht mit einem Schluesselbild und
        # ist damit unbrauchbar. Warum, steht bei liste_ohne_vorlauf.
        text = liste_ohne_vorlauf(liste.read_text(encoding="utf-8",
                                                  errors="ignore"))
        antwort = flask.Response(text,
                                 mimetype="application/vnd.apple.mpegurl")
        antwort.headers["Cache-Control"] = "no-store"
        return antwort

    @app.get("/dvb/<kennung>/<datei>")
    @require_session
    def dvb_segment(kennung: str, datei: str):
        """Ein einzelnes Segment ausliefern.

        Jeder Abruf gilt als Lebenszeichen: solange jemand Segmente holt,
        bleibt der Tuner bei diesem Sender. Hoert das auf, gibt die Wache
        ihn nach kurzer Zeit frei.

        Ausgeliefert wird nur, was im Arbeitsordner dieses Senders liegt -
        ein Dateiname mit Schraegstrich oder Punkten kaeme sonst an
        beliebige Stellen des Dateisystems.
        """
        if "/" in datei or "\\" in datei or ".." in datei:
            return flask.jsonify(error="Ungueltiger Name"), 400

        ordner, grund = tuner_verwaltung.ordner_von(kennung)
        if ordner is None:
            return flask.jsonify(error=grund or "Sender laeuft nicht"), 404

        pfad = ordner / datei
        if not pfad.exists():
            return flask.jsonify(error="Segment nicht vorhanden"), 404

        tuner_verwaltung.beruehren(kennung)
        # Der Dateityp haengt am Segmenttyp: Transportstrom beim blossen
        # Durchreichen, fragmentiertes MP4 beim Umwandeln. Die Startdatei
        # init.mp4 gehoert ebenfalls dazu - ohne sie kennt der Abspieler
        # die Bildparameter nicht.
        typ = ("video/mp4" if datei.endswith((".mp4", ".m4s"))
               else "video/mp2t")
        return flask.send_file(pfad, mimetype=typ, conditional=False)

    @app.get("/api/dvb")
    @require_session
    def api_dvb():
        """Zustand von Tuner und Suchlauf."""
        from . import dvb as dvb_modul

        geraete = dvb_modul.tuner_finden()
        return flask.jsonify({
            "tuner": [{"adapter": g.adapter, "name": g.name,
                       "antenne": g.kann_t2, "kabel": g.kann_kabel}
                      for g in geraete],
            "werkzeuge": dvb_modul.werkzeuge_da()[0],
            "firmware_fehlt": dvb_modul.firmware_fehlt(),
            **tuner_verwaltung.status(),
        })

    @app.post("/api/dvb/scan")
    @require_session
    def api_dvb_scan():
        """Suchlauf anstossen.

        Laeuft im Hintergrund und meldet jede gemessene Frequenz ueber die
        offene Verbindung. Das ist der Einrichtungsassistent: wer die
        Antenne ausrichtet, sieht die Guete steigen, waehrend er sie dreht.
        """
        from . import dvb as dvb_modul

        daten = flask.request.get_json(silent=True) or {}
        system = "DVBC/ANNEX_A" if daten.get("quelle") == "kabel" else "DVBT2"

        def lauf():
            def melden(wert, nr, gesamt):
                # kurz fuer den Fortschrittsbalken, urteil fuer alles,
                # wo Platz fuer einen ganzen Satz ist.
                _broadcast_all({"t": "dvb-scan", "phase": "messen",
                                "nr": nr, "total": gesamt, "mhz": wert.mhz,
                                "lock": wert.eingerastet, "cn": wert.cn_db,
                                "kurz": wert.kurz, "urteil": wert.urteil})

            _broadcast_all({"t": "dvb-scan", "phase": "start"})
            sender, hinweis = dvb_modul.suchlauf(
                system, on_progress=melden,
                conf_ziel=app_dir() / "dvb-sender.conf")

            # Danach IMMER auch die aeltere Norm - nicht nur, wenn DVB-T2
            # leer blieb.
            #
            # Am 24.10.2026 in Offenburg gemessen: auf DVB-T2 rasteten zwei
            # Multiplexe ein, die Sendertabelle war aber nicht lesbar -
            # deutsches DVB-T2 faehrt 256QAM und lag mit 20,2 dB genau auf
            # der Kante. Auf DVB-T dagegen, der Norm, die Frankreich noch
            # benutzt, standen **22 Sender** bereit: das komplette TNT-
            # Bouquet inklusive der elsaessischen Regionalfenster.
            #
            # Mein erster Entwurf sprang nur ein, wenn DVB-T2 GAR NICHTS
            # lieferte. Das reichte nicht: im selben Versuch kamen 17
            # DVB-T2-Eintraege zustande, sechs davon ohne lesbaren Namen,
            # weil das Signal mit 16,9 dB auf der Kante lag. Der Lauf galt
            # damit als erfolgreich, der zweite unterblieb - und die 22
            # franzoesischen Sender blieben unsichtbar.
            #
            # Im Grenzgebiet will man beide Normen. Die paar Minuten fallen
            # einmal bei der Einrichtung an; eine Box, die die Haelfte der
            # empfangbaren Sender verschweigt, aergert jeden Tag.
            haupt_conf = app_dir() / "dvb-sender.conf"
            if system == "DVBT2":
                zweite_conf = app_dir() / "dvb-sender-dvbt.conf"
                _broadcast_all({"t": "dvb-scan", "phase": "start"})
                weitere, hinweis_t = dvb_modul.suchlauf(
                    "DVBT", on_progress=melden, conf_ziel=zweite_conf)
                if weitere:
                    sender = sender + weitere
                    hinweis = ""          # gefunden ist gefunden

                    # Die zweite Kanaldatei an die erste anhaengen.
                    #
                    # Ohne das kennt die Tunerverwaltung die neuen Sender
                    # nur dem NAMEN nach: neu_laden() liest genau eine
                    # Datei, und dvbv5-zap stimmt mit derselben ab. Am
                    # 24.10.2026 standen deshalb 22 franzoesische Sender in
                    # der Liste, und jeder Versuch, einen davon zu sehen,
                    # endete mit "Sender vergibt gerade keinen Platz" -
                    # PluggyTV wusste den Namen, aber nicht die Frequenz.
                    #
                    # Zusammenfuehren geht, weil jeder Eintrag seine Norm
                    # selbst mitbringt (DELIVERY_SYSTEM). Eine gemischte
                    # Datei ist fuer dvbv5-zap voellig in Ordnung.
                    #
                    # Nicht anhaengen, sondern abgleichen: der
                    # DVB-T2-Suchlauf findet die franzoesischen Sender
                    # ueber die Sendertabelle schon mit. Blosses
                    # Anhaengen ergab am 24.10.2026 78 Abschnitte fuer
                    # 39 Sender, und dvbv5-zap sucht sich bei gleichem
                    # Namen einen davon aus - womoeglich den mit der
                    # falschen Frequenz.
                    try:
                        anzahl = dvb_modul.conf_zusammenfuehren(
                            haupt_conf, zweite_conf)
                        log.info("Kanaldatei: %d Sender nach dem "
                                 "Zusammenfuehren", anzahl)
                    except OSError as exc:
                        log.warning(
                            "Kanaldateien nicht zusammenfuehrbar: %s", exc)
                elif not sender:
                    # Beide leer: der Hinweis von DVB-T2 ist der
                    # brauchbarere, denn in Deutschland ist das die Norm.
                    hinweis = hinweis or hinweis_t

            uebernommen = 0
            if sender:
                uebernommen = tv.store.dvb_uebernehmen(sender)
                tuner_verwaltung.neu_laden()

            # Die erste Zeile taugt als Einzeiler fuer die Anzeige, der
            # ganze Text fuer eine ausfuehrliche Meldung. Beides hier zu
            # trennen erspart es dem Handy.
            _broadcast_all({"t": "dvb-scan", "phase": "done",
                            "gefunden": len(sender),
                            "uebernommen": uebernommen,
                            "hinweis": hinweis,
                            "hinweis_kurz": hinweis.splitlines()[0] if hinweis else "",
                            "channels": tv.as_dict(include_hidden=True)})

        threading.Thread(target=lauf, name="dvb-scan", daemon=True).start()
        return flask.jsonify(ok=True)

    @app.get("/api/status")
    @require_session
    def api_status():
        return flask.jsonify({
            "capture": capture.status(),
            "tv": tv.status(),
            "display": display.status(),
            "input": backend.name,
            "sessions": len(security.active_sessions()),
        })

    # --- MJPEG als Rueckfallebene -------------------------------------------

    @app.get("/erweiterung/update.xml")
    def erweiterung_verzeichnis():
        """Wo Chrome nachsieht, ob es die Erweiterung holen soll.

        OHNE Sitzungspruefung, und das muss so sein: Chrome fragt hier
        als Aktualisierungsdienst an, ohne Keks und ohne PIN. Preisgegeben
        wird dabei nichts - der Inhalt ist unser eigener Quelltext, und
        die Kennung steht ohnehin in der Richtlinie auf dem Geraet.
        """
        if not erweiterung_modul.kennung():
            return flask.Response("noch nicht gepackt", status=503,
                                  mimetype="text/plain")
        basis = flask.request.url_root.rstrip("/")
        antwort = flask.Response(erweiterung_modul.update_xml(basis),
                                 mimetype="text/xml")
        antwort.headers["Cache-Control"] = "no-store"
        return antwort

    @app.get("/erweiterung/pluggytv.crx")
    def erweiterung_datei():
        """Die gepackte Erweiterung selbst."""
        pfad = erweiterung_modul.CRX
        if not pfad.exists():
            return flask.Response("noch nicht gepackt", status=503,
                                  mimetype="text/plain")
        return flask.send_file(
            str(pfad), mimetype="application/x-chrome-extension",
            as_attachment=False, max_age=0)

    @app.get("/api/ton")
    @require_session
    def api_ton_stand():
        """Kann diese Box Ton geben, und hoert gerade jemand zu?"""
        return flask.jsonify(ton_modul.DER.status())

    @app.get("/api/ton.<weg>")
    @require_session
    def api_ton_strom(weg: str):
        """Der Systemton der Box, laufend.

        Gedacht fuer ein gewoehnliches <audio>-Element, NICHT fuer den
        WebSocket. Der Fall ist "Handy in der Tasche, Bildschirm
        gesperrt" - ein von JavaScript gefuetterter Strom stirbt in
        diesem Moment, besonders auf iOS. Ein Medienelement spielt
        weiter und bringt die Bedienung im Sperrbildschirm mit.

        Dasselbe Muster wie /stream.mjpg daneben: eine lange Antwort,
        die laeuft, solange jemand hinhoert. So arbeitet auch jedes
        Internetradio - erprobter geht es nicht.

        WELCHEN WEG, ENTSCHEIDET DER BROWSER. Er wird nicht an seiner
        Kennungszeichenkette erkannt, sondern gefragt: remote.js prueft
        mit canPlayType, was er wirklich abspielt, und holt entsprechend
        .opus oder .aac. Eine Kennung ist eine Behauptung - dieselbe
        Lehre wie bei field_order und den Kammartefakten.
        """
        angaben = ton_modul.WEGE.get(weg)
        if angaben is None:
            return flask.jsonify(error="Unbekannter Weg"), 404
        moeglich, grund = ton_modul.verfuegbar()
        if not moeglich:
            return flask.jsonify(error=grund), 503
        if ton_modul.DER.zuhoerer >= ton_modul.HOECHSTENS:
            return flask.jsonify(error="Schon %d Zuhoerer"
                                 % ton_modul.HOECHSTENS), 503

        antwort = flask.Response(ton_modul.DER.stuecke(weg),
                                 mimetype=angaben["mime"])
        # Kein Zwischenspeicher irgendwo auf dem Weg: Dies ist ein
        # laufender Strom, keine Datei. Ohne das haelt ein Proxy ihn an,
        # bis er "fertig" ist - und das wird er nie.
        antwort.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        antwort.headers["X-Accel-Buffering"] = "no"
        return antwort

    @app.get("/stream.mjpg")
    @require_session
    def stream_mjpg():
        """Einfacher MJPEG-Strom fuer den Fall, dass WebSocket nicht geht.

        Ohne Flusskontrolle, also mit demselben Rueckstandsproblem wie im
        Vorgaengerprojekt - deshalb nur Rueckfallebene, nicht der Normalweg.
        """
        def frames():
            capture.add_viewer()
            last = 0
            try:
                while True:
                    frame = capture.wait_for_frame(last, timeout=10.0)
                    if frame is None:
                        break
                    last = frame.seq
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\n"
                           b"Content-Length: " + str(len(frame.data)).encode() +
                           b"\r\n\r\n" + frame.data + b"\r\n")
            finally:
                capture.remove_viewer()

        return flask.Response(frames(),
                              mimetype="multipart/x-mixed-replace; boundary=frame")

    # --- WebSocket der Fernbedienung ----------------------------------------

    def _darf_verbinden() -> bool:
        """Angemeldet oder vom Geraet selbst?"""
        if security.get_session(flask.request.cookies.get(COOKIE_NAME)) is not None:
            return True
        return security.allow_without_pin(flask.request.remote_addr or "")

    @sock.route("/ws")
    def websocket(ws):
        if not _darf_verbinden():
            ws.send(json.dumps({"t": "error", "msg": "nicht angemeldet"}))
            return
        # Der Browser sendet bei WebSockets immer einen Origin-Kopf. Fehlt er
        # oder zeigt er woanders hin, kommt die Verbindung nicht von unserer
        # Seite - dann ist es ein fremdes Skript.
        if not same_origin():
            log.warning("WebSocket von fremder Herkunft abgewiesen: %r",
                        flask.request.headers.get("Origin"))
            return

        connection = _Connection(ws, capture, backend, tv, config, display)
        with remotes_lock:
            remotes.add(connection)
            anzahl = len(remotes)
            seit_start["remote_gesehen"] = True
            pin_fenster["offen"] = False
        # Der Portalseite Bescheid geben: sie blendet die Kopplungsanzeige
        # aus, sobald wirklich jemand verbunden ist. Erst dieser Moment
        # belegt, dass die Kopplung geklappt hat - eine Zeitschaltung wuerde
        # die Anzeige auch dann wegnehmen, wenn es gerade nicht klappt.
        tv.broadcast({"t": "paired", "remotes": anzahl})
        try:
            connection.run()
        finally:
            with remotes_lock:
                remotes.discard(connection)
                anzahl = len(remotes)
            tv.broadcast({"t": "paired", "remotes": anzahl})

    # --- WebSocket der Portalseite ------------------------------------------

    @sock.route("/ws/tv")
    def websocket_tv(ws):
        """Verbindung zur Fernsehseite auf dem PC."""
        if not _darf_verbinden():
            return
        if not same_origin():
            return

        display = tv.attach_display()
        # Der Seite gleich sagen, wie viele Fernbedienungen verbunden sind.
        # Ohne das weiss sie es erst, wenn sich die naechste an- oder
        # abmeldet - und zeigte bis dahin einen Punkt, der nichts belegt.
        # Am 15.12.2026 hat genau dieser Punkt den Anwender in die Irre
        # gefuehrt: Er war gruen und sagte "mit Fernbedienung verbunden",
        # waehrend gar keine verbunden war.
        try:
            with remotes_lock:
                ws.send(json.dumps({"t": "paired", "remotes": len(remotes)}))
        except Exception:
            pass
        try:
            while True:
                # Auf Befehle vom Handy warten und weiterreichen.
                try:
                    payload = display.outbox.get(timeout=0.5)
                    ws.send(payload)
                except Exception:
                    payload = None

                # Rueckmeldungen der Seite abholen, damit die Verbindung lebt.
                message = ws.receive(timeout=0)
                if message is None and payload is None:
                    if not _still_connected(ws):
                        break
                elif message:
                    _handle_display_message(tv, display, message)
        except Exception as exc:
            log.debug("Portalverbindung beendet: %s", exc)
        finally:
            tv.detach_display(display)

    #: Wege, an denen kein Mensch steht. Dort bleibt ein Fehler ein Fehler.
    #:
    #: "/umleiter/" ebenso, seit Stroeme umgeleitet werden, die der
    #: Browser nicht selbst holen darf.
    #: "/entflochten/" gehoert dazu, seit die oertliche Umwandlung
    #: existiert, und der Grund steht schon im Text unten: hls.js holt
    #: dort Playlist und Segmente. Bekaeme es statt eines 404 die
    #: Umleitung auf "/", wuerde es eine HTML-Seite als Playlist zu lesen
    #: versuchen und etwas Wirres melden statt "nicht da".
    MASCHINENWEGE = ("/api/", "/static/", "/stream", "/dvb/", "/recordings/",
                     "/" + entflechter_modul.ORDNER + "/",
                     "/" + umleiter_modul.ORDNER + "/")

    @app.errorhandler(404)
    @app.errorhandler(405)
    def _verlaufen(fehler):
        """Wer sich verlaufen hat, landet an der Tuer - nicht auf einer
        Fehlerseite.

        Eine Fernbedienung ist ein Telefon in der Hand. Eine weisse Seite
        mit "405 Methode nicht zugelassen" ist dort eine Sackgasse: ohne
        Adresszeile kommt niemand davon weg, und ein Fernseher laesst sich
        so nicht mehr bedienen. Am 21.10.2026 ist genau das passiert - das
        Handy hatte nach dem Abmelden die abgeschickte Adresse erneut
        geladen, diesmal als GET, und /logout gibt es nur als POST. Vorher
        gab dieselbe Stelle fuer jeden verlaufenen Aufruf rohes JSON
        zurueck, was auf einem Handy genauso wenig weiterhilft.

        Umgeleitet wird auf "/" und nicht auf "/login": "/" entscheidet
        selbst, ob es die Fernbedienung zeigt oder zur Anmeldung
        weiterschickt. Damit landet man immer richtig, angemeldet oder
        nicht. Eine Schleife kann daraus nicht werden, denn die Umleitung
        ist ein GET, und den kennt "/".

        Datenschnittstellen und Datenstroeme bleiben ausgenommen: dort
        erwartet der Aufrufer eine Antwort und keine Seite. Ein
        Videospieler, der statt eines 404 eine HTML-Seite bekommt, meldet
        sonst wirres Zeug.
        """
        weg = flask.request.path
        if not weg.startswith(MASCHINENWEGE):
            return flask.redirect("/")
        return flask.jsonify(error="nicht gefunden"), getattr(fehler, "code", 404)

    def _entflechter_gestorben(name: str, war_vorhalt: bool = False) -> None:
        """Die Umwandlung ist mitten im Betrieb gestorben.

        Dann steht die Portalseite auf einer toten Playlist: sie holt
        /entflochten/index.m3u8, bekommt 404, und hls.js versucht es
        nicht noch einmal. Am 09.12.2026 stand deshalb "Sender liefert
        kein Bild" auf dem Fernseher, 40 Sekunden nach dem Einschalten -
        waehrend die Quelle einwandfrei antwortete.

        Angestossen wird ueber den vorhandenen Weg: ein "play" an die
        Portalseite laeuft durch dieselbe Strecke wie ein Senderwechsel.
        Sie fordert dabei eine neue Umwandlung an; gelingt die nicht,
        nimmt sie das Original. Lieber Kaemme als kein Bild.

        Die zwei Sekunden Pause sind kein Schmuck: stirbt ffmpeg, weil
        die Quelle gerade eine Verbindung abgewiesen hat, waere ein
        sofortiger zweiter Versuch derselbe Fehlschlag.

        HIELT DIE UMWANDLUNG NUR VOR (Weg B), ist das alles falsch.
        Dann laeuft das Bild unmittelbar vom Sendernetz und ist voellig
        in Ordnung; verloren ist nur der Ruecklauf. Ein "play" wuerde
        dafuer ein laufendes Bild wegwerfen und den Zuschauer mitten in
        der Sendung ein paar Sekunden ins Schwarze setzen - fuer etwas,
        das er in diesem Moment gar nicht abruft. Die Portalseite
        bestellt den Vorhalt von selbst neu, beim naechsten Lebenszeichen.
        """
        kanal = tv.store.find(name)
        if kanal is None:
            return
        if war_vorhalt:
            log.info("Vorhalt fuer %s gestorben - das Bild laeuft weiter, "
                     "nur der Ruecklauf fehlt", name)
            tv.broadcast({"t": "vorhalt-weg", "name": kanal.name})
            return
        time.sleep(2.0)
        log.info("Entflechter fuer %s gestorben - Portalseite neu angestossen",
                 name)
        tv.broadcast({"t": "play", "name": kanal.name, "url": kanal.url})

    entflechter_modul.DER.melder = _entflechter_gestorben

    # Wohin die Segmente geschrieben werden, steht in der Konfiguration -
    # und wird HIER einmal angewandt, nicht bei jedem Start einer
    # Umwandlung. Sonst zoege der Ordner mitten im Betrieb um, und die
    # Ausliefer-Route zeigte noch auf den alten.
    entflechter_modul.DER.speicherort_waehlen(
        bool(config.zeitversetzung.im_speicher))

    def ruhewache() -> None:
        """Aenderungen am Ruhezustand verkuenden, woher sie auch kommen.

        Der Anwender am 10.12.2026: "mir ist heute nach der Arbeit
        aufgefallen, dass die box wohl bereits eingeschaltet war auch
        wenn sie nur ein schwarzes Bild zeigte."

        Im Protokoll der Bildschirmwache stand der Grund:

            10.12. 10:50:32  Ruhemarkierung nach 43203s verfallen
            10.12. 10:50:32  DisplayPort-0 haengt dran, ist aber aus

        Zwoelf Stunden nach dem Ausschalten lief die Verfallsfrist ab.
        Die Wache raeumte die Markierung weg und schaltete das
        Bildsignal wieder ein - aber die Portalseite erfuhr nichts und
        blieb auf Ruhe stehen: Videobild ausgeblendet, Hintergrund
        schwarz. Signal da, Box an, Bild schwarz. Das ist die Haelfte
        eines Zustands, und die sieht aus wie ein Defekt.

        Die Markierung ist gemeinsamer Besitz: der Server schreibt sie,
        das Shell-Skript liest und raeumt sie, und von Hand loeschen
        kann sie auch jemand. Wer sie aendert, kann also nicht jedes
        Mal daran denken, es der Seite zu sagen. Deshalb sieht hier
        jemand nach und sagt es - egal wer es war.

        Faellt der Zustand auf "aus", wird ausserdem der Bildausgang
        sicherheitshalber eingeschaltet. Die Bildschirmwache tut das
        zwar binnen zehn Sekunden selbst, aber sie laeuft nur auf der
        Box; beim Entwickeln auf dem Laptop gaebe es sie nicht.
        """
        zuletzt = ruhe_modul.gilt()
        while True:
            time.sleep(5.0)
            try:
                jetzt = ruhe_modul.gilt()
            except Exception:                          # pragma: no cover
                continue
            if jetzt == zuletzt:
                continue
            zuletzt = jetzt

            # WAR ICH DAS SELBST?
            #
            # Diese Frage hat hier bis zum 18.12.2026 gefehlt, und sie hat
            # dem Anwender an jenem Abend den Fernsehabend gekostet.
            #
            # Die Wache konnte ihr eigenes Haus nicht von draussen
            # unterscheiden. Entfernte der Einschaltknopf die Markierung,
            # sah sie fuenf Sekunden spaeter "der Zustand ist auf aus
            # gefallen" und schaltete pflichtschuldig nach - ein zweites
            # Mal, auf einen Ausgang, der schon eingeschaltet war. Im
            # Protokoll stand das bei JEDEM der 15 Weckvorgaenge:
            #
            #     21:59:00  Ruhe beendet: 1 Bildausgang eingeschaltet
            #     21:59:02  Ruhezustand von aussen geaendert: aus
            #     21:59:02  Ruhe beendet: 1 Bildausgang eingeschaltet
            #
            # Jedes "--auto" baut die DisplayPort-Verbindung neu auf.
            # Vierzehn Mal ging das gut, beim fuenfzehnten traf der zweite
            # Aufruf die Verbindung mitten im Aushandeln:
            #
            #     [drm:radeon_dp_link_train] *ERROR* clock recovery failed
            #
            # Danach stand der Ausgang auf 320x240 - die Notaufloesung des
            # X-Servers -, der Fernseher meldete "kein Signal", und weil
            # die Kopplungs-PIN auf eben diesem Fernseher steht, kam auch
            # die Fernbedienung nicht mehr herein. Von aussen sah es aus,
            # als liesse sich die Box nicht mehr einschalten.
            #
            # Die Seite erfaehrt den neuen Stand weiterhin - darum geht es
            # dieser Wache ja in erster Linie. Nur geschaltet wird nicht
            # mehr, wenn der Server selbst der Urheber war.
            if ruhe_modul.selbst_geschaltet(jetzt):
                tv.broadcast({"t": "ruhe-stand", "on": jetzt})
                continue

            log.info("Ruhezustand von aussen geaendert: %s",
                     "ein" if jetzt else "aus")
            if not jetzt:
                ruhe_modul.setzen(False)
            tv.broadcast({"t": "ruhe-stand", "on": jetzt})

    threading.Thread(target=ruhewache, name="ruhewache", daemon=True).start()

    # --- Die Hotspotwache --------------------------------------------------
    #
    # Steht kein WLAN, macht die Box selbst einen auf und zeigt den
    # QR-Code dafuer; kommt das WLAN zurueck, geht er wieder zu. Der
    # Anwender am 22.12.2026: "solange die box nicht mit einem w-lan
    # verbunden ist, sollte sie selbst einen hotspot oeffnen ... sobald
    # die box mit wlan verbunden ist, kann sie den hotspot wieder
    # abschalten bis sie die verbindung zum w-lan wieder verliert."
    #
    # Entschieden wird in wlan.Hotspotwache - hier steht nur, wie oft
    # gefragt wird und was mit der Antwort geschieht.
    # Oertlich importiert wie bei den /api/wlan-Routen: Das Modul ruft
    # beim Laden nichts auf, aber es gehoert zu den Teilen, die nur auf
    # Linux etwas tun - und ein Import oben waere eine Abhaengigkeit
    # mehr fuer jeden, der server.py liest.
    from . import wlan as wlan_modul

    HOTSPOT_TAKT = 20.0
    hotspotwache_zustand = wlan_modul.Hotspotwache()

    def hotspotwache():
        # Beim allerersten Durchgang nicht sofort zuschlagen: Beim
        # Hochfahren braucht NetworkManager ein paar Sekunden, bis er
        # eine gespeicherte Verbindung aufgebaut hat. Ohne diese Pause
        # saehe die Wache ein "kein WLAN", das gar keines ist.
        if HOTSPOT_TAKT > 0:
            time.sleep(HOTSPOT_TAKT)
        while True:
            try:
                stand = wlan_modul.status()
                offen = wlan_modul.hotspot_laeuft()
                tun, grund = hotspotwache_zustand.beurteilen(
                    bool(stand.get("verbunden")), offen, time.time())

                if tun == "auf":
                    log.info("Hotspotwache: Hotspot wird geöffnet (%s)", grund)
                    ok, fehler = wlan_modul.hotspot_auf()
                    if not ok:
                        log.warning("Hotspotwache: %s", fehler)
                        # OHNE FUNKGERAET GAR NICHT ERST WEITER.
                        #
                        # Am 22.12.2026 auf der neu aufgesetzten Box
                        # gesehen: Sie haengt nur am Kabel und hat
                        # keinen WLAN-Stick. Die Wache meldete daraufhin
                        # ALLE ZWANZIG SEKUNDEN "Hotspot wird geöffnet
                        # (noch nie verbunden)" und gleich darauf "Kein
                        # Funkgerät gefunden" - endlos, und das
                        # Protokoll lief damit voll.
                        #
                        # Ein fehlendes Funkgeraet aendert sich nicht
                        # von selbst. Also einmal sagen und aufhoeren;
                        # ein Stick, der spaeter eingesteckt wird,
                        # loest ohnehin einen Neustart des Dienstes
                        # aus (99-pluggytv-stick.rules).
                        if "Funkgerät" in fehler:
                            log.info("Hotspotwache: kein Funkgerät - "
                                     "die Wache endet hier")
                            return
                    else:
                        from .pairing import qr_svg

                        zugang = wlan_modul.hotspot_zugang()
                        # Das SVG baut der Server, nicht wlan.py: Dort
                        # haette das Modul eine Abhaengigkeit auf
                        # pairing, nur um ein Bild zu zeichnen.
                        zugang["qr_svg"] = qr_svg(zugang["qr"])
                        tv.broadcast({"t": "hotspot", **zugang})
                elif tun == "zu":
                    log.info("Hotspotwache: Hotspot wird geschlossen (%s)",
                             grund)
                    ok, fehler = wlan_modul.hotspot_zu()
                    if not ok:
                        log.warning("Hotspotwache: %s", fehler)
                    else:
                        tv.broadcast({"t": "hotspot", "laeuft": False})
            except Exception as exc:                 # noqa: BLE001
                # Eine Wache, die an einem Einzelfall stirbt, ist
                # schlimmer als gar keine: Danach geht der Hotspot nie
                # wieder auf, und niemand merkt es.
                log.warning("Hotspotwache: %s", exc)
            time.sleep(HOTSPOT_TAKT)

    threading.Thread(target=hotspotwache, name="hotspotwache",
                     daemon=True).start()

    # Erst hier starten: die Wache greift auf _liste_geaendert zu, und
    # das ist weiter unten definiert. Die erste Pruefung kaeme zwar erst
    # nach fuenf Minuten, aber auf diese Reihenfolge will ich mich nicht
    # verlassen - sie steht in keiner Zeile, die jemand liest.
    threading.Thread(target=tunerwache, name="tunerwache",
                     daemon=True).start()

    return app, capture, tv


def _still_connected(ws) -> bool:
    try:
        return ws.connected
    except AttributeError:
        return True


def _handle_display_message(tv: TvService, display, message: str) -> None:
    try:
        data = json.loads(message)
    except (json.JSONDecodeError, TypeError):
        return
    if data.get("t") == "playing":
        name = str(data.get("name", ""))
        display.channel = name
        tv.remember(name)
    elif data.get("t") == "zustand":
        # Eine Zeile ins rollende Diagnoseprotokoll. Die Portalseite
        # meldet den SCHLECHTESTEN Wert ihres Zeitraums, nicht den
        # letzten - ein Aussetzer von zwei Sekunden wuerde zwischen
        # zwei Meldungen sonst verschwinden.
        if isinstance(data, dict):
            diagnose_modul.schreiben(data)
    elif data.get("t") == "hello":
        koennen = data.get("actions")
        if isinstance(koennen, list):
            display.actions = frozenset(str(a) for a in koennen)
            log.debug("Portalseite kann: %s", sorted(display.actions))


class _Connection:
    """Eine Fernbedienungsverbindung.

    Zwei Threads teilen sich den Socket: der aufrufende Thread liest Eingaben,
    ein zweiter schickt Bilder. Das Senden ist durch eine Sperre geschuetzt,
    weil sonst zwei Nachrichten ineinander laufen koennten.
    """

    #: So lange wartet der Sendethread hoechstens auf die Bestaetigung des
    #: Clients, bevor er das naechste Bild trotzdem schickt. Verhindert, dass
    #: ein verlorengegangenes Ack das Video fuer immer anhaelt.
    ACK_TIMEOUT = 2.0

    def __init__(self, ws, capture: ScreenCapture, backend, tv: TvService,
                 config: Config, display: DisplayController) -> None:
        self._ws = ws
        self._capture = capture
        self._backend = backend
        self._tv = tv
        self._config = config
        self._zeiger_zuletzt = 0.0
        self._zeiger_tempo = 1.0
        self._display = display

        self._send_lock = threading.Lock()
        self._stop = threading.Event()
        self._ready = threading.Event()   # Client hat das letzte Bild bestaetigt
        self._ready.set()
        self._video = False
        self._sender: threading.Thread | None = None
        self._frames_sent = 0
        self._bytes_sent = 0

    # --- Ablauf --------------------------------------------------------------

    def run(self) -> None:
        self._send_json({
            "t": "hello",
            "input": self._backend.name,
            "capture": self._capture.status(),
            "tv": self._tv.status(),
            "display": self._display.status(),
        })
        try:
            while not self._stop.is_set():
                message = self._ws.receive(timeout=30)
                if message is None:
                    # Zeitueberschreitung: nachsehen, ob die Gegenstelle noch da ist.
                    if not _still_connected(self._ws):
                        break
                    continue
                self._handle(message)
        except Exception as exc:
            log.debug("Verbindung beendet: %s", exc)
        finally:
            self._shutdown()

    def _shutdown(self) -> None:
        self._stop.set()
        self._ready.set()
        if self._video:
            self._video = False
            self._capture.remove_viewer()
        if self._sender is not None:
            self._sender.join(timeout=2.0)
        log.info("Verbindung geschlossen (%d Bilder, %.1f MB gesendet)",
                 self._frames_sent, self._bytes_sent / 1_048_576)

    # --- Senden ---------------------------------------------------------------

    def notify(self, payload: dict) -> None:
        """Von aussen etwas schicken - etwa den Fortschritt des Prueflaufs."""
        if not self._stop.is_set():
            self._send_json(payload)

    def _send_json(self, payload: dict) -> None:
        try:
            with self._send_lock:
                self._ws.send(json.dumps(payload))
        except Exception:
            self._stop.set()

    def _send_bytes(self, data: bytes) -> None:
        try:
            with self._send_lock:
                self._ws.send(data)
        except Exception:
            self._stop.set()

    def _video_loop(self) -> None:
        """Bilder senden - immer nur eines unterwegs.

        Der Client bestaetigt jedes dargestellte Bild. Erst danach geht das
        naechste raus. Dadurch bestimmt die langsamste Stelle der Kette die
        Bildrate, und es kann sich kein Rueckstand aufbauen.
        """
        last_seq = 0
        while not self._stop.is_set() and self._video:
            if not self._ready.wait(timeout=self.ACK_TIMEOUT):
                # Keine Bestaetigung. Trotzdem weitermachen, sonst bliebe das
                # Bild nach einem einzigen verlorenen Ack fuer immer stehen.
                log.debug("Keine Bestaetigung binnen %.1fs - sende trotzdem weiter",
                          self.ACK_TIMEOUT)
            self._ready.clear()

            frame = self._capture.wait_for_frame(last_seq, timeout=1.0)
            if frame is None:
                self._ready.set()      # nichts Neues - nicht auf Ack warten
                continue

            last_seq = frame.seq
            self._send_bytes(frame.data)
            self._frames_sent += 1
            self._bytes_sent += len(frame.data)

    def _set_video(self, enabled: bool) -> None:
        """Videoübertragung ein- oder ausschalten (Blind-Modus)."""
        if enabled == self._video:
            return
        self._video = enabled

        if enabled:
            self._capture.add_viewer()
            self._ready.set()
            self._sender = threading.Thread(target=self._video_loop,
                                            name="ws-video", daemon=True)
            self._sender.start()
        else:
            self._ready.set()          # Sendethread aus dem Warten holen
            if self._sender is not None:
                self._sender.join(timeout=2.0)
                self._sender = None
            self._capture.remove_viewer()

    # --- Empfangen ------------------------------------------------------------

    def _handle(self, message) -> None:
        if isinstance(message, (bytes, bytearray)):
            return
        try:
            data = json.loads(message)
        except (json.JSONDecodeError, TypeError):
            log.debug("Unlesbare Nachricht verworfen")
            return
        if not isinstance(data, dict):
            return

        kind = data.get("t")
        handler = self._HANDLERS.get(kind)
        if handler is None:
            log.debug("Unbekannter Nachrichtentyp: %r", kind)
            return
        try:
            handler(self, data)
        except Exception as exc:
            log.warning("Befehl %r fehlgeschlagen: %s", kind, exc)

    # --- Einzelne Befehle -----------------------------------------------------

    def _on_ack(self, data: dict) -> None:
        self._ready.set()

    def _on_ping(self, data: dict) -> None:
        self._send_json({"t": "pong", "ts": data.get("ts")})

    def _on_video(self, data: dict) -> None:
        self._set_video(bool(data.get("on", True)))
        self._send_json({"t": "video", "on": self._video})

    def _on_move(self, data: dict) -> None:
        self._backend.move_relative(float(data.get("dx", 0)), float(data.get("dy", 0)))

    def _on_tap(self, data: dict) -> None:
        """Tippen ins Videobild: dorthin zeigen und klicken.

        Der Client schickt die Position als Anteil von 0 bis 1. Damit ist es
        egal, wie gross das Bild gerade dargestellt wird und in welcher
        Aufloesung es uebertragen wurde.
        """
        frame = self._capture.latest
        if frame is None:
            return
        nx = min(1.0, max(0.0, float(data.get("nx", 0.5))))
        ny = min(1.0, max(0.0, float(data.get("ny", 0.5))))
        x, y = frame.to_screen(nx * frame.width, ny * frame.height)
        self._backend.move_absolute(x, y)
        if data.get("click", True):
            self._backend.click(str(data.get("b", "left")))

    def _on_click(self, data: dict) -> None:
        self._backend.click(str(data.get("b", "left")), bool(data.get("double", False)))

    def _on_down(self, data: dict) -> None:
        self._backend.mouse_down(str(data.get("b", "left")))

    def _on_up(self, data: dict) -> None:
        self._backend.mouse_up(str(data.get("b", "left")))

    def _on_scroll(self, data: dict) -> None:
        dy = float(data.get("dy", 0))
        dx = float(data.get("dx", 0))
        if dy:
            self._backend.scroll(dy)
        if dx:
            self._backend.scroll(dx, horizontal=True)

    def _on_key(self, data: dict) -> None:
        self._backend.press(str(data.get("k", "")))

    def _on_hotkey(self, data: dict) -> None:
        name = data.get("name")
        if name in HOTKEYS:
            self._backend.hotkey(*HOTKEYS[name])
            return
        keys = data.get("keys")
        if isinstance(keys, list) and 0 < len(keys) <= 4:
            self._backend.hotkey(*[str(k) for k in keys])

    def _on_text(self, data: dict) -> None:
        text = str(data.get("s", ""))
        if len(text) > 4096:
            text = text[:4096]
        self._backend.type_text(text)

    def _on_clipboard(self, data: dict) -> None:
        if "s" in data:
            ok = inputs.set_clipboard(str(data["s"])[:100_000])
            self._send_json({"t": "clip", "ok": ok})
        else:
            self._send_json({"t": "clip", "s": inputs.get_clipboard()[:100_000]})

    def _on_settings(self, data: dict) -> None:
        capture = self._capture
        if "quality" in data:
            capture.set_quality(int(data["quality"]))
        if "fps" in data:
            capture.set_fps(int(data["fps"]))
        if "max_width" in data:
            capture.set_max_width(int(data["max_width"]))
        if "monitor" in data:
            capture.set_monitor(int(data["monitor"]))
        if "cursor" in data:
            capture.set_show_cursor(bool(data["cursor"]))
        if data.get("save"):
            self._config.save()
        self._send_json({"t": "status", "capture": capture.status()})

    def _on_status(self, data: dict) -> None:
        self._send_json({
            "t": "status",
            "capture": self._capture.status(),
            "tv": self._tv.status(),
            "display": self._display.status(),
        })

    def _on_display(self, data: dict) -> None:
        """Zwischen Fernseher und Notebook-Bildschirm umschalten.

        Dasselbe, was der schwebende Knopf auf dem Geraet tut - nur eben vom
        Sofa aus. Beide arbeiten auf demselben DisplayController, die Anzeige
        stimmt also auf beiden Seiten.
        """
        if not self._display.supported:
            self._send_json({"t": "display", "ok": False,
                             "msg": "Umschalten auf diesem System nicht moeglich"})
            return

        wunsch = data.get("mode")
        if wunsch is None:
            ok = self._display.toggle()
        elif wunsch == "tv":
            ok = self._display.to_tv()
        elif wunsch == "normal":
            ok = self._display.to_normal("vom Handy")
        else:
            # Ausdruecklich abweisen statt stillschweigend umzuschalten. Ein
            # Tippfehler im Befehl darf nicht dazu fuehren, dass sich der
            # Bildschirm veraendert - das ist unangenehm genug, wenn man es
            # will, und unzumutbar, wenn man es nicht wollte.
            log.warning("Unbekannter Anzeigemodus angefordert: %r", wunsch)
            self._send_json({"t": "display", "ok": False,
                             "msg": f"Unbekannter Modus {wunsch!r}",
                             "display": self._display.status()})
            return

        status = self._display.status()
        self._send_json({
            "t": "display", "ok": ok, "display": status,
            "msg": status["mode_label"] if ok else "Umschalten fehlgeschlagen",
        })

    _apps = APPS

    def _on_app(self, data: dict) -> None:
        """Fensterwechsel - der Rueckweg aus allem, was das Portal verdeckt.

        "front" holt nur das Portalfenster nach vorn. Die uebrigen Aktionen
        tun dasselbe und schicken danach eine Taste.

        Warum der Umweg: Diese Tasten wirken auf den Browser selbst, nicht
        auf die Seite. Vollbild laesst sich ueber die Verbindung gar nicht
        ausloesen - requestFullscreen() verlangt eine echte Benutzergeste -,
        und Escape verlaesst das Vollbild ebenfalls nur als Tastendruck.
        Tasten landen aber im Fenster mit dem Tastaturfokus. Liegt der
        woanders, passiert nichts; genau das ist im Betrieb aufgefallen.
        Also erst den Fokus richten, dann tippen.

        Die Zuordnung steht hier und nicht beim Anrufer: so kann die Gegenseite
        nicht irgendeine Taste durchreichen.
        """
        aktion = str(data.get("action", "front"))

        # Der Rueckweg. Laeuft eine Fremd-App, ist "raus hier" eindeutig:
        # Fenster zu, Portal davor. Deshalb bekommt auch ESC diese Bedeutung,
        # sobald etwas laeuft - das ist der Knopf, den man dafuer drueckt,
        # und das Bedienfeld bleibt so, wie es ist.
        if aktion == "back" or (aktion == "esc" and self._apps.laeuft()):
            lief = self._apps.laeuft()
            ok, meldung = self._apps.back()
            if lief:
                self._tv.broadcast({"t": "resume"})
            # Nicht den Zustand nachfragen: das Schliessen laeuft noch, die
            # Antwort haette sonst "laeuft, 14 Prozesse" gemeldet, obwohl
            # gerade das Gegenteil angestossen wurde.
            self._send_json({"t": "app", "ok": ok, "action": "back",
                             "msg": meldung,
                             "app": {"running": False, "closing": lief}})
            return

        if aktion == "start":
            # Nur was eingerichtet ist. Die Gegenseite schickt eine Kennung,
            # keine Adresse - sonst waere das ein Knopf, der den Browser des
            # Anwenders auf jede beliebige Seite schicken kann.
            kennung = str(data.get("id", ""))
            eintrag = next((e for e in self._config.apps.entries
                            if e.id == kennung), None)
            if eintrag is None:
                self._send_json({"t": "app", "ok": False, "action": "start",
                                 "msg": f"Unbekannter Dienst: {kennung}"})
                return

            ok, meldung = self._apps.start(eintrag.url, eintrag.name)
            if ok:
                # Erst das Portal anhalten, sonst laeuft der Sender hinter der
                # App weiter und man hoert beides zugleich.
                self._tv.broadcast({"t": "suspend"})
                log.info("Fremd-App gestartet: %s", eintrag.name)
            self._send_json({"t": "app", "ok": ok, "action": "start",
                             "msg": meldung or f"{eintrag.name} wird gestartet",
                             "app": {"running": ok, "name": eintrag.name}})
            return

        taste = APP_TASTEN.get(aktion)
        if aktion != "front" and taste is None:
            self._send_json({"t": "app", "ok": False, "action": aktion,
                             "msg": f"Unbekannte Aktion: {aktion}"})
            return

        ok, meldung = apps.bring_to_front()
        if ok and taste:
            # Kurz warten: der Fensterwechsel braucht einen Moment, sonst
            # geht die Taste noch ans alte Fenster.
            time.sleep(0.25)
            self._backend.press(taste)

        self._send_json({"t": "app", "ok": ok, "action": aktion,
                         "msg": meldung, "app": self._apps.status()})

    def _zeiger(self, action: str) -> None:
        """Zeiger bewegen oder klicken.

        Der Schritt waechst, solange schnell hintereinander gedrueckt wird -
        die Fernbedienung wiederholt beim Halten, und mit festem Schritt
        braeuchte man quer ueber einen Fernseher viel zu lange. Nach einer
        Pause faengt es wieder klein an, damit sich eine einzelne Kachel
        genau treffen laesst.
        """
        if action == "ok":
            self._backend.click("left")
            return

        jetzt = time.monotonic()
        if jetzt - self._zeiger_zuletzt < 0.25:
            self._zeiger_tempo = min(ZEIGER_MAX, self._zeiger_tempo + 0.45)
        else:
            self._zeiger_tempo = 1.0
        self._zeiger_zuletzt = jetzt

        weite = int(ZEIGER_SCHRITT * self._zeiger_tempo)

        # Am oberen oder unteren Bildrand angekommen: die Seite weiterrollen.
        #
        # Ohne das bleibt der Zeiger am Rand stehen und die Seite darunter ist
        # nicht mehr erreichbar - bei einer langen Seite wie Joyn kommt man
        # damit ueber das erste Bildschirmfenster nicht hinaus. Der Anwender:
        # "sonst ist die seite nur eingeschraenkt nutzbar".
        #
        # Nur senkrecht. Seitlich am Rand zu rollen waere fast immer ein
        # Versehen; waagerechte Rollbalken sind selten, der Bildschirmrand
        # dagegen wird staendig gestreift.
        if action in ("up", "down"):
            _, oben, _, hoehe = self._backend.screen_bounds()
            _, y = self._backend.cursor_pos()
            am_rand = (y <= oben + ZEIGER_RANDTOLERANZ) if action == "up" \
                else (y >= oben + hoehe - 1 - ZEIGER_RANDTOLERANZ)
            if am_rand:
                # scroll() zaehlt positiv nach oben - siehe inputs/base.py.
                self._backend.scroll(weite if action == "up" else -weite)
                return

        dx = {"left": -weite, "right": weite}.get(action, 0)
        dy = {"up": -weite, "down": weite}.get(action, 0)
        self._backend.move_relative(dx, dy)

    def _on_tv(self, data: dict) -> None:
        action = data.get("action", "switch")
        if action == "switch":
            ok, message = self._tv.switch_to(str(data.get("channel", "")))
            self._send_json({"t": "tv", "ok": ok, "msg": message,
                             "current": self._tv.current_channel()})
        elif self._apps.laeuft() and action in ZEIGER:
            # Das Steuerkreuz wird zum Zeiger.
            #
            # Joyn und die Mediatheken sind fuer Maus und Finger gebaut, nicht
            # fuer ein Steuerkreuz: die Pfeiltasten springen dort nicht von
            # Kachel zu Kachel, und Enter nimmt keinen Zustimmungsdialog an.
            # Beides hat der Anwender im Betrieb festgestellt. Als Tastendruck
            # ist das Steuerkreuz dort also nutzlos - als Zeiger ist es genau
            # das, was so eine Oberflaeche braucht.
            self._zeiger(action)
            self._send_json({"t": "tv", "ok": True, "msg": ""})

        elif self._apps.laeuft():
            # Eine Fremd-App liegt vor dem Portal. Ein Portalbefehl ginge dann
            # ins Verdeckte: Hoch und Runter wuerden hinter Joyn durch die
            # Senderliste blaettern, und OK wuerde dort umschalten, ohne dass
            # jemand es sieht.
            #
            # Stattdessen dasselbe wie bei fehlendem Portal: ablehnen, damit
            # die Fernbedienung ihre Ersatztaste schickt. Die geht ans
            # Betriebssystem und damit an das Fenster, das wirklich vorn ist.
            # Die Pfeiltasten steuern so Joyn, nicht die Senderliste.
            self._send_json({"t": "tv", "ok": False,
                             "msg": "Fremd-App im Vordergrund"})
        elif not self._tv.kann(action):
            # Kein Portal offen - oder eines, das diesen Befehl nicht kennt.
            # Beides heisst: ablehnen, damit die Ersatztaste greift.
            # display_count ist eine Eigenschaft, keine Methode. Mit
            # Klammern warf diese Zeile "'int' object is not callable" -
            # und zwar BEVOR die Absage hinausging. Die Fernbedienung
            # bekam also gar keine Antwort und schickte ihre Ersatztaste
            # nie: Pfeiltasten taten nichts, wenn kein Portal offen war.
            # Im Protokoll stand nur "Befehl 'tv' fehlgeschlagen".
            self._send_json({"t": "tv", "ok": False,
                             "msg": "Kein Portal offen"
                                    if self._tv.display_count == 0 else ""})

        else:
            # Steuerbefehle wie Pause oder Vollbild an die Portalseite geben.
            count = self._tv.broadcast({"t": action})
            self._send_json({"t": "tv", "ok": count > 0,
                             "msg": "Kein Portal offen" if count == 0 else ""})

    _HANDLERS = {
        "ack": _on_ack,
        "ping": _on_ping,
        "video": _on_video,
        "move": _on_move,
        "tap": _on_tap,
        "click": _on_click,
        "down": _on_down,
        "up": _on_up,
        "scroll": _on_scroll,
        "key": _on_key,
        "hotkey": _on_hotkey,
        "text": _on_text,
        "clip": _on_clipboard,
        "set": _on_settings,
        "status": _on_status,
        "tv": _on_tv,
        "app": _on_app,
        "display": _on_display,
    }
