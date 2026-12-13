"""Die Suche nach der Playlist einer Senderseite - ohne Oberflaeche.

Hier steht, was bis zum 11.12.2026 in werkzeuge/m3u8-listen-generator.py
in der Fensterklasse steckte. Herausgeloest, damit zwei Stellen dieselbe
Logik benutzen:

  * das Werkzeug auf dem Arbeitsrechner (mit Fenster), und
  * die Box selbst, die eine Quellenliste vom USB-Stick abarbeitet.

Zwei Abschriften derselben Regeln waeren die sicherste Art, sie
auseinanderlaufen zu lassen - die Live-Rand-Regel vom 08.12. haette
dann an einer Stelle gegolten und an der anderen nicht. Das Werkzeug
importiert dieses Modul, es gibt also nur eine Fassung.

GESUCHT WIRD NICHTS ERRATEN. Gefunden wird, was eine Seite selbst
verwendet: die Adresse steht im ausgelieferten Quelltext. Wo eine Seite
ihre Adresse absichtlich verbirgt, findet dieses Modul sie nicht - und
das soll so bleiben.
"""

import gzip
import html as html_modul
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse

# Standard-Browser-Header gegen simple Bot-Filter
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# Welcher Sendername zu welcher Adresse gehoert.
#
# Ohne Eintrag nimmt _get_channel_name() den Seitentitel und schneidet
# ihn am ersten Bindestrich ab. Das ergab am 07.12.2026 Namen wie
# "RTL Live Stream Kostenlos Ohne Anmeldung" - und aus "N-TV Live
# Stream..." wurde schlicht "N". Solche Namen passen auf keinen Eintrag
# der Senderliste: Beim Einlesen entstuenden Dubletten statt
# Aktualisierungen.
#
# DIE REIHENFOLGE ZAEHLT. Geprueft wird mit "Schluessel kommt in der
# Adresse vor", und der erste Treffer gewinnt. "rtl-live" steckt auch in
# "super-rtl-live" - der laengere Schluessel muss deshalb oben stehen.
# Dasselbe gilt fuer kabel-1 / kabel-1-doku.
NAME_MAPPING = {
    # Erst die langen, sonst schnappt der kuerzere zu.
    "super-rtl-live": "SUPER RTL",
    "rtl-nitro-tv": "RTL NITRO",
    "rtl2-live": "RTL ZWEI",
    "rtl-live": "RTL",
    "prosieben-maxx-tv": "ProSieben MAXX",
    "kabel-1-doku": "Kabel Eins Doku",
    "kabel-1": "Kabel Eins",
    "sat1-gold": "SAT.1 Gold",
    "sat-1": "SAT.1",
    # Der Rest ist eindeutig.
    "n-tv-live": "ntv",
    "pro7": "ProSieben",
    "vox": "VOX",
    "tlc": "TLC",
    "dmax": "DMAX",
    "sixx": "sixx",
    "tele-5": "Tele 5",
    "comedy-central": "Comedy Central",
    "disney-channel": "Disney Channel",
    "bibeltv": "Bibel TV",
    "weltderwunder": "Welt der Wunder",
    # Die offizielle Livestream-Seite von BILD. Ohne diesen Eintrag
    # leitet der Crawler aus dem Seitentitel "BILD" ab - und der
    # Import legte einen ZWEITEN Sender neben dem bestehenden
    # "BILD TV" an, mit demselben Strom. Verglichen wird ueber den
    # Namen.
    "bild.de/tv": "BILD TV",
    # Die offizielle ntv-Seite. Ohne Eintrag leitet der Crawler aus
    # dem Seitentitel "24 Stunden ntv Livestream" ab - und der Import
    # legte einen zweiten Sender neben "ntv" an.
    "n-tv.de/mediathek": "ntv",
    # Die ZDF-Livestreamseite. Aus dem Seitentitel wuerde "Live & TV",
    # und der Import legte einen Sender dieses Namens neben "ZDF" an.
    "zdf.de/live-tv": "ZDF",
}


# Wie lange auf eine Seite gewartet wird. Zehn Sekunden sind auf einer
# guten Leitung reichlich; ueber Mobilfunk ist das knapp - siehe die
# Messung in tests/test_leitungsbreite.py.
WARTEZEIT = 15

#: Wie viel von einer Seite hoechstens gelesen wird. Der Quelltext einer
#: Senderseite ist ein paar hundert Kilobyte; alles darueber ist
#: entweder ein Irrtum oder ein Download, und beides will hier niemand.
HOECHSTGROESSE = 4 * 1024 * 1024


def sendername(adresse: str, html: str) -> str:
    """Der Name, unter dem der Sender in der Liste stehen soll.

    Erst die Zuordnungstabelle, dann der Seitentitel bis zum ersten
    Trennzeichen, zuletzt der Rechnername. Der Seitentitel allein ergab
    Namen wie "RTL Live Stream Kostenlos Ohne Anmeldung" - und aus
    "N-TV Live Stream..." wurde "N".
    """
    klein = adresse.lower()
    for teil, name in NAME_MAPPING.items():
        if teil in klein:
            return name

    treffer = re.search(r"<title[^>]*>(.*?)</title>", html,
                        re.IGNORECASE | re.DOTALL)
    if treffer:
        # Maskierung aufloesen: Am 13.12.2026 lieferte die ZDF-Seite
        # den Titel "Live &amp; TV" - und so haette der Sender auch
        # geheissen, mit "&amp;" mitten im Namen.
        titel = html_modul.unescape(treffer.group(1)).strip()
        gekuerzt = re.split(r"[|\-\u2013\u2014:]", titel)[0].strip()
        if gekuerzt:
            return gekuerzt

    return urlparse(adresse).netloc.replace("www.", "")


