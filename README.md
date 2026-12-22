# PluggyTV

Fernsteuerung für den PC über den Handy-Browser: Bildschirm ansehen, Maus und
Tastatur bedienen, Fernsehsender umschalten. Nachfolger von
*Projekt Surface Fernbedienung* (Versionen 1 bis 9).

Läuft auf **Windows, macOS und Linux**. Am Handy genügt der Browser, es muss
nichts installiert werden.

> **Eine eigene Box bauen?** [box/NEUE-BOX.md](box/NEUE-BOX.md) führt von
> leerer Hardware zu einer laufenden Box: Debian ohne Desktop, BIOS,
> `box/einrichten.sh`, und was das Skript bewusst nicht tut. Was auf einer
> solchen Box liegt und warum, steht in [box/README.md](box/README.md).

---

> **Du hast eine fertige Box bekommen?** Dann ist
> [ANLEITUNG.md](ANLEITUNG.md) das Richtige: anschließen, Handy
> verbinden, fernsehen. Diese Seite hier beschreibt das Projekt.

## Schnellstart

**Windows**

```bash
start.bat
```

**macOS und Linux**

```bash
./start.sh
```

Beim ersten Aufruf wird die virtuelle Umgebung eingerichtet. Danach zeigt die
Konsole Adresse, PIN und einen QR-Code — den mit der Handy-Kamera abfotografieren,
PIN eingeben, fertig.

Ohne Startskript:

```bash
python -m pluggytv
```

Beenden mit Strg+C im Konsolenfenster. Laeuft es im Hintergrund oder gleich
mehrfach:

```bash
stop.bat
```

Das Skript filtert bewusst auf Prozessname **und** Modulaufruf. Ein Filter auf
"alles, dessen Kommandozeile pluggytv enthaelt" trifft naemlich auch die
Konsole, in der man gerade danach sucht - und beendet sich selbst mit.

### Nachsehen, ob alles stimmt

```bash
python -m pluggytv check
```

Geht durch, was PluggyTV braucht, und nennt bei jedem Punkt die gemessene
Zahl statt nur "in Ordnung": welches Aufnahmeverfahren greift und wie lange es
je Bild braucht, ob Eingabeereignisse angenommen werden, wie viele Sender tot
sind, ob ein Autostart eingerichtet ist und ob noch Altlasten herumliegen.

Gedacht vor allem fuer die Inbetriebnahme auf einem neuen Geraet. Auf dem
Surface an der Wand ist kein Konsolenfenster offen — ohne so einen Befehl
bleibt bei einem Problem nur Raten.

Zwei Dinge zum Lesen der Ausgabe: Laeuft bereits eine Instanz, teilen sich
beide die Aufnahmequelle und die Zeiten fallen hoeher aus — der Bericht sagt
das dazu. Und gemessen wird immer der Median aus mehreren Durchlaeufen, weil
der erste Zugriff regelmaessig ein Ausreisser ist (beim ersten Kodieren laedt
Pillow den JPEG-Teil nach: 19 statt 3 Millisekunden).

### Aufrufoptionen

| Option | Bedeutung |
|---|---|
| `--port 5000` | Anderer Port |
| `--host 127.0.0.1` | Nur lokal erreichbar statt im ganzen LAN |
| `--new-pin` | Neue zufällige PIN erzeugen und speichern |
| `--pin 1234` | PIN nur für diesen Start |
| `--backend mss` | Aufnahmeverfahren erzwingen (`auto`, `dxgi`, `mss`) |
| `--no-qr` | Keinen QR-Code anzeigen |
| `--no-button` | Ohne schwebenden Umschaltknopf starten |
| `-v` | Ausführliche Meldungen |

---

## Automatisch beim Hochfahren starten

Auf dem Surface an der Wand soll die Fernbedienung nach jedem Start von selbst
bereitstehen. Dafür gibt es einen eigenen Befehl:

```bash
python -m pluggytv autostart install
```

Prüfen und wieder entfernen:

```bash
python -m pluggytv autostart status
```

```bash
python -m pluggytv autostart uninstall
```

**Windows** legt einen Eintrag in der Aufgabenplanung an, ausgelöst 20 Sekunden
nach der Anmeldung. Die Verzögerung ist nötig, weil das Netzwerk sonst noch
nicht steht und der Dienst keine brauchbare LAN-Adresse findet.

Zwei Dinge, die dabei auffielen und im Code berücksichtigt sind:

- `schtasks /Create` scheitert auf einem normalen Konto mit „Zugriff
  verweigert" — auch mit `/RU` auf den eigenen Benutzer. PowerShells
  `Register-ScheduledTask` mit einem interaktiven Prinzipal kommt dagegen ohne
  Administratorrechte aus. Falls auch das fehlschlägt, weicht der Installer
  auf den Registry-Run-Schlüssel aus.
- Gestartet wird mit `pythonw.exe`, damit kein Konsolenfenster neben dem
  Fernseher steht. Dann ist unter Windows aber `sys.stdout` gleich `None`, und
  jedes `print()` würde das Programm sofort beenden. Alle Ausgaben prüfen das
  und weichen ins Protokoll aus.

**Linux** bekommt einen systemd-Nutzerdienst, **macOS** einen LaunchAgent.
Beide bewusst im Benutzerkontext, nicht als Systemdienst: das Programm braucht
die grafische Sitzung des angemeldeten Benutzers.

### Wenn schon eine ältere Fassung startet

