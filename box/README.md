# Was auf die Box gehört

Diese Dateien gehören zum ausgelieferten Gerät, nicht zur Entwicklung —
anders als `werkzeuge/`, das ausdrücklich nur Messwerkzeug ist.

| Datei im Repo | Ort auf der Box |
|---|---|
| `box/pluggytv-start.sh` | `/home/pluggy/pluggytv-start.sh` (ausführbar, Eigentümer `pluggy`) |
| `box/xinitrc` | `/home/pluggy/.xinitrc` |

```bash
install -o pluggy -g pluggy -m 755 box/pluggytv-start.sh /home/pluggy/pluggytv-start.sh
install -o pluggy -g pluggy -m 755 box/xinitrc           /home/pluggy/.xinitrc
```

## Die Startkette

```
Autologin auf tty1
  → ~/.bash_profile          startx, aber nur auf tty1
    → ~/.xinitrc             Bildschirmschoner aus, unclutter
      → ~/pluggytv-start.sh  Server, warten, Browser   (im Hintergrund)
      → openbox-session
```

Bis zum 21.10.2026 endete die Kette bei openbox. Server und Browser hat
beim Aufbau immer jemand von Hand über SSH gestartet — nach einem Neustart
kam die Box als leere openbox-Sitzung hoch, und das sah von außen wie ein
Hänger aus. Eine Box, die man verkauft, muss nach einem Stromausfall von
allein wiederkommen.

## Vier Entscheidungen, die nicht offensichtlich sind

**Der Browser läuft im Kioskmodus**, nicht nur formatfüllend.
`--start-fullscreen` macht das Fenster bildschirmgroß, lässt die
Bedienleiste aber stehen. Am 21.10.2026 auf der Box gemessen:

    aussen       1920x1080
    innen        1920x993
    rahmen_hoch  87

87 Zeilen Tableiste und Adresszeile über dem Fernsehbild. Mit `--kiosk`
steht dort 0, und das Bild bekommt die vollen 1080 Zeilen.

**Kein systemd-Dienst.** Der Server nimmt den Bildschirm auf und bewegt
Maus und Tastatur, braucht also `DISPLAY` und `XAUTHORITY`. Die
Berechtigungsdatei heißt nach jedem X-Start anders
(`/tmp/serverauth.XXXXXXXX`) — ein Dienst mit festem Pfad wäre nach dem
nächsten Neustart kaputt. In der X-Sitzung stehen beide Werte von selbst
richtig.

**Der Browser wartet auf das Portal.** Das Einlesen der Programmdaten
kostete auf dem FUTRO S920 34,7 Sekunden. Wer vorher startet, zeigt dem
Zuschauer eine Fehlerseite.

**Die Absturzmarken werden vor jedem Start gelöscht.** Eine Box wird nicht
herunterfahren, sondern ausgesteckt. Chrome hält das für einen Absturz und
blendet beim nächsten Start „Seiten wiederherstellen?" mitten über das
Fernsehbild — und dahinter steht niemand, der es wegklicken könnte. Dazu
`--disable-session-crashed-bubble` und `--disable-features=Translate`, denn
die Übersetzungsleiste kam aus demselben Grund.

Beide Teile laufen in einer Wiederanlaufschleife: stirbt der Server oder
der Browser, kommt er nach wenigen Sekunden von selbst zurück. Die
Protokolle liegen in `~/pluggytv.log` und `~/chrome.log`.

## Zum Umstellen von Hand

`werkzeuge/box-neustart.sh` und `werkzeuge/box-browser.sh` starten Server
beziehungsweise Browser neu, ohne die Box durchzustarten — gedacht fürs
Einspielen von Änderungen.

## Offen: das BIOS muss noch umgestellt werden

Der Autostart nützt nichts, solange das Gerät beim Hochfahren auf einen
Tastendruck wartet. Beim FUTRO S920 ist das am 21.10.2026 passiert: nach
einem `systemctl reboot` kam er nicht wieder ans Netz — der Router meldete
„Zielhost nicht erreichbar", es war also nicht einmal Linux erreicht. Vor
Ort hilft Enter auf einer angeschlossenen Tastatur.

