"""Reihenfolge der Favoriten.

    python tests/test_favoriten.py

Ein zuletzt gemerkter Sender gehoert ans Ende der Favoritenliste - dorthin,
wo man ihn sucht, weil man ihn gerade selbst hinzugefuegt hat. Vorher
richtete sich die Reihenfolge nach der Senderliste, und ein neuer Favorit
tauchte irgendwo in der Mitte auf.

Solche Regeln gehen leise kaputt: die Liste sieht immer plausibel aus, nur
eben falsch sortiert, und es faellt erst auf, wenn jemand einen Sender
sucht, den er gerade selbst gemerkt hat. Deshalb steht sie hier fest.

Gearbeitet wird auf einer Kopie der echten Senderliste - die Favoriten des
Anwenders werden dabei nicht angefasst. Ohne pytest, damit es ueberall
laeuft, wo Python laeuft.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.channels import ChannelStore          # noqa: E402

fehler: list[str] = []


def favoriten(store: ChannelStore) -> list[str]:
    for gruppe in store.as_dict()["groups"]:
        if gruppe["name"] == "Favoriten":
            return [k["name"] for k in gruppe["channels"]]
    return []


def pruefe(name: str, ist, soll) -> None:
    if ist == soll:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}: {ist!r}, erwartet {soll!r}")


quelle = WURZEL / "channels.json"
if not quelle.exists():
    quelle = WURZEL / "pluggytv" / "data" / "channels.json"

ziel = Path(tempfile.mkdtemp()) / "channels.json"
shutil.copy(quelle, ziel)
store = ChannelStore(ziel)

# Zwei Sender, die noch keine Favoriten sind - egal welche.
frei = [k.name for k in store.channels if not k.favourite][:2]
if len(frei) < 2:
    print("Zu wenige Sender in der Liste - uebersprungen.")
    raise SystemExit(0)
erster, zweiter = frei

vorher = favoriten(store)
print(f"Vorher: {vorher}\n")

store.set_flag(erster, "favourite", True)
pruefe(f"{erster} haengt sich hinten an", favoriten(store)[-1], erster)

time.sleep(0.01)
store.set_flag(zweiter, "favourite", True)
pruefe(f"{zweiter} kommt dahinter", favoriten(store)[-2:], [erster, zweiter])

# Wer zweimal auf denselben Favoriten tippt, soll ihn nicht verschieben.
stand = favoriten(store)
store.set_flag(erster, "favourite", True)
pruefe("nochmals merken aendert nichts", favoriten(store), stand)

# Aufheben und neu merken schiebt dagegen ans Ende - das ist so gemeint.
store.set_flag(erster, "favourite", False)
time.sleep(0.01)
store.set_flag(erster, "favourite", True)
pruefe("aufheben und neu merken schiebt ans Ende",
       favoriten(store)[-1], erster)

# Die vorhandenen Favoriten stammen aus der Zeit vor dem Zeitstempel. Sie
# duerfen sich nicht umsortieren, nur weil neue dazugekommen sind.
pruefe("alte Favoriten bleiben unveraendert vorn",
       favoriten(store)[:len(vorher)], vorher)

# Und der Zeitpunkt muss die Datei ueberleben, sonst waere die Reihenfolge
# nach dem naechsten Start wieder dahin.
erwartet = favoriten(store)
pruefe("Reihenfolge ueberlebt das Neuladen",
       favoriten(ChannelStore(ziel)), erwartet)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Zuletzt gemerkte Favoriten stehen unten.")
