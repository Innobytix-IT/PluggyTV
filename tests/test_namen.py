"""Namen suchen, die benutzt werden, aber nirgends herkommen.

    python tests/test_namen.py

Diese Pruefung gibt es wegen eines echten Fehlers. Beim Aufraeumen wurde
"from pathlib import Path" versehentlich aus channels.py und recorder.py
entfernt. Beide Module liessen sich danach tadellos importieren, alle
Tests liefen durch, und die .exe baute ohne Beanstandung - denn Path wird
dort nur INNERHALB von Funktionen benutzt.

Kaputt war trotzdem etwas, und zwar das Schlimmstmoegliche:
_package_data() laeuft nur beim allerersten Start, wenn noch keine
Senderliste existiert. Der Fehler haette also ausschliesslich neue
Anwender getroffen - beim ersten Doppelklick, mit einem Absturz und
einer Rueckverfolgung auf der Konsole.

Ein Import allein beweist nichts ueber Namen in Funktionsrumpfen. Das
symtable-Modul der Standardbibliothek weiss dagegen genau, welcher Name
in welchem Gueltigkeitsbereich gebunden wird - und welcher eben nicht.

Ohne pytest, damit es ueberall laeuft, wo Python laeuft.
"""

from __future__ import annotations

import builtins
import symtable
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent

#: Ordner, die nicht uns gehoeren.
FREMD = {".venv", "build", "dist", "__pycache__", ".git"}

EINGEBAUT = set(dir(builtins)) | {"__file__", "__name__", "__doc__",
                                  "__spec__", "__package__", "__builtins__",
                                  "__debug__", "__loader__", "WindowsError"}

fehler: list[str] = []


def gebundene(tabelle: symtable.SymbolTable) -> set[str]:
    """Was auf oberster Ebene einen Wert bekommt - Importe eingeschlossen."""
    return {s.get_name() for s in tabelle.get_symbols() if s.is_assigned()
            or s.is_imported() or s.is_parameter()}


def durchgehen(tabelle: symtable.SymbolTable, oben: set[str],
               datei: str, gefunden: set[str]) -> None:
    for symbol in tabelle.get_symbols():
        name = symbol.get_name()
        if not symbol.is_referenced() or name in EINGEBAUT or name in oben:
            continue
        # Nur was global gesucht wird und nirgends gebunden ist. Lokale
        # Namen und Abschluesse binden sich selbst und sind hier still.
        if symbol.is_global() and not symbol.is_assigned():
            if name not in gefunden:
                gefunden.add(name)
                fehler.append(f"{datei}: {name!r} wird benutzt, "
                              f"aber nirgends importiert oder gesetzt")
    for kind in tabelle.get_children():
        durchgehen(kind, oben, datei, gefunden)


dateien = sorted(p for p in WURZEL.rglob("*.py")
                 if not FREMD & set(p.parts))

print(f"{len(dateien)} Python-Dateien\n")
for pfad in dateien:
    rel = pfad.relative_to(WURZEL).as_posix()
    try:
        oberste = symtable.symtable(pfad.read_text(encoding="utf-8"),
                                    str(pfad), "exec")
    except SyntaxError as fehl:
        fehler.append(f"{rel}: laesst sich nicht lesen - {fehl}")
        continue
    durchgehen(oberste, gebundene(oberste), rel, set())

if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("  [ok]  Jeder benutzte Name hat eine Herkunft.")
print("\nKein Name haengt in der Luft.")
