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
3. Debian-Kern und Kopfdateien installieren, DKMS baut den WLAN-Treiber neu
4. Neustart in den neuen Kern; der alte bleibt im GRUB-Menü stehen
5. Prüfen: WLAN, Bild, Hardware-Dekodierung, DVB
6. Erst dann die Proxmox-Pakete entfernen und die DVB-Firmware zurückspielen

Schritt 4 ist der Prüfstein. Er ist seit dem 12.12.2026 vertretbar:
Die Box startet ohne Tastendruck (`POST Errors` ausgeschaltet), und
über das GRUB-Menü kommt man an den alten Kern zurück.

## Wo die Fremdteile liegen

`Fremdteile-Box/pluggytv-fremdteile-*.tar.gz` neben diesem
Projektordner, 7,2 MB, 369 Dateien, mit `WAS-IST-DAS.txt` darin.
**Bewusst nicht im Repository:** Firmware-Binärdateien in verkaufter
Software sind eine Lizenzfrage. Dasselbe gilt für ein Abbild, das
verteilt wird — das muss vor der Auslieferung geklärt werden.