`autostart install` und `autostart status` suchen zusätzlich nach
Autostart-Einträgen früherer Fassungen und melden, was sie finden. Das ist
kein Beiwerk: Läuft die alte Fassung weiter, belegt sie Port 5000, und die
neue bleibt mit einer Fehlermeldung stehen. In dem Fall den alten Eintrag in
der Aufgabenplanung deaktivieren.

Bleibt der Start trotzdem aus, steht der Grund in `pluggytv.log` neben dem
Programm — beim Start ohne Konsole ist das die einzige Spur.

---

## Der Umschaltknopf am Bildschirm

Oben **links** liegt ein kleiner Knopf im Vordergrund, wie im Vorgängerprojekt
(`Zusatzscripte\Scripts\Floating_Button.ps1`). Ein Tipp schaltet zwischen
Fernsehmodus (Surface-Display aus, nur der Fernseher) und Normalbetrieb um.

Links, weil im TV-Portal rechts die Senderliste sitzt — eine 320 Pixel breite
Leiste. Ein Knopf oben rechts läge mitten darauf. Ändern lässt sich das über
`ui.button_position` in der `config.json`: `top-left`, `top-right`,
`bottom-left` oder `bottom-right`.

**Warum die Ecke keine Geschmacksfrage ist.** Im Fernsehmodus wird das
Surface-Display abgeschaltet, damit das helle Rechteck neben dem Fernsehbild
nicht stört. Der Touchscreen bleibt dabei aktiv, und Windows bildet seine
Berührungen auf den verbleibenden Desktop ab — also auf den Fernseher. Man
kann deshalb auf das dunkle, scheinbar tote Glas tippen und trifft trotzdem
den Knopf. Man sieht ihn nicht, man weiß nur, wo er ist.

Daraus folgt eine harte Anforderung: Der Knopf muss nach dem Umschalten in
**derselben Ecke** liegen. Schaltet das Surface-Display ab, schrumpft der
Desktop — aus 3840 Pixeln Breite werden 1920. Ein Fenster auf einer fest
ausgerechneten Koordinate klebt dann mitten im Bild, und der blinde Tipp geht
ins Leere. PluggyTV merkt sich die Position deshalb als *Anteil* der
Bildschirmfläche und setzt sie nach jeder Änderung neu.

Im Fernsehmodus wird der Knopf außerdem blass (Deckkraft 0,30 statt 0,85) —
dort liegt er ja auf dem Fernsehbild, und getippt wird ohnehin blind.

Verschieben geht ebenfalls: mit dem Finger an eine andere Stelle ziehen, die
neue Position wird genauso als Anteil gemerkt.

Was gegenüber der PowerShell-Fassung anders ist:

| | vorher | jetzt |
|---|---|---|
| Prozesse | jeder Tipp startete eine neue PowerShell | ein Prozess |
| Zustand | Datei unter `%TEMP%` | im Programm |
| Beschriftung | immer „TV" | zeigt, was der Tipp bewirkt |
| Vom Handy | nicht möglich | derselbe Knopf im Reiter 📺 |

**Der Fehler, der jetzt behoben ist.** Die automatische Rückschaltung, wenn der
Fernseher ausgeht, funktionierte im Vorgänger nie. Im mitgeschriebenen
Protokoll steht warum:

```
00:53:32  Display auf EXTERNAL geschaltet
00:53:33  POLLING: Gefundene Monitore = 1
00:53:33  ERKENNUNG: Nur noch ein Monitor erkannt. Schalte zurück.
00:53:34  Display auf CLONE geschaltet
```

Die Umschaltung sprang also jede Sekunde von selbst zurück. Nach `/external`
meldet Windows genau einen Monitor — das ist der *erwartete* Zustand, nicht
„Fernseher weg". Verglichen wurde aber gegen die feste Zahl 1.

Jetzt werden **Namen von Anschlüssen** verglichen, nicht deren Anzahl, und der
Vergleichswert wird erst nach dem Umschalten aufgenommen. Zurückgeschaltet
wird nur, wenn genau der Ausgang fehlt, der vorher da war.

Zusätzlich merkt sich das Programm, **wie** die Bildschirme vorher eingerichtet
waren, und stellt genau das wieder her. Ein fest eingestelltes „dupliziert"
würde sonst jede erweiterte Anordnung beim Zurückschalten zerstören.

Abschalten lässt sich der Knopf mit `--no-button` oder in der `config.json`
unter `ui.floating_button`.

---

## Bedienung

Fünf beschriftete Reiter am unteren Bildrand, dazu das Menü:

| Reiter | Inhalt |
|---|---|
| 📺 **TV** | Lautstärke, Ton aus, Untertitel, Play/Pause, ⏪ 30 s / Live / 30 s ⏩, **Sender +/−**, Steuerkreuz, Vollbild, **Info** — und **Apps**, **Programm**, **Aufnahmen** |
| 👆 **Maus** | Touchpad, Maustasten, häufige Tastenkombinationen, **Kiosk / ESC / Win** |
| ⌨ **Text** | Texteingabe **mit Umlauten**, Sondertasten, Zwischenablage |
| 📡 **Sender** | Senderliste mit Suche und Favoriten; die Werkzeuge hinter dem ⋯ |
| ⚙ **Optionen** | Bildübertragung, Zeitversetzung, WLAN |
| ☰ **Mehr** | Ton aufs Handy, Anzeige umschalten, Handy verbinden, PC sperren, Task-Manager, Abmelden — und ganz unten **Box neu starten** / **Box herunterfahren** |

