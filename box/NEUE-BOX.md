# Eine neue Box aufsetzen

Von leerer Hardware zu einer laufenden PluggyTV-Box. Gedacht für jemanden,
der Linux kennt, aber dieses Projekt nicht.

> **Was hier noch fehlt, und das ehrlich gesagt:** `box/einrichten.sh` ist
> aus der laufenden Prototyp-Box abgeleitet — jedes Paket, jeder Zielpfad
> und jede Gruppe wurde dort nachgeschlagen, nicht aus dem Gedächtnis
> geschrieben. Gegen diese Box läuft der Trockenlauf sauber durch. Auf
> **leerer** Hardware ist es aber noch nie gelaufen, weil es kein zweites
> Gerät gibt. Wer die erste neue Box baut, möge die Abweichungen hier
> nachtragen.

---

## Was du brauchst

**Hardware.** Alles, was Linux und einen Bildausgang hat. Erprobt ist ein
Fujitsu FUTRO S920 (AMD GX-415GA, 4 GB, 64 GB SSD, DisplayPort). Ebenso
gedacht sind Intel NUCs, Business-Mini-PCs wie OptiPlex Micro oder
ThinkCentre Tiny, und ältere Intel-Mac-minis.

Zwei Dinge sind nicht verhandelbar:

* **Hardware-Dekodierung** (VAAPI oder Quick Sync). Ohne sie trägt die
  Box kein 1080p50 — gemessen.
* **Ein Bildausgang, den der Fernseher annimmt.** DisplayPort mit Adapter
  genügt; HDMI direkt ist bequemer.

**Netz.** Kabel ist einfacher. Mit WLAN-Stick geht es auch, dann aber
siehe „Der Stick, der selbst gebaut werden muss" weiter unten.

**Ein Fernseher mit freiem Eingang.** Und für den ersten Aufbau einmalig
Tastatur und Maus — danach nie wieder.

---

## 1. Debian installieren

Die **netinst** von debian.org, Architektur amd64.

Bei der Softwareauswahl **alles abwählen** außer:

```
[*] SSH server
[*] standard system utilities
[ ] Debian desktop environment     ← bewusst NICHT
[ ] GNOME / KDE / Xfce ...         ← bewusst NICHT
```

PluggyTV bringt seine eigene, winzige grafische Umgebung mit: X11 und
openbox, ohne Anmeldebildschirm und ohne Dateimanager. Ein
Desktop-System daneben wäre nicht nur Ballast, es stritte um den
Bildschirm.

**Bei „Nicht-freie Firmware"**: zustimmen. Ohne `firmware-amd-graphics`
bleibt der Fernseher schwarz, und zwar erst nach dem Neustart.

Benutzername bei der Installation: **egal**. Das Skript legt `pluggy`
selbst an.

---

## 2. BIOS einstellen

Geht von außen nicht, also jetzt. Beim FUTRO S920 mit `F2`.

| Einstellung | Wert | Warum |
| --- | --- | --- |
| Power Failure Recovery | **Always On** | Nach einem Stromausfall kommt die Box von allein wieder — eine Box, die man verkauft, braucht niemanden, der sie einschaltet. **Siehe die Warnung unten: auf der Prototyp-Box wirkt diese Einstellung nicht.** |
| POST Errors / Halt On | **No Halt** oder aus | Sonst wartet der Start auf einen Tastendruck, den im Wohnzimmer niemand geben kann. |
| Boot-Verzögerung | so kurz wie möglich | Auf dem S920 kostet die Firmware allein 13,5 s von 43,6 s Gesamtstart. |

> **Eine Warnung aus Erfahrung.** Setze beim S920 **kein**
> BIOS-Passwort, auch kein „Master"-Passwort zum Ausprobieren. Es lässt
> sich nicht ohne Weiteres zurücksetzen; das Entfernen der Knopfzelle
> genügt **nicht**. Geholfen hat am Ende nur ein Jumper, und auch der
> erst nach mehreren Versuchen.