Für ein Gerät, das beim Kunden steht, ist das untragbar. Im BIOS muss
deshalb erreicht werden:

- **nach Stromausfall von selbst einschalten** (bei Fujitsu „After Power
  Failure: Power On")
- **bei POST-Fehlern nicht anhalten**, sondern durchlaufen — insbesondere
  nicht bei fehlender Tastatur
- **keine Boot-Auswahl abwarten**

Bis dahin gilt: **die Box nicht aus der Ferne neu starten.** Änderungen mit
`werkzeuge/box-neustart.sh` beziehungsweise `werkzeuge/box-browser.sh`
einspielen, die ohne Durchstarten auskommen.

---

## Bild und Ton kommen nicht von allein

Zwei Lücken, beide am 22.10.2026 am angeschlossenen Fernseher gefunden, beide
mit derselben Form: der Kernel hatte alles, der Userspace tat nichts damit.

### „Kein Signal", obwohl der Fernseher erkannt ist

X schaltet einen Ausgang nicht ein, der erst **nach** dem Start auftaucht. Wer
die Box einschaltet und den Fernseher danach, sieht nichts:

```
Kernel:   DP-1 connected, beste Mode 1920x1080
X:        DisplayPort-0 connected primary, aber KEIN aktiver Modus
Screen:   current 1024 x 768        <- Notauflösung ins Nichts
```

Deshalb steht in `pluggytv-start.sh` eine Wache, die alle zehn Sekunden
nachsieht und einen angeschlossenen, aber abgeschalteten Ausgang mit `--auto`
einschaltet. Nicht einmalig beim Start: der Zuschauer schaltet den Fernseher
aus und wieder ein, wechselt den Eingang, zieht das Kabel. Jedes Mal muss das
Bild von selbst wiederkommen.

Gegengeprüft am Gerät: Ausgang abgeschaltet (`current 320 x 200`), fünfzehn
Sekunden gewartet, ohne etwas zu tun — danach wieder `1920 x 1080`.

**Den HDMI-Eingang am Fernseher wählt das noch nicht.** Der Anwender musste
von Hand auf HDMI2 umschalten. Das ist der erste offene Punkt der ROADMAP und
über CEC zu lösen.

### Kein Ton, obwohl die Hardware ihn kann

Hier fehlte zuerst der Userspace ganz: kein `alsa-utils`, kein Tonserver.
`aplay -l` kam leer zurück, weil es den Befehl nicht gab. Chrome gibt über
PulseAudio aus — ohne Server hat es nichts, wohin.

Und danach die zweite Hälfte: PulseAudio wählte den **analogen** Ausgang als
Vorgabe, nicht den HDMI-Ausgang der Grafikeinheit.

```
card 0  HDA ATI HDMI      Kabini HDMI/DP Audio   00:01.1   <- Fernseher
card 1  HD-Audio Generic  FCH Azalia             00:14.2   <- Klinke
Default Sink war:  ...00_14.2.analog-stereo
```

`ton_einrichten()` startet den Server, wartet auf ihn und setzt die Senke,
deren Name `hdmi` enthält — nach dem Namen und nicht nach der PCI-Adresse,
denn die unterscheidet sich von Gerät zu Gerät. Die Lautstärke wird nur beim
allerersten Mal gesetzt; danach gehört sie dem Zuschauer, dessen Fernbedienung
Lautstärketasten hat.

### Was die Box dafür braucht

```bash
apt-get install -y alsa-utils pulseaudio pulseaudio-utils
```

Damit sind es sechs Dinge, die unter Linux nötig sind und unter Windows nie
auffallen: `python3-tk`, `xclip`, `python3-dev` mit `gcc`, `va-driver-all`,
die Gruppen `video` und `render` — und der Ton.

### Eine Korrektur zur Fernwartung

Innerhalb der X-Sitzung benutzen die Programme `~/.Xauthority`, nicht die bei
jedem X-Start wechselnde `/tmp/serverauth.XXXXXX`. Skripte aus der `.xinitrc`
müssen also nichts setzen. Die wechselnde Datei betrifft nur Befehle von
außen über SSH — dort gilt weiter:

```bash
XAUTHORITY=$(pgrep -a Xorg | grep -oE "/tmp/serverauth[.].*")
```

---

## Lautstärke: die Medientasten brauchen einen Zuhörer

Die Fernbedienung schickt `volumeup`, `volumedown` und `volumemute`. Der
Server setzt sie mit pynput in `XF86Audio`-Tasten um und schickt sie an X.
**Unter Windows fängt das Betriebssystem solche Tasten selbst ab — auf einer
Linux-Box muss es der Fenstermanager tun.** Am 22.10.2026 am Gerät gemessen:

```
XF86Audio-Bindungen in openbox:  0
sonstige Medientasten-Dienste:   keine
```

Die Tasten verpufften also wirkungslos in X. Mute war davon nicht betroffen:
die Taste „Ton aus" geht einen anderen Weg (`data-tv="mute"` → Portal →
`video.muted`) und funktionierte die ganze Zeit — Ende zu Ende nachgemessen,
Server `ok: true`, `muted` von `false` auf `true`.

