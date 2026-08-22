"""Waechter fuer die Anzeigekonfiguration.

Sieht in regelmaessigen Abstaenden nach, ob sich an den aktiven Anschluessen
etwas geaendert hat, und laesst den DisplayController entscheiden, ob deshalb
zurueckgeschaltet werden muss.

Bewusst ein eigenes kleines Modul: im Vorgaengerprojekt steckte diese Aufgabe
in derselben Datei wie das Umschalten selbst, weshalb jeder Versuch, die
Erkennung zu reparieren, eine komplette neue Skriptfassung nach sich zog -
``Toggle_Surface_Final``, ``_Final2``, ``_ROBUST``, ``_WMI_LOGGED``, ``_Smart``,
``_Smart_V2``.
"""

from __future__ import annotations

import logging
import threading

from .display import DisplayController

log = logging.getLogger(__name__)


class DisplayWatcher:
    """Beobachtet die Anzeigen, solange der Fernsehmodus aktiv ist."""

    #: Abstand zwischen zwei Blicken. Zwei Sekunden reichen voellig: schaltet
    #: sich der Fernseher ab, darf das Notebook-Display ruhig zwei Sekunden
    #: spaeter zurueckkommen. Haeufiger nachzusehen braeuchte niemand.
    INTERVAL = 2.0

    #: So lange nach dem Umschalten wird nicht hingesehen. Windows braucht
    #: einen Moment, bis die neue Konfiguration steht - ohne diese Ruhezeit
    #: schnappt die Erkennung waehrend des Umschaltens zu. Das alte Skript
    #: hatte dafuer 10 Sekunden Start-Sleep, was sich am Ende trotzdem nicht
    #: gerettet hat, weil die eigentliche Pruefung falsch war.
    SETTLE = 3.0

    def __init__(self, controller: DisplayController) -> None:
        self._controller = controller
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._settle_until = 0.0

    def start(self) -> None:
        if self._thread is not None or not self._controller.supported:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="display-watcher",
                                        daemon=True)
        self._thread.start()
        log.debug("Anzeigewaechter gestartet")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None

    def settle(self) -> None:
        """Nach dem Umschalten kurz nicht hinsehen."""
        import time
        self._settle_until = time.monotonic() + self.SETTLE

    def _loop(self) -> None:
        import time

        while not self._stop.wait(self.INTERVAL):
            if not self._controller.in_tv_mode:
                continue
            if time.monotonic() < self._settle_until:
                continue
            try:
                self._controller.on_display_change()
            except Exception as exc:
                log.warning("Anzeigepruefung fehlgeschlagen: %s", exc)