> **Und eine zweite, am 22.12.2026 aufgefallen:** Auf der Prototyp-Box
> **startet die Box nicht von allein**, wenn Strom anliegt. Sie läuft
> kurz an und geht wieder aus; erst der Einschaltknopf bringt sie
> hoch. Beobachtet hat das der Anwender im Alltag.
>
> Im Journal steht davon **nichts** — alle aufgezeichneten Starts sind
> reguläre. Der kurze Anlauf erreicht Linux also gar nicht, er endet
> auf BIOS-Ebene. Damit ist es keine Sache von systemd oder einer
> Abschaltregel, sondern der Firmware.
>
> Für eine Box, die verkauft wird, ist das ein Supportfall: Nach jedem
> Stromausfall müsste jemand hinter den Fernseher greifen. Noch nicht
> geklärt ist, ob `Power Failure Recovery` auf dieser Box wirklich auf
> *Always On* steht, ob das BIOS stattdessen *Last State* kennt, oder
> ob die Einstellung bei diesem Modell schlicht nicht greift. Das
> lässt sich nur im BIOS-Setup nachsehen, nicht aus dem laufenden
> System — **vor dem Ausliefern einer Box prüfen.**

---

## 3. Das Projekt holen und einrichten

```bash
sudo apt-get install -y git
git clone https://github.com/Innobytix-IT/PluggyTV.git
cd PluggyTV
sudo box/einrichten.sh --trocken     # erst lesen, was geschähe
sudo box/einrichten.sh               # dann tun
```

Das Skript ist **wiederholbar**: Jeder Schritt prüft zuerst, ob er schon
getan ist, und was es überschreiben würde, sichert es vorher als
`*.vor-einrichten`. Mit `--schritt=6` lässt sich ein einzelner Schritt
nachholen.

Was es tut:

```
1  Paketquellen        non-free-firmware ergänzen
2  Pakete              34 Stück, hergeleitet aus dem Quelltext
3  Browser             Google Chrome samt Richtliniendatei
4  Benutzer            pluggy, fünf Gruppen, KEIN sudo
5  Anmeldung           Autologin auf tty1 → startx
6  Dateien aus box/    udev, systemd, sysctl, journald, openbox, Startbild
7  Projekt + venv      nach /home/pluggy/pluggytv
8  Firmware            nur PRÜFEN und sagen, was fehlt
```

### Warum Chrome und nicht Chromium

Nur Chrome wertet die Richtliniendateien unter `/etc/opt/chrome` aus.
Damit lässt sich der Kioskbetrieb festnageln, ohne die Startkette mit
einem Dutzend Kommandozeilenschaltern zu pflastern. Chromium ist in
Debian zwar sauberer beschafft, kann das aber nicht.

### Warum `pluggy` kein `sudo` bekommt

Der Webdienst ist aus dem Heimnetz erreichbar. Er braucht genau fünf
Gruppen — `audio`, `video`, `input`, `render`, `cdrom` — und keinen
einzigen Eintrag in `sudoers`. Was Rechte braucht, erledigt ein
systemd-Dienst, den udev anstößt.

---

## 4. Netz einrichten

```bash
sudo nmtui
```

Oder ohne Oberfläche:

```bash
sudo nmcli device wifi connect "MeinNetz" password "..." ifname wlan0
```

> **Eine Falle, die wirklich passiert ist.** Ist ein Kabel angesteckt und
> eine Brücke (`vmbr0`, `br0`) konfiguriert, kann die Box beim Ziehen des
> Kabels unerreichbar werden, obwohl das WLAN danebenliegt und
> funktioniert — sie empfängt noch (ARP beantwortet die Funkkarte
> selbst), kann aber nichts mehr senden. Dagegen liegt
> `box/99-pluggytv-netz.conf` bei, das Schritt 6 ablegt.

---

## 5. Firmware, die das Projekt nicht mitliefern darf

Schritt 8 sagt am Ende, was die vorhandene Hardware verlangt und nicht
findet, zum Beispiel:

```
mn88472   braucht dvb-demod-mn88472-02.fw
```

