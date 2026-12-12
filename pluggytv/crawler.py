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
import re
import urllib.error
import urllib.request
from urllib.parse import urlparse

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
        titel = treffer.group(1).strip()
        gekuerzt = re.split(r"[|\-\u2013\u2014:]", titel)[0].strip()
        if gekuerzt:
            return gekuerzt

    return urlparse(adresse).netloc.replace("www.", "")


#: Adressen, die auf .m3u8 enden - der haeufigste Fall.
_DIREKT = re.compile(r'(https?://[^"\'\s<>]+\.m3u8(?:\?[^"\'\s<>]*)?)')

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


#: Hoechstens so viele Adressen werden ausprobiert.
#:
#: Jeder Versuch kostet eine Anfrage, und auf der Box kann das ueber
#: Mobilfunk laufen - am 12.12.2026 dauerte eine einzelne Playlist dort
#: bis zu 25 Sekunden. Vier Kandidaten sind der Ausgleich: Die
#: ntv-Seite hatte drei, und die brauchbare stand an dritter Stelle.
KANDIDATEN_HOECHSTENS = 4


def playlist_kandidaten(quelltext: str,
                        hoechstens: int = KANDIDATEN_HOECHSTENS) -> list:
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
    entschaerft = None
    kandidaten = []
    for muster, braucht_entschaerfung in ((_DIREKT, False),
                                          (_ALS_HLS_BENANNT, True),
                                          (_SELBST_BEZEICHNET, True)):
        if braucht_entschaerfung:
            if entschaerft is None:
                entschaerft = _entschaerfen(quelltext)
            wo = entschaerft
        else:
            wo = quelltext
        treffer = [a.replace("\\/", "/") for a in muster.findall(wo)]
        # Innerhalb eines Weges gewinnt der Live-Rand - aber die
        # Rueckspul-Adressen fliegen nicht weg, sie kommen nur
        # dahinter. Liefert keine andere, ist eine davon besser als
        # kein Bild.
        live = [a for a in treffer if not _NACHLAUF.search(a)]
        rest = [a for a in treffer if _NACHLAUF.search(a)]
        for a in live + rest:
            if a not in kandidaten:
                kandidaten.append(a)
    return kandidaten[:hoechstens]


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

    __slots__ = ("status_code", "text")

    def __init__(self, status_code: int, text: str):
        self.status_code = status_code
        self.text = text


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
    return _Antwort(status, text)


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


def eine_seite(adresse: str, holen=None) -> dict:
    """Eine Senderseite absuchen.

    Liefert immer ein Ergebnis, nie eine Ausnahme: ein Fehlschlag bei
    einer Seite darf den Durchlauf ueber zwanzig andere nicht beenden.
    """
    nimm = holen or _holen
    ergebnis = {"quelle": adresse, "name": None, "url": None, "fehler": None}
    try:
        antwort = nimm(adresse)
        if antwort is None:
            ergebnis["fehler"] = "keine Antwort"
            return ergebnis
        if antwort.status_code != 200:
            ergebnis["fehler"] = "HTTP %s" % antwort.status_code
            return ergebnis
        html = antwort.text
    except Exception as fehler:          # Netzfehler, Zeitueberschreitung
        ergebnis["fehler"] = str(fehler)[:120]
        return ergebnis

    ergebnis["name"] = sendername(adresse, html)
    kandidaten = playlist_kandidaten(html)
    if not kandidaten:
        ergebnis["fehler"] = "keine Playlist im Quelltext"
        return ergebnis

    # Der Reihe nach ausprobieren, bis eine Adresse eine Playlist
    # liefert. Die ntv-Seite hatte drei, und nur die dritte taugte.
    verworfen = []
    gruende = []
    for kandidat in kandidaten:
        ziel = live_rand(kandidat, holen=nimm)
        taugt, grund = liefert_playlist(ziel, holen=nimm)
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
