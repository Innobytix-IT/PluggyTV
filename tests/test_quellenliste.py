"""Die Quellenliste: vom Stick auf die Box, und dann abgesucht.

    python tests/test_quellenliste.py

Der Anwender hat es am 11.12.2026 so beschrieben: "so wie wir es
geschafft haben, dass ein usb stick mit einer m3u senderliste
automatisch erkannt wird, so koennte auch die crawler liste auf dem usb
stick automatisch erkannt und auf die box kopiert werden."

ZWEI DINGE, DIE SICH NICHT AEHNLICH SEHEN DUERFEN

Eine Senderliste enthaelt fertige Stroeme und spielt sofort. Eine
Quellenliste enthaelt SEITEN, auf denen erst gesucht werden muss. Wer
das verwechselt, drueckt "Ersetzen" und wundert sich, warum danach
keine Sender da sind. Der Anwender hat denselben Punkt gemacht: "es
soll aber auf der fernbedienung fuer den anwender deutlich gemacht
werden ob es sich um eine erkannte crawlerliste oder um eine bereits
fertig vorbereitete m3u senderliste handelt."

Deshalb prueft diese Datei nicht nur, dass beides funktioniert,
sondern auch, dass beides unterscheidbar bleibt.
"""

import pathlib
import re
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from pluggytv import crawler, quellen, stick      # noqa: E402

WURZEL = pathlib.Path(__file__).resolve().parent.parent
fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-56s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


def ordner():
    return pathlib.Path(tempfile.mkdtemp())


print("Der Stick unterscheidet die beiden Arten")
d = ordner()
(d / "LiveTVCrawlerListe.txt").write_text(
    "# meine Quellen\n\nhttps://example.test/rtl\nhttps://example.test/vox\n",
    encoding="utf-8")
(d / "pluggytv.m3u").write_text(
    "#EXTM3U\n#EXTINF:-1,A\nhttp://a.test/b.m3u8\n", encoding="utf-8")
(d / "senderliste.txt").write_text(
    "#EXTM3U\n#EXTINF:-1,B\nhttp://a.test/c.m3u8\n", encoding="utf-8")
(d / "notizen.txt").write_text("Einkaufszettel\nMilch\n", encoding="utf-8")
(d / "mitmarke.txt").write_bytes(
    "\ufeffhttps://example.test/ntv\n".encode("utf-8"))

pruefe("eine Liste von Seitenadressen ist eine Quellenliste",
       stick._ist_quellenliste(d / "LiveTVCrawlerListe.txt"))
pruefe("  auch mit Byte-Reihenfolge-Marke am Anfang",
       stick._ist_quellenliste(d / "mitmarke.txt"),
       "Windows-Editoren setzen sie gern")
pruefe("eine .m3u ist KEINE Quellenliste",
       not stick._ist_quellenliste(d / "pluggytv.m3u"),
       "ihre #-Zeilen sehen wie Kommentare aus, darunter steht http")
pruefe("eine .txt mit #EXTM3U auch nicht",
       not stick._ist_quellenliste(d / "senderliste.txt"))
pruefe("ein Einkaufszettel ist gar nichts",
       not stick._ist_quellenliste(d / "notizen.txt"))

# gefunden() arbeitet auf einem Einhaengeort mit Unterverzeichnis je
# Datentraeger - also einen nachbauen.
ort = ordner()
traeger = ort / "sdb1"
traeger.mkdir()
for name in ("LiveTVCrawlerListe.txt", "pluggytv.m3u", "notizen.txt"):
    (traeger / name).write_bytes((d / name).read_bytes())

funde = {f.pfad.name: f for f in stick.gefunden(ort=ort)}
pruefe("der Einkaufszettel taucht gar nicht auf",
       "notizen.txt" not in funde, repr(sorted(funde)))
pruefe("die Senderliste wird als Senderliste gemeldet",
       funde.get("pluggytv.m3u") and funde["pluggytv.m3u"].art == "sender")
pruefe("die Quellenliste als Quellenliste",
       funde.get("LiveTVCrawlerListe.txt")
       and funde["LiveTVCrawlerListe.txt"].art == "quellen")
