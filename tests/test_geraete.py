"""Ein einmal gekoppeltes Handy bleibt gekoppelt.

    python tests/test_geraete.py

Wer seine Fernbedienung anlernt, tut das einmal - nicht jeden Abend. Vorher
lagen die Anmeldungen nur im Arbeitsspeicher: mit dem Server verschwanden
sie, und das Handy stand beim naechsten Start wieder vor QR-Code und PIN.
Dazu kam eine Frist von zwoelf Stunden, die auch ohne Neustart ablief.

Das faellt im Betrieb kaum auf und aergert trotzdem jedes Mal: es sieht
nicht nach einem Fehler aus, sondern nach "so ist das eben". Deshalb steht
es hier fest.

Gearbeitet wird in einem eigenen Ordner; die Geraeteliste des Anwenders
wird nicht angefasst. Ohne pytest, damit es ueberall laeuft, wo Python
laeuft.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.config import SecurityConfig          # noqa: E402
from pluggytv.security import SecurityManager       # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


ordner = Path(tempfile.mkdtemp())
datei = ordner / "geraete.json"
PIN = "123456"


def wache(merken: bool = True) -> SecurityManager:
    """Einen frisch gestarteten Server nachstellen."""
    return SecurityManager(
        SecurityConfig(pin=PIN, session_hours=12, remember_devices=merken),
        datei)


print("Ein Handy koppelt sich an")
erster = wache()
sitzung = erster.check_pin(PIN, "192.168.1.50")
pruefe("PIN wird angenommen", sitzung is not None)
if sitzung is None:
    print("\nOhne Anmeldung ist der Rest sinnlos.")
    sys.exit(1)
pruefe("die Geraeteliste wird angelegt", datei.exists(), str(datei))
pruefe("das Geraet zaehlt als bekannt",
       len(erster.active_sessions()) == 1, str(len(erster.active_sessions())))

print("\nDer Server wird neu gestartet")
zweiter = wache()
pruefe("das Handy ist weiterhin bekannt",
       zweiter.get_session(sitzung.token) is not None)
pruefe("und es ist dasselbe Geraet",
       (zweiter.get_session(sitzung.token) or sitzung).address == "192.168.1.50")

print("\nDie Anmeldung laeuft nicht ueber Nacht ab")
rest_tage = (sitzung.expires - time.time()) / 86400
pruefe("sie gilt laenger als ein Jahr", rest_tage > 365, f"{rest_tage:.0f} Tage")

print("\nAbmelden wirkt - und zwar dauerhaft")
zweiter.revoke(sitzung.token)
pruefe("sofort abgemeldet", zweiter.get_session(sitzung.token) is None)
dritter = wache()
pruefe("auch nach einem Neustart abgemeldet",
       dritter.get_session(sitzung.token) is None)

print("\nWer es anders will, schaltet es ab")
datei.unlink(missing_ok=True)
kurz = wache(merken=False)
kurze_sitzung = kurz.check_pin(PIN, "192.168.1.51")
pruefe("ohne remember_devices gilt session_hours",
       kurze_sitzung is not None
       and abs((kurze_sitzung.expires - time.time()) - 12 * 3600) < 60,
       f"{(kurze_sitzung.expires - time.time()) / 3600:.1f} Stunden"
       if kurze_sitzung else "keine Sitzung")

print("\nEine kaputte Liste darf den Start nicht verhindern")
datei.write_text("{kein gueltiges JSON", encoding="utf-8")
try:
    trotzdem = wache()
    pruefe("der Server kommt trotzdem hoch", True)
    pruefe("und nimmt danach wieder Anmeldungen an",
           trotzdem.check_pin(PIN, "192.168.1.52") is not None)
except Exception as ausnahme:                      # noqa: BLE001
    pruefe("der Server kommt trotzdem hoch", False, repr(ausnahme))

shutil.rmtree(ordner, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Einmal gekoppelt bleibt gekoppelt.")
