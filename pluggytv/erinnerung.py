"""Erinnerungen an Sendungen - mit oder ohne automatisches Umschalten.

Was Telekom Entertain nie konnte: dort gab es Merkzettel, die beim Start
einer Sendung nichts taten als dazustehen, und ab etwa 2016 gab es auch die
nicht mehr. Umgeschaltet hat die Box von selbst nie.

Hier liegt beides: fuenf Minuten vorher eine Einblendung auf dem Fernseher,
und auf Wunsch zum Sendungsbeginn der Senderwechsel.

WARUM IM SERVER UND NICHT IN DER PORTALSEITE
--------------------------------------------
Ein Zeitgeber im Browser waere in zehn Zeilen geschrieben und waere falsch.
Die Portalseite laedt sich selbst neu, sobald eine Oberflaechendatei
wechselt (siehe asset_version in server.py) - am 19.12.2026 geschah das
mitten im Betrieb. Sie verliert ihre Verbindung, wenn der Router die
TCP-Tabelle aufraeumt. Und sie ist nach einem Neustart der Box erst wieder
da, wenn Chrome oben ist. Jede dieser Unterbrechungen haette einen
vorgemerkten Senderwechsel verschluckt, ohne Spur im Protokoll.

Der Server dagegen laeuft unter einer Aufsicht, die ihn neu startet, und
liest seine Liste beim Start von der Platte. Gebaut ist das nach dem
Vorbild des Aufnehmers (recorder.py), der seit Oktober genau so arbeitet.

WARUM EINE VERFALLSFRIST
------------------------
Steht die Box eine Nacht lang aus und wird morgens eingeschaltet, dann ist
der Augenblick der Sendung laengst vorbei. Ohne Frist schaltete die Box
beim Fruehstueck auf den Spielfilm von gestern Abend um - fuer den
Zuschauer ein Geist in der Maschine. Nach VERFALL_MINUTEN wird deshalb nur
noch vermerkt, dass es nicht geklappt hat.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import uuid

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)

#: Wie lange vor Sendungsbeginn die Einblendung kommt. Der Anwender hat es
#: so bestellt: "eine erinnerung 5 min bevor eine sendung beginnt".
VORLAUF_MINUTEN = 5

#: Wie oft nachgesehen wird. Wie beim Aufnehmer: 15 Sekunden sind genau
#: genug fuer eine Einblendung "in 5 Minuten" und kosten nichts.
TAKT_SEKUNDEN = 15.0

#: Wie nah zwei Sendungen liegen duerfen, bevor sie als derselbe Augenblick
#: gelten.
#:
#: Ein Fernseher zeigt einen Sender. Zwei Erinnerungen, die beide umschalten
#: wollen, koennen also nicht beide recht bekommen - und zwei Senderwechsel
#: binnen zwei Minuten sind auch dann Unfug, wenn sie nicht auf dieselbe
#: Sekunde fallen: der zweite schneidet dem ersten den Anfang ab.
#:
#: Am 19.12.2026 standen genau so zwei Erinnerungen auf 20:15:00 - "Wer
#: weiss wie wann was war?" auf RTL und "The Chosen" auf Bibel TV, beide mit
#: Umschalten. Nachgestellt ergab das: erst RTL, dann sofort Bibel TV, und
#: die RTL-Sendung war verloren, ohne dass jemand es erfahren haette.
KOLLISION_SEKUNDEN = 120

#: Ab wann ein verpasster Augenblick nicht mehr nachgeholt wird.

#: Zehn Minuten decken einen traegen Augenblick ab - die Box war gerade mit
#: einem Senderwechsel beschaeftigt -, nicht aber eine durchschlafene Nacht.
VERFALL_MINUTEN = 10

#: Wie lange Erledigtes und Verpasstes in der Liste stehen bleibt. Nicht
#: sofort weg: wer morgens sehen will, dass die Box heute Nacht nicht
#: umgeschaltet hat, soll das sehen koennen.
AUFBEWAHREN_STUNDEN = 24

STATUS_GEPLANT = "geplant"
STATUS_GEMELDET = "gemeldet"       # die Einblendung ist raus
STATUS_ERLEDIGT = "erledigt"
STATUS_VERPASST = "verpasst"


@dataclass

class Erinnerung:

    """Eine vorgemerkte Sendung."""

    id: str
    channel: str
    title: str = ""
    start: str = ""              # ISO, mit Zeitzone
    switch: bool = False         # soll zum Beginn auch umgeschaltet werden?
    status: str = STATUS_GEPLANT
    created: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


class Wecker:
    """Haelt die vorgemerkten Sendungen und meldet sie zur rechten Zeit."""

    def __init__(self, ordner: Path) -> None:
        self._ordner = ordner
        self._ordner.mkdir(parents=True, exist_ok=True)
        self._datei = self._ordner / "erinnerungen.json"

        #: Sagt der Portalseite Bescheid. Gesetzt vom Server.
        #: Bekommt (erinnerung, minuten) - minuten ist, was in der
        #: Einblendung stehen soll.
        self.melder = None

        #: Schaltet um. Gesetzt vom Server; bekommt den Sendernamen und
        #: gibt (Erfolg, Meldung) zurueck - dieselbe Form wie
        #: tv.switch_to, denn genau das steht dahinter.
        self.umschalter = None

        self._lock = threading.Lock()
        self._liste: dict[str, Erinnerung] = {}
        self._stop = threading.Event()
        self._wache: threading.Thread | None = None

        self._laden()

    # --- Aussenseite --------------------------------------------------------

    def starten(self) -> None:
        if self._wache and self._wache.is_alive():
            return
        self._stop.clear()
        self._wache = threading.Thread(target=self._wachen, daemon=True,
                                       name="wecker")
        self._wache.start()

    def beenden(self) -> None:
        self._stop.set()

    def liste(self) -> list[dict]:
        """Alle Eintraege - mit dem, was wirklich geschehen wird.

        Neben "switch" (was vorgemerkt wurde) steht "switches": ob diese
        Erinnerung ihren Augenblick auch wirklich bekommt. Beides kann
        auseinanderfallen, wenn zwei auf denselben Augenblick zielen.

        Ohne diese Unterscheidung behauptet die Plakette in der
        Programmuebersicht "schaltet um" bei einer, die es nicht tut - und
        das ist dieselbe Luege, die in der Einblendung schon behoben ist.
        """
        with self._lock:
            eintraege = []
            for e in self._liste.values():
                daten = e.as_dict()
                daten["switches"] = self._darf_schalten(e)
                eintraege.append(daten)
        eintraege.sort(key=lambda e: e.get("start") or "")
        return eintraege


    def status(self) -> dict:
        with self._lock:
            offen = sum(1 for e in self._liste.values()
                        if e.status in (STATUS_GEPLANT, STATUS_GEMELDET))
        return {
            "reminders": self.liste(),
            "open": offen,
            "lead_minutes": VORLAUF_MINUTEN,
        }

    def _schaltet_schon(self, beginn: datetime,
                        ausser: str = "") -> Erinnerung | None:
        """Will um diese Zeit schon eine andere Erinnerung umschalten?

        Nur unter dem Schloss aufrufen.
        """
        for eintrag in self._liste.values():
            if eintrag.id == ausser or not eintrag.switch:
                continue
            if eintrag.status not in (STATUS_GEPLANT, STATUS_GEMELDET):
                continue
            try:
                wann = datetime.fromisoformat(eintrag.start)
            except ValueError:
                continue
            if abs((wann - beginn).total_seconds()) <= KOLLISION_SEKUNDEN:
                return eintrag
        return None

    def vormerken(self, kanal: str, titel: str, beginn: datetime,
                  umschalten: bool) -> tuple[Erinnerung | None, str]:
        """Eine Sendung vormerken.

        Eine laufende oder vergangene Sendung wird abgelehnt. Die Oberflaeche
        bietet den Knopf dort gar nicht erst an; diese Pruefung ist die
        zweite Reihe, denn zwischen Antippen und Ankommen koennen Minuten
        liegen - der Zuschauer liest in Ruhe die Beschreibung.

        Will um dieselbe Zeit schon eine andere Erinnerung umschalten, wird
        die neue trotzdem angelegt - aber ohne Umschalten, und die zweite
        Rueckgabe sagt warum. Zwei Gruende, es so herum zu machen:

          Die vorhandene steht laenger und der Zuschauer hat sie im Kopf;
          wer sie lieber haette fallen lassen, streicht sie mit einem Druck.

          Und niemand verliert still eine Vormerkung. Dass hier nur erinnert
          wird, steht sofort in der Meldung und danach in der Zeile unter
          dem Sendungstitel.
        """
        jetzt = datetime.now(timezone.utc)
        if beginn <= jetzt:
            return None, "Die Sendung laeuft bereits"

        hinweis = ""
        with self._lock:
            schon = next((e for e in self._liste.values()
                          if e.channel == kanal and e.start == beginn.isoformat()
                          and e.status in (STATUS_GEPLANT, STATUS_GEMELDET)),
                         None)
            if schon:
                return schon, "schon vorgemerkt"

            if umschalten:
                andere = self._schaltet_schon(beginn)
                if andere:
                    umschalten = False
                    hinweis = (
                        f"{andere.title} schaltet um "
                        f"{datetime.fromisoformat(andere.start).astimezone():%H:%M}"
                        f" schon auf {andere.channel} um - "
                        f"hier wird nur erinnert")

            eintrag = Erinnerung(
                id=uuid.uuid4().hex[:12],
                channel=kanal, title=titel or kanal,
                start=beginn.isoformat(), switch=bool(umschalten),
                created=jetzt.isoformat(),
            )
            self._liste[eintrag.id] = eintrag
        self._sichern()
        log.info("Erinnerung vorgemerkt: %s auf %s um %s%s", eintrag.title,
                 kanal, beginn.astimezone().strftime("%d.%m. %H:%M"),
                 " (schaltet um)" if eintrag.switch
                 else (f" (nur erinnern - {hinweis})" if hinweis else ""))
        return eintrag, hinweis


    def streichen(self, kennung: str) -> tuple[bool, str]:
        with self._lock:
            eintrag = self._liste.pop(kennung, None)
        if not eintrag:
            return False, "Diese Erinnerung gibt es nicht"
        self._sichern()
        log.info("Erinnerung gestrichen: %s auf %s", eintrag.title,
                 eintrag.channel)
        return True, ""

    def fuer_sendung(self, kanal: str, beginn: str) -> Erinnerung | None:
        """Gibt es zu dieser Sendung schon eine Erinnerung?

        Verglichen wird der Beginn als Zeitpunkt, nicht als Zeichenkette:
        "2026-12-20T20:15:00+01:00" und "2026-12-20T19:15:00+00:00" sind
        derselbe Augenblick, und die Programmdaten liefern mal so, mal so.
        """
        try:
            wann = datetime.fromisoformat(beginn)
        except (TypeError, ValueError):
            return None
        with self._lock:
            for eintrag in self._liste.values():
                if eintrag.channel != kanal:
                    continue
                try:
                    if datetime.fromisoformat(eintrag.start) == wann:
                        return eintrag
                except ValueError:
                    continue
        return None

    # --- Innenseite ---------------------------------------------------------

    def _wachen(self) -> None:
        while not self._stop.wait(TAKT_SEKUNDEN):
            try:
                self._runde(datetime.now(timezone.utc))
            except Exception as exc:                       # noqa: BLE001
                # Ohne das stirbt der Faden still, und von da an gibt es
                # keine Erinnerungen mehr - ohne eine Zeile im Protokoll.
                log.exception("Weckerrunde fehlgeschlagen: %s", exc)

    def _darf_schalten(self, eintrag: Erinnerung) -> bool:
        """Darf DIESE Erinnerung umschalten, oder war eine andere zuerst da?

        Ein Fernseher zeigt einen Sender. Fallen zwei Umschaltwuensche auf
        denselben Augenblick, gewinnt die aelter vorgemerkte - sie steht
        laenger und der Zuschauer hat sie im Kopf.

        vormerken() verhindert diesen Fall seit dem 19.12.2026 schon beim
        Anlegen. Diese zweite Reihe ist trotzdem noetig: in der gesicherten
        Liste koennen Eintraege von vorher stehen (genau zwei standen es),
        und eine von Hand bearbeitete Datei kommt auch hier vorbei.

        Gilt fuer die Einblendung ebenso wie fuer die Tat. Sonst stuende
        fuenf Minuten vorher "wird dann eingeschaltet" bei einer, die gar
        nicht umschalten wird - eine Zusage, die niemand haelt.

        Nur unter dem Schloss aufrufen.
        """
        if not eintrag.switch:
            return False
        try:
            wann = datetime.fromisoformat(eintrag.start)
        except ValueError:
            return False

        # Gewinner ist der ERSTE in der Liste, der zu diesem Augenblick
        # umschalten will - und das ist der zuerst Vorgemerkte: Woerterbuecher
        # behalten in Python die Reihenfolge des Einfuegens, und _laden fuellt
        # sie in der Reihenfolge der gesicherten Datei.
        #
        # NICHT nach dem Feld "created" vergleichen. Das war der erste
        # Entwurf und er war falsch: datetime.now() hat unter Windows rund
        # eine Millisekunde Aufloesung, zwei Vormerkungen unmittelbar
        # nacheinander bekommen denselben Zeitstempel, und dann entschied
        # die zufaellige Kennung. Die eigene Pruefung fiel am 19.12.2026
        # deshalb mal so und mal so aus - und die Gegenprobe meldete
        # faelschlich "die Pruefung haelt nicht", obwohl sie nur eine Muenze
        # warf.
        for anderer in self._liste.values():
            if not anderer.switch:
                continue
            if anderer.status not in (STATUS_GEPLANT, STATUS_GEMELDET):
                continue
            try:
                seiner = datetime.fromisoformat(anderer.start)
            except ValueError:
                continue
            if abs((seiner - wann).total_seconds()) > KOLLISION_SEKUNDEN:
                continue
            return anderer.id == eintrag.id
        return False



    def _runde(self, jetzt: datetime) -> None:
        melden: list[tuple[Erinnerung, int, bool]] = []

        schalten: list[Erinnerung] = []
        #: Eintraege, deren Augenblick da ist. Werden erst nach der Schleife
        #: abgearbeitet - siehe dort.
        faellig: list[Erinnerung] = []
        geaendert = False

        with self._lock:

            for eintrag in list(self._liste.values()):
                if eintrag.status not in (STATUS_GEPLANT, STATUS_GEMELDET):
                    continue
                try:
                    beginn = datetime.fromisoformat(eintrag.start)
                except ValueError:
                    eintrag.status = STATUS_VERPASST
                    geaendert = True
                    continue

                rest = (beginn - jetzt).total_seconds()

                # Zu spaet - und zwar so spaet, dass niemand damit rechnet.
                if rest < -VERFALL_MINUTEN * 60:
                    eintrag.status = STATUS_VERPASST
                    geaendert = True
                    log.info("Erinnerung verpasst: %s auf %s war um %s faellig",
                             eintrag.title, eintrag.channel,
                             beginn.astimezone().strftime("%d.%m. %H:%M"))
                    continue

                # Der Augenblick ist da.
                #
                # Wer umschalten darf, wird HIER noch nicht entschieden.
                # _darf_schalten fragt die anderen Eintraege, und die
                # muessen dafuer noch ihren alten Status tragen. Setzte man
                # den Status schon in dieser Schleife, saehe der zweite
                # Eintrag den ersten bereits als "erledigt" an, fände keinen
                # Zusammenstoss mehr - und schaltete ebenfalls um. Genau das
                # ist am 19.12.2026 in der eigenen Pruefung passiert, und
                # zwar mal so und mal so, je nach Reihenfolge im
                # Woerterbuch.
                if rest <= 0:
                    faellig.append(eintrag)
                    continue



                # Fuenf Minuten vorher - genau einmal.
                if (rest <= VORLAUF_MINUTEN * 60
                        and eintrag.status == STATUS_GEPLANT):
                    eintrag.status = STATUS_GEMELDET
                    geaendert = True
                    # Aufgerundet, und zwar mit ceil statt round.
                    #
                    # Abgerundet stuende bei 4:59 Rest eine 4 - das liest
                    # sich wie ein Rechenfehler, denn versprochen sind
                    # fuenf Minuten. Und round() hilft hier NICHT: Python
                    # rundet die Haelfte zur geraden Zahl, round(4.5) ist
                    # also 4. Im Trockenlauf am 19.12.2026 stand deshalb
                    # bei 4:30 Rest "in 4 Minuten".
                    #
                    # In der Praxis faellt die erste Runde ohnehin
                    # zwischen 4:45 und 5:00 - der Takt sind 15 Sekunden.
                    # Gerechnet wird trotzdem aus dem echten Rest: wird
                    # die Box erst zwei Minuten vorher wach, soll dort
                    # "in 2 Minuten" stehen und nicht die Zusage von
                    # fuenf, die niemand mehr halten kann.
                    melden.append((eintrag, max(1, math.ceil(rest / 60)),
                                   self._darf_schalten(eintrag)))



            # Jetzt, mit unveraenderten Staenden, entscheiden - und erst
            # danach abhaken.
            for eintrag in faellig:
                if eintrag.switch:
                    if self._darf_schalten(eintrag):
                        schalten.append(eintrag)
                    else:
                        log.info(
                            "Erinnerung: %s auf %s schaltet NICHT um - eine "
                            "aeltere Vormerkung hat denselben Augenblick",
                            eintrag.title, eintrag.channel)
            for eintrag in faellig:
                eintrag.status = STATUS_ERLEDIGT
                geaendert = True

            if geaendert:
                self._aufraeumen(jetzt)


        if geaendert:
            self._sichern()

        # Ausserhalb des Schlosses: beides greift auf den Server zu, und der
        # ruft womoeglich zurueck.
        for eintrag, minuten, schaltet in melden:
            self._melden(eintrag, minuten, schaltet)
        for eintrag in schalten:
            self._umschalten(eintrag)


    def _melden(self, eintrag: Erinnerung, minuten: int,
                schaltet: bool) -> None:
        """`schaltet` ist das, was wirklich geschehen wird - nicht
        eintrag.switch. Siehe _darf_schalten."""
        if not self.melder:
            log.warning("Kein Melder gesetzt - Erinnerung %s bleibt stumm",
                        eintrag.title)
            return
        try:
            self.melder(eintrag, minuten, schaltet)

        except Exception as exc:                           # noqa: BLE001
            log.exception("Erinnerung %s nicht meldbar: %s", eintrag.title, exc)

    def _umschalten(self, eintrag: Erinnerung) -> None:
        if not self.umschalter:
            log.warning("Kein Umschalter gesetzt - %s bleibt stehen",
                        eintrag.channel)
            return
        try:
            ok, meldung = self.umschalter(eintrag.channel)
        except Exception as exc:                           # noqa: BLE001
            log.exception("Umschalten auf %s fehlgeschlagen: %s",
                          eintrag.channel, exc)
            return
        if ok:
            log.info("Erinnerung: auf %s umgeschaltet (%s)", eintrag.channel,
                     eintrag.title)
        else:
            log.warning("Erinnerung: Umschalten auf %s abgelehnt - %s",
                        eintrag.channel, meldung)

    def _aufraeumen(self, jetzt: datetime) -> None:
        """Alte Eintraege wegwerfen. Nur unter dem Schloss aufrufen."""
        grenze = jetzt - timedelta(hours=AUFBEWAHREN_STUNDEN)
        for kennung, eintrag in list(self._liste.items()):
            if eintrag.status in (STATUS_GEPLANT, STATUS_GEMELDET):
                continue
            try:
                if datetime.fromisoformat(eintrag.start) < grenze:
                    del self._liste[kennung]
            except ValueError:
                del self._liste[kennung]

    def _sichern(self) -> None:
        with self._lock:
            daten = [e.as_dict() for e in self._liste.values()]
        try:
            self._datei.write_text(
                json.dumps(daten, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8")
        except OSError as exc:
            log.warning("Erinnerungen nicht schreibbar: %s", exc)

    def _laden(self) -> None:
        """Beim Start: die Liste von der Platte holen.

        Nur aus __init__ gerufen, wenn es den Wachfaden noch gar nicht gibt.
        Das Schloss um `_aufraeumen` ist trotzdem gesetzt - sonst stuende
        hier eine Ausnahme von der Regel, die ihr Docstring aufstellt, und
        der naechste Leser muesste pruefen, ob sie noch gilt.
        """
        if not self._datei.exists():
            return

        try:
            daten = json.loads(self._datei.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Erinnerungsliste unlesbar (%s)", exc)
            return
        if not isinstance(daten, list):
            log.warning("Erinnerungsliste hat die falsche Form")
            return

        gueltig = set(Erinnerung.__dataclass_fields__)
        for eintrag in daten:
            if not isinstance(eintrag, dict) or not eintrag.get("id"):
                continue
            erinnerung = Erinnerung(
                **{k: v for k, v in eintrag.items() if k in gueltig})
            # "gemeldet" wird zu "geplant" zurueckgesetzt.
            #
            # Die Einblendung lebte in der Portalseite, und die ist nach
            # einem Neustart weg. Stuende hier "gemeldet", bekaeme der
            # Zuschauer sie nie zu sehen - die Box hat gemeldet, aber
            # niemand war da. Umgeschaltet wird trotzdem nur einmal: das
            # haengt am Augenblick, nicht am Status.
            if erinnerung.status == STATUS_GEMELDET:
                erinnerung.status = STATUS_GEPLANT
            self._liste[erinnerung.id] = erinnerung
        with self._lock:
            self._aufraeumen(datetime.now(timezone.utc))

        log.info("%d Erinnerungen aus der Liste gelesen", len(self._liste))
