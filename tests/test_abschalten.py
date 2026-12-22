#!/usr/bin/env python3
"""Herunterfahren und Neustarten - und die Rückfrage davor.

DER AUFTRAG, am 22.12.2026

Der Anwender: *"vielleicht sollte man im Menü noch 'Herunterfahren' und
'Neustarten' hinzufügen. Allerdings sollte der Hinweis auf der
Fernbedienung auf poppen, dass eine ausgeschaltete Box keine geplanten
Aufnahmen Starten kann."*

WAS HIER WIRKLICH GEPRUEFT WIRD

Die Sicherheitsregel, und zwar durch AUSFUEHREN: ausfuehren() wird mit
einer Attrappe anstelle von subprocess.Popen aufgerufen, einmal ohne
und einmal mit Bestaetigung. Ohne darf die Attrappe NICHT angefasst
worden sein. Das ist der einzige Weg, das zu beweisen, ohne einen
Rechner abzuschalten - und ein Textvergleich im Quelltext waere hier zu
wenig: Wer die Abfrage versehentlich umdreht, haette sie weiterhin im
Text stehen.

Dazu die Rueckfrage selbst. Sie soll konkret sein - "2 Aufnahmen sind
vorgemerkt" statt eines allgemeinen Satzes, der nach dem dritten Mal
weggeklickt wird - und sie soll SCHWEIGEN, wenn nichts ansteht. Beides
wird an gestellten Lagen durchgespielt.
"""
from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv import abschalten                      # noqa: E402

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


JETZT = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)


def in_stunden(h):
    return (JETZT + timedelta(hours=h)).isoformat()


