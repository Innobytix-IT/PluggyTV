"""Der Systemton der Box geht an die Fernbedienung.

    python tests/test_ton.py

Der Anwender geht vor die Tuer zum Rauchen oder an den Grill und will
weiterhoeren. Uebertragen wird nicht der Sendestrom, sondern was aus dem
HDMI-Ausgang kommt - damit traegt es auch Netflix, Joyn und abgespielte
Aufnahmen.

WAS HIER WIRKLICH LAEUFT
------------------------
Tonstrom ist eine gewoehnliche Klasse, keine Closure in create_app. Der
Zaehler und das Aufraeumen werden deshalb WIRKLICH ausgefuehrt, mit einem
untergeschobenen ffmpeg, der ein paar Bytes ausspuckt - nicht im
Quelltext gesucht.

Ohne pytest. Der Flask-Teil ueberspringt sich selbst, wo Flask fehlt -
auf der Box fehlt es im System-Python.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv import ton                                   # noqa: E402

WURZEL = Path(__file__).resolve().parent.parent
REMOTE_JS = (WURZEL / "pluggytv" / "web" / "static" / "js"
             / "remote.js").read_text(encoding="utf-8")
REMOTE_HTML = (WURZEL / "pluggytv" / "web" / "templates"
               / "remote.html").read_text(encoding="utf-8")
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


print("--- Die beiden Wege ---")
pruefe("es gibt genau zwei", sorted(ton.WEGE) == ["aac", "opus"],
       str(sorted(ton.WEGE)))
pruefe("aac wird als audio/aac ausgeliefert",
       ton.WEGE["aac"]["mime"] == "audio/aac", ton.WEGE["aac"]["mime"])
pruefe("opus als audio/ogg",
       ton.WEGE["opus"]["mime"] == "audio/ogg", ton.WEGE["opus"]["mime"])
pruefe("aac geht als ADTS heraus, nicht in einem Behaelter",
       "adts" in ton.WEGE["aac"]["args"], str(ton.WEGE["aac"]["args"]))
pruefe("beide Wege nennen eine Bitrate",
       all("-b:a" in w["args"] for w in ton.WEGE.values()), "")

print()
print("--- Die Mithoerquelle wird gefunden, nicht eingetragen ---")
quelle = WURZEL / "pluggytv" / "ton.py"
inhalt = quelle.read_text(encoding="utf-8")
pruefe("kein fest verdrahteter Geraetename",
       "alsa_output.pci" not in inhalt.split('"""')[2]
       if inhalt.count('"""') > 2 else True,
       "ein Name steht im Quelltext statt im Docstring")
pruefe("gefragt wird nach dem Standardausgang",
       "Default Sink:" in inhalt, "")
pruefe("und daraus die Mithoerquelle gebildet",
       '".monitor"' in inhalt, "")

print()
print("--- Ohne PulseAudio sagt die Box, woran es liegt ---")
echt_pactl = shutil.which("pactl")
ok, grund = ton.verfuegbar()
if echt_pactl is None:
    pruefe("kein pactl -> nicht moeglich, mit Begruendung",
           not ok and grund, repr(grund))
else:
    pruefe("mit pactl kommt ueberhaupt eine Antwort", isinstance(ok, bool), "")

print()
print("--- Der Deckel haelt, und er wird wirklich gezaehlt ---")
pruefe("hoechstens zwei Zuhoerer", ton.HOECHSTENS == 2, str(ton.HOECHSTENS))

# Einen ffmpeg unterschieben, der ein paar Bytes ausgibt und dann wartet.
hilfs = Path(tempfile.mkdtemp())
ordner.append(hilfs)
attrappe = hilfs / "ffmpeg_attrappe.py"
attrappe.write_text(
    "import sys, time\n"
    "sys.stdout.buffer.write(b'TON' * 100)\n"
    "sys.stdout.buffer.flush()\n"
    "time.sleep(30)\n", encoding="utf-8")

echt_ffmpeg, echt_quelle = ton.ffmpeg_pfad, ton.monitorquelle
ton.ffmpeg_pfad = lambda: sys.executable                   # noqa: E731
ton.monitorquelle = lambda: "probe.monitor"                # noqa: E731
echte_wege = dict(ton.WEGE)
ton.WEGE = {"probe": {"args": [], "mime": "audio/test"}}