pruefe("  und die Art steht auch in der Antwort an die Oberflaeche",
       funde["LiveTVCrawlerListe.txt"].as_dict().get("art") == "quellen")
pruefe("gefunden und lesbar heisst dasselbe",
       stick.lesen(funde["LiveTVCrawlerListe.txt"].pfad, ort=ort).strip() != "",
       "sonst waere eine Datei gefunden, aber nicht einlesbar")
try:
    stick.lesen(traeger / "notizen.txt", ort=ort)
    abgelehnt = False
except ValueError:
    abgelehnt = True
pruefe("  und eine beliebige .txt bleibt unlesbar", abgelehnt,
       "die Oberflaeche reicht den Pfad von aussen herein")

print()
print("Die Liste auf der Box")
d = ordner()
p = quellen.dateipfad(d)
adressen = quellen.aus_text(
    "# Kopf\n\nhttps://a.test/rtl\nkein-link\nhttps://a.test/vox\n"
    "https://a.test/rtl\n")
pruefe("Kommentare, Leerzeilen und Nicht-Adressen fallen weg",
       adressen == ["https://a.test/rtl", "https://a.test/vox"],
       repr(adressen))
pruefe("  Dubletten auch, aber die Reihenfolge bleibt",
       adressen[0].endswith("rtl"),
       "der Anwender sortiert seine Liste nach Sendern")

quellen.schreiben(p, ["https://a.test/rtl", "https://a.test/vox"])
pruefe("die geschriebene Liste liest sich wieder",
       quellen.lesen(p) == ["https://a.test/rtl", "https://a.test/vox"])
pruefe("  und sie erklaert im Kopf, was sie ist",
       "SEITEN" in p.read_text(encoding="utf-8"),
       "sonst haelt sie spaeter jemand fuer eine Senderliste")

neue = ["https://a.test/vox", "https://a.test/ntv"]
v = quellen.vergleich(neue, quellen.lesen(p))
pruefe("die Vorschau sagt vorher, was passiert",
       v["neu"] == ["https://a.test/ntv"]
       and v["bekannt"] == ["https://a.test/vox"]
       and v["wegfallend"] == ["https://a.test/rtl"], repr(v))

bericht = quellen.uebernehmen(p, neue, ersetzen=False)
pruefe("Ergaenzen verliert nichts",
       quellen.lesen(p) == ["https://a.test/rtl", "https://a.test/vox",
                            "https://a.test/ntv"], repr(quellen.lesen(p)))
pruefe("  und sichert vorher", bool(bericht["gesichert"]))
kopie = d / bericht["gesichert"]
pruefe("  die Sicherung enthaelt den Stand VON VORHER",
       quellen.lesen(kopie) == ["https://a.test/rtl", "https://a.test/vox"],
       "eine Sicherung nach der Aenderung sichert den Schaden")

bericht = quellen.uebernehmen(p, neue, ersetzen=True)
pruefe("Ersetzen laesst nur gelten, was auf dem Stick steht",
       quellen.lesen(p) == neue, repr(quellen.lesen(p)))
pruefe("  und sagt, wie viele weggefallen sind",
       bericht["entfernt"] == 1, repr(bericht["entfernt"]))

print()
print("Die Suche selbst")


class Antwort:
    def __init__(self, status=200, text=""):
        self.status_code = status
        self.text = text


SEITEN = {
    # Diese Adresse trifft die Namenstabelle ("rtl-live" -> "RTL").
    "https://a.test/rtl-live": Antwort(
        200, '<title>RTL Live Stream Kostenlos Ohne Anmeldung</title>'
             'var u="https://s.test/rtl/rewind-600.m3u8";'),
    # Diese nicht - hier muss der Seitentitel einspringen.
    "https://a.test/unbekannter-sender": Antwort(
        200, '<title>Mein Sender - jetzt live</title>'
             'var u="https://s.test/x/index.m3u8";'),
    "https://s.test/rtl/index.m3u8": Antwort(200, "#EXTM3U\n#EXT-X-TARGETDURATION:4\n"),
    "https://a.test/kaputt": Antwort(500, ""),
    "https://a.test/ohne": Antwort(200, "<title>Nichts</title>kein Strom hier"),
}


