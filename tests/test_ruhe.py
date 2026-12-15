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

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDer Fernseher geht aus, die Box bleibt an - und jeder Fehlschlag "
      "endet bei einem Bild." % chr(10))
