"""Der Umleiter - und vor allem seine beiden Riegel.

    python tests/test_umleiter.py

DER ANLASS

BILD TV lief auf der Box nicht. Der Server kam an die Playlist, der
Browser nicht. Gemessen am 12.12.2026 im Vergleich:

    BILD TV   Access-Control-Allow-Credentials: true
              Access-Control-Allow-Headers: hdnts
              (kein Access-Control-Allow-Origin)

    VOX       access-control-allow-origin: *

Ohne diesen Kopfeintrag verweigert der Browser die Annahme. Der
Umleiter holt Playlist und Segmente mit dem Server und liefert sie
unter der eigenen Adresse aus.

WARUM DIESE DATEI AUSFUEHRLICHER IST ALS ANDERE

Ein Umleiter, der beliebige Adressen weiterreicht, ist ein offener
Proxy. Auf einem Geraet, das verkauft wird und im Wohnzimmer steht,
waere das kein Schoenheitsfehler, sondern ein Loch. Deshalb hat er
zwei Riegel, und beide werden hier gegen Angriffsversuche geprueft -
nicht nur gegen den Normalfall.
"""

import pathlib
import sys
import time

WURZEL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import umleiter as u      # noqa: E402

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-58s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


print("Die Kennung")
k = u.kennung("BILD TV")
pruefe("ist bei gleichem Namen immer gleich", k == u.kennung("BILD TV"))
pruefe("  und bei anderem Namen anders", k != u.kennung("VOX"))
pruefe("  sie passt auf das erlaubte Muster",
       u.KENNUNG_MUSTER.match(k) is not None, k)
pruefe("  und verraet den Sendernamen nicht",
       "bild" not in k.lower(),
       "ein Sendername gehoert nicht in jede Protokollzeile")
for boese in ("../../etc/passwd", "http://boese.test", "a" * 64, ""):
    pruefe("  abgewiesen: %r" % boese[:18],
           u.KENNUNG_MUSTER.match(boese) is None)

print()
print("Das Umschreiben der Playlist")
BASIS = "https://cdn.beispiel.test/v1/master.m3u8"
roh = ("#EXTM3U\n"
       "#EXT-X-KEY:METHOD=AES-128,URI=\"https://schluessel.test/k1\"\n"
       "#EXT-X-MAP:URI=\"init.mp4\"\n"
       "#EXT-X-STREAM-INF:BANDWIDTH=1\n"
       "https://stream.beispiel.test/v1/hoch.m3u8\n"
       "segment-0.ts\n")
text, wirte = u.playlist_umschreiben(roh, BASIS, "/umleiter/abc/s/")

pruefe("keine einzige Adresse zeigt noch nach draussen",
       "http" not in text,
       "sonst holt der Browser sie doch selbst - und scheitert wieder")
pruefe("  der Schluessel aus EXT-X-KEY wird mitgenommen",
       "schluessel.test" in wirte,
       "wird er vergessen, laeuft der Strom scheinbar und bleibt schwarz")
pruefe("  der Kopf aus EXT-X-MAP ebenso",
       text.count("URI=\"/umleiter/abc/s/") == 2)
pruefe("  relative Adressen werden absolut gemacht",
       "cdn.beispiel.test" in wirte,
       "segment-0.ts liegt neben der Playlist")
pruefe("  und die Unter-Playlist auch",
       "stream.beispiel.test" in wirte)
pruefe("  Kommentarzeilen ohne URI bleiben unberuehrt",
       "#EXT-X-STREAM-INF:BANDWIDTH=1" in text)

print()
print("Hin und zurueck")
for adresse in ("https://a.test/x.ts",
                "https://a.test/x.ts?token=ab%20cd&n=1",
                "https://a.test/pfad/mit/vielen/teilen/datei.m3u8"):
    paket = text  # nur zur Form
    verpackt = u._verpacken(adresse)
    pruefe("  %s" % adresse[:44], u.auspacken(verpackt) == adresse)
pruefe("  Unsinn ergibt nichts", u.auspacken("###kein base64###") is None)

print()
print("Riegel 1: nur Sender der eigenen Liste")
st = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
pruefe("die Route schlaegt die Kennung in der Senderliste nach",
       "_sender_zu_kennung" in st)
pruefe("  und prueft vorher das Muster",
       "KENNUNG_MUSTER.match" in st,
       "sonst waere jede Zeichenkette ein Kandidat")
