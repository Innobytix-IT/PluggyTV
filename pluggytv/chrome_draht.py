"""Chrome fernsteuern - gerade so viel, wie der Crawler braucht.

DER ANLASS, am 13.12.2026

Der Anwender fragte, warum sein Browser ZDF abspielt, wenn auf der
Seite gar keine Adresse steht. Nachgemessen, was der Player wirklich
holt:

    Videoelement   blob:https://www.zdf.de/...   im Speicher gebaut
    geholt aber    api.zdf.de/tmd/2/.../ptmd/247onAir-201
                   zdf-hls-15.akamaized.net/hls/live/2016498/de/high/master.m3u8

Die zweite Adresse ist eine ganz gewoehnliche HLS-Playlist - 6
Varianten bis 1280x720, mit freier Herkunftsregel, einzeln abrufbar
in 0,29 s. Sie steht nur nirgends im Quelltext; die Schnittstelle gibt
sie heraus.

WARUM ZUSEHEN UND NICHT NACHBAUEN

Der erste Weg waere gewesen, den Schluessel aus der Seite zu holen und
die Schnittstelle selbst aufzurufen. Das waere kein Crawler mehr,
sondern ein nachgebauter ZDF-Client - fuer jeden Anbieter einer, und
jeder bricht, wenn sich dort etwas aendert.

Zusehen ist das Gegenteil davon: Es braucht keinen Schluessel, kennt
keinen Anbieter und gilt fuer jede Seite gleich. Was ein Player holt,
steht in der Anfrageliste - ob die Seite ihre Adresse im Quelltext
fuehrt, per JavaScript baut oder von einer Schnittstelle bezieht.

WAS ES NICHT KANN

Einen Strom, der nur verschluesselt ausgeliefert wird. Joyn holte am
12.12.2026 ueberhaupt keine Playlist, sondern baute den Strom aus
Einzelteilen im Arbeitsspeicher. Da ist nichts zu sehen, weil nichts
geholt wird, was die Box spielen koennte.

KEIN FREMDES PAKET

Der Websocket ist von Hand gebaut, mit socket und struct. Der Server
importiert dieses Modul, und ein Modul des Servers darf keine
Abhaengigkeit mitbringen, die auf der Box fehlt - am 11.12.2026 waere
der Server deswegen beim naechsten Start nicht mehr hochgekommen, mit
schwarzem Fernseher.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import socket
import struct
import subprocess
import time
import urllib.request

log = logging.getLogger(__name__)


class DrahtFehler(Exception):
    """Etwas an der Verbindung ging schief.

    Eine gewoehnliche Ausnahme, kein SystemExit: Die Vorlage in
    werkzeuge/box-seite.py beendet das Programm, und das ist in einem
    Werkzeug richtig. Hier laeuft ein Server, der weiterlaufen soll.
    """


class Draht:
    """Ein Websocket, gerade gross genug fuer diese Aufgabe."""

    def __init__(self, url: str, wartezeit: float = 30.0):
        rest = url.split("://", 1)[1]
        wirt, _, pfad = rest.partition("/")
        name, _, hafen = wirt.partition(":")
        self.s = socket.create_connection((name, int(hafen or 80)),
                                          timeout=wartezeit)
        schluessel = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((
            "GET /%s HTTP/1.1\r\n"
            "Host: %s\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
            % (pfad, wirt, schluessel)).encode())
        kopf = b""
        while b"\r\n\r\n" not in kopf:
            stueck = self.s.recv(1)
            if not stueck:
                raise DrahtFehler("Verbindung beim Handschlag abgebrochen")
            kopf += stueck
        if b"101" not in kopf.split(b"\r\n")[0]:
            raise DrahtFehler("Handschlag abgelehnt: %s"
                              % kopf.decode("latin1")[:90])
        self.rest = b""
        self.nummer = 0

    # --- Innenleben ---------------------------------------------------

    def _genau(self, anzahl: int) -> bytes:
        while len(self.rest) < anzahl:
            stueck = self.s.recv(65536)
            if not stueck:
                raise DrahtFehler("Verbindung abgebrochen")
            self.rest += stueck
        daten, self.rest = self.rest[:anzahl], self.rest[anzahl:]
        return daten

    # --- Aussen -------------------------------------------------------

    def senden(self, befehl: str, sitzung: str = "", **felder) -> int:
        """Einen Befehl schicken - wahlweise an eine Untersitzung.

        Fremde Rahmen fuehrt Chrome als eigene Ziele mit eigener
        Sitzung. Ohne sitzung= geht der Befehl an die Hauptseite, und
        was im Rahmen passiert, bleibt unsichtbar.
        """
        self.nummer += 1
        inhalt = {"id": self.nummer, "method": befehl, "params": felder}
        if sitzung:
            inhalt["sessionId"] = sitzung
        nutzlast = json.dumps(inhalt).encode()
        laenge = len(nutzlast)
        if laenge < 126:
            kopf = struct.pack("!BB", 0x81, 0x80 | laenge)
        elif laenge < 1 << 16:
            kopf = struct.pack("!BBH", 0x81, 0x80 | 126, laenge)
        else:
            kopf = struct.pack("!BBQ", 0x81, 0x80 | 127, laenge)
        maske = os.urandom(4)
        verwuerfelt = bytes(b ^ maske[i % 4] for i, b in enumerate(nutzlast))
        self.s.sendall(kopf + maske + verwuerfelt)
        return self.nummer

    def empfangen(self) -> dict:
        """Naechsten vollstaendigen Textrahmen lesen.

        Chrome schickt zwischendurch Ereignisse; wer auf eine Antwort
        wartet, filtert sie ueber die Nummer selbst heraus.
        """
        while True:
            erst, zweit = struct.unpack("!BB", self._genau(2))
            laenge = zweit & 0x7F
            if laenge == 126:
                laenge = struct.unpack("!H", self._genau(2))[0]
            elif laenge == 127:
                laenge = struct.unpack("!Q", self._genau(8))[0]
            if zweit & 0x80:                       # Server maskiert nie
                self._genau(4)
            daten = self._genau(laenge)
            opcode = erst & 0x0F
            if opcode == 0x9:                      # Ping - hoeflich bleiben
                self.s.sendall(struct.pack("!BB", 0x8A, 0x80) + os.urandom(4))
                continue
            if opcode == 0x8:
                raise DrahtFehler("Gegenseite hat geschlossen")
            if opcode in (0x1, 0x0):
                try:
                    return json.loads(daten.decode("utf-8", "replace"))
                except json.JSONDecodeError:
                    continue

    def antwort_auf(self, nummer: int, frist: float = 30.0,
                    mitlesen=None) -> dict:
        """Auf die Antwort zu einer Nummer warten, Ereignisse verwerfen.

        Ein Zeitablauf des Sockels beendet das Warten NICHT. Der
        Aufrufer stellt die Sockelfrist oft kurz, um zwischendurch
        Ereignisse abzuholen; ohne diese Unterscheidung platzte die
        kurze Frist in die lange hinein, und ein Durchlauf endete nach
        38 Sekunden mit "timed out", noch bevor ein Sender geklickt
        war.

        Was zaehlt, ist die eigene Frist - und nur die.

        MITLESEN NICHT VERGESSEN. Ohne den Rueckruf wirft diese
        Schleife jedes Ereignis weg, das nicht die erwartete Antwort
        ist - und genau dann fliegen die interessanten vorbei. Am
        13.12.2026 kostete das den ganzen Zweck: Nach einem Klick auf
        einen Sender holt die Seite sofort ihren Player, und diese
        Anfragen verschwanden im Warten auf die Bestaetigung des
        Klicks. Gezaehlt wurden null, obwohl der Rahmen nachweislich
        gefuellt wurde.
        """
        ende = time.time() + frist
        while time.time() < ende:
            try:
                nachricht = self.empfangen()
            except socket.timeout:
                continue
            except OSError as fehler:
                raise DrahtFehler(str(fehler)[:60]) from fehler
            if nachricht.get("id") == nummer:
                return nachricht
            if mitlesen:
                try:
                    mitlesen(nachricht)
                except Exception:          # noqa: BLE001
                    pass
        raise DrahtFehler("Keine Antwort auf Befehl %d" % nummer)

    def schliessen(self) -> None:
        try:
            self.s.close()
        except OSError:
            pass


# --- Der Beobachter ---------------------------------------------------------

#: So lange darf eine Seite laden und ihren Player starten.
#:
#: Gemessen am 13.12.2026: ZDF holte seine Playlist binnen weniger
#: Sekunden, Joyn kam auch nach 70 s zu nichts. Fuenfundzwanzig
#: Sekunden sind der Ausgleich - lange genug fuer eine Seite, die
#: funktioniert, kurz genug, um nicht an einer zu haengen, die es
#: nicht tut.
ZUSEHEN_SEKUNDEN = 25

#: So lange darf eine Seite hoechstens brauchen, bis sie fertig
#: gemeldet ist. Gemessen: lolmt2.com 3,8 s, Joyn auch nach 70 s
#: nicht.
LADEN_HOECHSTENS = 30

#: Hoechstens so lange insgesamt, Programmstart eingerechnet.
GESAMT_SEKUNDEN = 60

#: So viele Adressen werden hoechstens gemerkt. Eine Seite mit Werbung
#: holt leicht tausend Dinge; interessant sind davon eine Handvoll.
HOECHSTENS_ADRESSEN = 400


def _chrome_befehl(programm: str, ordner: str) -> list:
    """Wie Chrome gestartet wird - einmal, fuer beide Betriebsarten.

    Eigener Profilordner und ein Port, den Chrome sich selbst sucht:
    Auf der Box laeuft der Kiosk-Browser auf 9222, und eine feste Zahl
    haette ihn frueher oder spaeter getroffen.
    """
    return [
        programm, "--headless", "--disable-gpu", "--no-sandbox",
        "--mute-audio", "--disable-extensions", "--no-first-run",
        "--disable-background-networking",
        # Ohne das startet kein Player von selbst - und wo nichts
        # abgespielt wird, wird auch nichts geholt.
        "--autoplay-policy=no-user-gesture-required",
        "--remote-debugging-port=0",
        "--user-data-dir=" + ordner,
        "about:blank",
    ]


def browser_draht(hafen: int, wartezeit: float = 120.0) -> "Draht":
    """Eine Verbindung zum BROWSER, nicht zu einer einzelnen Seite.

    DER ANLASS, am 13.12.2026

    Auf einer Portalseite oeffnete ein Klick auf einen Sender ein
    NEUES FENSTER - auf einer ganz anderen Adresse, mit dem Player
    darin. Ein Draht zur Ausgangsseite sieht davon nichts: Jedes
    Fenster ist ein eigenes Ziel.

    Am Browser haengend bekommt man sie alle, sobald
    Target.setAutoAttach gesetzt ist - auch die, die es beim
    Verbinden noch gar nicht gab.
    """
    with urllib.request.urlopen(
            "http://127.0.0.1:%d/json/version" % hafen, timeout=10) as a:
        angaben = json.load(a)
    url = angaben.get("webSocketDebuggerUrl")
    if not url:
        raise DrahtFehler("Browser nannte keine Fernsteueradresse")
    return Draht(url, wartezeit=wartezeit)


def _hafen_lesen(ordner: str, frist: float) -> int | None:
    """Chrome schreibt seinen Port in DevToolsActivePort.

    Mit --remote-debugging-port=0 sucht Chrome sich selbst einen
    freien. Das ist wichtiger, als es aussieht: Auf der Box laeuft der
    Kiosk-Browser auf 9222, und eine feste Zahl haette ihn
    frueher oder spaeter getroffen.
    """
    datei = os.path.join(ordner, "DevToolsActivePort")
    ende = time.time() + frist
    while time.time() < ende:
        try:
            with open(datei, encoding="ascii") as f:
                erste = f.readline().strip()
            if erste.isdigit():
                return int(erste)
        except OSError:
            pass
        time.sleep(0.2)
    return None


def _abspielen_js() -> str:
    """Das Anstoss-Skript, aus der Datei daneben."""
    from pathlib import Path
    return (Path(__file__).with_name("abspielen.js")
            .read_text(encoding="utf-8"))


def _finder_js() -> str:
    """Das Suchskript, aus der Datei daneben.

    Als eigene Datei, nicht als Zeichenkette im Python: Es ist
    JavaScript und soll auch so gelesen und bearbeitet werden
    koennen.
    """
    from pathlib import Path
    return (Path(__file__).with_name("kanalfinder.js")
            .read_text(encoding="utf-8"))


def kanaele_durchklicken(adresse: str, programm: str,
                         hoechstens: int = 60,
                         je_sender: float = 8.0,
                         melder=None):
    """Eine Portalseite absuchen: jeden Sender anklicken und zusehen.

    DER ANLASS, am 13.12.2026

    Der Anwender wollte lolmt2.com aufnehmen. Dort laeuft beim Aufruf
    nichts - es gibt keine Adresse je Sender, nur ein Raster
    anklickbarer Logos. Kein Suchmuster und auch kein Zusehen beim
    blossen Aufruf findet dort etwas, weil nichts geholt wird, bevor
    jemand einen Sender waehlt.

    Zurueck kommt [(Name, [Adressen]), ...] - was nach jedem Klick an
    Stroemen angefordert wurde. Geprueft wird das hier nicht; das tut
    der Aufrufer mit liefert_strom().

    melder(nummer, gesamt, name, anzahl) wird nach jedem Sender
    gerufen, damit die Fernbedienung zusehen kann. Bei 56 Sendern und
    acht Sekunden dauert ein Durchlauf ueber sieben Minuten - ohne
    Rueckmeldung sieht das aus, als sei nichts passiert.
    """
    import shutil
    import tempfile

    ordner = tempfile.mkdtemp(prefix="pluggytv-sender-")
    prozess = None
    draht = None
    ergebnis = []
    try:
        prozess = subprocess.Popen(
            _chrome_befehl(programm, ordner),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        hafen = _hafen_lesen(ordner, 20.0)
        if not hafen:
            return [], "Chrome meldete keinen Port"
        with urllib.request.urlopen(
                "http://127.0.0.1:%d/json/list" % hafen, timeout=10) as a:
            seiten = [e for e in json.load(a) if e.get("type") == "page"]
        if not seiten:
            return [], "Chrome oeffnete kein Fenster"

        draht = Draht(seiten[0]["webSocketDebuggerUrl"], wartezeit=120)
        draht.senden("Network.enable")
        draht.senden("Page.enable")
        draht.senden("Target.setAutoAttach", autoAttach=True,
                     waitForDebuggerOnStart=False, flatten=True)
        draht.senden("Page.navigate", url=adresse)

        gesammelt: list[str] = []
        fertig = {"ja": False}

        def horchen(dauer: float, bis_geladen: bool = False) -> None:
            """Eine Weile zuhoeren und Anfragen aufschreiben.

            Mit bis_geladen bricht es ab, sobald die Seite fertig
            ist. Eine feste Wartezeit war hier zu wenig UND zu viel:
            Chrome laesst eine Auswertung nicht durch, solange noch
            geladen wird - am 13.12.2026 kam auf die Frage nach der
            Senderliste 30 Sekunden lang keine Antwort, und der
            Durchlauf endete, bevor ein Sender geklickt war.
            """
            draht.s.settimeout(1.0)
            schluss = time.time() + dauer
            while time.time() < schluss:
                if bis_geladen and fertig["ja"]:
                    return
                try:
                    m = draht.empfangen()
                except (socket.timeout, OSError):
                    continue
                except DrahtFehler:
                    break
                verarbeiten(m)

        def verarbeiten(m: dict) -> None:
            """Eine Nachricht auswerten - egal, wer sie gelesen hat.

            Dieselbe Stelle fuer beide Wege: fuer das ruhige Zuhoeren
            und fuer das Warten auf eine Bestaetigung. Sonst gaebe es
            zwei Auswertungen, und eine davon wuerde irgendwann etwas
            uebersehen.
            """
            art = m.get("method")
            if art == "Page.loadEventFired":
                fertig["ja"] = True
            elif art == "Target.attachedToTarget":
                s = m.get("params", {}).get("sessionId", "")
                if s:
                    try:
                        draht.senden("Network.enable", sitzung=s)
                    except (DrahtFehler, OSError):
                        pass
            elif art == "Network.requestWillBeSent":
                u = (m.get("params", {}).get("request", {})
                     .get("url", ""))
                if u.startswith(("http://", "https://")):
                    gesammelt.append(u)

        # Warten, bis die Seite fertig ist - nicht eine feste Zahl
        # von Sekunden. Gemessen: lolmt2.com meldete nach 3,8 s
        # fertig, Joyn nach 70 s noch nicht.
        horchen(LADEN_HOECHSTENS, bis_geladen=True)
        if not fertig["ja"]:
            return [], "Seite wurde in %d s nicht fertig" % LADEN_HOECHSTENS
        time.sleep(1.5)                    # Nachzuegler aus dem Skript

        draht.s.settimeout(30.0)
        nummer = draht.senden("Runtime.evaluate", expression=_finder_js(),
                              returnByValue=True)
        antwort = draht.antwort_auf(nummer, frist=30.0)
        roh = (antwort.get("result", {}).get("result", {}).get("value")
               or "[]")
        namen = json.loads(roh)
        if not namen:
            return [], "keine Senderauswahl auf der Seite gefunden"

        namen = namen[:hoechstens]
        for i, name in enumerate(namen):
            gesammelt.clear()
            draht.s.settimeout(30.0)
            try:
                nr = draht.senden(
                    "Runtime.evaluate",
                    expression=("window.__pluggy_kanaele[%d]"
                                " && window.__pluggy_kanaele[%d].click()"
                                % (i, i)),
                    returnByValue=True)
                # Mitlesen: Nach dem Klick holt die Seite sofort ihren
                # Player, und ohne den Rueckruf verschwaenden genau
                # diese Anfragen im Warten auf die Bestaetigung.
                draht.antwort_auf(nr, frist=20.0, mitlesen=verarbeiten)
            except (DrahtFehler, socket.timeout, OSError):
                break
            horchen(je_sender)
            ergebnis.append((name, list(dict.fromkeys(gesammelt))))
            if melder:
                try:
                    melder(i + 1, len(namen), name, len(gesammelt))
                except Exception:          # noqa: BLE001
                    pass
        return ergebnis, ""

    except (OSError, ValueError, json.JSONDecodeError, DrahtFehler) as f:
        return ergebnis, str(f)[:70]
    finally:
        if draht:
            draht.schliessen()
        if prozess:
            try:
                prozess.terminate()
                prozess.wait(timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    prozess.kill()
                except OSError:
                    pass
        shutil.rmtree(ordner, ignore_errors=True)


def beobachten(adresse: str, programm: str,
               zusehen: float = ZUSEHEN_SEKUNDEN):
    """Die Seite laden und aufschreiben, welche Adressen sie holt.

    Zurueck kommt (DOM, Adressen, Grund). Der Grund ist leer, wenn es
    geklappt hat.

    Der eigene Chrome laeuft mit eigenem Profilordner und einem Port,
    den er sich selbst sucht - der Kiosk-Browser der Box wird nicht
    angefasst.
    """
    import shutil
    import tempfile

    ordner = tempfile.mkdtemp(prefix="pluggytv-zusehen-")
    befehl = _chrome_befehl(programm, ordner)
    prozess = None
    draht = None
    adressen: list[str] = []
    dom = ""
    grund = ""
    ende = time.time() + GESAMT_SEKUNDEN
    try:
        prozess = subprocess.Popen(befehl, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        hafen = _hafen_lesen(ordner, min(20.0, GESAMT_SEKUNDEN))
        if not hafen:
            return "", [], "Chrome meldete keinen Port"

        with urllib.request.urlopen(
                "http://127.0.0.1:%d/json/list" % hafen, timeout=10) as a:
            seiten = [e for e in json.load(a) if e.get("type") == "page"]
        if not seiten:
            return "", [], "Chrome oeffnete kein Fenster"

        draht = Draht(seiten[0]["webSocketDebuggerUrl"],
                      wartezeit=GESAMT_SEKUNDEN)
        draht.senden("Network.enable")
        draht.senden("Page.enable")

        # FREMDE RAHMEN DAZUNEHMEN.
        #
        # Am 13.12.2026 an einer Seite des Anwenders gemessen: Der
        # Player sass in einem iframe auf einem anderen Rechner.
        # Gesehen wurde nur, wie der Rahmen geladen wird - was darin
        # geholt wird, blieb unsichtbar, weil Chrome solche Rahmen als
        # eigene Ziele fuehrt.
        #
        # Mit flatten kommen ihre Ereignisse ueber dieselbe
        # Verbindung, nur mit einer Sitzungskennung daran.
        draht.senden("Target.setAutoAttach", autoAttach=True,
                     waitForDebuggerOnStart=False, flatten=True)
        draht.senden("Page.navigate", url=adresse)

        def _merken(nachricht: dict) -> None:
            """Eine Nachricht auswerten - fuer beide Leser dieselbe."""
            art = nachricht.get("method")
            if art == "Target.attachedToTarget":
                s = nachricht.get("params", {}).get("sessionId", "")
                if s:
                    try:
                        draht.senden("Network.enable", sitzung=s)
                        draht.senden("Runtime.runIfWaitingForDebugger",
                                     sitzung=s)
                    except (DrahtFehler, OSError):
                        pass
            elif art == "Network.requestWillBeSent":
                u = (nachricht.get("params", {})
                     .get("request", {}).get("url", ""))
                if u.startswith(("http://", "https://")):
                    adressen.append(u)

        # Zusehen: jede Anfrage aufschreiben, bis die Zeit um ist.
        schluss = min(time.time() + zusehen, ende)
        draht.s.settimeout(2.0)
        while time.time() < schluss and len(adressen) < HOECHSTENS_ADRESSEN:
            try:
                nachricht = draht.empfangen()
            except (socket.timeout, OSError):
                continue
            except DrahtFehler:
                break
            _merken(nachricht)

        # Die Wiedergabe anstossen und noch einmal zusehen. Viele
        # Seiten holen erst dann etwas - am 13.12.2026 lagen auf
        # einer Spielerseite 29 beobachtete Anfragen und kein Strom,
        # weil ein Abspielknopf wartete.
        try:
            draht.s.settimeout(20.0)
            nr = draht.senden("Runtime.evaluate",
                              expression=_abspielen_js(),
                              returnByValue=True)
            draht.antwort_auf(nr, frist=20.0, mitlesen=_merken)
            draht.s.settimeout(2.0)
            schluss2 = time.time() + min(zusehen, 12.0)
            while time.time() < schluss2:
                try:
                    _merken(draht.empfangen())
                except (socket.timeout, OSError):
                    continue
                except DrahtFehler:
                    break
        except (DrahtFehler, socket.timeout, OSError):
            pass

        # Und zum Schluss den fertigen Quelltext - denselben, den
        # --dump-dom geliefert haette. Zwei Ausbeuten, ein Lauf.
        draht.s.settimeout(20.0)
        try:
            nummer = draht.senden(
                "Runtime.evaluate",
                expression="document.documentElement.outerHTML",
                returnByValue=True)
            antwort = draht.antwort_auf(nummer, frist=20.0)
            dom = (antwort.get("result", {})
                   .get("result", {}).get("value") or "")
        except (DrahtFehler, socket.timeout, OSError) as fehler:
            grund = "Quelltext nicht lesbar: %s" % str(fehler)[:40]

    except (OSError, ValueError, json.JSONDecodeError, DrahtFehler) as fehler:
        grund = str(fehler)[:70]
    finally:
        if draht:
            draht.schliessen()
        if prozess:
            # Nach PID beenden, nie nach Namen: Ein Name traefe auch
            # den Kiosk-Browser des Fernsehers.
            try:
                prozess.terminate()
                prozess.wait(timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    prozess.kill()
                except OSError:
                    pass
        shutil.rmtree(ordner, ignore_errors=True)

    # Doppelte raus, Reihenfolge behalten.
    gesehen = []
    bekannt = set()
    for u in adressen:
        if u not in bekannt:
            bekannt.add(u)
            gesehen.append(u)
    return dom, gesehen, grund
