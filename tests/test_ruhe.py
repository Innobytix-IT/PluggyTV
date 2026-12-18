"""Den Fernseher abschalten, ohne die Box abzuschalten.

    python tests/test_ruhe.py

Der Anwender am 09.12.2026: "besteht die moeglichkeit pluggyTV ueber die
fernbedienung abzuschalten so das die Smartphone Fernbedienung
allerdings trotzdem weiterhin funktioniert um pluggyTV wieder
einzuschalten?"

Das geht, weil die Fernbedienung nicht am Bild haengt. Abgeschaltet wird
das Bildsignal; der Server laeuft weiter. Ausprobiert, 53 Sekunden ohne
Signal, der Anwender sass davor:

    "Der Fernseher sagt 'Kein Signal' und dann faengt mein Fernseher
    bekanntlich nach einiger zeit an einen Countdown runter zu zaehlen
    und schaltet dann bei null ganz ab"

Zwei Dinge werden hier geprueft, und beide koennen den Anwender im
Dunkeln sitzen lassen, wenn sie falsch sind:

  * DIE RICHTUNG DES SCHEITERNS. Geht etwas schief, muss es immer zu
    einem Bild fuehren, nie zu keinem.

  * DASS BEIDE HAELFTEN ZUSAMMENPASSEN. Die Markierung schreibt Python,
    gelesen wird sie von einem Shell-Skript. Driften Pfad oder Verfall
    auseinander, ist der Ausschaltknopf entweder wirkungslos - die Wache
    schaltet nach zehn Sekunden wieder ein - oder er schaltet fuer immer
    ab.
"""

from __future__ import annotations

import os
import re
import pathlib
import sys
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import ruhe                                       # noqa: E402

fehler: list[str] = []


WURZEL_B = pathlib.Path(__file__).resolve().parent.parent


def _zahl(text, name):
    """Den Wert einer Konstanten aus dem Quelltext holen."""
    import re
    treffer = re.search(name + r"\s*=\s*([0-9*\s]+)", text)
    if not treffer:
        return -1
    return eval(treffer.group(1).strip())      # nur Zahlen und *


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


ordner = Path(tempfile.mkdtemp(prefix="ruhe-"))
ruhe.MARKE = ordner / ".pluggytv-ruhe"

echt_run = ruhe.subprocess.run
echt_which = ruhe.shutil.which
ruhe.shutil.which = lambda name: "/erfunden/" + name
os.environ["DISPLAY"] = ":0"

XRANDR_QUERY = """Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384
DisplayPort-0 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 575mm x 323mm
   1920x1080     60.00*+  50.00
HDMI-A-0 disconnected (normal left inverted right x axis y axis)
"""


class Lauf:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


befehle: list[list[str]] = []


def stub(code=0, err=""):
    def laeuft(befehl, **_k):
        befehle.append(list(befehl))
        if befehl[:2] == ["xrandr", "--query"]:
            return Lauf(0, XRANDR_QUERY)
        return Lauf(code, "", err)
    return laeuft


# --- 1. Was die Markierung bedeutet ------------------------------------
print("--- Die Markierung ---")
ruhe.subprocess.run = stub()
pruefe("ohne Datei keine Ruhe", ruhe.gilt() is False)

ruhe.MARKE.write_text("x", encoding="utf-8")
pruefe("frisch geschrieben gilt sie", ruhe.gilt() is True)

# Bis zum 10.12.2026 verfiel sie nach zwoelf Stunden. Der Anwender
# schaltete um 22:50 aus, ging zur Arbeit, und um 10:50 lief die Frist
# ab - der Fernseher bekam wieder ein Signal, ohne dass jemand darum
# gebeten hatte. Sein Urteil: "Dann ist die Box morgens um zehn eben
# noch aus, und das ist ja auch richtig."
for stunden in (13, 48, 24 * 14):
    alt = time.time() - stunden * 3600
    os.utime(ruhe.MARKE, (alt, alt))
    pruefe("nach %d Stunden gilt sie immer noch" % stunden,
           ruhe.gilt() is True)
pruefe("und sie liegt auch noch da", ruhe.MARKE.exists())
ruhe.MARKE.unlink()


# --- 2. Einschalten der Ruhe -------------------------------------------
print()
print("--- Ruhe einschalten ---")
befehle.clear()
ruhe.subprocess.run = stub()
gelungen, meldung = ruhe.setzen(True)
pruefe("es gelingt", gelungen is True, meldung)
pruefe("die Markierung liegt", ruhe.MARKE.exists())
geschaltet = [b for b in befehle if "--off" in b]
pruefe("der angeschlossene Ausgang wird abgeschaltet",
       len(geschaltet) == 1 and "DisplayPort-0" in geschaltet[0],
       repr(geschaltet))
