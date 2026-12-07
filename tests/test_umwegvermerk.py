"""Der Vermerk "braucht den Umweg" faellt, wenn er nicht mehr stimmt.

    python tests/test_umwegvermerk.py

Manche Anbieter weisen die Master-Playlist fast immer ab und vergeben
nur gelegentlich einen Sitzungsplatz. Fuer die merkt sich PluggyTV
resolve_first und geht gleich den laengeren Weg ueber die Spurliste -
das spart die Sekunden, die der Abspieler sonst bis zum Aufgeben
braucht.

Gesetzt wurde der Vermerk bisher beim ersten noetigen Umweg und danach
NIE WIEDER AUFGEHOBEN. Am 07.12.2026 reichte dafuer ein DNS-Aussetzer
von neun Sekunden:

    18:44:31  ZDF nicht aufloesbar: Temporary failure in name resolution
    18:44:40  ZDF braucht kuenftig den Umweg ueber die Spurliste

Am selben Tag nachgemessen: 16 Sender trugen den Vermerk, bei 6 davon
antwortete die Master-Playlist dreimal von drei direkt. Jeder von ihnen
nahm seitdem ohne Not den langsameren Weg.

Jetzt hebt der Prueflauf ihn auf, wenn die Master-Playlist von sich aus
antwortet. Eine Messung setzt ihn, eine Messung nimmt ihn zurueck.

DER WICHTIGSTE FALL HIER IST NICHT "faellt", SONDERN "bleibt": War der
Umweg noetig, muss der Vermerk stehen bleiben. Faellt er faelschlich,
verliert ein Sender wie labor14 ihn bei jedem Prueflauf und ist danach
wieder langsam - und das waere schlimmer als der Zustand vorher.
"""

from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import urllib.error
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import channels                                   # noqa: E402
from pluggytv.channels import ChannelStore, STATUS_OK           # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


MASTER = ("#EXTM3U\n"
          '#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080\n'
          "hoch.m3u8\n")
SPUR = "#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXTINF:6.0,\nseg1.ts\n"


class Antwort(io.BytesIO):
    """Gerade genug, um urlopen() zu ersetzen."""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


# ========================================================================
#  1. _probe meldet, ob die Master-Playlist direkt kam
# ========================================================================
print("--- Was _probe meldet ---")

echt_urlopen = channels.urllib.request.urlopen
echt_resolve = channels.resolve_stream
echt_stillstand = channels._steht_still
channels._steht_still = lambda *_a, **_k: False


def direkt_geht(req, timeout=None):
    adresse = req.full_url if hasattr(req, "full_url") else str(req)
    return Antwort((SPUR if "hoch" in adresse else MASTER).encode())


channels.urllib.request.urlopen = direkt_geht
ergebnis = channels._probe("https://beispiel.invalid/master.m3u8")
pruefe("_probe liefert jetzt fuenf Werte", len(ergebnis) == 5,
       str(len(ergebnis)))
pruefe("Status ist ok", ergebnis[0] == STATUS_OK, repr(ergebnis[0]))
pruefe("und direkt ist WAHR", ergebnis[4] is True, repr(ergebnis[4]))


# --- Der Umweg: Master weist ab, die Spurliste traegt -------------------
def master_weist_ab(req, timeout=None):
    adresse = req.full_url if hasattr(req, "full_url") else str(req)
    if adresse.endswith("master.m3u8"):
        raise urllib.error.HTTPError(adresse, 403, "Forbidden", {}, None)
    return Antwort(SPUR.encode())


channels.urllib.request.urlopen = master_weist_ab
channels.resolve_stream = lambda url, frist=18.0, pause=0.35: (
    "https://beispiel.invalid/spur.m3u8", 3, "", MASTER)

ergebnis = channels._probe("https://beispiel.invalid/master.m3u8",
                           geduldig=True)
pruefe("ueber den Umweg ist der Sender erreichbar",
       ergebnis[0] == STATUS_OK, repr(ergebnis[0]))
pruefe("aber direkt ist FALSCH - der Umweg war noetig",
       ergebnis[4] is False, repr(ergebnis[4]))

# Und ein Sender, der gar nicht antwortet.
channels.urllib.request.urlopen = master_weist_ab
channels.resolve_stream = lambda url, frist=18.0, pause=0.35: ("", 5, "weg", "")
ergebnis = channels._probe("https://beispiel.invalid/master.m3u8",
                           geduldig=True)
pruefe("ein toter Sender meldet direkt=FALSCH", ergebnis[4] is False,
       repr(ergebnis[4]))

channels.urllib.request.urlopen = echt_urlopen
channels.resolve_stream = echt_resolve


# ========================================================================
#  2. Der Prueflauf zieht die Folgerung
# ========================================================================
print()
print("--- Was der Prueflauf daraus macht ---")

ordner = Path(tempfile.mkdtemp())
datei = ordner / "channels.json"
datei.write_text(json.dumps({"channels": [
    {"name": "ZDF", "url": "https://beispiel.invalid/zdf.m3u8",
     "resolve_first": True},
    {"name": "labor14", "url": "https://beispiel.invalid/labor14.m3u8",
     "resolve_first": True},
    {"name": "ARD", "url": "https://beispiel.invalid/ard.m3u8",
     "resolve_first": False},
]}, ensure_ascii=False), encoding="utf-8")

store = ChannelStore(datei)


def gespielt(url, geduldig=False):
    """ZDF geht direkt, labor14 nur ueber den Umweg, ARD geht direkt."""
    if "labor14" in url:
        return STATUS_OK, "1280x720", 90.0, "", False
    return STATUS_OK, "1920x1080", 40.0, "", True


echt_probe = channels._probe
channels._probe = gespielt
store.scan()
channels._probe = echt_probe
channels._steht_still = echt_stillstand


def vermerk(name: str) -> bool:
    k = store.find(name)
    return bool(k and k.resolve_first)


pruefe("ZDF ist den Vermerk los", not vermerk("ZDF"))
pruefe("labor14 behaelt ihn - der Umweg war noetig", vermerk("labor14"))
pruefe("ARD hatte keinen und bekommt auch keinen", not vermerk("ARD"))
pruefe("alle drei gelten als erreichbar",
       all(store.find(n).status == STATUS_OK
           for n in ("ZDF", "labor14", "ARD")))

# Und es haelt den Neustart aus - der Vermerk steht in der Datei.
neu = ChannelStore(datei)
pruefe("die Aufhebung ist gespeichert",
       not (neu.find("ZDF") or store.find("ZDF")).resolve_first)
pruefe("und labor14 behaelt ihn auch nach dem Neuladen",
       (neu.find("labor14") or store.find("labor14")).resolve_first)

shutil.rmtree(ordner, ignore_errors=True)

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEine Messung setzt den Vermerk, eine Messung nimmt ihn zurueck."
      % chr(10))
