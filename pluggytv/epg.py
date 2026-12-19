"""Programmzeitschrift: was laeuft gerade, was kommt danach.

Die Daten kommen als XMLTV von epgshare01.online - drei Dateien fuer
Deutschland, Oesterreich und die Schweiz, zusammen rund 1150 Sender und
130000 Sendungen. Gemessen: 4,4 MB gepackt, in etwa drei Sekunden geladen,
entpackt und gelesen.

**Das eigentliche Problem ist nicht das Laden, sondern die Zuordnung.**
Unsere Senderliste kennt Kennungen wie `DasErste.de`, die Programmdaten
nennen denselben Sender `Das.Erste.de`. Von 144 Sendern trafen sich bei
naiver Suche ganze vier.

Geraten wird hier trotzdem nicht. In diesem Projekt hat eine
Aehnlichkeitssuche schon einmal "MDR Sachsen" einem Teleshopping-Sender
zugeordnet - ein falsches Programm ist schlimmer als gar keines, weil man
ihm glaubt. Stattdessen gibt es vier Stufen, von sicher nach weniger sicher,
und jede merkt sich, wie sie zustande kam:

1. **Kennung** - unsere tvg_id gegen die EPG-Kennung, beide auf Buchstaben
   und Ziffern reduziert. `SAT1Gold.de` trifft `SAT.1.Gold.de`.
2. **Name** - unser Anzeigename gegen die Namen in den Daten.
3. **Bereinigter Name** - Vorsilben wie "ARD " und Klammerzusaetze weg.
   Damit findet sich "ARD Das Erste" als `Das.Erste.de`.
4. **Regionalfenster** - "NDR Niedersachsen" bekommt das Programm von NDR.
   Das ist eine Naeherung: die regionalen Fenster weichen ab, der Rest des
   Tages ist identisch. Deshalb wird diese Stufe der Oberflaeche gemeldet
   und dort gekennzeichnet.

Wer sich gar nicht zuordnen laesst, zeigt einfach kein Programm. Nichts
bricht, und ein spaeter hinzugefuegter Sender durchlaeuft dieselben Stufen
automatisch - eine von Hand gesetzte `epg_id` am Sender geht allem vor.
"""

from __future__ import annotations

import gzip
import logging
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import app_dir

log = logging.getLogger(__name__)

BASIS = "https://epgshare01.online/epgshare01/"

#: Welche Dateien geholt werden. Reihenfolge zaehlt: bei gleicher Kennung
#: gewinnt die erste, und die deutsche Fassung ist uns die liebste.
QUELLEN = (
    "epg_ripper_DE1.xml.gz",
    "epg_ripper_AT1.xml.gz",
    "epg_ripper_CH1.xml.gz",
)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PluggyTV/10"

#: Wohin die geholten Dateien gelegt werden.
#:
#: Ohne diesen Zwischenspeicher lebten die Programmdaten nur im
#: Arbeitsspeicher - und waren nach jedem Neustart weg. Faellt die Quelle
#: dann gerade aus, steht das Geraet ohne Programmzeitschrift da, obwohl
#: Minuten zuvor noch alles vorhanden war.
#:
#: Genau das ist am 20.10.2026 passiert: epgshare01.online lieferte auf
#: alle drei Dateien einen 404 - und zwar die Fehlerseite einer
#: pfSense-Firewall, die Weiterleitung beim Betreiber zeigte also ins
#: Leere. Cloudflare hatte diesen 404 zusaetzlich fuer vier Stunden
#: zwischengespeichert. Ein Geraet beim Kunden haette einen halben Tag
#: ohne Programm dagestanden.
#:
#: Die Dateien bleiben komprimiert liegen, das sind wenige Megabyte.
ZWISCHENSPEICHER = "epg-zwischenspeicher"

