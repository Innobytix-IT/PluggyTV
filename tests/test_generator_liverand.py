"""Der Listengenerator sucht den Live-Rand neben der gefundenen Adresse.

    python tests/test_generator_liverand.py

Am 08.12.2026 lieferten die Seiten von 2ix2 nur noch Adressen der Form
".../rewind-600.m3u8". Gemessen an der Box:

    rewind-600.m3u8   605 s zurueck      index.m3u8   28 s zurueck

Beides laufende Stroeme (kein ENDLIST), aber der eine um zehn Minuten
versetzt. Im Quelltext der Seite steht genau EINE Adresse, und das ist
die versetzte:

    file: "https://wer.hopslan.com/RTL0/rewind-600.m3u8",

Auswaehlen laesst sich da nichts. Der Anwender hatte zuerst vermutet,
sein Werkzeug habe die bessere verworfen - es gab sie dort aber gar
nicht. Gefunden haben wir sie nur, weil zwoelf andere Sender derselben
Quelle auf "index.m3u8" enden und wir danach gefragt haben.

Deshalb greift der Generator jetzt daneben: Endet die gefundene Adresse
nicht auf index.m3u8, fragt er index.m3u8 im selben Pfad einmal an. Nur
bei einer gueltigen Antwort wird getauscht - geraten wird nichts.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

try:
    import tkinter  # noqa: F401
except Exception as exc:                                   # pragma: no cover
    print("  [--]  tkinter fehlt (%s) - uebersprungen" % type(exc).__name__)
    print("        Der Generator ist ein Fensterprogramm und laesst sich")
    print("        ohne tkinter nicht einbinden. Auf der Box ist das der")
    print("        Normalfall: dort laeuft er nicht.")
    raise SystemExit(0)

lader = importlib.machinery.SourceFileLoader(
    "generator", str(WURZEL / "werkzeuge" / "m3u8-listen-generator.py"))
spez = importlib.util.spec_from_loader("generator", lader)
generator = importlib.util.module_from_spec(spez)
lader.exec_module(generator)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


class Antwort:
    def __init__(self, code=200, text="#EXTM3U\n#EXT-X-STREAM-INF:X\nv.m3u8\n"):
        self.status_code = code
        self.text = text


class Werkzeug:
    """Gerade genug vom Generator, um _live_rand zu pruefen."""

    def __init__(self):
        self.protokoll: list[str] = []

    def _log(self, text):
        self.protokoll.append(text)

    _live_rand = generator.StreamCrawlerGUI._live_rand


gefragt: list[str] = []
from pluggytv import crawler        # dieselbe Logik wie die Box
echt_get = crawler._holen


def antwortet(code=200, text="#EXTM3U\n#EXT-X-STREAM-INF:X\nv.m3u8\n"):
    def stub(url, **_k):
        gefragt.append(url)
        return Antwort(code, text)
    return stub


# Seit dem 11.12.2026 steht die Regel in pluggytv/crawler.py, damit die
# Box und das Werkzeug dieselbe benutzen. Geprueft wird hier weiter
# ueber das Werkzeug: Es soll den Tausch naemlich auch MELDEN, und das
# ist seine eigene Zutat.


REWIND = "https://beispiel.invalid/RTL0/rewind-600.m3u8"
INDEX = "https://beispiel.invalid/RTL0/index.m3u8"


# --- 1. Der Fall vom 08.12.2026 -----------------------------------------
print("--- Neben der versetzten Adresse liegt der Live-Rand ---")
gefragt.clear()
w = Werkzeug()
crawler._holen = antwortet()
ergebnis = w._live_rand(REWIND)

pruefe("index.m3u8 im selben Pfad wird angefragt", gefragt == [INDEX],
       repr(gefragt))
pruefe("und zurueckgegeben", ergebnis == INDEX, repr(ergebnis))
pruefe("der Fund steht im Protokoll",
       any("Live-Rand" in z for z in w.protokoll), repr(w.protokoll))


# --- 2. Gibt es ihn nicht, bleibt alles wie es war -----------------------
print()
print("--- Kein Live-Rand vorhanden ---")
gefragt.clear()
w = Werkzeug()
crawler._holen = antwortet(code=404, text="Not Found")
ergebnis = w._live_rand(REWIND)
pruefe("bei 404 bleibt die gefundene Adresse", ergebnis == REWIND,
       repr(ergebnis))
pruefe("und nichts wird gemeldet", not w.protokoll, repr(w.protokoll))

gefragt.clear()
w = Werkzeug()
crawler._holen = antwortet(code=200, text="<html>Fehlerseite</html>")
pruefe("HTTP 200 ohne Playlist zaehlt nicht", w._live_rand(REWIND) == REWIND)


# --- 3. Ein Netzfehler darf den Lauf nicht abbrechen ---------------------
print()
print("--- Die Anfrage schlaegt fehl ---")


def wirft(url, **_k):
    raise OSError("kein Netz")


crawler._holen = wirft
w = Werkzeug()
pruefe("ein Netzfehler laesst die Adresse stehen",
       w._live_rand(REWIND) == REWIND)


# --- 4. Wer schon am Live-Rand ist, wird nicht gefragt -------------------
print()
print("--- Die Adresse endet bereits auf index.m3u8 ---")
gefragt.clear()
crawler._holen = antwortet()
w = Werkzeug()
ergebnis = w._live_rand(INDEX)
pruefe("sie bleibt unveraendert", ergebnis == INDEX, repr(ergebnis))
pruefe("und es wird GAR NICHT angefragt", gefragt == [], repr(gefragt))

# Auch mit Parametern dahinter.
gefragt.clear()
mitfrage = INDEX + "?token=abc"
pruefe("auch mit Abfrageteil dahinter",
       w._live_rand(mitfrage) == mitfrage and gefragt == [], repr(gefragt))


# --- 5. Der Pfad wird richtig gebildet -----------------------------------
print()
print("--- Der Kandidat liegt im selben Verzeichnis ---")
for quelle, erwartet in [
    ("https://a.invalid/X/rewind-600.m3u8", "https://a.invalid/X/index.m3u8"),
    ("https://a.invalid/tief/er/rewind-90.m3u8",
     "https://a.invalid/tief/er/index.m3u8"),
    ("https://a.invalid/X/playlist.m3u8", "https://a.invalid/X/index.m3u8"),
]:
    gefragt.clear()
    crawler._holen = antwortet()
    Werkzeug()._live_rand(quelle)
    pruefe("aus %s" % quelle.rsplit("/", 1)[-1],
           gefragt == [erwartet], repr(gefragt))


crawler._holen = echt_get

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDer Generator sieht neben der verlinkten Adresse nach - und nimmt "
      "sie nur, wenn sie antwortet." % chr(10))
