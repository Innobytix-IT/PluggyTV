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
vorlage = (WEB / "templates" / "tv.html").read_text(encoding="utf-8")

# Der erste Versuch legte das Logo als Hintergrundbild unter die
# Buehne. Das konnte nicht funktionieren: Chrome legt das Videobild
# mit Hardware-Dekodierung auf eine eigene Ebene der Grafikkarte und
# stanzt dafuer ein Loch in die Seite. Was dahinter liegt, sieht
# niemand - der Zuschauer sah grau. Nachgewiesen am 11.12.2026 mit
# einem roten Rechteck UEBER dem Video: sofort sichtbar, waehrend das
# Logo dahinter nie erschien.
pruefe("das Logo haengt VOR dem Video, nicht dahinter",
       'id="weckbild"' in vorlage, "in tv.html fehlt das Schild")
pruefe("  das Videoelement steht davor in der Vorlage",
       vorlage.find('id="player"') < vorlage.find('id="weckbild"'),
       "sonst liegt das Schild im Stapel darunter")
pruefe("  die Buehne traegt KEIN Logo mehr im Hintergrund",
       re.search(r'#stage\s*\{[^}]*url\(', inhalt, re.S) is None,
       "das war der Versuch, der am Loch im Bild scheiterte")

# Sendername, Verbindungspunkt und Begruessung haben "z-index: auto".
# Eine Zahl schlaegt jedes auto, egal an welcher Stelle in der Vorlage -
# mit z-index 1 verdeckte das Schild sie alle, auch die Meldung
# "Sender liefert kein Bild". Bei 0 entscheidet die Reihenfolge, und die
# stimmt.
treffer = re.search(r'#weckbild\s*\{[^}]*z-index:\s*(\d+)', inhalt, re.S)
pruefe("das Schild hat einen Rang", treffer is not None)
if treffer:
    pruefe("  und zwar 0, nicht hoeher",
           treffer.group(1) == "0",
           "z-index " + treffer.group(1) + " verdeckt Sendername und Hinweise")
for nachbar in ("idle", "overlay", "linkstate"):
    stelle = vorlage.find('id="%s"' % nachbar)
    pruefe("  %s steht in der Vorlage nach dem Schild" % nachbar,
           stelle > vorlage.find('id="weckbild"') and stelle > 0,
           "bei gleichem Rang entscheidet die Reihenfolge")

pruefe("es erscheint, wenn kein Bild da ist",
       "body.kein-bild #weckbild" in inhalt)
pruefe("und in der Ruhe gerade nicht",
       "body.ruhe #weckbild { display: none; }" in inhalt,
       "ein wartendes Logo waere das Gegenteil von aus")

quelle = re.search(r'id="weckbild"[\s\S]{0,400}?logo-(\d+)\.png', vorlage)
pruefe("im Schild haengt wirklich ein Logo", quelle is not None)
if quelle:
    pruefe("  und die Datei gibt es",
           (WEB / "static" / "icons" / ("logo-%s.png" % quelle.group(1))).is_file())

pruefe("in der Ruhe bleibt der Schirm schwarz",
       re.search(r'body\.ruhe\s+#stage\s*\{[^}]*background:\s*#000',
                 inhalt, re.S) is not None,
       "ein wartendes Logo waere das Gegenteil von aus")
pruefe("der Begruessungstext liegt nicht auf dem Logo",
       re.search(r'#idle\s*\{[^}]*bottom:', inhalt, re.S) is not None)

js_p = WEB / "static" / "js" / "tv.js"
js0 = js_p.read_text(encoding="utf-8")
pruefe("ein Waechter schaltet das Schild",
       "bildzustandPruefen" in js0 and "setInterval(bildzustandPruefen" in js0)
pruefe("  ein stehendes Bild gilt nicht als leerer Schirm",
       "const leer = !hatStrom || q === 0;" in js0,
       "sonst laege das Logo ueber dem Bild, wenn jemand anhaelt")

print()
print("Einblendungen verschwinden auch wieder")
js_p0 = WEB / "static" / "js" / "tv.js"
jsv = js_p0.read_text(encoding="utf-8")

