"""Die Fremd-Apps im Auslieferzustand.

    python tests/test_apps_liste.py

Der Anwender hat am 21.12.2026 gesagt, Netflix, waipu.tv, Disney+ und
Prime Video sollen "genau so in der selben art wie joyn" eingebunden
sein. Genau das ist hier festgehalten - samt der Adressen, denn eine
falsche Adresse faellt erst auf dem Fernseher auf.

WARUM DIE NAMEN AUSGESCHRIEBEN DASTEHEN

Aus derselben Ueberlegung wie in test_fernbedienung_bestand.py: Ein
Sollbestand, den man aus dem Ist-Zustand ableitet, stimmt immer und
prueft nichts. Faellt ein Dienst versehentlich aus der Liste, soll das
hier auffallen und nicht beim Kunden.

Was hinzukommt, ist erlaubt und wird nur gemeldet. Was fehlt oder
umbenannt wird, ist ein Fehler.

Die config.json ist git-ignoriert und damit privat - der Auslieferzustand
steht allein in _standard_apps().
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.config import AppEntry, Config, _standard_apps   # noqa: E402

#: Was mindestens dabei sein muss, mit der Adresse, die am 21.12.2026
#: geprueft wurde. web.waipu.tv antwortete NICHT (000) - das ist die
#: naheliegende falsche Faehrte und steht deshalb als Gegenprobe unten.
SOLL = {
    "joyn":       ("Joyn",           "https://www.joyn.de/"),
    "ard":        ("ARD Mediathek",  "https://www.ardmediathek.de/"),
    "zdf":        ("ZDF Mediathek",  "https://www.zdf.de/"),
    "waipu":      ("waipu.tv",       "https://www.waipu.tv/"),
    "netflix":    ("Netflix",        "https://www.netflix.com/"),
    "disneyplus": ("Disney+",        "https://www.disneyplus.com/"),
    "primevideo": ("Prime Video",    "https://www.primevideo.com/"),
}

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


apps = _standard_apps()
nach_id = {a.id: a for a in apps}

print("--- Jeder bestellte Dienst ist da ---")
for kennung, (name, adresse) in SOLL.items():
    eintrag = nach_id.get(kennung)
    pruefe(f"{name} ist eingetragen", eintrag is not None,
           f"id '{kennung}' fehlt")
    if eintrag is None:
        continue
    pruefe(f"{name} heisst richtig", eintrag.name == name, eintrag.name)
    pruefe(f"{name} zeigt auf {adresse}", eintrag.url == adresse, eintrag.url)

zuviel = sorted(set(nach_id) - set(SOLL))
if zuviel:
    print(f"  [--]  zusaetzlich, erlaubt: {', '.join(zuviel)}")

print()
print("--- Die falsche Faehrte ---")
# Am 21.12.2026 gemessen: www.waipu.tv antwortet mit 200, web.waipu.tv
# gar nicht. Wer die Adresse "aufraeumt", bricht den Eintrag.
pruefe("waipu steht NICHT auf web.waipu.tv",
       all("web.waipu.tv" not in a.url for a in apps),
       next((a.url for a in apps if "web.waipu.tv" in a.url), ""))

print()
print("--- Was fuer jeden Eintrag gelten muss ---")
pruefe("keine Kennung doppelt", len(nach_id) == len(apps),
       f"{len(apps)} Eintraege, {len(nach_id)} Kennungen")
pruefe("keine Adresse doppelt",
       len({a.url for a in apps}) == len(apps),
       str(sorted(a.url for a in apps)))
for a in apps:
    pruefe(f"{a.id}: alle Felder gefuellt",
           bool(a.id and a.name and a.url and a.symbol), repr(a))
    pruefe(f"{a.id}: verschluesselte Adresse",
           a.url.startswith("https://"), a.url)
    pruefe(f"{a.id}: Adresse endet auf /",
           a.url.endswith("/"), a.url)

print()
print("--- Der Weg durch die config.json ---")
# Das ist der Teil, der wirklich laeuft: die Liste wird geschrieben,
# wieder gelesen, und muss unveraendert herauskommen. Ein Dienst, der das
# Speichern nicht uebersteht, waere nach dem ersten Neustart weg.
ordner = Path(tempfile.mkdtemp())
pfad = ordner / "config.json"
Config().save(pfad)
roh = json.loads(pfad.read_text(encoding="utf-8"))
pruefe("die Apps stehen in der Datei", "apps" in roh, str(sorted(roh))[:120])
geschrieben = roh.get("apps", {}).get("entries", [])
pruefe("und zwar alle sieben", len(geschrieben) == len(apps),
       f"{len(geschrieben)} statt {len(apps)}")

zurueck = Config.load(pfad)
zurueck_ids = [e.id for e in zurueck.apps.entries]
pruefe("nach dem Lesen in derselben Reihenfolge",
       zurueck_ids == [a.id for a in apps], str(zurueck_ids))
for kennung in SOLL:
    e = next((x for x in zurueck.apps.entries if x.id == kennung), None)
    pruefe(f"{kennung} uebersteht den Weg",
           e is not None and e.url == SOLL[kennung][1],
           e.url if e else "weg")
pruefe("gelesene Eintraege sind AppEntry, keine Woerterbuecher",
       all(isinstance(e, AppEntry) for e in zurueck.apps.entries),
       str({type(e).__name__ for e in zurueck.apps.entries}))

for p in (pfad,):
    p.unlink(missing_ok=True)
ordner.rmdir()

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Alle bestellten Dienste sind eingetragen und ueberstehen das Speichern.")
