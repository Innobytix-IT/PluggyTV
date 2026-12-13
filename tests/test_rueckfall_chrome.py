"""Der Rueckfall auf Chrome - fuer Adressen, die JavaScript erst baut.

    python tests/test_rueckfall_chrome.py

DAS ZIEL, vom Anwender am 12.12.2026 formuliert

    "ziel ist es das der Crawler auf jeder Seite die einen Stream zur
    Verfuegung stellt (voellig unabhaengig von endung und format) den
    stream zuverlaessig findet."

Ein statischer Abruf sieht nur, was im Quelltext steht. Baut der
Player seine Adresse erst per JavaScript zusammen, findet kein
Suchmuster sie.

WAS DIE MESSUNG DAZU SAGT

Bei der ntv-Seite half das Rendern NICHT: gerendert 725 406 Zeichen
gegen statisch 716 185, und beide ergaben dieselben sieben
Kandidaten. Gekostet haette es 16 Sekunden.

Darum laeuft Chrome nur, wenn der statische Weg gescheitert ist. Diese
Datei prueft beides: dass er dann hilft, und dass er sonst
ausbleibt.

SEIT DEM 13.12.2026 SIEHT ER AUCH ZU

Der Anwender fragte, warum sein Browser ZDF abspielt, wenn auf der
Seite keine Adresse steht. Nachgemessen: Der Player holt sie von einer
Schnittstelle, und zu SEHEN ist sie trotzdem.

    zdf-hls-15.akamaized.net/hls/live/2016498/de/high/master.m3u8

Der Rueckfall nimmt deshalb zuerst, was der Player wirklich geholt hat,
und erst danach den gerenderten Quelltext. Beides aus EINEM
Chrome-Start.

WARUM EIN EIGENER WEBSERVER

Weil eine echte Seite, die sich morgen aendert, keine Pruefung ist.
Hier wird eine Seite gebaut, deren Adresse NUR per JavaScript
entsteht - der Fall ist damit garantiert, nicht erhofft.
"""

import http.server
import pathlib
import socketserver
import sys
import threading
import time

WURZEL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import crawler        # noqa: E402

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-58s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


# Die Adresse wird aus zwei Haelften zusammengesetzt, damit sie im
# Quelltext NICHT zu finden ist - auch nicht mit einem Suchmuster,
# das HTML- und JSON-Maskierungen aufloest.
SEITE = b"""<!DOCTYPE html><html><head><title>Testsender</title></head>
<body><div>Kein Strom im Quelltext.</div>
<script>
  var a = "stro", b = "m.m3u8";
  var el = document.createElement("video");
  el.src = "/" + a + b;
  document.body.appendChild(el);
</script></body></html>"""

PLAYLIST = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nv.ts\n"


