#!/bin/bash
#
# Die Funkstrecke der Box ueber Tage mitschreiben.
#
#   box/wlan-beobachten.sh            einmal messen und anhaengen
#   box/wlan-beobachten.sh --einbauen alle 5 Minuten, ueber cron
#   box/wlan-beobachten.sh --bericht  zusammenfassen
#   box/wlan-beobachten.sh --entfernen  cron-Eintrag weg (Protokoll bleibt)
#
# WOZU
#
# Am 16.12.2026 stand die Frage, ob der WLAN-Stick am hinteren USB-Anschluss
# schlechter funkt als am vorderen - die LED stoert dort naemlich nicht im
# Sichtfeld. Ein Tag gegen einen Tag war zu wenig: drei Abbrueche gegen vier
# sagt nichts. Also wird laenger gemessen.
#
# WAS NICHT GEHT
#
# "iw station dump" liefert bei aic8800 nichts - Wiederholungs- und
# Fehlzaehler der Sendestrecke gibt es also nicht. Gemessen wird, was der
# Treiber hergibt: Feldstaerke, Frequenz, Zugangspunkt, Senderaten und die
# Zahl der Verbindungsabbrueche seit dem Start.
#
# EINE LEERE ZEILE IST KEINE ENTWARNUNG
#
# Besteht keine Verbindung, steht das ausdruecklich als "KEINE-VERBINDUNG"
# im Protokoll. Leere Felder liessen sich sonst als "alles in Ordnung"
# lesen, und genau dieser Fehler hat dieses Projekt schon zweimal Zeit
# gekostet.

set -u
export LC_ALL=C

PROTOKOLL="${WLAN_PROTOKOLL:-/home/pluggy/wlan-beobachtung.log}"
EINTRAG="/etc/cron.d/pluggytv-wlan-beobachtung"
SELBST="$(readlink -f "$0")"

anschluss_finden() {
  local dev pfad
  dev=$(ls /sys/class/net | grep -E "^wl" | head -1)
  [ -z "$dev" ] && { echo "-"; return; }
  pfad=$(readlink -f "/sys/class/net/$dev/device" 2>/dev/null)
  echo "${pfad##*/}"
}

geraet() { ls /sys/class/net | grep -E "^wl" | head -1; }

messen() {
  local dev link zeit anschluss abbr
  dev=$(geraet)
  zeit=$(date --iso-8601=seconds)
  anschluss=$(anschluss_finden)
  abbr=$(journalctl -b 0 --no-pager 2>/dev/null \
         | grep -ci "CTRL-EVENT-DISCONNECTED")

  if [ -z "$dev" ]; then
    printf "%s\t-\tKEIN-GERAET\t-\t-\t-\t-\t-\t-\t%s\n" "$zeit" "$abbr"
    return
  fi

  link=$(iw dev "$dev" link 2>/dev/null)
  if ! printf "%s" "$link" | grep -qi "^Connected"; then
    printf "%s\t%s\tKEINE-VERBINDUNG\t-\t-\t-\t-\t-\t-\t%s\n" \
           "$zeit" "$anschluss" "$abbr"
    return
  fi

  printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n" \
    "$zeit" \
    "$anschluss" \
    "$(printf "%s" "$link" | sed -n "s/^Connected to \([0-9a-f:]*\).*/\1/p")" \
    "$(printf "%s" "$link" | sed -n "s/.*freq: \([0-9]*\).*/\1/p")" \
    "$(printf "%s" "$link" | sed -n "s/.*signal: \(-\?[0-9]*\) dBm.*/\1/p")" \
    "$(printf "%s" "$link" | sed -n "s/.*rx bitrate: \([0-9.]*\).*/\1/p")" \
    "$(printf "%s" "$link" | sed -n "s/.*tx bitrate: \([0-9.]*\).*/\1/p")" \
    "$(printf "%s" "$link" | sed -n "s/.*RX: \([0-9]*\) bytes.*/\1/p")" \
    "$(printf "%s" "$link" | sed -n "s/.*TX: \([0-9]*\) bytes.*/\1/p")" \
    "$abbr"
}

bericht() {
  [ -f "$PROTOKOLL" ] || { echo "  Noch kein Protokoll: $PROTOKOLL"; exit 1; }
  local n
  n=$(grep -vc "^#" "$PROTOKOLL")
  if [ "$n" -lt 2 ]; then
    echo "  NUR $n Messung(en) - zu wenig fuer eine Aussage."
    exit 1
  fi
  echo "  Messungen: $n   von $(grep -v "^#" "$PROTOKOLL" | head -1 | cut -f1)"
  echo "             bis $(grep -v "^#" "$PROTOKOLL" | tail -1 | cut -f1)"
  echo
  printf "  %-10s %7s %8s %8s %8s %8s %8s\n" \
         "Anschluss" "Proben" "ohne" "Signal" "best" "schlecht" "tx-Rate"
  grep -v "^#" "$PROTOKOLL" | awk -F"\t" '
    {
      a = $2; n[a]++
      if ($3 == "KEINE-VERBINDUNG" || $3 == "KEIN-GERAET") { weg[a]++; next }
      s[a] += $5; k[a]++
      if (!(a in best) || $5 > best[a]) best[a] = $5
      if (!(a in bad)  || $5 < bad[a])  bad[a]  = $5
      t[a] += $7
    }
    END {
      for (a in n)
        printf "  %-10s %7d %8d %8.1f %8d %8d %8.1f\n",
               a, n[a], weg[a] + 0,
               (k[a] ? s[a] / k[a] : 0), best[a] + 0, bad[a] + 0,
               (k[a] ? t[a] / k[a] : 0)
    }' | sort
  echo
  echo "  Abbrueche je Anschluss (hoechster Zaehler je Startabschnitt):"
  grep -v "^#" "$PROTOKOLL" | awk -F"\t" '
    { if ($10 + 0 >= hoch[$2]) hoch[$2] = $10 + 0 }
    END { for (a in hoch) printf "    %-10s %d\n", a, hoch[a] }' | sort
}

case "${1:-}" in
  --einbauen)
    [ "$(id -u)" = "0" ] || { echo "  Bitte als root."; exit 1; }
    printf '# Funkstrecke der Box mitschreiben - angelegt %s\n' "$(date +%F)" \
      > "$EINTRAG"
    printf 'SHELL=/bin/bash\nPATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\n' \
      >> "$EINTRAG"
    printf '*/5 * * * * root %s >> %s 2>/dev/null\n' "$SELBST" "$PROTOKOLL" \
      >> "$EINTRAG"
    chmod 644 "$EINTRAG"
    if [ ! -f "$PROTOKOLL" ]; then
      printf '# zeit\tanschluss\tbssid\tfreq\tsignal\trx_rate\ttx_rate\trx_bytes\ttx_bytes\tabbrueche\n' \
        > "$PROTOKOLL"
    fi
    echo "  eingebaut: $EINTRAG  (alle 5 Minuten)"
    echo "  Protokoll: $PROTOKOLL"
    ;;
  --entfernen)
    [ "$(id -u)" = "0" ] || { echo "  Bitte als root."; exit 1; }
    rm -f "$EINTRAG"
    echo "  cron-Eintrag entfernt. Das Protokoll bleibt: $PROTOKOLL"
    ;;
  --bericht) bericht ;;
  "") messen ;;
  *) sed -n "3,10p" "$SELBST" | sed "s/^# \?//"; exit 1 ;;
esac
