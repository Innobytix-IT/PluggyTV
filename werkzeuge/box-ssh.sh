#!/bin/bash
# Die Box erreichen, egal ob sie gerade am Kabel oder nur am WLAN haengt.
#
#     werkzeuge/box-ssh.sh                Sitzung oeffnen
#     werkzeuge/box-ssh.sh 'ip route'     einen Befehl ausfuehren
#     werkzeuge/box-ssh.sh --adresse      nur sagen, welcher Weg gerade traegt
#
# WARUM ES DAS GIBT
#
# Die Box haengt an zwei Anschluessen und hat damit zwei Adressen. Zieht man
# das LAN-Kabel, verschwindet die erste. Die Box laeuft weiter und ist ueber
# die zweite erreichbar - aber jedes Werkzeug, in dem die erste fest steht,
# haelt sie fuer tot. Genau so ist es am 22.10.2026 passiert: ich habe die
# Box fuer ausgeschaltet erklaert, waehrend sie seit neun Stunden lief.
#
# Auf mDNS ist dabei kein Verlass. pluggytv.local loeste auf diesem
# Windows-Rechner beim ersten Versuch auf und beim zweiten nicht mehr -
# deshalb stehen hier Adressen und kein Name.
#
# FUER scp UND ANDERE, DIE KEINEN UMWEG VERTRAGEN
#
#     ZIEL=$(werkzeuge/box-ssh.sh --adresse) || exit 1
#     scp datei root@"$ZIEL":/pfad
#
# Die Reihenfolge ist Absicht: Kabel zuerst, weil es schneller ist und im
# Normalfall steckt. Andere Wege oder eine andere Frist ueber die Umgebung:
#
#     PLUGGY_BOX_WEGE="192.168.152.43" werkzeuge/box-ssh.sh 'uptime'
set -u

# Drei Wege, absteigend nach Verlaesslichkeit im Normalfall:
#   .40              Kabel - am schnellsten, solange es steckt
#   .43              WLAN  - der Weg, der beim Kabelziehen bleibt
#   pve.fritz.box    der Router kennt die Box unter ihrem Namen. Dieser Weg
#                    traegt sogar dann noch, wenn die WLAN-Adresse per DHCP
#                    einmal wandert - genau der Fall, gegen den sonst nur
#                    eine feste Vergabe im Router hilft.
WEGE=${PLUGGY_BOX_WEGE:-"192.168.152.40 192.168.152.43 pve.fritz.box"}
FRIST=${PLUGGY_BOX_FRIST:-5}

# BatchMode, damit ein unerreichbarer Weg nicht nach einem Passwort fragt
# und das Skript dort stehen bleibt. StrictHostKeyChecking bleibt an: beide
# Adressen stehen in known_hosts, ein unbekannter Schluessel waere also ein
# echter Grund zum Abbrechen und nicht bloss Umstaendlichkeit.
for adresse in $WEGE; do
  if ssh -o ConnectTimeout="$FRIST" -o BatchMode=yes \
         -o StrictHostKeyChecking=yes \
         root@"$adresse" true 2>/dev/null; then
    ZIEL=$adresse
    break
  fi
done

if [ -z "${ZIEL:-}" ]; then
  echo "  Box ueber keinen Weg erreichbar (versucht: $WEGE)" >&2
  echo "  Laeuft sie? Antwortet sie auf ARP? Siehe box/README.md," >&2
  echo "  Abschnitt 'Kabel ziehen: warum das WLAN nicht uebernahm'." >&2
  exit 1
fi

if [ "${1:-}" = "--adresse" ]; then
  echo "$ZIEL"
  exit 0
fi

exec ssh root@"$ZIEL" "$@"
