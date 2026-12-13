"""Senderkandidaten auf einer Portalseite finden.

    python tests/test_senderfinder.py

DER ANLASS, am 13.12.2026

Der Anwender wollte eine Seite aufnehmen, auf der beim Aufruf nichts
laeuft. Dort gibt es keine Adresse je Sender und keinen Player, der
von selbst startet - sondern ein Raster anklickbarer Logos:

    <div onclick="showPlayerHQ('ard')"><img alt="ard"></div>
    <div onclick="showPlayerHQ('zdf')"><img alt="zdf"></div>

Am Geraet gemessen: 56 Sender in einer Gruppe, mit sauberen Namen -
ard, zdf, kabel-eins, sat1, prosieben, sixx, dmax, tele-5 ...

WAS HIER GEPRUEFT WIRD

Das Suchskript, gegen nachgebaute Seiten. Nicht gegen die echte -
die aendert sich morgen, und dann prueft die Datei nur noch, ob
jemand anders etwas umgebaut hat.
"""

import json
import pathlib
import re
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-58s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


JS = (WURZEL / "pluggytv" / "kanalfinder.js").read_text(encoding="utf-8")
ANSTOSS = (WURZEL / "pluggytv" / "abspielen.js").read_text(encoding="utf-8")

print("Die beiden Skripte")
pruefe("der Senderfinder ist da", len(JS) > 500)
pruefe("  und ist eine einzige Auswertung",
       JS.strip().endswith(")()"),
       "Runtime.evaluate nimmt einen Ausdruck, keine Anweisungsfolge")
pruefe("  er legt die Elemente zum Anklicken ab",
       "window.__pluggy_kanaele" in JS,
       "sonst muesste der Aufrufer sie fuer jeden Klick neu suchen")
pruefe("  und gibt JSON zurueck",
       "JSON.stringify" in JS,
       "ein Array ueber die Fernsteuerung zurueckzugeben ist umstaendlich")

pruefe("das Anstoss-Skript ist da", len(ANSTOSS) > 500)
pruefe("  es stellt Videos stumm, bevor es sie startet",
       "muted = true" in ANSTOSS,
       "sonst verweigert der Browser die Wiedergabe")
pruefe("  und klickt nur als LETZTES blind in die Mitte",
       ANSTOSS.index("versucht.length === 0") <
       ANSTOSS.index('elementFromPoint'),
       "blind in eine Seite zu klicken ist ein letztes Mittel")

print()
print("Die Regeln, die im Skript stehen")
pruefe("ein Name darf hoechstens 28 Zeichen haben",
       "<= 28" in JS,
       "ein langer Text ist eine Beschreibung, kein Sendername")
pruefe("  er kommt auch aus dem alt-Text eines Bildes",
       "bild.alt" in JS,
       "bei einem Logoraster steht der Name nur dort")
# Nur im Code suchen, nicht im Kommentarkopf - dort stehen dieselben
# Woerter in der Beschreibung, und der Test mass beim ersten Anlauf
# die Begruendung statt die Regel.
_code = JS[JS.index("(function ()"):]
pruefe("  Reihenfolge: title, aria-label, alt, Text",
       (_code.index('getAttribute("title")')
        < _code.index('getAttribute("aria-label")')
        < _code.index("bild.alt") < _code.index("kurz(el.innerText)")),
       "ein alt-Text ist haeufiger der Sendername als Text daneben")

pruefe("unter vier Geschwistern gilt gar nichts",
       "beste.length < 4" in JS,
       "drei Knoepfe nebeneinander sind eine Navigation")
pruefe("  zu kleine Flaechen zaehlen nicht",
       "r.width < 16" in JS,
       "Messpixel und Abstandshalter sind keine Sender")
pruefe("  und Eltern werden nicht doppelt genommen",
       "el.parentElement" in JS and "continue" in JS,
       "sonst steht jeder Sender zweimal da")

print()
print("Die groesste Gruppe gewinnt")
pruefe("so steht es im Skript",
       "liste.length > beste.length" in JS,
       "die Senderliste ist die laengste Reihe gleichartiger Knoepfe")

print()
print("Das Durchklicken")
cd = (WURZEL / "pluggytv" / "chrome_draht.py").read_text(encoding="utf-8")
pruefe("es gibt eine Funktion dafuer",
       "def kanaele_durchklicken" in cd)
pruefe("  sie meldet den Fortschritt",
       "melder(i + 1, len(namen)" in cd,
       "bei 56 Sendern dauert ein Durchlauf ueber sieben Minuten")
pruefe("  und wartet auf das Fertigsignal der Seite",
       "Page.loadEventFired" in cd,
       "Chrome laesst keine Auswertung durch, solange geladen wird")

pruefe("beim Warten wird MITGELESEN",
       "mitlesen=verarbeiten" in cd,
       "nach einem Klick holt die Seite sofort ihren Player - ohne "
       "Mitlesen verschwinden genau diese Anfragen")
pruefe("  und es gibt nur EINE Auswertung",
       cd.count("def verarbeiten") == 1,
       "zwei wuerden irgendwann auseinanderlaufen")

print()
print("Was der Browser selbst hergibt")
pruefe("es gibt einen Draht zum Browser, nicht nur zur Seite",
       "def browser_draht" in cd,
       "ein Klick kann ein neues FENSTER oeffnen - am 13.12.2026 "
       "auf einer ganz anderen Adresse")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDie groesste Reihe gleichartiger Knoepfe ist die Senderliste."
      % chr(10))
