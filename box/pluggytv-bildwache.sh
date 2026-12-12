#!/bin/bash
# Die Bildschirmwache der PluggyTV-Box.
#
#     pluggytv-bildwache.sh            laeuft als Wache weiter
#     pluggytv-bildwache.sh --einmal   ein Durchgang, dann Schluss
#
# Nach ~/pluggytv-bildwache.sh auf der Box kopieren und ausfuehrbar machen.
# Gestartet wird sie von pluggytv-start.sh.
#
# WARUM EINE EIGENE DATEI
#
# Sie stand bis zum 09.12.2026 mitten im Startskript. Dort laesst sie sich
# nur erneuern, indem man die ganze Sitzung neu startet - also X, Chrome
# und den Server mit. Als der Ausschaltknopf dazukam, musste genau diese
# Wache etwas Neues lernen, und der Preis dafuer waere ein schwarzer
# Fernseher mitten am Abend gewesen.
#
# Hier laesst sie sich einzeln austauschen: alte beenden, neue starten,
# und niemand merkt etwas davon.
set -u

# --- Bildschirm, dauerhaft --------------------------------------------------
#
# X schaltet einen Ausgang nicht von selbst ein, der erst NACH dem Start
# auftaucht. Wer die Box einschaltet und den Fernseher danach, bekommt "kein
# Signal". Am 22.10.2026 am Geraet gesehen:
#
#     Kernel:  DP-1 connected, beste Mode 1920x1080
#     X:       DisplayPort-0 connected primary, aber KEIN aktiver Modus
#     Screen:  current 1024 x 768        <- Notaufloesung ins Nichts
#
# Der Kernel sah den Fernseher also, X liess den Ausgang trotzdem aus.
#
# Deshalb nicht einmal beim Start, sondern als Wache: der Zuschauer schaltet
# den Fernseher aus und wieder ein, wechselt den Eingang, zieht das Kabel.
# Jedes Mal muss das Bild von selbst wiederkommen - ohne Tastatur und ohne
# dass jemand hinter das Geraet kriecht.
#
# Erkannt wird ein abgeschalteter Ausgang daran, dass seine Zeile zwar
# "connected" sagt, aber keine Geometrie wie 1920x1080+0+0 traegt. "--auto"
# setzt dann die bevorzugte Aufloesung - keine festen Zahlen, damit auch ein
# 720p-Fernseher oder ein Monitor bedient wird.
AUS_UND_DRAN='/ connected/ { if ($0 !~ /[0-9][+][0-9]/) print $1 }'
ALLE_DRAN='/ connected/ { print $1 }'

# Der zweite Fall, am 16.11.2026 erlebt und oben nicht abgedeckt: der
# Ausgang ist AN, aber in der Notaufloesung.
#
#     DisplayPort-0 connected primary 640x480+0+0 ... 575mm x 323mm
#        1920x1080  60.00 +     <- der Fernseher kann es und will es
#        640x480    59.94*      <- gelaufen ist trotzdem das hier
#
# Die Box war um 18:11 hochgefahren, waehrend der Fernseher aus war. X
# nahm 640x480, weil es nichts zu fragen gab. Als der Fernseher anging,
# las X zwar alle Modi neu ein - aber niemand schaltete um.
#
# Die Wache darueber half nicht: deren Zeile traegt "640x480+0+0", und
# das "0+0" erfuellt ihr Muster "hat eine Geometrie". Fuer sie war alles
# in Ordnung. bildschirm.log hatte seit dem 24.10. keinen Eintrag mehr,
# waehrend am Fernseher ein 500x320 grosses Fenster stand.
#
# Deshalb hier nicht "hat der Ausgang eine Geometrie", sondern "ist der
# laufende Modus auch der bevorzugte". xrandr markiert den laufenden mit
# * und den bevorzugten mit +; sind beide gleich, steht auf derselben
# Zeile "*+" und es gibt nichts zu tun.
#
# Ein mit "--off" abgeschalteter Ausgang hat gar keinen laufenden Modus
# und wird hier nicht angefasst - sonst wuerde diese Wache dem
# Fernsehmodus aus display.py alle zehn Sekunden ins Handwerk pfuschen.
FALSCHE_AUFLOESUNG='
  function melde() {
    if (name != "" && aktiv != "" && gut != "" && aktiv != gut) print name
  }
  / connected/    { melde(); name=$1; aktiv=""; gut=""; next }
  / disconnected/ { melde(); name="";  aktiv=""; gut=""; next }
  /^[[:space:]]+[0-9]+x[0-9]+/ {
    if (index($0, "*") > 0) aktiv=$1
    if (index($0, "+") > 0) gut=$1
  }
  END { melde() }'

