#!/usr/bin/env python3
"""Die Kopfzeile der Programmuebersicht ist mit den Pfeilen erreichbar.

WAS AM 22.12.2026 FEHLTE

Der Anwender hat es zur Bedingung gemacht: *"wichtig ist das sich am
Fernseher alle Menues und das EPG samt seiner Menues mit sowohl mit den
Pfeiltasten, als auch mit der Maus steuern lassen."*

Nachgesehen und eine Luecke gefunden. In einem offenen Blatt findet
Dialoge.ziele() jedes button, input, select und textarea - alle Menues
sind also vollstaendig mit Pfeilen bedienbar. Die Programmuebersicht
hat ihre eigene Navigation, und die war sauber: Hoch aus der obersten
Zeile fuehrt in die Datums-Reiter, Links/Rechts blaettert dort den Tag,
Runter geht zurueck ins Raster.

ABER DIE BEIDEN MASSSTABKNOEPFE TRUGEN NUR EINEN KLICK-EMPFAENGER.
Weder eine Taste noch ein Pfeilweg fuehrte dorthin. Wer vor dem
Fernseher sitzt, kam an den Massstab nicht heran; "Schliessen" daneben
lag immerhin auf Escape.

WAS DARAUS WURDE

Eine dritte Ebene. Hoch und Runter wechseln zwischen ihnen, waagerecht
bewegt man sich innerhalb:

    Kopfzeile        Massstab enger / weiter / Schliessen
    Datums-Reiter    Heute / Morgen / Uebermorgen ...
    Raster           Sender x Zeit

Hoch aus der Reiterleiste tat bisher NICHTS - genau dort ist jetzt der
Weg nach oben. Gibt es nur einen Tag, fehlt die Reiterleiste; dann
fuehrt Hoch aus der obersten Zeile gleich in die Kopfzeile, sonst waere
der Massstab bei einem einzigen Tag wieder unerreichbar.

Dazu Plus und Minus als Abkuerzung fuer alle, die eine Tastatur am
Geraet haben.

WARUM EINE PRUEFDATEI

Die Pfeilwege sind nicht zu sehen: Wer eine Zeile aus senkrecht()
entfernt, bemerkt es nur, wenn er sich mit der Fernbedienung vor den
Fernseher setzt. Geprueft wird deshalb, dass die Wege VERDRAHTET sind -
nicht nur, dass die Funktionen existieren.
"""
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
JS = WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js"
CSS = WURZEL / "pluggytv" / "web" / "static" / "css" / "tv.css"
HTML = WURZEL / "pluggytv" / "web" / "templates" / "tv.html"

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


def rumpf(text, name):
    """Der Koerper einer Methode im Uebersicht-Objekt.

    Gesucht wird ab "    name(" bis zur Zeile "    }," auf derselben
    Einrueckung - das Objekt ist mit vier Leerzeichen eingerueckt.
    """
    start = re.search(r"^    " + re.escape(name) + r"\s*\([^)]*\)\s*\{",
                      text, re.M)
    if not start:
        return ""
    rest = text[start.end():]
    ende = re.search(r"^    \},", rest, re.M)
    return rest[:ende.start()] if ende else rest


