"""Der Prueflauf beurteilt nur, was er auch messen kann.

    python tests/test_prueflauf_auswahl.py

Am 10.12.2026 lief zum ersten Mal ein vollstaendiger Prueflauf mit der
Einzelnachfrage. Das Ergebnis:

    69 Sender scheiterten am Transport, einzeln befragt antworten 11
    Prueflauf: 142 von 211 erreichbar in 239.0s

Neunundvierzig dieser 69 waren Antennen- und Kabelsender. Die tragen
"/dvb/..." als Adresse - darauf laesst sich keine Anfrage stellen,
_probe scheitert mit ValueError, und "ValueError" steht in
TRANSPORTFEHLER. Sie galten damit als "am Transport gescheitert",
obwohl nie etwas uebertragen werden sollte.

DAS KOSTETE DOPPELT.

Erstens frassen sie die Nachfrage auf. Die ist auf 25 gedeckelt; fuer
die uebrigen 44 blieb nichts uebrig. Acht private Sender standen
danach auf "tot" mit "timed out" - dieselben acht, die zwanzig Minuten
vorher gemessen mit HTTP 200 geantwortet hatten.

Zweitens verloren die 49 ihren Vermerk. Sie trugen OHNE_TUNER, und nur
daran erkennt dvb_einblenden() sie wieder, wenn ein Empfangsteil
angesteckt wird. Nach dem Lauf stand dort "ValueError". Ein spaeter
angesteckter Tuner haette sie nicht zurueckgebracht - und niemand
haette gewusst, warum.

Ein Urteil, das ohne Messung feststeht, ist keines. Also wird gar
nicht erst gefragt.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import channels                                   # noqa: E402
from pluggytv.channels import (ChannelStore, STATUS_DEAD,       # noqa: E402
                               STATUS_OK, STATUS_UNKNOWN)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


echt_probe = channels._probe
ordner = Path(tempfile.mkdtemp(prefix="auswahl-"))


def box(nummer: int, netzsender: int = 4) -> ChannelStore:
    """Netzsender und drei Antennensender, wie auf der Box."""
    ort = ordner / ("box%d" % nummer)
    ort.mkdir()
    netz = [{"name": "Netz %d" % i,
             "url": "https://beispiel.invalid/s%d/master.m3u8" % i,
             "status": STATUS_OK} for i in range(netzsender)]
    antenne = [{"name": "Antenne %d" % i, "url": "/dvb/t/%d" % i,
                "status": STATUS_UNKNOWN, "hidden": True,
                "error": ChannelStore.OHNE_TUNER} for i in range(3)]
    (ort / "channels.json").write_text(
        json.dumps({"channels": netz + antenne}), encoding="utf-8")
    return ChannelStore(ort / "channels.json")


class Merkt:
    """Antwortet immer gut und merkt sich, wonach gefragt wurde."""

    def __init__(self):
        self.gefragt: list[str] = []

    def __call__(self, url, geduldig=False):
        self.gefragt.append(url)
        return STATUS_OK, "1920x1080", 120, "", True


# --- 1. Antennensender werden nicht gefragt ----------------------------
print("--- Was keine Netzadresse hat, wird nicht gefragt ---")
s = box(1)
stub = Merkt()
channels._probe = stub
ergebnis = s.scan()
channels._probe = echt_probe

pruefe("kein /dvb/ in den Anfragen",
       not [u for u in stub.gefragt if u.startswith("/dvb/")],
       repr([u for u in stub.gefragt if u.startswith("/dvb/")]))
pruefe("die vier Netzsender wurden gefragt",
       len({u for u in stub.gefragt if u.startswith("https://")}) == 4,
       repr(sorted(set(stub.gefragt))))
pruefe("und der Lauf zaehlt nur diese vier",
       ergebnis.get("total") == 4, repr(ergebnis))
pruefe("alle vier gelten als erreichbar", ergebnis.get("ok") == 4,
       repr(ergebnis))


# --- 2. Ihr Vermerk bleibt unangetastet --------------------------------
print()
print("--- Der Vermerk OHNE_TUNER ueberlebt ---")
antennen = [k for k in s.channels if k.url.startswith("/dvb/")]
pruefe("es gibt sie noch", len(antennen) == 3, str(len(antennen)))
pruefe("ihr Status ist unveraendert",
       all(k.status == STATUS_UNKNOWN for k in antennen),
       repr([k.status for k in antennen]))
pruefe("UND IHR VERMERK AUCH",
       all(k.error == ChannelStore.OHNE_TUNER for k in antennen),
       repr([k.error for k in antennen]))
pruefe("damit holt dvb_einblenden sie zurueck",
       s.dvb_einblenden() == 3, "nicht alle drei")


# --- 3. Sie zaehlen auch nicht gegen die Schwelle ----------------------
print()
print("--- Sie verfaelschen das Urteil ueber den Lauf nicht ---")
# Acht Netzsender, drei davon scheitern am Transport: 37 Prozent, die
# Schwelle von 50 greift nicht. Wuerden die drei Antennensender
# mitzaehlen, waeren es sechs von elf - also 54 Prozent, und der Lauf
# wuerde verworfen, obwohl fuenf von acht messbaren Sendern einwandfrei
# antworten.
#
# Die drei Ausfaelle liegen bewusst am Ende: der Pilot nimmt die ersten
# fuenf bekannten Sender, und er soll gelingen.
s2 = box(2, netzsender=8)


class DreiFallenAus:
    def __call__(self, url, geduldig=False):
        if url.endswith(("s5/master.m3u8", "s6/master.m3u8",
                         "s7/master.m3u8")):
            return STATUS_DEAD, "", 0, "timed out", False
        return STATUS_OK, "1920x1080", 120, "", True


channels._probe = DreiFallenAus()
e2 = s2.scan()
channels._probe = echt_probe
pruefe("der Lauf wird nicht verworfen", "error" not in e2, repr(e2))
pruefe("fuenf erreichbar, drei tot",
       e2.get("ok") == 5 and e2.get("dead") == 3, repr(e2))
pruefe("und nur die acht Netzsender zaehlten",
       e2.get("total") == 8, repr(e2))
pruefe("die Antennensender bleiben unberuehrt",
       all(k.error == ChannelStore.OHNE_TUNER
           for k in s2.channels if k.url.startswith("/dvb/")))


# --- 4. "fertig" heisst fertig -----------------------------------------
print()
print("--- Der Merker steht, bis geschrieben ist ---")
# Frueher wurde er gleich nach dem parallelen Teil zurueckgesetzt, und
# die Oberflaeche meldete "fertig", waehrend die Einzelnachfrage, die
# Sicherung und das Schreiben noch kamen - am 10.12.2026 achtzig
# Sekunden lang. Ich habe deshalb das Ergebnis eines Laufs gesucht, den
# ich fuer beendet hielt.
s3 = box(3)
stand: list[bool] = []


class Spaeht:
    """Sieht beim letzten Sender nach, was der Merker sagt."""

    def __init__(self, laden: ChannelStore):
        self.laden, self.n = laden, 0

    def __call__(self, url, geduldig=False):
        self.n += 1
        stand.append(self.laden.scan_status()["running"])
        return STATUS_OK, "", 10, "", True


channels._probe = Spaeht(s3)
s3.scan()
channels._probe = echt_probe
# Die ersten Messpunkte stammen vom PILOTEN, der vor dem eigentlichen
# Lauf misst - dort steht der Merker zu Recht noch auf "nicht laeuft".
# Entscheidend sind die letzten: die gehoeren zum Lauf selbst.
pruefe("waehrend des Laufs meldet er 'laeuft'",
       stand[-4:] == [True, True, True, True], repr(stand))
pruefe("waehrend des Piloten noch nicht", stand[0] is False, repr(stand))
pruefe("danach nicht mehr", s3.scan_status()["running"] is False)
pruefe("und der Fortschritt steht auf fertig",
       s3.scan_status()["done"] == s3.scan_status()["total"],
       repr(s3.scan_status()))

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sGefragt wird nur, wer antworten kann - der Rest wird nicht "
      "verurteilt." % chr(10))
