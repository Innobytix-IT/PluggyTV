"""Eine Eigenschaft wird ohne Klammern gelesen - sonst fliegt sie.

    python tests/test_eigenschaften.py

Am 24.10.2026 stand im Protokoll der Box:

    WARNING pluggytv.server  Befehl 'tv' fehlgeschlagen:
                             'int' object is not callable

Dahinter steckte eine einzige Klammer: `self._tv.display_count()` statt
`self._tv.display_count`. Die Eigenschaft gibt eine Zahl zurueck, und eine
Zahl laesst sich nicht aufrufen.

Folgenreich war das, weil die Ausnahme flog, BEVOR die Absage an die
Fernbedienung hinausging. Die bekam also gar keine Antwort und schickte
ihre Ersatztaste nie - die Pfeiltasten taten nichts, solange kein Portal
offen war. Im Protokoll stand nur die eine Zeile oben.

Der Fehler faellt nicht beim Uebersetzen auf und nur dann im Betrieb, wenn
genau dieser Zweig laeuft. Deshalb wird hier die ganze Fehlerart
ausgeschlossen: Jede Eigenschaft der Projektklassen wird im Quelltext
gesucht, und wo direkt hinter ihrem Namen eine Klammer steht, ist etwas
faul.
"""

import ast
import inspect
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


def eigenschaften_sammeln() -> dict[str, str]:
    """Alle @property-Namen der Projektklassen, mit ihrer Herkunft."""
    gefunden: dict[str, str] = {}
    for datei in sorted((WURZEL / "pluggytv").glob("*.py")):
        try:
            baum = ast.parse(datei.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            fehler.append("%s laesst sich nicht lesen: %s" % (datei.name, exc))
            continue
        for knoten in ast.walk(baum):
            if not isinstance(knoten, ast.ClassDef):
                continue
            for teil in knoten.body:
                if not isinstance(teil, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for schmuck in teil.decorator_list:
                    if isinstance(schmuck, ast.Name) and schmuck.id == "property":
                        gefunden[teil.name] = "%s.%s" % (datei.name, knoten.name)
    return gefunden


eigenschaften = eigenschaften_sammeln()
pruefe("es gibt ueberhaupt Eigenschaften zu pruefen",
       len(eigenschaften) >= 5, str(len(eigenschaften)))

# Namen, die es auch als gewoehnliche Funktion gibt, muessen draussen
# bleiben - sonst meldet die Pruefung einen Aufruf, der voellig in Ordnung
# ist. Gesucht wird deshalb nur, was NUR als Eigenschaft vorkommt.
alle_funktionen: set[str] = set()
for datei in sorted((WURZEL / "pluggytv").glob("*.py")):
    try:
        baum = ast.parse(datei.read_text(encoding="utf-8"))
    except SyntaxError:
        continue
    for knoten in ast.walk(baum):
        if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)):
            ist_eigenschaft = any(
                isinstance(s, ast.Name) and s.id == "property"
                for s in knoten.decorator_list)
            if not ist_eigenschaft:
                alle_funktionen.add(knoten.name)

eindeutig = {n: h for n, h in eigenschaften.items() if n not in alle_funktionen}
pruefe("und eindeutige darunter", len(eindeutig) >= 3, str(len(eindeutig)))

treffer: list[str] = []
for datei in sorted((WURZEL / "pluggytv").glob("*.py")):
    text = datei.read_text(encoding="utf-8")
    for nr, zeile in enumerate(text.splitlines(), 1):
        nackt = zeile.strip()
        if nackt.startswith("#"):
            continue
        for name, herkunft in eindeutig.items():
            # "\.name\s*\(" - als Attribut gelesen und sofort aufgerufen.
            if re.search(r"\." + re.escape(name) + r"\s*\(", zeile):
                treffer.append("%s:%d  %s  (Eigenschaft aus %s)"
                               % (datei.name, nr, nackt[:60], herkunft))

pruefe("keine Eigenschaft wird mit Klammern aufgerufen",
       not treffer, ("; ".join(treffer[:3])) if treffer else "")

# Die Stelle, die den Fehler ausgeloest hat, ausdruecklich nachstellen.
from pluggytv.tv import TvService                            # noqa: E402

pruefe("display_count ist eine Eigenschaft",
       isinstance(inspect.getattr_static(TvService, "display_count"),
                  property))

# Und die Pruefung muss diesen Namen auch wirklich im Blick haben - sonst
# waere sie gruen, ohne irgendetwas zu bewachen.
pruefe("die Pruefung bewacht display_count",
       "display_count" in eindeutig, ", ".join(sorted(eindeutig)[:8]))


if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("Keine Eigenschaft wird wie eine Methode aufgerufen.")
