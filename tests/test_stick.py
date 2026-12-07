"""Senderdateien auf einem angesteckten Datentraeger finden.

    python tests/test_stick.py

Der Anwender hat die Anforderung am 07.12.2026 gestellt: "im echten leben
hat niemand eine Tastatur an der PluggyTV Box. ein USB- Port an dem
automatisch erkannt wird wenn ein USB- Stick mit einer entsprechenden
Textdatei im richtigen format dran hängt, wäre viel praktikabler."

Auf die Rueckfrage, ob ein fester Dateiname oder jede .m3u gelten soll,
kam: "Bitte beides". Also hat pluggytv.m3u Vorrang, und jede andere
.m3u wird trotzdem angeboten.

Der wichtigste Teil hier ist aber nicht das Finden, sondern lesen(): Die
Oberflaeche bekommt den Pfad genannt und schickt ihn zum Einlesen
zurueck. Wer die Schnittstelle von aussen anspricht, kann dort alles
hineinschreiben. Ohne Pruefung waere das ein Weg, jede Datei des
Geraetes auszulesen - /etc/shadow eingeschlossen.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import stick                                      # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


LISTE = """#EXTM3U
#EXTINF:-1 group-title="Privat",Beispielsender
https://beispiel.invalid/sender/index.m3u8
"""


def schreibe(pfad: Path, text: str = LISTE) -> None:
    """Probedatei anlegen - byteweise, nicht als Text.

    write_text() wandelt unter Windows jedes \\n in \\r\\n. Die Datei
    waere dort drei Bytes groesser als unter Linux, und die Pruefung der
    gemeldeten Groesse schluege fehl - auf dem Entwicklungsrechner rot,
    auf der Box gruen. Ein Test, der je nach Betriebssystem etwas anderes
    sagt, ist schlimmer als keiner.
    """
    pfad.write_bytes(text.encode("utf-8"))

ordner = Path(tempfile.mkdtemp())
ORT = ordner / "media"
ORT.mkdir()


def stick_anlegen(name: str) -> Path:
    p = ORT / name
    p.mkdir(parents=True, exist_ok=True)
    return p


# --- Nichts angesteckt ---------------------------------------------------
print("--- Nichts angesteckt ---")
pruefe("leeres Verzeichnis: keine Funde", stick.gefunden(ORT) == [])
pruefe("gar kein Verzeichnis: auch keine Funde",
       stick.gefunden(ordner / "gibtsnicht") == [])


# --- Ein Stick mit dem festen Namen -------------------------------------
print()
print("--- Der feste Name ---")
sdb1 = stick_anlegen("sdb1")
schreibe(sdb1 / "pluggytv.m3u")

funde = stick.gefunden(ORT)
pruefe("die Datei wird gefunden", len(funde) == 1, str(len(funde)))
pruefe("sie gilt als bevorzugt", funde and funde[0].bevorzugt)
pruefe("der Datentraeger ist vermerkt", funde and funde[0].traeger == "sdb1",
       funde[0].traeger if funde else "-")
pruefe("die Groesse stimmt", funde and funde[0].groesse == len(LISTE.encode()),
       str(funde[0].groesse) if funde else "-")


# --- Und jede andere .m3u ------------------------------------------------
print()
print("--- Jede andere .m3u zaehlt auch ---")
schreibe(sdb1 / "andere.m3u")
schreibe(sdb1 / "noch-eine.m3u8")
(sdb1 / "urlaubsfoto.jpg").write_text("kein Sender", encoding="utf-8")
schreibe(sdb1 / "liste.txt")

funde = stick.gefunden(ORT)
namen = [f.pfad.name for f in funde]
pruefe("drei Senderdateien gefunden", len(funde) == 3, repr(namen))
pruefe("die bevorzugte steht oben", namen and namen[0] == "pluggytv.m3u",
       repr(namen))
pruefe("danach alphabetisch", namen[1:] == ["andere.m3u", "noch-eine.m3u8"],
       repr(namen))
pruefe("das Foto bleibt unbeachtet", "urlaubsfoto.jpg" not in namen)
pruefe("eine .txt ebenfalls", "liste.txt" not in namen)


# --- Unterverzeichnis ----------------------------------------------------
print()
print("--- Eine Ebene tiefer ---")
(sdb1 / "Sender").mkdir()
schreibe(sdb1 / "Sender" / "meine.m3u")
(sdb1 / "Sender" / "tief").mkdir()
schreibe(sdb1 / "Sender" / "tief" / "zutief.m3u")

namen = [f.pfad.name for f in stick.gefunden(ORT)]
pruefe("eine Ebene tiefer wird gefunden", "meine.m3u" in namen, repr(namen))
pruefe("zwei Ebenen tiefer nicht mehr", "zutief.m3u" not in namen,
       repr(namen))


# --- Mehrere Datentraeger ------------------------------------------------
print()
print("--- Zwei Sticks gleichzeitig ---")
sdc1 = stick_anlegen("sdc1")
schreibe(sdc1 / "pluggytv.m3u")
funde = stick.gefunden(ORT)
bevorzugte = [f for f in funde if f.bevorzugt]
pruefe("beide bevorzugten Dateien stehen vorn",
       [f.bevorzugt for f in funde[:2]] == [True, True],
       repr([(f.traeger, f.pfad.name, f.bevorzugt) for f in funde]))
pruefe("und sind nach Datentraeger sortiert",
       [f.traeger for f in bevorzugte] == ["sdb1", "sdc1"],
       repr([f.traeger for f in bevorzugte]))


# --- Zu grosse Dateien ---------------------------------------------------
print()
print("--- Zu gross ---")
dick = sdc1 / "riesig.m3u"
with dick.open("wb") as f:
    f.write(b"#EXTM3U\n" + b"x" * (stick.HOECHSTGROESSE + 10))
namen = [f.pfad.name for f in stick.gefunden(ORT)]
pruefe("eine zu grosse Datei wird uebergangen", "riesig.m3u" not in namen,
       repr(namen))
pruefe("die Grenze liegt bei 4 MB",
       stick.HOECHSTGROESSE == 4 * 1024 * 1024, str(stick.HOECHSTGROESSE))


# --- lesen(): der sicherheitsrelevante Teil ------------------------------
print()
print("--- lesen() laesst sich nicht vom Datentraeger weglocken ---")
inhalt = stick.lesen(sdb1 / "pluggytv.m3u", ORT)
pruefe("eine echte Datei wird gelesen", inhalt.startswith("#EXTM3U"),
       repr(inhalt[:20]))

geheim = ordner / "geheim.m3u"
schreibe(geheim, "#EXTM3U\nnicht fuer dich\n")


def wird_abgelehnt(pfad, warum: str) -> None:
    try:
        stick.lesen(pfad, ORT)
    except ValueError:
        pruefe(warum, True)
    except Exception as exc:                 # noqa: BLE001
        pruefe(warum, False, "falsche Ausnahme: %r" % exc)
    else:
        pruefe(warum, False, "wurde GELESEN")


wird_abgelehnt(geheim, "eine Datei neben dem Einhaengeort wird abgelehnt")
wird_abgelehnt(Path("/etc/passwd"), "/etc/passwd wird abgelehnt")
wird_abgelehnt(sdb1 / ".." / ".." / "geheim.m3u",
               "der Umweg ueber .. wird abgelehnt")
wird_abgelehnt(sdb1 / "urlaubsfoto.jpg", "eine fremde Endung wird abgelehnt")
wird_abgelehnt(sdb1 / "gibtsnicht.m3u", "eine fehlende Datei wird abgelehnt")

# Ein Verweis, der vom Datentraeger wegzeigt - der haeufigste Trick.
verweis = sdb1 / "verweis.m3u"
try:
    os.symlink(geheim, verweis)
except (OSError, NotImplementedError):
    print("  [--]  Verweise auf diesem System nicht pruefbar")
else:
    wird_abgelehnt(verweis, "ein Verweis nach draussen wird abgelehnt")


shutil.rmtree(ordner, ignore_errors=True)

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDer Stick wird gefunden - und nur der Stick." % chr(10))
