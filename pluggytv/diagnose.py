"""Ein rollendes Protokoll der letzten Tage - fuer die Fehlersuche.

Vom Anwender angestossen: "koennen wir nicht eine log einfuegen welches
immer die letzten 3 Tage protokolliert? das wuerde bei debuggen
helfen."

DAS PROBLEM, DAS ES LOEST

Am 12.12.2026 fragte er: "was stimmt mit bibel TV nicht?" Um das zu
beantworten, musste ich die laufende Seite ausfragen - und fand einen
Puffer von 0,1 Sekunden. Haette er zwei Stunden spaeter gefragt, waere
nichts mehr zu finden gewesen.

Was in diesem Protokoll steht, kann man hinterher noch lesen.

WARUM DER SCHLECHTESTE WERT UND NICHT DER LETZTE

Ein Aussetzer dauert zwei Sekunden. Zwischen zwei Messungen im
Zwanzigsekundentakt waere er unsichtbar - die Seite laeuft davor und
danach einwandfrei. Die Portalseite misst deshalb oft und meldet, was
im Zeitraum am schlimmsten war: der kleinste Puffer, der niedrigste
Bereitschaftsgrad, die Zahl der Stockungen.

Ein Mittelwert waere hier das falsche Werkzeug. Gesucht wird nicht,
wie es im Schnitt lief, sondern ob es irgendwann stand.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

log = logging.getLogger(__name__)

#: Name der Datei. Liegt neben den anderen Protokollen, damit logrotate
#: sie mit denselben Regeln findet.
DATEINAME = "diagnose.log"

#: Haertegrenze, falls logrotate einmal nicht laeuft. Ohne sie koennte
#: eine Box, die jahrelang durchlaeuft, ihre Platte vollschreiben - und
#: ein Diagnosewerkzeug, das das Geraet lahmlegt, waere ein schlechter
#: Scherz.
HOECHSTGROESSE = 40 * 1024 * 1024


def pfad(ordner: Path | None = None) -> Path:
    if ordner is None:
        ordner = Path.home()
    return Path(ordner) / DATEINAME


def _last() -> str:
    try:
        with open("/proc/loadavg", encoding="ascii") as datei:
            return datei.read().split()[0]
    except OSError:
        return "?"


def _speicher_frei() -> str:
    """Freier Arbeitsspeicher in Prozent."""
    try:
        werte = {}
        with open("/proc/meminfo", encoding="ascii") as datei:
            for zeile in datei:
                teile = zeile.split()
                if len(teile) >= 2 and teile[0].rstrip(":") in (
                        "MemTotal", "MemAvailable"):
                    werte[teile[0].rstrip(":")] = int(teile[1])
        if werte.get("MemTotal"):
            return "%d" % (100 * werte.get("MemAvailable", 0)
                           / werte["MemTotal"])
    except (OSError, ValueError):
        pass
    return "?"


def _temperatur() -> str:
    """Hoechste gemeldete Temperatur in Grad, oder '?'."""
    hoch = None
    try:
        for name in os.listdir("/sys/class/thermal"):
            if not name.startswith("thermal_zone"):
                continue
            try:
                with open("/sys/class/thermal/%s/temp" % name,
                          encoding="ascii") as datei:
                    grad = int(datei.read().strip()) / 1000.0
            except (OSError, ValueError):
                continue
            if 0 < grad < 150 and (hoch is None or grad > hoch):
                hoch = grad
    except OSError:
        pass
    return "%.0f" % hoch if hoch is not None else "?"


def _ffmpeg_zahl() -> str:
    """Wie viele ffmpeg laufen - der Entflechter ist der teuerste Posten."""
    try:
        zahl = 0
        for eintrag in os.listdir("/proc"):
            if not eintrag.isdigit():
                continue
            try:
                with open("/proc/%s/comm" % eintrag, encoding="ascii") as d:
                    if d.read().strip() == "ffmpeg":
                        zahl += 1
            except OSError:
                continue
        return str(zahl)
    except OSError:
        return "?"


def zeile_bauen(melde: dict) -> str:
    """Aus der Meldung der Portalseite und den Zahlen der Box eine Zeile.

    Schluessel=Wert, damit sich das Protokoll mit grep durchsuchen
    laesst - und trotzdem von einem Menschen lesbar bleibt.
    """
    def h(schluessel, vorgabe="?"):
        wert = melde.get(schluessel)
        return vorgabe if wert is None else wert

    teile = [
        time.strftime("%Y-%m-%d %H:%M:%S"),
        " %-18s" % str(h("sender", "-"))[:18],
        "bereit=%s" % h("bereit"),
        "puffer=%ss" % h("puffer"),
        "stock=%s" % h("stockungen", 0),
        "bilder=%s" % h("bilder"),
        "verworfen=%s" % h("verworfen"),
    ]
    if melde.get("anteil") is not None:
        teile.append("(%s%%)" % melde["anteil"])
    if melde.get("aufloesung"):
        teile.append(str(melde["aufloesung"]))
    if melde.get("tempo") not in (None, 1, 1.0):
        teile.append("tempo=%s" % melde["tempo"])
    if melde.get("ruhe"):
        teile.append("RUHE")
    if melde.get("kein_bild"):
        teile.append("KEIN-BILD")
    if melde.get("umleiter"):
        teile.append("umleiter")

    teile.append("| last=%s" % _last())
    teile.append("ffmpeg=%s" % _ffmpeg_zahl())
    teile.append("ram=%s%%" % _speicher_frei())
    temp = _temperatur()
    if temp != "?":
        teile.append("temp=%s" % temp)
    return " ".join(teile)


def schreiben(melde: dict, ordner: Path | None = None) -> bool:
    """Eine Zeile anhaengen. Fehler sind hier nie einen Absturz wert."""
    ziel = pfad(ordner)
    try:
        # Die Haertegrenze: lieber von vorn anfangen als die Platte
        # fuellen. Der aeltere Teil wandert einmal beiseite, damit nicht
        # alles auf einen Schlag weg ist.
        try:
            if ziel.stat().st_size > HOECHSTGROESSE:
                ziel.replace(ziel.with_suffix(".log.voll"))
        except FileNotFoundError:
            pass
        with open(ziel, "a", encoding="utf-8") as datei:
            datei.write(zeile_bauen(melde) + "\n")
        return True
    except OSError as fehler:
        log.debug("Diagnoseprotokoll nicht schreibbar: %s", fehler)
        return False
