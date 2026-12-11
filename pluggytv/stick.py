"""Senderdateien von einem angesteckten Datentraeger finden und lesen.

WARUM ES DAS GIBT

Am 07.12.2026 hat der Anwender den Punkt gemacht, der dieses Modul
begruendet: "im echten leben hat niemand eine Tastatur an der PluggyTV
Box." Eine ganze Senderliste ueber die Bildschirmtastatur eines Handys
einzugeben macht niemand - erst recht kein Kunde, der eine fertige Box
bekommt. Ein Stick mit einer Textdatei dagegen ist in zwei Sekunden
eingesteckt.

WAS HIER NICHT PASSIERT

Dieses Modul haengt nichts ein. Es liest nur, was schon da ist.
Eingehaengt wird vom System, als root, nur lesend - siehe
box/pluggytv-stick.sh. PluggyTV selbst laeuft als "pluggy" und hat mit
Datentraegern nichts zu schaffen; es sieht in ein Verzeichnis und findet
dort etwas oder nicht.

Diese Trennung ist Absicht. Ein Dienst, der aus dem Netz erreichbar ist,
soll keine Datentraeger einhaengen duerfen.

WAS GEFUNDEN WIRD

Der Anwender wollte beides, und beides gibt es:

  * pluggytv.m3u  - der feste Name. Eindeutig, verwechslungsfrei, und das
                    ist der Name, den eine Anleitung nennen kann.
  * jede andere   - damit auch eine Datei aus fremder Quelle geht, die
    .m3u/.m3u8      anders heisst.

Die bevorzugte steht immer oben. Gelesen wird erst auf ausdrueckliche
Anforderung, nie von selbst.
"""

from __future__ import annotations

import codecs
import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

#: Wohin der Einhaengedienst die Datentraeger legt. Je Partition ein
#: Unterverzeichnis, benannt nach dem Geraetenamen (sdb1, sdc1, ...).
EINHAENGEORT = Path("/media/pluggytv")

#: Der Name, den eine Anleitung nennen kann.
BEVORZUGT = "pluggytv.m3u"

#: Dasselbe fuer die Quellenliste - die Seiten, die das Suchwerkzeug
#: abklappert. Erkannt wird sie am Inhalt, dieser Name ist nur der
#: bequeme Weg; er bringt ihr denselben Stern in der Fernbedienung.
BEVORZUGT_QUELLEN = "pluggytv-quellen.txt"

#: Was sonst noch als Senderdatei gilt - allein an der Endung erkannt.
#:
#: Wer eine Datei ".m3u" nennt, sagt damit, dass es eine Wiedergabeliste
#: ist. Das wird geglaubt, auch wenn nichts Brauchbares darin steht:
#: dann meldet das Einlesen eben null Sender, und das ist eine ehrliche
#: Antwort auf eine falsche Datei.
ENDUNGEN = (".m3u", ".m3u8")

#: Endungen, bei denen erst der INHALT entscheidet.
#:
#: Der Listengenerator in werkzeuge/ schreibt "Senderliste.txt", die Box
#: suchte nur nach ".m3u" - ein Bruch mitten im eigenen Arbeitsablauf.
#: Am 10.12.2026 stand der Anwender mit einem vorbereiteten Stick da,
#: auf dem die Box nichts fand, und die Datei musste erst umbenannt
#: werden.
#:
#: Die Endung mitzuzaehlen genuegt aber nicht: auf einem Stick liegen
#: Notizen, Anleitungen, Lieferscheine. Angeboten wird eine ".txt"
#: deshalb nur, wenn sie mit "#EXTM3U" anfaengt - dann IST sie eine
#: Wiedergabeliste, wie sie auch heisst.
PRUEFENDUNGEN = (".txt",)

#: Groessere Dateien werden nicht angefasst.
#:
#: Eine Senderliste mit tausend Eintraegen ist rund 100 KB. Vier Megabyte
#: sind also reichlich bemessen und verhindern trotzdem, dass jemand der
#: Box ein Speicherabbild unterschiebt, das sie in den Arbeitsspeicher
#: liest.
HOECHSTGROESSE = 4 * 1024 * 1024

