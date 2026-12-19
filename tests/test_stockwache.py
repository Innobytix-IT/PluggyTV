"""Die Wache gegen ein stehendes Bild.

    python tests/test_stockwache.py

Es gab sie schon, fuer einen Fall: Der Abspielkopf liegt in einem Loch
im Puffer, weiter vorn sind Daten. Bei ZDF stand er zwei Sekunden vor
dem Puffer, das Element meldete "laeuft", und es blieb achtzehn
Sekunden schwarz. Dafuer springt sie in den Puffer.

FUER DEN ZWEITEN FALL HATTE SIE NUR EIN ACHSELZUCKEN

Gibt es gar kein Loch, liegt der Kopf am Ende des Puffers und es kommt
nichts mehr nach. Die alte Fassung setzte dann ihren Zaehler zurueck
und sah weiter zu - womit dieser Fall nie auffallen konnte. Das reichte,
solange ein stehender Kopf von selbst aus der Playlist rutschte: hls.js
warf dann einen Fehler, und der Sender startete neu. Seit
FENSTER_SEGMENTE = 150 umfasst die Playlist der Box aber fuenf Minuten.
Der Kopf bleibt darin gueltig, es gibt keinen Fehler, und das Bild
steht, bis jemand von Hand umschaltet.

WORAN EIN HAENGER ZU ERKENNEN IST - UND WORAN NICHT

Nicht am Rueckstand zur Live-Kante. Das war die erste Vermutung, und
sie ist falsch: Wer zurueckspult, steht absichtlich weit hinten, und
seit Weg B ist das der Normalfall. Eine Obergrenze fuer den Rueckstand
wuerde genau den Zuschauer stoeren, der die Funktion benutzt.

Sondern daran, ob die Abspielposition laeuft:

    im Ruecklauf, laufend     Position laeuft   -> kein Haenger
    im Ruecklauf, pausiert    paused            -> kein Haenger
    live, Bild steht          Position steht    -> Haenger

Diese Datei prueft den Quelltext der Wache. Ausfuehren laesst sie sich
hier nicht: Sie haengt an einem Videoelement, und das gibt es nur im
Browser. Was sich pruefen laesst, ist ihr Aufbau - und vor allem die
Falle, die beim Bauen zugeschnappt waere.

WAS STATTDESSEN IM BROWSER GELAUFEN IST, am 19.12.2026

Der echte Block aus tv.js, mit Attrappen fuer Videoelement, play() und
overlay(), in einem Chrome durchgespielt:

    live, Bild steht             Eingriff nach 26 Takten, play("Welt")
    290 s hinter der Kante,
      Position laeuft            kein Eingriff
    pausiert im Ruecklauf        kein Eingriff
    Haenger 180 s vor der
      Kante, ueber die Box       sprungNachStart = -180, "zurueck zur
                                 Stelle"
    Haenger 1 s vor der Kante    sprungNachStart = 0, "neuer Versuch"
    Kopf 10 s vor dem Puffer     Sprung auf 60,1 - kein Neuaufbau
                                 (der alte Fall, unveraendert)
    fuenf Haenger nacheinander   drei Eingriffe, dann "Sender liefert
                                 kein Bild"

Diese Zahlen stehen hier, weil die Pruefungen unten sie nicht
nachstellen koennen - sie lesen nur, was dasteht.
"""
from __future__ import annotations

import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


def ausschnitt(text: str, von: str, bis: str = "") -> str:
    """Das Stueck zwischen zwei Marken - oder "", wenn eine fehlt."""
    i = text.find(von)
    if i < 0:
        return ""
    rest = text[i:]
    if not bis:
        return rest
    j = rest.find(bis)
    return rest if j < 0 else rest[:j]


_tvjs = (WURZEL / "pluggytv" / "web" / "static" / "js"
         / "tv.js").read_text(encoding="utf-8")
_wache = ausschnitt(_tvjs, "const StockWache = {", "\n  /* --- Suchfeld")
_pruefen = ausschnitt(_wache, "pruefen() {", "\n    /** Das Bild steht")
_eingriff = ausschnitt(_wache, "eingreifen() {", "\n    /** Anfang des")