#: Adressen, die auf .m3u8 enden - der haeufigste Fall.
# Die Endung muss ZU ENDE sein, nicht nur vorkommen. Ohne den
# Riegel dahinter schnitt das Muster am 13.12.2026 aus
# "chunks.m3u81a.doc" ein "chunks.m3u8" heraus - eine Adresse, die es
# gar nicht gibt, und eine verschwendete Anfrage dazu.
_DIREKT = re.compile(
    r'(https?://[^"\'\s<>]+\.m3u8(?![\w.\-])(?:\?[^"\'\s<>]*)?)')

#: Eine Seite, die ihren Strom in eingebettetem JSON angibt. Der
#: Schluessel heisst bei den gaengigen Abspielern schlicht "hls".
_ALS_HLS_BENANNT = re.compile(
    r'"(?:hls|hlsUrl|hls_url|m3u8)"\s*:\s*"(https?:[^"]+)"', re.I)

#: Adressen, die sich selbst als HLS ausweisen, ohne auf .m3u8 zu enden.
_SELBST_BEZEICHNET = re.compile(
    r'(https?://[^"\'\s<>]+(?:delivery=hls|format=m3u8|type=m3u8)'
    r'[^"\'\s<>]*)', re.I)


#: Woran ein Strom zu erkennen ist, der ABSICHTLICH hinterherlaeuft.
#:
#: Am 12.12.2026 tauschte die Quellensuche bei DMAX eine
#: funktionierende Live-Adresse gegen "rewind-600.m3u8" - weil die im
#: Quelltext zuerst stand. Gemessen an den Segmentnummern:
#:
#:     index.m3u8        Sequenz 29958   33 s hinter der Uhr
#:     rewind-600.m3u8   Sequenz 29863   10 min 3 s hinter der Uhr
#:
#: Beide liefern HTTP 200. Der Unterschied ist von aussen unsichtbar -
#: der Zuschauer merkt nur, dass das Fussballspiel schon vorbei ist,
#: wenn die Nachrichten es melden.
_NACHLAUF = re.compile(
    r'(?:rewind|time-?shift|dvr|catch-?up|replay|start-?over)', re.I)


def _bestes(treffer: list) -> str:
    """Von mehreren Funden den, der am Live-Rand liegt.

    Nur wenn ES einen gibt: Bietet eine Seite ausschliesslich
    Rueckspul-Adressen an, ist eine davon besser als keine.
    """
    live = [a for a in treffer if not _NACHLAUF.search(a)]
    return (live or treffer)[0]


def _entschaerfen(text: str) -> str:
    """HTML- und JSON-Maskierungen aufloesen.

    Eingebettetes JSON steht oft HTML-maskiert in einem script-Element
    (&quot; statt Anfuehrungszeichen), und in JSON sind Schraegstriche
    gern maskiert. Ohne beides findet kein Suchmuster etwas.
    """
    return html_modul.unescape(text).replace("\\/", "/")


#: Was ein <video> oder <source> als Quelle angibt. Der Normalfall
#: fuer Seiten, die ohne Player-Bibliothek auskommen.
_VIDEO_MARKE = re.compile(
    r'<(?:video|source)\b[^>]*\bsrc\s*=\s*["\']([^"\'>]+)["\']', re.I)

#: schema.org/VideoObject. Sehr verbreitet, weil Suchmaschinen es
#: lesen - und darum oft gepflegt, wenn sonst nichts stimmt.
_JSONLD = re.compile(r'"contentUrl"\s*:\s*"(https?:[^"]+)"', re.I)

#: Open Graph und Twitter. Zwei Muster, weil die Reihenfolge der
#: Attribute nicht festgelegt ist - content kann vor property stehen.
_META_A = re.compile(
    r'<meta\b[^>]*(?:property|name)\s*=\s*["\']'
    r'(?:og:video(?::url|:secure_url)?|twitter:player:stream)["\']'
    r'[^>]*content\s*=\s*["\']([^"\'>]+)["\']', re.I)
_META_B = re.compile(
    r'<meta\b[^>]*content\s*=\s*["\']([^"\'>]+)["\']'
    r'[^>]*(?:property|name)\s*=\s*["\']'
    r'(?:og:video(?::url|:secure_url)?|twitter:player:stream)["\']', re.I)

#: Dateien, die der Browser von sich aus spielt. Am 12.12.2026 am
#: Geraet gefragt: MP4 "probably", WebM "probably", HLS ueber hls.js.
_DATEI = re.compile(
    r'(https?://[^"\'\s<>]+\.(?:mp4|webm|m4v)(?![\w.\-])'
    r'(?:\?[^"\'\s<>]*)?)', re.I)

#: MPEG-DASH. Wird GEFUNDEN, aber zuletzt - und nur, wenn sonst nichts
#: da ist. Die Box hat kein dash.js; am Geraet gefragt antwortet
#: canPlayType("application/dash+xml") mit "nein". Ein Fund waere also
#: kein Fortschritt, sondern eine Enttaeuschung mit Umweg.
_DASH = re.compile(
    r'(https?://[^"\'\s<>]+\.mpd(?![\w.\-])(?:\?[^"\'\s<>]*)?)', re.I)

#: Was nie ein Strom ist. Vor allem contentUrl zeigt gern auf ein Bild.
#:
#: .html und .htm stehen mit dabei, seit am 12.12.2026 auffiel, dass
#: die ntv-Seite SICH SELBST als Kandidat lieferte - og:video zeigte
#: auf die eigene Adresse. Das kostete bei jedem Durchlauf eine
#: Nachfrage fuer eine Seite, die nie eine Playlist sein wird.
_KEIN_STROM = re.compile(
    r'\.(?:jpe?g|png|webp|gif|svg|ico|css|js|woff2?|ttf|pdf|html?)'
    r'(?:\?|$)', re.I)


