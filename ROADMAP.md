# Offene Punkte

Was bewusst zurückgestellt ist, mit dem Stand der Überlegungen. Damit später
niemand — auch nicht ich — dieselbe Frage noch einmal von vorn durchdenken muss.

---

## Lies zuerst: diese Datei kennt die Box noch nicht

**Nachgetragen am 19.12.2026.** Alles unterhalb dieser Stelle ist zwischen dem
22.08. und dem 24.10.2026 geschrieben worden. In diesen zwei Monaten ist das
Produkt ein anderes geworden, und die Datei weiß nichts davon: Sie plant
durchweg ein Gerät **auf dem Surface**. Die Wörter „Futro", „S920" und
„Debian" kommen in ihr nicht ein einziges Mal vor.

Inzwischen läuft das Fernsehen auf einer eigenen Box. Gemessen am
19.12.2026, an dem Gerät, das an der Wand hängt:

```
Rechner      FUTRO S920, 2 Kerne, 7603 MB RAM
System       Debian GNU/Linux 12 (bookworm), Kernel 6.1.0-58-amd64
Oberfläche   Xorg auf :0, kein Wayland
Antenne      /dev/dvb/adapter0, Demodulator MN88472
Bildausgang  DisplayPort-0 auf 1920x1080, über Adapter an HDMI
```

Was das für die Abschnitte unten bedeutet, steht bei jedem einzeln. Gelöscht
wird nichts: Die Einleitung dieser Datei verspricht, dass niemand dieselbe
Frage zweimal durchdenken muss, und dazu gehört auch die Frage „warum ist das
eigentlich nie passiert?". Überholte Punkte bekommen deshalb einen datierten
Vermerk und bleiben stehen.

### Was seit dem 24.10.2026 dazugekommen ist

Keines davon steht unten, und alles davon läuft:

- **Antennenempfang im Betrieb.** Der Tuner steckt in der Box, die
  Verriegelung gegen gleichzeitige Nutzung ist bewiesen.
- **Zeitversetzung.** Die Box hält den laufenden Sender vor, auf Wunsch für
  alle Sender; abschaltbar in den Einstellungen.
- **Programmübersicht über vier Tage** statt vier Stunden, mit Datums-Reitern.
- **Erinnerungen an Sendungen**, auf Wunsch mit selbsttätigem Umschalten.
- **53 Prüfdateien** statt keiner — siehe den Abschnitt „Automatisierte Tests",
  der das Gegenteil behauptet.

Und seit dem 19.12.2026 kam weiter dazu:

- **Der Systemton der Box geht aufs Handy** (20.12.) — ein Häkchen in der
  Fernbedienung, und man hört auf dem Balkon, was am Fernseher läuft. Siehe
  „Ton aufs Handy" unten.
- **Sieben Fremd-Dienste statt drei** (21.12.) — waipu.tv, Netflix, Disney+
  und Prime Video sind dazugekommen.
- **Die Bildgröße steht vier Sekunden im Bild** (21.12.) — „Full HD ·
  1920×1080", im Portal wie in den Fremd-Apps, mit einer Nachprüfung nach
  zwei Minuten.
- **Eine eigene Chrome-Erweiterung** (21.12.), auf der Box gepackt und über
  die Chrome-Richtlinie installiert. Sie trägt die Einblendung in Netflix
  und die anderen Apps.

Die letzten drei stehen im Abschnitt *Bezahldienste, Bildgröße und eine
Erweiterung* weiter unten.

Und am 22.12.2026 kam der größte Umbau der Oberfläche seit dem Neubau
dazu — beschriftete Reiter, entmischte Ansichten, ein aufgeräumter
Senderreiter, gegliederte Optionen, ein neu geordneter Sendungsdialog und
der Maßstab im EPG endlich ohne Maus erreichbar. Alles im Abschnitt *Das
Layout* ganz am Ende, samt den Messwerten, die dahinterstehen.

### Der eine neue Punkt, der wirklich offen ist: X11