Diese Dateien liegen **bewusst nicht** im Repository. Für
`dvb-demod-si2168-*` und `dvb-demod-mn88472-*` gibt es keine
dokumentierte Weitergabeerlaubnis: `linux-firmware` nimmt nur auf, was
nachweislich frei weitergegeben werden darf und verlangt dafür einen
WHENCE-Eintrag — keine der beiden steht dort, und Debian liefert sie auch
nicht in `non-free-firmware`. Sie kursieren über die private Seite eines
Kernel-Entwicklers und sind aus Windows-Treibersoftware extrahiert.

**Ohne Antennen- oder Kabelempfang braucht es sie gar nicht.** Die Box
läuft dann rein über Internetströme — im Auslieferzustand ist das ohnehin
der Normalfall.

Wer sie hat, legt sie nach `/lib/firmware/` und startet neu. Der Treiber
fordert sie erst beim **ersten Abstimmen** an; ihr Fehlen zeigt sich also
nicht beim Einstecken, sondern Wochen später bei einem Suchlauf, der
nichts findet. Genau dafür gibt es die Prüfung in Schritt 8.

---

## 6. Der Stick, der selbst gebaut werden muss

Hängt die Box nur am WLAN, und zwar an einem AIC8800-Stick, dann braucht
der Treiber einen eigenen Bau über DKMS. `box/fremdteile-paketieren.sh`
macht daraus zwei Debian-Pakete:

```bash
sudo box/fremdteile-paketieren.sh
sudo dpkg -i /root/pluggytv-pakete/pluggytv-*.deb
sudo apt-mark hold pluggytv-aic8800-dkms pluggytv-firmware
```

Der Halt ist wichtig: Diese Pakete kann keine Paketquelle ersetzen, wenn
`autoremove` sie je mitnimmt.

Das Skript baut aus dem, was auf **dieser** Maschine liegt — es ist
Werkzeug zum Weitergeben, nicht zum Beschaffen.

---

## 7. Neu starten und nachsehen

```bash
sudo hostnamectl set-hostname pluggytv-01
sudo reboot
```

Erst danach läuft die ganze Kette:

```
Autologin auf tty1
  → ~/.bash_profile          startx, aber nur auf tty1
    → ~/.xinitrc             Bildschirmschoner aus, unclutter
      → ~/pluggytv-start.sh  Logo, Server, warten, Browser
      → openbox-session
```

Dann prüfen:

```bash
cd /home/pluggy/pluggytv
.venv/bin/python -m pluggytv check
```

Das muss auf einer gesunden Box mit `DISPLAY=:0` null Fehler melden.
**Ohne** `DISPLAY` meldet es drei — das sind keine echten, sondern eine
Kaskade aus `pynput`, das ohne X keine Verbindung bekommt. Also:

```bash
sudo -u pluggy env DISPLAY=:0 XAUTHORITY=/home/pluggy/.Xauthority \
     .venv/bin/python -m pluggytv check
```

### Zum Vergleich: so sieht die Prototyp-Box aus

```
Startup finished in 13,6s (firmware) + 8,1s (loader)
                   + 5,9s (kernel) + 16,0s (userspace) = 43,6s
Dienste fehlgeschlagen: 0
Portal /tv -> 200
Selbsttest: keine Fehler, 2 Hinweise
```

Die beiden Hinweise sind gewollt: „Fernsehmodus gesperrt — nur ein
Bildschirm aktiv" (bei einer Box richtig) und der Stand des letzten
Prüflaufs über die Senderliste.

---

## Was danach noch zu tun ist

* **Senderliste.** Im Auslieferzustand stehen nur frei erreichbare
  Angebote drin. Eigene Listen kommen per USB-Stick dazu: eine `.m3u`
  oder `.txt` darauf, einstecken, und die Fernbedienung bietet den Import
  an. Der Stick wird **nur lesend** eingehängt.
* **Verbinden.** Das Portal zeigt QR-Code und PIN auf dem Fernseher. Kein
  Konto, keine App.
* **Antennenempfang** braucht eine ordentlich aufgestellte Antenne.
  Gemessen: PluggyTV verlangt 17 dB Träger-Rausch-Abstand, Untergrenze
  10 dB. Eine Zimmerantenne auf der Vitrine brachte 2 dB — Verriegelung
  ja, brauchbares Bild nein.