pruefe("der nicht angeschlossene wird nicht angefasst",
       all("HDMI-A-0" not in b for b in befehle), repr(befehle))
pruefe("der Zustand meldet es", ruhe.zustand()["on"] is True)
pruefe("und nennt keine Restzeit mehr",
       "expires_in" not in ruhe.zustand(), str(ruhe.zustand()))


# --- 3. Ausschalten der Ruhe -------------------------------------------
print()
print("--- Ruhe beenden ---")
befehle.clear()
gelungen, meldung = ruhe.setzen(False)
pruefe("es gelingt", gelungen is True, meldung)
pruefe("die Markierung ist weg", not ruhe.MARKE.exists())
pruefe("und der Ausgang wird eingeschaltet",
       any("--auto" in b for b in befehle), repr(befehle))


# --- 4. Scheitern muss zum Bild fuehren, nie ins Dunkle ----------------
print()
print("--- Wenn xrandr nicht kann ---")
befehle.clear()
ruhe.subprocess.run = stub(code=1, err="cannot find output")
gelungen, meldung = ruhe.setzen(True)
pruefe("Ruhe wird NICHT eingeschaltet", gelungen is False, meldung)
pruefe("und keine Markierung bleibt liegen", not ruhe.MARKE.exists())
pruefe("der Grund wird genannt", "cannot find output" in meldung, meldung)

# Beim Beenden ist es umgekehrt: die Markierung muss weg, auch wenn
# xrandr scheitert - dann holt die Wache das Bild binnen zehn Sekunden.
ruhe.MARKE.write_text("x", encoding="utf-8")
befehle.clear()
gelungen, meldung = ruhe.setzen(False)
pruefe("Beenden gilt trotzdem als gelungen", gelungen is True, meldung)
pruefe("DIE MARKIERUNG IST WEG - die Wache darf wieder",
       not ruhe.MARKE.exists())

print()
print("--- Wenn die Markierung nicht schreibbar ist ---")
befehle.clear()
ruhe.subprocess.run = stub()
echte_marke = ruhe.MARKE
ruhe.MARKE = ordner / "gibtesnicht" / "tiefer" / ".pluggytv-ruhe"
gelungen, meldung = ruhe.setzen(True)
pruefe("es scheitert ehrlich", gelungen is False, meldung)
pruefe("und der Schirm wird wieder eingeschaltet",
       any("--auto" in b for b in befehle), repr(befehle))
ruhe.MARKE = echte_marke

print()
print("--- Ohne xrandr oder ohne Bildschirm ---")
ruhe.shutil.which = lambda name: None
gelungen, meldung = ruhe.setzen(True)
pruefe("wird gar nicht erst geschaltet", gelungen is False)
pruefe("und es steht da, warum", "xrandr" in meldung, meldung)
ruhe.shutil.which = lambda name: "/erfunden/" + name

weg = os.environ.pop("DISPLAY")
pruefe("ohne DISPLAY ebenso", ruhe.setzen(True)[0] is False)
pruefe("verfuegbar() sagt es auch", ruhe.verfuegbar() is False)
os.environ["DISPLAY"] = weg


# --- 5. Beide Haelften muessen zusammenpassen --------------------------
print()
print("--- Python schreibt, die Shell liest ---")
skript = (WURZEL / "box" / "pluggytv-bildwache.sh").read_text(encoding="utf-8")
start = (WURZEL / "box" / "pluggytv-start.sh").read_text(encoding="utf-8")
start_py = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")

pruefe("die Wache kennt die Markierung ueberhaupt", "RUHEMARKE=" in skript)
pruefe("und das Startskript ruft die Wache auf",
       "pluggytv-bildwache.sh" in start)
pruefe("einmal sofort und dann als Wache",
       "--einmal" in start and start.count("pluggytv-bildwache.sh") >= 2)
pruefe("die Wache selbst kennt --einmal", "--einmal" in skript)

treffer = re.search(r'RUHEMARKE="([^"]+)"', skript)
pruefe("und zwar an derselben Stelle",
       bool(treffer) and treffer.group(1) == "$HOME/.pluggytv-ruhe",
       treffer.group(1) if treffer else "nicht gefunden")
pruefe("so wie ruhe.py sie ablegt",
       ruhe.MARKE.name == ".pluggytv-ruhe"
       and echte_marke.name == ".pluggytv-ruhe",
       str(echte_marke))