#: Hoechstens so viele Adressen werden ausprobiert.
#:
#: Jeder Versuch kostet eine Anfrage, und auf der Box kann das ueber
#: Mobilfunk laufen - am 12.12.2026 dauerte eine einzelne Playlist dort
#: bis zu 25 Sekunden. Vier Kandidaten sind der Ausgleich: Die
#: ntv-Seite hatte drei, und die brauchbare stand an dritter Stelle.
KANDIDATEN_HOECHSTENS = 4


def _rang(adresse: str) -> int:
    """Wie wahrscheinlich ist das ein LAUFENDER Strom? Kleiner ist besser.

    DER ANLASS, am 12.12.2026

    Der Anwender fragte: "gibt es ueberhaupt livestrems im mp4
    format?" Die Antwort ist praktisch nein - MP4 ist ein
    Dateibehaelter mit festem Ende, ein laufender Strom braucht
    Segmente. Fragmentiertes MP4 kommt vor, aber INNERHALB von HLS
    als Segmentformat, nicht als Adresse.

    Was auf einer Senderseite als .mp4 herumliegt, ist darum fast
    immer etwas anderes: ein Vorschauvideo, ein Mediathek-Beitrag, ein
    Werbespot. Und die Pruefung laesst es durch - HTTP 200,
    video/mp4, sieht einwandfrei aus.

    Deshalb wird nach der FORM der Adresse sortiert, nicht nach ihrem
    Fundort. Sonst nimmt der Crawler auf einer Seite mit og:video-
    Trailer und einem Live-Strom unter delivery=hls den Trailer.
    """
    klein = adresse.lower()
    pfad = klein.split("?", 1)[0]
    nachlauf = 1 if _NACHLAUF.search(klein) else 0

    if pfad.endswith(".m3u8"):
        return 0 + nachlauf               # HLS, eindeutig
    if "delivery=hls" in klein or "format=m3u8" in klein \
            or "type=m3u8" in klein:
        return 2 + nachlauf               # HLS, selbst bezeichnet
    if pfad.endswith(".mpd"):
        return 8                          # DASH: laufend, aber unspielbar
    if pfad.endswith((".mp4", ".webm", ".m4v")):
        return 6 + nachlauf               # fast sicher kein Livestrom
    return 4 + nachlauf                   # ohne Endung - koennte HLS sein


def playlist_kandidaten(quelltext: str,
                        hoechstens: int = KANDIDATEN_HOECHSTENS,
                        basis: str = "") -> list:
    """Alle plausiblen Adressen der Seite, die beste zuerst.

    DER ANLASS, am 12.12.2026

    Der Anwender fragte nach der offiziellen ntv-Seite. Dort stehen
    DREI HLS-Adressen:

        ntvlivehls-lh.akamaihd.net/...        HTTP 404
        pliventvuso-a.akamaihd.net/...        HTTP 400
        p-homelive-cf.ntv-cloudfront...       HTTP 200, 4 Varianten

    Die brauchbare steht an dritter Stelle. Wer nur die erste nimmt,
    haelt die Seite fuer unbrauchbar - obwohl der offizielle Strom
    dort steht, mit freier Herkunftsregel und ohne Umleiter.

    Die Reihenfolge ist dieselbe wie bei playlist_finden(): die drei
    Wege vom Eindeutigen zum Hergeleiteten, und innerhalb jedes Wegs
    der Live-Rand vor dem Rueckspulen.
    """
    entschaerft = _entschaerfen(quelltext)

    #: Die Fundorte. Jeder ist ein Ort, an dem eine Seite ihren Strom
    #: angeben KANN - keine Eigenheit eines Anbieters. Wer einen neuen
    #: Ort kennt, haengt ihn hier an.
    #:
    #: Die Reihenfolge dieser Liste entscheidet NICHTS. Sortiert wird
    #: danach, wie die gefundene Adresse AUSSIEHT - siehe _rang().
    gefunden = []
    for muster in (_DIREKT,             # endet auf .m3u8
                   _ALS_HLS_BENANNT,    # JSON-Schluessel "hls"
                   _VIDEO_MARKE,        # <video src> / <source src>
                   _JSONLD,             # schema.org, "contentUrl"
                   _META_A, _META_B,    # og:video, twitter:player:stream
                   _SELBST_BEZEICHNET,  # ...delivery=hls
                   _DATEI,              # .mp4, .webm, .m4v
                   _DASH):              # .mpd
        for a in muster.findall(entschaerft):
            a = a.replace("\\/", "/")
            # Relative Angaben kommen vor allem aus <source src="...">.
            if basis:
                a = urljoin(basis, a)
            if not a.lower().startswith(("http://", "https://")):
                continue
            if _KEIN_STROM.search(a):
                continue
            # Die Seite selbst ist kein Strom. Klingt selbstverstaendlich,
            # war es aber nicht: og:video der ntv-Seite zeigte auf die
            # eigene Adresse.
            if basis and a.split("#", 1)[0] == basis.split("#", 1)[0]:
                continue
            if a not in gefunden:
                gefunden.append(a)

    return ordnen(gefunden, hoechstens)


def ordnen(adressen: list, hoechstens: int = KANDIDATEN_HOECHSTENS) -> list:
    """Adressen nach ihrer Form sortieren, die beste zuerst.

    Stabil: gleicher Rang behaelt die urspruengliche Reihenfolge. Das
    ist an zwei Stellen wichtig.

    Im Quelltext, weil bei ntv drei HLS-Adressen nebeneinander stehen
    und nur die dritte taugt - ausprobiert wird dann von oben nach
    unten.

    In der Anfrageliste, weil ein Player erst die Master-Playlist holt
    und danach ihre Varianten. Die Reihenfolge der Anfragen sagt also
    von selbst, welche die uebergeordnete ist - bei ZDF am 13.12.2026
    nachgemessen: master.m3u8 zuerst, dann 3.m3u8, 4.m3u8, 7.m3u8.
    """
    return sorted(adressen, key=_rang)[:hoechstens]


