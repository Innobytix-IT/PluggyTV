"""Die Vorabpruefung des Ports muss die richtige Frage beantworten.

    python tests/test_portpruefung.py

Gefragt ist nicht "liegt auf diesem Port noch irgendetwas herum",
sondern "kann der Server gleich binden". Die beiden Fragen fallen
auseinander, sobald ein beendeter Server Verbindungen hinterlassen hat:
die gehen in den Zustand TIME-WAIT und bleiben dort 60 Sekunden.

Am 09.12.2026 an der Box im Protokoll gezaehlt:

    442 von 538 Serverstarts scheiterten an "Port 5000 ist belegt"
    das sind 82 Prozent

Je Neustart sieben vergebliche Anlaeufe im Abstand von acht Sekunden,
bis der achte durchkam - rund 65 Sekunden schwarzer Bildschirm, bei
jedem Neustart und bei jedem Kaltstart der Box. Die Ursache war eine
einzige Zeile: die Pruefung band ohne SO_REUSEADDR, "damit es genau
dann klappt, wenn wirklich frei ist".

Die Falle beim Suchen: TIME-WAIT-Sockets stehen NICHT in "ss -lnt",
denn das zeigt nur Lauscher. Der Port sah die ganze Zeit frei aus, und
die Fehlermeldung log trotzdem nicht.

GEPRUEFT WERDEN HIER ZWEI EIGENSCHAFTEN, die gleichzeitig gelten
muessen - eine allein waere die falsche Reparatur:

  * Ein echter Lauscher muss weiterhin blockieren. Sonst laufen zwei
    Instanzen, und genau das sollte die Pruefung einmal verhindern.

  * Ein TIME-WAIT-Rest darf nicht blockieren.

Und sie gelten nicht ueberall gleich: Windows legt SO_REUSEADDR anders
aus und erlaubt damit das Binden ueber einen AKTIVEN Lauscher hinweg.
Deshalb wird die Option nur unter Unix gesetzt - beim Bauen ist die
Pruefung sofort darueber gestolpert.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.__main__ import port_is_free                      # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


def freier_port() -> int:
    """Einen Port holen, den gerade niemand benutzt."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    nummer = s.getsockname()[1]
    s.close()
    return nummer


# --- 1. Ein echter Lauscher muss blockieren ----------------------------
print("--- Ein zweiter Server darf nicht starten ---")
port = freier_port()
lauscher = socket.socket()
lauscher.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
lauscher.bind(("127.0.0.1", port))
lauscher.listen(1)

frei, grund = port_is_free("127.0.0.1", port)
pruefe("waehrend gelauscht wird, ist der Port belegt", frei is False, grund)
pruefe("und der Grund wird durchgereicht", bool(grund), repr(grund))

lauscher.close()
frei, grund = port_is_free("127.0.0.1", port)
pruefe("danach ist er frei", frei is True, grund)


# --- 2. Ein TIME-WAIT-Rest darf nicht blockieren -----------------------
print()
print("--- Der Nachhall der eigenen Verbindungen ---")

if sys.platform == "win32":
    print("  [--]  unter Windows uebersprungen")
    print("        Dort wird SO_REUSEADDR bewusst NICHT gesetzt: Windows")
    print("        erlaubt damit das Binden ueber einen aktiven Lauscher")
    print("        hinweg, und das waere schlimmer als 60 Sekunden warten.")
    print("        Die 65 Sekunden fielen ohnehin auf der Box an, und die")
    print("        laeuft unter Linux.")
else:
    port = freier_port()
    lauscher = socket.socket()
    lauscher.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    lauscher.bind(("127.0.0.1", port))
    lauscher.listen(1)
    kunde = socket.create_connection(("127.0.0.1", port))
    bedient, _ = lauscher.accept()
    # Der Server schliesst zuerst - dann landet die Wartezeit auf SEINER
    # Seite, genau wie wenn PluggyTV beendet wird, waehrend die
    # Portalseite verbunden ist.
    bedient.close()
    kunde.close()
    lauscher.close()
    time.sleep(0.5)

    roh = subprocess.run(["ss", "-tanH", "sport = :%d" % port],
                         capture_output=True, text=True).stdout
    zustaende = [z.split()[0] for z in roh.splitlines() if z.split()]
    pruefe("es gibt einen TIME-WAIT-Rest", "TIME-WAIT" in zustaende,
           repr(zustaende))
    pruefe("und niemand lauscht mehr", "LISTEN" not in zustaende,
           repr(zustaende))

    frei, grund = port_is_free("127.0.0.1", port)
    pruefe("DER PORT GILT TROTZDEM ALS FREI", frei is True, grund)


# --- 3. Die Option sitzt nur dort, wo sie hingehoert -------------------
print()
print("--- Wo SO_REUSEADDR gesetzt wird ---")
quelle = (WURZEL / "pluggytv" / "__main__.py").read_text(encoding="utf-8")
stelle = quelle[quelle.index("def port_is_free"):]
stelle = stelle[:stelle.index("def has_console")]
pruefe("die Option wird ueberhaupt gesetzt", "SO_REUSEADDR" in stelle)
pruefe("aber nur ausserhalb von Windows",
       'sys.platform != "win32"' in stelle, "keine Plattformweiche")
pruefe("und die Begruendung steht dabei",
       "TIME-WAIT" in stelle and "Windows" in stelle)

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEin laufender Server blockiert, sein Nachhall nicht." % chr(10))