class Dienst(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/strom.m3u8"):
            koerper, typ = PLAYLIST, "application/vnd.apple.mpegurl"
        else:
            koerper, typ = SEITE, "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(koerper)))
        self.end_headers()
        self.wfile.write(koerper)

    def log_message(self, *a):
        pass


print("Ist Chrome ueberhaupt da?")
pfad = crawler.chrome_pfad()
if not pfad:
    print("  Kein Chrome gefunden - der Rueckfall ist dann einfach aus.")
    print("  Geprueft wird nur, dass er dann NICHTS tut.")
    _dom, _grund = crawler.gerendert_holen("http://127.0.0.1:1/x")
    pruefe("ohne Chrome liefert gerendert_holen nichts", _dom is None)
    pruefe("  und sagt warum", "kein Chrome" in _grund, repr(_grund))
    print("%sNichts zu pruefen ohne Chrome - und das ist kein Fehler."
          % chr(10))
    sys.exit(0)
print("  %s" % pfad)

with socketserver.TCPServer(("127.0.0.1", 0), Dienst) as server:
    hafen = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    U = "http://127.0.0.1:%d/live" % hafen

    print()
    print("Im Quelltext steht die Adresse nicht")
    roh = crawler._holen(U).text
    pruefe("der statische Abruf findet nichts",
           crawler.playlist_kandidaten(roh, basis=U) == [],
           "sonst prueft diese Datei den falschen Fall")
    pruefe("  obwohl die Seite da ist", "Testsender" in roh)

    print()
    print("Ohne Rendern bleibt es dabei")
    crawler.RENDERN_ERLAUBT = False
    ohne = crawler.eine_seite(U)
    pruefe("kein Fund", ohne["url"] is None)
    pruefe("  mit Begruendung",
           "keine Playlist" in (ohne["fehler"] or ""), repr(ohne["fehler"]))
    pruefe("  und nicht als gerendert markiert",
           not ohne.get("gerendert"))

    print()
    print("Mit Rendern findet Chrome sie")
    crawler.RENDERN_ERLAUBT = True
    t0 = time.time()
    mit = crawler.eine_seite(U)
    dauer = time.time() - t0
    pruefe("die Adresse ist gefunden",
           mit["url"] == "http://127.0.0.1:%d/strom.m3u8" % hafen,
           repr(mit["url"]))
    # Seit dem 13.12.2026 sieht der Rueckfall dem Browser beim Holen
    # zu, statt nur seinen fertigen Quelltext zu lesen. Diese Seite
    # wird deshalb nicht mehr "gerendert" gefunden, sondern
    # "beobachtet": Der Browser HOLT /strom.m3u8, und das ist das
    # staerkere Zeugnis.
    pruefe("  und als beobachtet gekennzeichnet",
           mit.get("beobachtet") is True, repr(mit))
    pruefe("  im Protokoll steht, dass es den Umweg brauchte",
           bool(mit.get("beobachtet") or mit.get("gerendert")))
    pruefe("  kein Fehler mehr gemeldet", mit.get("fehler") is None)
    print("  (Dauer: %.1f s)" % dauer)

    print()
    print("Der Rueckfall laeuft NUR nach einem Fehlschlag")
    # Eine Seite, die ihre Adresse im Quelltext hat: Chrome darf nicht
    # anlaufen. Gemessen wird das an der Zeit - ein Browserstart
    # kostet Sekunden, ein statischer Fund Millisekunden.
    class Sofort:
        def __init__(s, st, tx):
            s.status_code, s.text, s.typ = st, tx, ""

    # ACHTUNG, dreimal selbst hineingetreten: Ein Stub, der auf JEDE
    # .m3u8-Adresse antwortet, laesst live_rand() auf index.m3u8
    # tauschen - und dann prueft der Test etwas anderes, als er
    # behauptet. Hier antwortet nur der genaue Pfad.
    def holen_stub(adresse):
        if adresse.endswith("live/x.m3u8"):
            return Sofort(200, "#EXTM3U")
        if adresse.endswith(".m3u8"):
            return Sofort(404, "weg")
        return Sofort(200, '<a href="https://a.test/live/x.m3u8">x</a>')

    t0 = time.time()
    schnell = crawler.eine_seite("https://seite.test/live", holen=holen_stub)
    kurz = time.time() - t0
    pruefe("der statische Fund gilt",
           schnell["url"] == "https://a.test/live/x.m3u8", repr(schnell["url"]))
    pruefe("  und Chrome lief nicht", kurz < 1.0,
           "%.2f s - ein Browserstart kostet Sekunden" % kurz)
    pruefe("  nicht als gerendert markiert", not schnell.get("gerendert"))

    print()
    print("Zweimal rendern waere falsch")
    pruefe("der gerenderte Anlauf faellt nicht erneut zurueck",
           "if gerendert or not rendern or not RENDERN_ERLAUBT" in
           (WURZEL / "pluggytv" / "crawler.py").read_text(encoding="utf-8"),
           "sonst startete Chrome sich endlos selbst")

    print()
    print("Eine Zeitueberschreitung heisst nicht 'nichts gefunden'")
    #
    # Chrome brauchte fuer die Joyn-Seite einmal 8 und einmal ueber 45
    # Sekunden. Im zweiten Fall lief er in die Zeitgrenze - gemeldet
    # wurde aber "keine Playlist im Quelltext", also dieselbe Meldung
    # wie ohne Chrome. Wer das liest, sucht an der falschen Stelle.
    # Zwei Wege koennen in die Zeitgrenze laufen, und beide muessen
    # ihren Grund nennen.
    _alt = crawler.RENDER_WARTEZEIT
    crawler.RENDER_WARTEZEIT = 0.001        # garantiert zu kurz
    try:
        _dom, _grund = crawler.gerendert_holen(U)
        pruefe("--dump-dom: kein DOM", _dom is None)
        pruefe("  und der Grund nennt die Zeit",
               "laenger als" in _grund, repr(_grund))
    finally:
        crawler.RENDER_WARTEZEIT = _alt

    from pluggytv import chrome_draht                      # noqa: E402
    _alt2 = chrome_draht.GESAMT_SEKUNDEN
    chrome_draht.GESAMT_SEKUNDEN = 0.001
    try:
        _dom2, _ges, _grund2 = chrome_draht.beobachten(
            U, crawler.chrome_pfad())
        pruefe("Beobachter: nichts gesehen", _dom2 == "" and _ges == [])
        pruefe("  und er sagt, woran es lag", bool(_grund2), repr(_grund2))
        _e = crawler.eine_seite(U)
        pruefe("  die Meldung traegt einen Grund",
               bool(_e["fehler"]), repr(_e["fehler"]))
    finally:
        chrome_draht.GESAMT_SEKUNDEN = _alt2

    print()
    print("Ein Zustimmungsdialog wird benannt")
    #
    # DER ANLASS, am 12.12.2026
    #
    # Joyn lieferte dem gerenderten Browser 25 790 Zeichen und darin
    # keinen Strom - aber "uc-embedding-container", den
    # Zustimmungsdialog von Usercentrics. Die Seite laedt dahinter GAR
    # NICHTS: kein Player, keine Anmeldung, nichts.
    #
    # Gemeldet wurde "keine Playlist im Quelltext". Das stimmte und
    # half niemandem.
    for _roh, _erwartet, _was in [
        ('<div class="uc-embedding-container">', True,
         "Usercentrics - der Fall von Joyn"),
        ('<div id="onetrust-banner-sdk">', True, "OneTrust"),
        ('<script src="//consent.cookiebot.com/uc.js">', True, "Cookiebot"),
        ('<div class="sp_message_container">', True, "Sourcepoint"),
        ('<html><body><video src="x.m3u8"></body></html>', False,
         "eine gewoehnliche Seite"),
    ]:
        pruefe("  %s" % _was, crawler.zustimmung_im_weg(_roh) is _erwartet)

    # Am 13.12.2026 nachgemessen: Die Anbieternamen allein reichen
    # nicht. ZDF baut seinen eigenen Dialog, und die Erkennung meldete
    # dort "nein" - obwohl im gerenderten Text 28-mal "Zustimmung"
    # stand.
    for _roh, _erwartet, _was in [
        ("Zustimmungspflichtige Datenverarbeitung", True,
         "ZDFs eigener Wortlaut"),
        ("Mit deiner Zustimmung duerfen wir", True, "dasselbe, anders"),
        ("Alle akzeptieren", True, "der uebliche Knopf"),
        ("Accept all cookies", True, "englisch"),
    ]:
        pruefe("  %s" % _was, crawler.zustimmung_im_weg(_roh) is _erwartet)

    # Die Gegenprobe ist die wichtigere: Ein Hinweis, der ueberall
    # erscheint, sagt nichts. Am 13.12.2026 gegen die echten Seiten
    # von ARD, Bibel TV und Welt der Wunder geprueft - alle drei
    # liefern ihren Strom und zeigen den Hinweis NICHT.
    for _roh, _was in [
        ("<html><body>Wir verwenden Cookies. <video src='x.m3u8'>"
         "</video></body></html>", "eine Seite, die nur Cookies erwaehnt"),
        ("<p>Datenschutz und Einwilligung sind uns wichtig.</p>",
         "eine Seite, die nur davon spricht"),
    ]:
        pruefe("  kein Fehlalarm: %s" % _was,
               crawler.zustimmung_im_weg(_roh) is False)

    pruefe("der Hinweis gilt NUR, wenn sonst nichts gefunden wurde",
           "Nur als ERKLAERUNG gedacht" in
           (WURZEL / "pluggytv" / "crawler.py").read_text(encoding="utf-8"),
           "sehr viele Seiten zeigen so einen Dialog UND geben ihren "
           "Strom trotzdem preis")

    print()
    print("Und wenn auch Chrome nichts findet")
    pruefe("bleibt die erste Begruendung stehen",
           "Ein Rueckfall, der nicht hilft, soll die" in
           (WURZEL / "pluggytv" / "crawler.py").read_text(encoding="utf-8"),
           "sonst verwischt der Umweg die Diagnose")

    server.shutdown()

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sWas JavaScript baut und was der Player holt - und nur dann "
      "laeuft Chrome." % chr(10))