# Der Verfall ist auf BEIDEN Seiten verschwunden. Bliebe er in einer
# haengen, waere das genau die Art Unterschied, die man erst ein
# halbes Jahr spaeter bemerkt - an einem Fernseher, der morgens von
# selbst angeht.
pruefe("die Shell kennt keinen Verfall mehr",
       "RUHE_HOECHSTENS" not in skript, "RUHE_HOECHSTENS steht noch drin")
pruefe("und ruhe.py auch nicht",
       not hasattr(ruhe, "HOECHSTENS_SEKUNDEN"))
rumpf = skript[skript.index("ruhe_gilt() {"):]
rumpf = rumpf[:rumpf.index("}") + 1]
pruefe("die Shell fragt nur noch, ob die Datei da ist",
       '[ -e "$RUHEMARKE" ]' in rumpf and "stat" not in rumpf
       and "date" not in rumpf,
       "ruhe_gilt lautet: " + " ".join(rumpf.split()))

print()
print("--- Wer die Markierung aendert, muss es nicht selbst melden ---")
# Am 10.12.2026 lief die Verfallsfrist ab, die Bildschirmwache raeumte
# die Markierung weg und schaltete ein - und die Portalseite blieb auf
# Ruhe stehen. Signal da, Box an, Bild schwarz.
pruefe("der Server sieht nach, ob sich der Zustand geaendert hat",
       "def ruhewache" in start_py, "keine Ruhewache im Server")
pruefe("und verkuendet die Aenderung",
       'broadcast({"t": "ruhe-stand"' in start_py
       or '"t": "ruhe-stand", "on": jetzt' in start_py)
pruefe("die Wache laeuft als eigener Faden",
       'name="ruhewache"' in start_py)

print()
print("--- Und die Shell-Wache ---")
# Geprueft wird die Bedingung, nicht ihre Schreibweise: Bis zum
# 12.12.2026 stand dort "ruhe_gilt || { bildschirm_einschalten; ... }",
# jetzt ein if-Block mit mehr darin. Beides ist dasselbe Versprechen.
pruefe("die Wache fragt die Markierung, bevor sie einschaltet",
       re.search(r"(ruhe_gilt \|\|\s*\{|if ! ruhe_gilt; then)\s*"
                 r"(\n\s*)?bildschirm_einschalten", skript) is not None)
pruefe("und sonst nichts - sie raeumt sie nicht mehr weg",
       'rm -f "$RUHEMARKE"' not in skript,
       "die Shell loescht die Markierung noch")

ruhe.subprocess.run = echt_run
ruhe.shutil.which = echt_which

print()
print("Die Ruhe ueberlebt keinen Neustart")
start = (pathlib.Path(__file__).resolve().parent.parent
         / "box" / "pluggytv-start.sh").read_text(encoding="utf-8")
pruefe("das Startskript entfernt die Markierung",
       'rm -f "$HOME/.pluggytv-ruhe"' in start,
       "sonst faehrt eine Box, die man im Ruhezustand vom Strom nimmt, "
       "fuer immer dunkel hoch")
pruefe("  und zwar BEVOR die Bildwache hinsieht",
       start.find('rm -f "$HOME/.pluggytv-ruhe"')
       < start.find('pluggytv-bildwache.sh" --einmal'),
       "danach waere der Schirm schon aus")
pruefe("  es schreibt mit, dass es das getan hat",
       "Ruhemarkierung beim Hochfahren entfernt" in start,
       "sonst sucht beim naechsten Mal jemand den Grund")

print()
print("Ein Fernsehgeraet dunkelt sich nicht selbst ab")
wache = (WURZEL_B / "box" / "pluggytv-bildwache.sh").read_text(encoding="utf-8")

pruefe("die Wache schaltet die Energieverwaltung ab",
       "energieverwaltung_aus" in wache and "xset -dpms" in wache,
       "im Kioskbetrieb gibt es nie eine Eingabe - DPMS dunkelt nach "
       "zehn Minuten ab, waehrend die Box weiterspielt")
pruefe("  auch den Bildschirmschoner", "xset s off" in wache)

# "force on" schaltet DPMS selbst wieder EIN. Erst wecken, dann
# abschalten - andersherum bleibt es aktiv, und genau so ist mir das
# am 12.12.2026 entgangen.
_an = wache.find("xset dpms force on")
_aus = wache.find("xset -dpms")
pruefe("  und in der richtigen Reihenfolge", 0 < _an < _aus,
       "'force on' schaltet DPMS wieder ein")

pruefe("sie merkt es, wenn doch jemand abdunkelt",
       "monitor_ist_aus" in wache and "Monitor is Off" in wache,
       "xrandr meldet weiter 1920x1080+0+0 - die Geometrie sagt nichts "
       "darueber, ob ein Signal anliegt")