> **Seit dem 22.12.2026 tragen die Reiter ein Wort.** Vorher standen dort nur
> Symbole, und was hinter dem Finger oder der Antenne steckte, musste man
> ausprobieren. Zugleich wurde entmischt: Der TV-Reiter zeigt Fernsehen, die
> PC-Tasten stehen bei der Maus, und was man jedes Mal neu setzt, liegt im
> Menü.

**Touchpad:** ein Finger bewegt, zwei Finger scrollen, Tippen klickt, langes
Drücken ist ein Rechtsklick, Doppeltippen-und-halten zieht.

**Ins Bild tippen:** Der Mauszeiger springt genau dorthin und klickt. Im
Vorgängerprojekt löste ein Tippen aufs Bild pauschal die Taste `f` aus.

**Vollbild** (Reiter 📺 und 📡) blendet im Portal die Senderliste aus, das Bild
bekommt die volle Breite — bei 1440 Pixeln Fensterbreite sind das 400 Pixel
mehr. Nochmal drücken holt sie zurück.

**Video aus** (Reiter ⚙) schaltet die Bildübertragung ab. Die Tasten
funktionieren weiter — spart Akku und Funk, wenn man ohnehin auf den Fernseher
schaut.

**Ton aufs Handy** (Menü ☰) macht das Gegenstück: Der Systemton des Geräts geht
ans Handy — alles, was aus dem HDMI-Ausgang kommt, also Fernsehportal, Antenne,
Mediathek, abgespielte Aufnahme und Fremd-App gleichermaßen. Gedacht für den
Balkon oder den Grill, wo man das Bild über die Fernbedienung zwar sieht, aber
nichts hört.

Er wird **nie gespeichert** und muss jedes Mal neu gesetzt werden. Das ist kein
Mangel, sondern die Lösung eines Problems: Browser lassen Ton nur nach einer
Berührung anlaufen, und der Tipp auf die Zeile **ist** diese Berührung. Deshalb
läuft der Ton sofort, ohne einen zweiten Knopf.

Genau deshalb steht er im Menü und nicht in den Optionen: Was man jedes Mal neu
antippt, gehört näher an die Hand. Das ☰ ist aus jedem Reiter einen Griff
entfernt.

Welches Format übertragen wird, entscheidet der Browser selbst — Opus, wo er
es kann, AAC auf iOS Safari. Auf der Box kostet das 6 bis 8 % eines Kerns,
unabhängig von der Bitrate; mehr als zwei Zuhörer gleichzeitig nimmt sie
nicht an.

Abgegriffen wird über **PulseAudio**, also unter Linux. Die Zeile ist überall
sichtbar, aber wo keine Mithörquelle zu finden ist, bleibt sie aus und meldet
den Grund, statt stumm zu bleiben.

---

## Fernsehportal

Im Browser des Fernsehgeräts `http://<adresse>/tv` öffnen. Die Seite meldet
sich beim Server an; danach schaltet das Handy im Reiter 📡 direkt um.

> **Was „das Gerät an der Wand" ist, hat sich geändert.** Dieser Abschnitt
> spricht teilweise noch vom Surface. Im Betrieb ist es seit Herbst 2026 eine
> eigene Box (FUTRO S920 mit Debian 12), die den Fernseher über HDMI treibt
> und den Browser im Kioskbetrieb startet. Für die Bedienung macht das keinen
> Unterschied — die Maße und die vier Bedienwege gelten unverändert.

Bedienbar ist das Portal auf vier Wegen, und alle vier müssen funktionieren:
vom Handy, mit Tastatur am Gerät (Pfeiltasten und Enter, Leertaste, `f`, `m`,
`s`), über die **eingebauten Videobedienelemente** unten im Bild, und **direkt
mit dem Finger**, wo der Bildschirm das hergibt. Der letzte
Fall bestimmt die Maße: Senderzeilen sind 64 Pixel hoch, Werkzeugtasten 56,
das Suchfeld 52.


### Sendersuchlauf

Ein Frequenzsuchlauf wie beim Kabelfernsehen ergibt bei IPTV keinen Sinn — es
gibt kein Frequenzband. Sinnvoll sind zwei andere Dinge, beide über 🔄 **Prüfen**
und 📥 **Import** erreichbar:

**Prüflauf.** Geht alle Sender parallel durch, holt den Anfang jeder Playlist
und stellt fest, ob sie gültig ist und welche Auflösungen sie anbietet.
Gemessen: 40 Sender in 0,9 Sekunden. Tote Sender werden durchgestrichen und mit
Grund versehen (`HTTP 403`, `getaddrinfo failed` und so weiter).

Das ist bei IPTV das eigentliche Problem: URLs veralten ständig. Beim ersten
Lauf über die übernommene Liste waren vier von vierzig tot — zwei WDR-Einträge,
deren Server gar nicht mehr existiert, sowie WDR Köln (403) und
SCHLAGER DELUXE (404).

Der Prüflauf läuft **im Server**, nicht im Browser: fremde CDN-Adressen darf
eine Webseite wegen der Herkunftsregeln nicht abfragen, Python schon.

**Import.** Nimmt beides an: die Adresse einer **Senderliste** (M3U) oder die
Adresse eines **einzelnen Streams**. Was davon vorliegt, wird am Inhalt
erkannt — eine Senderliste führt Einträge mit `#EXTINF` und vollständigen
Adressen, ein Stream enthält stattdessen Spurangaben. Sender, die es dem Namen
nach schon gibt, werden übersprungen.