def adressen_sieben(adressen: list, basis: str = "",
                    hoechstens: int = KANDIDATEN_HOECHSTENS) -> list:
    """Aus beobachteten Anfragen die machen, die ein Strom sein koennten.

    Dieselben Regeln wie im Quelltext - nur dass die Adressen hier
    nicht gelesen, sondern gesehen wurden.

    NICHT DER NAME ENTSCHEIDET, SONDERN DER INHALT

    Am 13.12.2026 zeigte der Anwender, woran eine Seite scheiterte:
    Ihre Segmente hiessen

        mysqlcrypt-backup-182006-5026.tsl.csv
        chunks.m3u81a.doc

    Eine Playlist, die sich .doc nennt, faellt durch jedes Raster, das
    nach Endungen sucht. Statt eine Liste solcher Verkleidungen zu
    pflegen - die nie vollstaendig waere und bei jeder neuen Erfindung
    nachzutragen -, wird der Name nur noch zum SORTIEREN benutzt.

    Was eindeutig aussieht, kommt zuerst. Hat davon nichts getaugt,
    werden auch die uebrigen Adressen angefragt, und liefert_strom()
    entscheidet am Inhalt: #EXTM3U ist eine Playlist, egal wie die
    Datei heisst.

    Das ist streng genommen die ehrlichere Regel, auch ohne Anlass:
    Eine Endung ist eine Behauptung, kein Beweis.
    """
    eindeutig = []
    uebrige = []
    for a in adressen:
        if not a.lower().startswith(("http://", "https://")):
            continue
        if _KEIN_STROM.search(a):
            continue
        if basis and a.split("#", 1)[0] == basis.split("#", 1)[0]:
            continue
        klein = a.lower()
        pfad = klein.split("?", 1)[0]
        if (pfad.endswith((".m3u8", ".mpd", ".mp4", ".webm", ".m4v"))
                or "delivery=hls" in klein or "format=m3u8" in klein):
            if a not in eindeutig:
                eindeutig.append(a)
        elif a not in uebrige:
            uebrige.append(a)

    # Die Uebrigen sind ein letzter Versuch, kein Freibrief. Eine
    # Seite holt leicht hundert Dinge; jede davon anzufragen waere auf
    # einer Mobilfunkleitung unbezahlbar.
    rest = [a for a in uebrige if _koennte_strom_sein(a)]
    return ordnen(eindeutig, hoechstens) + ordnen(rest, UNBEKANNTE_HOECHSTENS)


#: So viele Adressen ohne erkennbare Endung werden hoechstens
#: nachgefragt. Jede kostet eine Anfrage, und auf der Box laeuft das
#: ueber Mobilfunk.
UNBEKANNTE_HOECHSTENS = 6

#: Was gar nicht erst nachgefragt wird. Messpixel, Werbung und
#: Schnittstellen fuer Zustimmung holt jede Seite zu Dutzenden, und
#: keine davon war je ein Strom.
_SICHER_KEIN_STROM = re.compile(
    r"google|doubleclick|googletagmanager|facebook|analytics|"
    r"inmobi|usercentrics|onetrust|cookiebot|didomi|sourcepoint|"
    r"/pixel|/beacon|/collect|/track|sentry|bugsnag|jsdelivr|"
    r"gstatic|/favicon|/ads?[/.]|adservice", re.I)


def _koennte_strom_sein(adresse: str) -> bool:
    """Lohnt es, diese Adresse auf gut Glueck anzufragen?

    Sehr nachsichtig - sie soll Verkleidungen nicht ausschliessen.
    Draussen bleibt nur, was nachweislich nie ein Strom ist.
    """
    if _SICHER_KEIN_STROM.search(adresse):
        return False
    # Eine Adresse ohne jeden Pfad ist eine Startseite, kein Strom.
    pfad = adresse.split("?", 1)[0].split("://", 1)[-1]
    return "/" in pfad and len(pfad.split("/", 1)[1]) > 2


def playlist_finden(quelltext: str):
    """Die Adresse des Stroms im Quelltext, oder None.

    Drei Wege, vom Eindeutigen zum Hergeleiteten:

      1. eine Adresse, die auf .m3u8 endet
      2. eine, die die Seite selbst als "hls" bezeichnet
      3. eine, die sich selbst als HLS ausweist (delivery=hls)

    Weg 2 und 3 kamen am 12.12.2026 dazu. Anlass war BILD TV, dessen
    Adresse auf ",delivery=hls" endet statt auf ".m3u8" - Weg 1 fand
    dort nichts. Beschrieben ist damit aber nicht BILD, sondern WIE
    SEITEN HLS ANGEBEN. Dieselben Regeln greifen bei jeder anderen
    Quelle, die es genauso macht.

    Die Reihenfolge ist Absicht: Weg 1 ist eine Tatsache, Weg 3 eine
    Vermutung. Wer zuerst raet, findet schlechter.

    Innerhalb eines Weges gewinnt die Adresse am Live-Rand: Eine Seite
    bietet oft auch Rueckspul-Varianten an, und die stehen manchmal
    zuerst im Quelltext. Siehe _bestes().
    """
    entschaerft = None
    for muster, braucht_entschaerfung in ((_DIREKT, False),
                                          (_ALS_HLS_BENANNT, True),
                                          (_SELBST_BEZEICHNET, True)):
        if braucht_entschaerfung:
            if entschaerft is None:
                entschaerft = _entschaerfen(quelltext)
            wo = entschaerft
        else:
            wo = quelltext
        treffer = muster.findall(wo)
        if treffer:
            return _bestes(treffer).replace("\\/", "/")
    return None


