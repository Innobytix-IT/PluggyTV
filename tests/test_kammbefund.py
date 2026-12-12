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

from pluggytv.channels import Channel, ChannelStore      # noqa: E402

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
print("Die Wahl des Betreibers geht vor")
#
# Am 12.12.2026 sagte der Anwender: "ich bin mir fast sicher das bibel
# TV auch ohne entflechter auskommen wuerde. vorher brauchte der
# sender auch keinen entflechter". Er hatte recht - zwei Messungen
# ergaben 151 von 151 PROGRESSIVEN Bildern, und der Strom gibt seine
# Feldordnung als "unknown" an.
#
# Das Kennzeichen haftet absichtlich und war damit nicht abzuschalten.
# Auf zwei Kernen kostet ein ueberfluessiger Entflechter das Bild:
# gemessen 1,00x Echtzeit ohne jede Reserve, danach "liefert kein
# Bild". Mehr Threads half nicht - zwei waren langsamer als einer.
import tempfile                                           # noqa: E402

from pluggytv.channels import ChannelStore                 # noqa: E402

with tempfile.TemporaryDirectory() as ordner:
    laden = ChannelStore(pathlib.Path(ordner) / "channels.json")
    laden.load()
    laden.add("Probe", "http://x.test/i.m3u8")
    laden.mark_entflechten("Probe", True, "151 von 151 Bildern verwoben")
    k = laden.find("Probe")
    pruefe("gemessen verwoben -> wird entflochten", k.entflechten is True)

    laden.mark_entflechten_wahl("Probe", Channel.WAHL_NIE)
    k = laden.find("Probe")
    pruefe("  auf 'nie' gestellt -> Kennzeichen weg",
           k.entflechten is False,
           "sonst liefe der Umsetzer bis zur naechsten Messung weiter")
    pruefe("  der Befund bleibt als Beweis stehen",
           "151 von 151" in k.kamm_befund,
           "die Messung war eine Messung - nur folgenlos")
    pruefe("  der Zustand heisst 'abgeschaltet'",
           k.kamm_stand == "abgeschaltet",
           "nicht 'progressiv' - es ist eine Entscheidung, kein Befund")

    # Und jetzt der Punkt: Eine neue Messung darf es nicht zurueckholen.
    laden.mark_entflechten("Probe", True, "151 von 151 Bildern verwoben")
    pruefe("eine neue Messung holt es NICHT zurueck",
           laden.find("Probe").entflechten is False,
           "sonst waere die Abschaltung nach 20 Sekunden wieder weg")

    laden.mark_entflechten_wahl("Probe", Channel.WAHL_IMMER)
    pruefe("auf 'immer' gestellt -> wird entflochten",
           laden.find("Probe").entflechten is True)
    laden.mark_entflechten("Probe", False, "0 von 151 Bildern verwoben")
    pruefe("  und eine saubere Messung schaltet es nicht ab",
           laden.find("Probe").entflechten is True,
           "wer 'immer' sagt, meint immer")

    # Zurueck auf "auto" heisst: die MESSGESCHICHTE entscheidet. Und
    # die sagt hier "war einmal verwoben" - also wird entflochten.
    # Genau das ist die gewollte Haftung: Ein sauberes Ergebnis heisst
    # nur "gerade nicht".
    laden.mark_entflechten_wahl("Probe", Channel.WAHL_AUTO)
    laden.mark_entflechten("Probe", False, "0 von 151")
    pruefe("auf 'auto' entscheidet die Messgeschichte",
           laden.find("Probe").entflechten is True,
           "dieser Sender wurde einmal verwoben gemessen")
    pruefe("  und die Messgeschichte ist festgehalten",
           laden.find("Probe").kamm_je_verwoben is True)

    # Ein Sender, der nie verwoben war, bleibt unter "auto" frei - auch
    # nachdem er einmal auf "immer" stand. Das war der Fehler, den
    # dieser Test gefunden hat: Vorher trug ein einziges Feld beides,
    # Messung und Wille, und die Haftung konnte nicht unterscheiden,
    # woher das Kennzeichen kam.
    laden.add("Sauber", "http://y.test/i.m3u8")
    laden.mark_entflechten("Sauber", False, "0 von 151 Bildern verwoben")
    laden.mark_entflechten_wahl("Sauber", Channel.WAHL_IMMER)
    pruefe("ein sauberer Sender auf 'immer' -> wird entflochten",
           laden.find("Sauber").entflechten is True)
    laden.mark_entflechten_wahl("Sauber", Channel.WAHL_AUTO)
    pruefe("  zurueck auf 'auto' -> wieder frei",
           laden.find("Sauber").entflechten is False,
           "das Kennzeichen kam von der Wahl, nicht von einer Messung")
    pruefe("  und war nie verwoben",
           laden.find("Sauber").kamm_je_verwoben is False)

    pruefe("ein unbekannter Wert wird abgewiesen",
           laden.mark_entflechten_wahl("Probe", "vielleicht") is False)

