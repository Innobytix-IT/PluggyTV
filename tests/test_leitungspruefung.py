"""Erst die Leitung messen, dann Sender fuer tot erklaeren.

    python tests/test_leitungspruefung.py

Am 07.12.2026 wurde ein Prueflauf ueber 210 Sender angestossen, waehrend
die Box an einer ueberlasteten Mobilfunkbruecke hing:

    tot vorher: 11   ->   tot nachher: 172
    Stichprobe: 8 von 8 angeblich toten Sendern antworten mit HTTP 200

Die Fehler waren "timed out", "URLError", "Network is unreachable" -
Urteile ueber den WEG, nicht ueber den Sender. Die Senderliste zeigte
danach 26 statt 157 Zeilen.

Der Anwender zog die richtige Folgerung: "vielleicht sollte pluggyTV
tatsaechlich die Leitung erst messen bevor es behauptet 'leitung
schwach'." Besser als nachtraeglich verwerfen - so entsteht der Unsinn
gar nicht erst.

UND ER HAT GLEICH DIE GRENZE DAZU GENANNT:

    bitte denk daran das morgen sender nicht mehr erreichbar sein
    koennen weil der hoster zb. den link geaendert hat oder der
    streamserver umgezogen oder offline ist etc.

Genau daran waere eine blosse Schwelle gescheitert. Faellt ein Anbieter
mit hundert Sendern aus, sind das hundert Transportfehler - und die
gehoeren geschrieben. "Viele Transportfehler" und "schlechte Leitung"
sind nicht dasselbe.

Unterschieden wird durch Nachfragen: Ein wirklich abgeschalteter Server
antwortet auch dann nicht, wenn man ihn einzeln und ohne Parallellast
fragt. Eine ueberlastete Leitung traegt dann sehr wohl.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import channels                                   # noqa: E402
from pluggytv.channels import (ChannelStore, STATUS_DEAD,       # noqa: E402
                               STATUS_OK)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


echt_probe = channels._probe
ordner = Path(tempfile.mkdtemp())
ANZAHL = 12


def liste(status: str = STATUS_OK) -> ChannelStore:
    datei = ordner / ("k%d.json" % liste.zaehler)
    liste.zaehler += 1
    datei.write_text(json.dumps({"channels": [
        {"name": "Sender %02d" % i,
         "url": "https://beispiel.invalid/s%d/master.m3u8" % i,
         "status": status}
        for i in range(ANZAHL)
    ]}, ensure_ascii=False), encoding="utf-8")
    return ChannelStore(datei)


liste.zaehler = 0


class Verlauf:
    """Ersatz fuer _probe, der nach Aufrufnummer antwortet.

    Die Reihenfolge ist immer dieselbe: erst der Pilot (bis zu fuenf,
    einzeln), dann der eigentliche Lauf (alle Sender), dann - nur wenn
    viele am Transport scheiterten - die Nachprobe (bis zu fuenf).
    """

    def __init__(self, pilot, lauf, nachprobe):
        self.pilot, self.lauf, self.nachprobe = pilot, lauf, nachprobe
        self.n = 0

    def __call__(self, url, geduldig=False):
        self.n += 1
        if self.n <= 5:
            return self.pilot
        if self.n <= 5 + ANZAHL:
            return self.lauf
        return self.nachprobe


GEHT = (STATUS_OK, "1920x1080", 50.0, "", True)
WEG = (STATUS_DEAD, "", 8000.0, "timed out", False)
VIERNULLVIER = (STATUS_DEAD, "", 120.0, "HTTP 404", True)


# ========================================================================
#  1. Der Pilot lehnt ab, wenn die Leitung nicht traegt
# ========================================================================
print("--- Die Leitung ist schon vorher weg ---")
store = liste()
channels._probe = Verlauf(WEG, WEG, WEG)
e = store.scan()
channels._probe = echt_probe

pruefe("der Prueflauf wird abgelehnt", bool(e.get("error")), repr(e))
pruefe("und nennt die Leitung als Grund", e.get("leitung") is True)
pruefe("die Meldung nennt die Zahlen", "0 von 5" in (e.get("error") or ""),
       repr(e.get("error")))
pruefe("KEIN Sender wurde angefasst",
       all(k.status == STATUS_OK for k in store.channels))
pruefe("und keiner traegt einen Fehlertext",
       not any(k.error for k in store.channels))


# ========================================================================
#  2. Traegt die Leitung, wird geschrieben
# ========================================================================
print()
print("--- Alles in Ordnung ---")
store = liste()
channels._probe = Verlauf(GEHT, GEHT, GEHT)
e = store.scan()
channels._probe = echt_probe

pruefe("der Lauf geht durch", not e.get("error"), repr(e))
pruefe("und meldet alle als erreichbar", e.get("ok") == ANZAHL,
       str(e.get("ok")))
pruefe("die Pruefzeit steht am Sender", all(k.checked for k in store.channels))


# ========================================================================
#  3. Die Leitung bricht mitten im Lauf ein
# ========================================================================
print()
print("--- Pilot gut, Lauf schlecht, Nachprobe gut ---")
store = liste()
channels._probe = Verlauf(GEHT, WEG, GEHT)      # einzeln befragt: antwortet
e = store.scan()
channels._probe = echt_probe

pruefe("das Ergebnis wird verworfen", bool(e.get("error")), repr(e))
pruefe("mit dem Hinweis auf die Leitung", e.get("leitung") is True)
pruefe("die Meldung nennt die Nachprobe",
       "einzeln befragt" in (e.get("error") or ""), repr(e.get("error")))
pruefe("KEIN Sender steht auf tot",
       all(k.status == STATUS_OK for k in store.channels))


# ========================================================================
#  4. Der Fall des Anwenders: der Anbieter ist wirklich weg
# ========================================================================
print()
print("--- Der Streamserver ist umgezogen oder offline ---")
store = liste()
channels._probe = Verlauf(GEHT, WEG, WEG)       # auch einzeln: nichts
e = store.scan()
channels._probe = echt_probe

pruefe("der Lauf wird NICHT gebremst", not e.get("error"), repr(e))
pruefe("die Sender stehen auf tot",
       all(k.status == STATUS_DEAD for k in store.channels),
       repr([k.status for k in store.channels][:4]))
pruefe("mit dem Grund, den die Messung ergab",
       all(k.error == "timed out" for k in store.channels))
pruefe("und der Lauf meldet sie als tot", e.get("dead") == ANZAHL,
       str(e.get("dead")))


# ========================================================================
#  5. Ein echtes Sendersterben mit klarem Urteil
# ========================================================================
print()
print("--- Der Anbieter antwortet, aber mit 404 ---")
store = liste()
channels._probe = Verlauf(GEHT, VIERNULLVIER, VIERNULLVIER)
e = store.scan()
channels._probe = echt_probe

pruefe("404 ist ein Urteil und keine Leitungsfrage", not e.get("error"),
       repr(e))
pruefe("die Sender stehen auf tot",
       all(k.status == STATUS_DEAD for k in store.channels))
pruefe("mit dem echten Grund",
       all(k.error == "HTTP 404" for k in store.channels))


# ========================================================================
#  6. Ein frisches Geraet darf pruefen
# ========================================================================
print()
print("--- Noch nie etwas geprueft ---")
store = liste(status="unknown")
channels._probe = Verlauf(WEG, WEG, WEG)
e = store.scan()
channels._probe = echt_probe

pruefe("der Pilot blockt nicht - es gibt nichts zu vergleichen",
       "bekannten Sendern" not in (e.get("error") or ""), repr(e))
pruefe("die Sender werden als tot geschrieben",
       all(k.status == STATUS_DEAD for k in store.channels),
       repr([k.status for k in store.channels][:4]))


# ========================================================================
#  7. Ein verworfener Lauf aendert auch den Umwegvermerk nicht
# ========================================================================
print()
print("--- Der Umwegvermerk ueberlebt einen verworfenen Lauf ---")
datei = ordner / "vermerk.json"
datei.write_text(json.dumps({"channels": [
    {"name": "A", "url": "https://beispiel.invalid/a.m3u8", "status": "ok"},
    {"name": "B", "url": "https://beispiel.invalid/b.m3u8", "status": "ok"},
    {"name": "labor14", "url": "https://beispiel.invalid/l.m3u8",
     "status": "ok", "resolve_first": True},
]}, ensure_ascii=False), encoding="utf-8")
store = ChannelStore(datei)

zaehler = {"n": 0}


def gut_dann_weg(url, geduldig=False):
    zaehler["n"] += 1
    if zaehler["n"] <= 3:          # Pilot: nur drei Sender vorhanden
        return GEHT
    if zaehler["n"] <= 6:          # der Lauf
        return WEG
    return GEHT                    # Nachprobe: antwortet doch


channels._probe = gut_dann_weg
e = store.scan()
channels._probe = echt_probe

pruefe("der Lauf wurde verworfen", bool(e.get("error")), repr(e))
pruefe("und labor14 hat seinen Vermerk behalten",
       store.find("labor14").resolve_first)


shutil.rmtree(ordner, ignore_errors=True)

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEine schlechte Leitung erklaert keinen Sender fuer tot - ein "
      "abgeschalteter Server schon." % chr(10))
