"""Startdatei fuer PyInstaller.

PluggyTV - Fernsehen fuer Bildschirme, deren Hersteller aufgegeben hat.
Copyright (C) 2026 Manuel Person by Innobytix-IT

Dieses Programm ist freie Software: Sie koennen es weitergeben und
veraendern unter den Bedingungen der GNU General Public License, Version 3
oder (nach Ihrer Wahl) jeder spaeteren Fassung. Es wird in der Hoffnung
weitergegeben, dass es nuetzlich ist, aber OHNE JEDE GEWAEHRLEISTUNG -
sogar ohne die stillschweigende Gewaehrleistung der MARKTREIFE oder der
EIGNUNG FUER EINEN BESTIMMTEN ZWECK. Einzelheiten in der Datei LICENSE
oder unter <https://www.gnu.org/licenses/>.

PyInstaller kommt mit "python -m paket" nicht zurecht und braucht eine
gewoehnliche Skriptdatei als Einstieg. Beim Arbeiten direkt aus den Quellen
funktioniert beides:

    python run.py
    python -m pluggytv
"""

import sys

from pluggytv.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
