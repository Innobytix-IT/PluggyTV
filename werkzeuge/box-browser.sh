#!/bin/bash
# Browser fuer den Fernsehbetrieb starten.
#
#     werkzeuge/box-browser.sh
#
# GOOGLE CHROME, nicht Chromium - und das ist keine Geschmacksfrage.
# Debians Chromium bringt kein Widevine mit. Ohne Widevine zeigt Joyn nur
# "Fehler aufgetreten, CODE: GENERIC", und Netflix bleibt schwarz. Die
# ROADMAP hatte das vorhergesagt; am 20.10.2026 ist es auf der Box
# eingetreten und bestaetigt worden:
#
#     find /usr/lib/chromium -iname "*widevine*"   ->  nichts
#     find /opt/google       -iname "*widevine*"   ->  libwidevinecdm.so
#
# In der laufenden Seite nachgefragt, mit Chrome:
#     requestMediaKeySystemAccess("com.widevine.alpha")  ->  erfolgreich
#
# Chrome kommt aus Googles eigener Paketquelle:
#     curl -fsSL https://dl.google.com/linux/linux_signing_key.pub #       | gpg --dearmor -o /usr/share/keyrings/google-chrome.gpg
#     echo "deb [arch=amd64 signed-by=/usr/share/keyrings/google-chrome.gpg] #       https://dl.google.com/linux/chrome/deb/ stable main" #       > /etc/apt/sources.list.d/google-chrome.list
#     apt update && apt install google-chrome-stable
#
# --autoplay-policy=no-user-gesture-required ist Voraussetzung, nicht
# Bequemlichkeit: sonst blendet der Browser "Antippen zum Starten" ueber
# das Bild, und hinter einem Fernseher steht niemand, der tippen koennte.
#
# Beendet wird ueber die VOLLSTAENDIGEN Pfade. Ein Muster wie
# "chrome\|chromium" trifft bei pgrep -f gar nichts: dort gelten
# erweiterte regulaere Ausdruecke, die mit | trennen, nicht mit \|. Ein
# altes Chromium lief deshalb zehn Stunden unbemerkt weiter, waehrend
# Chrome daneben startete.
export LC_ALL=C
AUTH=$(pgrep -a Xorg | grep -oE "/tmp/serverauth\.[A-Za-z0-9]+" | head -1)

# XDG_RUNTIME_DIR muss mit, sonst startet Chrome TAUB.
#
# Am 22.10.2026 erlebt: Bild lief, Ton nicht. Der Tonprozess von Chrome
# hatte null Verbindungen zu PulseAudio, und beide Senken standen auf
# SUSPENDED. Chrome sucht den Socket unter $XDG_RUNTIME_DIR/pulse/native -
# "su - pluggy" setzt die Variable aber nicht, denn sie kommt von
# pam_systemd beim Anmelden, nicht aus dem Profil.
#
# Besonders irrefuehrend: kurz davor ging der Ton. Damals lief die
# Wiederanlaufschleife des Autostarts noch und startete Chrome AUS DER
# X-SITZUNG heraus, wo die Variable gesetzt ist. Erst als die Schleife
# beendet war, uebernahm dieses Skript - und damit der Weg ohne Variable.
#
# In box/pluggytv-start.sh braucht es das nicht: das laeuft selbst in der
# Sitzung und erbt sie.
# Keine Subpixel-Glaettung auf einem Fernseher - siehe die Begruendung in
# box/pluggytv-start.sh bei --disable-lcd-text.
RUNTIME=/run/user/$(id -u pluggy)

for muster in "lib/chromium/chromium" "opt/google/chrome/chrome"; do
  for pid in $(pgrep -f "$muster"); do kill "$pid" 2>/dev/null; done
done
sleep 5
for muster in "lib/chromium/chromium" "opt/google/chrome/chrome"; do
  for pid in $(pgrep -f "$muster"); do kill -9 "$pid" 2>/dev/null; done
done

# setsid und eigene Ein- und Ausgabe: sonst haelt der von "su"
# hinterlassene Prozess die SSH-Leitung offen und der Aufruf kehrt nicht
# zurueck, obwohl der Browser laeuft.
setsid su - pluggy -c "DISPLAY=:0 XAUTHORITY=$AUTH XDG_RUNTIME_DIR=$RUNTIME google-chrome   --kiosk --disable-lcd-text --force-device-scale-factor=1.5 --no-first-run --no-default-browser-check   --autoplay-policy=no-user-gesture-required   --remote-debugging-port=9222 --remote-allow-origins=*   --enable-features=VaapiVideoDecodeLinuxGL,VaapiIgnoreDriverChecks   --ignore-gpu-blocklist --enable-zero-copy   --user-data-dir=/home/pluggy/.pluggytv-chrome   http://127.0.0.1:5000/tv > ~/chrome.log 2>&1" < /dev/null > /dev/null 2>&1 &
sleep 28
echo "  Fenster: $(su - pluggy -c "DISPLAY=:0 XAUTHORITY=$AUTH wmctrl -l" 2>/dev/null | head -1)"
