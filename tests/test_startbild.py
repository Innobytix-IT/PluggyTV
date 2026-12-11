"""Das Startbild und das Logo haengen an Dateien - also pruefe die Pfade.

    python tests/test_startbild.py

Beim Hochfahren sah der Zuschauer bis zum 11.12.2026 einen leeren
Schirm: das Startskript wartete erst auf den Server (das Einlesen der
Programmdaten kostet auf der Box rund vierzig Sekunden) und startete
den Browser danach.

Jetzt kommt Chrome sofort mit einer oertlichen Seite hoch. Die zeigt
das Logo und schaltet selbst zum Portal weiter, sobald es antwortet.
Ein Bildbetrachter waere der naheliegende Weg gewesen - aber auf der
Box ist keiner installiert (weder feh noch fbi noch ImageMagick, nur
xsetroot, und das kann keine Farbbilder), und dem Produkt dafuer eine
fuenfte Abhaengigkeit aufzuladen lohnt vierzig Sekunden nicht.

WAS HIER GEPRUEFT WIRD, UND WARUM GERADE DAS

Keine Logik, sondern Verweise auf Dateien. Genau diese Sorte Fehler
hat das Projekt schon mehrfach erwischt: eine Datei zieht um, der
Verweis bleibt stehen, und niemand merkt es - denn ein fehlendes Bild
wirft keinen Fehler, es ist einfach nicht da. Beim Startbild faellt
das besonders spaet auf, weil es nur beim Hochfahren der Box zu sehen
ist.
"""

import pathlib
import re
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
STARTBILD = WURZEL / "box" / "startbild"
WEB = WURZEL / "pluggytv" / "web"

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-56s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


print("Das Startbild")
seite = STARTBILD / "index.html"
pruefe("die Seite liegt in box/startbild/", seite.is_file(), str(seite))
text = seite.read_text(encoding="utf-8") if seite.is_file() else ""

# Das Bild: relativ angegeben, also muss es neben der Seite liegen.
bilder = re.findall(r'<img[^>]+src="([^"]+)"', text)
pruefe("genau ein Bild eingebunden", len(bilder) == 1, repr(bilder))
for quelle in bilder:
    pruefe("  und %s liegt daneben" % quelle,
           (STARTBILD / quelle).is_file(), str(STARTBILD / quelle))
    pruefe("  der Pfad ist relativ (kein / und kein file:)",
           not quelle.startswith("/") and "://" not in quelle, quelle)

# Das Sinnbild, an dem die Seite erkennt, dass der Server steht.
treffer = re.search(r'SINNBILD\s*=\s*"([^"]+)"', text)
pruefe("ein Sinnbild zum Nachsehen ist benannt", treffer is not None)
if treffer:
    adresse = treffer.group(1)
    pruefe("  es zeigt auf den Server der Box",
           adresse.startswith("http://127.0.0.1:5000/"), adresse)
    pfad = adresse.split("127.0.0.1:5000/", 1)[1]
    pruefe("  und die Datei wird wirklich ausgeliefert",
           (WEB / pfad).is_file(), str(WEB / pfad))

treffer = re.search(r'PORTAL\s*=\s*"([^"]+)"', text)
pruefe("das Ziel ist das Portal",
       treffer is not None and treffer.group(1).endswith(":5000/tv"),
       treffer.group(1) if treffer else "-")

pruefe("der Schalter ?bleib haelt die Seite stehen",
       "BLEIBEN" in text and "if (!BLEIBEN)" in text,
       "ohne ihn laesst sich das Startbild gar nicht ansehen")

print()
print("Das Startskript")
skript = WURZEL / "box" / "pluggytv-start.sh"
pruefe("es gibt das Startskript", skript.is_file(), str(skript))
sh = skript.read_text(encoding="utf-8") if skript.is_file() else ""

treffer = re.search(r'STARTBILD="([^"]+)"', sh)
pruefe("es benennt ein Startbild", treffer is not None)
if treffer:
    ziel = treffer.group(1)
    pruefe("  und zwar dieselbe Datei, die hier liegt",
           ziel.endswith("/" + seite.name), ziel)

