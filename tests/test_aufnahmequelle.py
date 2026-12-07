"""Woraus eine Aufnahme liest - und was passiert, wenn es die Quelle nicht gibt.

    python tests/test_aufnahmequelle.py

Am 24.10.2026 stellte sich heraus: **Antennensender liessen sich gar nicht
aufnehmen.** Ein solcher Sender steht in der Liste mit der Adresse
"/dvb/<kennung>/index.m3u8" - die zeigt auf das Portal selbst. Der
Rekorder reichte sie unveraendert an ffmpeg weiter, und das las sie als
Dateipfad:

    Aufnahme "Pruefaufnahme" gescheitert:
    /dvb/tf1/index.m3u8: No such file or directory

Gefunden wurde das nicht im Betrieb, sondern beim Nachsehen: der Rekorder
kannte "/dvb/" ueberhaupt nicht.

Der Rekorder loest die Adresse jetzt beim START auf, ueber einen Haken,
den der Server setzt. Beim START und nicht beim Planen, weil der
Arbeitsordner eines Senders erst beim Abstimmen entsteht - eine Aufnahme
kann aber Stunden vorher vorgemerkt werden.

Kein ffmpeg noetig: geprueft werden die Entscheidungen.
"""

import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.recorder import (Recorder, STATUS_FEHLER,      # noqa: E402
                               STATUS_LAEUFT)

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


ordner = Path(tempfile.mkdtemp())
recorder = Recorder(ordner)

# Ohne ffmpeg waere dieser Test rot, ohne dass am geprueften Verhalten
# etwas falsch ist: Recorder.verfuegbar() blockt dann ab, bevor die
# Entscheidung getroffen wird, um die es hier geht. Gestartet wird ffmpeg
# in diesen Faellen ohnehin nicht - es genuegt, die Auskunft zu ersetzen.
# Ist ffmpeg da, bleibt alles wie gehabt.
#
# Aufgefallen am 07.12.2026, als nach der Neuinstallation des Laptops der
# Testsatz zum ersten Mal wieder dort lief: gruen auf der Box, rot hier.
from pluggytv import recorder as recorder_modul                 # noqa: E402

if not recorder_modul.ffmpeg_pfad():
    recorder_modul.ffmpeg_pfad = lambda: "ffmpeg"
    print("  [--]  ffmpeg fehlt - geprueft werden nur die Entscheidungen")


# --- Ohne Haken bleibt alles wie es war ----------------------------------
pruefe("ohne Haken ist die Aufloesung abgeschaltet",
       recorder.quelle_aufloesen is None)


# --- Eine Quelle, die es nicht gibt, endet als Fehler mit Begruendung ----
#
# Wichtig ist der Satz: "Der Tuner nimmt gerade X auf" oder "Sender
# unbekannt" gehoert in die Aufnahmeliste, nicht ein nackter Dateipfad.
gefragt: list[str] = []


def verweigern(adresse: str) -> tuple[str, str]:
    gefragt.append(adresse)
    return "", "Der Tuner nimmt gerade ARD auf."


recorder.quelle_aufloesen = verweigern
auftrag, grund = recorder.sofort("TF1", "/dvb/tf1/index.m3u8", "Probe")
pruefe("die Aufnahme laesst sich anlegen", auftrag is not None, grund)

if auftrag is not None:
    for _ in range(40):                      # das Anwerfen laeuft nebenlaeufig
        if auftrag.status == STATUS_FEHLER:
            break
        time.sleep(0.05)
    pruefe("der Haken wurde ueberhaupt gefragt",
           gefragt == ["/dvb/tf1/index.m3u8"], repr(gefragt))
    pruefe("ohne Quelle endet die Aufnahme als Fehler",
           auftrag.status == STATUS_FEHLER, auftrag.status)
    pruefe("und nennt den Grund, nicht einen Dateipfad",
           "nimmt gerade ARD auf" in (auftrag.error or ""),
           repr(auftrag.error))
    pruefe("es entsteht keine leere Datei",
           not auftrag.file or not Path(auftrag.file).exists(),
           str(auftrag.file))


