"""Die Plattformwege der Firewallpruefung durchspielen.

    python tests/test_firewall.py

Entwickelt wird auf Windows, laufen soll PluggyTV aber auch auf einem
Raspberry Pi, einem Mac und einem beliebigen Linux-Rechner. Die Zweige fuer
diese Systeme kann hier niemand ausfuehren - also werden sie nachgestellt:
die Antworten der Systembefehle werden untergeschoben, und geprueft wird,
was firewall.pruefen() daraus macht.

Das faengt nicht alles. Ob "systemctl is-active ufw" auf einem echten Pi
wirklich "inactive" sagt, steht hier nicht zur Debatte. Was es faengt, ist
das Schlimmere: ein Zweig, der abstuerzt, einen unvollstaendigen Bericht
liefert oder - am gefaehrlichsten - beruhigt, wo er nichts weiss.

Ohne pytest, damit es ueberall laeuft, wo Python laeuft.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv import firewall          # noqa: E402

#: Alle Felder, die ein Bericht haben MUSS - egal, welcher Weg ihn erzeugt
#: hat. Fehlt eines, faellt das sonst erst in der Anzeige auf, und zwar als
#: leere Zeile statt als Fehler.
FELDER = ("geprueft", "stufe", "was", "rat", "regel", "netz", "kategorie")

fehler: list[str] = []


def spiele(plattform: str, antworten: dict) -> dict:
    """pruefen() mit untergeschobenen Systemantworten laufen lassen.

    ``antworten`` bildet einen Befehlsbestandteil auf (Rueckgabewert,
    Ausgabe) ab - oder auf None fuer "diesen Befehl gibt es nicht".
    Unerwaehnte Befehle antworten "inactive", also der Normalfall.
    """
    echt_lauf, echt_plattform = firewall._lauf, sys.platform

    def falsch_lauf(befehl, frist=60.0):
        for teil, wert in antworten.items():
            if teil in " ".join(befehl):
                return wert
        return (3, "inactive\n")

    firewall._lauf = falsch_lauf
    sys.platform = plattform
    try:
        return firewall.pruefen(5000)
    finally:
        firewall._lauf, sys.platform = echt_lauf, echt_plattform


def pruefe(name: str, bericht: dict, stufe: str, muss_enthalten: str = "") -> None:
    fehlende = [f for f in FELDER if f not in bericht]
    if fehlende:
        fehler.append(f"{name}: Felder fehlen: {', '.join(fehlende)}")
        return
    if bericht["stufe"] != stufe:
        fehler.append(f"{name}: Stufe {bericht['stufe']!r}, erwartet {stufe!r}")
        return
    zusammen = f"{bericht['was']} {bericht['rat']}"
    if muss_enthalten and muss_enthalten not in zusammen:
        fehler.append(f"{name}: {muss_enthalten!r} fehlt in {zusammen!r}")
        return
    print(f"  [ok]  {name:<38} {bericht['stufe']:<10} {bericht['was'][:46]}")


print("Linux")
pruefe("Raspberry Pi ohne Paketfilter",
       spiele("linux", {}), firewall.FREI, "frei")
pruefe("ufw laeuft - ohne Rechte nicht einsehbar",
       spiele("linux", {"systemctl": (0, "active\n")}),
       firewall.UNBEKANNT, "sudo ufw allow 5000/tcp")
pruefe("kein systemd - also keine Auskunft",
       spiele("linux", {"systemctl": None}), firewall.UNBEKANNT)

print("\nmacOS")
pruefe("Firewall ausgeschaltet",
       spiele("darwin", {"socketfilterfw": (0, "Firewall is disabled. (State = 0)\n")}),
       firewall.FREI, "frei")
pruefe("Firewall eingeschaltet",
       spiele("darwin", {"socketfilterfw": (0, "Firewall is enabled. (State = 1)\n")}),
       firewall.UNBEKANNT, "Systemeinstellungen")
pruefe("socketfilterfw nicht vorhanden",
       spiele("darwin", {"socketfilterfw": None}), firewall.UNBEKANNT)

print("\nSonstige")
pruefe("FreeBSD - unbekanntes System",
       spiele("freebsd14", {}), firewall.UNBEKANNT, "freebsd14")

# Die wichtigste Eigenschaft ueberhaupt: wo nichts bekannt ist, darf auch
# nichts behauptet werden. "unbekannt" muss "unbekannt" bleiben und darf nie
# als "frei" durchgehen - ein stiller Fehlalarm schickt die Fehlersuche in
# die falsche Richtung.
print("\nKeine Beruhigung ohne Wissen")
for name, plattform, antworten in (
        ("Linux ohne systemd", "linux", {"systemctl": None}),
        ("macOS ohne socketfilterfw", "darwin", {"socketfilterfw": None}),
        ("unbekanntes System", "freebsd14", {})):
    b = spiele(plattform, antworten)
    if b["geprueft"] or b["stufe"] == firewall.FREI:
        fehler.append(f"{name}: behauptet etwas, was es nicht wissen kann")
    else:
        print(f"  [ok]  {name:<38} sagt ehrlich nichts")

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Alle Wege liefern einen vollstaendigen, ehrlichen Bericht.")
