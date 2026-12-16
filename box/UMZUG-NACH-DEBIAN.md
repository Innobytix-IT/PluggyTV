# Von Proxmox nach Debian — die Bestandsaufnahme

Gemessen am 12.12.2026 an der Prototyp-Box (FUTRO S920, Debian 12
bookworm mit Proxmox VE darauf). Grundlage für ein eigenes Abbild, das
auf alle Boxen verteilt wird.

**Die kurze Fassung:** Grafik, Videobild und Ton kommen zu hundert
Prozent aus Debian. Mitziehen müssen genau zwei Dinge — die
DVB-Firmware und der WLAN-Treiber. Beides gehört heute keinem Paket.

---

## Was gemessen wurde, nicht geschätzt

129 installierte Pakete stammen aus der Proxmox-Quelle, nicht 54 —
**77 davon erkennt man nicht am Namen**. Darunter der Startlader
(`grub-efi-amd64`, `grub-common`, jeweils `+pmx7`) und `ifupdown2`,
das die Netzwerkbrücke verwaltet. Wer nur nach `pve-*` sucht,
übersieht sie.

## Die vier Bereiche

### Grafik und Videobild — nichts zu tun

| Paket | Herkunft |
|---|---|
| `xserver-xorg-video-radeon` | Debian |
| `xserver-xorg-core` | Debian |
| `mesa-va-drivers`, `libva2`, `libva-drm2`, `libdrm2` | Debian |
| `ffmpeg` | Debian |

Die Grafik lädt `radeon/mullins_*` — neun Dateien, heute aus
`pve-firmware`. **Alle neun stecken auch in `firmware-amd-graphics`.**
Nachgezählt: `comm` zwischen beiden Dateilisten ergibt null Fehlende.

Der Treiber heißt `radeon`, nicht `amdgpu`. Die 112 fehlenden
amdgpu-Dateien sind für neuere Grafikeinheiten und hier belanglos.

### Ton — nichts zu tun

`pulseaudio` und `alsa-utils` kommen aus Debian.

### DVB — muss mitziehen

```
dvb-demod-si2168-a20-01.fw     pve: ja    Debian: NEIN
dvb-demod-si2168-a30-01.fw     pve: ja    Debian: NEIN
dvb-demod-si2168-b40-01.fw     pve: ja    Debian: NEIN
dvb-demod-si2168-d60-01.fw     pve: ja    Debian: NEIN
```

Der Si2168 ist der Demodulator des Xbox-Tuners. Von 46 DVB-Dateien in
`pve-firmware` liefern `firmware-amd-graphics`,
`firmware-misc-nonfree` und `firmware-realtek` zusammen **sieben**;
si2168 ist nicht dabei. Debian paketiert sie aus Lizenzgründen nicht.

**Die Tücke:** Die Firmware wird erst beim ERSTEN ABSTIMMEN
angefordert. Ein Verlust fällt beim Einstecken nicht auf, sondern erst
beim Suchlauf — womöglich Wochen später.

38 Dateien gesichert.

### WLAN — muss mitziehen, und ist das fragilste Stück

```
aic8800/1.0.0, 6.8.12-43-pve, x86_64: installed
/usr/src/aic8800-1.0.0      8,9 MB   kein Paket, keine Versionsverwaltung
/lib/firmware/aic8800*      1,7 MB   kein Paket
```

Der Stick (AICSemi AIC 8800D80) ist die **einzige** Netzverbindung der
Box — das Kabel steckt nicht. Der Treiber ist ein DKMS-Modul, der
Quellbaum lag nur auf der SSD.

Immerhin: Der Quelltext hat 34 Dateien mit Versionsweichen und nennt
Kernversionen bis 7.3, ist also auf verschiedene Kerne vorbereitet.
Und `/etc/kernel/postinst.d/dkms` löst den Neubau bei jedem neuen Kern
von selbst aus.

---

## Was ersetzt wird

