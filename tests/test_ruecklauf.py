"""Der Ruecklauf, der nebenher entsteht - Weg B.

    python tests/test_ruecklauf.py

Weg A liess jeden Sender ueber die Box laufen, sobald der Modus an war.
Das kostete bei jedem Senderwechsel die Anlaufzeit von ffmpeg, auch beim
blossen Durchzappen - also fuer einen Ruecklauf, den in diesem Moment
niemand abruft. Am Geraet gemessen, 19.12.2026:

    SUPER RTL  2,35 s      Welt  5,57 s      BR Nord  6,30 s

Weg B dreht es um: Das Bild kommt weiter unmittelbar vom Sendernetz, die
Box schreibt daneben mit, und umgestiegen wird erst beim Zurueckspulen.

WARUM NICHT NACH EIN PAAR SEKUNDEN VON SELBST UEBERGEBEN WIRD

Das war der erste Entwurf, und zwei Messungen haben ihn verworfen.

1. DIE BEIDEN WEGE STEHEN NICHT AN DERSELBEN STELLE IM PROGRAMM.
   hls.js zielt auf acht Segmente hinter die Live-Kante, begrenzt durch
   die Laenge der Quell-Playlist. Gemessen am 19.12.2026:

       Quelle      Segment   Liste    direkt hinter der Kante
       Welt         10,0 s      3          30 s
       Okto         10,0 s     10          80 s
       DMAX          6,0 s      4          24 s
       Bibel TV      2,0 s      6          12 s

   Die Box schneidet in 2-Sekunden-Stuecke und liegt rund 16 s hinter
   IHRER Kante. Eine Uebergabe waere also meist ein Sprung nach VORN -
   bei Okto um rund eine Minute. Nicht ein Stueck doppelt sehen, sondern
   eines ueberspringen.

2. GENAU RECHNEN LAESST SICH DAS NICHT. Dazu braeuchten beide Seiten
   dieselbe Zeitachse. ffmpeg schreibt mit "+program_date_time" aber
   seine EIGENE Uhr in die Playlist, nicht die der Quelle. Geprueft mit
   einem Einstieg eine Stunde vor der Live-Kante von BR Nord (das traegt
   zwei Stunden Vorhalt): in der Playlist stand trotzdem "jetzt".

   Die erste Fassung dieser Probe konnte das gar nicht unterscheiden -
   sie verglich beide Zeiten auf "weniger als zehn Minuten Abstand", und
   das wird bei jeder richtig gehenden Uhr gruen. Deshalb der Einstieg
   weit hinten: er trennt die beiden Faelle wirklich.

Beim Zurueckspulen stoert ein Sprung dagegen niemanden - man will ja
springen. Darum wird genau dann uebergeben und sonst nie.

UND OFT MUSS GAR NICHT UEBERGEBEN WERDEN (20.12. nachgetragen)

Viele Sender halten ihre letzten Stunden selbst vor. Am 19.12.2026 bei
allen 161 Netzquellen nachgezaehlt - nicht in einer Stichprobe, die
vorher nur fuenf davon traf:

    33 Sender tragen fuenf Minuten oder mehr
    29 davon volle zwei Stunden (alle ARD-Anstalten, ARTE, DW)
    RT DE sogar zwoelf Stunden
    die Box dagegen: fuenf Minuten

Dass hls.js daraus auch einen springbaren Bereich macht, ist in einem
echten Chrome gemessen, mit denselben Werten wie das Portal:

    ARD Das Erste   3600 Segmente / 7200 s   ->  seekable  7202 s
    RT DE          10800 Segmente / 43200 s  ->  seekable 43204 s

Deshalb fragt der Ruecklauf nicht mehr, OB die Box spielt, sondern wie
weit der laufende Strom reicht. Wo der Sender genug mitbringt, wird die
Box nicht bemueht: kein ffmpeg, keine doppelte Bandbreite, und zwei
Stunden statt fuenf Minuten.

IM BROWSER DURCHGESPIELT, mit dem echten Code aus tv.js und Attrappen:

    ARD direkt (2 h), 30 s zurueck     Position 7000 -> 6970, keine
                                       Uebergabe
    DMAX direkt (24 s), 30 s zurueck   Uebergabe an die Box
    ueber die Box, 1 s Rest            KEIN Neuaufbau, "noch nicht
                                       bereit"
    Live, 1 h zurueck, ohne Box        springt auf die Kante
    Live an der Kante                  "Schon live"
    ARD mit Modus AUS                  springt trotzdem - der Sinn
                                       dieses Schritts
    ueber die Box, 10 s Rest           springt an den Anfang statt gar
                                       nicht

Der erste Durchgang meldete bei "Modus aus" faelschlich eine Uebergabe.
Die Attrappe war schuld, nicht der Code: Sie gab einen Vorhalt her, den
es ohne Modus nie gaebe, weil vorhaltBestellen() dann gar nicht gerufen
wird.
"""
from __future__ import annotations

