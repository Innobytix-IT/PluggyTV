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
    # Drei Argumente: der dritte ist, was WIRKLICH geschieht. Bei zwei
    # Umschaltwuenschen auf denselben Augenblick gewinnt nur einer, und
    # eintrag.switch sagt darueber nichts mehr.
    w.melder = lambda e, m, s: gemeldet.append((e.title, m, bool(s)))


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


def kaputt(eintrag, minuten, schaltet):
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
print("--- Zwei Umschaltwuensche auf denselben Augenblick ---")
# Am 19.12.2026 standen zwei Erinnerungen auf 20:15:00, beide mit
# Umschalten: "Wer weiss wie wann was war?" auf RTL und "The Chosen" auf
# Bibel TV. Nachgestellt ergab das: erst RTL, dann sofort Bibel TV, und die
# RTL-Sendung war verloren, ohne dass jemand es erfahren haette.
w, gemeldet, geschaltet, _ = frischer_wecker()
gleich = jetzt + timedelta(minutes=30)
erste, hinweis1 = w.vormerken("RTL", "Wer weiss wie wann was war?",
                              gleich, True)
pruefe("die erste darf umschalten", erste.switch is True, str(erste))
pruefe("und bekommt keinen Hinweis", hinweis1 == "", repr(hinweis1))

zweite, hinweis2 = w.vormerken("Bibel TV", "The Chosen", gleich, True)
pruefe("die zweite wird trotzdem angelegt", zweite is not None, str(zweite))
pruefe("aber ohne Umschalten", zweite.switch is False, str(zweite))
pruefe("und sagt, wer ihr zuvorgekommen ist",
       "RTL" in hinweis2 and "nur erinnert" in hinweis2, repr(hinweis2))

w._runde(jetzt + timedelta(minutes=26))
pruefe("beide werden eingeblendet", len(gemeldet) == 2, str(gemeldet))
pruefe("aber nur eine verspricht das Umschalten",
       sorted(m[2] for m in gemeldet) == [False, True], str(gemeldet))

w._runde(jetzt + timedelta(minutes=30, seconds=1))
pruefe("und es wird genau einmal umgeschaltet", geschaltet == ["RTL"],
       str(geschaltet))

# Zwei Minuten auseinander zaehlt noch als derselbe Augenblick: der zweite
# Wechsel schnitte dem ersten den Anfang ab.
w2, _g, _s, _o = frischer_wecker()
w2.vormerken("RTL", "A", jetzt + timedelta(minutes=30), True)
_e, h = w2.vormerken("VOX", "B", jetzt + timedelta(minutes=31), True)
pruefe("eine Minute spaeter gilt noch als Zusammenstoss", h != "", repr(h))
_e2, h2 = w2.vormerken("ntv", "C", jetzt + timedelta(minutes=40), True)
pruefe("zehn Minuten spaeter nicht mehr", h2 == "", repr(h2))

# Die zweite Reihe: eine Liste von der Platte kann zwei Umschalter
# enthalten, die vormerken() nie gesehen hat - genau zwei standen es.
w3, gemeldet3, geschaltet3, ordner3 = frischer_wecker()
a3, _ = w3.vormerken("RTL", "Alt", jetzt + timedelta(minutes=30), True)
b3, _ = w3.vormerken("Bibel TV", "Neu", jetzt + timedelta(minutes=30), False)
with w3._lock:                                     # von Hand, wie frueher
    w3._liste[b3.id].switch = True

# Schon die Einblendung muss die Wahrheit sagen. Hier faellt zum ersten Mal
# auseinander, was vorgemerkt ist (beide switch=True) und was geschieht
# (nur RTL) - der einzige Fall, der das trennt.
w3._runde(jetzt + timedelta(minutes=26))
versprechen = {t: s for t, _m, s in gemeldet3}
pruefe("die Einblendung der aelteren verspricht das Umschalten",
       versprechen.get("Alt") is True, str(gemeldet3))
