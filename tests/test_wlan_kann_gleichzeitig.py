#!/usr/bin/env python3
"""Erkennt die Box, ob ihr Funkgeraet Hotspot und WLAN zugleich kann?

DER AUFTRAG, am 22.12.2026

Der Anwender: *"dann soll die box einfach beides können; Für
Wlan-sticks und karten die nur einen Kanal gleichzeitig öffnen können
soll die box mit kurzem blindflug selbst umschalten, und für Wlan
sticks und karten die zwei Kanäle gleichzeitig können (Hotspot und
w-lan verbindung) soll die box das für die dauer der Einrichtung
beides öffnen."*

Welcher Fall vorliegt, muss die Box selbst herausfinden - sonst laeuft
sie nur mit einem bestimmten Stick, und das waere eine Box mit einem
Ersatzteilproblem.

WAS HIER GEPRUEFT WIRD

``kann_gleichzeitig()`` liest ``iw phy <phy> info``. Geprueft wird
gegen ECHTE Ausgaben, nicht gegen nachgebaute: die der Prototyp-Box
(am 22.12.2026 abgenommen) und drei Formen, wie andere Treiber
antworten. Eine selbst erfundene Ausgabe wuerde nur bestaetigen, was
ich mir beim Schreiben gedacht habe - genau dieser Fehler ist mir an
diesem Tag dreimal unterlaufen.
"""
from __future__ import annotations

import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import wlan                                  # noqa: E402

fehler = []


def pruefe(name, bedingung, gefunden=""):
    if bedingung:
        print(f"  ok   {name}")
    else:
        print(f"  ROT  {name}" + (f"  ->  {gefunden}" if gefunden else ""))
        fehler.append(name)


#: Die Ausgabe der Prototyp-Box, Wort für Wort abgenommen.
#:
#: `iw phy phy0 info` auf dem Stick wlx8c772b020a4f, 22.12.2026. Die
#: umgebenden Zeilen sind mit drin, damit die Erkennung auch das
#: Einsammeln ueber Zeilenumbrueche hinweg beweisen muss.
BOX = """\
Wiphy phy0
\tmax # scan SSIDs: 4
\tSupported interface modes:
\t\t * managed
\t\t * AP
\t\t * AP/VLAN
\t\t * monitor
\t\t * mesh point
\tsoftware interface modes (can always be added):
\t\t * AP/VLAN
\t\t * monitor
\tvalid interface combinations:
\t\t * #{ managed, mesh point } <= 1, #{ AP } <= 1, #{ P2P-client, P2P-GO } <= 1, #{ P2P-device } <= 1,
\t\t   total <= 4, #channels <= 3
\tDevice supports TX status socket option.
\tsupported commands:
\t\t * new_interface
"""

#: Ein Geraet, das AP und managed NUR EINZELN kann.
#:
#: So antworten aeltere Realtek-Sticks: beide Betriebsarten stehen in
#: EINER Gruppe mit <= 1, also eines von beidem.
NUR_EINES = """\
Wiphy phy1
\tSupported interface modes:
\t\t * managed
\t\t * AP
\tvalid interface combinations:
\t\t * #{ managed, AP } <= 1, total <= 1, #channels <= 1
"""

#: Beides erlaubt, aber nur auf DEMSELBEN Kanal.
#:
#: Der Hotspot muesste dem WLAN auf dessen Kanal folgen und reisst beim
#: Wechsel ab - fuer die Einrichtung unbrauchbar.
EIN_KANAL = """\
Wiphy phy2
\tvalid interface combinations:
\t\t * #{ managed } <= 1, #{ AP } <= 1, total <= 2, #channels <= 1
"""

#: Ein Geraet ohne AP-Betrieb.
KEIN_AP = """\
Wiphy phy3
\tSupported interface modes:
\t\t * managed
\t\t * monitor
\tvalid interface combinations:
\t\t * #{ managed, monitor } <= 2, total <= 2, #channels <= 1
"""

#: Gar keine Angabe - manche Treiber nennen keine Kombinationen.
OHNE_ANGABE = """\
Wiphy phy4
\tSupported interface modes:
\t\t * managed
\t\t * AP
"""


