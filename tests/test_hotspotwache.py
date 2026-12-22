#!/usr/bin/env python3
"""Kein WLAN - Hotspot auf. WLAN zurueck - Hotspot zu.

DAS GEWUENSCHTE VERHALTEN

Der Anwender am 22.12.2026, in zwei Saetzen:

> *"solange die box nicht mit einem w-lan verbunden ist, sollte sie
> selbst einen hotspot oeffnen und den QR-Code anzeigen mit dem man
> das handy mit diesem hotspot verbinden kann"*

> *"sobald die box mit wlan verbunden ist, kann sie den hotspot wieder
> abschalten bis sie die verbindung zum w-lan wieder verliert"*

Ein ZUSTAND also, kein Einrichtungsschritt - und er gilt dauerhaft,
nicht nur beim ersten Start.

WARUM DAS HIER PRUEFBAR IST

Die Entscheidung steckt in ``wlan.Hotspotwache.beurteilen()``, einer
reinen Funktion: Sie bekommt Zustand und Uhrzeit uebergeben und sagt,
was zu tun ist. Haette sie ihre eigene Uhr, muesste diese Pruefung
echte Minuten verstreichen lassen oder Threads anhalten - so sind alle
Faelle in Millisekunden durchgespielt, auch der, der eine Stunde
dauert.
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


def main():
    print("--- Eine frische Box: sofort, ohne Frist ---")

    # Eine Box, die gerade ausgepackt wurde, hat kein Netz, auf das sie
    # warten koennte. Drei Minuten Schwarz vor dem ersten QR-Code
    # waeren drei Minuten, in denen jemand denkt, sie sei kaputt.
    w = wlan.Hotspotwache(frist=180)
    tun, grund = w.beurteilen(verbunden=False, hotspot_offen=False,
                              jetzt=1000.0)
    pruefe("Hotspot geht sofort auf", tun == "auf", f"{tun} ({grund})")
    pruefe("  und sagt warum", "nie verbunden" in grund, repr(grund))

    print("--- Laeuft er, wird er nicht noch einmal geoeffnet ---")

    tun, _ = w.beurteilen(False, hotspot_offen=True, jetzt=1020.0)
    pruefe("nichts zu tun", tun == "", repr(tun))

    print("--- WLAN kommt: Hotspot zu ---")

    tun, grund = w.beurteilen(verbunden=True, hotspot_offen=True,
                              jetzt=1100.0)
    pruefe("Hotspot geht zu", tun == "zu", f"{tun} ({grund})")
    tun, _ = w.beurteilen(True, hotspot_offen=False, jetzt=1120.0)
    pruefe("  und bleibt es", tun == "", repr(tun))

    print("--- WLAN faellt aus: erst die Frist abwarten ---")

    # Das ist der Fall, der eine zu kurze Frist teuer macht: Ein
    # Funkloch beim Staubsaugen darf keinen Hotspot aufmachen, der in
    # der Netzwerkliste der halben Nachbarschaft auftaucht.
    tun, grund = w.beurteilen(False, False, jetzt=1200.0)
    pruefe("sofort danach: nichts", tun == "", f"{tun} ({grund})")
    pruefe("  und sagt, wie lange noch", "wartet" in grund, repr(grund))

    for sekunden, erwartet in ((60, ""), (179, ""), (180, "auf"),
                               (600, "auf")):
        tun, grund = w.beurteilen(False, False, jetzt=1200.0 + sekunden)
        pruefe(f"  nach {sekunden:3} s: {erwartet or 'nichts'}",
               tun == erwartet, f"{tun} ({grund})")

    print("--- Ein kurzer Aussetzer loest nichts aus ---")

    # Weg bei 2000, wieder da bei 2030 - die Frist faengt bei einem
    # erneuten Ausfall von vorn an, nicht dort, wo sie stehengeblieben
    # ist. Sonst summierten sich zwei harmlose Wackler zu einem
    # Hotspot.
    w2 = wlan.Hotspotwache(frist=180)
    w2.beurteilen(True, False, 1900.0)            # einmal verbunden
    w2.beurteilen(False, False, 2000.0)           # weg
    w2.beurteilen(False, False, 2100.0)           # 100 s weg
    tun, _ = w2.beurteilen(True, False, 2130.0)   # wieder da
    pruefe("zurueck: nichts zu tun", tun == "", repr(tun))
    w2.beurteilen(False, False, 2200.0)           # erneut weg
    tun, grund = w2.beurteilen(False, False, 2300.0)   # 100 s weg
    pruefe("  die Frist faengt von vorn an", tun == "",
           f"{tun} ({grund}) - 100 s nach dem zweiten Ausfall")
    tun, _ = w2.beurteilen(False, False, 2381.0)       # 181 s
    pruefe("  und greift dann", tun == "auf", repr(tun))

    print("--- Die Frist selbst ---")

    pruefe("FRIST_OHNE_WLAN gibt es",
           hasattr(wlan, "FRIST_OHNE_WLAN"))
    pruefe("  und ist laenger als ein Router-Neustart",
           wlan.FRIST_OHNE_WLAN >= 120,
           f"{wlan.FRIST_OHNE_WLAN} s")
    pruefe("  aber keine halbe Stunde",
           wlan.FRIST_OHNE_WLAN <= 600,
           f"{wlan.FRIST_OHNE_WLAN} s")

    print("--- Die Wache im Server ---")

    srv = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
    pruefe("es gibt einen Thread dafuer",
           'name="hotspotwache"' in srv)
    pruefe("  er fragt beurteilen()", "beurteilen(" in srv)
    # DEN BLOCK PRUEFEN, nicht den Text irgendwo.
    #
    # Ein erster Anlauf suchte nur "Hotspotwache: %s" - das steht auch
    # in der Fehlermeldung beim Oeffnen, also blieb die Gegenprobe
    # "faengt keine Fehler mehr ab" gruen.
    block = srv[srv.index("def hotspotwache():"):]
    block = block[:block.index('name="hotspotwache"')]
    pruefe("  und faengt Fehler ab",
           "except Exception" in block and "log.warning" in block,
           "eine Wache, die stirbt, ist schlimmer als keine")
    pruefe("    und zwar um den ganzen Durchgang",
           block.index("try:") < block.index("beurteilen("),
           "das try muss VOR der Entscheidung beginnen")
    pruefe("  er wartet vor dem ersten Blick",
           "time.sleep(HOTSPOT_TAKT)" in srv,
           "sonst sieht er ein 'kein WLAN', das keines ist")
    pruefe("  und schickt das QR-SVG mit",
           'zugang["qr_svg"]' in srv)

    print("--- Und die Gegenseite im Portal ---")

    tvjs = (WURZEL / "pluggytv" / "web" / "static" / "js"
            / "tv.js").read_text(encoding="utf-8")
    pruefe("tv.js behandelt die Meldung",
           'msg.t === "hotspot"' in tvjs)
    pruefe("  und setzt das SVG ein", "msg.qr_svg" in tvjs)
    pruefe("  blendet bei laeuft=false aus",
           'classList.remove("open")' in tvjs)

    tvhtml = (WURZEL / "pluggytv" / "web" / "templates"
              / "tv.html").read_text(encoding="utf-8")
    for teil in ("hotspot", "hotspot-qr", "hotspot-ssid",
                 "hotspot-passwort"):
        pruefe(f"  es gibt #{teil}", f'id="{teil}"' in tvhtml)

    # Die Adresse, unter der die Box im Hotspot erreichbar ist.
    # NetworkManager vergibt sie fest - am 22.12.2026 gemessen.
    pruefe("  und nennt die Adresse im Hotspot",
           "10.42.0.1" in tvhtml)

    print()
    if fehler:
        print(f"{len(fehler)} Pruefung(en) rot:")
        for f in fehler:
            print(f"  - {f}")
        sys.exit(1)
    print("Alles gruen.")


if __name__ == "__main__":
    main()
