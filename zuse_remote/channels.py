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
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .config import app_dir

log = logging.getLogger(__name__)

#: Manche CDNs weisen Anfragen ohne erkennbaren Browser ab.
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ZuseRemote/10"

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

    # Ergebnis des letzten Prueflaufs
    status: str = STATUS_UNKNOWN
    resolution: str = ""
    latency_ms: int = 0
    checked: str = ""
    error: str = ""

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def key(self) -> str:
        """Kennung fuer Vergleiche. Der Name ist das, was der Anwender sieht."""
        return self.name.strip().lower()


class ChannelStore:
    """Haelt die Senderliste und schreibt Aenderungen zurueck."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (app_dir() / "channels.json")
        self._channels: list[Channel] = []
        self._lock = threading.Lock()

        # Zustand eines laufenden Prueflaufs, damit die Oberflaeche zusehen kann
        self._scan_running = False
        self._scan_done = 0
        self._scan_total = 0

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

    def _seed_from_package(self) -> None:
        """Benutzerdatei aus der mitgelieferten Liste anlegen.

        Getrennte Dateien, damit ein Programmupdate die eigenen Sender,
        Favoriten und die Reihenfolge nicht ueberschreibt.
        """
        daten = self._package_data()
        try:
            self._path.write_text(
                json.dumps(daten, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            log.info("Senderliste angelegt: %s", self._path)
        except OSError as exc:
            log.error("Senderliste konnte nicht angelegt werden: %s", exc)

    def save(self) -> bool:
        with self._lock:
            daten = {
                "version": 2,
                "note": "Eigene Senderliste. Wird von ZuseRemote geschrieben.",
                "channels": [k.as_dict() for k in self._channels],
            }
        try:
            self._path.write_text(
                json.dumps(daten, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return True
        except OSError as exc:
            log.error("Senderliste nicht speicherbar: %s", exc)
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

    def sorted_channels(self, include_hidden: bool = False) -> list[Channel]:
        """Favoriten zuerst, dann nach Gruppe und eigener Reihenfolge."""
        kanaele = [k for k in self.channels if include_hidden or not k.hidden]
        return sorted(kanaele, key=lambda k: (not k.favourite, k.group.lower(),
                                              k.order, k.name.lower()))

    def as_dict(self, include_hidden: bool = False) -> dict:
        """Nach Gruppen gebuendelt fuer die Oberflaeche."""
        kanaele = self.sorted_channels(include_hidden)

        gruppen: dict[str, list[dict]] = {}
        favoriten = [k.as_dict() for k in kanaele if k.favourite]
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
        setattr(kanal, feld, bool(wert))
        self.save()
        return True

    def reorder(self, namen: list[str]) -> bool:
        """Neue Reihenfolge anhand einer Namensliste setzen."""
        rang = {n.strip().lower(): i for i, n in enumerate(namen)}
        with self._lock:
            for kanal in self._channels:
                if kanal.key in rang:
                    kanal.order = rang[kanal.key]
        return self.save()

    def add(self, name: str, url: str, group: str = "Weitere") -> bool:
        """Einzelnen Sender ergaenzen."""
        if not name or not url or self.find(name) is not None:
            return False
        with self._lock:
            order = max((k.order for k in self._channels), default=0) + 1
            self._channels.append(Channel(name=name.strip(), url=url.strip(),
                                          group=group.strip() or "Weitere", order=order))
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

    # --- Prueflauf -----------------------------------------------------------

    def scan_status(self) -> dict:
        return {
            "running": self._scan_running,
            "done": self._scan_done,
            "total": self._scan_total,
        }

    def scan(self, on_progress=None, only_unknown: bool = False) -> dict:
        """Alle Sender pruefen.

        on_progress: wird nach jedem geprueften Sender gerufen, damit die
        Oberflaeche mitlaufen kann.
        """
        if self._scan_running:
            return {"error": "Prueflauf laeuft bereits"}

        kanaele = [k for k in self.channels
                   if not only_unknown or k.status == STATUS_UNKNOWN]
        if not kanaele:
            return {"ok": 0, "dead": 0, "duration": 0.0}

        self._scan_running = True
        self._scan_done = 0
        self._scan_total = len(kanaele)
        begonnen = time.perf_counter()

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=SCAN_WORKERS) as pool:
                laeufe = {pool.submit(_probe, k.url): k for k in kanaele}
                for lauf in concurrent.futures.as_completed(laeufe):
                    kanal = laeufe[lauf]
                    try:
                        status, resolution, latenz, fehler = lauf.result()
                    except Exception as exc:      # pragma: no cover
                        status, resolution, latenz, fehler = STATUS_DEAD, "", 0, str(exc)

                    kanal.status = status
                    kanal.resolution = resolution
                    kanal.latency_ms = int(latenz)
                    kanal.error = fehler
                    kanal.checked = datetime.now().isoformat(timespec="seconds")

                    self._scan_done += 1
                    if on_progress is not None:
                        try:
                            on_progress(kanal, self._scan_done, self._scan_total)
                        except Exception:
                            pass
        finally:
            self._scan_running = False
            self.save()

        dauer = time.perf_counter() - begonnen
        lebendig = sum(1 for k in kanaele if k.status == STATUS_OK)
        log.info("Prueflauf: %d von %d erreichbar in %.1fs",
                 lebendig, len(kanaele), dauer)

        return {
            "ok": lebendig,
            "dead": len(kanaele) - lebendig,
            "total": len(kanaele),
            "duration": round(dauer, 1),
        }

    # --- Import --------------------------------------------------------------

    def import_m3u(self, text: str, default_group: str = "Importiert",
                   source_url: str = "", single_name: str = "") -> dict:
        """M3U-Playlist einlesen und mit der eigenen Liste zusammenfuehren.

        Sender, die es dem Namen nach schon gibt, werden uebersprungen - die
        eigene Einstellung soll nicht ueberschrieben werden.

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
            self.add(name, source_url, default_group)
            return {"added": 1, "skipped": 0, "found": 1, "single": True,
                    "name": name,
                    "message": f"{name} als einzelner Sender aufgenommen"}

        hinzu, uebersprungen = 0, 0

        gesperrt = 0
        for name, url, gruppe, kennung in neu:
            if self.find(name) is not None:
                uebersprungen += 1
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
                                              tvg_id=kennung, order=order))
            hinzu += 1

        if hinzu:
            self.save()
        log.info("M3U-Import: %d neu, %d bereits vorhanden, davon %d aus "
                 "fragwuerdiger Quelle", hinzu, uebersprungen, gesperrt)
        return {"added": hinzu, "skipped": uebersprungen, "found": len(neu),
                "questionable": gesperrt}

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

