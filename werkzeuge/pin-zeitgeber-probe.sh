#!/bin/bash
# Nachweisen, dass nur der juengste Druck auf den PIN-Knopf abschalten darf.
#
#     werkzeuge/pin-zeitgeber-probe.sh
#
# Auf der Box als root auszufuehren; geschaltet wird als "pluggy". Braucht
# einen laufenden Server und einen laufenden X-Server.
#
# ACHTUNG: DIESE PROBE MACHT DEN FERNSEHER MINUTENLANG DUNKEL.
# Sie legt die Box absichtlich schlafen und wartet zwei volle PIN-Fenster
# ab, also gut vier Minuten. Erst nachsehen, ob jemand zusieht.
#
# WARUM ES DAS GIBT
#
# Am 18.12.2026 ging mitten im Koppeln das Bild aus. Aus dem Protokoll:
#
#     22:57:21  PIN am Fernseher angefordert (Box war wach)
#     22:58:56  PIN am Fernseher angefordert (Box war in Ruhe)
#     23:00:26  PIN-Fenster abgelaufen, niemand hat gekoppelt - zurueck
#
# 23:00:26 ist 22:57:21 + 185 s, also der Zeitgeber des ERSTEN Drucks. Er
# schaltete ab, obwohl das Fenster des zweiten noch lief: statt 185
# Sekunden blieben 90 zum Ablesen. Jeder Druck startet naemlich seinen
# eigenen Zeitgeber, die Merkstellen sind aber allen gemeinsam - ein alter
# Zeitgeber urteilte nach dem Zustand eines neueren. Dahin kommt jeder,
# der sich vertippt und fuer eine frische PIN noch einmal drueckt.
#
# Seither traegt jeder Druck eine Nummer und gibt sie seinem Zeitgeber
# mit. Diese Probe spielt genau den Abend nach und sieht nach, ob der
# ueberholte Zeitgeber die Finger stillhaelt.
#
# WARUM SIE SICH DIE ZEITEN BEIM SERVER HOLT
#
# Fenster (PIN_KNOPF_FENSTER) und Sperre (PIN_KNOPF_SPERRE) stehen in
# server.py und sind schon einmal gewandert. Fest verdrahtet wuerde die
# Probe nach so einer Aenderung zu frueh nachsehen und "bestanden" melden,
# ohne dass ein Zeitgeber ueberhaupt faellig war - der gefaehrlichste
# Fehlschlag einer Pruefung ist der, der gruen aussieht. Die Antwort des
# Endpunkts nennt beides selbst: "seconds" das Fenster, und ein zweiter
# Druck sofort danach wird mit 429 und "retry_in" abgewiesen.
#
# WARUM DER KNOPF OHNE SITZUNG UND OHNE HERKUNFT ERREICHBAR IST
#
# Das ist kein Loch, das ist sein Zweck: Gerufen wird er von der
# Anmeldeseite, also von jemandem, der keine Sitzung hat. Und
# same_origin() laesst eine Anfrage ohne Origin- und Referer-Kopf durch,
# weil Browser bei einfachen Navigationen keinen setzen. Darum genuegt
# hier ein nacktes curl.
set -u

