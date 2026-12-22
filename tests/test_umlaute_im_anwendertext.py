#!/usr/bin/env python3
"""Was der Anwender liest, stimmt: Umlaute und Uhrzeiten.

Zwei Fehlerarten, ein Thema — beide sind Dinge, die auf dem Schirm
falsch ankommen, obwohl der Code dahinter richtig rechnet.

DER ANLASS, am 22.12.2026

Im Abschaltdialog stand „1 Aufnahme **laeuft** gerade". Der Anwender hat
es fotografiert. Der Satz kommt aus `abschalten.was_faellt_aus()`, und
dort hatte ich die Schreibweise des Quelltexts fortgesetzt, statt in den
Anwendertext zu wechseln.

DIE REGEL DIESES PROJEKTS

Kommentare, Docstrings, Protokollzeilen und Bezeichner schreiben
`ae/oe/ue` — das hält den Quelltext frei von Zeichensatzfragen, und auf
der Box liest sie ohnehin niemand. **Alles, was auf einem Schirm
erscheint, schreibt Umlaute.** Die Grenze verläuft nicht zwischen
Dateien, sondern innerhalb einer Zeile: dieselbe Funktion kann beides
enthalten, und genau dort rutscht es.

WIE HIER GEPRUEFT WIRD

Nicht mit einer Zeichenregel („enthält ae"): „neue", „Auswahl" und
„Dauer" wären Fehlalarm. Geprüft wird gegen eine Liste von Wörtern, die
es im Deutschen nur mit Umlaut gibt — `laeuft`, `moeglich`, `fuer`,
`naechste` und so fort. Jedes davon in einem Anwendertext ist ein Fehler.

Welche Zeichenketten Anwendertexte sind, entscheidet nicht die Datei,
sondern der Weg: alles, was die Oberfläche anzeigt. Geprüft werden
deshalb die Rückgaben der Funktionen, die Sätze für den Schirm bauen,
und die sichtbaren Texte der Vorlagen.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import abschalten                        # noqa: E402

#: Woerter, die es im Deutschen nur mit Umlaut gibt.
#:
#: Bewusst keine Zeichenregel: "neue", "Auswahl", "Dauer", "Feuer" und
#: "Steuerkreuz" enthalten ae/oe/ue voellig zu Recht. Diese Liste
#: dagegen trifft nur Umschrift.
UMSCHRIFT = [
    "laeuft", "laufen gerade",  # das zweite nur zur Vollstaendigkeit
    "moeglich", "fuer", "naechst", "zurueck", "ueber", "muessen",
    "koennen", "koennte", "waehrend", "waere", "haette", "bestaetig",
    "zaehl", "stuende", "gehoert", "oeffnen", "schliess", "hoer",
    "groesse", "aendern", "aenderung", "praefix", "verzoeger",
]
# "laufen gerade" ist kein Umschriftfehler - wieder streichen.
UMSCHRIFT.remove("laufen gerade")
# "schliess" und "groesse" treffen auch "schliessen"/"Groesse", die als
# Umschrift von "schließen"/"Größe" ebenfalls falsch waeren.

MUSTER = re.compile("|".join(UMSCHRIFT), re.I)

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


def sauber(name, text):
    """Ein Anwendertext darf keine Umschrift enthalten."""
    treffer = MUSTER.search(text or "")
    pruefe(f"  {name}", treffer is None,
           f"{text!r} enthaelt {treffer.group(0)!r}" if treffer else "")


JETZT = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)


def spaeter(h):
    return (JETZT + timedelta(hours=h)).isoformat()


def main():
    print("--- Die Saetze des Abschaltdialogs ---")

    # Jede Lage durchspielen, die einen Satz erzeugt. Genau hier stand
    # am 22.12.2026 "1 Aufnahme laeuft gerade".
    lagen = {
        "eine laeuft": {"jobs": [{"status": "laeuft"}]},
        "zwei laufen": {"jobs": [{"status": "laeuft"}, {"status": "laeuft"}]},
        "eine vorgemerkt": {"jobs": [{"status": "geplant",
                                      "start": spaeter(2)}]},
        "drei vorgemerkt": {"jobs": [{"status": "geplant", "start": spaeter(i)}
                                     for i in (1, 2, 3)]},
        "alles zusammen": {"jobs": [{"status": "laeuft"},
                                    {"status": "geplant", "start": spaeter(2)}]},
    }
    for name, auf in lagen.items():
        erg = abschalten.was_faellt_aus(auf, {}, JETZT)
        sauber(name, erg["satz"])

    # Mit Erinnerungen - der Satz wird dort laenger.
    mit = abschalten.was_faellt_aus(
        {"jobs": [{"status": "laeuft"}]},
        {"reminders": [{"start": spaeter(1)}, {"start": spaeter(2)}]}, JETZT)
    sauber("mit Erinnerungen", mit["satz"])

    print("--- Zeiten: eindeutig geliefert, vor Ort gerechnet ---")

    # Die Falle, in die ich am 22.12.2026 selbst getappt bin.
    #
    # Ein Auftrag mit start "2026-12-22T16:03:00+00:00" ist fuer 17:03
    # deutscher Zeit vorgemerkt. Ich habe die Ziffern [11:16] roh
    # herausgeschnitten, mit der Ortszeit der Box verglichen - und
    # 47 Minuten lang eine voellig gesunde Vormerkung fuer eine
    # haengengebliebene gehalten.
    #
    # Richtig ist, was der Code tut: abschalten.py liefert ISO MIT
    # Zone, remote.js rechnet mit toLocaleTimeString() in die Zeit des
    # Geraets um, das vor dem Anwender liegt. Faellt eines von beiden
    # weg, ist jede Anzeige um den Zonenversatz daneben.
    erg = abschalten.was_faellt_aus(
        {"jobs": [{"status": "geplant", "start": spaeter(2)}]}, {}, JETZT)
    pruefe("  naechstes traegt eine Zonenangabe",
           erg["naechstes"].endswith(("+00:00", "Z")) or "+" in erg["naechstes"][10:],
           repr(erg["naechstes"]))
    pruefe("  und der Posten auch",
           "+" in erg["posten"][0]["start"][10:]
           or erg["posten"][0]["start"].endswith("Z"),
           repr(erg["posten"][0]["start"]))

    js_quelle = (WURZEL / "pluggytv" / "web" / "static" / "js"
                 / "remote.js").read_text(encoding="utf-8")
    anfang = js_quelle.find("const Abschalten = {")
    ende = js_quelle.find("const Stick = {", anfang)
    abschnitt = js_quelle[anfang:ende] if anfang >= 0 else ""
    pruefe("  die Anzeige rechnet um (toLocaleTimeString)",
           "toLocaleTimeString" in abschnitt)
    pruefe("  und schneidet keine Ziffern heraus",
           ".slice(11" not in abschnitt and ".substr(11" not in abschnitt
           and ".substring(11" not in abschnitt)

    print("--- Die Absagen, die auf dem Schirm landen ---")

    # Die zweite Rueckgabe geht als "error" an die Fernbedienung und
    # wird dort angezeigt - sie ist ein Anwendertext.
    sauber("ohne Bestaetigung", abschalten.ausfuehren("aus")[1])
    sauber("unbekannter Weg", abschalten.ausfuehren("murks",
                                                    bestaetigt=True)[1])
    sauber("moeglich()", abschalten.moeglich()[1])

    # Der Fehlertext von moeglich() entsteht nur auf einem System ohne
    # hinterlegten Weg - hier also nie. Ein erster Anlauf prueffte ihn
    # deshalb gar nicht: "Kein Weg fuer ..." blieb gruen, obwohl die
    # Umschrift darin stand. Also das System vortaeuschen.
    echtes_system = abschalten.platform.system
    try:
        abschalten.platform.system = lambda: "Plan9"      # type: ignore
        ok, grund = abschalten.moeglich()
        pruefe("  auf unbekanntem System abgelehnt", not ok, f"ok={ok}")
        sauber("  und die Absage traegt Umlaute", grund)
    finally:
        abschalten.platform.system = echtes_system        # type: ignore

    print("--- Die sichtbaren Texte der Fernbedienung ---")

    html = (WURZEL / "pluggytv" / "web" / "templates"
            / "remote.html").read_text(encoding="utf-8")
    # Kommentare heraus - die duerfen Umschrift tragen.
    ohne_kommentare = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    # Was zwischen den Tags steht, sieht der Anwender.
    sichtbar = re.findall(r">([^<>]{4,})<", ohne_kommentare)
    schlimm = []
    for stueck in sichtbar:
        t = stueck.strip()
        if not t or t.startswith("{"):
            continue
        treffer = MUSTER.search(t)
        if treffer:
            schlimm.append(f"{t[:40]!r} ({treffer.group(0)})")
    pruefe("kein Umschriftwort im sichtbaren Text",
           not schlimm, "; ".join(schlimm[:4]))

    print("--- Und die Meldungen BEIDER Skripte ---")

    # Nicht nur der Abschalten-Block.
    #
    # Ein erster Anlauf sah allein dorthin - und uebersah sieben
    # aeltere Stellen, die genau denselben Fehler trugen: "Suche
    # laeuft...", "Verbindung nicht moeglich", "Es laeuft kein
    # Sender", dreimal "... nicht moeglich" und "Suche schliessen".
    # Der Fehler ist eine Klasse, kein Einzelfall, also wird die
    # Klasse geprueft.
    quellen = {
        "remote.js": (WURZEL / "pluggytv" / "web" / "static" / "js"
                      / "remote.js").read_text(encoding="utf-8"),
        "tv.js": (WURZEL / "pluggytv" / "web" / "static" / "js"
                  / "tv.js").read_text(encoding="utf-8"),
    }
    pruefe("beide Skripte gelesen", all(len(q) > 1000 for q in quellen.values()))
    ohne = ""
    for text in quellen.values():
        stueck = re.sub(r"//[^\n]*", "", text)
        ohne += re.sub(r"/\*.*?\*/", "", stueck, flags=re.S)
    # Nur ZUGEWIESENE Texte, nicht jede Zeichenkette.
    #
    # Zwei Anlaeufe lagen daneben. Der erste suchte alle Zeichenketten
    # ueber Zeilengrenzen hinweg und traf dadurch CODE - Bezeichner wie
    # schliessen() oder stand.moeglich, die voellig richtige Umschrift
    # tragen. Der zweite blieb in der Zeile und traf "laeuft", aber als
    # VERGLEICHSWERT: p.art === "laeuft" prueft gegen das Feld, das
    # abschalten.py liefert; angezeigt wird daneben "läuft".
    #
    # Ein Anwendertext ist, was in textContent landet oder in einem
    # toast steht. Genau danach wird gesucht.
    schlimm = []
    muster_zuweisung = re.compile(
        r'(?:textContent|placeholder|title)\s*=\s*"((?:[^"\\\n]|\\.)+)"'
        r'|toast\(\s*"((?:[^"\\\n]|\\.)+)"')
    for treffer_paar in muster_zuweisung.findall(ohne):
        t = next((x for x in treffer_paar if x), "")
        if not t:
            continue
        # \u00e4 und Freunde sind Umlaute, nur eben geschrieben.
        lesbar = t.encode().decode("unicode_escape")
        treffer = MUSTER.search(lesbar)
        if treffer:
            schlimm.append(f"{lesbar[:40]!r} ({treffer.group(0)})")
    pruefe("kein Umschriftwort in den Meldungen",
           not schlimm, "; ".join(schlimm[:4]))

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
