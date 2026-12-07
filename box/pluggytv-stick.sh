#!/bin/bash
# Einen USB-Datentraeger fuer PluggyTV bereitstellen - nur lesend.
#
#     pluggytv-stick.sh an sdb1
#     pluggytv-stick.sh ab sdb1
#
# Aufgerufen wird das nicht von Hand, sondern von
# pluggytv-stick@.service, das wiederum die udev-Regel
# 99-pluggytv-stick.rules weckt. Nach /usr/local/sbin/ kopieren.
#
# WARUM DAS EIN EIGENES SKRIPT ALS ROOT IST
#
# PluggyTV laeuft als "pluggy" und ist aus dem Netz erreichbar. Ein
# solcher Dienst darf keine Datentraeger einhaengen duerfen - das waere
# ein Hebel, mit dem eine erbeutete Sitzung an das ganze Geraet kaeme.
# Deshalb die Teilung: Das System haengt ein, PluggyTV liest nur.
#
# VIER SICHERUNGEN, DIE HIER NICHT VERHANDELBAR SIND
#
# 1. Nur USB. Die Systemplatte sitzt an SATA und wird nie angefasst.
# 2. Nur lesend, dazu nosuid,nodev,noexec. Von einem fremden Stick wird
#    nichts ausgefuehrt und nichts mit Sonderrechten geoeffnet.
# 3. Nur bekannte Dateisysteme. Was hier nicht steht, bleibt liegen.
# 4. Der Einhaengepunkt liegt fest unter /media/pluggytv/<Geraet>.
#    Der Geraetename kommt vom Kern, nicht vom Stick - ein Datentraeger
#    kann sich seinen Platz also nicht selbst aussuchen.
set -u

WURZEL=/media/pluggytv
PROTOKOLL=/var/log/pluggytv-stick.log
DIENST_NUTZER=pluggy

notiz() {
  echo "$(date '+%F %H:%M:%S') $*" >> "$PROTOKOLL"
}

was=${1:-}
kern=${2:-}

if [ -z "$was" ] || [ -z "$kern" ]; then
  echo "Aufruf: $0 an|ab <Geraetename>" >&2
  exit 2
fi

# Der Geraetename kommt von udev. Trotzdem pruefen: er wird gleich Teil
# eines Pfades, und ein Schraegstrich darin waere ein Ausbruch.
case "$kern" in
  *[!a-zA-Z0-9]*) notiz "abgelehnt: ungueltiger Geraetename '$kern'"; exit 2 ;;
esac

GERAET=/dev/$kern
ZIEL=$WURZEL/$kern

einhaengen() {
  if [ ! -b "$GERAET" ]; then
    notiz "$kern: kein Blockgeraet"
    exit 1
  fi

  # Sicherung 1: wirklich USB?
  if ! udevadm info --query=property --name="$GERAET" 2>/dev/null |
       grep -q '^ID_BUS=usb$'; then
    notiz "$kern: haengt nicht an USB - nicht angefasst"
    exit 0
  fi

  typ=$(blkid -o value -s TYPE "$GERAET" 2>/dev/null)
  if [ -z "$typ" ]; then
    notiz "$kern: kein erkennbares Dateisystem"
    exit 0
  fi

  # Sicherung 2 und 3: feste Zusaetze, bekannte Dateisysteme.
  gemeinsam="ro,nosuid,nodev,noexec"
  uid=$(id -u "$DIENST_NUTZER" 2>/dev/null || echo 0)
  gid=$(id -g "$DIENST_NUTZER" 2>/dev/null || echo 0)

  case "$typ" in
    vfat|exfat)
      # FAT kennt keine Rechte. Ohne uid/gid gehoerte alles root, und
      # PluggyTV koennte nicht lesen.
      zusatz="$gemeinsam,uid=$uid,gid=$gid,umask=0222" ; art="-t $typ" ;;
    ext2|ext3|ext4)
      zusatz="$gemeinsam" ; art="-t $typ" ;;
    ntfs)
      # ntfs3 steckt im Kern und ist schneller; ntfs-3g ist der
      # Rueckfallweg, falls das Modul fehlt.
      if modprobe ntfs3 2>/dev/null; then
        zusatz="$gemeinsam,uid=$uid,gid=$gid,umask=0222" ; art="-t ntfs3"
      else
        zusatz="$gemeinsam,uid=$uid,gid=$gid,umask=0222" ; art="-t ntfs-3g"
      fi ;;
    *)
      notiz "$kern: Dateisystem $typ wird nicht eingehaengt"
      exit 0 ;;
  esac

  mkdir -p "$ZIEL"
  # shellcheck disable=SC2086
  if mount $art -o "$zusatz" "$GERAET" "$ZIEL" 2>>"$PROTOKOLL"; then
    anzahl=$(find "$ZIEL" -maxdepth 2 -iname '*.m3u' -o -iname '*.m3u8' 2>/dev/null | wc -l)
    notiz "$kern ($typ) eingehaengt nach $ZIEL - $anzahl Senderdatei(en)"
  else
    notiz "$kern ($typ) liess sich nicht einhaengen"
    rmdir "$ZIEL" 2>/dev/null
    exit 1
  fi
}

aushaengen() {
  if mountpoint -q "$ZIEL" 2>/dev/null; then
    # Erst im Guten, dann mit Nachdruck: ein gezogener Stick laesst sich
    # nicht mehr sauber abmelden, und ein haengender Einhaengepunkt
    # blockiert das naechste Einstecken desselben Geraetenamens.
    umount "$ZIEL" 2>/dev/null || umount -l "$ZIEL" 2>/dev/null
    notiz "$kern ausgehaengt"
  fi
  rmdir "$ZIEL" 2>/dev/null
}

case "$was" in
  an) einhaengen ;;
  ab) aushaengen ;;
  *)  echo "Unbekannt: $was" >&2; exit 2 ;;
esac