# Die Route wird zusammengesetzt ("/" + ORDNER + "/<kenn>/..."), der
# volle Pfad steht also nirgends als Text. Geprueft wird das Stueck,
# auf das es ankommt: In der Adresse steht eine Kennung, kein Ziel.
pruefe("  von aussen kommt nie eine Adresse, nur ein Kuerzel",
       '"/<kenn>/index.m3u8"' in st and '"/<kenn>/s/<paket>"' in st,
       "waere dort eine Adresse, waere es ein offener Umleiter")

print()
print("Riegel 2: nur Rechner, die der Anbieter selbst genannt hat")
u.merken("abc", BASIS)
pruefe("anfangs gilt nur der Rechner der Playlist",
       u.bekannte_wirte("abc") == {"cdn.beispiel.test"},
       repr(u.bekannte_wirte("abc")))
pruefe("  ein fremder Rechner ist abgewiesen",
       not u.ist_erlaubt("abc", "boese.test"))
pruefe("  auch eine aehnliche Schreibweise",
       not u.ist_erlaubt("abc", "cdn.beispiel.test.boese.test"),
       "ein Praefixvergleich waere hier das Loch")

u.wirte_erlauben("abc", wirte)
pruefe("  nach dem Umschreiben gelten die genannten Rechner",
       u.ist_erlaubt("abc", "stream.beispiel.test"))
pruefe("  und der Schluesselserver auch",
       u.ist_erlaubt("abc", "schluessel.test"))
pruefe("  ein fremder weiterhin nicht",
       not u.ist_erlaubt("abc", "boese.test"),
       "die Liste waechst NUR aus der Playlist des Anbieters")

pruefe("eine unbekannte Kennung erlaubt gar nichts",
       not u.ist_erlaubt("niegesehen", "cdn.beispiel.test"))

# Die Frist: ein abgelaufenes Gedaechtnis darf nichts mehr erlauben.
with u._schloss:
    frist, basis, w = u._gedaechtnis["abc"]
    u._gedaechtnis["abc"] = (time.time() - 1, basis, w)
pruefe("nach Ablauf der Frist ist alles wieder zu",
       not u.ist_erlaubt("abc", "cdn.beispiel.test"),
       "sonst haelt ein altes Token ewig nach")

print()
print("Das Segmentgedaechtnis")
#
# Am 12.12.2026 ueber LTE gemessen, BILD TV:
#
#     Segment nochmal, direkt        0,53 s   der CDN hatte es noch
#     Segment nochmal, ueber die Box 7,72 s   der Umleiter holte es neu
#
# Dazu aus dem Diagnoseprotokoll: stock=5, 7, 4, 5 in vier Messungen.
# Jeder Wiederholungsversuch lud 356 KB neu bei 0,8 Mbit/s.
u.gedaechtnis_leeren()
_seg = b"\x47" + b"\x00" * 299999
u.ins_gedaechtnis("https://a.test/seg-1.ts", _seg, "video/mp2t")
pruefe("ein Segment wird behalten",
       u.aus_gedaechtnis("https://a.test/seg-1.ts") is not None)
pruefe("  mit seinem Inhalt und seinem Typ",
       u.aus_gedaechtnis("https://a.test/seg-1.ts") == (_seg, "video/mp2t"))
pruefe("  ein anderes liegt nicht da",
       u.aus_gedaechtnis("https://a.test/seg-2.ts") is None)

# Der wichtigste Satz der Datei.
u.ins_gedaechtnis("https://a.test/live.m3u8",
                  b"#EXTM3U\n#EXT-X-VERSION:6\n#EXTINF:2,\nseg-1.ts\n",
                  "application/x-mpegurl")
pruefe("eine PLAYLIST wird NICHT behalten",
       u.aus_gedaechtnis("https://a.test/live.m3u8") is None,
       "eine Playlist ist nach zwei Sekunden veraltet; aus dem "
       "Gedaechtnis geliefert friert sie das Bild ein")

pruefe("  und die Begruendung steht im Code",
       "friert das Bild ein" in
       (WURZEL / "pluggytv" / "umleiter.py").read_text(encoding="utf-8"),
       "wer das spaeter 'optimiert', soll lesen koennen warum nicht")

print()
print("  Die Frist")
u.gedaechtnis_leeren()
u.ins_gedaechtnis("https://a.test/alt.ts", _seg, "video/mp2t")
with u._segment_schloss:
    _frist, _roh, _typ = u._segmente["https://a.test/alt.ts"]
    u._segmente["https://a.test/alt.ts"] = (time.time() - 1, _roh, _typ)
