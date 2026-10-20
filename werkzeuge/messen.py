"""Bildstatistik der laufenden Portalseite, direkt aus dem Browser.

    .venv/bin/python werkzeuge/messen.py            einmal abfragen
    .venv/bin/python werkzeuge/messen.py 30         ueber 30 Sekunden messen

Chromium muss dafuer mit --remote-debugging-port=9222 laufen; das tut
werkzeuge/box-browser.sh von sich aus.

Warum es dieses Werkzeug gibt: "ruckelt" und "laeuft fluessig" sind keine
Messwerte. Der Browser weiss dagegen genau, wie viele Bilder er bekommen
und wie viele er verworfen hat - getVideoPlaybackQuality() gibt beides
her. Damit wurde am 20.10.2026 die wichtigste Zahl des Projekts ermittelt:
die Bildschirmaufnahme fuers Handy kostete auf der Fernsehbox 17 Prozent
der Einzelbilder, ohne sie waren es 0,27.

Gemessen wird die DIFFERENZ zwischen zwei Abfragen. Der Gesamtwert seit
Seitenaufbau taugt nichts: beim Anlaufen verwirft jeder Browser Bilder,
waehrend der Dekoder sich einschwingt. Interessant ist der Dauerzustand.

Das JavaScript steht bewusst nebenan in stat.js statt hier im Quelltext.
Durch Shell, SSH und Python-Zeichenkette hindurch ueberlebt kein
Anfuehrungszeichen unbeschadet - das hat beim ersten Bau zwei Anlaeufe
gekostet.
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
import urllib.request

from simple_websocket import Client

JS = (pathlib.Path(__file__).parent / "stat.js").read_text(encoding="utf-8")

#: Wo Chromium seinen Fernwartungszugang anbietet.
ZUGANG = "http://127.0.0.1:9222/json"


def verbinden() -> Client:
    roh = urllib.request.urlopen(ZUGANG, timeout=8).read()
    for ziel in json.loads(roh):
        if ziel.get("type") == "page" and "devtools" not in ziel.get("url", ""):
            return Client(ziel["webSocketDebuggerUrl"])
    raise SystemExit("  keine Portalseite gefunden - laeuft Chromium mit "
                     "--remote-debugging-port=9222?")


def frag(ws: Client, nr: int) -> dict:
    ws.send(json.dumps({"id": nr, "method": "Runtime.evaluate",
                        "params": {"expression": JS, "returnByValue": True,
                                   "awaitPromise": True}}))
    # Der Browser schickt auch unaufgefordert Ereignisse; die richtige
    # Antwort traegt unsere Nummer.
    for _ in range(30):
        antwort = json.loads(ws.receive(timeout=15))
        if antwort.get("id") == nr:
            wert = antwort.get("result", {}).get("result", {}).get("value")
            if not wert:
                raise SystemExit("  unerwartete Antwort: "
                                 + json.dumps(antwort)[:200])
            return json.loads(wert)
    raise SystemExit("  keine passende Antwort erhalten")


def main() -> None:
    ws = verbinden()
    dauer = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0

    erst = frag(ws, 1)
    if "fehler" in erst:
        print("  " + erst["fehler"] + "   (Titel: " + str(erst.get("titel")) + ")")
        return

    if not dauer:
        print("  {}x{}  laeuft={}  Bilder={}  verworfen={}  Puffer={}s".format(
            erst["breite"], erst["hoehe"], erst["laeuft"],
            erst["gesamt"], erst["verworfen"], erst["puffer"]))
        return

    time.sleep(dauer)
    dann = frag(ws, 2)

    bilder = dann["gesamt"] - erst["gesamt"]
    weg = dann["verworfen"] - erst["verworfen"]
    gelaufen = dann["zeit"] - erst["zeit"]
    anteil = (100.0 * weg / bilder) if bilder else 0.0

    print("  Aufloesung:        {}x{}".format(dann["breite"], dann["hoehe"]))
    print("  Messdauer:         {:.0f} s, Wiedergabe lief {:.1f} s".format(
        dauer, gelaufen))
    print("  Bilder geliefert:  {}  ({:.1f} je Sekunde)".format(
        bilder, bilder / dauer))
    print("  davon verworfen:   {}  ({:.2f} %)".format(weg, anteil))
    print("  Puffer am Ende:    {} s".format(dann["puffer"]))

    # Bleibt die Wiedergabe hinter der Uhr zurueck, reicht die Maschine
    # nicht - unabhaengig davon, wie wenige Bilder sie verwirft.
    rueckstand = dauer - gelaufen
    if rueckstand > 1.0:
        print("  ACHTUNG:           {:.1f} s Rueckstand - das Geraet kommt "
              "nicht mit".format(rueckstand))


if __name__ == "__main__":
    main()