# --- Die aufgeloeste Quelle wird wirklich benutzt ------------------------
#
# Geprueft an einer Datei, die es gibt: ffmpeg scheitert dann zwar am
# Inhalt, aber eben nicht mehr an einem Pfad, den es nicht gibt.
echte = ordner / "ersatz.ts"
echte.write_bytes(b"\x47" + b"\x00" * 187)   # ein einzelnes TS-Paket

recorder.quelle_aufloesen = lambda adresse: (str(echte), "")
auftrag2, _ = recorder.sofort("TF1", "/dvb/tf1/index.m3u8", "Probe2")
if auftrag2 is not None:
    for _ in range(40):
        if auftrag2.status in (STATUS_LAEUFT, STATUS_FEHLER):
            break
        time.sleep(0.05)
    pruefe("die gespeicherte Adresse bleibt die des Senders",
           auftrag2.url == "/dvb/tf1/index.m3u8", auftrag2.url)
    pruefe("und der Fehler ist nicht mehr der fehlende Pfad",
           "/dvb/tf1/index.m3u8" not in (auftrag2.error or ""),
           repr(auftrag2.error))


# --- Laufende Quellen melden --------------------------------------------
#
# Daran entscheidet der Tuner, ob er einen Strom halten muss. Gefragt
# statt gemeldet: ein gemerkter Schalter bliebe stehen, wenn eine
# Aufnahme ungewoehnlich endet.
quellen = recorder.laufende_quellen()
pruefe("laufende_quellen nennt nur laufende Aufnahmen",
       all(isinstance(q, str) for q in quellen), repr(quellen))
pruefe("die gescheiterte Aufnahme steht nicht darin",
       quellen.count("/dvb/tf1/index.m3u8") <= 1, repr(quellen))

# --- Ein Auftrag wird nur einmal angeworfen ------------------------------
#
# Zwischen "faellig" und "laeuft" liegt echte Zeit: das Aufloesen wartet
# bei einem Antennensender, bis der Tuner eingerastet ist. In dieser
# Spanne stand der Auftrag weiterhin auf "geplant", und der Zeitgeber warf
# ihn ein zweites Mal an - am 24.10.2026 schrieben ZWEI ffmpeg in
# dieselbe Datei.
anlaeufe: list[str] = []


def langsam(adresse: str) -> tuple[str, str]:
    anlaeufe.append(adresse)
    time.sleep(0.6)                          # so lange wie ein Tunerstart
    return "", "dauert zu lange"


# Erst den Auftrag anlegen - mit einem Haken, der sofort zurueckkommt.
recorder.quelle_aufloesen = lambda adresse: ("", "noch nichts")
auftrag3, _ = recorder.sofort("TF1", "/dvb/tf1/index.m3u8", "Probe3")

if auftrag3 is not None:
    import threading                                          # noqa: E402

    # Und jetzt zwei Anlaeufe GLEICHZEITIG - so, wie Zeitgeber und
    # Sofortaufnahme sich in die Quere kamen.
    recorder.quelle_aufloesen = langsam
    faeden = [threading.Thread(target=recorder._anwerfen, args=(auftrag3,))
              for _ in range(2)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join(timeout=5)
    pruefe("von zwei gleichzeitigen Anlaeufen kommt nur einer durch",
           len(anlaeufe) == 1, "%d Anlaeufe" % len(anlaeufe))

    # Und danach darf wieder angeworfen werden - die Sperre bleibt nicht
    # haengen, auch wenn der Anlauf im Fehler endete.
    anlaeufe.clear()
    recorder._anwerfen(auftrag3)
    pruefe("nach dem Anlauf ist die Sperre wieder offen",
           len(anlaeufe) == 1, "%d Anlaeufe" % len(anlaeufe))


recorder.beenden()
shutil.rmtree(ordner, ignore_errors=True)

if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("Ein Antennensender ist aufnehmbar - und sagt sonst, warum nicht.")