Die Box braucht X11. Wayland läuft dort nicht, und das ist keine Vorliebe,
sondern eine Abhängigkeit mehrerer Teile zugleich — Eingaben einspeisen,
Bildschirm abgreifen, Bildausgang schalten, Fenster steuern. Unter Wayland ist
das Einspeisen von Eingaben gesperrt (siehe unten unter „macOS und Linux").

Solange die Box ein Debian mit Xorg ist, trägt das. Für ein Produkt, das
einmal auf anderer Hardware laufen soll, ist es die größte ungelöste Frage:
Raspberry Pi OS hat X11 abgekündigt. Wer PluggyTV dorthin bringen will, muss
vorher wissen, womit die vier Abhängigkeiten dann bedient werden — am ehesten
`uinput` für die Eingaben und ein anderer Weg für den Rest.

---


## Fernseher ein- und ausschalten, HDMI-Eingang wählen

**Zurückgestellt am 22.08.2026.** Erst wird das Portal überarbeitet.

> **Stand 19.12.2026 — weiter offen, aber die Voraussetzung ist da und der
> Engpass ein anderer.**
>
> Das Portal ist überarbeitet; der Grund der Zurückstellung ist erledigt.
> Dafür steht jetzt die Hardware im Weg, und zwar auf der Box, nicht am
> Fernseher. Auf dem FUTRO S920 nachgesehen:
>
> ```
> /dev/cec*            keiner vorhanden
> cec-ctl --list       Failed to open /dev/cec0: No such file or directory
> Grafik               AMD/ATI Mullins
> Verbindung           DisplayPort-Adapter auf HDMI
> ```
>
> `cec-ctl` ist installiert und findet nichts. Die Mullins-Grafik gibt keinen
> CEC-Anschluss her, und über einen DisplayPort-auf-HDMI-Adapter käme CEC
> ohnehin nicht hinüber. Von der Box aus ist diese Funktion also **ohne
> zusätzliche Hardware nicht erreichbar** — es bräuchte einen USB-CEC-Adapter.
> Das ist eine Kaufentscheidung, keine Programmieraufgabe.
>
> Unverändert gilt: Der unten beschriebene Kabeltest von Hand steht weiter
> aus, und er ist es wert. Wacht der Fernseher auf, wenn man das HDMI-Kabel
> an ihm abzieht und wieder einsteckt, lag es nie an ihm, sondern am Adapter —
> und dann braucht die Box **gar keine** CEC-Hardware.


**Worum es geht.** Der Sharp Aquos ist kein Smart-TV, und die Fernbedienung
deckt bisher alles ab *außer* Einschalten und Eingangswahl. Dafür liegt noch
die Original-Fernbedienung daneben. Ein einziger Tipp am Handy — Fernseher an,
richtiger HDMI-Eingang, Surface-Display aus, Portal offen — wäre der
Unterschied zwischen „funktioniert" und „fühlt sich an wie ein echtes Gerät".

**HDMI-CEC ist doch da — berichtigt am 24.10.2026.**

Hier stand seit dem 22.08. das Gegenteil: CEC scheide vermutlich aus, im
Menü des Geräts sei nichts dergleichen vorhanden. Ein Foto des Menüs zeigt
das Gegenteil:

```
HDMI CEC
  CEC Control            Ein     <- schon eingeschaltet
  Audio Receiver         Aus
  Device Auto Power Off  Aus
  TV Auto Power On       Aus     <- genau der Schalter, um den es geht
  Geräteliste
  Device Menu
```

Damit ändert sich die ganze Rangfolge weiter unten. CEC war als unmöglich
abgeschrieben, ist aber **vorhanden, eingeschaltet und der einzige Weg, der
auch beim Kunden funktioniert**. RS-232C bleibt interessant, verliert aber
seinen Hauptvorteil: abfragbar ist CEC ebenfalls
(`cec-ctl --give-device-power-status`).

**Warum der Signaltest trotzdem nichts bewirkte:** `TV Auto Power On` steht
auf `Aus`. Ohne diesen Schalter reagiert der Fernseher auf keine
Einschaltbitte, gleich über welchen Weg sie kommt. Das erklärt die rote
LED — und es ist auch der Grund, warum man so eine Einstellung beim Kunden
**mit einrichten** muss. Ein Produkt, das voraussetzt, dass der Kunde vorher
im Fernsehmenü etwas umstellt, funktioniert beim Auspacken nicht. Das
gehört in die Installationsanleitung, und beim Installationsservice ist es
ein Handgriff.

**Was jetzt noch fehlt, ist auf der Box-Seite:** ein CEC-fähiges Gerät. Am
24.10. gemessen: der Kernel bringt alles mit (53 `drm_dp_cec`-Symbole, und
`amdgpu` ruft sie auf), aber `/sys/class/cec/` ist leer — der verbaute
DisplayPort-auf-HDMI-Adapter beherrscht kein CEC-Tunneling über den
AUX-Kanal. Zwei Wege:

**Weg 1: DP-auf-HDMI mit CEC-Tunneling über AUX.** Seit DisplayPort 1.3
(2014) vorgesehen; laut Arch-Wiki bestätigt mit **i915, nouveau und
AMDGPU** — also genau unserem Treiber. Billig, wenn man den richtigen
erwischt.

Die Kernel-Dokumentation nennt die Chips, mit denen es nachweislich
funktioniert: **Parade PS175, PS176, PS186 und MegaChips 2900.** Als
untauglich gilt der Synaptics VMM7100 („Spyder“), der in etlichen
DP-auf-HDMI-2.1-Adaptern steckt (z. B. Club3D CAC-1088) — er macht nur
Signalaufbereitung.

**Weg 2: USB-CEC-Adapter.** Pulse-Eight, SKU `P8-USBCECv1`, rund 45–50 €.
Linux ist dort ausdrücklich nur „community supported“, Windows dagegen
voll. **Nicht verwechseln** mit dem „NUC HDMI-CEC Adapter“ desselben
Herstellers — anderes Produkt, nicht austauschbar. Auf eBay.de war er am
24.10. ausverkauft.

**Und die Prüfung ist NICHT `ls /dev/cec*`.** Das war hier zuerst falsch
notiert. Die Kernel-Dokumentation warnt ausdrücklich: Viele Adapter melden
Tunneling, haben den CEC-Pin aber gar nicht angeschlossen — dann entsteht
ein Geräteknoten, der „ganz allein auf der Welt“ ist und nie ein anderes
Gerät sieht. Ein `/dev/cec0` beweist also nichts. Richtig ist:

```bash
cec-ctl --playback      # den Rechner als Wiedergabegeraet anmelden
cec-ctl -S              # Topologie zeigen
```

Erst wenn dort **mindestens zwei Geräte** stehen — der Rechner und der
Fernseher —, funktioniert es wirklich. `cec-ctl` steckt im Paket
`v4l-utils`.

**Beim Einkauf gilt dieselbe Lehre wie beim Tuner:** Das Wort „CEC“ im
Titel sagt nichts. Geprüft am 24.10. an zwei Angeboten — eine
Goobay-HDMI-Kupplung (passives Verbindungsstück, CEC nur durchgereicht) und
ein CY-IR-Adapter, dessen CEC-Schalter die Leitung sogar *stilllegt*. Die
Faustregel: **Hat das Teil keine Verbindung zum Rechner und keinen Strom,
kann es kein CEC sprechen.**

**Wie es dazu kam, denn daran hängt mehr als dieser eine Fall:**

Hier stand „Sharp nennt das ‚Aquos Link'". Gesucht wurde daraufhin nach
*Aquos Link* — das Menü heißt aber schlicht **HDMI CEC**. Die Notiz hat die
Suche also in die falsche Richtung geschickt, und das Ergebnis dieser Suche
wurde dann als Befund hier eingetragen und zwei Monate nicht mehr
angefasst.

Zwei Dinge sind daran zu lernen. Erstens: **ein Eindruck ist eine
Beobachtung, kein Ergebnis.** „nicht vorhanden" gehörte als offene Frage
notiert, nicht als Tatsache, aus der eine Wegentscheidung folgt. Zweitens:
**einen Herstellernamen für eine Funktion nie als DEN Namen hinschreiben.**
CEC heißt bei Sharp „Aquos Link", bei Samsung „Anynet+", bei LG
„SimpLink", bei Panasonic „Viera Link" — und bei vielen Geräten eben doch
nur „HDMI CEC". Wer nach einem Namen sucht, findet die Funktion nicht.

Für die Installationsanleitung des Produkts gilt dasselbe: dort gehören
alle geläufigen Bezeichnungen hin, nicht eine.

**Reihenfolge, in der zu prüfen wäre:**

1. **Kostenlos zuerst:** Wacht der Fernseher von selbst auf, wenn ein
   HDMI-Signal anliegt? Viele Geräte tun das auch ohne CEC. Test: Fernseher in
   Bereitschaft, dann am Surface auf „nur externer Bildschirm" schalten. Kommt
   das Bild von allein, erledigt sich die halbe Frage.

2. **RS-232C.** Auf der Rückseite nach einer 9-poligen Sub-D-Buchse mit der
   Beschriftung `RS-232C` sehen. Aquos-Geräte jener Jahre haben die häufig; sie
   war für Installateure gedacht. Sharp dokumentiert vierstellige ASCII-Befehle
   über 9600 Baud für Ein/Aus, Eingangswahl und Lautstärke — die genaue Tabelle
   steht im Handbuch des jeweiligen Modells.

   Das wäre die beste Lösung, besser noch als CEC: kein Sichtkontakt nötig,
   deterministisch, und vor allem **abfragbar** — man kann den Fernseher fragen,
   ob er an ist, statt es zu raten. Ein USB-Seriell-Kabel kostet unter 10 Euro.
   In PluggyTV wären das etwa 80 Zeilen neben `display.py`.

3. **Infrarot**, falls keine serielle Buchse da ist. Ein netzwerkfähiger
   IR-Sender (Broadlink RM4 Mini o. ä., 20–25 Euro) lernt die Codes der
   vorhandenen Fernbedienung. Handy → PluggyTV → IR-Sender → Fernseher.

   Nachteil: Sichtkontakt nötig, und „Ein/Aus" ist auf vielen Fernbedienungen
   ein Umschaltbefehl — hinterher weiß man nicht sicher, in welchem Zustand das
   Gerät ist. Manche Aquos-Modelle haben getrennte Codes für Ein und Aus, das
   ließe sich beim Anlernen ausprobieren.

### Punkt 1 geprüft am 24.10.2026: der Sharp wacht nicht auf Signal auf

Zweimal gemessen, von der Box aus über `xrandr`:

* **Erster Versuch:** Signal 9 Sekunden abgeschaltet (08:19:09–08:19:18).
* **Zweiter Versuch:** 25 Sekunden (08:22:44–08:23:09). Die Bildschirmwache
  aus `pluggytv-start.sh` funkte dabei dreimal dazwischen und legte das
  Signal kurz wieder an — der Fernseher bekam dadurch **vier frische
  Signale hintereinander** statt einer langen Pause, also eher mehr
  Gelegenheiten zu reagieren als weniger.

Beide Male **keine Reaktion an der Status-LED**, sie blieb rot.

**Nachtrag vom selben Tag, und er entwertet den Versuch zum Teil:** Im
CEC-Menü des Fernsehers steht `TV Auto Power On` auf `Aus`. Bei vielen
Geräten regelt genau dieser eine Schalter das selbsttätige Einschalten —
gleich ob die Bitte aus einem Signal oder über CEC kommt. Gut möglich also,
dass nicht der Fernseher stur ist, sondern schlicht abgeschaltet war, worum
ich ihn gebeten habe. **Der Versuch gehört wiederholt, nachdem der Schalter
auf `Ein` steht.**

**Wiederholt um 08:37:27–08:37:48 — und der Fernseher blieb aus.** Alle
CEC-Schalter standen dabei auf `Ein`, einschließlich `TV Auto Power On`.
Das Signal wurde viermal neu angelegt. Keine Reaktion.

Damit steht fest, soweit es von hier aus feststellbar ist: **Der Fernseher
wacht nicht auf das bloße Anliegen eines Signals auf. Er will eine echte
CEC-Nachricht** (`<Image View On>` beziehungsweise `<Text View On>`).

Der Vorbehalt mit dem Adapter bleibt dabei bestehen und ist jetzt der
einzige offene Punkt an dieser Frage: Hält der aktive DisplayPort-Wandler
die HDMI-Seite durchgehend unter Spannung, hat der Fernseher nie einen
Wechsel gesehen, und gemessen wäre wieder der Adapter. Der Kabeltest von
Hand klärt das in zehn Sekunden — und er ist es wert, denn bei einem
Fernseher, der auf Signal aufwacht, bräuchte eine Box **gar keine**
CEC-Hardware.

**Ein Vorbehalt bleibt, und er ist wichtig:** Die Box hängt über einen
DisplayPort-auf-HDMI-Adapter am Fernseher. Ein aktiver Wandler hält die
HDMI-Seite häufig unter Spannung, auch wenn die Quelle nichts mehr liefert.
Dann sähe der Fernseher gar keinen Signalwechsel, und gemessen wäre der
Adapter statt des Fernsehers. **Auflösen lässt sich das nur körperlich:**
HDMI-Kabel am Fernseher abziehen, fünf Sekunden warten, wieder einstecken,
währenddessen Bereitschaft. Wacht er dann auf, lag es am Adapter.

**Wiederherstellen nicht vergessen**, falls jemand den Versuch wiederholt:
der Ausgang läuft bewusst auf **1920x1080 bei 50 Hz**, und `underscan` steht
auf **off** (der Rand kommt aus dem CSS, nicht aus xrandr). Die
Bildschirmwache setzt beim Wiedereinschalten aber `--auto` (also 60 Hz) und
`underscan on`. Nach jedem solchen Versuch also ausdrücklich zurückstellen:

```bash
xrandr --output DisplayPort-0 --mode 1920x1080 --rate 50 --primary
xrandr --output DisplayPort-0 --set underscan off
```

**Nächster Schritt:** Punkt 2 — auf der Rückseite des Fernsehers nach einer
9-poligen Sub-D-Buchse mit der Beschriftung `RS-232C` sehen. Und davor der
Kabeltest oben, der den Vorbehalt ausräumt.

**Für das Produkt gilt dieses Ergebnis ausdrücklich NICHT.** Der Sharp ist
ein Gerät aus der Zeit vor CEC; Fernseher ab etwa 2010 beherrschen es fast
durchweg. Aus „mein Fernseher wacht nicht auf" folgt nichts über die Boxen
beim Kunden.

---

## Portal: was noch fehlt

Erledigt sind Prueflauf, M3U-Import, Favoriten und Reihenfolge im Server,
touchgerechte Masse, sowie die **fuenf** beim Neubau verlorenen Funktionen:
Untertitel samt CC-Knopf, Untertitel beim Senderwechsel aus, Autostart des
zuletzt gesehenen Senders, Pfeilnavigation und die eingebauten
Videobedienelemente (`<video controls>`).

Die fuenfte fiel erst auf, als der Anwender einen Screenshot seines
taeglichen Betriebs zeigte - dort waren die Bedienelemente unten im Bild zu
sehen. Merke: beim Nachbau einer Oberflaeche reicht es nicht, die sichtbaren
Bedienelemente zu vergleichen; auch die Attribute der HTML-Elemente gehoeren
abgeglichen.

Offen geblieben ist der Punkt, den der Anwender bei der Richtungswahl NICHT
gewaehlt hat und der deshalb bewusst wartet:

- ~~**Senderlogos.** Noch offen. Das EPG steht (siehe unten).~~
  **Gestrichen am 21.12.2026 — aus rechtlichen Gründen.** Entschieden vom
  Anwender. Siehe den Vermerk unten.

> **Und am 22.12.2026 ist dieser Abschnitt überholt.** Was hier als „was
> noch fehlt" steht, beschreibt die Oberfläche vor dem Layoutumbau. Die
> Reiter tragen heute Wörter, der Senderreiter zeigt nur noch Suchfeld und
> Liste, und die Werkzeuge liegen hinter einem Punkt — siehe *Das Layout*
> ganz am Ende. Die drei echten Lücken unten (Autoplay, Untertitel, die
> Sender ohne gute Quelle) gelten unverändert.

> **Stand 19.12.2026.** Senderlogos sind weiterhin offen und unberührt:
> `channels.py` kennt bis heute kein Logo-Feld. Die Voraussetzung ist
> inzwischen mehr als erfüllt — das EPG trägt vier Tage und speist
> Programmübersicht, Erinnerungen und die Einblendung über dem Bild.
>
> Die beiden Punkte darunter gelten weiter, nur nicht mehr „auf dem
> Surface", sondern **auf der Box**.

### Senderlogos: gestrichen, nicht verschoben

**Entschieden am 21.12.2026 vom Anwender: „Die Senderlogos sind aus
rechtlichen Gründen gestrichen."** Das ist kein Warten mehr und keine
Frage der Reihenfolge — der Punkt ist zu.

Der Grund liegt nicht an PluggyTV, sondern daran, was ein Senderlogo
**ist**: die eingetragene Marke des Senders. Solange eine Software nur
auf dem eigenen Rechner läuft, stellt die Frage kaum jemand. Sobald aber
eine **Box verkauft** wird — und genau das ist das Geschäftsmodell —, ist
das ein gewerblicher Vertrieb, der fremde Marken mitliefert. Dann hängen
daran Fragen, die niemand hier beantworten kann und die auch kein
Quelltext löst.

Dazu kommt die Herkunft. Es gibt drei Wege an Logos, und jeder bringt
dasselbe Problem mit, nur an anderer Stelle:

* **Mitliefern** heißt, fremde Marken im eigenen Auslieferzustand zu
  haben — und das Lager liegt öffentlich auf GitHub, unter GPLv3. Eine
  Lizenz, die jedem das Weiterverbreiten erlaubt, kann für fremde Marken
  gar nicht gelten; man verspräche etwas, das einem nicht gehört.
* **Aus der Playlist nehmen** (`tvg-logo`) verlagert die Frage nur auf
  den, der die Playlist gepflegt hat. Woher der sie hat, steht nirgends.
* **Von einem Logo-Dienst holen** macht die Box von einem Dritten
  abhängig, der dieselbe Frage auch nicht geklärt hat — und der jederzeit
  abschalten kann (siehe den EPG-Ausfall über Cloudflare).

**Zurückzubauen ist nichts.** Am 21.12.2026 nachgesehen: `channels.py`
kennt kein Logo-Feld, der M3U-Import liest zwar `tvg-id`, aber **nicht**
`tvg-logo`, und in der Senderliste auf der Box steht bei 193 Sendern kein
einziges Logo-Feld. Der Punkt war nie angefangen worden — die
Entscheidung streicht einen Plan, keinen Code.

**Was an seine Stelle tritt.** Die Senderliste zeigt den Namen, und das
genügt für das, wofür die Logos gedacht waren: schneller erkennen, was
man anwählt. Wer in seiner eigenen Wohnung Logos will, trägt sie in seine
eigene `channels.json` ein — dafür muss PluggyTV nichts mitbringen.
Ausgeliefert wird nur, was dem Projekt gehört.
>
> **Autoplay ist dort beantwortet — und zwar mit der Notlösung, die unten
> vorgeschlagen wird.** Die Box startet Chrome mit `--kiosk` und
> `--autoplay-policy=no-user-gesture-required`. Am 19.12.2026 die Seite
> selbst gefragt:
>
> ```
> angehalten: False   stumm: False   lautstaerke: 1
> #tapstart sichtbar: False
> ```
>
> Es spielt also mit Ton, und der Hinweis „Antippen zum Starten" erscheint
> gar nicht erst. Damit ist nicht geprüft, wie sich die Seite OHNE diesen
> Schalter verhielte — der Abfangweg im Portal ist weiterhin ungetestet,
> nur im Betrieb nie nötig.
>
> **Die Untertitel bleiben offen.** Es wurde bis heute kein Sender mit
> echter Untertitelspur gefunden.


Ausserdem beim Betrieb auf dem Surface zu pruefen:


- **Autoplay.** Browser lassen Ton erst nach einer Beruehrung zu. Das Portal
  faengt das ab (stumm weiterspielen, gross "Antippen zum Starten"), aber
  ausprobiert werden konnte es hier nur mit erzwungener Ablehnung - das
  Browserfenster im Entwicklungsaufbau war nicht sichtbar, und eine versteckte
  Seite verhaelt sich bei Medien ohnehin anders. Auf dem Surface faellt die
  Entscheidung anders aus; notfalls hilft der Browserstart mit
  `--autoplay-policy=no-user-gesture-required`.

- **Untertitel.** Der CC-Weg funktioniert, konnte aber an keinem Sender mit
  tatsaechlicher Untertitelspur erprobt werden - die getesteten Streams boten
  keine an. Dass "keine Untertitel vorhanden" sauber gemeldet wird, ist
  geprueft; dass das Ein- und Ausschalten bei vorhandener Spur greift, nicht.

### Drei Sender warten auf eine bessere Quelle

> **Teilweise überholt am 19.12.2026.** **Kabel Eins steht inzwischen in der
> Liste** und wird benutzt — der Tonmangel kam von jener Quelle, nicht vom
> Sender. SRF zwei fehlt weiterhin.

**kabel eins** und **SRF zwei** stehen bewusst nicht in der Liste. Beide sind
erreichbar und liefern Bild, aber der Ton taugt nicht: bei kabel eins klingt
er dumpf und zu langsam, SRF zwei bleibt stumm. Beide haben in der
iptv-org-Datenbank genau **eine** Quelle - dieselbe, die den Ton verdirbt.
ProSiebenSat.1 und die SRG veroeffentlichen keine offenen HLS-Streams; ihr
freies Live-Programm laeuft ueber Joyn beziehungsweise Play SRF.

**Nickelodeon** kam dazu. Der Anwender meldete erst fehlenden, dann
verzerrten Ton: "die ersten Sekunden laeuft es gut, und dann bricht es ein."
Genau so misst es sich auch. Die Bildspur trifft in jedem Segment die
Angabe der Playlist auf die Hundertstelsekunde; die Tonspur ist durchweg
zu kurz, zwischen 0,04 und 0,33 Sekunden je Segment, also 1 bis 8 Prozent
der Laufzeit. Nach sechs Segmenten - gut 36 Sekunden Programm - fehlen
**1,21 Sekunden Ton**. Am Anfang sind das Millisekunden, die niemand hoert;
danach muss der Browser den Rueckstand ausgleichen.

Nicht gemessen ist, welche von Chromes Ausgleichsstrategien daraus den
tiefen, schleppenden Klang macht - das bleibt offen. Die erste Vermutung,
HE-AAC wie bei kabel eins, war jedenfalls falsch: es ist schlichtes AAC-LC
mit 44100 Hz.

Alternativen gibt es keine. Von den Nickelodeon-Quellen mit deutscher
Tonspur ist die bei Akamai mit HTTP 404 endgueltig weg, und Toons, Teen und
Classics bei Pluto liefern zwar saubere Playlists, aber **keine
CORS-Freigabe** - der Browser laedt sie gar nicht erst.

Kein dauerhafter Ausschluss, sondern ein Warten. Taucht eine bessere Quelle
auf, gehoeren sie zurueck. Die Eintraege von kabel eins und SRF zwei liegen
in `channels.backup-2026-08-23_13-33.json`, der von Nickelodeon in
`channels.backup-2026-08-23_15-41.json`.

Und die Lehre aus dem Anlass: entfernt wird nur, was **gemessen** nicht
funktioniert. Eine erste Fassung hat 13 Sender aussortiert, aber nur 4 waren
tatsaechlich defekt; sechs flogen allein wegen ihres Anbieters heraus,
obwohl sie einwandfrei liefen. Deshalb sperrt `FRAGWUERDIGE_HOSTS` in
`channels.py` nichts mehr, sondern meldet nur.


### Sender mit knappen Sitzungsplaetzen

labor14, der Offene Kanal Gera, lief "mal und mal wieder nicht". Gemessen:
sein Wowza-Server (4.7.5) weist die Master-Playlist in rund 98 Prozent der
Faelle mit 403 ab - bei leerem Antwortkoerper und einwandfreier
CORS-Freigabe. Weder die Kennung noch der Abstand zwischen den Anfragen
aendern etwas; vier verschiedene User-Agents wurden gleich behandelt.

Entscheidend ist, was nach einem Treffer passiert: die Chunkliste dahinter
antwortete 15 von 15 Mal, die Segmente 8 von 8. Der Server vergibt also
Sitzungsplaetze, die meist alle belegt sind. Wer einen ergattert, behaelt
ihn - aber nur, solange er ihn benutzt: nach 30 Sekunden Pause war die
Chunkliste tot. Der Name traegt dazu je Treffer ein frisches Token und
laesst sich deshalb nicht fest eintragen.

Daraus wurden drei Dinge:

- `resolve_stream()` klopft an, bis ein Platz frei ist, und gibt die Adresse
  der Spurliste zurueck. Der Browser geht den unzuverlaessigen Schritt nie
  selbst. Gemessen brauchte das 18 bis 58 Versuche ueber 23 bis 37 Sekunden.
- Der Sender bekommt dabei `resolve_first` gesetzt und nimmt kuenftig gleich
  diesen Weg, statt erst ins Leere zu laufen.
- Der Prueflauf geht denselben Umweg und meldet sonst "Sitzungsplaetze
  belegt" statt "HTTP 403".

**Nebenwirkung beim Messen:** jeder erfolgreiche Master-Abruf eroeffnet eine
Sitzung und belegt einen Platz. Zwei Prueflaeufe hintereinander behindern
sich gegenseitig - der erste nahm den Platz, den der zweite dann zwoelf
Sekunden lang nicht fand. Wer hier misst, misst auch sich selbst.

### Die Liste sagt jetzt, was wirklich passiert

labor14 stand auf "HTTP 403", iSTUFF auf "timed out" - beide durchgestrichen,
waehrend sie liefen. Der Prueflauf ist eine Stichprobe von vorhin; die
Wiedergabe ist die Gegenwart und weiss es besser. Ueber
`/api/channels/playback` schreibt der Abspieler sein Urteil zurueck, in
beide Richtungen, und die betroffene Zeile samt Zaehlwerk der Fusszeile
zieht sofort nach - ohne die ganze Liste neu aufzubauen, sonst verrisse bei
jedem Senderwechsel der Bildlauf.


### Langes Druecken statt Symbole in jeder Zeile

Jede der 145 Zeilen trug frueher zwei Knoepfe am rechten Rand, Favorit und
Ausblenden. Auf dem Touchscreen an der Wand waren das vor allem zwei
Knoepfe, die man traf, wenn man umschalten wollte - und einer davon laesst
den Sender verschwinden. Jetzt gehoert die ganze Zeile dem Umschalten;
alles andere kommt nach 500 ms Halten in einem Menue mit fingergrossen
Feldern. Am Schreibtisch fuehrt auch die rechte Maustaste dorthin.

Was der Sender ist, steht weiter in der Zeile - aber nur noch als
Kennzeichen, nicht als Knopf.

Zwei Fallen dabei, beide geloest: Wandert der Finger mehr als 12 px, gilt
es als Wischen und das Menue bleibt weg, sonst waere jeder Bildlauf durch
die Liste ein langes Druecken. Und steht ein Dialog offen, gehoeren die
Tasten ihm - sonst blaettert die Pfeiltaste dahinter weiter und man aendert
die Kennung eines ganz anderen Senders.


---

## Fremd-Apps: Joyn, Mediatheken, Netflix

> **Fortgeschrieben am 21.12.2026.** Aus drei Diensten sind **sieben**
> geworden: dazu kamen waipu.tv, Netflix, Disney+ und Prime Video. Was
> dabei über Kopierschutz, Auflösungsgrenzen und die Einblendung der
> Bildgröße gelernt wurde, steht im Abschnitt *Bezahldienste, Bildgröße
> und eine Erweiterung* am Ende dieser Datei. Die Überlegungen hier
> gelten unverändert — sie waren der Entwurf, dem die vier gefolgt sind.

Besprochen, aber nie aufgeschrieben - das wird hiermit nachgeholt.

Der Gedanke: Sender wie kabel eins, SAT.1 Gold, sixx, ProSieben und RTL
Super veroeffentlichen keine offenen HLS-Streams. Ihr freies Live-Programm
laeuft ueber Joyn und RTL+. Genau diese Sender fehlen in der Liste oder
warten auf eine bessere Quelle. Ein Weg zu Joyn schliesst also nicht
irgendeine Luecke, sondern **die** Luecke.

**Was schon da ist.** Die Steuerung. Die Fernbedienung schickt echte
Eingaben ans Betriebssystem - Steuerkreuz, OK, ESC, Maus, Alt+Tab, Tastatur
samt Texteingabe. Steht Joyn erst auf dem Bildschirm, laesst es sich damit
bedienen, ohne dass dafuer eine Zeile Code dazukommt.

**Der Rueckweg steht** (`apps.py`). `bring_to_front()` holt das Fenster mit
"PluggyTV" im Titel nach vorn - unter Windows ueber EnumWindows und
SetForegroundWindow, mit dem ueblichen Umweg ueber den angehaengten
Eingabestrang, weil Windows einem Hintergrundprozess das Vordraengen sonst
verweigert. Unter macOS ueber AppleScript, unter Linux ueber wmctrl oder
xdotool; fehlt beides, wird das gemeldet statt still nichts zu tun.

Zweiter Nutzen sofort: der Knopf *Kiosk* schickt F11, und das landete im
Fenster mit dem Tastaturfokus. Jetzt wird erst das Portal nach vorn geholt,
dann die Taste geschickt. Ueber die Verbindung geht Vollbild naemlich
nicht - `requestFullscreen()` verlangt eine echte Benutzergeste.

**Der Rueckweg ist fertig** (`apps.AppLauncher`). `back()` holt das Portal
nach vorn und schliesst danach das Kioskfenster.

Zwei Dinge wurden dabei erst durch Messen richtig:

- **Nicht ueber die Prozessnummer.** Der erste Anlauf merkte sich die Nummer
  aus Popen - sie war nach einer Sekunde tot. Chrome und Edge starten sich
  selbst neu; der aufgerufene Prozess ist nur der Anzuender, waehrend
  vierzehn weitere weiterlaufen. Erkannt wird jetzt am eigenen
  Profilordner in der Befehlszeile. Das ueberlebt sogar einen Neustart des
  Servers - eine Nummer im Arbeitsspeicher waere verloren, und das Fenster
  bliebe fuer immer stehen.
- **Erst nach vorn, dann aufraeumen.** Andersherum dauerte es 5,3 Sekunden,
  bis etwas zu sehen war; so sind es 0,94. Das Schliessen laeuft hinter dem
  bereits umgeschalteten Bild weiter und ist nach anderthalb Sekunden durch.

Bedient wird das ueber **ESC** - laeuft eine Fremd-App, heisst der rote Knopf
"raus hier". Kein neuer Knopf, wie vom Anwender verlangt.

Waehrend der Arbeit daran ist die Falle ein Mal wirklich zugeschnappt: ein
Kioskfenster aus einem fehlgeschlagenen Versuch stand mit vierzehn Prozessen
offen, weil die gemerkte Nummer nicht mehr stimmte. Genau der Fall, gegen
den hier gebaut wird.

**Der Hinweg steht auch.** Ein Knopf *Apps* auf der Fernbedienung klappt
eine Auswahl auf; ein Tippen startet den Dienst im Kioskmodus. Laeuft schon
etwas, steht **Zurueck zum Portal** ganz oben in der Liste - das ist dann
das Wahrscheinlichste, was jemand dort sucht.

Die Dienste stehen in der `config.json` unter `apps.entries`. Mitgeliefert
werden Joyn, ARD Mediathek und ZDF Mediathek; ein weiterer ist ein Eintrag
aus Kennung, Name, Adresse und Symbol - kein Umbau am Bedienfeld. Wer die
Liste leert, bekommt sie nicht wieder aufgedraengt.

**Die Fernbedienung bedient auch die Fremd-App.** Das war zuerst falsch: Hoch,
Runter und OK sprechen seit kurzem das Portal an - und das liegt hinter Joyn.
Man haette also unsichtbar durch die Senderliste geblaettert, waehrend vorn
etwas anderes stand, und OK haette dort umgeschaltet.

Jetzt lehnt der Server Portalbefehle ab, solange eine Fremd-App vorn liegt.
Damit greift dieselbe Ersatztaste wie bei geschlossenem Portal: Hoch wird
zur Pfeiltaste, OK zu Enter, Play/Pause zur Leertaste - und die gehen ans
Betriebssystem, also an das Fenster, das wirklich vorn ist. Links und Rechts
waren ohnehin schon Tasten. Der Umweg ueber das Touchfeld ist damit nicht
noetig, aber weiterhin moeglich.

Geschickt wird ueber die Verbindung nur die **Kennung**, nie eine Adresse.
Sonst waere das ein Knopf, mit dem sich der Browser am Fernseher auf jede
beliebige Seite schicken laesst.

**Noch nicht geprueft: ob Joyn wirklich spielt.** Geprueft ist die Mechanik -
Start, laufende Prozesse, Rueckweg, alles im Browser durchgespielt. Ob
hinterher ein Bild kommt, haengt an **Widevine**. Chrome und Edge bringen es
mit, manche Chromium-Pakete unter Linux nicht; dort bliebe der Schirm
schwarz. Das entscheidet sich auf dem Surface, nicht hier.

Ebenfalls offen: die **Anmeldung bei Joyn**. Der Kiosk laeuft in einem
eigenen Profilordner (`~/.pluggytv-kiosk`), getrennt vom gewoehnlichen
Browser. Dort muss man sich einmal von Hand anmelden; danach haelt die
Sitzung. Das ist Absicht - so faellt der Kiosk nicht ueber die Anmeldungen
des Anwenders her, und der Rueckweg kann sein Fenster gefahrlos schliessen.

**Nicht zu verwechseln** mit dem Knopf *Kiosk* auf der Fernbedienung. Der
schaltet das Vollbild des Browsers um und hat mit Fremd-Apps nichts zu tun -
er benutzt nur dieselbe Fenstermechanik.

### Offene Seiten holen sich Aenderungen selbst

Nach einer Aenderung an tv.js lief die Portalseite des Anwenders weiter mit
dem Stand von Stunden zuvor. Hoch, Runter und OK "funktionierten nicht" -
dabei war der neue Weg bei ihm schlicht nie angekommen. Ein geladenes
Skript tauscht sich nicht aus, auch bei `Cache-Control: no-cache` nicht:
gefragt wird nur beim Laden.

Am Surface an der Wand ist das keine Kleinigkeit. Die Seite laeuft dort
tagelang, niemand drueckt Strg+Shift+R, und jede Aenderung sieht wirkungslos
aus - man sucht den Fehler dann an der falschen Stelle. Genau das ist
passiert.

`asset_version()` bildet deshalb den juengsten Zeitstempel aller Dateien der
Oberflaeche. Er steht als `<meta name="pluggytv-assets">` in beiden Seiten und
ist ueber `/api/version` abfragbar. Beide Seiten fragen beim Start und dann
jede Minute nach; weicht die Kennung ab, laden sie sich neu - das Portal mit
kurzer Ansage, weil dabei ein laufendes Bild abbricht. Der zuletzt gesehene
Sender startet danach von selbst wieder.

Nebenbei loest das ein Problem der Inbetriebnahme: Aenderungen wirken auf
dem Geraet an der Wand, ohne dass jemand hingehen muss.


### Halten wiederholt - und warum das erst nicht ankam

Ein Tastendruck bewegt eine Webseite um rund 40 Pixel. Bei Joyn hiess das:
einmal tippen je Zeile, und bis unten kommt man nie. Der Anwender: "das nach
unten scrollen geht sehr langsam mit den Pfeiltasten."

Knoepfe mit `data-repeat` wiederholen jetzt beim Halten - Pfeile, Lautstaerke
und Ruecktaste. Der Takt beschleunigt: erster Nachschlag nach 350 ms, dann
von 140 ms auf 60 ms herunter. Gemessen: kurzes Tippen genau ein Befehl,
zwei Sekunden halten 24 Befehle. Das sind rund 640 Pixel je Sekunde. Bei
"PC sperren" oder Alt+Tab waere Wiederholung eine schlechte Idee, deshalb
tragen die das Attribut nicht.

**Der eigentliche Fund dabei:** die Aenderung kam gar nicht an. Jinja
uebersetzt eine Vorlage einmal und behaelt sie im Speicher - `remote.html`
enthielt `data-repeat` siebenmal, der Server lieferte es null Mal. Das
faellt boesartig spaet auf, weil man den Fehler dann im Browser sucht.

Frueher fiel es nie auf, weil nach jeder Vorlagenaenderung ohnehin neu
gestartet wurde. Am Geraet an der Wand startet aber niemand den Server neu.
Die Seiten frischen sich seit heute selbst auf - das nuetzt nichts, wenn der
Server ihnen weiter die alte Fassung gibt. Deshalb `TEMPLATES_AUTO_RELOAD`.
Geprueft im laufenden Betrieb: Marke in die Vorlage geschrieben, ohne
Neustart sichtbar; zurueckgenommen, wieder weg.


### Was der Betrieb an der Fremd-App zeigte

Drei Meldungen aus dem Betrieb, drei verschiedene Ursachen.

**Der Ton lief doppelt.** Startete man Joyn, spielte der Sender dahinter
weiter - der Fernseher hat nur einen Lautsprecher. Das Portal haelt jetzt
an, sobald eine App startet, und macht beim Rueckweg weiter. Angehalten,
nicht beendet: der Sender laeuft danach ohne Neuladen weiter. Gemerkt wird
nur, ob wir es waren; wer selbst pausiert hatte, wird nicht ueberrascht.

**Das Steuerkreuz tat bei Joyn nichts.** Weder sprangen die Pfeile von
Kachel zu Kachel noch nahm OK den Zustimmungsdialog an. Der Grund liegt
nicht hier: Joyn und die Mediatheken sind fuer Maus und Finger gebaut, nicht
fuer ein Steuerkreuz. Als Tastendruck ist es dort also nutzlos - als
**Zeiger** ist es genau das, was so eine Oberflaeche braucht. Solange eine
Fremd-App vorn liegt, bewegen die Pfeile den Mauszeiger und OK klickt. Der
Schritt waechst beim Halten von 38 auf bis zu 228 Bildpunkte und faellt nach
einer Pause zurueck, damit sich eine einzelne Kachel genau treffen laesst.

**Am Bildrand rollt die Seite weiter.** Blieb der Zeiger unten stehen, war
alles darunter unerreichbar - bei einer langen Seite wie Joyn kam man ueber
das erste Bildschirmfenster nicht hinaus. Beruehrt der Zeiger den oberen
oder unteren Rand, wird aus dem Schieben ein Rollen, mit derselben
Beschleunigung: zwei Rastungen beim ersten Druck, bis zu zwoelf beim Halten.
Nur senkrecht - seitlich am Rand zu rollen waere fast immer ein Versehen.

Geprueft mit einem Attrappen-Backend ueber zwoelf Faelle: am Rand rollt es,
zwei Punkte davor nicht, seitlich nie, und am unteren Rand nach oben bewegt
sich der Zeiger normal weiter. Der Versuch, das zusaetzlich ueber
Bildschirmfotos zu belegen, war unbrauchbar - waehrend der Messung wurde die
Maus von aussen bewegt, der Zeiger lief gegen die geschickten Befehle. Auf
einem benutzten Rechner laesst sich so etwas nicht sauber messen.

**Und der Fund darunter:** `laeuft()` startete bei jedem Tastendruck eine
PowerShell-Abfrage - 580 ms. Gemessen: von acht Befehlen im Abstand von
90 ms kamen zwei durch, der Rest staute sich; der Zeiger legte 76 statt 780
Bildpunkte zurueck. Der Zustand wird jetzt zwei Sekunden gemerkt und bei
Start und Ende sofort festgeschrieben. Danach: 580 ms fuer die erste
Abfrage, 0,0 ms fuer fuenfzig weitere. Ohne das waere auch das Wiederholen
beim Halten unbrauchbar geblieben.

Dazu meldet die Portalseite beim Verbinden, **welche Befehle sie kennt**.
Der Server weiss damit, ob ein Befehl dort ueberhaupt ankommt, und fordert
sonst die Ersatztaste an. Genau daran scheiterte heute schon einmal etwas:
die Fernbedienung schickte "up" an eine aeltere Portalfassung, und es
passierte nichts - ohne Fehler, ohne Meldung.


### Der Prueflauf sieht nicht, was der Browser mitschickt

Die drei Sky-Sender liefen ploetzlich nicht mehr - "Netzwerkfehler" im
Abspieler, waehrend der Prueflauf sie gruen meldete. Gemessen:

| gesendeter Kopf | Antwort |
|---|---|
| kein Referer | 200 |
| nur Origin | 200 |
| Referer `http://localhost:5000/` | **403** |
| Referer `https://example.com/` | 200 |
| Referer `http://192.168.x.x:5000/` | 200 |

Der Anbieter sperrt gezielt Verweise, die **localhost** oder **127.0.0.1**
enthalten. Ein Browser schickt diesen Kopf bei jeder Anfrage mit, Python
nicht - deshalb sah der Prueflauf alles in Ordnung, waehrend im Wohnzimmer
nichts lief. Dieselbe Falle wie bei CORS, nur andersherum.

Behoben mit `<meta name="referrer" content="no-referrer">` in der
Portalseite. Damit schickt der Browser gar keine Herkunft mehr - was die
Sperre umgeht und ohnehin richtig ist: die Adresse des eigenen Wohnzimmers
geht fremde Server nichts an. Danach liefen alle drei wieder, und eine
Stichprobe von neun weiteren Sendern zeigte keine Nebenwirkung.

**Und die Gegenprobe ueber alle 144 Sender**, jeder einmal mit und einmal
ohne Herkunftsangabe:

| | |
|---|---|
| unveraendert erreichbar | 136 |
| gehen nur **ohne** Herkunft - gerettet | 5 |
| gehen nur **mit** Herkunft - gefaehrdet | **0** |
| so oder so nicht erreichbar | 3 |

Keine einzige Verschlechterung. Gerettet wurden neben den drei Sky-Sendern
auch ORF 1 und labor14 - letzterer mit Vorbehalt, denn er hat mit den
knappen Sitzungsplaetzen eine zweite bekannte Ursache fuer 403, und eine
einzelne Stichprobe trennt die beiden nicht.

Dauerhaft nicht erreichbar bleiben iSTUFF (Verbindung scheitert),
Steiermark TV (403) und Tirol TV (404).

Merke fuer den Prueflauf: er prueft mit anderen Kopfzeilen als der Browser
und kann deshalb nie mehr als eine Vorauswahl sein. Was zaehlt, ist die
Rueckmeldung aus der Wiedergabe.


### PluggyTV.local - ein Name statt wechselnder Adressen

Die Adresse aendert sich staendig: zu Hause 192.168.x.x, am Handy-Hotspot
192.168.43.x oder 172.20.10.x, im Hotel wieder anders. Der QR-Code beim
Start zeigt nur die, die beim Starten galt.

`discovery.py` kuendigt deshalb ueber mDNS den festen Namen **pluggytv.local**
an und prueft alle zehn Sekunden, ob sich die Adresse geaendert hat -
wechselt das Geraet ins Hotspot-Netz, kuendigt es sich neu an. Ein Name, der
ins Leere fuehrt, waere schlimmer als gar keiner.

Geprueft: `Resolve-DnsName pluggytv.local` liefert die richtige Adresse, und
das Portal laeuft ueber `http://pluggytv.local:5000/tv` vollstaendig - samt
Anmeldung, WebSocket und laufendem Bild.

**Wer den Namen versteht** gehoert dazugesagt, sonst sucht man den Fehler
beim falschen Geraet:

* Windows loest .local selbst auf - auf dem Entwicklungsrechner gemessen,
  bevor hier eine Zeile stand.
* iPhone, iPad und macOS koennen es seit jeher (Bonjour).
* **Android nicht.** Das System hat mDNS zwar fuer Apps, der allgemeine
  Namensdienst nutzt es nicht; Chrome scheitert an .local meist.

Deshalb ersetzt der Name den QR-Code nicht, er tritt daneben. Auf Android
bleibt der QR-Code der Weg.


### Rauchtest der Oberflaeche

Zwei Fehler sind heute lautlos passiert, und beide fand der Anwender, nicht
die Werkzeuge: tv.js war nach einem fehlgeschlagenen Schreibvorgang 0 Byte
gross - `node --check` meldete "Syntax ok", denn eine leere Datei ist
gueltiges JavaScript. Und Jinja hielt eine Vorlage im Speicher, sodass die
Datei `data-repeat` siebenmal enthielt und der Server es null Mal auslieferte.

`python -m pluggytv check` prueft deshalb jetzt auch die Oberflaeche, und zwar
das **Ausgelieferte**, nicht die Datei:

* jede Datei da, gross genug, und mit den Marken darin, die sie braucht
* beide Seiten vollstaendig
* jeder Knopf gegen seine Gegenstelle - je Knopf, nicht je Attribut, denn ein
  `data-tv`, das die Portalseite nicht kennt, ist in Ordnung, sofern eine
  Ersatztaste dabeisteht. Genau so arbeiten Links und Rechts.

Laeuft ein Server, wird der gefragt; sonst wird einer im Speicher gebaut.
Der laufende ist der aussagekraeftigere Fall - nur dort faellt auf, wenn eine
alte Fassung im Speicher haengt.

**Der Test hat sich beim ersten Probelauf selbst blamiert**, und das war
lehrreich: bei leerer tv.js warf er eine Ausnahme und riss den ganzen
Selbsttest mit. Statt eines Berichts kam ein Stacktrace - beim einzigen
Fehler, fuer den er gebaut wurde. Jetzt faengt `_sicher()` jede Pruefung ab:
ein Absturz wird zu einem Befund, der Rest des Berichts bleibt lesbar.

Geprueft mit drei absichtlichen Beschaedigungen: leere tv.js, fehlende Marke
in der Vorlage, Knopf ohne Gegenstelle. Alle drei werden gemeldet.


### Programmzeitschrift

Was laeuft gerade, was kommt danach, mit Fortschrittsbalken - in der
Senderzeile und ueber dem Bild. Die Daten kommen als XMLTV von
epgshare01.online, drei Dateien fuer DE, AT und CH: 1119 Sender, 131212
Sendungen, in gut drei Sekunden geladen und gelesen. Alle sechs Stunden
erneut, im Hintergrund - der Start wartet nicht darauf.

**Das Problem war nicht das Laden, sondern die Zuordnung.** Unsere Liste
kennt `DasErste.de`, die Programmdaten nennen denselben Sender
`Das.Erste.de`. Bei naiver Suche trafen sich von 144 Sendern **vier**.

Geraten wird trotzdem nicht - in diesem Projekt hat eine Aehnlichkeitssuche
schon einmal "MDR Sachsen" einem Teleshopping-Sender zugeordnet, und ein
falsches Programm ist schlimmer als gar keines, weil man ihm glaubt.
Stattdessen vier Stufen, jede auf Gleichheit statt Aehnlichkeit:

| Stufe | Beispiel | Sender |
|---|---|---|
| Kennung, normalisiert | `SAT1Gold.de` = `SAT.1.Gold.de` | |
| Name gegen Namen **und** Kennungen | "ARTE DE" = `ARTE.de` | |
| Name ohne Vorsilbe | "ARD Das Erste" -> `Das.Erste.de` | |
| ohne Qualitaetszusatz | "Sky Sport Austria 1" = `Sky.Sport.Austria.1.HD.de` | |
| Regionalfenster -> Hauptsender | "NDR Niedersachsen" -> `NDR.de` | **gekennzeichnet** |

Ergebnis: **54 von 144**, davon 36 genau und 18 ueber den Hauptsender.

**Ein Fehler dabei war lehrreich.** BR Sued stand zuerst als *exakter*
Treffer da, bezog sein Programm aber vom Hauptsender BR - ohne die
Kennzeichnung, also mit einer behaupteten Genauigkeit, die es nicht hatte.
Die Ursache steckte zwei Schritte davor: das Normalisieren warf das "ue"
weg, weil es kein a-z ist, und machte aus "BR Sued" ein "brsd"; die Regel
gegen Qualitaetszusaetze strich daraus das "sd" und uebrig blieb "br".
Seither werden Umlaute umgeschrieben und der Zusatz nur noch am Ende
entfernt. Aufgefallen ist es beim Nachsehen im Bild, nicht durch eine
Pruefung - eine Fehlzuordnung sieht von aussen aus wie eine richtige. Die
letzten sind eine Naeherung - die regionalen Fenster weichen ab - und stehen
deshalb mit einem gelben "ca." und einem erklaerenden Hinweis in der Zeile.
Das zu verschweigen waere schlimmer, als es klein danebenzuschreiben.

Die uebrigen 90 sind fast durchweg Buergerkanaele und Radio-Bildschirme, fuer
die es nirgends aggregierte Daten gibt. Sie zeigen einfach nichts.

**Zwei Bedingungen des Anwenders sind eingebaut:**

* *"Das System darf auch bei zukuenftig hinzugefuegten Sendern nicht
  brechen."* Die Zuordnung passiert bei jedem Abruf neu, fuer jeden Sender.
  Ein neuer Sender durchlaeuft dieselben Stufen automatisch; findet sich
  nichts, bleibt seine Zeile eben wie sie war. Wer eine Fehlzuordnung von
  Hand richten will, setzt `epg_id` am Sender - das geht allem vor.
* *Weitere Quellen als Rueckfall.* `QUELLEN` ist eine Liste, die
  zusammengefuehrt wird; eine weitere XMLTV-Quelle ist eine Zeile.

**Was nicht geht: TV Spielfilm.** Die Seite hat keine XMLTV-Schnittstelle,
und in ihrer robots.txt steht **ClaudeBot ausdruecklich unter den gesperrten
Kennungen** mit `Disallow: /`. Einen Sammler dafuer gibt es deshalb nicht.
Von den geprueften Alternativen deckte die beste (magentatv) 22 der
fehlenden Sender ab, ihre Daten sind aber nicht abrufbar, sondern muessten
mit dem Sammler von iptv-org erst erzeugt werden.


### Programmuebersicht wie beim Fernseher

Zwei Wuensche aus dem Betrieb, beide berechtigt.

**Die Einblendung blieb stehen.** Was staendig im Bild ist, liest niemand
mehr - es steht nur herum. Sie verschwindet jetzt nach sechs Sekunden von
selbst und kommt beim Umschalten oder mit der Taste **i** zurueck. Der
regelmaessige Datenabruf frischt sie nur auf, wenn sie gerade sichtbar ist;
sonst poppte sie alle zwei Minuten unaufgefordert auf.

**Und es fehlte die Programmtaste.** Der Knopf *Programm* im Portal, die
Taste **g** und eine Taste auf der Fernbedienung oeffnen eine Seite ueber
allem: Sender untereinander, Zeit nach rechts, ein Strich fuer den
Augenblick, die laufende Sendung hervorgehoben. Ein Tippen schaltet um und
schliesst. Escape schliesst ebenfalls.

Gezeichnet wird mit absoluten Positionen statt in gleich breiten Spalten -
eine Sendung dauert fuenf Minuten oder drei Stunden, und in einer Tabelle
saehe beides gleich gross aus.

**Der Anwender fand sofort die Schwachstelle**: "manche Eintraege kann man
nicht lesen". Bei Nachrichtensendern folgen Beitraege von fuenf Minuten
aufeinander, die als 20-Pixel-Streifen nur noch "W..." zeigten. Dazu wurde
die zweite Zeile unten abgeschnitten, und der Hintergrund war zu 95 Prozent
durchsichtig, sodass die Senderliste durchschien.

Behoben: hoehere Zeilen, beide Textzeilen einzeilig mit Auslassung,
undurchsichtiger Hintergrund - und vor allem ein **verstellbarer Massstab**.
Statt eine Breite fuer alle festzulegen, gibt es zwei Knoepfe. Gemessen: bei
340 Pixeln je Stunde bleiben 44 Bloecke ohne Beschriftung, bei 680 nur noch
sieben. Die Kopfzeile nennt die Zahl, sonst sucht man den Fehler bei den
Daten statt beim Massstab. Die Wahl bleibt gespeichert.

Was zu kurz zum Beschriften ist, bleibt leer statt "W..." zu zeigen - der
Titel steht im Tooltip, und antippen schaltet trotzdem um.

**Und der Jetzt-Strich endete mitten in der Liste.** Mit `top: 0; bottom: 0`
bemisst sich ein absolut gesetztes Element am sichtbaren Ausschnitt des
Rollbereichs, nicht am gesamten Inhalt - der Strich war damit genau eine
Bildschirmhoehe lang, und beim Blaettern lief man aus ihm heraus. Gemessen:
Inhalt 3780 Pixel, sichtbar 617. Die Hoehe wird jetzt beim Zeichnen aus
`scrollHeight` gesetzt und beim Massstabwechsel neu berechnet.


### Aufnahme

Mitschneiden mit ffmpeg, **ohne Neukodierung**. Gemessen an ARD Das Erste:
rund 1,3 GB je Stunde und praktisch keine Rechenlast. Zwei Arten - *sofort*
(laeuft, bis jemand sie beendet) und *geplant* aus der Programmuebersicht,
mit zwei Minuten Vor- und fuenf Minuten Nachlauf, weil Sendungen selten auf
die Sekunde anfangen und noch seltener puenktlich enden.

Geplante Aufnahmen liegen in einer Datei, nicht nur im Arbeitsspeicher: ein
Aufnahmewunsch, der beim Neustart verschwindet, ist schlimmer als keiner.

**Der Ordner ist frei waehlbar** - auf Wunsch des Anwenders und aus gutem
Grund: auf dem Entwicklungsrechner hat C: noch 9 GB frei und D: 355. Eine
fest eingebaute Wahl waere hier schon falsch gewesen. Es gibt ein Feld zum
Eintippen und einen Knopf, der den Dateidialog des Betriebssystems oeffnet -
auf dem Geraet, auf dem PluggyTV laeuft, denn einen Pfad dieses Rechners kann
ein Browser auf dem Handy gar nicht kennen. Vor dem Wechsel wird
probeweise geschrieben; ein Pfad, an dem es um 20:15 klemmt, ist die
aergerlichste Art des Fehlschlags.

**Drei Fehler, alle erst durch Messen gefunden - und jeder haette gereicht,
die Aufnahmen unbrauchbar zu machen:**

1. *"Malformed AAC bitstream"* - HLS liefert AAC in ADTS-Rahmen, MP4
   erwartet es anders verpackt. Ohne `-bsf:a aac_adtstoasc` bricht ffmpeg
   beim ersten Tonpaket ab: 0,14 MB nach zehn Sekunden statt 3,6.
2. *Der Index am Dateiende.* Mit `+faststart` steht er hinten; ein
   abgebrochener Lauf hinterlaesst dann 5 MB restlosen Datenmuell - und die
   erste Fassung meldete ihn auch noch als "fertig". Jetzt fragmentiertes
   MP4: der Index waechst mit, eine abgebrochene Aufnahme ist bis zur
   letzten geschriebenen Sekunde abspielbar.
3. *Der saubere Stopp ging nie.* `communicate()` im Begleitfaden schliesst
   die Standardeingabe sofort mit, und danach konnte das "q" nirgends mehr
   hin. Jeder Stopp lief in die Zeitueberschreitung und endete im Abschuss -
   19 Sekunden. Jetzt 1,2 Sekunden, sauber. (Und das "q" braucht einen
   Zeilenumbruch.)

Seither wird nach jeder Aufnahme mit ffprobe nachgesehen, ob die Datei
wirklich aufgeht. "Fertig" ist ein Befund, keine Behauptung.

**Die Bedienung.** Ein Tippen auf eine Sendung in der Uebersicht oeffnet
jetzt ein Detailfeld statt sofort umzuschalten: Titel, Sender, Zeit,
Kategorie und die **Beschreibung**, die vorher nur im Tooltip stand - den
auf einem Touchscreen niemand sieht. Von dort aus "Einschalten" oder
"Aufnehmen"; bei einer laufenden Sendung heisst der Knopf ehrlich "Ab jetzt
aufnehmen", denn der Anfang ist weg.

Der Knopf *Aufnahmen* zeigt die Liste: Zustand, Groesse, Laenge, dazu
Ansehen, Beenden und Entfernen. Wiedergabe laeuft ueber denselben Abspieler
wie das Fernsehen, nur ohne hls.js - eine MP4-Datei kann der Browser selbst.
Ausgeliefert wird mit Bereichsanfragen, sonst muesste er zwei Gigabyte von
vorn laden, um die letzte Viertelstunde zu sehen. Geprueft: Sprung von 0 auf
22 Sekunden mitten in der Wiedergabe.

Ausgeliefert wird ausserdem nur, was in der Auftragsliste steht, nie ein
beliebiger Pfad - sonst waere die Schnittstelle ein Fenster ins ganze
Dateisystem.

**Beim Entfernen wird gefragt - richtig gefragt.** Die erste Fassung war
schlechter, als sie aussah: ein `confirm()` fragte nur, ob die Datei mitsoll,
und auf "Abbrechen" verschwand der Eintrag trotzdem. Es gab also gar kein
"doch nicht"; der Knopf war unwiderruflich, ohne es zu sagen. Der Anwender
hat genau danach gefragt.

Jetzt gibt es drei Wege, untereinander statt nebeneinander - sie sind
unterschiedlich folgenreich, und nebeneinander saehen sie gleich gross aus:
**Abbrechen** (hervorgehoben, oben), **Nur aus der Liste nehmen**,
**Auch die Datei loeschen** (rot). Gibt es keine Datei, fehlt der dritte
Knopf; er waere eine leere Drohung. Bei laufenden und vorgemerkten Aufnahmen
heisst der Kopf "Aufnahme abbrechen?" und die Aufnahme wird vorher beendet.

Geprueft an einer eigenen Testaufnahme: Abbrechen laesst alle drei Eintraege
stehen, "Nur aus der Liste" nimmt den Eintrag und laesst die Datei liegen -
nachgemessen auf der Platte -, "Auch die Datei" raeumt beides weg.

Ein Anzeigefehler kam beim Durchspielen heraus: eine Aufnahme von 26
Sekunden stand als "0 Min." in der Liste und sah aus, als sei nichts
aufgenommen worden. Unter einer Minute werden jetzt Sekunden angezeigt.

Noch nicht am Geraet erprobt ist der **Dateidialog** zur Ordnerwahl - er
oeffnet ein Fenster auf dem Fernseher, und das laesst sich nicht nebenbei
ausloesen, ohne dort ein Fenster stehenzulassen. Das Eintippen des Pfades
ist geprueft.


### Aufnehmen und trotzdem weitersehen

Die Frage des Anwenders traf einen wunden Punkt: *"wie kann ich die Aufnahme
weiter laufen lassen und dabei das eigentliche Bild wieder in den Vordergrund
holen?"* Die Antwort war bis dahin "mit Escape" - und das ist keine.

Jetzt schliesst sich das Aufnahmefenster **von selbst**, sobald eine Aufnahme
startet. Wer auf Aufnahme drueckt, will weitersehen, nicht eine Liste
anstarren.

Dass sie laeuft, zeigt ein **roter Punkt oben links** im Bild, gegenueber der
Verbindungsanzeige - mit dem Sendernamen, oder "3 Aufnahmen", wenn mehrere
laufen. Er pulsiert langsam, wie an einem Aufnahmegeraet. Ein Tippen darauf
fuehrt zurueck zur Liste; das ist zugleich die Antwort auf die zweite Frage.
In der dritten Vollbildstufe, wo auch der Griff verschwindet, bleibt er weg -
dort soll nichts stehen.

**Zwei Fehler kamen beim Durchspielen heraus:**

*Der Stopp ging ins Leere.* Die Liste zeichnete sich alle fuenf Sekunden
vollstaendig neu und warf dabei ihre Knoepfe weg. Wer im falschen Augenblick
auf "Beenden" tippte, traf einen Knopf, den es nicht mehr gab - Aufnahme
gestoppt, Aufnahme lief weiter. Jetzt wird nur neu gezeichnet, wenn sich
wirklich etwas geaendert hat. Die Dateigroesse darf dabei nicht in den
Vergleich, sonst waere er wertlos: sie waechst ja staendig.

*Laufende Aufnahmen zeigten "0 MB".* Die Groesse wurde erst am Ende
festgehalten, waehrend der Aufnahme stand da eine Null, als schriebe nichts.
Jetzt wird die Datei bei jeder Abfrage nachgemessen.

### Fertige Aufnahmen werden umgepackt

*"Meine Aufnahme laesst sich nicht abspielen, es dauert ewig."* - und die
Ursache war meine eigene Entscheidung von zwei Schritten vorher.

Datei und Server waren einwandfrei: 6:43 Minuten, 1920x1080, und der Server
lieferte Bereiche in 17 bis 25 Millisekunden. Das Problem lag im Format. Ein
fragmentiertes MP4 ohne Sprungtabelle (`sidx`) zwingt den Browser, **jedes
einzelne Fragment durchzugehen**, um Dauer und Sprungpunkte zu finden -
allein in den ersten vier Megabyte steckten 14 Fragmente, bei 158 MB sind es
mehrere hundert.

Fragmentiert ist waehrend der Aufnahme richtig: der Index waechst mit, ein
Absturz kostet nur den Rest. Danach ist es falsch. Also beides: aufnehmen wie
bisher, und wenn die Aufnahme endet, ohne Neukodierung umpacken. Kostet 0,5
Sekunden fuer 158 MB.

Gemessen nach dem Umpacken: Dauer nach **279 ms** bekannt, Sprung ans Ende in
**517 ms**. Vorher musste dafuer die ganze Datei durch.

Geht das Umpacken schief, bleibt die Aufnahme wie sie war - zaeh, aber
vollstaendig. Eine Aufnahme zu verlieren, weil das Aufraeumen misslang, waere
der schlechteste aller Ausgaenge. `repariere()` holt das fuer schon
vorhandene Dateien nach.


---

## Automatisierte Tests

> **Stand 19.12.2026 — „Noch nicht angefangen" stimmt nicht mehr, die drei
> genannten Stellen aber schon.**
>
> Es gibt inzwischen **53 Prüfdateien**, alle ohne pytest, jede für sich
> ausführbar (Stand 21.12.2026: 53 von 53 grün im Lager; am 19.12. waren
> es 48). Auf der Box liegen 25 davon; dort sind 23 grün (die zwei roten
> sind Altbefunde: `test_geraete.py` braucht Flask, das dem System-Python
> fehlt, `test_stick.py` stolpert über eine Dateisortierung).
>
> Was dabei NICHT abgedeckt wurde, ist ausgerechnet die Liste unten. Keine
> einzige Prüfdatei fasst `display.py` oder `inputs/base.py` an;
> `security.py` wird nur über die Geräteliste berührt, nicht über PIN, Sperre
> und Herkunftsprüfung.
>
> Und die Lage hat sich dabei verbessert, nicht verschlechtert: Der kritische
> Fall von `display.py` — genau ein Bildschirm aktiv, aber unverändert —
> **tritt auf der Box täglich ein** und steht dort im Protokoll:
>
> ```
> 13:28:14 WARNING pluggytv.display  Nur ein Bildschirm aktiv -
>                  Fernsehmodus waere ein schwarzer Schirm ohne Rueckweg
> ```
>
> Er lässt sich dort also leichter festschreiben als damals auf dem Surface.
> Die Schätzung unten gilt unverändert.

Der ganze Umbau hatte zum Ziel, Änderungen billig zu
machen — ohne Tests bleibt jede Änderung trotzdem eine Mutprobe. Nicht alles
abdecken, sondern die drei Stellen, an denen Fehler teuer sind und die bisher
nur von Hand geprüft wurden:


- **Anzeigeerkennung** (`display.py`). Genau hier steckte der Fehler, der im
  Vorgängerprojekt sechs Skriptfassungen gekostet hat: verglichen wurde gegen
  die feste Zahl 1 statt gegen den Ausgangszustand. Der kritische Fall — genau
  ein Monitor aktiv, aber unverändert — gehört festgeschrieben.
- **Bruchteil-Sammler** (`inputs/base.py`) für Maus und Mausrad. Dass nichts
  verlorengeht, ist die Grundlage für flüssiges Zeigen.
- **Zugriffsprüfung** (`security.py`). PIN, Sperre nach Fehlversuchen,
  Herkunftsprüfung.

Schätzung: rund 150 Zeilen für den höchsten Gegenwert im ganzen Projekt.

---

## Inbetriebnahme auf dem Surface

> **Überholt am 19.12.2026: an der Wand hängt die Box, nicht das Surface.**
>
> Die drei Punkte unten betreffen Windows-Eigenheiten eines Geräts, das diese
> Rolle nicht mehr spielt. `dxcam` gibt es unter Linux nicht; die Skalierung
> von 200 % ist eine Windows-Frage; und der schwebende Knopf auf dem dunklen
> Display löst ein Problem, das die Box nicht hat — sie wird mit dem Handy
> bedient und zeigt nichts als das Fernsehbild.
>
> Der Abschnitt bleibt für den Fall stehen, dass PluggyTV wieder auf einem
> Windows-Gerät laufen soll. **Für die Box ist nichts davon zu tun.**
>
> Was von der Sache übrig bleibt, ist auf die Box übertragen und dort
> gemessen: Die Bildschirmaufnahme kostet sie 17 % verworfene Bilder; ohne
> sie sind es 0,27 %. Das ist die Zahl, die hier zählt, nicht 26,6 gegen
> 6,2 ms.

Entwickelt und gemessen wurde auf einem Laptop. Auf dem Surface an der Wand
sind drei Dinge ungeprüft:


- **dxcam** auf der dortigen Grafikeinheit — fällt sonst auf mss zurück, das
  läuft, kostet aber 26,6 statt 6,2 ms je Bild
- **Skalierung**, vermutlich 200 % — die DPI-Behandlung ist eingebaut, aber nicht
  auf einem hochauflösenden Gerät erprobt
- **Touch auf dem dunklen Display** — der eigentliche Zweck des schwebenden
  Knopfes

Dabei nicht vergessen: den alten Autostart-Eintrag deaktivieren, sonst belegen
sich beide Fassungen gegenseitig den Port. `autostart status` zeigt ihn an.

---

## macOS und Linux

> **Stand 19.12.2026 — Linux ist beantwortet, macOS gehört woanders hin.**
>
> Linux läuft seit Monaten im Dauerbetrieb auf der Box. Von den vier Fragen
> unten sind drei damit erledigt:
>
> - `pynput` setzt die Medientasten um. Bei jedem Start steht im Protokoll
>   „Eingabe-Backend: pynput (macOS/Linux)", und die Fremd-Apps (Joyn, ARD
>   und ZDF Mediathek) werden darüber bedient — sie haben keine eigene
>   Fernbedienung.
> - Die Auflösung stimmt: DisplayPort-0 auf 1920x1080.
> - Die Freigaben sind eine macOS-Frage und bleiben offen.
> - **Wayland bleibt die offene Frage**, und zwar die wichtigste des
>   Projekts. Siehe ganz oben, „Der eine neue Punkt, der wirklich offen
>   ist: X11".
>
> **macOS gehört nicht mehr hierher.** Dafür gibt es ZuseRemote als
> Nachfolgeprojekt; dort ist „läuft auch unter Linux und macOS" eine
> Anforderung von Anfang an. PluggyTV ist inzwischen eine Box mit Debian.