pruefe("abgelaufenes wird nicht geliefert",
       u.aus_gedaechtnis("https://a.test/alt.ts") is None,
       "sonst spielt die Box Material von vorgestern")
pruefe("  und gleich weggeraeumt",
       u.gedaechtnis_stand()["stuecke"] == 0)
pruefe("  die Frist ist kurz", 0 < u.SEGMENT_FRIST <= 60,
       "Segmente sind zwei Sekunden lang")

print()
print("  Die Haertegrenze")
u.gedaechtnis_leeren()
for _i in range(200):
    u.ins_gedaechtnis("https://a.test/s%d.ts" % _i,
                      b"\x47" + b"\x00" * 399999, "video/mp2t")
_stand = u.gedaechtnis_stand()
pruefe("200 Segmente sprengen den Platz nicht",
       _stand["bytes"] <= u.SEGMENT_PLATZ,
       "%.1f MB von %.0f MB" % (_stand["bytes"] / 1048576,
                                u.SEGMENT_PLATZ / 1048576))
pruefe("  und es bleibt etwas drin",
       _stand["stuecke"] > 10,
       "ein Gedaechtnis, das sich selbst leerraeumt, merkt sich nichts")
pruefe("  das Neueste bleibt",
       u.aus_gedaechtnis("https://a.test/s199.ts") is not None,
       "der Abspieler braucht die zuletzt geholten, nicht die aeltesten")
pruefe("  das Aelteste ist weg",
       u.aus_gedaechtnis("https://a.test/s0.ts") is None)

_riesig = b"\x47" + b"\x00" * (u.SEGMENT_PLATZ // 2)
u.ins_gedaechtnis("https://a.test/riesig.ts", _riesig, "video/mp2t")
pruefe("ein einzelnes Riesenstueck wird abgewiesen",
       u.aus_gedaechtnis("https://a.test/riesig.ts") is None,
       "sonst verdraengt eine Datei das ganze Gedaechtnis")
u.gedaechtnis_leeren()

print()
print("  Die Route fragt zuerst das Gedaechtnis")
pruefe("vor dem Holen",
       st.index("aus_gedaechtnis") < st.index(
           "status, roh, typ = umleiter_modul.holen"),
       "sonst waere es kein Gedaechtnis, sondern ein Archiv")
pruefe("  und behaelt nur im Nicht-Playlist-Zweig",
       "ins_gedaechtnis" in st)

print()
print("Die Entscheidung faellt an der Messung, nicht am Anbieter")
quelle = (WURZEL / "pluggytv" / "umleiter.py").read_text(encoding="utf-8")


def nur_code(pfad):
    """Den Quelltext ohne Kommentare und Zeichenketten.

    Mit dem Zerleger von Python, nicht mit Suchen und Ersetzen: Der
    Anbietername DARF in Begruendungen stehen - er soll nur nirgends
    das Verhalten steuern. Beides auseinanderzuhalten schafft kein
    Textvergleich, wohl aber tokenize.
    """
    import io
    import tokenize
    stuecke = []
    with open(pfad, "rb") as datei:
        for art, text, _a, _b, _c in tokenize.tokenize(datei.readline):
            if art in (tokenize.COMMENT, tokenize.STRING):
                continue
            stuecke.append(text)
    return " ".join(stuecke)


code = nur_code(WURZEL / "pluggytv" / "umleiter.py")
pruefe("im CODE steht kein Anbietername",
       "bild" not in code.lower() and "personalstream" not in code.lower(),
       "in Begruendungen darf er stehen, im Verhalten nicht")
pruefe("  dasselbe im Server",
       "personalstream" not in nur_code(WURZEL / "pluggytv" / "server.py").lower())
pruefe("gemessen wird der Kopfeintrag",
       "Access-Control-Allow-Origin" in quelle)
pruefe("  und nur eine gelungene Antwort erlaubt ein Urteil",
       "if status != 200:" in quelle,
       "eine Fehlerseite hat auch keinen Herkunftseintrag")

ch = (WURZEL / "pluggytv" / "channels.py").read_text(encoding="utf-8")
pruefe("das Kennzeichen haftet NICHT",
       "Die Messung entscheidet jedes Mal neu" in ch,
       "ein Anbieter kann den Kopfeintrag nachruesten - dann soll der "
       "Sender wieder den direkten Weg nehmen")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDer Umleiter leitet um - und sonst nichts." % chr(10))
