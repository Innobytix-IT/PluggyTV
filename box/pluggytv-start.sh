#!/bin/bash
# PluggyTV beim Hochfahren starten. Aufgerufen aus ~/.xinitrc.
#
# Nach ~/pluggytv-start.sh auf der Box kopieren, ausfuehrbar machen, und in
# ~/.xinitrc vor "exec openbox-session" eintragen:
#
#     "$HOME/pluggytv-start.sh" &
#
# WARUM HIER UND NICHT ALS SYSTEMD-DIENST
#
# Der Server nimmt den Bildschirm auf und bewegt Maus und Tastatur. Er
# braucht also DISPLAY und XAUTHORITY. Die Berechtigungsdatei heisst nach
# jedem X-Start anders (/tmp/serverauth.XXXXXXXX) - ein Dienst mit festem
# Pfad waere nach dem naechsten Neustart kaputt. In der X-Sitzung stehen
# beide Werte von selbst richtig.
#
# WARUM DIE WARTESCHLEIFE
#
# Das Einlesen der Programmdaten kostete auf dem FUTRO S920 34,7 Sekunden.
# Wer den Browser vorher startet, zeigt dem Zuschauer eine Fehlerseite.
#
# WARUM DIE ABSTURZMARKEN GELOESCHT WERDEN
#
# Eine Box wird nicht heruntergefahren, sondern ausgesteckt. Chrome haelt
# das fuer einen Absturz und blendet beim naechsten Start "Seiten
# wiederherstellen?" ueber das Fernsehbild - mitten im Bild, und niemand
# steht dahinter, der es wegklicken koennte.
export LC_ALL=C
PORTAL=http://127.0.0.1:5000/tv
PROFIL="$HOME/.pluggytv-chrome"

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
bildschirm_einschalten
aufloesung_richten
bild_anpassen

( while true; do bildschirm_einschalten; aufloesung_richten; sleep 10; done ) &

# --- Ton --------------------------------------------------------------------
#
# Zwei Haelften, beide am 22.10.2026 auf der Box gefunden, nachdem der
# Fernseher Bild hatte und still blieb.
#
# Erstens fehlte der Userspace ganz. Der Kernel brachte den HDMI-Ton mit -
# "card 0: HDA ATI HDMI, device 3: HDMI 0 [HDMI 0 *]", alle snd-Module
# geladen -, aber alsa-utils und ein Tonserver waren nicht installiert.
# "aplay -l" kam leer zurueck, weil es den Befehl nicht gab. Chrome gibt
# ueber PulseAudio aus; ohne Server hat es nichts, wohin.
#
# Zweitens waehlte PulseAudio dann den ANALOGEN Ausgang als Vorgabe (FCH
# Azalia, 00:14.2) und nicht den HDMI-Ausgang der Grafikeinheit (Kabini,
# 00:01.1). Am Fernseher blieb es still, obwohl alles lief.
#
# Gesucht wird deshalb nach dem NAMEN und nicht nach der PCI-Adresse: die
# ist von Geraet zu Geraet verschieden, "hdmi" im Namen der Senke ist es
# nicht.
#
# Die Lautstaerke wird nur beim allerersten Mal gesetzt. Danach gehoert sie
# dem Zuschauer - die Fernbedienung hat Lautstaerketasten, und ein Geraet,
# das bei jedem Einschalten wieder auf 80 Prozent springt, waere laestig.
ton_einrichten() {
  pulseaudio --start --log-target=syslog 2>/dev/null
  for i in $(seq 1 20); do
    pactl info >/dev/null 2>&1 && break
    sleep 1
  done

  senke=$(pactl list short sinks 2>/dev/null | awk '/hdmi/ { print $2; exit }')
  if [ -z "$senke" ]; then
    echo "$(date '+%F %H:%M:%S') kein HDMI-Ausgang gefunden" >> "$HOME/ton.log"
    return
  fi

  pactl set-default-sink "$senke"
  pactl set-sink-mute "$senke" 0
  if [ ! -e "$HOME/.pluggytv-ton-eingerichtet" ]; then
    pactl set-sink-volume "$senke" 80%
    touch "$HOME/.pluggytv-ton-eingerichtet"
  fi
  echo "$(date '+%F %H:%M:%S') Ton auf $senke" >> "$HOME/ton.log"
}

ton_einrichten

# --disable-lcd-text: keine Subpixel-Glaettung auf einem Fernseher.
#
# Chrome glaettet Schrift normalerweise mit farbigen Subpixeln, abgestimmt
# auf das genaue Pixelraster eines Monitors. Wird das Bild danach noch
# skaliert - vom Underscan, vom Fernseher selbst, oder von beidem -, werden
# aus dieser Optimierung sichtbare rote und blaue Saeume an jeder
# Buchstabenkante. Am 22.10.2026 auf Nahaufnahmen vom Fernseher deutlich zu
# sehen gewesen. Graustufen-Glaettung ist dort immer richtig.

# --- Server, mit Wiederanlauf ---------------------------------------------
(
  cd "$HOME/pluggytv" || exit 1
  while true; do
    .venv/bin/python -m pluggytv --no-open --no-qr >> "$HOME/pluggytv.log" 2>&1
    echo "=== Server beendet, Wiederanlauf in 5 s ===" >> "$HOME/pluggytv.log"
    sleep 5
  done
) &

# --- Auf das Portal warten ------------------------------------------------
for i in $(seq 1 180); do
  [ "$(curl -s -o /dev/null -w %{http_code} --max-time 3 "$PORTAL")" = "200" ] && break
  sleep 1
done
echo "Portal nach ${i} s erreichbar" >> "$HOME/pluggytv.log"

# --- Browser, mit Wiederanlauf --------------------------------------------
while true; do
  # Absturzmarken aus dem letzten Lauf entfernen, sonst kommt die Frage
  # nach dem Wiederherstellen.
  if [ -f "$PROFIL/Default/Preferences" ]; then
    sed -i 's/"exit_type":"Crashed"/"exit_type":"Normal"/; s/"exited_cleanly":false/"exited_cleanly":true/' "$PROFIL/Default/Preferences"
  fi

  google-chrome --kiosk --disable-lcd-text --force-device-scale-factor=1.5 --no-first-run --no-default-browser-check --autoplay-policy=no-user-gesture-required --remote-debugging-port=9222 --remote-allow-origins=* --enable-features=VaapiVideoDecodeLinuxGL,VaapiIgnoreDriverChecks --disable-features=Translate --disable-session-crashed-bubble --disable-infobars --ignore-gpu-blocklist --enable-zero-copy --user-data-dir="$PROFIL" "$PORTAL" >> "$HOME/chrome.log" 2>&1

  echo "=== Browser beendet, Wiederanlauf in 3 s ===" >> "$HOME/chrome.log"
  sleep 3
done
