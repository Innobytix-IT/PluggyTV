#!/bin/bash
# Chromium auf der Fernsehbox starten - mit den Schaltern, die eine Box
# braucht und ein Schreibtisch nicht.
#
#     werkzeuge/box-browser.sh
#
# --autoplay-policy=no-user-gesture-required ist keine Bequemlichkeit,
# sondern Voraussetzung: ohne diesen Schalter blendet Chromium "Antippen
# zum Starten" ueber das Bild und wartet auf eine Nutzergeste. Hinter
# einem Fernseher steht aber niemand, der tippen koennte. Dieselbe Sperre
# laesst auch requestFullscreen() scheitern.
#
# --remote-debugging-port=9222 ist fuer werkzeuge/messen.py noetig.
#
# Die VA-API-Schalter brauchen ausserdem installierte Treiber
# (va-driver-all) UND einen Benutzer in den Gruppen video und render -
# fehlt die Mitgliedschaft, faellt Chromium still auf Software zurueck.
#
# Suchmuster zerteilt, siehe box-neustart.sh Falle 1.
export LC_ALL=C
AUTH=$(pgrep -a Xorg | grep -oE "/tmp/serverauth\.[A-Za-z0-9]+" | head -1)

for pid in $(pgrep -f "lib/chrom""ium/chromium"); do kill "$pid" 2>/dev/null; done
sleep 4

su - pluggy -c "DISPLAY=:0 XAUTHORITY=$AUTH nohup chromium   --start-fullscreen --no-first-run   --autoplay-policy=no-user-gesture-required   --remote-debugging-port=9222 --remote-allow-origins=*   --enable-features=VaapiVideoDecodeLinuxGL,VaapiIgnoreDriverChecks   --ignore-gpu-blocklist --enable-zero-copy   --user-data-dir=/home/pluggy/.pluggytv-portal   http://127.0.0.1:5000/tv > ~/chromium.log 2>&1 &"

sleep 26
echo "  Fenster: $(su - pluggy -c "DISPLAY=:0 XAUTHORITY=$AUTH wmctrl -l" 2>/dev/null | head -1)"
