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


# Hier stand bis zum 12.12.2026 eine Huelle um die Methode
# _live_rand des Werkzeugs. Geprueft wurde ueber sie, weil das
# Werkzeug den Tausch auch MELDEN sollte - "seine eigene Zutat".
#
# Nur rief diese Methode niemand mehr auf. Sie war ein Rest des
# Umbaus, der die Suchlogik ins Modul verlegte, und die Meldung
# erschien nie. Der Test prueefte damit toten Code - und haette
# weiter gruen gemeldet, auch wenn die Regel im Modul kaputt
# gegangen waere.
#
# Geprueft wird jetzt crawler.live_rand() selbst. Dort sitzt die
# Regel, und dort benutzen sie Box und Werkzeug gemeinsam.


gefragt: list[str] = []
from pluggytv import crawler        # dieselbe Logik wie die Box
echt_get = crawler._holen


def antwortet(code=200, text="#EXTM3U\n#EXT-X-STREAM-INF:X\nv.m3u8\n"):
    def stub(url, **_k):
        gefragt.append(url)
        return Antwort(code, text)
    return stub


# Seit dem 11.12.2026 steht die Regel in pluggytv/crawler.py, damit die
# Box und das Werkzeug dieselbe benutzen. Geprueft wird sie seit dem
# 12.12.2026 auch dort, direkt - nicht mehr ueber eine Methode des
# Werkzeugs, die niemand aufrief.


REWIND = "https://beispiel.invalid/RTL0/rewind-600.m3u8"
INDEX = "https://beispiel.invalid/RTL0/index.m3u8"


# --- 1. Der Fall vom 08.12.2026 -----------------------------------------
print("--- Neben der versetzten Adresse liegt der Live-Rand ---")
gefragt.clear()
crawler._holen = antwortet()
ergebnis = crawler.live_rand(REWIND)

pruefe("index.m3u8 im selben Pfad wird angefragt", gefragt == [INDEX],
       repr(gefragt))
pruefe("und zurueckgegeben", ergebnis == INDEX, repr(ergebnis))
# Die Pruefung "der Fund steht im Protokoll" ist entfallen: Sie
# betraf die Meldung der entfernten Werkzeug-Methode.


# --- 2. Gibt es ihn nicht, bleibt alles wie es war -----------------------
print()
print("--- Kein Live-Rand vorhanden ---")
gefragt.clear()
crawler._holen = antwortet(code=404, text="Not Found")
ergebnis = crawler.live_rand(REWIND)
pruefe("bei 404 bleibt die gefundene Adresse", ergebnis == REWIND,
       repr(ergebnis))


gefragt.clear()
crawler._holen = antwortet(code=200, text="<html>Fehlerseite</html>")
pruefe("HTTP 200 ohne Playlist zaehlt nicht", crawler.live_rand(REWIND) == REWIND)


# --- 3. Ein Netzfehler darf den Lauf nicht abbrechen ---------------------
print()
print("--- Die Anfrage schlaegt fehl ---")


def wirft(url, **_k):
    raise OSError("kein Netz")


crawler._holen = wirft
pruefe("ein Netzfehler laesst die Adresse stehen",
       crawler.live_rand(REWIND) == REWIND)


# --- 4. Wer schon am Live-Rand ist, wird nicht gefragt -------------------
print()
print("--- Die Adresse endet bereits auf index.m3u8 ---")
gefragt.clear()
crawler._holen = antwortet()
ergebnis = crawler.live_rand(INDEX)
pruefe("sie bleibt unveraendert", ergebnis == INDEX, repr(ergebnis))
pruefe("und es wird GAR NICHT angefragt", gefragt == [], repr(gefragt))

# Auch mit Parametern dahinter.
gefragt.clear()
mitfrage = INDEX + "?token=abc"
pruefe("auch mit Abfrageteil dahinter",
       crawler.live_rand(mitfrage) == mitfrage and gefragt == [], repr(gefragt))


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
    crawler.live_rand(quelle)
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
