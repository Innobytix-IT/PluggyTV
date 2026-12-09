"""Den Fernseher ausschalten, ohne die Box auszuschalten.

Der Anwender am 09.12.2026: "besteht die moeglichkeit pluggyTV ueber die
fernbedienung abzuschalten so das die Smartphone Fernbedienung
allerdings trotzdem weiterhin funktioniert um pluggyTV wieder
einzuschalten?"

Das geht, weil die Fernbedienung gar nicht am Bild haengt: das Telefon
spricht mit dem Server, und der laeuft weiter, auch wenn der Fernseher
dunkel ist. Abgeschaltet wird nur das Bildsignal.

WAS DER FERNSEHER DAMIT MACHT, wurde am 09.12.2026 ausprobiert - 53
Sekunden ohne Signal, der Anwender sass davor:

    "Der Fernseher sagt 'Kein Signal' und dann faengt mein Fernseher
    bekanntlich nach einiger zeit an einen Countdown runter zu zaehlen
    und schaltet dann bei null ganz ab"

Das Abschalten des Signals ist also ein echtes Ausschalten, nur mit
Vorlauf. Daraus folgt die eine Grenze, die man kennen muss: solange der
Countdown laeuft, holt das Telefon das Bild sofort zurueck. Ist der
Fernseher bei null angekommen, holt es ihn NICHT zurueck - ein Geraet in
Bereitschaft wacht nicht auf, weil wieder ein Signal anliegt. Dafuer
braeuchte es CEC, und diese Box hat keins: cec-ctl ist zwar da, aber es
gibt kein /dev/cec, denn AMD-Grafikkerne bringen CEC nicht mit, und das
Bild laeuft ohnehin ueber DisplayPort.

Gleichzeitig gemessen, und nicht selbstverstaendlich: die HDMI-Tonsenke
verschwindet beim Abschalten NICHT, Chromes Tonstrom ueberlebt, und die
Aufloesung kommt beim Einschalten von selbst richtig zurueck.

    Tonsenken        vorher 2   waehrend aus 2   nachher 2
    Chrome-Tonstrom  vorher 1   waehrend aus 1   nachher 1
    Modus                                        1920x1080 60.00*+

DER GEGENSPIELER ist die Bildschirmwache in box/pluggytv-start.sh. Sie
schaltet alle zehn Sekunden jeden angeschlossenen, aber abgeschalteten
Ausgang wieder ein - dafuer ist sie gebaut, siehe den 640x480-Fehler vom
24.10.2026. Beim Versuch hat sie das Signal nach 53 Sekunden selbst
zurueckgeholt und damit bewiesen, dass sie es ernst meint.

Deshalb die Markierungsdatei: die Wache laesst den Bildschirm in Ruhe,
solange sie liegt. Sie VERFAELLT nach HOECHSTENS_SEKUNDEN, und das ist
kein Schmuck - ohne Verfall waere eine vergessene Markierung der
Zustand, in dem die Box nie wieder von selbst ein Bild zeigt. Genau in
diese Art Falle ist der 640x480-Fehler schon einmal gelaufen.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)

#: Liegt diese Datei, laesst die Bildschirmwache den Ausgang in Ruhe.
#:
#: Im Heimatverzeichnis und nicht neben channels.json, weil die Wache ein
#: Shell-Skript ist und dort "$HOME" kennt - nicht das Datenverzeichnis
#: des Programms.
MARKE = Path.home() / ".pluggytv-ruhe"

#: Nach dieser Zeit gilt die Markierung nicht mehr.
HOECHSTENS_SEKUNDEN = 12 * 3600

_VERBUNDEN = re.compile(r"^(\S+) connected", re.MULTILINE)


def verfuegbar() -> bool:
    """Laesst sich der Bildschirm hier ueberhaupt schalten?"""
    return bool(shutil.which("xrandr")) and bool(os.environ.get("DISPLAY"))


def ausgaenge() -> list[str]:
    """Die angeschlossenen Bildausgaenge, so wie xrandr sie nennt."""
    if not shutil.which("xrandr"):
        return []
    try:
        aus = subprocess.run(["xrandr", "--query"], capture_output=True,
                             text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("xrandr nicht befragbar: %s", exc)
        return []
    return _VERBUNDEN.findall(aus.stdout or "")


def gilt() -> bool:
    """Ist die Ruhe gerade in Kraft?

    Eine verfallene Markierung wird dabei gleich weggeraeumt - sonst
    bliebe sie liegen und niemand wuesste, ob sie noch etwas bedeutet.
    """
    try:
        alter = time.time() - MARKE.stat().st_mtime
    except OSError:
        return False
    if alter < HOECHSTENS_SEKUNDEN:
        return True
    try:
        MARKE.unlink()
        log.info("Ruhemarkierung war %.1f Stunden alt und ist verfallen",
                 alter / 3600)
    except OSError:                                    # pragma: no cover
        pass
    return False


def zustand() -> dict:
    """Was die Oberflaeche wissen muss."""
    an = gilt()
    seit = 0.0
    if an:
        try:
            seit = round(time.time() - MARKE.stat().st_mtime, 1)
        except OSError:                                # pragma: no cover
            pass
    return {"on": an, "seconds": seit, "available": verfuegbar(),
            "outputs": ausgaenge(), "expires_in":
                round(max(0.0, HOECHSTENS_SEKUNDEN - seit), 1) if an else 0.0}


def _schalten(an_lassen: bool) -> tuple[int, str]:
    """Alle angeschlossenen Ausgaenge schalten. Gibt (Anzahl, Fehler)."""
    liste = ausgaenge()
    if not liste:
        return 0, "kein angeschlossener Bildausgang gefunden"
    befehl = ["xrandr"]
    for name in liste:
        befehl += ["--output", name, "--auto" if an_lassen else "--off"]
    try:
        lauf = subprocess.run(befehl, capture_output=True, text=True,
                              timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 0, "xrandr fehlgeschlagen: %s" % exc
    if lauf.returncode != 0:
        return 0, (lauf.stderr or "xrandr meldet Fehler").strip()[:200]
    return len(liste), ""


def setzen(an: bool) -> tuple[bool, str]:
    """Ruhe einschalten oder beenden. Gibt (gelungen, Meldung).

    DIE REIHENFOLGE IST NICHT BELIEBIG, und beide Male faellt sie zur
    sicheren Seite - also dahin, wo wieder ein Bild entsteht:

    Beim Einschalten wird ZUERST der Ausgang abgeschaltet und erst bei
    Erfolg die Markierung geschrieben. Scheitert xrandr, bleibt alles
    wie es war; eine Markierung ohne dunklen Schirm waere ein halber
    Zustand, den niemand sieht und der die Wache lahmlegt.

    Beim Ausschalten wird ZUERST die Markierung entfernt und dann
    eingeschaltet. Scheitert xrandr dabei, holt die Wache das Bild
    binnen zehn Sekunden selbst zurueck - sie darf dafuer nur nicht
    mehr gefesselt sein.
    """
    if not verfuegbar():
        return False, ("Bildschirm laesst sich hier nicht schalten "
                       "(xrandr oder DISPLAY fehlt)")

    if an:
        anzahl, fehler = _schalten(False)
        if fehler:
            log.warning("Ruhe nicht moeglich: %s", fehler)
            return False, fehler
        try:
            MARKE.write_text("%d\n" % int(time.time()), encoding="utf-8")
        except OSError as exc:
            # Markierung ging nicht - dann den Schirm wieder an, sonst
            # schaltet die Wache ihn ohnehin gleich ein und niemand
            # versteht, warum es geblinkt hat.
            _schalten(True)
            return False, "Markierung nicht schreibbar: %s" % exc
        log.info("Ruhe: %d Bildausgang/-aenge abgeschaltet", anzahl)
        return True, "%d Ausgang/Ausgaenge abgeschaltet" % anzahl

    try:
        MARKE.unlink(missing_ok=True)
    except OSError as exc:                             # pragma: no cover
        log.warning("Ruhemarkierung nicht entfernbar: %s", exc)
    anzahl, fehler = _schalten(True)
    if fehler:
        # Kein Rueckgabefehler: die Wache richtet es gleich. Gemeldet
        # wird es trotzdem, damit es im Protokoll steht.
        log.warning("Einschalten ueber xrandr misslang (%s) - die "
                    "Bildschirmwache uebernimmt", fehler)
        return True, "Bildschirmwache schaltet ein"
    log.info("Ruhe beendet: %d Bildausgang/-aenge eingeschaltet", anzahl)
    return True, "%d Ausgang/Ausgaenge eingeschaltet" % anzahl
