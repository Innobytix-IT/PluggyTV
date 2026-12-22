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

import shutil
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


def echte_struktur():
    """Die Statusdaten eines WIRKLICHEN Recorders, nicht nachgebaut.

    DER GRUND, am 22.12.2026 gelernt.

    was_faellt_aus() las die Auftragsliste unter dem Schluessel
    "recordings". Der heisst in Wahrheit "jobs". Auf der Box meldete
    der Abschaltdialog daraufhin "nichts steht an", WAEHREND eine
    Aufnahme lief - der Anwender sah es am Geraet, diese Pruefdatei
    nicht.

    Warum nicht: Sie fuetterte die Funktion mit einer von Hand
    gebauten Struktur, in der der Schluessel genauso falsch hiess wie
    im Code. Zwei Mal dieselbe Annahme beweist nichts. Deshalb kommt
    die Struktur jetzt von einem echten Recorder, mit einem echten
    Auftrag darin.
    """
    from pluggytv import recorder as recorder_modul
    ordner = Path(tempfile.mkdtemp(prefix="pluggytv-pruefung-"))
    rec = recorder_modul.Recorder(ordner)
    # Einen Auftrag von Hand in die Liste legen: aufnehmen() wuerde
    # ffmpeg starten, und das hat in einer Pruefung nichts zu suchen.
    auftrag = recorder_modul.Auftrag(
        id="probe", channel="Kabel Eins", url="http://beispiel/x.m3u8",
        title="Kabel Eins :newstime", start=in_stunden(2),
        status=recorder_modul.STATUS_GEPLANT)
    with rec._lock:                                    # noqa: SLF001
        rec._auftraege[auftrag.id] = auftrag           # noqa: SLF001
    return rec.status(), ordner


