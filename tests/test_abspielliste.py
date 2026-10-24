"""Was in der Abspielliste eines Antennensenders stehen darf.

    python tests/test_abspielliste.py

Zwei Fehler an einem Tag, beide mit demselben Bild auf dem Fernseher:
grauer Schirm, drehender Ladekreis, nichts im Protokoll.

1. **Die Liste war leer.** bereit() hielt sie fuer fertig, sobald die
   Datei existierte. ffmpeg schreibt die fuenf Kopfzeilen aber, sobald
   der Muxer anlaeuft - lange vor dem ersten Segment. Der Abspieler bekam
   122 Byte ohne einen einzigen Eintrag und gab auf.

2. **Das erste Segment war unbrauchbar.** ffmpeg faengt an zu schreiben,
   sobald Daten kommen, also mitten in einer Bildgruppe. s00000.ts
   beginnt deshalb nicht mit einem Schluesselbild - an TF1 gemessen: 1,2
   MB gross, kein einziges dekodierbares Bild darin, waehrend s00001.ts
   mit "1,I" anfing. Im Mitschnitt des Browsers sah man die Folge: hls.js
   holte s00000 und s00001, verwarf beide, holte sie wieder, viermal -
   dann gab es auf. Der Anwender beschrieb es als "4 Versuche ganz
   schnell hintereinander".

Kein Tuner noetig: geprueft wird, was ausgeliefert wird.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.tuner import (liste_ohne_vorlauf,              # noqa: E402
                            liste_tragfaehig)

#: Der Vorlauf traegt je nach Segmenttyp eine andere Endung: ".ts"
#: beim blossen Durchreichen, ".m4s" beim Umwandeln.
VORLAUF = "s00000.ts"
VORLAUF_MP4 = "s00000.m4s"

fehler: list[str] = []
UM = chr(10)


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


def liste(sequenz: int, *segmente: str) -> str:
    """Eine Abspielliste bauen, wie ffmpeg sie schreibt."""
    zeilen = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:2",
              "#EXT-X-MEDIA-SEQUENCE:%d" % sequenz]
    for s in segmente:
        zeilen += ["#EXTINF:2.000000,", s]
    return UM.join(zeilen) + UM


ordner = Path(tempfile.mkdtemp())


def schreiben(text: str) -> Path:
    p = ordner / "index.m3u8"
    p.write_text(text, encoding="utf-8")
    return p


# --- Nur Kopfzeilen sind noch nichts -------------------------------------
nur_kopf = schreiben(liste(0))
pruefe("eine Liste aus lauter Kopfzeilen gilt nicht als fertig",
       not liste_tragfaehig(nur_kopf))

# --- Nur der Vorlauf ist auch noch nichts --------------------------------
#
# Das war der zweite Fehler: der Vorlauf steht zwar in der Liste, taugt
# aber nicht zum Anfangen. Wer ihn mitzaehlt, liefert eine Liste aus, die
# nur ein unbrauchbares Segment nennt.
nur_vorlauf = schreiben(liste(0, VORLAUF))
pruefe("eine Liste mit nur dem Vorlauf gilt nicht als fertig",
       not liste_tragfaehig(nur_vorlauf), VORLAUF)

mit_zweitem = schreiben(liste(0, VORLAUF, "s00001.ts"))
pruefe("mit einem zweiten Segment ist sie fertig",
       liste_tragfaehig(mit_zweitem))

pruefe("eine fehlende Datei ist nicht fertig",
       not liste_tragfaehig(ordner / "gibtsnicht.m3u8"))

# Beim Umwandeln heissen die Segmente anders. Die Regel bleibt dieselbe.
pruefe("auch mit MP4-Segmenten zaehlt der Vorlauf nicht",
       not liste_tragfaehig(schreiben(liste(0, VORLAUF_MP4))), VORLAUF_MP4)
pruefe("und ein zweites MP4-Segment macht sie fertig",
       liste_tragfaehig(schreiben(liste(0, VORLAUF_MP4, "s00001.m4s"))))
pruefe("die Startdatei allein genuegt nicht",
       not liste_tragfaehig(schreiben(
           liste(0) + "#EXT-X-MAP:URI=\"init.mp4\"" + UM)))


# --- Der Vorlauf wird nicht ausgeliefert ---------------------------------
ohne = liste_ohne_vorlauf(liste(0, VORLAUF, "s00001.ts", "s00002.ts"))
pruefe("der Vorlauf steht nicht mehr drin", VORLAUF not in ohne, ohne)
pruefe("die uebrigen Segmente bleiben",
       "s00001.ts" in ohne and "s00002.ts" in ohne, ohne)
pruefe("und ihre Laengenangaben auch",
       ohne.count("#EXTINF") == 2, str(ohne.count("#EXTINF")))

# Die laufende Nummer muss mitwandern, sonst haelt der Abspieler das erste
# ausgelieferte Segment fuer das entfernte und rechnet mit einer Luecke.
pruefe("die laufende Nummer waechst um eins",
       "#EXT-X-MEDIA-SEQUENCE:1" in ohne, ohne)


# --- Ist der Vorlauf durchgerollt, bleibt alles wie es ist ---------------
spaeter = liste(5, "s00005.ts", "s00006.ts")
pruefe("eine Liste ohne Vorlauf wird nicht angefasst",
       liste_ohne_vorlauf(spaeter) == spaeter, repr(liste_ohne_vorlauf(spaeter)))
pruefe("und ihre laufende Nummer bleibt stehen",
       "#EXT-X-MEDIA-SEQUENCE:5" in liste_ohne_vorlauf(spaeter))


# --- Kopfzeilen bleiben unversehrt ---------------------------------------
pruefe("die Liste bleibt eine Abspielliste",
       ohne.startswith("#EXTM3U"), ohne[:20])
pruefe("die Hoechstdauer bleibt erhalten",
       "#EXT-X-TARGETDURATION:2" in ohne)


import shutil                                                # noqa: E402
shutil.rmtree(ordner, ignore_errors=True)

if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (UM, len(fehler)))
    sys.exit(1)
print("Ausgeliefert wird nur, was ein Abspieler auch dekodieren kann.")