#: Overscan ausgleichen. Viele Fernseher schneiden am HDMI-Eingang zwei bis
#: fuenf Prozent ringsum ab und ziehen den Rest auf - ein Erbe aus der
#: Roehrenzeit. Am 22.10.2026 am Geraet gesehen: von der Programmtabelle
#: fehlten links die Sendernamen und rechts die Schaltflaechen.
#:
#: 48 mal 27 Pixel entsprechen den ueblichen 2,5 Prozent je Kante und
#: passten auf dem Pruefgeraet genau.
#:
#: BESSER WAERE, der Fernseher hoerte auf zu beschneiden - die Einstellung
#: heisst je nach Hersteller "Just Scan", "Screen Fit", "1:1" oder "Dot by
#: Dot". Underscan ist nur das Gegengift: die Box rechnet das Bild kleiner,
#: der Fernseher zieht es wieder auf. Zweimal skaliert kostet Schaerfe, und
#: das faellt bei kleiner Schrift auf. Deshalb gehoert der Wert spaeter in
#: die Einstellungen und an die Fernbedienung, nicht in diese Datei: er ist
#: von Fernseher zu Fernseher verschieden. 0 schaltet es ab.
UNTERRAND_H=0
UNTERRAND_V=0

bild_anpassen() {
  [ "$UNTERRAND_H" = "0" ] && [ "$UNTERRAND_V" = "0" ] && return
  for ausgang in $(xrandr --query 2>/dev/null | awk "$ALLE_DRAN"); do
    xrandr --output "$ausgang" --set underscan on                               >> "$HOME/bildschirm.log" 2>&1
    xrandr --output "$ausgang" --set "underscan hborder" "$UNTERRAND_H"         >> "$HOME/bildschirm.log" 2>&1
    xrandr --output "$ausgang" --set "underscan vborder" "$UNTERRAND_V"         >> "$HOME/bildschirm.log" 2>&1
  done
}

bildschirm_einschalten() {
  for ausgang in $(xrandr --query 2>/dev/null | awk "$AUS_UND_DRAN"); do
    echo "$(date '+%F %H:%M:%S') $ausgang haengt dran, ist aber aus" >> "$HOME/bildschirm.log"
    xrandr --output "$ausgang" --auto >> "$HOME/bildschirm.log" 2>&1
    # Der Rand gilt am Ausgang und faellt beim Abschalten weg - nach jedem
    # Einschalten also neu setzen, sonst sind die Raender wieder ab.
    bild_anpassen
  done
}

aufloesung_richten() {
  for ausgang in $(xrandr --query 2>/dev/null | awk "$FALSCHE_AUFLOESUNG"); do
    jetzt=$(xrandr --query | awk '/[*]/ { print $1; exit }')
    echo "$(date '+%F %H:%M:%S') $ausgang laeuft auf $jetzt statt auf dem bevorzugten Modus" \
      >> "$HOME/bildschirm.log"
    xrandr --output "$ausgang" --auto >> "$HOME/bildschirm.log" 2>&1
    bild_anpassen
  done
}