ADRESSE=${PLUGGY_ADRESSE:-http://127.0.0.1:5000}
LOG=${PLUGGY_LOG:-/home/pluggy/pluggytv.log}
MARKE=/home/pluggy/.pluggytv-ruhe
# Zugabe, damit der Zeitgeber sicher gelaufen ist, bevor nachgesehen wird.
# Er feuert PIN_KNOPF_FENSTER + 5 s nach dem Druck.
NACHLAUF=5
ZUGABE=10

if [ "$(id -u)" != "0" ]; then
  echo "Diese Probe muss als root laufen (sie schaltet den Bildausgang)."
  exit 2
fi

AUTH=$(pgrep -a Xorg | grep -oE "/tmp/serverauth\.[A-Za-z0-9]+" | head -1)
if [ -z "$AUTH" ]; then
  echo "Kein laufender X-Server gefunden - ohne ihn laesst sich der"
  echo "Bildausgang nicht schalten, und die Probe pruefte nichts."
  exit 2
fi

ruhe_setzen() {
  su - pluggy -c "cd /home/pluggy/pluggytv && DISPLAY=:0 XAUTHORITY=$AUTH .venv/bin/python -c 'from pluggytv import ruhe; print(ruhe.setzen($1))'"
}

# Die Box muss WACH anfangen, aus zwei Gruenden. Erstens prueft die Probe
# sonst etwas anderes: Druck 1 wuerde selbst wecken und damit "weckte"
# setzen, und der gefaehrliche Fall waere gar nicht nachgestellt.
# Zweitens raeumt diese Probe am Ende auf, indem sie das Bild anmacht -
# fing die Box in Ruhe an, hat jemand den Fernseher mit Absicht
# ausgeschaltet, und dann hat ihn kein Werkzeug wieder anzumachen.
if [ -e "$MARKE" ]; then
  echo "Die Box ist in Ruhe - jemand hat den Fernseher ausgeschaltet."
  echo "Erst einschalten, dann proben. (Diese Probe schaltet am Ende"
  echo "selbst ein und wuerde seine Entscheidung ueberfahren.)"
  exit 2
fi

# Der Fernseher darf nie dunkel zurueckbleiben - auch nicht, wenn jemand
# die Probe mit Strg-C abbricht oder sie unterwegs scheitert.
aufraeumen() {
  echo
  echo "Bild wieder anmachen"
  ruhe_setzen False >/dev/null 2>&1
  if [ -e "$MARKE" ]; then
    echo "  ACHTUNG: die Box ist noch in Ruhe - von Hand nachsehen!"
  else
    echo "  Box ist wach"
  fi
}
trap aufraeumen EXIT

druecke() { curl -s --max-time 10 -X POST "$ADRESSE/api/pin-am-fernseher"; }
feld() { grep -oE "\"$1\":[0-9]+" | cut -d: -f2; }
stand() { [ -e "$MARKE" ] && echo "IN RUHE (Bild aus)" || echo "wach (Bild an)"; }
warte_bis() { while [ "$(date +%s)" -lt "$1" ]; do sleep 2; done; }
neue_zeilen() {
  sed -n "$((AB + 1)),\$p" "$LOG" | grep -E "PIN|Ruhe|Zeitgeber" | sed 's/^/    /'
}

AB=$(wc -l < "$LOG")

# --- Druck 1: die Box ist wach, sein Zeitgeber ist der gefaehrliche -----
echo "Druck 1 - die Box soll wach sein, sie ist $(stand)"
T0=$(date +%s)
ANTWORT=$(druecke)
echo "  Antwort: $ANTWORT"
FENSTER=$(printf '%s' "$ANTWORT" | feld seconds)
if [ -z "$FENSTER" ]; then
  echo "  Der Endpunkt hat kein \"seconds\" genannt - Probe abgebrochen."
  exit 2
fi

# --- Die Sperre beim Server erfragen, statt sie zu raten ----------------
SPERRE=$(druecke | feld retry_in)
[ -z "$SPERRE" ] && SPERRE=21
echo "  Fenster: ${FENSTER} s, Sperre: ${SPERRE} s (vom Server genannt)"

A_FAELLIG=$((T0 + FENSTER + NACHLAUF))
echo "  Zeitgeber A wird faellig um $(date -d "@$A_FAELLIG" +%H:%M:%S)"

# --- Box schlafen legen, damit der zweite Druck sie WECKT ---------------
warte_bis $((T0 + SPERRE + 1))
echo
echo "Box schlafen legen - jetzt geht das Bild aus"
ruhe_setzen True | sed 's/^/  /'
echo "  Box: $(stand)"

# --- Druck 2: er weckt, und ab hier ist er der juengste ------------------
sleep 4
echo
echo "Druck 2 - die Box ist in Ruhe, er weckt sie"
P2=$(date +%s)
ANTWORT=$(druecke)
echo "  Antwort: $ANTWORT"
case "$ANTWORT" in
  *'"woke":true'*) ;;
  *) echo "  Er hat NICHT geweckt - dann prueft die Probe nicht, was sie soll."
     exit 2 ;;
esac
B_FAELLIG=$((P2 + FENSTER + NACHLAUF))
echo "  Box: $(stand)"
echo "  Zeitgeber B wird faellig um $(date -d "@$B_FAELLIG" +%H:%M:%S)"

# --- Der eigentliche Nachweis -------------------------------------------
warte_bis $((A_FAELLIG + ZUGABE))
echo
echo "Zeitgeber A war um $(date -d "@$A_FAELLIG" +%H:%M:%S) faellig:"
neue_zeilen
A_STAND=$(stand)
echo "  Box: $A_STAND"

UEBERHOLT=no
sed -n "$((AB + 1)),\$p" "$LOG" | grep -q "ist ueberholt" && UEBERHOLT=ja

# --- Und der juengste Zeitgeber darf sehr wohl abschalten ----------------
warte_bis $((B_FAELLIG + ZUGABE))
echo
echo "Zeitgeber B war um $(date -d "@$B_FAELLIG" +%H:%M:%S) faellig:"
neue_zeilen
echo "  Box: $(stand)"

echo
if [ "$UEBERHOLT" = "ja" ] && [ "$A_STAND" = "wach (Bild an)" ]; then
  echo "BESTANDEN: der ueberholte Zeitgeber hat die Finger stillgehalten,"
  echo "           und die Box blieb im Fenster des zweiten Drucks wach."
  ERGEBNIS=0
else
  echo "DURCHGEFALLEN: Zeitgeber A hat eingegriffen."
  echo "  Protokollzeile \"ist ueberholt\" gefunden: $UEBERHOLT"
  echo "  Box nach seinem Ablauf: $A_STAND"
  echo "  Genau das ist der Fehler vom 18.12.2026 - siehe zurueck() in"
  echo "  pluggytv/server.py und die Pruefungen in tests/test_ruhe.py."
  ERGEBNIS=1
fi

# Was Zeitgeber B getan hat, entscheidet die Probe NICHT: ohne gekoppeltes
# Handy soll er abschalten, mit einem bleibt die Box zu Recht wach. Beides
# steht oben im Protokoll und ist von Hand zu lesen.
exit $ERGEBNIS
