"""Verwobene Halbbilder geradeziehen, bevor der Browser sie bekommt.

Am 08.12.2026 fielen dem Anwender „ganz viele Striche" an einem
Brillenrand auf. Mit ``ffmpeg -vf idet`` nachgemessen, ein Segment je
Sender, 150 Bilder:

    verwoben:  RTL ZWEI 150/150 · VOX 150/150 · ntv 150/150 ·
               DMAX 150/150 · TLC 100/150
    sauber:    RTL, RTL NITRO, SUPER RTL, ProSieben, ProSieben MAXX,
               Kabel Eins, Kabel Eins Doku, SAT.1, Disney Channel,
               Tele 5, Comedy Central

ALLE SECHZEHN tragen ``field_order=progressive``. Bei fuenf ist das
falsch: der Umsetzer des Anbieters hat zwei Halbbilder ineinander
verwoben und das Ergebnis als Vollbild beschriftet. Der Browser glaubt
die Beschriftung - und es gibt in Chrome keinen Weg, ihn zum
Entflechten zu bewegen. Also muss es vorher geschehen.

WAS ES KOSTET, an der Box gemessen und nicht geschaetzt. Zuerst an
einer Datei, einfaedig:

    nur entflechten             4,62x Echtzeit
    yadif 25p + x264 veryfast   0,87x   zu langsam
    yadif 50p + x264 veryfast   0,56x   deutlich zu langsam
    yadif 25p + x264 ultrafast  2,18x   machbar

Dann unter echten Bedingungen, waehrend ferngesehen wurde:

    Entflechter                 60 % eines Kerns (Spitze 81 %)
    Aufnahme daneben             5-9 % - sie kopiert das Bild
    Last am Gipfel               2,23 von 2 Kernen

    verworfene Bilder in der laufenden Seite
        Ruhe                    0,24 je Minute
        Entflechter             0,90 je Minute
        Entflechter + Aufnahme  1,82 je Minute   = 0,12 %

Das Siebenfache, und trotzdem unsichtbar - 2 Bilder von 1650. Zum
Vergleich kostete die Bildschirmaufnahme einmal 17 %. Aufnehmen und
Entflechten zugleich geht also; fuer einen DRITTEN schweren Auftrag ist
kein Platz, siehe die Sperre im Prueflauf.
"""

from __future__ import annotations

import atexit
import logging
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .config import app_dir
from .recorder import ffmpeg_pfad

log = logging.getLogger(__name__)

#: Unterordner neben channels.json, in den die Segmente geschrieben werden.
#:
#: Bewusst nicht in den mitgelieferten static-Ordner: der gehoert zum
#: Programm, nicht zu den Daten, und laufende Umwandlungen haetten dort
#: nichts verloren - erst recht nicht im Repository.
ORDNER = "entflochten"

#: Wo der Arbeitsspeicher-Ordner liegt, wenn es einen gibt.
#:
#: Unter Linux haengt dort ein tmpfs: was hineingeschrieben wird, steht im
#: Arbeitsspeicher und nie auf der Platte. Auf der Box sind das 3,8 GB,
#: ungenutzt, bei 7,6 GB insgesamt.
SPEICHER_WURZEL = Path("/dev/shm")

#: Wie lange auf die erste brauchbare Playlist gewartet wird.
#:
#: ffmpeg muss die Quelle oeffnen, ein paar Sekunden Material holen und
#: das erste Segment schreiben. Gemessen dauerte das 4 bis 7 Sekunden.
#: Laenger als VORLAUF zu warten hiesse, den Anwender vor einem
#: schwarzen Bild sitzen zu lassen - dann lieber zurueck zum Original
#: mit Kaemmen als gar kein Fernsehen.
VORLAUF_SEKUNDEN = 20.0

#: Wird die Playlist so lange nicht abgerufen, ist niemand mehr dran.
#:
#: Das ist die wichtigste der drei Abschaltungen, weil sie als einzige
#: ohne Mitarbeit funktioniert: Sie greift auch, wenn die Portalseite
#: abstuerzt, der Browser neu startet oder jemand den Fernseher
#: ausschaltet. hls.js holt die Playlist bei zwei Sekunden langen
#: Segmenten etwa jede Sekunde; 45 Sekunden Stille sind also eindeutig.
LEERLAUF_SEKUNDEN = 45.0

#: Harte Obergrenze, falls alles andere versagt.
HOECHSTDAUER_SEKUNDEN = 6 * 3600

