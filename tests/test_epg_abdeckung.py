"""Wann die Programmdaten neu geholt werden - und wann besser nicht.

    python tests/test_epg_abdeckung.py

Am 07.12.2026 war das Netz des Anwenders einige Stunden weg. Die Box tat
zunaechst genau das Richtige: Um 14:58 antwortete die Quelle nicht, also
nahm sie ihren Zwischenspeicher. Nur alterte der. Am Abend lagen alle
gespeicherten Sendungen in der Vergangenheit, und bei "laeuft jetzt"
stand nichts mehr. Der Anwender meldete: "die epg laedt nicht mehr und
die anzeige was gerade auf den sendern laeuft".

Gemerkt haette die Box es erst beim naechsten regulaeren Durchgang, also
bis zu sechs Stunden spaeter. Denn die alte Regel lautete:

    time.time() - self._geladen > HALTBAR_SEKUNDEN

Die fragt, wann zuletzt GELADEN wurde - nicht, ob das Geladene noch bis
zur Uhr reicht. Genau diese Luecke pruefen die Faelle hier.

Die Gegenrichtung zaehlt genauso: Die Portalseite fragt alle zwei
Minuten. Eine Regel, die bei jeder Luecke sofort nachlaedt, haette aus
einem stillen Fehler einen Dauerlauf gegen die Quelle gemacht - und
ueber eine Mobilfunkleitung 14 MB je Versuch gekostet.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.epg import (EpgStore, HALTBAR_SEKUNDEN,          # noqa: E402
                          NACHFASSEN_SEKUNDEN, VORLAUF_SEKUNDEN)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


def lage(geladen_vor=None, reicht_bis=None, versucht_vor=None,
         vergeblich=0) -> EpgStore:
    """Einen Speicher in einen bestimmten Zustand versetzen.

    Alle Angaben in Sekunden, relativ zu jetzt. ``geladen_vor=None``
    heisst: es wurde noch nie etwas geladen.
    """
    s = EpgStore()
    jetzt = time.time()
    s._geladen = 0.0 if geladen_vor is None else jetzt - geladen_vor
    s._bis = 0.0 if reicht_bis is None else jetzt + reicht_bis
    s._versucht = 0.0 if versucht_vor is None else jetzt - versucht_vor
    s._vergeblich = vergeblich
    return s


WOCHE = 7 * 24 * 3600

print("--- Der Normalfall ---")
pruefe("frisch geladen, Daten reichen eine Woche: nichts tun",
       not lage(geladen_vor=600, reicht_bis=WOCHE, versucht_vor=600).veraltet())
pruefe("sieben Stunden her: regulaerer Durchgang",
       lage(geladen_vor=7 * 3600, reicht_bis=WOCHE,
            versucht_vor=7 * 3600).veraltet())

print()
print("--- Der Fehler vom 07.12.2026 ---")
#
# Vor zehn Minuten geladen, aber die Daten endeten vor einer Stunde.
# Die alte Regel sah nur "vor zehn Minuten geladen" und schwieg.
abgelaufen = lage(geladen_vor=600, reicht_bis=-3600, versucht_vor=1200)
pruefe("Daten liegen in der Vergangenheit: neu holen",
       abgelaufen.veraltet())
pruefe("und der Speicher weiss selbst, dass er nicht mehr reicht",
       not abgelaufen.deckt_ab())

# Zum Vergleich die alte Regel, nachgebaut:
alt_wuerde = (time.time() - abgelaufen._geladen) > HALTBAR_SEKUNDEN
pruefe("die alte Regel haette hier geschwiegen (Beleg)", not alt_wuerde)

print()
print("--- Vorlauf: handeln, bevor die Anzeige leer ist ---")
pruefe("Daten enden in 30 Minuten: schon jetzt nachholen",
       lage(geladen_vor=600, reicht_bis=1800, versucht_vor=1200).veraltet())
pruefe("Daten enden in zwei Stunden: noch Zeit",
       not lage(geladen_vor=600, reicht_bis=2 * 3600,
                versucht_vor=1200).veraltet())
pruefe("die Grenze ist VORLAUF_SEKUNDEN", VORLAUF_SEKUNDEN == 3600,
       str(VORLAUF_SEKUNDEN))

print()
print("--- Kein Dauerlauf gegen die Quelle ---")
pruefe("gerade erst versucht: warten",
       not lage(geladen_vor=600, reicht_bis=-3600, versucht_vor=60).veraltet())
pruefe("lange genug her: wieder versuchen",
       lage(geladen_vor=600, reicht_bis=-3600,
            versucht_vor=NACHFASSEN_SEKUNDEN + 10).veraltet())

# Der Fall, der ohne den Versuchsmerker entstanden waere: nie etwas
# geladen. Dann bleibt _geladen auf 0, die alte Regel ist fuer immer
# wahr, und jeder Abruf der Portalseite startet einen Ladevorgang.
pruefe("noch nie geladen, noch nie versucht: sofort",
       lage().veraltet())
pruefe("noch nie geladen, gerade versucht: trotzdem warten",
       not lage(versucht_vor=60).veraltet())

print()
print("--- Staffelung bei hartnaeckigem Ausfall ---")
vorher = 0.0
for n in range(0, 8):
    s = lage(geladen_vor=600, reicht_bis=-3600, versucht_vor=0, vergeblich=n)
    with s._lock:
        p = s._pause()
    print("    %d. vergeblicher Versuch -> %5.0f min" % (n, p / 60))
    pruefe("Wartezeit waechst oder bleibt (%d)" % n, p >= vorher, "%.0f" % p)
    pruefe("Wartezeit bleibt unter dem regulaeren Takt (%d)" % n,
           p <= HALTBAR_SEKUNDEN, "%.0f" % p)
    vorher = p

s = lage(vergeblich=0)
with s._lock:
    pruefe("ohne Fehlschlag ist die Wartezeit NACHFASSEN_SEKUNDEN",
           s._pause() == NACHFASSEN_SEKUNDEN, str(s._pause()))

print()
print("--- Was der Zustand nach aussen meldet ---")
z = lage(geladen_vor=600, reicht_bis=-3600, versucht_vor=60,
         vergeblich=2).status()
pruefe("covers_now ist falsch, wenn die Daten abgelaufen sind",
       z["covers_now"] is False, repr(z["covers_now"]))
pruefe("covers_until nennt das Ende", isinstance(z["covers_until"], int))
pruefe("retry_in sagt, wie lange es noch dauert",
       z["retry_in"] > 0, str(z["retry_in"]))
pruefe("attempts_in_vain wird durchgereicht", z["attempts_in_vain"] == 2,
       str(z["attempts_in_vain"]))

gut = lage(geladen_vor=600, reicht_bis=WOCHE, versucht_vor=600).status()
pruefe("covers_now ist wahr, wenn die Daten reichen",
       gut["covers_now"] is True, repr(gut["covers_now"]))
pruefe("retry_in ist dann uninteressant, aber nicht negativ",
       gut["retry_in"] >= 0, str(gut["retry_in"]))

print()
print("--- Die Sperre haelt ---")
# _pause() darf die Sperre nicht selbst nehmen: threading.Lock ist nicht
# wiedereintrittsfaehig, und veraltet() ruft es innerhalb der Sperre auf.
# Haette _pause() ein eigenes "with self._lock", stuende hier alles still.
import threading                                               # noqa: E402

s = lage(geladen_vor=600, reicht_bis=WOCHE, versucht_vor=600)
ergebnis = []
t = threading.Thread(target=lambda: ergebnis.append(s.veraltet()))
t.start()
t.join(timeout=5)
pruefe("veraltet() blockiert nicht", not t.is_alive())
pruefe("und liefert ein Ergebnis", len(ergebnis) == 1)

t2 = threading.Thread(target=lambda: ergebnis.append(s.status()))
t2.start()
t2.join(timeout=5)
pruefe("status() blockiert auch nicht", not t2.is_alive())


if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDie Programmdaten merken, wenn sie nicht mehr bis zur Uhr reichen."
      % chr(10))
