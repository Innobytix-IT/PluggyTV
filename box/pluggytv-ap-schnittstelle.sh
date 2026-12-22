#!/bin/sh
# Eine zweite WLAN-Schnittstelle im AP-Betrieb anlegen.
#
# Nach /usr/local/bin/pluggytv-ap-schnittstelle kopieren, root:root, 755.
# Gestartet von pluggytv-ap-schnittstelle.service beim Hochfahren.
#
# WARUM DAS EIN EIGENER DIENST IST
#
# PluggyTV laeuft als "pluggy": agetty meldet ihn an tty1 automatisch an,
# .xinitrc startet pluggytv-start.sh. Dieser Benutzer darf keine
# Netzschnittstelle anlegen - am 22.12.2026 gemessen:
#
#   pluggy: iw dev ... interface add  ->  Operation not permitted (-1)
#   root:   dasselbe                  ->  angelegt
#
# Drei Wege waren moeglich. Eine sudo-Regel haette pluggy ein Recht
# gegeben, das er nur einmal beim Start braucht. CAP_NET_ADMIN auf das
# iw-Programm haette es JEDEM Aufrufer gegeben. Bleibt dieser: einmal
# beim Hochfahren, als root, und danach liegt sie einfach da. Sie kostet
# nichts, solange kein Hotspot auf ihr laeuft.
#
# WARUM UEBERHAUPT EINE ZWEITE
#
# "nmcli device wifi hotspot" schaltet die vorhandene Schnittstelle um,
# auch auf Geraeten, die mehr koennen - danach ist die WLAN-Verbindung
# weg. Mit einer zweiten bleibt sie stehen, und die Einrichtung laeuft
# ohne Blindflug. Siehe wlan.kann_gleichzeitig().
set -eu

NAME=ap0

melde() { echo "pluggytv-ap: $*"; }

# 0. Auf das Funkgeraet warten.
#
# Am 22.12.2026 nach einem echten Neustart gesehen: Der Dienst lief um
# 20:30:16 und meldete "kein Funkgeraet - nichts zu tun". Der WLAN-Stick
# haengt an USB, und der Kernel braucht nach dem Hochfahren ein paar
# Sekunden, bis er ihn aufgezaehlt und den Treiber geladen hat. Die Unit
# startet aber frueh (Before=NetworkManager.service), damit die zweite
# Schnittstelle dasteht, bevor NetworkManager die Geraete einsammelt.
#
# Ohne dieses Warten lag die Schnittstelle nach JEDEM Neustart nicht
# bereit - gefunden hat das kein Trockenlauf, nur ein echter Neustart.
WARTE_HOECHSTENS=30
versuch=0
while [ "$versuch" -lt "$WARTE_HOECHSTENS" ]; do
    for pfad in /sys/class/net/*/wireless; do
        [ -d "$pfad" ] && break 2
    done
    versuch=$((versuch + 1))
    sleep 1
done
if [ "$versuch" -gt 0 ]; then
    melde "auf das Funkgeraet gewartet: ${versuch} s"
fi

# 1. Welches ist das EIGENTLICHE Funkgeraet?
#
# Nicht einfach das erste: Laeuft dieser Dienst ein zweites Mal, liegt
# die Zweitschnittstelle schon da, und sie kann alphabetisch VORNE
# stehen - auf der Box heisst sie wlx86772b020a4f, das Geraet selbst
# wlx8c772b020a4f, und "86" kommt vor "8c". Am 22.12.2026 meldete das
# Skript deshalb "zweite Schnittstelle liegt schon da" und nannte das
# Hauptgeraet.
#
# Unterschieden wird am Betriebszustand: Das eigentliche Geraet steht
# auf "managed" und traegt die Verbindung. Gibt es mehrere mit
# managed, entscheidet, welches eine IP-Adresse hat.
DEV=""
for pfad in /sys/class/net/*/wireless; do
    [ -d "$pfad" ] || continue
    kandidat=$(basename "$(dirname "$pfad")")
    case "$kandidat" in
        p2p-*) continue ;;
    esac
    # Mit Adresse? Dann ist es das Hauptgeraet, Frage beantwortet.
    if ip -4 -o addr show "$kandidat" 2>/dev/null | grep -q inet; then
        DEV="$kandidat"
        break
    fi
    # Sonst merken, falls gar keines eine Adresse hat (erster Start).
    [ -z "$DEV" ] && DEV="$kandidat"
