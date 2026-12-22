#!/bin/bash
# PluggyTV auf einer leeren Box einrichten.
#
#     sudo box/einrichten.sh --trocken     nur sagen, was geschaehe
#     sudo box/einrichten.sh               wirklich tun
#     sudo box/einrichten.sh --ja          ohne Rueckfrage, fuer die
#                                          unbeaufsichtigte Fertigung
#
# Aufzurufen aus dem ausgecheckten Projektordner heraus, denn das Skript
# legt die Dateien aus box/ ab und braucht sie zur Hand.
#
# WAS ES NICHT TUT, UND WARUM NICHT
#
#   * Die Tuner-Firmware mitliefern. Fuer dvb-demod-si2168-* und
#     dvb-demod-mn88472-* gibt es keine dokumentierte
#     Weitergabeerlaubnis - linux-firmware nimmt nur auf, was
#     nachweislich frei weitergegeben werden darf, und keine der beiden
#     steht dort. Das Skript sagt am Ende, welche Datei die vorhandene
#     Hardware verlangt; hinlegen muss sie der Anwender.
#   * WLAN einrichten. Zugangsdaten gehoeren niemandem ausser dem
#     Anwender; nmtui oder nmcli erledigen das in einer Minute.
#   * Das BIOS umstellen. Geht von aussen nicht. Siehe NEUE-BOX.md.
#
# Das Skript ist wiederholbar: Jeder Schritt prueft erst, ob er schon
# getan ist. Was es ueberschreiben wuerde, sichert es vorher.

set -u
export LC_ALL=C

TROCKEN=0
NUR=""
OHNE_RUECKFRAGE=0
for a in "$@"; do
  case "$a" in
    --trocken|-n) TROCKEN=1 ;;
    --schritt=*)  NUR="${a#*=}" ;;
    --ja|-y)      OHNE_RUECKFRAGE=1 ;;
    -h|--help)    sed -n '2,30p' "$0" | sed 's/^# \?//'; exit 0 ;;
    *) echo "Unbekannt: $a  (--trocken, --schritt=N, --ja, --help)" >&2; exit 2 ;;
  esac
done

HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ZIEL=/home/pluggy/pluggytv
NUTZER=pluggy
GETAN=0
OFFEN=()

sagen()  { printf '  %s\n' "$*"; }
titel()  { printf '\n=== %s ===\n' "$*"; }
offen()  { OFFEN+=("$*"); }

tun() {
  if [ "$TROCKEN" = 1 ]; then
    printf '  [waere]  %s\n' "$*"
    return 0
  fi
  if "$@"; then GETAN=$((GETAN+1)); return 0; fi
  printf '  [FEHLER] %s\n' "$*" >&2
  return 1
}

sichern() {
  local z="$1"
  [ -e "$z" ] || return 0
  cmp -s "$z" "$2" 2>/dev/null && return 1      # schon gleich - nichts tun
  tun cp -a "$z" "$z.vor-einrichten"
  return 0
}

ablegen() {           # ablegen <quelle> <ziel> [besitzer] [rechte]
  local q="$HIER/$1" z="$2" b="${3:-root:root}" r="${4:-644}"
  [ -f "$q" ] || { sagen "FEHLT im Projekt: $1"; return 1; }
  if cmp -s "$q" "$z" 2>/dev/null; then
    sagen "schon aktuell: $z"
    return 0
  fi
  sichern "$z" "$q"
  tun install -D -o "${b%%:*}" -g "${b##*:}" -m "$r" "$q" "$z"
}

lauf() { [ -z "$NUR" ] || [ "$NUR" = "$1" ]; }

# --------------------------------------------------------------------
titel "0. Taugt dieses System ueberhaupt?"

[ "$(id -u)" = 0 ] || { echo "  Als root aufrufen (sudo)." >&2; exit 1; }

. /etc/os-release 2>/dev/null || true
sagen "System:  ${PRETTY_NAME:-unbekannt}"
case "${ID:-}" in
  debian|raspbian) ;;
  ubuntu) sagen "Ubuntu ist ungeprueft - es sollte gehen, weiss ich aber nicht." ;;
  *) echo "  Nur fuer Debian und Abkoemmlinge." >&2; exit 1 ;;
