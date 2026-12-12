#!/bin/bash
# Die Proxmox-Dienste stilllegen - oder zurueckholen.
#
#     proxmox-stilllegen.sh stilllegen
#     proxmox-stilllegen.sh zurueckholen
#     proxmox-stilllegen.sh zustand
#
# WARUM STILLLEGEN UND NICHT ENTFERNEN
#
# Die Box ist ein umgewidmeter Proxmox-Server. Am 12.12.2026 gemessen:
# 18 Prozesse, 1748 MB Arbeitsspeicher (23 % von 7,6 GB), und drei
# Dienste lauschten offen im Netz - die Verwaltungsoberflaeche auf
# 8006, der SPICE-Vermittler auf 3128, rpcbind auf 111.
#
# "apt purge proxmox-ve" waere der gruendlichere Weg und der
# gefaehrlichere: Die Box startet ueber den UEFI-Eintrag "proxmox" und
# laeuft auf einem Proxmox-Kernel. Geht dabei etwas schief, kommt man
# nur mit Tastatur am Geraet weiter - und dort wartet schon der
# Tastendruck im BIOS. Eine Box, die nicht mehr hochfaehrt, steht im
# Wohnzimmer und niemand kann etwas tun.
#
# Stilllegen bringt dieselben 1,7 GB und dieselben geschlossenen
# Ports, ist aber mit einem Befehl rueckgaengig zu machen. Das
# Entfernen der Pakete gehoert an einen Tag mit Bildschirm und
# Tastatur am Geraet.
#
# WAS NICHT ANGETASTET WIRD
#
#   * der Kernel und der Startvorgang
#   * /etc/network/interfaces mit der Bruecke vmbr0 - die gehoert
#     ifupdown, nicht Proxmox, und ueber sie laeuft das Kabel
#   * LVM: das Wurzeldateisystem liegt auf /dev/pve/root
set -u

EINHEITEN="
pveproxy
spiceproxy
pvedaemon
pvestatd
pvescheduler
pve-ha-crm
pve-ha-lrm
pvefw-logger
pve-lxc-syscalld
pve-firewall
proxmox-firewall
pvebanner
rrdcached
pve-guests
pve-firewall-commit
pve-sdn-commit
pvenetcommit
proxmox-boot-cleanup
pve-query-machine-capabilities
pve-cluster
corosync
"

# rpcbind gehoert zum NFS-Klienten und wird nur noch von der toten
# Sicherungsfreigabe gebraucht. Lauscht auf 0.0.0.0:111.
ZUSATZ="rpcbind rpcbind.socket"

TIMER="pve-daily-update.timer"

zustand() {
  printf "  %-34s %-10s %s\n" EINHEIT AKTIV START
  for e in $EINHEITEN $ZUSATZ; do
    a=$(systemctl is-active "$e" 2>/dev/null)
    s=$(systemctl is-enabled "$e" 2>/dev/null)
    [ "$a" = "inactive" ] && [ "$s" = "disabled" ] && continue
    printf "  %-34s %-10s %s\n" "$e" "${a:-?}" "${s:-?}"
  done
  echo
  ps -eo rss=,args= | grep -iE "[p]ve|[p]roxmox|[r]rdcached|[s]piceproxy" \
    | awk '{s+=$1} END {printf "  %d MB in %d Prozessen\n", s/1024, NR}'
  ss -lntH | awk '{print $4}' | grep -vE "127.0.0.1|::1" | sort -u \
    | tr "\n" " " | sed "s/^/  offen: /"
  echo
}

# ERST DEN EIGENEN ZUGANG SICHERN, DANN ABSCHALTEN.
#
# Am 12.12.2026 habe ich genau das nicht getan und uns ausgesperrt:
#
#   /root/.ssh/authorized_keys -> /etc/pve/priv/authorized_keys
#
# Auf Proxmox-Systemen ist die Schluesseldatei ein Verweis in das
# Cluster-Dateisystem. Das stellt pve-cluster bereit. Wird der Dienst
# gestoppt, verschwindet /etc/pve, der Verweis zeigt ins Leere, und
# sshd findet keinen einzigen Schluessel mehr. Die Box lief weiter,
# PluggyTV antwortete, der Fernseher zeigte Bild - nur herein kam
# niemand mehr.
#
# Herausgeholfen hat am Ende eine Tastatur am Geraet, ein Start mit
# init=/bin/bash und ein neu gesetztes Wurzelpasswort. Das soll
# niemandem noch einmal passieren.
schluessel_retten() {
  datei=/root/.ssh/authorized_keys
  [ -L "$datei" ] || { echo "  Schluesseldatei ist schon eine echte Datei"; return 0; }
  ziel=$(readlink -f "$datei")
  case "$ziel" in
    /etc/pve/*) ;;
    *) echo "  Verweis zeigt nach $ziel - nicht nach /etc/pve, lasse ihn"; return 0 ;;
  esac
  if [ ! -r "$datei" ]; then
    echo "  FEHLER: $datei ist ein Verweis nach /etc/pve und NICHT lesbar."
    echo "  pve-cluster muss laufen, damit der Inhalt gerettet werden kann."
    return 1
  fi
  cp -L "$datei" "$datei.echt" || return 1
  mv "$datei" "$datei.verweis-alt"
  mv "$datei.echt" "$datei"
  chown root:root "$datei"
  chmod 600 "$datei"
  echo "  Schluesseldatei aus /etc/pve herausgeholt: $(grep -c "^ssh-" "$datei") Schluessel"
}

stilllegen() {
  if ! schluessel_retten; then
    echo
    echo "  ABGEBROCHEN. Ohne geretteten Schluessel wuerde das Stilllegen"
    echo "  den SSH-Zugang kappen - und zwar ohne Vorwarnung."
    exit 1
  fi
  # Ein Proxmox-Sicherungsauftrag, der sonst jede Nacht ins Leere greift.
  rm -f /etc/cron.d/vzdump
  for e in $EINHEITEN $ZUSATZ; do
    systemctl stop "$e" >/dev/null 2>&1
    systemctl disable "$e" >/dev/null 2>&1
    printf "  stillgelegt: %s\n" "$e"
  done
  systemctl disable --now "$TIMER" >/dev/null 2>&1 && echo "  stillgelegt: $TIMER"
}

zurueckholen() {
  for e in $EINHEITEN $ZUSATZ; do
    systemctl enable "$e" >/dev/null 2>&1
    systemctl start "$e" >/dev/null 2>&1
    printf "  zurueckgeholt: %s\n" "$e"
  done
  systemctl enable --now "$TIMER" >/dev/null 2>&1
}

case "${1:-zustand}" in
  stilllegen)    stilllegen ;;
  zurueckholen)  zurueckholen ;;
  zustand)       zustand ;;
  *) echo "stilllegen | zurueckholen | zustand"; exit 1 ;;
esac
