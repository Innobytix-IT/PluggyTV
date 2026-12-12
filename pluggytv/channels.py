"""Senderverwaltung: Liste, Prueflauf, Import.

Die Senderliste des Vorgaengerprojekts stand als JavaScript-Feld mitten in
jeder LiveTV-Datei. Einen Sender zu ergaenzen hiess: HTML bearbeiten. Und ob
ein Sender ueberhaupt noch laeuft, merkte man erst, wenn man draufklickte und
ins Schwarze sah.

Beides ist hier geloest:

* Die Liste liegt als ``channels.json`` neben der ``config.json`` und gehoert
  dem Anwender. Beim ersten Start wird sie aus der mitgelieferten Fassung
  vorbelegt. So ueberschreibt ein Programmupdate keine eigenen Sender.
* Ein **Prueflauf** geht alle Sender parallel durch, holt den Anfang der
  Playlist und stellt fest, ob sie gueltig ist und welche Aufloesungen sie
  anbietet. Auf dem Zielgeraet gemessen: 40 Sender in 0,9 Sekunden, wobei
  vier davon tot waren.

Warum der Prueflauf im Server laeuft und nicht im Browser: fremde CDN-Adressen
darf eine Webseite wegen der Herkunftsregeln (CORS) gar nicht abfragen. Python
kann das ohne Weiteres.
"""

from __future__ import annotations

import concurrent.futures
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import app_dir

log = logging.getLogger(__name__)

#: Manche CDNs weisen Anfragen ohne erkennbaren Browser ab.
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PluggyTV/10"

#: So viele Sender werden gleichzeitig geprueft. Hoeher bringt kaum noch etwas
#: und belastet die Leitung unnoetig.
SCAN_WORKERS = 12

#: Zeitgrenze je Sender. Wer laenger braucht, ist fuers Fernsehen ohnehin
#: unbrauchbar.
SCAN_TIMEOUT = 8.0

#: Anbieter, die Programme ohne Erlaubnis weiterverteilen.
#:
#: Ihre Streams sind haeufig schlecht transkodiert - bei kabel eins klang der
#: Ton dumpf und zu langsam -, liefern teils keine CORS-Freigabe und fallen
#: sporadisch mit 403 aus.
#:
#: Aber eben nur HAEUFIG, nicht immer. Eine erste Fassung hat Sender von
#: diesen Anbietern kommentarlos ausgesperrt; dabei flogen sechs heraus, die
#: nachweislich einwandfrei liefen - SAT.1 Gold zum Beispiel. Sippenhaft
#: statt Befund.
#:
#: Deshalb wird hier nur noch gemeldet, nicht mehr ausgeschlossen. Der Import
#: nimmt solche Sender auf und weist ihre Zahl gesondert aus; ob sie bleiben,
#: entscheidet der Anwender nach dem Prueflauf.
FRAGWUERDIGE_HOSTS = (
    "antik.sk",
    "streamhostingcdn",
    "github.io",
    "githubusercontent.com",
)

STATUS_UNKNOWN = "unknown"
STATUS_OK = "ok"
STATUS_DEAD = "dead"


@dataclass
class Channel:
    """Ein Sender samt allem, was der Anwender daran eingestellt hat."""

    name: str
    url: str
    group: str = "Weitere"

    #: Kennung aus der Playlist (tvg-id), etwa "3sat.de@SD".
    #:
    #: Das ist der Schluessel, mit dem sich ein Sender einer Programmzeitschrift
    #: zuordnen laesst - genau dafuer gibt es das Feld im M3U-Format. In der
    #: oeffentlichen deutschen Playlist tragen ihn 294 von 294 Eintraegen.
    #: Ohne ihn bleibt nur das Raten ueber den Anzeigenamen, und das geht schief:
    #: eine Aehnlichkeitssuche ordnete hier "MDR Sachsen" einem Teleshopping-
    #: Sender zu.
    tvg_id: str = ""

    favourite: bool = False
    hidden: bool = False
    order: int = 0

    #: Wann dieser Sender zum Favoriten wurde. Leer heisst: schon immer.
    #:
    #: Ohne diesen Zeitpunkt stuenden die Favoriten in der Reihenfolge der
    #: Senderliste, und ein frisch gemerkter Sender taucht dann irgendwo in
    #: der Mitte auf - man sucht ihn, obwohl man ihn gerade selbst
    #: hinzugefuegt hat. Mit dem Zeitpunkt haengt er sich hinten an, dort,
    #: wo man ihn erwartet.
    #:
    #: Aeltere Eintraege haben keinen; ein leerer Wert sortiert vor jedem
    #: Zeitstempel, ihre bisherige Reihenfolge bleibt damit unveraendert.
    favourite_since: str = ""

    #: Kennung in den Programmdaten, von Hand gesetzt.
    #:
    #: Leer heisst: PluggyTV sucht sie selbst (siehe epg.zuordnen). Steht hier
    #: etwas, gilt das und nichts anderes - auch wenn es nichts trifft, denn
    #: dann hat jemand es so gewollt. Damit laesst sich jede Fehlzuordnung von
    #: Hand richten, ohne den Code anzufassen.
    epg_id: str = ""

    #: Braucht dieser Sender den zaehen Umweg ueber resolve_stream?
    #:
    #: Wird gesetzt, sobald der Abspieler einmal an der Master-Playlist
    #: gescheitert und der Umweg geglueckt ist. Beim naechsten Einschalten
    #: geht das Portal dann gleich den richtigen Weg, statt erst wieder ins
    #: Leere zu laufen. Siehe resolve_stream.
    resolve_first: bool = False

    #: Traegt dieser Sender verwobene Halbbilder, die entflochten werden
    #: muessen?
    #:
    #: Gesetzt wird das durch MESSUNG (entflechter.kamm_messen), nicht von
    #: Hand und nicht geraten. Am 08.12.2026 trugen alle sechzehn privaten
    #: Sender die Beschriftung "progressive"; bei fuenf war sie falsch:
    #:
    #:     verwoben  RTL ZWEI, VOX, ntv, DMAX (je 150/150), TLC (100/150)
    #:     sauber    die anderen elf
    #:
    #: Der Browser glaubt die Beschriftung und entflechtet deshalb nicht.
    #: Steht hier True, schiebt der Server eine oertliche Umwandlung
    #: dazwischen - siehe entflechter.py.
    entflechten: bool = False
    #: Braucht dieser Sender den Umleiter? Siehe pluggytv/umleiter.py.
    #: Gesetzt durch eine MESSUNG des Kopfeintrags
    #: Access-Control-Allow-Origin, nicht nach Anbieter.
    umleiten: bool = False
    umleiten_befund: str = ""

    #: Woran die Messung das erkannt hat, im Klartext.
    #:
    #: "104 von 104 Bildern verwoben (TFF 104, BFF 0, progressiv 0)".
    #: Wer einen Sender umwandeln laesst, soll nachlesen koennen, warum -
    #: und wer das Urteil fuer falsch haelt, soll es pruefen koennen.
    kamm_befund: str = ""

    #: Was der Betreiber will - unabhaengig davon, was gemessen wurde.
    #:
    #: Am 12.12.2026 sagte der Anwender: "ich bin mir fast sicher das
    #: bibel TV auch ohne entflechter auskommen wuerde. vorher brauchte
    #: der sender auch keinen entflechter". Er hatte recht: Zwei
    #: Messungen ergaben 151 von 151 progressiven Bildern, und der Strom
    #: gibt seine Feldordnung als "unknown" an.
    #:
    #: Das Kennzeichen haftet aber absichtlich - und war damit nicht
    #: abzuschalten. Auf einer Box mit zwei Kernen kostet ein
    #: ueberfluessiger Entflechter das Bild: gemessen 1,00x Echtzeit
    #: ohne jede Reserve, danach "liefert kein Bild".
    #:
    #: Die Messung bleibt, was sie ist: eine Messung. Die Entscheidung
    #: gehoert dem Menschen davor.
    entflechten_wahl: str = "auto"

    #: Wurde dieser Sender JE verwoben gemessen? Haftend - das ist die
    #: Messgeschichte, nicht die Entscheidung.
    #:
    #: Die Trennung kam durch einen Fehler zustande: Vorher trug
    #: "entflechten" beides, Messung und Wille. Wer von "immer" zurueck
    #: auf "auto" stellte, behielt das Kennzeichen, weil die Haftung
    #: nicht unterscheiden konnte, woher es kam.
    kamm_je_verwoben: bool = False

    #: Gehoert dieser Sender zur privaten Liste?
    #:
    #: Private Eintraege stehen in einer eigenen Datei und gehen weder in den
    #: Auslieferzustand noch ins Repository. Der Merker allein wuerde das nicht
    #: verhindern - er sagt nur, in welche Datei der Eintrag beim Speichern
    #: gehoert. Die Trennung macht die Datei, nicht das Feld.
    privat: bool = False

    # Ergebnis des letzten Prueflaufs
    status: str = STATUS_UNKNOWN
    resolution: str = ""
    latency_ms: int = 0

    checked: str = ""
    error: str = ""

    #: Die Wahl des Betreibers.
    WAHL_AUTO = "auto"       # die Messung entscheidet
    WAHL_NIE = "nie"         # nie entflechten, egal was gemessen wird
    WAHL_IMMER = "immer"     # immer entflechten

    #: Die drei Zustaende, die es beim Thema Halbbilder gibt.
    KAMM_VERWOBEN = "verwoben"
    KAMM_PROGRESSIV = "progressiv"
    KAMM_UNBEKANNT = "unbekannt"

    def _soll_entflechten(self, je_verwoben: bool) -> bool:
        """Aus Wahl und Messgeschichte folgt, ob entflochten wird.

        Eine Stelle, an der das entschieden wird - nicht drei.
        """
        if self.entflechten_wahl == self.WAHL_NIE:
            return False
        if self.entflechten_wahl == self.WAHL_IMMER:
            return True
        return bool(je_verwoben)

    @property
    def kamm_stand(self) -> str:
        """Verwoben, progressiv oder unbekannt - drei Zustaende, nicht zwei.

        Der Anlass, am 12.12.2026: Der Anwender fragte, warum Bibel TV
        entflochten wird und Bibel TV Impuls nicht. Die Antwort war,
        dass Impuls NIE GEMESSEN worden war - und das sah von aussen
        genauso aus wie "gemessen und in Ordnung". Beides stand als
        entflechten=False da.

        Ein Wahrheitswert kann drei Zustaende nicht tragen. Er
        behauptet Wissen, wo keines ist.
        """
        if self.entflechten_wahl == self.WAHL_NIE:
            return "abgeschaltet"
        if self.entflechten:
            return self.KAMM_VERWOBEN
        if self.kamm_befund:
            return self.KAMM_PROGRESSIV
        return self.KAMM_UNBEKANNT

    def as_dict(self) -> dict:
        d = asdict(self)
        # Eine Eigenschaft steht nicht in asdict() - sie muss dazu.
        d["kamm_stand"] = self.kamm_stand
        if self.umleiten:
            # Die fertige Adresse mitgeben, statt den Abspieler die
            # Kennung ausrechnen zu lassen. Sie haengt an einem
            # Namenskuerzel, und wo das gebildet wird, soll es nur
            # einmal geben.
            from . import umleiter
            d["umleiter_url"] = "/%s/%s/index.m3u8" % (
                umleiter.ORDNER, umleiter.kennung(self.name))
        return d

    @property
    def key(self) -> str:
        """Kennung fuer Vergleiche. Der Name ist das, was der Anwender sieht."""
        return self.name.strip().lower()


