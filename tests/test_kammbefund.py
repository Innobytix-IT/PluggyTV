"""Drei Zustaende beim Thema Halbbilder, nicht zwei.

    python tests/test_kammbefund.py

DER ANLASS

Am 12.12.2026 fragte der Anwender: "warum muss bibelTV entflochten
werden und bibel TV impuls nicht?"

Die Antwort war, dass Bibel TV Impuls NIE GEMESSEN worden war. Von
aussen sah das genauso aus wie "gemessen und in Ordnung" - bei beiden
stand entflechten=False.

Ein Wahrheitswert kann drei Zustaende nicht tragen. Er behauptet
Wissen, wo keines ist. Genau das hat den Anwender auf eine falsche
Spur geschickt, und mich fast dazu gebracht, einen Unterschied zu
erklaeren, den ich nicht gemessen hatte.
"""

import pathlib
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.channels import Channel      # noqa: E402

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-58s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


def kanal(**felder):
    return Channel(name="Probe", url="http://x.test/i.m3u8", **felder)


print("Die drei Zustaende")
pruefe("nie gemessen -> unbekannt",
       kanal().kamm_stand == Channel.KAMM_UNBEKANNT,
       "das war der Fall, der wie 'sauber' aussah")

pruefe("gemessen und sauber -> progressiv",
       kanal(kamm_befund="0 von 151 Bildern verwoben").kamm_stand
       == Channel.KAMM_PROGRESSIV,
       "Bibel TV Impuls: 0 von 151")

pruefe("gemessen und verwoben -> verwoben",
       kanal(entflechten=True,
             kamm_befund="151 von 151 Bildern verwoben").kamm_stand
       == Channel.KAMM_VERWOBEN,
       "Bibel TV: 151 von 151")

print()
print("Die beiden Faelle, die vorher gleich aussahen")
a = kanal()
b = kanal(kamm_befund="0 von 151 Bildern verwoben")
pruefe("tragen denselben Wahrheitswert",
       a.entflechten == b.entflechten is False,
       "deshalb war der Unterschied unsichtbar")
pruefe("  sind aber jetzt zu unterscheiden",
       a.kamm_stand != b.kamm_stand)

print()
print("Der Zustand kommt bei der Oberflaeche an")
d = kanal(kamm_befund="0 von 151").as_dict()
pruefe("as_dict traegt kamm_stand",
       d.get("kamm_stand") == Channel.KAMM_PROGRESSIV,
       "eine Eigenschaft steht nicht von selbst in asdict()")
pruefe("  und den Befund im Wortlaut",
       d.get("kamm_befund") == "0 von 151",
       "die Zahlen sind der Beweis, das Wort nur die Zusammenfassung")

print()
print("Die Selbstpruefung nennt alle drei getrennt")
st = (WURZEL / "pluggytv" / "selftest.py").read_text(encoding="utf-8")
pruefe("es gibt einen Abschnitt dafuer",
       "def check_halbbilder" in st)
pruefe("  er ist angemeldet",
       '_sicher("Halbbilder"' in st,
       "ein Abschnitt, den niemand aufruft, prueft nichts")
pruefe("  er sagt ausdruecklich, was unbekannt NICHT heisst",
       "Das heisst NICHT, dass sie sauber sind" in st,
       "sonst wiederholt sich derselbe Irrtum beim Lesen des Berichts")
pruefe("  ungemessene Sender sind kein Fehler",
       "FAIL, \"Noch nicht gemessen" not in st,
       "gemessen wird nach 20 Sekunden Zusehen - bei 162 Sendern "
       "ist 'unbekannt' der Normalzustand")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sUnbekannt heisst unbekannt, nicht sauber." % chr(10))
