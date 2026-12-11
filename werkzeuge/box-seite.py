#!/usr/bin/env python3
"""Die Seite auf dem Fernseher befragen - ohne Foto, ohne Tastendruck.

    box-seite.py zustand        was die Seite gerade anzeigt
    box-seite.py neuladen       Seite neu laden
    box-seite.py 'ausdruck'     beliebiges JavaScript auswerten

WARUM ES DAS GIBT

Bis hierher habe ich den Bildschirm der Box abfotografiert oder mit ffmpeg
abgegriffen und dann geraten, was zu sehen ist. Am 24.10.2026 hat mich das
teuer zu stehen bekommen: Der Fernseher zeigte die Seite ohne jede
Gestaltung, und ich habe das zuerst fuer den normalen Startbildschirm
gehalten. Ein Bild sagt eben nicht, ob ein Stylesheet angekommen ist.

Ein zweiter Fehlschlag kam vom Weg: xdotool schickt Tasten an das Fenster
mit dem Eingabefokus. Hat der Kioskbrowser ihn gerade nicht, verpufft der
Tastendruck - und der Versuch sieht aus, als waere nichts kaputt gewesen.

Chrome laeuft auf der Box mit --remote-debugging-port=9222. Darueber laesst
sich die Seite direkt befragen. Ein Websocket-Modul gibt es auf der Box
nicht, deshalb steht der Klient hier zu Fuss: Handschlag, Rahmen, fertig.
Das sind siebzig Zeilen und spart jedes Mal eine Fehlersuche.

EINE FALLE BEIM UMSCHALTEN DER SEITE

Ein Sprung, der sofort losgeht, kommt nicht an:

    location.replace("/tv")                      wirkt NICHT
    setTimeout(function(){ location.href = "/tv"; }, 200)    wirkt

Der Grund: dieses Werkzeug schliesst den Draht, sobald der Ausdruck
beantwortet ist, und Chrome bricht die gerade begonnene Navigation
dann ab. Mit der kleinen Verzoegerung ist der Draht schon zu, wenn der
Sprung beginnt. Gekostet hat mich das am 11.12.2026 drei Versuche, bei
denen die Seite jedes Mal stehenblieb und nichts auf einen Fehler
hindeutete.

LAEUFT AUF DER BOX, nicht auf dem Arbeitsrechner:

    werkzeuge/box-ssh.sh 'python3 /tmp/box-seite.py zustand'
"""
import base64
import json
import os
import socket
import struct
import sys
import urllib.request

PORT = 9222


def ziel_suchen() -> str:
    """Die Adresse des Fensters finden, in dem das Portal laeuft.

    Steht etwas anderes auf dem Schirm - das Startbild, eine
    Fehlerseite, ein leerer Reiter -, wird dieses Fenster genommen.
    Vorher gab es dann gar keinen Zugang mehr zur Seite, und
    ausgerechnet dann braucht man ihn: um nachzusehen, was da steht,
    und um zurueck zum Portal zu schalten.
    """
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=5) as a:
        eintraege = [e for e in json.load(a) if e.get("type") == "page"]
    for eintrag in eintraege:
        if "/tv" in eintrag.get("url", ""):
            return eintrag["webSocketDebuggerUrl"]
    for eintrag in eintraege:
        # devtools:// ist das Entwicklerfenster, nicht die Seite.
        if not eintrag.get("url", "").startswith("devtools://"):
            print("Kein Portalfenster - nehme %s" % eintrag.get("url", "?")[:60],
                  file=sys.stderr)
            return eintrag["webSocketDebuggerUrl"]
    raise SystemExit("Kein Fenster gefunden - laeuft der Kioskbrowser?")


class Draht:
    """Ein Websocket, gerade gross genug fuer diese Aufgabe."""

    def __init__(self, url: str):
        rest = url.split("://", 1)[1]
        wirt, pfad = rest.split("/", 1)
        name, _, hafen = wirt.partition(":")
        # Grosszuegig: ein Ausdruck darf eine halbe Minute messen, bevor
        # er antwortet. Mit 15 s brach die Verbindung mitten in einem
        # Abspielversuch ab - und die Messung war verloren.
        self.s = socket.create_connection((name, int(hafen or 80)),
                                          timeout=180)
        schluessel = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((
            f"GET /{pfad} HTTP/1.1\r\n"
            f"Host: {wirt}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {schluessel}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        kopf = b""
        while b"\r\n\r\n" not in kopf:
            kopf += self.s.recv(1)
        if b"101" not in kopf.split(b"\r\n")[0]:
            raise SystemExit("Handschlag abgelehnt: " + kopf.decode("latin1")[:120])
        self.rest = b""
        self.nummer = 0

    def _genau(self, anzahl: int) -> bytes:
        while len(self.rest) < anzahl:
            stueck = self.s.recv(65536)
            if not stueck:
                raise SystemExit("Verbindung abgebrochen")
            self.rest += stueck
        daten, self.rest = self.rest[:anzahl], self.rest[anzahl:]
        return daten

    def senden(self, befehl: str, **felder):
        self.nummer += 1
        nutzlast = json.dumps(
            {"id": self.nummer, "method": befehl, "params": felder}).encode()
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
            if opcode in (0x1, 0x0):
                return json.loads(daten)

    def auswerten(self, ausdruck: str):
        nummer = self.senden("Runtime.evaluate", expression=ausdruck,
                             returnByValue=True, awaitPromise=True)
        while True:
            antwort = self.empfangen()
            if antwort.get("id") == nummer:
                ergebnis = antwort.get("result", {})
                if "exceptionDetails" in ergebnis:
                    return "FEHLER: " + str(ergebnis["exceptionDetails"].get("text"))
                return ergebnis.get("result", {}).get("value")


ZUSTAND = """(() => {
  const stil = getComputedStyle(document.documentElement);
  const v = document.querySelector("video");
  return JSON.stringify({
    adresse:    location.href,
    stylesheet: ["--app-css", "--tv-css"]
                  .filter(n => stil.getPropertyValue(n).trim() !== ""),
    blaetter:   document.styleSheets.length,
    regeln:     [...document.styleSheets]
                  .reduce((n, b) => { try { return n + b.cssRules.length; }
                                      catch (e) { return n; } }, 0),
    versuche:   sessionStorage.getItem("css-versuche"),
    sender:     (document.querySelector("#kanal-name") || {}).textContent || "",
    bild:       v ? `${v.videoWidth}x${v.videoHeight}` : "kein Abspieler",
    bereit:     v ? v.readyState : null,
    quelle:     v ? (v.currentSrc || v.src || "").slice(0, 60) : "",
  });
})()"""


def main() -> None:
    befehl = sys.argv[1] if len(sys.argv) > 1 else "zustand"
    draht = Draht(ziel_suchen())
    if befehl == "neuladen":
        draht.senden("Page.reload", ignoreCache=True)
        print("  Neuladen angestossen")
        return
    ausdruck = ZUSTAND if befehl == "zustand" else befehl
    ergebnis = draht.auswerten(ausdruck)
    if befehl == "zustand":
        for schluessel, wert in json.loads(ergebnis).items():
            print("  %-11s %s" % (schluessel, wert))
    else:
        print("  " + str(ergebnis))


if __name__ == "__main__":
    main()