def _probe(url: str) -> tuple[str, str, float, str]:
    """Einen Sender pruefen - die Master-Playlist UND eine Variante dahinter.

    Gibt (Status, beste Aufloesung, Dauer in ms, Fehlertext) zurueck.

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
        return STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000, f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        return STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000, f"{exc.reason}"
    except Exception as exc:
        return STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000, type(exc).__name__

    if not roh.lstrip().startswith("#EXTM3U"):
        return (STATUS_DEAD, "", (time.perf_counter() - begonnen) * 1000,
                "Keine gueltige Playlist")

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
        return STATUS_OK, aufloesung, (time.perf_counter() - begonnen) * 1000, ""

    try:
        medien = hole(variante, 8192)
    except urllib.error.HTTPError as exc:
        return (STATUS_DEAD, aufloesung, (time.perf_counter() - begonnen) * 1000,
                f"Stream fehlt (HTTP {exc.code})")
    except Exception as exc:
        return (STATUS_DEAD, aufloesung, (time.perf_counter() - begonnen) * 1000,
                f"Stream nicht abrufbar ({type(exc).__name__})")

    dauer = (time.perf_counter() - begonnen) * 1000
    if "#EXTINF" not in medien:
        return STATUS_DEAD, aufloesung, dauer, "Stream ohne Segmente"

    return STATUS_OK, aufloesung, dauer, ""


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
