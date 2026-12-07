"""Dieselbe Adresse nicht mehrfach gleichzeitig aufloesen.

    python tests/test_aufloesung_bremse.py

Am 07.12.2026 standen im Protokoll der Box sechs Anfragen fuer Kabel Eins
innerhalb von 14 Sekunden, drei davon in derselben Sekunde:

    18:43:04  18:43:06  18:43:06  18:43:06  18:43:07  18:43:13

Jede davon meldete "nicht aufloesbar nach 5 Versuchen: timed out" - macht
rund 30 Anlaeufe gegen eine Quelle, die ohnehin gerade nicht konnte. Ueber
eine Mobilfunkleitung verschlimmert so etwas genau das, was es beheben
soll.

Die Portalseite trifft daran keine Schuld: sie fragt je Einschaltvorgang
genau einmal (umwegVersucht in tv.js), und warteAufPlatz() wiederholt
nicht. Wer aber schnell durchschaltet, loest mehrere Vorgaenge aus; deren
Antworten verwirft spaeter die generation-Sperre, die Anfragen sind da
laengst beim Server.

Deshalb bremst der Server selbst, mit zwei Mitteln:

  * Ein Fehlschlag wird kurz gemerkt (FEHLSCHLAG_HALTBAR). Erfolge wurden
    schon immer gemerkt - nur Misserfolge nicht, und die sind die teuren.
  * Laeuft fuer dieselbe Adresse bereits eine Aufloesung, haengen sich
    weitere Anfragen an deren Ergebnis an, statt danebenherzulaufen.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import channels                                   # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


# --- Werkzeug ------------------------------------------------------------
#
# resolve_stream() geht ins Netz und darf hier nicht laufen. _antwortet()
# ebenso: es prueft eine gemerkte Adresse mit einer echten Abfrage nach.

class Zaehler:
    """Ersatz fuer resolve_stream, der mitzaehlt, wie oft er lief."""

    def __init__(self, ziel: str = "", fehlertext: str = "timed out",
                 dauer: float = 0.0, versuche: int = 5) -> None:
        self.ziel = ziel
        self.fehlertext = fehlertext
        self.dauer = dauer
        self.versuche = versuche
        self.laeufe = 0
        self._lock = threading.Lock()

    def __call__(self, url, frist=18.0, pause=0.35):
        with self._lock:
            self.laeufe += 1
        if self.dauer:
            time.sleep(self.dauer)
        return self.ziel, self.versuche, ("" if self.ziel else self.fehlertext), ""


def aufraeumen() -> None:
    channels._aufgeloest.clear()
    channels._gescheitert.clear()
    channels._laeuft.clear()


echt_resolve = channels.resolve_stream
echt_antwortet = channels._antwortet
channels._antwortet = lambda url: True      # gemerkte Adresse gilt als gut

URL = "https://beispiel.invalid/kabel1/master.m3u8"


# --- 1. Derselbe Fehlschlag, sechsmal hintereinander ---------------------
print("--- Sechs Anfragen hintereinander, die Quelle kann nicht ---")
aufraeumen()
z = Zaehler()
channels.resolve_stream = z

ergebnisse = [channels.playable_url(URL, frist=1.0) for _ in range(6)]
pruefe("die Quelle wurde nur EINMAL angefasst", z.laeufe == 1, str(z.laeufe))
pruefe("alle sechs bekamen eine Antwort", len(ergebnisse) == 6)
pruefe("und zwar dieselbe Fehlermeldung",
       all(e[2] == "timed out" for e in ergebnisse),
       repr([e[2] for e in ergebnisse]))
pruefe("die Versuchszahl bleibt erhalten",
       all(e[1] == 5 for e in ergebnisse), repr([e[1] for e in ergebnisse]))
pruefe("ohne Bremse waeren es sechs Laeufe gewesen (Beleg)",
       6 - z.laeufe == 5, str(z.laeufe))


# --- 2. Der Merker verfaellt ---------------------------------------------
print()
print("--- Nach FEHLSCHLAG_HALTBAR wird wieder gefragt ---")
alt = channels._gescheitert[URL]
channels._gescheitert[URL] = (alt[0], alt[1],
                              alt[2] - channels.FEHLSCHLAG_HALTBAR - 1)
channels.playable_url(URL, frist=1.0)
pruefe("ein abgelaufener Merker haelt nicht mehr auf", z.laeufe == 2,
       str(z.laeufe))
pruefe("die Frist ist kuerzer als die fuer Erfolge",
       channels.FEHLSCHLAG_HALTBAR < channels.AUFLOESUNG_HALTBAR,
       "%s / %s" % (channels.FEHLSCHLAG_HALTBAR, channels.AUFLOESUNG_HALTBAR))


# --- 3. Sechs gleichzeitig - der Fall aus dem Protokoll ------------------
print()
print("--- Sechs Anfragen in derselben Sekunde ---")
aufraeumen()
z = Zaehler(dauer=0.5)
channels.resolve_stream = z

ernte: list[tuple] = []
ernte_sperre = threading.Lock()


def anfragen() -> None:
    e = channels.playable_url(URL, frist=1.0)
    with ernte_sperre:
        ernte.append(e)


faeden = [threading.Thread(target=anfragen) for _ in range(6)]
begonnen = time.perf_counter()
for f in faeden:
    f.start()
for f in faeden:
    f.join(timeout=20)
gebraucht = time.perf_counter() - begonnen

pruefe("kein Faden haengt", not any(f.is_alive() for f in faeden))
pruefe("die Quelle wurde trotzdem nur EINMAL angefasst", z.laeufe == 1,
       str(z.laeufe))
pruefe("alle sechs bekamen eine Antwort", len(ernte) == 6, str(len(ernte)))
pruefe("alle kennen den Grund",
       all(e[2] for e in ernte), repr([e[2] for e in ernte]))
pruefe("es dauerte nur einen Lauf lang, nicht sechs",
       gebraucht < 6 * 0.5, "%.2f s" % gebraucht)
print("        sechs Anfragen in %.2f s, ein einziger Lauf" % gebraucht)


# --- 4. Erfolg loescht den Merker und wird gemerkt -----------------------
print()
print("--- Und wenn es wieder geht? ---")
aufraeumen()
z = Zaehler()
channels.resolve_stream = z
channels.playable_url(URL, frist=1.0)
pruefe("der Fehlschlag ist vermerkt", URL in channels._gescheitert)

z2 = Zaehler(ziel="https://beispiel.invalid/kabel1/spur1.m3u8")
channels.resolve_stream = z2
channels._gescheitert[URL] = (channels._gescheitert[URL][0],
                              channels._gescheitert[URL][1],
                              time.perf_counter()
                              - channels.FEHLSCHLAG_HALTBAR - 1)
ziel, versuche, text = channels.playable_url(URL, frist=1.0)
pruefe("jetzt kommt eine Adresse zurueck", ziel.endswith("spur1.m3u8"),
       repr(ziel))
pruefe("der Fehlschlag ist geloescht", URL not in channels._gescheitert)
pruefe("und die Adresse ist gemerkt", URL in channels._aufgeloest)

# Der zweite Abruf darf die Quelle nicht noch einmal brauchen.
ziel2, versuche2, _ = channels.playable_url(URL, frist=1.0)
pruefe("der naechste Abruf kommt aus dem Zwischenspeicher",
       z2.laeufe == 1 and versuche2 == 0, "%d Laeufe" % z2.laeufe)
pruefe("und liefert dieselbe Adresse", ziel2 == ziel)


# --- 5. Verschiedene Sender behindern sich nicht -------------------------
print()
print("--- Zwei verschiedene Sender gleichzeitig ---")
aufraeumen()
z = Zaehler(dauer=0.4)
channels.resolve_stream = z
zweite = "https://beispiel.invalid/dmax/master.m3u8"

faeden = [threading.Thread(target=lambda u=u: channels.playable_url(u, frist=1.0))
          for u in (URL, zweite)]
begonnen = time.perf_counter()
for f in faeden:
    f.start()
for f in faeden:
    f.join(timeout=20)
gebraucht = time.perf_counter() - begonnen
pruefe("beide wurden aufgeloest", z.laeufe == 2, str(z.laeufe))
pruefe("und zwar nebeneinander, nicht nacheinander", gebraucht < 0.75,
       "%.2f s" % gebraucht)


# --- 6. Die Merkliste waechst nicht ins Unendliche -----------------------
print()
print("--- Ausmisten ---")
aufraeumen()
z = Zaehler()
channels.resolve_stream = z
for n in range(30):
    u = "https://beispiel.invalid/sender%d/master.m3u8" % n
    channels.playable_url(u, frist=1.0)
    # Jeden Eintrag sofort altern lassen, damit der naechste ihn ausmistet.
    channels._gescheitert[u] = (channels._gescheitert[u][0],
                                channels._gescheitert[u][1],
                                time.perf_counter()
                                - channels.FEHLSCHLAG_HALTBAR - 1)
channels.playable_url("https://beispiel.invalid/letzter/master.m3u8", frist=1.0)
pruefe("alte Eintraege werden beim Schreiben entfernt",
       len(channels._gescheitert) == 1, str(len(channels._gescheitert)))
pruefe("nichts bleibt in der Laufliste haengen",
       len(channels._laeuft) == 0, str(len(channels._laeuft)))


channels.resolve_stream = echt_resolve
channels._antwortet = echt_antwortet
aufraeumen()

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEine ueberlastete Quelle wird einmal gefragt, nicht sechsmal."
      % chr(10))
