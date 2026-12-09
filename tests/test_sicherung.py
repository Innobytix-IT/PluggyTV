"""Vor jedem gefaehrlichen Schritt eine Kopie.

    python tests/test_sicherung.py

Am 30.11.2026 hat ein Prueflauf ueber eine ueberlastete Mobilfunkbruecke
die Senderliste zerlegt:

    tot vorher: 11   ->   tot nachher: 172
    die Anzeige fiel von 157 auf 26 Zeilen

Zum Zurueckholen gab es nichts. Die neueste Sicherung stammte vom
24.10.2026, also von fuenf Wochen davor. Gerettet wurde die Liste von
Hand, Urteil fuer Urteil - acht Stichproben zeigten, dass die
angeblich toten Sender mit HTTP 200 antworteten.

Eine Kopie vorher kostet Millisekunden. Geprueft wird hier vor allem
eine Eigenschaft, und ohne sie waere das Ganze wertlos:

    DIE KOPIE ENTHAELT DEN STAND VON VORHER.

Eine Sicherung, die nach der Aenderung angelegt wird, sichert den
Schaden.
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


ordner = Path(tempfile.mkdtemp(prefix="sicherung-"))
echt_probe = channels._probe


def box(nummer: int, privat_dabei: bool = True) -> ChannelStore:
    ort = ordner / ("box%d" % nummer)
    ort.mkdir()
    (ort / "channels.json").write_text(json.dumps({"channels": [
        {"name": "Sender %02d" % i,
         "url": "https://beispiel.invalid/s%d/master.m3u8" % i,
         "status": STATUS_OK} for i in range(6)]}), encoding="utf-8")
    if privat_dabei:
        (ort / "privat.json").write_text(json.dumps({"channels": [
            {"name": "RTL ZWEI", "url": "https://privat.invalid/a.m3u8",
             "favourite": True, "privat": True},
            {"name": "BILD TV", "url": "https://privat.invalid/b.m3u8",
             "privat": True}]}), encoding="utf-8")
    return ChannelStore(ort / "channels.json")


def sicherungen(s: ChannelStore, stamm: str = "channels") -> list[Path]:
    return sorted(s._path.parent.glob("%s.backup-*.json" % stamm))


# --- 1. Was eine Sicherung ueberhaupt ist ------------------------------
print("--- Eine Kopie beider Listen ---")
s = box(1)
gemacht = s.sichern("probe")
pruefe("es entstehen zwei Dateien", len(gemacht) == 2, repr(gemacht))
pruefe("eine fuer die oeffentliche Liste",
       any(z.name.startswith("channels.backup-") for z in gemacht))
pruefe("eine fuer die private",
       any(z.name.startswith("privat.backup-") for z in gemacht))
pruefe("der Anlass steht im Namen",
       all("-probe-" in z.name for z in gemacht), repr([z.name for z in gemacht]))

inhalt = json.loads(gemacht[0].read_text(encoding="utf-8"))
pruefe("und sie ist wirklich lesbar", len(inhalt["channels"]) == 6,
       str(len(inhalt.get("channels", []))))

# Ohne private Liste darf nichts schiefgehen.
s = box(2, privat_dabei=False)
pruefe("ohne private Liste wird nur eine Datei angelegt",
       len(s.sichern("probe")) == 1)


# --- 2. Die entscheidende Eigenschaft ----------------------------------
print()
print("--- Der Prueflauf sichert VORHER ---")
s = box(3)
vorher = {k.name: k.status for k in s.channels if not k.privat}
pruefe("alle sechs stehen auf 'ok'",
       all(v == STATUS_OK for v in vorher.values()), repr(vorher))

# Ein Lauf, der alles fuer tot erklaert - genau der Schaden vom 30.11.
#
# Der Pilot muss dabei GELINGEN, sonst lehnt die Leitungspruefung den
# Lauf ab und es wird nichts geschrieben (die Schutzmassnahme vom
# 07.12.2026). Die ersten fuenf Aufrufe gehoeren ihm.
#
# Und der Grund muss ein URTEIL sein, kein Transportfehler: ein
# "timed out" wuerde einzeln nachgefragt und zurueckgenommen. "HTTP 404"
# steht nicht in TRANSPORTFEHLER und bleibt deshalb stehen - so entsteht
# genau der Schaden, gegen den die Sicherung gebaut ist.
class Lauf:
    def __init__(self):
        self.n = 0

    def __call__(self, url, geduldig=False):
        self.n += 1
        if self.n <= 5:
            return STATUS_OK, "", 10, "", True
        return STATUS_DEAD, "", 0, "HTTP 404", False


channels._probe = Lauf()
s.scan()
channels._probe = echt_probe

pruefe("nach dem Lauf stehen sie auf tot",
       all(k.status == STATUS_DEAD for k in s.channels if not k.privat))

kopien = [z for z in sicherungen(s) if "-prueflauf-" in z.name]
pruefe("eine Sicherung ist entstanden", len(kopien) == 1, repr(kopien))
gerettet = json.loads(kopien[0].read_text(encoding="utf-8"))["channels"]
pruefe("UND SIE ENTHAELT DEN STAND VON VORHER",
       all(k["status"] == STATUS_OK for k in gerettet),
       repr([k["status"] for k in gerettet]))
pruefe("mit allen sechs Sendern", len(gerettet) == 6, str(len(gerettet)))


# --- 3. Einlesen und Raeumen -------------------------------------------
print()
print("--- Einlesen ---")
s = box(4)
liste = ("#EXTM3U\n"
         '#EXTINF:-1 group-title="Privat",RTL ZWEI\n'
         "https://neu.invalid/rtl2/index.m3u8\n"
         '#EXTINF:-1 group-title="Privat",VOX\n'
         "https://neu.invalid/vox/index.m3u8\n")
e = s.import_m3u(liste, "Privat", privat=True, aktualisieren=True)
kopien = [z for z in sicherungen(s, "privat") if "-einlesen-" in z.name]
pruefe("das Einlesen sichert", len(kopien) == 1, repr(kopien))
alt = json.loads(kopien[0].read_text(encoding="utf-8"))["channels"]
pruefe("und zwar die ALTE Adresse",
       any(k["url"] == "https://privat.invalid/a.m3u8" for k in alt),
       repr([k["url"] for k in alt]))
pruefe("obwohl sie jetzt erneuert ist",
       s.find("RTL ZWEI").url == "https://neu.invalid/rtl2/index.m3u8")

print()
print("--- Raeumen ---")
s = box(5)
fort = s.privat_aufraeumen({"RTL ZWEI"})
pruefe("BILD TV faellt weg", fort == ["BILD TV"], repr(fort))
kopien = [z for z in sicherungen(s, "privat") if "-raeumen-" in z.name]
pruefe("und es wurde vorher gesichert", len(kopien) == 1, repr(kopien))
alt = json.loads(kopien[0].read_text(encoding="utf-8"))["channels"]
pruefe("BILD TV steht in der Kopie",
       any(k["name"] == "BILD TV" for k in alt), repr([k["name"] for k in alt]))

s = box(6)
s.privat_aufraeumen({"RTL ZWEI", "BILD TV"})
pruefe("wo nichts wegfaellt, wird nicht gesichert",
       not [z for z in sicherungen(s, "privat") if "-raeumen-" in z.name])


# --- 4. Der Ordner laeuft nicht voll -----------------------------------
print()
print("--- Es werden nicht beliebig viele aufbewahrt ---")
s = box(7)
for i in range(ChannelStore.SICHERUNGEN + 5):
    s.sichern("lauf%02d" % i)
alle = sicherungen(s)
pruefe("hoechstens %d Stueck" % ChannelStore.SICHERUNGEN,
       len(alle) <= ChannelStore.SICHERUNGEN, str(len(alle)))
pruefe("und es sind die juengsten",
       "lauf%02d" % (ChannelStore.SICHERUNGEN + 4) in alle[-1].name,
       alle[-1].name)
pruefe("die aelteste ist weg",
       not any("lauf00" in z.name for z in alle))
pruefe("die private Liste wird genauso gestutzt",
       len(sicherungen(s, "privat")) <= ChannelStore.SICHERUNGEN,
       str(len(sicherungen(s, "privat"))))


# --- 5. Eine misslungene Sicherung haelt nichts auf --------------------
print()
print("--- Wenn die Kopie nicht gelingt ---")
s = box(8)
echt_bytes = Path.write_bytes


def streikt(self, daten):
    raise OSError("kein Platz mehr")


Path.write_bytes = streikt
try:
    gemacht = s.sichern("streik")
    pruefe("es wird nichts behauptet", gemacht == [], repr(gemacht))
    channels._probe = lambda url, geduldig=False: (STATUS_OK, "", 10, "", True)
    ergebnis = s.scan()
    # Acht, nicht sechs: der Lauf prueft die oeffentliche UND die
    # private Liste. Worauf es ankommt, ist nicht die Zahl, sondern
    # dass ueberhaupt gelaufen und nichts fuer tot erklaert wurde.
    pruefe("UND DER PRUEFLAUF LAEUFT TROTZDEM",
           ergebnis.get("dead") == 0 and ergebnis.get("ok") == len(s.channels),
           repr(ergebnis))
finally:
    Path.write_bytes = echt_bytes
    channels._probe = echt_probe

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sWas gleich ueberschrieben wird, liegt vorher als Kopie daneben."
      % chr(10))