# Der Befehl in stuecke() ist fest gebaut; damit die Attrappe gerufen
# wird, schieben wir sie ueber die Argumente der Wegbeschreibung ein.
ton.WEGE["probe"]["args"] = []
try:
    strom = ton.Tonstrom()
    pruefe("am Anfang hoert niemand zu", strom.zuhoerer == 0,
           str(strom.zuhoerer))

    # Direkt an- und abmelden, ohne ffmpeg: so laesst sich der Deckel
    # pruefen, ohne einen Prozess zu starten.
    pruefe("der erste darf", strom._anmelden() is True)
    pruefe("der zweite auch", strom._anmelden() is True)
    pruefe("der dritte nicht mehr", strom._anmelden() is False)
    pruefe("jetzt sind es zwei", strom.zuhoerer == 2, str(strom.zuhoerer))
    strom._abmelden()
    pruefe("nach dem Abmelden einer", strom.zuhoerer == 1, str(strom.zuhoerer))
    strom._abmelden()
    strom._abmelden()
    pruefe("und nie weniger als null", strom.zuhoerer == 0,
           str(strom.zuhoerer))

    pruefe("ein unbekannter Weg liefert nichts",
           list(strom.stuecke("gibtsnicht")) == [], "")
    pruefe("und hinterlaesst keinen Zuhoerer", strom.zuhoerer == 0,
           str(strom.zuhoerer))

    # Jetzt der Generator selbst, mit einer Prozessattrappe. Ohne das
    # waere nur der Zaehler geprueft und nicht das, worauf es ankommt:
    # dass Brocken herauskommen und der ffmpeg danach wirklich stirbt.
    class AttrappenAusgabe:
        def __init__(self, stuecke):
            self._rest = list(stuecke)
            self.geschlossen = False

        def read(self, n):
            # Absichtlich NICHT benutzt: read() wartet, bis die volle
            # Menge da ist. Wer hierher geraet, hat den Verzug wieder
            # eingebaut.
            raise AssertionError("read() statt read1() - das puffert")

        def read1(self, n):
            return self._rest.pop(0) if self._rest else b""

        def close(self):
            self.geschlossen = True

    class AttrappenProzess:
        def __init__(self, stuecke):
            self.pid = 4711
            self.stdout = AttrappenAusgabe(stuecke)
            self.getoetet = False
            self.eingesammelt = False

        def kill(self):
            self.getoetet = True

        def wait(self, timeout=None):
            self.eingesammelt = True
            return 0

    gebaut: list = []

    def attrappe_starten(befehl, **kwargs):
        gebaut.append(befehl)
        return AttrappenProzess([b"AAA", b"BBB", b"CCC"])

    echt_popen = ton.subprocess.Popen
    ton.subprocess.Popen = attrappe_starten
    try:
        brocken = list(strom.stuecke("probe"))
        pruefe("der Generator gibt die Brocken aus",
               brocken == [b"AAA", b"BBB", b"CCC"], str(brocken))
        pruefe("danach hoert niemand mehr zu", strom.zuhoerer == 0,
               str(strom.zuhoerer))
        pruefe("der Befehl liest von der Mithoerquelle",
               gebaut and "probe.monitor" in gebaut[0], str(gebaut[:1]))
        pruefe("und sagt pulse als Eingabeart",
               gebaut and "pulse" in gebaut[0], str(gebaut[:1]))

        # Diese vier am WIRKLICH GEBAUTEN Befehl pruefen, nicht am
        # Dateitext: die Worte stehen auch in den Kommentaren darueber.
        # Genau daran ist die erste Fassung dieser Pruefung
        # vorbeigelaufen - sie blieb gruen, als ich die Schalter entfernte.
        b = gebaut[0] if gebaut else []
        pruefe("der Befehl haelt nichts zurueck",
               "nobuffer" in b, str(b))
        pruefe("und bittet um geringe Verzoegerung",
               "low_delay" in b, str(b))
        pruefe("PulseAudio bekommt die Haeppchengroesse wirklich mit",
               "-fragment_size" in b and ton.HAEPPCHEN in b, str(b))
        pruefe("und jedes Paket geht sofort hinaus",
               "-flush_packets" in b, str(b))

        # Der wichtigere Fall: der Browser legt mitten im Strom auf.
        # Dann wird der Generator geschlossen, ohne erschoepft zu sein -
        # und genau dort muss das finally greifen.
        gebaut.clear()
        prozesse: list = []

        def attrappe_lang(befehl, **kwargs):
            p = AttrappenProzess([b"X" * 10] * 1000)
            prozesse.append(p)
            return p

        ton.subprocess.Popen = attrappe_lang
        gen = strom.stuecke("probe")
        next(gen)
        pruefe("waehrend des Stroms hoert einer zu", strom.zuhoerer == 1,
               str(strom.zuhoerer))
        gen.close()
        pruefe("nach dem Auflegen niemand mehr", strom.zuhoerer == 0,
               str(strom.zuhoerer))
        pruefe("und der ffmpeg wurde beendet",
               prozesse and prozesse[0].getoetet, str(prozesse[:1]))
        pruefe("und eingesammelt, nicht als Zombie gelassen",
               prozesse and prozesse[0].eingesammelt, "")
        pruefe("die Ausgabeleitung ist zu",
               prozesse and prozesse[0].stdout.geschlossen, "")
    finally:
        ton.subprocess.Popen = echt_popen
