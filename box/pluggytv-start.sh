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

  google-chrome --kiosk --no-first-run --no-default-browser-check --autoplay-policy=no-user-gesture-required --remote-debugging-port=9222 --remote-allow-origins=* --enable-features=VaapiVideoDecodeLinuxGL,VaapiIgnoreDriverChecks --disable-features=Translate --disable-session-crashed-bubble --disable-infobars --ignore-gpu-blocklist --enable-zero-copy --user-data-dir="$PROFIL" "$PORTAL" >> "$HOME/chrome.log" 2>&1

  echo "=== Browser beendet, Wiederanlauf in 3 s ===" >> "$HOME/chrome.log"
  sleep 3
done