done
if [ -z "$DEV" ]; then
    melde "kein Funkgeraet - nichts zu tun"
    exit 0
fi

# 2. Kann es ueberhaupt AP-Betrieb, und beides zugleich?
#
# Dieselbe Zeile, die wlan.kann_gleichzeitig() liest. Steht AP mit
# managed in EINER Gruppe, geht nur eines von beidem - dann waere eine
# zweite Schnittstelle sinnlos und wuerde beim Hotspot-Start stoeren.
PHY=$(cat "/sys/class/net/$DEV/phy80211/name" 2>/dev/null || echo "")
if [ -z "$PHY" ]; then
    melde "keine phy zu $DEV - uebersprungen"
    exit 0
fi

KOMBI=$(iw phy "$PHY" info 2>/dev/null \
        | sed -n '/valid interface combinations/,/^\t[A-Za-z]/p' \
        | tr '\n' ' ')
# "In DERSELBEN Klammer" heisst: kein } dazwischen.
#
# Ein erstes Muster lautete *'#{ managed'*'AP'*'} <='* und war viel zu
# lasch - zwischen den Teilen darf beliebiger Text stehen, auch eine
# schliessende Klammer. Es traf damit genau die Zeile, die das
# Gegenteil aussagt:
#
#   #{ managed, mesh point } <= 1, #{ AP } <= 1, ...
#
# Der Trockenlauf meldete deshalb "kann nicht gleichzeitig" auf einem
# Geraet, das es nachweislich kann. grep mit [^}] laesst keine Klammer
# dazwischen zu - dieselbe Logik, die wlan.kann_gleichzeitig() in
# Python schon richtig hat.
if echo "$KOMBI" | grep -qE '#\{[^}]*managed[^}]*\bAP\b[^}]*\}'; then
    melde "$DEV kann AP und managed nicht gleichzeitig - uebersprungen"
    exit 0
fi
if ! echo "$KOMBI" | grep -qE '#\{[^}]*\bAP\b[^}]*\}'; then
    melde "$DEV meldet keinen eigenstaendigen AP-Betrieb - uebersprungen"
    exit 0
fi

# 3. Liegt schon eine zweite Schnittstelle da?
#
# Nach einem Neustart des Dienstes ohne Neustart der Box waere sie noch
# da. Zweimal anlegen schlaegt fehl, und das soll kein Fehler sein.
VORHANDEN=$(iw dev 2>/dev/null | awk '/Interface/ {print $2}' \
            | grep -v "^${DEV}$" | grep -v '^p2p-' | head -1)
if [ -n "$VORHANDEN" ]; then
    melde "zweite Schnittstelle liegt schon da: $VORHANDEN"
    ip link set "$VORHANDEN" up 2>/dev/null || true
    exit 0
fi

# 4. Anlegen.
#
# ACHTUNG, DER NAME AENDERT SICH: systemd-udevd benennt "ap0" sofort um -
# am 22.12.2026 auf der Box in "wlx86772b020a4f", dieselbe MAC wie das
# Funkgeraet mit gesetztem locally-administered-Bit. Wer danach "ap0"
# anspricht, bekommt *Cannot find device "ap0"*, obwohl sie laeuft.
# Deshalb wird hinterher nachgesehen, wie sie wirklich heisst.
if ! iw dev "$DEV" interface add "$NAME" type __ap 2>/dev/null; then
    melde "Anlegen auf $DEV fehlgeschlagen"
    exit 0
fi

ECHT=$(iw dev 2>/dev/null | awk '/Interface/ {print $2}' \
       | grep -v "^${DEV}$" | grep -v '^p2p-' | head -1)
if [ -z "$ECHT" ]; then
    melde "angelegt, aber nicht wiedergefunden"
    exit 0
fi

ip link set "$ECHT" up 2>/dev/null || true
melde "zweite Schnittstelle bereit: $ECHT (angelegt als $NAME, auf $DEV)"
