"""Die Quellenliste: welche Seiten das Suchwerkzeug abklappern soll.

Nicht zu verwechseln mit der Senderliste. In der Senderliste stehen
fertige Stroeme, hier stehen die SEITEN, auf denen nach einem Strom
gesucht wird. Die eine ist das Ergebnis, die andere die Aufgabe.

Der Weg ist derselbe wie bei der Senderliste und soll sich auch so
anfuehlen: Stick anstecken, Vorschau ansehen, "Ergaenzen" oder
"Ersetzen" druecken. Gesichert wird vorher, aus demselben Grund wie in
channels.py - am 30.11.2026 hat ein Durchlauf eine Liste zerlegt, und
zum Zurueckholen gab es nichts.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

#: Wie viele Sicherungen aufbewahrt werden. Dieselbe Zahl wie bei den
#: Senderlisten; eine zweite Regel waere nur eine zweite Stelle, an der
#: man sie aendern muss.
SICHERUNGEN = 10

#: Eine Seitenadresse, grosszuegig: alles, was mit http(s):// anfaengt
#: und kein Leerzeichen enthaelt.
_ADRESSE = re.compile(r"^https?://\S+$", re.IGNORECASE)


def dateipfad(datenort: Path) -> Path:
    """Wo die Liste auf der Box liegt - neben channels.json."""
    return datenort / "quellen.txt"


def aus_text(text: str) -> list[str]:
    """Die Adressen aus einer Datei holen.

    Leerzeilen und Kommentare fallen weg, Dubletten auch - aber die
    Reihenfolge bleibt. Sie ist nicht beliebig: Der Anwender sortiert
    seine Liste nach Sendern, und in dieser Reihenfolge landen sie
    spaeter in der Senderliste.
    """
    gesehen: set[str] = set()
    adressen: list[str] = []
    for roh in text.splitlines():
        zeile = roh.strip().lstrip("\ufeff")
        if not zeile or zeile.startswith("#"):
            continue
        if not _ADRESSE.match(zeile):
            continue
        if zeile in gesehen:
            continue
        gesehen.add(zeile)
        adressen.append(zeile)
    return adressen


def lesen(pfad: Path) -> list[str]:
    """Die gespeicherte Liste, oder eine leere, wenn es noch keine gibt."""
    try:
        return aus_text(pfad.read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        return []
    except OSError as fehler:
        log.warning("Quellenliste nicht lesbar: %s", fehler)
        return []


def vergleich(neue: list[str], alte: list[str]) -> dict:
    """Was wuerde passieren? Ohne irgendetwas zu tun.

    Dieselbe Frage wie bei der Senderliste, und aus demselben Grund:
    Am 10.12.2026 standen auf der Fernbedienung zwei Knoepfe, von denen
    der eine nichts tat und der andere zu viel. Was ein Knopf anrichtet,
    muss vorher dranstehen.
    """
    alt_satz = set(alte)
    neu_satz = set(neue)
    return {
        "neu": [a for a in neue if a not in alt_satz],
        "bekannt": [a for a in neue if a in alt_satz],
        "wegfallend": [a for a in alte if a not in neu_satz],
        "vorher": len(alte),
        "auf_dem_stick": len(neue),
    }


def sichern(pfad: Path, anlass: str) -> Path | None:
    """Eine Kopie anlegen, bevor die Liste ueberschrieben wird."""
    if not pfad.is_file():
        return None
    stempel = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    ziel = pfad.with_name("quellen.backup-%s-%s.txt" % (anlass, stempel))
    try:
        ziel.write_bytes(pfad.read_bytes())
    except OSError as fehler:
        log.warning("Quellenliste nicht sicherbar: %s", fehler)
        return None
    _stutzen(pfad)
    return ziel


def _stutzen(pfad: Path) -> None:
    """Nur die juengsten SICHERUNGEN aufbewahren."""
    try:
        vorhanden = sorted(pfad.parent.glob("quellen.backup-*.txt"),
                           key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for alt in vorhanden[SICHERUNGEN:]:
        try:
            alt.unlink()
        except OSError:
            pass


def uebernehmen(pfad: Path, neue: list[str], ersetzen: bool = False,
                anlass: str = "stick") -> dict:
    """Die Liste vom Stick uebernehmen.

    ersetzen=False: Die neuen Adressen kommen hinten dran, bekannte
    bleiben an ihrer Stelle. Nichts geht verloren.

    ersetzen=True: Es gilt nur noch, was auf dem Stick steht.

    Gibt dieselben Zahlen zurueck wie vergleich(), damit sich hinterher
    nachlesen laesst, was wirklich passiert ist - und nicht nur, was
    angekuendigt war.
    """
    alte = lesen(pfad)
    bericht = vergleich(neue, alte)

    if ersetzen:
        ergebnis = list(neue)
    else:
        ergebnis = list(alte) + [a for a in neue if a not in set(alte)]

    kopie = sichern(pfad, anlass)
    schreiben(pfad, ergebnis)

    bericht["ersetzt"] = bool(ersetzen)
    bericht["nachher"] = len(ergebnis)
    bericht["gesichert"] = kopie.name if kopie else None
    bericht["entfernt"] = len(bericht["wegfallend"]) if ersetzen else 0
    return bericht


def schreiben(pfad: Path, adressen: list[str]) -> None:
    """Die Liste ablegen, mit einem Kopf, der erklaert, was sie ist."""
    kopf = [
        "# Quellenliste fuer PluggyTV.",
        "#",
        "# Hier stehen SEITEN, nicht Sender: Adressen, auf denen das",
        "# Suchwerkzeug nach einem Strom sucht. Das Ergebnis landet in",
        "# der Senderliste.",
        "#",
        "# Geschrieben am %s." % datetime.now().strftime("%d.%m.%Y %H:%M"),
        "",
    ]
    inhalt = "\n".join(kopf + list(adressen)) + "\n"
    pfad.write_text(inhalt, encoding="utf-8")