pruefe("  und schreibt es ins Protokoll",
       "Schirm war abgedunkelt" in wache)
_bedingung = wache.find("if ! ruhe_gilt; then")
_pruefung = wache.find("if monitor_ist_aus; then")
pruefe("  aber nicht im Ruhezustand",
       0 < _bedingung < _pruefung,
       "sonst weckt sie den Fernseher, den der Anwender ausgeschaltet hat")

print()
print("Der Weg aus der Aussperrung")
srv = (WURZEL_B / "pluggytv" / "server.py").read_text(encoding="utf-8")
login = (WURZEL_B / "pluggytv" / "web" / "templates"
         / "login.html").read_text(encoding="utf-8")
tvjs = (WURZEL_B / "pluggytv" / "web" / "static" / "js"
        / "tv.js").read_text(encoding="utf-8")

import re as _re
block = _re.search(r'@app\.post\("/api/pin-am-fernseher"\)(.*?)\n    @app\.',
                   srv, _re.S)
pruefe("es gibt den Knopf-Endpunkt", block is not None)
if block:
    kopf = block.group(1)
    pruefe("  er verlangt KEINE Sitzung",
           "@require_session" not in kopf.split("def ")[0],
           "wer eine haette, braeuchte ihn nicht - er ist fuer den "
           "Ausgesperrten")
    pruefe("  aber eine passende Herkunft",
           "@require_origin" in kopf.split("def ")[0],
           "sonst koennte eine fremde Seite den Fernseher wecken")
    pruefe("  er weckt die Box, wenn sie schlaeft",
           "ruhe_modul.setzen(False)" in kopf)
    pruefe("  und legt sie danach wieder schlafen",
           "ruhe_modul.setzen(True)" in kopf)
    pruefe("  aber nur, wenn niemand hereingekommen ist",
           "jemand_da" in kopf,
           "wer gerade gekoppelt hat, soll nicht im Dunkeln sitzen")
    pruefe("  er ist gedrosselt",
           "PIN_KNOPF_SPERRE" in kopf and "429" in kopf)

pruefe("die Drosselung ist kurz genug zum Koppeln",
       0 < _zahl(srv, "PIN_KNOPF_SPERRE") <= 60)
pruefe("das Fenster ist lang genug zum Ablesen",
       _zahl(srv, "PIN_KNOPF_FENSTER") >= 60,
       "eine Nummer vom Sofa abzulesen und einzutippen dauert")

pruefe("die Anmeldeseite hat den Knopf",
       'id="pin-zeigen"' in login and "PIN am Fernseher zeigen" in login)
pruefe("  und er ruft den Endpunkt",
       '"/api/pin-am-fernseher"' in login)
pruefe("  der Hinweis nennt den Ruhezustand",
       "ausgeschaltet" in login,
       "genau deswegen gibt es den Knopf")
pruefe("das Portal oeffnet die Anzeige auf Zuruf",
       'msg.t === "pin-zeigen"' in tvjs and "zeigenWennNoetig" in tvjs)
pruefe("  und die Funktion heisst nicht mehr nach dem Abmelden",
       "Kopplung.nachAbmelden(" not in tvjs
       and "async nachAbmelden(" not in tvjs,
       "sie wird jetzt aus zwei Anlaessen gerufen - im Kommentar darf "
       "der alte Name stehen, im Code nicht")

print()
print("Das Bild darf nicht mitten in der Sendung ausgehen (15.12.2026)")
# Der Anwender: "Ich komme von der Arbeit und schalte auf Welt und mitten
# im laufen stirbt das Bild und ich sehe nur schwarz."
#
# Der Ablauf laut Protokoll:
#   18:16:29  PIN am Fernseher angefordert (Box war in Ruhe)
#   18:16:40  Neue Sitzung - das Handy hat gekoppelt
#   18:17:40  Verbindung geschlossen - das Handy wird weggelegt
#   18:19:34  PIN-Fenster abgelaufen - zurueck in die Ruhe   <-- Bild aus
#
# zurueck() fragte "ist JETZT GERADE eine Fernbedienung verbunden?". Die
# richtige Frage ist "war der Druck auf den Knopf vergeblich?" - und die
# beantwortet pin_fenster["offen"], das beim Koppeln auf False geht.
sv = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
block = sv[sv.index("def zurueck("):sv.index("threading.Timer(PIN_KNOPF_FENSTER")]

pruefe("zurueck() fragt, ob jemand gekoppelt hat",
       'gekoppelt = not pin_fenster["offen"]' in block,
       "beim Koppeln setzt der /ws-Weg pin_fenster[\"offen\"] auf False - "
       "genau das belegt, dass der Druck nicht ins Leere ging")
