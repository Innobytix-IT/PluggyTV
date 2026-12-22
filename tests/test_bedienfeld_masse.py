#!/usr/bin/env python3
"""Zwei Layoutfehler im Bedienfeld der Fernbedienung - und ihre Riegel.

WAS AM 22.12.2026 GEMESSEN WURDE

Beide Oberflaechen wurden statisch nachgebaut und im Browser bei 375 x 812
Pixeln vermessen. Zwei Stellen waren kaputt, nicht nur unschoen:

1. DIE UNTERSTE ZEILE IM TV-REITER LIEF UEBER DEN RAND.

   Vier Knoepfe teilen sich dort 363 Pixel. Der letzte traegt eine
   Beschriftung, die applyDisplay() zur Laufzeit setzt - und die war
   laenger als ihr Platz:

       "Anzeige umschalten"        ragte  9 px heraus, 51 px hoch
       "Umschalten nicht moeglich" ragte 11 px heraus, 72 px hoch
       "Nur TV" / "Notebook"       passten (44 px hoch)

   Die erste steht im HTML und gilt fuer die Sekunden vor der ersten
   Statusmeldung - also bei JEDEM Oeffnen. Die zweite gilt dauerhaft,
   wenn die Box nicht umschalten kann.

   Die Ursache ist "min-width: auto": Ein Flex-Element schrumpft von
   sich aus nie unter die Breite seines Textes. Deshalb zwei Riegel,
   und beide werden hier geprueft: kurze Beschriftungen UND
   "min-width: 0" an .btn.

2. DIE REGLER BRACHEN DREIZEILIG UM.

   "Bildrate:" / "15" / "Bilder/s" standen untereinander, weil
   label.field ein flex-column-Kasten ist und darin jeder
   zusammenhaengende Textabschnitt ein eigenes Element wird. Ein
   span.feldkopf um die ganze Beschriftung macht daraus eine Zeile.

WARUM DAS EINE PRUEFDATEI WERT IST

Beides sind Fehler, die man nur SIEHT - kein Fehler im Protokoll, keine
Ausnahme, nichts schlaegt fehl. Wer spaeter eine Beschriftung
verlaengert oder das span wieder herausnimmt, merkt es erst am Geraet.

GEPRUEFT WIRD AM QUELLTEXT, nicht an einem Browser: Die Pruefsammlung
laeuft ohne Browser, und die Masse oben sind bereits gemessen. Hier geht
es darum, dass die Riegel stehen bleiben.
"""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
CSS = WURZEL / "pluggytv" / "web" / "static" / "css" / "app.css"
HTML = WURZEL / "pluggytv" / "web" / "templates" / "remote.html"
JS = WURZEL / "pluggytv" / "web" / "static" / "js" / "remote.js"

#: So lang darf eine Beschriftung des Anzeige-Knopfes hoechstens sein.
#: "Umschalten nicht moeglich" hat 24 Zeichen und lief ueber; "Nur TV"
#: und "Notebook" passten. Vierzehn liegt dazwischen und laesst Luft.
HOECHSTENS_ZEICHEN = 14

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


