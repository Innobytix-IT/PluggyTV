"""Verwobene Halbbilder geradeziehen - und dabei nichts aufreissen.

    python tests/test_entflechter.py

Am 08.12.2026 fielen dem Anwender "ganz viele Striche" an einem
Brillenrand auf. Nachgemessen mit ffmpeg idet, ein Segment je Sender:

    verwoben:  RTL ZWEI 150/150 · VOX 150/150 · ntv 150/150 ·
               DMAX 150/150 · TLC 100/150
    sauber:    die anderen elf

Alle sechzehn tragen die Beschriftung "progressive". Bei fuenf ist sie
falsch, und der Browser glaubt sie. Also wandelt die Box oertlich um.

Geprueft wird hier dreierlei, und das Erste ist das Wichtigste:

  * DER PFADSCHUTZ. Die Ausliefer-Route zeigt in das Datenverzeichnis,
    in dem auch geraete.json mit 26 bekannten Geraeten liegt. Ohne die
    Fessel auf "index.m3u8" und "seg-NNNNN.ts" waere sie ein Leseloch.

  * Dass eine misslungene Umwandlung das Fernsehen nicht verhindert.
    Lieber Kaemme als kein Bild.

  * Dass kein ffmpeg zurueckbleibt - drei Abschaltungen, jede fuer einen
    anderen Fall.

Ohne Netz, ohne echtes ffmpeg: der Prozess wird nachgebaut.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import entflechter                                # noqa: E402
from pluggytv.channels import ChannelStore                      # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


ordner = Path(tempfile.mkdtemp(prefix="entflechter-"))

IDET_VERWOBEN = (
    "[Parsed_idet_0 @ 0x55] Repeated Fields: Neither: 401 Top: 0 Bottom: 0\n"
    "[Parsed_idet_0 @ 0x55] Single frame detection: TFF: 390 BFF: 0 "
    "Progressive: 8 Undetermined: 3\n"
    "[Parsed_idet_0 @ 0x55] Multi frame detection: TFF: 401 BFF: 0 "
    "Progressive: 0 Undetermined: 0\n")
IDET_SAUBER = (
    "[Parsed_idet_0 @ 0x55] Multi frame detection: TFF: 0 BFF: 0 "
    "Progressive: 150 Undetermined: 0\n")


# --- 1. Der Pfadschutz --------------------------------------------------
print("--- Was die Ausliefer-Route durchlaesst ---")
durch = ["index.m3u8", "seg-0.ts", "seg-00001.ts", "seg-999999.ts"]
blockiert = ["geraete.json", "channels.json", "privat.json", "pluggytv.log",
             "../geraete.json", "..%2Fgeraete.json", "./index.m3u8",
             "index.m3u8.bak", "seg-.ts", "seg-x.ts", "seg-1234567.ts",
             "seg-01.TS", "Index.m3u8", "", "..", "seg-1.ts/../x",
             "index.m3u8?x=1", "seg-1.ts\n"]
for name in durch:
    pruefe("durch: %r" % name, bool(entflechter.ERLAUBT.match(name)))
for name in blockiert:
    pruefe("blockiert: %r" % name, not entflechter.ERLAUBT.match(name))


# --- 2. Die Messung liest die Zahlen, nicht die Beschriftung ------------
print()
print("--- idet auswerten ---")
echt_run = entflechter.subprocess.run
echt_pfad = entflechter.ffmpeg_pfad
entflechter.ffmpeg_pfad = lambda: "/erfunden/ffmpeg"


class Lauf:
    def __init__(self, text): self.stderr, self.stdout = text, ""


gefragt: list[list[str]] = []


def antwortet(text):
    def stub(befehl, **_k):
        gefragt.append(befehl)
        return Lauf(text)
    return stub


entflechter.subprocess.run = antwortet(IDET_VERWOBEN)
verwoben, befund = entflechter.kamm_messen("https://beispiel.invalid/x.m3u8")
pruefe("401 von 401 heisst verwoben", verwoben is True)
pruefe("und der Befund nennt die Zahlen",
       "401 von 401" in befund and "TFF 401" in befund, befund)
pruefe("idet wird ueberhaupt aufgerufen",
       any("idet" in str(x) for x in gefragt[-1]), repr(gefragt[-1]))
pruefe("ohne Ton, das spart die Haelfte", "-an" in gefragt[-1])

entflechter.subprocess.run = antwortet(IDET_SAUBER)
verwoben, befund = entflechter.kamm_messen("https://beispiel.invalid/x.m3u8")
pruefe("150 progressiv heisst sauber", verwoben is False)
pruefe("auch das wird im Klartext gemeldet",
       "0 von 150" in befund and "progressiv 150" in befund, befund)

entflechter.subprocess.run = antwortet("ffmpeg: kein Kontakt\n")
verwoben, befund = entflechter.kamm_messen("https://beispiel.invalid/x.m3u8")
pruefe("ohne Ergebnis wird nichts behauptet",
       verwoben is False and "kein Ergebnis" in befund, befund)


def wirft(befehl, **_k):
    raise OSError("ffmpeg weg")


entflechter.subprocess.run = wirft
verwoben, befund = entflechter.kamm_messen("https://beispiel.invalid/x.m3u8")
pruefe("ein Fehler laesst den Sender in Ruhe",
       verwoben is False and "nicht messbar" in befund, befund)
entflechter.subprocess.run = echt_run


# --- 3. Starten, Durchhalten, Aufgeben ----------------------------------
print()
print("--- Die Umwandlung selbst ---")

PLAYLIST = ("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:0\n"
            "#EXTINF:2.0,\nseg-00000.ts\n#EXTINF:2.0,\nseg-00001.ts\n")


class FalschesFfmpeg:
    """Tut so, als wuerde es umwandeln. Schreibt, was verlangt ist."""

    lebende: list["FalschesFfmpeg"] = []

    def __init__(self, befehl, schreibt=True, stirbt_nach=None, **_k):
        self.befehl = befehl
        self.pid = 4711
        self._tot = False
        self._stirbt = stirbt_nach
        self._start = time.time()
        self.stderr = None
        self.beendet = False
        FalschesFfmpeg.lebende.append(self)
        if schreibt:
            ziel = Path(befehl[-1])
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_text(PLAYLIST, encoding="utf-8")

    def poll(self):
        if self._stirbt is not None and time.time() - self._start > self._stirbt:
            self._tot = True
        return 0 if self._tot else None

    def terminate(self):
        self._tot = True
        self.beendet = True

    def kill(self):
        self.terminate()

    def wait(self, timeout=None):
        self._tot = True
        return 0


def baue(schreibt=True, stirbt_nach=None):
    def fabrik(befehl, **kw):
        return FalschesFfmpeg(befehl, schreibt=schreibt,
                              stirbt_nach=stirbt_nach)
    return fabrik


echt_popen = entflechter.subprocess.Popen
entflechter.subprocess.Popen = baue()

e = entflechter.Entflechter(ordner / "lauf1")
ziel = e.starten("RTL ZWEI", "https://beispiel.invalid/RTL20/index.m3u8")
pruefe("die Umwandlung meldet eine oertliche Adresse",
       ziel == "/entflochten/index.m3u8", repr(ziel))
pruefe("und sie laeuft", e.laeuft() is True)
pruefe("der Sender steht dabei", e.sender() == "RTL ZWEI", e.sender())

befehl = FalschesFfmpeg.lebende[-1].befehl
pruefe("entflochten wird je Bild, nicht blind",
       "idet,yadif=deint=interlaced" in befehl, repr(befehl))
pruefe("einfaedig, damit ein Kern frei bleibt",
       "-threads" in befehl and befehl[befehl.index("-threads") + 1] == "1")
pruefe("die Datenrate ist gedeckelt",
       "-maxrate" in befehl and "-bufsize" in befehl)
pruefe("der Ton wird neu kodiert, nicht kopiert",
       "-c:a" in befehl and befehl[befehl.index("-c:a") + 1] == "aac")
pruefe("es gibt eine harte Obergrenze", "-t" in befehl)

# Zweimal derselbe Sender: nicht neu starten.
vorher = len(FalschesFfmpeg.lebende)
nochmal = e.starten("RTL ZWEI", "https://beispiel.invalid/RTL20/index.m3u8")
pruefe("derselbe Sender startet nichts Neues",
       len(FalschesFfmpeg.lebende) == vorher and nochmal == ziel)

# Anderer Sender: der Vorgaenger muss sterben.
alt = FalschesFfmpeg.lebende[-1]
e.starten("VOX", "https://beispiel.invalid/VOX0/index.m3u8")
pruefe("ein Senderwechsel beendet den Vorgaenger", alt.beendet is True)
pruefe("und der neue laeuft", e.sender() == "VOX", e.sender())
e.stoppen("Test")
pruefe("stoppen beendet alles", e.laeuft() is False)


# --- 4. Geht es nicht, wird nichts behauptet ---------------------------
print()
print("--- Wenn die Umwandlung nicht anlaeuft ---")
entflechter.subprocess.Popen = baue(schreibt=False)
vorlauf = entflechter.VORLAUF_SEKUNDEN
entflechter.VORLAUF_SEKUNDEN = 1.0
e2 = entflechter.Entflechter(ordner / "lauf2")
ziel2 = e2.starten("ntv", "https://beispiel.invalid/ntvX/index.m3u8")
pruefe("ohne Playlist kommt keine Adresse zurueck", ziel2 is None, repr(ziel2))
pruefe("und es bleibt nichts laufen", e2.laeuft() is False)
pruefe("der tote Prozess wurde beendet",
       FalschesFfmpeg.lebende[-1].beendet is True)
entflechter.VORLAUF_SEKUNDEN = vorlauf

entflechter.ffmpeg_pfad = lambda: ""
e3 = entflechter.Entflechter(ordner / "lauf3")
pruefe("ohne ffmpeg wird gar nicht erst versucht",
       e3.starten("ntv", "https://beispiel.invalid/x") is None)
pruefe("und verfuegbar() sagt es", entflechter.verfuegbar() is False)
entflechter.ffmpeg_pfad = lambda: "/erfunden/ffmpeg"


# --- 5. Die Leerlaufwache ----------------------------------------------
print()
print("--- Niemand sieht mehr zu ---")
entflechter.subprocess.Popen = baue()
leerlauf = entflechter.LEERLAUF_SEKUNDEN
entflechter.LEERLAUF_SEKUNDEN = 3.0
e4 = entflechter.Entflechter(ordner / "lauf4")
e4.starten("DMAX", "https://beispiel.invalid/dmaxX/index.m3u8")
pruefe("sie laeuft zunaechst", e4.laeuft() is True)

# Solange abgerufen wird, bleibt sie.
for _ in range(4):
    time.sleep(1.0)
    e4.beruehrt()
pruefe("wer weiter abruft, haelt sie am Leben", e4.laeuft() is True)

# Stille.
ende = time.time() + 12
while e4.laeuft() and time.time() < ende:
    time.sleep(0.5)
pruefe("nach %.0f s Stille schaltet sie ab" % entflechter.LEERLAUF_SEKUNDEN,
       e4.laeuft() is False)
pruefe("und der Prozess ist wirklich beendet",
       FalschesFfmpeg.lebende[-1].beendet is True)
entflechter.LEERLAUF_SEKUNDEN = leerlauf

print()
print("--- ffmpeg stirbt von selbst ---")
entflechter.subprocess.Popen = baue(stirbt_nach=2.0)
e5 = entflechter.Entflechter(ordner / "lauf5")
gemeldet: list[tuple[str, bool]] = []
#: Zwei Argumente, nicht eines. Stand hier frueher "gemeldet.append",
#: und das ging gut, bis der Vorhalt dazukam (19.12.2026): Die Wache
#: ruft den Melder in einem eigenen Faden, ein TypeError dort bleibt
#: ohne Wirkung auf die Box - gemeldet wird dann schlicht nichts. Wer
#: diese Zeile wieder vereinfacht, schaltet die Meldung ab, ohne dass
#: es auffaellt.
e5.melder = lambda name, war_vorhalt: gemeldet.append((name, war_vorhalt))
e5.starten("TLC", "https://beispiel.invalid/tlcX/index.m3u8")
ende = time.time() + 12
while e5.laeuft() and time.time() < ende:
    time.sleep(0.5)
pruefe("die Wache merkt es und raeumt auf", e5.laeuft() is False)

# Am 09.12.2026 starb der Entflechter fuer Kabel Eins nach 40 Sekunden
# an einer abgewiesenen Verbindung. Ohne Meldung blieb die Portalseite
# auf einer toten Playlist sitzen und zeigte "Sender liefert kein Bild".
ende = time.time() + 6
while not gemeldet and time.time() < ende:
    time.sleep(0.3)
pruefe("UND SIE MELDET ES", gemeldet == [("TLC", False)], repr(gemeldet))

print()
print("--- Aber nicht endlos ---")
e6 = entflechter.Entflechter(ordner / "lauf6")
rufe: list[str] = []
e6.melder = lambda name, war_vorhalt: rufe.append(name)
for versuch in range(entflechter.NEUSTARTE_HOECHSTENS + 2):
    e6.starten("DMAX", "https://beispiel.invalid/dmaxX/index.m3u8")
    ende = time.time() + 10
    while e6.laeuft() and time.time() < ende:
        time.sleep(0.3)
    time.sleep(0.6)
pruefe("hoechstens %d Meldungen" % entflechter.NEUSTARTE_HOECHSTENS,
       len(rufe) == entflechter.NEUSTARTE_HOECHSTENS,
       "%d Meldungen" % len(rufe))
pruefe("eine abgeschaltete Quelle laesst die Seite also in Ruhe",
       len(rufe) < entflechter.NEUSTARTE_HOECHSTENS + 2)

entflechter.subprocess.Popen = echt_popen
entflechter.ffmpeg_pfad = echt_pfad


# --- 6. Das Messergebnis am Sender -------------------------------------
print()
print("--- Der Vermerk am Sender ---")
ort = ordner / "box"
ort.mkdir()
(ort / "channels.json").write_text(json.dumps({"channels": [
    {"name": "RTL ZWEI", "url": "https://beispiel.invalid/RTL20/index.m3u8"},
    {"name": "SAT.1", "url": "https://beispiel.invalid/SAT10/index.m3u8"},
]}), encoding="utf-8")
s = ChannelStore(ort / "channels.json")

pruefe("vorher ist nichts gemessen",
       s.find("RTL ZWEI").entflechten is False
       and s.find("RTL ZWEI").kamm_befund == "")
s.mark_entflechten("RTL ZWEI", True, "150 von 150 Bildern verwoben")
pruefe("das Kennzeichen sitzt", s.find("RTL ZWEI").entflechten is True)
pruefe("und der Befund steht dabei",
       s.find("RTL ZWEI").kamm_befund == "150 von 150 Bildern verwoben")

s.mark_entflechten("SAT.1", False, "0 von 150 Bildern verwoben")
pruefe("ein sauberer Sender wird nicht markiert",
       s.find("SAT.1").entflechten is False)
pruefe("aber 'gemessen und sauber' ist nicht 'nie gemessen'",
       s.find("SAT.1").kamm_befund != "", s.find("SAT.1").kamm_befund)

pruefe("dasselbe Ergebnis noch einmal aendert nichts",
       s.mark_entflechten("SAT.1", False, "0 von 150 Bildern verwoben") is False)

print()
print("--- Ein sauberes Ergebnis hebt das Kennzeichen NICHT auf ---")
# Am 09.12.2026 fielen zwei Messungen derselben Sender im Abstand von
# zwei Stunden gegenteilig aus: verwoben ist das Material, nicht der
# Sender. Ein "gerade sauber" darf die Umwandlung nicht abschalten.
s.mark_entflechten("RTL ZWEI", False, "0 von 150 Bildern verwoben")
pruefe("RTL ZWEI bleibt gekennzeichnet",
       s.find("RTL ZWEI").entflechten is True)
pruefe("aber der neue Befund wird vermerkt",
       s.find("RTL ZWEI").kamm_befund == "0 von 150 Bildern verwoben",
       s.find("RTL ZWEI").kamm_befund)
pruefe("und ein spaeter verwoben gemessener Sender kommt dazu",
       s.mark_entflechten("SAT.1", True, "121 von 121 Bildern verwoben")
       and s.find("SAT.1").entflechten is True)
pruefe("ein unbekannter Sender auch nicht",
       s.mark_entflechten("Gibt es nicht", True, "x") is False)

neu = ChannelStore(ort / "channels.json")
pruefe("und es ueberlebt den Neustart",
       neu.find("RTL ZWEI").entflechten is True
       and neu.find("SAT.1").kamm_befund != "")

# --- Das Fenster muss laenger sein als der Vorauspuffer -------------------
#
# 16.12.2026: Der Anwender pausierte und bekam nach einer halben Minute einen
# Sprung zur Live-Kante. Gemessen an Kabel Eins: hls.js laedt im Pausezustand
# bis zu seinen 30 Sekunden und hoert dann auf; die Box hob aber nur 16
# Sekunden auf (8 Segmente a 2 s). Beim Fortsetzen stand der Abspieler vor
# einem Loch von 174 Sekunden.
#
# Daraus die Regel: Was die Box aufhebt, muss laenger sein als das, was der
# Abspieler vorauslaedt. Sonst endet JEDE Pause im Sprung - unabhaengig
# davon, wie kurz sie war. Die beiden Zahlen stehen in verschiedenen
# Dateien und in verschiedenen Sprachen; genau deshalb braucht es hier eine
# Pruefung, die sie zusammenhaelt.
from pluggytv import entflechter as _ent          # noqa: E402

_fenster_s = _ent.SEGMENT_SEKUNDEN * _ent.FENSTER_SEGMENTE
_tv = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js").read_text(
    encoding="utf-8")
_m = re.search(r"maxBufferLength:\s*(\d+)", _tv)
#: Steht nichts da, gilt die Voreinstellung von hls.js - 30 Sekunden. Die
#: wurde am 16.12.2026 auf der Box gemessen: 31,6 s Vorrat im Pausezustand.
_puffer_s = int(_m.group(1)) if _m else 30

pruefe("die Box hebt laenger auf, als der Abspieler vorauslaedt",
       _fenster_s > _puffer_s,
       "Fenster %d s, Vorauspuffer %d s" % (_fenster_s, _puffer_s))
pruefe("und zwar mit Luft, nicht knapp daneben",
       _fenster_s >= _puffer_s * 2,
       "Fenster %d s, noetig waeren %d s" % (_fenster_s, _puffer_s * 2))
pruefe("die Segmentlaenge bleibt kurz - sie bestimmt den Verzug",
       _ent.SEGMENT_SEKUNDEN <= 4,
       "%d s je Segment" % _ent.SEGMENT_SEKUNDEN)

# --- Stirbt der Entflechter, ist nicht der Sender defekt ------------------
#
# 16.12.2026: Beim Serverneustart beendet _aufraeumen() den Entflechter - mit
# Absicht. Die Portalseite ueberlebt den Neustart aber und haelt ihre alte
# Adresse .../entflochten/index.m3u8, hinter der keine Liste mehr liegt:
#
#     22:05:00  Entflechter fuer Kabel Eins beendet (Server wird beendet)
#     22:05:13  Portalseite 1 verbunden
#     22:05:18  Kabel Eins: Wiedergabe meldet Fehler (liefert kein Bild)
#
# Die Seite sagte dazu "Stream defekt - Senderliste erneuern" und gab auf.
# Beides falsch. Der Server laeuft in einer Wiederanlaufschleife: Stuerzt er
# ab, waehrend ein entflochtener Sender laeuft, bliebe der Schirm schwarz,
# bis jemand die Seite neu laedt. An der Wand tut das niemand.

_tvjs = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js").read_text(
    encoding="utf-8")

pruefe("warteAufPlatz bekommt die gescheiterte Adresse",
       "function warteAufPlatz(name, status, quelle)" in _tvjs)
pruefe("und der Fehlerzweig reicht sie durch",
       "warteAufPlatz(name, data.response && data.response.code, url)" in _tvjs)
pruefe("die eigene Adresse wird am Pfad erkannt, nicht am Rechnernamen",
       'pathname.indexOf("/entflochten/") === 0' in _tvjs)

# Die Reihenfolge ist der Kern. Stuende der neue Zweig HINTER dem alten,
# waere er toter Code - der alte kehrt bei 404 sofort zurueck.
_neu = _tvjs.find("eigeneEntflechtung(quelle)")
_alt = _tvjs.find('overlay(name, "Stream defekt')
pruefe("der Box-Zweig steht VOR dem allgemeinen 404-Zweig",
       _neu != -1 and _alt != -1 and _neu < _alt,
       "neu bei %d, alt bei %d" % (_neu, _alt))

pruefe("der neue Versuch ist begrenzt, sonst dreht es sich im Kreis",
       "MAX_ENTFLECHTER_NEU" in _tvjs
       and "entflechterNeu >= MAX_ENTFLECHTER_NEU" in _tvjs)
pruefe("und der Zaehler faellt beim Senderwechsel zurueck",
       "generation += 1;\n    entflechterNeu = 0;" in _tvjs)
pruefe("gibt der Entflechter endgueltig nicht her, laeuft das Original",
       "Entflechten ging nicht \\u2013 Original" in _tvjs
       and "starte(name, roh, false)" in _tvjs)

# --- Der Haken muss im Fehlerbehandler sitzen, nicht nur im 404-Zweig -----
#
# Der erste Anlauf sass in warteAufPlatz() und war unerreichbar: Der
# Entflechter-Weg startet mit schonAufgeloest = true, also ist umwegVersucht
# von Anfang an gesetzt und warteAufPlatz() wird nie gerufen. Gemessen am
# 16.12.2026 beim echten Serverneustart:
#
#     + 8s   "Netzwerkfehler - Versuch 2 von 4"
#     +16s   "Netzwerkfehler - Versuch 3 von 4"
#     +24s   "Sender liefert kein Bild - im Prueflauf nachsehen"
#
# Es kommt also gar kein 404, sondern ein Netzwerkfehler - der Server ist
# ein paar Sekunden lang nicht da.

pruefe("der Haken sitzt im Fehlerbehandler selbst",
       "if (eigeneEntflechtung(url) && entflechterNeu < MAX_ENTFLECHTER_NEU)"
       in _tvjs)

_haken = _tvjs.find("if (eigeneEntflechtung(url) &&")
_zaehlt = _tvjs.find("versuche += 1;")
pruefe("und zwar VOR dem Hochzaehlen der Versuche",
       _haken != -1 and _zaehlt != -1 and _haken < _zaehlt,
       "Haken bei %d, Zaehler bei %d" % (_haken, _zaehlt))

_fatal = _tvjs.find("if (!data.fatal) return;")
pruefe("gleich nach der Pruefung auf einen schweren Fehler",
       _fatal != -1 and _haken > _fatal and (_haken - _fatal) < 2000,
       "Abstand %d Zeichen" % (_haken - _fatal if _fatal != -1 else -1))

pruefe("der Helfer wartet, bis der Server wieder da ist",
       "for (let i = 0; i < 6; i += 1)" in _tvjs
       and "setTimeout(f, 4000)" in _tvjs)

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEntflochten wird nur, was gemessen verwoben ist - und wenn es "
      "nicht geht, laeuft der Sender trotzdem." % chr(10))
