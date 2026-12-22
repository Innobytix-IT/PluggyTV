# PXE-Boot für einen Box-Neuaufbau

Damit lässt sich ein Futro ohne USB-Stick aufsetzen: Er holt den
Debian-Installer über das Netz. Gebraucht wurde das am 22.12.2026, um
zu prüfen, ob `box/einrichten.sh` wirklich alles mitbringt — auf der
Prototyp-Box fällt das nie auf, weil dort längst alles liegt.

**Vorübergehend gedacht.** Nach dem Aufsetzen wieder abschalten.

## Aufsetzen

Auf einem Rechner im selben Netz, der durchläuft:

```sh
sudo install -d -m 755 /srv/pluggytv-pxe/tftp
cd /srv/pluggytv-pxe
sudo curl -fsSLO https://deb.debian.org/debian/dists/bookworm/main/installer-amd64/current/images/netboot/netboot.tar.gz
sudo tar -xzf netboot.tar.gz -C tftp/ && sudo rm netboot.tar.gz

sudo install -m 644 dnsmasq.conf            /srv/pluggytv-pxe/dnsmasq.conf
sudo install -m 644 pluggytv-pxe.service    /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start pluggytv-pxe
```

In `dnsmasq.conf` die **Schnittstelle** anpassen (`interface=enp1s0`)
und das Netz in der `dhcp-range`-Zeile.

## Abschalten, wenn fertig

```sh
sudo systemctl disable --now pluggytv-pxe
sudo rm -rf /srv/pluggytv-pxe /etc/systemd/system/pluggytv-pxe.service
sudo systemctl daemon-reload
```

## Was dabei zu beachten ist

**Kein zweiter DHCP-Server.** Im Heimnetz vergibt der Router die
Adressen. Die Konfiguration läuft deshalb im **Proxy-Modus**: Sie
antwortet nur auf PXE-Anfragen, die Adresse kommt weiter vom Router.
Ein vollwertiger zweiter DHCP-Server würde sich mit ihm um jede
Anfrage streiten.

**`bind-interfaces` ist Pflicht**, wenn auf dem Rechner schon ein
dnsmasq läuft. Auf dem HomeServer war das libvirts dnsmasq für
`virbr0` — es hält Port 67, aber nur auf seiner eigenen
Schnittstelle. Ohne `bind-interfaces` stürben beide. Prüfen mit:

```sh
sudo ss -lunp | grep ":67 "
```

Danach müssen **zwei** Zeilen dastehen, jede auf ihrer Schnittstelle.

**Die Firewall ist der erste Verdächtige.** Auf Ubuntu läuft oft `ufw`
mit `policy DROP`, und dann kommen die DHCP-Pakete **nie bei dnsmasq
an** — obwohl `tcpdump` sie anzeigt. Das führt in die Irre: tcpdump
greift vor der Firewall, dnsmasq dahinter.

Am 22.12.2026 hat das eine knappe Stunde gekostet. Erst schien ein
zweites dnsmasq schuld (libvirts für `virbr0`), dann die Bindeart —
beides falsch. Das Protokoll von dnsmasq schwieg einfach, während
tcpdump im Sekundentakt Anfragen zeigte.

```sh
sudo ufw status                       # aktiv?
sudo ufw allow in on enp1s0 to any port 67 proto udp
sudo ufw allow in on enp1s0 to any port 69 proto udp
sudo ufw allow in on enp1s0 to any port 4011 proto udp
```

> **Keine Quell-Adresse angeben!** Das war am 22.12.2026 der zweite
> Fehler, und er kostete noch einmal eine halbe Stunde. Die
> naheliegende Regel
>
> ```sh
> sudo ufw allow from 192.168.152.0/24 to any port 67 proto udp
> ```
>
> sieht sicherer aus, schließt aber genau die Pakete aus, um die es
> geht: **Ein PXE-Client hat noch keine Adresse.** Er sendet von
> `0.0.0.0` an `255.255.255.255` — und `0.0.0.0` liegt nicht in
> `192.168.152.0/24`. Die Regel zählte stundenlang null Pakete,
> während `tcpdump` die Anfragen im Sekundentakt zeigte.
>
> `in on <schnittstelle>` grenzt genauso gut ein: Nur was am
> Heimnetz-Anschluss hereinkommt, darf durch.