def main():
    print("--- Die Statusdaten kommen vom echten Recorder ---")

    stand, ordner = echte_struktur()
    pruefe("Recorder liefert einen Status", isinstance(stand, dict))
    # DAS ist die Pruefung, die am 22.12.2026 gefehlt hat.
    liste = None
    for schluessel, wert in stand.items():
        if isinstance(wert, list) and wert and isinstance(wert[0], dict) \
                and "status" in wert[0]:
            liste = schluessel
            break
    pruefe("  die Auftragsliste ist zu finden", liste is not None,
           f"Schluessel oben: {sorted(stand)}")
    erg = abschalten.was_faellt_aus(stand, {}, JETZT)
    pruefe("  und was_faellt_aus() FINDET sie",
           erg["geplant"] == 1,
           f"geplant={erg['geplant']} - der Schluessel heisst {liste!r}")
    pruefe("  samt Titel", erg["posten"]
           and erg["posten"][0]["titel"] == "Kabel Eins :newstime",
           f"{erg['posten']}")
    shutil.rmtree(ordner, ignore_errors=True)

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
        pruefe("  mit Begruendung", "bestätigt" in grund, repr(grund))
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
         {"jobs": [{"status": "laeuft"}]}, {},
         ["1 Aufnahme läuft"], 0),
        ("zwei vorgemerkt",
         {"jobs": [{"status": "geplant", "start": in_stunden(2)},
                         {"status": "geplant", "start": in_stunden(4)}]}, {},
         ["2 Aufnahmen", "vorgemerkt"], 2),
        ("eine Erinnerung",
         {}, {"reminders": [{"start": in_stunden(1)}]},
         ["1 Erinnerung"], 1),
        ("alles zusammen",
         {"jobs": [{"status": "laeuft"},
                         {"status": "geplant", "start": in_stunden(3)}]},
         {"reminders": [{"start": in_stunden(1)}]},
         ["läuft", "vorgemerkt", "Erinnerung", " und "], 1),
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
            {"jobs": [{"status": "geplant", "start": murks}]}, {}, JETZT)
        pruefe(f"  start={murks!r}", erg["geplant"] == 1
               and erg["naechstes"] == "",
               f"{erg}")

    print("--- Was ausfaellt, steht einzeln da ---")

    # Der Anwender am 22.12.2026: "sollte explizit nochmal auf anstehende
    # Aufnahmen hingewiesen werden, die dann nicht starten koennen."
    # Ein Zaehlsatz nennt nicht, was man verliert.
    lage = abschalten.was_faellt_aus(
        {"jobs": [
            {"status": "laeuft", "title": "heute journal", "channel": "ZDF"},
            {"status": "geplant", "title": "Tatort", "channel": "Das Erste",
             "start": in_stunden(3)},
            {"status": "geplant", "title": "Die Maus", "channel": "WDR",
             "start": in_stunden(14)}]},
        {"reminders": [{"title": "Sportschau", "kanal": "Das Erste",
                        "start": in_stunden(1)}]},
        JETZT)
    posten = lage["posten"]
    pruefe("vier Posten", len(posten) == 4, f"{len(posten)}")
    pruefe("  die laufende zuerst",
           posten and posten[0]["art"] == "laeuft",
           f"{posten[0]['art'] if posten else '-'}")
    pruefe("  mit Titel und Sender",
           posten and posten[0]["titel"] == "heute journal"
           and posten[0]["sender"] == "ZDF", f"{posten[0] if posten else {}}")
    pruefe("  danach die geplanten nach Zeit",
           [p["titel"] for p in posten[1:3]] == ["Tatort", "Die Maus"],
           f"{[p['titel'] for p in posten[1:3]]}")
    pruefe("  die Erinnerung zuletzt",
           posten and posten[-1]["art"] == "erinnerung",
           f"{posten[-1]['art'] if posten else '-'}")
    pruefe("  auch sie traegt ihren Titel",
           posten and posten[-1]["titel"] == "Sportschau",
           f"{posten[-1] if posten else {}}")

    pruefe("ohne Anlass bleibt die Liste leer",
           abschalten.was_faellt_aus({}, {}, JETZT)["posten"] == [])

    # Ein Auftrag ohne Titel darf die Liste nicht sprengen.
    ohne = abschalten.was_faellt_aus(
        {"jobs": [{"status": "geplant", "start": in_stunden(2)}]},
        {}, JETZT)["posten"]
    pruefe("ein Auftrag ohne Titel geht durch",
           len(ohne) == 1 and ohne[0]["titel"] == "", f"{ohne}")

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
    fragen = js[js.find("async fragen(weg)"):js.find("postenZeigen(ziel")]
    pruefe("  fragen() schickt kein POST",
           'method: "POST"' not in fragen,
           "das Oeffnen der Rueckfrage darf nichts ausloesen")

    print("--- Die Ueberschrift passt zu dem, was darunter steht ---")

    pruefe("die Liste wird gezeichnet", "postenZeigen(ziel" in js)
    pruefe("  und begrenzt", "HOECHSTENS = 5" in js and "weitere" in js,
           "zwoelf Zeilen schoeben die Knoepfe aus dem Bild")
    # "Diese Aufnahmen koennen dann nicht starten" ueber einer Liste mit
    # einer Erinnerung darin waere falsch - das stand kurz so da.
    pruefe("  sie sagt nur bei reinen Aufnahmen 'Aufnahmen'",
           "nurAufnahmen" in js
           and "stand.erinnerungen > 0" in js,
           "sonst steht eine Erinnerung unter der falschen Ueberschrift")
    pruefe('  und nennt sie beim Namen',
           'k\\u00f6nnen dann nicht starten' in js or
           "können dann nicht starten" in js)

    print("--- Neustart warnt anders als Abschalten ---")

    # DER VORFALL, am 22.12.2026 um 17:27
    #
    # Der Anwender startete die Box neu, waehrend "Die
    # Restposten-Kings" lief. Der Dialog hatte gewarnt - aber mit
    # "2 Aufnahmen sind vorgemerkt" und dem Nachsatz "Waehrend des
    # Neustarts laeuft davon nichts". Beides wahr, beides harmlos
    # klingend. Die Aufnahme brach nach 25 von 72 Minuten ab.
    #
    # Gemessen war die Box 53 Sekunden weg (Befehl 17:27:20, Dienst
    # zurueck 17:28:13). Eine Aufnahme, die erst in Stunden beginnt,
    # uebersteht das muehelos - sie gehoert gar nicht in die Warnung.
    # Was zaehlt, ist die laufende und alles im Startloch.
    gleich = datetime(2026, 12, 22, 17, 10, tzinfo=timezone.utc)

    def hin(minuten):
        return (gleich + timedelta(minutes=minuten)).isoformat()

    laufend_und_spaet = {"jobs": [
        {"status": "laeuft", "title": "Restposten-Kings",
         "channel": "Kabel Eins", "start": hin(-7), "stop": hin(65)},
        {"status": "geplant", "title": "Tatort", "channel": "Das Erste",
         "start": hin(180), "stop": hin(270)}]}

    beim_aus = abschalten.was_faellt_aus(laufend_und_spaet, {}, gleich,
                                         weg="aus")
    beim_neu = abschalten.was_faellt_aus(laufend_und_spaet, {}, gleich,
                                         weg="neu")

    pruefe("Abschalten nennt beide", beim_aus["geplant"] == 1
           and beim_aus["laeuft"] == 1, repr(beim_aus["satz"]))
    pruefe("  Neustart laesst den Tatort in 3 Stunden weg",
           beim_neu["geplant"] == 0, repr(beim_neu["satz"]))
    pruefe("  und sagt, dass die laufende ABBRICHT",
           "abgebrochen" in beim_neu["satz"], repr(beim_neu["satz"]))
    pruefe("  waehrend Abschalten nicht von Abbruch spricht",
           "abgebrochen" not in beim_aus["satz"], repr(beim_aus["satz"]))
    pruefe("  die Liste zeigt beim Neustart nur die laufende",
           len(beim_neu["posten"]) == 1
           and beim_neu["posten"][0]["art"] == "laeuft",
           repr([p["art"] for p in beim_neu["posten"]]))

    # Nichts laeuft, nichts steht unmittelbar an: Ein Neustart kostet
    # dann gar nichts, und ein Warnkasten waere Panikmache.
    nur_spaet = {"jobs": [
        {"status": "geplant", "title": "Tatort", "channel": "Das Erste",
         "start": hin(180), "stop": hin(270)}]}
    still = abschalten.was_faellt_aus(nur_spaet, {}, gleich, weg="neu")
    pruefe("  ohne laufende und ohne baldige: kein Warnkasten",
           still["satz"] == "", repr(still["satz"]))
    pruefe("    aber beim Abschalten schon",
           abschalten.was_faellt_aus(nur_spaet, {}, gleich,
                                     weg="aus")["satz"] != "")

    # Was ins Startloch faellt, zaehlt auch beim Neustart.
    gleich_dran = {"jobs": [
        {"status": "geplant", "title": "Newstime", "channel": "Kabel Eins",
         "start": hin(2), "stop": hin(20)}]}
    knapp = abschalten.was_faellt_aus(gleich_dran, {}, gleich, weg="neu")
    pruefe("  eine Aufnahme in 2 Minuten wird genannt",
           knapp["geplant"] == 1, repr(knapp["satz"]))
    pruefe("    und zwar als 'beginnt genau jetzt'",
           "genau jetzt" in knapp["satz"], repr(knapp["satz"]))

    print("--- Der Weg kommt durch Endpunkt und Oberflaeche ---")

    srv = (Path(__file__).resolve().parent.parent
           / "pluggytv" / "server.py").read_text(encoding="utf-8")
    pruefe("der Endpunkt liest den Weg aus der Anfrage",
           'request.args.get("weg"' in srv)
    pruefe("  und reicht ihn weiter", "weg=weg)" in srv)
    pruefe("  unbekannte Wege fallen auf 'aus' zurueck",
           "not in abschalten_modul.WEGE" in srv)
    pruefe("die Fernbedienung haengt ihn an",
           "/api/abschalten?weg=" in js)
    pruefe("  und der Nachsatz richtet sich nach stand.laeuft",
           "stand.laeuft > 0" in js)
    pruefe("    beim Neustart ohne laufende bleibt der alte Satz",
           "W\\u00e4hrend des Neustarts" in js)

    # Das NEUSTART_FENSTER steht nicht im luftleeren Raum.
    pruefe("NEUSTART_FENSTER ist gesetzt",
           abschalten.NEUSTART_FENSTER > timedelta(0))
    pruefe("  und grosszuegiger als die gemessenen 53 s",
           abschalten.NEUSTART_FENSTER >= timedelta(minutes=1),
           str(abschalten.NEUSTART_FENSTER))

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