| heute | durch |
|---|---|
| `proxmox-kernel-6.8` (läuft: 6.8.12-43-pve) | `linux-image-amd64` — **Debian 12 bietet 6.1 an**, also sieben Versionen zurück |
| `grub-*+pmx7` | Debians GRUB |
| `pve-firmware` | `firmware-amd-graphics` + `firmware-misc-nonfree` + `firmware-realtek` + die 38 gesicherten DVB-Dateien |
| `ifupdown2` | `ifupdown`, oder NetworkManager übernimmt auch das Kabel |

Ersatzlos weg können: die 52 `pve-*`-Pakete, Ceph, Corosync, ZFS.

---

## Die Frage, ob ein Debian-Update das wieder wegnimmt

**Nein — aber aus einem Grund, der zugleich das Problem ist.**

`dpkg` entfernt ausschließlich Dateien, die es selbst installiert hat.
Firmware ohne Paketzugehörigkeit und ein DKMS-Quellbaum von Hand sind
für apt unsichtbar und damit unantastbar.

Die echten Gefahren sind drei andere:

1. **Ein stiller Fehlschlag.** DKMS übersetzt bei jedem neuen Kern neu.
   Scheitert das, merkt es niemand — bis die Box nach einem Neustart
   ohne Netz dasteht.
2. **Unsichtbarkeit.** Auf Gerät Nummer zwei weiß niemand, dass es
   diese Teile gibt. Für ein verteiltes Abbild ist das der eigentliche
   Mangel.
3. **Ein Paket, das Debian später doch liefert**, könnte eine
   gleichnamige Datei überschreiben.

### Was dagegen hilft

* **Eigene Debian-Pakete** daraus bauen (`pluggytv-firmware`,
  `pluggytv-aic8800-dkms`): macht beides sichtbar, versionierbar und
  reproduzierbar.
* **`apt-mark hold`** auf Kern und Treiber.
* **Die Box prüft sich selbst.** `python -m pluggytv check` kann
  fragen, ob die si2168-Firmware da und der Treiber für den LAUFENDEN
  Kern übersetzt ist. Aus einem stillen Fehlschlag wird ein sichtbarer.

---

## Reihenfolge für den Umzug

1. `non-free-firmware` in die Paketquellen — **erledigt am 12.12.2026**
2. Fremdteile sichern — **erledigt**, siehe unten
3. Debian-Kern und Kopfdateien installieren — **erledigt am 13.12.2026**
4. Neustart in den neuen Kern — **erledigt am 13.12.2026**
5. Prüfen: WLAN, Bild, Hardware-Dekodierung, DVB — **erledigt**
6. Firmware umstellen und Proxmox-Pakete entfernen — **erledigt am 14.12.2026**

---

## Was beim Umzug tatsächlich passiert ist

### Der Kern (13.12.2026)

Debian 12 bietet **6.1.0-58-amd64** an, sieben Nebenversionen hinter
6.8.12-43-pve. Backports waren nicht eingerichtet.

Die Kopfdateien mussten **vor** dem Kernpaket kommen. DKMS baut den
WLAN-Treiber im `postinst`-Haken des Kerns; sind die Kopfdateien dann
noch nicht da, kann es nicht übersetzen — und der Treiber fehlte
**still**. Genau die Gefahr Nummer eins von oben.

Die Vorprüfungen fielen besser aus als befürchtet:

| Frage | Befund |
|---|---|
| Kennt der WLAN-Treiber alte Kerne? | 83 Versionsweichen, zurück bis 2.6.0 |
| Welcher Grafiktreiber trägt? | `radeon`, nicht `amdgpu` — in 6.1 derselbe |
| Darf ein selbstgebautes Modul laden? | Secure Boot aus, lockdown `[none]` |
| Nimmt der Kernel-Einbau etwas weg? | 14 Pakete, nichts entfernt |

Nach dem Neustart: **48 Sekunden bis wieder erreichbar**, WLAN mit
433 MBit/s, Bild, Ton, VAAPI (KABINI, H264 dekodieren *und* kodieren)
und DVB alle da.

### Eine Annahme, die nicht hielt: der Einmalstart