pruefe("  und schaltet nur ab, wenn BEIDES verneint ist",
       "if jemand_da or gekoppelt:" in block,
       "zwei Gruende abzubrechen sind besser als einer: ein schwarzer "
       "Fernseher mitten in der Sendung ist teuer, ein Bildausgang, der "
       "drei Minuten zu lange an bleibt, ist billig")
pruefe("  der alte Test auf remotes bleibt daneben stehen",
       "jemand_da = bool(remotes)" in block)
pruefe("  und das Protokoll sagt, warum es wach blieb",
       "Box bleibt wach" in block,
       "sonst steht im Protokoll nichts, wenn es diesmal gutging")
pruefe("das Abschalten nennt den Grund beim Namen",
       "niemand hat gekoppelt" in block,
       '"PIN-Fenster abgelaufen" allein verschweigt, warum')

print()
print("Und nur der juengste Druck darf abschalten (18.12.2026)")
# Dieselbe Strafe, anderer Weg hinein. Jeder Druck startet seinen eigenen
# Zeitgeber, die Merkstellen oben sind aber allen gemeinsam - ein
# Zeitgeber aus einem FRUEHEREN Druck urteilte deshalb nach dem Zustand
# eines SPAETEREN. Aus dem Protokoll des Abends:
#
#   22:57:21  PIN am Fernseher angefordert (Box war wach)      <-- Zeitgeber A
#   22:58:56  PIN am Fernseher angefordert (Box war in Ruhe)
#   23:00:26  PIN-Fenster abgelaufen, niemand hat gekoppelt - zurueck
#
# 23:00:26 ist 22:57:21 + 185 s, also Zeitgeber A. Er schaltete ab, obwohl
# das Fenster des zweiten Drucks noch bis 23:02 lief: 90 statt 185
# Sekunden zum Ablesen. Dahin kommt jeder, der sich vertippt ("Falsche
# PIN ... noch 4 Versuche") und fuer eine frische noch einmal drueckt -
# der alte Zeitgeber nimmt ihm mitten im Koppeln das Bild.
knopf = _re.search(r'@app\.post\("/api/pin-am-fernseher"\)(.*?)\n    @app\.',
                   sv, _re.S).group(1)

pruefe("die Merkstelle fuer die Nummer ist von Anfang an da",
       '"druck": 0' in sv,
       "pin_knopf braucht sie schon beim ERSTEN Druck - sonst endet der "
       "Knopf im KeyError, und der Ausgesperrte bekommt einen Fehler "
       "statt einer PIN")
pruefe("jeder Druck zaehlt sie hoch",
       'pin_knopf["druck"] = pin_knopf["druck"] + 1' in knopf)
pruefe("  und gibt sie SEINEM Zeitgeber mit",
       "args=(druck,)" in knopf,
       "ohne sie kann der Zeitgeber nicht wissen, zu welchem Druck er "
       "gehoert")
pruefe("zurueck() nimmt sie entgegen",
       "def zurueck(druck" in knopf)
pruefe("  und tut nichts mehr, wenn sie ueberholt ist",
       'if druck != pin_knopf["druck"]:' in block,
       "ein Zeitgeber von vorhin darf nicht ueber den Druck von jetzt "
       "urteilen")
_wache = block.find('if druck != pin_knopf["druck"]:')
_erste = block.find('if not pin_knopf["weckte"]:')
pruefe("  und zwar VOR den Bedingungen vom 15.12.",
       0 <= _wache < _erste,
       "die Bedingungen darunter sind richtig - sie duerfen nur nicht vom "
       "falschen Zeitgeber gestellt werden; steht die Wache dahinter, "
       "liest sie bereits fremde Merkstellen")
pruefe("  das Verfallen steht im Protokoll",
       "log." in block[_wache:block.find("return", _wache)],
       "am 18.12. war das Protokoll der einzige Zeuge - ein Zeitgeber, "
       "der stumm nichts tut, ist nicht zu unterscheiden von einem, den "
       "es nie gab")

print()
print("Und der gruene Punkt darf nicht luegen")
# Derselbe Abend: "aber der gruene punkt war die ganze zeit zu sehen".
# Er zeigte die Verbindung der PORTALSEITE zum Server - also praktisch
# immer gruen - und schrieb daneben "mit Fernbedienung verbunden".
js = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js").read_text(encoding="utf-8")
pruefe("der Punkt wird nicht mehr blind gruen",
       'dot.className = "on";\n        stateLabel' not in js,
       "beim Oeffnen der eigenen Verbindung belegt nichts, dass eine "
       "Fernbedienung da ist")
