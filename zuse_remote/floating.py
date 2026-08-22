"""Schwebender Umschaltknopf, immer im Vordergrund.

Nachbau von ``Zusatzscripte\\Scripts\\Floating_Button.ps1``: ein kleines
randloses Fenster in der Ecke, das per Fingertipp zwischen Fernsehmodus und
Normalbetrieb umschaltet.

Wozu das gut ist - und warum die Ecke keine Geschmacksfrage ist
---------------------------------------------------------------

Das Surface haengt an der Wand neben dem Fernseher. Im Fernsehmodus wird sein
eigenes Display abgeschaltet, damit das helle Rechteck neben dem Fernsehbild
nicht stoert. **Der Touchscreen bleibt dabei aber aktiv.** Windows bildet
seine Beruehrungen auf den verbleibenden Desktop ab - also auf den Fernseher.

Dadurch kann man auf das dunkle, scheinbar tote Glas tippen und trifft
trotzdem den Knopf. Man sieht ihn nicht, man weiss nur, wo er ist: in der
Ecke. Ein Tipp dorthin, und das Surface-Display kommt zurueck.

Daraus folgt eine harte Anforderung: **der Knopf muss nach dem Umschalten in
derselben Ecke liegen.** Wenn das Surface-Display ausgeht, schrumpft der
Desktop - aus 3840 Pixeln Breite werden 1920. Ein Fenster auf einer fest
ausgerechneten Koordinate klebt dann irgendwo in der Mitte, und der blinde
Tipp in die Ecke geht ins Leere. Deshalb wird die Position als Anteil der
Bildschirmflaeche gemerkt und nach jeder Aenderung neu gesetzt.

Weiteres gegenueber der PowerShell-Fassung
------------------------------------------

* **Ein Prozess statt drei.** Frueher startete der Knopf bei jedem Tipp per
  ``Start-Process`` eine neue PowerShell, die ihrerseits den Zustand aus einer
  Datei unter %TEMP% las. Blieb diese Datei nach einem Absturz liegen, tat der
  naechste Tipp das Falsche. Hier gibt es einen Prozess und einen Zustand.
* **Der Knopf zeigt, was Sache ist.** Vorher stand immer nur "TV" darauf, egal
  in welchem Modus man gerade war.
* **Im Fernsehmodus wird er blass.** Dann liegt er ja auf dem Fernsehbild, wo
  er niemanden interessiert - getippt wird ohnehin blind auf das dunkle Glas.
* **Auch vom Handy schaltbar.** Knopf und Fernbedienung greifen auf denselben
  DisplayController zu und zeigen beide denselben Zustand.
* **Verschiebbar**, wobei die neue Stelle ebenfalls als Anteil gemerkt wird.

tkinter gehoert zur Standardausstattung von Python, es kommt also keine
weitere Abhaengigkeit dazu.
"""

from __future__ import annotations

import logging
import sys
import threading

log = logging.getLogger(__name__)