### Einbau

```bash
install -o pluggy -g pluggy -m 755 box/lautstaerke.sh /home/pluggy/lautstaerke.sh
mkdir -p /home/pluggy/.config/openbox
cp /etc/xdg/openbox/rc.xml /home/pluggy/.config/openbox/rc.xml
```

Dann den Inhalt von `box/openbox-medientasten.xml` in diese `rc.xml` vor das
schließende `keyboard`-Element einsetzen, Eigentümer `pluggy` setzen und
openbox die Änderung lesen lassen:

```bash
openbox --reconfigure
```

`lautstaerke.sh` deckelt bei 100 Prozent. PulseAudio ließe mehr zu und
verstärkt dann in Software, was hörbar verzerrt — lauter als die Quelle
gehört der Regler des Fernsehers.

### Gegengeprüft

Über den echten Weg der Fernbedienung (`{"t":"key","k":"volumedown"}` per
WebSocket an den Server):

```
vorher             80%
nach 3× leiser     65%     exakt 3 × 5 %
nach 3× lauter     80%     wieder am Ausgangspunkt
```

---

## Diese Box ist ein Proxmox-Host — das Produkt darf das nicht sein

Inventar am 22.10.2026:

```
Kernel          6.8.12-43-pve
Proxmox-Pakete  49
Paketquellen    download.proxmox.com/debian/pve, enterprise.proxmox.com
Netz            Brücke vmbr0, dazu veth101i0, fwbr101i0, fwpr101p0, fwln101i0
Gäste           101 HomeAssistant, 102 AdGuardHome — beide tot, laut Betreiber
                wird vom Proxmox nichts mehr genutzt (Stand 22.10.2026)
```

Der Prototyp ist so entstanden, weil die Hardware vorher ein Proxmox-Server war
und nicht plattgemacht wurde — Proxmox 8 *ist* Debian 12. Für ein verkauftes
Gerät ist nichts davon nötig.

### Was hier liegt, ist davon unabhängig

`pluggytv-start.sh`, `xinitrc`, `lautstaerke.sh` und `openbox-medientasten.xml`
benutzen nur X, openbox, xrandr, pactl und Chrome. Keine Zeile davon kennt
Proxmox. Dasselbe gilt für die Änderungen am Programm selbst.

### Drei Stellen, die beim Umstieg anders werden

**Firmware.** Die DVB-Blobs kommen hier aus `pve-firmware`. Ein sauberes Debian
braucht `firmware-misc-nonfree` und die Komponente `non-free-firmware` in den
Paketquellen. Die Lizenzfrage dazu ist weiter offen — siehe ROADMAP.

**Kernel.** Die Messungen, welcher Treiber Firmware braucht (`ath9k` frei,
`si2168` und `mn88472` nicht), stammen vom pve-Kernel. Die Module sind
upstream, die Befunde gelten also auch für einen Debian-Kernel — die
Paketnamen drumherum nicht.

