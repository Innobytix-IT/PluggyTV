#!/bin/bash
# Zwei eigene Debian-Pakete bauen - damit die Fremdteile sichtbar werden.
#
# WARUM ueberhaupt: Firmware ohne Paketzugehoerigkeit und ein DKMS-
# Quellbaum von Hand sind fuer apt unsichtbar. Kein Update kann sie
# loeschen (dpkg raeumt nur Eigenes weg) - aber auf Geraet Nummer zwei
# weiss auch niemand, dass es sie gibt. Fuer ein verteiltes Abbild ist
# das der eigentliche Mangel.
#
# WAS DIESE PAKETE BEWUSST NICHT TUN: Sie fassen den laufenden Treiber
# nicht an. Das DKMS-Paket uebernimmt nur die Besitzrechte am Quellbaum
# und meldet ihn bei dkms an, FALLS er noch nicht angemeldet ist. Kein
# "dkms remove", kein Neubau - der Stick ist die einzige Netzverbindung
# dieser Box, und ein misslungener Neubau faellt erst beim naechsten
# Start auf.
set -u
export LC_ALL=C
BAU=$(mktemp -d)
ZIEL=/root/pluggytv-pakete
mkdir -p "$ZIEL"
VERSION="1.0.0+pluggytv1"

# ---------------------------------------------------------------- 1 ---
echo "=== pluggytv-firmware ==="
P="$BAU/firmware"
mkdir -p "$P/DEBIAN" "$P/lib/firmware"

# Nur was Debian NICHT liefert. Vorher nachgesehen, nicht geraten:
# firmware-misc-nonfree hat kein dvb-demod-*, und aic8800 kennt Debian
# gar nicht.
#
# ALLE dvb-demod-* und dvb-tuner-*, nicht einzeln aufgezaehlte Familien.
# Am 14.12.2026 stand hier "si2168" und "si2157" - und genau deshalb
# fehlte dvb-demod-mn88472-02.fw, der Baustein, der in DIESER Box
# wirklich steckt. Eine Liste von Namen ist eine Liste dessen, woran
# jemand gedacht hat; ein Muster ist eine Liste dessen, was da ist.
for f in /lib/firmware/dvb-demod-*.fw /lib/firmware/dvb-tuner-*.fw; do
  [ -e "$f" ] && cp -a "$f" "$P/lib/firmware/"
done
[ -d /lib/firmware/aic8800D80 ] && cp -a /lib/firmware/aic8800D80 "$P/lib/firmware/"
for d in /lib/firmware/aic8800 /lib/firmware/aic8800DC /lib/firmware/aic8800D; do
  [ -d "$d" ] && cp -a "$d" "$P/lib/firmware/"
done