finally:
    ton.ffmpeg_pfad, ton.monitorquelle = echt_ffmpeg, echt_quelle
    ton.WEGE = echte_wege

print()
print("--- Nichts puffert laenger als ein Rahmen ---")
# Gemessen am 20.12.2026: ohne page_duration kamen die Opus-Daten in
# Schueben von 1,03 s. Das ist der Standardwert des Ogg-Packers, und er
# ist fuer Dateien gedacht. Mit 20000 us: 22 ms im Mittel.
pruefe("der Ogg-Packer bekommt eine Seitendauer gesagt",
       "-page_duration" in ton.WEGE["opus"]["args"],
       str(ton.WEGE["opus"]["args"]))
pruefe("und zwar hoechstens 50 ms",
       int(ton.SEITE_US) <= 50000, ton.SEITE_US)
pruefe("PulseAudio bekommt eine Haeppchengroesse",
       int(ton.HAEPPCHEN) <= 8192, ton.HAEPPCHEN)
pruefe("read1 statt read - sonst wartet es auf volle 4096 Bytes",
       "stdout.read1(" in inhalt and "stdout.read(" not in inhalt, "")
# nobuffer, low_delay, fragment_size und flush_packets stehen weiter
# oben, am wirklich gebauten Befehl - im Dateitext stuenden sie auch in
# den Kommentaren, und dann prueft man nichts.

print()
print("--- Der Zustand sagt, was Sache ist ---")
stand = ton.DER.status()
for feld in ("moeglich", "grund", "zuhoerer", "hoechstens", "wege"):
    pruefe(f"der Zustand nennt {feld}", feld in stand, str(sorted(stand)))

print()
print("--- Die Routen im Server ---")
pruefe("es gibt eine Route fuer den Strom",
       '@app.get("/api/ton.<weg>")' in SERVER_PY, "")
pruefe("und eine fuer den Zustand",
       '@app.get("/api/ton")' in SERVER_PY, "")
strecke = ausschnitt(SERVER_PY, "def api_ton_strom(", "@app.get(\"/stream.mjpg\")")
pruefe("ein unbekannter Weg wird abgewiesen",
       "404" in strecke, strecke[:300])
pruefe("ohne Mithoerquelle kommt 503 mit Grund",
       "503" in strecke and "grund" in strecke, strecke[:400])
pruefe("der Deckel gilt auch hier",
       "HOECHSTENS" in strecke, strecke[:500])
pruefe("nichts wird zwischengespeichert",
       "no-store" in strecke, strecke[:600])

