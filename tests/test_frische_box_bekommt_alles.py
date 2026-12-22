#!/usr/bin/env python3
"""Was auf der Prototyp-Box liegt, bekommt eine frische Box auch.

DIE FRAGE DES ANWENDERS, am 22.12.2026

> *"wird das alles auch plug and play bei einem Testkunden
> funktionieren?"*

Beim Nachsehen kam heraus: nein. Drei Teile waren auf der
Prototyp-Box von Hand eingerichtet und standen in keiner Zeile von
``box/einrichten.sh``:

    50-pluggytv-wlan.rules          ohne sie kein WLAN einrichten
    pluggytv-ap-schnittstelle.*     ohne sie kein Hotspot daneben
    99-nur-wlan.conf                ohne sie NetworkManager am Kabel

Jedes davon haette ein Testnutzer gemerkt, keines haette er selbst
beheben koennen - und auf der Prototyp-Box faellt es nie auf, weil
dort alles laengst liegt.

WAS HIER GEPRUEFT WIRD

Jede Datei unter ``box/``, die auf eine Box gehoert, muss in
``einrichten.sh`` vorkommen: entweder als ``ablegen``-Zeile oder mit
einer BEGRUENDUNG, warum sie dort nicht hingehoert. Was keines von
beidem hat, ist vergessen worden - genau so wie diese drei.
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


#: Dateien unter box/, die NICHT auf die Box gehoeren.
#:
#: Beschreibungen, Werkzeuge fuer den Entwickler, Ordner. Alles andere
#: muss einrichten.sh entweder ablegen oder begruenden.
KEINE_BOXDATEI = {
    "README.md", "NEUE-BOX.md", "UMZUG-NACH-DEBIAN.md",
    "einrichten.sh",                       # das Skript selbst
    "fremdteile-paketieren.sh",            # laeuft auf dem Entwicklerrechner
    "proxmox-stilllegen.sh",               # einmalig, vor dem Umzug
    "stick-einrichten.sh",                 # von Hand, mit Stick in der Hand
    "wlan-beobachten.sh",                  # Messwerkzeug, kein Betriebsteil
}


def main():
    skript = (WURZEL / "box" / "einrichten.sh").read_text(encoding="utf-8")

    print("--- Jede Box-Datei ist abgelegt oder begruendet ---")

    dateien = sorted(p.name for p in (WURZEL / "box").iterdir()
                     if p.is_file() and p.name not in KEINE_BOXDATEI)
    pruefe(f"{len(dateien)} Box-Dateien gefunden", len(dateien) > 5)

    for name in dateien:
        # "ablegen box/<name>" oder der Name in einem Kommentar, der
        # sagt, warum nicht.
        abgelegt = re.search(rf"ablegen\s+box/{re.escape(name)}\b", skript)
        begruendet = re.search(rf"#[^\n]*{re.escape(name)}", skript)
        pruefe(f"  {name}", bool(abgelegt or begruendet),
               "weder abgelegt noch begruendet - vergessen?")

    print("--- Die drei, die am 22.12.2026 fehlten ---")

    # Namentlich, damit sie nicht wieder stillschweigend herausfallen.
    pruefe("  polkit-Regel wird abgelegt",
           "ablegen box/50-pluggytv-wlan.rules" in skript)
    pruefe("  AP-Skript wird abgelegt",
           "ablegen box/pluggytv-ap-schnittstelle.sh" in skript)
    pruefe("  AP-Unit wird abgelegt",
           "ablegen box/pluggytv-ap-schnittstelle.service" in skript)
    pruefe("  und die Unit wird aktiviert",
           "systemctl enable pluggytv-ap-schnittstelle" in skript,
           "abgelegt reicht nicht - ohne enable laeuft sie nie")

    print("--- Und 99-nur-wlan.conf bleibt bewusst draussen ---")

    pruefe("  sie liegt im Projekt",
           (WURZEL / "box" / "99-nur-wlan.conf").exists())
    pruefe("  wird aber NICHT blind abgelegt",
           "ablegen box/99-nur-wlan.conf" not in skript,
           "sie nennt die Proxmox-Bruecken der Prototyp-Box")
    inhalt = (WURZEL / "box" / "99-nur-wlan.conf").read_text(encoding="utf-8")
    pruefe("  und warnt im eigenen Kopf davor",
           "NICHT AUF JEDE" in inhalt or "pruefen" in inhalt.lower())

    print("--- Die Reihenfolge stimmt ---")

    # Die polkit-Regel muss liegen, bevor der Dienst startet - sonst
    # scheitert der erste WLAN-Versuch still.
    if "ablegen box/50-pluggytv-wlan.rules" in skript:
        pos_regel = skript.index("ablegen box/50-pluggytv-wlan.rules")
        pos_dienst = skript.find("systemctl enable pluggytv-ap")
        pruefe("  polkit-Regel vor dem AP-Dienst",
               pos_dienst < 0 or pos_regel < pos_dienst)

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