def live_rand(adresse: str, holen=None) -> str:
    """Gibt es neben der gefundenen Adresse einen Live-Rand?

    Am 08.12.2026 lieferten alle Seiten von 2ix2 nur noch
    ".../rewind-600.m3u8" - den laufenden Strom, aber um 600 Sekunden
    zurueckversetzt. Gemessen: das neueste Segment war 605 s alt.

    Auf demselben Pfad lag aber ein "index.m3u8" mit 28 s Rueckstand,
    also dem normalen HLS-Puffer. Die Seite verlinkt es nicht; im
    Quelltext steht genau eine Adresse, und das ist die
    zurueckversetzte. Auswaehlen laesst sich da nichts - man muss
    danebengreifen.

    Deshalb diese Regel: Endet die gefundene Adresse nicht auf
    index.m3u8, wird index.m3u8 im selben Pfad einmal angefragt. Nur
    wenn das mit einer gueltigen Playlist antwortet, wird getauscht.
    Sonst bleibt alles, wie es war - geraten wird nichts.
    """
    if adresse.rsplit("?", 1)[0].endswith("/index.m3u8"):
        return adresse

    kandidat = adresse.rsplit("/", 1)[0] + "/index.m3u8"
    try:
        antwort = (holen or _holen)(kandidat)
    except Exception:
        return adresse
    if antwort is None or antwort.status_code != 200:
        return adresse
    if not antwort.text.lstrip().startswith("#EXTM3U"):
        return adresse
    return kandidat


class _Antwort:
    """So viel von einer HTTP-Antwort, wie hier gebraucht wird."""

    __slots__ = ("status_code", "text", "typ")

    def __init__(self, status_code: int, text: str, typ: str = ""):
        self.status_code = status_code
        self.text = text
        #: Der Inhaltstyp, soweit bekannt. Gebraucht fuer Formate, die
        #: man nicht am Text erkennt - eine MP4-Datei faengt nicht mit
        #: "#EXTM3U" an. Vorgabe leer, damit Prueflinge mit zwei
        #: Angaben weiter funktionieren.
        self.typ = typ


def _holen(adresse: str) -> _Antwort:
    """Eine Seite holen - mit der Standardbibliothek.

    Nicht mit "requests": Das ist auf der Box nicht installiert, und ein
    Modul, das der Server importiert, darf keine Abhaengigkeit
    mitbringen, die dort fehlt. Aufgefallen ist das am 11.12.2026 beim
    Aufspielen - der Server waere beim naechsten Start nicht mehr
    hochgekommen, und zwar mit schwarzem Fernseher.

    Die Antwort traegt dieselben zwei Felder wie eine von requests,
    damit das Werkzeug auf dem Arbeitsrechner nichts davon merkt.
    """
    anfrage = urllib.request.Request(adresse, headers=dict(HEADERS))
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEZEIT) as antwort:
            roh = antwort.read(HOECHSTGROESSE)
            kopf = antwort.headers
            status = antwort.status
            typ = (kopf.get("Content-Type") or "").split(";")[0].strip()
    except urllib.error.HTTPError as fehler:
        # 404 und 403 sind Antworten, keine Ausnahmen: der Aufrufer
        # soll sie als Zahl sehen und nicht als Text deuten muessen.
        return _Antwort(fehler.code, "")

    if kopf.get("Content-Encoding", "").lower() == "gzip":
        try:
            roh = gzip.decompress(roh)
        except OSError:
            pass

    # Welche Kodierung? Erst der Kopf, dann die Angabe in der Seite
    # selbst, zuletzt UTF-8 mit Ersatzzeichen. An einem falschen Umlaut
    # soll kein Sendername scheitern.
    zeichensatz = kopf.get_content_charset()
    if not zeichensatz:
        treffer = re.search(rb'charset=["\']?([\w-]+)', roh[:2048], re.I)
        zeichensatz = treffer.group(1).decode("ascii", "replace") if treffer else "utf-8"
    try:
        text = roh.decode(zeichensatz, errors="replace")
    except LookupError:
        text = roh.decode("utf-8", errors="replace")
    return _Antwort(status, text, typ)


# --- Der Rueckfall: die Seite von Chrome rendern lassen ---------------------
#
# DAS ZIEL, vom Anwender am 12.12.2026
#
#     "ziel ist es das der Crawler auf jeder Seite die einen Stream
#     zur Verfuegung stellt (voellig unabhaengig von endung und
#     format) den stream zuverlaessig findet."
#
# Ein statischer Abruf sieht nur, was im Quelltext steht. Baut der
# Player seine Adresse erst per JavaScript zusammen, findet kein
# Suchmuster sie.
#
# WAS DIE MESSUNG DAZU SAGT
#
# Bei ntv half das Rendern nicht: gerendert 725 406 Zeichen gegen
# statisch 716 185, und beide ergaben DIESELBEN sieben Kandidaten. Die
# Adressen standen schon im Quelltext. Gekostet haette es 16 Sekunden.
#
# Darum laeuft Chrome NUR, wenn der statische Weg gescheitert ist -
# wenn also gar kein Kandidat eine Playlist lieferte. Dann ist die
# Seite ohnehin verloren, und 16 Sekunden sind billiger als ein
# Sender, der fehlt.

#: Namen, unter denen Chrome zu finden sein kann. Auf der Box der
#: erste, auf einem Arbeitsrechner meist einer der letzten.
CHROME_NAMEN = ("google-chrome", "google-chrome-stable", "chromium",
                "chromium-browser", "chrome")

#: So lange darf Chrome an einer Seite arbeiten. Gemessen: 16 s fuer
#: die ntv-Seite auf der Box, einschliesslich Programmstart.
RENDER_WARTEZEIT = 45