#: Segmentlaenge und Fenster.
#:
#: Zwei Sekunden statt vier, weil der Abspieler drei Segmente hinter der
#: Kante einsteigt: das kostet sechs statt zwoelf Sekunden zusaetzlichen
#: Verzug. Die Quelle liegt ohnehin schon rund 28 s zurueck.
SEGMENT_SEKUNDEN = 2

#: Wie viele Segmente die Box aufhebt, bevor sie das aelteste loescht.
#:
#: WARUM 150 UND NICHT 8 (16.12.2026)
#:
#: Der Anwender: "Wenn ich Pause druecke und dann weiter schaue, spielt das
#: Programm einige Minuten weiter und springt dann ploetzlich wieder auf das
#: Liveprogramm." Nachgemessen an Kabel Eins, das ueber diesen Entflechter
#: laeuft:
#:
#:     PAUSE bei t=2272,4    Puffer bis 2304,0  ->  31,6 s Vorrat
#:       nach  20 s          Puffer bis 2304,0
#:       nach 180 s          Puffer bis 2304,0   (waechst nicht mehr)
#:     WEITER
#:       nach  15 s          t=2288,2
#:       nach  30 s          t=2498,4            <- gesprungen
#:
#: hls.js laedt im Pausezustand bis zu seinen voreingestellten 30 Sekunden
#: und hoert dann auf. Derweil liefen 99 Segmente durch, also 198 Sekunden
#: Sendung - aufgehoben wurden davon 16. Beim Fortsetzen schaute der
#: Abspieler seine 32 Sekunden leer und stand dann vor einem Loch von 174
#: Sekunden geloeschter Sendung. maxBufferHole erlaubt zwei. Also blieb nur
#: der Satz zur Live-Kante.
#:
#: 150 Segmente sind fuenf Minuten. Danach laedt der Abspieler nach der
#: Pause einfach weiter, statt vor dem Nichts zu stehen; er bleibt eben um
#: die Pausenzeit zurueck und holt sie mit maxLiveSyncPlaybackRate = 1,05
#: still wieder auf.
#:
#: WAS ES KOSTET: Gemessen 4,3 MB fuer 16 Sekunden, also rund 540 kB je
#: Segment - fuenf Minuten sind etwa 80 MB. Auf der Box sind 89 GB frei.
#: delete_segments deckelt den Platz weiterhin, es laeuft also nichts voll,
#: auch nicht bei den sechs Stunden Hoechstlaufzeit.
#:
#: WAS ES NICHT AENDERT: Die Segmentlaenge bleibt bei zwei Sekunden und der
#: Abspieler steigt weiter acht Segmente hinter der Kante ein. Der Verzug
#: zur Live-Kante und die Umschaltzeit bleiben, wie sie waren. Es wird nur
#: hinten mehr aufgehoben statt weggeworfen.
#:
#: Gilt fuer die neun entflochtenen Sender von 211. Bei den uebrigen
#: bestimmt der Sender das Fenster - Welt etwa haelt drei Segmente a zehn
#: Sekunden, also dreissig, und daran kann hier niemand etwas aendern.
FENSTER_SEGMENTE = 150

#: Ab welchem Anteil verwobener Bilder ein Sender als verwoben gilt.
KAMM_ANTEIL = 0.5

#: Wie viele Bilder die Messung ansieht. 150 sind sechs Sekunden.
KAMM_BILDER = 150

#: "-reconnect_on_network_error" ist der Grund, warum diese Liste nicht
#: mit der im Rekorder identisch geblieben ist - sie hat dort dieselbe
#: Luecke und bekommt dieselbe Zeile.
#:
#: Am 09.12.2026 starb der Entflechter fuer Kabel Eins nach 40 Sekunden
#: mitten im Betrieb:
#:
#:     Connection to tcp://wer.hopslan.com:443 failed: Connection refused
#:
#: Ein einziger abgewiesener Verbindungsversuch. Die Quelle antwortete
#: unmittelbar danach dreimal mit HTTP 200. "-reconnect" allein deckt
#: diesen Fall nicht ab: es greift beim Abbruch eines laufenden
#: Transfers, nicht bei einem Verbindungsaufbau, der abgewiesen wird.
_NETZ = ["-user_agent",
         "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PluggyTV/10",
         "-rw_timeout", "60000000",
         "-reconnect", "1", "-reconnect_streamed", "1",
         "-reconnect_on_network_error", "1",
         "-reconnect_delay_max", "30"]

#: Wie oft nach einem unerwarteten Tod neu angestossen wird, und in
#: welchem Zeitfenster. Ohne Deckel wuerde eine abgeschaltete Quelle
#: die Portalseite endlos neu starten lassen.
NEUSTARTE_HOECHSTENS = 3
NEUSTART_FENSTER_SEKUNDEN = 600