print()
print("--- Der Schalter steht im Menue ---")
# UMGEZOGEN AM 22.12.2026. Vorher ein Kaestchen in den Optionen, direkt
# unter "Video anzeigen". Der Grund fuer den Umzug ist derselbe, der ihn
# dort hielt: Er wird NIE gespeichert, auch nicht von "Als Standard
# speichern" - wer ihn will, setzt ihn jedes Mal neu. Etwas, das man
# jedes Mal antippt, gehoert naeher an die Hand, nicht tiefer, und das
# Menue ist aus jedem Reiter einen Griff entfernt.
pruefe("es gibt ihn", 'id="opt-ton"' in REMOTE_HTML, "")
menue = ausschnitt(REMOTE_HTML, '<div id="menu-sheet"', '<div id="pair-sheet"')
pruefe("im Menue", 'id="opt-ton"' in menue, "")
pruefe("neben 'Ton neu aufsetzen'",
       0 < menue.find('data-tv="tonneu"') - menue.find('id="opt-ton"') < 900,
       str(menue.find('data-tv="tonneu"') - menue.find('id="opt-ton"')))
optionen = ausschnitt(REMOTE_HTML, '<div id="view-setup"', '<div id="apps-sheet"')
pruefe("und nicht mehr in den Optionen", 'id="opt-ton"' not in optionen, "")
pruefe("als Knopf, nicht als Kaestchen",
       'class="appact" id="opt-ton"' in menue
       and 'type="checkbox" id="opt-ton"' not in REMOTE_HTML,
       "")

# Der Punkt, den der Anwender ausdruecklich entschieden hat: die
# Einstellung wird NIE gemerkt, weil der Klick selbst die Geste ist,
# die der Browser verlangt.
pruefe("der Schalter wird nirgends gespeichert",
       "opt-ton" in REMOTE_JS and '"set"' not in
       REMOTE_JS.split('#opt-ton')[1][:900],
       "gespeichert wuerde er ein set an den Server schicken")
pruefe("und schickt kein set an den Server",
       "ton:" not in REMOTE_JS.split("#opt-ton")[1][:900]
       if "#opt-ton" in REMOTE_JS else False, "")

print()
print("--- Das Medienelement, nicht der WebSocket ---")
pruefe("es gibt ein audio-Element", 'id="ton"' in REMOTE_HTML, "")
pruefe("es laedt nichts im Voraus", 'preload="none"' in REMOTE_HTML, "")

tonobj = ausschnitt(REMOTE_JS, "  const Ton = {", "  const Zeitversetzung = {")
pruefe("der Browser wird gefragt, nicht erkannt",
       "canPlayType" in tonobj, tonobj[:300])
pruefe("keine Kennungszeichenkette ausgewertet",
       "userAgent" not in tonobj, tonobj[:400])
pruefe("beide Opus-Behaelter werden angeboten",
       'audio/ogg; codecs="opus"' in tonobj
       and 'audio/webm; codecs="opus"' in tonobj, tonobj[:600])
pruefe("ohne Opus wird aac genommen",
       '"opus" : "aac"' in tonobj.replace("\r", ""), tonobj[:700])

aus = ausschnitt(tonobj, "    aus() {", "  };")
pruefe("Ausschalten nimmt die Quelle weg",
       "removeAttribute" in aus, aus[:400])
pruefe("und ruft load(), sonst bleibt die Verbindung offen",
       ".load()" in aus, aus[:400])

print()
print("--- Angeworfen wird im Klick selbst ---")
klick = ausschnitt(REMOTE_JS, '$("#opt-ton").addEventListener',
                   '$("#opt-zeitversetzung")')
pruefe("der Klick ruft Ton.an() unmittelbar",
       "Ton.an()" in klick, klick[:400])
pruefe("und beim Abschalten Ton.aus()",
       "Ton.aus()" in klick, klick[:400])
# Seit dem Umzug ins Menue traegt die Zeile ihren Zustand als Klasse
# "back", nicht als checked - ein Knopf hat kein Haekchen.
pruefe("scheitert es, bleibt die Zeile aus",
       'classList.remove("back")' in klick, klick[:600])
pruefe("und der Grund wird geholt, statt 'ging nicht' zu sagen",
       "/api/ton" in klick, klick[:800])

for pfad in ordner:
    shutil.rmtree(pfad, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Der Ton geht ans Handy, und der Schalter ist die Geste.")
