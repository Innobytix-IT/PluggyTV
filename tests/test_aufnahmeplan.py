"""Wann eine vorgemerkte Aufnahme anlaeuft - und wann eben nicht.

    python tests/test_aufnahmeplan.py

Eine vorgemerkte Aufnahme endet von selbst: beim Start rechnet PluggyTV aus,
wie lange noch aufzunehmen ist, und gibt ffmpeg ein "-t" mit. Das gilt aber
nur, solange die Sendung ueberhaupt noch laeuft.

War der Rechner zur Sendezeit aus, sieht die Wache erst hin, wenn alles
vorbei ist. Ohne Pruefung kam dann der Mindestwert zum Zug - fuenf Sekunden
vom gerade laufenden Programm, eingetragen als "fertig". Eine verpasste
Sendung als erledigt zu melden ist schlimmer, als sie zu verpassen: man
merkt es erst beim Ansehen, und dann ist die Sendung endgueltig weg.

Gearbeitet wird in einem eigenen Ordner; die Aufnahmen des Anwenders werden
nicht angefasst. Ohne pytest, damit es ueberall laeuft, wo Python laeuft.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.recorder import (Auftrag, Recorder,          # noqa: E402
                             STATUS_ABGEBROCHEN, STATUS_GEPLANT)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


ordner = Path(tempfile.mkdtemp())
recorder = Recorder(ordner)
jetzt = datetime.now(timezone.utc)


def vormerken(name: str, von: datetime, bis: datetime) -> Auftrag:
    # Eine Adresse, an der nichts horcht: der Versuch scheitert sofort. Was
    # der Strom liefert, ist hier ohne Belang - gefragt ist allein, ob
    # PluggyTV die Aufnahme ueberhaupt anfasst.
    auftrag = Auftrag(id=name, channel="Testsender", title=name,
                      url="http://127.0.0.1:1/nichts.m3u8",
                      start=von.isoformat(), stop=bis.isoformat(),
                      status=STATUS_GEPLANT, created=jetzt.isoformat())
    recorder._auftraege[auftrag.id] = auftrag
    return auftrag


# 1. Die Sendung ist laengst vorbei - der Rechner war aus.
vorbei = vormerken("vorbei", jetzt - timedelta(hours=3), jetzt - timedelta(hours=2))
recorder._anwerfen(vorbei)
pruefe("verpasste Sendung wird nicht aufgenommen",
       vorbei.status == STATUS_ABGEBROCHEN, vorbei.status)
pruefe("und sie sagt auch, warum", "vorbei" in (vorbei.error or ""),
       repr(vorbei.error))
pruefe("es entsteht keine Datei", not list(ordner.glob("*.mp4")),
       f"{len(list(ordner.glob('*.mp4')))} Dateien")

# 2. Die Sendung laeuft noch - da muss PluggyTV loslegen, auch wenn der
#    Anfang schon verpasst ist.
laeuft = vormerken("laeuft-noch", jetzt - timedelta(minutes=5),
                   jetzt + timedelta(minutes=30))
recorder._anwerfen(laeuft)
time.sleep(2)
pruefe("laufende Sendung wird angefasst",
       not (laeuft.status == STATUS_ABGEBROCHEN
            and "vorbei" in (laeuft.error or "")),
       f"{laeuft.status} / {laeuft.error}")

recorder.beenden()
time.sleep(0.5)
shutil.rmtree(ordner, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Vorgemerkte Aufnahmen laufen an, wenn es sich lohnt - und sonst nicht.")
