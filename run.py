"""Startdatei fuer PyInstaller.

PyInstaller kommt mit "python -m paket" nicht zurecht und braucht eine
gewoehnliche Skriptdatei als Einstieg. Beim Arbeiten direkt aus den Quellen
funktioniert beides:

    python run.py
    python -m zuse_remote
"""

import sys

from zuse_remote.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