#: Nur diese Dateinamen werden ausgeliefert.
#:
#: Der Ordner liegt neben channels.json, geraete.json und dem Protokoll.
#: Ohne diese Fessel waere die Ausliefer-Route ein Leseloch in das
#: Datenverzeichnis - ein ".." im Pfad genuegte.
#:
#: ``\Z`` und nicht ``$``: In Python passt ``$`` AUCH vor einem
#: abschliessenden Zeilenumbruch. Ein Name, der auf einen Zeilenumbruch
#: endet, kam damit durch - gefunden hat das die Pruefung in
#: tests/test_entflechter.py. Mit ``\Z`` endet hier der Name, oder er
#: ist keiner.
ERLAUBT = re.compile(r"^(index\.m3u8|seg-[0-9]{1,6}\.ts)\Z")

_MULTI = re.compile(
    r"Multi frame detection:\s*TFF:\s*(\d+)\s*BFF:\s*(\d+)\s*"
    r"Progressive:\s*(\d+)\s*Undetermined:\s*(\d+)")


def verfuegbar() -> bool:
    """Laesst sich ueberhaupt umwandeln?"""
    return bool(ffmpeg_pfad())


def kamm_messen(quelle: str, bilder: int = KAMM_BILDER,
                zeit: float = 90.0) -> tuple[bool, str]:
    """Traegt dieser Strom verwobene Halbbilder? Gemessen, nicht geraten.

    ``ffmpeg -vf idet`` vergleicht die beiden Halbbilder eines Vollbilds.
    Die Beschriftung des Stroms wird dabei NICHT gelesen - gerade sie ist
    bei allen sechzehn Sendern "progressive", und bei fuenf davon falsch.

    Zurueck kommt das Urteil und ein Satz, der die Zahlen nennt. Wer
    einen Sender als verwoben markiert, soll nachlesen koennen, warum.

    EIN NEGATIVES ERGEBNIS BEWEIST NICHTS. Gemessen werden sechs
    Sekunden; laeuft darin gerade ein Film, ist das Bild progressiv,
    und zehn Minuten spaeter im Studio ist es verwoben. Deshalb ist das
    Kennzeichen am Sender haftend - siehe mark_entflechten -, und
    deshalb schadet eine Umwandlung auf sauberem Material nichts: der
    Filter laesst progressive Bilder unangetastet durch.
    """
    pfad = ffmpeg_pfad()
    if not pfad:
        return False, "ffmpeg fehlt"
    # Netzoptionen nur fuer das Netz.
    #
    # Zuerst standen sie hier unbedingt - und damit scheiterte jede
    # Messung an einer oertlichen Datei: ffmpeg kennt "-user_agent" und
    # "-reconnect" nur fuer HTTP und bricht sonst ab. Sichtbar wurde das
    # als "idet lieferte kein Ergebnis", also als scheinbar sauberes
    # Bild - der gefaehrlichste Fehlertext von allen, weil er wie ein
    # Messergebnis aussieht.
    netz = _NETZ if quelle.lower().startswith(("http://", "https://")) else []
    befehl = [pfad, "-nostdin", "-hide_banner", "-loglevel", "info",
              *netz, "-i", quelle, "-vf", "idet",
              "-frames:v", str(bilder), "-an", "-f", "null", "-"]
    try:
        aus = subprocess.run(befehl, capture_output=True, text=True,
                             timeout=zeit, errors="replace")
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, "nicht messbar: %s" % type(exc).__name__

    treffer = _MULTI.search(aus.stderr or "")
    if not treffer:
        return False, "idet lieferte kein Ergebnis"
    tff, bff, pro, unklar = (int(x) for x in treffer.groups())
    gesamt = tff + bff + pro + unklar
    if gesamt == 0:
        return False, "idet sah kein Bild"
    verwoben = tff + bff
    anteil = verwoben / gesamt
    satz = ("%d von %d Bildern verwoben (TFF %d, BFF %d, progressiv %d)"
            % (verwoben, gesamt, tff, bff, pro))
    return anteil > KAMM_ANTEIL, satz


