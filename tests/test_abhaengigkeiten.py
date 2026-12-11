"""Was der Server importiert, muss es auf der Box auch geben.

    python tests/test_abhaengigkeiten.py

Am 11.12.2026 habe ich pluggytv/crawler.py geschrieben, es mit
"import requests" begonnen und von server.py importieren lassen. Auf
dem Arbeitsrechner lief alles. Auf der Box ist requests nicht
installiert - der Server waere beim naechsten Start nicht mehr
hochgekommen, und das heisst hier: schwarzer Fernseher, und niemand in
der Naehe, der ein Protokoll lesen kann.

Aufgefallen ist es nur, weil ich nach dem Aufspielen die Module auf der
Box testweise geladen habe. Diese Pruefung macht daraus eine Regel,
die nicht vom Zufall abhaengt.

DIE LISTE UNTEN IST DIE WAHRHEIT UEBER DIE BOX, nicht ueber den
Arbeitsrechner. Sie stammt aus "pip list" im Python der Box. Wer hier
etwas ergaenzt, muss es dort auch installieren - sonst verschiebt er
den Fehler nur auf den naechsten Start.
"""

import ast
import pathlib
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
PAKET = WURZEL / "pluggytv"

print("Die Erkennung selbst")

#: Was im Python der Box steckt (Stand 11.12.2026).
AUF_DER_BOX = {
    "blinker", "click", "evdev", "flask", "flask_sock", "h11", "ifaddr",
    "itsdangerous", "jinja2", "markupsafe", "mss", "PIL", "pip",
    "pynput", "pyperclip", "Xlib", "qrcode", "setuptools",
    "simple_websocket", "six", "werkzeug", "wsproto", "zeroconf",
}

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-56s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


def oberstes_modul(name: str) -> str:
    return name.split(".")[0]


def _sammeln(koerper, gefunden):
    """Nur das, was beim Laden des Moduls wirklich ausgefuehrt wird."""
    for knoten in koerper:
        if isinstance(knoten, ast.Import):
            for teil in knoten.names:
                gefunden.add(oberstes_modul(teil.name))
        elif isinstance(knoten, ast.ImportFrom):
            # "from . import x" hat kein Modul - das ist das Paket selbst.
            if knoten.level == 0 and knoten.module:
                gefunden.add(oberstes_modul(knoten.module))
        elif isinstance(knoten, ast.Try):
            # Ein Import, der ein fehlendes Modul selbst abfaengt, ist
            # kein Problem - genau so gehoert sich das fuer etwas, das
            # nur auf einem Betriebssystem existiert.
            faengt_ab = any(
                _nennt_importfehler(h.type) for h in knoten.handlers)
            if not faengt_ab:
                _sammeln(knoten.body, gefunden)
            _sammeln(knoten.orelse, gefunden)
            _sammeln(knoten.finalbody, gefunden)
        elif isinstance(knoten, ast.If):
            # "if sys.platform == ..." laeuft beim Laden mit.
            _sammeln(knoten.body, gefunden)
            _sammeln(knoten.orelse, gefunden)
    return gefunden


def _nennt_importfehler(knoten) -> bool:
    namen = []
    if isinstance(knoten, ast.Name):
        namen = [knoten.id]
    elif isinstance(knoten, ast.Tuple):
        namen = [t.id for t in knoten.elts if isinstance(t, ast.Name)]
    return any(n in ("ImportError", "ModuleNotFoundError") for n in namen)


def importe(datei: pathlib.Path) -> set[str]:
    """Die Importe, die das Laden des Moduls ausloest.

    NICHT die in Funktionen und Methoden: pluggytv/grabbers.py holt
    "dxcam" erst, wenn jemand den Windows-Bildfaenger baut - auf der
    Box passiert das nie. Ein Import dort bringt niemanden zu Fall,
    einer auf Modulebene sehr wohl. Genau dieser Unterschied ist der
    Grund, warum diese Pruefung existiert; sie darf ihn nicht
    einebnen.
    """
    baum = ast.parse(datei.read_text(encoding="utf-8"), str(datei))
    return _sammeln(baum.body, set())


# --- Erst nachweisen, dass die Erkennung ueberhaupt etwas erkennt ----
#
# Eine Pruefung, die stillschweigend aufhoert zu pruefen, ist
# gefaehrlicher als gar keine: Sie leuchtet gruen und niemand sieht
# nach. Also bekommt sie drei Faelle vorgelegt, deren Antwort feststeht.
import tempfile    # noqa: E402

_proben = {
    "auf Modulebene wird erkannt": ("import requests\n", True),
    "in einer Funktion nicht": (
        "def f():\n    import requests\n", False),
    "abgefangen auch nicht": (
        "try:\n    import requests\nexcept ImportError:\n    requests = None\n",
        False),
    "unter einem if aber schon": (
        "import sys\nif sys.platform == 'win32':\n    import requests\n", True),
}
_ordner = pathlib.Path(tempfile.mkdtemp())
for _was, (_quelle, _erwartet) in _proben.items():
    _datei = _ordner / "probe.py"
    _datei.write_text(_quelle, encoding="utf-8")
    pruefe("  " + _was, ("requests" in importe(_datei)) == _erwartet)

print()
standard = set(sys.stdlib_module_names)
dateien = sorted(PAKET.glob("*.py"))
pruefe("es gibt Module zu pruefen", len(dateien) > 5, str(len(dateien)))

for datei in dateien:
    fremd = {m for m in importe(datei)
             if m not in standard and m != "pluggytv"}
    unbekannt = fremd - AUF_DER_BOX
    pruefe("%-22s braucht nur, was da ist" % datei.name,
           not unbekannt,
           "fehlt auf der Box: " + ", ".join(sorted(unbekannt)))

print()
print("Das Werkzeug darf mehr - es laeuft auf dem Arbeitsrechner")
werkzeug = WURZEL / "werkzeuge" / "m3u8-listen-generator.py"
drin = importe(werkzeug)
pruefe("aber es benutzt dasselbe Modul wie die Box",
       "pluggytv" in drin or "from pluggytv" in
       werkzeug.read_text(encoding="utf-8"))
pruefe("  und schleppt nichts Unbenutztes mit",
       "requests" not in drin or "requests." in
       werkzeug.read_text(encoding="utf-8"),
       "ein Import, den niemand braucht, sieht wie eine Abhaengigkeit aus")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sKein Modul des Servers braucht etwas, das auf der Box "
      "fehlt." % chr(10))
