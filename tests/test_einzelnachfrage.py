"""Wer am Transport scheitert, wird einzeln nachgefragt.

    python tests/test_einzelnachfrage.py

Die Leitungspruefung von gestern fragt, ob der GANZE Lauf zu gebrauchen
ist. Sie faengt nicht, was am 08.12.2026 an der Box gemessen wurde -
dieselben 144 Adressen, vier mal, nur die Breite geaendert:

     1 gleichzeitig   129 erreichbar,  7 stumm   67 s
     4 gleichzeitig   128 erreichbar,  8 stumm   51 s
     8 gleichzeitig   128 erreichbar,  9 stumm   39 s
    12 gleichzeitig   126 erreichbar, 10 stumm   38 s

Die Leitung war gut (0,4 s zu ard.de, vor und nach jedem Lauf). Welche
Sender ausfielen, wechselte von Lauf zu Lauf: einmal kleine
Regionalsender, einmal NDR und RBB. Die Namen vorher einzeln aufzuloesen
aenderte nichts - es ist die Parallelitaet selbst, nicht die
Namensaufloesung. Bei JEDER Breite stumm blieben nur sieben Sender,
sechs davon auf einem einzigen Host.

Zehn von 144 sind sieben Prozent. Die Schwelle greift erst bei fuenfzig.
Drei falsche Todesurteile pro Lauf wurden also geschrieben, jedes Mal an
anderen Sendern - und der Anwender sah Sender, die "nicht laden".

Weniger gleichzeitig ist nicht die Antwort: einzeln kostet 29 s mehr und
bringt nur drei Sender. Nachgefragt wird deshalb nur bei denen, die
gescheitert sind - und nur, wenn es nach Transport aussah.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import channels                                   # noqa: E402
from pluggytv.channels import (ChannelStore, NACHFRAGE_HOECHSTENS,  # noqa: E402
                               STATUS_DEAD, STATUS_OK, STATUS_UNKNOWN)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


echt_probe = channels._probe
ordner = Path(tempfile.mkdtemp(prefix="nachfrage-"))

LEBT = (STATUS_OK, "1920x1080", 120, "", True)
STUMM = (STATUS_DEAD, "", 0, "timed out", False)
VERWEIGERT = (STATUS_DEAD, "", 0, "HTTP 404", False)


def adresse(i: int) -> str:
    return "https://beispiel.invalid/s%03d/master.m3u8" % i


def liste(anzahl: int, umweg: set[int] = frozenset()) -> ChannelStore:
    """Eine Box, auf der noch nie etwas geprueft wurde.

    Alle Sender stehen auf "unbekannt". Damit hat der Pilot nichts zu
    vergleichen und fragt selbst nichts (siehe _leitung_pruefen) - jeder
    gezaehlte Aufruf gehoert also zum Lauf oder zur Nachfrage.
    """
    liste.zaehler += 1
    ort = ordner / ("box%d" % liste.zaehler)
    ort.mkdir()
    (ort / "channels.json").write_text(json.dumps({"channels": [
        {"name": "Sender %03d" % i, "url": adresse(i),
         "status": STATUS_UNKNOWN, "resolve_first": i in umweg}
        for i in range(anzahl)]}), encoding="utf-8")
    return ChannelStore(ort / "channels.json")


liste.zaehler = 0


class Antwortet:
    """Antwortet nach Adresse, und beim zweiten Mal anders als beim ersten."""

    def __init__(self, plan: dict[str, list[tuple]]):
        self.plan = plan
        self.aufrufe: list[str] = []

    def __call__(self, url, geduldig=False):
        self.aufrufe.append(url)
        wie_oft = sum(1 for u in self.aufrufe if u == url)
        folge = self.plan.get(url)
        if folge is None:
            return LEBT
        return folge[min(wie_oft, len(folge)) - 1]

    def mal(self, url: str) -> int:
        return sum(1 for u in self.aufrufe if u == url)


# --- 1. Der gemessene Fall: unter Last stumm, einzeln erreichbar --------
print("--- Drei von zwanzig scheitern am Transport ---")
s = liste(20)
stub = Antwortet({adresse(i): [STUMM, LEBT] for i in (3, 11, 17)})
channels._probe = stub
e = s.scan()

pruefe("der Lauf wird nicht verworfen", "error" not in e, repr(e.get("error")))
pruefe("alle zwanzig gelten als erreichbar", e["ok"] == 20, repr(e))
pruefe("keiner steht auf tot", e["dead"] == 0, repr(e["dead"]))
for i in (3, 11, 17):
    pruefe("Sender %03d wurde genau zweimal gefragt" % i,
           stub.mal(adresse(i)) == 2, str(stub.mal(adresse(i))))
pruefe("die anderen nur einmal",
       all(stub.mal(adresse(i)) == 1 for i in range(20)
           if i not in (3, 11, 17)))
pruefe("und ihr Fehlertext ist weg",
       all(s.find("Sender %03d" % i).error == "" for i in (3, 11, 17)))


# --- 2. Wer auch einzeln schweigt, ist tot -----------------------------
print()
print("--- Einer bleibt stumm, auch einzeln gefragt ---")
s = liste(20)
stub = Antwortet({adresse(5): [STUMM, STUMM]})
channels._probe = stub
e = s.scan()
pruefe("er wird als tot geschrieben",
       s.find("Sender 005").status == STATUS_DEAD, s.find("Sender 005").status)
pruefe("mit dem Grund, den die Messung ergab",
       s.find("Sender 005").error == "timed out", s.find("Sender 005").error)
pruefe("und der Lauf meldet ihn", e["dead"] == 1, repr(e["dead"]))
pruefe("zweimal gefragt wurde er trotzdem", stub.mal(adresse(5)) == 2)


# --- 3. Ein Urteil ist kein Transportfehler ----------------------------
print()
print("--- Der Anbieter antwortet mit 404 ---")
s = liste(20)
stub = Antwortet({adresse(7): [VERWEIGERT, LEBT]})
channels._probe = stub
e = s.scan()
pruefe("404 wird NICHT nachgefragt", stub.mal(adresse(7)) == 1,
       str(stub.mal(adresse(7))))
pruefe("und bleibt ein Todesurteil",
       s.find("Sender 007").status == STATUS_DEAD)
pruefe("mit dem echten Grund",
       s.find("Sender 007").error == "HTTP 404", s.find("Sender 007").error)


# --- 4. Der Deckel ------------------------------------------------------
print()
print("--- Mehr Transportfehler als der Deckel erlaubt ---")
# 80 Sender, 26 Fehler: knapp ein Drittel. Die Schwelle (50 %) greift
# also nicht, der Deckel (25) schon.
betroffen = list(range(26))
s = liste(80)
stub = Antwortet({adresse(i): [STUMM, LEBT] for i in betroffen})
channels._probe = stub
e = s.scan()
nachgefragt = [i for i in betroffen if stub.mal(adresse(i)) == 2]
pruefe("genau %d wurden nachgefragt" % NACHFRAGE_HOECHSTENS,
       len(nachgefragt) == NACHFRAGE_HOECHSTENS, str(len(nachgefragt)))
pruefe("die Nachgefragten leben", all(
    s.find("Sender %03d" % i).status == STATUS_OK for i in nachgefragt))
uebrig = [i for i in betroffen if i not in nachgefragt]
pruefe("der eine darueber behaelt sein Urteil",
       len(uebrig) == 1 and
       s.find("Sender %03d" % uebrig[0]).status == STATUS_DEAD, repr(uebrig))


# --- 5. Die Nachfrage entscheidet auch ueber den Umwegvermerk ----------
print()
print("--- Der Umwegvermerk richtet sich nach der Nachfrage ---")
s = liste(20, umweg={4})
pruefe("Sender 004 hat den Vermerk", s.find("Sender 004").resolve_first is True)
# Unter Last gescheitert, einzeln antwortet die Master-Playlist direkt.
stub = Antwortet({adresse(4): [STUMM, LEBT]})
channels._probe = stub
s.scan()
pruefe("die Nachfrage hebt ihn auf",
       s.find("Sender 004").resolve_first is False)
pruefe("und der Sender lebt", s.find("Sender 004").status == STATUS_OK)

# Umgekehrt: bleibt er stumm, bleibt der Vermerk stehen. Ein Sender, der
# den Umweg wirklich braucht, soll ihn nicht wegen einer Stoerung
# verlieren.
s = liste(20, umweg={4})
channels._probe = Antwortet({adresse(4): [STUMM, STUMM]})
s.scan()
pruefe("bleibt er stumm, bleibt der Vermerk",
       s.find("Sender 004").resolve_first is True)

channels._probe = echt_probe

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEin Sender, der unter Last schweigt, wird einzeln gefragt - und "
      "erst dann beurteilt." % chr(10))