class Entflechter:
    """Haelt hoechstens EINE laufende Umwandlung.

    Mehr braucht es nicht: man sieht einen Sender zur Zeit. Und mehr
    vertruege die Box auch nicht - zwei Umwandlungen waeren 120 % eines
    Kerns von zweien, neben Chrome.
    """

    def __init__(self, ordner: Path | None = None) -> None:
        self._ordner = Path(ordner) if ordner else (app_dir() / ORDNER)

        #: Wohin es zurueckgeht, wenn der Arbeitsspeicher ausfaellt.
        #:
        #: Der Ordner, mit dem diese Umwandlung angelegt wurde - und nicht
        #: etwa app_dir()/ORDNER. Fuer den einen Entflechter des Programms
        #: ist das dasselbe; fuer jeden anderen waere es ein stiller Umzug
        #: an eine Stelle, die der Aufrufer nie genannt hat.
        self._platte = self._ordner
        self._lock = threading.RLock()
        self._prozess: subprocess.Popen | None = None
        self._name = ""
        self._quelle = ""
        #: Ob die laufende Umwandlung entflechtet oder nur umpackt.
        #: Gehoert zur Kennung der Umwandlung - siehe starten().
        self._entflechten = True
        #: Laeuft die Umwandlung nur als VORHALT, waehrend der Abspieler
        #: noch unmittelbar am Sendernetz haengt? Dann sieht ihr niemand
        #: zu, und beide Wachen muessen das wissen - siehe _wachen().
        self._vorhalt = False
        self._begonnen = 0.0
        self._beruehrt = 0.0
        self._wache: threading.Thread | None = None
        self._fehler = ""
        self._neustarte: list[float] = []

        #: Wird gerufen, wenn die Umwandlung unerwartet stirbt, mit
        #: (name, war_vorhalt).
        #:
        #: Setzt der Server (siehe create_app). Ohne das bleibt die
        #: Portalseite auf einer toten Playlist sitzen: sie holt
        #: /entflochten/index.m3u8, bekommt 404, und hls.js versucht es
        #: nicht noch einmal. Am 09.12.2026 stand deshalb 40 Sekunden
        #: nach dem Einschalten "Sender liefert kein Bild" auf dem
        #: Fernseher, obwohl die Quelle einwandfrei antwortete.
        #:
        #: "war_vorhalt" sagt, ob die Umwandlung nur mitgeschrieben hat.
        #: Dann laeuft das Bild weiter und darf nicht angetastet werden -
        #: nachzubestellen ist nur der Ruecklauf.
        self.melder = None

    # --- Auskunft -----------------------------------------------------------

    @property
    def ordner(self) -> Path:
        return self._ordner

    def speicherort_waehlen(self, im_speicher: bool) -> Path:
        """Platte oder Arbeitsspeicher; gibt zurueck, was es geworden ist.

        Der Anwender fragte am 19.12.2026, ob der dauerhafte Entertain-Weg
        die SSD schneller verschleissen laesst. Die Rechnung sagt: zu
        verkraften (4,2 TiB in 20011 Betriebsstunden bisher, der Modus
        brauchte rund 2,6 TB im Jahr) - aber unnoetig. Fuenf Minuten
        Fenster sind 163 MB, und die Box hat 5,8 GB Arbeitsspeicher frei.
        Im Arbeitsspeicher sieht die SSD davon gar nichts.

        WORAUF ES ANKOMMT: Die Wahl faellt zur sicheren Seite. Gibt es
        keinen Arbeitsspeicher-Ordner - unter Windows gibt es keinen -,
        landen die Segmente auf der Platte statt nirgends. Ein Fernsehbild
        ist wichtiger als ein geschonter Datentraeger.

        Was dabei NICHT geht, ist ein Fenster von Stunden: eine Stunde
        Vorhalt waeren 1,9 GB. Wer so weit zurueckspulen will, muss auf
        die Platte.
        """
        with self._lock:
            ziel = self._platte
            if im_speicher:
                if SPEICHER_WURZEL.is_dir():
                    ziel = SPEICHER_WURZEL / ("pluggytv-" + ORDNER)
                else:
                    log.info("Kein Arbeitsspeicher-Ordner unter %s - die "
                             "Segmente gehen auf die Platte", SPEICHER_WURZEL)

            if ziel == self._ordner:
                return self._ordner

            # Erst den ALTEN Ordner leeren, dann umziehen: sonst bleiben
            # Segmente liegen, die niemand mehr ausliefert und niemand
            # mehr wegraeumt.
            self._stoppen_intern("Speicherort wechselt")
            self._leeren()
            try:
                ziel.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                log.warning("Ordner %s nicht anlegbar (%s) - es bleibt bei %s",
                            ziel, exc, self._ordner)
                return self._ordner
            self._ordner = ziel
            log.info("Segmente liegen jetzt in %s (%s)", self._ordner,
                     "Arbeitsspeicher" if im_speicher
                     and str(self._ordner).startswith(str(SPEICHER_WURZEL))
                     else "Platte")
            return self._ordner

    def laeuft(self) -> bool:
        with self._lock:
            return self._prozess is not None and self._prozess.poll() is None

    def sender(self) -> str:
        with self._lock:
            return self._name if self.laeuft() else ""

    def status(self) -> dict:
        with self._lock:
            an = self.laeuft()
            return {
                "running": an,
                "channel": self._name if an else "",
                "source": self._quelle if an else "",
                "seconds": round(time.time() - self._begonnen, 1) if an else 0.0,
                "idle": round(time.time() - self._beruehrt, 1) if an else 0.0,
                "error": self._fehler,
                "available": verfuegbar(),
                # Welcher der beiden Wege laeuft gerade. Ohne das sieht
                # ein Entflechter im Protokoll genauso aus wie ein blosses
                # Umpacken - und die beiden kosten 60 gegen 40 Prozent.
                "deinterlacing": self._entflechten if an else False,
                "folder": str(self._ordner),
                # Ob gerade nur vorgehalten wird. Die Portalseite
                # unterscheidet danach, ob sie beim Tod der Umwandlung
                # ihr Bild antastet oder nur den Vorhalt neu bestellt.
                "vorhalt": self._vorhalt if an else False,
            }

    def beruehrt(self) -> None:
        """Jemand hat die Playlist geholt - die Leerlaufuhr zuruecksetzen."""
        with self._lock:
            self._beruehrt = time.time()

    # --- Starten und Beenden ------------------------------------------------

    def starten(self, name: str, quelle: str,
                entflechten: bool = True,
                vorhalt: bool = False) -> str | None:
        """Umwandlung beginnen und den Pfad der Playlist zurueckgeben.

        entflechten: ob die Halbbilder geradegezogen werden muessen. False
        packt nur um ("-c:v copy") - der Weg der Sender, die gar keine
        Kaemme tragen, und damit der Weg des Entertain-Modus. Er wird
        MITVERGLICHEN, wenn es um "laeuft schon": derselbe Sender mit
        anderer Behandlung ist nicht dieselbe Umwandlung.

        vorhalt: ob nur mitgeschrieben wird, waehrend der Abspieler noch
        unmittelbar am Sendernetz haengt. Das ist Weg B - der Zuschauer
        bekommt sein Bild sofort, und der Ruecklauf fuellt sich daneben.

        Der Vermerk aendert genau eine Sache: was beim TOD der Umwandlung
        geschieht. Sonst stoesst der Melder die Portalseite an, und die
        wirft dafuer ihr laufendes Bild weg - fuer einen Ruecklauf, den
        gerade niemand abruft. Siehe _wachen().

        Die Leerlaufabschaltung bleibt ausdruecklich scharf, auch im
        Vorhalt. Sie darf es, weil die Portalseite die Playlist weiter
        abholt, solange sie den Sender spielt: ein Lebenszeichen, das
        genau aussagt "diesen Ruecklauf brauche ich noch". Der erste
        Entwurf hatte sie hier ausgesetzt - dann haette ein geschlossener
        Browser einen ffmpeg hinterlassen, der stundenlang fuer niemanden
        umwandelt, begrenzt erst durch HOECHSTDAUER_SEKUNDEN.

        "vorhalt" gehoert NICHT zur Kennung der Umwandlung: laeuft schon
        dieselbe Umwandlung, wird nur der Vermerk nachgezogen, statt
        ffmpeg neu zu starten. Genau das passiert bei der Uebergabe - aus
        dem Vorhalt wird die Abspielquelle, ohne Unterbrechung.

        Laeuft schon dieselbe Umwandlung, wird sie weiterbenutzt statt neu
        gestartet - beim Zurueckschalten auf denselben Sender ist das der
        Unterschied zwischen sofort und sieben Sekunden schwarz.

        Kommt in VORLAUF_SEKUNDEN keine brauchbare Playlist zustande,
        wird aufgegeben und ``None`` gemeldet. Der Abspieler nimmt dann
        das Original: lieber Kaemme als kein Bild.
        """
        if not verfuegbar():
            self._fehler = "ffmpeg fehlt"
            return None

        with self._lock:
            if (self.laeuft() and self._name == name
                    and self._quelle == quelle
                    and self._entflechten == entflechten):
                self.beruehrt()
                if self._vorhalt != vorhalt:
                    self._vorhalt = vorhalt
                    log.info("Entflechter fuer %s %s", name,
                             "haelt jetzt nur noch vor" if vorhalt
                             else "wird jetzt abgespielt")
                else:
                    log.info("Entflechter laeuft schon fuer %s", name)
                return self._playlist_pfad()
            self._stoppen_intern("Wechsel auf %s" % name)
            self._fehler = ""
            self._leeren()
            self._name, self._quelle = name, quelle
            self._entflechten = entflechten
            self._vorhalt = vorhalt
            self._begonnen = self._beruehrt = time.time()
            try:
                self._prozess = subprocess.Popen(
                    self._befehl(quelle, entflechten),
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    stdin=subprocess.DEVNULL)
            except OSError as exc:
                self._fehler = "Start fehlgeschlagen: %s" % exc
                log.error("Entflechter fuer %s: %s", name, self._fehler)
                self._prozess = None
                return None
            log.info("Entflechter fuer %s gestartet (PID %s, %s%s)",
                     name, self._prozess.pid,
                     "entflechtet" if entflechten else "packt nur um",
                     ", haelt nur vor" if vorhalt else "")

        if not self._warten():
            grund = self._fehler or "keine Playlist in %.0f s" % VORLAUF_SEKUNDEN
            log.warning("Entflechter fuer %s gibt auf: %s", name, grund)
            self.stoppen(grund)
            return None

        self._wache_starten()
        return self._playlist_pfad()

    def stoppen(self, grund: str = "") -> bool:
        with self._lock:
            return self._stoppen_intern(grund)

    # --- Innenleben ---------------------------------------------------------

    def _playlist_pfad(self) -> str:
        return "/%s/index.m3u8" % ORDNER

    def _bild(self, entflechten: bool) -> list[str]:
        """Die Bildschalter - entflechten oder nur umpacken.

        DER KOPIER-WEG (19.12.2026, fuer die Zeitversetzung)

        Ein Sender, der keine verwobenen Halbbilder traegt, braucht
        weder Filter noch neuen Kodierer: sein Bild wandert unveraendert
        in die Segmente. Das ist der Weg, den die uebrigen 201 Sender
        nehmen, wenn der Entertain-Modus an ist.

        An der Box gemessen, beides fuer denselben Zweck:

            entflechten (idet,yadif + x264)   60 % eines Kerns
            nur umpacken (-c:v copy)          35-41 %, Spitze 58 %

        Die Differenz ist der Kodierer. Was der Kopier-Weg NICHT
        einspart, ist der Startverzug: gemessen 3,2 s (Welt) bis 7,6 s
        (BR Nord), bis zwei Segmente dastehen - genauso lange wie mit
        Kodierer, denn die Zeit geht fuer das Oeffnen der Quelle drauf.

        Der TON wird in beiden Faellen neu kodiert; warum, steht unten
        bei "-c:a aac". Mit "-c copy" waere der Kopier-Weg billiger und
        wuerde einen Wechsel der Tonkonfiguration unveraendert
        weitertragen - und genau daran ist am 09.12.2026 eine
        37-Minuten-Aufnahme gestorben.
        """
        if not entflechten:
            return ["-c:v", "copy"]
        return [
            # "idet,yadif=deint=interlaced" - und nicht einfach "yadif".
            #
            # Am 09.12.2026 an der Box gemessen, dieselben drei Sender im
            # Abstand von zwei Stunden:
            #
            #     abends      RTL ZWEI verwoben   VOX verwoben   SAT.1 sauber
            #     danach      RTL ZWEI verwoben   VOX sauber     SAT.1 verwoben
            #
            # Verwoben ist nicht der SENDER, sondern das MATERIAL: Film
            # laeuft progressiv, Studio und Werbung laufen als Halbbilder,
            # und beides wechselt sich im Programm ab. TLC zeigte das
            # schon in einem einzigen Segment - 100 von 150.
            #
            # Blind alles zu entflechten waere deshalb falsch: auf
            # progressivem Material weicht yadif das Bild auf, ohne dass
            # es etwas zu reparieren gaebe.
            #
            # Die Loesung steht im Filter selbst. "idet" misst jedes Bild
            # einzeln und setzt die Kennzeichnung, die der Anbieter falsch
            # gesetzt hat; "deint=interlaced" laesst yadif nur die so
            # gekennzeichneten anfassen. Progressive Stellen gehen
            # unveraendert durch - ohne Verlust an Schaerfe und ohne die
            # halbe zeitliche Aufloesung zu kosten.
            #
            # yadif=1 gaebe 50 Bilder je Sekunde und damit weichere
            # Bewegung, kostet aber 0,56x Echtzeit und ist damit
            # unmoeglich.
            "-vf", "idet,yadif=deint=interlaced",

            "-c:v", "libx264", "-preset", "ultrafast",
            # Datenrate gedeckelt.
            #
            # Beim ersten Versuch stand nur "-b:v 2000k" da, und heraus
            # kamen 5,3 Mbit/s: ultrafast haelt sich ohne maxrate und
            # bufsize nicht an die Vorgabe. Teuer ist das nicht - der Weg
            # ist ja localhost -, aber Chrome dekodiert dann unnoetig viel.
            "-b:v", "1800k", "-maxrate", "2200k", "-bufsize", "4400k",
            # Feste Bildgruppen, damit die Segmente sauber schneiden.
            "-g", str(SEGMENT_SEKUNDEN * 25), "-keyint_min",
            str(SEGMENT_SEKUNDEN * 25), "-sc_threshold", "0",
        ]

    def _befehl(self, quelle: str, entflechten: bool = True) -> list[str]:
        """Der ffmpeg-Aufruf, Stueck fuer Stueck begruendet."""
        netz = _NETZ if quelle.lower().startswith(("http://", "https://")) else []
        return [
            ffmpeg_pfad(), "-nostdin", "-hide_banner", "-loglevel", "error",
            *netz,
            "-i", quelle,
            # Harte Obergrenze. Die beiden anderen Abschaltungen sind
            # besser, aber diese haelt auch, wenn beide versagen.
            "-t", str(HOECHSTDAUER_SEKUNDEN),

            # Ein Faden, nicht zwei.
            #
            # Die Box hat zwei Kerne, und einer davon gehoert Chrome.
            # Mit "-threads 1" gemessen: 60 % eines Kerns, und das Bild
            # blieb fluessig. Ohne Fessel nimmt x264 sich beide und die
            # Wiedergabe konkurriert mit der Umwandlung um denselben Kern.
            "-threads", "1",

            *self._bild(entflechten),

            # Ton neu kodieren, nicht kopieren.
            #
            # Die Lehre stammt aus recorder.py und hat dort eine ganze
            # 37-Minuten-Aufnahme gekostet: Welt wechselte mitten im
            # Programm die Tonkonfiguration, und Chrome brach ab mit
            # "Unsupported midstream configuration change". Bei "-c copy"
            # wandert so ein Bruch unveraendert weiter. Neu kodiert liegt
            # eine feste Konfiguration vor. Gemessen kostet das 5-9 %
            # eines Kerns.
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",

            "-f", "hls",
            "-hls_time", str(SEGMENT_SEKUNDEN),
            "-hls_list_size", str(FENSTER_SEGMENTE),
            "-hls_flags", "delete_segments+independent_segments",
            "-hls_segment_type", "mpegts",
            "-hls_segment_filename", str(self._ordner / "seg-%05d.ts"),
            str(self._ordner / "index.m3u8"),
        ]

    def _leeren(self) -> None:
        """Alte Segmente wegraeumen und den Ordner anlegen."""
        try:
            if self._ordner.exists():
                for datei in self._ordner.iterdir():
                    if ERLAUBT.match(datei.name):
                        datei.unlink(missing_ok=True)
            else:
                self._ordner.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("Ordner %s nicht aufraeumbar: %s", self._ordner, exc)

    def _warten(self) -> bool:
        """Auf die erste Playlist mit mindestens zwei Segmenten warten.

        Eine Playlist mit einem einzigen Segment reicht nicht: hls.js
        steigt drei Segmente hinter der Kante ein und saehe sonst eine
        Liste, die unter ihm noch waechst.
        """
        datei = self._ordner / "index.m3u8"
        ende = time.time() + VORLAUF_SEKUNDEN
        while time.time() < ende:
            with self._lock:
                prozess = self._prozess
            if prozess is None:
                return False
            if prozess.poll() is not None:
                self._fehler = self._ausgabe_lesen(prozess)
                return False
            try:
                if datei.exists() and datei.read_text(
                        encoding="utf-8", errors="replace").count("#EXTINF") >= 2:
                    return True
            except OSError:
                pass
            time.sleep(0.4)
        return False

    @staticmethod
    def _ausgabe_lesen(prozess: subprocess.Popen) -> str:
        try:
            roh = prozess.stderr.read() if prozess.stderr else b""
        except (OSError, ValueError):
            return "ffmpeg beendet"
        text = (roh or b"").decode("utf-8", "replace").strip()
        letzte = [z for z in text.splitlines() if z.strip()]
        return letzte[-1][:200] if letzte else "ffmpeg beendet"

    def _stoppen_intern(self, grund: str) -> bool:
        prozess, name = self._prozess, self._name
        if prozess is None:
            return False
        self._prozess = None
        self._name = self._quelle = ""
        if prozess.poll() is None:
            try:
                prozess.terminate()
                prozess.wait(timeout=5)
            except subprocess.TimeoutExpired:          # pragma: no cover
                prozess.kill()
                try:
                    prozess.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            except OSError:                            # pragma: no cover
                pass
        try:
            if prozess.stderr:
                prozess.stderr.close()
        except (OSError, ValueError):                  # pragma: no cover
            pass
        log.info("Entflechter fuer %s beendet%s", name or "?",
                 " (%s)" % grund if grund else "")
        self._leeren()
        return True

    def _wache_starten(self) -> None:
        with self._lock:
            if self._wache is not None and self._wache.is_alive():
                return
            self._wache = threading.Thread(target=self._wachen,
                                           name="entflechter-wache",
                                           daemon=True)
            self._wache.start()

    def _wachen(self) -> None:
        """Abschalten, sobald niemand mehr zusieht oder ffmpeg stirbt."""
        while True:
            time.sleep(2.0)
            name = ""
            melder = None
            darf = False
            war_vorhalt = False

            with self._lock:
                prozess = self._prozess
                if prozess is None:
                    return

                if prozess.poll() is None:
                    # Lebt noch - sieht ihm noch jemand zu?
                    still = time.time() - self._beruehrt
                    if still < LEERLAUF_SEKUNDEN:
                        continue
                    self._stoppen_intern("%.0f s niemand mehr dran" % still)
                    return

                # Unerwartet gestorben.
                name = self._name
                war_vorhalt = self._vorhalt
                self._fehler = self._ausgabe_lesen(prozess)
                log.warning("Entflechter fuer %s ist gestorben: %s%s",
                            name, self._fehler,
                            " (er hielt nur vor)" if war_vorhalt else "")
                self._stoppen_intern("ffmpeg beendet")
                jetzt = time.time()
                self._neustarte = [z for z in self._neustarte
                                   if jetzt - z < NEUSTART_FENSTER_SEKUNDEN]
                darf = len(self._neustarte) < NEUSTARTE_HOECHSTENS
                if darf:
                    self._neustarte.append(jetzt)
                melder = self.melder

            # AUSSERHALB des Schlosses melden, und in einem eigenen Faden.
            #
            # Der Melder stoesst die Portalseite an, die daraufhin eine
            # neue Umwandlung anfordert - und die braucht dasselbe
            # Schloss. Von hier aus gerufen waere das ein Stillstand.
            if melder is not None and darf:
                threading.Thread(target=_melden, args=(melder, name,
                                                       war_vorhalt),
                                 name="entflechter-melder",
                                 daemon=True).start()
            elif not darf:
                log.warning("Entflechter fuer %s schon %d mal gestorben - "
                            "es wird nicht wieder angestossen",
                            name, NEUSTARTE_HOECHSTENS)
            return


