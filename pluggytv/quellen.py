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


def _entfern_schluessel(adresse: str) -> str:
    """Vergleichsform NUR fuer das Entfernen.

    vergleich() vergleicht Adressen als Text, und das soll so bleiben:
    Beim Einlesen vom Stick ist jede Abweichung eine eigene Seite, und
    das ist die sichere Annahme.

    Beim Entfernen ist Strenge falsch. Wer eine Adresse aus einem
    Protokoll abschreibt, bringt manchmal einen Schraegstrich zu viel
    oder zu wenig mit - und ein Loeschbefehl, der dann schweigend
    nichts tut, ist schlimmer als einer, der etwas findet.
    """
    kurz = adresse.strip().rstrip("/")
    for vorne in ("https://", "http://"):
        if kurz.lower().startswith(vorne):
            kurz = kurz[len(vorne):]
            break
    return kurz.lower().removeprefix("www.")


def entfernen(pfad: Path, weg: list[str],
              anlass: str = "entfernen") -> dict:
    """Einzelne Seiten aus der Quellenliste nehmen.

    Der Anlass, am 12.12.2026: Die Suche meldete

        Quellensuche 19/19: https://lolmt2.com/ - nichts
        (keine Playlist im Quelltext)

    Diese Seite kostete bei jedem Durchlauf eine Abfrage und lieferte
    nichts. Entfernen liess sie sich nur, indem man die ganze Liste
    vom Stick ersetzte - fuer eine einzelne Zeile ein grober Weg.

    Verglichen wird nach demselben Schluessel wie ueberall sonst,
    damit "https://x.test/" und "x.test" dieselbe Seite sind.
    """
    alte = lesen(pfad)
    raus = {_entfern_schluessel(a) for a in weg if a.strip()}
    if not raus:
        return {"entfernt": 0, "nachher": len(alte), "gesichert": None,
                "nicht_gefunden": []}

    bleibt = [a for a in alte if _entfern_schluessel(a) not in raus]
    getroffen = {_entfern_schluessel(a) for a in alte if _entfern_schluessel(a) in raus}

    bericht = {"entfernt": len(alte) - len(bleibt),
               "nachher": len(bleibt),
               "nicht_gefunden": sorted(raus - getroffen),
               "gesichert": None}
    if not bericht["entfernt"]:
        # Nichts gefunden heisst nichts anfassen - und schon gar keine
        # Sicherung anlegen, die nur Platz kostet.
        return bericht

    kopie = sichern(pfad, anlass)
    schreiben(pfad, bleibt)
    bericht["gesichert"] = kopie.name if kopie else None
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
