"""Zeigt die Kopplungs-PIN gross auf dem Fernsehbild - und raeumt sie weg,
sobald gekoppelt wurde.

    .venv/bin/python werkzeuge/pin-zeigen.py

BEHELF, kein Dauerzustand. Richtig waere, dass das Portal die Einblendung
selbst uebernimmt; im Server ist sie als "Kopplungseinblendung" bereits
angedacht.

Warum es ihn braucht: Die Fernbedienung sagt bei falscher PIN "Die PIN
steht im Konsolenfenster des Servers." Auf dem Surface stimmte das. Eine
Fernsehbox hat aber kein Konsolenfenster - sie startet direkt ins Bild.
Wer koppeln will, kommt an die Nummer ueberhaupt nicht heran. Und wer in
den Einstellungen versehentlich auf "Abmelden" tippt, sperrt sich damit
ohne Tastatur am Geraet endgueltig aus.

Auf eine feste Anzeigedauer zu setzen waere falsch - niemand will nach dem
Koppeln noch zwei Minuten auf eine Zahl starren, die er nicht mehr
braucht. Das Anlernen hinterlaesst einen Eintrag in geraete.json; sobald
der da ist, verschwindet das Fenster. Genau so macht es ein Fernseher
auch. Der Hinweis kam vom Anwender.
"""

from __future__ import annotations

import json
import pathlib
import tkinter as tk

ORDNER = pathlib.Path.home() / "pluggytv"
GERAETE = ORDNER / "geraete.json"


def gekoppelt() -> bool:
    """Ist mindestens ein Geraet angelernt?

    Abmelden hinterlaesst eine leere Liste, nicht etwa gar keine Datei -
    deshalb genuegt es nicht, auf ihr Vorhandensein zu pruefen.
    """
    try:
        daten = json.loads(GERAETE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if isinstance(daten, dict):
        daten = daten.get("geraete") or daten.get("devices") or list(daten.values())
    return bool(daten)


pin = json.loads((ORDNER / "config.json").read_text(encoding="utf-8"))["security"]["pin"]

fenster = tk.Tk()
fenster.title("PluggyTV koppeln")
fenster.attributes("-fullscreen", True)
fenster.configure(bg="#111111")

tk.Label(fenster, text="Fernbedienung koppeln", font=("DejaVu Sans", 40),
         fg="#00c8d7", bg="#111111").pack(pady=(140, 20))
tk.Label(fenster, text=pin, font=("DejaVu Sans Mono", 150, "bold"),
         fg="#ffffff", bg="#111111").pack(pady=20)
hinweis = tk.Label(fenster, text="Am Handy eingeben.", font=("DejaVu Sans", 22),
                   fg="#888888", bg="#111111")
hinweis.pack(pady=40)


def nachsehen() -> None:
    if gekoppelt():
        hinweis.configure(text="Gekoppelt.", fg="#5fd35f")
        fenster.after(900, fenster.destroy)   # kurz stehen lassen, dann weg
        return
    fenster.after(500, nachsehen)


fenster.bind("<Escape>", lambda e: fenster.destroy())
fenster.after(500, nachsehen)
fenster.after(600000, fenster.destroy)        # Notbremse nach zehn Minuten
fenster.mainloop()