Der einzelne Stream war anfangs nicht vorgesehen, und das war ein Fehler: Wer
einen Sender hinzufügen will, hat genau dessen Adresse zur Hand, keine
Playlist. Vorher meldete der Import in dem Fall kommentarlos „0 gefunden".

Ein `404` beim Laden liegt fast immer am Dateinamen am Ende der Adresse — sehr
oft heißt er `index.m3u8` oder `master.m3u8`. Die Meldung sagt das jetzt.

### Ordnung in der Senderliste

Favoriten, Reihenfolge und Ausblenden liegen **im Server**, nicht im Browser.
Nur so zeigen Handy und Portal dieselbe Ordnung; vorher hing das am jeweiligen
Gerät und wich voneinander ab.

- ★ macht einen Sender zum Favoriten, er rückt in eine eigene Gruppe nach oben
- 👁 blendet ihn aus; 👁 **Alle** in der Werkzeugleiste zeigt die Ausgeblendeten
- Gruppen lassen sich antippen und zuklappen
- Tote Sender sind am Handy standardmäßig ausgeblendet

**Senderlogos gibt es bewusst nicht.** Ein Senderlogo ist die eingetragene
Marke des Senders; eine Box, die verkauft wird, kann fremde Marken nicht
einfach mitliefern — und eine Lizenz wie die GPLv3, die jedem das
Weiterverbreiten erlaubt, kann für sie gar nicht gelten. Ausgeliefert wird
deshalb nur, was dem Projekt gehört. Wer in seiner eigenen Wohnung Logos
möchte, trägt sie in seine eigene `channels.json` ein. Die Begründung steht
ausführlich in der [ROADMAP](ROADMAP.md).

### Wo die Senderliste liegt

Beim ersten Start wird `channels.json` **neben der `config.json`** angelegt,
vorbelegt aus der mitgelieferten Fassung. Getrennte Dateien, damit ein
Programmupdate eigene Sender, Favoriten und Reihenfolge nicht überschreibt.

Die 40 mitgelieferten Sender stammen aus `LiveTV.html` bis `LiveTV6.html` des
Vorgängerprojekts, zusammengeführt (drei kamen nur in älteren Fassungen vor).

### Es läuft immer sofort ein Sender

Nach dem Öffnen startet das Portal von selbst — bevorzugt den zuletzt
gesehenen Sender, beim allerersten Mal den ersten der Liste. Tote Sender
werden dabei übersprungen. Eine Startseite sieht man nur, wenn die Liste leer
ist.

### Programmübersicht über vier Tage

Die Programmtaste öffnet den Zeitstrahl: Sender untereinander, Zeit nach
rechts, ein Strich für den Augenblick. Am oberen Rand stehen **Datums-Reiter**
— *Heute*, *Morgen*, *Übermorgen* und so weiter, so weit die Programmdaten
der eigenen Sender reichen. Wie viele es sind, entscheidet der Server: der
Tag, den noch mindestens die Hälfte der Sender trägt. Zur Zeit sind das vier.

Mit der Fernbedienung: **Hoch** aus der obersten Zeile springt in die
Reiterleiste, **Links/Rechts** blättert dort den Tag, **Runter** oder **OK**
führt zurück ins Raster. Mit `+` und `−` lässt sich der Maßstab verstellen.

### Erinnerungen an Sendungen

Im Sendungsfenster stehen zwei Knöpfe: **🔔 Erinnern** und **🔔 Erinnern und
umschalten**. Fünf Minuten vor Beginn erscheint oben rechts eine Einblendung
— und wenn die Box umschalten wird, sagt sie es vorher an.

Gezählt wird im Server, nicht in der Seite: Die Portalseite lädt sich selbst
neu, sobald eine Oberflächendatei wechselt, und würde dabei jeden Zeitgeber
verlieren. Die Liste liegt neben der `config.json` und übersteht einen
Neustart.

Zwei Regeln, die man kennen sollte:

- **Zu einem Augenblick schaltet höchstens eine Erinnerung um**, und zwar die
  zuerst vorgemerkte. Wer eine zweite auf dieselbe Zeit legt, bekommt sie
  trotzdem — aber nur als Erinnerung, mit dem Grund dazu.
- **Nach zehn Minuten wird nichts mehr nachgeholt.** Stand die Box die Nacht
  aus, schaltet sie morgens nicht auf den Spielfilm von gestern Abend um.

### Zeitversetzung

In den Einstellungen abschaltbar, ab Werk aus. Eingeschaltet hält die Box den
laufenden Sender vor, und ⏪ springt 30 Sekunden zurück.

Das Bild kommt dabei weiter unmittelbar vom Sendernetz; die Box schreibt nur
nebenher mit und übernimmt erst, wenn wirklich zurückgesprungen wird. Der
Senderwechsel bleibt dadurch so schnell wie ohne.

**33 Sender brauchen den Schalter gar nicht** — die ARD-Anstalten, ARTE und
DW halten ihre letzten zwei Stunden selbst vor. Dort springt ⏪ direkt in der
Quelle zurück, ohne Umweg über die Box.

### Wie groß das Bild ist

Beim Start jeder Wiedergabe steht vier Sekunden lang in der Ecke, was gerade
läuft — zum Beispiel **„Full HD · 1920×1080"**. Das gilt für alles: IPTV,
Antennenfernsehen, Mediathek und abgespielte Aufnahme. Eingestuft wird nach
dem größeren der beiden Maße, also ist ein 2560×1080-Bild 2K, obwohl seine
Höhe nur für HD reicht.