`grub-reboot` sollte 6.1 **einmal** starten, mit automatischem Rückfall.
GRUB warnte:

```
WARNING: Detected GRUB environment block on lvm device
... will remain the default boot entry until manually cleared
```

Die `grubenv` liegt auf LVM. GRUB kann sie dort **lesen**, aber nicht
**schreiben** — der Einmalstart löscht sich also nicht selbst. Der
automatische Rückfall war damit weg.

Was blieb, war das Menü: diese `grub.cfg` setzt `timeout=5` mit
`timeout_style=menu`, zeigt es also sichtbar an (nachgelesen, nicht
vermutet — manche Fassungen setzen bei `boot_once` `timeout=0` und
zeigen gar nichts). Fünf Sekunden wurden für die Dauer des Umzugs auf
zwanzig gesetzt und danach zurückgenommen.

`GRUB_DEFAULT` trägt jetzt die **Kennung** des 6.1-Eintrags, nicht
seine Nummer: Nummern verschieben sich, sobald ein Kern dazukommt oder
weggeht.

### Der gefährlichste Befund: die Firmware (14.12.2026)

Die Frage war nicht, *ob* `pve-firmware` ersetzt werden muss, sondern
**was** es eigentlich liefert. Nachgesehen, welche Dateien der Kern beim
Start anfordert und wem sie gehören:

```
dvb-usb-dib0700-1.20.fw      pve-firmware      Tuner
radeon/mullins_ce.bin        pve-firmware      das Bild
radeon/mullins_me.bin        pve-firmware
radeon/mullins_mec.bin       pve-firmware
radeon/mullins_pfp.bin       pve-firmware
radeon/mullins_rlc.bin       pve-firmware
radeon/mullins_sdma.bin      pve-firmware
radeon/bonaire_uvd.bin       pve-firmware      Dekodierung
radeon/BONAIRE_vce.bin       pve-firmware      Kodierung
rtl_nic/rtl8168g-2.fw        pve-firmware      Kabelnetz
regulatory.db                KEIN PAKET
```

**Jede** Firmware dieser Box kam aus `pve-firmware` — das Bild selbst
eingeschlossen. Es ersatzlos zu entfernen hätte den Fernseher schwarz
gemacht, und zwar erst beim nächsten Start.

Vor dem Umstellen wurden die drei Debian-Pakete **heruntergeladen und
ihr Inhalt gelesen**, nicht installiert: alle zehn Dateien sind darin.
Hoffen hätte hier nicht gereicht.

Umgestellt wurde dann in **einer** apt-Aktion — die Debian-Pakete werden
ausgepackt, während `pve-firmware` verschwindet. Dazwischen gibt es
keinen Augenblick ohne `radeon/mullins_*`.

Die si2168-Dateien liefert Debian nicht (Lizenz). Sie wurden aus
`pluggytv-fremdteile.tar.gz` zurückgespielt.

### Proxmox hat einen eigenen Riegel

Der erste Versuch brach ab:

```
W: (pve-apt-hook)   touch '/please-remove-proxmox-ve'
E: Sub-process /usr/share/proxmox-ve/pve-apt-hook returned an error code (1)
```

Eine bewusste Rückfrage von Proxmox, ob man das System wirklich
ent-proxmoxen will. Es war dabei **nichts verändert** worden — apt brach
vor dem Auspacken ab.

### Die Auswahl der Pakete: mein erster Versuch war gefährlich

„Alles, was aus der Proxmox-Quelle stammt" fing mit ein:

```
grub-common, grub-efi-amd64, grub2-common
libsystemd0, libsystemd-shared, libpam-systemd, libnss-systemd
libapt-pkg6.0, libudev1, ifupdown2
```

Proxmox liefert eigene, **neuere** Fassungen ganz gewöhnlicher
Debian-Pakete mit. Die Herkunftsfrage trifft sie mit, obwohl sie das
System tragen. apt hat es abgelehnt:

```
apt : Depends: libapt-pkg6.0 (>= 2.6.2) but it is not going to be installed
util-linux : PreDepends: libudev1 (>= 183) but it is not going to be installed
```