pruefe("  es gibt drei Zustaende statt zwei",
       'n > 0 ? "on" : "warn"' in js and 'dot.className = "off"' in js,
       "gruen, gelb und rot - und gelb ist nicht dasselbe wie rot")

print()
print("Aber der Hinweis bleibt nicht im Bild stehen")
# Der Anwender, eine Viertelstunde nach der ersten Fassung: "wenn ich das
# Handy weg lege steht jetzt permanent keine Fernbedienung als
# Dauerhinweis da. es wuerde reichen wenn da nur ein gelber punkt gezeigt
# wird oder hoechstens nur kurz die schrift eingeblendet wird."
#
# Er hat recht, und zwar aus dem Grundsatz des Projekts: Ruhe im
# Wohnzimmer. Das Handy wegzulegen ist der Normalfall, keine Stoerung.
pruefe("die Schrift erscheint nur beim WECHSEL",
       "const gewechselt = neuerStand !== punktStand;" in js,
       "sonst steht sie dauerhaft im Bild - gemessen und beanstandet")
pruefe("  und verschwindet nach vier Sekunden wieder",
       "}, 4000);" in js and "punktTextAus" in js)
pruefe("  ein alter Zeitgeber wird vorher abgeraeumt",
       "clearTimeout(punktTextAus);" in js,
       "sonst nimmt ein frueherer Lauf die gerade gezeigte Schrift weg")
pruefe("  ohne Wechsel bleibt nur der Punkt",
       'else {\n      linkstate.classList.add("ok");\n    }' in js,
       "der Punkt traegt die Aussage, die Schrift ist nur die Erklaerung")
pruefe("  unbekannt gilt als gelb, nicht als gruen",
       "punktSetzen(null)" in js,
       "wer nichts weiss, soll nicht Entwarnung geben")
pruefe("  die Zahl kommt vom Server",
       "punktSetzen(msg.remotes)" in js)
pruefe("  und der schickt sie einer neuen Seite sofort",
       '"t": "paired", "remotes": len(remotes)' in sv,
       "sonst stuende der Punkt bis zur naechsten An- oder Abmeldung auf "
       "gelb, obwohl jemand verbunden ist")
pruefe("  getrennt heisst jetzt \"Portal getrennt\"",
       '"Portal getrennt"' in js,
       "ein blosses \"getrennt\" liest sich wie \"Fernbedienung weg\"")

# --- 10. Das Bild, das nie kam (18.12.2026) ----------------------------
#
# Der Anwender abends: "warum laesst die box sich nicht mehr ueber die
# fernbediung einschalten ?" - und das Protokoll sagte das Gegenteil:
#
#     21:59:00  Ruhe beendet: 1 Bildausgang/-aenge eingeschaltet
#     21:59:00  PIN am Fernseher angefordert (Box war in Ruhe)
#     21:59:02  Ruhezustand von aussen geaendert: aus
#     21:59:02  Ruhe beendet: 1 Bildausgang/-aenge eingeschaltet
#     21:59:12  Falsche PIN von 192.168.152.26 - noch 4 Versuche
#
# Die Box hatte eingeschaltet, zweimal sogar. Nur kam kein Bild: der zweite
# Aufruf traf die DisplayPort-Verbindung mitten im Aushandeln.
#
#     [drm:radeon_dp_link_train] *ERROR* clock recovery failed
#     DisplayPort-0 connected primary 320x240+0+0 ... 575mm x 323mm
#
# 320x240 ist die Notaufloesung des X-Servers. Der Fernseher meldete "kein
# Signal" - und weil die Kopplungs-PIN auf eben diesem Fernseher steht,
# kam auch die Fernbedienung nicht mehr herein.
#
# Gezaehlt wurde hinterher: 30 Mal "Ruhe beendet", davon 15 mit
# "von aussen geaendert: aus" davor. Also JEDER Weckvorgang doppelt.
print()
print("--- Kam wirklich ein Bild? ---")
ruhe.WARTE_AUF_BILD = 0

# Abschnitt 5 hat die echten Funktionen zurueckgestellt, weil die
# Abschnitte danach nur Quelltext lesen. Hier wird wieder geschaltet, also
# brauchen wir die Attrappen zurueck - sonst meldet jede Pruefung bloss
# "xrandr fehlt" und beweist nichts.
ruhe.shutil.which = lambda name: "/erfunden/" + name
os.environ["DISPLAY"] = ":0"

