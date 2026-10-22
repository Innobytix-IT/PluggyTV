#!/bin/sh
# Lautstaerke der Vorgabe-Senke aendern und den neuen Stand ans Portal melden.
#
# Aufgerufen aus den Medientasten-Bindungen von openbox, siehe
# box/openbox-medientasten.xml.
#
# Gedeckelt bei 100 Prozent: PulseAudio laesst mehr zu und verstaerkt dann
# in Software, was hoerbar verzerrt. Lauter als die Quelle gehoert der
# Regler des Fernsehers, nicht dieser hier.
case "$1" in
  hoch)   pactl set-sink-volume @DEFAULT_SINK@ +5% ;;
  runter) pactl set-sink-volume @DEFAULT_SINK@ -5% ;;
  stumm)  pactl set-sink-mute   @DEFAULT_SINK@ toggle ;;
esac

jetzt=$(pactl get-sink-volume @DEFAULT_SINK@ 2>/dev/null | head -1 | grep -oE "[0-9]+%" | head -1 | tr -d "%")
if [ -n "$jetzt" ] && [ "$jetzt" -gt 100 ]; then
  pactl set-sink-volume @DEFAULT_SINK@ 100%
  jetzt=100
fi

# Dem Portal Bescheid geben, damit es den Balken zeigen kann. Es regelt ja
# nicht selbst und wuesste sonst nicht, wohin geregelt wurde. Schlaegt das
# fehl, ist nur der Balken weg - der Ton stimmt trotzdem, deshalb kein
# Abbruch und eine kurze Frist.
if [ -n "$jetzt" ]; then
  if pactl get-sink-mute @DEFAULT_SINK@ 2>/dev/null | grep -qi "yes"; then
    stumm=true
  else
    stumm=false
  fi
  curl -s -m 2 -X POST http://127.0.0.1:5000/api/volume \
       -d "level=$jetzt" -d "muted=$stumm" >/dev/null 2>&1
fi
exit 0
