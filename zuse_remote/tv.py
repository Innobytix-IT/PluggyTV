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

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Channel:
    """Ein Fernsehsender."""

    name: str
    url: str
    group: str = "Weitere"

    def as_dict(self) -> dict:
        return {"name": self.name, "url": self.url, "group": self.group}


@dataclass
class Display:
    """Eine angemeldete Portalseite - also der Browser auf dem PC."""

    id: int
    outbox: "queue.Queue[str]" = field(default_factory=queue.Queue)
    channel: str = ""

    def send(self, payload: dict) -> None:
        self.outbox.put(json.dumps(payload))


class TvService:
    """Haelt die Senderliste und die verbundenen Portalseiten."""

    def __init__(self, channels_file: Path | None = None) -> None:
        self._channels: list[Channel] = []
        self._displays: dict[int, Display] = {}
        self._next_id = 1
        self._lock = threading.Lock()
        self._file = channels_file
        self.reload()

    # --- Senderliste ---------------------------------------------------------

    def reload(self) -> None:
        """Senderliste aus der JSON-Datei lesen."""
        path = self._file or (Path(__file__).parent / "data" / "channels.json")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            self._channels = [
                Channel(name=c["name"], url=c["url"], group=c.get("group", "Weitere"))
                for c in raw.get("channels", [])
                if c.get("name") and c.get("url")
            ]
            log.info("%d Sender geladen aus %s", len(self._channels), path.name)
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
            log.warning("Senderliste nicht lesbar (%s) - Portal bleibt leer", exc)
            self._channels = []

    @property
    def channels(self) -> list[Channel]:
        return list(self._channels)

    def find(self, name: str) -> Channel | None:
        """Sender ueber den Namen suchen, Gross- und Kleinschreibung egal."""
        needle = (name or "").strip().lower()
        for channel in self._channels:
            if channel.name.lower() == needle:
                return channel
        return None

    def as_dict(self) -> dict:
        groups: dict[str, list[dict]] = {}
        for channel in self._channels:
            groups.setdefault(channel.group, []).append(channel.as_dict())
        return {
            "count": len(self._channels),
            "groups": [{"name": g, "channels": c} for g, c in sorted(groups.items())],
        }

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

        self.broadcast({"t": "play", "name": channel.name, "url": channel.url})
        with self._lock:
            for display in self._displays.values():
                display.channel = channel.name
        return True, f"Schalte auf {channel.name}"

    def current_channel(self) -> str:
        with self._lock:
            for display in self._displays.values():
                if display.channel:
                    return display.channel
        return ""

    def status(self) -> dict:
        return {
            "channels": len(self._channels),
            "displays": self.display_count,
            "current": self.current_channel(),
        }