**Netz.** `vmbr0` ist eine Brücke für virtuelle Gäste. Ein Produktabbild
braucht gewöhnliche Netzkonfiguration, und für WLAN den NetworkManager. Beides
verträgt sich schlecht mit einer von Hand gepflegten Brücke in
`/etc/network/interfaces`: auf **dieser** Box würde der NetworkManager mit
`vmbr0` streiten. Die WLAN-Einrichtung wird deshalb für plain Debian gebaut
und ist hier nur eingeschränkt erprobbar.

---

## WLAN: die Kette beim Einstecken

Der Prototyp bekam am 22.10.2026 einen USB-Stick mit AICSemi-Chip. Er hat
**keinen Treiber im offiziellen Kernel** — für das verkaufte Gerät bleibt
deshalb die ath9k-Karte im freien Mini-PCIe-Steckplatz die Wahl (siehe
ROADMAP). Für den Prototypen läuft er über den Herstellertreiber.

### Was beim Einstecken passieren muss

```
1. Gerät meldet sich als a69c:5721        Speichermodus
2. usb-storage bindet sich                → SCSI-Ziel entsteht
3. udev wirft das Laufwerk aus            → schaltet um
4. a69c:8d80 → a69c:8d81                  zwei Stufen!
5. aic_load_fw lädt Firmware              chip_id=7
6. Funkschnittstelle erscheint            wlx…
```

Gemessen: **sechs Sekunden** vom Stecken bis zum fertigen Funkgerät.

### Drei Fallen, jede selbst erlebt

**Eine udev-Regel auf dem USB-Add-Ereignis zerstört Schritt 2.** Ich hatte
eine geschrieben, die sofort `usb_modeswitch --std-eject` aufrief. Zu dem
Zeitpunkt gibt es noch kein SCSI-Ziel — der Auswurf lief in eine
Zeitüberschreitung (`error -7`), und `usb-storage` band sich danach gar
nicht mehr. Richtig ist die Regel des Treibers: sie wartet auf `KERNEL=="sd*"`,
also darauf, dass das Laufwerk da ist.

**Die Umschaltung läuft in zwei Stufen**, erst `8d80`, dann `8d81`. Eine
Konfiguration, die auf `8d80` zielt, hält auf halbem Weg an.

**`chip_id=0` bedeutet nicht "Chip defekt".** Diese Zahl stand stundenlang
in jedem Protokoll und sah nach kaputter Hardware aus. Sie war nur die
Folge davon, dass der Chip nie sauber in den Funkmodus kam. Nach dem ersten
gelungenen Durchlauf steht dort `chip_id=7`.

Nebenbei: `authorized` ab- und anschalten oder den Port über
`/sys/.../disable` stromlos schalten reicht **nicht** für einen Kaltstart —
das Gerät behält seinen Modus. Nur echtes Ausstecken hilft.

### Was die Box dafür braucht

```bash
apt-get install -y usb-modeswitch usb-modeswitch-data network-manager iw wireless-regdb
```

Dazu zwei Konfigurationsdateien, ohne die nichts funktioniert:

**`/etc/NetworkManager/conf.d/99-nur-wlan.conf`** — NetworkManager darf
ausschließlich das Funkgerät verwalten. Die Kabelverbindung läuft über eine
von Hand gepflegte Brücke; würde NetworkManager sie übernehmen, wäre die
Box im selben Moment nicht mehr erreichbar.

**`/etc/polkit-1/rules.d/50-pluggytv-wlan.rules`** — der Benutzer `pluggy`
braucht fünf NetworkManager-Berechtigungen (`wifi.scan`,
`settings.modify.own`, `settings.modify.system`, `network-control`,
`enable-disable-wifi`). Ohne sie fragt polkit bei jedem Verbindungsversuch
nach einer Anmeldung, und ein Dienst kann darauf nicht antworten — der
Aufruf scheitert still. Bewusst namentlich und eng: kein pauschales
`NetworkManager.*`, damit hier keine Rechte mitwachsen.

## Kabel ziehen: warum das WLAN nicht übernahm

Am 22.10.2026 geprüft, weil die Box nach dem Abziehen des LAN-Kabels binnen
Sekunden tot war — obwohl das WLAN verbunden war und einwandfrei
funktionierte.

### Was wirklich passierte

