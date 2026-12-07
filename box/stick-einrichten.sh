#!/bin/bash
# Die USB-Erkennung auf einer Box einrichten. Als root ausfuehren.
#
#     bash stick-einrichten.sh            einrichten
#     bash stick-einrichten.sh --pruefen  nur nachsehen, nichts aendern
#
# Drei Dateien an drei Stellen - deshalb dieses Skript. Auf einer Box,
# die ausgeliefert wird, soll das ein Schritt sein und nicht drei, bei
# denen man einen vergessen kann.
set -u

HIER=$(cd "$(dirname "$0")" && pwd)
NUR_PRUEFEN=${1:-}

ZIELE="
/usr/local/sbin/pluggytv-stick.sh|pluggytv-stick.sh|755
/etc/systemd/system/pluggytv-stick@.service|pluggytv-stick@.service|644
/etc/udev/rules.d/99-pluggytv-stick.rules|99-pluggytv-stick.rules|644
"

if [ "$NUR_PRUEFEN" = "--pruefen" ]; then
  echo "=== Ist die USB-Erkennung eingerichtet? ==="
  alles=ja
  echo "$ZIELE" | while IFS='|' read -r ziel quelle _; do
    [ -z "$ziel" ] && continue
    if [ -f "$ziel" ]; then
      if cmp -s "$ziel" "$HIER/$quelle"; then
        echo "  [ok]  $ziel"
      else
        echo "  [!!]  $ziel  weicht von $quelle ab"
      fi
    else
      echo "  [!!]  $ziel  fehlt"
    fi
  done
  echo "  Einhaengeort /media/pluggytv: $([ -d /media/pluggytv ] && echo da || echo fehlt)"
  echo "  derzeit eingehaengt:"
  findmnt -rno TARGET,SOURCE,FSTYPE,OPTIONS 2>/dev/null \
    | grep '/media/pluggytv' | sed 's/^/    /' || echo "    nichts"
  exit 0
fi

if [ "$(id -u)" != "0" ]; then
  echo "Bitte als root ausfuehren." >&2
  exit 1
fi

echo "=== Dateien an ihren Platz ==="
echo "$ZIELE" | while IFS='|' read -r ziel quelle rechte; do
  [ -z "$ziel" ] && continue
  if [ ! -f "$HIER/$quelle" ]; then
    echo "  FEHLT in diesem Ordner: $quelle"
    exit 1
  fi
  install -D -m "$rechte" "$HIER/$quelle" "$ziel"
  echo "  $ziel  ($rechte)"
done

echo
echo "=== Einhaengeort ==="
mkdir -p /media/pluggytv
chmod 755 /media/pluggytv
echo "  /media/pluggytv angelegt"

echo
echo "=== Regeln und Dienste neu einlesen ==="
udevadm control --reload && echo "  udev neu eingelesen"
systemctl daemon-reload && echo "  systemd neu eingelesen"

echo
echo "=== Nachkontrolle ==="
bash "$0" --pruefen | tail -n +2

echo
echo "Fertig. Zum Abnehmen einen Stick mit einer .m3u einstecken und"
echo "nachsehen:  tail -f /var/log/pluggytv-stick.log"