class ChannelStore:
    """Haelt die Senderliste und schreibt Aenderungen zurueck."""

    #: Die private Liste - zwei Dateien neben channels.json.
    #:
    #:   privat.m3u   Eingang. Eine gewoehnliche Wiedergabeliste, die man
    #:                hineinlegt. PluggyTV liest sie und schreibt sie nie.
    #:   privat.json  Zustand. Dort stehen die privaten Eintraege samt
    #:                Favoriten und Prueflaufergebnis.
    #:
    #: Warum zwei EIGENE Dateien und nicht nur ein Merker in channels.json:
    #: ein Merker verhindert nichts. Eine eigene Datei kann nicht
    #: versehentlich in den Auslieferzustand geraten, nicht in ein
    #: Programmupdate wandern und nicht ins Repository - sie steht in
    #: .gitignore. Was privat ist, bleibt damit privat, auch wenn spaeter
    #: jemand Listen zusammenkopiert, ohne diese Zeilen gelesen zu haben.
    #:
    #: Der Inhalt ist Sache des Betreibers. PluggyTV liefert hier nichts mit
    #: und schlaegt nichts vor.
    PRIVAT_EINGANG = "privat.m3u"
    PRIVAT_ZUSTAND = "privat.json"

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (app_dir() / "channels.json")
        self._privat_eingang = self._path.with_name(self.PRIVAT_EINGANG)
        self._privat_zustand = self._path.with_name(self.PRIVAT_ZUSTAND)
        self._channels: list[Channel] = []
        self._lock = threading.Lock()

        # Zustand eines laufenden Prueflaufs, damit die Oberflaeche zusehen kann
        self._scan_running = False
        self._scan_done = 0
        self._scan_total = 0

        #: Was der Pilot zuletzt je Sender gebraucht hat, in Sekunden.
        #: None heisst: noch nicht gemessen. Siehe LEITUNGSSTUFEN.
        self._pilotzeit: float | None = None

        self.load()

    # --- Laden und Speichern -------------------------------------------------

    def load(self) -> None:
        """Liste lesen; beim ersten Mal aus der mitgelieferten Fassung anlegen."""
        if not self._path.exists():
            self._seed_from_package()

        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("channels.json nicht lesbar (%s) - benutze die mitgelieferte Liste", exc)
            raw = self._package_data()

        gueltig = {f for f in Channel.__dataclass_fields__}
        kanaele = []
        for eintrag in raw.get("channels", []):
            if not eintrag.get("name") or not eintrag.get("url"):
                continue
            kanaele.append(Channel(**{k: v for k, v in eintrag.items() if k in gueltig}))

        # Reihenfolge festschreiben, damit spaeteres Sortieren stabil bleibt.
        for i, kanal in enumerate(kanaele):
            if kanal.order == 0:
                kanal.order = i

        kanaele.extend(self._privat_laden(kanaele))
        for kanal in kanaele:
            self._kamm_geschichte_nachtragen(kanal)

        with self._lock:
            self._channels = kanaele
        log.info("%d Sender geladen aus %s", len(kanaele), self._path.name)

    def _package_data(self) -> dict:
        paket = Path(__file__).parent / "data" / "channels.json"
        try:
            return json.loads(paket.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.error("Mitgelieferte Senderliste unlesbar: %s", exc)
            return {"channels": []}

    def _privat_laden(self, vorhanden: list[Channel]) -> list[Channel]:
        """Die private Liste dazuladen: Zustand zuerst, dann der Eingang.

        Namen, die es schon gibt, werden uebersprungen. Damit kann eine
        hineingelegte Wiedergabeliste weder die eigenen Einstellungen
        ueberschreiben noch denselben Sender zweimal in die Liste bringen.

        Fehlt beides, passiert nichts. Eine leere private Liste ist der
        Normalfall und keine Stoerung - deshalb wird hier auch nichts
        angelegt und nichts gewarnt.
        """
        gueltig = {f for f in Channel.__dataclass_fields__}
        belegt = {k.key for k in vorhanden}
        heraus: list[Channel] = []

        try:
            roh = json.loads(self._privat_zustand.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            roh = {}
        for eintrag in roh.get("channels", []):
            if not eintrag.get("name") or not eintrag.get("url"):
                continue
            kanal = Channel(**{k: v for k, v in eintrag.items() if k in gueltig})
            kanal.privat = True
            if kanal.key in belegt:
                continue
            belegt.add(kanal.key)
            heraus.append(kanal)

        try:
            text = self._privat_eingang.read_text(encoding="utf-8")
        except OSError:
            text = ""
        for name, url, gruppe, kennung in (parse_m3u(text, "Privat") if text else []):
            kanal = Channel(name=name.strip(), url=url.strip(),
                            group=gruppe.strip() or "Privat",
                            tvg_id=kennung, privat=True)
            if not kanal.name or not kanal.url or kanal.key in belegt:
                continue
            belegt.add(kanal.key)
            heraus.append(kanal)

        # Hinten anhaengen, mit Abstand zur Hauptliste: die private Liste soll
        # die gewachsene Reihenfolge der eigenen Sender nicht durchmischen.
        for i, kanal in enumerate(heraus):
            kanal.order = 10_000 + i
        if heraus:
            log.info("%d private Sender geladen - nicht im Auslieferzustand",
                     len(heraus))
        return heraus

    def _seed_from_package(self) -> None:
        """Benutzerdatei aus der mitgelieferten Liste anlegen.

        Getrennte Dateien, damit ein Programmupdate die eigenen Sender,
        Favoriten und die Reihenfolge nicht ueberschreibt.
        """
        daten = self._package_data()
        # Der Auslieferzustand darf keine privaten Eintraege enthalten. Ist
        # doch einmal einer hineingeraten, bleibt er hier liegen statt beim
        # ersten Start auf einem fremden Geraet aufzutauchen.
        daten["channels"] = [e for e in daten.get("channels", [])
                             if not e.get("privat")]
        try:
            self._path.write_text(
                json.dumps(daten, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            log.info("Senderliste angelegt: %s", self._path)
        except OSError as exc:
            log.error("Senderliste konnte nicht angelegt werden: %s", exc)

    def save(self) -> bool:
        """Beide Listen schreiben, jede in ihre Datei.

        Die Aufteilung geschieht hier und nur hier. Wer einen Sender privat
        macht, muss nichts verschieben - beim naechsten Speichern landet er
        von selbst in der richtigen Datei.
        """
        with self._lock:
            offen = [k.as_dict() for k in self._channels if not k.privat]
            privat = [k.as_dict() for k in self._channels if k.privat]

        gut = self._schreiben(self._path, {
            "version": 2,
            "note": "Eigene Senderliste. Wird von PluggyTV geschrieben.",
            "channels": offen,
        })

        # Die Zustandsdatei nur anfassen, wenn es etwas zu schreiben gibt oder
        # sie schon existiert. Sonst legt ein frisches Geraet eine leere
        # Privatliste an, und das sieht nach einer Einstellung aus, die
        # jemand getroffen hat.
        if privat or self._privat_zustand.exists():
            gut = self._schreiben(self._privat_zustand, {
                "version": 2,
                "note": ("Private Senderliste. Wird NICHT mitgeliefert und "
                         "nicht ins Repository aufgenommen. Inhalt und "
                         "Nutzung liegen beim Betreiber."),
                "channels": privat,
            }) and gut
        return gut

    def _schreiben(self, pfad: Path, daten: dict) -> bool:
        try:
            pfad.write_text(
                json.dumps(daten, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return True
        except OSError as exc:
            log.error("%s nicht speicherbar: %s", pfad.name, exc)
            return False

    # --- Abfragen ------------------------------------------------------------

    @property
    def channels(self) -> list[Channel]:
        with self._lock:
            return list(self._channels)

    def find(self, name: str) -> Channel | None:
        needle = (name or "").strip().lower()
        with self._lock:
            for kanal in self._channels:
                if kanal.key == needle:
                    return kanal
        return None

    def _finde_in(self, name: str, privat: bool) -> Channel | None:
        """Wie find(), aber nur in einer der beiden Listen.

        find() sucht ueber alles. Beim Einlesen einer privaten Liste ist
        das zu grob: am 08.12.2026 lag "Bibel TV" in der oeffentlichen
        Liste, und der gleichnamige Eintrag der eingelegten Datei wurde
        deshalb uebersprungen, ohne dass irgendwo stand, warum. Das soll
        er auch weiter werden - den offiziellen Sender verdraengt keine
        eingelegte Datei -, aber getrennt gezaehlt und gemeldet.
        """
        needle = (name or "").strip().lower()
        with self._lock:
            for kanal in self._channels:
                if kanal.privat == privat and kanal.key == needle:
                    return kanal
        return None

    @staticmethod
    def _adresse_tauschen(kanal: Channel, url: str, kennung: str) -> None:
        """Einem vorhandenen Sender die neue Adresse geben - sonst nichts.

        Erhalten bleibt alles, was der Anwender eingestellt hat: Favorit,
        Reihenfolge, Gruppe, Name, eine von Hand gesetzte EPG-Kennung und
        ob der Sender ausgeblendet ist.

        ZURUECKGENOMMEN wird das Prueflaufergebnis. Es gehoert zur alten
        Adresse und sagt ueber die neue nichts. Ein "tot" stehen zu lassen
        waere das Schlimmere von beidem: der Sender bliebe als defekt
        markiert, obwohl gerade die Adresse getauscht wurde, die defekt
        war. "unbekannt" ist keine Behauptung, sondern deren Ruecknahme -
        derselbe Weg wie am 30.11.2026, als ein Prueflauf ueber eine
        ueberlastete Leitung 152 Sender zu Unrecht fuer tot erklaert hatte.

        Dasselbe gilt fuer resolve_first: der Merker sagt, dass DIESE
        Adresse den zaehen Umweg braucht. Eine neue hat ihn sich nicht
        verdient; der Abspieler setzt ihn selbst wieder, wenn es noetig
        ist.
        """
        kanal.url = url.strip()
        if kennung and not kanal.tvg_id:
            kanal.tvg_id = kennung
        kanal.status = STATUS_UNKNOWN
        kanal.error = ""
        kanal.checked = ""
        kanal.resolution = ""
        kanal.latency_ms = 0
        kanal.resolve_first = False

    def privat_aufraeumen(self, behalten: set[str]) -> list[str]:
        """Private Sender entfernen, die in der neuen Liste nicht vorkommen.

        Das ist "ersetzen", wie es gemeint war - im Unterschied zu
        privat_leeren(), das erst alles wegwarf und dann neu einlas. Am
        08.12.2026 am echten Stand der Box gemessen, was das kostete:

            vorher    17 private Sender, 14 Favoriten, BILD TV dabei
            nachher   17 private Sender,  0 Favoriten, BILD TV weg

        Die Sender waren wieder da, die Arbeit daran nicht. Jetzt werden
        die ueberlebenden Eintraege behalten und nur ihre Adresse
        erneuert (siehe _adresse_tauschen); weg muss nur, was auf dem
        Datentraeger ueberhaupt nicht mehr steht.

        Zurueckgegeben werden die Namen, nicht die Anzahl: wer BILD TV
        verliert, soll lesen koennen, dass es BILD TV war.
        """
        schluessel = {(n or "").strip().lower() for n in behalten}
        with self._lock:
            weg = [k.name for k in self._channels
                   if k.privat and k.key not in schluessel]
        if weg:
            self.sichern("raeumen")
        with self._lock:
            if weg:
                self._channels = [k for k in self._channels
                                  if not k.privat or k.key in schluessel]
        if weg:
            self.save()
            log.info("%d private Sender entfernt, weil nicht mehr in der "
                     "Liste: %s", len(weg), ", ".join(weg))
        return weg

    #: Wie viele Namen eine Vorschau hoechstens aufzaehlt.
    VERGLEICH_NAMEN = 8

    def privat_vergleich(self, sender: list[tuple[str, str, str, str]]) -> dict:
        """Was wuerde dieses Einlesen aendern? Nur nachsehen, nichts tun.

        Am 08.12.2026 war das noetig geworden: die zuletzt erzeugte
        Senderliste enthielt noch die um zehn Minuten versetzten
        "rewind-600"-Adressen, die Box lief aber schon auf den
        gleichnamigen "index"-Adressen am Live-Rand. Seit dem Einlesen
        Adressen erneuert statt sie zu ueberspringen, haette dieser
        Datentraeger 16 Sender stillschweigend um zehn Minuten
        zurueckgesetzt - und niemand haette gesehen, warum.

        Deshalb steht jetzt vor dem Knopf, was er tun wuerde. Keine
        Netzanfrage, kein Schreiben: nur ein Vergleich der Adressen.
        """
        paare = [(n.strip(), u.strip()) for n, u, _g, _k in sender]
        schluessel = {n.lower() for n, _u in paare}
        geaendert: list[str] = []
        frisch: list[str] = []
        gleich = 0
        fremd: list[str] = []

        for name, url in paare:
            eigener = self._finde_in(name, True)
            if eigener is not None:
                if eigener.url.strip() == url:
                    gleich += 1
                else:
                    geaendert.append(eigener.name)
            elif self.find(name) is not None:
                fremd.append(name)
            else:
                frisch.append(name)

        with self._lock:
            fort = [k.name for k in self._channels
                    if k.privat and k.key not in schluessel]

        grenze = self.VERGLEICH_NAMEN
        return {"changed": len(geaendert), "new": len(frisch),
                "same": gleich, "foreign": len(fremd), "gone": len(fort),
                "changed_names": geaendert[:grenze],
                "new_names": frisch[:grenze],
                "foreign_names": fremd[:grenze],
                "gone_names": fort[:grenze]}

    def sorted_channels(self, include_hidden: bool = False) -> list[Channel]:
        """Favoriten zuerst, dann nach Gruppe und eigener Reihenfolge."""
        kanaele = [k for k in self.channels if include_hidden or not k.hidden]
        return sorted(kanaele, key=lambda k: (not k.favourite, k.group.lower(),
                                              k.order, k.name.lower()))

    def as_dict(self, include_hidden: bool = False) -> dict:
        """Nach Gruppen gebuendelt fuer die Oberflaeche."""
        kanaele = self.sorted_channels(include_hidden)

        gruppen: dict[str, list[dict]] = {}

        # Favoriten nach dem Zeitpunkt ihrer Aufnahme, aelteste zuerst - der
        # zuletzt gemerkte Sender steht damit unten. Eintraege ohne
        # Zeitpunkt stammen aus der Zeit davor; der leere Wert sortiert vor
        # jedem Zeitstempel, sie behalten ihre bisherige Reihenfolge.
        favoriten = [k.as_dict() for k in sorted(
            (k for k in kanaele if k.favourite),
            key=lambda k: (k.favourite_since, k.group.lower(), k.order,
                           k.name.lower()))]
        for kanal in kanaele:
            if kanal.favourite:
                continue
            gruppen.setdefault(kanal.group, []).append(kanal.as_dict())

        liste = []
        if favoriten:
            liste.append({"name": "Favoriten", "channels": favoriten})
        liste += [{"name": g, "channels": c} for g, c in sorted(gruppen.items())]

        alle = self.channels
        return {
            "count": len(kanaele),
            "total": len(alle),
            "dead": sum(1 for k in alle if k.status == STATUS_DEAD),
            "hidden": sum(1 for k in alle if k.hidden),
            "groups": liste,
            "scan": self.scan_status(),
        }

    # --- Aendern -------------------------------------------------------------

    def set_flag(self, name: str, feld: str, wert: bool) -> bool:
        if feld not in ("favourite", "hidden"):
            return False
        kanal = self.find(name)
        if kanal is None:
            return False
        wert = bool(wert)

        if feld == "favourite":
            # Nur beim Wechsel stempeln. Wer zweimal auf denselben Favoriten
            # tippt, soll ihn nicht ans Ende schieben - erst das Aufheben und
            # neu Merken tut das, und das ist dann auch so gemeint.
            if wert and not kanal.favourite:
                kanal.favourite_since = datetime.now(timezone.utc).isoformat()
            elif not wert:
                kanal.favourite_since = ""

        setattr(kanal, feld, wert)
        self.save()
        return True

    def mark_playback(self, name: str, laeuft: bool,
                      fehler: str = "") -> dict | None:
        """Was beim Abspielen wirklich passiert ist, in die Liste uebernehmen.

        Der Prueflauf fragt einmal an und schreibt sein Urteil fest. Das
        veraltet: labor14 stand auf "HTTP 403" und iSTUFF auf "timed out",
        beide durchgestrichen - waehrend sie liefen. Wer zusieht, bekam eine
        Liste vorgesetzt, die seiner eigenen Wahrnehmung widersprach.

        Die Wiedergabe weiss es besser als jede Stichprobe: sie hat Bild oder
        sie hat keines. Deshalb darf sie das Urteil ueberschreiben - in beide
        Richtungen.

        Gibt den geaenderten Sender zurueck oder None, wenn sich nichts
        geaendert hat.
        """
        with self._lock:
            kanal = next((k for k in self._channels
                          if k.key == name.strip().lower()), None)
            if kanal is None:
                return None
            neuer = STATUS_OK if laeuft else STATUS_DEAD
            neuer_fehler = "" if laeuft else (fehler or "spielt nicht ab")
            if kanal.status == neuer and kanal.error == neuer_fehler:
                return None
            kanal.status = neuer
            kanal.error = neuer_fehler
            kanal.checked = datetime.now().isoformat(timespec="seconds")
            geaendert = kanal.as_dict()

        log.info("%s: Wiedergabe meldet %s", name,
                 "laeuft" if laeuft else f"Fehler ({neuer_fehler})")
        self.save()
        return geaendert

    def mark_resolve_first(self, name: str) -> bool:
        """Vermerken, dass dieser Sender den Umweg braucht."""
        with self._lock:
            kanal = next((k for k in self._channels
                          if k.key == name.strip().lower()), None)
            if kanal is None or kanal.resolve_first:
                return False
            kanal.resolve_first = True
        log.info("%s braucht kuenftig den Umweg ueber die Spurliste", name)
        return self.save()

    def mark_umleiten(self, name: str, noetig: bool,
                      befund: str = "") -> bool:
        """Vermerken, ob ein Sender ueber den eigenen Server laufen muss.

        Anders als beim Entflechten haftet dieses Kennzeichen NICHT:
        Ein Anbieter kann den Kopfeintrag jederzeit nachruesten, und
        dann soll der Sender wieder den direkten Weg nehmen - der
        spart der Box Bandbreite. Die Messung entscheidet jedes Mal neu.
        """
        with self._lock:
            kanal = next((k for k in self._channels
                          if k.key == name.strip().lower()), None)
            if kanal is None:
                return False
            if kanal.umleiten == noetig and kanal.umleiten_befund == befund:
                return False
            kanal.umleiten = noetig
            kanal.umleiten_befund = befund
        log.info("%s: Umleiter %s - %s", name,
                 "an" if noetig else "aus", befund or "ohne Befund")
        return self.save()

    def mark_entflechten(self, name: str, verwoben: bool,
                         befund: str = "") -> bool:
        """Das Messergebnis am Sender vermerken.

        Auch ein negatives Ergebnis wird geschrieben: "gemessen und
        sauber" ist etwas anderes als "nie gemessen", und nur so laesst
        sich spaeter unterscheiden, ob eine Messung noch aussteht.

        DAS KENNZEICHEN IST HAFTEND. Einmal verwoben gemessen, bleibt es
        gesetzt, auch wenn die naechste Messung sauber ausfaellt. Der
        Grund steht in entflechter.kamm_messen: gemessen werden sechs
        Sekunden, und ein Sender zeigt abwechselnd Film (progressiv) und
        Studio oder Werbung (verwoben). Am 09.12.2026 fielen zwei
        Messungen derselben drei Sender im Abstand von zwei Stunden
        gegenteilig aus. Ein sauberes Ergebnis beweist also nichts -
        es heisst nur "gerade nicht".

        Dass das Kennzeichen haftet, kostet den FILTER nichts: er
        entflechtet nur die Bilder, die er selbst als verwoben misst,
        und laesst progressive unangetastet. Die Umwandlung als Ganzes
        kostet trotzdem - das Bild wird neu kodiert, ob entflochten
        wird oder nicht. Auf zwei Kernen ist das der Unterschied
        zwischen Bild und "liefert kein Bild".

        DIE WAHL DES BETREIBERS GEHT VOR. Steht entflechten_wahl auf
        "nie", wird der Befund weiter aufgeschrieben - das Kennzeichen
        aber nicht gesetzt. Die Messung bleibt eine Messung; die
        Entscheidung gehoert dem Menschen davor.
        """
        with self._lock:
            kanal = next((k for k in self._channels
                          if k.key == name.strip().lower()), None)
            if kanal is None:
                return False
            je = kanal.kamm_je_verwoben or verwoben
            neu_wert = kanal._soll_entflechten(je)
            if (kanal.entflechten == neu_wert
                    and kanal.kamm_befund == befund
                    and kanal.kamm_je_verwoben == je):
                return False
            kanal.kamm_je_verwoben = je
            kanal.entflechten = neu_wert
            kanal.kamm_befund = befund
        log.info("%s: %s - %s", name,
                 "verwoben, wird entflochten" if neu_wert else "sauber",
                 befund or "ohne Befund")
        return self.save()

    @staticmethod
    def _kamm_geschichte_nachtragen(kanal: Channel) -> None:
        """Alten Eintraegen ihre Messgeschichte zurueckgeben.

        Das Feld kamm_je_verwoben kam am 12.12.2026 dazu. Daten, die
        vorher geschrieben wurden, kennen es nicht - es stand also auf
        False, obwohl der Sender nachweislich verwoben gemessen worden
        war.

        Was daraus geworden waere: Beim naechsten sauberen Messergebnis
        haette entflechten() den Wert aus der leeren Geschichte
        hergeleitet und das Kennzeichen still geloescht. Acht Sender
        haetten ihre Entflechtung verloren, ohne dass jemand etwas
        getan hat - und bei verwobenem Material waeren die Kaemme
        zurueckgekommen.

        Der Beweis liegt im Befundtext, den die Messung immer
        mitschreibt: "N von M Bildern verwoben".

        MIT DERSELBEN SCHWELLE WIE DIE MESSUNG. Beim ersten Versuch
        genuegte mir N groesser Null - und das war falsch: "Welt" hat
        4 von 151 verwobenen Bildern und wurde absichtlich NICHT
        gekennzeichnet, weil die Messung erst ueber 50 Prozent
        zuschlaegt. Mein Nachtrag haette dort einen Entflechter
        angeworfen, den die Messung verweigert hatte - auf einer Box,
        die keinen Kern frei hat.

        Die Schwelle wird deshalb nicht abgeschrieben, sondern von
        dort geholt, wo sie definiert ist.
        """
        if kanal.kamm_je_verwoben or not kanal.kamm_befund:
            return
        from .entflechter import KAMM_ANTEIL
        treffer = re.match(r"\s*(\d+)\s+von\s+(\d+)", kanal.kamm_befund)
        if treffer:
            verwoben, gesamt = (int(x) for x in treffer.groups())
            if gesamt and verwoben / gesamt > KAMM_ANTEIL:
                kanal.kamm_je_verwoben = True
        elif kanal.entflechten:
            # Kennzeichen gesetzt, aber der Befund nicht lesbar: dann
            # lieber die Entflechtung behalten als sie zu verlieren.
            kanal.kamm_je_verwoben = True

    def mark_entflechten_wahl(self, name: str, wahl: str) -> bool:
        """Entflechten fuer einen Sender abschalten, erzwingen oder
        der Messung ueberlassen.

        Beim Abschalten fliegt das Kennzeichen gleich mit - sonst
        liefe der Entflechter weiter, bis die naechste Messung kommt.
        """
        if wahl not in (Channel.WAHL_AUTO, Channel.WAHL_NIE,
                        Channel.WAHL_IMMER):
            return False
        with self._lock:
            kanal = next((k for k in self._channels
                          if k.key == name.strip().lower()), None)
            if kanal is None:
                return False
            if kanal.entflechten_wahl == wahl:
                return False
            kanal.entflechten_wahl = wahl
            # Aus Wahl und Messgeschichte folgt das Kennzeichen - immer
            # neu berechnet, nie weitergeschleppt. Zurueck auf "auto"
            # heisst damit wirklich zurueck zur Messung.
            kanal.entflechten = kanal._soll_entflechten(
                kanal.kamm_je_verwoben)
        log.info("%s: Entflechten steht jetzt auf %s", name, wahl)
        return self.save()

    def reorder(self, namen: list[str]) -> bool:
        """Neue Reihenfolge anhand einer Namensliste setzen."""
        rang = {n.strip().lower(): i for i, n in enumerate(namen)}
        with self._lock:
            for kanal in self._channels:
                if kanal.key in rang:
                    kanal.order = rang[kanal.key]
        return self.save()

    def add(self, name: str, url: str, group: str = "Weitere",
            privat: bool = False) -> bool:
        """Einzelnen Sender ergaenzen."""
        if not name or not url or self.find(name) is not None:
            return False
        with self._lock:
            order = max((k.order for k in self._channels), default=0) + 1
            self._channels.append(Channel(name=name.strip(), url=url.strip(),
                                          group=group.strip() or "Weitere",
                                          privat=privat, order=order))
        self.save()
        return True

    def remove(self, name: str) -> bool:
        kanal = self.find(name)
        if kanal is None:
            return False
        with self._lock:
            self._channels = [k for k in self._channels if k is not kanal]
        self.save()
        return True

    #: Wie viele Sicherungen je Liste aufbewahrt werden.
    SICHERUNGEN = 10

    def sichern(self, anlass: str) -> list[Path]:
        """Beide Listen kopieren, BEVOR etwas Grosses mit ihnen passiert.

        Am 30.11.2026 hat ein Prueflauf ueber eine ueberlastete Leitung
        die Senderliste zerlegt: 172 statt 11 Sender galten danach als
        tot, die Anzeige fiel von 157 auf 26 Zeilen. Zum Zurueckholen
        gab es nichts - die neueste Sicherung stammte vom 24.10.2026.
        Gerettet wurde die Liste von Hand, Urteil fuer Urteil.

        Eine Kopie vorher kostet wenige Millisekunden und haette diesen
        Abend erspart. Gesichert wird deshalb vor jedem Prueflauf, vor
        jedem Einlesen und vor jedem Raeumen.

        MITGESICHERT WIRD DIE PRIVATE LISTE, und die ist der wichtigere
        Teil: channels.json laesst sich aus der mitgelieferten Fassung
        neu erzeugen, privat.json nicht - dort stecken die Favoriten und
        die Arbeit mehrerer Abende.

        Zurueckgeholt wird von Hand: Server anhalten, die gewuenschte
        Sicherung ueber channels.json beziehungsweise privat.json
        kopieren, Server starten. Einen Knopf dafuer gibt es noch nicht.

        Gibt die angelegten Dateien zurueck.
        """
        stempel = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        marke = "".join(z if z.isalnum() else "-" for z in anlass).strip("-")
        gemacht: list[Path] = []
        for quelle in (self._path, self._privat_zustand):
            if not quelle.exists():
                continue
            ziel = quelle.with_name("%s.backup-%s-%s.json"
                                    % (quelle.stem, marke or "ohne", stempel))
            try:
                ziel.write_bytes(quelle.read_bytes())
                gemacht.append(ziel)
            except OSError as exc:
                # Kein Abbruch: eine misslungene Sicherung darf den
                # eigentlichen Vorgang nicht verhindern. Gemeldet wird sie,
                # damit niemand sich in falscher Sicherheit wiegt.
                log.warning("Sicherung von %s misslang: %s", quelle.name, exc)
                continue
            self._sicherungen_stutzen(quelle)
        if gemacht:
            log.info("Gesichert vor %s: %s", anlass,
                     ", ".join(z.name for z in gemacht))
        return gemacht

    def _sicherungen_stutzen(self, quelle: Path) -> None:
        """Nur die juengsten SICHERUNGEN aufbewahren.

        Ohne das waechst der Ordner mit jedem Prueflauf, und auf einer
        Box mit kleiner Platte faellt das irgendwann auf - aber erst,
        wenn nichts mehr geht.
        """
        alle = sorted(quelle.parent.glob("%s.backup-*.json" % quelle.stem),
                      key=lambda z: z.name)
        for zuviel in alle[:-self.SICHERUNGEN]:
            try:
                zuviel.unlink()
            except OSError:                            # pragma: no cover
                pass

    def privat_leeren(self) -> int:
        """Alle privaten Sender entfernen. Gibt die Anzahl zurueck.

        Gebraucht beim Einlesen vom Datentraeger, wenn der Anwender
        "ersetzen" statt "ergaenzen" waehlt.

        Warum das ueberhaupt noetig ist: Beim Laden gewinnt privat.json
        gegen privat.m3u, und gleichnamige Eintraege werden uebersprungen
        (siehe _privat_laden). Wer eine neue Liste einspielt, ohne die
        alte zu raeumen, sieht deshalb keine Aenderung - die alten
        Eintraege verdraengen die neuen. Am 07.12.2026 stand genau diese
        Falle im Raum: 16 tote Adressen in privat.json haetten jede
        frische Liste blockiert.

        Nur privat.json wird geleert. Die Datei privat.m3u ist Eingang
        und wird von PluggyTV grundsaetzlich nicht geschrieben - wer sie
        liegen laesst, bekommt ihren Inhalt beim naechsten Start wieder.
        """
        self.sichern("privatliste-leeren")
        with self._lock:
            vorher = len(self._channels)
            self._channels = [k for k in self._channels if not k.privat]
            weg = vorher - len(self._channels)
        if weg:
            self.save()
            log.info("%d private Sender entfernt", weg)
        return weg

    # --- Prueflauf -----------------------------------------------------------

    def scan_status(self) -> dict:
        return {
            "running": self._scan_running,
            "done": self._scan_done,
            "total": self._scan_total,
        }

    def _leitung_pruefen(self, kanaele: list[Channel]) -> str:
        """Taugt die Leitung fuer ein Urteil? Leerer Text heisst ja.

        Der Anwender hat es am 07.12.2026 auf den Punkt gebracht:
        "vielleicht sollte pluggyTV tatsaechlich die Leitung erst messen
        bevor es behauptet 'leitung schwach'".

        Geprueft werden bis zu PILOT_ANZAHL Sender, die beim letzten Mal
        liefen - einzeln und nacheinander, damit der Pilot die Leitung
        misst statt sie zu belasten. Als Bezugsgroesse dienen bewusst die
        eigenen Sender und keine fremde Adresse: "Antworten die, die
        zuletzt liefen, noch?" haengt von niemandem ab.

        Gibt es zu wenige solche Sender - ein frisch eingerichtetes
        Geraet -, wird nicht abgelehnt: dann gibt es nichts zu
        vergleichen, und ein erster Prueflauf soll moeglich sein.
        """
        # Jeder Lauf misst selbst. Einen Wert von gestern zu benutzen
        # hiesse, mit der Leitung von gestern zu rechnen - und genau das
        # soll die Stufenwahl ja vermeiden.
        self._pilotzeit = None

        bekannt = [k for k in kanaele
                   if k.status == STATUS_OK and k.url.startswith("http")]
        if len(bekannt) < PILOT_MINDESTENS:
            return ""

        # Gleichmaessig verteilt, nicht die ersten fuenf: sonst
        # entscheidet immer dieselbe Handvoll, und liegt die zufaellig
        # bei einem ausgefallenen Anbieter, findet nie wieder ein
        # Prueflauf statt.
        schritt = max(1, len(bekannt) // PILOT_ANZAHL)
        proben = bekannt[::schritt][:PILOT_ANZAHL]

        erreicht = 0
        zeiten: list[float] = []
        for kanal in proben:
            angefangen = time.perf_counter()
            try:
                status = _probe(kanal.url)[0]
            except Exception:                      # pragma: no cover
                continue
            gebraucht = time.perf_counter() - angefangen
            if status == STATUS_OK:
                erreicht += 1
                # Nur gelungene Abfragen zaehlen. Ein Fehlschlag laeuft
                # in den Zeitablauf und saehe aus wie eine sehr zaehe
                # Leitung, obwohl er ueber die Leitung nichts aussagt.
                zeiten.append(gebraucht)

        if zeiten:
            zeiten.sort()
            # Der Mittelwert, nicht der Durchschnitt: ein einzelner
            # Ausreisser nach oben soll die Breite nicht bestimmen.
            self._pilotzeit = zeiten[len(zeiten) // 2]

        if erreicht >= PILOT_MINDESTENS:
            return ""
        return ("Leitung zu schlecht fuer ein Urteil - nur %d von %d "
                "bekannten Sendern antworten. Es wurde nichts geaendert."
                % (erreicht, len(proben)))

    def breite(self) -> tuple[int, str]:
        """Wieviele Faeden vertraegt die Leitung gerade? Mit Begruendung.

        Entschieden wird an der Zeit, die der Pilot je Sender gebraucht
        hat - siehe LEITUNGSSTUFEN. Es gibt hier nichts einzustellen:
        wer das Kabel wechselt, bekommt beim naechsten Lauf von selbst
        die passende Breite.
        """
        if self._pilotzeit is None:
            return BREITE_UNBEKANNT, "Leitung ungemessen"
        for grenze, faeden in LEITUNGSSTUFEN:
            if self._pilotzeit < grenze:
                return faeden, "%.2f s je Sender" % self._pilotzeit
        return 1, "%.2f s je Sender" % self._pilotzeit

    def scan(self, on_progress=None, only_unknown: bool = False) -> dict:
        """Alle Sender pruefen.

        on_progress: wird nach jedem geprueften Sender gerufen, damit die
        Oberflaeche mitlaufen kann.
        """
        if self._scan_running:
            return {"error": "Prueflauf laeuft bereits"}

        # Nur Sender mit einer Netzadresse.
        #
        # Antennen- und Kabelsender tragen "/dvb/..." - darauf laesst
        # sich keine Anfrage stellen, _probe scheitert mit ValueError,
        # und das steht in TRANSPORTFEHLER. Am 10.12.2026 kostete das
        # doppelt:
        #
        #   69 Sender scheiterten am Transport, davon 49 Antennensender
        #   die Nachfrage ist auf 25 gedeckelt - fuer die anderen 44
        #   blieb nichts uebrig
        #
        # Acht private Sender standen danach zu Unrecht auf "tot", obwohl
        # sie gemessen mit HTTP 200 antworteten. Und schlimmer: die 49
        # verloren ihren Vermerk OHNE_TUNER, an dem dvb_einblenden() sie
        # wiedererkennt. Ein spaeter angesteckter Tuner haette sie nicht
        # zurueckgebracht.
        #
        # Ein Urteil, das ohne Messung feststeht, ist keines. Also wird
        # gar nicht erst gefragt.
        ohne_netz = [k for k in self.channels
                     if not k.url.lower().startswith(("http://", "https://"))]
        if ohne_netz:
            log.info("%d Sender ohne Netzadresse werden uebersprungen "
                     "(Antenne/Kabel)", len(ohne_netz))

        kanaele = [k for k in self.channels
                   if k.url.lower().startswith(("http://", "https://"))
                   and (not only_unknown or k.status == STATUS_UNKNOWN)]
        if not kanaele:
            return {"ok": 0, "dead": 0, "duration": 0.0}

        # Dem Piloten ALLE Netzsender geben, nicht nur die zu pruefenden.
        #
        # Er sucht sich daraus die aus, die zuletzt liefen - und bei
        # "nur unbekannte" gibt es unter den zu pruefenden per
        # Definition keinen einzigen. Dann haette er nichts zu messen,
        # die Leitung gaelte als ungemessen, und gerade der kleine Lauf
        # bekaeme die vorsichtige Vorgabe statt der passenden Breite.
        netzsender = [k for k in self.channels
                      if k.url.lower().startswith(("http://", "https://"))]
        lage = self._leitung_pruefen(netzsender)
        if lage:
            log.warning("Prueflauf abgelehnt: %s", lage)
            return {"error": lage, "leitung": True}

        self._scan_running = True
        self._scan_done = 0
        self._scan_total = len(kanaele)
        begonnen = time.perf_counter()

        faeden, warum = self.breite()
        log.info("Prueflauf mit %d Faeden (%s)", faeden, warum)

        ergebnisse: list[tuple] = []
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=faeden) as pool:
                laeufe = {pool.submit(_probe, k.url, k.resolve_first): k
                          for k in kanaele}
                for lauf in concurrent.futures.as_completed(laeufe):
                    kanal = laeufe[lauf]
                    try:
                        status, resolution, latenz, fehler, direkt = lauf.result()
                    except Exception as exc:      # pragma: no cover
                        status, resolution, latenz, fehler, direkt = (
                            STATUS_DEAD, "", 0, str(exc), False)

                    # Der Vermerk faellt, wenn die Master-Playlist von sich
                    # aus antwortet.
                    #
                    # Gesetzt wird er, sobald der Umweg einmal noetig war -
                    # und bisher nie wieder aufgehoben. Am 07.12.2026 reichte
                    # ein neun Sekunden langer DNS-Aussetzer, um ZDF dauerhaft
                    # auf den langsameren Weg zu schicken. Gemessen am selben
                    # Tag: sechs von sechzehn Vermerken waren unnoetig, die
                    # Master-Playlist antwortete dreimal von drei.
                    #
                    # Eine Messung setzt ihn, eine Messung hebt ihn auf.
                    #
                    # Angewandt wird beides erst unten, wenn feststeht,
                    # dass das Ergebnis ueberhaupt taugt. Sonst faellt
                    # der Vermerk wegen einer schlechten Leitung - und
                    # ein Sender, der den Umweg wirklich braucht, waere
                    # danach dauerhaft langsam.
                    ergebnisse.append((kanal, status, resolution,
                                       int(latenz), fehler, direkt))

                    self._scan_done += 1
                    if on_progress is not None:
                        try:
                            on_progress(kanal, self._scan_done, self._scan_total)
                        except Exception:
                            pass
        except BaseException:
            # Nur bei einem Abbruch hier zuruecksetzen. Im Normalfall
            # bleibt der Merker stehen, bis wirklich geschrieben ist -
            # siehe unten.
            self._scan_running = False
            raise

        # ACHTUNG, DER MERKER STEHT NOCH AUF "LAEUFT".
        #
        # Er wurde frueher gleich hier zurueckgesetzt, und die Oberflaeche
        # meldete "fertig", waehrend noch achtzig Sekunden Arbeit kamen:
        # die Einzelnachfrage, die Sicherung und das Schreiben. Am
        # 10.12.2026 habe ich deshalb das Ergebnis eines Laufs gesucht,
        # den ich fuer beendet hielt - es gab ihn noch gar nicht.

        # --- Taugt das Ergebnis? -----------------------------------------
        #
        # Der Pilot kann gut ausgegangen sein und die Leitung danach
        # einbrechen - oder unter der Last des Laufs selbst. Scheitert
        # ein unplausibler Anteil am TRANSPORT, wird nichts geschrieben.
        gescheitert = [k for k, st, _r, _l, f, _d in ergebnisse
                       if st != STATUS_OK
                       and any(t in (f or "") for t in TRANSPORTFEHLER)]
        if ergebnisse and len(gescheitert) / len(ergebnisse) >= TRANSPORT_SCHWELLE:
            # Viele Transportfehler auf einmal. Zwei Ursachen sehen hier
            # gleich aus, und sie verlangen das Gegenteil voneinander:
            #
            #   die Leitung taugt gerade nichts  -> nichts schreiben
            #   ein Anbieter ist wirklich weg    -> unbedingt schreiben
            #
            # Unterschieden wird durch Nachfragen: einzeln, nacheinander,
            # ohne die Parallellast des Laufs. Wer dann antwortet, war nie
            # tot - wer weiter schweigt, ist es.
            schritt = max(1, len(gescheitert) // NACHPROBE_ANZAHL)
            proben = gescheitert[::schritt][:NACHPROBE_ANZAHL]
            lebt = 0
            for kanal in proben:
                try:
                    if _probe(kanal.url)[0] == STATUS_OK:
                        lebt += 1
                except Exception:                  # pragma: no cover
                    pass

            if proben and lebt * 2 >= len(proben):
                meldung = ("Leitung brach waehrend des Prueflaufs ein - %d "
                           "von %d Sendern scheiterten am Transport, aber "
                           "%d von %d antworten einzeln befragt. Es wurde "
                           "nichts geaendert."
                           % (len(gescheitert), len(ergebnisse), lebt,
                              len(proben)))
                log.warning("%s", meldung)
                self._scan_running = False
                return {"error": meldung, "leitung": True,
                        "duration": round(time.perf_counter() - begonnen, 1)}

            log.info("%d Sender am Transport gescheitert, und auch einzeln "
                     "befragt antwortet keiner - das Urteil wird "
                     "geschrieben", len(gescheitert))

        # --- Jeden einzelnen Transportfehler nachfragen -------------------
        #
        # Die Schwelle oben fragt, ob der GANZE Lauf zu gebrauchen ist.
        # Sie faengt nicht, was am 08.12.2026 an der Box gemessen wurde:
        # dieselben 144 Adressen, vier mal, nur die Breite geaendert.
        #
        #      1 gleichzeitig   129 erreichbar,  7 stumm   67 s
        #      4 gleichzeitig   128 erreichbar,  8 stumm   51 s
        #      8 gleichzeitig   128 erreichbar,  9 stumm   39 s
        #     12 gleichzeitig   126 erreichbar, 10 stumm   38 s
        #
        # Die Leitung war die ganze Zeit gut (0,4 s zu ard.de, vor und
        # nach jedem Lauf). Welche Sender ausfielen, wechselte von Lauf
        # zu Lauf - einmal kleine Regionalsender, einmal NDR und RBB.
        # Die Namen vorher einzeln aufzuloesen aenderte nichts, es ist
        # also nicht die Namensaufloesung, sondern die Parallelitaet
        # selbst. Bei JEDER Breite stumm blieben nur sieben, sechs davon
        # auf einem einzigen Host.
        #
        # Zehn von 144 sind sieben Prozent - die Schwelle greift erst bei
        # fuenfzig. Drei falsche Todesurteile pro Lauf wurden also
        # geschrieben, und zwar jedes Mal an anderen Sendern.
        #
        # Weniger Parallelitaet ist nicht die Antwort: serienweise kostet
        # 29 s mehr und bringt nur drei Sender. Nachfragen kostet fast
        # nichts, denn gefragt wird nur, wer gescheitert ist.
        nachzufragen = [i for i, (_k, st, _r, _l, f, _d) in enumerate(ergebnisse)
                        if st != STATUS_OK
                        and any(x in (f or "") for x in TRANSPORTFEHLER)]
        gerettet: list[str] = []
        for i in nachzufragen[:NACHFRAGE_HOECHSTENS]:
            kanal = ergebnisse[i][0]
            try:
                status, aufl, latenz, fehler, direkt = _probe(kanal.url,
                                                              kanal.resolve_first)
            except Exception:                      # pragma: no cover
                continue
            if status == STATUS_OK:
                ergebnisse[i] = (kanal, status, aufl, int(latenz), fehler,
                                 direkt)
                gerettet.append(kanal.name)
        if nachzufragen:
            log.info("%d Sender scheiterten am Transport, einzeln befragt "
                     "antworten %d: %s", len(nachzufragen), len(gerettet),
                     ", ".join(gerettet) or "keiner")

        # Jetzt steht fest, dass geschrieben wird - also vorher sichern.
        #
        # Nicht am Anfang des Laufs: ein verworfener Lauf aendert nichts
        # und braucht keine Kopie. Hier dagegen aendert sich gleich jedes
        # Urteil, und genau an dieser Stelle ging am 30.11.2026 die
        # Senderliste verloren.
        self.sichern("prueflauf")

        for kanal, status, resolution, latenz, fehler, direkt in ergebnisse:
            if direkt and kanal.resolve_first:
                kanal.resolve_first = False
                log.info("%s braucht den Umweg nicht mehr", kanal.name)
            kanal.status = status
            kanal.resolution = resolution
            kanal.latency_ms = latenz
            kanal.error = fehler
            kanal.checked = datetime.now().isoformat(timespec="seconds")
        self.save()
        # Erst jetzt ist der Lauf wirklich vorbei: gemessen, nachgefragt,
        # gesichert und geschrieben.
        self._scan_running = False

        dauer = time.perf_counter() - begonnen
        lebendig = sum(1 for k in kanaele if k.status == STATUS_OK)
        log.info("Prueflauf: %d von %d erreichbar in %.1fs",
                 lebendig, len(kanaele), dauer)

        return {
            "ok": lebendig,
            "dead": len(kanaele) - lebendig,
            "total": len(kanaele),
            "duration": round(dauer, 1),
            # Damit im Nachhinein nachlesbar ist, womit gemessen wurde.
            # Ohne diese beiden Zahlen laesst sich ein Ergebnis von
            # gestern nicht mit einem von heute vergleichen.
            "workers": faeden,
            "line": warum,
        }

    # --- Import --------------------------------------------------------------

    def import_m3u(self, text: str, default_group: str = "Importiert",
                   source_url: str = "", single_name: str = "",
                   privat: bool = False, aktualisieren: bool = False) -> dict:
        """M3U-Playlist einlesen und mit der eigenen Liste zusammenfuehren.

        Sender, die es dem Namen nach schon gibt, werden uebersprungen - die
        eigene Einstellung soll nicht ueberschrieben werden.

        MIT ``aktualisieren`` wird aus dem Ueberspringen ein Erneuern: steht
        der Name schon in DERSELBEN Liste, bekommt der vorhandene Eintrag
        die neue Adresse, und alles andere an ihm bleibt stehen. Genau das
        fehlte bis zum 08.12.2026. Am echten Stand der Box gemessen, mit
        einer frisch erzeugten Liste derselben 18 Sender:

            "Ergaenzen"   17 uebersprungen, 1 neu  - keine Adresse erneuert
            "Ersetzen"    17 weg, 17 neu           - 14 Favoriten verloren

        Der eine Weg tat nichts, der andere zu viel. Wer eine erneuerte
        Liste einlegt, will keines von beidem.

        Steht der Name nur in der ANDEREN Liste, bleibt es beim
        Ueberspringen - eine eingelegte Datei soll den offiziellen
        Eintrag nicht verdraengen -, aber es wird als ``foreign``
        getrennt gezaehlt, damit die Oberflaeche den Grund nennen kann.

        Geraten wird nichts: verglichen wird der Name, nicht die
        Aehnlichkeit. "Welt der Wunder" und "Welt der Wunder TV" sind
        zwei Eintraege und werden zu zweien. Eine Aehnlichkeitssuche hat
        hier schon einmal "MDR Sachsen" einem Teleshopping-Sender
        zugeordnet (siehe Channel.tvg_id); dagegen ist eine Zeile zuviel
        in der Liste das kleinere Uebel, und ``added_names`` nennt sie.

        Ist der Inhalt gar keine Senderliste, sondern die Adresse eines
        einzelnen Streams, wird er als einzelner Sender aufgenommen.
        """
        neu = parse_m3u(text, default_group)

        if not neu and source_url and looks_like_stream(text):
            name = (single_name or "").strip() or name_from_url(source_url)
            if self.find(name) is not None:
                return {"added": 0, "skipped": 1, "found": 1, "single": True,
                        "name": name,
                        "message": f"{name} steht bereits in der Liste"}
            self.add(name, source_url, default_group, privat=privat)
            return {"added": 1, "skipped": 0, "found": 1, "single": True,
                    "name": name,
                    "message": f"{name} als einzelner Sender aufgenommen"}

        if neu:
            self.sichern("einlesen")

        hinzu, uebersprungen, erneuert, gleich, fremd = 0, 0, 0, 0, 0
        neue_namen: list[str] = []
        erneuerte: list[str] = []

        gesperrt = 0
        for name, url, gruppe, kennung in neu:
            eigener = self._finde_in(name, privat) if aktualisieren else None
            if eigener is not None:
                if eigener.url.strip() == url.strip():
                    gleich += 1
                else:
                    with self._lock:
                        self._adresse_tauschen(eigener, url, kennung)
                    erneuert += 1
                    erneuerte.append(eigener.name)
                continue
            if self.find(name) is not None:
                uebersprungen += 1
                if aktualisieren:
                    # Nicht in der eigenen Liste, aber es gibt ihn: der
                    # Name steht in der anderen. Nicht anfassen.
                    fremd += 1
                continue
            grund = host_fragwuerdig(url)
            if grund:
                # Aufnehmen, aber vermerken. Nicht heimlich wegwerfen.
                log.info("Fragwuerdige Quelle bei %s (%s) - trotzdem uebernommen",
                         name, grund)
                gesperrt += 1
            with self._lock:
                order = max((k.order for k in self._channels), default=0) + 1
                self._channels.append(Channel(name=name, url=url, group=gruppe,
                                              tvg_id=kennung, order=order,
                                              privat=privat))
            hinzu += 1
            neue_namen.append(name)

        if hinzu or erneuert:
            self.save()
        log.info("M3U-Import: %d neu, %d Adressen erneuert, %d unveraendert, "
                 "%d bereits vorhanden (davon %d in der anderen Liste), "
                 "%d aus fragwuerdiger Quelle",
                 hinzu, erneuert, gleich, uebersprungen, fremd, gesperrt)
        return {"added": hinzu, "skipped": uebersprungen + gleich,
                "found": len(neu), "questionable": gesperrt,
                "updated": erneuert, "unchanged": gleich, "foreign": fremd,
                "added_names": neue_namen, "updated_names": erneuerte,
                "names": [n for n, _u, _g, _k in neu]}

    #: Der Vermerk, mit dem ein ohne Tuner ausgeblendeter Sender
    #: gekennzeichnet wird. Nur was ihn traegt, wird spaeter wieder
    #: eingeblendet - was der Anwender selbst ausgeblendet hat, bleibt
    #: ausgeblendet.
    OHNE_TUNER = "kein Empfangsteil angeschlossen"

    def dvb_ausblenden(self) -> int:
        """Antennen- und Kabelsender ausblenden, solange kein Tuner da ist.

        AUSBLENDEN, NICHT LOESCHEN. Fuer den Anwender sieht beides gleich
        aus - die Sender sind aus der Liste weg -, aber beim Wiederanstecken
        des Tuners sind sie sofort zurueck, ohne neuen Suchlauf. Geloescht
        waeren sie endgueltig fort, und ein Suchlauf dauert Minuten.

        Zurueckgegeben wird, wie viele neu ausgeblendet wurden.
        """
        anzahl = 0
        with self._lock:
            for kanal in self._channels:
                if not kanal.url.startswith("/dvb/") or kanal.hidden:
                    continue
                kanal.hidden = True
                kanal.error = self.OHNE_TUNER
                anzahl += 1
        if anzahl:
            self.save()
            log.info("%d Antennen-/Kabelsender ausgeblendet: %s",
                     anzahl, self.OHNE_TUNER)
        return anzahl

    def dvb_einblenden(self) -> int:
        """Zuruecknehmen, was wegen des fehlenden Tuners ausgeblendet wurde.

        Nur das: ein Sender, den der Anwender selbst ausgeblendet hat,
        bleibt es. Darum der Vermerk in OHNE_TUNER - ohne ihn wuesste
        niemand, wessen Entscheidung das war.
        """
        anzahl = 0
        with self._lock:
            for kanal in self._channels:
                if kanal.hidden and kanal.error == self.OHNE_TUNER:
                    kanal.hidden = False
                    kanal.error = ""
                    anzahl += 1
        if anzahl:
            self.save()
            log.info("%d Antennen-/Kabelsender wieder eingeblendet", anzahl)
        return anzahl

    def dvb_uebernehmen(self, gefunden: list[dict]) -> int:
        """Gefundene Antennen- oder Kabelsender in die Liste aufnehmen.

        Zurueckgegeben wird, wie viele Eintraege neu dazukamen oder
        aktualisiert wurden.

        Zwei Faelle werden unterschieden, und das ist der Grund, warum es
        diese Methode ueberhaupt gibt statt eines Aufrufs von add():

        Ein Sender, den es dem Namen nach schon gibt, wird normalerweise
        uebersprungen - so haelt es auch der M3U-Import, damit eigene
        Einstellungen nicht ueberschrieben werden. Bei einem fruehreren
        DVB-Eintrag waere das aber falsch: nach einem erneuten Suchlauf
        kann sich seine Kennung geaendert haben, etwa weil der Sender auf
        eine andere Frequenz gewandert ist. Dort wird die Adresse
        aufgefrischt, alles andere bleibt stehen.
        """
        neu_dazu = 0
        with self._lock:
            for eintrag in gefunden:
                name = (eintrag.get("name") or "").strip()
                url = eintrag.get("url") or ""
                if not name or not url:
                    continue

                vorhanden = next((k for k in self._channels
                                  if k.name.casefold() == name.casefold()), None)
                if vorhanden is not None:
                    if vorhanden.url.startswith("/dvb/") and vorhanden.url != url:
                        vorhanden.url = url
                        neu_dazu += 1
                    continue

                order = max((k.order for k in self._channels), default=0) + 1
                kanal = Channel(
                    name=name, url=url,
                    group=eintrag.get("group") or "Antenne",
                    tvg_id=eintrag.get("tvg_id") or "", order=order)
                # Der Suchlauf darf einen Eintrag von vornherein
                # ausblenden - Platzhalter ohne lesbaren Namen und
                # Doppelgaenger desselben Datenstroms. Ausgeblendet,
                # nicht weggelassen: wer nachsehen will, blendet tote
                # Sender ein und findet sie samt Begruendung.
                if eintrag.get("hidden"):
                    kanal.hidden = True
                    kanal.error = eintrag.get("error") or ""
                self._channels.append(kanal)
                neu_dazu += 1

        if neu_dazu:
            self.save()
        log.info("DVB-Suchlauf: %d von %d Sendern uebernommen",
                 neu_dazu, len(gefunden))
        return neu_dazu

    def import_from_url(self, url: str, default_group: str = "Importiert",
                        single_name: str = "") -> dict:
        """Playlist oder einzelnen Stream von einer Adresse laden."""
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as antwort:
                # Grenze ziehen: manche oeffentlichen Listen sind viele Megabyte
                # gross und wuerden den Speicher unnoetig fuellen.
                text = antwort.read(8 * 1024 * 1024).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            log.warning("Playlist nicht ladbar: %s", exc)
            hinweis = (" Bei 404 stimmt meist die Adresse nicht - Tippfehler, "
                       "oder der Dateiname am Ende weicht ab (oft index.m3u8 "
                       "oder master.m3u8)." if exc.code == 404 else "")
            return {"error": f"Server antwortet mit HTTP {exc.code}.{hinweis}"}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("Playlist nicht ladbar: %s", exc)
            return {"error": f"Nicht erreichbar: {exc}"}

        return self.import_m3u(text, default_group, source_url=url,
                               single_name=single_name)


# --- Hilfsfunktionen --------------------------------------------------------

def _probe(url: str,
           geduldig: bool = False) -> tuple[str, str, float, str, bool]:
    """Einen Sender pruefen - die Master-Playlist UND eine Variante dahinter.

    Gibt (Status, beste Aufloesung, Dauer in ms, Fehlertext, direkt)
    zurueck. "direkt" heisst: die Master-Playlist hat von sich aus
    geantwortet, der Umweg ueber die Spurliste war also nicht noetig.
    Daran hebt der Prueflauf den Vermerk resolve_first wieder auf -
    gesetzt wird er durch eine Messung, also soll er auch durch eine
    Messung fallen.

    Warum zwei Abfragen noetig sind: Eine Master-Playlist ist oft eine
    statische Datei und wird noch lange ausgeliefert, nachdem die eigentlichen
    Streams dahinter abgeschaltet wurden. Genau das war bei DW der Fall - der
    Master antwortete mit 200 und vollstaendiger Aufloesungsangabe, waehrend
    alle fuenf Varianten dahinter 404 lieferten. Der Sender galt damit als
    erreichbar und blieb im Abspieler trotzdem schwarz.

    Die zweite Abfrage verdoppelt die Dauer des Prueflaufs ungefaehr - von
    rund einer auf rund zwei Sekunden fuer 40 Sender. Das ist es wert.
    """
    from urllib.parse import urljoin

    def hole(ziel: str, groesse: int = 65536) -> str:
        req = urllib.request.Request(ziel, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=SCAN_TIMEOUT) as antwort:
            return antwort.read(groesse).decode("utf-8", "replace")

    begonnen = time.perf_counter()
    try:
        roh = hole(url)
    except urllib.error.HTTPError as exc:
        # Bei Sendern mit knappen Sitzungsplaetzen ist eine einzelne Absage
        # kein Urteil, sondern Pech. Genau so bekam labor14 sein "HTTP 403"
        # und blieb durchgestrichen stehen, obwohl er lief.
        if geduldig and exc.code in LOHNT_WARTEN:
            ziel, _n, _f, master = resolve_stream(url, frist=12.0)
            if ziel:
                try:
                    medien = hole(ziel, 8192)
                except Exception:
                    medien = ""
                if "#EXTINF" in medien:
                    return (STATUS_OK, best_resolution(master),
                            (time.perf_counter() - begonnen) * 1000, "", False)
            return (STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000,
                    "Sitzungsplaetze belegt", False)
        return STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000, f"HTTP {exc.code}", False
    except urllib.error.URLError as exc:
        return STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000, f"{exc.reason}", False
    except Exception as exc:
        return STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000, type(exc).__name__, False

    if not roh.lstrip().startswith("#EXTM3U"):
        return (STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000,
                "Keine gueltige Playlist", False)

    aufloesung = best_resolution(roh)
    zeilen = roh.splitlines()

    # Erste Variante heraussuchen. Gibt es keine, ist das hier schon eine
    # Spurliste - dann war die eine Abfrage aussagekraeftig genug.
    variante = None
    for i, zeile in enumerate(zeilen):
        if zeile.startswith("#EXT-X-STREAM-INF") and i + 1 < len(zeilen):
            variante = urljoin(url, zeilen[i + 1].strip())
            break

    if variante is None:
        return STATUS_OK, aufloesung, (time.perf_counter() - begonnen) * 1000, "", True

    try:
        medien = hole(variante, 8192)
    except urllib.error.HTTPError as exc:
        return (STATUS_DEAD, aufloesung, (time.perf_counter() - begonnen) * 1000,
                f"Stream fehlt (HTTP {exc.code})", True)
    except Exception as exc:
        return (STATUS_DEAD, aufloesung, (time.perf_counter() - begonnen) * 1000,
                f"Stream nicht abrufbar ({type(exc).__name__})", True)

    dauer = (time.perf_counter() - begonnen) * 1000
    if "#EXTINF" not in medien:
        return STATUS_DEAD, aufloesung, dauer, "Stream ohne Segmente", True

    if _steht_still(variante, medien):
        return (STATUS_DEAD, aufloesung, (time.perf_counter() - begonnen) * 1000,
                "Sender steht still - kein neues Segment", True)

    return STATUS_OK, aufloesung, dauer, "", True


#: Ab welchem Alter des juengsten Segments genauer hingesehen wird.
#:
#: Grosszuegig gegen ungenau gehende Uhren: zwei Minuten Abweichung
#: zwischen hier und dem Sender sind moeglich, zwei Stunden nicht.
STILLSTAND_ALTER = 120.0


def _juengstes_segment(playlist: str) -> float | None:
    """Wie alt ist das neueste Segment in Sekunden? None ohne Datumsangabe.

    Viele Sender schreiben zu jedem Segment ein EXT-X-PROGRAM-DATE-TIME.
    Das ist die billigste Auskunft ueberhaupt: ohne zweite Abfrage und ohne
    Warten steht da, wann zuletzt etwas gesendet wurde. Bei DELUXE DANCE
    stand dort "2026-08-25T23:06:44Z" - einundzwanzig Stunden alt.
    """
    zeiten = re.findall(r"EXT-X-PROGRAM-DATE-TIME:\s*(\S+)", playlist)
    if not zeiten:
        return None
    try:
        letzte = zeiten[-1].replace("Z", "+00:00")
        wann = datetime.fromisoformat(letzte)
    except ValueError:
        return None
    if wann.tzinfo is None:
        wann = wann.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - wann).total_seconds()


#: Grenzen fuer die Pause zwischen zwei Blicken auf dieselbe Spurliste.
#:
#: Gewartet wird nach der Segmentlaenge des Senders, nicht nach einer festen
#: Zahl. Der erste Entwurf wartete pauschal fuenf Sekunden - und meldete
#: prompt Dokusat als stehend, obwohl von dort eine Stunde zuvor aufgenommen
#: worden war. Dokusat schneidet in Sechs-Sekunden-Stuecke, Welt sogar in
#: elf; in fuenf Sekunden rueckt da nichts weiter. Ein Fehlalarm ist hier
#: besonders teuer: er streicht einen laufenden Sender aus der Liste.
STILLSTAND_MIN = 4.0
STILLSTAND_MAX = 14.0


def _kante(playlist: str) -> str:
    """Woran man erkennt, ob sich eine Spurliste bewegt hat.

    Nicht am ganzen Text, und schon gar nicht an seinem Anfang. WDR Ruhr
    liefert eine Liste mit 2975 Segmenten und 390000 Zeichen; neue Segmente
    kommen hinten dazu, waehrend MEDIA-SEQUENCE unveraendert stehenbleibt.
    Ein Vergleich der ersten achttausend Zeichen findet dort nie eine
    Aenderung - und erklaert einen kerngesunden Sender fuer tot. Genau das
    ist passiert, gleich drei oeffentlich-rechtlichen auf einmal.

    Aussagekraeftig sind zwei Dinge: die Sequenznummer und das letzte
    Segment. Aendert sich eines davon, sendet der Sender.
    """
    sequenz = re.search(r"MEDIA-SEQUENCE:\s*(\d+)", playlist)
    letztes = ""
    for zeile in playlist.splitlines():
        zeile = zeile.strip()
        if zeile and not zeile.startswith("#"):
            letztes = zeile
    return f"{sequenz.group(1) if sequenz else '?'}|{letztes}"


def _liste_ende(url: str) -> str:
    """Nur das Ende der Spurliste holen - dort steht, was sich bewegt.

    Mit einer Bereichsanfrage, wenn der Server sie beherrscht: statt 390000
    Zeichen wandern dann viertausend ueber die Leitung. Das ist kein
    Geiz, sondern Notwehr - der Prueflauf laeuft zwoelffach parallel, und
    zwoelf Mal ein halbes Megabyte verstopft genau die Leitung, deren Tempo
    er im selben Atemzug messen will. Genau daran sind die ersten Zahlen
    gescheitert: ARD kam im Prueflauf auf 3,3 und allein gemessen auf 8,8.

    Kann der Server keine Bereiche, liefert er die ganze Datei - dann ist
    es eben nicht billiger, aber immer noch richtig.
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Range": "bytes=-4000"})
    with urllib.request.urlopen(req, timeout=SCAN_TIMEOUT) as antwort:
        return antwort.read(500_000).decode("utf-8", "replace")


def _steht_still(url: str, playlist: str) -> bool:
    """Rueckt die Spurliste ueberhaupt weiter?

    Ein Sender kann tadellos antworten und trotzdem nicht senden. K-TV
    lieferte tagelang dieselbe Spurliste mit einem einzigen Segment:

        #EXT-X-TARGETDURATION:4
        #EXT-X-MEDIA-SEQUENCE:0
        #EXTINF:4.000000,
        vb3_000.ts

    Ohne ENDLIST behauptet sie, live zu sein - der Abspieler wartet also
    geduldig auf Nachschub, der nie kommt. Vier Sekunden Bild, dann steht
    es, und zwar tagelang an derselben Stelle.

    Der Prueflauf sah nur "#EXTINF ist da" und nannte den Sender in
    Ordnung. Das ist die unangenehmste Sorte Falschaussage: sie schickt
    einen zum Sender hin statt von ihm weg.

    Geprueft wird durch Hinsehen statt durch Raten: kurz warten, noch
    einmal holen, die Kante vergleichen. Eine Liste mit ENDLIST ist eine
    Aufzeichnung und darf stehen; alles andere muss sich bewegen.
    """
    if "#EXT-X-ENDLIST" in playlist:
        return False

    # Erst der billige Weg: sagt der Sender selbst, wann er zuletzt gesendet
    # hat? Dann braucht es weder Warten noch eine zweite Abfrage - und ein
    # gesunder Sender ist sofort durch.
    alter = _juengstes_segment(playlist)
    if alter is not None and alter < STILLSTAND_ALTER:
        return False

    # Die Pause richtet sich nach der Segmentlaenge des Senders.
    treffer = re.search(r"EXT-X-TARGETDURATION:\s*(\d+)", playlist)
    laenge = int(treffer.group(1)) if treffer else 6
    pause = min(STILLSTAND_MAX, max(STILLSTAND_MIN, laenge + 3))

    try:
        erste = _liste_ende(url)
        time.sleep(pause)
        zweite = _liste_ende(url)
    except Exception:
        return False          # im Zweifel kein Urteil

    if _kante(erste) != _kante(zweite):
        return False

    # Ein zweiter Blick, bevor jemand durchgestrichen wird.
    #
    # Die erste Fassung erklaerte nacheinander WDR Ruhr, SWR BW, MDR
    # Thueringen und die Deutsche Welle fuer tot - alle vier sendeten
    # tadellos. Zwei Abfragen koennen aus einem Zwischenspeicher kommen
    # oder in eine Stoerung fallen; einen Sender aus der Liste zu streichen
    # ist dafuer eine zu harte Folge. Wer wirklich steht, steht auch beim
    # dritten Hinsehen.
    try:
        time.sleep(pause)
        dritte = _liste_ende(url)
    except Exception:
        return False
    return _kante(zweite) == _kante(dritte)


#: Fehlertexte, die ueber die LEITUNG entstehen und nichts ueber den
#: Sender aussagen.
#:
#: Die Unterscheidung ist der Kern der Leitungspruefung: "HTTP 404" ist
#: ein Urteil ueber den Sender, "timed out" ist eines ueber den Weg
#: dorthin. Am 07.12.2026 schrieb ein Prueflauf ueber eine ueberlastete
#: Mobilfunkbruecke 156 von 193 Sendern auf tot - acht von acht
#: Stichproben antworteten danach mit HTTP 200.
TRANSPORTFEHLER = (
    "timed out", "URLError", "Network is unreachable", "ValueError",
    "Temporary failure in name", "Connection reset", "No route to host",
    "Nicht erreichbar",
)

#: Wie viele Sender der Pilotlauf vorab einzeln prueft.
#:
#: Einzeln, nicht parallel: Der Pilot soll die Leitung messen, nicht
#: belasten. Fuenf genuegen - bei einer gesunden Leitung dauert das rund
#: zwei Sekunden.
PILOT_ANZAHL = 5

#: Wie viele davon antworten muessen, damit ueberhaupt geprueft wird.
#:
#: Zwei von fuenf. Ein einzelner Ausfall ist normal - ein Sender kann
#: gerade weg sein. Vier von fuenf sind kein Zufall mehr.
PILOT_MINDESTENS = 2

#: Ab welchem Anteil an Transportfehlern genauer hingesehen wird.
#:
#: Nicht verworfen - hingesehen. Der Unterschied ist wichtig, und der
#: Anwender hat ihn am 07.12.2026 angemahnt: "bitte denk daran das
#: morgen sender nicht mehr erreichbar sein koennen weil der hoster zb.
#: den link geaendert hat oder der streamserver umgezogen oder offline
#: ist."
#:
#: Faellt ein Anbieter mit hundert Sendern aus, sind das hundert
#: Transportfehler - und die gehoeren geschrieben. Eine Schwelle allein
#: koennte das nicht von einer schlechten Leitung unterscheiden.
TRANSPORT_SCHWELLE = 0.5

#: Wie viele der gescheiterten Sender danach einzeln nachgeprueft werden.
#:
#: Das ist die eigentliche Unterscheidung: Ein wirklich abgeschalteter
#: Server antwortet auch dann nicht, wenn man ihn in Ruhe und allein
#: fragt. Eine ueberlastete Leitung traegt, sobald die Parallellast weg
#: ist.
NACHPROBE_ANZAHL = 5

#: Wie viele am Transport gescheiterte Sender hoechstens einzeln
#: nachgefragt werden, bevor ein Urteil geschrieben wird.
#:
#: Gedeckelt, damit der Ausfall eines Anbieters mit hundert Sendern den
#: Lauf nicht anhaelt - bei so vielen greift ohnehin die Schwelle
#: darueber. Gemessen kostet eine Nachfrage unter einer halben Sekunde.
NACHFRAGE_HOECHSTENS = 25

#: Wieviel Gleichzeitigkeit vertraegt die Leitung? Antwortzeit -> Faeden.
#:
#: SCAN_WORKERS war bis zum 11.12.2026 eine feste Zahl, und eine feste
#: Zahl kann hier nicht stimmen. Zweimal dieselbe Messung, derselbe
#: Code, dieselbe Box - nur eine andere Leitung:
#:
#:     08.12. ueber DSL   12 Faeden  126 von 144 erreichbar
#:                         1 Faden   129 von 144
#:     10.12. ueber LTE   12 Faeden    6 von 24
#:                         4 Faeden   18 von 24
#:                         1 Faden    23 von 24
#:
#: Ueber DSL kostete die Gleichzeitigkeit drei Sender, ueber die
#: Funkstrecke siebzehn von vierundzwanzig. Dort scheiterte danach jeder
#: Prueflauf an der Schwelle, und zwar zu Recht - aber eben auch jedes
#: Mal.
#:
#: Entschieden wird deshalb nach der gemessenen Antwortzeit des Piloten,
#: bei JEDEM Lauf neu. Zieht der Anwender wieder ein DSL-Kabel, stellt
#: sich das von selbst um; es gibt nichts umzuschalten und nichts
#: nachzutragen.
#:
#: Die beiden Enden sind gemessen: 0,47 s je Sender ueber DSL (144 in
#: 67 s), 12,5 s ueber LTE (24 in 300 s). Die Stufe dazwischen ist
#: gesetzt und nicht gemessen - dafuer fehlt eine mittlere Leitung.
#: Sie ist bewusst vorsichtig: lieber ein langsamer Lauf, der ein
#: Ergebnis bringt, als ein schneller, den die Schwelle verwirft.
LEITUNGSSTUFEN = ((1.0, SCAN_WORKERS), (3.0, 4))

#: Breite, wenn der Pilot nichts messen konnte - ein frisches Geraet,
#: auf dem noch kein Sender als erreichbar bekannt ist. Dann ist
#: Vorsicht richtiger als Tempo: der erste Lauf eines Geraetes ist
#: genau der, dessen Ergebnis noch niemand pruefen kann.
BREITE_UNBEKANNT = 4

#: Einmal aufgeloeste Adressen: Master-Adresse -> (Spurliste, Zeitpunkt).
_aufgeloest: dict[str, tuple[str, float]] = {}
_aufloese_sperre = threading.Lock()

#: Wie lange eine gemerkte Adresse ohne Nachfrage gilt.
#:
#: Kurz, und das ist gemessen: eine ergatterte Chunkliste antwortete 15 von
#: 15 Mal, solange alle 3 Sekunden abgefragt wurde - nach 30 Sekunden Pause
#: dagegen mit 403. Die Sitzung lebt also nur, solange jemand sie benutzt.
#: Genau das tut der Abspieler ja auch; er holt die Spurliste im Takt der
#: Segmente. Der Zwischenspeicher hilft deshalb nur beim schnellen Hin- und
#: Herschalten, und laenger zu behaupten, die Adresse gelte noch, waere
#: schlicht falsch.
AUFLOESUNG_HALTBAR = 20.0

#: Fehlgeschlagene Aufloesungen: Master-Adresse -> (Fehlertext, Versuche, Zeit).
#:
#: Bisher wurde nur der Erfolg gemerkt. Ein Fehlschlag kostete jedes Mal den
#: vollen Lauf - und der darf bis zu 40 Sekunden dauern.
_gescheitert: dict[str, tuple[str, int, float]] = {}

#: Gerade laufende Aufloesungen: Master-Adresse -> Signal fuer die Wartenden.
_laeuft: dict[str, threading.Event] = {}

#: Wie lange ein Fehlschlag gemerkt wird.
#:
#: Am 07.12.2026 standen im Protokoll sechs Anfragen fuer Kabel Eins in
#: 14 Sekunden, drei davon in derselben Sekunde:
#:
#:     18:43:04  18:43:06  18:43:06  18:43:06  18:43:07  18:43:13
#:
#: Jede startete einen eigenen Lauf mit eigenem Budget, macht rund 30
#: Anlaeufe gegen eine Quelle, die ohnehin nicht konnte. Die Portalseite
#: trifft daran keine Schuld: sie fragt je Einschaltvorgang genau einmal
#: (umwegVersucht in tv.js). Wer schnell durchschaltet, loest aber mehrere
#: Vorgaenge aus, und deren Antworten verwirft erst die generation-Sperre -
#: die Anfragen sind da laengst unterwegs.
#:
#: Kuerzer als AUFLOESUNG_HALTBAR: ein Fehlschlag soll schneller vergessen
#: werden als ein Erfolg. Sonst wartet jemand, der den Stecker wieder
#: einsteckt, unnoetig lange auf sein Bild.
FEHLSCHLAG_HALTBAR = 15.0


def playable_url(url: str, frist: float = 40.0) -> tuple[str, int, str]:
    """Adresse liefern, die der Browser wirklich abspielen kann.

    Nimmt eine gemerkte Spurliste, wenn sie noch antwortet, und loest sonst
    neu auf. Die Frist ist bewusst grosszuegig: gemessen brauchte labor14
    18 Versuche ueber 23 Sekunden, bis ein Platz frei wurde. Wer nach zehn
    Sekunden aufgibt, sieht denselben Fehler wie vorher. Gibt (Adresse, gebrauchte Versuche, Fehlertext) zurueck;
    0 Versuche heisst: aus dem Zwischenspeicher.
    """
    with _aufloese_sperre:
        eintrag = _aufgeloest.get(url)

    if eintrag and time.perf_counter() - eintrag[1] < AUFLOESUNG_HALTBAR:
        if _antwortet(eintrag[0]):
            return eintrag[0], 0, ""
        log.info("Gemerkte Adresse gilt nicht mehr, loese neu auf")

    # Hat es gerade eben schon nicht geklappt? Dann nicht noch einmal
    # dieselbe Wand anrennen - siehe FEHLSCHLAG_HALTBAR.
    with _aufloese_sperre:
        pech = _gescheitert.get(url)
    if pech and time.perf_counter() - pech[2] < FEHLSCHLAG_HALTBAR:
        return "", pech[1], pech[0]

    # Laeuft fuer dieselbe Adresse schon einer? Dann anhaengen statt
    # danebenherlaufen. Das ist der Fall der drei Anfragen in derselben
    # Sekunde: ohne diese Zusammenfassung arbeiten drei Vorgaenge
    # gleichzeitig gegen dieselbe ueberlastete Quelle.
    with _aufloese_sperre:
        warten = _laeuft.get(url)
        fuehrend = warten is None
        if fuehrend:
            warten = threading.Event()
            _laeuft[url] = warten

    if not fuehrend:
        # Nicht laenger warten, als der Fuehrende hoechstens braucht.
        warten.wait(timeout=frist + 5.0)
        with _aufloese_sperre:
            eintrag = _aufgeloest.get(url)
            pech = _gescheitert.get(url)
        if eintrag and time.perf_counter() - eintrag[1] < AUFLOESUNG_HALTBAR:
            return eintrag[0], 0, ""
        if pech:
            return "", pech[1], pech[0]
        return "", 0, "Aufloesung dauert noch an"

    try:
        ziel, versuche, fehler, _master = resolve_stream(url, frist=frist)
        jetzt = time.perf_counter()
        with _aufloese_sperre:
            if ziel:
                _aufgeloest[url] = (ziel, jetzt)
                _gescheitert.pop(url, None)
            else:
                # Beim Schreiben gleich ausmisten: die Liste soll nicht mit
                # jedem je gescheiterten Sender weiterwachsen.
                for alt in [k for k, v in _gescheitert.items()
                            if jetzt - v[2] >= FEHLSCHLAG_HALTBAR]:
                    del _gescheitert[alt]
                _gescheitert[url] = (fehler, versuche, jetzt)
        return ziel, versuche, fehler
    finally:
        with _aufloese_sperre:
            _laeuft.pop(url, None)
        warten.set()


def _antwortet(url: str) -> bool:
    """Kurz nachfragen, ob eine Spurliste noch Segmente liefert."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=6) as antwort:
            return "#EXTINF" in antwort.read(4096).decode("utf-8", "replace")
    except Exception:
        return False


#: Antwortcodes, bei denen sich Warten lohnt.
#:
#: 403 steht hier, weil Wowza-Server einen belegten Sitzungsplatz genau so
#: melden - nicht als "verboten", sondern als "gerade kein Platz frei".
LOHNT_WARTEN = frozenset({403, 429, 500, 502, 503, 504})


def resolve_stream(url: str, frist: float = 18.0,
                   pause: float = 0.35) -> tuple[str, int, str, str]:
    """Eine abspielbare Playlist-Adresse besorgen - notfalls hartnaeckig.

    Anlass war labor14, der Offene Kanal Gera. Er lief "mal und mal wieder
    nicht". Die Messung zeigte, warum: sein Wowza-Server (Version 4.7.5)
    weist die Master-Playlist in rund 98 Prozent der Faelle mit 403 ab, bei
    leerem Antwortkoerper und einwandfreier CORS-Freigabe. Es liegt weder an
    der Kennung - vier verschiedene wurden gleich behandelt - noch am Abstand
    zwischen den Anfragen.

    Entscheidend ist, was **nach** einem Treffer passiert: die Chunkliste
    dahinter antwortete danach 15 von 15 Mal, die Segmente 8 von 8. Der
    Server vergibt also Sitzungsplaetze, die meist alle belegt sind; wer
    einen ergattert, behaelt ihn. Der Chunklisten-Name traegt dazu ein
    frisches Token je Treffer und laesst sich deshalb nicht fest eintragen.

    Daraus folgt dieses Vorgehen: so lange anklopfen, bis ein Platz frei ist,
    und dann sofort die Adresse der Spurliste zurueckgeben. Der Browser
    bekommt damit die stabile Adresse und muss den unzuverlaessigen Schritt
    nie selbst gehen.

    Gibt (Adresse, Versuche, Fehlertext, Master-Playlist) zurueck. Bei Erfolg
    ist der Fehlertext leer. Der Master kommt mit, weil nur dort die
    Aufloesung steht und der Prueflauf sie sonst verloere.
    """
    from urllib.parse import urljoin

    ende = time.perf_counter() + frist
    versuche = 0
    letzter = "unbekannt"

    while True:
        versuche += 1
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=SCAN_TIMEOUT) as antwort:
                roh = antwort.read(65536).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            letzter = f"HTTP {exc.code}"
            if exc.code not in LOHNT_WARTEN:
                # 404 und 410 werden nicht besser, wenn man wartet.
                return "", versuche, letzter, ""
        except Exception as exc:
            letzter = getattr(exc, "reason", None) or type(exc).__name__
            letzter = str(letzter)
        else:
            if not roh.lstrip().startswith("#EXTM3U"):
                return "", versuche, "Keine gueltige Playlist", ""

            beste = _best_variant(roh, url)
            # Keine Variante heisst: das ist schon die Spurliste.
            return (beste or url), versuche, "", roh

        if time.perf_counter() >= ende:
            return "", versuche, letzter, ""
        time.sleep(pause)


def _best_variant(playlist: str, basis: str) -> str:
    """Adresse der hoechstaufgeloesten Variante einer Master-Playlist.

    Zurueckgegeben wird die Spurliste, nicht der Master - denn genau der
    Master ist bei den betroffenen Anbietern der unzuverlaessige Teil. Der
    Preis dafuer ist die feste Qualitaetsstufe: hls.js kann dann nicht mehr
    zwischen Aufloesungen wechseln. Bei labor14 kostet das nichts, dort gibt
    es ohnehin nur eine Stufe.

    AUSSER DER TON LIEGT IN EIGENEN SPUREN. Dann gibt es keinen Ersatz
    fuer den Master, und es wird "" gemeldet.

    Der Anwender am 09.12.2026: "warum hat 3 sat keinen Ton?" Gemessen
    an einem Segment der Variante, die hier ausgewaehlt wurde:

        index=0   codec_name=h264   codec_type=video     und sonst nichts

    3Sat legt den Ton in eigene Spuren - "TV Ton", "Klare Sprache /
    Originalton", "Audio-Deskription" - und die Bildvarianten verweisen
    nur per AUDIO="..." darauf. Wer eine Variante allein abspielt,
    bekommt Bild ohne Ton. Die Zuordnung steht einzig im Master.

    ARD und ZDF bauen ihre Playlists alle so; es trifft also nicht nur
    3Sat. Der Umweg lohnt sich dort ohnehin nicht - 3Sat trug den
    Vermerk nur, weil am 07.12.2026 ein neun Sekunden langer
    DNS-Aussetzer ihn gesetzt hatte.

    Bleibt die Abwaegung fuer einen Anbieter, der BEIDES tut: den Master
    meist abweisen und den Ton trennen. Dann steht unzuverlaessig mit Ton
    gegen zuverlaessig ohne. Fernsehen ohne Ton ist kein Fernsehen, also
    gewinnt der Master.
    """
    from urllib.parse import urljoin

    zeilen = playlist.splitlines()

    for zeile in zeilen:
        if zeile.startswith("#EXT-X-MEDIA:") and "TYPE=AUDIO" in zeile:
            return ""

    kandidaten: list[tuple[int, str]] = []
    for i, zeile in enumerate(zeilen):
        if not zeile.startswith("#EXT-X-STREAM-INF") or i + 1 >= len(zeilen):
            continue
        ziel = zeilen[i + 1].strip()
        if not ziel or ziel.startswith("#"):
            continue
        treffer = re.search(r"RESOLUTION=\d+x(\d+)", zeile)
        hoehe = int(treffer.group(1)) if treffer else 0
        kandidaten.append((hoehe, urljoin(basis, ziel)))

    if not kandidaten:
        return ""
    return max(kandidaten, key=lambda p: p[0])[1]


def best_resolution(playlist: str) -> str:
    """Hoechste Aufloesung aus einer Master-Playlist herauslesen."""
    aufloesungen = re.findall(r"RESOLUTION=(\d+)x(\d+)", playlist)
    if not aufloesungen:
        # Kein Master, sondern direkt eine Spurliste - dann gibt es nur eine.
        return "eine Spur" if "#EXTINF" in playlist else ""
    breite, hoehe = max(((int(b), int(h)) for b, h in aufloesungen), key=lambda p: p[1])
    return f"{breite}x{hoehe}"


def host_fragwuerdig(url: str) -> str:
    """Gibt den Anbieter zurueck, falls die Adresse als fragwuerdig gilt.

    Nur ein Hinweis - kein Ausschlussgrund. Siehe FRAGWUERDIGE_HOSTS.
    """
    from urllib.parse import urlparse
    import re

    host = (urlparse(url).hostname or "").lower()
    for eintrag in FRAGWUERDIGE_HOSTS:
        if eintrag in host:
            return eintrag
    if re.match(r"^\d+\.\d+\.\d+\.\d+$", host):
        return "rohe IP-Adresse"
    return ""


def looks_like_stream(text: str) -> bool:
    """Ist das ein einzelner HLS-Stream statt einer Senderliste?

    Beides beginnt mit #EXTM3U, sieht also auf den ersten Blick gleich aus.
    Eine Senderliste fuehrt Eintraege mit #EXTINF und vollstaendigen Adressen;
    ein Stream enthaelt stattdessen Spurangaben oder Segmentlaengen.

    Ohne diese Unterscheidung meldet der Import kommentarlos "0 gefunden",
    wenn jemand die Adresse eines Senders einfuegt - und das ist genau das,
    was jemand als Erstes versucht, weil es keinen anderen Weg dafuer gibt.
    """
    return ("#EXT-X-STREAM-INF" in text or "#EXT-X-TARGETDURATION" in text
            or "#EXT-X-MEDIA:" in text)


def name_from_url(url: str) -> str:
    """Notduerftigen Namen aus einer Adresse ableiten."""
    from urllib.parse import urlparse

    host = urlparse(url).netloc.split(":")[0]
    teile = [t for t in host.split(".") if t not in ("www", "com", "net", "de", "tv")]
    return (teile[0].upper() if teile else "Neuer Sender")


def parse_m3u(text: str, default_group: str = "Importiert") -> list[tuple[str, str, str]]:
    """M3U-Playlist zerlegen.

    Erwartetes Format::

        #EXTINF:-1 tvg-id="daserste.de" group-title="Oeffentlich",Das Erste
        https://example/master.m3u8

    Der Name hinter dem letzten Komma gewinnt, ``group-title`` wird als Gruppe
    uebernommen. Die ``tvg-id`` wird mitgenommen, auch wenn sie noch niemand
    auswertet - sie ist der spaetere Schluessel zur Programmzeitschrift, und
    ohne sie bliebe bei jedem Import nur das Raten ueber den Namen.

    Gibt Vierergruppen zurueck: (Name, Adresse, Gruppe, tvg-id).
    """
    ergebnis: list[tuple[str, str, str, str]] = []
    name: str | None = None
    gruppe = default_group
    kennung = ""

    for zeile in text.splitlines():
        zeile = zeile.strip()
        if not zeile:
            continue

        if zeile.startswith("#EXTINF"):
            treffer = re.search(r'group-title="([^"]*)"', zeile)
            gruppe = (treffer.group(1).strip() if treffer and treffer.group(1).strip()
                      else default_group)
            treffer = re.search(r'tvg-id="([^"]*)"', zeile)
            kennung = treffer.group(1).strip() if treffer else ""
            name = zeile.rsplit(",", 1)[-1].strip() if "," in zeile else None
            continue

        if zeile.startswith("#"):
            continue

        # Alles, was keine Anweisung ist, gilt als Adresse.
        if name and zeile.lower().startswith(("http://", "https://")):
            ergebnis.append((name, zeile, gruppe, kennung))
        name = None
        gruppe = default_group
        kennung = ""

    return ergebnis
