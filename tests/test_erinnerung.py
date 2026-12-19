"""Erinnerungen an Sendungen - mit und ohne automatisches Umschalten.

    python tests/test_erinnerung.py

Telekom Entertain hatte Merkzettel, die beim Sendungsbeginn nichts taten;
ab etwa 2016 gab es auch die nicht mehr. Umgeschaltet hat die Box von selbst
nie. Hier liegt beides, und der Zuschauer waehlt beim Vormerken, was er
will.

WAS HIER WIRKLICH LAEUFT
------------------------
Der Wecker ist eine gewoehnliche Klasse, keine Closure in create_app - also
wird er hier WIRKLICH aufgerufen, nicht im Quelltext gesucht. `_runde` nimmt
den Zeitpunkt als Wert entgegen; damit laesst sich jede Lage nachstellen,
ohne eine Sekunde zu warten.

Die Routen brauchen Flask. Fehlt es - auf der Box fehlt es im System-Python -,
wird dieser Abschnitt uebersprungen statt rot zu melden. Was ohne Flask
prueffbar ist, laeuft trotzdem.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.erinnerung import (STATUS_ERLEDIGT,          # noqa: E402
                                 STATUS_GEMELDET,
                                 STATUS_GEPLANT,
                                 STATUS_VERPASST,
                                 VERFALL_MINUTEN,
                                 VORLAUF_MINUTEN, Wecker)

WURZEL = Path(__file__).resolve().parent.parent
TV_JS = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js").read_text(
    encoding="utf-8")
TV_HTML = (WURZEL / "pluggytv" / "web" / "templates" / "tv.html").read_text(
    encoding="utf-8")
TV_CSS = (WURZEL / "pluggytv" / "web" / "static" / "css" / "tv.css").read_text(
    encoding="utf-8")
SERVER_PY = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")

fehler: list[str] = []
ordner: list[Path] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


def ausschnitt(text: str, von: str, bis: str) -> str:
    a = text.find(von)
    if a < 0:
        return ""
    b = text.find(bis, a)
    return text[a:b] if b > a else text[a:]


def frischer_wecker():
    """Ein Wecker mit eigenem Ordner und Protokollen statt echter Wirkung."""
    ziel = Path(tempfile.mkdtemp(prefix="pluggy-wecker-"))
    ordner.append(ziel)
    w = Wecker(ziel)
    gemeldet: list[tuple[str, int, bool]] = []
    geschaltet: list[str] = []
    w.melder = lambda e, m: gemeldet.append((e.title, m, bool(e.switch)))

    def schalten(name: str):
        geschaltet.append(name)
        return True, f"Schalte auf {name}"

    w.umschalter = schalten
    return w, gemeldet, geschaltet, ziel


jetzt = datetime.now(timezone.utc)

print(f"--- Der Vorlauf betraegt {VORLAUF_MINUTEN} Minuten ---")
pruefe("so hat der Anwender es bestellt", VORLAUF_MINUTEN == 5,
       str(VORLAUF_MINUTEN))

print()
print("--- Die Einblendung kommt fuenf Minuten vorher, und genau einmal ---")
w, gemeldet, geschaltet, _ = frischer_wecker()
w.vormerken("ARD", "Tagesschau", jetzt + timedelta(minutes=30), False)

w._runde(jetzt + timedelta(minutes=20))
pruefe("zehn Minuten vorher noch nichts", gemeldet == [], str(gemeldet))

w._runde(jetzt + timedelta(minutes=25, seconds=5))
pruefe("fuenf Minuten vorher kommt sie", len(gemeldet) == 1, str(gemeldet))
pruefe("und nennt fuenf Minuten, nicht vier",
       gemeldet and gemeldet[0][1] == 5, str(gemeldet))

w._runde(jetzt + timedelta(minutes=26))
w._runde(jetzt + timedelta(minutes=27))
pruefe("danach kommt sie kein zweites Mal", len(gemeldet) == 1, str(gemeldet))
pruefe("der Eintrag merkt sich das", w.liste()[0]["status"] == STATUS_GEMELDET,
       w.liste()[0]["status"])

print()
print("--- Aufgerundet wird nach oben ---")
for rest, erwartet in ((299, 5), (271, 5), (240, 4), (119, 2), (5, 1)):
    w2, g2, _s, _o = frischer_wecker()
    w2.vormerken("ARD", "X", jetzt + timedelta(seconds=rest + 600), False)
    w2._runde(jetzt + timedelta(seconds=600))
    pruefe(f"{rest} Sekunden Rest ergeben {erwartet} Minuten",
           bool(g2) and g2[0][1] == erwartet,
           str(g2))
pruefe("round() haette bei 4:30 eine 4 ergeben - deshalb ceil",
       "math.ceil" in (WURZEL / "pluggytv" / "erinnerung.py").read_text(
           encoding="utf-8"), "")

print()
print("--- Nur erinnern, oder auch umschalten ---")
w, gemeldet, geschaltet, _ = frischer_wecker()
w.vormerken("ARD", "mit Umschalten", jetzt + timedelta(minutes=10), True)
w.vormerken("ZDF", "nur erinnern", jetzt + timedelta(minutes=10), False)

w._runde(jetzt + timedelta(minutes=6))
pruefe("beide werden gemeldet", len(gemeldet) == 2, str(gemeldet))
pruefe("die Meldung sagt, ob umgeschaltet wird",
       sorted(m[2] for m in gemeldet) == [False, True], str(gemeldet))

w._runde(jetzt + timedelta(minutes=10, seconds=1))
pruefe("nur der eine schaltet um", geschaltet == ["ARD"], str(geschaltet))
pruefe("beide sind danach erledigt",
       all(e["status"] == STATUS_ERLEDIGT for e in w.liste()),
       str([(e["title"], e["status"]) for e in w.liste()]))

print()
print(f"--- Nach {VERFALL_MINUTEN} Minuten wird nichts mehr nachgeholt ---")
w, _g, geschaltet, _ = frischer_wecker()
w.vormerken("RTL", "Spielfilm von gestern Abend",
            jetzt + timedelta(minutes=1), True)
w._runde(jetzt + timedelta(hours=9))
pruefe("die Box schaltet morgens nicht auf gestern Abend um",
       geschaltet == [], str(geschaltet))
pruefe("sie vermerkt es als verpasst",
       w.liste()[0]["status"] == STATUS_VERPASST, w.liste()[0]["status"])

w, _g, geschaltet, _ = frischer_wecker()
w.vormerken("Arte", "Konzert", jetzt + timedelta(minutes=1), True)
w._runde(jetzt + timedelta(minutes=4))
pruefe("ein traeger Augenblick wird dagegen noch nachgeholt",
       geschaltet == ["Arte"], str(geschaltet))

print()
print("--- Was abgelehnt gehoert ---")
w, _g, _s, _o = frischer_wecker()
eintrag, meldung = w.vormerken("ARD", "laeuft schon",
                               jetzt - timedelta(minutes=5), False)
pruefe("eine laufende Sendung nimmt er nicht an", eintrag is None, str(eintrag))
pruefe("und sagt warum", "laeuft bereits" in meldung, meldung)

a, _m = w.vormerken("ARD", "X", jetzt + timedelta(hours=2), False)
b, m2 = w.vormerken("ARD", "X", jetzt + timedelta(hours=2), False)
pruefe("zweimal dasselbe gibt denselben Eintrag", a is not None and a.id == b.id,
       f"{a} / {b}")
pruefe("und legt keinen zweiten an", len(w.liste()) == 1, str(w.liste()))
pruefe("mit einem Hinweis statt eines Fehlers", "vorgemerkt" in m2, m2)

print()
print("--- Ein Fehler im Melder bleibt nicht unsichtbar ---")
w, _g, _s, _o = frischer_wecker()


def kaputt(eintrag, minuten):
    raise RuntimeError("der Melder faellt um")


w.melder = kaputt
w.vormerken("ARD", "X", jetzt + timedelta(minutes=4), False)
try:
    w._runde(jetzt)
    pruefe("die Runde laeuft trotzdem zu Ende", True)
except Exception as ausnahme:                      # noqa: BLE001
    pruefe("die Runde laeuft trotzdem zu Ende", False, repr(ausnahme))
pruefe("und der Eintrag gilt als gemeldet, nicht als offen",
       w.liste()[0]["status"] == STATUS_GEMELDET, w.liste()[0]["status"])

print()
print("--- Die Liste ueberlebt einen Neustart ---")
w, _g, _s, ziel = frischer_wecker()
w.vormerken("ARD", "Tatort", jetzt + timedelta(hours=5), True)
w._runde(jetzt)                      # noch nichts faellig, aber gesichert
pruefe("die Datei heisst erinnerungen.json",
       (ziel / "erinnerungen.json").exists(), str(list(ziel.iterdir())))
roh = json.loads((ziel / "erinnerungen.json").read_text(encoding="utf-8"))
pruefe("ein Eintrag steht darin", len(roh) == 1, str(roh))

neu = Wecker(ziel)
pruefe("ein frischer Wecker liest ihn", len(neu.liste()) == 1, str(neu.liste()))
pruefe("das Umschalten ist mit gespeichert",
       neu.liste()[0]["switch"] is True, str(neu.liste()))

# Eine schon gemeldete Erinnerung muss nach einem Neustart wieder offen sein:
# die Einblendung lebte in der Portalseite, und die ist weg.
w2, gem2, _s, ziel2 = frischer_wecker()
w2.vormerken("ZDF", "heute", jetzt + timedelta(minutes=4), False)
w2._runde(jetzt)
pruefe("vor dem Neustart gilt sie als gemeldet",
       w2.liste()[0]["status"] == STATUS_GEMELDET, w2.liste()[0]["status"])
nach = Wecker(ziel2)
pruefe("nach dem Neustart ist sie wieder offen",
       nach.liste()[0]["status"] == STATUS_GEPLANT, nach.liste()[0]["status"])

kaputte = Path(tempfile.mkdtemp(prefix="pluggy-wecker-"))
ordner.append(kaputte)
(kaputte / "erinnerungen.json").write_text("{kein JSON", encoding="utf-8")
try:
    pruefe("eine unlesbare Datei legt den Wecker nicht lahm",
           Wecker(kaputte).liste() == [])
except Exception as ausnahme:                      # noqa: BLE001
    pruefe("eine unlesbare Datei legt den Wecker nicht lahm", False,
           repr(ausnahme))

print()
print("--- Der Wecker haengt im Server ---")
pruefe("er wird beim Aufbau eingerichtet",
       "WECKER = erinnerung_modul.Wecker(app_dir())" in SERVER_PY, "")
pruefe("seine Liste liegt neben der config.json, nicht im Aufnahmeordner",
       "Wecker(app_dir())" in SERVER_PY
       and "Wecker(aufnahmeordner" not in SERVER_PY, "")
pruefe("umgeschaltet wird ueber den Fernsehdienst",
       "WECKER.umschalter = tv.switch_to" in SERVER_PY, "")
melder = ausschnitt(SERVER_PY, "def erinnerung_melden(", "WECKER.melder =")
pruefe("die Meldung traegt Titel, Sender und Minuten",
       all(s in melder for s in ('"titel"', '"kanal"', '"minuten"')), melder[:300])
pruefe("und sagt dazu, ob umgeschaltet wird",
       '"umschalten"' in melder, melder[:300])
# Nur wo es ein Repository gibt. Auf der Box liegt eine reine Dateikopie ohne
# .gitignore, und diese Pruefung meldete dort am 19.12.2026 rot - fuer etwas,
# das die Box gar nichts angeht.
gitignore = WURZEL / ".gitignore"
if gitignore.exists():
    pruefe("die Erinnerungsdatei steht in .gitignore",
           "erinnerungen.json" in gitignore.read_text(encoding="utf-8"), "")
else:
    print("  (.gitignore gibt es hier nicht - kein Arbeitsbaum)")


print()
print("--- Die Seite macht es sichtbar ---")
pruefe("die Einblendung hat ihren Platz", 'id="wecker"' in TV_HTML, "")
pruefe("sie liegt ausserhalb der Buehne",
       TV_HTML.find('id="wecker"') > TV_HTML.find('id="detail"'), "")
pruefe("auf der Meldungsebene, also ueber der Uebersicht",
       "var(--ebene-meldung)" in ausschnitt(TV_CSS, "#wecker {", "}"), "")
pruefe("in der Ruhe bleibt sie aus",
       "body.ruhe #wecker" in TV_CSS, "")

zeigen = ausschnitt(TV_JS, "    zeigen(msg) {", "    verbergen() {")
pruefe("sie nennt Titel und Sender",
       "msg.titel" in zeigen and "msg.kanal" in zeigen, zeigen[:300])
pruefe("sie sagt, in wie vielen Minuten es losgeht",
       "beginnt in" in zeigen, zeigen[:300])
pruefe("eine Minute heisst Minute, nicht Minuten",
       '"Minute" : "Minuten"' in zeigen, zeigen[:400])
pruefe("sie kuendigt das Umschalten an",
       "wird dann eingeschaltet" in zeigen, zeigen[:400])
pruefe("sie steht eine Minute, nicht vier Sekunden",
       "MS: 60000" in TV_JS, "")
pruefe("die Nachricht kommt vom Server an",
       'msg.t === "erinnerung"' in TV_JS, "")

print()
print("--- Vormerken geht von der Sendung aus ---")
pruefe("beide Knoepfe stehen im Sendungsfenster",
       'id="detail-merk"' in TV_HTML and 'id="detail-merk-um"' in TV_HTML, "")
knoepfe = ausschnitt(TV_JS, "    merkKnoepfe(kanal, sendung) {",
                     "    /** Vormerken oder streichen")
pruefe("liegt schon eine vor, nimmt der Knopf sie weg",
       "Nicht mehr erinnern" in knoepfe, knoepfe[:400])

# Die Beschriftung muss auf einen Knopf von 135 Pixeln passen. "Erinnerung
# mit Umschalten streichen" waren 38 Zeichen und brachen am 19.12.2026 auf
# dem Fernseher auf drei Zeilen - nachgemessen an scrollWidth > clientWidth.
import re                                                      # noqa: E402
beschriftungen = re.findall(r'"(\\u\{1F514\}[^"]*)"', knoepfe)
lang = [b for b in beschriftungen if len(b.replace("\\u{1F514}", "X")) > 26]
pruefe("keine Beschriftung ist laenger als ein Knopf breit ist",
       not lang, str(lang))

wann = ausschnitt(TV_JS, "    wannZeile(kanal, sendung) {",
                  "    /** Die beiden Erinnerungsknoepfe")
pruefe("ob umgeschaltet wird, steht in der Zeile unter dem Titel",
       "erinnert und schaltet um" in wann, wann[:600])
pruefe("und ohne Umschalten steht dort das andere",
       '"\\u00b7 \\u{1F514} erinnert"' in wann.replace(" ", "")
       or "\\u{1F514} erinnert\"" in wann, wann[:600])
pruefe("die Zeile wird nach dem Vormerken erneuert",
       "this.wannZeile(this.kanal, this.sendung);" in TV_JS, "")

pruefe("die Knopfleiste des Sendungsfensters darf umbrechen",
       "#detail .sheet-buttons { flex-wrap: wrap; }" in TV_CSS, "")
# Es gab diese Regel schon einmal, 400 Zeilen weiter oben, mit "flex: 1".
# Meine neue gewann nur durch die Reihenfolge im Stylesheet. Zwei Regeln
# fuer denselben Selektor an zwei Orten gehen beim naechsten Mal
# auseinander - am 19.12.2026 von der Gegenprobe aufgedeckt.
pruefe("und es gibt diese Regel nur an einer Stelle",
       TV_CSS.count("#detail .sheet-buttons .btn") == 1,
       f"{TV_CSS.count('#detail .sheet-buttons .btn')} Stellen")

pruefe("und die Knoepfe nehmen die Breite ihres Textes",
       "flex: 1 1 auto;" in ausschnitt(TV_CSS, "#detail .sheet-buttons .btn {", "}"),
       ausschnitt(TV_CSS, "#detail .sheet-buttons .btn {", "}"))

# Nicht nach dem Wort "vorbei" und einem "display = none" irgendwo suchen:
# beides steht auch dann noch da, wenn man den ganzen Block entfernt - das
# eine in der Zuweisung, das andere im Zweig fuer die vorhandene Erinnerung.
# Die Gegenprobe am 19.12.2026 hat genau das aufgedeckt. Geprueift wird
# deshalb die Bedingung selbst und dass unter ihr BEIDE Knoepfe verschwinden.
vorbei_zweig = ausschnitt(knoepfe, "if (vorbei && !merker) {",
                          'nur.style.display = "";')
pruefe("was laeuft oder vorbei ist, bekommt keinen Knopf",
       "if (vorbei && !merker) {" in knoepfe, knoepfe[:600])
pruefe("und dann sind beide Knoepfe weg, nicht nur einer",
       vorbei_zweig.count('style.display = "none"') == 2,
       vorbei_zweig[:400])


pruefe("der eine Knopf merkt ohne Umschalten vor",
       "Detail.merken(false)" in TV_JS, "")
pruefe("der andere mit", "Detail.merken(true)" in TV_JS, "")

fuer = ausschnitt(TV_JS, "    fuerSendung(kanalName, sendung) {\n      const liste",
                  "    async setzen(")
pruefe("die Plakette gilt nur fuer offene Erinnerungen",
       '"geplant"' in fuer and '"gemeldet"' in fuer, fuer[:400])
pruefe("verglichen wird der Beginn als Zeitpunkt",
       "getTime() === von" in fuer, fuer[:400])
pruefe("die Uebersicht traegt eine eigene Plakette",
       "merkmark" in TV_JS and ".merkmark" in TV_CSS, "")
pruefe("mit eigener Farbe, wenn die Box umschaltet",
       ".merkmark.schaltet" in TV_CSS, "")

print()
print("--- Die Routen ---")
try:
    import flask                                    # noqa: F401
except ImportError:
    print("  (uebersprungen - Flask fehlt in diesem Python)")
else:
    from pluggytv import config as config_modul
    from pluggytv import server as server_modul

    arbeit = Path(tempfile.mkdtemp(prefix="pluggy-routen-"))
    ordner.append(arbeit)
    config_modul.app_dir = lambda: arbeit           # noqa: E731
    server_modul.app_dir = lambda: arbeit           # noqa: E731

    cfg = config_modul.Config.load(arbeit / "config.json")
    cfg.security.trust_local = True
    cfg.security.trust_proxy = False
    app, _aufnahme, dienst = server_modul.create_app(cfg)
    app.config["TESTING"] = True
    klient = app.test_client()

    sender = dienst.store.channels[0].name if dienst.store.channels else ""
    beginn = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()

    a = klient.get("/api/erinnerungen")
    pruefe("die Liste laesst sich abfragen", a.status_code == 200,
           str(a.status_code))
    pruefe("sie nennt den Vorlauf",
           (a.get_json() or {}).get("lead_minutes") == VORLAUF_MINUTEN,
           str(a.get_json()))

    a = klient.post("/api/erinnerungen", json={
        "channel": sender, "title": "Probe", "start": beginn, "switch": True})
    pruefe("vormerken wird angenommen",
           a.status_code == 200 and (a.get_json() or {}).get("ok"),
           f"{a.status_code} {a.get_json()}")
    kennung = ((a.get_json() or {}).get("reminder") or {}).get("id", "")
    pruefe("das Umschalten ist vermerkt",
           ((a.get_json() or {}).get("reminder") or {}).get("switch") is True,
           str(a.get_json()))

    a = klient.post("/api/erinnerungen",
                    json={"channel": "gibtsnicht", "start": beginn})
    pruefe("ein unbekannter Sender wird abgelehnt", a.status_code == 404,
           str(a.status_code))
    a = klient.post("/api/erinnerungen",
                    json={"channel": sender, "start": "morgen frueh"})
    pruefe("eine unlesbare Zeit wird abgelehnt", a.status_code == 400,
           str(a.status_code))
    a = klient.post("/api/erinnerungen",
                    json={"channel": sender, "start": "2026-12-20T20:15:00"})
    pruefe("eine Zeit ohne Zeitversatz wird abgelehnt", a.status_code == 400,
           str(a.status_code))

    a = klient.post("/api/erinnerungen/weg", json={"id": kennung})
    pruefe("streichen geht", a.status_code == 200, str(a.status_code))
    a = klient.post("/api/erinnerungen/weg", json={"id": "gibtsnicht"})
    pruefe("eine unbekannte Kennung wird abgelehnt", a.status_code == 404,
           str(a.status_code))

    a = klient.get("/api/epg?hours=24&from=2026-12-20T00:00:00%2B01:00")
    pruefe("das Programm laesst sich fuer einen anderen Tag abfragen",
           a.status_code == 200, str(a.status_code))
    pruefe("und die Antwort nennt die Anzahl der Reiter",
           "days" in (a.get_json() or {}), str(sorted(a.get_json() or {})))

    a = klient.get("/tv")
    pruefe("die Portalseite laedt weiterhin", a.status_code == 200,
           str(a.status_code))

    if server_modul.WECKER:
        server_modul.WECKER.beenden()
    if server_modul.RECORDER:
        server_modul.RECORDER.beenden()

for pfad in ordner:
    shutil.rmtree(pfad, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Fuenf Minuten vorher Bescheid, und auf Wunsch schaltet sie um.")