def stub(adresse):
    if adresse not in SEITEN:
        raise OSError("nicht erreichbar")
    return SEITEN[adresse]


e = crawler.eine_seite("https://a.test/rtl-live", holen=stub)
pruefe("eine Seite liefert Name und Adresse",
       e["name"] == "RTL" and e["url"], repr(e))
pruefe("  der Name kommt aus der Tabelle, nicht vom Seitentitel",
       e["name"] == "RTL",
       "der Titel waere 'RTL Live Stream Kostenlos Ohne Anmeldung' "
       "gewesen - so ein Name passt auf keinen Eintrag der Senderliste")
pruefe("  und die Live-Rand-Regel greift",
       e["url"] == "https://s.test/rtl/index.m3u8",
       "rewind-600 war am 08.12.2026 um 605 s zurueckversetzt")

e = crawler.eine_seite("https://a.test/unbekannter-sender", holen=stub)
pruefe("ohne Tabelleneintrag springt der Seitentitel ein",
       e["name"] == "Mein Sender", repr(e["name"]))

e = crawler.eine_seite("https://a.test/kaputt", holen=stub)
pruefe("eine Seite mit HTTP 500 wirft nicht, sondern meldet",
       e["url"] is None and "500" in (e["fehler"] or ""), repr(e))
e = crawler.eine_seite("https://a.test/weg", holen=stub)
pruefe("eine unerreichbare Seite ebenso",
       e["url"] is None and e["fehler"], repr(e))
e = crawler.eine_seite("https://a.test/ohne", holen=stub)
pruefe("eine Seite ohne Strom auch",
       e["url"] is None and "Playlist" in (e["fehler"] or ""), repr(e))

gemeldet = []
alle = crawler.durchlauf(
    ["https://a.test/rtl-live", "https://a.test/kaputt", "https://a.test/ohne"],
    melder=lambda n, g, e: gemeldet.append(n), holen=stub)
pruefe("ein Fehlschlag beendet den Durchlauf nicht",
       len(alle) == 3, repr(len(alle)))
pruefe("  und jeder Schritt wird gemeldet",
       gemeldet == [1, 2, 3], repr(gemeldet),)

text = crawler.als_m3u([a for a in alle if a["url"]])
pruefe("das Ergebnis ist eine Senderliste",
       text.startswith("#EXTM3U") and "RTL" in text
       and "index.m3u8" in text, repr(text[:60]))
pruefe("  und nur mit den Fundstuecken",
       text.count("#EXTINF") == 1, repr(text.count("#EXTINF")))

print()
print("Suchen ohne Stick")
#
# Vom Anwender angestossen: "dann koennte man das interne crawlertool
# auch dann laufen lassen wenn kein usb stick mit einer crawlerliste
# angesteckt ist."
#
# Die Lehre aus dem Befund: Server, Knopf und Anschluss waren da - und
# NICHTS machte den Knopf sichtbar. Er stand auf display:none und
# blieb es, und ich hatte die Zeile als fertig gemeldet. Geprueft wird
# deshalb die ganze Kette, nicht ihre Teile.
_rjs = (WURZEL / "pluggytv" / "web" / "static" / "js" / "remote.js").read_text(
    encoding="utf-8")
_rhtml = (WURZEL / "pluggytv" / "web" / "templates" / "remote.html").read_text(
    encoding="utf-8")

pruefe("die Menuezeile steht in der Vorlage",
       'id="quellen-open"' in _rhtml)
pruefe("  sie ist anfangs verborgen",
       'id="quellen-open" style="display:none"' in _rhtml,
       "ohne gespeicherte Liste waere sie ein Knopf ins Leere")
pruefe("  ein Druck startet die Suche",
       '$("#quellen-open")' in _rjs and "this.suchen()" in _rjs)