Die Backends sind geschrieben, aber auf diesen Systemen nie ausgeführt worden.
Zu prüfen wäre dort:


- Setzt `pynput` die Medientasten um? Unter Linux hängt das vom Desktop ab,
  unter macOS von der Systemversion.
- Liefert `mss` die richtige Auflösung bei hoher Punktdichte?
- Greifen die Freigaben unter macOS (Bedienungshilfen, Bildschirmaufnahme)?
- Unter Wayland ist das Einspeisen von Eingaben gesperrt — dort bleibt nur eine
  Xorg-Sitzung oder eine Umstellung auf uinput.

---

## Tuner: kaufen, nicht bauen

> **Entschieden und umgesetzt — Stand 19.12.2026.**
>
> Gekauft statt gebaut, wie unten empfohlen. Der Tuner steckt in der Box und
> liefert Bild: `/dev/dvb/adapter0`, Demodulator **MN88472**. Die Überlegungen
> unten bleiben als Begründung der Entscheidung stehen.
>
> Ein Nachtrag, der unten noch fehlt: Es ist ein MN88472 geworden, kein
> Si2168 — und das ist kein Schönheitsfehler, sondern bestimmt mit, welche
> Treiber und welche Firmware nötig sind.

Recherchiert am 21.10.2026, nachdem die Frage aufkam, ob sich ein eigenes
Board, ein Nachbau des Xbox-Tuners oder eine eigene Kleinserie rechnet.
Antwort auf alle drei: nein — und der Grund hat mit der Platine nichts zu tun.