import inspect
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import entflechter                                # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


def ausschnitt(text: str, von: str, bis: str = "") -> str:
    """Das Stueck zwischen zwei Marken - oder "", wenn eine fehlt.

    Warum nicht einfach str.index: Eine fehlende Marke ist genau der
    Fall, den diese Datei finden soll, und mit index() endet sie dann
    mit einem ValueError. Die Gegenprobe vom 19.12.2026 hat daraufhin
    bei drei von sechs Proben "nichts faellt" gemeldet - die Pruefungen
    hielten in Wahrheit, nur sah man es nicht, und alle weiteren
    Befunde derselben Datei waren gleich mit verschluckt.
    """
    i = text.find(von)
    if i < 0:
        return ""
    rest = text[i:]
    if not bis:
        return rest
    j = rest.find(bis)
    return rest if j < 0 else rest[:j]


ordner = Path(tempfile.mkdtemp(prefix="ruecklauf-"))
_quelle = (WURZEL / "pluggytv" / "entflechter.py").read_text(encoding="utf-8")
_srv = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
_tvjs = (WURZEL / "pluggytv" / "web" / "static" / "js"
         / "tv.js").read_text(encoding="utf-8")
_remote = (WURZEL / "pluggytv" / "web" / "templates"
           / "remote.html").read_text(encoding="utf-8")


# --- 1. Der Vorhalt-Vermerk ---------------------------------------------
print("--- Die Box weiss, ob sie nur mitschreibt ---")

_der = entflechter.Entflechter(ordner=ordner / "segmente")

pruefe("starten() nimmt den Vorhalt-Wunsch entgegen",
       "vorhalt" in inspect.signature(_der.starten).parameters)
pruefe("  und haelt ihn aus Versehen nicht fuer die Vorgabe",
       inspect.signature(_der.starten).parameters["vorhalt"].default is False,
       "wer starten() ohne Angabe ruft, meint die Abspielquelle - so "
       "steht es an jeder bisherigen Aufrufstelle")
pruefe("status() sagt es weiter",
       "vorhalt" in _der.status(),
       "die Portalseite entscheidet danach, ob sie beim Tod der "
       "Umwandlung ihr Bild antastet")
pruefe("  und behauptet nichts, solange nichts laeuft",
       _der.status()["vorhalt"] is False)


# --- 2. Was als dieselbe Umwandlung gilt --------------------------------
print()
print("--- Der Vermerk gehoert NICHT zur Kennung ---")

_kennung = ausschnitt(_quelle, "if (self.laeuft() and self._name == name",
                      "self._stoppen_intern")
pruefe("Name, Quelle und Behandlung entscheiden ueber 'laeuft schon'",
       "self._name == name" in _kennung
       and "self._quelle == quelle" in _kennung
       and "self._entflechten == entflechten" in _kennung)
pruefe("  der Vorhalt-Vermerk aber nicht",
       "self._vorhalt == vorhalt" not in _kennung,
       "sonst wuerde die Uebergabe ffmpeg neu starten - und genau die "
       "Sekunden schwarz einhandeln, die Weg B vermeiden soll")
