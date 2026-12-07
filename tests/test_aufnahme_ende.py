"""Wann eine Aufnahme aufhoert - von selbst, auf Zuruf, oder weil nichts mehr kommt.

    python tests/test_aufnahme_ende.py

Am 22.10.2026 lief "Die Bruecke am Kwai" acht Stunden und 38 Minuten als
"laeuft" in der Liste. Aufgenommen waren 61 Minuten; danach hatte der Sender
aufgehoert zu liefern, ffmpeg wartete stumm weiter, und niemand merkte es.
Drei Dinge waren dafuer noetig, und jedes wird hier einzeln geprueft:

1. Eine laufende Sendung verlor beim Aufnehmen ihr ENDE. Die Oberflaeche
   verwarf Anfang und Ende gemeinsam, weil der Anfang vorbei war.
2. "-t" begrenzt die SPIELZEIT, nicht die Uhrzeit. Steht der Strom still,
   vergeht in der Aufnahme keine Zeit mehr - ein gesetztes Ende greift dann
   nie. Dagegen hilft nur die Uhr an der Wand.
3. Eine Datei, die nicht mehr waechst, ist eine tote Aufnahme. Das muss
   auffallen, solange man noch etwas davon hat.

Kein ffmpeg noetig: geprueft werden die Entscheidungen, nicht das Werkzeug.
"""

import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.recorder import (Auftrag, Recorder,            # noqa: E402
                               STATUS_LAEUFT, STILLSTAND_SEKUNDEN,
                               UEBERZIEHEN_SEKUNDEN)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


ordner = Path(tempfile.mkdtemp())
recorder = Recorder(ordner)
jetzt = datetime.now(timezone.utc)

# Ohne ffmpeg waere dieser Test rot, ohne dass am geprueften Verhalten
# etwas falsch ist: Recorder.verfuegbar() blockt dann ab, und sofort()
# nennt als Grund das fehlende Werkzeug statt "die Sendung ist vorbei" -
# also genau die Auskunft, die hier geprueft wird. Gestartet wird ffmpeg
# in diesen Faellen nicht; es genuegt, die Auskunft zu ersetzen. Ist
# ffmpeg da, bleibt alles wie gehabt.
#
# Aufgefallen am 07.12.2026, als nach der Neuinstallation des Laptops der
# Testsatz zum ersten Mal wieder dort lief: gruen auf der Box, rot hier.
from pluggytv import recorder as recorder_modul                 # noqa: E402

if not recorder_modul.ffmpeg_pfad():
    recorder_modul.ffmpeg_pfad = lambda: "ffmpeg"
    print("  [--]  ffmpeg fehlt - geprueft werden nur die Entscheidungen")


def laufend(name: str, datei: Path, ende: datetime | None) -> Auftrag:
    """Eine Aufnahme eintragen, die vorgeblich laeuft - ohne ffmpeg."""
    auftrag = Auftrag(id=name, channel="Testsender", title=name,
                      url="http://127.0.0.1:1/nichts.m3u8",
                      start=jetzt.isoformat(),
                      stop=ende.isoformat() if ende else "",
                      status=STATUS_LAEUFT, file=str(datei),
                      created=jetzt.isoformat())
    recorder._auftraege[auftrag.id] = auftrag
    return auftrag


# --- 1. Eine laufende Sendung behaelt ihr Ende ------------------------------
#
# Der Fall "Ende ohne Anfang": die Sendung hat schon begonnen, aufgenommen
# wird ab jetzt - aber bis zu IHREM Ende, nicht bis in die Nacht.
vorbei, meldung = recorder.sofort("Testsender", "http://127.0.0.1:1/nichts.m3u8",
                                  "schon vorbei",
                                  bis=jetzt - timedelta(minutes=1))
pruefe("eine Sendung, die schon vorbei ist, wird nicht aufgenommen",
       vorbei is None, repr(vorbei))
pruefe("und sie sagt auch, warum", "vorbei" in meldung.lower(), repr(meldung))

# --- 2. Das Ende nach der Uhr -----------------------------------------------
datei = ordner / "probe.mp4"
datei.write_bytes(b"x" * 1000)

frisch = laufend("nochzeit", datei,
                 jetzt + timedelta(seconds=UEBERZIEHEN_SEKUNDEN + 300))
pruefe("eine Aufnahme mit Zeit uebrig laeuft weiter",
       not recorder._ende_erreicht(frisch.id, frisch.stop, frisch.title, jetzt))

knapp = laufend("knapp", datei, jetzt - timedelta(seconds=1))
pruefe("kurz nach dem Ende laeuft sie noch - der Nachlauf gilt",
       not recorder._ende_erreicht(knapp.id, knapp.stop, knapp.title, jetzt))

ueberzogen = laufend("ueberzogen", datei,
                     jetzt - timedelta(seconds=UEBERZIEHEN_SEKUNDEN + 10))
pruefe("deutlich nach dem Ende wird sie beendet",
       recorder._ende_erreicht(ueberzogen.id, ueberzogen.stop,
                               ueberzogen.title, jetzt))

offen = laufend("offen", datei, None)
pruefe("eine freie Aufnahme endet NICHT von selbst",
       not recorder._ende_erreicht(offen.id, offen.stop, offen.title,
                                   jetzt + timedelta(days=1)))

# --- 3. Die Stillstandswache ------------------------------------------------
waechst = laufend("waechst", datei, None)
recorder._stillstand_pruefen(waechst.id, str(datei), waechst.title)
pruefe("beim ersten Hinsehen wird nur gemerkt, wie gross sie ist",
       recorder._wachstum[waechst.id][0] == 1000,
       repr(recorder._wachstum.get(waechst.id)))

datei.write_bytes(b"x" * 2000)
recorder._stillstand_pruefen(waechst.id, str(datei), waechst.title)
pruefe("eine wachsende Datei bleibt unbehelligt",
       not waechst.error and recorder._wachstum[waechst.id][0] == 2000,
       repr(waechst.error))

# Die Uhr zurueckdrehen statt zwei Minuten zu warten: gemessen wird mit
# time.monotonic(), und genau dieser Wert steht im Merker.
steht = laufend("steht", datei, None)
recorder._wachstum[steht.id] = (2000, time.monotonic() - STILLSTAND_SEKUNDEN - 1)
recorder._stillstand_pruefen(steht.id, str(datei), steht.title)
pruefe("eine Datei, die nicht mehr waechst, gilt als tot",
       "nichts mehr" in (steht.error or ""), repr(steht.error))

leer = ordner / "leer.mp4"
leer.write_bytes(b"")
nie = laufend("nie", leer, None)
recorder._wachstum[nie.id] = (0, time.monotonic() - STILLSTAND_SEKUNDEN - 1)
recorder._stillstand_pruefen(nie.id, str(leer), nie.title)
pruefe("und eine, die nie etwas bekam, sagt genau das",
       "nie Daten" in (nie.error or ""), repr(nie.error))

recorder.beenden()
shutil.rmtree(ordner, ignore_errors=True)

if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Eine Aufnahme hoert auf: am Sendungsende, auf Zuruf, oder wenn nichts mehr kommt.")