esac

sagen "Kern:    $(uname -r)"
sagen "Platz:   $(df -h / | tail -1 | awk '{print $4}') frei auf /"
[ -d /sys/firmware/efi ] && sagen "Start:   UEFI" || sagen "Start:   klassisches BIOS"

# Schon eingerichtet? Dann nicht blind druebergehen.
if [ -d "$ZIEL/.venv" ] && id "$NUTZER" >/dev/null 2>&1; then
  sagen ""
  sagen "ACHTUNG: Diese Box ist offenbar schon eingerichtet"
  sagen "         ($ZIEL/.venv und Benutzer $NUTZER sind da)."
  if [ "$TROCKEN" != 1 ]; then
    sagen "         Jeder Schritt prueft zwar selbst, ob er noetig ist -"
    sagen "         aber lauf das erst mit --trocken, wenn du unsicher bist."
    if [ "$OHNE_RUECKFRAGE" = 1 ]; then
      sagen "         --ja angegeben - wird fortgesetzt."
    else
      # UND WENN KEIN TERMINAL DA IST?
      #
      # Am 22.12.2026 beim zweiten Durchlauf auf der neuen Box: Das
      # Skript lief ueber nohup im Hintergrund, und "read < /dev/tty"
      # brach mit "No such device or address" ab. Die Sicherung hat
      # also gegriffen, nur eben ungewollt - fuer eine Fertigung, die
      # Boxen am Band aufsetzt, ist eine Rueckfrage ohne Antwortweg
      # eine Sackgasse.
      #
      # Deshalb --ja. Ohne den Schalter bleibt es bei der Rueckfrage,
      # und ohne Terminal bricht es weiterhin ab statt blind
      # weiterzulaufen.
      printf '  Trotzdem weiter? [tippe JA] '
      read -r antwort < /dev/tty 2>/dev/null || {
        echo ""
        echo "  Kein Terminal fuer die Rueckfrage. Mit --ja laeuft es"
        echo "  unbeaufsichtigt weiter."
        exit 0
      }
      [ "$antwort" = "JA" ] || { echo "  Abgebrochen."; exit 0; }
    fi
  fi
fi

# --------------------------------------------------------------------
if lauf 1; then
titel "1. Paketquellen: non-free-firmware"
# Ohne diese Komponente fehlt firmware-amd-graphics, und ohne die
# bleibt der Fernseher schwarz. Das ist keine Kleinigkeit.
if grep -qE "^deb .*non-free-firmware" /etc/apt/sources.list \
     /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources 2>/dev/null; then
  sagen "non-free-firmware ist schon in den Quellen"
else
  sichern /etc/apt/sources.list /dev/null
  tun sed -i -E 's|^(deb .*(bookworm|trixie|bullseye)([ -][a-z]+)? +main.*)$|\1 non-free-firmware|' \
      /etc/apt/sources.list
  sagen "ergaenzt - Zeilen jetzt:"
  grep -E "^deb " /etc/apt/sources.list 2>/dev/null | sed 's/^/    /'
fi
tun apt-get update -qq
fi