pruefe("  er wird stattdessen nachgezogen",
       "self._vorhalt = vorhalt" in _kennung,
       "aus dem Vorhalt wird die Abspielquelle, ohne Unterbrechung")
pruefe("  und das steht im Protokoll",
       "haelt jetzt nur noch vor" in _quelle
       and "wird jetzt abgespielt" in _quelle,
       "ein Zustandswechsel, den niemand sieht, ist nicht nachweisbar")


# --- 2b. Und zwar nicht nur dem Quelltext nach --------------------------
print()
print("--- Die Uebergabe im Trockenlauf ---")


class _Attrappe:
    """Ein Prozess, der lebt und sonst nichts tut.

    Der Vergleich in starten() ist reine Entscheidungslogik - er braucht
    keinen echten ffmpeg, aber er braucht etwas, das laeuft. Ohne diese
    Attrappe pruefte der Abschnitt oben nur, dass eine bestimmte Zeile
    NICHT im Quelltext steht; dass das Nachziehen dann auch wirkt, stuende
    nirgends.
    """

    pid = 4242
    beendet = False
    #: _stoppen_intern liest die Fehlerausgabe des Prozesses. Ohne
    #: dieses Feld endet die Datei mit einem AttributeError, statt den
    #: eigentlichen Befund zu melden.
    stderr = None

    def poll(self):
        return None if not self.beendet else 0

    # Beenden MUSS die Attrappe koennen, auch wenn der Trockenlauf es
    # nicht vorsieht: Faellt der Kennungsvergleich eines Tages anders
    # aus, will _stoppen_intern sie beenden. Ohne diese drei Methoden
    # endet die Datei dann mit einem AttributeError statt mit einem
    # [!!] - und alle weiteren Befunde sind mit verschluckt.
    def terminate(self):
        self.beendet = True

    def kill(self):
        self.beendet = True

    def wait(self, timeout=None):
        self.beendet = True
        return 0


_u = entflechter.Entflechter(ordner=ordner / "uebergabe")
_u._prozess = _Attrappe()
_u._name, _u._quelle = "Welt", "https://example.invalid/welt.m3u8"
_u._entflechten = False
_u._vorhalt = True
_u._begonnen = _u._beruehrt = 1.0

pruefe("die Attrappe gilt als laufend",
       _u.laeuft() and _u.status()["vorhalt"] is True)

_vorher = _u._prozess
_ziel = _u.starten("Welt", "https://example.invalid/welt.m3u8",
                   entflechten=False, vorhalt=False)
pruefe("derselbe Sender startet ffmpeg NICHT neu",
       _u._prozess is _vorher,
       "sonst kostete die Uebergabe genau die Sekunden schwarz, die "
       "Weg B vermeiden soll")
pruefe("  aber der Vermerk ist umgezogen",
       _u._vorhalt is False,
       "ab jetzt wird abgespielt - und beim naechsten Tod darf die "
       "Portalseite ihr Bild sehr wohl neu aufbauen")
pruefe("  und eine Adresse kommt zurueck",
       bool(_ziel) and "entflochten" in str(_ziel))
pruefe("  die Leerlaufuhr wurde dabei zurueckgesetzt",
       _u._beruehrt > 1.0,
       "der Tastendruck IST ein Lebenszeichen")

_u._prozess = None     # nichts stoppen zu lassen, es lief ja nie etwas


# --- 3. Die Leerlaufabschaltung bleibt scharf ---------------------------
print()
print("--- Ein geschlossener Browser laesst kein ffmpeg zurueck ---")

_wachen = ausschnitt(_quelle, "def _wachen", "def _melden")
pruefe("die Wache zaehlt den Leerlauf weiter",
       "still < LEERLAUF_SEKUNDEN" in _wachen)
pruefe("  und kennt dafuer KEINE Vorhalt-Ausnahme",
       "self._vorhalt" not in _wachen.split("Unerwartet gestorben")[0],
       "der erste Entwurf setzte sie im Vorhalt aus - dann haette ein "
       "geschlossener Browser einen ffmpeg hinterlassen, der stundenlang "
       "fuer niemanden umwandelt")
