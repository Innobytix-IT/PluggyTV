# Werkzeuge

Messwerkzeuge und Betriebshelfer, entstanden beim Aufbau der ersten
Fernsehbox am 20.10.2026 (Fujitsu FUTRO S920, Debian 12, X11).

Sie gehören nicht zum ausgelieferten Programm. Sie stehen hier, weil die
Zahlen, die sie liefern, über Entwurfsentscheidungen entschieden haben —
und weil dieselben Messungen wiederkommen werden.

---

## Messen

### `messen.py` + `stat.js`

Liest die Bildstatistik **direkt aus der laufenden Portalseite** über den
Fernwartungszugang von Chromium.

```bash
.venv/bin/python werkzeuge/messen.py 30
```

„Ruckelt" und „läuft flüssig" sind keine Messwerte. Der Browser dagegen
weiß genau, wie viele Bilder er bekommen und wie viele er verworfen hat.
Damit wurde die wichtigste Zahl des Projekts ermittelt:

|  | Vorschau an | Vorschau aus |
|---|---|---|
| verworfene Bilder | 17,1 % | 0,27 % |
| Wiedergabe in 30 s | 25,5 s | 30,0 s |
| Prozessor frei | 0,2 % | 45,6 % |

Voraussetzung: Chromium läuft mit `--remote-debugging-port=9222`, also
gestartet über `box-browser.sh`.

### `dvb-signal.sh`

Klopft alle deutschen DVB-T2-Frequenzen ab und bewertet jede.

```bash
werkzeuge/dvb-signal.sh
```

Ausgegeben wird nicht nur „Lock", sondern **C/N** — daran entscheidet sich
alles. Deutsches DVB-T2 HD fährt 256QAM und braucht etwa 17 bis 20 dB. Ein
Einrasten bei 8 dB sieht nach Erfolg aus und trägt trotzdem keine einzige
Sendertabelle.

Dieses Skript ist der Rohentwurf dessen, was die verkaufte Box ihrem
Besitzer beim Ausrichten der Antenne zeigen sollte. „Keine Sender
gefunden" lässt ihn sonst das Gerät verdächtigen statt die Antenne.

---

## Betrieb auf der Box

### `box-neustart.sh` · `box-browser.sh`

Starten Server und Browser mit den Schaltern, die eine Box braucht und ein
Schreibtisch nicht. **Lesen Sie die Kommentare darin** — sie halten fünf
Fallen fest, in die beim Aufbau jede einzeln getappt wurde:

* `pkill -f <muster>` trifft die eigene SSH-Sitzung mit
* `ss -ltn` sieht keine Sockets in TIME_WAIT, `ss -tan` sieht zu viele
* der Start dauert länger als die Geduld, die man ihm gibt
* nach einem X-Neustart gilt eine neue Berechtigungsdatei
* ohne `--autoplay-policy` wartet der Browser ewig auf ein Antippen
* Debians **Chromium hat kein Widevine** — Joyn zeigt dort nur
  „CODE: GENERIC". Die Box braucht **Google Chrome**
* ohne `--disable-session-crashed-bubble` steht nach jedem harten Beenden
  „Restore pages?" quer über dem Fernsehbild
* `pgrep -f "a\|b"` trifft nichts — dort gelten erweiterte reguläre
  Ausdrücke, die mit `|` trennen

### `frage.py` + `widevine.js`

Wertet beliebiges JavaScript in der laufenden Portalseite aus.

```bash
.venv/bin/python werkzeuge/frage.py werkzeuge/widevine.js
```

`widevine.js` beantwortet die Frage, an der Joyn und Netflix hängen:

```
chrome       True
widevine     True
system       com.widevine.alpha
```

### `pin-zeigen.py` — überholt

Zeigt die Kopplungs-PIN groß auf dem Fernsehbild und blendet sie aus,
sobald ein **neues** Gerät dazugekommen ist.

**Wird im Normalbetrieb nicht mehr gebraucht.** Das Portal übernimmt die
Einblendung inzwischen selbst, nach drei Regeln:

* keine Fernbedienung angelernt → PIN dauerhaft
* angelernt, aber seit dem Einschalten hat sich keine gemeldet → PIN für
  fünf Minuten
* eine meldet sich → sofort weg

Die mittlere Regel ist der Notausgang gegen das Aussperren: Handy
verloren, Box kurz vom Strom nehmen, neu koppeln.

Das Skript bleibt als Nothelfer liegen — etwa wenn die Portalseite selbst
nicht startet.