def main():
    js = JS.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")

    print("--- Die Knoepfe, um die es geht ---")

    for kennung in ("guide-enger", "guide-weiter", "guide-zu"):
        pruefe(f"  {kennung} steht im Kopf der Uebersicht",
               f'id="{kennung}"' in html)

    # Sie muessen IM Kopf liegen, sonst findet kopfKnoepfe() sie nicht.
    kopf = re.search(r'<div id="guide-kopf">(.*?)</div>', html, re.S)
    pruefe("  #guide-kopf gefunden", kopf is not None)
    if kopf:
        for kennung in ("guide-enger", "guide-weiter", "guide-zu"):
            pruefe(f"  {kennung} liegt in #guide-kopf",
                   f'id="{kennung}"' in kopf.group(1))

    print("--- Die dritte Ebene ist da ---")

    pruefe("imKopf ist deklariert", re.search(r"^    imKopf:\s*false,", js, re.M)
           is not None)

    for name in ("kopfKnoepfe", "kopfBetreten", "kopfVerlassen", "kopfRahmen"):
        pruefe(f"  {name}() gibt es", bool(rumpf(js, name)))

    # kopfKnoepfe liest aus dem HTML, nicht aus einer Liste im Code -
    # sonst zeigt der Rahmen eines Tages auf einen entfernten Knopf.
    knoepfe = rumpf(js, "kopfKnoepfe")
    pruefe("kopfKnoepfe() fragt #guide-kopf ab",
           "#guide-kopf" in knoepfe and "querySelectorAll" in knoepfe)
    pruefe("kopfKnoepfe() laesst Unsichtbares aus",
           "offsetParent" in knoepfe, "sonst zielt OK ins Leere")

    print("--- Die Wege sind verdrahtet, nicht nur gebaut ---")

    senkrecht = rumpf(js, "senkrecht")
    pruefe("senkrecht() kennt die Kopfzeile", "imKopf" in senkrecht)
    pruefe("Hoch aus der Reiterleiste fuehrt in den Kopf",
           "kopfBetreten()" in senkrecht,
           "ohne das bleibt der Massstab unerreichbar")
    pruefe("Runter aus dem Kopf fuehrt zurueck",
           "kopfVerlassen()" in senkrecht)
    # Der Fall "nur ein Tag": dann gibt es keine Reiterleiste als Stufe.
    pruefe("bei nur einem Tag fuehrt Hoch gleich in den Kopf",
           senkrecht.count("kopfBetreten()") >= 2,
           "sonst ist der Massstab mit einem Tag wieder zu")

    seitwaerts = rumpf(js, "seitwaerts")
    pruefe("seitwaerts() wandert im Kopf",
           "imKopf" in seitwaerts and "kopfRahmen()" in seitwaerts)

    bestaetigen = rumpf(js, "bestaetigen")
    pruefe("bestaetigen() kennt die Kopfzeile", "imKopf" in bestaetigen)

    # Nur IM Kopfzweig nachsehen, nicht in der ganzen Methode.
    #
    # Ein erster Anlauf fragte 'imKopf in bestaetigen and ".click()" in
    # bestaetigen'. Die Gegenprobe nahm darauf den Klick aus dem
    # Kopfzweig heraus - und blieb gruen, weil das ".click()" des
    # Rasterzweigs ("if (block) block.click()") noch dastand. Ein Treffer
    # irgendwo in der Methode beweist nichts ueber den Zweig, um den es
    # geht.
    kopfzweig = re.search(r"if \(this\.imKopf\) \{(.*?)\n      \}",
                          bestaetigen, re.S)
    pruefe("  es gibt einen imKopf-Zweig", kopfzweig is not None)
    if kopfzweig:
        pruefe("  darin wird der Knopf wirklich geklickt",
               ".click()" in kopfzweig.group(1),
               "sonst zeigt der Rahmen hin, und OK tut nichts")

    # Beim Neuzeichnen darf das Raster den Rahmen nicht zuruecknehmen.
    markieren = rumpf(js, "markieren")
    pruefe("markieren() laesst den Kopf in Ruhe",
           "imKopf" in markieren,
           "sonst leuchten zwei Stellen zugleich")

    print("--- Plus und Minus als Abkuerzung ---")

    # Die Tastentabelle, die greift, solange die Uebersicht offen ist.
    #
    # Gesucht wird die Tabelle selbst, nicht das if darum: Ein erster
    # Anlauf nahm "if \(Uebersicht\.offen[^)]*\)" - und [^)]* stoppte am
    # ersten ")", das zu querySelector(".sheet.open") gehoert. Der Zweig
    # wurde gefunden, war aber leer, und alle drei Tasten standen rot,
    # obwohl sie im Code stehen.
    zweig = re.search(r"const wandern = \{(.*?)\n      \}\[e\.key\];",
                      js, re.S)
    pruefe("EPG-Tastentabelle gefunden", zweig is not None)
    if zweig:
        pruefe("  es ist die der Uebersicht",
               "Uebersicht.seitwaerts" in zweig.group(1))
    if zweig:
        t = zweig.group(1)
        for taste in ('"+"', '"-"', '"="'):
            pruefe(f'  {taste} ruft den Massstab',
                   re.search(re.escape(taste) + r":\s*\(\)\s*=>\s*Uebersicht\.massstab",
                             t) is not None)

    print("--- Der Rahmen ist zu sehen ---")

    pruefe("#guide-kopf .btn:focus traegt einen Rahmen",
           re.search(r"#guide-kopf \.btn:focus[^{]*\{[^}]*outline:\s*3px",
                     css, re.S) is not None,
           "ohne das raet man, worauf OK zielt")

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