Die Box war nicht abgestürzt. Sie lief durch (`uptime` sagte hinterher neun
Stunden) und **empfing** sogar weiter: eine frisch erzwungene ARP-Anfrage an
die WLAN-Adresse beantwortete sie korrekt. Nur antworten konnte sie nicht.

Der Grund ist eine Voreinstellung des Kernels, die man kennen muss. Zieht
man das Kabel, geht die Schnittstelle nicht „nach unten" — sie bleibt oben
und meldet lediglich *kein Trägersignal*. Die Routen darüber bleiben stehen,
werden mit `linkdown` markiert, und der Kernel benutzt sie **trotzdem**
weiter, weil `ignore_routes_with_linkdown` ab Werk auf 0 steht. Die
WLAN-Route mit der schlechteren Metrik kam nie zum Zug.

Eine Besonderheit trennt dabei ARP vom Rest: ARP-Antworten gehen immer über
die Schnittstelle zurück, auf der die Frage ankam, ohne die Wegetabelle zu
fragen. Deshalb wirkte die Box am Switch lebendig und war trotzdem
unerreichbar. Wer das nicht weiß, sucht den Fehler beim Funkgerät.

### Die Falle beim ersten Reparaturversuch

`ignore_routes_with_linkdown = 1` allein brachte **gar nichts**, und die
Messung zeigte sofort warum:

    Traeger enp1s0=-   vmbr0=1 (up)

Die Brücke behielt ihr Trägersignal. An ihr hing nämlich nicht nur das
Kabel, sondern auch `fwpr101p0` — die Netzwerkhälfte eines laufenden
LXC-Containers. Eine Brücke verliert ihr Signal erst, wenn **kein** Anschluss
mehr lebt. Der Container hielt sie dauerhaft oben, also wurde nie etwas als
`linkdown` markiert, also hatte der Schalter nichts, woran er greifen konnte.