N=$(find "$P/lib/firmware" -type f | wc -l)
GR=$(du -sk "$P" | cut -f1)
cat > "$P/DEBIAN/control" <<EOF
Package: pluggytv-firmware
Version: $VERSION
Architecture: all
Maintainer: Manuel Person by Innobytix-IT <noreply@localhost>
Section: non-free/kernel
Priority: optional
Installed-Size: $GR
Description: Firmware fuer die PluggyTV-Box, die Debian nicht liefert
 Zwei Sorten Firmware, die Debian aus Lizenzgruenden nicht paketiert:
 .
  * dvb-demod-*.fw und dvb-tuner-*.fw fuer DVB-T2/C-Tuner, darunter
    si2168 (Silicon Labs) und mn88472 (Panasonic). Sie wird erst beim
    ERSTEN ABSTIMMEN angefordert - ihr Fehlen zeigt sich nicht beim
    Einstecken, sondern Wochen spaeter bei einem Suchlauf, der nichts
    findet.
  * aic8800D80/* fuer den WLAN-Stick AICSemi AIC 8800D80. Auf einer Box
    ohne Kabel ist das die einzige Netzverbindung.
 .
 Dieses Paket macht beides fuer apt sichtbar. Bis dahin lagen die
 Dateien von Hand unter /lib/firmware und waren auf einem zweiten Geraet
 schlicht nicht auffindbar.
EOF
dpkg-deb --build --root-owner-group "$P" "$ZIEL/pluggytv-firmware_${VERSION}_all.deb" > /dev/null 2>&1 \
  && echo "  gebaut: $N Dateien, $(du -h "$ZIEL/pluggytv-firmware_${VERSION}_all.deb" | cut -f1)" \
  || { echo "  FEHLGESCHLAGEN"; exit 1; }

# ---------------------------------------------------------------- 2 ---
echo
echo "=== pluggytv-aic8800-dkms ==="
Q="$BAU/dkms"
mkdir -p "$Q/DEBIAN" "$Q/usr/src"
cp -a /usr/src/aic8800-1.0.0 "$Q/usr/src/"
GR2=$(du -sk "$Q" | cut -f1)
cat > "$Q/DEBIAN/control" <<EOF
Package: pluggytv-aic8800-dkms
Version: $VERSION
Architecture: all
Maintainer: Manuel Person by Innobytix-IT <noreply@localhost>
Section: kernel
Priority: optional
Installed-Size: $GR2
Depends: dkms, linux-headers-amd64 | linux-headers-generic
Description: WLAN-Treiber aic8800 als DKMS-Quellbaum
 Der Treiber fuer den Stick AICSemi AIC 8800D80, aus dem Quelltext
 uebersetzt. DKMS baut ihn bei jedem Kernwechsel neu.
 .
 Der Quelltext kennt 83 Versionsweichen zurueck bis Kern 2.6.0; der
 Wechsel von 6.8 auf 6.1 am 13.12.2026 war fuer ihn kein Problem.
 .
 WORAUF ZU ACHTEN IST: Scheitert der Neubau nach einem Kernupdate,
 faellt das niemandem auf. Die Box laeuft weiter, bis jemand neu
 startet, und steht dann ohne Netz da. Darum fragt
 "python -m pluggytv check" danach - und zwar fuer den LAUFENDEN Kern.
EOF

cat > "$Q/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
# Nur anmelden, falls noch nicht angemeldet. Kein Neubau, kein Entfernen:
# der laufende Treiber bleibt unangetastet. Auf einer Box, deren einzige
# Netzverbindung an diesem Modul haengt, ist das keine Vorsicht zu viel.
if [ "$1" = "configure" ] && command -v dkms >/dev/null 2>&1; then
  if ! dkms status aic8800/1.0.0 2>/dev/null | grep -q .; then
    dkms add -m aic8800 -v 1.0.0 2>/dev/null || true
    dkms build -m aic8800 -v 1.0.0 2>/dev/null || \
      echo "pluggytv-aic8800-dkms: Uebersetzen fehlgeschlagen - 'dkms status' pruefen!" >&2
    dkms install -m aic8800 -v 1.0.0 2>/dev/null || true
  else
    echo "pluggytv-aic8800-dkms: schon bei dkms angemeldet, nichts geaendert."
  fi
fi
exit 0
EOF
chmod 755 "$Q/DEBIAN/postinst"

cat > "$Q/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
# Beim Entfernen abmelden - sonst bleibt eine Karteileiche in dkms stehen.
if command -v dkms >/dev/null 2>&1; then
  dkms remove -m aic8800 -v 1.0.0 --all 2>/dev/null || true
fi
exit 0
EOF
chmod 755 "$Q/DEBIAN/prerm"

dpkg-deb --build --root-owner-group "$Q" "$ZIEL/pluggytv-aic8800-dkms_${VERSION}_all.deb" > /dev/null 2>&1 \
  && echo "  gebaut: $(du -h "$ZIEL/pluggytv-aic8800-dkms_${VERSION}_all.deb" | cut -f1)" \
  || { echo "  FEHLGESCHLAGEN"; exit 1; }

# ---------------------------------------------------------------- 3 ---
echo
echo "=== Nachgesehen, was wirklich drinsteckt ==="
for d in "$ZIEL"/*.deb; do
  echo "  $(basename "$d")"
  dpkg-deb -I "$d" 2>/dev/null | grep -E "^ (Package|Version|Installed-Size|Depends)" | sed 's/^/   /'
  echo "    Dateien: $(dpkg-deb -c "$d" 2>/dev/null | grep -c '^-')"
done
rm -rf "$BAU"