Hinterher wieder entfernen:

```sh
sudo ufw status numbered              # Nummern ablesen
sudo ufw delete <nummer>              # von hinten nach vorn
```

**UEFI oder BIOS.** Der S740 meldete sich mit `Start PXE over IPv6` —
eine UEFI-Firmware. Die lädt `bootnetx64.efi`, ältere BIOS-Rechner
dagegen `pxelinux.0`. Beide Wege stehen in der Konfiguration;
dnsmasq unterscheidet sie an der Architektur aus der Anfrage.

**IPv6 beantwortet diese Konfiguration nicht.** Bleibt die Firmware
bei IPv6 stehen, im BIOS auf **IPv4** umstellen (oft unter *Network
Stack* oder *PXE Boot Protocol*). Die meisten Firmwares versuchen
IPv6 zuerst und fallen danach von selbst auf IPv4 zurück.

## Wenn stattdessen das Diagnoseprogramm kommt

Bei Fujitsu-Futros erscheint manchmal dieser Bildschirm statt des
Bootvorgangs:

```
Starting Diagnostic program...                    (V03L01B02)
Do you want to run Diagnostic Program?
 [Y] key : Run Diagnostic program
 [N] key : Shutdown the system
```

**`N` drücken** — das fährt den Rechner herunter. `Y` startet einen
Speichertest, dessen Dauer mit der RAM-Größe wächst; für den
Neuaufbau bringt er nichts.

Solange dieser Bildschirm steht, schickt der Rechner **keine
PXE-Anfrage** — am 22.12.2026 blieben deshalb sowohl das
dnsmasq-Protokoll als auch `tcpdump` vollständig leer, während beim
Versuch davor noch im Sekundentakt Anfragen kamen. Wer nur auf den
Server schaut, sucht an der falschen Stelle.

Danach einschalten und mit `F2` ins BIOS:

* **Boot-Reihenfolge**: Netzwerk (LAN / PXE) vor Festplatte.
* **Network Stack**: eingeschaltet, und **IPv4** statt IPv6 — die
  Konfiguration hier beantwortet nur IPv4. Steht dort nur „IPv6",
  bleibt die Firmware bei `Start PXE over IPv6` stehen und fragt nie
  auf IPv4 nach.
* Hängt eine Platte mit bootfähigem System drin, bootet er sonst von
  dort und PXE kommt nie an die Reihe.

## Was die Anfrage verrät

`tcpdump -v` zeigt, was der Rechner wirklich will:

```
ARCH (93), length 2: 7
Vendor-Class (60): "PXEClient:Arch:00007:UNDI:003016"
```

`PXEClient` heißt: eine echte PXE-Anfrage, auf die der Proxy
antworten darf. Die **Arch-Nummer** sagt, welche Bootdatei gebraucht
wird — 7 und 9 sind UEFI x86-64 (`bootnetx64.efi`), 0 ist altes BIOS
(`pxelinux.0`). Steht dort etwas anderes, fehlt die passende
`pxe-service`-Zeile.

## Unbeaufsichtigt installieren

Der Anwender am 22.12.2026: *„sollte die Installation bei PXE nicht
von selbst durchlaufen ohne das man eingreifen muss? so wie bei
Matrix42"* — doch, und dafür gibt es **Preseed**: eine Antwortdatei,
die der Installer abarbeitet, statt zu fragen.

```sh
sudo install -d -m 755 /srv/pluggytv-pxe/http
sudo install -m 644 preseed.cfg /srv/pluggytv-pxe/http/
sudo install -m 644 pluggytv-pxe-http.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl start pluggytv-pxe-http
sudo ufw allow in on enp1s0 to any port 8099 proto tcp

# Das Menü durch eine Fassung ersetzen, die von selbst startet:
G=/srv/pluggytv-pxe/tftp/debian-installer/amd64/grub/grub.cfg
sudo cp "$G" "$G.original"
sudo install -m 644 grub.cfg "$G"
```

In `grub.cfg` und `pluggytv-pxe-http.service` die **Adresse des
Servers** anpassen, in `preseed.cfg` den **SSH-Schlüssel**.

### Die Sicherung: wer überhaupt angesprochen wird

> **Die Antwortdatei löscht die Platte ohne Rückfrage.** Das ist der
> Sinn der Sache — aber es macht die Frage wichtig, *wer* sie
> bekommt.

