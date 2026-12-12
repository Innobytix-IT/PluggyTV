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

# Chrome bleibt in den Pruefungen aus. Seit dem 12.12.2026 faellt
# eine_seite() auf eine von Chrome gerenderte Seite zurueck, wenn im
# Quelltext nichts Brauchbares steht - und genau das pruefen mehrere
# Faelle hier absichtlich. Ohne diese Zeile startete jeder davon einen
# Browser: langsam, netzabhaengig, und auf einem Rechner ohne Chrome
# ein Fehlschlag aus dem falschen Grund.
#
# Der Rueckfall selbst wird in tests/test_rueckfall_chrome.py geprueft,
# gegen einen eigenen kleinen Webserver.
crawler.RENDERN_ERLAUBT = False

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
print("Einzelne Seiten entfernen")
#
# Der Anlass, am 12.12.2026: Die Suche meldete
#
#     Quellensuche 19/19: https://lolmt2.com/ - nichts
#     (keine Playlist im Quelltext)
#
# Eine Abfrage je Durchlauf fuer nichts. Entfernen liess sich eine
# einzelne Zeile vorher nur, indem man die ganze Liste vom Stick
# ersetzte - fuer eine Zeile ein grober Weg.
import tempfile as _tempfile                                 # noqa: E402

_liste = ["https://www.2ix2.com/rtl-live/", "https://lolmt2.com/",
          "https://www.bibeltv.de/livestreams/bibel-tv"]

with _tempfile.TemporaryDirectory() as _ordner:
    _pf = pathlib.Path(_ordner) / "quellen.txt"

    quellen.schreiben(_pf, _liste)
    _b = quellen.entfernen(_pf, ["https://lolmt2.com/"])
    pruefe("die genannte Seite ist weg", _b["entfernt"] == 1)
    pruefe("  die anderen bleiben", _b["nachher"] == 2)
    pruefe("  und es wurde vorher gesichert", bool(_b["gesichert"]),
           "eine Liste, die der Anwender gepflegt hat, loescht man "
           "nicht ohne Rueckweg")
    pruefe("  die Reihenfolge bleibt",
           quellen.lesen(_pf) == [_liste[0], _liste[2]])

    # Nachsichtig beim Vergleich - wer eine Adresse aus einem Protokoll
    # abschreibt, bringt manchmal einen Schraegstrich zu viel mit.
    for _form in ("lolmt2.com", "http://LOLMT2.com", "https://lolmt2.com"):
        quellen.schreiben(_pf, _liste)
        pruefe("  erkannt auch als %r" % _form,
               quellen.entfernen(_pf, [_form])["entfernt"] == 1,
               "ein Loeschbefehl, der schweigend nichts tut, ist "
               "schlimmer als einer, der etwas findet")

    quellen.schreiben(_pf, _liste)
    _b = quellen.entfernen(_pf, ["https://gibtesnicht.test/"])
    pruefe("eine unbekannte Adresse aendert nichts", _b["entfernt"] == 0)
    pruefe("  sie wird aber benannt",
           _b["nicht_gefunden"] == ["gibtesnicht.test"],
           "sonst glaubt der Anwender, es habe geklappt")
    pruefe("  und es wird keine Sicherung angelegt",
           _b["gesichert"] is None,
           "eine Sicherung ohne Aenderung kostet nur Platz")

    pruefe("eine leere Angabe aendert nichts",
           quellen.entfernen(_pf, [])["entfernt"] == 0)

    # Die Liste darf beim Entfernen nicht als Ganzes verschwinden.
    quellen.schreiben(_pf, _liste)
    quellen.entfernen(_pf, _liste)
    pruefe("alles zu entfernen ist erlaubt - und leer, nicht kaputt",
           quellen.lesen(_pf) == [])