**Nach zwei Minuten wird noch einmal nachgesehen.** Das ist kein Beiwerk,
sondern nötig: In einer HLS-Playlist steht nicht eine Auflösung, sondern eine
Leiter von 480×270 bis 1920×1080. Der Abspieler fängt mit einer Schätzung an
und klettert, sobald er die Leitung einschätzen kann. Die erste Angabe ist
deshalb eine Momentaufnahme der ersten Sekunden. Hat sich die Stufe inzwischen
geändert, meldet sich die Box noch einmal mit „jetzt: …"; ist es dieselbe
geblieben, bleibt es still.

Daher kommt es auch, dass ein Sender als HD erscheint, der nur SD ausstrahlt —
zu Beginn ist die Schätzung schlicht optimistisch.

### Die Box abschalten

Im Menü ☰ ganz unten stehen **Box neu starten** und **Box herunterfahren**.
Beide fragen zurück — und die Rückfrage zählt nach, was dabei ausfiele:

> **1 Aufnahme läuft gerade und 3 Aufnahmen sind vorgemerkt.** Diese
> Aufnahmen können dann nicht starten:
>
> | | |
> |---|---|
> | **läuft** | heute journal — Aufnahme · ZDF |
> | **20:15** | Tatort: Der schwarze Troll — Aufnahme · Das Erste |
> | **Mi 09:30** | Die Sendung mit der Maus — Aufnahme · WDR |
>
> Das Nächste wäre um 20:15 Uhr.

Jede Aufnahme steht **beim Namen** da, mit Sender und Uhrzeit — „2 Aufnahmen
sind vorgemerkt" wiegt leichter als „Tatort, heute 20:15". Die laufende
kommt zuerst und rot: Sie bricht sofort ab. Ab der sechsten Zeile steht
„und 3 weitere", damit die Knöpfe im Bild bleiben.

Steht nichts an, bleibt der Kasten leer und die Frage allein. Ein immer
gleicher Hinweis wird nach dem dritten Mal weggeklickt; dieser sagt nur
etwas, wenn es etwas zu sagen gibt. Erinnerungen von gestern zählen nicht
mit — die sind vorbei, nicht gefährdet. Stehen auch Erinnerungen an, heißt
die Überschrift „Das fällt dann aus" statt „Diese Aufnahmen" — eine
Erinnerung ist keine Aufnahme.

Unter Linux läuft das über `systemctl`, unter Windows und macOS über
`shutdown`; letztere beiden sind hinterlegt, aber nicht erprobt. Ohne
ausdrückliche Zusage geschieht nichts: Das Öffnen der Rückfrage fragt nur
nach dem Stand, erst der zweite Druck schaltet ab.

### Wenn das Bild schwarz bleibt

Browser lassen Ton erst zu, wenn jemand die Seite einmal berührt hat. Beim
Portal ist das nicht gegeben: Es öffnet sich beim Hochfahren von selbst und
nimmt den zuletzt gesehenen Sender wieder auf, ohne Zutun. Wird die Wiedergabe
abgelehnt, versucht PluggyTV es stumm weiter und blendet groß
**„Antippen zum Starten"** ein. Ein Tipp aufs Bild schaltet den Ton frei.

Wer das ganz vermeiden will, startet den Browser mit
`--autoplay-policy=no-user-gesture-required`.

**Auf der Box ist genau das eingerichtet.** Sie startet Chrome mit `--kiosk`
und diesem Schalter; die Seite spielt dort mit Ton an, und „Antippen zum
Starten" erscheint gar nicht erst. Der Abfangweg bleibt für jede andere
Aufstellung trotzdem nötig.


Die Notstummschaltung hält **nur so lange wie nötig**. Beim nächsten
Senderwechsel wird wieder mit Ton versucht. Ein bewusst stumm geschalteter
Player bleibt dagegen stumm — auch über Senderwechsel und Neuladen hinweg. Der
Unterschied zwischen „der Browser hat uns stummgeschaltet" und „der Anwender
wollte es so" wird getrennt geführt; ohne das blieb nach einer einzigen
abgelehnten Wiedergabe alles Weitere tonlos, ohne jeden Hinweis.

---

## Fremd-Apps

Nicht alles liegt als offener Stream vor. kabel eins, SAT.1 Gold, sixx und
ProSieben veröffentlichen keine HLS-Adressen; ihr freies Live-Programm läuft
über Joyn. Dafür gibt es die Fremd-Apps: Einträge, die am Fernseher ein
eigenes Browserfenster im Kioskbetrieb öffnen. Bedient werden sie mit der
Fernbedienung wie jedes andere Programm — Steuerkreuz, OK, ESC, Maus und
Tastatur gehen als echte Eingaben ans Betriebssystem.

Ab Werk sind **sieben** eingetragen:

| Dienst | Konto nötig |
|---|---|
| Joyn | nein (für das freie Live-Programm) |
| ARD Mediathek | nein |
| ZDF Mediathek | nein |
| waipu.tv | ja |
| Netflix | ja |
| Disney+ | ja |
| Prime Video | ja |

Die Liste steht in der `config.json` und lässt sich ändern: Ein weiterer
Dienst ist ein Eintrag, kein Umbau am Bedienfeld.