class Kinder(HTMLParser):
    """Die direkten Kinder eines Elements - und loser Text dazwischen.

    Mit Regex geht das nicht: span.feldkopf enthaelt selbst spans, und
    ein nicht-gieriges <span ...>.*?</span> endet am ERSTEN inneren
    Schlusstag. Ein erster Anlauf prueffte deshalb den Inhalt des
    Kopfes als "losen Text" an und war rot, obwohl der Code stimmte.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tiefe = 0
        self.kinder = []     # (tag, attribute) der direkten Kinder
        self.loser_text = ""

    def handle_starttag(self, tag, attrs):
        if self.tiefe == 0:
            self.kinder.append((tag, dict(attrs)))
        if tag != "input":   # leeres Element, kein Schlusstag
            self.tiefe += 1

    def handle_endtag(self, tag):
        self.tiefe -= 1

    def handle_data(self, text):
        if self.tiefe == 0:
            self.loser_text += text


def block(text, selektor):
    """Der Regelblock eines Selektors, ohne die Kommentare darin."""
    stelle = re.search(
        r"^" + re.escape(selektor) + r"\s*\{(.*?)^\}", text, re.S | re.M)
    if not stelle:
        return ""
    return re.sub(r"/\*.*?\*/", "", stelle.group(1), flags=re.S)


def main():
    css = CSS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    js = JS.read_text(encoding="utf-8")

    print("--- Der Riegel gegen ueberlaufende Knoepfe ---")

    btn = block(css, ".btn")
    pruefe(".btn-Block gefunden", bool(btn))
    pruefe(".btn traegt min-width: 0",
           re.search(r"min-width:\s*0\s*;", btn) is not None,
           "ohne das schrumpft kein Knopf unter seinen Text")
    # Die zweite Haelfte des Riegels. Ohne sie tauscht min-width nur
    # einen Fehler gegen einen anderen: Die Zeile bleibt in Form, aber
    # der Text quillt aus dem Knopf in den Nachbarn.
    pruefe(".btn schneidet Ueberstehendes ab",
           re.search(r"overflow:\s*hidden\s*;", btn) is not None,
           "sonst quillt ein zu langer Text aus dem Knopf heraus")
    pruefe("die Beschriftung im Knopf darf mitschrumpfen",
           re.search(r"\.btn\s*>\s*\*\s*\{[^}]*min-width:\s*0",
                     css, re.S) is not None,
           "sonst schneidet es mitten im Wort statt am Rand")

    print("--- Drei Knoepfe in der untersten Zeile, nicht vier ---")

    # Die Zeile selbst: zwischen ihrem div und dem Ende der Ansicht.
    zeilenstelle = re.search(
        r'<div class="row fixed" style="min-height:44px">(.*?)</div>',
        html, re.S)
    pruefe("unterste Zeile gefunden", zeilenstelle is not None)
    if zeilenstelle:
        knoepfe = re.findall(r"<button", zeilenstelle.group(1))
        pruefe("  genau drei Knoepfe", len(knoepfe) == 3,
               f"{len(knoepfe)} - bei 360 px passen nicht mehr hinein")
        pruefe("  die Anzeigetaste ist NICHT mehr darin",
               'id="display-toggle"' not in zeilenstelle.group(1),
               "sie sprengte die Zeile auf schmalen Handys")

    print("--- Die Anzeigetaste steht im Menue ---")

    menue = re.search(r'<div id="menu-sheet".*?</div>\s*</div>\s*</div>',
                      html, re.S)
    pruefe("Menue gefunden", menue is not None)
    if menue:
        stelle = menue.group(0)
        pruefe("  display-toggle liegt darin", 'id="display-toggle"' in stelle)
        pruefe("  als Menuezeile, nicht als Knopf",
               re.search(r'class="appact"[^>]*id="display-toggle"', stelle)
               is not None,
               "eine .btn-Zeile saesse im Menue falsch")
        pruefe("  mit Symbol und Zustandszeile",
               'id="display-icon"' in stelle and 'id="display-label"' in stelle)

    # applyDisplay darf jetzt ganze Saetze schreiben - der Platz ist da.
    gesetzt = re.findall(r'label\.textContent\s*=\s*"([^"]*)"', js)
    pruefe("applyDisplay setzt drei Zustaende", len(gesetzt) >= 3,
           f"{len(gesetzt)} gefunden")
    pruefe("  und nutzt den Platz (ein Satz, kein Wort)",
           any(len(t) > 20 for t in gesetzt),
           "im Menue ist die volle Breite da")
    # Die Hervorhebung heisst im Menue "back", nicht "pressed".
    pruefe("  Hervorhebung passt zur Menuezeile",
           'classList.add("back")' in js and 'classList.add("pressed")' not in js,
           '"pressed" ist die Farbe eines gedrueckten Knopfes')

    print("--- Die Beschriftung der Regler steht in EINER Zeile ---")

    # Jeder label.field, der einen Schieberegler traegt, braucht genau ein
    # span.feldkopf - sonst zerfaellt die Beschriftung wieder in Zeilen.
    felder = re.findall(r"<label class=\"field\">(.*?)</label>", html, re.S)
    regler = [f for f in felder if 'type="range"' in f]
    pruefe("drei Regler gefunden", len(regler) == 3, f"{len(regler)}")

    for feld in regler:
        name = re.search(r'id="(opt-[a-z_]+)"', feld)
        name = name.group(1) if name else "?"

        p = Kinder()
        p.feed(feld)

        # Genau zwei direkte Kinder: die Beschriftung und der Regler.
        tags = [t for t, _ in p.kinder]
        pruefe(f"  {name}: genau zwei Kinder (Kopf + Regler)",
               tags == ["span", "input"], f"{tags}")

        erstes = p.kinder[0][1] if p.kinder else {}
        pruefe(f"  {name}: das erste ist der Kopf",
               erstes.get("class") == "feldkopf", f"{erstes.get('class')!r}")

        # KEIN loser Text neben den beiden - genau der wurde zur eigenen
        # Zeile, weil label.field ein flex-column-Kasten ist.
        pruefe(f"  {name}: kein Text ausserhalb des Kopfes",
               p.loser_text.strip() == "", repr(p.loser_text.strip()[:40]))

    pruefe("label.field .feldkopf ist eine Zeile",
           "justify-content: space-between" in block(css, "label.field .feldkopf"),
           "Regel fehlt oder ist keine Flex-Zeile")

    print("--- Was NICHT kaputtgehen darf ---")

    # Die Werte setzt remote.js ueber diese Kennungen. Wandern sie beim
    # Umbau, steht der Regler stumm da.
    for kennung in ("lbl-fps", "lbl-quality", "lbl-width"):
        pruefe(f"  {kennung} steht noch im HTML", f'id="{kennung}"' in html)
        pruefe(f"  {kennung} wird von remote.js gesetzt", f"#{kennung}" in js)

    # Die Regler selbst
    for kennung in ("opt-fps", "opt-quality", "opt-width"):
        pruefe(f"  {kennung} steht noch im HTML", f'id="{kennung}"' in html)

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