# --------------------------------------------------------------------
if lauf 2; then
titel "2. Pakete"
# Hergeleitet aus dem Quelltext, nicht aufgezaehlt: jedes externe
# Programm, das pluggytv/*.py und box/*.sh aufrufen, und das Paket, das
# es liefert (auf der Prototyp-Box mit dpkg -S nachgeschlagen).
PAKETE=(
  # Grundlage
  python3 python3-venv git ca-certificates curl
  # ZWEI, DIE AM 22.12.2026 BEIM ERSTEN NEUAUFBAU FEHLTEN
  #
  # gpg: Schritt 3 holt den Signaturschluessel von Google und reicht
  # ihn durch "gpg --dearmor". Ohne das Paket bricht die Zeile mit
  # "gpg: command not found" ab, curl schreibt ins Leere - und am Ende
  # steht "Kein Chrome zum Packen gefunden", zwei Schritte spaeter und
  # ohne erkennbaren Zusammenhang.
  #
  # python3-dev und build-essential: pip baut evdev aus dem Quelltext
  # (es kommt als Abhaengigkeit von pynput). Ohne Python.h und
  # Uebersetzer scheitert der ganze pip-Lauf, und damit fehlen ALLE
  # Python-Pakete, nicht nur evdev.
  #
  # Auf der Prototyp-Box faellt beides nie auf: Dort ist gpg laengst
  # da, und die Python-Umgebung steht seit Monaten.
  gpg python3-dev build-essential
  # Bild: X11 ohne Anmeldebildschirm
  xserver-xorg xserver-xorg-core xinit openbox unclutter
  x11-xserver-utils xdotool wmctrl xdg-utils
  # Bild: Grafiktreiber und Hardware-Dekodierung
  #
  # ACHTUNG, NICHT JEDE BOX HAT AMD.
  #
  # Diese Liste stand bis zum 22.12.2026 allein auf AMD, weil der
  # Prototyp ein FUTRO S920 ist. Beim ersten Neuaufbau auf einem
  # S740 kam heraus:
  #
  #     S920: AMD, Grafik "Kabini"           -> radeon/amdgpu
  #     S740: Intel Celeron J4105, UHD 600   -> i915 (im Kernel)
  #
  # Die AMD-Pakete schaden auf Intel nicht, sie liegen nur ungenutzt
  # herum. Umgekehrt waere es schlimmer: Fehlte auf einer AMD-Box
  # firmware-amd-graphics, bliebe der Fernseher schwarz - und zwar
  # erst nach dem Neustart.
  #
  # Deshalb beide Seiten, und fuer die Dekodierung beide Treiber:
  # intel-media-va-driver fuer Gemini Lake und neuer,
  # mesa-va-drivers fuer AMD.
  xserver-xorg-video-radeon xserver-xorg-video-amdgpu
  mesa-va-drivers va-driver-all vainfo intel-media-va-driver
  firmware-amd-graphics firmware-misc-nonfree firmware-realtek
  # Ton
  pulseaudio pulseaudio-utils alsa-utils
  # Umwandeln, Aufnehmen, Entflechten
  ffmpeg
  # Antenne und Kabel
  dvb-tools dtv-scan-tables
  # Netz, auch per WLAN-Stick
  network-manager iw wireless-regdb usb-modeswitch usb-modeswitch-data
  # Selbstgebaute Kernmodule (WLAN-Stick AIC8800)
  dkms
)
fehlend=()
for p in "${PAKETE[@]}"; do
  dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" \
    || fehlend+=("$p")