Die Antwort steht in `dnsmasq.conf`:

```
dhcp-host=4c:52:62:25:a5:1b,192.168.152.240,pluggytv-neu,1h
dhcp-ignore=tag:!known
```

**Genau eine MAC-Adresse** bekommt eine Antwort. Jeder andere
Rechner im Haus wird ignoriert und bootet normal weiter. Vor jedem
Einsatz prüfen, dass dort wirklich das Gerät steht, das neu
aufgesetzt werden soll.

Dazu lässt `grub.cfg` fünf Sekunden Zeit und bietet einen zweiten
Eintrag an — wer am Bildschirm steht und den falschen Rechner sieht,
kann mit einer Pfeiltaste abbrechen.

### Was die Antwortdatei entscheidet

Alles aus `box/NEUE-BOX.md`, damit beides nicht auseinanderläuft:

| | |
|---|---|
| **kein Desktop** | nur `ssh-server` und `standard` — PluggyTV bringt X11 und openbox selbst mit |
| **nicht-freie Firmware** | ja, sonst bleibt der Fernseher nach dem Neustart schwarz |
| **eine Partition** | kein getrenntes `/home`; Aufnahmen liegen dort, und eine eigene Partition wäre die, die zuerst voll ist |
| **Benutzer `einrichter`** | `pluggy` legt `einrichten.sh` später selbst an |
| **SSH-Schlüssel** | wird gleich hinterlegt, damit die Box ohne Kennwort erreichbar ist |

### Wie lange es dauert

Am 22.12.2026 gemessen, vom Neustart bis SSH antwortet: **rund fünf
Minuten**. Dazwischen ist kein Tastendruck nötig.

```
Rechner:  pluggytv-neu
System:   Debian GNU/Linux 12 (bookworm)
Benutzer: einrichter    sudo ohne Passwort: ja
Desktop-Pakete: 0       SSH-Server: active
Platte:   233G gesamt, 219G frei
```

Der Schlüssel aus `preseed.cfg` liegt dann schon da — die Box ist
sofort ohne Kennwort erreichbar.

## Der Stolperstein, der am laengsten gekostet hat

`shim` (also `bootnetx64.efi`) sucht die naechste Stufe — `grubx64.efi` —
**in der TFTP-Wurzel**, nicht neben sich selbst. Im Protokoll sieht das
so aus:

```
sent .../debian-installer/amd64/bootnetx64.efi to 192.168.152.240
file /srv/pluggytv-pxe/tftp/grubx64.efi not found for 192.168.152.240
```

Auf dem Bildschirm steht dann nur `Welcome to GRUB!`, und es geht nicht
weiter. Behoben mit Verweisen in die Wurzel:

```sh
cd /srv/pluggytv-pxe/tftp
sudo ln -s debian-installer/amd64/grubx64.efi    grubx64.efi
sudo ln -s debian-installer/amd64/bootnetx64.efi bootnetx64.efi
sudo ln -s debian-installer/amd64/linux          linux
sudo ln -s debian-installer/amd64/initrd.gz      initrd.gz
sudo ln -s debian-installer/amd64/grub           grub
```

Danach kam das Installationsmenue sofort.

## So sieht es aus, wenn es klappt

```
PXE(enp1s0) 4c:52:62:25:a5:1b proxy
Name der Bootdatei: debian-installer/amd64/bootnetx64.efi
Nächster Server: 192.168.152.30
sent /srv/pluggytv-pxe/tftp/debian-installer/amd64/bootnetx64.efi to 192.168.152.52
sent /srv/pluggytv-pxe/tftp/debian-installer/amd64/grubx64.efi to 192.168.152.52
```

Die Adresse (hier `.52`) kommt vom Router, die Bootdatei vom Proxy —
genau so ist es gedacht.

Dazwischen stehen Zeilen wie

```
file .../revocations_sku.efi not found
file .../shim_certificate_0.efi not found
```

Die sind **normal**: `shim` fragt nach optionalen Dateien für Secure
Boot und kommt ohne sie zurecht.

## Wer fragt da an?

Hängen mehrere gleiche Geräte im Netz, verrät das Protokoll die MAC:

```sh
sudo journalctl -u pluggytv-pxe -f | grep -i dhcp
```
