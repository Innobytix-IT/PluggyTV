"""Der Umweg darf den Ton nicht wegnehmen.

    python tests/test_umweg_ton.py

Der Anwender am 09.12.2026: "warum hat 3 sat keinen Ton?"

Gemessen an einem Segment der Spurliste, die der Umweg ausgewaehlt
hatte:

    index=0   codec_name=h264   codec_type=video     und sonst nichts

3Sat legt den Ton in EIGENE Spuren - "TV Ton", "Klare Sprache /
Originalton", "Audio-Deskription" - und die Bildvarianten verweisen nur
per AUDIO="..." darauf. Die Zuordnung steht einzig im Master. Wer eine
Variante allein abspielt, bekommt Bild ohne Ton.

Genau das tat resolve_stream: es gibt die hoechstaufgeloeste Variante
zurueck, damit der Browser den unzuverlaessigen Master nie selbst holen
muss. Fuer labor14, wofuer der Umweg gebaut wurde, ist das richtig -
dort steckt der Ton im selben Strom. Fuer ARD und ZDF ist es falsch,
und die bauen ihre Playlists alle so.

3Sat trug den Umwegvermerk ueberhaupt nur, weil am 07.12.2026 ein neun
Sekunden langer DNS-Aussetzer ihn gesetzt hatte. Der Vermerk muss aber
nicht erst verschwinden, damit der Ton zurueckkommt: liegt der Ton
getrennt, gibt der Umweg jetzt den Master zurueck, und der traegt die
Zuordnung.
"""

from __future__ import annotations

import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.channels import _best_variant                     # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


BASIS = "https://zdf-hls-18.akamaized.net/hls/live/2016501/dach/high/master.m3u8"

# Gekuerzt, aber im Aufbau genau der Master, den 3Sat am 09.12.2026
# lieferte: drei Tonspuren, Untertitel, und Bildvarianten, die per
# AUDIO="..." darauf verweisen.
DREISAT = """#EXTM3U

#EXT-X-INDEPENDENT-SEGMENTS

#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="A1-314",NAME="TV Ton",LANGUAGE="deu",DEFAULT=YES,URI="/dach/x/a1.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="A1-314",NAME="Klare Sprache / Originalton",LANGUAGE="mul",URI="/dach/x/a2.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="A1-314",NAME="Audio-Deskription",LANGUAGE="deu",URI="/dach/x/a3.m3u8"

#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="T1-314",NAME="Untertitel deutsch",CODECS="wvtt",LANGUAGE="deu",DEFAULT=YES,URI="/dach/x/t1.m3u8"

#EXT-X-STREAM-INF:CODECS="avc1.4d401f,mp4a.40.2",BANDWIDTH=1173371,RESOLUTION=640x360,AUDIO="A1-314",SUBTITLES="T1-314"
/hls/live/2016501/dach/x/1/1.m3u8
#EXT-X-STREAM-INF:CODECS="avc1.4d401f,mp4a.40.2",BANDWIDTH=2257198,RESOLUTION=1280x720,AUDIO="A1-314",SUBTITLES="T1-314"
/hls/live/2016501/dach/x/3/3.m3u8
"""

# Der Aufbau der privaten Sender: Untertitel getrennt, Ton IM Bildstrom
# ("v1a1" heisst Video 1 plus Audio 1). Hier ist die Variante ein
# vollwertiger Ersatz - und genau dafuer wurde der Umweg gebaut.
GEMISCHT = """#EXTM3U
#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="subs",NAME="deu t1",AUTOSELECT=YES,LANGUAGE="deu",URI="tracks-t1/mono.m3u8"
#EXT-X-STREAM-INF:AVERAGE-BANDWIDTH=1590000,BANDWIDTH=1980000,SUBTITLES="subs",RESOLUTION=1024x576,CODECS="avc1.42c01f,mp4a.40.2"
tracks-v1a1/mono.m3u8
"""

# labor14, der Anlass fuer den Umweg ueberhaupt: eine einzige Stufe,
# alles in einem Strom.
LABOR14 = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=1400000,RESOLUTION=854x480,CODECS="avc1.42c01e,mp4a.40.2"
chunklist_w1234567.m3u8
"""


print("--- Liegt der Ton in eigenen Spuren, bleibt der Master ---")
pruefe("3Sat liefert keine Variante", _best_variant(DREISAT, BASIS) == "",
       repr(_best_variant(DREISAT, BASIS)))

ohne_ut = "\n".join(z for z in DREISAT.splitlines()
                    if "TYPE=SUBTITLES" not in z)
pruefe("auch ohne Untertitelzeilen", _best_variant(ohne_ut, BASIS) == "")

nur_eine = "\n".join(z for z in DREISAT.splitlines()
                     if "Klare Sprache" not in z and "Deskription" not in z)
pruefe("schon eine einzige Tonspur genuegt",
       _best_variant(nur_eine, BASIS) == "")


print()
print("--- Steckt der Ton im Bildstrom, bleibt es beim Umweg ---")
ziel = _best_variant(GEMISCHT, "https://wer.hopslan.com/RTL20/index.m3u8")
pruefe("die private Quelle liefert weiter ihre Variante",
       ziel == "https://wer.hopslan.com/RTL20/tracks-v1a1/mono.m3u8", repr(ziel))
pruefe("Untertitelspuren allein sperren nicht",
       "TYPE=SUBTITLES" in GEMISCHT and ziel != "")

ziel = _best_variant(LABOR14, "https://5acade5fc0c29.streamlock.net/OKGera/x.m3u8")
pruefe("labor14 bekommt seine Chunkliste wie bisher",
       ziel.endswith("chunklist_w1234567.m3u8"), repr(ziel))


print()
print("--- Die hoechste Stufe gewinnt weiterhin ---")
MEHRSTUFIG = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360
klein.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2400000,RESOLUTION=1920x1080
gross.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1400000,RESOLUTION=1280x720
mittel.m3u8
"""
ziel = _best_variant(MEHRSTUFIG, "https://x.invalid/master.m3u8")
pruefe("1920x1080 wird gewaehlt", ziel == "https://x.invalid/gross.m3u8",
       repr(ziel))

print()
print("--- Und was keine Varianten hat, hat keine ---")
pruefe("eine blosse Spurliste liefert nichts",
       _best_variant("#EXTM3U\n#EXTINF:2.0,\na.ts\n", BASIS) == "")
pruefe("leerer Text auch", _best_variant("", BASIS) == "")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDer Umweg nimmt die Abkuerzung nur dort, wo der Ton mitkommt."
      % chr(10))
