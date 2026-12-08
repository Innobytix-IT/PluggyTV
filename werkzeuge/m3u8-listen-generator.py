import os
import re
import threading
from urllib.parse import urlparse
import requests

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

# Standard-Browser-Header gegen simple Bot-Filter
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# Welcher Sendername zu welcher Adresse gehoert.
#
# Ohne Eintrag nimmt _get_channel_name() den Seitentitel und schneidet
# ihn am ersten Bindestrich ab. Das ergab am 07.12.2026 Namen wie
# "RTL Live Stream Kostenlos Ohne Anmeldung" - und aus "N-TV Live
# Stream..." wurde schlicht "N". Solche Namen passen auf keinen Eintrag
# der Senderliste: Beim Einlesen entstuenden Dubletten statt
# Aktualisierungen.
#
# DIE REIHENFOLGE ZAEHLT. Geprueft wird mit "Schluessel kommt in der
# Adresse vor", und der erste Treffer gewinnt. "rtl-live" steckt auch in
# "super-rtl-live" - der laengere Schluessel muss deshalb oben stehen.
# Dasselbe gilt fuer kabel-1 / kabel-1-doku.
NAME_MAPPING = {
    # Erst die langen, sonst schnappt der kuerzere zu.
    "super-rtl-live": "SUPER RTL",
    "rtl-nitro-tv": "RTL NITRO",
    "rtl2-live": "RTL ZWEI",
    "rtl-live": "RTL",
    "prosieben-maxx-tv": "ProSieben MAXX",
    "kabel-1-doku": "Kabel Eins Doku",
    "kabel-1": "Kabel Eins",
    "sat1-gold": "SAT.1 Gold",
    "sat-1": "SAT.1",
    # Der Rest ist eindeutig.
    "n-tv-live": "ntv",
    "pro7": "ProSieben",
    "vox": "VOX",
    "tlc": "TLC",
    "dmax": "DMAX",
    "sixx": "sixx",
    "tele-5": "Tele 5",
    "comedy-central": "Comedy Central",
    "disney-channel": "Disney Channel",
    "bibeltv": "Bibel TV",
    "weltderwunder": "Welt der Wunder",
}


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

    def _get_channel_name(self, url, html_content):
        url_lower = url.lower()
        for key, name in NAME_MAPPING.items():
            if key in url_lower:
                return name

        title_match = re.search(
            r"<title[^>]*>(.*?)</title>", html_content, re.IGNORECASE | re.DOTALL
        )
        if title_match:
            title = title_match.group(1).strip()
            cleaned = re.split(r"[|\-–—:]", title)[0].strip()
            if cleaned:
                return cleaned

        return urlparse(url).netloc.replace("www.", "")

    def _extract_m3u8(self, html_content):
        pattern = r'(https?://[^"\'\s<>]+\.m3u8(?:\?[^"\'\s<>]*)?)'
        matches = re.findall(pattern, html_content)
        if not matches:
            return None
        clean_urls = [m.replace(r"\/", "/") for m in matches]
        return clean_urls[0]

    def _live_rand(self, url):
        """Gibt es neben der gefundenen Adresse einen Live-Rand?

        Am 08.12.2026 lieferten alle Seiten von 2ix2 nur noch
        ".../rewind-600.m3u8" - den laufenden Strom, aber um 600 Sekunden
        zurueckversetzt. Gemessen: das neueste Segment war 605 s alt.

        Auf demselben Pfad lag aber ein "index.m3u8" mit 28 s Rueckstand,
        also dem normalen HLS-Puffer. Die Seite verlinkt es nicht; im
        Quelltext steht genau eine Adresse, und das ist die
        zurueckversetzte. Auswaehlen laesst sich da nichts - man muss
        danebengreifen.

        Deshalb diese Regel: Endet die gefundene Adresse nicht auf
        index.m3u8, wird index.m3u8 im selben Pfad einmal angefragt. Nur
        wenn das mit einer gueltigen Playlist antwortet, wird getauscht.
        Sonst bleibt alles, wie es war - geraten wird nichts.
        """
        if url.rsplit("?", 1)[0].endswith("/index.m3u8"):
            return url

        kandidat = url.rsplit("/", 1)[0] + "/index.m3u8"
        try:
            antwort = requests.get(kandidat, headers=HEADERS, timeout=10)
        except requests.RequestException:
            return url
        if antwort.status_code != 200:
            return url
        if not antwort.text.lstrip().startswith("#EXTM3U"):
            return url

        self._log(f"  -> Live-Rand daneben gefunden: {kandidat}")
        return kandidat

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

        for url in urls:
            self._log(f"Abruf: {url}")
            try:
                resp = requests.get(url, headers=HEADERS, timeout=10)
                resp.raise_for_status()
                html = resp.text

                channel_name = self._get_channel_name(url, html)
                m3u8_link = self._extract_m3u8(html)

                if m3u8_link:
                    self._log(f"  -> Gefunden ({channel_name}): {m3u8_link}")
                    # Die Seite verlinkt nicht immer den Live-Rand - siehe
                    # _live_rand(). Daneben nachsehen kostet eine Anfrage.
                    m3u8_link = self._live_rand(m3u8_link)
                    entry = f'#EXTINF:-1 group-title="{group_title}",{channel_name}\n{m3u8_link}\n'
                    entries.append(entry)
                else:
                    self._log("  -> Kein direkter .m3u8-Link im Quelltext.")

            except Exception as e:
                self._log(f"  -> Fehler: {e}")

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