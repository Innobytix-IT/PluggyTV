#!/bin/bash
# PluggyTV auf der Fernsehbox sauber neu starten.
#
#     werkzeuge/box-neustart.sh [zusaetzliche Schalter]
#     werkzeuge/box-neustart.sh --no-button
#
# Auf der Box als root auszufuehren; der Dienst selbst laeuft als "pluggy".
#
# Sechs Fallen stecken hier drin, jede davon selbst erlebt - die ersten
# fuenf am 20.10.2026, die sechste am Tag danach:
#
# 1. "pkill -f pluggytv" von aussen trifft die eigene SSH-Sitzung mit -
#    deren Kommandozeile enthaelt das Wort ja, sobald der Befehl es nennt.
#    Davor warnt schon das README des Projekts zu stop.bat. Das Suchmuster
#    steht deshalb HIER in der Datei und ist zerteilt, damit es auch beim
#    Anlegen dieser Datei nicht in einer Kommandozeile auftaucht.
#
# 2. "ss -ltn" zeigt nur HORCHENDE Sockets. Ein gerade geschlossener liegt
#    noch in TIME_WAIT, blockiert das Binden und ist dort unsichtbar.
#
# 3. "ss -tan" zeigt dagegen ALLE Sockets, also auch die bestehenden
#    Verbindungen von Handy und Portal. Damit gilt der Port nie als frei,
#    solange jemand verbunden ist - genau umgekehrt falsch. Richtig ist,
#    auf den PROZESS zu warten: ist er weg, gibt der Kern den Port frei.
#
# 4. Der Start dauert laenger, als man denkt. Das Einlesen der
#    Programmdaten kostete auf dem S920 34 Sekunden.
#
# 5. Wer bei vermeintlichem Misserfolg gleich nachstartet, startet auf die
#    anlaufende Instanz drauf - und bekommt "Address already in use" von
#    seiner eigenen zweiten.
#
# 6. Ueber SSH aufgerufen kehrte dieses Skript nicht zurueck. Der von "su"
#    hinterlassene Elternprozess haelt die Ausgabeleitung der SSH-Sitzung
#    offen, und SSH wartet darauf, dass sie sich schliesst - also bis der
#    Server endet. Der Server lief dabei laengst richtig; es sah nur nach
#    einem Haenger aus. Deshalb "setsid" und eigene Ein- und Ausgabe.
#
# 7. Auf der Box laeuft eine AUFSICHT: pluggytv-start.sh wirft den Server
#    in einer Schleife wieder an, sobald er endet ("Server beendet,
#    Wiederanlauf in 5 s"). Wer hier einfach killt und selbst neu startet,
#    stellt einen zweiten Server daneben - und beide streiten um Port
#    5000. Am 24.10.2026 habe ich das an einem Tag rund zehnmal getan;
#    im Protokoll standen danach neun Startvorgaenge, und ein Prozess
#    drehte mit 107 Prozent CPU. Deshalb wird jetzt erst nachgesehen, ob
#    eine Aufsicht laeuft, und ihr dann nur die Arbeit ueberlassen.
export LC_ALL=C

# Nach einem Neustart der X-Sitzung gilt eine neue Berechtigungsdatei.
AUTH=$(pgrep -a Xorg | grep -oE "/tmp/serverauth\.[A-Za-z0-9]+" | head -1)
MUSTER="bin/python -m plug""gytv"

for pid in $(pgrep -f "$MUSTER"); do kill "$pid" 2>/dev/null; done
for i in $(seq 1 20); do pgrep -f "$MUSTER" >/dev/null || break; sleep 1; done
for pid in $(pgrep -f "$MUSTER"); do kill -9 "$pid" 2>/dev/null; done
echo "  Prozess nach ${i} s beendet"

# Laeuft eine Aufsicht, die den Server von selbst wieder anwirft?
#
# Ihre Kommandozeile lautet "/bin/bash /home/pluggy/pluggytv-start.sh".
# Das Muster steht bewusst nicht in einer Variablen, die spaeter in einer
# Kommandozeile auftaucht - siehe Falle 1.
AUFSICHT=$(pgrep -f "pluggytv-start" 2>/dev/null | head -1)

if [ -n "$AUFSICHT" ]; then
  echo "  Aufsicht laeuft (PID $AUFSICHT) - sie startet selbst neu"
  # Und das Protokoll NICHT ueberschreiben: es gehoert der Aufsicht, die
  # haengt mit ">>" daran. Ein ">" von hier aus wuerfe ihre Geschichte weg.
else
  for i in $(seq 1 20); do ss -ltn | grep -q ":5000 " || break; sleep 1; done
  echo "  kein Listener mehr nach ${i} s"
  setsid su - pluggy -c "cd ~/pluggytv && DISPLAY=:0 XAUTHORITY=$AUTH .venv/bin/python -m pluggytv $* --no-open --no-qr >> ~/pluggytv.log 2>&1" < /dev/null > /dev/null 2>&1 &
fi

for i in $(seq 1 90); do
  sleep 1
  [ "$(curl -s -o /dev/null -w %{http_code} --max-time 3 http://127.0.0.1:5000/tv)" = "200" ] && break
done
code=$(curl -s -o /dev/null -w %{http_code} --max-time 5 http://127.0.0.1:5000/tv)
echo "  Portal: HTTP $code nach ${i} s"
[ "$code" != "200" ] && tail -5 /home/pluggy/pluggytv.log | sed "s/^/  /"
exit 0