pruefe("der Server hat eine Route dafuer",
       "/api/quellen/entfernen" in
       (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8"))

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
print("Eine tote Adresse darf keinen laufenden Sender ueberschreiben")
#
# DER ANLASS, am 12.12.2026
#
# Der Anwender fragte, ob die offizielle ntv-Seite als Quelle taugt.
# Der Crawler fand dort
#
#     https://ntvlivehls-lh.akamaihd.net/i/ntvlivehls_1@409250/master.m3u8
#
# und diese Adresse antwortet mit HTTP 404. Gefunden war sie trotzdem -
# und waere in die Senderliste gewandert, wo sie den funktionierenden
# ntv ueberschrieben haette.
#
# live_rand() prueft nur seinen Tauschkandidaten. Das Gefundene selbst
# hatte nie jemand angefragt.


class _Antwort:
    def __init__(self, status, text):
        self.status_code = status
        self.text = text


def _holen_stub(seite_html, antworten):
    """Ein Holer, der eine Seite und feste Antworten liefert."""
    def nimm(adresse):
        if adresse.startswith("https://seite.test"):
            return _Antwort(200, seite_html)
        for muster, antwort in antworten.items():
            if muster in adresse:
                return antwort
        return _Antwort(404, "<html>weg</html>")
    return nimm


_seite = '<html><body><a href="https://cdn.test/live/master.m3u8">x</a></body></html>'

_e = crawler.eine_seite("https://seite.test/ntv",
                        holen=_holen_stub(_seite, {}))
pruefe("eine 404-Adresse wird NICHT uebernommen", _e["url"] is None,
       "sonst ueberschreibt sie einen laufenden Sender")
pruefe("  der Grund steht im Ergebnis",
       "404" in (_e["fehler"] or ""), repr(_e["fehler"]))
pruefe("  und die verworfene Adresse auch",
       "cdn.test" in (_e.get("tot") or ""),
       "sonst sucht beim naechsten Mal jemand von vorn")

# HTTP 200 allein beweist nichts: Eine Fehlerseite ist auch 200, und
# viele Anbieter liefern bei falschem Pfad eine HTML-Seite statt 404.
_e = crawler.eine_seite(
    "https://seite.test/ntv",
    holen=_holen_stub(_seite,
                      {"cdn.test": _Antwort(200, "<html>nein</html>")}))
pruefe("eine Antwort ohne #EXTM3U wird abgewiesen", _e["url"] is None,
       "HTTP 200 allein beweist nichts")
pruefe("  und als solche benannt",
       "keine Playlist" in (_e["fehler"] or ""), repr(_e["fehler"]))

# Nur die gefundene Adresse antwortet - index.m3u8 nicht. Sonst
# tauscht live_rand darauf, und der Test prueft etwas anderes als er
# behauptet.
_e = crawler.eine_seite(
    "https://seite.test/ntv",
    holen=_holen_stub(_seite,
                      {"live/master.m3u8": _Antwort(200, "#EXTM3U")}))
pruefe("eine echte Playlist wird uebernommen",
       _e["url"] == "https://cdn.test/live/master.m3u8", repr(_e["url"]))
pruefe("  und kein Fehler gemeldet", _e["fehler"] is None)

# Antworten BEIDE, gewinnt der Live-Rand - die Regel vom 08.12.2026
# gilt weiter.
_e = crawler.eine_seite(
    "https://seite.test/ntv",
    holen=_holen_stub(_seite, {"cdn.test": _Antwort(200, "#EXTM3U")}))
pruefe("  antworten beide, gewinnt index.m3u8",
       _e["url"] == "https://cdn.test/live/index.m3u8", repr(_e["url"]))

pruefe("der Server nennt die verworfene Adresse im Protokoll",
       "verworfen: %s" in
       (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8"))

print()
print("Jeder Fundort, aber sortiert nach der FORM")
#
# DAS ZIEL, vom Anwender am 12.12.2026 formuliert
#
#     "ziel ist es das der Crawler auf jeder Seite die einen Stream
#     zur Verfuegung stellt (voellig unabhaengig von endung und
#     format) den stream zuverlaessig findet."
#
# Dazu seine Frage, die einen Fehler aufdeckte:
#
#     "gibt es ueberhaupt livestrems im mp4 format?"
#
# Praktisch nein. MP4 ist ein Dateibehaelter mit festem Ende; ein
# laufender Strom braucht Segmente. Was auf einer Senderseite als .mp4
# liegt, ist fast immer ein Vorschauvideo, ein Beitrag oder Werbung -
# und die Pruefung laesst es durch, weil HTTP 200 und video/mp4
# einwandfrei aussehen.
#
# Darum wird nach der FORM der Adresse sortiert, nicht nach ihrem
# Fundort. Die erste Fassung sortierte nach Fundort und haette auf
# einer Seite mit og:video-Trailer und Live-Strom den Trailer genommen.
_gemischt = ('<meta property="og:video" content="https://a.test/trailer.mp4">'
             '<video src="https://b.test/vorschau.mp4"></video>'
             '{"contentUrl":"https://c.test/beitrag.mp4"}'
             '<a href="https://d.test/live/strom,delivery=hls">live</a>'
             '<a href="https://e.test/live/index.m3u8">auch live</a>'
             '<a href="https://f.test/live/alles.mpd">dash</a>')
_r = crawler.playlist_kandidaten(_gemischt, hoechstens=9)
pruefe("eine echte .m3u8 steht vorn",
       _r[0] == "https://e.test/live/index.m3u8", repr(_r[:2]))
pruefe("  dann die selbst bezeichnete HLS-Adresse",
       _r[1] == "https://d.test/live/strom,delivery=hls")
pruefe("  die MP4-Dateien erst danach",
       all(".mp4" in a for a in _r[2:5]), repr(_r[2:5]))
pruefe("  und DASH zuletzt",
       _r[-1] == "https://f.test/live/alles.mpd",
       "die Box hat kein dash.js - am Geraet gefragt")

print()
print("  Die Fundorte, die eine Seite benutzen kann")
for _roh, _was, _erwartet in [
    ('<video src="/live/stream.m3u8"></video>', "video-Marke, relativ",
     "https://seite.test/live/stream.m3u8"),
    ('<source src="https://a.test/x.m3u8" type="application/x-mpegURL">',
     "source-Marke", "https://a.test/x.m3u8"),
    ('{"@type":"VideoObject","contentUrl":"https://b.test/v.m3u8"}',
     "schema.org contentUrl", "https://b.test/v.m3u8"),
    ('<meta property="og:video" content="https://c.test/og.m3u8">',
     "og:video", "https://c.test/og.m3u8"),
    ('<meta content="https://d.test/t.m3u8" name="twitter:player:stream">',
     "Attribute in anderer Reihenfolge", "https://d.test/t.m3u8"),
]:
    _k = crawler.playlist_kandidaten(_roh, basis="https://seite.test/live/")
    pruefe("    %s" % _was, _k == [_erwartet], repr(_k))

pruefe("  ein Vorschaubild ist kein Strom",
       crawler.playlist_kandidaten(
           '{"contentUrl":"https://e.test/bild.jpg"}') == [],
       "contentUrl zeigt gern auf ein Bild")

print()
print("  Je Format die richtige Frage")


def _kopf_stub(status, typ):
    return lambda adresse: (status, typ)


for _adresse, _stub, _erwartet, _was in [
    ("https://a.test/x.m3u8", {"holen": lambda u: _Antwort(200, "#EXTM3U")},
     True, "HLS mit #EXTM3U"),
    ("https://a.test/x.m3u8", {"holen": lambda u: _Antwort(200, "<html>")},
     False, "HLS ohne #EXTM3U"),
    ("https://a.test/v.mp4", {"kopf": _kopf_stub(200, "video/mp4")},
     True, "MP4 mit passendem Typ"),
    ("https://a.test/v.mp4", {"kopf": _kopf_stub(200, "text/html")},
     False, "MP4, aber HTML dahinter"),
    ("https://a.test/s.mpd", {}, False, "DASH - unspielbar"),
    ("https://a.test/x,delivery=hls",
     {"holen": lambda u: _Antwort(200, "#EXTM3U")}, True, "ohne Endung"),
]:
    _ok, _grund = crawler.liefert_strom(_adresse, **_stub)
    pruefe("    %s" % _was, _ok is _erwartet, _grund)

pruefe("  eine MP4-Datei wird NICHT heruntergeladen",
       "method=\"HEAD\"" in
       (WURZEL / "pluggytv" / "crawler.py").read_text(encoding="utf-8"),
       "4 MB bei 0,8 Mbit/s sind vierzig Sekunden fuer eine Frage, "
       "die der Kopf in einer beantwortet")

print()
print("Mehrere Adressen auf einer Seite - die brauchbare gewinnt")
#
# DER ANLASS, am 12.12.2026
#
# Auf der offiziellen ntv-Seite stehen DREI HLS-Adressen:
#
#     ntvlivehls-lh.akamaihd.net/...        HTTP 404
#     pliventvuso-a.akamaihd.net/...        HTTP 400
#     p-homelive-cf.ntv-cloudfront...       HTTP 200, 4 Varianten
#
# Die brauchbare steht an dritter Stelle. Wer nur die erste nimmt,
# haelt die Seite fuer unbrauchbar - obwohl der offizielle Strom dort
# steht, mit freier Herkunftsregel und ohne Umleiter.
_drei = ('"https://tot.test/i/master.m3u8" '
         '"https://auch-tot.test/live/x.isml/.m3u8" '
         '"https://gut.test/live/ntvhome.m3u8"')

_kand = crawler.playlist_kandidaten(_drei)
pruefe("alle drei werden als Kandidaten erkannt", len(_kand) == 3,
       repr(_kand))
pruefe("  in der Reihenfolge des Quelltexts",
       _kand[0].startswith("https://tot.test"))

_e = crawler.eine_seite(
    "https://seite.test/ntv",
    holen=_holen_stub(
        _drei,
        # Genau dieser Pfad antwortet - nicht jeder auf gut.test.
        # Sonst tauscht live_rand auf index.m3u8, und der Test prueft
        # etwas anderes als er behauptet.
        {"live/ntvhome.m3u8": _Antwort(200, "#EXTM3U"),
         "tot.test": _Antwort(404, "weg"),
         "auch-tot.test": _Antwort(400, "falsch")}))
pruefe("die dritte, brauchbare wird genommen",
       _e["url"] == "https://gut.test/live/ntvhome.m3u8", repr(_e["url"]))
pruefe("  und kein Fehler gemeldet", _e["fehler"] is None,
       "der Fund gilt - die Seite taugt ja")
pruefe("  die verworfenen stehen im Ergebnis",
       len(_e.get("uebersprungen") or []) == 2,
       "im Protokoll soll stehen, dass die Seite auch Schrott enthaelt")
pruefe("  mit dem Grund je Adresse",
       any("404" in v for v in _e["uebersprungen"]),
       repr(_e.get("uebersprungen")))

# Taugt keine, ist es ein Fehlschlag - aber ein benannter.
_e = crawler.eine_seite(
    "https://seite.test/ntv",
    holen=_holen_stub(_drei, {}))
pruefe("taugt keine, gibt es keinen Fund", _e["url"] is None)
pruefe("  und die Zahl steht in der Meldung",
       "3 Adresse" in (_e["fehler"] or ""), repr(_e["fehler"]))

pruefe("hoechstens vier werden ausprobiert",
       len(crawler.playlist_kandidaten(
           " ".join('"https://x%d.test/a.m3u8"' % i for i in range(9)))) == 4,
       "jeder Versuch kostet eine Anfrage, und auf der Box kann das "
       "ueber Mobilfunk laufen")

pruefe("Rueckspul-Adressen kommen zuletzt, fliegen aber nicht weg",
       crawler.playlist_kandidaten(
           '"https://a.test/X/rewind-600.m3u8" "https://a.test/X/index.m3u8"')
       == ["https://a.test/X/index.m3u8",
           "https://a.test/X/rewind-600.m3u8"],
       "liefert keine andere, ist ein verspaetetes Bild besser als keines")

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

# Vom Anwender gefragt: "koennen beide crawler (intern und extern)
# jetzt das selbe?" Dieselbe Datei zu importieren genuegt dafuer
# nicht - es kommt darauf an, WELCHE Funktion aufgerufen wird.
#
# Am 12.12.2026 standen im Werkzeug drei Methoden, die sendername(),
# playlist_finden() und live_rand() EINZELN aufriefen. Aufgerufen hat
# sie niemand mehr, aber sie sahen aus wie die Verarbeitungskette des
# Werkzeugs - und umgingen genau das, was eine_seite() leistet:
# mehrere Kandidaten der Reihe nach, und jeden nachgefragt.
_aufrufe = {z.split("crawler.")[1].split("(")[0]
            for z in werkzeug.splitlines()
            if "crawler." in z and not z.strip().startswith("#")}
pruefe("beide gehen durch durchlauf()", "durchlauf" in _aufrufe,
       repr(sorted(_aufrufe)))
pruefe("  und das Werkzeug ruft nichts daneben auf",
       _aufrufe <= {"durchlauf", "als_m3u"},
       "sonst umgeht es die Nachpruefung: %s" % sorted(_aufrufe))

_server = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
_box = {z.split("crawler_modul.")[1].split("(")[0]
        for z in _server.splitlines()
        if "crawler_modul." in z and not z.strip().startswith("#")}
pruefe("  die Box auch nicht", _box <= {"durchlauf", "als_m3u"},
       repr(sorted(_box)))
pruefe("  und beide benutzen dieselben Funktionen",
       _aufrufe == _box or _aufrufe <= _box or _box <= _aufrufe,
       "Werkzeug %s, Box %s" % (sorted(_aufrufe), sorted(_box)))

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