### Was in der Prototyp-Box steckt

    ID 045e:02d5   Microsoft Xbox One Digital TV Tuner
    Treiber        dvb_usb_dib0700
    Demodulator    Panasonic MN88472
    Tuner          NXP TDA18250BHN/M
    Firmware       dvb-demod-mn88472-02.fw, aus Paket pve-firmware

Microsoft hat das Gerät eingestellt. Es gibt es gebraucht und als Restbestand,
als Serienteil fällt es damit aus.

### Firmwarefrei gibt es für USB nicht

Welche Demodulatoren ohne Blob arbeiten, sagt der Kernel selbst — aus den
Moduldeklarationen in `drivers/media/dvb-frontends`, Kernel 6.8:

    firmwarefrei   cxd2820r, cxd2841er, drxk, lgdt33xx, mn88443x,
                   mxl5xx, rtl2830, rtl2832, tc90522, tda100xx
    braucht Blob   mn88472, mn88473, mxl692, si2165, si2168, tda10071

Nur sitzt keiner der firmwarefreien in einem kaufbaren USB-Stick:

- **cxd2841er** steckt in PCIe-Karten (Digital Devices Cine C2/T2 V7, rund
  159 €, vom Hersteller schon als abgelöst geführt). PCIe heißt anderes
  Gehäuse — kein Thin Client.
- **cxd2820r** war im PCTV nanoStick T2 290e von 2011. Längst weg, und DVB-C
  war dort nie vollständig unterstützt, „especially QAM256" — genau das
  benutzt deutsches Kabel.
- **rtl2832** ist firmwarefrei, aber nur DVB-T. Kein T2, kein C.

Alles, was heute DVB-T2 **und** DVB-C macht, benutzt `si2168`. Der Blob ist
also nicht vermeidbar.

### Der eigentlich offene Punkt: die Lizenz des Blobs

Die Brücken-Firmware ist sauber. Nachgelesen auf der Box in
`/usr/share/doc/pve-firmware/licenses/LICENSE.dib0700`:

    "Permission to use, copy, modify, and/or distribute this software
     for any purpose with or without fee is hereby granted..."

ISC, keine Hardwarebindung. Für die **Demodulator**-Blobs — `mn88472` und
`si2168` — gibt es dagegen keinen Lizenztext: `pve-firmware` bringt 25
Lizenzdateien mit, für keinen der beiden eine. In der oberen Hälfte der
WHENCE-Datei von linux-firmware kommt kein einziger `dvb-demod-`Eintrag vor.
Verteilt werden sie über die non-free-Pakete der Distributionen und über die
private Seite eines Entwicklers (palosaari.fi). Eine dokumentierte
Weitergabeerlaubnis von Silicon Labs ließ sich nicht finden.

**Das muss schriftlich geklärt sein, bevor eine Box mit vorinstalliertem Blob
verkauft wird.** Beim Hersteller anfragen, nicht selbst auslegen.

Nebenbei: der Blob liegt auf der Prototyp-Box nur deshalb, weil sie auf
Proxmox aufsetzt. Ein saubereres Debian-Abbild braucht
`firmware-misc-nonfree` und die Komponente `non-free-firmware` in den
Paketquellen.

### Der Stick, der in Frage kommt

**Hauppauge WinTV-dualHD, Modell 01590.**

    Geräte-Kennung   2040:0265 und 2040:8265 — BEIDE im offiziellen
                     Treiber, em28xx-Karte 99 "Hauppauge WinTV-dualHD DVB"
    Brücke           Empia EM28274
    Demodulator      2x Silicon Labs Si2168-B40
    Tuner            2x Si2157-A30
    Standards        DVB-C, DVB-T, DVB-T2
    Preis            ab rund 65 € (Oktober 2026), mehrere Händler lieferbar
    Firmware         dvb-demod-si2168-b40-01.fw — liegt auf der Box schon

Vier Gründe für genau diesen:

1. Treiber **im offiziellen Kernel**, nicht als Hersteller-Patch. Beide
   Hardware-Revisionen sind erfasst, man kauft also nicht an der
   Unterstützung vorbei.
2. **Zwei Tuner.** Damit lässt sich ein Programm aufnehmen und ein anderes
   ansehen — das Verkaufsargument, das bisher nur behauptet ist.
3. DVB-C und DVB-T2 in einem Gerät; beides bedient die Software schon.
4. Der Blob, den er braucht, ist derselbe, den die Distributionen ausliefern.

**Am gekauften Gerät zu prüfen, vor dem Festlegen:** Der em28xx-Patch von 2016
unterstützte ausdrücklich nur den **ersten** Tuner. Ob der zweite inzwischen
mitläuft, sagt die Kartenliste nicht. Läuft er nicht, ist Grund 2 hinfällig —
und damit der halbe Grund für dieses Modell.

### Keine eigene Kleinserie

Gegen ein eigenes Board sprechen nicht die Stückkosten, sondern die
Einmalkosten — und die fallen unabhängig davon an, wo gefertigt wird. Die
Zahlen unten sind Größenordnungen, keine Angebote:

- **Hochfrequenz-Entwurf.** Ein DVB-Frontend ist kein Durchsteckboard:
  Impedanzen, Schirmung, EMV. Realistisch ein Ingenieurbüro, fünfstellig.
- **Zulassung.** Jede eigene HF-Platine musst du selbst konformitätsbewerten
  lassen (EMV, Funkanlagen-Richtlinie): vierstellig pro Variante im
  Prüflabor, und bei jeder Änderung wieder. Ein gekaufter Stick bringt seine
  CE-Kennzeichnung mit.
- **USB-Kennung.** Eine eigene Vendor-ID beim USB-IF kostet einmalig
  vierstellig. Die Kennung eines anderen Geräts zu benutzen ist keine Option.
- **Treiber.** Mit eigener Kennung erkennt dich kein Kernel. Es braucht einen
  Patch ins offizielle Media-Subsystem, und das dauert Monate.
- **Gewährleistung.** Bei eigener Hardware gehört dir das Ausfallrisiko. Beim
  gekauften Stick gehört es dem Hersteller.

Dagegen die Ersparnis: ein Stick für 65 € im Einzelhandel, im Einkauf
vielleicht 40 bis 50 €. Eigene Platine im niedrigen Hundertbereich vielleicht
25 bis 35 € in Teilen und Bestückung. Macht 15 bis 25 € je Gerät. Um damit
fünfstellige Einmalkosten zu tragen, müssen weit über tausend Geräte verkauft
sein, bevor der erste Euro übrig bleibt.

Schwerer als jede dieser Zahlen wiegt: **der Tuner ist nicht, wo der Wert
dieses Produkts liegt.** Der liegt in der Software und in der Einrichtung beim
Kunden. Entwicklungsgeld in ein eigenes Tuner-Board zu stecken kauft nichts,
was der Kunde sieht.

Eine eigene Kleinserie ergibt Sinn — aber als Kleinserie der **Box**, nicht
des Tuners: gekauftes Tunermodul innen verbaut, nach außen ein Gerät. Dann
bleibt die Zulassung eine Bewertung der Baugruppe statt einer Neuentwicklung.

### HEVC braucht nur die Antenne — gemessen am 24.10.2026

Beim Suchen nach Serienhardware hatte ich „HEVC in Hardware“ zur harten
Forderung erklärt. Das gilt nur mit einer Einschränkung, und die ist
groß:

| Quelle | Codec | braucht HEVC? |
|---|---|---|
| **DVB-T2** (Antenne, Deutschland) | HEVC Main10 | **ja** |
| **DVB-C** (Kabel) | H.264 / MPEG-2 | nein |
| **die mitgelieferten Streams** | **H.264** | **nein** |

Die letzte Zeile ist gemessen, nicht vermutet: `ffprobe` über vierzehn
lebende Sender der Liste — BR Nord, BR Süd, HR, MDR dreimal, NDR viermal,
RBB zweimal, SR, SWR — ergab **ausnahmslos `h264`**. Kein einziger HEVC.

**Daraus folgt für den Einkauf:** Eine Box, die IPTV und Kabel bedient,
braucht kein HEVC. Erst wenn **Antennenfernsehen zum Verkaufsargument**
wird, ist es Pflicht — und kostet dann den Sprung von der Jaguar- auf die
Gemini-Lake-Generation, am Gebrauchtmarkt rund 25 bis 30 € je Gerät.

Das ist keine technische, sondern eine **Produktentscheidung**: Was steht
auf der Packung? Steht dort „Antenne“, kostet jede Box 30 € mehr. Steht
dort nur „Internet und Kabel“, reicht ein Vierkerner der alten Generation
— und vier Kerne statt zwei sind ohnehin der größere Gewinn, weil die
verworfenen Bilder beim gleichzeitigen Aufnehmen daran hängen und nicht am
Codec.

### Was daraus für das Produkt folgt

**Den Tuner mitverkaufen.** Damit lösen sich drei Dinge gleichzeitig:

- die Zulassung, weil das gekaufte Gerät seine Kennzeichnung mitbringt
- die Firmware-Lizenz, weil der Blob dann zusammen mit Hardware reist, die du
  selbst lieferst — die Situation, die solche Lizenzen vorsehen
- die Beschaffung, weil ein Modellwechsel das Produkt nicht anfasst

Die Zusage heißt dann „läuft mit dem Tuner, den wir mitliefern" statt „läuft
mit jedem Tuner". Das ist auch die ehrlichere.

Nicht dringend: die DVB-Wiedergabe ist noch nie mit echtem Bild gesehen
worden, dafür fehlt eine Kabeldose. Beantwortet sein sollte die Lizenzfrage
aber, bevor DVB schriftlich zum Verkaufsargument wird.

### Und selbst löten?

Naheliegende Frage, wenn die Einmalkosten das Problem sind. Sie ändert aber
nur den Fertigungsposten, und der ist der kleinste.

**Unverändert bleiben** der Hochfrequenz-Entwurf (Löten ist Fertigung, nicht
Entwicklung) und die Zulassung. Letztere wird sogar schwieriger: eine
Konformitätsbewertung setzt voraus, dass das geprüfte Muster für die Serie
steht. Handgelötete Platinen unterscheiden sich in Lotmenge, Bauteillage und
Masseführung — ist jedes Gerät ein Einzelstück, ist das Prüfmuster nicht
repräsentativ.

