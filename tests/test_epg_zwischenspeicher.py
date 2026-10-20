"""Die Programmzeitschrift ueberlebt einen Ausfall der Quelle.

    python tests/test_epg_zwischenspeicher.py

Diese Pruefung gibt es wegen eines echten Vorfalls. Am 20.10.2026 lieferte
epgshare01.online auf alle drei Dateien einen 404 - und zwar die
Fehlerseite einer pfSense-Firewall, die Weiterleitung beim Betreiber zeigte
also ins Leere. Cloudflare hatte diesen Fehler zusaetzlich fuer vier
Stunden zwischengespeichert.

Der laufende Server steckte das weg: er ersetzt vorhandene Daten nur bei
Erfolg. Ein NEU gestarteter Server hatte aber nichts zu behalten - die
Programmdaten lagen nur im Arbeitsspeicher. Ergebnis: "0 Sender, 0
Sendungen", obwohl Stunden zuvor 128.644 Sendungen bereitstanden.

Auf einem Geraet beim Kunden waere das ein halber Tag ohne Programm nach
einem Stromausfall. Deshalb liegen die geholten Dateien jetzt auf der
Platte, und bei einer Stoerung wird von dort gelesen.

Ohne pytest, damit es ueberall laeuft, wo Python laeuft.
"""

from __future__ import annotations

import gzip
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv import epg as epg_modul          # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


ordner = Path(tempfile.mkdtemp())
epg_modul.app_dir = lambda: ordner             # Zwischenspeicher umleiten

INHALT = b"<tv><programme/></tv>"
VERPACKT = gzip.compress(INHALT)


class Antwort:
    """Minimale Nachbildung dessen, was urlopen liefert."""

    def __init__(self, daten: bytes) -> None:
        self._daten = daten

    def read(self) -> bytes:
        return self._daten

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


print("Erster Lauf: die Quelle antwortet")
epg_modul.urllib.request.urlopen = lambda *a, **k: Antwort(VERPACKT)
laden = epg_modul.EpgStore()
daten, aus_speicher = laden._hole("http://egal/x.gz", "x.gz")
pruefe("Inhalt kommt an", daten == INHALT)
pruefe("und zwar aus dem Netz", aus_speicher is False)
abgelegt = ordner / epg_modul.ZWISCHENSPEICHER / "x.gz"
pruefe("die Datei wird abgelegt", abgelegt.exists(), str(abgelegt))


print()
print("Zweiter Lauf: die Quelle faellt aus")


def kaputt(*_a, **_k):
    raise OSError("HTTP Error 404: Not Found")


epg_modul.urllib.request.urlopen = kaputt
daten, aus_speicher = laden._hole("http://egal/x.gz", "x.gz")
pruefe("Inhalt kommt trotzdem", daten == INHALT)
pruefe("und ist als alt gekennzeichnet", aus_speicher is True)


print()
print("Dritter Lauf: Ausfall und nichts im Speicher")
try:
    laden._hole("http://egal/gibtesnicht.gz", "gibtesnicht.gz")
    pruefe("ohne Rueckfall wird gemeldet", False, "kein Fehler geworfen")
except OSError:
    pruefe("ohne Rueckfall wird gemeldet", True)


print()
print("Beschaedigte Ablage darf nicht alles aufhalten")
abgelegt.write_bytes(b"kein gueltiges gzip")
try:
    laden._hole("http://egal/x.gz", "x.gz")
    pruefe("kaputte Datei wird gemeldet", False, "kein Fehler geworfen")
except Exception:
    pruefe("kaputte Datei wird gemeldet", True)

shutil.rmtree(ordner, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print()
    print(f"{len(fehler)} Fehler.")
    sys.exit(1)
print("Faellt die Quelle aus, bleibt das Programm lesbar.")