pruefe("die der juengeren verspricht es NICHT",
       versprechen.get("Neu") is False, str(gemeldet3))

w3._runde(jetzt + timedelta(minutes=30, seconds=1))
pruefe("auch dann wird nur einmal umgeschaltet",
       len(geschaltet3) == 1, str(geschaltet3))
pruefe("und zwar auf die zuerst vorgemerkte",
       geschaltet3 == ["RTL"], str(geschaltet3))

# Die Gegenseite: zwei Umschalter zu VERSCHIEDENEN Zeiten duerfen beide.
# Ohne diese Pruefung haelt alles auch dann, wenn das Zeitfenster in
# _darf_schalten gar nicht abgefragt wird - dann gewinnt der erste
# Umschalter der Liste fuer immer, und jede spaetere Erinnerung waere
# stumm. Genau das hat die Gegenprobe am 19.12.2026 offengelegt.
w4, _g4, geschaltet4, _o4 = frischer_wecker()
w4.vormerken("RTL", "Frueh", jetzt + timedelta(minutes=30), True)
_e4, h4 = w4.vormerken("VOX", "Spaet", jetzt + timedelta(minutes=50), True)
pruefe("zwanzig Minuten Abstand sind kein Zusammenstoss", h4 == "", repr(h4))
w4._runde(jetzt + timedelta(minutes=30, seconds=1))
w4._runde(jetzt + timedelta(minutes=50, seconds=1))
pruefe("beide schalten um, jede zu ihrer Zeit",
       geschaltet4 == ["RTL", "VOX"], str(geschaltet4))

# Und derselbe Fall rueckwaerts: die SPAETERE Sendung zuerst vorgemerkt.
#
# Das ist der Fall, der das Zeitfenster in _darf_schalten wirklich braucht.
# Ohne es gewinnt schlicht der erste offene Umschalter der Liste - und der
# ist hier der, dessen Augenblick noch gar nicht gekommen ist. Die frueher
# beginnende Sendung bliebe stumm. Die Reihenfolge oben deckt das nicht
# auf, weil der erste Eintrag dort beim zweiten Durchgang schon erledigt
# ist und gar nicht mehr mitzaehlt.
w5, _g5, geschaltet5, _o5 = frischer_wecker()
w5.vormerken("RTL", "Spaeter Abend", jetzt + timedelta(minutes=50), True)
w5.vormerken("VOX", "Frueher Abend", jetzt + timedelta(minutes=30), True)
w5._runde(jetzt + timedelta(minutes=30, seconds=1))
pruefe("die frueher beginnende schaltet, obwohl sie spaeter vorgemerkt wurde",
       geschaltet5 == ["VOX"], str(geschaltet5))
w5._runde(jetzt + timedelta(minutes=50, seconds=1))
pruefe("und die andere danach ebenfalls",
       geschaltet5 == ["VOX", "RTL"], str(geschaltet5))

# Zwei von Hand gesetzte Umschalter, 90 Sekunden auseinander - also knapp
# innerhalb des Kollisionsfensters, aber in zwei verschiedenen Runden
# faellig. Nach der ersten Runde ist der eine erledigt; zaehlte er dann
# noch mit, verloere auch der zweite, und es schaltete UEBERHAUPT keiner
# um. Das ist der Fall, fuer den _darf_schalten den Status abfragt.
# Der frueher Beginnende steht auch zuerst in der Liste und gewinnt die
# erste Runde. In der zweiten muss der andere drankommen - dafuer darf der
# inzwischen erledigte Erste nicht mehr mitzaehlen.
w6, _g6, geschaltet6, _o6 = frischer_wecker()
e6, _ = w6.vormerken("VOX", "Faengt frueher an",
                     jetzt + timedelta(minutes=30), True)
f6, _ = w6.vormerken("RTL", "Neunzig Sekunden spaeter",
                     jetzt + timedelta(minutes=31, seconds=30), False)
