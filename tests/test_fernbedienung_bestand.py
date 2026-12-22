"""Der Sollbestand der Fernbedienung - damit beim Umbau nichts verschwindet.

    python tests/test_fernbedienung_bestand.py

Der Anwender hat zum Umbau des Bedienfelds gesagt: "intuitiver aufbauen,
ohne das eine der funktionen der Fernbedienung verloren geht". Ohne
diesen Test waere das ein Versprechen von mir. Mit ihm ist es eine
Pruefung, die bei jedem Testlauf mitlaeuft.

Die Arbeitsteilung mit dem Selbsttest ist wichtig, sonst baut man
zweimal dasselbe:

  _check_knoepfe() in selftest.py  prueft, ob jeder VORHANDENE Knopf eine
                                   Gegenstelle hat - fliegt ein Knopf
                                   raus, findet es einen weniger und
                                   meldet weiter "in Ordnung".
  dieser Test                      prueft, ob jede Funktion NOCH DA ist.

Deshalb stehen die Namen hier ausgeschrieben und werden nicht aus der
Datei abgeleitet. Ein Bestand, der sich aus dem Ist-Zustand ergibt,
prueft nichts - er stimmt immer.

Was hinzukommt, ist erlaubt und wird nur gemeldet. Was fehlt, ist ein
Fehler. Und eine Umbenennung ist ebenfalls ein Fehler, und zwar mit
Absicht: dann muss man die Liste hier anfassen, und damit ist der
Verlust einer Funktion eine bewusste Entscheidung statt eines Versehens.

Der Test liest nur die beiden Dateien von der Platte. Kein Server, kein
flask_sock - er laeuft auch auf dem Laptop, wo beides fehlt.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
WEB = WURZEL / "pluggytv" / "web"
HTML = WEB / "templates" / "remote.html"
SKRIPT = WEB / "static" / "js" / "remote.js"
STIL = WEB / "static" / "css" / "app.css"

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


# ========================================================================
#  Der Sollbestand, Stand 27.10.2026
# ========================================================================

# --- Befehle an die Portalseite (data-tv) -------------------------------
#
# Diese gehen ueber die Verbindung an /tv. Sieben davon bringen eine
# Ersatztaste mit: lehnt die Portalseite ab, geht der Druck ans
# Betriebssystem. Diese Paare stehen weiter unten noch einmal einzeln.
TV_AKTIONEN = {
    "up", "down", "left", "right", "ok",    # Steuerkreuz
    "playpause", "fullscreen", "mute",      # Wiedergabe
    "subtitles",                            # Untertitel (CC)
    "guide",                                # Programmzeitschrift
    "recordings",                           # Aufnahmeliste
}

# --- Einzelne Tasten ans Betriebssystem (data-key) ----------------------
TASTEN = {
    "volumedown", "volumeup", "volumemute",  # Lautstaerke am Geraet
    "enter", "backspace", "tab", "esc", "delete",   # Texteingabe
    "win",                                   # Startmenue
}

# --- Fremd-Apps und Kiosk (data-app) ------------------------------------
APP_AKTIONEN = {"kiosk", "esc"}

# --- Maustasten (data-click) --------------------------------------------
KLICKS = {"left", "middle", "right"}

# --- Tastenfolgen, die der Server zusammensetzt (data-hotkey) -----------
TASTENFOLGEN = {
    "switch", "desktop",                     # Fenster wechseln
    "copy", "paste", "selectall", "undo",    # Bearbeiten
    "lock", "taskmanager",                   # Wartung
}

# --- Die Ansichten (data-view) ------------------------------------------
#
# Genau diese fuenf sind der Grund fuer den Umbau: wer eine Einstellung
# braucht, muss die Hauptansicht verlassen. Die Namen duerfen sich
# aendern - aber dann bewusst, und die Zuordnung unten muss stimmen.
ANSICHTEN = {"tv", "touch", "text", "sender", "setup"}

# --- Kennungen mit Code in remote.js ------------------------------------
#
# Nach Aufgabe gruppiert, nicht alphabetisch: so liest man am Bestand ab,
# was die Fernbedienung eigentlich alles kann. 49 Stueck.
BEDIENTE = {
    # Kopfzeile und Rueckmeldung
    "dot", "state", "stats", "toast", "info-line",
    # Bildvorschau
    "screen", "screen-hint",
    # Fernsehen
    "apps-open", "apps-sheet", "apps-list", "apps-cancel",
    "display-toggle", "display-icon", "display-label",
    # Touchpad
    "touchpad",
    # Texteingabe
    "text-input", "send-text", "clip-get", "clip-set",
    # Senderliste
    "channel-filter", "channel-list", "btn-scan", "btn-showdead",
    # "row-dvb" ist am 22.12.2026 entfallen: Die beiden Suchlauf-Knoepfe
    # teilten sich eine gemeinsame Zeile, die als Ganzes ein- und
    # ausgeblendet wurde. Jetzt sind es zwei Zeilen im Blatt hinter dem
    # Punkt, jede fuer sich sichtbar oder nicht - eine Huelle dafuer
    # braucht es nicht mehr. Die Knoepfe selbst gibt es weiter.
    "sender-mehr", "sender-sheet", "sender-cancel",
    "btn-dvb-antenne", "btn-dvb-kabel",
    "scanbar-m", "scanfill-m", "scantext-m", "tv-hint",
    # Einstellungen
    "opt-video", "opt-cursor", "opt-fps", "opt-quality", "opt-width",
    "opt-monitor", "lbl-fps", "lbl-quality", "lbl-width", "save-settings",
    # WLAN
    "wlan-block", "wlan-status", "wlan-suchen", "wlan-liste",
    "wlan-anmeldung", "wlan-ssid", "wlan-passwort", "wlan-verbinden",
    "wlan-abbrechen",
    # Menue - aus jeder Ansicht erreichbar, damit man fuer die seltenen
    # Dinge die laufende Ansicht nicht mehr verlassen muss.
    "menu-open", "menu-sheet", "menu-cancel",
    # Handy verbinden: Adresse und QR-Code. Ohne PIN, mit Absicht.
    "pair-open", "pair-sheet", "pair-qr-m", "pair-adr-m", "pair-name-m",
    "pair-cancel",
    # Sender von einem angesteckten Datentraeger einlesen. "im echten
    # leben hat niemand eine Tastatur an der PluggyTV Box" - 07.12.2026.
    "stick-open", "stick-unterzeile", "stick-sheet", "stick-liste",
    "stick-ergaenzen", "stick-ersetzen", "stick-cancel",
}

# --- Kennungen ohne Code: Geruest fuer Stylesheet und Ansichtswechsel ---
GERUEST = {
    "topbar", "screen-area", "controls", "wlan-kopf",
    "view-tv", "view-touch", "view-text", "view-sender", "view-setup",
}

# --- Halten und wiederholen (data-repeat) -------------------------------
#
# Ohne das muesste man fuer zwanzig Stufen Lautstaerke zwanzigmal tippen.
# Es haengt am Knopf, nicht am Befehl - beim Verschieben geht es leicht
# verloren, und man merkt es erst, wenn man den Finger haelt.
WIEDERHOLER = {
    "volumedown", "volumeup",       # data-key
    "up", "down", "left", "right",  # data-tv
    "backspace",                    # data-key
}

# --- Ersatztaste, wenn die Portalseite ablehnt (data-fallback-key) ------
#
# Der zweite Weg jedes Steuerkreuz-Knopfes. Faellt er weg, tut der Knopf
# ausserhalb der Portalseite gar nichts mehr - und niemand sieht warum.
ERSATZTASTEN = {
    "up": "up", "down": "down", "left": "left", "right": "right",
    "ok": "enter", "playpause": "space", "fullscreen": "f11",
}


# ========================================================================
#  Einlesen
# ========================================================================

for datei in (HTML, SKRIPT, STIL):
    if not datei.exists():
        print("  [!!]  Datei fehlt: %s" % datei)
        sys.exit(1)

html = HTML.read_text(encoding="utf-8")
skript = SKRIPT.read_text(encoding="utf-8")
stil = STIL.read_text(encoding="utf-8")


def werte(attribut: str) -> set[str]:
    """Alle Werte eines Attributs im Bedienfeld."""
    return set(re.findall(attribut + '="([^"]*)"', html))


def fehlt(name: str, soll: set[str], attribut: str) -> None:
    """Nichts verloren - und melden, was dazugekommen ist."""
    ist = werte(attribut)
    verloren = sorted(soll - ist)
    neu = sorted(ist - soll)
    pruefe("%-22s %2d vorhanden" % (name, len(soll)), not verloren,
           "fehlt: " + ", ".join(verloren))
    if neu:
        print("        dazugekommen: " + ", ".join(neu))


print("--- Jede Funktion noch vorhanden? ---")
fehlt("Portalbefehle", TV_AKTIONEN, "data-tv")
fehlt("Tasten", TASTEN, "data-key")
fehlt("App-Aktionen", APP_AKTIONEN, "data-app")
fehlt("Maustasten", KLICKS, "data-click")
fehlt("Tastenfolgen", TASTENFOLGEN, "data-hotkey")
fehlt("Ansichten", ANSICHTEN, "data-view")

kennungen = set(re.findall('id="([^"]+)"', html))
verloren = sorted((BEDIENTE | GERUEST) - kennungen)
neu = sorted(kennungen - BEDIENTE - GERUEST)
pruefe("Kennungen             %2d vorhanden" % len(BEDIENTE | GERUEST),
       not verloren, "fehlt: " + ", ".join(verloren))
if neu:
    print("        dazugekommen: " + ", ".join(neu))


# ========================================================================
#  Und ist sie auch angeschlossen?
# ========================================================================
#
# Ein Knopf, den niemand abhoert, ist keine Funktion - er ist eine
# Enttaeuschung. Genau daran scheiterten CC, Play/Pause, Hoch, Runter, OK
# und ESC: sie waren da und taten nichts.
print("%s--- Und auch angeschlossen? ---" % chr(10))

ohne_zuhoerer = sorted(k for k in BEDIENTE if ('"#' + k + '"') not in skript)
pruefe("jede Kennung wird in remote.js angesprochen", not ohne_zuhoerer,
       "ohne Zuhoerer: " + ", ".join(ohne_zuhoerer))

# Die Ansicht wird aus dem Reiter zusammengesetzt: $("#view-" + data-view).
# Benennt man beim Umbau nur eine der beiden Seiten um, bleibt der Reiter
# stumm - ohne Fehlermeldung, denn querySelector gibt einfach null.
for name in sorted(ANSICHTEN):
    pruefe('Reiter "%s" findet seine Ansicht' % name,
           ("view-" + name) in kennungen, "id=view-" + name + " fehlt")

paare = re.findall('data-tv="([^"]*)"[^>]*data-fallback-key="([^"]*)"', html)
gefunden = dict(paare)
for aktion, taste in sorted(ERSATZTASTEN.items()):
    pruefe("Ersatztaste %s -> %s" % (aktion, taste),
           gefunden.get(aktion) == taste, repr(gefunden.get(aktion)))

# data-repeat haengt am Knopf. Welcher Befehl darauf sitzt, steht im
# selben Tag - deshalb Knopf fuer Knopf, nicht Attribut fuer Attribut.
haelt: set[str] = set()
for knopf in re.findall("<button[^>]*>", html):
    if "data-repeat" not in knopf:
        continue
    treffer = re.search('data-(?:tv|key)="([^"]*)"', knopf)
    if treffer:
        haelt.add(treffer.group(1))
pruefe("Halten und wiederholen bei allen %d" % len(WIEDERHOLER),
       not (WIEDERHOLER - haelt),
       "ohne Wiederholung: " + ", ".join(sorted(WIEDERHOLER - haelt)))


# ========================================================================
#  Nichts verwaist, nichts unbemalt
# ========================================================================
print("%s--- Nichts verwaist, nichts unbemalt ---" % chr(10))

# Ein Knopf ohne Kennung und ohne data-Attribut kann nichts ausloesen.
# Beim Umschichten von Knoepfen passiert genau das: das Attribut bleibt
# in der alten Zeile liegen.
stumm = [k for k in re.findall("<button[^>]*>", html)
         if "data-" not in k and "id=" not in k and 'type="submit"' not in k]
pruefe("kein Knopf ohne Aufgabe", not stumm, "%d stumm: %s" % (
    len(stumm), " | ".join(stumm[:3])))

# Beim Umbau wird am meisten an Klassen geschoben. Eine Klasse, die das
# Stylesheet nicht kennt, faellt nicht auf - der Knopf sieht nur falsch
# aus. Am 24.10.2026 war genau das der graue Bildschirm.
klassen: set[str] = set()
for wert in re.findall('class="([^"]*)"', html):
    klassen.update(wert.split())
bekannt = set(re.findall("[.]([A-Za-z][A-Za-z0-9_-]*)", stil))
unbemalt = sorted(klassen - bekannt)
pruefe("alle %d Klassen kennt app.css" % len(klassen), not unbemalt,
       "unbekannt: " + ", ".join(unbemalt))

# Eine Einblendung ohne Schliessweg ist eine Falle: sie liegt ueber
# allem, und der Anwender kommt nicht mehr an die Fernbedienung. Das
# Muster gibt es schon einmal (apps-sheet) und wird beim Umbau vermehrt.
for einblendung in re.findall('<div id="([^"]+)" class="[^"]*sheet[^"]*"', html):
    pruefe('Einblendung "%s" ist schliessbar' % einblendung,
           ('"#' + einblendung + '"') in skript
           and ("sheet-inner" in html),
           "kein Weg hinaus")


# ========================================================================
#  Ergebnis
# ========================================================================
gesamt = (len(TV_AKTIONEN) + len(TASTEN) + len(APP_AKTIONEN) + len(KLICKS)
          + len(TASTENFOLGEN) + len(ANSICHTEN) + len(BEDIENTE) + len(GERUEST))

if fehler:
    print(chr(10) + "--- Fehlend ---")
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler. Beim Umbau ist etwas verloren gegangen." % (
        chr(10), len(fehler)))
    sys.exit(1)

print("%s%d Funktionen im Bestand - keine fehlt." % (chr(10), gesamt))