pruefe("stattdessen meldet sich die Portalseite regelmaessig",
       "LEBENSZEICHEN_MS" in _tvjs and "lebenszeichenStarten" in _tvjs)
_ms = int(_tvjs.split("const LEBENSZEICHEN_MS = ")[1].split(";")[0])
pruefe("  und zwar oefter, als die Abschaltung zuschlaegt",
       _ms / 1000 < entflechter.LEERLAUF_SEKUNDEN,
       "%.0f s gegen %.0f s - sonst schaltet der Vorhalt mitten im "
       "Betrieb ab" % (_ms / 1000, entflechter.LEERLAUF_SEKUNDEN))
pruefe("  mit Luft fuer einen ausgefallenen Abruf",
       _ms / 1000 * 2 < entflechter.LEERLAUF_SEKUNDEN,
       "ein einzelner verlorener Abruf darf den Ruecklauf nicht kosten")
pruefe("bei Ruhe schweigt es",
       "lebenszeichenStoppen();" in _tvjs.split("bildAnhalten();")[1][:400],
       "ein ausgeschalteter Fernseher soll keinen Ruecklauf vorhalten, "
       "den niemand abrufen kann")


# --- 4. Stirbt der Vorhalt, bleibt das Bild stehen ----------------------
print()
print("--- Ein toter Vorhalt kostet kein Bild ---")

pruefe("der Melder erfaehrt, dass es nur ein Vorhalt war",
       "args=(melder, name,\n" in _quelle and "war_vorhalt)" in _quelle)
pruefe("  und ein Fehler darin landet im Protokoll",
       "log.exception" in _quelle.split("def _melden")[1].split("DER = ")[0],
       "ohne das landet eine Ausnahme nur auf stderr des eigenen "
       "Fadens - auf der Box also nirgends. Der Fehlschlag sieht dann "
       "aus wie 'es wurde eben nichts gemeldet', und die Portalseite "
       "bleibt auf einer toten Playlist sitzen")
_tot = ausschnitt(_srv, "def _entflechter_gestorben",
                  "entflechter_modul.DER.melder")
pruefe("  der Server nimmt es entgegen",
       "war_vorhalt" in _tot.split('"""')[0])
pruefe("  und prueft es, BEVOR er die Portalseite anstoesst",
       0 <= _tot.find("if war_vorhalt:") < _tot.find('"t": "play"'),
       "ein 'play' wirft ein laufendes Bild weg - fuer einen Ruecklauf, "
       "den der Zuschauer in diesem Moment gar nicht abruft")
pruefe("  stattdessen geht nur eine Nachricht hinaus",
       '"t": "vorhalt-weg"' in _tot)
pruefe("die Portalseite bestellt ihn still nach",
       'msg.t === "vorhalt-weg"' in _tvjs
       and "vorhaltBestellen(current)" in _tvjs)
_wegblock = ausschnitt(_tvjs, 'msg.t === "vorhalt-weg"',
                       "else if (actions[msg.t])")
pruefe("  ohne das Bild anzufassen",
       "starte(" not in _wegblock and "play(" not in _wegblock,
       "das Bild kommt vom Sendernetz und ist in Ordnung")
pruefe("  und nicht sofort",
       "setTimeout(" in _wegblock,
       "einer abgewiesenen Verbindung soll nicht sofort dieselbe Bitte "
       "folgen")


# --- 5. Der Weg vom Tastendruck zum Sprung ------------------------------
print()
print("--- Zurueck und vor ---")

pruefe("die Portalseite kennt beide Befehle",
       "zurueck() { rueckwaerts(-SPRUNG_SEKUNDEN); }" in _tvjs
       and "vorwaerts() { rueckwaerts(+SPRUNG_SEKUNDEN); }" in _tvjs)
pruefe("  und meldet sie der Fernbedienung von selbst",
       "Object.keys(actions)" in _tvjs,
       "koennen() liest das actions-Objekt - ein zweiter Ort zum "
       "Nachtragen waere ein Ort zum Vergessen")
pruefe("es gibt die Knoepfe",
       'data-tv="zurueck"' in _remote and 'data-tv="vorwaerts"' in _remote)