done
if [ ${#fehlend[@]} -eq 0 ]; then
  sagen "alle ${#PAKETE[@]} Pakete sind da"
else
  sagen "fehlen (${#fehlend[@]} von ${#PAKETE[@]}): ${fehlend[*]}"
  tun apt-get install -y --no-install-recommends "${fehlend[@]}"
fi
fi

# --------------------------------------------------------------------
if lauf 3; then
titel "3. Browser"
# Chrome statt Chromium, weil nur Chrome die Richtliniendateien unter
# /etc/opt/chrome auswertet - damit laesst sich der Kioskbetrieb ohne
# Kommandozeilenbasteleien festnageln.
if command -v google-chrome >/dev/null 2>&1; then
  sagen "google-chrome ist da: $(google-chrome --version 2>/dev/null)"
else
  sagen "Chrome fehlt. Fremdquelle von Google einrichten:"
  tun install -d -m 755 /etc/apt/keyrings
  if [ "$TROCKEN" = 1 ]; then
    sagen "  [waere] Schluessel von dl.google.com holen und Quelle eintragen"
  else
    curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
      | gpg --dearmor -o /etc/apt/keyrings/google-chrome.gpg \
      && printf 'deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main\n' \
         > /etc/apt/sources.list.d/google-chrome.list \
      && apt-get update -qq \
      && apt-get install -y google-chrome-stable \
      && GETAN=$((GETAN+1))
  fi
fi
ablegen box/chrome-richtlinie/pluggytv.json /etc/opt/chrome/policies/managed/pluggytv.json
fi

# --------------------------------------------------------------------
if lauf 4; then
titel "4. Benutzer $NUTZER"
# Unprivilegiert, mit genau vier Zusatzgruppen - mehr braucht der
# Dienst nicht, und mehr soll er nicht haben. Kein Eintrag in sudoers.
if id "$NUTZER" >/dev/null 2>&1; then
  sagen "$NUTZER gibt es schon (uid $(id -u $NUTZER))"
else
  tun adduser --disabled-password --gecos "PluggyTV" "$NUTZER"
fi
for g in audio video input render cdrom; do
  if id -nG "$NUTZER" | tr ' ' '\n' | grep -qx "$g"; then
    sagen "schon in Gruppe $g"
  else
    tun adduser "$NUTZER" "$g"
  fi
done
sagen "sudo-Rechte: keine, und das ist Absicht"
fi

# --------------------------------------------------------------------
if lauf 5; then
titel "5. Anmeldung ohne Tastatur"
# Im echten Leben haengt an der Box keine Tastatur. Darum: Autologin
# auf tty1, von dort startx, von dort die Startkette.
D=/etc/systemd/system/getty@tty1.service.d
if grep -rqs -- "--autologin $NUTZER" "$D" 2>/dev/null; then
  sagen "Autologin auf tty1 steht"
else
  tun install -d -m 755 "$D"
  if [ "$TROCKEN" = 1 ]; then
    sagen "  [waere] $D/autologin.conf schreiben"
  else
    cat > "$D/autologin.conf" <<EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $NUTZER --noclear %I \$TERM
EOF
    GETAN=$((GETAN+1))
  fi
  tun systemctl daemon-reload
fi

P=/home/$NUTZER/.bash_profile
if grep -qs "exec startx" "$P" 2>/dev/null; then
  sagen ".bash_profile startet X schon"
else
  if [ "$TROCKEN" = 1 ]; then
    sagen "  [waere] startx-Zeile an $P anhaengen"
  else
    cat >> "$P" <<'EOF'

# Grafik nur auf tty1 - ueber SSH soll keine Sitzung aufgehen.
if [ "$(tty)" = "/dev/tty1" ] && [ -z "$DISPLAY" ]; then
  exec startx
fi
EOF
    chown "$NUTZER:$NUTZER" "$P"
    GETAN=$((GETAN+1))
  fi
fi
tun systemctl set-default graphical.target
fi

# --------------------------------------------------------------------
if lauf 6; then
titel "6. Die Dateien aus box/"
ablegen box/xinitrc                   "/home/$NUTZER/.xinitrc"                       "$NUTZER:$NUTZER" 755
# ACHTUNG, hier stand beim ersten Entwurf ein schlichtes "ablegen" -
# und das haette openbox zerstoert. box/openbox-medientasten.xml ist ein
# SCHNIPSEL von 577 Bytes, das vor </keyboard> eingesetzt gehoert; die
# rc.xml der Box ist die vollstaendige Konfiguration von rund 25 KB.
# Aufgefallen ist es nur, weil der Trockenlauf "wuerde ersetzen" sagte,
# wo "schon aktuell" haette stehen muessen.
RC="/home/$NUTZER/.config/openbox/rc.xml"
if [ ! -f "$RC" ]; then
  if [ -f /etc/xdg/openbox/rc.xml ]; then
    # DIE ORDNER ZUERST, UND ZWAR DEM BENUTZER.
    #
    # "install -D" legt fehlende Zwischenverzeichnisse an - aber mit
    # den Rechten des Aufrufers, nicht mit denen aus -o/-g. Die Datei
    # gehoerte danach pluggy, der Ordner .config aber root:
    #
    #     drwxr-xr-x 3 root root  /home/pluggy/.config
    #
    # Folge, gesehen am 22.12.2026 auf der ersten frisch aufgesetzten
    # Box: Chrome konnte sein Profil nicht anlegen, stuerzte beim
    # Start sofort ab und wurde alle drei Sekunden neu versucht. Auf
    # dem Fernseher: schwarzer Bildschirm mit Mauszeiger. Im
    # chrome.log stand nur "crashpad: --database is required" - eine
    # Spur, die in die voellig falsche Richtung fuehrt.
    tun install -d -o "$NUTZER" -g "$NUTZER" -m 755 "/home/$NUTZER/.config"
    tun install -d -o "$NUTZER" -g "$NUTZER" -m 755 "/home/$NUTZER/.config/openbox"
    tun install -D -o "$NUTZER" -g "$NUTZER" -m 644 /etc/xdg/openbox/rc.xml "$RC"
  else
    offen "openbox-Vorlage /etc/xdg/openbox/rc.xml fehlt - rc.xml von Hand anlegen"
  fi
fi
if [ -f "$RC" ] && grep -q "lautstaerke.sh" "$RC" 2>/dev/null; then
  sagen "Medientasten stehen schon in rc.xml"
elif [ -f "$RC" ]; then
  if [ "$TROCKEN" = 1 ]; then
    sagen "[waere]  Medientasten in $RC vor </keyboard> einsetzen"
  else
    sichern "$RC" /dev/null
    if python3 - "$RC" "$HIER/box/openbox-medientasten.xml" <<'PY'
import pathlib, sys
rc = pathlib.Path(sys.argv[1])
schnipsel = pathlib.Path(sys.argv[2]).read_text(encoding="utf-8").rstrip()
text = rc.read_text(encoding="utf-8")
stelle = text.rfind("</keyboard>")
if stelle < 0:
    sys.exit("kein </keyboard> in %s" % rc)
rc.write_text(text[:stelle] + schnipsel + "\n" + text[stelle:], encoding="utf-8")
PY
    then
      chown "$NUTZER:$NUTZER" "$RC"
      sagen "Medientasten eingesetzt"
      GETAN=$((GETAN+1))
    else
      offen "Medientasten von Hand in $RC einsetzen (siehe box/README.md)"
    fi
  fi
fi
ablegen box/pluggytv-start.sh         "/home/$NUTZER/pluggytv-start.sh"               "$NUTZER:$NUTZER" 755
ablegen box/pluggytv-bildwache.sh     "/home/$NUTZER/pluggytv-bildwache.sh"           "$NUTZER:$NUTZER" 755
ablegen box/lautstaerke.sh            "/home/$NUTZER/lautstaerke.sh"                  "$NUTZER:$NUTZER" 755
ablegen box/99-pluggytv-stick.rules   /etc/udev/rules.d/99-pluggytv-stick.rules
ablegen box/pluggytv-stick@.service   /etc/systemd/system/pluggytv-stick@.service
ablegen box/pluggytv-stick.sh         /usr/local/sbin/pluggytv-stick.sh              root:root 755
ablegen box/99-pluggytv-netz.conf     /etc/sysctl.d/99-pluggytv-netz.conf
ablegen box/journald/pluggytv.conf    /etc/systemd/journald.conf.d/pluggytv.conf
ablegen box/logrotate-pluggytv        /etc/logrotate.d/pluggytv

# DIE DREI, DIE AM 22.12.2026 FEHLTEN
#
# Beim Nachsehen, ob eine frische Box ohne Handgriffe laeuft, kam
# heraus: Diese Teile waren auf der Prototyp-Box von Hand eingerichtet
# und standen in keiner Zeile dieses Skripts. Eine neu aufgesetzte Box
# haette sie nicht bekommen - und ohne sie:
#
#   * kann die Box ueberhaupt kein WLAN einrichten (polkit fragt nach
#     einer Anmeldung, und ein Dienst kann darauf nicht antworten),
#   * gibt es keinen Hotspot neben dem WLAN, nur den Umschaltweg,
#   * uebernimmt NetworkManager die Kabelbruecke und das Geraet ist im
#     selben Moment nicht mehr erreichbar.
#
# Jedes davon haette ein Testnutzer gemerkt, keines haette er selbst
# beheben koennen.
ablegen box/50-pluggytv-wlan.rules    /etc/polkit-1/rules.d/50-pluggytv-wlan.rules
# 99-nur-wlan.conf wird BEWUSST nicht abgelegt: Die Datei im Projekt
# nennt die Proxmox-Bruecken der Prototyp-Box (vmbr0, veth*, fwbr*),
# und eine falsche unmanaged-Liste nimmt NetworkManager entweder zu
# viel aus der Hand oder zu wenig. Beides merkt man erst, wenn die Box
# nicht mehr erreichbar ist. Siehe den Kopf der Datei.
ablegen box/pluggytv-ap-schnittstelle.sh \
        /usr/local/bin/pluggytv-ap-schnittstelle                      root:root 755
ablegen box/pluggytv-ap-schnittstelle.service \
        /etc/systemd/system/pluggytv-ap-schnittstelle.service
tun systemctl enable pluggytv-ap-schnittstelle 2>/dev/null || true
# Das Startbild liegt auf der Box unter ~/pluggytv-start/ - genau dort
# sucht pluggytv-start.sh es: STARTBILD="$HOME/pluggytv-start/index.html".
# Der Ordner im Projekt heisst box/startbild/; die beiden Namen sind
# verschieden, und das ist beim ersten Entwurf dieses Skripts prompt
# schiefgegangen.
if [ -d "$HIER/box/startbild" ]; then
  tun install -d -o "$NUTZER" -g "$NUTZER" -m 755 "/home/$NUTZER/pluggytv-start"
  for b in "$HIER"/box/startbild/*; do
    [ -f "$b" ] || continue
    ablegen "box/startbild/$(basename "$b")" \
            "/home/$NUTZER/pluggytv-start/$(basename "$b")" "$NUTZER:$NUTZER" 644
  done
fi
tun install -d -o "$NUTZER" -g "$NUTZER" -m 755 /media/pluggytv
tun udevadm control --reload-rules
tun systemctl daemon-reload
tun sysctl --system -q
fi

# --------------------------------------------------------------------
if lauf 7; then
titel "7. Das Projekt und seine Python-Umgebung"
if [ "$HIER" = "$ZIEL" ]; then
  sagen "laeuft schon aus $ZIEL heraus"
else
  # Der erste Entwurf fragte hier nach $ZIEL/.git - und haette damit eine
  # laufende Installation ueberschrieben, denn die Box traegt nur das
  # Anwendungspaket, keinen Git-Baum. Gefragt wird jetzt, ob da ueberhaupt
  # etwas liegt.
  if [ -e "$ZIEL/pluggytv" ] || [ -e "$ZIEL/.venv" ]; then
    sagen "$ZIEL ist belegt - ich fasse es NICHT an."
    offen "Projekt in $ZIEL von Hand aktualisieren (git pull, oder von Hand kopieren)"
  else
    tun install -d -o "$NUTZER" -g "$NUTZER" -m 755 "$ZIEL"
    tun cp -a "$HIER/." "$ZIEL/"
    tun chown -R "$NUTZER:$NUTZER" "$ZIEL"
  fi
fi

if [ -x "$ZIEL/.venv/bin/python" ]; then
  sagen "venv ist da: $("$ZIEL/.venv/bin/python" --version 2>&1)"
else
  tun sudo -u "$NUTZER" python3 -m venv "$ZIEL/.venv"
fi
if [ -f "$ZIEL/requirements.txt" ]; then
  tun sudo -u "$NUTZER" "$ZIEL/.venv/bin/pip" install -q --upgrade pip
  tun sudo -u "$NUTZER" "$ZIEL/.venv/bin/pip" install -q -r "$ZIEL/requirements.txt"
  sagen "Python-Pakete: $(sudo -u "$NUTZER" "$ZIEL/.venv/bin/pip" list --format=freeze 2>/dev/null | wc -l)"
else
  offen "requirements.txt fehlt in $ZIEL"
fi
fi

# --------------------------------------------------------------------
if lauf 8; then
titel "8. Firmware: was die Hardware verlangt"
# Nur SAGEN, nicht mitliefern. Fuer die Demodulator-Blobs gibt es keine
# dokumentierte Weitergabeerlaubnis - siehe Kopf dieser Datei.
if [ -x "$ZIEL/.venv/bin/python" ] && [ -d "$ZIEL/pluggytv" ]; then
  (cd "$ZIEL" && sudo -u "$NUTZER" .venv/bin/python - <<'PY'
import sys
sys.path.insert(0, ".")
try:
    from pluggytv import firmware as fw
except Exception as e:                                   # noqa: BLE001
    print("  (Pruefung nicht moeglich: %s)" % e); raise SystemExit(0)
# nur_dvb=True, weil der WLAN-Treiber Varianten erklaert, die er nicht
# braucht: rwnx_settings.ini, fmacfw.ihex und ldpcram.bin fehlen auf
# dieser Box und das WLAN laeuft trotzdem. Er haengt an seinem eigenen
# DKMS-Befund, nicht an dieser Liste.
luecken = fw.luecken_der_hardware(nur_dvb=True)
if not luecken:
    print("  Jeder gebundene Treiber hat seine Firmware.")
else:
    print("  Diese Dateien verlangt die vorhandene Hardware und findet sie nicht:")
    for treiber, datei in luecken:
        print("    %-18s braucht %s" % (treiber, datei))
    print()
    print("  Fuer dvb-demod-* gibt es keine dokumentierte Weitergabeerlaubnis;")
    print("  darum liefert dieses Projekt sie nicht mit. Sie liegen nach")
    print("  /lib/firmware/, danach genuegt ein Neustart des Treibers.")
PY
  ) || true
else
  sagen "(venv oder Projekt noch nicht da - uebersprungen)"
fi
fi

# --------------------------------------------------------------------
if lauf 9; then
titel "9. Die Erweiterung fuer die Fremd-Apps"
# In Netflix, Disney+, Joyn und den Mediatheken soll beim Start einer
# Wiedergabe dieselbe Einblendung stehen wie im Portal. Die laufen in
# einem eigenen Chrome-Fenster, das der Server nicht sieht - also muss
# eine Erweiterung IN der Seite sie zeichnen.
#
# Gepackt wird HIER, auf dem Geraet, und nicht im Lager: so liegt der
# private Signierschluessel nie in einem oeffentlichen Repository. Jede
# Box bekommt ihren eigenen, und die Richtlinie unten nennt die daraus
# errechnete Kennung.
#
# --load-extension waere einfacher gewesen, aber Google hat den Schalter
# ab Chrome 137 aus den eigenen Builds entfernt. Bleibt die Richtlinie.
if [ -d "$ZIEL/box/erweiterung" ] && [ -x "$ZIEL/.venv/bin/python" ]; then
  if [ "$TROCKEN" = 1 ]; then
    sagen "  [waere] Erweiterung packen und Richtlinie schreiben"
  else
    KENNUNG=$(su "$NUTZER" -c "cd '$ZIEL' && .venv/bin/python -m pluggytv.erweiterung packen" 2>&1 | tail -1)
    case "$KENNUNG" in
      [a-p][a-p]*)
        sagen "gepackt, Kennung $KENNUNG"
        python3 - "$KENNUNG" <<'PY' > /etc/opt/chrome/policies/managed/pluggytv-erweiterung.json
import json, sys
k = sys.argv[1]
b = "http://127.0.0.1:5000"
print(json.dumps({
    "_kommentar": [
        "Von box/einrichten.sh erzeugt - NICHT von Hand aendern.",
        "Die Kennung gehoert zum Signierschluessel DIESER Box.",
        "Neu erzeugen: python -m pluggytv.erweiterung packen",
    ],
    "ExtensionInstallForcelist": [k + ";" + b + "/erweiterung/update.xml"],
    "ExtensionInstallSources": [b + "/*"],
}, indent=2, ensure_ascii=False))
PY
        sagen "Richtlinie: /etc/opt/chrome/policies/managed/pluggytv-erweiterung.json"
        GETAN=$((GETAN+1))
        ;;
      *)
        sagen "Packen fehlgeschlagen: $KENNUNG"
        ;;
    esac
  fi
else
  sagen "(box/erweiterung oder venv noch nicht da - uebersprungen)"
fi
fi

# --------------------------------------------------------------------
titel "Was noch von Hand bleibt"
offen "WLAN einrichten:  nmtui   (oder nmcli device wifi connect ...)"
offen "Rechnername setzen: hostnamectl set-hostname pluggytv-01"
offen "BIOS: Power Failure Recovery auf \"Always On\", Startverzug kuerzen"
offen "Neu starten - erst danach laeuft die ganze Startkette"
for z in "${OFFEN[@]}"; do sagen "* $z"; done

titel "Zusammenfassung"
if [ "$TROCKEN" = 1 ]; then
  sagen "Trockenlauf - nichts veraendert."
else
  sagen "$GETAN Aenderungen vorgenommen."
  sagen "Gesicherte Dateien tragen die Endung .vor-einrichten"
fi
sagen ""
sagen "Danach pruefen:  cd $ZIEL && .venv/bin/python -m pluggytv check"
