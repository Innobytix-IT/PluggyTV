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

### `box-ssh.sh`

Erreicht die Box, egal ob sie gerade am Kabel oder nur am WLAN hängt.

```bash
werkzeuge/box-ssh.sh                 # Sitzung öffnen
werkzeuge/box-ssh.sh 'ip route'      # einen Befehl ausführen
werkzeuge/box-ssh.sh --adresse       # nur sagen, welcher Weg gerade trägt
```

Die Box hat **zwei Adressen**, eine je Anschluss. Zieht man das LAN-Kabel,
verschwindet die erste — die Box läuft weiter und ist über die zweite
erreichbar, aber jedes Werkzeug, in dem die erste fest steht, hält sie für
tot. Am 22.10.2026 hat mich genau das dazu gebracht, eine Box für
ausgeschaltet zu erklären, die seit neun Stunden lief. Siehe `box/README.md`,
Abschnitt „Kabel ziehen: warum das WLAN nicht übernahm".

Für `scp` und anderes, das keinen Umweg verträgt:

```bash
ZIEL=$(werkzeuge/box-ssh.sh --adresse) || exit 1
scp datei root@"$ZIEL":/pfad
```

**Auf mDNS ist dabei kein Verlass.** `pluggytv.local` löste auf dem
Windows-Rechner beim ersten Versuch auf und beim zweiten nicht mehr —
deshalb stehen im Skript Adressen und kein Name. Andere Wege gibt man über
die Umgebung mit: `PLUGGY_BOX_WEGE="..." werkzeuge/box-ssh.sh 'uptime'`.

In `~/.ssh/config` stehen daneben die beiden Kurznamen `box` (Kabel) und
`boxw` (WLAN) — derselbe Wirt, derselbe Wirtsschlüssel, zwei Anschriften,
beide in `known_hosts`.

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
* `ssh 'chmod +x X && setsid nohup bash X >/dev/null 2>&1 &'` **kehrt nicht
  zurück.** Das `&` bindet an die ganze Liste `chmod && setsid …`, die
  Umleitung dagegen nur an den `setsid`-Befehl — die Hülle darum behält
  `ssh`s Ausgabeleitung, und `ssh` wartet, bis das abgekoppelte Skript
  fertig ist. Gemessen: 41 s für ein Skript, das 40 s läuft; mit `;` statt
  `&&` sind es 1 s. Am 22.10.2026 hat mich das zwei Messungen gekostet, die
  beide erst in der Sekunde begannen, in der der Versuch schon vorbei war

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

### `pin-zeitgeber-probe.sh`

Weist am laufenden Gerät nach, dass **nur der jüngste Druck** auf „PIN am
Fernseher zeigen" die Box wieder schlafen legen darf.

```bash
werkzeuge/pin-zeitgeber-probe.sh     # auf der Box, als root
```

> **Der Fernseher wird dabei minutenlang dunkel.** Die Probe legt die Box
> absichtlich schlafen und wartet zwei volle PIN-Fenster ab, also gut vier
> Minuten. Vorher nachsehen, ob jemand zusieht.

Am 18.12.2026 ging mitten im Koppeln das Bild aus:

```
22:57:21  PIN am Fernseher angefordert (Box war wach)
22:58:56  PIN am Fernseher angefordert (Box war in Ruhe)
23:00:26  PIN-Fenster abgelaufen, niemand hat gekoppelt - zurück in die Ruhe
```

23:00:26 ist 22:57:21 + 185 s — der Zeitgeber des **ersten** Drucks, während
das Fenster des zweiten noch lief. Statt 185 Sekunden blieben 90 zum
Ablesen. Jeder Druck startet seinen eigenen Zeitgeber, die Merkstellen sind
aber allen gemeinsam; ein alter Zeitgeber urteilte nach dem Zustand eines
neueren. Dorthin kommt jeder, der sich vertippt und für eine frische PIN
noch einmal drückt. Seither trägt jeder Druck eine laufende Nummer, die er
seinem Zeitgeber mitgibt — siehe `zurueck()` in `pluggytv/server.py` und die
Prüfungen in `tests/test_ruhe.py`.

Die Probe spielt genau diesen Ablauf nach und besteht nur, wenn der
überholte Zeitgeber `ist ueberholt` ins Protokoll schreibt **und** die Box
wach bleibt. Zwei Entwurfsentscheidungen darin sind es wert, gelesen zu
werden:

* **Fenster und Sperre holt sie beim Server**, aus `seconds` der Antwort
  und aus `retry_in` einer absichtlich abgewiesenen zweiten Anfrage.
  Festverdrahtet würde sie nach einer Änderung von `PIN_KNOPF_FENSTER` zu
  früh nachsehen und „bestanden" melden, ohne dass ein Zeitgeber überhaupt
  fällig war — der gefährlichste Fehlschlag ist der, der grün aussieht.
* **Sie weigert sich, wenn die Box schon in Ruhe ist.** Dann hat jemand den
  Fernseher mit Absicht ausgeschaltet, und die Probe macht ihn am Ende
  wieder an — diese Entscheidung gehört ihr nicht. Beim Abbruch mit Strg-C
  holt sie das Bild ebenfalls zurück.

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

---

## Senderlisten

### `m3u8-listen-generator.py` + `LiveTVCrawlerListe.txt`

Holt jede Seite aus einer Linkliste und zieht die dort eingebettete
`.m3u8`-Adresse heraus. Das Ergebnis ist eine fertige M3U, die als
`privat.m3u` ins Datenverzeichnis gelegt werden kann.

```bash
cd werkzeuge && python m3u8-listen-generator.py
```

Eine tkinter-Oberfläche, kein Kommandozeilenwerkzeug: Adressen hineinkopieren
oder über „Laden" aus `LiveTVCrawlerListe.txt` holen, Gruppennamen vergeben,
starten. Gesucht wird mit einem einzigen Ausdruck über den Quelltext:

```python
r'(https?://[^"\'\s<>]+\.m3u8(?:\?[^"\'\s<>]*)?)'
```

**Falle:** Die Ausgabedatei steht als `os.path.abspath("Senderliste.txt")`
im Feld, also relativ zum **Startverzeichnis**. Wer das Werkzeug aus einem
anderen Ordner aufruft, schreibt das Ergebnis dorthin und sucht es danach.

**Haltbarkeit.** Die Adressen der privaten Sender wechseln laufend. In der
`privat.m3u` vom 22.10.2026 stand `…/rtltt/…`, in der `privat.json` vom
3.11. `…/rtlt1/…`; am 16.11. lieferten beide 404, und die Meldung „RTL nicht
aufloesbar" stand zu dem Zeitpunkt 25-mal im Protokoll. Am selben Tag alle
17 Adressen frisch angefragt: 15 trugen noch, RTL und BILD TV nicht. Diese
Quellen sind keine offiziellen Angebote der Sender — daher das Rotieren.
Wer einen dieser Sender dauerhaft will, nimmt den Tuner; die Kabelsuche
steht in `pluggytv/dvb.py`.

Die beiden letzten Zeilen der Linkliste sind die Ausnahme: `bibeltv.de`
und `weltderwunder.de` sind offizielle Livestreams und halten.

Herkunft: vom Anwender geschrieben und am 24.10.2026 in vier Fassungen
durchgesehen. Lag bis zum 16.11.2026 unter `tests/` — dort stand es nur,
weil es beim Durchsehen dort gelandet war, geprüft wird damit nichts.