**Die Box bringt kein Konto mit und soll auch keines mitbringen.** Wer eines
hat, meldet sich einmal am Fernseher an; wer keines hat, sieht einen Eintrag,
der nach Anmeldung fragt. Genau so halten es Fernseher auch.

> **„Fire TV" gibt es bewusst nicht.** Das ist Amazons Gerät und
> Betriebssystem, keine Webseite. Was man davon im Browser bekommt, ist Prime
> Video — und das steht in der Liste.

### Kopierschutz und Auflösung

Die Box kann **Widevine L3**, reine Software. Das reicht für die Wiedergabe,
aber die Anbieter begrenzen daraufhin die Auflösung, jeder anders. Nach ihren
eigenen Angaben: Netflix bis Full HD in Chrome unter Linux, Disney+ 720p in
jedem Rechnerbrowser, Prime Video unter Linux nur SD. Nachgemessen ist das
nicht — dafür braucht es ein Konto.

Hardware-gestützten Kopierschutz (Widevine L1, PlayReady) gibt es auf der Box
nicht. Wer 4K von einem Bezahldienst erwartet, bekommt es dort nicht.

### Die Bildgröße steht auch dort im Bild

Die Fremd-Apps laufen in einem eigenen Chrome-Fenster mit eigenem Profil; die
Einblendung des Portals erreicht sie nicht. Dafür gibt es eine kleine eigene
**Chrome-Erweiterung**, die beim Start einer Wiedergabe dasselbe meldet.

Sie wird beim Einrichten **auf der Box selbst** gepackt und über die
Chrome-Richtlinie installiert. Damit liegt der private Signierschlüssel nie in
einem öffentlichen Repository — jede Box hat ihren eigenen, und die Kennung
der Erweiterung unterscheidet sich deshalb von Gerät zu Gerät.

Der naheliegende Weg `--load-extension` trägt nicht: Google hat den Schalter
ab Chrome 137 aus den eigenen Builds entfernt, und er wird seitdem
stillschweigend ignoriert.

---

## Sicherheit

Das Vorgängerprojekt hatte keinen Zugriffsschutz. Wer im selben WLAN war,
konnte den Bildschirm mitlesen und den Rechner übernehmen. Besonders unangenehm:
Alle Befehle liefen über GET, eine beliebige Webseite im Handy-Browser konnte
also per `<img src="http://192.168.1.50:5000/cmd?k=win">` Tasten auslösen.

**Am Geraet selbst ist keine PIN noetig.** Zugriffe von 127.0.0.1 laufen ohne
Anmeldung durch. Der Schutz richtet sich gegen andere Geraete im WLAN; wer
direkt vor dem Rechner sitzt, hat ohnehin Tastatur und Maus. Und praktisch
gesehen: das Surface oeffnet das Portal beim Hochfahren von selbst - ohne
diese Ausnahme stuende auf dem Fernseher eine PIN-Maske statt Fernsehen.
Abschalten laesst sich das mit `security.trust_local: false`.

Die Ausnahme greift bewusst **nicht**, wenn `trust_proxy` eingeschaltet ist:
hinter einem Reverse Proxy ist die Absenderadresse immer die des Proxys, also
127.0.0.1 - die Ausnahme wuerde damit fuer jeden aus dem Internet gelten.

Fuer alles aus dem Netz stehen vier Schichten:

1. **PIN**, beim ersten Start zufällig erzeugt
2. **Sitzungscookie** mit `HttpOnly` und `SameSite=Strict` — der Browser
   schickt es bei Anfragen von fremden Seiten gar nicht erst mit
3. **Alle Befehle über POST oder WebSocket** — ein `img`-Tag kann kein POST
4. **Herkunftsprüfung** für WebSocket und Formulare

Dazu eine Sperre nach fünf Fehlversuchen.

**Was das nicht leistet:** Die Verbindung ist unverschlüsseltes HTTP. Im
heimischen WLAN ist das vertretbar, in einem fremden Netz nicht. Wer den Dienst
über das Internet erreichbar machen will, stellt einen Reverse Proxy mit HTTPS
davor und setzt `trust_proxy` in der `config.json`.

---

## Einstellungen

`config.json` legt sich beim ersten Start neben dem Programm an.

```json
{
  "server":   { "host": "0.0.0.0", "port": 5000 },
  "security": { "pin": "482913", "session_hours": 12,
                "max_failed_attempts": 5, "lockout_seconds": 300,
                "trust_proxy": false },
  "capture":  { "fps": 15, "quality": 65, "max_width": 1280,
                "monitor": 1, "show_cursor": true, "idle_fps": 2,
                "backend": "auto" },
  "display":  { "tv_mode": "external", "normal_mode": "clone",
                "auto_return": true },
  "ui":       { "floating_button": true, "button_position": "top-left",
                "button_x": -1, "button_y": -1 }
}
```

**Das ist nicht alles.** Drei weitere Abschnitte legen sich genauso an und
sind oben an ihrer Stelle beschrieben: `apps` (die sieben Fremd-Dienste),
`recording` (Ordner, Vor- und Nachlauf) und `zeitversetzung`. Sie stehen hier
nicht, weil sie länger sind als der Rest zusammen.

`display.normal_mode` ist nur der Ausgangswert. Sobald einmal umgeschaltet
wurde, merkt sich das Programm die tatsächlich vorgefundene Anordnung und
kehrt zu dieser zurück.

`monitor`: `0` sind alle Monitore nebeneinander, ab `1` die einzelnen.