#: So lange darf die Seite JavaScript ausfuehren, bevor Chrome den DOM
#: ausgibt. Neun Sekunden reichten bei ntv; mehr kostet nur Zeit.
RENDER_ZEITBUDGET_MS = 9000

#: Lasst sich abschalten - fuer Pruefungen und fuer Leitungen, auf
#: denen 16 Sekunden je Seite zu viel sind.
RENDERN_ERLAUBT = True


#: Woran ein Zustimmungsdialog zu erkennen ist.
#:
#: DER ANLASS, am 12.12.2026
#:
#: Joyn lieferte dem Browser 25 790 Zeichen und darin keinen Strom -
#: aber "uc-embedding-container", den Zustimmungsdialog von
#: Usercentrics. Die Seite laedt dahinter GAR NICHTS: kein Player,
#: keine Anmeldung, nichts. Sie wartet auf einen Klick.
#:
#: Gemeldet wurde "keine Playlist im Quelltext". Das stimmte und half
#: niemandem. Wer liest, dass ein Zustimmungsdialog im Weg steht,
#: weiss sofort, dass es nicht an seiner Liste liegt.
#: Zwei Arten von Hinweis, und beide braucht es.
#:
#: Die Anbieternamen sind genau - wer "uc-embedding" findet, hat einen
#: Usercentrics-Dialog. Sie reichen aber nicht: ZDF baut seinen
#: eigenen, und am 13.12.2026 meldete die Erkennung dort "nein",
#: obwohl im Text 28-mal "Zustimmung" stand.
#:
#: Deshalb zusaetzlich der Wortlaut, den solche Dialoge benutzen -
#: zurueckhaltend gewaehlt, weil der Hinweis sonst auf jeder Seite
#: erscheint, die irgendwo das Wort "Cookie" stehen hat.
_ZUSTIMMUNG = re.compile(
    r"uc-embedding|usercentrics|onetrust|cookiebot|didomi|sp_message|"
    r"cmpbox|borlabs|klaro|consent[-_]?manager|"
    r"cookie[- ]?(?:banner|hinweis|zustimmung)|"
    r"zustimmungspflichtig|mit deiner zustimmung|"
    r"mit ihrer einwilligung|alle akzeptieren|alles akzeptieren|"
    r"accept all cookies|reject all cookies", re.I)


def zustimmung_im_weg(quelltext: str) -> bool:
    """Steht ein Zustimmungsdialog vor dem Inhalt?

    Nur als ERKLAERUNG gedacht, wenn sonst nichts gefunden wurde. Sehr
    viele Seiten zeigen so einen Dialog UND geben ihren Strom trotzdem
    preis - dort waere der Hinweis falsch.
    """
    return bool(_ZUSTIMMUNG.search(quelltext))


def chrome_pfad() -> str | None:
    """Wo liegt Chrome? None, wenn keiner da ist."""
    import shutil
    for name in CHROME_NAMEN:
        pfad = shutil.which(name)
        if pfad:
            return pfad
    # Windows stellt Chrome nicht in den Pfad.
    for ort in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application"
                r"\chrome.exe"):
        if os.path.exists(ort):
            return ort
    return None


def gerendert_holen(adresse: str, pfad: str | None = None):
    """Die Seite von Chrome rendern lassen und den fertigen DOM holen.

    Mit --dump-dom, nicht ueber das Fernsteuerungsprotokoll: Das
    braucht keine WebSocket-Verbindung, keine Tabverwaltung und kann
    den laufenden Kiosk-Chrome der Box nicht stoeren. Eigenes
    Profilverzeichnis, damit nichts am Profil des Fernsehers haengt.

    Zurueck kommt (DOM, Grund). Der Grund ist leer, wenn es geklappt
    hat - und sonst der WIRKLICHE Grund.

    Das war beim ersten Anlauf nicht so, und es fiel sofort auf die
    Fuesse: Chrome brauchte fuer die Joyn-Seite einmal 8 und einmal
    ueber 45 Sekunden. Im zweiten Fall lief er in die Zeitgrenze, und
    gemeldet wurde "keine Playlist im Quelltext" - dieselbe
    irrefuehrende Meldung wie ohne Chrome.
    """
    import shutil
    import subprocess
    import tempfile

    programm = pfad or chrome_pfad()
    if not programm:
        return None, "kein Chrome auf diesem Geraet"

    ordner = tempfile.mkdtemp(prefix="pluggytv-render-")
    befehl = [
        programm, "--headless", "--disable-gpu", "--no-sandbox",
        # Kein eigenes Fenster, kein Ton, keine Erweiterungen: Diese
        # Chrome-Sitzung soll nur lesen.
        "--mute-audio", "--disable-extensions", "--no-first-run",
        "--disable-background-networking",
        "--user-data-dir=" + ordner,
        "--virtual-time-budget=%d" % RENDER_ZEITBUDGET_MS,
        "--dump-dom", adresse,
    ]
    grund = ""
    try:
        lauf = subprocess.run(befehl, capture_output=True, text=True,
                              timeout=RENDER_WARTEZEIT, check=False)
        roh = lauf.stdout or ""
    except subprocess.TimeoutExpired:
        roh, grund = "", ("Chrome brauchte laenger als %d s"
                          % RENDER_WARTEZEIT)
    except (OSError, subprocess.SubprocessError) as fehler:
        roh, grund = "", "Chrome: %s" % str(fehler)[:50]
    finally:
        shutil.rmtree(ordner, ignore_errors=True)

    if len(roh) > 200:
        return roh, ""
    return None, grund or "Chrome lieferte nichts"