pruefe("  samt Live-Taste",
       'data-tv="live"' in _remote and "live() {" in _tvjs,
       "der Anwender nannte am 16.12.2026 ausdruecklich 'Mitschnitt, "
       "Ruecklauf und Live-Taste' - schrittweise vorspulen ist keine")
_live = ausschnitt(_tvjs, "live() {", "\n    },")
pruefe("  und sie springt an die Kante der BOX",
       "bereich.end(" in _live and "starte(" not in _live,
       "zurueck aufs Sendernetz waere ein Neuaufbau - und meist sogar "
       "weiter von der Gegenwart weg als die Box")
_knopf = ausschnitt(_remote, 'data-tv="zurueck"', "</div>")
pruefe("  ohne Ersatztaste ans Betriebssystem",
       "data-fallback-key" not in _knopf,
       "wer keinen Ruecklauf hat, soll nicht ersatzweise in einer "
       "fremden App blaettern - lieber tut der Knopf nichts, als etwas "
       "Fremdes zu tun")

_rw = ausschnitt(_tvjs, "function rueckwaerts(", "\n  }\n")
pruefe("laeuft genug Spielraum, wird nur gesprungen",
       "springen(sekunden)" in _rw,
       "dann ist nichts zu uebergeben - und ein Neuaufbau waere ein "
       "schwarzes Bild fuer nichts. Diese Pruefung hiess bis zum "
       "20.12. 'laeuft es schon ueber die Box': damals war die Box die "
       "einzige Quelle mit Spielraum, inzwischen ist sie es nicht mehr")
pruefe("  sonst wird uebergeben",
       "uebernehmen(sekunden)" in _rw)
pruefe("  und wenn gar nichts da ist, wird es gesagt",
       "Zeitversetzung ist aus" in _rw,
       "ein Knopf, der mal wirkt und mal nicht, ohne dass jemand "
       "erfaehrt warum, ist schlimmer als keiner")
pruefe("vorwaerts geht nur im Ruecklauf",
       "Schon live" in _rw,
       "am Sendernetz ist 'vor' die Gegenwart - da gibt es nichts")


# --- 5b. Was der laufende Strom selbst hergibt --------------------------
print()
print("--- Erst den eigenen Vorhalt des Senders nutzen ---")

pruefe("die Portalseite misst den Spielraum des laufenden Stroms",
       "function spielraumZurueck()" in _tvjs
       and "function spielraumVor()" in _tvjs)
pruefe("  und liest ihn aus video.seekable",
       "video.seekable" in ausschnitt(_tvjs, "function spielraumZurueck()",
                                     "\n  }"),
       "das ist der Bereich, in den der Browser wirklich springen kann - "
       "gemessen 7202 s bei ARD Das Erste")
pruefe("zurueck fragt zuerst den Strom, nicht die Herkunft",
       0 <= _rw.find("spielraumZurueck() >= Math.abs(sekunden)")
       < _rw.find("uebernehmen(sekunden)"),
       "bei den ARD-Sendern reichen zwei Stunden; die Box waere dafuer "
       "ffmpeg und doppelte Bandbreite fuer nichts")
pruefe("  die Box kommt erst dran, wenn der Strom nicht reicht",
       "!laeuftUeberBox() && uebernehmen(sekunden)" in _rw,
       "und nur, wenn sie nicht ohnehin schon spielt - sonst waere der "
       "Neuaufbau ein schwarzes Bild fuer nichts")
pruefe("  und wenn beides nicht reicht, wird so weit gesprungen wie moeglich",
       "spielraumZurueck() > 2" in _rw,
       "zwei Sekunden Rest sind keine Reise wert, aber alles darueber "
       "schon")
pruefe("vorwaerts fragt den Abstand zur Kante",
       "spielraumVor() > 2" in _rw,
       "nicht mehr, ob die Box spielt: seit dem eigenen Vorhalt kann man "
       "auch ohne sie weit hinten stehen")

