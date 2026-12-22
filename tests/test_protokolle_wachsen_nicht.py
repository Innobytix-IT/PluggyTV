#!/usr/bin/env python3
"""Protokolle wachsen nicht unbegrenzt: acht Wochen, dann ueberschrieben.

DER ANLASS, am 22.12.2026

Der Anwender: "achte bitte darauf das die Protokolle und logs nicht
unendlich anwachsen und auf lange sicht platz verbrauchen" - und kurz
darauf die Regel: "alle Protokolle und logs sollen maximal 8 wochen
aufgehoben und dann durch den jeweils neusten eintrag ueberschrieben
werden".

Gemessen lagen auf der Box:

    1,1 MB   /home/pluggy/pluggytv/pluggytv.log   ungedeckt
    2,1 MB   diagnose.log + drei Generationen     unkomprimiert
    1,4 MB   chrome.log + drei Generationen       gedeckt
    164 KB   chromium.log                         ungedeckt
    150 KB   wlan-beobachtung.log                 ungedeckt

Die erste Zeile der 1,1-MB-Datei meldete noch "Eingabe-Backend:
Windows (SendInput)" - sie stammte aus der Zeit vor dem Umzug auf die
Box und war nie gedreht worden.

ZWEI HAELFTEN, EINE ZAHL

Die Grenze steht an zwei Stellen, und sie muessen uebereinstimmen:

  * pluggytv/__main__.py dreht das eigene Protokoll selbst. Das ist
    Absicht - unter Windows und macOS gibt es kein logrotate.
  * box/logrotate-pluggytv deckt ab, was die Shell mit ">>" schreibt,
    wovon das Programm nichts weiss.

Keine Datei darf in BEIDEN stehen: Zwei Dreher auf derselben Datei
kaemen sich in die Quere - der eine benennt um, der andere schreibt
weiter in den alten Dateiknoten.

UND DAS DATUM

Acht Wochen in einem Protokoll ohne Datum sind acht Wochen
Raetselraten. Am selben Tag habe ich eine Zeile "16:03" mit der
Uhrzeit von jetzt verglichen und 47 Minuten lang eine voellig gesunde
Aufnahme fuer haengengeblieben gehalten - sie stand in UTC, und die
Zeile trug kein Datum. In der Datei steht es jetzt, in der Konsole
weiter nicht.
"""
from __future__ import annotations

import logging
import logging.handlers
import re
import shutil
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


def bloecke(text):
    """Die logrotate-Bloecke als (Dateien, Einstellungen) lesen."""
    ohne = re.sub(r"^\s*#.*$", "", text, flags=re.M)
    gefunden = []
    for roh in re.finditer(r"((?:[^\s{}]+\s*)+)\{([^}]*)\}", ohne):
        dateien = roh.group(1).split()
        zeilen = [z.strip() for z in roh.group(2).strip().splitlines()
                  if z.strip()]
        einstellungen = {}
        for z in zeilen:
            teile = z.split(None, 1)
            einstellungen[teile[0]] = teile[1] if len(teile) > 1 else True
        gefunden.append((dateien, einstellungen))
    return gefunden