Der Container (101, „HomeAssistant") war dabei längst eine Leiche: null
bestehende Verbindungen, Port 8123 antwortete nicht mehr, der echte Home
Assistant lief auf einem anderen Gerät. Er belegte 2 GB und blockierte
nebenbei die gesamte Ausfallsicherung.

### Was jetzt gilt

1. `box/99-pluggytv-netz.conf` nach `/etc/sysctl.d/` kopieren.
2. An `vmbr0` darf **nur** der physische Anschluss hängen. Jede VM und jeder
   Container an derselben Brücke setzt die Ausfallsicherung außer Kraft —
   lautlos, ohne Fehlermeldung, und man sieht es erst beim Kabelziehen.
   Hier: `pct set 101 --onboot 0` und `pct stop 101`.

Gegengeprüft mit abgezogenem Kabel:

    Traeger enp1s0=-  vmbr0=0 (down)
    default ... dev vmbr0 ... dead onlink linkdown
    Weg ins Internet:  via 192.168.152.1 dev wlx8c772b020a4f src 192.168.152.43
    PluggyTV antwortet: 200

**Nicht sofort, sondern nach einigen Sekunden.** Die erste Messung direkt
nach dem Ziehen meldete noch „Router NEIN, Internet NEIN"; zehn Sekunden
später war beides wieder JA. Der Kernel schaltet die Route zwar unverzüglich
um, aber die Gegenstelle muss über das Funkgerät erst neu aufgelöst werden.
Das Bild stockt also kurz, statt für immer zu sterben — das ist der
Unterschied, um den es geht, und man sollte ihn nicht als „nahtlos"
verkaufen.

### Eine Falle beim Prüfen selbst

Zwei Messungen von außen begannen jeweils **genau in der Sekunde, in der der
Versuch schon vorbei war** — auf der Box stand das richtige Protokoll, von
außen sah es nach „nichts passiert" aus.

Die naheliegende Erklärung war falsch. Ich hatte vermutet, der `ssh`-Aufruf
hänge, weil er über genau die Leitung lief, die das Skript kappt. Der zweite
Lauf ging über WLAN und zeigte denselben Versatz; ein Uhrenvergleich ergab
1 Sekunde Unterschied, also auch das nicht.

Die Ursache steckte in der Startzeile:

```bash
ssh 'chmod +x X && setsid nohup bash X >/dev/null 2>&1 &'   # kehrt NICHT zurück
ssh 'chmod +x X;  setsid nohup bash X >/dev/null 2>&1 &'    # kehrt sofort zurück
```

Das `&` bindet an die ganze Liste `chmod && setsid …`, die Umleitung nach
`/dev/null` dagegen nur an den `setsid`-Befehl. Die Hülle um die Liste
behält damit `ssh`s Ausgabeleitung, und `ssh` wartet, bis sie sich schließt
— also bis das „abgekoppelte" Skript fertig ist. Nachgestellt mit einem
harmlosen Skript: **41 Sekunden für einen 40-Sekunden-Lauf, mit `;` eine
Sekunde.**

Das Skript selbst bleibt wie gehabt: abgekoppelt über `setsid`, Protokoll in
eine Datei, und ein Sicherheitsnetz (`sleep N; ip link set … up`), das die
Leitung auch dann zurückholt, wenn mittendrin etwas abstürzt. Fünfmal ohne
Zwischenfall benutzt.

### Für das Produkt

Das Problem entsteht erst durch die Brücke, und die Brücke kommt von
Proxmox. Eine Box ohne Proxmox hat ihre Adresse direkt auf `enp1s0`, verliert
mit dem Kabel sofort das Trägersignal und braucht diesen Umweg nicht. Siehe
„Diese Box ist ein Proxmox-Host — das Produkt darf das nicht sein". Der
Schalter schadet dort aber auch nicht und gehört trotzdem gesetzt: er ist
die Absicherung dagegen, dass irgendwann doch wieder etwas an einer Brücke
hängt.

### Die zweite Hälfte: das Handy verliert seine Adresse

Selbst bei perfekter Umschaltung bleibt ein Problem, das nicht im Netz
liegt, sondern in PluggyTV. Die Box hat zwei Adressen, das Handy hat aber
nur eine davon offen — die vom Kabel. Zieht man es, ist die Seite im Browser
weg, ganz gleich wie gut die Box darunter umschaltet.

`pairing.adressen()` fand bis dahin auch nur eine: der UDP-Testsocket
liefert die Quelladresse der Standardroute, und `getaddrinfo(gethostname())`
greift unter Debian ins Leere, weil der Rechnername auf 127.0.1.1 zeigt.
Seitdem fragt die Funktion zusätzlich `ip -4 -o addr show scope global` und
nennt **alle** Adressen; die der Standardroute bleibt vorn, weil sie in den
QR-Code gehört.

Wer die Fernbedienung über die **WLAN-Adresse** öffnet, überlebt den
Kabelzug vollständig — diese Verbindung läuft nie über das Kabel und merkt
nichts davon.

## Senderlisten vom USB-Stick

Der Anwender hat den Fall am 07.12.2026 gestellt, und er trifft den Kern
des Produkts:

> im echten leben hat niemand eine Tastatur an der PluggyTV Box.

Eine ganze Senderliste über die Bildschirmtastatur eines Handys einzugeben
macht niemand, und ein Kunde mit einer fertigen Box erst recht nicht. Ein
Stick dagegen ist in zwei Sekunden eingesteckt. Die Fernbedienung meldet
dann „Neue Senderdatei erkannt", und ein Knopf übernimmt sie.

### Drei Dateien, ein Einrichtungsschritt

| Datei | Platz |
|---|---|
| `pluggytv-stick.sh` | `/usr/local/sbin/` |
| `pluggytv-stick@.service` | `/etc/systemd/system/` |
| `99-pluggytv-stick.rules` | `/etc/udev/rules.d/` |

```bash
bash stick-einrichten.sh            # einrichten
bash stick-einrichten.sh --pruefen  # nur nachsehen
```

Das Skript kopiert, setzt die Rechte, legt `/media/pluggytv` an und liest
udev und systemd neu ein. Drei Handgriffe wären drei Gelegenheiten, einen
zu vergessen.

### Warum das Einhängen nicht in PluggyTV steckt

PluggyTV läuft als `pluggy` und ist aus dem Netz erreichbar. Ein solcher
Dienst darf keine Datenträger einhängen — das wäre der Hebel, mit dem eine
erbeutete Sitzung an das ganze Gerät käme. Deshalb die Teilung:

* **Das System hängt ein**, als root, ausgelöst von udev, **nur lesend**
  und mit `nosuid,nodev,noexec`.
* **PluggyTV liest nur**, was unter `/media/pluggytv/` liegt
  (`pluggytv/stick.py`).

Vier Sicherungen stecken im Skript, und keine davon ist verhandelbar: nur
USB (die Systemplatte sitzt an SATA), nur lesend, nur bekannte
Dateisysteme, und der Einhängepunkt heißt nach dem **Kernel**-Gerätenamen —
ein Stick kann sich seinen Platz also nicht selbst aussuchen.

Dazu prüft `stick.lesen()` jeden Pfad gegen den Einhängeort, bevor es etwas
öffnet. Die Oberfläche bekommt den Pfad genannt und schickt ihn zum
Einlesen zurück; wer die Schnittstelle von außen anspricht, kann dort alles
hineinschreiben. Ohne diese Prüfung wäre das ein Weg zu jeder Datei des
Geräts. `tests/test_stick.py` nagelt das fest, `/etc/passwd` eingeschlossen.

### `BindsTo` ist die Zeile, auf die es ankommt

Im Dienst steht `BindsTo=dev-%i.device`. Damit beendet systemd ihn in dem
Moment, in dem der Stick gezogen wird — und erst dadurch läuft `ExecStop`
und hängt sauber aus. Ohne diese Zeile bliebe nach jedem Abziehen ein toter
Einhängepunkt stehen, und der nächste Stick mit demselben Gerätenamen käme
nicht mehr herein.

### Welche Datei gilt

Beides, auf ausdrücklichen Wunsch: `pluggytv.m3u` hat Vorrang und steht in
der Auswahl oben, jede andere `.m3u` oder `.m3u8` wird aber ebenfalls
angeboten. Gesucht wird eine Verzeichnisebene tief, Dateien über 4 MB
bleiben liegen.

### Ergänzen oder ersetzen

Die Einblendung bietet beides, und das ist kein Luxus. Beim Laden gewinnt
`privat.json` gegen `privat.m3u`, und gleichnamige Einträge werden
übersprungen (`_privat_laden` in `channels.py`). Wer eine neue Liste
einspielt, ohne die alte zu räumen, sieht deshalb **keine Änderung** — die
alten Einträge verdrängen die neuen. Am 07.12.2026 stand genau diese Falle
im Raum: 16 tote Adressen in `privat.json` hätten jede frische Liste
blockiert. „Ersetzen" ruft `privat_leeren()` und räumt vorher auf.

### Was ohne echten Stick nicht prüfbar ist

Alles außer dem udev-Ereignis selbst: Einhängen, Erkennen, Vorschau,
Einlesen, Abziehen und die Oberfläche sind über ein Loop-Gerät
nachgestellt und abgenommen. Das Auslösen beim **physischen Einstecken**
muss am Gerät geprüft werden:

```bash
tail -f /var/log/pluggytv-stick.log
```

Dafür muss die WLAN-Adresse fest sein, sonst wandert sie beim nächsten
Mietende und das Lesezeichen am Handy zeigt ins Leere. Auf dem Prototyp ist
das erledigt: in der FRITZ!Box trägt das Gerät mit der MAC des Sticks
(`8C:77:2B:02:0A:4F`) den Haken **„IPv4-Adresse dauerhaft zuweisen"** und
bekommt damit immer `192.168.152.43`. Gegengeprüft mit einem frischen
DHCP-Lauf (`nmcli connection down/up MyHome`): dieselbe Adresse, dasselbe
Gateway, Verbindung nach wenigen Sekunden wieder da.

**Für das Produkt ist das keine Lösung**, denn beim Kunden kann niemand
einen Haken in dessen Router setzen. Dort muss die Box über ihren Namen
gefunden werden — oder die Fernbedienung muss den Wechsel selbst merken.
Das ist offen.