**Das war die Rettung, nicht mein Prüfcode.** Die richtige Auswahl geht
nach Namen, die es ohne Proxmox gar nicht gäbe: `pve-*`, `proxmox-*`,
`libpve-*`, Corosync, Ceph, ZFS, LXC, QEMU.

Die überlappenden Debian-Pakete bleiben in ihrer Proxmox-Fassung liegen.
Sie sind funktionsfähig und werden von Debian ersetzt, sobald dort eine
höhere Version erscheint.

### Endstand

```
79 Proxmox-Pakete entfernt, dazu Ceph, autoremove und Konfigreste
990 Pakete insgesamt, 0 fehlgeschlagene Dienste, 89 GB frei

noch da:  proxmox-kernel-6.8.12-43-pve-signed  (Rückweg)
          proxmox-headers-6.8.12-43-pve
          proxmox-kernel-helper

Paketquellen: nur noch Debian
```

Der alte Kern bleibt stehen, bis 6.1 ein paar Tage getragen hat. Ein
Rückweg kostet nur Platz, und davon sind 89 GB da.

---

## Die Fremdteile sind jetzt Pakete (14.12.2026)

`box/fremdteile-paketieren.sh` baut zwei eigene Debian-Pakete aus dem,
was auf der Box liegt:

| Paket | Inhalt |
|---|---|
| `pluggytv-firmware` | 54 Dateien: `dvb-demod-si2168-*`, `dvb-tuner-si2157-*`, `aic8800D80/*` |
| `pluggytv-aic8800-dkms` | der DKMS-Quellbaum, 251 Dateien |

Damit ist die **Unsichtbarkeit** behoben — Gefahr Nummer zwei von oben.
Vorher meldete der Selbsttest:

```
[..]  Ohne Paket   4 Datei(en): dvb-demod-si2168-a20-01.fw, …
```

Danach gehört jede Datei einem Paket, und `dpkg -S` beantwortet die
Frage „woher kommt das".

**Beide Pakete fassen den laufenden Treiber bewusst nicht an.** Die
Dateien liegen schon genau dort mit genau diesem Inhalt; dpkg
überschreibt sie mit sich selbst. Das `postinst` meldet den Quellbaum
nur bei DKMS an, *falls* er noch nicht angemeldet ist — kein
`dkms remove`, kein Neubau. Auf einer Box, deren einzige
Netzverbindung an diesem Modul hängt, wäre ein misslungener Neubau erst
beim nächsten Start aufgefallen.

Gesetzt wurde außerdem `apt-mark hold` auf `linux-image-amd64`,
`pluggytv-aic8800-dkms` und `pluggytv-firmware`.


## Der Halt auf dem Kern ist wieder gelöst (14.12.2026)

Manuels Entscheidung. Gelöst wurde **nur** `linux-image-amd64`; die
beiden selbstgebauten Pakete bleiben gehalten, weil keine Paketquelle
sie ersetzen kann, falls `autoremove` sie je mitnimmt.

```
vorher    linux-image-amd64  pluggytv-aic8800-dkms  pluggytv-firmware
nachher                      pluggytv-aic8800-dkms  pluggytv-firmware
```

Vor dem Lösen geprüft — fünf Dinge, von denen jedes allein schon trägt:

| Was | Befund |
| --- | --- |
| Kopfdateien gehalten? | **nein**, `linux-headers-amd64` war frei, gleiche Fassung `6.1.194-1` |
| DKMS-Haken vorhanden? | alle drei: `postinst.d`, `prerm.d`, **`header_postinst.d`** |
| Neustart von selbst? | `Automatic-Reboot` aus (Vorgabe) |
| GRUB-Voreinstellung | fest auf die **Kennung** von 6.1.0-58 |
| Selbsttest | meldet einen gescheiterten Neubau |