Ein Hinweis zu `max_width`: Verkleinern um einen **ganzzahligen** Faktor ist in
Pillow um ein Vielfaches billiger. Bei einem 1920 Pixel breiten Schirm kostet
`1920 → 960` nur 1,7 ms, `1920 → 1280` dagegen 8,4 ms. PluggyTV wählt
deshalb automatisch den Ganzzahlfaktor, wenn das Ergebnis nicht mehr als 30 %
unter der eingestellten Breite liegt.

---

## Was gegenüber dem Vorgänger anders ist

### Struktur

Aus 17 nebeneinanderliegenden Dateikopien — `surface_remote.py` bis
`surface_remote7.py`, `SurfaceFernbedienungMAX.py`, `Test/Test2.py` und so
weiter — ist ein Projekt geworden. Die Oberfläche steckt nicht mehr als
200-Zeilen-Zeichenkette mitten im Python-Code; genau das hatte jede Änderung
zu einer neuen Dateikopie gemacht.

```
pluggytv/
├── __main__.py     Start, Konsolenausgabe, QR-Code, Unterbefehle
├── config.py       Einstellungen laden und speichern
├── security.py     PIN, Sitzungen, Herkunftsprüfung
├── server.py       Flask-Routen und WebSocket
├── capture.py      Aufnahmeschleife für alle Zuschauer
├── grabbers.py     Aufnahme-Backends (mss / DXGI)
├── timing.py       Zeitraster unter Windows
├── tv.py           Portalverbindung und Senderwechsel
├── channels.py     Senderliste, Prueflauf, M3U-Import
├── display.py      Umschaltung Notebook-Bildschirm / Fernseher
├── watcher.py      merkt, wenn der Fernseher ausgeht
├── floating.py     schwebender Umschaltknopf
├── autostart.py    Start beim Hochfahren einrichten
├── selftest.py     Selbsttest fuer die Inbetriebnahme
├── inputs/         Maus und Tastatur je Plattform
│   ├── base.py     gemeinsame Logik
│   ├── win32.py    Windows über SendInput
│   └── portable.py macOS und Linux über pynput
├── data/           channels.json
└── web/            templates/ und static/
```

### Übertragung

Vorher ein HTTP-Aufruf pro Mausbewegung und ein MJPEG-Strom fürs Bild. Beides
hatte je einen eigenen Fehler:

- Pro Bewegung ein vollständiger Anfrage-Antwort-Wechsel. Deshalb musste die
  Oberfläche auf 40 ms drosseln, sonst staute sich alles.
- MJPEG schiebt Bilder los, ohne zu wissen, ob das Handy hinterherkommt. Ist
  die Leitung langsamer als die Aufnahme, wächst der Rückstand immer weiter —
  das Gefühl von „die Maus reagiert Sekunden zu spät".

Jetzt eine WebSocket-Verbindung für beides, und der Server schickt das nächste
Bild erst, wenn der Client das vorherige bestätigt hat. Bei schlechter
Verbindung kommen weniger Bilder an, aber immer die aktuellsten.

### Aufnahme

| | vorher | jetzt |
|---|---|---|
| Schleife | ohne Bremse, ein Kern am Anschlag | Zielbildrate wird eingehalten |
| Mehrere Geräte | je Client eine eigene Aufnahme | ein Thread für alle |
| Niemand sieht zu | läuft trotzdem weiter | Thread schläft vollständig |
| Verkleinern | erst ab 1920 px, also fast nie | immer, per Ganzzahlfaktor |
| Stehendes Bild | wird trotzdem kodiert | Kodierung entfällt |
| Fehler | `except: pass` → heiße Endlosschleife | protokolliert, mit Pause |

Gemessen auf dem Zielgerät (Intel Iris Xe, 1920×1080):

| Vorgang | mss | DXGI (dxcam) |
|---|---|---|
| Bild aufnehmen, verändert | 26,6 ms | 6,2 ms |
| Bildschirm still, Zeiger bewegt | 26,6 ms | 5,9 ms |
| Bildschirm still, Zeiger still | 26,6 ms | 0,1 ms |

Erreichte Bildraten über die gesamte Kette, gemessen am WebSocket-Client:
Ziel 10/s → 10,9 · Ziel 20/s → 20,8 · Ziel 30/s → 29,9.

### Eingabe

`pyautogui` ist entfallen. Es legte nach jedem Aufruf eine Zwangspause von
0,1 Sekunden ein, konnte keine Umlaute tippen und zog eine ganze Reihe
weiterer Pakete nach. Unter Windows wird jetzt direkt `SendInput` angesprochen,
auf den anderen Plattformen `pynput`.

Nebeneffekt: **Umlaute und Sonderzeichen funktionieren.** Der Weg über
`KEYEVENTF_UNICODE` übergibt das Zeichen selbst statt einer Taste — unabhängig
vom eingestellten Tastaturlayout, bis hin zu Emoji.

### Neu hinzugekommen

Seit dem Umzug auf die Box:

- Antennenempfang (DVB-C und DVB-T2) mit eigenem Sendersuchlauf
- Programmzeitschrift mit Zeitstrahl und Datums-Reitern über vier Tage
- Aufnahme: sofort, bis Sendungsende oder über die Programmübersicht vorgemerkt
- Erinnerungen an Sendungen, auf Wunsch mit selbsttätigem Umschalten
- Zeitversetzung, abschaltbar in den Einstellungen
- Entflechtung je Bild für die Sender, die verwoben senden
- Ruhe: Bildsignal abschalten, ohne den Rechner schlafen zu legen
- Fremd-Apps: sieben Dienste, vom Joyn-Livestream bis Netflix
- Der Systemton der Box geht aufs Handy
- Die Bildgröße steht beim Start vier Sekunden im Bild
- Beschriftete Reiter, und jede Ansicht zeigt nur noch, wozu sie da ist
- Sender +/− und Info auf der Fernbedienung
- Maßstab und Schließen im EPG auch mit den Pfeiltasten erreichbar

