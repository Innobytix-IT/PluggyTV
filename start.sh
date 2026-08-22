#!/usr/bin/env bash
# ZuseRemote starten (macOS und Linux)
#
# Legt beim ersten Aufruf die virtuelle Umgebung an und installiert die
# Abhaengigkeiten.
#
# macOS: Das Programm braucht in den Systemeinstellungen unter
#   "Datenschutz & Sicherheit" die Rechte "Bedienungshilfen" (fuer Maus und
#   Tastatur) und "Bildschirmaufnahme". Ohne die passiert schlicht nichts.
#
# Linux: Setzt eine X11-Sitzung voraus. Unter Wayland ist das Einspeisen von
#   Eingaben gesperrt. Fuer die Zwischenablage wird xclip oder xsel gebraucht.

set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
    echo "Richte die virtuelle Umgebung ein..."
    python3 -m venv .venv
    ./.venv/bin/python -m pip install --upgrade pip
    ./.venv/bin/python -m pip install -r requirements.txt
fi

exec ./.venv/bin/python -m zuse_remote "$@"