Der entscheidende der drei Haken ist `header_postinst.d/dkms`: Er baut,
sobald **neue Kopfdateien** ankommen — nicht erst beim Abbild. Hielte
man die Kopfdateien, während das Abbild frei ist, könnte DKMS nach
einem Wechsel nicht übersetzen, und zwar stillschweigend. Diese
Reihenfolge war schon beim Einspielen von 6.1 die Falle.

### Was dabei auffiel: `unattended-upgrades` läuft

```
Dienst:  enabled, active
erlaubt: origin=Debian,label=Debian        ← das ganze Hauptarchiv
         origin=Debian,label=Debian-Security
Package-Blacklist: leer
```

Nicht nur Sicherheitskorrekturen, sondern das ganze Hauptarchiv, und
nichts auf der Sperrliste. Ein ABI-Sprung könnte also **nachts
ankommen, während niemand zusieht**. Das war der Grund, überhaupt
nachzusehen, bevor der Halt fällt.

Gefährlich ist das trotzdem nicht, und zwar wegen der beiden letzten
Zeilen der Tabelle: Ein neu eingespielter Kern wird nicht von selbst
gestartet, und selbst ein Neustart von Hand bliebe bei 6.1.0-58, weil
`GRUB_DEFAULT` dessen Kennung beim Namen nennt. Ein 6.1.0-59 bekäme
eine eigene Kennung. Der alte Kern mit seinem funktionierenden Modul
bleibt also der laufende — und damit bleibt er auch liegen, denn
`autoremove` fasst den laufenden Kern nie an.

> **Die Kehrseite, und die nächste Entscheidung:** Genau diese beiden
> Netze bedeuten, dass die Box neue Kerne *einspielt*, aber nie
> *benutzt*. Der Halt hat das Einspielen verhindert, die GRUB-Bindung
> verhindert das Starten. Wirklich aktuell wird die Box erst, wenn
> `GRUB_DEFAULT` wieder auf `0` steht — und das ist der Schritt mit dem
> echten Risiko, weil dann ein unbeaufsichtigter ABI-Sprung zusammen
> mit einem Stromausfall einen ungeprüften Kern starten könnte.
>
> Der kontrollierte Weg ist eine Leiter statt eines Sprungs: Kern kommt
> an → DKMS baut → Selbsttest bestätigt den Bau → *dann* schaltet
> jemand GRUB bewusst um und sieht beim Start zu.

Die gebauten Pakete liegen neben dem Abbild auf der Intenso. Die
`.deb`-Dateien gehören **nicht** ins Repository — Firmware-Binärdateien
in verkaufter Software sind eine Lizenzfrage. Das Bauskript dagegen
schon.

---

## Wo die Fremdteile liegen

`Fremdteile-Box/pluggytv-fremdteile-*.tar.gz` neben diesem
Projektordner, 7,2 MB, 369 Dateien, mit `WAS-IST-DAS.txt` darin.
**Bewusst nicht im Repository:** Firmware-Binärdateien in verkaufter
Software sind eine Lizenzfrage. Dasselbe gilt für ein Abbild, das
verteilt wird — das muss vor der Auslieferung geklärt werden.


## Eine Datei hat der Umzug verloren (14.12.2026)

Beim Zurückspielen der Tuner-Firmware habe ich **fünf von sechs**
Dateien eingespielt. Die sechste war die, auf die es ankommt.

```
dvb-demod-si2168-a20-01.fw     zurückgespielt
dvb-demod-si2168-a30-01.fw     zurückgespielt
dvb-demod-si2168-b40-01.fw     zurückgespielt
dvb-demod-si2168-d60-01.fw     zurückgespielt
dvb-tuner-si2157-a30-01.fw     zurückgespielt
dvb-demod-mn88472-02.fw        VERGESSEN  ← der Baustein dieser Box
```

In der Box steckt ein **Panasonic MN88472**, kein Silicon-Labs-Si2168.
Der Kern hat es auch gesagt, nur hat niemand hingesehen:

```
mn88472 12-0018: firmware file 'dvb-demod-mn88472-02.fw' not found
```

Zurückgespielt aus `pluggytv-fremdteile.tar.gz`, 2012 Bytes, und das
Laden bewiesen statt angenommen:

```
[89731.621460] firmware: direct-loading firmware dvb-demod-mn88472-02.fw
[89731.621477] downloading firmware from file 'dvb-demod-mn88472-02.fw'
```

### Warum es monatelang hätte unentdeckt bleiben können

Drei Dinge mussten zusammenkommen, und jedes davon war ein Fehler für
sich.

**Erstens: eine Liste von Namen statt eines Musters.** Sowohl
`box/fremdteile-paketieren.sh` als auch der Selbsttest nannten
`si2168` und `si2157` beim Namen. Eine Liste von Namen ist eine Liste
dessen, woran jemand gedacht hat. Beide arbeiten jetzt mit
`dvb-demod-*.fw` und `dvb-tuner-*.fw`.

**Zweitens: eine Prüfung, die die falsche Frage stellte.** Sie meldete
`[ok] Tuner-Firmware — 4 Dateien (si2168)`, also Grün, während der
Tuner gar nicht abstimmen konnte. Sie fragte nach einer Familie, nicht
nach *dieser* Hardware.

**Drittens: und dann schwieg die Reparatur auch noch.** Die erste
Fassung der neuen Prüfung las `dmesg` — die beste Quelle, denn der Kern
rät nicht. Aber der Dienst läuft bewusst unprivilegiert, und
`kernel.dmesg_restrict = 1`:

```
dmesg als pluggy:  Rückgabe 1, 0 Zeichen
firmware_luecken("") == []      ← sah aus wie "nichts fehlt"
```

Null Zeichen als Entwarnung zu lesen ist derselbe Fehler noch einmal,
eine Ebene höher.

### Was jetzt prüft, und zwar zweifach

| Quelle | Stärke | Schwäche |
| --- | --- | --- |
| `firmware_luecken(dmesg)` | der Kern rät nicht | spricht erst nach dem Abstimmen; als Dienstbenutzer nicht lesbar |
| `erklaerte_luecken(...)` | spricht vorher, braucht keine Rechte | ein Treiber darf Varianten erklären, die er nicht braucht |

Die zweite fragt die Hardware selbst: Welcher Treiber hängt laut sysfs
an einem echten Gerät, und welche Firmware erklärt er über
`MODULE_FIRMWARE` zu brauchen (`modinfo -F firmware`)? Beides ist für
jeden lesbar und steht **vor** dem ersten Abstimmen zur Verfügung.
Genau diese Prüfung hätte den Fehler gemeldet:

```
mn88472   braucht dvb-demod-mn88472-02.fw
```

Eine Datei in einem Unterordner zählt dabei als vorhanden — ein
Treiber nennt `fmacfw.bin`, während die Datei in `aic8800/fmacfw.bin`
liegt. Ohne diese Regel meldete die Prüfung sechs Lücken für einen
WLAN-Stick, der nachweislich läuft.

Und ist das Kernprotokoll nicht lesbar, sagt die Prüfung das:

```
[..]  Kernprotokoll nicht lesbar   dmesg gibt nichts her
      Nicht geprueft, nicht in Ordnung.
```

**Nicht geprüft ist nicht in Ordnung.** Das ist der eigentliche
Merksatz aus diesem Tag.

## Was Proxmox hinterlassen hat (16.12.2026)

Die Frage kam vom Anwender: „Ich dachte, die Box ist keine Proxmox-Box
mehr." Stimmt — gemessen:

| Was | Stand |
|---|---|
| System | Debian GNU/Linux 12 (bookworm) |
| Kern | `6.1.0-58-amd64`, aus `linux-image-6.1.0-58-amd64` |
| Laufende Proxmox-Dienste | **0** |

Proxmox als *System* ist weg. Was bleibt, sind Dateien, die sein
Installationsprogramm geschrieben hat und die der Umzug nie angefasst hat:

1. **Drei Pakete**, untätig installiert: `proxmox-kernel-6.8.12-43-pve-signed`,
   die zugehörigen Kopfdateien und `proxmox-kernel-helper`. Das ist der
   Rückfallkern, den wir absichtlich behalten haben.