Dazu das Praktische. Si2168, Si2157 und MN88472 sitzen in leadless Gehäusen
mit den Anschlussflächen **unter** dem Bauteil. Mit dem Kolben ist da keine
einzige erreichbar — das ist Reflow mit Schablone und Paste, kein Löten. Und:

- Die Lötstellen liegen unter dem Chip, prüfen heißt röntgen.
- Ein Tunerfrontend gehört unter ein Abschirmblech, das mitgelötet werden muss.
- HF-Leistung sieht man nicht am Bauteil. Jedes Gerät müsste durchgemessen
  werden: rastet es ein, welches C/N schafft es? Beim gekauften Stick hat das
  der Hersteller getan.
- Datenblätter solcher Demodulatoren gibt es üblicherweise nur unter
  Geheimhaltungsvereinbarung — ohne Geschäftsbeziehung kommt man nicht
  einmal an die Unterlagen. Vor einem Versuch nachzuprüfen.

Die Rechnung, die es entscheidet: Paste, rund dreißig Bauteile setzen,
Reflow, prüfen, Buchsen und Abschirmung, durchmessen — ein bis zwei Stunden
je Platine. Die eigene Stunde mit 40 € angesetzt, konservativ für jemanden,
der sonst die Software dieses Produkts schreibt:

    selbst gelötet   60-80 € eigene Zeit + 25-35 € Teile
    gekauft          65 €, fertig, geprüft, CE-gekennzeichnet

Also unter Mindestlohn bezahlt, um ein Teil zu ersetzen, das es fertig gibt —
und die Entwicklungs- und Zulassungskosten fallen trotzdem an. Die Stunde
fehlt dann an der Software, und dort ist sie das Vielfache wert.

**Wo Selbstlöten sich lohnt:** Prototypen und Einzelstücke uneingeschränkt.
Und alles Unkritische um das Modul herum — Adapterplatinen,
Stromverteilung, Taster- und Infrarotplatine, Frontblende, Kabelbäume,
Montage. Das macht aus einem gekauften Modul erst die eigene Box, und dort
spart die eigene Arbeit in einer Kleinserie wirklich Geld.

## Antennenempfang: was gemessen ist, und was die Messung wert ist

Stand 24.10.2026, Xbox-One-Tuner an der Prototypbox, passive Antenne
draußen auf dem Baugerüst.

### Der graue Bildschirm hatte drei Ursachen, und keine war der Empfang

**1. Die Abspielliste war leer.** `bereit()` prüfte nur, ob
`index.m3u8` existiert und nicht leer ist. ffmpeg schreibt die fünf
Kopfzeilen aber, sobald der Muxer anläuft — lange vor dem ersten Segment.
Der Abspieler bekam 122 Byte ohne einen einzigen Eintrag, fand nichts zum
Holen und gab mit „level empty" auf. Weil er deshalb nie ein Segment
abrief, hielt die Wache den Strom für unbeachtet und beendete ihn nach
50 Sekunden. Jetzt zählt erst ein `#EXTINF` als bereit.

**2. Der Abspieler hatte zu wenig Geduld.** Bis zur ersten tragfähigen
Liste vergehen gemessene 8,8 Sekunden: Tuner einrasten, dann zwei
Sekunden Bild sammeln. hls.js bricht nach seinen voreingestellten
10 Sekunden ab. Knapp daneben ist auch vorbei — und der Wiederholversuch
bekam dann `409 Sender belegt`, weil die erste Anfrage den Tuner noch
hielt. Jetzt 30 Sekunden.

**3. Der Prüflauf vergiftete die Senderliste.** Scheitert die Wiedergabe,
meldet der Abspieler das zurück, und der Sender wird als `dead`
markiert und ausgeblendet. Alle 41 Antennensender standen so auf
„liefert kein Bild" — wegen Fehler 1. Nach einer erfolgreichen Wiedergabe
korrigiert sich das von selbst; bis dahin hilft „tote Sender einblenden".

Nachweis, dass die Kette danach trägt: 16 Segmente in 30 Sekunden,
19,9 MB, **5,31 MBit/s** an den Abspieler geliefert.

### Vier Fehler in der Bewertung des Signals

Alle vier haben an einem Tag eine falsche Antwort erzeugt. Sie sind in
`tests/test_signalurteil.py` einzeln festgenagelt.

1. **Die letzte Statuszeile zählte.** Auf 506 MHz schwankte die
   Paketfehlerrate zwischen 0 und 109x10^-3; die letzte Zeile meldete
   zufällig 0, und die Frequenz bekam „gut — trägt ein stabiles Bild",
   während der Fernseher grau blieb. Jetzt zählt der schlechteste Moment.
2. **Zeilen aus der Abstimmphase zählten mit.** Weil der schlechteste
   Wert gilt, griff sich die Auswertung genau deren Unsinn: 690 MHz
   bekam einmal „C/N 2,0 dB" und kurz darauf „20,5 dB", bei
   unveränderter Antenne. Jetzt nur noch eingerastete Zeilen.
3. **Der Blockverlust wurde je Statuszeile gerechnet, nicht je Sekunde.**
   dvbv5-zap schreibt nur etwa alle sieben Sekunden eine Zeile. In zwölf
   Sekunden kamen vier — das vervierfachte jede Rate. Jetzt über die Uhr.
4. **Der UCB-Zähler springt zurück.** Beim Neuabstimmen fängt er von vorn
   an: in einer Sitzung 743515, kurz darauf 491. „Letzter minus erster"
   zog Werte aus zwei Zählungen voneinander ab. Jetzt werden nur echte
   Zuwächse summiert.

Daraus folgte auch die Messdauer: sechs Sekunden liefern oft nur **eine**
Statuszeile, und aus einer Zeile lässt sich weder ein schlechtester
Moment noch ein Verlust ablesen. `ABSTIMM_SEKUNDEN` steht jetzt auf 12.
Der Suchlauf dauert damit doppelt so lang. Er läuft einmal bei der
Einrichtung; ein falsch bewerteter Sender ärgert jeden Abend.

### Was an diesem Standort wirklich ankommt

| MHz | Inhalt | Befund |
|-----|--------|--------|
| 482 | französisch (M6) | schwankend, zeitweise brauchbar |
| 506 | französisch (TF1) | in **jeder** Messung gestört, PER 2–38 % |
| 594 | deutsch DVB-T2 | zeitweise makellos, zeitweise schwer gestört |
| 650 | französisch | durchgehend unbrauchbar, PER 90–100 % |
| 690 | französisch (France 2) | meist zu schwach |

Der wichtigste Befund ist nicht eine einzelne Zahl, sondern die
**Schwankung**: 594 MHz war um 11:55 über dreißig Sekunden makellos
(UCB konstant 491, PER 0) und um 12:25 schwer gestört (UCB +826, +508,
+3473, PER bis 55 %) — ohne dass jemand die Antenne angefasst hätte.

Was daraus folgt:

* **Für das Produkt:** Ein einmaliges Urteil aus dem Suchlauf trägt bei
  einer schwankenden Antenne nicht. Die Wiedergabe weiß es besser und
  korrigiert den Status ohnehin — dieser Weg ist der richtige, nicht ein
  schärferer Suchlauf.
* **Für diesen Standort:** Die passive Antenne auf dem Gerüst reicht für
  die französischen Sender nicht. Eine gerichtete Außenantenne, auf den
  Sender ausgerichtet, ist der nächste Schritt — nicht mehr Software.
* **Für die Hardware-Entscheidung:** Verlässlich ist hier nur der
  deutsche DVB-T2-Multiplex, und der ist HEVC. Die Rückfallebene
  „HEVC nach H.264 übersetzen" ist damit kein Nebenschauplatz, sondern
  der Hauptweg — und sie verlangt eine Maschine mit Quick Sync.

### Nebenbefund: die Seite heilt sich jetzt selbst

Am selben Tag stand auf dem Fernseher die rohe HTML-Seite ohne jede
Gestaltung: nackte Schaltflächen, der Abspieler mit seinen eigenen
Knöpfen, alles untereinander in der Ecke. Die Seite hatte sich während
eines Serverneustarts neu geladen; das HTML kam durch, die beiden
Stylesheets fielen in die 62 Sekunden, die der Server zum Einlesen der
Programmdaten braucht. Der Browser nahm das hin und versuchte es nie
wieder — bis jemand F5 drückte. An einem Fernseher an der Wand drückt das
niemand.

Jede Stylesheet-Datei trägt jetzt eine Nachweisvariable, und `tv.html`
prüft beim Aufbau, ob beide angekommen sind. Fehlt eine, lädt die Seite
sich selbst neu, mit wachsendem Abstand bis zu einer halben Minute.
Gemessen: mit entferntem `tv.css` fiel die Seite auf 110 CSS-Regeln und
`bereit 1`; nach dem Zurücklegen der Datei stand sie **ohne jeden
Eingriff** wieder bei 311 Regeln und `bereit 4`.

### Werkzeug: die Seite befragen statt fotografieren

`werkzeuge/box-seite.py` spricht über den Debug-Anschluss von Chrome mit
der Seite auf dem Fernseher und sagt, was wirklich geladen ist. Zwei
Fehlschläge an einem Tag haben es nötig gemacht: ein Foto verriet nicht,
dass ein Stylesheet fehlte, und ein `xdotool`-Tastendruck ging ins Leere,
weil der Kioskbrowser den Eingabefokus nicht hatte — der Versuch sah
danach aus, als wäre nichts kaputt gewesen.

## Antennenfernsehen im Browser: warum Durchreichen nicht genügt

Stand 24.10.2026, nachmittags. Am Vormittag waren fünf Fehler zwischen
Tuner und Bildschirm behoben, das Signal war sauber (TF1: C/N 23,9 dB,
PER 0, kein Blockverlust) — und der Fernseher blieb grau. Der sechste
Grund lag nicht in unserer Verarbeitung.

### Der Befund

```
ffprobe TF1:   field_order = tt      r_frame_rate = 50/1
                                     avg_frame_rate = 25/1
```

**Französisches TNT HD sendet 1080i25, im Zeilensprungverfahren.** Chromes
H.264-Dekodierer kann Halbbilder nicht. Im Browser mitgeschnitten:

```
Spuren:  video=avc1.640028, audio=mp4a.40.5
gepuffert sn=94, sn=95
PIPELINE_ERROR_DECODE: Failed to send video packet for decoding
```

Der Anwender sah genau diese zwei Segmente als „ein kurzes Bild". Danach
war Schluss. Zwei Irrwege davor, beide ausgeschlossen: die deklarierte
H.264-Stufe (4.0 statt nötiger 5.1 — behoben, half nicht) und die
Referenzbild-Fehler beim Dekodieren einzelner Segmente (normal, weil die
Vorbilder im vorigen Segment liegen).

### Damit ist Umwandeln der einzige Weg zum Bild

| Verfahren | Geschwindigkeit | Bilder/s |
|---|---|---|
| Software, x264 veryfast + yadif | **0,40×** | 9,3 |
| **Grafikeinheit, VAAPI** | **1,84×** | **43** |
| nur Dekodieren (VAAPI) | 2,39× | 56 |

0,4-fach heißt: Der Rückstand wächst mit jeder Sekunde, kein Puffer hilft.
Die Grafikeinheit trägt es mit 84 % Luft — und zwar die **vorhandene**
Box, nicht erst neue Hardware. Unter Last gemessen: ffmpeg 22 % CPU,
Chrome 66 % (Dekodieren und Darstellen kosten mehr als das Umwandeln).

### Fragmentiertes MP4 statt Transportstrom

Nach dem Umbau lieferten die Segmente zwar h264, aber:

```
profile=unknown   width=0   height=0   level=-99
hls.js: "Found no media in msn 5"
```

Ein Kodierer schreibt die Bildparameter (SPS/PPS) nur **einmal** an den
Anfang des Stroms. Im Transportstrom muss sie jedes Segment selbst
mitbringen, sonst kann dort niemand einsteigen. `-bsf:v dump_extra` half
nicht. Fragmentiertes MP4 löst es an der Wurzel: Die Parameter stehen in
`init.mp4`, auf die die Abspielliste mit `#EXT-X-MAP` verweist.

Nachweis nach dem Umbau, TF1 im Browser der Box:

```
Spuren:   audiovideo = mp4a.40.2, avc1.644028  video/mp4
gepuffert sn=1 bis sn=22, ununterbrochen
bild=1920x1080   bereit=4
```

### Was das für die Hardware heißt

Die Grafikeinheit dieser Box (Kabini, UVD) kann laut `vainfo`:

```
MPEG2, VC1, H.264 (dekodieren UND kodieren), VideoProc
```

**Kein HEVC — weder dekodieren noch kodieren.** Damit:

* **Französisches TNT HD (H.264, 1080i)** läuft auf der vorhandenen Box.
  Entflechten und Neukodieren in der Grafikeinheit, 1,84-fach.
* **Deutsches DVB-T2 (HEVC, 1080p50)** läuft dort nicht. Bliebe nur
  Dekodieren in Software, und das ist auf zwei Jaguar-Kernen
  aussichtslos — siehe die 0,40× oben, die schon für H.264 galten.

Wer beide Normen will, braucht eine Maschine mit HEVC-Dekodierung in
Hardware. Die FUTRO S740 (Celeron J4105, UHD Graphics 600, Quick Sync)
kann HEVC dekodieren und H.264 kodieren — genau die Kombination, die hier
gebraucht wird. Preis zum Zeitpunkt der Messung: 39 €.

**Gekauft am 24.10.2026** für 45,55 €, Lieferung 27.–29. Oktober.

Abnahme beim Eintreffen, in dieser Reihenfolge — der dritte Punkt
entscheidet, ob das Gerät seinen Zweck erfüllt:

1. `lscpu` — ist es wirklich ein **J4105** mit vier Kernen? (Der S740
   wurde auch mit schwächeren Varianten verkauft.)
2. `vainfo --display drm --device /dev/dri/renderD128` — steht dort
   **`VAProfileHEVCMain`** mit `VAEntrypointVLD`?
3. **Messung** HEVC 1080p50 → H.264, entflochten. Muss über **1,0×**
   liegen. Zum Vergleich der S920: 0,24× rechnerisch, also viermal zu
   langsam.
4. WLAN-Modul vorhanden? Nicht ab Werk — und die Box nutzt WLAN als
   Rückfall, wenn das Kabel gezogen wird.
5. RAM und SSD-Größe. Üblich sind 4 GB und 8–16 GB M.2; die 8 GB sind
   für Aufnahmen zu klein.

**Was auch das Gerät nicht löst:** zwei DisplayPort, kein HDMI, und nur
DP 1.2a. CEC über DisplayPort gibt es erst ab 1.3 — der Fernseher lässt
sich damit weiterhin nicht einschalten. Dafür bleibt der Infrarotweg die
naheliegende Lösung.

### Aufnehmen von Antennensendern

Seit 24.10.2026 möglich — vorher scheiterte **jede** Aufnahme eines
Antennensenders, weil der Rekorder die Adresse `/dvb/<kennung>/…` als
Dateipfad las. Gemessen nach dem Umbau: 42,8 MB in 60 s, h264 1920×1080
progressive mit AAC, Tuner danach freigegeben.

Die Wache des Tuners **fragt** jetzt beim Rekorder nach, ob auf diesen
Sender aufgenommen wird, statt sich das melden zu lassen. Der
Unterschied ist nicht akademisch: `aufnahme_melden()` gab es seit dem
ersten Entwurf und wurde nie aufgerufen — eine laufende Aufnahme wäre
nach 50 Sekunden als „unbeachtet" abgeschaltet worden.

**Noch offen:** aufnehmen, *während* man einen anderen Sender sieht. Mit
einem Tuner geht das nur innerhalb desselben Multiplexes; alles andere
braucht ein zweites Empfangsteil.

### Nebenbefund: eine Klammer

```
WARNING pluggytv.server  Befehl 'tv' fehlgeschlagen:
                         'int' object is not callable
```

`display_count()` statt `display_count` — eine Eigenschaft mit Klammern
gelesen. Die Ausnahme flog, **bevor** die Absage an die Fernbedienung
hinausging; die schickte deshalb ihre Ersatztaste nie, und die
Pfeiltasten taten nichts, solange kein Portal offen war.
`tests/test_eigenschaften.py` schließt diese Fehlerart jetzt aus.

---

## Die Entflechtung entscheidet über mehr als die Bildqualität

**Aufgefallen am 19.12.2026 abends, an 3Sat.** Der Anwender fragte: „was
ist mit 3sat los? nur das logo habe ich gesehen. und der sender wird
entflochten startet dann aber nicht."

Der Sender war in Ordnung: Quelle antwortete mit HTTP 200 in 0,38 s,
Programmdaten exakt zugeordnet, kein Fehlervermerk. Kaputt war der
Eintrag.

### Was wirklich geschah

3Sat stand seit dem 10.12. als verwoben in der Liste — Befund „150 von
151 Bildern verwoben (BFF 150)". Nachgemessen am 19.12., erst von Hand
und dann von der Box selbst:

```
Multi frame detection:  TFF 0   BFF 0   Progressive 1001   Undetermined 1
Stream:                 1280x720, 50 fps, progressive
Kammprüfung der Box:    0 von 151 Bildern verwoben
```

3Sat sendet 720p50. Dort gibt es nichts zu entflechten. Der Befund vom
10.12. war falsch.

Die Folge war aber kein Schönheitsfehler, sondern ein toter Sender. Die
Umwandlung mit `yadif` und `libx264` wurde auf der Box gemessen:

```
25 s Material  →  49 s Rechenzeit   =  0,51× Echtzeit
```

Ein Live-Signal holt das nie ein. Im Protokoll zweimal:

```
Entflechter fuer 3Sat gibt auf: keine Playlist in 20 s
```

Und beim dritten Mal nicht einmal das: Der Entflechter lief **sieben
Minuten** mit halber Geschwindigkeit weiter, ohne aufzugeben. Der
Zuschauer sah die ganze Zeit das Logo.

### Drei Annahmen, die sich als falsch erwiesen

**1. „Eine Umwandlung auf sauberem Material schadet nichts."** So steht
es im Docstring von `kamm_messen`, und für den *Filter* stimmt es:
`yadif=deint=interlaced` lässt progressive Bilder unangetastet. Für die
*Kette* stimmt es nicht. Entflechten heißt immer auch neu kodieren, ganz
gleich wie viele Bilder der Filter anfasst. Eine Fehlmessung kostet also
nicht Rechenzeit, sondern den Sender.

**2. „Das Kennzeichen darf haften, weil Material wechselt."** Der
Gedanke ist richtig — Kammartefakte hängen am Material, nicht am Sender.
Die Umsetzung ist eine Einbahnstraße: in `channels.py` steht

```python
je = kanal.kamm_je_verwoben or verwoben
```

Hundert saubere Messungen können das `True` nicht zurücknehmen. Nur die
Wahl des Betreibers kann es. **Ein Kunde kennt diesen Schalter nicht.**

**3. „Die 20-Sekunden-Wache fängt den Fall ab."** Sie prüft den Anlauf.
Für „läuft, kommt aber nicht hinterher" gibt es keine Wache. Genau das
ist der Zustand, in dem die Box sieben Minuten lang blieb.

### Wen es trifft

Am 19.12. standen 8 Sender auf „wird entflochten", 10 waren je als
verwoben gemessen worden. Die acht laufenden sind alle **1024x576** —
RTL, RTL ZWEI, VOX, ntv, ProSieben, Kabel Eins, DMAX. Bei dieser
Auflösung trägt die Box die Umwandlung.

Gescheitert ist 3Sat mit **1280x720 bei 50 Bildern**.

Die Regel lautet damit: **je besser der Sender, desto sicherer der
Ausfall.**

### Volksmusik TV: derselbe Ausfall, aber aus dem umgekehrten Grund

Noch am selben Abend nachgemessen, und der Fall liegt anders als bei
3Sat — er ist der schwerere von beiden.

```
Befund vom 12.12.      93 von 151 Bildern verwoben (TFF 93, progressiv 58)
Messung am 19.12.       0 von 151 Bildern verwoben
Auflösung              1920x1080
Umwandlung             25 s Material -> 36 s Rechenzeit  =  0,69x Echtzeit
```

**93 von 151 bei TFF ist keine Fehlmessung.** Dieser Sender führt
wirklich zeitweise verwobenes Material; an jenem Abend lief dort gerade
etwas Progressives. Genau dafür ist der haftende Merker gedacht, und
hier hat er recht.

Nur kann die Box nicht danach handeln. 0,69× ist zwar schneller als die
0,51× bei 3Sat — weil 25 statt 50 Bilder je Sekunde zu kodieren sind —,
aber immer noch unter eins. Damit ist der Sender **in beiden Zuständen
unspielbar**: wenn er verwoben sendet, weil die nötige Entflechtung
nicht gelingt; und wenn er progressiv sendet, weil der haftende Merker
die Umkodierung trotzdem erzwingt.

