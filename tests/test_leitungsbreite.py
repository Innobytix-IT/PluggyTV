"""Die Breite des Prueflaufs richtet sich nach der Leitung.

    python tests/test_leitungsbreite.py

SCAN_WORKERS war bis zum 11.12.2026 eine feste Zahl. Eine feste Zahl
kann hier nicht stimmen - zweimal dieselbe Messung, derselbe Code,
dieselbe Box, nur eine andere Leitung:

    08.12. ueber DSL   12 Faeden  126 von 144 erreichbar
                        1 Faden   129 von 144
    10.12. ueber LTE   12 Faeden    6 von 24
                        4 Faeden   18 von 24
                        1 Faden    23 von 24

Ueber DSL kostete die Gleichzeitigkeit drei Sender, ueber die
Funkstrecke siebzehn von vierundzwanzig. Dort scheiterte danach jeder
Prueflauf an der Schwelle - dreimal hintereinander, und jedes Mal zu
Recht, aber eben auch jedes Mal ohne Ergebnis.

DIE ANFORDERUNG DES ANWENDERS: "mach es so das wir spaeter wenn DSL
wieder funktioniert nicht noch mal anfangen muessen."

Deshalb wird nichts eingestellt und nichts gemerkt. Der Pilot misst
ohnehin fuenf bekannte Sender einzeln, bevor irgendetwas geschrieben
wird; seine Antwortzeit entscheidet. Wer das Kabel wechselt, bekommt
beim naechsten Lauf von selbst die passende Breite.

Geprueft wird hier vor allem, dass nichts haengenbleibt: kein Wert von
gestern, keine Zahl, die jemand nachtragen muesste.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import channels                                   # noqa: E402
from pluggytv.channels import (BREITE_UNBEKANNT, ChannelStore,  # noqa: E402
                               LEITUNGSSTUFEN, SCAN_WORKERS,
                               STATUS_DEAD, STATUS_OK, STATUS_UNKNOWN)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


echt_probe = channels._probe
ordner = Path(tempfile.mkdtemp(prefix="breite-"))


def box(nummer: int, sender: int = 9, status: str = STATUS_OK) -> ChannelStore:
    ort = ordner / ("box%d" % nummer)
    ort.mkdir()
    (ort / "channels.json").write_text(json.dumps({"channels": [
        {"name": "Sender %02d" % i,
         "url": "https://beispiel.invalid/s%d/master.m3u8" % i,
         "status": status} for i in range(sender)]}), encoding="utf-8")
    return ChannelStore(ort / "channels.json")


# --- 1. Die Zuordnung an den gemessenen Punkten ------------------------
print("--- Antwortzeit wird zu Faeden ---")
s = box(1)
for zeit, erwartet, woher in [
        (0.47, SCAN_WORKERS, "gemessen ueber DSL am 08.12."),
        (0.99, SCAN_WORKERS, ""),
        (1.00, 4, "Grenze"),
        (2.50, 4, ""),
        (3.00, 1, "Grenze"),
        (12.5, 1, "gemessen ueber LTE am 10.12.")]:
    s._pilotzeit = zeit
    faeden, warum = s.breite()
    pruefe("%.2f s je Sender -> %d Faeden%s"
           % (zeit, erwartet, "  (%s)" % woher if woher else ""),
           faeden == erwartet, "%d, %s" % (faeden, warum))

s._pilotzeit = None
faeden, warum = s.breite()
pruefe("ungemessen -> vorsichtige %d" % BREITE_UNBEKANNT,
       faeden == BREITE_UNBEKANNT, str(faeden))
pruefe("und es steht dabei, warum", "ungemessen" in warum, warum)


# --- 2. Der Pilot misst wirklich ---------------------------------------
print()
print("--- Woher die Zahl kommt ---")


class Braucht:
    """Antwortet nach einer vorgegebenen Zeit."""

    def __init__(self, pilot: float, danach: float = 0.0):
        self.pilot, self.danach, self.n = pilot, danach, 0
        self.gleichzeitig = 0
        self.hoechstens = 0
        self._schloss = threading.Lock()

    def __call__(self, url, geduldig=False):
        with self._schloss:
            self.n += 1
            nummer = self.n
            self.gleichzeitig += 1
            self.hoechstens = max(self.hoechstens, self.gleichzeitig)
        time.sleep(self.pilot if nummer <= 5 else self.danach)
        with self._schloss:
            self.gleichzeitig -= 1
        return STATUS_OK, "1920x1080", 100, "", True


s2 = box(2)
# Die Abfragen muessen etwas dauern, sonst ueberlappen sie nie und der
# Zaehler fuer die Gleichzeitigkeit bliebe bei eins - auch wenn zwoelf
# Faeden bereitstehen.
stub = Braucht(pilot=0.05, danach=0.08)
channels._probe = stub
e2 = s2.scan()
channels._probe = echt_probe
pruefe("eine schnelle Leitung wird gemessen",
       s2._pilotzeit is not None and s2._pilotzeit < 1.0,
       repr(s2._pilotzeit))
pruefe("und ergibt die volle Breite", e2.get("workers") == SCAN_WORKERS,
       repr(e2))
pruefe("die auch wirklich benutzt wurde", stub.hoechstens > 1,
       "hoechstens %d gleichzeitig" % stub.hoechstens)
pruefe("das Ergebnis nennt die gemessene Zeit",
       "s je Sender" in (e2.get("line") or ""), repr(e2.get("line")))


# --- 3. Eine zaehe Leitung bekommt einen Faden -------------------------
print()
print("--- Eine zaehe Leitung ---")
s3 = box(3)
stub3 = Braucht(pilot=3.2)          # ueber der oberen Stufe
channels._probe = stub3
e3 = s3.scan()
channels._probe = echt_probe
pruefe("der Pilot misst die Zaehigkeit",
       s3._pilotzeit is not None and s3._pilotzeit >= 3.0, repr(s3._pilotzeit))
pruefe("der Lauf nimmt einen einzigen Faden", e3.get("workers") == 1,
       repr(e3))
pruefe("UND ES LIEF WIRKLICH NUR EINER", stub3.hoechstens == 1,
       "hoechstens %d gleichzeitig" % stub3.hoechstens)
pruefe("geschrieben wurde trotzdem", e3.get("ok") == 9, repr(e3))


# --- 4. Nichts bleibt von gestern haengen ------------------------------
print()
print("--- Jeder Lauf misst selbst ---")
# Der Anwender hat ausdruecklich darum gebeten, spaeter nicht noch
# einmal anfangen zu muessen. Also darf kein Wert ueberleben: wer das
# Kabel wechselt, bekommt beim naechsten Lauf die neue Breite.
s4 = box(4)
s4._pilotzeit = 12.5                      # als haetten wir gestern LTE gehabt
pruefe("vorher waere es ein Faden", s4.breite()[0] == 1)

channels._probe = Braucht(pilot=0.05)
e4 = s4.scan()
channels._probe = echt_probe
pruefe("nach einem Lauf an schneller Leitung sind es wieder %d"
       % SCAN_WORKERS, e4.get("workers") == SCAN_WORKERS, repr(e4))
pruefe("der alte Wert ist fort", s4._pilotzeit < 1.0, repr(s4._pilotzeit))

# Und umgekehrt: kann der Pilot nichts messen, bleibt kein alter Wert
# stehen, sondern es gilt wieder die vorsichtige Vorgabe.
s5 = box(5, status=STATUS_UNKNOWN)        # nichts gilt als erreichbar
s5._pilotzeit = 0.1
channels._probe = Braucht(pilot=0.05)
e5 = s5.scan()
channels._probe = echt_probe
pruefe("ohne bekannte Sender wird nicht gemessen", s5._pilotzeit is None,
       repr(s5._pilotzeit))
pruefe("und es gilt die vorsichtige Vorgabe",
       e5.get("workers") == BREITE_UNBEKANNT, repr(e5))


# --- 5. Fehlschlaege verfaelschen die Zeit nicht -----------------------
print()
print("--- Ein Fehlschlag ist keine Antwortzeit ---")


class EinerHaengt:
    """Vier antworten schnell, einer laeuft in den Zeitablauf."""

    def __init__(self):
        self.n = 0

    def __call__(self, url, geduldig=False):
        self.n += 1
        if self.n == 1:
            time.sleep(2.0)
            return STATUS_DEAD, "", 0, "timed out", False
        time.sleep(0.02)
        return STATUS_OK, "1920x1080", 100, "", True


s6 = box(6)
channels._probe = EinerHaengt()
e6 = s6.scan()
channels._probe = echt_probe
pruefe("die zwei Sekunden zaehlen nicht mit",
       s6._pilotzeit is not None and s6._pilotzeit < 1.0, repr(s6._pilotzeit))
pruefe("die Leitung gilt als schnell", e6.get("workers") == SCAN_WORKERS,
       repr(e6))

# --- 6. Auch ein kleiner Lauf kennt die Leitung ------------------------
print()
print("--- Nur die unbekannten pruefen ---")
# Der Pilot sucht sich Sender, die zuletzt liefen. Unter den
# unbekannten gibt es per Definition keinen - er muss also die ganze
# Liste sehen duerfen, sonst bekaeme gerade der kleine Lauf die
# vorsichtige Vorgabe statt der gemessenen Breite.
s7 = box(7, sender=9)
for k in s7.channels[:3]:
    k.status = STATUS_UNKNOWN
channels._probe = Braucht(pilot=0.05)
e7 = s7.scan(only_unknown=True)
channels._probe = echt_probe
pruefe("nur die drei unbekannten werden geprueft", e7.get("total") == 3,
       repr(e7))
pruefe("die Leitung wurde trotzdem gemessen", s7._pilotzeit is not None,
       repr(s7._pilotzeit))
pruefe("und die Breite richtig gewaehlt",
       e7.get("workers") == SCAN_WORKERS, repr(e7))

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDie Breite wird gemessen, nicht gesetzt - und bei jedem Lauf "
      "neu." % chr(10))