SCHIRM_GUT = XRANDR_QUERY
SCHIRM_NOT = """Screen 0: minimum 320 x 200, current 320 x 240, maximum 16384 x 16384
DisplayPort-0 connected primary 320x240+0+0 (normal left inverted right x axis y axis) 575mm x 323mm
   1920x1080     60.00 +  50.00
   1280x720      60.00
HDMI-A-0 disconnected (normal left inverted right x axis y axis)
"""
SCHIRM_OHNE_STERN = """Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384
DisplayPort-0 connected primary 1920x1080+0+0 (normal) 575mm x 323mm
   1920x1080     60.00 +  50.00
"""
SCHIRM_720 = """Screen 0: minimum 320 x 200, current 1280 x 720, maximum 16384 x 16384
DisplayPort-0 connected primary 1280x720+0+0 (normal) 886mm x 498mm
   1280x720      60.00*+
"""


def mit_schirm(text: str):
    """Eine xrandr-Attrappe, die genau diese Ausgabe liefert."""
    def laeuft(befehl, **_k):
        befehle.append(list(befehl))
        if befehl[:2] == ["xrandr", "--query"]:
            return Lauf(0, text)
        return Lauf(0, "", "")
    return laeuft


ruhe.subprocess.run = mit_schirm(SCHIRM_GUT)
steht, grund = ruhe.bild_steht()
pruefe("ein laufendes 1920x1080 gilt als Bild", steht is True, grund)

ruhe.subprocess.run = mit_schirm(SCHIRM_720)
steht, grund = ruhe.bild_steht()
pruefe("  ein 720p-Fernseher auch", steht is True, grund)

ruhe.subprocess.run = mit_schirm(SCHIRM_NOT)
steht, grund = ruhe.bild_steht()
pruefe("DIE NOTAUFLOESUNG VOM 18.12. WIRD ERKANNT", steht is False, grund)
pruefe("  und die Begruendung nennt die Masse", "320x240" in grund, grund)

ruhe.subprocess.run = mit_schirm(SCHIRM_OHNE_STERN)
steht, grund = ruhe.bild_steht()
pruefe("ohne laufenden Modus gilt es nicht als Bild", steht is False, grund)
pruefe("  und es steht da, welcher Ausgang gemeint ist",
       "DisplayPort-0" in grund, grund)


def wirft(befehl, **_k):
    raise OSError("Verbindung haengt")


ruhe.subprocess.run = wirft
steht, grund = ruhe.bild_steht()
pruefe("ein haengender X-Server ist KEINE Entwarnung", steht is False, grund)


# --- 11. War ich das selbst? -------------------------------------------
print()
print("--- Der eigene Vermerk ---")
ruhe._eigener_stand = None
pruefe("frisch gestartet war nichts der Server selbst",
       ruhe.selbst_geschaltet(False) is False)
pruefe("  und eingeschaltet auch nicht",
       ruhe.selbst_geschaltet(True) is False)

ruhe._eigener_stand = (False, time.time())
pruefe("gerade selbst geweckt - das war ich",
       ruhe.selbst_geschaltet(False) is True)
pruefe("  der andere Zustand aber nicht",
       ruhe.selbst_geschaltet(True) is False)

# OHNE ZEITSTEMPEL VERALTET DER VERMERK: Setzt der Server morgens auf
# "wach" und raeumt abends jemand die Markierung von Hand weg, passt der
# alte Stand rein zufaellig wieder - und die Wache hielte eine fremde
# Aenderung fuer ihr eigenes Werk. Also derselbe Fehler, nur andersherum.
ruhe._eigener_stand = (False, time.time() - 3600)
pruefe("EIN ALTER VERMERK GILT NICHT MEHR",
       ruhe.selbst_geschaltet(False) is False)
pruefe("  die Frist steht als Zahl im Quelltext",
       ruhe.VERMERK_GILT >= 10.0, str(ruhe.VERMERK_GILT))
pruefe("  und ist laenger als der Takt der Ruhewache (5 s)",
       ruhe.VERMERK_GILT > 5.0, str(ruhe.VERMERK_GILT))


# --- 12. Zweimal einschalten darf die Leitung nicht kosten -------------
print()
print("--- Einschalten, was schon an ist ---")
ruhe._eigener_stand = None
ruhe.MARKE.unlink(missing_ok=True)
befehle.clear()
ruhe.subprocess.run = mit_schirm(SCHIRM_GUT)
gelungen, meldung = ruhe.setzen(False)
pruefe("es gilt als gelungen", gelungen is True, meldung)
pruefe("DIE LEITUNG WIRD NICHT ANGERUEHRT",
       not any("--auto" in b for b in befehle), repr(befehle))
pruefe("  und die Meldung sagt, warum", "steht schon" in meldung, meldung)