**Das ist der wichtigere der beiden Fälle.** Bei 3Sat war die Messung
falsch — ein Fehler, den bessere Software beheben kann. Hier ist die
Messung richtig, und die Hardware kann trotzdem nicht, was der Entwurf
verlangt. Dagegen hilft keine Umkehrbarkeit und keine Wache, sondern nur
eine Maschine, die in Hardware kodiert.

Am 19.12. um 23:05 auf `nie` gestellt — nicht weil der Befund falsch
wäre, sondern weil ein Sender mit Kammartefakten mehr wert ist als
einer, der gar nicht läuft. Auf einem Gerät mit Quick Sync wäre diese
Wahl nicht nötig.

### Was daraus für Boxen folgt, die verkauft werden

**Hardware-Kodierung ist Voraussetzung, nicht Kür.** Bisher war Quick
Sync die Antwort auf HEVC. Sie ist auch die Antwort auf Belastbarkeit:
Mit 1,84× statt 0,51× kostet eine Fehlmessung Rechenzeit statt eines
Senders. Die Abnahmemessung der S740 — „muss über 1,0× liegen" —
entscheidet deshalb mehr als nur über DVB-T2.

**Die Entscheidung muss umkehrbar werden.** Statt eines haftenden
Wahrheitswerts eine Messgeschichte: „3 von 12 Messungen verwoben". Dann
findet ein fehlgemessener Sender von allein zurück, ohne dass jemand
einen Schalter kennen muss. Der haftende Wert bleibt sonst eine Falle,
die mit jeder Messung nur zuschnappen, nie aufgehen kann.

**Die Box muss sagen, wenn sie nicht hinterherkommt.** Eine Wache, die
die erzeugte Spielzeit je Sekunde misst und bei dauerhaft unter 1,0×
einblendet: „3Sat braucht eine Entflechtung, die diese Box nicht in
Echtzeit schafft. Ohne Entflechtung abspielen?" Ein Druck, erledigt. Aus
einem Rätsel wird eine Entscheidung — und aus einem stummen Ausfall ein
Satz, den der Kunde versteht.

**Messung und Wiedergabe müssen dieselbe Variante treffen.**
`kamm_messen` ruft ffmpeg ohne `-map` auf. 3Sat bietet drei Varianten an:
640x360 und 960x540 mit 25 Bildern, 1280x720 mit 50. Welche gemessen
wurde, steht im Befund nicht — eine falsche Beurteilung lässt sich also
nicht nachvollziehen. Dieselbe Falle hat im Oktober schon die
Dekodier-Messungen verfälscht: ffmpeg griff sich aus der HLS-Liste die
erste Variante, und gemessen wurde unbemerkt 640x360.

### Sofortmaßnahme vom selben Abend

**3Sat und Volksmusik TV** stehen jetzt auf `entflechten_wahl = nie`.
Das ist keine Umgehung, sondern der dafür vorgesehene Hebel — „die Wahl
des Betreibers geht vor".

Die Gründe sind allerdings verschieden, und der Unterschied ist der
Kern dieses Abschnitts:

* **3Sat** — der Befund war falsch, der Sender ist progressiv. Hier
  stellt die Wahl den richtigen Zustand her.
* **Volksmusik TV** — der Befund war richtig. Hier wird eine nötige
  Entflechtung abgeschaltet, weil die Box sie nicht leisten kann.
  Kammartefakte im Bild sind der Preis.

Damit werden auf der Box noch sieben Sender entflochten, alle mit
1024x576. Bei dieser Auflösung trägt sie die Umwandlung.

**Für ein verkauftes Gerät ist beides keine Antwort.** Niemand wird im
Haus des Kunden einen Sender nachmessen, und niemand sollte zwischen
„läuft nicht" und „läuft mit Streifen" wählen müssen.

---

## Ton aufs Handy — gebaut am 20.12.2026