def main():
    print("--- Ohne Zusage geschieht NICHTS ---")

    # Eine Attrappe anstelle von Popen. Wird sie angefasst, waere auf
    # einem echten Rechner das Licht ausgegangen.
    class Attrappe:
        def __init__(self):
            self.aufrufe = []

        def __call__(self, befehl, **rest):
            self.aufrufe.append(befehl)
            return self

    echt = abschalten.subprocess.Popen
    attrappe = Attrappe()
    abschalten.subprocess.Popen = attrappe          # type: ignore
    try:
        ok, grund = abschalten.ausfuehren("aus")
        pruefe("ohne bestaetigt: abgelehnt", not ok, f"ok={ok}")
        pruefe("  mit Begruendung", "estaetigt" in grund, repr(grund))
        pruefe("  und NICHTS ausgefuehrt", not attrappe.aufrufe,
               f"{attrappe.aufrufe}")

        ok, grund = abschalten.ausfuehren("aus", bestaetigt=False)
        pruefe("bestaetigt=False: auch abgelehnt", not ok)
        pruefe("  und immer noch nichts ausgefuehrt", not attrappe.aufrufe,
               f"{attrappe.aufrufe}")

        print("--- Ein unbekannter Weg wird abgewiesen ---")

        for murks in ("", "halt", "poweroff", "AUS", "neu "):
            ok, _ = abschalten.ausfuehren(murks, bestaetigt=True)
            pruefe(f"  {murks!r} abgewiesen", not ok)
        pruefe("  und nichts ausgefuehrt", not attrappe.aufrufe,
               f"{attrappe.aufrufe}")

        print("--- Mit Zusage laeuft der richtige Befehl ---")

        moeglich, _ = abschalten.moeglich()
        if not moeglich:
            print("  (uebersprungen: auf diesem System kein Weg hinterlegt)")
        else:
            ok, grund = abschalten.ausfuehren("aus", bestaetigt=True)
            pruefe("herunterfahren laeuft an", ok, grund)
            pruefe("  genau ein Befehl", len(attrappe.aufrufe) == 1,
                   f"{attrappe.aufrufe}")
            if attrappe.aufrufe:
                befehl = attrappe.aufrufe[-1]
                erwartet = abschalten.BEFEHLE[abschalten.platform.system()]["aus"]
                pruefe("  und zwar der hinterlegte", befehl == erwartet,
                       f"{befehl} statt {erwartet}")

            ok, _ = abschalten.ausfuehren("neu", bestaetigt=True)
            pruefe("neu starten laeuft an", ok)
            if len(attrappe.aufrufe) >= 2:
                erwartet = abschalten.BEFEHLE[abschalten.platform.system()]["neu"]
                pruefe("  mit dem Neustart-Befehl",
                       attrappe.aufrufe[-1] == erwartet,
                       f"{attrappe.aufrufe[-1]}")
    finally:
        abschalten.subprocess.Popen = echt          # type: ignore

    print("--- Jedes System hat beide Wege ---")

    for system, wege in abschalten.BEFEHLE.items():
        pruefe(f"  {system}: aus und neu", set(wege) == {"aus", "neu"},
               f"{sorted(wege)}")
        pruefe(f"  {system}: die Befehle sind verschieden",
               wege["aus"] != wege["neu"],
               "sonst startet 'Herunterfahren' nur neu")

    print("--- Die Rueckfrage schweigt, wenn nichts ansteht ---")

    leer = abschalten.was_faellt_aus({}, {}, JETZT)
    pruefe("kein Satz", leer["satz"] == "", repr(leer["satz"]))
    pruefe("  kein Zeitpunkt", leer["naechstes"] == "")
    pruefe("  und alle Zahlen auf null",
           (leer["laeuft"], leer["geplant"], leer["erinnerungen"]) == (0, 0, 0))

    # Auch bei fehlenden Daten darf sie nicht stolpern - der Recorder
    # kann None sein, wenn der Dienst noch hochfaehrt.
    ohne = abschalten.was_faellt_aus(None, None, JETZT)
    pruefe("  und auch ohne Daten", ohne["satz"] == "")

    print("--- ... und wird konkret, wenn etwas ansteht ---")

    lagen = [
        ("eine laeuft",
         {"recordings": [{"status": "laeuft"}]}, {},
         ["1 Aufnahme laeuft"], 0),
        ("zwei vorgemerkt",
         {"recordings": [{"status": "geplant", "start": in_stunden(2)},
                         {"status": "geplant", "start": in_stunden(4)}]}, {},
         ["2 Aufnahmen", "vorgemerkt"], 2),
        ("eine Erinnerung",
         {}, {"reminders": [{"start": in_stunden(1)}]},
         ["1 Erinnerung"], 1),
        ("alles zusammen",
         {"recordings": [{"status": "laeuft"},
                         {"status": "geplant", "start": in_stunden(3)}]},
         {"reminders": [{"start": in_stunden(1)}]},
         ["laeuft", "vorgemerkt", "Erinnerung", " und "], 1),
    ]
    for name, auf, erin, worte, stunden in lagen:
        erg = abschalten.was_faellt_aus(auf, erin, JETZT)
        for wort in worte:
            pruefe(f"  {name}: nennt {wort!r}", wort in erg["satz"],
                   repr(erg["satz"]))
        if stunden:
            pruefe(f"  {name}: naechstes in {stunden} h",
                   erg["naechstes"][:16] == in_stunden(stunden)[:16],
                   f"{erg['naechstes'][:16]} statt {in_stunden(stunden)[:16]}")

    print("--- Vergangenes faellt nicht aus ---")

    # Eine Erinnerung von gestern ist vorbei, nicht gefaehrdet. Ohne
    # diese Grenze zaehlte die Rueckfrage jede alte Vormerkung mit und
    # waere nach einer Woche dauerhaft rot.
    alt = abschalten.was_faellt_aus(
        {}, {"reminders": [{"start": in_stunden(-5)},
                           {"start": in_stunden(-1)}]}, JETZT)
    pruefe("alte Erinnerungen zaehlen nicht", alt["satz"] == "",
           repr(alt["satz"]))

    gemischt = abschalten.was_faellt_aus(
        {}, {"reminders": [{"start": in_stunden(-5)},
                           {"start": in_stunden(3)}]}, JETZT)
    pruefe("  die kuenftige schon", "1 Erinnerung" in gemischt["satz"],
           repr(gemischt["satz"]))

    print("--- Kaputte Zeitangaben werfen nichts um ---")

    for murks in ("", None, "morgen", "2026-13-45", 42):
        erg = abschalten.was_faellt_aus(
            {"recordings": [{"status": "geplant", "start": murks}]}, {}, JETZT)
        pruefe(f"  start={murks!r}", erg["geplant"] == 1
               and erg["naechstes"] == "",
               f"{erg}")

    print("--- Die Fernbedienung fragt zurueck, bevor sie schickt ---")

    html = (Path(__file__).resolve().parent.parent / "pluggytv" / "web"
            / "templates" / "remote.html").read_text(encoding="utf-8")
    js = (Path(__file__).resolve().parent.parent / "pluggytv" / "web"
          / "static" / "js" / "remote.js").read_text(encoding="utf-8")

    for kennung in ("box-aus", "box-neu", "aus-sheet", "aus-ja",
                    "aus-abbrechen", "aus-warnung"):
        pruefe(f"  {kennung} im HTML", f'id="{kennung}"' in html)

    pruefe("beide Zeilen stehen im Menue",
           html.find('id="box-aus"') > html.find('<div id="menu-sheet"')
           and html.find('id="box-aus"') < html.find('<div id="pair-sheet"'))

    pruefe("der Knopf heisst 'Abschalten'",
           '>Abschalten</button>' in html.replace("\r\n", "\n"),
           "so hat der Anwender ihn genannt")
    pruefe("  und daneben steht 'Abbrechen'",
           '>Abbrechen</button>' in html.replace("\r\n", "\n"))

    # Das Entscheidende: bestaetigt wird NUR in los() gesetzt, also
    # hinter dem zweiten Druck.
    los = js[js.find("async los()"):js.find("init() {", js.find("async los()"))]
    pruefe("bestaetigt: true steht in los()", "bestaetigt: true" in los)
    pruefe("  und sonst nirgends",
           js.count("bestaetigt: true") == 1,
           f"{js.count('bestaetigt: true')} Stellen")
    fragen = js[js.find("async fragen(weg)"):js.find("schliessen() {")]
    pruefe("  fragen() schickt kein POST",
           'method: "POST"' not in fragen,
           "das Oeffnen der Rueckfrage darf nichts ausloesen")

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