def mit_ausgabe(text, code=0):
    """_iw durch eine feste Ausgabe ersetzen."""
    echt = wlan._iw

    def ersatz(*args):
        # "dev <name> info" fragt nach der phy-Nummer, "phy ... info"
        # nach den Faehigkeiten. Nur die zweite wird hier beantwortet.
        if args and args[0] == "dev":
            return 0, "\twiphy 0\n"
        return code, text
    wlan._iw = ersatz                                       # type: ignore
    return echt


def main():
    print("--- Die Prototyp-Box: beides gleichzeitig ---")

    echt = mit_ausgabe(BOX)
    try:
        r = wlan.kann_gleichzeitig("phy0")
        pruefe("erkannt: gleichzeitig moeglich", r["gleichzeitig"],
               r["grund"])
        pruefe("  drei Kanaele gelesen", r["kanaele"] == 3,
               repr(r["kanaele"]))
        pruefe("  und die Zeile ist festgehalten",
               "managed" in r["zeile"] and "AP" in r["zeile"])
        pruefe("  ueber den Zeilenumbruch hinweg gelesen",
               "#channels" in r["zeile"],
               "die zweite Zeile fehlt - Umbruch nicht mitgenommen")
    finally:
        wlan._iw = echt                                     # type: ignore

    print("--- Ein Stick, der nur eines von beidem kann ---")

    echt = mit_ausgabe(NUR_EINES)
    try:
        r = wlan.kann_gleichzeitig("phy1")
        pruefe("erkannt: NICHT gleichzeitig", not r["gleichzeitig"],
               r["grund"])
        pruefe("  und sagt warum", "derselben Gruppe" in r["grund"],
               repr(r["grund"]))
    finally:
        wlan._iw = echt                                     # type: ignore

    print("--- Beides, aber nur auf einem Kanal ---")

    echt = mit_ausgabe(EIN_KANAL)
    try:
        r = wlan.kann_gleichzeitig("phy2")
        pruefe("erkannt: NICHT brauchbar", not r["gleichzeitig"],
               r["grund"])
        pruefe("  und nennt den Kanal als Grund", "Kanal" in r["grund"],
               repr(r["grund"]))
    finally:
        wlan._iw = echt                                     # type: ignore

    print("--- Ein Geraet ganz ohne AP ---")

    echt = mit_ausgabe(KEIN_AP)
    try:
        r = wlan.kann_gleichzeitig("phy3")
        pruefe("erkannt: kein Hotspot moeglich", not r["gleichzeitig"])
        pruefe("  und sagt das auch", "Hotspot" in r["grund"],
               repr(r["grund"]))
    finally:
        wlan._iw = echt                                     # type: ignore

    print("--- Wenn der Treiber nichts sagt ---")

    echt = mit_ausgabe(OHNE_ANGABE)
    try:
        r = wlan.kann_gleichzeitig("phy4")
        pruefe("im Zweifel NEIN", not r["gleichzeitig"],
               "ohne Angabe darf nicht geraten werden")
        pruefe("  und sagt, dass nichts dastand",
               "keine Kombinationen" in r["grund"], repr(r["grund"]))
    finally:
        wlan._iw = echt                                     # type: ignore

    print("--- Wenn iw fehlt oder scheitert ---")

    echt = mit_ausgabe("", code=127)
    try:
        r = wlan.kann_gleichzeitig("phy0")
        pruefe("iw fehlt: NEIN, mit Grund", not r["gleichzeitig"]
               and "iw" in r["grund"], repr(r["grund"]))
    finally:
        wlan._iw = echt                                     # type: ignore

    echt = mit_ausgabe("", code=1)
    try:
        r = wlan.kann_gleichzeitig("phy0")
        pruefe("iw scheitert: NEIN, mit Grund", not r["gleichzeitig"]
               and r["grund"], repr(r["grund"]))
    finally:
        wlan._iw = echt                                     # type: ignore

    print("--- Ohne Funkgeraet stuerzt nichts ab ---")

    echt_geraet = wlan.geraet
    wlan.geraet = lambda: ""                                # type: ignore
    try:
        r = wlan.kann_gleichzeitig()
        pruefe("kein Geraet: NEIN, mit Grund",
               not r["gleichzeitig"] and "Funkgeraet" in r["grund"],
               repr(r["grund"]))
    finally:
        wlan.geraet = echt_geraet                           # type: ignore

    print("--- Die bereitliegende Schnittstelle wird benutzt ---")

    # Am 22.12.2026 am Geraet gesehen: hotspot_auf() sprang gleich
    # zum Anlegen, das scheiterte als pluggy ("Operation not
    # permitted") - und der Code nahm den Umschaltweg, OBWOHL die
    # Schnittstelle bereitlag und nur haette benutzt werden muessen.
    echt_iw2 = wlan._iw
    echt_geraet3 = wlan.geraet
    angelegt = []

    def zwei_da(*args):
        if args and args[0] == "dev" and len(args) == 1:
            return 0, ("Interface wlx8c772b020a4f\n\ttype managed\n"
                       "Interface wlx86772b020a4f\n\ttype managed\n")
        if args and args[0] == "dev" and "add" in args:
            angelegt.append(args)        # darf NICHT vorkommen
            return 1, ""
        return 0, BOX

    wlan._iw = zwei_da                                      # type: ignore
    wlan.geraet = lambda: "wlx8c772b020a4f"                 # type: ignore
    try:
        name, fehler = wlan._zweite_schnittstelle("wlx8c772b020a4f")
        pruefe("die bereitliegende wird gefunden",
               name == "wlx86772b020a4f", repr(name))
        pruefe("  und KEINE neue angelegt", not angelegt,
               "interface add wurde trotzdem gerufen")
    finally:
        wlan._iw = echt_iw2                                 # type: ignore
        wlan.geraet = echt_geraet3                          # type: ignore

    print("--- hotspot_zu() raeumt sie NICHT weg ---")

    # Seit sie beim Hochfahren bereitliegt, waere Entfernen falsch:
    # Beim naechsten Mal waere sie weg, und pluggy darf keine neue
    # anlegen.
    quelle0 = (WURZEL / "pluggytv" / "wlan.py").read_text(encoding="utf-8")
    abschnitt = quelle0[quelle0.index("def _uebrige_schnittstellen_weg"):]
    abschnitt = abschnitt[:abschnitt.index("\ndef ", 10)] \
        if "\ndef " in abschnitt[10:] else abschnitt
    pruefe("entfernt nichts mehr",
           "_schnittstelle_weg(name)" not in abschnitt,
           "die Schnittstelle wird noch entfernt")

    print("--- Das Startskript entscheidet wie der Code ---")

    # Beide lesen dieselbe iw-Zeile, und beide muessen "in DERSELBEN
    # Klammer" meinen. Ein erstes Shell-Muster war zu lasch und traf
    # genau die Zeile, die das Gegenteil aussagt.
    start = (WURZEL / "box" / "pluggytv-ap-schnittstelle.sh").read_text(
        encoding="utf-8")
    pruefe("das Skript gibt es", len(start) > 500)
    pruefe("  es prueft mit [^}] auf dieselbe Klammer",
           "[^}]*managed[^}]" in start,
           "ein lascheres Muster trifft auch die richtige Zeile")
    pruefe("  es sucht das Geraet an der IP-Adresse",
           "ip -4 -o addr show" in start,
           "sonst haelt es die Zweitschnittstelle fuer das Hauptgeraet")
    pruefe("  und es endet immer mit 0",
           start.count("exit 0") >= 4,
           "eine Box ohne passendes Funkgeraet soll nicht als defekt gelten")

    # DAS WARTEN AUF DEN USB-STICK.
    #
    # Am 22.12.2026 nach einem ECHTEN Neustart gesehen: Der Dienst lief
    # um 20:30:16 und meldete "kein Funkgeraet - nichts zu tun". Der
    # Stick haengt an USB, der Kernel braucht ein paar Sekunden - und
    # die Unit startet frueh, damit die Schnittstelle vor
    # NetworkManager dasteht. Ohne Warten lag sie nach JEDEM Neustart
    # nicht bereit. Kein Trockenlauf haette das gezeigt.
    pruefe("  es wartet auf das Funkgeraet",
           "WARTE_HOECHSTENS" in start and "sleep 1" in start,
           "sonst laeuft es vor dem USB-Stick")
    pruefe("    aber nicht endlos",
           "-lt \"$WARTE_HOECHSTENS\"" in start or
           "-lt $WARTE_HOECHSTENS" in start,
           "eine Box ohne Funkgeraet darf nicht haengenbleiben")
    unit = (WURZEL / "box"
            / "pluggytv-ap-schnittstelle.service").read_text(encoding="utf-8")
    pruefe("  und die Unit gibt ihm Zeit",
           "TimeoutStartSec" in unit,
           "systemd bricht sonst vor dem Skript ab")
    pruefe("die Unit laeuft vor NetworkManager",
           "Before=NetworkManager.service" in unit)
    pruefe("  und nur einmal", "Type=oneshot" in unit
           and "RemainAfterExit=yes" in unit)

    print("--- Der Fehler, der am Geraet auffiel ---")

    # iw liegt auf Debian in /sbin und /usr/sbin - beide stehen NICHT
    # im PATH von pluggy. shutil.which("iw") fand deshalb nichts, und
    # die Erkennung meldete "phy nicht gefunden": richtig im Ergebnis,
    # irrefuehrend im Grund. Erst am lebenden Geraet aufgefallen, weil
    # diese Pruefung _iw ersetzt und den Fund damit ueberspringt.
    quelle = (WURZEL / "pluggytv" / "wlan.py").read_text(encoding="utf-8")
    pruefe("_iw sucht auch in /usr/sbin", "/usr/sbin/iw" in quelle)
    pruefe("  und in /sbin", '"/sbin/iw"' in quelle)
    pruefe("  und prueft, ob es ausfuehrbar ist",
           "os.access(" in quelle)
    # DEN FALL DURCHSPIELEN, nicht Textvorkommen zaehlen.
    #
    # Ein erster Anlauf prueffte `quelle.count(...) >= 2`. Die
    # Gegenprobe "dev-Rueckgabewert wieder ungeprueft" blieb gruen -
    # die Zaehlung sagt nichts darueber, ob die Pruefung an der
    # richtigen Stelle steht. Also: _iw so ersetzen, dass der ERSTE
    # Aufruf (dev) scheitert, und nachsehen, was herauskommt.
    echt_iw = wlan._iw
    echt_geraet2 = wlan.geraet

    def nur_dev_scheitert(*args):
        if args and args[0] == "dev":
            return 127, ""
        return 0, BOX                 # phy wuerde gehen - geht es aber nie

    wlan._iw = nur_dev_scheitert                            # type: ignore
    wlan.geraet = lambda: "wlx0"                            # type: ignore
    try:
        r = wlan.kann_gleichzeitig()
        pruefe("der dev-Aufruf prueft seinen Rueckgabewert",
               not r["gleichzeitig"] and "iw" in r["grund"]
               and "phy nicht gefunden" not in r["grund"],
               repr(r["grund"]))
    finally:
        wlan._iw = echt_iw                                  # type: ignore
        wlan.geraet = echt_geraet2                          # type: ignore

    # Und ein Durchlauf OHNE Ersatz: Auf einem Rechner ohne iw muss
    # ein sauberer Grund herauskommen, kein Absturz.
    echt_which = wlan.shutil.which
    wlan.shutil.which = lambda n: None                      # type: ignore
    echt_access = wlan.os.access
    wlan.os.access = lambda p, m: False                     # type: ignore
    try:
        r = wlan.kann_gleichzeitig("phy0")
        pruefe("ohne iw: sauberer Grund, kein Absturz",
               not r["gleichzeitig"] and "iw" in r["grund"],
               repr(r["grund"]))
    finally:
        wlan.shutil.which = echt_which                      # type: ignore
        wlan.os.access = echt_access                        # type: ignore

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