print()
print("Alte Eintraege behalten ihre Messgeschichte")
#
# kamm_je_verwoben kam am 12.12.2026 dazu. Daten von vorher kennen es
# nicht. Ohne Nachtrag haette die naechste SAUBERE Messung das
# Kennzeichen still geloescht - acht Sender haetten ihre Entflechtung
# verloren, ohne dass jemand etwas getan hat.
#
# Der Beweis liegt im Befundtext, den jede Messung mitschreibt.
_nachtragen = ChannelStore._kamm_geschichte_nachtragen
for _befund, _kz, _erwartet, _warum in [
    ("151 von 151 Bildern verwoben (TFF 151, BFF 0, progressiv 0)",
     True, True, "Bibel TV, RTL, VOX - die eindeutigen Faelle"),
    ("93 von 151 Bildern verwoben",
     True, True, "Volksmusik TV - gemischt, aber ueberwiegend verwoben"),
    # Der Fall, der den ersten Nachtrag widerlegt hat.
    ("4 von 151 Bildern verwoben (TFF 4, BFF 0, progressiv 147)",
     False, False, "Welt - 2,6 % und absichtlich NICHT gekennzeichnet"),
    ("75 von 151 Bildern verwoben", False, False, "knapp unter der Schwelle"),
    ("76 von 151 Bildern verwoben", False, True, "knapp darueber"),
    ("0 von 151 Bildern verwoben (TFF 0, BFF 0, progressiv 151)",
     False, False, "Bibel TV Impuls - gemessen und sauber"),
    ("", False, False, "nie gemessen"),
    ("unlesbarer Text", True, True,
     "Kennzeichen gesetzt, Befund unlesbar - lieber behalten"),
]:
    _k = Channel(name="x", url="y", kamm_befund=_befund, entflechten=_kz)
    _nachtragen(_k)
    pruefe("  %s" % _warum, _k.kamm_je_verwoben is _erwartet,
           "Befund %r -> %s" % (_befund[:30], _k.kamm_je_verwoben))

from pluggytv.entflechter import KAMM_ANTEIL                # noqa: E402

pruefe("der Nachtrag benutzt DIESELBE Schwelle wie die Messung",
       "from .entflechter import KAMM_ANTEIL" in
       (WURZEL / "pluggytv" / "channels.py").read_text(encoding="utf-8"),
       "abgeschrieben wuerde sie irgendwann auseinanderlaufen")
pruefe("  und die Schwelle ist 50 Prozent", KAMM_ANTEIL == 0.5)

pruefe("der Nachtrag laeuft beim Laden",
       "_kamm_geschichte_nachtragen(kanal)" in
       (WURZEL / "pluggytv" / "channels.py").read_text(encoding="utf-8"),
       "eine Wanderung, die niemand aufruft, wandert nicht")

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