#: Wie lange die Daten gelten, bevor neu geholt wird.
#:
#: Die Dateien reichen etwa eine Woche in die Zukunft; alle sechs Stunden zu
#: laden ist grosszuegig genug fuer Programmaenderungen und schont die Quelle.
HALTBAR_SEKUNDEN = 6 * 3600

#: Frueher nachfassen, wenn die Daten die Uhr nicht mehr abdecken.
#:
#: Am 07.12.2026 war das Netz einige Stunden weg. Um 14:58 nahm die Box
#: wie vorgesehen den Zwischenspeicher. Der alterte, und am Abend lagen
#: ALLE gespeicherten Sendungen in der Vergangenheit - bei "laeuft jetzt"
#: stand nichts mehr. Gemerkt haette die Box es erst beim naechsten
#: regulaeren Durchgang, also bis zu sechs Stunden spaeter.
#:
#: Die Pruefung "ist mein letzter Ladevorgang lange her" reicht dafuer
#: nicht: entscheidend ist nicht, wann geladen wurde, sondern ob das
#: Geladene noch bis zur Uhr reicht.
NACHFASSEN_SEKUNDEN = 15 * 60

#: Wie weit die Daten mindestens in die Zukunft reichen muessen, damit sie
#: als brauchbar gelten. Nicht null: sonst faellt es erst auf, wenn die
#: Anzeige schon leer ist. Eine Stunde Vorlauf genuegt, um vorher zu
#: handeln - die Dateien reichen im Normalfall eine Woche weit.
VORLAUF_SEKUNDEN = 3600

#: Mehr Datums-Reiter als das bietet die Uebersicht nie an, egal was in den
#: Programmdaten steht. Ein Ausreisser mit einem Sendungsende im Jahr 2031
#: soll keine 1800 Reiter erzeugen.
TAGE_HOECHSTENS = 14


def anzahl_tage(reichweiten: list[datetime]) -> int:
    """Wie viele Datums-Reiter sich anbieten lassen - heute mitgezaehlt.

    Genommen wird NICHT das Maximum. Am 19.12.2026 reichten von 96 Sendern
    mit Programmdaten 95 bis zum 22.12. und genau einer bis zum 23.12.; das
    Maximum haette einen fuenften Reiter erzeugt, auf dem ein einziger Sender
    steht. Wer ihn antippt, haelt die leere Seite fuer einen Fehler.

    Genommen wird der Tag, den noch mindestens die HAELFTE der Sender traegt.
    Das ist der Median der Reichweiten und braucht keine ausgedachte
    Schwelle: bei obiger Lage ergibt er vier Reiter, und sollte der Anbieter
    morgen eine Woche liefern, wachsen sie von selbst mit.

    Ein Sender ohne Programmdaten zaehlt gar nicht erst mit - er stuende
    sonst als Null in der Mitte und zoege die Zahl nach unten, obwohl er
    auch heute nichts anzeigt.

    Steht hier und nicht in server.py, damit die Pruefung dieser Regel ohne
    Flask auskommt. Auf der Box fehlt Flask im System-Python.
    """
    if not reichweiten:
        return 1
    heute = datetime.now().astimezone().date()
    abstaende = sorted(((bis.astimezone().date() - heute).days
                        for bis in reichweiten), reverse=True)
    mitte = abstaende[(len(abstaende) - 1) // 2]
    return max(1, min(TAGE_HOECHSTENS, mitte + 1))


#: Vorsilben, die unsere Namen tragen und die Programmdaten nicht.
VORSILBEN = ("ARD ", "ZDF ")

#: Sendefamilien mit Regionalfenstern.
#:
#: Der Schluessel ist das erste Wort unseres Namens, der Wert die Kennung des
#: Hauptsenders. Damit bekommt auch ein spaeter hinzugefuegtes Regionalfenster
#: - etwa "NDR Bremen" - automatisch ein Programm, ohne dass jemand hier eine
#: Zeile aendert.
#:
#: Bewusst NUR diese acht: es sind die oeffentlich-rechtlichen Dritten mit
#: echten Regionalfenstern. Eine allgemeine Regel "erstes Wort" waere
#: gefaehrlich - "Welt der Wunder" wuerde dann das Programm von "Welt"
#: bekommen, und das waere schlicht falsch.
FAMILIEN = {
    "BR": "BR", "HR": "HR", "MDR": "MDR", "NDR": "NDR",
    "RBB": "RBB", "SR": "SR", "SWR": "SWR", "WDR": "WDR",
}

#: Woran ein Regionalfenster zu erkennen ist - im Gegensatz zu einem
#: Radiosender derselben Familie.
#:
#: "WDR 1 Live" ist ein Radioprogramm; ihm das Fernsehprogramm von WDR
#: unterzuschieben waere falsch. Ziffern im Restnamen sind das verlaesslichste
#: Unterscheidungsmerkmal, das ohne weitere Listen auskommt.
_ZIFFER = re.compile(r"\d")

#: Wie sicher eine Zuordnung ist - wird bis in die Oberflaeche durchgereicht.
GENAU = "exakt"
UNGEFAEHR = "hauptsender"


#: Umlaute vor dem Normalisieren umschreiben.
#:
#: Ohne das wird aus "BR Sued" schlicht "brsd" - das "ue" faellt weg, weil es
#: als "ü" kein a-z ist. Zusammen mit der Regel, die Qualitaetszusaetze wie
#: "SD" entfernt, wurde daraus "br", und "BR Sued" galt als exakter Treffer
#: fuer den Hauptsender BR. Ein Regionalfenster stand damit ohne die
#: Kennzeichnung "ca." da und behauptete eine Genauigkeit, die es nicht hat.
UMSCHRIFT = str.maketrans({
    "ä": "ae", "ö": "oe", "ü": "ue",
    "Ä": "ae", "Ö": "oe", "Ü": "ue",
    "ß": "ss", "é": "e", "è": "e", "ç": "c",
})


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower().translate(UMSCHRIFT))