Gegenüber dem Vorgängerprojekt:

- Zugriffsschutz mit PIN
- Ins Bild tippen setzt den Mauszeiger genau dorthin
- Monitorauswahl bei mehreren Bildschirmen
- Zwischenablage in beide Richtungen
- Senderliste mit Suche und Favoriten statt Pfeiltasten-Blindflug
- Bildrate, Qualität und Breite zur Laufzeit verstellbar
- Verbindungsanzeige mit Bildrate, Datenrate und Latenz
- Automatisches Wiederverbinden nach dem Standby
- Ziehen per Doppeltippen-und-halten
- QR-Code in der Konsole
- Protokolldatei `pluggytv.log` neben dem Programm

---

## Als .exe bauen (Windows)

```bash
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller pluggytv.spec
```

Ergebnis: `dist/PluggyTV.exe`. Die `config.json` legt sich beim ersten Start
neben der `.exe` an, nicht im Entpackordner.

---

## Voraussetzungen je Plattform

**Windows** — nichts weiter. `dxcam` beschleunigt die Aufnahme deutlich, ist
aber optional.

**macOS** — Systemeinstellungen → Datenschutz & Sicherheit:
*Bedienungshilfen* für Maus und Tastatur, *Bildschirmaufnahme* für das Bild.
Ohne diese Freigaben passiert nichts, ohne dass es eine Fehlermeldung gäbe.

**Linux** — setzt eine **X11**-Sitzung voraus. Unter Wayland ist das Einspeisen
von Eingaben aus Sicherheitsgründen gesperrt. Für die Zwischenablage wird
`xclip` oder `xsel` benötigt.

---

## Stand der Prüfung

**Linux ist die Plattform, auf der PluggyTV im Betrieb läuft.** Gemessen am
19.12.2026 an der Box, die an der Wand hängt:

```
Rechner      FUTRO S920, 2 Kerne, 7603 MB RAM
System       Debian GNU/Linux 12 (bookworm), Kernel 6.1.0-58-amd64
Oberfläche   Xorg auf :0, kein Wayland
Antenne      /dev/dvb/adapter0, Demodulator MN88472
Bildausgang  DisplayPort-0 auf 1920x1080
```

Dort sind im Dauerbetrieb bewiesen: Eingaben über `pynput` (steht bei jedem
Start im Protokoll), Senderwechsel, Aufnahme, Antennenempfang,
Programmzeitschrift, Zeitversetzung, Erinnerungen, der Ton aufs Handy und die
Einblendung der Bildgröße.

**Bei den Fremd-Apps endet der Beweis beim Fenster.** Dass die Einträge
erscheinen, das Kioskfenster aufgeht und die Tasten ankommen, ist geprüft.
Dass in Netflix, Disney+, Prime Video oder waipu.tv wirklich etwas spielt,
nicht — dafür braucht es ein Konto, und die Box bringt keines mit.

**Windows** war der Entwicklungs- und Messplatz; dort sind Bildschirmaufnahme,
Eingaben, Zugriffsschutz und WebSocket-Übertragung durchgemessen.

**macOS ist nie ausgeführt worden.** Offen wären dort die Freigaben unter
Systemeinstellungen → Datenschutz & Sicherheit und die Frage, ob `pynput` die
Medientasten umsetzt.

### Automatische Prüfungen

**53 Prüfdateien**, alle ohne pytest und jede einzeln ausführbar:

```bash
python tests/test_erinnerung.py        # eine einzelne
for f in tests/test_*.py; do python "$f"; done
```

Auf der Box liegen 25 davon, 23 sind dort grün. Die zwei roten sind bekannt
und keine Fehler der Box: `test_geraete.py` braucht Flask, das dem
System-Python fehlt, und `test_stick.py` stolpert über eine Dateisortierung.

Drei Stellen sind bewusst noch unabgedeckt und in der [ROADMAP](ROADMAP.md)
begründet: `display.py`, `inputs/base.py` und der PIN-Teil von `security.py`.

## Lizenz

PluggyTV steht unter der **GNU General Public License, Version 3 oder
spaeter** (GPLv3+). Der volle Text liegt in [LICENSE](LICENSE).

Was das bedeutet: Jeder darf PluggyTV benutzen, untersuchen, veraendern
und weitergeben. Wer eine veraenderte Fassung weitergibt - auch auf
verkaufter Hardware -, gibt den Quelltext dieser Fassung unter denselben
Bedingungen mit weiter. Der Code bleibt also offen, auch wenn jemand
Geraete damit verkauft.

Das ist Absicht und passt zum Vorhaben hinter dem Projekt: Die Software
ist frei, das Geld wird mit Hardware und Betreuung verdient. Niemand soll
PluggyTV still abzweigen und daraus eine geschlossene Box machen koennen -
genau die Abhaengigkeit, gegen die PluggyTV ueberhaupt angetreten ist.

Mitgelieferter fremder Code und seine Lizenz: [NOTICE](NOTICE).