# Mit Markierung ist es ein echter Weckvorgang - da MUSS geschaltet werden.
ruhe.MARKE.write_text("x", encoding="utf-8")
befehle.clear()
gelungen, meldung = ruhe.setzen(False)
pruefe("aus der Ruhe heraus wird sehr wohl geschaltet",
       any("--auto" in b for b in befehle), repr(befehle))
pruefe("  und die Markierung ist weg", not ruhe.MARKE.exists())


# --- 13. Kam kein Bild, wird es gesagt - nicht gefeiert ----------------
print()
print("--- Eingeschaltet, aber dunkel ---")
ruhe.MARKE.write_text("x", encoding="utf-8")
befehle.clear()
ruhe.subprocess.run = mit_schirm(SCHIRM_NOT)
gelungen, meldung = ruhe.setzen(False)
pruefe("die Markierung ist trotzdem weg - die Wache darf wieder",
       not ruhe.MARKE.exists())
pruefe("ES WIRD KEIN ERFOLG GEMELDET, DER KEINER IST",
       "ohne Bild" in meldung, meldung)
pruefe("  die Notaufloesung steht in der Meldung",
       "320x240" in meldung, meldung)
# NICHT sofort noch einmal schalten: genau diese Wiederholung hat am
# 18.12. erst die Verbindung und dann das Befehlswerk der Karte
# aufgehaengt ("atombios stuck in loop"). Die Bildschirmwache sieht alle
# zehn Sekunden nach - mit Abstand, nicht im Nacken des ersten Versuchs.
pruefe("UND NICHT GLEICH NOCH EINMAL GESCHALTET",
       len([b for b in befehle if "--auto" in b]) == 1, repr(befehle))


# --- 14. Die Ruhewache kennt ihr eigenes Haus --------------------------
print()
print("--- Die Ruhewache in server.py ---")
_srv = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
pruefe("sie fragt, ob der Server selbst der Urheber war",
       "ruhe_modul.selbst_geschaltet(jetzt)" in _srv)
_frage = _srv.find("if ruhe_modul.selbst_geschaltet(jetzt):")
_nach = _srv.find("ruhe_modul.setzen(False)", _frage)
pruefe("  und zwar VOR dem Nachschalten", 0 < _frage < _nach,
       "Frage %d, Nachschalten %d" % (_frage, _nach))
pruefe("  bei eigener Aenderung wird nichts geschaltet",
       "continue" in _srv[_frage:_frage + 400])
pruefe("  die Seite erfaehrt den Stand trotzdem",
       "ruhe-stand" in _srv[_frage:_frage + 400])
pruefe("  und der Grund steht daneben",
       "clock recovery failed" in _srv)


# --- 15. Der blinde Fleck der Bildwache --------------------------------
print()
print("--- Die Bildwache sieht die Notaufloesung ---")
_wache = (WURZEL / "box" / "pluggytv-bildwache.sh").read_text(encoding="utf-8")
pruefe("sie fragt nach der Groesse des Bildspeichers",
       "schirmgroesse()" in _wache)
pruefe("  und kennt eine Untergrenze", "NOT_BREIT=" in _wache
       and "NOT_HOCH=" in _wache)
pruefe("  die Untergrenze liegt bei 640x480",
       "NOT_BREIT=640" in _wache and "NOT_HOCH=480" in _wache)
pruefe("  dieselbe Zahl wie in ruhe.py",
       ruhe.NOTAUFLOESUNG == (640, 480), str(ruhe.NOTAUFLOESUNG))

# MIT RUECKZUG, NICHT ALLE ZEHN SEKUNDEN: Traegt die Verbindung nicht, ist
# Wiederholung im Sekundentakt kein Heilmittel, sondern das Gift.
pruefe("SIE HAEMMERT NICHT - der Abstand waechst",
       "not_naechster" in _wache and "warte=$((10 * not_versuche"
       in _wache)
pruefe("  und irgendwann hoert sie auf", "NOT_VERSUCHE_MAX" in _wache)
pruefe("  das Aufhoeren steht im Protokoll",
       "ich schalte nicht weiter" in _wache)
pruefe("  kommt das Bild zurueck, faengt sie wieder bei null an",
       "not_versuche=0" in _wache and "wieder in Ordnung" in _wache)
pruefe("  warum sie frueher blind war, steht daneben",
       "atombios stuck" in _wache and "keine Zeile traegt einen Stern"
       in _wache or "KEINE Zeile traegt einen Stern" in _wache)


if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDer Fernseher geht aus, die Box bleibt an - und jeder Fehlschlag "
      "endet bei einem Bild." % chr(10))