def _kopf(adresse: str) -> tuple[int, str]:
    """Nur die Kopfzeilen holen - Status und Inhaltstyp.

    Fuer Mediendateien. Eine MP4-Datei mit GET zu pruefen wuerde bis
    zu HOECHSTGROESSE herunterladen; ueber Mobilfunk mit 0,8 Mbit/s
    sind das vierzig Sekunden fuer eine Frage, die der Kopf in einer
    beantwortet.
    """
    anfrage = urllib.request.Request(adresse, headers=dict(HEADERS),
                                     method="HEAD")
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEZEIT) as antwort:
            typ = (antwort.headers.get("Content-Type") or "").split(";")[0]
            return antwort.status, typ.strip().lower()
    except urllib.error.HTTPError as fehler:
        return fehler.code, ""


#: Inhaltstypen, die der Browser von sich aus spielt. Am 12.12.2026 am
#: Geraet gefragt: MP4 "probably", WebM "probably", DASH "nein".
SPIELBARE_TYPEN = ("video/mp4", "video/webm", "video/x-m4v",
                   "application/octet-stream")


def liefert_strom(adresse: str, holen=None, kopf=None) -> tuple[bool, str]:
    """Antwortet diese Adresse mit etwas, das die Box spielen kann?

    DAS ZIEL, vom Anwender am 12.12.2026 formuliert

        "ziel ist es das der Crawler auf jeder Seite die einen Stream
        zur Verfuegung stellt (voellig unabhaengig von endung und
        format) den stream zuverlaessig findet."

    Unabhaengig vom Format heisst nicht: alles annehmen. Es heisst,
    je Format die richtige Frage stellen - und ehrlich sagen, was die
    Box nicht spielen kann.

    Am Geraet gefragt, was dieser Abspieler leistet:

        HLS  (.m3u8)   ueber hls.js      ja
        MP4            nativ             ja
        WebM           nativ             ja
        DASH (.mpd)    kein dash.js      NEIN

    Eine .mpd-Adresse zu melden waere darum kein Fortschritt, sondern
    eine Enttaeuschung mit Umweg. Sie wird gefunden, aber als
    unspielbar benannt.
    """
    pfad = adresse.split("?", 1)[0].lower()

    if pfad.endswith(".mpd"):
        return False, "MPEG-DASH - dieser Abspieler kann es nicht"

    if pfad.endswith((".mp4", ".webm", ".m4v")):
        status, typ = (kopf or _kopf)(adresse)
        if status != 200:
            return False, "HTTP %s" % status
        if typ and not typ.startswith(SPIELBARE_TYPEN):
            return False, "Inhaltstyp %s" % typ[:30]
        return True, ""

    # Alles andere wird als Playlist erwartet - das ist der Normalfall
    # und schliesst Adressen ohne Endung ein (",delivery=hls").
    return liefert_playlist(adresse, holen=holen)


def liefert_playlist(adresse: str, holen=None) -> tuple[bool, str]:
    """Antwortet diese Adresse mit einer Playlist?

    DER ANLASS, am 12.12.2026

    Der Anwender fragte, ob die offizielle ntv-Seite als Quelle
    taugt. Der Crawler fand dort

        https://ntvlivehls-lh.akamaihd.net/i/ntvlivehls_1@409250/master.m3u8

    und diese Adresse antwortet mit HTTP 404. Gefunden war sie
    trotzdem - und waere in die Senderliste gewandert, wo sie den
    funktionierenden ntv ueberschrieben haette.

    live_rand() prueft nur seinen Tauschkandidaten. Das Gefundene
    selbst hat nie jemand angefragt. Eine Senderseite, die eine alte
    oder von JavaScript zusammengesetzte Adresse im Quelltext
    stehenlaesst, konnte damit einen laufenden Sender zerstoeren.

    Das kostet eine Anfrage je Seite. Gemessen am Schaden, den eine
    tote Adresse anrichtet, ist das billig.
    """
    try:
        antwort = (holen or _holen)(adresse)
    except Exception as fehler:            # Netzfehler, Zeitueberschreitung
        return False, str(fehler)[:60]
    if antwort is None:
        return False, "keine Antwort"
    if antwort.status_code != 200:
        return False, "HTTP %s" % antwort.status_code
    if not antwort.text.lstrip().startswith("#EXTM3U"):
        return False, "keine Playlist"
    return True, ""


def eine_seite(adresse: str, holen=None, rendern: bool = True,
               gerendert: str = "") -> dict:
    """Eine Senderseite absuchen.

    Liefert immer ein Ergebnis, nie eine Ausnahme: ein Fehlschlag bei
    einer Seite darf den Durchlauf ueber zwanzig andere nicht beenden.
    """
    nimm = holen or _holen
    ergebnis = {"quelle": adresse, "name": None, "url": None, "fehler": None}

    if gerendert:
        # Zweiter Anlauf: Chrome hat die Seite schon gerendert, der
        # Abruf entfaellt. Alles danach ist identisch - deshalb steht
        # die Suche nur einmal da.
        html = gerendert
    else:
        try:
            antwort = nimm(adresse)
            if antwort is None:
                ergebnis["fehler"] = "keine Antwort"
                return ergebnis
            if antwort.status_code != 200:
                ergebnis["fehler"] = "HTTP %s" % antwort.status_code
                return ergebnis
            html = antwort.text
        except Exception as fehler:      # Netzfehler, Zeitueberschreitung
            ergebnis["fehler"] = str(fehler)[:120]
            return ergebnis

    ergebnis["name"] = sendername(adresse, html)
    kandidaten = playlist_kandidaten(html, basis=adresse)
    if not kandidaten:
        ergebnis["fehler"] = "keine Playlist im Quelltext"
        # Genau der Fall, fuer den Chrome da ist: Im Quelltext steht
        # nichts, weil der Player seine Adresse erst baut.
        return _rueckfall(ergebnis, adresse, holen, rendern, gerendert)

    # Der Reihe nach ausprobieren, bis eine Adresse eine Playlist
    # liefert. Die ntv-Seite hatte drei, und nur die dritte taugte.
    verworfen = []
    gruende = []
    for kandidat in kandidaten:
        ziel = live_rand(kandidat, holen=nimm)
        taugt, grund = liefert_strom(ziel, holen=nimm)
        if taugt:
            ergebnis["url"] = ziel
            if verworfen:
                # Nicht als Fehler - der Fund gilt. Aber im Protokoll
                # soll stehen, dass die Seite auch Schrott enthaelt.
                ergebnis["uebersprungen"] = verworfen
            return ergebnis
        verworfen.append("%s (%s)" % (ziel, grund))
        gruende.append(grund)

    # Bei einer einzigen Adresse gehoert ihr Grund in die Meldung -
    # "gefunden, aber HTTP 404" sagt alles. Erst bei mehreren waere
    # das irrefuehrend, weil jede aus einem anderen Grund ausfiel.
    if len(gruende) == 1:
        ergebnis["fehler"] = "gefunden, aber %s" % gruende[0]
    else:
        ergebnis["fehler"] = ("%d Adressen gefunden, keine lieferte eine "
                              "Playlist (%s)"
                              % (len(kandidaten), ", ".join(gruende[:4])))
    ergebnis["tot"] = verworfen[0].split(" (")[0] if verworfen else None
    ergebnis["uebersprungen"] = verworfen

    return _rueckfall(ergebnis, adresse, holen, rendern, gerendert)