class FloatingButton:
    """Kleines Fenster, das immer obenauf liegt und die Anzeige umschaltet."""

    #: Kantenlaenge in Pixeln. 60 wie im Vorgaenger - gross genug fuer den
    #: Finger auf einem Touchscreen.
    SIZE = 60

    #: Abstand zum Bildschirmrand.
    MARGIN = 12

    COLOR_NORMAL = "#2c2c2c"     # unauffaelliges Dunkelgrau wie frueher
    COLOR_TV = "#00bcd4"         # im Fernsehmodus, aber stark durchscheinend
    COLOR_TEXT = "#ffffff"
    COLOR_TEXT_TV = "#000000"

    #: Deckkraft im Normalbetrieb - sichtbar, aber zurueckhaltend.
    ALPHA_NORMAL = 0.85

    #: Deckkraft im Fernsehmodus. Dann liegt der Knopf auf dem Fernsehbild;
    #: getippt wird ohnehin blind auf das dunkle Surface-Glas, also darf er
    #: hier kaum noch auffallen.
    ALPHA_TV = 0.30

    def __init__(self, controller, watcher=None, position: str = "top-left",
                 offset: tuple[int, int] | None = None) -> None:
        self._controller = controller
        self._watcher = watcher
        self._position = position
        self._offset = offset

        self._root = None
        self._button = None
        self._drag_start: tuple[int, int] | None = None
        self._dragged = False
        self._closing = False

        #: Sollposition als Anteil der Bildschirmflaeche (0 bis 1). Nur so
        #: landet der Knopf nach einem Wechsel der Anzeigekonfiguration wieder
        #: in derselben Ecke - siehe Modulbeschreibung.
        #: Voreinstellung oben links, weil rechts die Senderliste des
        #: TV-Portals liegt.
        self._anchor: tuple[float, float] = (0.0, 0.0)

        #: Zuletzt gesehene Bildschirmgroesse, um Aenderungen zu bemerken.
        self._last_screen: tuple[int, int] = (0, 0)

    # --- Aufbau -------------------------------------------------------------

    def build(self) -> bool:
        """Fenster erzeugen. Gibt False zurueck, wenn tkinter nicht kann."""
        try:
            import tkinter as tk
        except ImportError:
            log.warning("tkinter fehlt - kein schwebender Knopf. "
                        "Unter Linux nachinstallieren: python3-tk")
            return False

        try:
            root = tk.Tk()
        except Exception as exc:
            # Passiert etwa, wenn der Dienst ohne grafische Sitzung laeuft.
            log.warning("Kein Fenster moeglich (%s) - Knopf wird uebersprungen", exc)
            return False

        root.title("ZuseRemote")
        root.overrideredirect(True)          # kein Rahmen, keine Titelleiste
        root.attributes("-topmost", True)    # immer im Vordergrund
        root.resizable(False, False)

        self._root = root
        self._anchor = self._initial_anchor(root)
        self._apply_anchor()

        button = tk.Label(
            root, text="TV", bg=self.COLOR_NORMAL, fg=self.COLOR_TEXT,
            font=("Segoe UI", 15, "bold"), cursor="hand2",
        )
        button.pack(fill="both", expand=True)

        # Ziehen und Tippen unterscheiden: erst beim Loslassen entscheiden,
        # ob es ein Tipp war oder eine Verschiebung.
        button.bind("<ButtonPress-1>", self._on_press)
        button.bind("<B1-Motion>", self._on_drag)
        button.bind("<ButtonRelease-1>", self._on_release)

        self._button = button

        self._controller.add_listener(self._on_state_changed)
        self._refresh()

        # Regelmaessig nachfassen: der Zustand kann sich auch ohne Zutun des
        # Knopfes aendern - vom Handy aus oder weil der Waechter
        # zurueckgeschaltet hat.
        self._tick()
        return True

    def _initial_anchor(self, root) -> tuple[float, float]:
        """Sollposition als Anteil der Bildschirmflaeche bestimmen."""
        width = max(1, root.winfo_screenwidth())
        height = max(1, root.winfo_screenheight())

        if self._offset:
            return (self._offset[0] / width, self._offset[1] / height)

        return {
            "top-right": (1.0, 0.0),
            "top-left": (0.0, 0.0),
            "bottom-right": (1.0, 1.0),
            "bottom-left": (0.0, 1.0),
        }.get(self._position, (1.0, 0.0))

    def _anchor_to_pixels(self) -> tuple[int, int]:
        """Anteil in echte Koordinaten umrechnen, immer im sichtbaren Bereich."""
        width = self._root.winfo_screenwidth()
        height = self._root.winfo_screenheight()

        # Unten mehr Luft lassen - dort sitzt die Taskleiste.
        rechts = max(self.MARGIN, width - self.SIZE - self.MARGIN)
        unten = max(self.MARGIN, height - self.SIZE - self.MARGIN * 4)

        x = round(self._anchor[0] * rechts)
        y = round(self._anchor[1] * unten)
        return (min(rechts, max(self.MARGIN, x)),
                min(unten, max(self.MARGIN, y)))

    def _apply_anchor(self) -> None:
        """Fenster an die Sollposition setzen."""
        if self._root is None:
            return
        x, y = self._anchor_to_pixels()
        self._root.geometry(f"{self.SIZE}x{self.SIZE}+{x}+{y}")
        self._last_screen = (self._root.winfo_screenwidth(),
                             self._root.winfo_screenheight())

    def _reposition_if_screen_changed(self) -> None:
        """Nach einer Aenderung der Anzeige zurueck in die Ecke.

        Der wichtigste Handgriff im ganzen Modul: schaltet das Surface-Display
        ab, schrumpft der Desktop von 3840 auf 1920 Pixel. Ohne diese Korrektur
        bliebe das Fenster auf seiner alten Koordinate stehen - mitten im Bild
        statt in der Ecke -, und der blinde Tipp auf das dunkle Glas ginge ins
        Leere.
        """
        if self._root is None:
            return
        jetzt = (self._root.winfo_screenwidth(), self._root.winfo_screenheight())
        if jetzt != self._last_screen:
            log.info("Bildschirmgroesse geaendert (%dx%d -> %dx%d) - "
                     "Knopf zurueck in die Ecke",
                     *self._last_screen, *jetzt)
            self._apply_anchor()

    # --- Bedienung ----------------------------------------------------------

    def _on_press(self, event) -> None:
        self._drag_start = (event.x_root, event.y_root)
        self._dragged = False

    def _on_drag(self, event) -> None:
        if self._drag_start is None or self._root is None:
            return
        dx = event.x_root - self._drag_start[0]
        dy = event.y_root - self._drag_start[1]
        # Erst ab einer gewissen Strecke als Verschieben werten - ein Finger
        # wackelt beim Tippen immer ein wenig.
        if abs(dx) < 8 and abs(dy) < 8:
            return
        self._dragged = True
        self._root.geometry(f"+{self._root.winfo_x() + dx}+{self._root.winfo_y() + dy}")
        self._drag_start = (event.x_root, event.y_root)

    def _on_release(self, event) -> None:
        if self._dragged:
            self._dragged = False
            self._drag_start = None
            if self._root is not None:
                # Die neue Stelle ebenfalls als Anteil merken, damit sie einen
                # Wechsel der Anzeigekonfiguration uebersteht.
                rechts = max(1, self._root.winfo_screenwidth() - self.SIZE - self.MARGIN)
                unten = max(1, self._root.winfo_screenheight() - self.SIZE - self.MARGIN * 4)
                self._anchor = (
                    min(1.0, max(0.0, self._root.winfo_x() / rechts)),
                    min(1.0, max(0.0, self._root.winfo_y() / unten)),
                )
                self._last_screen = (self._root.winfo_screenwidth(),
                                     self._root.winfo_screenheight())
                log.info("Knopf verschoben auf %d,%d (Anteil %.2f/%.2f)",
                         self._root.winfo_x(), self._root.winfo_y(), *self._anchor)
            return

        self._drag_start = None
        self.toggle()

    def toggle(self) -> None:
        """Umschalten. Laeuft im Hintergrund, damit der Knopf nicht einfriert."""
        def worker():
            if self._watcher is not None:
                self._watcher.settle()
            self._controller.toggle()
            if self._watcher is not None:
                self._watcher.settle()

        threading.Thread(target=worker, name="display-toggle", daemon=True).start()
        self._flash()

    # --- Darstellung --------------------------------------------------------

    def _flash(self) -> None:
        """Kurze Rueckmeldung, dass der Tipp angekommen ist."""
        if self._button is None:
            return
        self._button.configure(text="…")

    def _on_state_changed(self, in_tv_mode: bool) -> None:
        # Kommt aus einem fremden Thread; tkinter darf nur aus seinem eigenen
        # bedient werden - deshalb ueber after() einreihen.
        if self._root is not None and not self._closing:
            try:
                self._root.after(0, self._refresh)
            except Exception:
                pass

    def _refresh(self) -> None:
        if self._button is None:
            return
        tv = self._controller.in_tv_mode
        self._button.configure(
            text="TV" if not tv else "PC",
            bg=self.COLOR_TV if tv else self.COLOR_NORMAL,
            fg=self.COLOR_TEXT_TV if tv else self.COLOR_TEXT,
        )
        try:
            # Im Fernsehmodus liegt der Knopf auf dem Fernsehbild - dort soll
            # er kaum auffallen. Getippt wird ohnehin blind auf das dunkle
            # Surface-Glas, sichtbar muss er dafuer nicht sein.
            self._root.attributes("-alpha",
                                  self.ALPHA_TV if tv else self.ALPHA_NORMAL)
        except Exception:
            pass

    def _tick(self) -> None:
        if self._root is None or self._closing:
            return
        self._refresh()
        # Zurueck in die Ecke, falls sich die Anzeige geaendert hat.
        self._reposition_if_screen_changed()
        # Immer obenauf bleiben: manche Vollbildanwendungen draengen sich
        # sonst davor.
        try:
            self._root.attributes("-topmost", True)
        except Exception:
            pass
        self._root.after(1000, self._tick)

    # --- Lebenszyklus -------------------------------------------------------

    def run(self) -> None:
        """Fensterschleife - blockiert und gehoert auf den Hauptthread.

        Unter macOS besteht tkinter darauf; unter Windows und Linux ist es
        ebenfalls die saubere Loesung. Der Webserver laeuft deshalb in einem
        Nebenthread.
        """
        if self._root is None:
            return
        try:
            self._root.mainloop()
        except KeyboardInterrupt:
            pass
        finally:
            self._closing = True

    def close(self) -> None:
        self._closing = True
        if self._root is not None:
            try:
                self._root.after(0, self._root.destroy)
            except Exception:
                pass


def is_available() -> bool:
    """Laesst sich hier ueberhaupt ein Fenster anzeigen?"""
    try:
        import tkinter  # noqa: F401
    except ImportError:
        return False
    if sys.platform.startswith("linux"):
        import os
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True
