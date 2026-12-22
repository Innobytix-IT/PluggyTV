#!/usr/bin/env python3
"""Das Layout vom 22.12.2026: wo was steht, und warum es dort steht.

DER AUFTRAG

Der Anwender: *"Ziel ist es das es intuitv zu bedienen ist ohne das eine
einstellungsmoeglichkeit oder funktion verloren geht."* Beide
Oberflaechen wurden dafuer nachgebaut und bei 375 x 812 und 1280 x 720
vermessen; acht Befunde, danach ein Entwurf mit sechs Tafeln, dann
stueckweise umgesetzt.

WAS SICH BEWEGT HAT, UND WOHIN

    Kiosk, ESC, Win         Reiter TV      ->  Reiter Maus
    Anzeige umschalten      Reiter TV      ->  Menue
    Ton aufs Handy          Optionen       ->  Menue
    30 s / Play / Vollbild / Ton / CC      ->  nur noch Reiter TV
    Sender pruefen, Tote,
      Antenne, Kabel        Reiter Sender  ->  Blatt hinter dem Punkt
    Schliessen (Sendung)    erster Knopf   ->  Kreuz in der Ecke

    NEU, weil es die Aktion im Portal laengst gab und kein Knopf
    hinfuehrte:  Sender +, Sender -, Info

NICHTS WURDE GESTRICHEN. Genau das prueft diese Datei: Jede Funktion
muss noch da sein, und zwar an ihrem neuen Platz.

WARUM AM QUELLTEXT

Die Pruefsammlung laeuft ohne Browser. Die Masse (was passt, was wird
abgeschnitten) stehen in test_bedienfeld_masse.py und sind am Geraet
gemessen; hier geht es darum, dass kein Umzug spaeter rueckgaengig
gemacht wird, ohne dass es auffaellt.
"""
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
HTML = WURZEL / "pluggytv" / "web" / "templates" / "remote.html"
TV_HTML = WURZEL / "pluggytv" / "web" / "templates" / "tv.html"
JS = WURZEL / "pluggytv" / "web" / "static" / "js" / "remote.js"
CSS = WURZEL / "pluggytv" / "web" / "static" / "css" / "app.css"
TV_CSS = WURZEL / "pluggytv" / "web" / "static" / "css" / "tv.css"

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


def ansicht(html, kennung):
    """Der Inhalt einer Reiteransicht.

    Endet an der naechsten Ansicht - oder, bei der letzten, am ersten
    Blatt dahinter. Ein erster Anlauf nahm nur die naechste Ansicht als
    Grenze; "setup" ist die letzte, der Ausschnitt reichte damit bis
    zum Dateiende und enthielt auch das Menue. Die Pruefung "Ton nicht
    mehr in den Optionen" stand daraufhin rot, obwohl er dort laengst
    fort war.
    """
    anfang = html.find(f'<div id="view-{kennung}"')
    if anfang < 0:
        return ""
    grenzen = [html.find('<div id="view-', anfang + 10),
               html.find('<div id="apps-sheet"', anfang),
               html.find('<div id="menu-sheet"', anfang)]
    grenzen = [g for g in grenzen if g > 0]
    return html[anfang:min(grenzen)] if grenzen else html[anfang:]


def menue(html):
    anfang = html.find('<div id="menu-sheet"')
    ende = html.find('<div id="pair-sheet"', anfang)
    return html[anfang:ende if ende > 0 else len(html)]


