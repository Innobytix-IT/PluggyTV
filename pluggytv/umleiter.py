"""Stroeme ausliefern, die der Browser selbst nicht holen darf.

DER ANLASS

BILD TV lief auf der Box nicht. Der Server kam an die Playlist, der
Browser nicht. Gemessen am 12.12.2026 im Vergleich:

    BILD TV   Access-Control-Allow-Credentials: true
              Access-Control-Allow-Headers: hdnts
              (kein Access-Control-Allow-Origin)

    VOX       access-control-allow-origin: *

Ohne den Eintrag "Access-Control-Allow-Origin" verweigert der Browser
die Annahme. Das ist keine Panne des Anbieters, sondern eine Regel des
Browsers: Eine Seite von 127.0.0.1 darf nicht ungefragt Daten von einer
fremden Adresse lesen.

Der Umwegvermerk (resolve_first) half nicht. Der loest die
Weiterleitung auf, aber die Regel gilt fuer die ZIELadresse.

DIE LOESUNG

Die Box holt Playlist und Segmente selbst und liefert sie unter ihrer
eigenen Adresse aus. Damit gibt es keine fremde Herkunft mehr. Dieselbe
Bauart benutzt PluggyTV schon zweimal - beim Entflechter
(/entflochten/) und beim Tuner (/dvb/).

WAS HIER NICHT PASSIERT

Dies ist KEIN offener Umleiter. Zwei Riegel:

  1. Nur Sender aus der eigenen Liste. Die Kennung in der Adresse ist
     ein Namenskuerzel, keine fremde Adresse - von aussen laesst sich
     kein Ziel vorgeben.
  2. Nur der Rechner, bei dem die Playlist des Senders wirklich liegt.
     Segmente von anderswo werden abgewiesen.

Ein Umleiter, der beliebige Adressen weiterreicht, waere ein offener
Proxy im Netz. Auf einem Geraet, das verkauft wird, hat so etwas
nichts verloren.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

log = logging.getLogger(__name__)

#: Der Pfad, unter dem umgeleitet wird.
ORDNER = "umleiter"

#: Wie lange die aufgeloeste Adresse eines Senders gilt. Lang genug,
#: dass nicht jedes Segment eine Aufloesung ausloest; kurz genug, dass
#: ein abgelaufenes Token nicht ewig nachhallt.
GEDAECHTNIS_SEKUNDEN = 300

#: Nach so vielen Sekunden ohne Antwort wird abgebrochen.
WARTEZEIT = 20

#: Mehr als das holt kein Segment dieser Welt.
HOECHSTGROESSE = 32 * 1024 * 1024

KOPFZEILEN = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "*/*",
}

#: Kennungen sind Kuerzel, keine Adressen - und sehen auch so aus.
KENNUNG_MUSTER = re.compile(r"^[a-z0-9]{12}\Z")

_gedaechtnis: dict[str, tuple[float, str, str]] = {}
_schloss = threading.Lock()


# --- Das Segmentgedaechtnis -------------------------------------------------
#
# Am 12.12.2026 gemessen, BILD TV ueber LTE:
#
#     Segment nochmal, direkt        0,53 s   der CDN hatte es noch
#     Segment nochmal, ueber die Box 7,72 s   der Umleiter holte es neu
#
# Dazu aus dem Diagnoseprotokoll: stock=5, 7, 4, 5 in vier Messungen -
# hls.js wiederholt viel, wenn die Leitung schwankt. Jeder dieser
# Versuche lud 356 KB neu ueber eine Leitung mit 0,8 Mbit/s.
#
# Das Gedaechtnis schafft keine Bandbreite. Es hoert nur auf, die
# knappe zu verschwenden.

#: So lange wird ein Segment behalten. Segmente sind zwei Sekunden
#: lang; wer eines nach fuenfzehn Sekunden noch braucht, ist ohnehin
#: zu weit zurueck.
SEGMENT_FRIST = 15.0

#: Haertegrenze. Rund zwanzig Segmente - mehr braucht niemand, und die
#: Box hat nur 4 GB.
SEGMENT_PLATZ = 48 * 1024 * 1024

_segmente: dict = {}
_segment_schloss = threading.Lock()


def _segmente_aufraeumen(jetzt: float) -> None:
    """Abgelaufenes weg, und wenn es noch zu viel ist, das Aelteste.

    Der Aufrufer haelt die Sperre.
    """
    for adresse in [a for a, (frist, _r, _t) in _segmente.items()
                    if frist <= jetzt]:
        del _segmente[adresse]
    belegt = sum(len(roh) for _f, roh, _t in _segmente.values())
    if belegt <= SEGMENT_PLATZ:
        return
    # Nach Frist sortiert: das am frühesten Ablaufende zuerst - das ist
    # auch das aelteste, weil alle dieselbe Frist bekommen.
    for adresse, _eintrag in sorted(_segmente.items(),
                                    key=lambda e: e[1][0]):
        belegt -= len(_segmente[adresse][1])
        del _segmente[adresse]
        if belegt <= SEGMENT_PLATZ:
            break


def aus_gedaechtnis(adresse: str):
    """Ein Segment aus dem Gedaechtnis, oder None."""
    jetzt = time.time()
    with _segment_schloss:
        eintrag = _segmente.get(adresse)
        if eintrag is None:
            return None
        frist, roh, typ = eintrag
        if frist <= jetzt:
            del _segmente[adresse]
            return None
        return roh, typ


def ins_gedaechtnis(adresse: str, roh: bytes, typ: str) -> None:
    """Ein Segment behalten.

    NUR Segmente, niemals Playlists: Eine Playlist eines laufenden
    Senders ist nach zwei Sekunden veraltet. Wer sie aus dem
    Gedaechtnis liefert, friert das Bild ein - der Abspieler bekaeme
    immer dieselben Segmentnamen und wartet auf Nachschub, der nie
    kommt. Dass hier nicht gecacht werden darf, ist der wichtigste
    Satz dieser Datei; die Pruefung dazu steht in tests/test_umleiter.py.
    """
    if not roh or ist_playlist(roh) or len(roh) > SEGMENT_PLATZ // 4:
        return
    jetzt = time.time()
    with _segment_schloss:
        _segmente[adresse] = (jetzt + SEGMENT_FRIST, roh, typ or "")
        _segmente_aufraeumen(jetzt)


def gedaechtnis_stand() -> dict:
    """Fuer die Fehlersuche: wie viel liegt gerade im Gedaechtnis?"""
    with _segment_schloss:
        return {"stuecke": len(_segmente),
                "bytes": sum(len(roh) for _f, roh, _t in _segmente.values())}


def gedaechtnis_leeren() -> None:
    with _segment_schloss:
        _segmente.clear()


def kennung(name: str) -> str:
    """Ein kurzes, gleichbleibendes Kuerzel fuer einen Sendernamen.

    Kein Name in der Adresse: Umlaute, Leerzeichen und Schraegstriche
    waeren sonst zu behandeln, und ein Sendername gehoert nicht in eine
    Adresszeile, die in jedem Protokoll steht.
    """
    return hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]


def ist_playlist(roh: bytes) -> bool:
    return roh.lstrip()[:7].upper().startswith(b"#EXTM3U")


def holen(adresse: str, verweis: str | None = None) -> tuple[int, bytes, str]:
    """Eine Adresse abrufen. Gibt (Status, Inhalt, Inhaltstyp) zurueck.

    Mit der Standardbibliothek, nicht mit "requests": Das ist auf der
    Box nicht installiert, und ein Modul, das der Server importiert,
    darf keine Abhaengigkeit mitbringen, die dort fehlt. Diese Lektion
    hat am 11.12.2026 beinahe den Serverstart gekostet.
    """
    kopf = dict(KOPFZEILEN)
    if verweis:
        kopf["Referer"] = verweis
    anfrage = urllib.request.Request(adresse, headers=kopf)
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEZEIT) as antwort:
            roh = antwort.read(HOECHSTGROESSE)
            typ = antwort.headers.get("Content-Type", "")
            if antwort.headers.get("Content-Encoding", "").lower() == "gzip":
                try:
                    roh = gzip.decompress(roh)
                except OSError:
                    pass
            # Die ENDGUELTIGE Adresse zaehlt: Weiterleitungen sind bei
            # diesen Anbietern die Regel, und relative Verweise in der
            # Playlist beziehen sich auf sie, nicht auf die erste.
            return antwort.status, roh, typ or ""
    except urllib.error.HTTPError as fehler:
        return fehler.code, b"", ""
    except Exception as fehler:          # Netz, Namen, Zeitueberschreitung
        log.debug("Umleiter: %s nicht erreichbar: %s", adresse[:60], fehler)
        return 0, b"", ""


def endgueltige_adresse(adresse: str) -> tuple[str, int]:
    """Wohin fuehrt die Adresse wirklich? Weiterleitungen aufloesen."""
    anfrage = urllib.request.Request(adresse, headers=dict(KOPFZEILEN),
                                     method="GET")
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEZEIT) as antwort:
            return antwort.geturl(), antwort.status
    except urllib.error.HTTPError as fehler:
        return adresse, fehler.code
    except Exception:
        return adresse, 0


def merken(kenn: str, basis: str) -> None:
    """Eine Kennung freischalten - zunaechst nur fuer ihren eigenen Wirt."""
    with _schloss:
        _gedaechtnis[kenn] = (time.time() + GEDAECHTNIS_SEKUNDEN, basis,
                              {urlsplit(basis).netloc.lower()})


def wirte_erlauben(kenn: str, wirte: set[str]) -> None:
    """Rechner freischalten, die der Anbieter SELBST genannt hat.

    Der Anlass: BILD liefert die Master-Playlist von
    bild.personalstream.tv, die Varianten aber von
    stream.bild.personalstream.tv. Ein Riegel auf genaue Gleichheit
    weist damit den eigenen Anbieter ab - am 12.12.2026 mit HTTP 403
    gemessen.

    Die naheliegende Loesung waere, die Oberdomaene zu erlauben. Diese
    hier ist enger: Freigeschaltet wird nur, was in der Playlist des
    Anbieters wirklich stand. Von aussen laesst sich da nichts
    hineinschreiben - die Playlist kommt ja von ihm.
    """
    if not wirte:
        return
    with _schloss:
        eintrag = _gedaechtnis.get(kenn)
        if not eintrag:
            return
        frist, basis, bekannt = eintrag
        _gedaechtnis[kenn] = (frist, basis, bekannt | wirte)


def ist_erlaubt(kenn: str, wirt: str) -> bool:
    """Darf fuer diese Kennung von diesem Rechner geholt werden?"""
    with _schloss:
        eintrag = _gedaechtnis.get(kenn)
    if not eintrag:
        return False
    frist, _basis, wirte = eintrag
    if time.time() > frist:
        return False
    return wirt.lower() in wirte


def bekannte_wirte(kenn: str) -> set[str]:
    with _schloss:
        eintrag = _gedaechtnis.get(kenn)
    return set(eintrag[2]) if eintrag else set()


def _verpacken(adresse: str) -> str:
    return base64.urlsafe_b64encode(adresse.encode("utf-8")).decode("ascii")


def auspacken(paket: str) -> str | None:
    try:
        fehlend = (-len(paket)) % 4
        return base64.urlsafe_b64decode(paket + "=" * fehlend).decode("utf-8")
    except Exception:
        return None


_URI_IN_ZEILE = re.compile(r'URI="([^"]+)"')


def playlist_umschreiben(text: str, basis: str,
                         praefix: str) -> tuple[str, set[str]]:
    """Jede Adresse in der Playlist auf den eigenen Server umbiegen.

    Umgeschrieben wird dreierlei:

      * die nackten Zeilen (Segmente und Unter-Playlists)
      * URI="..." in #EXT-X-KEY (der Entschluesselungsschluessel)
      * URI="..." in #EXT-X-MAP (der Kopf eines fMP4-Stroms)

    Die beiden letzten werden gern vergessen. Dann laeuft ein
    verschluesselter Strom scheinbar und bleibt trotzdem schwarz, weil
    der Schluessel von der gesperrten Adresse kommt.
    """
    zeilen = []
    wirte: set[str] = set()

    def merkenswert(ziel: str) -> str:
        wirte.add(urlsplit(ziel).netloc.lower())
        return praefix + _verpacken(ziel)

    for zeile in text.splitlines():
        s = zeile.strip()
        if not s:
            zeilen.append(zeile)
            continue
        if s.startswith("#"):
            if "URI=" in s:
                def ersetzen(treffer):
                    ziel = urljoin(basis, treffer.group(1))
                    return 'URI="%s"' % merkenswert(ziel)
                zeilen.append(_URI_IN_ZEILE.sub(ersetzen, zeile))
            else:
                zeilen.append(zeile)
            continue
        zeilen.append(merkenswert(urljoin(basis, s)))
    return "\n".join(zeilen) + "\n", wirte


def braucht_umleiter(adresse: str) -> tuple[bool, str]:
    """Verweigert dieser Anbieter dem Browser die Annahme?

    Geprueft wird der Kopfeintrag, nicht geraten. Zurueck kommt
    (ja/nein, Begruendung) - die Begruendung wird am Sender vermerkt,
    damit spaeter niemand raten muss, warum er umgeleitet wird.
    """
    ziel, status = endgueltige_adresse(adresse)
    anfrage = urllib.request.Request(ziel, headers={
        **KOPFZEILEN, "Origin": "http://127.0.0.1:5000"})
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEZEIT) as antwort:
            freigabe = antwort.headers.get("Access-Control-Allow-Origin")
            status = antwort.status
    except urllib.error.HTTPError as fehler:
        freigabe = fehler.headers.get("Access-Control-Allow-Origin") \
            if fehler.headers else None
        status = fehler.code
    except Exception as fehler:
        return False, "nicht erreichbar (%s)" % str(fehler)[:40]

    if status != 200:
        # Eine Fehlerseite hat auch keinen Herkunftseintrag - das heisst
        # aber nicht, dass ein Umleiter hilft. Ein toter Sender bliebe
        # tot, trueege aber ein Kennzeichen, das ihn nicht rettet.
        return False, ("HTTP %s - das ist kein Herkunftsproblem" % status)
    if freigabe:
        return False, "Anbieter erlaubt fremde Herkunft (%s)" % freigabe[:20]
    return True, ("HTTP 200 ohne Access-Control-Allow-Origin bei %s"
                  % urlsplit(ziel).netloc)