# Die Programminfo unten (#epgnow) traegt Titel, Zeiten und den
# Fortschrittsbalken. Sie soll nach EINBLENDUNG_MS verschwinden - so,
# wie es ein Fernseher macht.
#
# Bis zum 12.12.2026 loeschte die periodische Auffrischung der
# Programmdaten den Ausblendzeitgeber, ohne einen neuen zu setzen.
# Traf sie die wenigen Sekunden, in denen die Einblendung sichtbar
# war, blieb diese stehen, bis etwas anderes sie wegnahm.
# Bis zur DEFINITION von verbergen() schneiden, nicht bis zum ersten
# Vorkommen des Wortes - "this.verbergen()" steht schon mitten in
# zeigeLaufende(), und daran war mein erster Ausschnitt zu kurz.
_bereich = jsv[jsv.find("zeigeLaufende(nurAuffrischen)"):]
_ende = _bereich.find(chr(10) + "    verbergen() {")
_bereich = _bereich[:_ende if _ende > 0 else len(_bereich)]
_loeschen = _bereich.find("clearTimeout(this.blendTimer)")
_abfrage = _bereich.find("if (!nurAuffrischen)")
pruefe("das Ausblenden wird beim Auffrischen nicht geloescht",
       0 < _abfrage < _loeschen,
       "steht clearTimeout VOR der Abfrage, bleibt die Einblendung "
       "stehen, wenn eine Auffrischung sie trifft")
pruefe("  und der neue Zeitgeber steht daneben",
       "setTimeout(() => this.verbergen()" in _bereich)

# Die Bedienleiste des Browsers (die Zeitlinie unten, wie bei YouTube).
# Chrome blendet sie nach Untaetigkeit aus - aber dieser Zeitgeber wird
# von Zeigerbewegung angestossen, und sie blieb deshalb stehen, bis der
# Sender neu gewaehlt wurde. Die Box hat einen Zeiger: den Mausmodus der
# Fernbedienung.
vorlage_tv = (WEB / "templates" / "tv.html").read_text(encoding="utf-8")
pruefe("das Videoelement startet ohne Bedienelemente",
       "playsinline></video>" in vorlage_tv,
       "mit controls im Markup hat Chrome die Hoheit darueber")
pruefe("  das Skript schaltet sie bei Zeigerbewegung ein",
       "bedienleisteZeigen" in jsv and "pointermove" in jsv)
pruefe("  und blendet sie selbst wieder aus",
       'removeAttribute("controls")' in jsv)
_zeit = re.search(r"BEDIENLEISTE_MS\s*=\s*(\d+)", jsv)
pruefe("  mit genug Zeit zum Zielen",
       _zeit is not None and int(_zeit.group(1)) >= 5000,
       "wer im Mausmodus zielt, haelt zwischendurch inne")

# Ein toter Sender ist kein belegter Sender.
#
# Bis zum 12.12.2026 galt jeder gescheiterte Playlist-Abruf als
# belegter Sitzungsplatz. Bei 403 stimmt das; bei 404 nicht - dann
# gibt es den Sender an dieser Adresse nicht mehr, und Warten hilft
# nie. Aufgefallen an ntv, das als einziger von 17 privaten Sendern
# 404 lieferte, waehrend auf dem Fernseher "Sender vergibt gerade
# keinen Platz" stand.
pruefe("ein 404 wird als defekt gemeldet, nicht als belegt",
       "Stream defekt" in jsv,
       "Wortlaut des Anwenders")
pruefe("  und 404 wie 410 lösen das aus",
       "status === 404" in jsv and "status === 410" in jsv)
pruefe("  der Fehlercode wird ueberhaupt weitergereicht",
       "data.response && data.response.code" in jsv,
       "hls.js kennt ihn - er wurde nur weggeworfen")
pruefe("  und bei einem defekten Sender wird nicht gewartet",
       jsv.find("Stream defekt") < jsv.find("warte auf einen freien Platz"),
       "die Rueckgabe muss VOR dem Warten stehen")

pruefe("die obere Einblendung macht es richtig",
       jsv.find("clearTimeout(overlayTimer);")
       < jsv.find("overlayTimer = setTimeout"),
       "dort folgt das Neusetzen unmittelbar")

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