class EpgStore:
    """Haelt die Programmdaten und beantwortet Fragen dazu."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sendungen: dict[str, list[tuple[datetime, datetime, dict]]] = {}
        self._namen: dict[str, str] = {}      # normalisierter Name -> Kennung
        self._kennungen: dict[str, str] = {}  # normalisierte Kennung -> Kennung
        self._geladen = 0.0
        self._aus_speicher: list[str] = []
        self._laedt = False
        self._fehler = ""
        #: Wann zuletzt VERSUCHT wurde - nicht, wann es geklappt hat.
        #: Ohne diesen Merker bleibt veraltet() nach einem gescheiterten
        #: Ladevorgang dauerhaft wahr, weil _geladen nie gesetzt wird, und
        #: jeder Abruf der Portalseite stoesst einen neuen Versuch an. Die
        #: Seite fragt alle zwei Minuten.
        self._versucht = 0.0
        #: Bis wann die geladenen Sendungen reichen (Zeitstempel).
        self._bis = 0.0
        #: Wie oft hintereinander ein Versuch die Luecke NICHT geschlossen
        #: hat. Staffelt die Wartezeit, damit eine Quelle, die zwar
        #: antwortet, aber veraltete Dateien ausliefert, nicht alle 15
        #: Minuten 14 MB schickt.
        self._vergeblich = 0

    # --- Zustand ------------------------------------------------------------

    @property
    def bereit(self) -> bool:
        with self._lock:
            return bool(self._sendungen)

    def status(self) -> dict:
        with self._lock:
            alter = time.time() - self._geladen if self._geladen else None
            return {
                "ready": bool(self._sendungen),
                "loading": self._laedt,
                "channels": len(self._sendungen),
                "programmes": sum(len(v) for v in self._sendungen.values()),
                "age_seconds": int(alter) if alter is not None else None,
                "error": self._fehler,
                "from_cache": list(self._aus_speicher),
                # Damit die Portalseite nicht nur leer bleibt, sondern
                # sagen kann, warum. Vorher las sie "state" gar nicht aus.
                "covers_now": bool(self._geladen) and self._bis > time.time(),
                "covers_until": int(self._bis) if self._bis else None,
                "retry_in": (max(0, int(self._versucht + self._pause()
                                        - time.time()))
                             if self._versucht else 0),
                "attempts_in_vain": self._vergeblich,
            }

    def veraltet(self) -> bool:
        """Soll neu geladen werden?

        Drei Gruende, in dieser Reihenfolge:

        1. Der regulaere Takt ist um (sechs Stunden).
        2. Es gibt ueberhaupt noch nichts.
        3. Die Daten reichen nicht mehr weit genug in die Zukunft.

        Fall 2 und 3 fassen frueher nach, aber nicht bei jedem Abruf: die
        Portalseite fragt alle zwei Minuten, und ohne Bremse waere das ein
        Dauerlauf gegen eine Quelle, die vielleicht gerade nicht kann.
        """
        with self._lock:
            jetzt = time.time()
            if self._geladen and jetzt - self._geladen > HALTBAR_SEKUNDEN:
                return True
            if self._geladen and self._bis - jetzt >= VORLAUF_SEKUNDEN:
                return False
            return jetzt - self._versucht >= self._pause()

    def _pause(self) -> float:
        """Wartezeit bis zum naechsten Nachfassen.

        Nur mit gehaltener Sperre aufrufen - self._lock ist nicht
        wiedereintrittsfaehig.

        Verdoppelt sich mit jedem vergeblichen Versuch und ist beim
        regulaeren Takt gedeckelt: haeufiger zu fragen bringt dann nichts
        mehr, kostet aber jedes Mal die vollen Dateien.
        """
        return min(NACHFASSEN_SEKUNDEN * (2 ** min(self._vergeblich, 5)),
                   float(HALTBAR_SEKUNDEN))

    def deckt_ab(self) -> bool:
        """Reichen die geladenen Sendungen noch bis zur Uhr?"""
        with self._lock:
            return bool(self._geladen) and self._bis > time.time()

    # --- Laden --------------------------------------------------------------

    def laden_im_hintergrund(self) -> None:
        """Anstossen, ohne auf das Ergebnis zu warten.

        Der Start des Servers darf daran nicht haengen: bei schlechter
        Verbindung dauert das Laden lange, und Fernsehen geht auch ohne
        Programmzeitschrift.
        """
        with self._lock:
            if self._laedt:
                return
            self._laedt = True
        threading.Thread(target=self._laden, name="epg", daemon=True).start()

    def _laden(self) -> None:
        begonnen = time.perf_counter()
        with self._lock:
            self._versucht = time.time()
        sendungen: dict[str, list] = {}
        namen: dict[str, str] = {}
        kennungen: dict[str, str] = {}
        fehler = []

        aus_speicher = []
        for datei in QUELLEN:
            try:
                roh, alt_benutzt = self._hole(BASIS + datei, datei)
                if alt_benutzt:
                    aus_speicher.append(datei)
                    log.warning("Programmdaten %s aus dem Zwischenspeicher - "
                                "die Quelle antwortet nicht", datei)
            except Exception as exc:
                fehler.append(f"{datei}: {type(exc).__name__}")
                log.warning("Programmdaten %s nicht ladbar: %s", datei, exc)
                continue
            try:
                self._einlesen(roh, sendungen, namen, kennungen)
            except ET.ParseError as exc:
                fehler.append(f"{datei}: unlesbar")
                log.warning("Programmdaten %s unlesbar: %s", datei, exc)

        for liste in sendungen.values():
            liste.sort(key=lambda e: e[0])

        # Bis wann reicht das Geladene? Das Maximum ueber alle Enden, nicht
        # das letzte Listenelement: sortiert wird nach Beginn, und die
        # zuletzt beginnende Sendung ist nicht die zuletzt endende.
        bis = max((ende for liste in sendungen.values() for _, ende, _ in liste),
                  default=None)
        bis_zeit = bis.timestamp() if bis is not None else 0.0

        with self._lock:
            if sendungen:
                self._sendungen = sendungen
                self._namen = namen
                self._kennungen = kennungen
                self._geladen = time.time()
                self._bis = bis_zeit
            self._fehler = "; ".join(fehler)
            self._aus_speicher = list(aus_speicher)
            self._laedt = False
            # Hat dieser Versuch die Luecke geschlossen? Wenn nicht, beim
            # naechsten Mal laenger warten.
            if bis_zeit - time.time() >= VORLAUF_SEKUNDEN:
                self._vergeblich = 0
            else:
                self._vergeblich += 1
                log.warning("Programmdaten reichen nur bis %s - %d. "
                            "vergeblicher Versuch, naechster in %.0f min",
                            time.strftime("%d.%m. %H:%M",
                                          time.localtime(bis_zeit))
                            if bis_zeit else "nirgendwohin",
                            self._vergeblich, self._pause() / 60)

        log.info("Programmdaten: %d Sender, %d Sendungen in %.1f s%s",
                 len(sendungen), sum(len(v) for v in sendungen.values()),
                 time.perf_counter() - begonnen,
                 f" ({'; '.join(fehler)})" if fehler else "")

    @staticmethod
    def _speicherpfad(datei: str) -> Path:
        return app_dir() / ZWISCHENSPEICHER / datei

    def _hole(self, url: str, datei: str) -> tuple[bytes, bool]:
        """Eine Datei holen - notfalls aus dem Zwischenspeicher.

        Liefert (inhalt, aus_zwischenspeicher). Geworfen wird nur, wenn
        weder das Netz noch die Platte etwas hergeben.

        Alte Daten sind besser als gar keine: eine Programmzeitschrift von
        gestern beantwortet die Frage "was laeuft jetzt" immer noch
        brauchbar, eine leere beantwortet sie gar nicht.

        **Der zweite Anlauf mit angehaengtem Zeitstempel** hat einen
        genauen Grund. Am 20.10.2026 lieferte die Quelle auf
        epg_ripper_DE1.xml.gz einen 404 - die Datei lag aber da, alle 4,1
        Megabyte davon. Cloudflare hatte eine Fehlerseite des Betreibers
        eingefangen und gab sie vier Stunden lang an jeden weiter:

            ohne Zusatz     HTTP 404,     2.661 Byte (pfSense-Fehlerseite)
            mit ?frisch=..  HTTP 200, 4.127.546 Byte

        Ein anderer Adresszusatz ergibt einen anderen Schluessel im
        Zwischenspeicher, und schon kommt die echte Datei.

        Deshalb nur im ZWEITEN Anlauf: Den Zwischenspeicher grundsaetzlich
        zu umgehen waere unhoeflich - er traegt die Last der Quelle, die
        uns die Daten umsonst ueberlaesst. Eine zusaetzliche Anfrage im
        Stoerungsfall ist etwas anderes als eine bei jedem Abruf.
        """
        pfad = self._speicherpfad(datei)

        for versuch, adresse in enumerate((url, url + "?frisch=" + str(int(time.time())))):
            try:
                req = urllib.request.Request(
                    adresse, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=90) as antwort:
                    roh = antwort.read()
                inhalt = gzip.decompress(roh)   # erst pruefen, dann ablegen
                pfad.parent.mkdir(parents=True, exist_ok=True)
                pfad.write_bytes(roh)
                if versuch:
                    log.info("Programmdaten %s erst im zweiten Anlauf - der "
                             "Zwischenspeicher der Quelle war veraltet", datei)
                return inhalt, False
            except Exception as exc:
                log.debug("Programmdaten %s, Versuch %d: %s",
                          datei, versuch + 1, exc)

        if pfad.exists():
            return gzip.decompress(pfad.read_bytes()), True
        raise OSError(f"{datei} weder vom Server noch aus dem "
                      f"Zwischenspeicher zu bekommen")

    def _einlesen(self, roh: bytes, sendungen: dict, namen: dict,
                  kennungen: dict) -> None:
        baum = ET.fromstring(roh)

        for kanal in baum.findall("channel"):
            kennung = kanal.get("id")
            if not kennung:
                continue
            for schreibweise in _schreibweisen(kennung):
                kennungen.setdefault(schreibweise, kennung)
            for anzeige in kanal.findall("display-name"):
                if anzeige.text:
                    for schreibweise in _schreibweisen(anzeige.text):
                        namen.setdefault(schreibweise, kennung)

        for sendung in baum.findall("programme"):
            kennung = sendung.get("channel")
            beginn = _zeit(sendung.get("start"))
            ende = _zeit(sendung.get("stop"))
            if not kennung or beginn is None or ende is None:
                continue
            sendungen.setdefault(kennung, []).append(
                (beginn, ende, _sendung_lesen(sendung)))

    # --- Zuordnung ----------------------------------------------------------

    def zuordnen(self, name: str, tvg_id: str = "",
                 epg_id: str = "") -> tuple[str, str]:
        """Kennung in den Programmdaten finden.

        Gibt (Kennung, Genauigkeit) zurueck; ohne Treffer ("", "").
        """
        with self._lock:
            kennungen, namen, vorhanden = self._kennungen, self._namen, self._sendungen

        # Von Hand gesetzt geht allem vor - auch wenn es nichts trifft, denn
        # dann hat jemand es so gewollt.
        if epg_id:
            return (epg_id, GENAU) if epg_id in vorhanden else ("", "")

        stamm = (tvg_id or "").split("@")[0]
        treffer = kennungen.get(_norm(stamm)) if stamm else None
        if treffer:
            return treffer, GENAU

        # Der Name wird gegen BEIDE Verzeichnisse gehalten, Namen und
        # Kennungen. Sonst faellt "ARTE DE" durch: bei uns ohne tvg_id, in den
        # Daten als `ARTE.de` gefuehrt, und der Anzeigename dort ist nur
        # "ARTE". Normalisiert sind "ARTE DE" und "ARTE.de" identisch - das
        # ist keine Aehnlichkeit, sondern Gleichheit.
        for schreibweise in _schreibweisen(name):
            for verzeichnis in (namen, kennungen):
                treffer = verzeichnis.get(schreibweise)
                if treffer:
                    return treffer, GENAU

        for sauber in _namensvarianten(name):
            for verzeichnis in (namen, kennungen):
                treffer = verzeichnis.get(_norm(sauber))
                if treffer:
                    return treffer, GENAU

        teile = name.split()
        if len(teile) > 1 and teile[0].upper() in FAMILIEN:
            rest = " ".join(teile[1:])
            if not _ZIFFER.search(rest):
                treffer = _familie_suchen(FAMILIEN[teile[0].upper()],
                                          kennungen, namen)
                if treffer:
                    return treffer, UNGEFAEHR

        return "", ""

    # --- Abfrage ------------------------------------------------------------

    def fenster(self, kennung: str, stunden: float = 4.0,
                von: datetime | None = None) -> list[dict]:
        """Alles, was in den naechsten Stunden laeuft oder anfaengt.

        Fuer die Programmuebersicht: dort steht nicht "jetzt und danach",
        sondern ein Zeitstrahl. Die laufende Sendung gehoert dazu, auch wenn
        sie vor einer Stunde begonnen hat - sonst faengt die Uebersicht mit
        einer Luecke an.

        `von` verschiebt den Fensteranfang. Ohne Angabe beginnt es jetzt -
        das ist der Fall fuer den heutigen Tag und war bis zum 19.12.2026 der
        einzige. Mit Angabe beginnt es dort, und dann faellt die Grenze
        "schon vorbei" weg: an einem kuenftigen Tag ist nichts vorbei, und
        eine Sendung, die um 23:40 anfaengt und nach Mitternacht endet,
        gehoert in BEIDE Tage. Wer sie im zweiten Reiter vermisst, haelt das
        fuer eine Luecke in den Daten.

        `running` und `progress` richten sich weiter nach der echten Uhr,
        nicht nach dem Fensteranfang: an einem kuenftigen Tag laeuft nichts,
        und ein Fortschrittsbalken bei einer Sendung von morgen Abend waere
        eine Luege.
        """
        with self._lock:
            liste = self._sendungen.get(kennung) or []
        if not liste:
            return []

        jetzt = datetime.now(timezone.utc)
        anfang = von or jetzt
        ende_fenster = anfang + timedelta(hours=stunden)
        ergebnis = []
        for beginn, ende, daten in liste:
            if ende <= anfang:
                continue
            if beginn >= ende_fenster:
                break
            ergebnis.append(_aufbereiten(beginn, ende, daten, jetzt))
        return ergebnis

    def reicht_bis(self, kennung: str) -> datetime | None:


        """Wann endet die letzte bekannte Sendung dieses Senders?

        Fuer die Datums-Reiter: wie viele Tage sich ueberhaupt anbieten
        lassen. Die Liste ist nach Beginn sortiert, also steht die Antwort
        hinten - keine Schleife noetig.

        NICHT zu verwechseln mit `status()["covers_until"]`. Das ist das
        Maximum ueber ALLE Sender der Programmdateien, auch ueber die 1020,
        die wir gar nicht fuehren. Am 19.12.2026 stand dort der 28.12. -
        8,8 Tage voraus. Von unseren 96 Sendern mit Programmdaten reichten
        95 jedoch nur bis zum 22.12. und einer bis zum 23.12. Wer die Reiter
        nach covers_until baut, zeigt neun Stueck, von denen fuenf leer sind.
        """
        with self._lock:
            liste = self._sendungen.get(kennung) or []
        return liste[-1][1] if liste else None


    def jetzt_und_danach(self, kennung: str, anzahl: int = 2) -> list[dict]:
        """Die laufende Sendung und die naechsten."""
        with self._lock:
            liste = self._sendungen.get(kennung) or []
        if not liste:
            return []

        jetzt = datetime.now(timezone.utc)
        ergebnis = []
        for beginn, ende, daten in liste:
            if ende <= jetzt:
                continue
            ergebnis.append(_aufbereiten(beginn, ende, daten, jetzt))
            if len(ergebnis) >= anzahl:
                break
        return ergebnis


def _schreibweisen(text: str):
    """Normalisierte Fassungen, unter denen ein Sender zu finden sein soll.

    Zusaetzlich ohne Qualitaetszusatz: die Programmdaten fuehren
    `Sky.Sport.Austria.1.HD.de`, unsere Liste kennt "Sky Sport Austria 1".
    Ohne das "HD" sind beide identisch - wieder Gleichheit, nicht
    Aehnlichkeit. Die Aufloesung sagt ohnehin nichts ueber das Programm.
    """
    voll = _norm(text)
    yield voll
    # Nur am Ende, nicht mittendrin: sonst frisst die Regel Wortteile. Genau
    # so wurde aus "brsued" ueber "brsd" ein "br".
    ohne = re.sub(r"(uhd|fullhd|hd|sd)$", "", voll)
    if ohne and ohne != voll:
        yield ohne


def _familie_suchen(haupt: str, kennungen: dict, namen: dict) -> str:
    """Den Hauptsender einer Familie finden.

    Die Kennungen in den Daten tragen ein Laenderkuerzel: aus "NDR" wird dort
    `NDR.de`. Ein Nachschlagen unter "NDR" allein geht deshalb ins Leere -
    genau daran ist die Regionalregel im ersten Anlauf gescheitert, ohne dass
    es auffiel, weil sie einfach nichts fand.
    """
    for endung in (".de", ".at", ".ch", ""):
        treffer = kennungen.get(_norm(haupt + endung))
        if treffer:
            return treffer
    return namen.get(_norm(haupt), "")


def _aufbereiten(beginn: datetime, ende: datetime, daten: dict,
                 jetzt: datetime) -> dict:
    """Eine Sendung so beschreiben, wie die Oberflaeche sie braucht."""
    eintrag = dict(daten)
    eintrag["start"] = beginn.isoformat()
    eintrag["stop"] = ende.isoformat()
    eintrag["running"] = beginn <= jetzt < ende
    dauer = (ende - beginn).total_seconds()
    eintrag["minutes"] = int(dauer / 60)
    if eintrag["running"] and dauer > 0:
        eintrag["progress"] = round((jetzt - beginn).total_seconds() / dauer, 3)
    return eintrag


def _namensvarianten(name: str):
    """Schreibweisen, unter denen derselbe Sender noch zu finden waere."""
    for vorsilbe in VORSILBEN:
        if name.startswith(vorsilbe):
            yield name[len(vorsilbe):]
    ohne_klammer = re.sub(r"\s*\(.*?\)", "", name).strip()
    if ohne_klammer and ohne_klammer != name:
        yield ohne_klammer


def _sendung_lesen(sendung: ET.Element) -> dict:
    daten = {}
    for feld, schluessel in (("title", "title"), ("sub-title", "subtitle"),
                             ("desc", "desc")):
        element = sendung.find(feld)
        if element is not None and element.text:
            daten[schluessel] = _text_saeubern(element.text)
    kategorien = [e.text.strip() for e in sendung.findall("category")
                  if e.text and e.text.strip()]
    if kategorien:
        daten["category"] = kategorien[0]
    return daten


def _text_saeubern(roh: str) -> str:
    r"""Zeilenumbrueche geradeziehen, die als Zeichenfolge ankommen.

    In der Quelle stehen Umbrueche teilweise woertlich als Rueckstrich-n
    statt als Umbruch - im Fernseher las man dann mitten im Satz "an.\n\nIn
    Runde eins...". Aufgefallen ist es erst, als der Detaildialog zum ersten
    Mal ueber der Programmuebersicht sichtbar wurde; vorher hat den Text
    schlicht niemand gesehen.

    Mehr als eine Leerzeile bringt auf einem Fernseher nichts ausser
    Luecke, also wird zusammengefasst.
    """
    text = (roh.replace("\\r\\n", "\n")
               .replace("\\n", "\n")
               .replace("\\t", " "))
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _zeit(roh: str | None) -> datetime | None:
    """XMLTV-Zeitangabe lesen: "20260824030000 +0000".

    Ohne Zeitzone wird UTC angenommen - lieber eine Stunde daneben als eine
    Ausnahme, die die ganze Datei unbrauchbar macht.
    """
    if not roh:
        return None
    teile = roh.strip().split()
    try:
        wann = datetime.strptime(teile[0][:14], "%Y%m%d%H%M%S")
    except (ValueError, IndexError):
        return None

    if len(teile) > 1 and len(teile[1]) == 5 and teile[1][0] in "+-":
        try:
            stunden = int(teile[1][1:3])
            minuten = int(teile[1][3:5])
            versatz = timedelta(hours=stunden, minutes=minuten)
            if teile[1][0] == "-":
                versatz = -versatz
            return wann.replace(tzinfo=timezone(versatz))
        except ValueError:
            pass
    return wann.replace(tzinfo=timezone.utc)