pruefe("  und ETWAS macht sie sichtbar",
       "quellenzeile" in _rjs,
       "das war die Luecke: Knopf da, Anschluss da, niemand zeigte ihn")

pruefe("gefragt wird beim Verbinden",
       _rjs.count("this.quellenzeile()") >= 3,
       "beim Verbinden, nach dem Einlesen und nach der Suche")
pruefe("  die Zahl entscheidet, nicht die Vermutung",
       'zeile.style.display = anzahl ? "" : "none"' in _rjs)
pruefe("  eine laufende Suche ist zu sehen",
       "Suche laeuft" in _rjs)
pruefe("  und am Ende steht die Unterzeile wieder richtig",
       "if (msg.fehler) { toast(\"Suche abgebrochen" in _rjs
       and _rjs.index("this.quellenzeile();\n      if (msg.fehler)")
       < _rjs.index("if (msg.fehler) { toast"),
       "auch wenn die Suche scheitert - sonst steht da fuer immer "
       "'Suche laeuft'")

pruefe("der Server kann ohne Stick suchen",
       "/api/quellen/suchen" in (WURZEL / "pluggytv" / "server.py").read_text(
           encoding="utf-8"))

print()
print("Wie Seiten HLS angeben - drei Wege")
#
# Weg 2 und 3 kamen am 12.12.2026 dazu. Anlass war BILD TV, dessen
# Adresse auf ",delivery=hls" endet statt auf ".m3u8" - Weg 1 fand
# dort nichts. Beschrieben ist damit aber nicht BILD, sondern WIE
# SEITEN HLS ANGEBEN.
_faelle = [
    ("eine Adresse auf .m3u8",
     'var u="https://a.test/live/index.m3u8";',
     "https://a.test/live/index.m3u8"),
    ("in JSON als \"hls\" bezeichnet",
     '{"sourceConfig":{"hls":"https://x.test/1,delivery=hls"}}',
     "https://x.test/1,delivery=hls"),
    ("  auch HTML-maskiert im script-Element",
     "&quot;hls&quot;:&quot;https://y.test/2,delivery=hls&quot;",
     "https://y.test/2,delivery=hls"),
    ("  auch mit maskierten Schraegstrichen",
     '{"hls":"https:\\/\\/z.test\\/3,delivery=hls"}',
     "https://z.test/3,delivery=hls"),
    ("eine Adresse, die sich selbst als HLS ausweist",
     'href="https://w.test/4,delivery=hls"',
     "https://w.test/4,delivery=hls"),
    ("nichts dergleichen ergibt nichts",
     "<html>kein Strom hier</html>", None),
]
for _was, _roh, _erwartet in _faelle:
    pruefe(_was, crawler.playlist_finden(_roh) == _erwartet,
           repr(crawler.playlist_finden(_roh)))

print()
print("Live schlaegt Rueckspulen")
#
# Am 12.12.2026 tauschte die Quellensuche bei DMAX eine funktionierende
# Live-Adresse gegen "rewind-600.m3u8" - weil die im Quelltext zuerst
# stand. An den Segmentnummern gemessen:
#
#     index.m3u8        Sequenz 29958   33 s hinter der Uhr
#     rewind-600.m3u8   Sequenz 29863   10 min 3 s hinter der Uhr
#
# Beide liefern HTTP 200. Kein Prueflauf haette das gefunden - der
# Zuschauer merkt nur, dass das Spiel vorbei ist, wenn die Nachrichten
# es melden.
_rueckspul = [
    ("Rueckspulen steht zuerst im Quelltext",
     'a="https://d.test/X/rewind-600.m3u8"; b="https://d.test/X/index.m3u8"',
     "https://d.test/X/index.m3u8"),
    ("  timeshift ebenso",
     '"https://d.test/timeshift/x.m3u8" "https://d.test/live/x.m3u8"',
     "https://d.test/live/x.m3u8"),
    ("  dvr und catch-up auch",
     '"https://d.test/dvr/a.m3u8" "https://d.test/catch-up/b.m3u8" '
     '"https://d.test/c.m3u8"',
     "https://d.test/c.m3u8"),
]
for _was, _roh, _erwartet in _rueckspul:
    pruefe(_was, crawler.playlist_finden(_roh) == _erwartet,
           repr(crawler.playlist_finden(_roh)))

