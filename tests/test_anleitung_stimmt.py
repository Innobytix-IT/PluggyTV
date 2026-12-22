#!/usr/bin/env python3
"""Was im Begleitblatt steht, gibt es auch wirklich.

DER ANLASS, am 22.12.2026

Der Anwender denkt ueber Testnutzer nach: Freunde, die die Box
ausprobieren. Dafuer gab es nichts zu lesen - README, NEUE-BOX.md und
UMZUG-NACH-DEBIAN.md richten sich alle an den, der die Box AUFSETZT.
Wer eine fertige Box in die Hand gedrueckt bekommt, stand ohne alles
da.

WARUM DIESE PRUEFUNG

Ein Begleitblatt veraltet lautlos. Es steht neben dem Code, niemand
fuehrt es aus, und wenn ein Knopf umbenannt wird, merkt es keiner -
bis ein Testnutzer anruft, weil er "Programm" sucht und "EPG" findet.

Geprueft wird deshalb jede Beschriftung, jeden Knopf und jeden
Ablauf, den das Blatt verspricht, gegen die Vorlagen und den Code.
Nicht gegen meine Erinnerung: Ich habe am selben Tag dreimal nach
erfundenen JSON-Schluesseln gefragt und daraus falsche Schluesse
gezogen.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


def main():
    blatt = (WURZEL / "ANLEITUNG.md").read_text(encoding="utf-8")
    remote = (WURZEL / "pluggytv" / "web" / "templates"
              / "remote.html").read_text(encoding="utf-8")
    tv_html = (WURZEL / "pluggytv" / "web" / "templates"
               / "tv.html").read_text(encoding="utf-8")
    remote_js = (WURZEL / "pluggytv" / "web" / "static" / "js"
                 / "remote.js").read_text(encoding="utf-8")
    server = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")

    print("--- Die sechs Reiter heissen wirklich so ---")

    # Die Beschriftungen aus der Vorlage holen, nicht aus dem Kopf.
    reiter = re.findall(r'class="wort">([^<]+)<', remote)
    pruefe("sechs Reiter gefunden", len(reiter) == 6, repr(reiter))
    for wort in reiter:
        pruefe(f"  '{wort}' steht im Blatt",
               f"**{wort}**" in blatt or f"**{wort}** (☰)" in blatt,
               "Reiter umbenannt, Blatt nicht nachgezogen")

    print("--- Die Knoepfe, die das Blatt nennt ---")

    # Jeder Name hier steht so im Blatt - und muss so in der Vorlage
    # stehen. Wird einer umbenannt, faellt es hier auf.
    knoepfe = {
        "Sender +": remote, "Sender −": remote,
        "Programm": remote, "Aufn.": remote,
        "Suchen": remote, "Verbinden": remote,
        # Die vier hier waren am 22.12.2026 im ersten Entwurf des
        # Blattes aus dem Gedaechtnis geschrieben und ALLE falsch:
        # "PIN am Fernseher zeigen" heisst "Handy verbinden" (und
        # zeigt die PIN gerade nicht - die steht nur am Fernseher),
        # "Box abschalten" heisst "Box herunterfahren", "Ansehen"
        # heisst "Einschalten", und das Schliessen einer App liegt im
        # Maus-Reiter auf ESC, nicht im Menue. Genau dafuer gibt es
        # diese Pruefung.
        "Handy verbinden": remote,
        "Box neu starten": remote, "Box herunterfahren": remote,
        "Kiosk": remote, "ESC": remote,
    }
    for text, quelle in knoepfe.items():
        # &minus; und das Zeichen selbst sind dasselbe fuer den Leser.
        varianten = [text, text.replace("−", "&minus;"),
                     text.replace("−", "-")]
        pruefe(f"  '{text}'", any(v in quelle for v in varianten),
               "nicht in remote.html")
        pruefe(f"    und im Blatt", any(v in blatt for v in varianten))

    print("--- Das Portal zeigt, was das Blatt verspricht ---")

    pruefe("'TV-Portal bereit' steht in tv.html",
           "TV-Portal bereit" in tv_html)
    pruefe("  und im Blatt", "TV-Portal bereit" in blatt)
    pruefe("QR-Code, Adresse und PIN", "QR-Code" in remote
           and "PIN" in remote)
    pruefe("  das Blatt nennt alle drei",
           "QR-Code" in blatt and "PIN" in blatt and "Adresse" in blatt)

    print("--- Die drei Wege im Sendungsfenster ---")

    # AM KNOPF suchen, nicht irgendwo in der Datei.
    #
    # Ein erster Anlauf prueffte nur `wort in tv_html`. Die Gegenprobe
    # "Einschalten -> Ansehen" blieb dann gruen, weil das Wort auch
    # anderswo in der Vorlage steht - in einem Kommentar, einem
    # Titel-Attribut. Geprueft wird jetzt der Knopf selbst.
    knopf_ids = {"Einschalten": "detail-an", "Aufnehmen": "detail-rec",
                 "Erinnern": "detail-merk"}
    for wort, kennung in knopf_ids.items():
        stelle = re.search(rf'id="{kennung}"[^>]*>(.*?)</button>',
                           tv_html, re.S)
        pruefe(f"  Knopf '{kennung}' gibt es", stelle is not None)
        if stelle:
            pruefe(f"    heisst '{wort}'", wort in stelle.group(1),
                   repr(re.sub(r"\s+", " ", stelle.group(1)).strip()[:40]))
        pruefe(f"    und steht so im Blatt", f"**{wort}**" in blatt)

    print("--- Der Programm-Knopf im TV-Reiter ---")

    # Dasselbe hier: "Programm" kommt in remote.html mehrfach vor,
    # unter anderem in Kommentaren. Der KNOPF zaehlt.
    epg = re.search(r'<button[^>]*data-tv="guide"[^>]*>(.*?)</button>',
                    remote, re.S)
    if epg is None:
        epg = re.search(r'<button[^>]*id="btn-guide"[^>]*>(.*?)</button>',
                        remote, re.S)
    pruefe("  es gibt einen Knopf fuer die Programmzeitung",
           epg is not None)
    if epg:
        pruefe("    er heisst 'Programm'", "Programm" in epg.group(1),
               repr(re.sub(r"\s+", " ", epg.group(1)).strip()[:40]))

    print("--- Die Endpunkte, auf die sich das Blatt verlaesst ---")

    fuer_blatt = {
        "/api/wlan": "WLAN einrichten",
        "/api/stick": "Senderliste vom Stick",
        "/api/abschalten": "Box abschalten",
        "/api/recordings": "Aufnahmen",
    }
    for pfad, wofuer in fuer_blatt.items():
        pruefe(f"  {pfad} ({wofuer})", f'"{pfad}"' in server)

    print("--- Was das Blatt ueber das Abschalten sagt ---")

    # Diese Zusagen hat der Anwender heute selbst erlebt - sie muessen
    # stimmen.
    pruefe("Blatt: Abschalten nennt Titel, Sender und Uhrzeit",
           "Titel, Sender und Uhrzeit" in blatt)
    pruefe("  und der Code baut genau das",
           "titel" in (WURZEL / "pluggytv" / "abschalten.py").read_text(
               encoding="utf-8"))
    pruefe("Blatt: Neustart nennt die laufende Aufnahme",
           "laufende" in blatt and "abbricht" in blatt)
    pruefe("  und der Code sagt 'abgebrochen'",
           "abgebrochen" in (WURZEL / "pluggytv" / "abschalten.py").read_text(
               encoding="utf-8"))
    pruefe("Blatt: der aufgenommene Teil bleibt",
           "bleibt erhalten" in blatt)
    pruefe("  und die Oberflaeche sagt es auch",
           "bleibt als Aufnahme erhalten" in remote_js)

    print("--- Und was es ueber die Entflechtung sagt ---")

    pruefe("Blatt nennt 'automatisch' und 'nie'",
           "**automatisch**" in blatt and "**nie**" in blatt)
    pruefe("  beides gibt es wirklich",
           "nie" in tv_html and "auto" in tv_html.lower())

    print("--- Die Zahlen im Blatt stimmen mit der Auslieferung ---")

    # Der Anwender am 22.12.2026: "Nirgends steht, welche Sender schon
    # drauf sind. Ein Laie hat keine eigene m3u-Datei. Ohne
    # vorinstallierte Standardliste sieht er einen leeren Bildschirm."
    #
    # Er hat recht, dass es dastehen muss - und die Zahl muss zur
    # mitgelieferten Datei passen, sonst verspricht das Blatt etwas,
    # das eine spaetere Fassung nicht mehr haelt.
    import json
    liste = json.loads((WURZEL / "pluggytv" / "data"
                        / "channels.json").read_text(encoding="utf-8"))
    sender = liste if isinstance(liste, list) else liste.get("channels", [])
    pruefe(f"die Auslieferliste hat {len(sender)} Sender",
           len(sender) > 50, f"{len(sender)} - zu wenige fuer 'ist schon drauf'")
    pruefe(f"  und das Blatt nennt genau diese Zahl",
           str(len(sender)) in blatt,
           f"im Blatt steht eine andere Zahl als {len(sender)}")

    # Die genannten Sender AUS DEM BLATT LESEN, nicht aus einer Liste
    # hier.
    #
    # Ein erster Anlauf ging eine feste Liste durch - und die
    # Gegenprobe, die "Sky Sport" ins Blatt schmuggelte, blieb gruen,
    # weil dieser Name in meiner Liste nicht vorkam. Geprueft wird
    # jetzt, was wirklich in der Klammer steht.
    namen = {str(c.get("name", "")) for c in sender}
    klammer = re.search(r"die öffentlich-rechtlichen\s*\(([^)]*)\)", blatt)
    pruefe("  das Blatt nennt Sender beim Namen", klammer is not None)
    if klammer:
        genannte = [s.strip() for s in klammer.group(1).split(",")]
        for genannt in genannte:
            if not genannt:
                continue
            pruefe(f"    '{genannt}' ist wirklich dabei",
                   any(genannt.lower() in n.lower() for n in namen),
                   "im Blatt genannt, aber nicht in der Auslieferliste")

    print("--- Und der Hinweis auf den Adresswechsel ---")

    # Der wichtigste Stolperstein beim Umstieg vom Kabel aufs WLAN:
    # Die Box hat dann eine andere Adresse, und wer die Zahlen
    # eingetippt hat, landet im Leeren. pluggytv.local folgt ihr.
    pruefe("das Blatt warnt vor dem Adresswechsel",
           "zwei verschiedene Adressen" in blatt)
    # IM RICHTIGEN ABSCHNITT, nicht irgendwo.
    #
    # Ein Zaehler >= 2 blieb gruen, als der Hinweis im WLAN-Abschnitt
    # verschwand - der Name steht ja auch in Schritt 2. Geprueft wird
    # der Abschnitt, in dem der Umstieg passiert.
    wlan_teil = blatt[blatt.index("## 5."):]
    wlan_teil = wlan_teil[:wlan_teil.index("## 6.")]
    pruefe("  und nennt pluggytv.local als Ausweg",
           "pluggytv.local" in wlan_teil,
           "im WLAN-Abschnitt fehlt der Name - dort passiert der Umstieg")
    pruefe("  der Name wird auch wirklich angekuendigt",
           "mdns" in (WURZEL / "pluggytv" / "config.py").read_text(
               encoding="utf-8").lower(),
           "ohne mDNS gaebe es pluggytv.local gar nicht")

    print("--- Und was es ueber den Hotspot sagt ---")

    pruefe("das Blatt kennt den Einrichtungs-Hotspot",
           "selbst ein Funknetz" in blatt or "Hotspot" in blatt)
    pruefe("  und der ist auch gebaut",
           "def hotspot_auf" in (WURZEL / "pluggytv"
                                 / "wlan.py").read_text(encoding="utf-8"))

    print("--- Das Blatt verweist nur auf Vorhandenes ---")

    for ziel in re.findall(r"\]\(([^)h][^)]*)\)", blatt):
        pfad = ziel.split("#")[0]
        pruefe(f"  {pfad}", (WURZEL / pfad).exists(), "Datei fehlt")

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
