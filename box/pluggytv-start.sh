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

# Die erste Seite, die der Browser zeigt. Sie liegt oertlich, braucht
# also keinen Server, und schaltet selbst zum Portal weiter, sobald der
# antwortet. Fehlt sie, wird gleich das Portal genommen - dann ist der
# Schirm beim Hochfahren eben wieder leer, aber nichts ist kaputt.
STARTBILD="$HOME/pluggytv-start/index.html"
PROFIL="$HOME/.pluggytv-chrome"

# --- Bildschirm, dauerhaft --------------------------------------------------
#
# Steht seit dem 09.12.2026 in einer eigenen Datei, damit sie sich ohne
# Neustart der Sitzung austauschen laesst - die Begruendung steht dort.
# Erst ein Durchgang, damit das Bild steht, bevor der Browser kommt; dann
# als Wache im Hintergrund.
# --- Die Ruhe endet mit dem Neustart --------------------------------------
#
# Sonst faehrt eine Box, die man im Ruhezustand vom Strom genommen hat,
# dunkel wieder hoch - fuer immer. Die Markierung liegt auf der Platte,
# nicht im Arbeitsspeicher, und seit dem 11.12.2026 verfaellt sie nicht
# mehr (auf Wunsch des Anwenders: "die Ruhe bleibt, bis jemand sie
# beendet").
#
# Dann schnappt eine Falle zu, die der Anwender am 12.12.2026 selbst
# gefunden hat: "wenn die box aus ist, wird am fernseher keine pin
# angezeigt". Wer sein Handy verliert, braucht zum Koppeln die PIN; die
# PIN steht am Fernseher; der Fernseher bekommt kein Signal; das Signal
# kaeme nur zurueck, wenn jemand den Ausschaltknopf druecken koennte -
# und dafuer braeuchte er ein gekoppeltes Handy. Auch der Stecker half
# nicht.
#
# Die Ruhe ist ein Zustand im Betrieb, keine Einstellung. Wer die Box
# einschaltet, steht davor und will etwas sehen. Also hier loeschen,
# bevor die Bildwache das erste Mal hinsieht - und nicht wieder einen
# Verfall einbauen, der im laufenden Betrieb zaehlt.
if [ -e "$HOME/.pluggytv-ruhe" ]; then
  rm -f "$HOME/.pluggytv-ruhe"
  echo "Ruhemarkierung beim Hochfahren entfernt" >> "$HOME/bildschirm.log"
fi

"$HOME/pluggytv-bildwache.sh" --einmal
"$HOME/pluggytv-bildwache.sh" &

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

  # ERST DAS PROFIL, DANN DIE SENKE.
  #
  # In der Nacht zum 23.12.2026 auf der neuen Box gelernt: PulseAudio
  # zeigt eine HDMI-Senke ueberhaupt erst, wenn das Kartenprofil auf
  # HDMI steht. Beim ersten Start steht es auf output:analog-stereo -
  # und dann findet die Suche unten nichts, egal wie oft sie laeuft.
  #
  # Welches Profil, verraet die Karte selbst: Sie markiert den Port,
  # an dem ein Geraet haengt, als "verfuegbar"/"available". Darauf zu
  # hoeren ist der einzige verlaessliche Weg - auf dem S740 gab es
  # zwei HDMI-Profile, und nur eines fuehrte zum Fernseher. Nach dem
  # Namen zu gehen haette den falschen genommen.
  karte=$(pactl list short cards 2>/dev/null | awk '{ print $2; exit }')
  if [ -n "$karte" ]; then
    # Den Port finden, an dem wirklich etwas haengt.
    port=$(pactl list cards 2>/dev/null \
           | grep -E "hdmi-output-[0-9]+:" \
           | grep -viE "nicht verfügbar|not available" \
           | head -1 | grep -oE "hdmi-output-[0-9]+")
    if [ -n "$port" ]; then
      # hdmi-output-0 -> output:hdmi-stereo
      # hdmi-output-1 -> output:hdmi-stereo-extra1, und so fort.
      nr="${port##*-}"
      [ "$nr" = "0" ] && profil="output:hdmi-stereo" \
                      || profil="output:hdmi-stereo-extra$nr"
      pactl set-card-profile "$karte" "$profil" 2>/dev/null \
        && echo "$(date '+%F %H:%M:%S') Profil $profil ($port)" >> "$HOME/ton.log"
      sleep 1
    else
      echo "$(date '+%F %H:%M:%S') kein angeschlossener HDMI-Port" >> "$HOME/ton.log"
    fi
  fi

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

# --- Auf das Portal warten --------------------------------------------
#
# Nur noch fuers Protokoll, und im Hintergrund. Frueher stand diese
# Schleife VOR dem Browser, und genau deshalb sah der Zuschauer beim
# Hochfahren einen leeren Schirm: das Einlesen der Programmdaten kostet
# auf dieser Box rund vierzig Sekunden, und solange wurde gewartet.
#
# Gewartet wird jetzt im Startbild - siehe unten.
(
  for i in $(seq 1 180); do
    [ "$(curl -s -o /dev/null -w %{http_code} --max-time 3 "$PORTAL")" = "200" ] && break
    sleep 1
  done
  echo "Portal nach ${i} s erreichbar" >> "$HOME/pluggytv.log"
) &

# --- Browser, mit Wiederanlauf --------------------------------------------
if [ -r "$STARTBILD" ]; then
  ERSTE_SEITE="file://$STARTBILD"
else
  echo "Startbild fehlt ($STARTBILD) - starte gleich mit dem Portal" \
    >> "$HOME/chrome.log"
  ERSTE_SEITE="$PORTAL"
fi

while true; do
  # Absturzmarken aus dem letzten Lauf entfernen, sonst kommt die Frage
  # nach dem Wiederherstellen.
  if [ -f "$PROFIL/Default/Preferences" ]; then
    sed -i 's/"exit_type":"Crashed"/"exit_type":"Normal"/; s/"exited_cleanly":false/"exited_cleanly":true/' "$PROFIL/Default/Preferences"
  fi

  google-chrome --kiosk --disable-lcd-text --force-device-scale-factor=1.5 --no-first-run --no-default-browser-check --autoplay-policy=no-user-gesture-required --remote-debugging-port=9222 --remote-allow-origins=* --enable-features=VaapiVideoDecodeLinuxGL,VaapiIgnoreDriverChecks --disable-features=Translate --disable-session-crashed-bubble --disable-infobars --ignore-gpu-blocklist --enable-zero-copy --user-data-dir="$PROFIL" "$ERSTE_SEITE" >> "$HOME/chrome.log" 2>&1

  echo "=== Browser beendet, Wiederanlauf in 3 s ===" >> "$HOME/chrome.log"
  sleep 3
done
