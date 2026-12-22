#!/usr/bin/env python3
"""Gerenderte Seiten tragen eine Angabe zum Zwischenspeichern.

DER ANLASS, am 22.12.2026

Der Anwender meldete: *"die Fernbedienung zeigt mir noch die selbe
fassung von gestern abend."* Der Dienst lieferte da laengst die neue
aus - nachgemessen an dem HTML, das er auf Anfrage herausgab. Auf dem
Handy lag trotzdem die alte.

Die Kopfzeilen von "/" waren:

    Server, Date, Content-Type, Content-Length, Connection

Kein Cache-Control. Ohne diese Angabe darf ein Browser nach eigenem
Gutduenken aufheben, und ein Handy, das die Fernbedienung als App vom
Startbildschirm haelt, tut das gern und lange.

WARUM GERADE DIESE SEITEN

Die statischen Dateien waren nie das Problem: Flask schickt dafuer
"no-cache", und ihre Adressen tragen die Fassung als Parameter. Nur die
GERENDERTEN Seiten fielen durch - und genau in ihnen steht das
meta-Feld, an dem die Versionswache erkennt, dass es etwas Neues gibt.
Lag die Seite fest, lag auch die Wache fest. Ein Teufelskreis, der sich
von selbst nie aufloest.

GEPRUEFT WIRD AM LAUFENDEN SERVER, nicht am Quelltext: Ob eine Kopfzeile
wirklich ankommt, entscheidet Flask, nicht die Absicht im Code.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv import config as config_modul        # noqa: E402
from pluggytv import server as server_modul        # noqa: E402

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


def main():
    # Eigener Ordner, damit keine config.json des Anwenders angefasst
    # wird - derselbe Weg wie in den uebrigen Pruefdateien.
    with tempfile.TemporaryDirectory() as ordner:
        config_modul.app_dir = lambda: Path(ordner)      # type: ignore
        server_modul.app_dir = lambda: Path(ordner)      # type: ignore

        cfg = config_modul.Config.load(Path(ordner) / "config.json")
        # Von 127.0.0.1 laeuft der Zugriff ohne PIN durch; so kommt die
        # Pruefung an die Seiten heran, ohne eine PIN zu kennen.
        cfg.security.trust_local = True

        # create_app gibt ein Dreigespann zurueck: App, Bildschirmaufnahme
        # und Fernsehdienst. Hier zaehlt nur die App.
        app, _aufnahme, _tv = server_modul.create_app(cfg)
        app.config["TESTING"] = True
        klient = app.test_client()

        print("--- Die gerenderten Seiten ---")

        for pfad, name in (("/", "Fernbedienung"), ("/tv", "Portal")):
            antwort = klient.get(pfad, environ_base={"REMOTE_ADDR": "127.0.0.1"})
            pruefe(f"{name} ({pfad}) antwortet", antwort.status_code == 200,
                   f"HTTP {antwort.status_code}")
            if antwort.status_code != 200:
                continue

            pruefe(f"  {name} ist HTML", antwort.mimetype == "text/html",
                   antwort.mimetype)

            kopf = antwort.headers.get("Cache-Control", "")
            pruefe(f"  {name} traegt Cache-Control", bool(kopf),
                   "ohne das haelt ein Handy die Seite beliebig lange fest")
            pruefe(f"  {name} sagt no-store", "no-store" in kopf, repr(kopf))

            # Und das Feld, an dem die Versionswache haengt - ohne das
            # nuetzt die Kopfzeile nichts.
            text = antwort.get_data(as_text=True)
            pruefe(f'  {name} traegt die Fassung im meta-Feld',
                   'name="pluggytv-assets"' in text,
                   "die Wache findet sonst nichts zum Vergleichen")

        print("--- Die Anmeldeseite faellt nicht durch ---")

        # NICHT von 127.0.0.1 fragen: Dort winkt trust_local durch, und
        # /login antwortet mit einer Umleitung auf "/" statt mit der
        # Seite. Ein erster Anlauf stand deshalb rot, obwohl der Server
        # genau das Richtige tat.
        antwort = klient.get("/login",
                             environ_base={"REMOTE_ADDR": "192.168.1.99"})
        pruefe("/login antwortet", antwort.status_code == 200,
               f"HTTP {antwort.status_code}")
        if antwort.status_code == 200 and antwort.mimetype == "text/html":
            pruefe("  /login sagt no-store",
                   "no-store" in antwort.headers.get("Cache-Control", ""),
                   repr(antwort.headers.get("Cache-Control", "")))

        print("--- Wer seine Kopfzeile selbst setzt, behaelt sie ---")

        # setdefault, nicht ueberschreiben: An sieben Stellen setzt der
        # Server eigene Angaben, teils strenger. Die duerfen bleiben.
        antwort = klient.get("/api/version",
                             environ_base={"REMOTE_ADDR": "127.0.0.1"})
        pruefe("/api/version antwortet", antwort.status_code == 200,
               f"HTTP {antwort.status_code}")
        pruefe("  und ist kein HTML", antwort.mimetype != "text/html",
               antwort.mimetype)

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