pruefe("fehlt das Startbild, wird gleich das Portal genommen",
       'ERSTE_SEITE="$PORTAL"' in sh,
       "sonst startet der Browser mit einer leeren Adresse")
pruefe("der Browser bekommt ERSTE_SEITE, nicht mehr PORTAL",
       '"$ERSTE_SEITE" >> "$HOME/chrome.log"' in sh)
pruefe("auf das Portal wird im Hintergrund gewartet",
       'echo "Portal nach ${i} s erreichbar"' in sh and ") &" in sh,
       "stand die Schleife davor, blieb der Schirm 40 s leer")
pruefe("keine Zeilenenden von Windows",
       "\r" not in sh, "die Box lehnt solche Skripte ab")

print()
print("Das Logo im Portal")
css = WEB / "static" / "css" / "tv.css"
inhalt = css.read_text(encoding="utf-8") if css.is_file() else ""
treffer = re.search(r'#stage\s*\{[^}]*url\("([^"]+)"\)', inhalt, re.S)
pruefe("die Buehne zeigt ein Logo", treffer is not None)
if treffer:
    quelle = treffer.group(1)
    # ../icons/logo-512.png, gerechnet ab static/css/
    pruefe("  und die Datei gibt es",
           (css.parent / quelle).resolve().is_file(),
           str((css.parent / quelle)))

pruefe("das Videoelement ist durchsichtig",
       re.search(r'#player\s*\{[^}]*background:\s*transparent', inhalt, re.S)
       is not None,
       "sonst liegt ein schwarzes Rechteck ueber dem Logo")
pruefe("in der Ruhe bleibt der Schirm schwarz",
       re.search(r'body\.ruhe\s+#stage\s*\{[^}]*background:\s*#000',
                 inhalt, re.S) is not None,
       "ein wartendes Logo waere das Gegenteil von aus")
pruefe("der Begruessungstext liegt nicht auf dem Logo",
       re.search(r'#idle\s*\{[^}]*bottom:', inhalt, re.S) is not None)

print()
print("Das Logo beim Ein- und Ausschalten")
js = (WEB / "static" / "js" / "tv.js").read_text(encoding="utf-8")

# Gemessen am 11.12.2026: ohne Wartezeit stand das Logo 0,73 s - und
# ueberwiegend, waehrend der Fernseher nach dem Signalwechsel noch gar
# nichts anzeigte. Ein Fernseher braucht dafuer zwei bis fuenf
# Sekunden.
treffer = re.search(r'WECKEN_LOGO_MS\s*=\s*(\d+)', js)
pruefe("beim Aufwachen wartet der Abspieler", treffer is not None)
if treffer:
    pruefe("  und zwar lang genug fuer einen Fernseher (>= 3 s)",
           int(treffer.group(1)) >= 3000, treffer.group(1) + " ms")

pruefe("der Sender startet NICHT sofort beim Aufwachen",
       re.search(r'weckLauf\s*=\s*setTimeout', js) is not None,
       "sonst ist das Logo vorbei, bevor der Fernseher synchron ist")
pruefe("eine eigene Senderwahl bricht die Wartezeit ab",
       re.search(r'function play\([^)]*\)\s*\{\s*(//[^\n]*\n\s*)*'
                 r'weckLaufAbbrechen\(\)', js) is not None,
       "sonst springt es sechs Sekunden spaeter auf den alten zurueck")

treffer = re.search(r'ABSCHIED_LOGO_MS\s*=\s*(\d+)', js)
pruefe("beim Ausschalten gibt es einen Moment Logo", treffer is not None)
pruefe("  das Bild wird VOR der Anfrage angehalten",
       js.find("bildAnhalten();") < js.find('fetch("/api/ruhe"'),
       "der Server kappt das Signal, sobald die Anfrage ankommt")
pruefe("  und bei einem Fehlschlag kommt das Bild zurueck",
       "wiederAnspielen(schaltetAus, vorher)" in js,
       "sonst bliebe das Logo stehen und niemand wuesste warum")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDas Startbild zeigt beim Hochfahren das Logo und findet von "
      "selbst zum Portal." % chr(10))
