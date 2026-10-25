"""Was mit Antennensendern geschieht, wenn der Tuner abgezogen wird.

    python tests/test_ohne_tuner.py

Der Anwender hat die Regel gesetzt: "Falls kein Tunergeraet angeschlossen
ist sollen eventuell vorhandene Kabel und Antennen Sender nach 1 Std.
automatisch aus der Senderliste fliegen. Das ist fuer den Fall, dass mal
ein Tuner angeschlossen war und Sender in der Liste stehen, die dann
nicht mehr erreichbar waeren."

AUSGEBLENDET, NICHT GELOESCHT - und zwar auf seine ausdrueckliche
Zustimmung hin. Fuer ihn sieht beides gleich aus, die Sender sind aus der
Liste weg. Beim Wiederanstecken sind sie aber sofort zurueck, ohne neuen
Suchlauf; geloescht waeren sie endgueltig fort, und ein Suchlauf dauert
Minuten.

Daraus folgt die Pruefung, die hier am meisten zaehlt: Was der ANWENDER
selbst ausgeblendet hat, darf beim Wiederanstecken nicht von allein
zurueckkommen. Deshalb traegt ein von uns ausgeblendeter Sender einen
Vermerk, und nur wer ihn traegt, wird wieder eingeblendet.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.channels import ChannelStore                  # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


ordner = Path(tempfile.mkdtemp())
datei = ordner / "channels.json"
datei.write_text(json.dumps({"channels": [
    {"name": "TF1", "url": "/dvb/tf1/index.m3u8", "group": "Antenne"},
    {"name": "M6", "url": "/dvb/m6/index.m3u8", "group": "Antenne"},
    {"name": "Kabel Eins", "url": "/dvb/kabel-eins/index.m3u8",
     "group": "Kabel"},
    {"name": "ARD", "url": "https://example.invalid/ard.m3u8",
     "group": "Oeffentlich"},
    {"name": "ZDF", "url": "https://example.invalid/zdf.m3u8",
     "group": "Oeffentlich", "hidden": True},
]}, ensure_ascii=False), encoding="utf-8")

store = ChannelStore(datei)
pruefe("die Probeliste ist gelesen", len(store.channels) == 5,
       str(len(store.channels)))


def sichtbar() -> set[str]:
    return {k.name for k in store.channels if not k.hidden}


# --- Der Anwender blendet selbst einen Sender aus ------------------------
#
# Das ist der Fall, der spaeter nicht ueberfahren werden darf.
store.set_flag("M6", "hidden", True)
pruefe("der selbst ausgeblendete Sender ist weg",
       "M6" not in sichtbar(), repr(sorted(sichtbar())))


# --- Kein Tuner: Antenne und Kabel verschwinden --------------------------
anzahl = store.dvb_ausblenden()
pruefe("die uebrigen DVB-Sender werden ausgeblendet", anzahl == 2, str(anzahl))
pruefe("TF1 ist weg", "TF1" not in sichtbar(), repr(sorted(sichtbar())))
pruefe("der Kabelsender ist auch weg", "Kabel Eins" not in sichtbar())
pruefe("Internetsender bleiben unberuehrt", "ARD" in sichtbar(),
       repr(sorted(sichtbar())))

pruefe("ein zweiter Durchgang blendet nichts mehr aus",
       store.dvb_ausblenden() == 0)

# Der Vermerk soll erklaeren, warum - nicht nur, dass.
tf1 = store.find("TF1")
pruefe("der Grund steht am Sender",
       tf1 is not None and tf1.error == ChannelStore.OHNE_TUNER,
       repr(getattr(tf1, "error", None)))


# --- Tuner wieder da -----------------------------------------------------
zurueck = store.dvb_einblenden()
pruefe("die ausgeblendeten DVB-Sender kommen zurueck", zurueck == 2,
       str(zurueck))
pruefe("TF1 ist wieder da", "TF1" in sichtbar(), repr(sorted(sichtbar())))
pruefe("und der Grund ist geloescht",
       (store.find("TF1") or tf1).error == "",
       repr((store.find("TF1") or tf1).error))

# Und das Entscheidende:
pruefe("was der Anwender ausblendete, bleibt ausgeblendet",
       "M6" not in sichtbar(), repr(sorted(sichtbar())))
pruefe("auch der von Hand versteckte Internetsender bleibt es",
       "ZDF" not in sichtbar(), repr(sorted(sichtbar())))


# --- Es bleibt beim Ausblenden, nichts wird geloescht --------------------
pruefe("kein Sender ist verschwunden", len(store.channels) == 5,
       str(len(store.channels)))

neu = ChannelStore(datei)
pruefe("und das ueberlebt das Neuladen von der Platte",
       len(neu.channels) == 5 and "M6" in {k.name for k in neu.channels},
       str(len(neu.channels)))

# --- Der Merker ueberlebt den Neustart -----------------------------------
#
# Ohne ihn lief die Stundenfrist ab dem SERVERSTART. Startet die Box
# oefter als einmal pro Stunde neu - am 24.10.2026 tat sie das reichlich
# -, wird die Stunde nie voll, und die Sender eines abgezogenen Tuners
# bleiben fuer immer stehen.
from pluggytv.config import (tuner_gesehen_lesen,              # noqa: E402
                             tuner_gesehen_schreiben)
import time                                                    # noqa: E402

merker = ordner / "tuner-gesehen"
pruefe("ohne Datei gibt es keinen Zeitpunkt",
       tuner_gesehen_lesen(merker) == 0.0, repr(tuner_gesehen_lesen(merker)))

jetzt = time.time()
tuner_gesehen_schreiben(jetzt, merker)
pruefe("geschrieben und wiedergelesen",
       abs(tuner_gesehen_lesen(merker) - jetzt) < 1.5,
       "%.1f gegen %.1f" % (tuner_gesehen_lesen(merker), jetzt))

pruefe("die Datei ist winzig und lesbar",
       merker.read_text(encoding="utf-8").strip().isdigit(),
       repr(merker.read_text(encoding="utf-8")))

merker.write_text("kaputt", encoding="utf-8")
pruefe("unlesbarer Inhalt zaehlt wie kein Zeitpunkt",
       tuner_gesehen_lesen(merker) == 0.0, repr(tuner_gesehen_lesen(merker)))

# Und die Rechnung, auf die es ankommt: ein Zeitpunkt von vor zwei
# Stunden heisst, dass die Frist abgelaufen ist - auch wenn der Server
# seitdem zehnmal neu gestartet wurde.
tuner_gesehen_schreiben(time.time() - 7200, merker)
pruefe("ein zwei Stunden alter Merker loest aus",
       time.time() - tuner_gesehen_lesen(merker) >= 3600)
tuner_gesehen_schreiben(time.time() - 600, merker)
pruefe("ein zehn Minuten alter Merker loest nicht aus",
       time.time() - tuner_gesehen_lesen(merker) < 3600)


shutil.rmtree(ordner, ignore_errors=True)

if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("Ohne Tuner verschwinden seine Sender - und kommen mit ihm zurueck.")