# Einmal sofort, damit das Bild steht, bevor der Browser kommt - sonst
# oeffnet er sich auf der Notaufloesung und bleibt zu klein.
# --- Ruhe ---------------------------------------------------------------
#
# Liegt diese Markierung, laesst die Wache den Bildschirm in Ruhe. Ohne
# sie waere der Ausschaltknopf auf der Fernbedienung wirkungslos: die
# Wache schaltet jeden angeschlossenen, aber abgeschalteten Ausgang
# binnen zehn Sekunden wieder ein - dafuer ist sie ja gebaut. Am
# 09.12.2026 hat sie beim Versuch genau das getan und das Signal nach 53
# Sekunden von selbst zurueckgeholt.
#
# SIE VERFAELLT NICHT. Bis zum 10.12.2026 standen hier zwoelf Stunden,
# als Vorsichtsmassnahme gegen eine vergessene Markierung. Die Massnahme
# war schlechter als das, wogegen sie schuetzen sollte: der Anwender
# schaltete um 22:50 aus, ging zur Arbeit, und um 10:50 lief die Frist
# ab. Der Fernseher bekam wieder ein Signal, ohne dass jemand darum
# gebeten hatte.
#
# Ueberfluessig ist sie ohnehin: die Ruhe endet, sobald jemand den Knopf
# drueckt, und dafuer muss nur der Server laufen - nicht der Bildschirm.
# Laeuft der Server nicht, hilft auch kein Verfall, denn dann nimmt
# niemand den Knopf entgegen.
#
# Geschrieben wird sie von pluggytv/ruhe.py, gelesen nur hier.
RUHEMARKE="$HOME/.pluggytv-ruhe"

ruhe_gilt() {
  [ -e "$RUHEMARKE" ]
}


# --- Energieverwaltung aus ------------------------------------------------
#
# Ein Fernsehgeraet darf sich nicht selbst abdunkeln. X hat dafuer zwei
# Mechanismen, und beide sind hier falsch:
#
#   DPMS             schaltet das Signal nach einer Leerlaufzeit ab
#   Bildschirmschoner macht den Schirm schwarz
#
# Leerlauf heisst "keine Taste, keine Maus" - und im Kioskbetrieb
# passiert genau das: nie. Nach zehn Minuten faengt der Fernseher an,
# "Kein Signal" anzuzeigen, waehrend die Box munter weiterspielt.
#
# Am 12.12.2026 ist das passiert, und zwar durch mich: Ein Versuch mit
# "xset dpms force off" am Abend zuvor hat DPMS eingeschaltet - vorher
# stand es auf "Disabled". Gemerkt hat es niemand, denn xrandr meldete
# weiter brav "1920x1080+0+0". Die Geometrie sagt eben nichts darueber,
# ob ein Signal anliegt.
#
# Vorher stand das nirgends: Die Box verliess sich darauf, dass DPMS von
# Haus aus aus ist. Das ist Glueck, keine Konstruktion.
#
# REIHENFOLGE BEACHTEN: "force on" schaltet DPMS selbst wieder EIN.
# Also erst wecken, dann abschalten - andersherum bleibt es aktiv.
energieverwaltung_aus() {
  xset dpms force on  >/dev/null 2>&1
  xset -dpms          >/dev/null 2>&1
  xset s off          >/dev/null 2>&1
  xset s noblank      >/dev/null 2>&1
}


# Hat etwas den Schirm doch abgedunkelt?
#
# Geprueft wird der Zustand, den xrandr nicht zeigt. Ohne diese Frage
# hatte die Wache einen blinden Fleck: Sie suchte nach Ausgaengen ohne
# Geometrie und fand keinen - der Schirm war trotzdem schwarz.
monitor_ist_aus() {
  xset q 2>/dev/null | grep -q "Monitor is Off"
}


# --- Lauf ----------------------------------------------------------------
#
# Einmal sofort, damit das Bild steht, bevor der Browser kommt - sonst
# oeffnet er sich auf der Notaufloesung und bleibt zu klein.
energieverwaltung_aus
bildschirm_einschalten
aufloesung_richten
bild_anpassen

[ "${1:-}" = "--einmal" ] && exit 0

while true; do
  if ! ruhe_gilt; then
    bildschirm_einschalten
    aufloesung_richten
    # Jeden Durchgang neu behaupten: Etwas kann DPMS wieder
    # eingeschaltet haben - genau das ist am 12.12.2026 passiert.
    if monitor_ist_aus; then
      echo "$(date "+%F %T") Schirm war abgedunkelt (DPMS) - wecke ihn" \
        >> "$HOME/bildschirm.log"
      energieverwaltung_aus
    fi
  fi
  sleep 10
done
