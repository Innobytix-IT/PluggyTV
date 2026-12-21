"""Konfiguration: laden, anlegen, speichern.

Die Konfiguration liegt als config.json neben dem Programm. Beim ersten Start
wird sie automatisch mit einer zufaelligen PIN erzeugt.
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

CONFIG_NAME = "config.json"


def app_dir() -> Path:
    """Verzeichnis, in dem Konfiguration und Log abgelegt werden.

    Als PyInstaller-Exe liegt das Programm entpackt in einem Temp-Ordner, der
    bei jedem Start ein anderer ist. Die Konfiguration muss deshalb neben der
    .exe liegen, nicht neben dem Modul.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def tunermerker() -> Path:
    """Die Datei, in der steht, wann zuletzt ein Empfangsteil da war."""
    return app_dir() / "tuner-gesehen"


def tuner_gesehen_lesen(datei: Path | None = None) -> float:
    """Der gemerkte Zeitpunkt, oder 0.0 wenn es keinen gibt.

    Bewusst die Uhr an der Wand (time.time()) und nicht monotonic(): der
    Wert muss einen Neustart ueberleben, und monotonic() faengt dann
    wieder bei null an.

    Warum es den Merker gibt: ohne ihn lief die Frist, nach der die
    Sender eines abgezogenen Tuners verschwinden, ab dem SERVERSTART.
    Startet die Box oefter als einmal pro Stunde neu - am 24.10.2026 tat
    sie das reichlich -, wird die Stunde nie voll, und die Sender bleiben
    fuer immer stehen.
    """
    datei = datei or tunermerker()
    try:
        return float(datei.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return 0.0


def tuner_gesehen_schreiben(wann: float, datei: Path | None = None) -> None:
    """Festhalten, dass gerade ein Empfangsteil da war."""
    datei = datei or tunermerker()
    try:
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text("%.0f" % wann, encoding="utf-8")
    except OSError as exc:
        log.debug("Tunerzeitpunkt nicht schreibbar: %s", exc)


@dataclass
class CaptureConfig:
    """Einstellungen der Bildschirmaufnahme."""

    fps: int = 15               # Zielbildrate; darueber hinaus wird nicht aufgenommen
    quality: int = 65           # JPEG-Qualitaet 1-95
    max_width: int = 1280       # Breite, auf die vor dem Kodieren verkleinert wird
    monitor: int = 1            # 1 = Hauptmonitor, 0 = alle Monitore nebeneinander
    show_cursor: bool = True    # Mauszeiger ins Bild zeichnen
    idle_fps: int = 2           # Bildrate, wenn sich auf dem Schirm nichts aendert
    backend: str = "auto"       # "auto", "dxgi" (nur Windows, schnell) oder "mss"
    enabled: bool = True        # Bildvorschau fuers Handy; auf der Fernsehbox aus

    # Warum es diesen Schalter gibt, mit Zahlen:
    #
    # Gemessen am 20.10.2026 auf einem Fujitsu S920 (zwei Kerne, 2,0 GHz),
    # echter 1080p-Sender im Portal, Werte aus getVideoPlaybackQuality():
    #
    #                        Aufnahme an    Aufnahme aus
    #     verworfene Bilder     17,1 %         0,27 %
    #     Wiedergabe in 30 s    25,5 s         30,0 s
    #     Prozessor frei         0,2 %        45,6 %
    #
    # Die Aufnahme allein zog 40 % der Maschine. Die eingebaute Drosselung
    # auf idle_fps half nicht - sie greift, "wenn sich am Bild nichts
    # aendert", und auf einem Fernseher aendert sich immer etwas.
    #
    # Das Handy verliert damit nur die Bildvorschau. Senderliste,
    # Umschalten, Programm und Aufnahmesteuerung laufen ueber die
    # WebSocket-Verbindung und kosten nichts.


@dataclass
class SecurityConfig:
    """Einstellungen des Zugriffsschutzes."""

    pin: str = ""                       # wird beim ersten Start erzeugt
    session_hours: int = 12             # Gueltigkeit einer Anmeldung
    max_failed_attempts: int = 5        # danach Sperre fuer dieselbe IP
    lockout_seconds: int = 300          # Dauer der Sperre
    trust_proxy: bool = False           # X-Forwarded-For auswerten (nur hinter Reverse Proxy)

    #: Zugriffe vom Geraet selbst ohne PIN durchlassen.
    #:
    #: Der Zugriffsschutz richtet sich gegen andere Geraete im WLAN. Wer
    #: direkt vor dem Rechner sitzt, hat ohnehin Tastatur und Maus - eine PIN
    #: haelt dort niemanden auf, sie steht nur im Weg. Und zwar buchstaeblich:
    #: das Surface an der Wand oeffnet das Portal beim Hochfahren von selbst,
    #: und dann stuende auf dem Fernseher eine Anmeldemaske statt Fernsehen.
    trust_local: bool = True

    #: Ein Handy, das die PIN einmal eingegeben hat, bleibt bekannt.
    #:
    #: Ohne das gilt session_hours, und dann steht der Anwender alle zwoelf
    #: Stunden - und nach jedem Neustart des Servers - wieder vor QR-Code und
    #: PIN. Fuer einen Fernseher im eigenen Wohnzimmer ist das die falsche
    #: Frage: man koppelt seine Fernbedienung einmal, nicht jeden Abend.
    #:
    #: Wer es anders will, setzt das hier auf false; dann zaehlt wieder
    #: session_hours. Einzelne Geraete lassen sich unabhaengig davon jederzeit
    #: abmelden.
    remember_devices: bool = True


@dataclass
class DisplayConfig:
    """Umschaltung zwischen Notebook-Bildschirm und Fernseher."""

    tv_mode: str = "external"     # was der Knopf einschaltet: nur Fernseher
    normal_mode: str = "clone"    # wohin er zurueckschaltet: beide Schirme
    auto_return: bool = True      # von selbst zurueck, wenn der Fernseher ausgeht


@dataclass
class UiConfig:
    """Schwebender Umschaltknopf auf dem Bildschirm des Rechners."""

    floating_button: bool = True

    #: Das TV-Portal beim Start von selbst im Browser oeffnen.
    #:
    #: Fuer das Surface an der Wand der Normalfall: dort ist der Bildschirm
    #: das Geraet, und niemand oeffnet dort von Hand eine Adresse. Zum
    #: Entwickeln stoert es - dafuer gibt es --no-open.
    open_portal: bool = True

    #: Oben LINKS, nicht rechts. Rechts liegt im TV-Portal die Senderliste -
    #: eine 320 Pixel breite Leiste -, der Knopf saesse sonst mitten darauf.
    button_position: str = "top-left"    # top-left, top-right, bottom-left, bottom-right
    button_x: int = -1                   # -1 = aus der Position berechnen
    button_y: int = -1


@dataclass
class AppEntry:
    """Ein Dienst, den die Fernbedienung im Kioskmodus starten kann."""

    id: str = ""
    name: str = ""
    url: str = ""
    symbol: str = "\u25b6"          # erscheint im Auswahlfeld


def _standard_apps() -> list["AppEntry"]:
    """Womit angefangen wird.

    Joyn ist der eigentliche Anlass: kabel eins, SAT.1 Gold, sixx und
    ProSieben veroeffentlichen keine offenen Streams, ihr freies
    Live-Programm laeuft dort. Die beiden Mediatheken kommen dazu, weil sie
    ohne Anmeldung auskommen und zu einem nachgeruesteten Fernseher passen.

    Alles hier ist nur ein Anfang - die Liste steht in der config.json und
    laesst sich beliebig aendern. Genau dafuer ist sie eine Liste: ein
    weiterer Dienst ist ein Eintrag, kein Umbau am Bedienfeld.

    WAS DIE BEZAHLDIENSTE UNTEN HERGEBEN
    ------------------------------------
    Sie brauchen alle ein Konto des Anwenders - die Box bringt keines mit
    und soll auch keines mitbringen. Eingetragen sind sie, damit sie da
    sind, wenn jemand sein Konto hat; wer keines hat, sieht einen Eintrag,
    der nach Anmeldung fragt. Genau so halten es Fernseher auch.

    Entscheidend ist der Kopierschutz. Am 21.12.2026 auf der Box gemessen,
    ueber requestMediaKeySystemAccess:

        com.widevine.alpha / SW_SECURE_CRYPTO    JA
        com.widevine.alpha / SW_SECURE_DECODE    JA
        com.widevine.alpha / HW_SECURE_*         nein
        com.microsoft.playready / alle Stufen    nein

    Das ist Widevine L3, reine Software. Es REICHT fuer die Wiedergabe -
    aber die Anbieter begrenzen daraufhin die Aufloesung, jeder anders:

        Netflix      laut Netflix bis Full HD in Chrome unter Linux;
                     aeltere Quellen nennen 720p. Mit eigenem Konto zu pruefen.
        waipu.tv     deutscher Live-Dienst, Widevine. Grenze unbekannt.
        Disney+      720p - und zwar in JEDEM Rechnerbrowser, nicht nur
                     unter Linux.
        Prime Video  laut Amazon im Browser unter Linux nur SD. Das ist
                     der schwaechste der vier; auf einem 1080p-Schirm
                     sieht man es.

    "Fire TV" gibt es hier bewusst nicht: das ist Amazons Geraet und
    Betriebssystem, keine Webseite, die sich oeffnen liesse. Was man davon
    im Browser bekommt, ist Prime Video - und das steht in der Liste.

    Die Adressen sind am 21.12.2026 geprueft. www.waipu.tv antwortet,
    web.waipu.tv NICHT - das war die naheliegende falsche Faehrte.
    """
    return [
        AppEntry(id="joyn", name="Joyn", url="https://www.joyn.de/", symbol="\u25b6"),
        AppEntry(id="ard", name="ARD Mediathek",
                 url="https://www.ardmediathek.de/", symbol="\U0001f4fa"),
        AppEntry(id="zdf", name="ZDF Mediathek",
                 url="https://www.zdf.de/", symbol="\U0001f4fa"),
        AppEntry(id="waipu", name="waipu.tv",
                 url="https://www.waipu.tv/", symbol="\U0001f4fa"),
        AppEntry(id="netflix", name="Netflix",
                 url="https://www.netflix.com/", symbol="\U0001f3ac"),
        AppEntry(id="disneyplus", name="Disney+",
                 url="https://www.disneyplus.com/", symbol="\U0001f3ac"),
        AppEntry(id="primevideo", name="Prime Video",
                 url="https://www.primevideo.com/", symbol="\U0001f3ac"),
    ]


@dataclass
class AppsConfig:
    """Fremd-Apps, die vom Portal aus erreichbar sein sollen."""

    entries: list[AppEntry] = field(default_factory=_standard_apps)


@dataclass
class RecordingConfig:
    """Aufnahmen: wohin und mit wie viel Puffer."""

    #: Ordner fuer die Mitschnitte. Leer heisst: neben der Anwendung.
    #:
    #: Bewusst frei waehlbar. Aufnahmen brauchen Platz - rund 1,3 GB je
    #: Stunde -, und wo der ist, weiss nur der Anwender. Auf diesem Rechner
    #: etwa hat C: noch 9 GB frei und D: 355; eine fest eingebaute Wahl waere
    #: hier schon falsch gewesen.
    folder: str = ""

    #: Vor- und Nachlauf in Minuten.
    #:
    #: Sendungen fangen selten auf die Sekunde an, und das Ende verschiebt
    #: sich noch oefter. Lieber ein paar Minuten zu viel als die letzten des
    #: Films zu verpassen.
    pre_minutes: int = 2
    post_minutes: int = 5


@dataclass
class ZeitversetzungConfig:
    """Der Entertain-Weg: jeder Sender ueber die Box, mit Ruecklauf.

    Benannt nach dem Vorbild, das der Anwender genannt hat (16.12.2026):
    "bei der telekom entertain box hatte das ja auch mal funktioniert".
    Durchgehender Mitschnitt, Ruecklauf, Live-Taste - fuer alle Sender
    statt nur fuer die zehn, die ohnehin entflochten werden.

    WARUM DAS EIN SCHALTER IST UND KEIN ZUSTAND

    Weil es etwas kostet, und zwar an der Stelle, die man am oeftesten
    benutzt. Am 19.12.2026 an der Box gemessen, mit "-c:v copy" und neu
    kodiertem Ton:

        bis der Abspieler einsteigen kann    Welt 3,2 s · BR Nord 7,6 s
        Rechenzeit                           35-41 % eines Kerns
        Platte                               1,57-1,91 GB je Stunde

    "-c:v copy" macht das NICHT schneller - die Zeit steckt im Oeffnen
    der Quelle, nicht im Kodieren.

    WARUM DER SENDERWECHSEL TROTZDEM SCHNELL BLEIBT

    Weil nicht gewartet wird. Das Bild kommt weiter unmittelbar vom
    Sendernetz, und die Box schreibt daneben mit; umgestiegen wird erst,
    wenn jemand wirklich zurueckspult. Das ist Weg B, und er steht
    ausfuehrlich bei SPRUNG_SEKUNDEN in tv.js - samt der Messung, die
    gegen eine Uebergabe nach festen Sekunden spricht.

    Der Preis steht damit woanders: Solange ein Sender laeuft, liest die
    Box ihn ZWEIMAL - einmal der Browser fuers Bild, einmal ffmpeg fuer
    den Ruecklauf. Die Rechenzeit dafuer ist klein (im Dauerbetrieb 7 %
    eines Kerns, gemessen am 19.12.2026; die 35-41 % oben sind die
    Startlast), die Bandbreite nicht.

    Dieser Tausch ist fuer den einen richtig und fuer den naechsten
    falsch, und deshalb entscheidet ihn niemand hier. Aus heisst: alles
    bleibt, wie es war.
    """

    #: Der Modus selbst. Aus, und das ist Absicht - siehe oben.
    an: bool = False

    #: Segmente in den Arbeitsspeicher statt auf die Platte.
    #:
    #: Der Anwender hat nach dem Verschleiss gefragt (19.12.2026), und die
    #: Frage ist berechtigt: in der Box steckt eine 128-GB-SSD, also Flash.
    #: Gemessen hat sie in 20011 Betriebsstunden 4,2 TiB geschrieben, ohne
    #: messbare Abnutzung; der Modus kaeme auf rund 2,6 TB im Jahr bei vier
    #: Stunden Fernsehen am Tag. Das waere zu verkraften - aber es ist
    #: unnoetig: das Fuenf-Minuten-Fenster sind 163 MB, und die Box hat
    #: 7,6 GB Arbeitsspeicher, davon 5,8 GB frei. So sieht die SSD von der
    #: Zeitversetzung ueberhaupt nichts.
    #:
    #: Geht nur, wo es einen Arbeitsspeicher-Ordner gibt (unter Linux
    #: /dev/shm). Fehlt er - etwa unter Windows -, faellt es
    #: stillschweigend auf die Platte zurueck; siehe
    #: entflechter.speicherort_waehlen.
    im_speicher: bool = True


@dataclass
class ServerConfig:
    """Netzwerkeinstellungen."""

    host: str = "0.0.0.0"       # 0.0.0.0 = im ganzen LAN erreichbar
    port: int = 5000

    #: Festen Namen im Netz ankuendigen (pluggytv.local).
    #:
    #: Loest das Problem, dass die Adresse sich staendig aendert - zu Hause
    #: eine andere als am Handy-Hotspot. Siehe discovery.py; dort steht auch,
    #: welche Geraete den Namen verstehen und welche nicht.
    mdns: bool = True
    mdns_name: str = "pluggytv"


@dataclass
class Config:
    """Gesamtkonfiguration."""

    server: ServerConfig = field(default_factory=ServerConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    apps: AppsConfig = field(default_factory=AppsConfig)
    recording: RecordingConfig = field(default_factory=RecordingConfig)
    zeitversetzung: ZeitversetzungConfig = field(
        default_factory=ZeitversetzungConfig)

    # --- Laden und Speichern -------------------------------------------------

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        """Konfiguration lesen; fehlende Datei oder Felder werden ergaenzt."""
        path = path or (app_dir() / CONFIG_NAME)
        raw: dict = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                log.warning("config.json unlesbar (%s) - benutze Standardwerte", exc)
                raw = {}

        cfg = cls(
            server=ServerConfig(**_known(ServerConfig, raw.get("server", {}))),
            security=SecurityConfig(**_known(SecurityConfig, raw.get("security", {}))),
            capture=CaptureConfig(**_known(CaptureConfig, raw.get("capture", {}))),
            display=DisplayConfig(**_known(DisplayConfig, raw.get("display", {}))),
            ui=UiConfig(**_known(UiConfig, raw.get("ui", {}))),
            apps=_apps_aus(raw.get("apps", {})),
            recording=RecordingConfig(
                **_known(RecordingConfig, raw.get("recording", {}))),
            zeitversetzung=ZeitversetzungConfig(
                **_known(ZeitversetzungConfig, raw.get("zeitversetzung", {}))),
        )

        # Erster Start: PIN erzeugen und Datei schreiben.
        if not cfg.security.pin:
            cfg.security.pin = generate_pin()
            cfg.save(path)
            log.info("Neue config.json angelegt: %s", path)

        cfg.validate()
        return cfg

    def save(self, path: Path | None = None) -> None:
        """Konfiguration schreiben."""
        path = path or (app_dir() / CONFIG_NAME)
        path.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def validate(self) -> None:
        """Werte in sinnvolle Grenzen zwingen, damit ein Tippfehler in der
        config.json nicht den Server lahmlegt."""
        c = self.capture
        c.fps = _clamp(c.fps, 1, 60)
        c.idle_fps = _clamp(c.idle_fps, 1, c.fps)
        c.quality = _clamp(c.quality, 10, 95)
        c.max_width = _clamp(c.max_width, 320, 3840)
        self.server.port = _clamp(self.server.port, 1, 65535)
        self.security.session_hours = _clamp(self.security.session_hours, 1, 720)
        if c.backend not in ("auto", "dxgi", "mss"):
            log.warning("Unbekanntes Aufnahme-Backend %r - benutze \"auto\"", c.backend)
            c.backend = "auto"

        gueltige_modi = ("clone", "external", "extend", "internal")
        if self.display.tv_mode not in gueltige_modi:
            log.warning("Unbekannter Fernsehmodus %r - benutze \"external\"",
                        self.display.tv_mode)
            self.display.tv_mode = "external"
        if self.display.normal_mode not in gueltige_modi:
            log.warning("Unbekannter Normalmodus %r - benutze \"clone\"",
                        self.display.normal_mode)
            self.display.normal_mode = "clone"


def generate_pin(digits: int = 6) -> str:
    """Zufaellige PIN erzeugen (gleichverteilt, aus secrets)."""
    return "".join(secrets.choice("0123456789") for _ in range(digits))


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _apps_aus(roh: dict) -> "AppsConfig":
    """Fremd-App-Liste lesen.

    Fehlt der Abschnitt, kommen die Standardeintraege. Steht dort eine leere
    Liste, bleibt sie leer - der Anwender hat sie dann bewusst geleert, und
    ihm ungefragt wieder Dienste hinzustellen waere uebergriffig.
    """
    if "entries" not in roh:
        return AppsConfig()

    eintraege = []
    for e in roh.get("entries") or []:
        if not isinstance(e, dict):
            continue
        eintrag = AppEntry(**_known(AppEntry, e))
        if eintrag.url and eintrag.name:
            eintrag.id = eintrag.id or eintrag.name.lower().replace(" ", "-")
            eintraege.append(eintrag)
    return AppsConfig(entries=eintraege)


def _known(cls, data: dict) -> dict:
    """Nur Felder uebernehmen, die die Dataclass wirklich kennt.

    So fuehrt ein veraltetes oder vertipptes Feld in der config.json zu einer
    Warnung statt zu einem Absturz beim Start.
    """
    valid = {f for f in cls.__dataclass_fields__}
    unknown = set(data) - valid
    if unknown:
        log.warning("Unbekannte Felder in config.json ignoriert: %s", ", ".join(sorted(unknown)))
    return {k: v for k, v in data.items() if k in valid}