def _melden(melder, name: str, war_vorhalt: bool) -> None:
    """Den Melder rufen und einen Fehler darin nicht verschlucken.

    Ohne diese Huelle landet eine Ausnahme im Melder nur auf stderr des
    eigenen Fadens - auf der Box also nirgends, wo jemand nachsieht.
    Nach aussen sieht es dann so aus, als sei die Umwandlung still
    gestorben: Die Portalseite bekommt keinen Anstoss und bleibt auf
    einer toten Playlist sitzen, genau wie am 09.12.2026.

    Erlebt am 19.12.2026 beim Einbau des Vorhalts: Der Melder bekam ein
    zweites Argument, eine Pruefung setzte aber weiter list.append ein.
    Der TypeError blieb unsichtbar, und der Fehlschlag sah aus wie "es
    wurde eben nichts gemeldet". Eine halbe Stunde Suche fuer eine Zeile.
    """
    try:
        melder(name, war_vorhalt)
    except Exception as exc:                       # noqa: BLE001
        log.exception("Melder fuer %s fehlgeschlagen: %s", name, exc)


#: Die eine Umwandlung des Programms.
DER = Entflechter()


@atexit.register
def _aufraeumen() -> None:
    """Beim Beenden nichts zurueckbleiben lassen.

    Die drei Abschaltungen decken verschiedene Faelle ab: der Wechsel
    beendet den Vorgaenger, die Leerlaufwache faengt den abgestuerzten
    Browser, die Hoechstdauer faengt alles uebrige - und das hier faengt
    den Fall, dass der Server selbst geht. Ohne diesen Haken liefe
    ffmpeg weiter und schriebe sechs Stunden lang Segmente in einen
    Ordner, den niemand mehr liest.
    """
    try:
        DER.stoppen("Server wird beendet")
    except Exception:                                  # pragma: no cover
        pass
