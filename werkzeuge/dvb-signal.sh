#!/bin/bash
# Signalguete auf allen deutschen DVB-T2-Frequenzen abklopfen.
#
#     werkzeuge/dvb-signal.sh
#
# Braucht dvb-tools (dvbv5-zap) und einen erkannten Tuner unter /dev/dvb.
#
# Ausgegeben wird nicht nur "Lock", sondern C/N - daran entscheidet sich
# alles. Deutsches DVB-T2 HD faehrt 256QAM und braucht etwa 17 bis 20 dB.
# Ein Einrasten bei 8 dB sieht nach Erfolg aus und traegt trotzdem keine
# einzige Sendertabelle: der Tuner hoert jemanden sprechen, versteht aber
# kein Wort. Gemessen am 20.10.2026 mit einer Zimmerantenne: 4,5 dB im
# Raum, 10,1 dB am Fenster, beides zu wenig.
#
# Genau das soll die verkaufte Box ihrem Besitzer spaeter selbst zeigen,
# waehrend er die Antenne ausrichtet. "Keine Sender gefunden" laesst ihn
# sonst das Geraet verdaechtigen statt die Antenne.
#
# Die Kanaldatei wird je Frequenz neu geschrieben statt per
# Prozessersetzung uebergeben: <(...) ueberlebt den Weg durch SSH und
# mehrere Anfuehrungsebenen nicht.
export LC_ALL=C
TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT

printf "  %-10s %-8s %-12s %-12s %s
" "Frequenz" "Zustand" "Signal" "C/N" "Bewertung"
printf "  %-10s %-8s %-12s %-12s %s
" "--------" "-------" "------" "---" "---------"

gefunden=0
for f in 474 482 490 498 506 514 522 530 538 546 554 562 570 578 586 594          602 610 618 626 634 642 650 658 666 674 682 690; do
  printf "[x]
	DELIVERY_SYSTEM = DVBT2
	FREQUENCY = %d000000
	BANDWIDTH_HZ = 8000000
	INVERSION = AUTO
" "$f" > "$TMP"
  aus=$(timeout 14 dvbv5-zap -a 0 -f 0 -c "$TMP" -t 6 -o /dev/null x 2>&1)
  lock=$(echo "$aus" | grep -oE "Lock +\(0x1f\)" | tail -1)
  [ -z "$lock" ] && continue
  gefunden=$((gefunden + 1))
  sig=$(echo "$aus" | grep -oE "Signal= *[0-9.]+%"  | tail -1 | tr -d " ")
  cn=$(echo  "$aus" | grep -oE "C/N= *[0-9.]+dB"    | tail -1 | tr -d " ")
  zahl=$(echo "$cn" | grep -oE "[0-9.]+")
  urteil="zu schwach"
  awk -v c="${zahl:-0}" 'BEGIN{exit !(c>=10 && c<17)}' && urteil="grenzwertig"
  awk -v c="${zahl:-0}" 'BEGIN{exit !(c>=17)}'         && urteil="gut - sollte tragen"
  printf "  %-10s %-8s %-12s %-12s %s
" "${f} MHz" "Lock" "${sig:-?}" "${cn:-?}" "$urteil"
done

echo
if [ "$gefunden" = "0" ]; then
  echo "  Keine Frequenz rastet ein. Antenne angeschlossen? DVB-T2 am Ort"
  echo "  ueberhaupt verfuegbar? Die Empfangsprognose auf dvb-t2hd.de hilft."
else
  echo "  $gefunden Frequenz(en) eingerastet. Unter 17 dB ist kein stabiles"
  echo "  Bild zu erwarten - Antenne hoeher, ans Fenster, oder eine aktive."
fi