def _rueckfall(ergebnis: dict, adresse: str, holen, rendern: bool,
               gerendert: str) -> dict:
    """Letzter Versuch: die Seite von Chrome rendern lassen.

    Nur nach einem Fehlschlag. Bei ntv kostete das Rendern 16 Sekunden
    und ergab DIESELBEN sieben Kandidaten - die Adressen standen schon
    im Quelltext. Wenn der statische Weg aber gar nichts Brauchbares
    fand, ist die Seite ohnehin verloren, und 16 Sekunden sind
    billiger als ein Sender, der fehlt.

    Schlaegt auch das fehl, bleibt das erste Ergebnis stehen - samt
    seiner Begruendung. Ein Rueckfall, der nicht hilft, soll die
    Diagnose nicht verwischen.
    """
    if gerendert or not rendern or not RENDERN_ERLAUBT:
        return ergebnis
    programm = chrome_pfad()
    if not programm:
        return ergebnis

    from . import chrome_draht
    dom, gesehen, warum = chrome_draht.beobachten(adresse, programm)
    nimm = holen or _holen

    # 1. ZUERST, WAS DER PLAYER WIRKLICH GEHOLT HAT.
    #
    # Eine beobachtete Adresse ist staerkeres Zeugnis als eine
    # gelesene: Sie steht nicht irgendwo im Quelltext herum, sondern
    # wurde gebraucht. Bei ZDF stand die Playlist in keiner Zeile der
    # Seite - der Player bezog sie von einer Schnittstelle, und zu
    # sehen war sie trotzdem.
    for ziel in adressen_sieben(gesehen, basis=adresse):
        taugt, grund = liefert_strom(ziel, holen=nimm)
        if taugt:
            gefunden = dict(ergebnis)
            gefunden["url"] = ziel
            gefunden["fehler"] = None
            gefunden["beobachtet"] = True
            if dom:
                gefunden["name"] = sendername(adresse, dom)
            return gefunden

    # 2. Dann der Quelltext aus demselben Lauf - der fertig
    #    gerenderte, den --dump-dom geliefert haette. Zwei Ausbeuten,
    #    ein Chrome-Start.
    if dom:
        zweiter = eine_seite(adresse, holen=holen, rendern=False,
                             gerendert=dom)
        if zweiter.get("url"):
            zweiter["gerendert"] = True
            return zweiter
        # Nichts gefunden - aber vielleicht steht ein
        # Zustimmungsdialog davor. Das ist eine bessere Erklaerung als
        # "keine Playlist im Quelltext".
        if zustimmung_im_weg(dom):
            ergebnis["fehler"] = ("Zustimmungsdialog im Weg - die Seite "
                                  "laedt dahinter nichts")
            ergebnis["zustimmung"] = True
            return ergebnis
        if gesehen:
            ergebnis["fehler"] = ("%d Anfragen beobachtet, keine war ein "
                                  "spielbarer Strom" % len(gesehen))
        return ergebnis

    # 3. Chrome kam gar nicht erst durch.
    if warum:
        ergebnis["fehler"] = warum
    return ergebnis


def durchlauf(adressen, melder=None, holen=None):
    """Alle Seiten der Reihe nach absuchen.

    Der Reihe nach, nicht gleichzeitig: Auf der Box kann das ueber eine
    Mobilfunkstrecke laufen, und dort hat Gleichzeitigkeit am 10.12.2026
    von 24 Abfragen 18 zerstoert (tests/test_leitungsbreite.py).

    melder(nummer, gesamt, ergebnis) wird nach jeder Seite gerufen -
    damit die Fernbedienung zusehen kann, statt auf ein Ende zu warten.
    """
    adressen = list(adressen)
    alle = []
    for n, adresse in enumerate(adressen, 1):
        ergebnis = eine_seite(adresse, holen=holen)
        alle.append(ergebnis)
        if melder:
            melder(n, len(adressen), ergebnis)
    return alle


def als_m3u(ergebnisse, gruppe="Privat") -> str:
    """Die Fundstuecke als Senderliste - dasselbe Format wie der Stick."""
    zeilen = ["#EXTM3U", "# Von PluggyTV aus einer Quellenliste erzeugt.", ""]
    for e in ergebnisse:
        if not e.get("url"):
            continue
        zeilen.append('#EXTINF:-1 group-title="%s",%s' % (gruppe, e["name"]))
        zeilen.append(e["url"])
    return "\n".join(zeilen) + "\n"
