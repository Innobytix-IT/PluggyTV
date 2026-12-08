"""Eine erneuerte Senderliste vom Datentraeger darf nichts kosten.

    python tests/test_stickimport.py

Am 08.12.2026 wollte der Anwender die frisch erzeugte Liste auf einen
Stick ziehen und an die Box stecken. Vorher am ECHTEN Stand der Box
gemessen, was die beiden Knoepfe getan haetten:

    vorher                17 private Sender, 14 Favoriten, BILD TV dabei

    "Ergaenzen"           17 uebersprungen, 1 neu
                          -> keine einzige Adresse erneuert
    "Ersetzen"            17 entfernt, 17 neu
                          -> 14 Favoriten verloren, BILD TV weg

Der eine Knopf tat nichts, der andere zu viel. Beides zusammen war
genau der Zweck des Datentraegers: dieselben Sender, neue Adressen.

Dazu zwei Fallen, die erst die Messung zeigte:

  * "Bibel TV" steht in der OEFFENTLICHEN Liste. find() sucht ueber
    alles, der private Eintrag wurde deshalb uebersprungen - ohne dass
    irgendwo stand, warum. Uebersprungen soll er bleiben; der offizielle
    Sender wird von keiner eingelegten Datei verdraengt. Aber er wird
    gezaehlt und gemeldet.

  * Die Liste enthielt noch die "rewind-600"-Adressen mit zehn Minuten
    Versatz, die Box lief schon auf "index" am Live-Rand. Seit das
    Einlesen Adressen erneuert, haette dieser Stick 16 Sender
    stillschweigend zurueckgesetzt. Deshalb sagt die Vorschau vorher,
    was sich aendern wuerde.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.channels import (ChannelStore, STATUS_DEAD,       # noqa: E402
                               STATUS_OK, STATUS_UNKNOWN)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


ordner = Path(tempfile.mkdtemp(prefix="stickimport-"))
OEFFENTLICH = [
    {"name": "ARD", "url": "https://ard.invalid/master.m3u8"},
    {"name": "Bibel TV", "url": "https://bibeltv.invalid/playlist.m3u8"},
]
PRIVAT = [
    {"name": "RTL", "url": "https://alt.invalid/RTL0/rewind-600.m3u8",
     "favourite": True, "favourite_since": "2026-10-24T23:22:00",
     "group": "Privat", "epg_id": "rtl.de", "order": 10001,
     "status": STATUS_DEAD, "error": "Nicht erreichbar",
     "checked": "2026-12-07T14:58:00", "resolve_first": True,
     "latency_ms": 940, "resolution": "1024x576", "privat": True},
    {"name": "VOX", "url": "https://alt.invalid/VOX0/index.m3u8",
     "favourite": True, "group": "Privat", "order": 10002,
     "status": STATUS_OK, "privat": True},
    {"name": "BILD TV", "url": "https://bild.invalid/live",
     "group": "Privat", "order": 10003, "status": STATUS_OK,
     "privat": True},
]


def laden() -> ChannelStore:
    """Eine Box mit zwei oeffentlichen und drei privaten Sendern."""
    laden.zaehler += 1
    ort = ordner / ("box%d" % laden.zaehler)
    ort.mkdir()
    (ort / "channels.json").write_text(
        json.dumps({"channels": OEFFENTLICH}), encoding="utf-8")
    (ort / "privat.json").write_text(
        json.dumps({"channels": PRIVAT}), encoding="utf-8")
    return ChannelStore(ort / "channels.json")


laden.zaehler = 0


def m3u(*paare: tuple[str, str]) -> str:
    zeilen = ["#EXTM3U"]
    for name, url in paare:
        zeilen.append('#EXTINF:-1 group-title="Privat",%s' % name)
        zeilen.append(url)
    return "\n".join(zeilen) + "\n"


NEUE_LISTE = m3u(
    ("RTL", "https://neu.invalid/RTL0/index.m3u8"),
    ("VOX", "https://alt.invalid/VOX0/index.m3u8"),
    ("Bibel TV", "https://fremd.invalid/bibel/index.m3u8"),
    ("Tele 5", "https://neu.invalid/tele5X/index.m3u8"),
)


# --- 1. Der Fall vom 08.12.2026 -----------------------------------------
print("--- Dieselben Sender, neue Adressen ---")
s = laden()
# Die Reihenfolge vergibt _privat_laden beim Laden neu (10000 + Position);
# was in privat.json steht, zaehlt dafuer nicht. Geprueft wird deshalb,
# dass das Einlesen sie nicht ANTASTET - nicht ein bestimmter Wert.
ordnung_vorher = {k.name: k.order for k in s.channels}
e = s.import_m3u(NEUE_LISTE, "Privat", privat=True, aktualisieren=True)

pruefe("RTL bekommt die neue Adresse",
       s.find("RTL").url == "https://neu.invalid/RTL0/index.m3u8",
       s.find("RTL").url)
pruefe("als erneuert gezaehlt", e["updated"] == 1, repr(e["updated"]))
pruefe("und namentlich genannt", e["updated_names"] == ["RTL"],
       repr(e["updated_names"]))
pruefe("VOX hat dieselbe Adresse: unveraendert",
       e["unchanged"] == 1, repr(e["unchanged"]))
pruefe("Tele 5 kommt neu dazu", e["added"] == 1 and
       e["added_names"] == ["Tele 5"], repr(e["added_names"]))
pruefe("Bibel TV steht in der anderen Liste", e["foreign"] == 1,
       repr(e["foreign"]))

print()
print("--- Was der Anwender eingestellt hat, bleibt stehen ---")
rtl = s.find("RTL")
pruefe("Favorit bleibt Favorit", rtl.favourite is True)
pruefe("auch der Zeitpunkt dazu",
       rtl.favourite_since == "2026-10-24T23:22:00", rtl.favourite_since)
pruefe("die von Hand gesetzte EPG-Kennung", rtl.epg_id == "rtl.de", rtl.epg_id)
pruefe("die Reihenfolge", rtl.order == ordnung_vorher["RTL"],
       "%s statt %s" % (rtl.order, ordnung_vorher["RTL"]))
pruefe("die der anderen auch",
       all(k.order == ordnung_vorher[k.name]
           for k in s.channels if k.name in ordnung_vorher))
pruefe("die Gruppe", rtl.group == "Privat", rtl.group)
pruefe("der Merker 'privat'", rtl.privat is True)

print()
print("--- Das Prueflaufergebnis gehoerte zur ALTEN Adresse ---")
pruefe("kein 'tot' mehr", rtl.status == STATUS_UNKNOWN, rtl.status)
pruefe("kein Fehlertext", rtl.error == "", repr(rtl.error))
pruefe("kein Prueflaufzeitpunkt", rtl.checked == "", repr(rtl.checked))
pruefe("keine Aufloesung", rtl.resolution == "", repr(rtl.resolution))
pruefe("keine Antwortzeit", rtl.latency_ms == 0, str(rtl.latency_ms))
pruefe("auch der Umwegvermerk ist zurueckgenommen",
       rtl.resolve_first is False)
pruefe("VOX behaelt sein 'ok', es wurde nichts getauscht",
       s.find("VOX").status == STATUS_OK, s.find("VOX").status)

print()
print("--- Die oeffentliche Liste wird nicht angefasst ---")
pruefe("Bibel TV behaelt seine Adresse",
       s.find("Bibel TV").url == "https://bibeltv.invalid/playlist.m3u8",
       s.find("Bibel TV").url)
pruefe("und bleibt oeffentlich", s.find("Bibel TV").privat is False)
pruefe("kein zweites Bibel TV",
       sum(1 for k in s.channels if k.key == "bibel tv") == 1)


# --- 2. Ohne das Kennzeichen bleibt alles wie vorher --------------------
print()
print("--- aktualisieren=False: das alte Verhalten ---")
s2 = laden()
e2 = s2.import_m3u(NEUE_LISTE, "Privat", privat=True)
pruefe("RTL behaelt die alte Adresse",
       s2.find("RTL").url == "https://alt.invalid/RTL0/rewind-600.m3u8",
       s2.find("RTL").url)
pruefe("nichts erneuert", e2["updated"] == 0, repr(e2["updated"]))
pruefe("3 uebersprungen, 1 neu",
       e2["skipped"] == 3 and e2["added"] == 1,
       "skipped=%s added=%s" % (e2["skipped"], e2["added"]))
pruefe("RTL behaelt auch sein 'tot'", s2.find("RTL").status == STATUS_DEAD)


# --- 3. Ersetzen raeumt, ohne die Arbeit mitzunehmen -------------------
print()
print("--- 'Ersetzen': weg muss nur, was nicht mehr auf dem Stick steht ---")
s3 = laden()
e3 = s3.import_m3u(NEUE_LISTE, "Privat", privat=True, aktualisieren=True)
fort = s3.privat_aufraeumen(set(e3["names"]))
pruefe("BILD TV fehlt in der neuen Liste und geht", fort == ["BILD TV"],
       repr(fort))
pruefe("RTL ist noch da", s3.find("RTL") is not None)
pruefe("und immer noch Favorit", s3.find("RTL").favourite is True)
pruefe("VOX ist noch da", s3.find("VOX") is not None)
pruefe("Tele 5 ist dazugekommen", s3.find("Tele 5") is not None)
pruefe("die oeffentlichen Sender bleiben unberuehrt",
       s3.find("ARD") is not None and s3.find("Bibel TV") is not None)
pruefe("genau zwei oeffentliche Eintraege",
       sum(1 for k in s3.channels if not k.privat) == 2)

print()
print("--- Geraeumt wird nur, was gemeint ist ---")
s4 = laden()
leer = s4.privat_aufraeumen(set())
pruefe("eine leere Menge raeumt alle privaten", len(leer) == 3, repr(leer))
pruefe("die oeffentlichen bleiben",
       sum(1 for k in s4.channels if not k.privat) == 2)
pruefe("und nur sie sind uebrig", not any(k.privat for k in s4.channels))


# --- 4. Die Vorschau sagt es VORHER und aendert nichts -----------------
print()
print("--- Vorschau: was wuerde passieren? ---")
s5 = laden()
vorher = [(k.name, k.url, k.status) for k in s5.channels]
from pluggytv.channels import parse_m3u                         # noqa: E402
v = s5.privat_vergleich(parse_m3u(NEUE_LISTE, "Privat"))
pruefe("1 Adresse aendert sich", v["changed"] == 1, repr(v["changed"]))
pruefe("und es steht dabei, welche", v["changed_names"] == ["RTL"],
       repr(v["changed_names"]))
pruefe("1 Sender kaeme neu", v["new"] == 1 and v["new_names"] == ["Tele 5"],
       repr(v["new_names"]))
pruefe("1 bleibt unveraendert", v["same"] == 1, repr(v["same"]))
pruefe("1 steht in der anderen Liste", v["foreign"] == 1, repr(v["foreign"]))
pruefe("bei Ersetzen fiele BILD TV weg",
       v["gone"] == 1 and v["gone_names"] == ["BILD TV"], repr(v["gone_names"]))
pruefe("DIE VORSCHAU HAT NICHTS GEAENDERT",
       [(k.name, k.url, k.status) for k in s5.channels] == vorher)

print()
print("--- Der Rueckschritt, den die Vorschau sichtbar macht ---")
# Genau der Stand vom 08.12.: die Box am Live-Rand, der Stick zehn
# Minuten dahinter. Die Namen sind richtig, die Adressen schlechter.
s6 = laden()
s6.find("RTL").url = "https://neu.invalid/RTL0/index.m3u8"
v6 = s6.privat_vergleich(parse_m3u(m3u(
    ("RTL", "https://neu.invalid/RTL0/rewind-600.m3u8")), "Privat"))
pruefe("der Rueckschritt wird als Aenderung gemeldet",
       v6["changed"] == 1 and v6["changed_names"] == ["RTL"], repr(v6))
pruefe("und dass zwei Sender wegfielen",
       v6["gone"] == 2 and sorted(v6["gone_names"]) == ["BILD TV", "VOX"],
       repr(v6["gone_names"]))

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEine erneuerte Liste erneuert Adressen - und kostet keine "
      "Favoriten." % chr(10))