pruefe("bietet die Seite NUR Rueckspulen, ist das besser als nichts",
       crawler.playlist_finden('"https://d.test/X/rewind-600.m3u8"')
       == "https://d.test/X/rewind-600.m3u8",
       "ein verspaetetes Bild schlaegt ein schwarzes")

pruefe("sonst bleibt es beim ersten Fund",
       crawler.playlist_finden(
           '"https://d.test/1.m3u8" "https://d.test/2.m3u8"')
       == "https://d.test/1.m3u8",
       "die Regel greift nur, wo sie etwas zu entscheiden hat")

pruefe("eine echte .m3u8 schlaegt die Vermutung",
       crawler.playlist_finden(
           '{"hls":"https://b.test/x,delivery=hls"} und '
           'https://a.test/i.m3u8') == "https://a.test/i.m3u8",
       "Weg 1 ist eine Tatsache, Weg 3 eine Vermutung - "
       "wer zuerst raet, findet schlechter")

print()
print("Eine Logik, nicht zwei")
werkzeug = (WURZEL / "werkzeuge" / "m3u8-listen-generator.py").read_text(
    encoding="utf-8")
pruefe("das Werkzeug holt die Logik aus dem Modul",
       "from pluggytv import crawler" in werkzeug)
pruefe("  und hat keine eigene Namenstabelle mehr",
       "NAME_MAPPING = {" not in werkzeug,
       "zwei Abschriften laufen frueher oder spaeter auseinander")
pruefe("  und kein eigenes Suchmuster",
       ".m3u8(?:" not in werkzeug)
pruefe("  und keine eigene Live-Rand-Regel",
       "/index.m3u8\")" not in werkzeug)

print()
print("Die Fernbedienung sagt, was sie gefunden hat")
js = (WURZEL / "pluggytv" / "web" / "static" / "js" / "remote.js").read_text(
    encoding="utf-8")
html = (WURZEL / "pluggytv" / "web" / "templates" / "remote.html").read_text(
    encoding="utf-8")
css = (WURZEL / "pluggytv" / "web" / "static" / "css" / "app.css").read_text(
    encoding="utf-8")

pruefe("die Zeile traegt eine sichtbare Marke",
       "art-quellen" in js and "art-sender" in js)
pruefe("  und die Marke ist gestaltet", ".art-quellen" in css)
pruefe("  sie steht VOR dem Dateinamen",
       js.find("marke + fund.name") > 0,
       "sonst liest man erst den Namen und raet die Art")
pruefe("die Meldung beim Anstecken nennt die Art",
       "Quellenliste erkannt" in js and "Sender- und Quellenliste" in js)
pruefe("Titel und Hinweis wechseln mit der Auswahl",
       "artAnzeigen" in js and "stick-hinweis-quellen" in html)
pruefe("  der Hinweis erklaert, dass es noch keine Sender sind",
       "noch keine Sender" in html)
pruefe("der Knopf zum Suchen gehoert nur zur Quellenliste",
       'id="stick-suchzeile" style="display:none"' in html
       and "stick-suchzeile" in js)
pruefe("die Antwort auf eine Quellenliste wird eigens behandelt",
       'daten.art === "quellen"' in js,
       "sonst meldet sie 'null Sender eingelesen'")
pruefe("der Fortschritt der Suche wird angezeigt",
       '"quellensuche"' in js and "Stick.fortschritt" in js)
pruefe("nach dem Uebernehmen startet die Suche von selbst",
       "await this.suchen();" in js,
       "so hat der Anwender es beschrieben")
pruefe("und laesst sich spaeter auch ohne Stick anstossen",
       'id="quellen-open"' in html and "standPruefen" in js,
       "der haeufigere Fall: die Liste stimmt, der Anbieter ist umgezogen")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sStick, Ablage, Suche - und beide Arten bleiben "
      "unterscheidbar." % chr(10))