**Erledigt.** Entworfen am 19.12., gebaut und am Gerät bewiesen in der
Nacht zum 20.12. (Commit „Der Systemton der Box geht aufs Handy"). Der
Abschnitt bleibt stehen, weil die Begründungen weiter gelten — was
unten als Überlegung steht, ist jetzt Code in `pluggytv/ton.py`.

Der Anwender hat den Schalter eine Minute nach dem Aufspielen selbst
angetippt; sein Handy wählte Opus. Gemessen kostet der Ton **6 bis 8 %
eines Kerns**, unabhängig von der Bitrate.

> **Noch nicht gemessen:** Ton *und* Entflechtung zugleich. In der Nacht
> zum 20.12. lief SAT.1, das nur umgepackt wird (7,8 % eines Kerns), nicht
> entflochten. Einzeln kostet die Entflechtung rund 60 %; ob beides
> nebeneinander passt, ist damit nicht beantwortet.

Die Idee des Anwenders: *„man geht vor die Tür zum Rauchen oder an den
Grill auf den Balkon und kann dann nicht nur bild sehen sondern auf
wunsch auch ton hören."*

Das Handy wird damit zum kabellosen Zweitfernseher — und abends zum
Kopfhörerweg, ohne den Fernseher im Wohnzimmer stummzuschalten.

### Übertragen wird der Systemton, nicht der Sendestrom

Der naheliegende Weg wäre, dem Handy dieselbe HLS-Liste zu geben, die
der Fernseher spielt. Er trägt nicht:

* **Meistens gibt es sie gar nicht.** Nur wenn der Entflechter läuft,
  liegt auf der Box eine Playlist. Ein progressiver Sender ohne
  Zeitversetzung geht unmittelbar vom Sendernetz in den Browser — am
  19.12. an 3Sat nachgesehen, kein ffmpeg beteiligt.
* **Bei Antennensendern ist es unmöglich.** Dort zeigt die Adresse auf
  die Box, und der Tuner ist einer. Eine zweite Verbindung bekäme
  `409 Sender belegt`.
* **Netflix und Joyn fielen heraus.** Die laufen in einer Fremd-App,
  nicht im Portal.

Der Systemton löst alle drei auf einmal: Was aus dem HDMI-Ausgang kommt,
kommt mit — Fernsehportal, Antenne, Mediathek, abgespielte Aufnahme,
Fremd-App.

### Was er kostet — gemessen auf dem S920

ffmpeg liest `pulse`, `libopus` und `aac` sind vorhanden, und die
Monitorquelle des HDMI-Ausgangs steht bereit
(`alsa_output.pci-0000_00_01.1.hdmi-stereo.monitor`).

```
Opus  64k    1,32 s CPU für 15 s  =  8 % eines Kerns     63 kbit/s
Opus  96k    1,32 s CPU für 15 s  =  8 %                 92 kbit/s
Opus 128k    1,39 s CPU für 15 s  =  8 %                123 kbit/s
```

Acht Prozent, und die Bitrate ändert daran nichts — die Arbeit steckt im
Abgreifen, nicht im Kodieren. Zum Vergleich: ein umpackender Entflechter
kostet 7 bis 10 %. Die Bandbreite ist für WLAN ohne Bedeutung.

### Vier Entscheidungen, jede mit ihrem Grund

**1. Ein gewöhnliches `<audio>`-Element, nicht der WebSocket.** Der Fall
ist „Handy in der Tasche, Bildschirm gesperrt". Ein von JavaScript
gefütterter Strom stirbt in diesem Moment, besonders auf iOS. Ein
Medienelement spielt weiter und bringt die Bedienung im Sperrbildschirm
mit.

**2. HLS mit AAC, nicht Opus in WebM.** Opus spielt Chrome auf Android,
iOS Safari nicht. HLS mit AAC spielt beides. Der Preis sind etwa sechs
Sekunden Verzögerung — auf dem Balkon ohne Bedeutung, denn dort gibt es
nichts, womit sich vergleichen ließe.

> **So ist es nicht gebaut worden — überholt am 20.12.2026 abends.** Der
> Anwender meldete: *„der ton kommt nicht in echtzeit auf dem handy
> an."* HLS wäre der Umweg gewesen; gebaut sind **zwei unmittelbare
> Ströme**, und der Browser wählt selbst (siehe `WEGE` in `ton.py`):
> Ogg/Opus, wo der Browser es kann, ADTS/AAC für iOS Safari. Die
> Erkennung steht in `remote.js`.
>
> Die sechs Sekunden gibt es damit nicht. Gemessen am Abstand der
> ankommenden Brocken: **1000 ms vorher, 22 ms nachher** (Commit
> `a6c0006`). Drei Puffer waren schuld, jeder für sich harmlos:
>
> * Der **Ogg-Packer** sammelt voreingestellt eine volle Sekunde in eine
>   Seite — `-page_duration` steht ab Werk auf 1000000 µs, gedacht für
>   Dateien. Jetzt 20000 µs, so lang wie ein Opus-Rahmen ohnehin ist.
> * `read(4096)` **wartet**, bis der Puffer voll ist; bei 96 kbit/s ist
>   das eine Drittelsekunde. Jetzt `read1()`, das nimmt, was da ist.
> * **PulseAudio** gab zu große Häppchen heraus. Jetzt
>   `-fragment_size 3840`, also genau 20 ms bei 48 kHz in stereo.
>
> ADTS kennt keine Seiten; dort war nichts zu bremsen. Der Mangel traf
> also nur Opus — und damit nur Android.

**3. Der Schalter sitzt neben „Video anzeigen", nicht bei der
Zeitversetzung.** Beide beantworten dieselbe Frage: *was geht ans
Handy*. Die Zeitversetzung betrifft dagegen das Bild am Fernseher.

**Und er gilt genau umgekehrt wie der für das Bild.** Bei `opt-video`
steht: „Ob es tatsächlich fließt, entscheidet zusätzlich der offene
Reiter — siehe videoPruefen()." Für ein Bild ist das richtig: Wer nicht
hinsieht, braucht es nicht. Für den Ton wäre es das Gegenteil von
brauchbar — er soll gerade dann laufen, wenn niemand hinsieht. Dieser
Unterschied gehört als Kommentar an **beide** Schalter, sonst überträgt
der nächste Leser die Logik des einen auf den anderen.

**4. Der Schalter wird nie gespeichert.** Wer Ton will, setzt das
Häkchen jedes Mal neu. Das ist kein Mangel, sondern die Lösung eines
Problems: Browser lassen Ton nur nach einer Berührung anlaufen, und der
Klick auf die Checkbox **ist** diese Berührung. Wird die Wiedergabe im
`change`-Ereignis gestartet, läuft sie sofort — ohne einen zweiten Knopf
und ohne ein „Antippen zum Hören" wie im Portal.

Ein gespeichertes Häkchen stünde beim nächsten Öffnen auf „an", ohne
dass jemand getippt hätte, und der Browser bliebe stumm. Deshalb bewusst
ohne `checked`, wie bei „Video anzeigen".

### Was dazugehört, aber noch nicht gemessen ist

* **Ton und Entflechtung gleichzeitig.** Einzeln liegen 8 % und 60 %
  eines Kerns vor, zusammen nicht. Neben Chrome könnte es eng werden.
* ~~**Eine Leerlaufwache**, wie der Entflechter sie hat: Hört niemand
  mehr zu, hört der Ton auf. Sonst läuft er die Nacht durch.~~
  **Braucht es nicht.** Jeder Zuhörer bekommt seinen eigenen ffmpeg, und
  der endet, wenn die Verbindung schließt — steht so in `ton.py`. Die
  Leerlaufwache des Entflechters gibt es nur, weil der Entflechter einen
  gemeinsamen Strom für alle schreibt.
* **Welches Handy.** Stünde fest, dass nur Android im Haus ist, wäre
  Opus in WebM der kürzere Weg mit weniger Verzögerung.

---

## Bezahldienste, Bildgröße und eine Erweiterung — gebaut am 21.12.2026

**Erledigt.** Sechs Commits an einem Tag, jeder am Gerät nachgesehen:
`9787f65` vier weitere Dienste, `07e4e13` die Bildgröße im Portal,
`83aee5b` die Nachprüfung nach zwei Minuten, `150d73b` dieselbe
Einblendung in den Fremd-Apps, `40d2796` der PIN-Knopf räumt die App
beiseite, `5a5f72b` die Erweiterung hält sich aus dem Portal heraus.

### Sieben Dienste statt drei

Der Auftrag des Anwenders: *„folgende apps genau so in der selben art wie
joyn integriert werden; Netflix, Waipu TV, Disney+, Amazon Prime Vodeo/
Fire TV."*

Dazugekommen sind vier Einträge in `_standard_apps()` — kein Umbau,
sondern genau das, wofür die Liste eine Liste ist. Drei Dinge waren dabei
zu klären:

**„Fire TV" gibt es bewusst nicht.** Das ist Amazons Gerät und
Betriebssystem, keine Webseite, die sich öffnen ließe. Was man davon im
Browser bekommt, ist Prime Video — und das steht jetzt in der Liste.

**Die Adresse von waipu.tv war die naheliegende falsche Fährte.**
`www.waipu.tv` antwortet, `web.waipu.tv` **nicht**. Am 21.12.2026
geprüft.

**Der Kopierschutz entscheidet, nicht die Rechenleistung.** Am 21.12.2026
auf der Box über `requestMediaKeySystemAccess` gemessen:

```
com.widevine.alpha / SW_SECURE_CRYPTO    JA
com.widevine.alpha / SW_SECURE_DECODE    JA
com.widevine.alpha / HW_SECURE_*         nein
com.microsoft.playready / alle Stufen    nein
```

Das ist Widevine L3, reine Software. Es **reicht** für die Wiedergabe —
aber die Anbieter begrenzen daraufhin die Auflösung, jeder anders. Was
die Anbieter dazu selbst angeben (nicht gemessen, dafür fehlt ein Konto):
Netflix bis Full HD in Chrome unter Linux, Disney+ 720p in jedem
Rechnerbrowser, Prime Video unter Linux nur SD. waipu.tv nennt keine
Grenze.

Prime Video ist damit der schwächste der vier. Auf einem 1080p-Schirm
sieht man das.

> **Nicht geprüft ist, ob dort wirklich etwas läuft.** Geprüft ist, dass
> die Einträge erscheinen, das Fenster aufgeht und die Tasten ankommen.
> Jeder der vier verlangt ein Konto des Anwenders; die Box bringt keines
> mit und soll auch keines mitbringen. Derselbe Vorbehalt stand schon bei
> Joyn und gilt weiter.

### Wie groß ist das Bild — vier Sekunden lang

Der Auftrag: *„die Box soll immer für 4 sekunden einbelnden/ anzeigen
wenn ein stream startet (egal welche quelle, IPTV, Streamingdienst,
mediathek oder aufnahme) ob das gezeigte Bild SD, HD, Full HD, 2k oder 4k
ist."* Und nachgereicht: *„die pixeltahlen sollen dennoch erhalten
bleiben."*

Beides zusammen ergibt eine Zeile wie **„Full HD · 1920×1080"**. Die
Benennung allein hätte verschwiegen, was der Schirm wirklich bekommt; die
Pixelzahlen allein verlangen vom Zuschauer, sie im Kopf einzuordnen.

Eingestuft wird nach dem **größeren** der beiden Maße. Ein 2560×1080-Bild
ist 2K, obwohl seine Höhe für HD reicht — nach der Höhe allein wäre es
falsch benannt. Die Schwellen stehen in `benennung()` und sind in beide
Richtungen geprüft: 960×720, 1920×1440 und 2880×2160 über die Höhe,
1280×544, 2560×1080 und 3840×1600 über die Breite.

**Warum es überhaupt gewartet wird.** `videoWidth` ist beim Umschalten
noch 0; die Größe steht erst, wenn der erste Rahmen dekodiert ist. Das
`resize`-Ereignis meldet genau diesen Moment. Nach 2,5 Sekunden wird
aufgegeben und wenigstens der Sendername eingeblendet — besser als gar
nichts.

### Ein Sender ist eine Leiter, keine Auflösung

Die Frage des Anwenders: *„wie kommt es das Sender in HD oder Full HD
angezeigt werden, obwohl sie vom Sender selbst nur als SD ausgetrahlt
werden?"*

Weil in einer HLS-Playlist nicht eine Auflösung steht, sondern mehrere.
Am 21.12.2026 an den Mediatheken gemessen:

```
1920×1080   8,50 Mbit/s
1280× 720   5,49 Mbit/s
 960× 540   2,82 Mbit/s
 640× 360   2,15 Mbit/s
 480× 270   1,31 Mbit/s
```

hls.js kennt kein `startLevel`; es fängt mit einer Schätzung an und
klettert, sobald es die Leitung einschätzen kann. Die erste gemessene
Größe ist deshalb eine Momentaufnahme der ersten Sekunden, nicht die
Eigenschaft des Senders. Genau dieselbe Verwechslung wie bei den
Kammartefakten.

**Die Lösung kam vom Anwender:** *„man könnte es so lassen wie es gerade
ist und ungefähr 2 minuten nach umschalten dann prüfen wie es wirklich
ist. so wird ein sendender zubeginn vielleicht als HD angezeigt, aber
dann nach 2 Minuten als SD."*

So ist es gebaut. `NACHPRUEFEN_MS` steht auf 120000. Nach zwei Minuten
wird noch einmal hingesehen; hat sich die **Benennung** geändert,
erscheint „jetzt: Full HD · 1920×1080". Hat sich nur die Pixelzahl
innerhalb derselben Stufe verschoben, bleibt es still — sonst meldete
sich die Box bei jedem Sprosse der Leiter.

### Dieselbe Einblendung in Netflix und den anderen

Die Fremd-Apps laufen in einem eigenen Chrome-Fenster mit eigenem Profil.
Dort gibt es kein `tv.js`, keine eigene Seite, kein `#overlay` — die
Einblendung muss von außen hinein. Drei Wege, zwei verworfen:

**`--load-extension` ist tot.** Google hat den Schalter ab Chrome 137 aus
den eigenen Builds entfernt, weil Schadsoftware ihn missbrauchte. An
Chrome 155 auf der Box gemessen: er wird **stillschweigend ignoriert**,
kein Fehler, keine Warnung, die Erweiterung lädt nicht. In Chromium wirkt
er weiter — aber Debians Chromium bringt kein Widevine mit, dort liefe
Netflix gar nicht erst.

**Der Debug-Anschluss wäre ein Einfallstor.** Man könnte dem App-Browser
`--remote-debugging-port` mitgeben und die Einblendung von außen
hineinschreiben. Dann aber kann jeder Prozess auf der Box diesen Browser
fernsteuern — samt der dort angemeldeten Konten des Anwenders. Für ein
Gerät, das verkauft wird, ist das keine Option.

**Was bleibt, ist die Richtlinie.** `ExtensionInstallForcelist` in
`/etc/opt/chrome/policies/managed/`. Am 21.12.2026 mit einer
Wegwerf-Erweiterung **bewiesen, bevor gebaut wurde**: die Kennung
erschien im Profil, und das Inhaltsskript lief.

Gepackt wird auf dem Gerät, nicht im Lager — so liegt der private
Signierschlüssel nie in einem öffentlichen Repository. Jede Box hat ihren
eigenen; die Kennung unterscheidet sich deshalb von Gerät zu Gerät
(diese: `gpboigfgfjldjejhnfphjodhfmcfdigj`), und `box/einrichten.sh`
schreibt die Richtlinie mit der jeweiligen Kennung.

**Drei Eigenheiten fremder Seiten**, die der Portal-Code nicht kennt:

* Das Stylesheet liegt als **Datei** daneben, nicht eingebettet —
  Netflix und Disney+ verbieten eingebettete Stile über ihre
  Content-Security-Policy.
* Welches `<video>` die Wiedergabe ist, muss geraten werden:
  `istDieWiedergabe()` nimmt das Vollbildelement oder ein Rechteck über
  60 % der Fensterfläche. Eine Vorschaukachel soll nichts auslösen.
* Der Kasten wandert beim Wechsel ins Vollbild mit. Sonst läge er hinter
  dem Bild, denn im Vollbild sieht man nur noch das eine Element.

### Die Richtlinie gilt systemweit — und das sah man

Der Anwender meldete: *„jetzt werden im Portal links oben zwei
einbeldungen übereinander eingebelndet, so das man den unteren nicht
richtig lesen kann."*

Richtig, und der Grund steht im Wort „systemweit": Chrome installiert
eine erzwungene Erweiterung in **jedes** Profil, auch in das des Portals.
Dort sagte sie dasselbe, was `tv.js` ohnehin schon sagt.

Der Anwender schlug vor, die beiden nacheinander einzublenden. Das wäre
die falsche Antwort gewesen — zwei Kästen mit demselben Inhalt
nacheinander sind nicht besser als zwei übereinander. Im Portal soll das
Portal melden, sonst niemand. Gebaut wurden deshalb zwei Riegel:

1. **Die Erweiterung steigt selbst aus**, wenn sie
   `<meta name="pluggytv-assets">` findet — die Marke, die nur die
   eigenen Seiten tragen. Ab Fassung **1.0.1**.
2. **`app.css` blendet den Kasten aus.** Die Regel wirkt **sofort**, über
   die Versionswache; Chrome holt eine neue Erweiterungsfassung dagegen
   erst nach Stunden.

Dabei fiel ein Fehler auf, der später teuer geworden wäre: **die
Fassungsnummer stand doppelt** — im Manifest und fest verdrahtet in
`update_xml()`. Wer nur eine davon erhöht, wartet vergeblich auf eine
Aktualisierung, die Chrome nie anfordert, weil es noch dieselbe Nummer
angeboten bekommt.

> **Stand 21.12.2026 abends, auf der Box gemessen:** die Erweiterung
> steht im Kioskprofil auf **1.0.0**, der Server bietet **1.0.1** an. Die
> laufende Portalseite gefragt: der Kasten steckt weiterhin im DOM, es
> ist allein die `app.css`-Regel, die ihn ausblendet. Der eingebaute
> Ausstieg wartet auf Chromes nächsten Aktualisierungslauf. Danach bleibt
> die Regel wirkungslos liegen — kein Mangel, aber man sollte wissen,
> welcher der beiden Riegel gerade trägt.

### „PIN am Fernseher zeigen" räumt erst die App beiseite

Der Anwender: *„wenn eine App geöffnet ist und ich die Fernbedienung neu
verbinden möchte funktioniert ‚PIN am Fernseher zeigen' nicht korrekt,
denn solange die App offen und im Vordergrund ist, wird die PIN nicht
angezeigt."*

Der Knopf zeigt die PIN im Portal an. Steht davor ein Kioskfenster mit
Netflix, nützt das niemandem — die PIN erscheint hinter einem Fenster,
das man ohne Fernbedienung nicht wegbekommt. **Eine Schlange, die sich in
den Schwanz beißt:** um die App zu schließen, braucht man die
Fernbedienung; um die Fernbedienung zu verbinden, die PIN; um die PIN zu
sehen, muss die App zu sein.

Deshalb schließt der Knopf jetzt selbst, was im Weg steht, und meldet es
zurück: *„Netflix wurde geschlossen – die PIN steht jetzt am
Fernseher."* Läuft keine App, bleibt alles wie zuvor.

### Was noch nicht geprüft ist

* **Ob in den vier Bezahldiensten wirklich etwas spielt.** Dafür braucht
  es ein Konto des Anwenders.
* **Welche Auflösung sie unter Widevine L3 tatsächlich hergeben.** Die
  Zahlen oben sind Anbieterangaben, keine Messung.
* **Ob die Einblendung in jeder der sieben Apps erscheint.** Bewiesen ist
  sie an einer selbstgebauten Probeseite im Kioskprofil — dort stand
  „Probe HD" in der Ecke, vom Anwender gesehen. In Netflix selbst ist sie
  nie aufgetreten, weil dort nie jemand angemeldet war.

---

## Das Layout — überarbeitet am 22.12.2026

**Erledigt.** Der Auftrag des Anwenders: *„bitte das Layout von Portal und
Fernbedienung überprüfen. Ziel ist es das es intuitv zu bedienen ist ohne
das eine einstellungsmöglichkeit oder funktion verloren geht."*

Beide Oberflächen wurden dafür statisch nachgebaut und im Browser bei
375 × 812 und 1280 × 720 vermessen — nicht gelesen, sondern gemessen.
Daraus acht Befunde, ein Entwurf mit sechs Tafeln, dann stückweise
umgesetzt, jede Stufe einzeln aufgespielt.

### Zwei davon waren Fehler, keine Geschmacksfragen

**Die unterste Knopfzeile im TV-Reiter lief über den Rand.** Vier Knöpfe
teilten sich 363 Pixel; die Beschriftung des letzten setzt
`applyDisplay()` zur Laufzeit, und sie war länger als ihr Platz:

```
"Anzeige umschalten"         ragte  9 px heraus, 51 px hoch
"Umschalten nicht moeglich"  ragte 11 px heraus, 72 px hoch
"Nur TV" / "Notebook"        passten, 44 px hoch
```

Der erste Text gilt für die Sekunden vor der ersten Statusmeldung — also
bei **jedem** Öffnen. Der zweite dauerhaft, wenn die Box nicht umschalten
kann. Im Normalbetrieb war die Zeile dagegen in Ordnung; genau deshalb
ist das nie aufgefallen.

Die Ursache ist `min-width: auto`: Ein Flex-Element schrumpft von sich aus
nie unter die Breite seines Textes. Der Riegel dagegen brauchte **zwei**
Teile, und der erste Anlauf hatte nur einen: Mit `min-width: 0` blieb die
Zeile in Form, aber der Text quoll aus dem Knopf in den Nachbarn — auf dem
Handy des Anwenders als „Programn" zu lesen. `overflow: hidden` gehört
dazu, sonst tauscht man einen Fehler gegen einen anderen.

**Die Regler brachen dreizeilig um.** „Bildrate:" / „15" / „Bilder/s"
standen untereinander, weil `label.field` ein Flex-Spalten-Kasten ist und
darin jeder zusammenhängende Textabschnitt ein eigenes Element wird. Ein
`span.feldkopf` um die ganze Beschriftung macht daraus eine Zeile. Der
Einstellungsreiter schrumpfte dabei von 714 auf 581 Pixel.

### Vier Knöpfe passen dort nicht — das ist Arithmetik

Gemessen, was jeder Knopf für Symbol, Wort und Polsterung braucht:

```
Apps       65 px      Aufn.     67 px
Programm  112 px      Nur TV    81 px
```

Die alten Anteile `.42 / .5 / .42 / 1` verteilen nach Verhältnis und nicht
nach Bedarf: „Programm" bekam 72 Pixel für 112, während die Anzeigetaste
mit Anteil 1 den größten Happen bekam und am wenigsten brauchte. Selbst
mit richtigen Anteilen bleibt es zu eng:

| Breite | vier Knöpfe | drei Knöpfe |
|---|---|---|
| 412 / 393 / 375 | lesbar | lesbar |
| **360** (das Handy des Anwenders) | „Programm" angeschnitten | lesbar |
| 340 | „Programm" angeschnitten | lesbar |
| 320 | drei von vier angeschnitten | lesbar |

Deshalb zog die Anzeigetaste ins Menü. Sie gehört ohnehin dorthin: Was am
Fernseher zu sehen ist, stellt man einmal ein, nicht beim Zusehen.

### Drei Funktionen hatten keinen Knopf

Das Portal kann `next`, `prev` und `info` seit jeher, und `koennen()`
meldet sie auch als Fähigkeit — nur führte kein Weg dorthin außer den
Tasten ▲▼ und `i` am Gerät. Wer mit dem Handy auf dem Sofa sitzt, kam nie
daran. **Sender +**, **Sender −** und **Info** stehen jetzt im TV-Reiter,
an der Stelle, die Kiosk, ESC und Win frei gemacht haben.

Sender +/− schalten **sofort** um; das Steuerkreuz daneben blättert nur
und braucht OK. Beides nebeneinander ist Absicht: Wer durchzappen will,
nimmt links; wer suchen will, die Mitte.

### Zweimal „Ton aus", zweierlei Wirkung

Das Symbol im TV-Reiter war `data-key="volumemute"` — die Medientaste, die
den **ganzen Rechner** stummschaltet. Im Senderreiter stand ein zweiter
Knopf „Ton aus" (`data-tv="mute"`), der nur das Videoelement im Portal
traf. Zwei Namen für dasselbe Wort, zwei verschiedene Zustände; wer beide
mischte, bekam einen, den er nicht mehr auflösen konnte.

Jetzt gibt es einen. Er trifft das Portal, und nur wenn das ablehnt — eine
Fremd-App liegt davor —, geht die Medientaste ans Betriebssystem. Genau
dann ist sie auch richtig. Dafür gab es den Mechanismus schon:
`data-fallback-key`.

### Neun Knöpfe vor dem ersten Sendernamen

Im Senderreiter standen drei Werkzeugzeilen über der Liste; der erste
Sendername erschien erst 290 Pixel unter dem oberen Rand. Fünf davon
wiederholten nur den TV-Reiter, einen Tipp entfernt, und zwei davon taten
dort etwas anderes als hier.

Jetzt: Suchfeld und ein ⋯, dahinter die vier Werkzeuge als Zeilen mit
Erklärung. Die Liste beginnt bei 155 px — **vierzehn Sender auf einen
Blick statt sieben**.

Dasselbe Muster hat das Portal seit Wochen; dort standen über der
Senderliste früher ein Suchfeld und sieben Knöpfe.

### Der Sendungsdialog stand verkehrt

Fünf gleich große Knöpfe brachen bei 1280 px auf 3 + 2 um. **Schließen**
stand an erster Stelle und **Einschalten** an letzter — verkehrt herum für
ein Fenster, das mit vier Pfeilen bedient wird, denn `Dialoge.aufwecken()`
landet beim hervorgehobenen Knopf oder beim ersten.

Jetzt die Hauptsache groß über die volle Breite, die drei Nebenaktionen
als Zeilen mit Erklärung, Schließen als Kreuz in der Ecke. Escape bleibt.

**Eine Falle dabei:** `aufwecken()` bevorzugt `.appact` vor `.btn-ok`.
Hätten die Nebenzeilen diese Klasse bekommen, läge der Rahmen auf
„Aufnehmen" statt auf „Einschalten" — genau der Fehler, der behoben werden
sollte. Sie heißen deshalb `.detailact`.

### Der Maßstab im EPG war nur mit der Maus erreichbar

Der Anwender hat es zur Bedingung gemacht: *„wichtig ist das sich am
Fernseher alle Menüs und das EPG samt seiner Menüs mit sowohl mit den
Pfeiltasten, als auch mit der Maus steuern lassen."*

Die Menüs waren in Ordnung: `Dialoge.ziele()` findet in einem offenen
Blatt jedes `button`, `input`, `select` und `textarea`. Die
Programmübersicht hatte eine Lücke — die beiden Maßstabknöpfe trugen nur
einen Klick-Empfänger. Kein Pfeilweg, keine Taste; „Schließen" daneben lag
immerhin auf Escape.

Daraus wurde eine **dritte Ebene**. Hoch und Runter wechseln zwischen
ihnen, waagerecht bewegt man sich innerhalb:

```
Kopfzeile        enger / weiter / Schliessen
Datums-Reiter    Heute / Morgen / Uebermorgen ...
Raster           Sender x Zeit
```

Hoch aus der Reiterleiste tat bisher nichts — genau dort ist jetzt der
Weg. Gibt es nur einen Tag, fehlt die Reiterleiste als Stufe; dann führt
Hoch aus der obersten Zeile gleich in die Kopfzeile. Dazu Plus und Minus
als Abkürzung für alle, die eine Tastatur am Gerät haben.

### Und eine Kopfzeile, die seit je gefehlt hat

Nach dem Aufspielen meldete der Anwender: *„die Fernbedienung zeigt mir
noch die selbe fassung von gestern abend."* Der Dienst lieferte da längst
die neue aus — nachgemessen an dem HTML, das er herausgab.

Die Kopfzeilen von `/` waren vollständig: Server, Date, Content-Type,
Content-Length, Connection. **Kein Cache-Control.** Ohne diese Angabe darf
ein Browser nach eigenem Gutdünken aufheben, und ein Handy, das die
Fernbedienung als App vom Startbildschirm hält, tut das gern und lange.

Die statischen Dateien waren nie das Problem; Flask schickt dafür
`no-cache`, und ihre Adressen tragen die Fassung als Parameter. Nur die
**gerenderten** Seiten fielen durch — und das ist die unangenehmste
Stelle, denn in ihnen steht das `meta`-Feld, an dem die Versionswache
erkennt, dass es etwas Neues gibt. Lag die Seite fest, lag auch die Wache
fest: ein Kreis, der sich von selbst nie öffnet.

### Was das Messen gekostet hat

Drei eigene Fallen, alle in den Prüfskripten vermerkt:

* **`Uebersicht` ist von außen nicht greifbar** — `tv.js` liegt in einer
  IIFE, und das ist richtig so. Geprüft wird über den Weg, den auch die
  Fernbedienung nimmt: ein `keydown`, danach am DOM abgelesen.
* **Ein `keydown` muss auf den `body`, nicht aufs `document`.** Der
  Handler prüft als erstes `e.target.matches(…)`, und `document` hat kein
  `matches()`. Er bricht mit einem TypeError ab, bevor er irgendetwas tut
  — von außen sieht es aus, als käme die Taste nicht an.
* **`tv.css` hat gemischte Zeilenenden**: 1151 Zeilen CRLF, 126 reines LF
  in einem Block am Ende. Ein Textersatz, der die Schreibweise per
  Mehrheit rät, findet dort nichts.

### Was offen bleibt

Der Entwurf liegt als Canvas mit sechs Tafeln vor; umgesetzt ist er
vollständig. Was daraus **nicht** gemacht wurde und bewusst so bleibt:

* **Die Hauptansicht des Portals** wurde nicht angefasst. Bild,
  Senderliste, ein ⋯-Knopf — das ist die aufgeräumteste Fläche im ganzen
  System und war die Vorlage für den Rest.
* **Vier Knöpfe im Aufnahme- und Löschdialog sind 30 px hoch** statt 44.
  Für Maus und Fernbedienung reicht das; mit dem Finger am Surface wäre es
  knapp. Gemessen, nicht geändert — es stand nicht im Auftrag.

### Nachtrag am selben Tag: die Box abschalten

Der Anwender: *„vielleicht sollte man im Menü noch 'Herunterfahren' und
'Neustarten' hinzufügen. Allerdings sollte der Hinweis auf der
Fernbedienung auf poppen, dass eine ausgeschaltete Box keine geplanten
Aufnahmen Starten kann."*

Bis dahin gab es keinen Weg vom Sofa aus — man zog den Stecker oder ging
an die Tastatur. Beides ist unschön, wenn gerade aufgenommen wird.

**Die Rückfrage zählt nach.** Ein allgemeiner Satz wird nach dem dritten
Mal weggeklickt; dieser holt beim Öffnen den Stand und nennt, was wirklich
auf dem Spiel steht — eine laufende Aufnahme, zwei vorgemerkte, die nächste
um 20:15. Steht nichts an, schweigt er.

**Ohne Zusage geschieht nichts.** `abschalten.ausfuehren()` verlangt ein
Flag und lehnt sonst ab; die Regel steht im Modul, nicht in der Route. In
der Fernbedienung wird es an genau einer Stelle gesetzt — hinter dem
zweiten Druck. Geprüft wird das durch **Ausführen**: `subprocess.Popen`
wird durch eine Attrappe ersetzt, und ohne Bestätigung darf sie nicht
angefasst worden sein. Ein Textvergleich wäre zu wenig — wer die Abfrage
versehentlich umdreht, hätte sie weiterhin im Quelltext stehen.

Dabei kam heraus, dass `org.freedesktop.login1.power-off` und `.reboot`
beide erlaubt sind und es keine eigene polkit-Regel braucht.

> **Nachtrag vom 22.12.2026 — die Begründung hier war falsch.** An dieser
> Stelle stand, der Dienst laufe „als root". Nachgemessen läuft er als
> **`pluggy`**:
>
> ```
> PID 4736 laeuft als pluggy
> power-off: erlaubt
> reboot:    erlaubt
> ```
>
> Erlaubt ist es trotzdem, nur aus einem anderen Grund: `pluggy` sitzt an
> einer **lokalen Sitzung** (`loginctl` zeigt `seat0`, `tty1`), und polkit
> gibt lokal angemeldeten Benutzern das Abschalten frei. Das Ergebnis
> stimmte, die Erklärung nicht — und mit der falschen Erklärung hätte man
> bei einer Box ohne lokale Anmeldung, etwa einer über SSH gestarteten,
> den Fehler nicht gefunden.

---

## Ersteinrichtung ohne Kommandozeile — der erste Produktpunkt

*Aufgenommen am 22.12.2026, auf Anstoß des Anwenders.*

Bis hierher sammelt diese Datei, was die Box technisch kann. Dieser Punkt
fragt etwas anderes: **Bekommt jemand außer mir sie zum Laufen?** Für
Testnutzer — Freunde, die eine Box geschenkt bekommen — entscheidet das
alles.

### Die Aufteilung

Der Anwender hat sie so vorgeschlagen, und sie trägt:

| wo | was |
|---|---|
| **Vor dem Versand** | alles mit Fachwissen: Debian, Autostart, Kiosk, Firmware, Selbsttest. Die Box kommt fertig an. |
| **Beim Empfänger** | nur, was ohne Terminal geht: Netz, Fernbedienung koppeln, Senderliste. |

### Was schon gebaut ist — nachgemessen, nicht erinnert

Beim Nachsehen am 22.12.2026 war mehr fertig, als ich dachte. Ich hatte
behauptet, WLAN gehe nur über die Kommandozeile. **Das stimmt nicht:**

* **WLAN** steckt vollständig in der Fernbedienung, Reiter *Optionen*,
  Abschnitt *Netzwerk*: Netze suchen, Passwort eingeben, verbinden,
  trennen. Dahinter `pluggytv/wlan.py` über `nmcli` und die Endpunkte
  `/api/wlan`, `/api/wlan/connect`, `/api/wlan/disconnect`. Auf der Box
  gegengeprüft — der Endpunkt liefert `netze` (mit SSID, Signal,
  gesichert) und `status` (Gerät, Adresse). Dafür liegt dort eine
  polkit-Regel: `50-pluggytv-wlan.rules`.
* **Koppeln** über QR-Code und PIN am Fernseher. Die Sitzung hält
  danach zehn Jahre (gemessen: *gültig bis 19.12.2036*).
* **Senderliste** vom USB-Stick, nur lesend eingehängt, Import wird von
  selbst angeboten (`/api/stick`).
* **Ein Begleitblatt** gibt es seit heute: `ANLEITUNG.md`, für den, der
  die fertige Box in die Hand gedrückt bekommt.

### Nachgesucht: den Hotspot-Modus gibt es wirklich nicht

Der Anwender hielt es für möglich, dass der AP-Betrieb schon gebaut
ist. Am 22.12.2026 gründlich nachgesehen — an vier Stellen, weil ich
an diesem Tag dreimal etwas behauptet hatte, das nicht stimmte:

| wo gesucht | gefunden |
|---|---|
| Projektcode (`hotspot`, `access point`, `ap mode`, …) | nur **Handy-Hotspots**, an denen die Box *hängt* |
| NetworkManager auf der Box | eine Verbindung: `MyHome`, Modus `infrastructure` |
| `hostapd`, `dnsmasq` | keines von beiden installiert |
| Skripte auf der Box | keines erwähnt AP-Betrieb |

Woher die Erinnerung kommen dürfte: `discovery.py` behandelt den Fall
**umgekehrt** und ausführlich — wenn die Box sich in einen
Handy-Hotspot einwählt, ändert sich ihre Adresse (192.168.43.x oder
172.20.10.x), und genau dagegen ist `pluggytv.local` gebaut. Das Wort
steht also im Projekt, nur mit anderer Bedeutung.

### Was wirklich fehlt: das erste Netz

Es bleibt genau **eine** Lücke, und sie ist ein Henne-Ei-Problem:

> Um die Fernbedienung zu erreichen, braucht das Handy eine Verbindung
> zur Box. Um die Box ins WLAN zu bringen, braucht man die
> Fernbedienung.

Heute löst man das mit einem Netzwerkkabel: anstecken, WLAN einrichten,
Kabel wieder abziehen. Das ist zumutbar, aber es setzt voraus, dass ein
Kabel bis zum Fernseher reicht.

**So war es gedacht** — der Anwender am 22.12.2026, wörtlich:

> „solange die box nicht mit einem w-lan verbunden ist, sollte sie
> selbst einen hotspot öffnen und den QR-Code anzeigen mit dem man das
> handy mit diesem hotspot verbinden kann."

Also kein Schalter, den jemand findet, sondern ein **Zustand**: Kein
WLAN → Hotspot auf, QR-Code am Fernseher. Handy scannt, ist im
Hotspot, öffnet die Fernbedienung und trägt dort das richtige WLAN
ein. Steht das, geht der Hotspot wieder zu.

Der QR-Code dafür ist **kein Adress-Code**, sondern eine
Netz-Einladung im Format, das jedes Handy versteht:

```
WIFI:S:PluggyTV-Einrichtung;T:WPA;P:<Kennwort>;;
```

**Was dafür schon da ist:** `pairing.qr_svg(text)` nimmt beliebigen
Text und liefert ein fertiges SVG — es ist nicht auf Adressen
festgelegt. Die Portalseite holt sich SVGs von dort bereits ab.
Fehlen also nur vier Dinge:

1. Hotspot aufmachen, wenn nach einer Frist kein Netz steht
   (`nmcli device wifi hotspot`),
2. den `WIFI:`-String bauen und durch `qr_svg()` schicken,
3. ihn auf der Portalseite zeigen, solange der Hotspot läuft,
4. ihn zumachen, sobald das richtige WLAN steht — **und wieder
   aufmachen, wenn die Verbindung verlorengeht.**

Der vierte Punkt ist der, der es zu einem **Zustand** macht statt zu
einem Einrichtungsschritt. Der Anwender dazu: *„sobald die box mit
wlan verbunden ist, kann sie den hotspot wieder abschalten bis sie die
verbindung zum w-lan wieder verliert."* Eine Box, die nach einem
Router-Tausch im Wohnzimmer steht und niemanden hat, der ein Kabel
sucht, kommt so von allein wieder in Reichweite.

#### Gemessen: der Stick kann beides gleichzeitig

Die Frage, die das Ganze hätte kippen können: Ein Funkgerät, zwei
Aufgaben. Kann der Stick einen Hotspot aufspannen und dabei noch nach
WLAN suchen? `iw phy phy0 info` am 22.12.2026:

```
valid interface combinations:
   * #{ managed, mesh point } <= 1, #{ AP } <= 1,
     #{ P2P-client, P2P-GO } <= 1, #{ P2P-device } <= 1,
     total <= 4, #channels <= 3
```

**Ja** — `managed` und `AP` stehen in getrennten Gruppen, beide
gleichzeitig erlaubt, auf bis zu drei Kanälen. Der Hotspot muss also
nicht zugehen, damit die Box ein Netz sucht, und es gibt keinen
blinden Fleck zwischen beidem.

Das gilt für **diesen** Stick (`wlx8c772b020a4f`, `phy0`). Bei einer
Box mit anderem Funkgerät ist dieselbe Zeile zu lesen, bevor man sich
darauf verlässt — manche Treiber erlauben nur eines von beidem.

#### Beide Fälle bedienen, nicht einen voraussetzen

Der Anwender am 22.12.2026:

> „dann soll die box einfach beides können; Für Wlan-sticks und karten
> die nur einen Kanal gleichzeitig öffnen können soll die box mit
> kurzem blindflug selbst umschalten, und für Wlan sticks und karten
> die zwei Kanäle gleichzeitig können (Hotspot und w-lan verbindung)
> soll die box das für die dauer der Einrichtung beides öffnen."

Das ist die richtige Antwort auf eine Produktfrage: Eine Box, die nur
mit einem bestimmten Stick funktioniert, ist eine Box mit einem
Ersatzteilproblem. Die Fallunterscheidung trifft die Box **selbst**,
beim Start, aus derselben Zeile, die oben gemessen ist:

| was `iw phy` hergibt | was die Box tut |
|---|---|
| `managed` **und** `AP` gleichzeitig | beides offen, solange die Einrichtung läuft. Kein Blindflug, das Handy bleibt die ganze Zeit am Hotspot. |
| nur eines von beidem | umschalten: Hotspot zu, Netz suchen und verbinden, bei Misserfolg Hotspot wieder auf. Das Handy verliert dabei kurz die Verbindung. |

Im zweiten Fall muss die Oberfläche das **ansagen**, bevor sie
umschaltet — „Die Verbindung bricht jetzt für einen Moment ab, das ist
normal" —, sonst sieht es aus wie ein Absturz, und der Testnutzer
drückt irgendetwas. Und sie braucht einen Rückweg: Klappt das WLAN
nicht, muss der Hotspot von selbst wiederkommen, sonst ist die Box
nach einem Tippfehler im Kennwort nur noch am Fernseher erreichbar.

**Wie lang der Blindflug dauert, ist nicht gemessen.** Es ließe sich
nicht gefahrlos tun: Die Prototyp-Box hängt ausschließlich per WLAN
(`enp1s0` hat `carrier=0`, die Bridge `vmbr0` trägt zwar eine Adresse,
antwortet aber nicht). Ein Hotspot-Versuch von außen wäre ein Flug
ohne Rückweg — danach wäre die Box nur noch am Fernseher bedienbar.
Gemessen wird das, wenn ein Kabel steckt.

#### Am 22.12.2026 gebaut und gemessen

`wlan.hotspot_auf()`, `hotspot_zu()`, `hotspot_zugang()` stehen. Was
der Versuch am lebenden Gerät ergab — über das Kabel gefahren, damit
ein Fehlschlag die Box nicht unerreichbar macht:

| Schritt | Ergebnis |
|---|---|
| Hotspot öffnen | **1,7 s**, Netz `PluggyTV-0a4f`, Adresse `10.42.0.1` |
| Schließen und aufräumen | sauber: eine Schnittstelle, `MyHome` wieder da |
| QR-Text | `WIFI:S:PluggyTV-0a4f;T:WPA;P:…;;` — auch mit Sonderzeichen korrekt |

**Zwei Dinge kamen dabei heraus, die keine Überlegung vorhergesagt
hätte:**

**1. `nmcli device wifi hotspot` schaltet um, es ergänzt nicht.** Auch
auf einem Gerät, das beides könnte. Nach dem Aufruf stand die
Schnittstelle auf `type AP`, die Verbindung zu MyHome war weg. Für
echtes Gleichzeitig braucht es eine **zweite virtuelle
Schnittstelle**:

```
iw dev wlx8c772b020a4f interface add ap0 type __ap
```

Damit lief beides nebeneinander — `wlx8c772b020a4f` (managed, MyHome,
192.168.152.43) und die neue im AP-Betrieb. Bewiesen, nicht vermutet.

**2. Der Name, den man angibt, ist nicht der, den man bekommt.**
`systemd-udevd` benennt `ap0` sofort um — dieselbe MAC wie das
Funkgerät, nur mit gesetztem „locally administered"-Bit. Der folgende
nmcli-Aufruf auf `ap0` scheiterte dann mit *Cannot find device
"ap0"*, obwohl die Schnittstelle existierte und lief. Der Code
vergleicht deshalb die Schnittstellenliste vor und nach dem Anlegen,
statt den gewünschten Namen zu verwenden. Dieselbe Falle beim
Aufräumen: Eine Schnittstelle blieb stehen, weil sie unter `ap0`
gesucht wurde.

> **Und der Name ist nicht einmal stabil.** Am selben Abend über drei
> Starts hinweg beobachtet: `wlx86772b020a4f`, dann
> `wlx8a772b020a4f` — das Funkgerät selbst heißt durchgehend
> `wlx8c772b020a4f`. Ein fest eingetragener Name hätte also nicht nur
> beim ersten Mal gefehlt, sondern bei jedem Start woanders. Der
> Vergleich vorher/nachher ist nicht Vorsicht, sondern notwendig.

#### Und der Dienst muss auf den USB-Stick warten

Nach einem echten Neustart am 22.12.2026 um 20:30:

```
pluggytv-ap: kein Funkgeraet - nichts zu tun
Schnittstellen: 1
```

Die Unit läuft früh (`Before=NetworkManager.service`), damit die
zweite Schnittstelle dasteht, bevor NetworkManager die Geräte
einsammelt. Der Stick hängt aber an USB, und der Kernel braucht
Zeit. Ohne Warten lag sie nach **jedem** Neustart nicht bereit, und
der Hotspot wäre auf den Umschaltweg gefallen — mit Blindflug,
obwohl das Gerät beides kann.

Das Skript wartet jetzt sekundenweise, höchstens 30 s. Beim Neustart
um 21:11 gemessen:

```
pluggytv-ap: auf das Funkgeraet gewartet: 6 s
pluggytv-ap: zweite Schnittstelle bereit: wlx8a772b020a4f
```

**Sechs Sekunden.** Kein Trockenlauf hätte das gezeigt — nur der
echte Neustart.

#### Gelöst: die Schnittstelle liegt beim Start bereit

Am 22.12.2026 gebaut und am Gerät bewiesen. `pluggy` darf keine
Netzschnittstelle anlegen — also legt sie jemand anders an, einmal
beim Hochfahren:

* `box/pluggytv-ap-schnittstelle.sh` → `/usr/local/bin/`
* `box/pluggytv-ap-schnittstelle.service` → `systemctl enable`

Von drei möglichen Wegen der sparsamste: Eine `sudo`-Regel hätte
`pluggy` ein Recht gegeben, das er nur einmal braucht;
`CAP_NET_ADMIN` auf `iw` hätte es **jedem** Aufrufer gegeben. So
liegt die Schnittstelle einfach da und kostet nichts, solange kein
Hotspot auf ihr läuft.

**Der Beweis, am laufenden Gerät:**

```
WLAN  wlx8c772b020a4f   MyHome                 192.168.152.43   Kanal 60 (5 GHz)
AP    wlx86772b020a4f   pluggytv-einrichtung   10.42.0.1        Kanal  1 (2,4 GHz)

Heimnetz erreichbar: JA        Hotspot funkt: 1
```

Zwei Bänder, zwei Kanäle, beide gleichzeitig. Kein Blindflug.

**Drei Fehler lagen auf dem Weg dorthin, und jeder davon wäre ohne
das Gerät unentdeckt geblieben:**

1. **`hotspot_auf()` suchte die bereitliegende Schnittstelle nicht**,
   sondern wollte gleich eine neue anlegen. Das scheitert als
   `pluggy`, und der Code nahm den Umschaltweg — obwohl die fertige
   Schnittstelle danebenlag.
2. **Das Shell-Muster im Startskript war zu lasch.**
   `*'#{ managed'*'AP'*'} <='*` trifft auch
   `#{ managed, mesh point } <= 1, #{ AP } <= 1` — also genau die
   Zeile, die das Gegenteil aussagt. Der Trockenlauf meldete
   prompt „kann nicht gleichzeitig" auf einem Gerät, das es kann.
   Jetzt `grep -E '#\{[^}]*managed[^}]*\bAP\b[^}]*\}'`: keine
   Klammer dazwischen.
3. **Das Skript hielt die Zweitschnittstelle für das Hauptgerät.**
   Es nahm die erste aus `/sys/class/net/*/wireless`, und
   `wlx86772b020a4f` kommt alphabetisch vor `wlx8c772b020a4f`.
   Jetzt entscheidet die IP-Adresse: Was eine trägt, ist das
   Hauptgerät.

Und eine Folgeänderung: `hotspot_zu()` **entfernt die Schnittstelle
nicht mehr**. Solange `hotspot_auf()` sie selbst anlegte, musste sie
auch wieder weg; seit sie beim Hochfahren bereitliegt, wäre das
falsch — beim nächsten Mal wäre sie fort, und `pluggy` dürfte keine
neue anlegen.

#### Was davon noch fehlt

Gebaut sind: die Erkennung, beide Wege zum Hotspot, das Öffnen und
Schließen, der QR-Text und die Schnittstelle beim Start. Was fehlt,
ist das **Verhalten drumherum** — der Zustand, den der Anwender
beschrieben hat:

* Wer macht den Hotspot auf, wenn beim Hochfahren kein WLAN steht?
  Heute ruft ihn niemand von selbst.
* Nach welcher Frist? Ein Zwei-Sekunden-Aussetzer darf ihn nicht
  auslösen. Die Zahl ist zu messen, nicht zu raten.
* Wo erscheint der QR-Code auf der Portalseite, und wie geht er
  wieder weg?
* Und der Rückweg: Hat jemand ein falsches Kennwort eingetippt, muss
  der Hotspot von selbst wiederkommen.

Für den Hotspot selbst fehlte eine polkit-Aktion; sie steht jetzt in
`box/50-pluggytv-wlan.rules`, die damit auch erstmals im Repository
liegt statt nur in der Beschreibung. Bewusst nur
`wifi.share.protected`, nicht `.open` — ein offenes Funknetz, das eine
Box im Wohnzimmer aufmacht und niemand bemerkt, wäre ein Geschenk an
die Nachbarschaft.

> **Nebenbefund:** `pkcheck` sagt, `pluggy` dürfe auch `.open` teilen,
> obwohl das nicht in der Regel steht. Vermutlich derselbe Grund wie
> beim Abschalten: Er sitzt an `seat0`, und polkit gibt lokal
> Angemeldeten vieles frei. Die enge Liste bewirkt also weniger, als
> sie verspricht — gut zu wissen, bevor sich jemand darauf verlässt.

#### Wo die Fallen liegen

* **Kurze Aussetzer.** Ein WLAN, das zwei Sekunden weg ist, darf nicht
  gleich einen Hotspot auslösen. Es braucht eine Frist, und die ist zu
  messen, nicht zu raten — `box/wlan-beobachten.sh` sammelt dafür seit
  Wochen Feldstärken.
* **Das Kennwort des Hotspots.** Es muss auf dem Fernseher stehen,
  sonst nützt der QR-Code nichts, wenn jemand ihn von Hand eintippen
  will. Es darf aber nicht für alle Boxen dasselbe sein.
* **Zwei Netze, eine Adresse.** Hängt die Box im WLAN *und* spannt
  einen Hotspot auf, hat sie zwei Adressen. `pluggytv.local` muss
  dann in beiden stimmen — `discovery.py` kündigt heute eine an.

Technisch heißt das: Die Box macht beim ersten Start einen **eigenen
Zugangspunkt** auf, über den das Handy sie erreicht, bis das richtige
WLAN steht. `nmcli device wifi hotspot` kann das.

**Der Stick kann es auch** — am 22.12.2026 auf der Prototyp-Box
gemessen, `iw phy phy0 info`:

```
Supported interface modes:
     * managed
     * AP            <- darum geht es
     * AP/VLAN
     * monitor
     * mesh point
     * P2P-client / P2P-GO / P2P-device
```

Damit ist der Weg frei: kein neuer Stick nötig, keine Treiberfrage. Was
noch fehlt, ist der Code drumherum — wann der Zugangspunkt aufgeht, wie
die Box merkt, dass sie fertig eingerichtet ist, und wie sie ihn wieder
zumacht.

### Was das für die Testnutzer heißt

Solange der Zugangspunkt fehlt, gilt: Boxen mit **eingerichtetem WLAN**
ausliefern, oder mit der Bitte, einmal ein Kabel zu stecken. Alles
andere — koppeln, umschalten, aufnehmen, Senderliste — ist für einen
Laien schon jetzt da.

### Offene Fragen

* ~~Kann der verbaute WLAN-Stick überhaupt Zugangspunkt?~~ **Ja**,
  gemessen am 22.12.2026 (siehe oben).
* Soll die Einrichtungsseite dieselbe Oberfläche sein wie die
  Fernbedienung, oder eine eigene, abgespeckte?
* Wann geht der Zugangspunkt auf? Beim allerersten Start, oder immer
  dann, wenn die Box nach einer Weile in gar keinem Netz hängt? Das
  zweite ist freundlicher, kann aber eine Box, die nur kurz offline
  ist, unnötig umschalten.
* Was passiert, wenn das WLAN-Passwort falsch war und die Box danach
  weder im alten noch im neuen Netz hängt? Heute: Kabel. Künftig:
  Zugangspunkt wieder aufmachen.

---

## Offen: die Erweiterung packt sich nicht auf einer frischen Box

Beim ersten Neuaufbau am 22.12.2026, Schritt 9:

```
Packen fehlgeschlagen: Chrome hat keine crx erzeugt:
  Failed to create headless user data directory container.
```

Chrome laeuft dort als root ohne brauchbares $HOME und kann sein
Profilverzeichnis nicht anlegen. Auf dem Prototyp faellt das nicht auf,
weil die .crx dort laengst liegt.

Zu klaeren: ein eigenes --user-data-dir mitgeben, oder den Packschritt
als pluggy laufen lassen statt als root. Alles andere an der Box war
nach dem zweiten Durchlauf vollstaendig: Benutzer pluggy, 25
Python-Pakete, Chrome 159, polkit-Regel, AP-Dienst enabled, logrotate,
Autologin, X11/openbox, ffmpeg.

---

## Offen: kein Ton aus dem Fernseher auf der neuen Box

Am 22.12.2026 auf dem frisch aufgesetzten S740: Der Ton kam leise aus
der Box selbst statt aus dem Fernseher - also ueber den analogen
Ausgang (ALC671) statt ueber HDMI.

Gemessen:

```
aplay -l:  Karte 0 Geraet 0  ALC671 Analog
           Karte 0 Geraet 3  HDMI 0
           Karte 0 Geraet 7  HDMI 1
           Karte 0 Geraet 8  HDMI 2

pulseaudio:  laeuft nicht in der Sitzung
pactl:       nur auto_null, keine echte Senke
```

Was NICHT die Ursache ist, beides nachgeprueft: pluggy ist in der
Gruppe audio, und die laufende Sitzung hat sie auch (Groups: 24 29 44
...). Die Geraete unter /dev/snd gehoeren root:audio mit rw fuer die
Gruppe.

### Nachgemessen am 23.12.2026: zwei Ursachen, nicht eine

**Erstens** scheiterte PulseAudio am selben Fehler wie Chrome:

```
Failed to create secure directory (/home/pluggy/.config/pulse):
  Keine Berechtigung
pulseaudio.service: Start request repeated too quickly.
```

`.config` gehoerte root - derselbe `install -D`-Fallstrick. Nach dem
Geradeziehen und einem `reset-failed` laeuft der Dienst. **Die
Korrektur in einrichten.sh deckt beide Symptome ab**, den schwarzen
Bildschirm und den fehlenden Ton.

**Zweitens** reicht das nicht, denn PulseAudio bietet den richtigen
Ausgang gar nicht an:

```
ELD der Tonkarte:   eld#2.3  monitor_present 1, name "AAA"
                    alle anderen Pins leer

PulseAudio-Ports:   hdmi-output-1  (nicht verfuegbar)
                    hdmi-output-2  (nicht verfuegbar)
                    hdmi-output-0  FEHLT

Profile:            output:hdmi-stereo-extra1   (ALSA-Geraet 7)
                    output:hdmi-stereo-extra2   (ALSA-Geraet 8)
                    output:hdmi-stereo          FEHLT (Geraet 3)
```

Der Fernseher haengt an Pin 2.3, also ALSA-Geraet 3 - und genau
dafuer bietet PulseAudio weder Port noch Profil an. Beide
angebotenen Profile liefern zwar eine Senke, aber keine, an der
etwas angeschlossen ist.

Zu klaeren: ob `hdmi-output-0` durch ein spaeteres Erkennen
dazukommt (Fernseher aus/ein), ob die Karte mit
`options snd-hda-intel ...` anders aufgezaehlt werden muss, oder ob
der Weg ueber ALSA direkt fuehrt statt ueber PulseAudio.

`pluggytv-start.sh` sucht heute nach `hdmi` im Namen einer Senke.
Auf dieser Box faende es `hdmi-stereo-extra1` - und waere damit auf
dem falschen Ausgang. Die Suche muss also pruefen, ob an der Senke
wirklich etwas haengt, nicht nur wie sie heisst.
Die HDMI-Senke heisst auf Intel anders als auf AMD - pluggytv-start.sh
sucht nach `hdmi` im Namen, aber ohne laufenden PulseAudio-Server gibt
es gar keine Senke zu durchsuchen. Zu klaeren ist deshalb zuerst,
warum PulseAudio in der Autologin-Sitzung nicht hochkommt.

Ein Start von Hand ueber `sudo -u pluggy` beweist nichts: Dort fehlt
der udev-Zugriff, und PulseAudio meldet dann nur auto_null.

---

## Plug and Play: was noch Hardware voraussetzt

Der Anwender am 23.12.2026: PluggyTV muss auf **diversen** Clients
laufen. Die Nacht auf dem zweiten Geraet hat gezeigt, wie viele
Annahmen sich einschleichen, wenn es nur eine Box gibt.

### Behoben

| war | ist |
|---|---|
| nur AMD-Treiber installiert | beide Seiten, plus `intel-media-va-driver` |
| Selbsttest prueffte feste `radeon`-Dateien | fragt den Treiber am Geraet |
| Tonsenke nach Namen gesucht | nach dem Port, der `verfuegbar` meldet |
| Rueckfrage ohne Antwortweg | `--ja` fuer die unbeaufsichtigte Fertigung |

### Noch offen

* **`preseed.cfg` nennt `/dev/sda` fest.** Auf einer Box mit NVMe
  (`/dev/nvme0n1`) scheitert die unbeaufsichtigte Installation. Zu
  bauen: ein `partman/early_command`, das die erste nicht-USB-Platte
  sucht.
* **Der WLAN-Stick AIC8800** meldet sich als Speichergeraet
  (`a69c:5721`, im Kernelprotokoll `AIC flash`) und braucht einen
  Treiber, den Debian nicht mitbringt. Fuer eine Verkaufsbox heisst
  das: Stick vor dem Einkauf pruefen, oder einen mitliefern, der im
  Kern unterstuetzt ist.
* **Die HDMI-Buchse entscheidet.** Am einen Anschluss sah PulseAudio
  den Fernseher nicht, am anderen schon - dieselbe Karte, dieselbe
  Software. Vor dem Versand pruefen, oder im Begleitblatt die
  richtige Buchse nennen.
* **Beide Boxen heissen `pluggytv.local`.** Solange zwei im selben
  Netz laufen, streiten sie sich um den Namen. Fuer mehrere Geraete
  braucht es einen Namen pro Box.