_live = ausschnitt(_tvjs, "live() {", "\n    },")
pruefe("die Live-Taste ebenso",
       "spielraumVor() <= 2" in _live,
       "ihre erste Fassung fragte laeuftUeberBox() und meldete sonst "
       "'Schon live' - einen Tag spaeter war das gelogen")


# --- 6. Die Uebergabe ---------------------------------------------------
print()
print("--- Aus dem Vorhalt wird die Abspielquelle ---")

_ue = ausschnitt(_tvjs, "function uebernehmen(", "\n  /** Zurueck oder vor")
pruefe("sie nimmt die Adresse, die laengst bereitsteht",
       "vorhalt.ziel" in _ue,
       "nicht noch einmal anfragen und warten - dafuer wurde ja "
       "vorgehalten")
pruefe("  und sagt der Box, dass jetzt abgespielt wird",
       '"vorhalt": false' in _ue or '{ name: current, vorhalt: false }' in _ue
       or "vorhalt: false" in _ue,
       "sonst haelt sie das Bild weiter fuer einen Vorhalt und tastet "
       "es beim naechsten Tod nicht an")
pruefe("  wartet darauf aber nicht",
       "await fetch" not in _ue,
       "die Adresse steht fest; der Abspieler soll nicht erst auf eine "
       "Antwort warten")
pruefe("  und prueft, dass der Vorhalt zu DIESEM Sender gehoert",
       "vorhalt.name !== current" in _ue,
       "nach einem Senderwechsel zeigt die alte Adresse auf fremdes "
       "Material")

_sprung = ausschnitt(_tvjs, "if (sprungNachStart) {", "});")
pruefe("der Sprung wartet, bis es etwas zu springen gibt",
       "setTimeout(nachfassen, 100)" in _sprung,
       "video.seekable ist unmittelbar nach dem Zerlegen der Playlist "
       "noch leer - ein Sprung ginge ins Nichts")
pruefe("  gibt aber auf, statt ewig nachzufassen",
       "versuche > 20" in _sprung,
       "dann bleibt es bei der Live-Kante, und sichtbar ist nur, dass "
       "der Druck nichts bewirkt hat")
pruefe("  und der Auftrag wird nur einmal ausgefuehrt",
       "sprungNachStart = 0;" in _sprung,
       "sonst springt der naechste Senderwechsel ungefragt zurueck")

_spr = ausschnitt(_tvjs, "function springen(", "\n  /** Auf den Vorhalt")
pruefe("gesprungen wird nur innerhalb dessen, was da ist",
       "Math.max(anfang" in _spr and "Math.min(ende" in _spr,
       "am Anfang des Vorhalts gibt es keine 30 Sekunden - dann eben "
       "weniger, statt ins Leere zu zielen")
pruefe("  und der Abstand zur Live-Kante wird gezeigt",
       "ende - ziel" in _spr and "alsAbstand" in _spr,
       "wer dreimal drueckt, will wissen, wie weit er insgesamt ist - "
       "nicht dreimal '30 s' lesen")
pruefe("  'Live' heisst Live",
       'abstand < 2 ? "Live"' in _spr,
       "an der Kante ist der Abstand nie genau null")


# --- 7. Was der Modus noch verspricht -----------------------------------
print()
print("--- Der Preis steht da, wo entschieden wird ---")

pruefe("die Oberflaeche nennt nicht mehr die alte Wartezeit",
       "3 bis 8 Sekunden" not in _remote,
       "mit Weg B bleibt der Senderwechsel schnell - der Satz waere "
       "jetzt schlicht falsch")
pruefe("  sondern den Preis, der geblieben ist",
       "zweimal" in _remote,
       "solange ein Sender laeuft, liest die Box ihn doppelt")
pruefe("die Messung steht im Quelltext, nicht nur im Kopf",
       "program_date_time" in _tvjs,
       "wer das spaeter 'verbessern' will, soll zuerst lesen, warum "
       "eine Uebergabe nach festen Sekunden verworfen wurde")


if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDas Bild kommt sofort, der Ruecklauf fuellt sich daneben - und "
      "bezahlt wird erst, wer ihn wirklich abruft." % chr(10))