# --- 1. Es gibt die Wache ueberhaupt ------------------------------------
print("--- Die Wache ist da und laeuft ---")

pruefe("es gibt die Stockwache", bool(_wache))
pruefe("  sie wird gestartet",
       "StockWache.start();" in _tvjs,
       "eine Wache, die niemand startet, ist Zierrat")
pruefe("  und sieht jede Sekunde nach",
       "setInterval(() => this.pruefen(), 1000)" in _wache)


# --- 2. Der erste Fall bleibt, wie er war -------------------------------
print()
print("--- Das Loch im Puffer (der alte Fall) ---")

pruefe("bei einem Loch wird weiter in den Puffer gesprungen",
       "video.currentTime = ziel;" in _pruefen,
       "ein Sprung von zwei Sekunden faellt niemandem auf, ein "
       "schwarzes Bild schon")
pruefe("  und zwar schon nach drei Sekunden",
       "LETZTE_CHANCE_S: 3" in _wache)
pruefe("  danach wird von vorn gezaehlt",
       "this.letzteZeit = ziel;" in _pruefen,
       "sonst gilt der Kopf gleich wieder als stehend, obwohl er "
       "gerade bewegt wurde")


# --- 3. Der zweite Fall: es kommt nichts nach ---------------------------
print()
print("--- Wenn gar nichts mehr nachkommt ---")

pruefe("der Zaehler wird NICHT mehr zurueckgesetzt, wenn es kein Loch gibt",
       "if (ziel === null) { this.steht = 0; return; }" not in _pruefen,
       "er ist die einzige Uhr, die misst, wie lange das Bild steht - "
       "genau das tat die alte Fassung, und damit konnte dieser Fall "
       "nie auffallen")
pruefe("  stattdessen wird nach einer Frist eingegriffen",
       "if (this.steht < this.GEDULD_S) return;" in _pruefen
       and "this.eingreifen();" in _pruefen)
_geduld = int(_wache.split("GEDULD_S: ")[1].split(",")[0])
pruefe("  und die Frist ist grosszuegig",
       _geduld >= 20,
       "%d s - hls.js holt bis zu vier Mal nach, und ein Segment hat "
       "gemessen schon 19,4 s gebraucht und war dann da. Wer frueher "
       "eingreift, wirft ein Bild weg, das von selbst "
       "wiedergekommen waere" % _geduld)
pruefe("  dass es real ein Takt mehr ist, steht dabei",
       "26 Takten" in _wache,
       "im Trockenlauf greift der Eingriff nach 26 Takten, nicht nach "
       "25: der erste stellt nur letzteZeit ein. Ohne den Vermerk "
       "haelt das jemand fuer einen Fehler und 'korrigiert' ihn")


# --- 4. Wer zurueckspult, wird nicht gestoert ---------------------------
print()
print("--- Gewollter Rueckstand ist kein Haenger ---")

pruefe("pausiert heisst: kein Haenger",
       "video.paused" in _pruefen,
       "wer anhaelt, will anhalten")
pruefe("  und waehrend eines Sprungs auch nicht",
       "video.seeking" in _pruefen)
pruefe("gemessen wird die BEWEGUNG der Position",
       "Math.abs(video.currentTime - this.letzteZeit)" in _pruefen,
       "das trifft den Ruecklauf und den Haenger richtig, ohne sie "
       "unterscheiden zu muessen")
pruefe("  und NICHT der Abstand zur Live-Kante",
       "seekable" not in _pruefen,
       "eine Obergrenze fuer den Rueckstand wuerde genau den Zuschauer "
       "stoeren, der den Ruecklauf benutzt")


# --- 5. Der Eingriff ----------------------------------------------------
print()
print("--- Was beim Eingriff geschieht ---")

pruefe("das Bild wird neu aufgebaut",
       "play(eintrag.name, eintrag.url)" in _eingriff)
