"""Beliebiges JavaScript in der laufenden Portalseite auswerten.

    .venv/bin/python werkzeuge/frage.py werkzeuge/widevine.js

Chromium beziehungsweise Chrome muss dafuer mit
--remote-debugging-port=9222 laufen; box-browser.sh tut das von sich aus.

Das auszuwertende Skript gehoert in eine DATEI, nicht in die
Kommandozeile: durch Shell, SSH und Python-Zeichenkette hindurch ueberlebt
weder ein einfaches noch ein doppeltes Anfuehrungszeichen unbeschadet.

Die Verbindung wird am Ende ausdruecklich geschlossen: simple_websocket
haelt einen eigenen Faden, und ohne das Schliessen endet dieses Skript
nie. Die Antwort steht dann laengst fest, man sieht sie aber nicht, weil
die Ausgabe noch im Puffer haengt - es sieht nach einem Haenger aus.
"""

from __future__ import annotations

import json
import sys
import urllib.request

from simple_websocket import Client


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("  Aufruf: frage.py <datei.js>")

    js = open(sys.argv[1], encoding="utf-8").read()
    roh = urllib.request.urlopen("http://127.0.0.1:9222/json", timeout=8).read()
    ziele = [z for z in json.loads(roh)
             if z.get("type") == "page" and "devtools" not in z.get("url", "")]
    if not ziele:
        raise SystemExit("  keine Seite gefunden - laeuft der Browser mit "
                         "--remote-debugging-port=9222?")

    ws = Client(ziele[0]["webSocketDebuggerUrl"])
    ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                        "params": {"expression": js, "returnByValue": True,
                                   "awaitPromise": True}}))
    for _ in range(30):
        antwort = json.loads(ws.receive(timeout=20))
        if antwort.get("id") != 1:
            continue                      # unaufgeforderte Ereignisse
        wert = antwort.get("result", {}).get("result", {}).get("value")
        if not wert:
            print("  unerwartet:", json.dumps(antwort)[:250])
            ws.close()
            return
        try:
            for schluessel, inhalt in json.loads(wert).items():
                print(f"  {schluessel:12s} {inhalt}")
        except (json.JSONDecodeError, AttributeError):
            print("  " + str(wert)[:300])
        ws.close()
        return

    ws.close()
    print("  keine Antwort auf die Auswertung erhalten")


if __name__ == "__main__":
    main()