with w6._lock:                                     # von Hand, wie frueher
    w6._liste[f6.id].switch = True
w6._runde(jetzt + timedelta(minutes=30, seconds=1))
pruefe("in der ersten Runde schaltet der frueher Beginnende",
       geschaltet6 == ["VOX"], str(geschaltet6))
w6._runde(jetzt + timedelta(minutes=31, seconds=31))
pruefe("und der zweite kommt danach trotzdem zum Zug",
       geschaltet6 == ["VOX", "RTL"], str(geschaltet6))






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
pruefe("mehrere zugleich ueberschreiben einander nicht",
       "this.eintraege.push(" in zeigen, zeigen[:400])
pruefe("und die Ueberschrift wird dann zur Mehrzahl",
       '"Erinnerungen" : "Erinnerung"' in zeigen, zeigen[:800])
pruefe("mehr als drei zeigt sie nicht",
       "HOECHSTENS" in zeigen, zeigen[:800])
pruefe("der Rahmen faerbt sich, wenn EINE von ihnen umschaltet",
       "this.eintraege.some((e) => e.umschalten)" in zeigen, zeigen[:900])
pruefe("beim Verbergen wird die Liste geleert",
       "this.eintraege = [];" in ausschnitt(TV_JS, "    verbergen() {\n"
                                            "      clearTimeout(this.timer);\n"
                                            "      this.eintraege", "  };"),
       "")
pruefe("die Seite hat einen Platz fuer mehrere",
       'id="wecker-liste"' in TV_HTML, "")
pruefe("und ein Strich trennt sie",
       "#wecker .w-eintrag + .w-eintrag" in TV_CSS, "")
pruefe("die Einblendung nennt, was wirklich geschieht - nicht was vorgemerkt war",
       "umschalten: Boolean(msg.umschalten)" in zeigen, zeigen[:600])

print()
print("--- Ein abgelehntes Umschalten wird gesagt ---")
setzen = ausschnitt(TV_JS, "    async setzen(kanalName, sendung, umschalten) {",
                    "    async streichen(")
# Nicht nur "inhalt.note" suchen: das steht auch in der Angabe der Dauer,
# und die Pruefung hielt deshalb noch, nachdem der Grund aus dem Text
# entfernt war. Von der Gegenprobe am 19.12.2026 aufgedeckt.
pruefe("der Grund aus der Antwort wird gezeigt",
       "toast(inhalt.note || (umschalten" in setzen, setzen[:600])

pruefe("und laenger als eine gewoehnliche Meldung",
       "7000" in setzen, setzen[:800])
melden_server = ausschnitt(SERVER_PY, "def erinnerung_melden(", "WECKER.melder =")
pruefe("der Server schickt das entschiedene Umschalten, nicht das vorgemerkte",
       "bool(schaltet)" in melden_server, melden_server[:400])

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

# Plakette und Zeile zeigen "switches" - was wirklich geschieht -, nicht
# "switch" - was vorgemerkt wurde. Zielen zwei auf denselben Augenblick,
# bekommt ihn nur eine, und die andere darf nichts anderes behaupten.
glocke = ausschnitt(TV_JS, "      const merker = Erinnerungen.fuerSendung(",
                    "      knopf.title =")
pruefe("die Plakette zeigt, was wirklich geschieht",
       "merker.switches" in glocke and "merker.switch ?" not in glocke,
       glocke[:500])
pruefe("der Tooltip ebenso",
       "merker.switches" in ausschnitt(TV_JS, "      knopf.title =",
                                       "      knopf.addEventListener"), "")
pruefe("und die Zeile unter dem Sendungstitel auch",
       "merker.switches" in wann, wann[:600])
pruefe("der Server liefert das Feld",
       'daten["switches"] = self._darf_schalten(e)' in
       (WURZEL / "pluggytv" / "erinnerung.py").read_text(encoding="utf-8"), "")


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