pruefe("  und der Zuschauer erfaehrt davon",
       "Bild stand" in _eingriff,
       "ein Bild, das von selbst neu laedt, sieht sonst aus wie ein "
       "zweiter Fehler. Geprueft wird der Wortlaut und nicht nur, DASS "
       "ein overlay dasteht: der Zweig 'Sender liefert kein Bild' hat "
       "auch eines, und damit war diese Pruefung in der Gegenprobe vom "
       "19.12.2026 nicht umzubringen")
pruefe("  und sagt dabei, ob der Platz gehalten wurde",
       "zur" in _eingriff and "ck zur Stelle" in _eingriff
       and "neuer Versuch" in _eingriff,
       "zwei verschiedene Dinge: einmal landet man wieder an derselben "
       "Stelle, einmal an der Live-Kante")
pruefe("  im Protokoll des Browsers steht es auch",
       "console.warn" in _eingriff)
pruefe("der Platz im Ruecklauf bleibt erhalten",
       "sprungNachStart = -abstand" in _eingriff,
       "wer im Ruecklauf stand, soll nicht an der Live-Kante wieder "
       "herauskommen - das waere ein zweiter Verlust nach dem ersten")
pruefe("  gemerkt wird der Abstand, nicht die Herkunft",
       "video.seekable" in _eingriff and "laeuftUeberBox()" not in _eingriff,
       "bis zum 20.12.2026 stand hier laeuftUeberBox(). Seit der "
       "Ruecklauf auch im eigenen Vorhalt eines Senders laeuft, waere "
       "das falsch: Die ARD-Anstalten halten zwei Stunden vor, und wer "
       "dort haengenbleibt, soll nicht an der Live-Kante herauskommen")
pruefe("  und ein Abstand von null heisst, dass es nichts zu halten gab",
       "if (abstand) sprungNachStart = -abstand;" in _eingriff,
       "an der Live-Kante gibt es keinen Platz zu bewahren")
pruefe("  und ein Abstand unter zwei Sekunden zaehlt als 'an der Kante'",
       "abstand < 2" in _eingriff,
       "an der Kante ist der Abstand nie genau null")


# --- 6. Die Falle, die beim Bauen zuschnappte ---------------------------
print()
print("--- Das Eingriffsbudget ---")

pruefe("es gibt eine Obergrenze",
       "EINGRIFFE_HOECHSTENS" in _wache,
       "ein Sender, dessen Quelle wirklich tot ist, soll nicht alle "
       "25 Sekunden das Bild neu aufbauen")
pruefe("  darueber steht ein Hinweis statt eines neuen Versuchs",
       "Sender liefert kein Bild" in _eingriff)
pruefe("  und hochgezaehlt wird VOR der Pruefung",
       0 <= _eingriff.find("this.eingriffe += 1")
       < _eingriff.find("this.eingriffe > this.EINGRIFFE_HOECHSTENS"),
       "andersherum waere der erste Eingriff gratis und die Grenze um "
       "eins zu hoch")

_play = ausschnitt(_tvjs, "    $(\"#idle\").style.display = \"none\";",
                   "markPlaying(name);")
pruefe("das Budget gilt je Sender",
       "StockWache.zuruecksetzen()" in _play)
pruefe("  aber NUR beim echten Wechsel",
       "if (name !== current) StockWache.zuruecksetzen();" in _play,
       "baut die Wache selbst das Bild neu auf, laeuft sie durch play() "
       "- und wuerde sich dabei ihr eigenes Budget zuruecksetzen. Aus "
       "der Grenze von drei Versuchen waeren unendlich viele geworden, "
       "alle 25 Sekunden einer")
pruefe("  und zuruecksetzen() setzt wirklich alles zurueck",
       all(s in ausschnitt(_wache, "zuruecksetzen() {", "\n    },")
           for s in ("letzteZeit", "steht", "eingriffe")),
       "ein vergessenes Feld traegt den Zustand des alten Senders "
       "in den neuen")


if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEin stehendes Bild heilt wieder von selbst - und wer "
      "zurueckgespult hat, behaelt seinen Platz." % chr(10))