#: Wie tief in einem Datentraeger gesucht wird.
#:
#: Null hiesse: nur im Wurzelverzeichnis. Eine Ebene mehr faengt den Fall
#: ab, dass jemand einen Ordner anlegt. Tiefer zu suchen wuerde auf einem
#: vollen Stick zur Bummelei - und niemand legt eine Senderliste fuenf
#: Ebenen tief ab.
SUCHTIEFE = 1


@dataclass
class Fund:
    """Eine gefundene Senderdatei."""

    pfad: Path
    traeger: str          # sdb1 - welcher Datentraeger
    bevorzugt: bool       # heisst sie pluggytv.m3u?
    groesse: int
    art: str = "sender"   # "sender" = Senderliste, "quellen" = Seitenadressen

    def as_dict(self) -> dict:
        return {
            "name": self.pfad.name,
            "traeger": self.traeger,
            "bevorzugt": self.bevorzugt,
            "groesse": self.groesse,
            "pfad": str(self.pfad),
            "art": self.art,
        }


def _kandidaten(wurzel: Path) -> list[Path]:
    """Alle Dateien mit passender Endung, bis SUCHTIEFE tief.

    Ob eine davon wirklich in Frage kommt, entscheidet gefunden() -
    hier wird nur eingesammelt.
    """
    treffer: list[Path] = []
    muster = ["*"] + ["/".join(["*"] * (t + 1)) for t in range(1, SUCHTIEFE + 1)]
    for m in muster:
        try:
            for p in wurzel.glob(m):
                if (p.suffix.lower() in ENDUNGEN + PRUEFENDUNGEN
                        and p.is_file()):
                    treffer.append(p)
        except OSError as exc:            # Stick waehrend des Lesens gezogen
            log.debug("Datentraeger nicht lesbar: %s", exc)
    return treffer


def _ist_playlist(pfad: Path) -> bool:
    """Faengt die Datei mit "#EXTM3U" an?

    Gelesen werden nur die ersten Bytes. Eine Byte-Reihenfolge-Marke am
    Anfang wird uebersprungen: Windows-Editoren setzen sie gern, und sie
    waere sonst der Grund, warum eine voellig richtige Datei abgelehnt
    wird. Genau diese Marke hat in diesem Projekt schon einmal Skripte
    verdorben, die ueber eine PowerShell-Pipe gingen.
    """
    try:
        with pfad.open("rb") as datei:
            kopf = datei.read(64)
    except OSError:
        return False
    if kopf.startswith(codecs.BOM_UTF8):
        kopf = kopf[len(codecs.BOM_UTF8):]
    return kopf.lstrip().upper().startswith(b"#EXTM3U")


def _ist_quellenliste(pfad: Path) -> bool:
    """Steht in der Datei eine Liste von Seitenadressen?

    Erkannt an der ersten Zeile, die weder leer noch ein Kommentar ist:
    faengt sie mit http:// oder https:// an, ist es eine Quellenliste.

    Warum nicht an der Endung? Weil das Suchwerkzeug seine Liste
    "LiveTVCrawlerListe.txt" nennt und der Anwender sie nicht umbenennen
    koennen soll - genau dieser Bruch hat ihn am 10.12.2026 schon einmal
    Zeit gekostet, als er den Stick vorbereitet hatte. Eine Datei sagt
    durch ihren Inhalt, was sie ist.
    """
    try:
        with pfad.open("rb") as datei:
            anfang = datei.read(4096)
    except OSError:
        return False
    if anfang.startswith(codecs.BOM_UTF8):
        anfang = anfang[len(codecs.BOM_UTF8):]
    # Eine Senderliste ist KEINE Quellenliste, auch wenn ihre Adressen
    # mit http anfangen: "#EXTM3U" und "#EXTINF" sehen wie Kommentare
    # aus, und darunter steht eine Adresse. Ohne diese Zeile stimmte die
    # Antwort nur, solange vorher jemand _ist_playlist() gefragt hat -
    # und eine Funktion, die nur in der richtigen Reihenfolge stimmt,
    # ist eine Falle fuer den naechsten Aufrufer.
    if anfang.lstrip().upper().startswith(b"#EXTM3U"):
        return False
    for roh in anfang.splitlines():
        zeile = roh.strip()
        if not zeile or zeile.startswith(b"#"):
            continue
        return zeile.lower().startswith((b"http://", b"https://"))
    return False