def main():
    print("--- Die Zahl steht im Code ---")

    from pluggytv import __main__ as hauptmodul
    wochen = getattr(hauptmodul, "WOCHEN_AUFHEBEN", None)
    pruefe("WOCHEN_AUFHEBEN gibt es", wochen is not None)
    pruefe("  und sie ist 8", wochen == 8, repr(wochen))

    print("--- Das eigene Protokoll dreht sich selbst ---")

    quelle = (WURZEL / "pluggytv" / "__main__.py").read_text(encoding="utf-8")
    pruefe("TimedRotatingFileHandler statt FileHandler",
           "TimedRotatingFileHandler" in quelle)
    pruefe("  kein nackter FileHandler mehr",
           "logging.FileHandler(" not in quelle)
    pruefe("  woechentlich (when=\"W0\")", 'when="W0"' in quelle)
    pruefe("  backupCount nimmt die Konstante",
           "backupCount=WOCHEN_AUFHEBEN" in quelle)
    pruefe("  logging.handlers ist importiert",
           "import logging.handlers" in quelle)

    print("--- Und es wirkt wirklich, nicht nur im Text ---")

    # SETUP_LOGGING WIRKLICH AUFRUFEN, nicht nachbauen.
    #
    # Ein erster Anlauf baute den Handler hier selbst - mit demselben
    # datefmt, den der Code haben sollte. Die Gegenprobe "Datum aus
    # der Datei entfernt" blieb dann gruen: die Pruefung las ihre
    # eigene Einstellung ab, nicht die des Programms. Derselbe Fehler
    # wie am Vormittag bei den Aufnahmen, wo die Pruefung dieselbe
    # Erfindung verwendete wie der Code.
    #
    # Also: app_dir() umbiegen, setup_logging() laufen lassen, eine
    # Zeile schreiben und nachsehen, was auf der Platte steht.
    ordner = Path(tempfile.mkdtemp(prefix="pluggytv-prot-"))
    wurzel = logging.getLogger()
    alte_handler = wurzel.handlers[:]
    altes_level = wurzel.level
    echtes_app_dir = hauptmodul.app_dir
    try:
        wurzel.handlers = []
        hauptmodul.app_dir = lambda: ordner        # type: ignore
        hauptmodul.setup_logging(False)

        gebaut = [h for h in wurzel.handlers
                  if isinstance(h, logging.handlers.TimedRotatingFileHandler)]
        pruefe("setup_logging haengt einen Dreher an", len(gebaut) == 1,
               f"{len(gebaut)} gefunden")

        logging.getLogger("pluggytv.pruefung").info("Testzeile")
        for h in wurzel.handlers:
            h.flush()
        geschrieben = (ordner / "pluggytv.log").read_text(
            encoding="utf-8").strip()

        pruefe("die Zeile traegt ein Datum",
               bool(re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} ",
                             geschrieben)), repr(geschrieben[:40]))
        if gebaut:
            pruefe("  acht Generationen eingestellt",
                   gebaut[0].backupCount == 8, repr(gebaut[0].backupCount))
            pruefe("  woechentlich", gebaut[0].when == "W0",
                   repr(gebaut[0].when))
    finally:
        for h in wurzel.handlers:
            try:
                h.close()
            except Exception:
                pass
        wurzel.handlers = alte_handler
        wurzel.level = altes_level
        hauptmodul.app_dir = echtes_app_dir        # type: ignore
        shutil.rmtree(ordner, ignore_errors=True)

    print("--- Die Konsole bleibt kurz ---")

    pruefe("basicConfig schreibt weiter ohne Datum",
           'datefmt="%H:%M:%S"' in quelle)

    print("--- logrotate deckt den Rest ---")

    lr = (WURZEL / "box" / "logrotate-pluggytv").read_text(encoding="utf-8")
    gruppen = bloecke(lr)
    pruefe("zwei Bloecke", len(gruppen) == 2, f"{len(gruppen)}")

    alle_dateien = []
    for dateien, einst in gruppen:
        alle_dateien += dateien
        name = Path(dateien[0]).name
        behalten = int(einst.get("rotate", 0))
        takt = ("weekly" if "weekly" in einst
                else "daily" if "daily" in einst else "?")
        wochen_echt = (behalten if takt == "weekly"
                       else behalten / 7 if takt == "daily" else 0)
        pruefe(f"  {name}: {takt}, rotate {behalten} = "
               f"{wochen_echt:.0f} Wochen",
               abs(wochen_echt - 8) < 0.5, f"{wochen_echt:.1f} Wochen")
        pruefe(f"    {name}: dateext gesetzt", "dateext" in einst)
        pruefe(f"    {name}: copytruncate", "copytruncate" in einst)

    print("--- Keine Datei wird zweimal gedreht ---")

    # Das Programm dreht app_dir()/pluggytv.log selbst. Stuende sie
    # auch in logrotate, kaemen sich zwei Dreher in die Quere.
    pruefe("pluggytv/pluggytv.log steht NICHT in logrotate",
           not any("pluggytv/pluggytv.log" in d for d in alle_dateien),
           "; ".join(d for d in alle_dateien if "pluggytv/" in d))
    pruefe("  und keine Datei steht in beiden Bloecken",
           len(alle_dateien) == len(set(alle_dateien)),
           "; ".join(sorted({d for d in alle_dateien
                             if alle_dateien.count(d) > 1})))

    print("--- Die lebenden Protokolle der Box sind gedeckt ---")

    # Am 22.12.2026 auf der Box gemessen: diese schreiben noch - bis
    # auf chromium.log, das am selben Tag geloescht wurde (62 Tage
    # alt, aus einer Chromium-Installation vor dem Wechsel auf
    # Chrome). Es bleibt VORSORGLICH in der Regel: "missingok" faengt
    # die fehlende Datei ab, und wer auf einer anderen Box Chromium
    # einsetzt, hat die Grenze dann schon.
    # ton.log kam am 22.12.2026 dazu. Es sah nach totem Rest aus -
    # 1,6 KB, und ich wollte es loeschen -, aber pluggytv-start.sh
    # schreibt bei jedem Systemstart eine Zeile hinein. Gefunden nur,
    # weil die Suche vor dem Loeschen auch die Skripte durchging; das
    # Skript schreibt "$HOME/ton.log", nicht den vollen Pfad.
    lebend = ["pluggytv.log", "chrome.log", "chromium.log",
              "bildschirm.log", "wlan-beobachtung.log", "diagnose.log",
              "ton.log"]
    for name in lebend:
        pruefe(f"  {name}",
               any(Path(d).name == name for d in alle_dateien))

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
