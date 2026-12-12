import os
import pathlib
import re
import sys
import threading
from urllib.parse import urlparse

# Die Suchlogik liegt in pluggytv/crawler.py - dieselbe Fassung, die
# auch die Box benutzt, wenn sie eine Quellenliste vom USB-Stick
# abarbeitet. Zwei Abschriften waeren die sicherste Art, sie
# auseinanderlaufen zu lassen.
#
# Das Werkzeug wird als "python werkzeuge/m3u8-listen-generator.py"
# gestartet; dann liegt der Projektordner nicht im Suchpfad.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from pluggytv import crawler            # noqa: E402
from pluggytv.crawler import HEADERS, NAME_MAPPING   # noqa: E402,F401

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText




class StreamCrawlerGUI:

    def __init__(self, root):
        self.root = root
        self.root.title("M3U8 Stream Crawler & Playlist Generator")
        self.root.geometry("750x600")
        self.root.minsize(600, 450)

        self.is_running = False

        self._build_ui()

    def _build_ui(self):
        # 1. Quell-URLs Frame
        url_frame = ttk.LabelFrame(
            self.root,
            text=" 1. Zu durchsuchende URLs (eine URL pro Zeile) ",
            padding=10,
        )
        url_frame.pack(fill=tk.BOTH, expand=False, padx=10, pady=5)

        btn_toolbar = ttk.Frame(url_frame)
        btn_toolbar.pack(fill=tk.X, pady=(0, 5))

        ttk.Button(
            btn_toolbar,
            text="Aus Textdatei laden...",
            command=self._load_from_file,
        ).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(
            btn_toolbar, text="Feld leeren", command=self._clear_urls
        ).pack(side=tk.LEFT)

        self.txt_urls = ScrolledText(url_frame, height=6, wrap=tk.NONE)
        self.txt_urls.pack(fill=tk.BOTH, expand=True)

        # Standard-URLs eintragen
        default_urls = (
            "https://www.bibeltv.de/livestreams/bibel-tv\n"
            "https://www.weltderwunder.de/live-tv/\n"
        )
        self.txt_urls.insert(tk.END, default_urls)

        # 2. Ausgabeeinstellungen Frame
        opt_frame = ttk.LabelFrame(
            self.root, text=" 2. Ausgabeeinstellungen ", padding=10
        )
        opt_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(opt_frame, text="Group-Title:").grid(
            row=0, column=0, sticky=tk.W, pady=2
        )
        self.ent_group = ttk.Entry(opt_frame, width=20)
        self.ent_group.insert(0, "Privat")
        self.ent_group.grid(row=0, column=1, sticky=tk.W, padx=5, pady=2)

        ttk.Label(opt_frame, text="Zieldatei:").grid(
            row=1, column=0, sticky=tk.W, pady=2
        )
        self.ent_output = ttk.Entry(opt_frame, width=45)
        self.ent_output.insert(0, os.path.abspath("Senderliste.txt"))
        self.ent_output.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=2)

        ttk.Button(opt_frame, text="Durchsuchen...", command=self._save_as).grid(
            row=1, column=2, padx=5, pady=2
        )
        opt_frame.columnconfigure(1, weight=1)

        # 3. Steuerungsbuttons & Fortschritt
        action_frame = ttk.Frame(self.root, padding=5)
        action_frame.pack(fill=tk.X, padx=10)

        self.btn_start = ttk.Button(
            action_frame,
            text="Crawler starten",
            command=self._start_crawling_thread,
        )
        self.btn_start.pack(side=tk.LEFT, padx=5)

        self.progress = ttk.Progressbar(action_frame, mode="indeterminate")
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)

        # 4. Log-Ausgabe
        log_frame = ttk.LabelFrame(
            self.root, text=" 3. Protokoll ", padding=10
        )
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.txt_log = ScrolledText(
            log_frame, state=tk.DISABLED, bg="#f5f5f5", wrap=tk.WORD
        )
        self.txt_log.pack(fill=tk.BOTH, expand=True)

    def _log(self, message):
        """Thread-sichere Protokollausgabe im Log-Fenster."""
        self.root.after(0, self._append_log, message)

    def _append_log(self, message):
        self.txt_log.config(state=tk.NORMAL)
        self.txt_log.insert(tk.END, message + "\n")
        self.txt_log.see(tk.END)
        self.txt_log.config(state=tk.DISABLED)

    def _load_from_file(self):
        filepath = filedialog.askopenfilename(
            title="URL-Liste öffnen",
            filetypes=[("Textdateien", "*.txt"), ("Alle Dateien", "*.*")],
        )
        if filepath:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            self.txt_urls.delete("1.0", tk.END)
            self.txt_urls.insert(tk.END, content)
            self._log(f"URLs aus '{filepath}' geladen.")

    def _clear_urls(self):
        self.txt_urls.delete("1.0", tk.END)

    def _save_as(self):
        filepath = filedialog.asksaveasfilename(
            title="Senderliste speichern unter",
            defaultextension=".txt",
            filetypes=[
                ("M3U Playlist / Text", "*.txt *.m3u"),
                ("Alle Dateien", "*.*"),
            ],
        )
        if filepath:
            self.ent_output.delete(0, tk.END)
            self.ent_output.insert(0, filepath)

    # Hier standen bis zum 12.12.2026 drei Methoden, die sendername(),
    # playlist_finden() und live_rand() einzeln aufriefen - Reste des
    # Umbaus, der die Suchlogik ins Modul verlegte. Aufgerufen hat sie
    # niemand mehr.
    #
    # Entfernt, weil sie eine Falle waren: Sie sahen aus wie die
    # Verarbeitungskette des Werkzeugs, umgingen aber genau das, was
    # eine_seite() leistet - mehrere Kandidaten der Reihe nach, und
    # jeden daraufhin nachgefragt, ob er ueberhaupt etwas liefert. Wer
    # sie wieder angeschlossen haette, waere beim Verhalten von
    # vorgestern gelandet, und zwar unbemerkt.
    #
    # Gesucht wird ueber crawler.durchlauf() - dieselbe Zeile, die auch
    # die Box aufruft.

    def _start_crawling_thread(self):
        if self.is_running:
            return

        urls = [
            line.strip()
            for line in self.txt_urls.get("1.0", tk.END).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]

        if not urls:
            messagebox.showwarning(
                "Keine URLs", "Bitte mindestens eine gültige URL angeben."
            )
            return

        output_path = self.ent_output.get().strip()
        if not output_path:
            messagebox.showwarning(
                "Keine Zieldatei", "Bitte einen Zielpfad angeben."
            )
            return

        group_title = self.ent_group.get().strip() or "Privat"

        self.is_running = True
        self.btn_start.config(state=tk.DISABLED)
        self.progress.start(10)

        # Hintergrund-Thread starten
        worker = threading.Thread(
            target=self._run_crawler,
            args=(urls, output_path, group_title),
            daemon=True,
        )
        worker.start()

    def _run_crawler(self, urls, output_path, group_title):
        self._log(f"=== Starte Crawl-Vorgang für {len(urls)} URLs ===")

        header_template = (
            "#EXTM3U\n"
            "# Private Senderliste fuer PluggyTV.\n"
            "#\n"
            "# Nach \"privat.m3u\" in das Datenverzeichnis legen:\n"
            "#   Entwicklungsrechner:  D:\\Projekt_Surface_Fernbedienung\\OpenTV\\privat.m3u\n"
            "#   Box:                  /home/pluggy/pluggytv/privat.m3u\n"
            "#\n"
            "# Format je Sender: eine #EXTINF-Zeile, darunter die nackte Adresse.\n"
            "# Der Name ist alles nach dem letzten Komma, group-title ist die Gruppe\n"
            "# in der Senderliste.\n\n"
        )

        entries = []

        def melden(nummer, gesamt, ergebnis):
            self._log(f"Abruf ({nummer}/{gesamt}): {ergebnis['quelle']}")
            if ergebnis["url"]:
                self._log(f"  -> Gefunden ({ergebnis['name']}): {ergebnis['url']}")
            else:
                self._log(f"  -> {ergebnis['fehler']}")

        for ergebnis in crawler.durchlauf(urls, melder=melden):
            if not ergebnis["url"]:
                continue
            entries.append(
                f'#EXTINF:-1 group-title="{group_title}",{ergebnis["name"]}\n'
                f'{ergebnis["url"]}\n'
            )

        # Schreiben der Datei
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(header_template)
                f.write("\n".join(entries))
            self._log(
                f"\n[OK] Fertig! {len(entries)} Sender erfolgreich in '{output_path}' gespeichert."
            )
        except Exception as e:
            self._log(f"\n[Fehler beim Schreiben der Datei]: {e}")

        # UI zurücksetzen
        self.root.after(0, self._crawler_finished)

    def _crawler_finished(self):
        self.is_running = False
        self.progress.stop()
        self.btn_start.config(state=tk.NORMAL)


if __name__ == "__main__":
    root = tk.Tk()
    app = StreamCrawlerGUI(root)
    root.mainloop()