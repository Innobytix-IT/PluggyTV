"""Der Knopf "PIN am Fernseher zeigen", wenn eine Fremd-App laeuft.

    python tests/test_pin_app.py

Der Anwender am 21.12.2026: "solange die App offen und im Vordergrund
ist, wird die PIN nicht angezeigt". So war es auch - gezeichnet wird die
PIN von der Portalseite, und die liegt dann hinter dem App-Fenster. Der
Knopf tat nichts Sichtbares.

Sein Vorschlag: der Knopf soll die App schliessen und zum Portal
zurueckfuehren. Genau das wird hier geprueft.

DIE ROUTE WIRD WIRKLICH GERUFEN

Sie ist eine Closure in create_app, aber das macht sie nicht
unpruefbar: app_dir wird auf einen Wegwerfordner gebogen und
trust_local gesetzt, dann antwortet sie einem test_client. Der
App-Starter wird durch eine Attrappe ersetzt, die mitschreibt, ob
jemand sie schliessen wollte.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

WURZEL = Path(__file__).resolve().parent.parent
SERVER_PY = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
LOGIN = (WURZEL / "pluggytv" / "web" / "templates"
         / "login.html").read_text(encoding="utf-8")

fehler: list[str] = []
ordner: list[Path] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


class AppAttrappe:
    """Tut so, als liefe eine Fremd-App - und merkt sich das Schliessen."""

    def __init__(self, laeuft: bool, name: str = "Netflix",
                 gelingt: bool = True):
        self._laeuft = laeuft
        self._name = name
        self._gelingt = gelingt
        self.stops = 0

    def status(self):
        return {"running": self._laeuft,
                "name": self._name if self._laeuft else "",
                "processes": 3 if self._laeuft else 0}

    def laeuft(self):
        return self._laeuft

    def stop(self):
        self.stops += 1
        if self._gelingt:
            self._laeuft = False
            return True, ""
        return False, "Fenster liess sich nicht schliessen"


print("--- Was im Quelltext stehen muss ---")
pruefe("die Route fragt nach einer laufenden App",
       "app_stand = APPS.status()" in SERVER_PY, "")
pruefe("und schliesst sie",
       "ok_zu, warum = APPS.stop()" in SERVER_PY, "")
pruefe("die Antwort nennt, was geschlossen wurde",
       "closed=app_zu" in SERVER_PY, "")
pruefe("die Anmeldeseite sagt es dem Anwender",
       "daten.closed" in LOGIN, "")
# Ging das Schliessen schief, darf die Seite nicht behaupten, es sei
# geschlossen worden.
pruefe("misslingt es, wird nichts behauptet",
       "            if not ok_zu:\n                app_zu = \"\""
       in SERVER_PY.replace("\r\n", "\n"), "")

print()
try:
    import flask                                       # noqa: F401
except ImportError:
    print("  (die Routen uebersprungen - Flask fehlt in diesem Python)")
else:
    from pluggytv import config as config_modul
    from pluggytv import server as server_modul

    def frischer_server():
        arbeit = Path(tempfile.mkdtemp(prefix="pluggy-pin-"))
        ordner.append(arbeit)
        config_modul.app_dir = lambda: arbeit          # noqa: E731
        server_modul.app_dir = lambda: arbeit          # noqa: E731
        cfg = config_modul.Config.load(arbeit / "config.json")
        cfg.security.trust_local = True
        cfg.security.trust_proxy = False
        app, _a, _d = server_modul.create_app(cfg)
        app.config["TESTING"] = True
        return app.test_client()

    # PIN_KNOPF_FENSTER steht INNERHALB von create_app, laesst sich also
    # nicht von aussen kleiner stellen. Die Route setzt damit einen
    # Zeitgeber auf drei Minuten, und threading.Timer ist kein
    # Hintergrundfaden - die Pruefung haenge am Ende minutenlang.
    #
    # Darum wird der Zeitgeber selbst stillgelegt. Was er tut, gehoert
    # zum Ruhezustand und nicht zu dieser Frage; geprueft wird hier, ob
    # die App beiseite geraeumt wird.
    #
    # Die Sperre von 20 Sekunden stoert nicht: jeder Fall bekommt einen
    # frischen Server, und damit faengt die Uhr neu an.
    class KeinZeitgeber:
        def __init__(self, *a, **k):
            pass

        def start(self):
            pass

    alt_timer = server_modul.threading.Timer
    alt_apps = server_modul.APPS
    server_modul.threading.Timer = KeinZeitgeber

    try:
        print("--- Laeuft eine App, wird sie geschlossen ---")
        attrappe = AppAttrappe(True, "Netflix")
        server_modul.APPS = attrappe
        klient = frischer_server()
        a = klient.post("/api/pin-am-fernseher", json={})
        d = a.get_json() or {}
        pruefe("der Knopf wird angenommen",
               a.status_code == 200 and d.get("ok"),
               f"{a.status_code} {d}")
        pruefe("die App wurde geschlossen", attrappe.stops == 1,
               f"{attrappe.stops} Versuche")
        pruefe("und die Antwort nennt sie beim Namen",
               d.get("closed") == "Netflix", str(d.get("closed")))

        print()
        print("--- Laeuft keine, wird nichts geschlossen ---")
        attrappe2 = AppAttrappe(False)
        server_modul.APPS = attrappe2
        klient = frischer_server()
        a = klient.post("/api/pin-am-fernseher", json={})
        d = a.get_json() or {}
        pruefe("der Knopf wird trotzdem angenommen",
               a.status_code == 200 and d.get("ok"), f"{a.status_code} {d}")
        pruefe("niemand wurde geschlossen", attrappe2.stops == 0,
               f"{attrappe2.stops} Versuche")
        pruefe("und die Antwort behauptet es auch nicht",
               not d.get("closed"), str(d.get("closed")))

        print()
        print("--- Misslingt das Schliessen, wird nichts versprochen ---")
        attrappe3 = AppAttrappe(True, "Joyn", gelingt=False)
        server_modul.APPS = attrappe3
        klient = frischer_server()
        a = klient.post("/api/pin-am-fernseher", json={})
        d = a.get_json() or {}
        pruefe("es wurde versucht", attrappe3.stops == 1,
               f"{attrappe3.stops} Versuche")
        pruefe("aber nichts behauptet", not d.get("closed"),
               str(d.get("closed")))
    finally:
        server_modul.threading.Timer = alt_timer
        server_modul.APPS = alt_apps

for p in ordner:
    shutil.rmtree(p, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Der Knopf raeumt die App beiseite, bevor die PIN erscheint.")