def gefunden(ort: Path | None = None) -> list[Fund]:
    """Was liegt gerade an Senderdateien bereit?

    Die bevorzugte zuerst, danach alphabetisch. Fehlt das Verzeichnis
    oder ist es leer, kommt eine leere Liste zurueck - das ist der
    Normalfall und kein Fehler.
    """
    ort = ort or EINHAENGEORT
    if not ort.is_dir():
        return []

    funde: list[Fund] = []
    try:
        traeger_liste = sorted(p for p in ort.iterdir() if p.is_dir())
    except OSError as exc:
        log.debug("Einhaengeort nicht lesbar: %s", exc)
        return []

    for traeger in traeger_liste:
        for pfad in _kandidaten(traeger):
            try:
                groesse = pfad.stat().st_size
            except OSError:
                continue
            if groesse > HOECHSTGROESSE:
                log.info("%s uebersprungen: %d Bytes sind zu viel",
                         pfad.name, groesse)
                continue
            # Erst die Groesse, dann der Inhalt: so wird nie in eine
            # Datei hineingelesen, die ohnehin zu gross ist.
            art = "sender"
            if pfad.suffix.lower() in PRUEFENDUNGEN:
                if _ist_playlist(pfad):
                    art = "sender"
                elif _ist_quellenliste(pfad):
                    art = "quellen"
                else:
                    continue
            klein = pfad.name.lower()
            funde.append(Fund(pfad=pfad, traeger=traeger.name,
                              bevorzugt=klein in (BEVORZUGT,
                                                  BEVORZUGT_QUELLEN),
                              groesse=groesse, art=art))

    funde.sort(key=lambda f: (not f.bevorzugt, f.traeger, f.pfad.name.lower()))
    return funde


def lesen(pfad: Path, ort: Path | None = None) -> str:
    """Eine gefundene Datei einlesen.

    Der Pfad wird gegen den Einhaengeort geprueft, bevor irgendetwas
    geoeffnet wird. Sonst koennte eine Anfrage von aussen ueber einen
    erfundenen Pfad jede Datei des Geraetes auslesen - die Schnittstelle
    bekommt den Pfad ja aus der Oberflaeche zurueck.
    """
    ort = (ort or EINHAENGEORT).resolve()
    try:
        echt = Path(pfad).resolve()
    except OSError as exc:
        raise ValueError("Pfad nicht aufloesbar: %s" % exc) from exc

    if not echt.is_relative_to(ort):
        raise ValueError("Pfad liegt nicht auf einem Datentraeger")
    if echt.suffix.lower() not in ENDUNGEN + PRUEFENDUNGEN:
        raise ValueError("Keine Senderdatei")
    if not echt.is_file():
        raise ValueError("Datei gibt es nicht mehr")
    if echt.stat().st_size > HOECHSTGROESSE:
        raise ValueError("Datei ist zu gross")
    # Bei den Endungen, bei denen der Inhalt entscheidet, hier dieselbe
    # Frage wie bei der Suche. Ohne das waere ueber diese Schnittstelle
    # jede beliebige .txt auf dem Datentraeger lesbar - und die
    # Oberflaeche reicht den Pfad ja von aussen herein. Gefunden und
    # lesbar muessen dasselbe heissen.
    if (echt.suffix.lower() in PRUEFENDUNGEN
            and not _ist_playlist(echt) and not _ist_quellenliste(echt)):
        raise ValueError("Keine Senderdatei")

    # Fehlerhafte Zeichen ersetzen statt abbrechen: eine unter Windows
    # geschriebene Liste kann einzelne Umlaute in einer anderen Kodierung
    # tragen, und daran soll der Import nicht scheitern.
    return echt.read_text(encoding="utf-8", errors="replace")
