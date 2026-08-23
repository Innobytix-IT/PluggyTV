"""Senderliste und Verteilung der TV-Befehle.

Im Vorgaengerprojekt lief das Fernsehportal als lose HTML-Datei im Browser des
PC. Die Fernbedienung konnte es nur im Blindflug steuern: Pfeiltaste hoch,
Pfeiltaste runter, Eingabe - und am Handy sah man ueber den Bildschirmstream,
wo der Auswahlbalken gerade stand.

Hier meldet sich die Portalseite selbst beim Server an. Das Handy schickt dann
"schalte auf ARD" statt dreizehn Mal Pfeil-nach-unten.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .channels import ChannelStore

log = logging.getLogger(__name__)


@dataclass
class Display:
    """Eine angemeldete Portalseite - also der Browser auf dem PC."""

    id: int
    outbox: "queue.Queue[str]" = field(default_factory=queue.Queue)
    channel: str = ""

    #: Befehle, die diese Seite versteht - sie meldet sie beim Verbinden.
    #:
    #: Ohne diese Auskunft raet der Server. Genau das ging einmal schief: die
    #: Fernbedienung schickte "up", die Portalseite lief noch mit einer
    #: aelteren Fassung ohne diesen Befehl, und es passierte schlicht nichts -
    #: ohne Fehler, ohne Meldung. Weiss der Server es, kann er stattdessen
    #: die Ersatztaste anfordern.
    actions: frozenset = frozenset()

    def send(self, payload: dict) -> None:
        self.outbox.put(json.dumps(payload))


class TvService:
    """Haelt die Senderliste und die verbundenen Portalseiten."""

    def __init__(self, store: ChannelStore | None = None) -> None:
        self.store = store or ChannelStore()
        self._displays: dict[int, Display] = {}
        self._next_id = 1
        self._lock = threading.Lock()
        #: Zuletzt gespielter Sender, damit das Portal ihn beim Start
        #: wieder aufnehmen kann.
        self._last_channel = ""

    # --- Senderliste ---------------------------------------------------------

    def reload(self) -> None:
        self.store.load()

    @property
    def channels(self):
        return self.store.channels

    def find(self, name: str):
        return self.store.find(name)

    def as_dict(self, include_hidden: bool = False) -> dict:
        return self.store.as_dict(include_hidden)

    # --- Portalseiten --------------------------------------------------------

    def attach_display(self) -> Display:
        """Eine Portalseite anmelden."""
        with self._lock:
            display = Display(id=self._next_id)
            self._next_id += 1
            self._displays[display.id] = display
        log.info("Portalseite %d verbunden (%d insgesamt)", display.id, len(self._displays))
        return display

    def detach_display(self, display: Display) -> None:
        with self._lock:
            self._displays.pop(display.id, None)
        log.info("Portalseite %d getrennt", display.id)

    @property
    def display_count(self) -> int:
        with self._lock:
            return len(self._displays)

    def broadcast(self, payload: dict) -> int:
        """Befehl an alle Portalseiten schicken; gibt die Anzahl zurueck."""
        with self._lock:
            displays = list(self._displays.values())
        for display in displays:
            display.send(payload)
        return len(displays)

    def kann(self, action: str) -> bool:
        """Versteht mindestens eine Portalseite diesen Befehl?

        Hat noch keine Seite ihre Faehigkeiten gemeldet, wird "ja" geraten -
        eine aeltere Fassung soll dadurch nicht schlechter dastehen als
        vorher.
        """
        with self._lock:
            displays = list(self._displays.values())
        if not displays:
            return False
        bekannt = [d for d in displays if d.actions]
        if not bekannt:
            return True
        return any(action in d.actions for d in bekannt)

    def switch_to(self, name: str) -> tuple[bool, str]:
        """Sender umschalten.

        Gibt (Erfolg, Meldung) zurueck, damit die Oberflaeche dem Anwender
        sagen kann, woran es lag.
        """
        channel = self.find(name)
        if channel is None:
            return False, f"Sender {name!r} steht nicht in der Liste"
        if self.display_count == 0:
            return False, "Keine Portalseite offen - /tv auf dem PC oeffnen"

        if channel.status == "dead":
            # Nicht blockieren - vielleicht laeuft er wieder. Aber sagen, was
            # der letzte Prueflauf ergeben hat, statt den Anwender vor ein
            # schwarzes Bild zu setzen.
            log.info("Sender %s galt zuletzt als nicht erreichbar (%s)",
                     channel.name, channel.error)

        self.broadcast({"t": "play", "name": channel.name, "url": channel.url})
        with self._lock:
            self._last_channel = channel.name
            for display in self._displays.values():
                display.channel = channel.name
        return True, f"Schalte auf {channel.name}"

    def current_channel(self) -> str:
        with self._lock:
            for display in self._displays.values():
                if display.channel:
                    return display.channel
        return ""

    @property
    def last_channel(self) -> str:
        with self._lock:
            return self._last_channel

    def remember(self, name: str) -> None:
        """Merken, was das Portal gerade spielt."""
        with self._lock:
            self._last_channel = name

    def status(self) -> dict:
        return {
            "channels": len(self.store.channels),
            "displays": self.display_count,
            "current": self.current_channel() or self._last_channel,
            "scan": self.store.scan_status(),
        }