def main():
    html = HTML.read_text(encoding="utf-8")
    tv_html = TV_HTML.read_text(encoding="utf-8")
    js = JS.read_text(encoding="utf-8")
    css = CSS.read_text(encoding="utf-8")
    tv_css = TV_CSS.read_text(encoding="utf-8")

    tv = ansicht(html, "tv")
    maus = ansicht(html, "touch")
    sender = ansicht(html, "sender")
    setup = ansicht(html, "setup")
    mehr = menue(html)

    print("--- Jeder Reiter traegt ein Wort ---")

    woerter = re.findall(r'<span class="wort">([^<]*)</span>', html)
    pruefe("sechs Reiter beschriftet", len(woerter) == 6, f"{woerter}")
    for erwartet in ("TV", "Maus", "Text", "Sender", "Optionen", "Mehr"):
        pruefe(f"  {erwartet}", erwartet in woerter)
    pruefe("die Leiste hat Platz dafuer",
           re.search(r"\.tabs\s*\{[^}]*flex:\s*0\s+0\s+58px", css, re.S)
           is not None,
           "46px reichen fuer Symbol und Wort nicht")

    print("--- Der TV-Reiter zeigt Fernsehen, nicht PC ---")

    for raus, name in (("kiosk", "Kiosk"), ("esc", "ESC")):
        pruefe(f"  {name} nicht mehr im TV-Reiter",
               f'data-app="{raus}"' not in tv)
        pruefe(f"  {name} jetzt im Maus-Reiter", f'data-app="{raus}"' in maus)
    pruefe("  Win nicht mehr im TV-Reiter", 'data-key="win"' not in tv)
    pruefe("  Win jetzt im Maus-Reiter", 'data-key="win"' in maus)

    print("--- Drei Aktionen, die es gab, haben endlich einen Knopf ---")

    for aktion, name in (("next", "Sender +"), ("prev", "Sender -"),
                         ("info", "Info")):
        pruefe(f"  {name} ({aktion})", f'data-tv="{aktion}"' in tv)

    print("--- Ein Knopf fuer den Ton, nicht zwei mit demselben Wort ---")

    pruefe("der Mute-Knopf gehoert dem Portal",
           'data-tv="mute"' in tv, "sonst trifft er nur das Betriebssystem")
    pruefe("  mit dem System als Ersatz",
           re.search(r'data-tv="mute"\s+data-fallback-key="volumemute"', tv)
           is not None,
           "in einer Fremd-App muss die Medientaste greifen")
    pruefe("  und kein zweiter im Senderreiter",
           'data-tv="mute"' not in sender)

    print("--- Der Senderreiter zeigt Sender ---")

    knoepfe = re.findall(r'<button[^>]*class="btn[^"]*"', sender)
    pruefe("hoechstens ein Knopf ueber der Liste", len(knoepfe) <= 1,
           f"{len(knoepfe)} - frueher waren es neun")
    pruefe("  und das ist der Punkt", 'id="sender-mehr"' in sender)
    for aktion in ("zurueck", "playpause", "fullscreen", "subtitles"):
        pruefe(f"  {aktion} steht nur noch im TV-Reiter",
               f'data-tv="{aktion}"' not in sender and
               f'data-tv="{aktion}"' in tv)

    print("--- ... und die Werkzeuge sind nicht fort, nur umgezogen ---")

    blatt = html[html.find('<div id="sender-sheet"'):
                 html.find('<div id="apps-sheet"')]
    for kennung in ("btn-scan", "btn-showdead", "btn-dvb-antenne",
                    "btn-dvb-kabel"):
        pruefe(f"  {kennung} im Blatt", f'id="{kennung}"' in blatt)
    pruefe("  das Blatt geht auf", '#sender-sheet' in js
           and 'classList.add("open")' in js)

    print("--- Die Optionen sind gegliedert ---")

    abschnitte = re.findall(r'<div class="abschnitt">([^<]*)</div>', html)
    pruefe("drei Ueberschriften", len(abschnitte) == 3, f"{abschnitte}")
    pruefe("  die Netzwerk-Ueberschrift steckt im WLAN-Block",
           re.search(r'id="wlan-block"[^>]*>\s*<div class="abschnitt">',
                     html, re.S) is not None,
           "sonst steht sie allein da, wenn kein Funkgeraet da ist")
    # Alles, was es vorher gab, muss noch da sein.
    for kennung in ("opt-video", "opt-cursor", "opt-zeitversetzung",
                    "opt-fps", "opt-quality", "opt-width", "opt-monitor",
                    "save-settings"):
        pruefe(f"  {kennung} ist noch da", f'id="{kennung}"' in setup)

    print("--- Was jedes Mal neu gesetzt wird, steht im Menue ---")

    for kennung, was in (("opt-ton", "Ton aufs Handy"),
                         ("display-toggle", "Anzeige umschalten")):
        pruefe(f"  {was} im Menue", f'id="{kennung}"' in mehr)
        pruefe(f"    und nicht mehr in den Optionen",
               f'id="{kennung}"' not in setup)
    pruefe("  der Ton reagiert auf einen Klick, nicht auf change",
           re.search(r'\$\("#opt-ton"\)\.addEventListener\("click"', js)
           is not None,
           "ein Knopf hat kein change-Ereignis")

    print("--- Der Sendungsdialog steht nach Gewicht ---")

    detail = tv_html[tv_html.find('<div id="detail"'):]
    detail = detail[:detail.find('<div id="recs"')]
    # Nur die KNOEPFE, in Dokumentreihenfolge - genau die Reihenfolge,
    # die Dialoge.ziele() liefert. Ein erster Anlauf suchte alle
    # id="detail-..." und zaehlte detail-wann und detail-text mit, die
    # keine Knoepfe sind.
    knoepfe = re.findall(r'<button[^>]*id="(detail-[a-z-]+)"', detail)
    pruefe("Einschalten kommt zuerst",
           knoepfe and knoepfe[0] == "detail-an",
           f"{knoepfe[:2]} - die Fernbedienung landet beim ersten")
    pruefe("  Schliessen kommt zuletzt",
           knoepfe and knoepfe[-1] == "detail-zu", f"{knoepfe[-2:]}")
    pruefe("  und ist ein Kreuz in der Ecke",
           'class="blatt-zu"' in detail
           and re.search(r"\.blatt-zu\s*\{[^}]*position:\s*absolute",
                         tv_css, re.S) is not None)
    pruefe("  Einschalten traegt btn-ok",
           re.search(r'class="btn btn-ok[^"]*"[^>]*id="detail-an"', detail)
           is not None,
           "Dialoge.aufwecken() sucht genau das")
    pruefe("  die drei Nebenzeilen sind KEINE .appact",
           ".appact" not in detail,
           "aufwecken() bevorzugt .appact und landete sonst dort")
    pruefe("  sondern .detailact", detail.count('class="detailact"') == 3,
           f'{detail.count(chr(34) + "detailact" + chr(34))}')
    # Alle vier Aktionen muessen erhalten sein.
    for kennung in ("detail-an", "detail-rec", "detail-merk",
                    "detail-merk-um", "detail-zu"):
        pruefe(f"  {kennung} ist noch da", f'id="{kennung}"' in detail)

    print("--- Die Beschriftung zerstoert die Zeilen nicht ---")

    pruefe("zeileBeschriften() gibt es",
           "zeileBeschriften(knopf, titel, unterzeile)" in
           tv_html.replace("\n", " ") or "zeileBeschriften" in
           (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js")
           .read_text(encoding="utf-8"))
    tvjs = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js") \
        .read_text(encoding="utf-8")
    pruefe("  und wird statt textContent benutzt",
           '$("#detail-rec").textContent' not in tvjs,
           "textContent ersetzt Symbol, Titel UND Unterzeile")

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