2. **Der Rechnername.** `/etc/hostname` sagt `pve`, und `/etc/hosts` sagt
   `192.168.152.40 pve.fritz.box pve`.
3. **Der Netzaufbau.** `/etc/network/interfaces` baut die Brücke `vmbr0`
   mit der festen Adresse `192.168.152.40/24` über `enp1s0`.

Die Box *ist* also keine Proxmox-Box — sie trägt noch Proxmox' Namensschild
und seinen Netzaufbau.

### Was daran schadete

Punkt 2 und 3 zusammen führten dazu, dass die Box eine Adresse ankündigte,
unter der sie nicht zu erreichen war. Gemessen am 16.12.2026:

```
/api/pairing  ->  ["http://192.168.152.43:5000",
                   "http://192.168.152.40:5000"]

  .43  HTTP 302 nach 0,09 s
  .40  HTTP 000 nach 12 s Wartezeit
```

Es steckt kein Kabel in `enp1s0`, also ist die Brücke tot — aber ihre
Adresse steht weiter in `ip addr`. Wer den zweiten Eintrag nahm, wartete
zwölf Sekunden ins Leere. Aus derselben Wurzel stammte die Rückverfolgung
im Protokoll: Als am 15.12. um 15:19 das WLAN kurz wegbrach, wollte
zeroconf noch über einen Socket senden, der an die verschwundene Adresse
gebunden war.

### Die Reparatur, und zwei Fallen darin

`pairing.py` lässt Adressen toter Anschlüsse jetzt weg. Zwei Dinge, die
dabei nicht offensichtlich sind:

* **`ip ... show up` hilft nicht.** Die Brücke ist verwaltungsseitig oben
  — die `UP`-Flagge ist gesetzt —, nur betrieblich tot:
  `<NO-CARRIER,BROADCAST,MULTICAST,UP>`. Gefragt ist `operstate`, nicht die
  Flagge. Mein erster Vorschlag war ein Wort in der Befehlszeile; die
  Messung hat ihn widerlegt.
* **`operstate` kennt mehr als `up` und `down`.** Auf dieser Box meldet
  `lo` „unknown", und manche Tunnel und WLAN-Treiber tun das auch, obwohl
  sie arbeiten. Nur ein ausdrückliches `down` zählt.

Und der Filter musste umziehen. Er saß zuerst in `adressen_vom_system()`
und bewirkte dort **nichts**: `adressen()` schöpft aus drei Quellen, und
die dritte ist `getaddrinfo(gethostname())` — die holte die tote Adresse
wegen `/etc/hosts` gleich dreimal wieder herein. Ein Filter hilft nur
dort, wo alle Quellen zusammenlaufen.

> Das Sicherheitsnetz ist Absicht: Bliebe nach dem Filtern **gar keine**
> Adresse übrig, werden die zweifelhaften trotzdem angeboten, mit einer
> Warnung im Protokoll. Eine zweifelhafte Adresse ist schlecht, keine ist
> schlimmer — dann steht die Kopplungsanzeige leer da.

### Was offen bleibt

Die Reparatur umgeht die Hinterlassenschaft, sie räumt sie nicht weg. Der
Rechnername `pve`, der `/etc/hosts`-Eintrag und die Brücke `vmbr0` stehen
weiter da. Das Aufräumen ist eine eigene Arbeit und berührt den Netzaufbau
einer Box, die nur über WLAN erreichbar ist — also nichts für nebenbei.

Immerhin geprüft: Der angekündigte Name hängt **nicht** am Rechnernamen.
`discovery.py` trägt `HOSTNAME = "pluggytv"` fest ein, `pluggytv.local`
bliebe beim Umbenennen also unberührt. Der Systemname wirkt nur an der
einen Stelle, die jetzt gefiltert ist.

> Die Reparatur gilt übrigens unabhängig von Proxmox. Eine Box beim
> Kunden, die nie Proxmox gesehen hat, bei der jemand das Netzkabel
> einsteckt und wieder abzieht, hatte denselben Fehler.
