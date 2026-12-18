"""Den Fernseher ausschalten, ohne die Box auszuschalten.

Der Anwender am 09.12.2026: "besteht die moeglichkeit pluggyTV ueber die
fernbedienung abzuschalten so das die Smartphone Fernbedienung
allerdings trotzdem weiterhin funktioniert um pluggyTV wieder
einzuschalten?"

Das geht, weil die Fernbedienung gar nicht am Bild haengt: das Telefon
spricht mit dem Server, und der laeuft weiter, auch wenn der Fernseher
dunkel ist. Abgeschaltet wird nur das Bildsignal.

WAS DER FERNSEHER DAMIT MACHT, wurde am 09.12.2026 ausprobiert - 53
Sekunden ohne Signal, der Anwender sass davor:

    "Der Fernseher sagt 'Kein Signal' und dann faengt mein Fernseher
    bekanntlich nach einiger zeit an einen Countdown runter zu zaehlen
    und schaltet dann bei null ganz ab"

Das Abschalten des Signals ist also ein echtes Ausschalten, nur mit
Vorlauf. Daraus folgt die eine Grenze, die man kennen muss: solange der
Countdown laeuft, holt das Telefon das Bild sofort zurueck. Ist der
Fernseher bei null angekommen, holt es ihn NICHT zurueck - ein Geraet in
Bereitschaft wacht nicht auf, weil wieder ein Signal anliegt. Dafuer
braeuchte es CEC, und diese Box hat keins: cec-ctl ist zwar da, aber es
gibt kein /dev/cec, denn AMD-Grafikkerne bringen CEC nicht mit, und das
Bild laeuft ohnehin ueber DisplayPort.

Gleichzeitig gemessen, und nicht selbstverstaendlich: die HDMI-Tonsenke
verschwindet beim Abschalten NICHT, Chromes Tonstrom ueberlebt, und die
Aufloesung kommt beim Einschalten von selbst richtig zurueck.

    Tonsenken        vorher 2   waehrend aus 2   nachher 2
    Chrome-Tonstrom  vorher 1   waehrend aus 1   nachher 1
    Modus                                        1920x1080 60.00*+

DER GEGENSPIELER ist die Bildschirmwache in box/pluggytv-start.sh. Sie
schaltet alle zehn Sekunden jeden angeschlossenen, aber abgeschalteten
Ausgang wieder ein - dafuer ist sie gebaut, siehe den 640x480-Fehler vom
24.10.2026. Beim Versuch hat sie das Signal nach 53 Sekunden selbst
zurueckgeholt und damit bewiesen, dass sie es ernst meint.

Deshalb die Markierungsdatei: die Wache laesst den Bildschirm in Ruhe,
solange sie liegt.

SIE VERFAELLT NICHT, und das war sie bis zum 10.12.2026. Zwoelf Stunden
standen darin, als Vorsichtsmassnahme gegen eine vergessene
Markierung - gegen den Zustand, in dem die Box nie wieder von selbst
ein Bild zeigt. In diese Art Falle war der 640x480-Fehler vom
24.10.2026 schon einmal gelaufen.

Die Massnahme hat sich als die schlechtere Haelfte herausgestellt. Der
Anwender schaltete abends um 22:50 aus, ging zur Arbeit, und um 10:50
lief die Frist ab:

    10.12. 10:50:32  Ruhemarkierung nach 43203s verfallen
    10.12. 10:50:32  DisplayPort-0 haengt dran, ist aber aus

Der Fernseher bekam wieder ein Signal, ohne dass jemand darum gebeten
hatte. Sein Urteil: "Der Verfall war nur eine Vorsichtsmassnahme gegen
eine vergessene Markierung. Dann ist die Box morgens um zehn eben noch
aus, und das ist ja auch richtig."

Er hat recht, und die Vorsichtsmassnahme ist inzwischen ueberfluessig:
die Ruhe endet, sobald jemand den Knopf drueckt, und dafuer muss nur
der Server laufen - nicht der Bildschirm. Laeuft der Server nicht,
hilft auch kein Verfall, denn dann nimmt niemand den Knopf entgegen.
Selbst ein Neustart der Box aendert daran nichts: die Fernbedienung
ist danach wieder da, und ein Druck genuegt.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)

#: Liegt diese Datei, laesst die Bildschirmwache den Ausgang in Ruhe.
#:
#: Im Heimatverzeichnis und nicht neben channels.json, weil die Wache ein
#: Shell-Skript ist und dort "$HOME" kennt - nicht das Datenverzeichnis
#: des Programms.
MARKE = Path.home() / ".pluggytv-ruhe"

_VERBUNDEN = re.compile(r"^(\S+) connected", re.MULTILINE)

#: Die Kopfzeile von xrandr nennt die Groesse des Bildspeichers:
#: "Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384"
_SCHIRMGROESSE = re.compile(r"^Screen \d+:.*current (\d+) x (\d+)",
                            re.MULTILINE)

#: Eine Ausgangszeile: "DisplayPort-0 connected primary 1920x1080+0+0 ..."
_AUSGANGSZEILE = re.compile(r"^(\S+) (connected|disconnected)")

#: Darunter ist es keine Fernsehaufloesung mehr, sondern eine Notaufloesung.
#:
#: Am 18.12.2026 um 21:59:30 stand hier 320x240 - das Kleinste, was dieser
#: X-Server ueberhaupt kann ("minimum 320 x 200"). Der Fernseher war an,
#: auf dem richtigen Eingang, und meldete "kein Signal".
NOTAUFLOESUNG = (640, 480)

#: Atempause zwischen dem Einschalten und dem Nachsehen.
#:
#: Die DisplayPort-Verbindung braucht einen Moment zum Aushandeln; fragt
#: man zu frueh, meldet man einen Fehlschlag, der keiner ist. Nach dem
#: Kaltstart am 18.12.2026 stand das Bild nach gut einer Sekunde, zwei
#: sind also reichlich. Die Pruefungen setzen den Wert auf 0.
WARTE_AUF_BILD = 2.0


def _laufende_modi(text: str) -> dict[str, str | None]:
    """Je angeschlossenem Ausgang der laufende Modus - oder None.

    xrandr markiert den laufenden Modus mit einem Stern, aber NUR, wenn er
    auch in der Liste des Ausgangs steht. Faellt der Bildspeicher auf eine
    Groesse, die der Fernseher gar nicht anbietet, traegt keine einzige
    Zeile einen Stern.

    Genau das war am 18.12.2026 der Fall, und genau daran ist die
    Bildschirmwache blind vorbeigelaufen: sie vergleicht den laufenden mit
    dem bevorzugten Modus, und ohne Stern verglich sie nichts mit nichts.
    Ihr Protokoll blieb an jenem Abend leer, waehrend der Fernseher dunkel
    war - der letzte Eintrag stammte vom 15.12.
    """
    gefunden: dict[str, str | None] = {}
    name: str | None = None
    for zeile in text.splitlines():
        kopf = _AUSGANGSZEILE.match(zeile)
        if kopf:
            name = kopf.group(1) if kopf.group(2) == "connected" else None
            if name:
                gefunden[name] = None
            continue
        if name and zeile[:1].isspace() and "*" in zeile:
            teile = zeile.split()
            if teile:
                gefunden[name] = teile[0]
    return gefunden


def bild_steht() -> tuple[bool, str]:
    """Liegt wirklich ein Bild an? Gibt (ja, Begruendung).

    WARUM DIESE FRAGE NOETIG IST

    xrandr meldet Erfolg, sobald es seinen Wunsch abgesetzt hat - nicht,
    sobald ein Bild daraus geworden ist. Am 18.12.2026 brach die
    DisplayPort-Verbindung beim Einschalten zusammen:

        [drm:radeon_dp_link_train] *ERROR* clock recovery failed

    Der Bildausgang fiel auf 320x240, der Fernseher blieb dunkel - und ins
    Protokoll schrieb die Box "Ruhe beendet: 1 Bildausgang eingeschaltet".
    Der Anwender stand davor und konnte die Kopplungs-PIN nicht lesen, denn
    die steht auf eben diesem Fernseher. Fuer ihn sah es aus, als liesse
    sich die Box nicht mehr einschalten.

    Gefragt wird nach zwei Dingen, beide an jenem Abend gemessen:

        kein Stern irgendwo   der laufende Modus steht nicht in der Liste
        Schirm unter 640x480  der X-Server ist auf sein Minimum gefallen

    Nicht gefragt wird, ob der laufende Modus der bevorzugte ist. Das waere
    zu streng: display.py setzt fuer den Fernsehbetrieb absichtlich einen
    anderen, und der ist kein Defekt.
    """
    if not shutil.which("xrandr"):
        return False, "xrandr fehlt"
    try:
        aus = subprocess.run(["xrandr", "--query"], capture_output=True,
                             text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        # Keine Auskunft ist keine Anklage - aber auch keine Entwarnung.
        # Ein haengender X-Server antwortet hier gar nicht mehr.
        return False, "xrandr nicht befragbar: %s" % exc
    text = aus.stdout or ""

    groesse = _SCHIRMGROESSE.search(text)
    if groesse:
        breit, hoch = int(groesse.group(1)), int(groesse.group(2))
        if (breit, hoch) < NOTAUFLOESUNG:
            return False, "Notaufloesung %dx%d" % (breit, hoch)

    modi = _laufende_modi(text)
    if not modi:
        return False, "kein angeschlossener Bildausgang"
    laufen = {name: modus for name, modus in modi.items() if modus}
    if not laufen:
        return False, ("kein laufender Modus an %s"
                       % ", ".join(sorted(modi)))
    return True, ", ".join("%s auf %s" % (n, m)
                           for n, m in sorted(laufen.items()))


#: Welchen Ruhezustand der Server zuletzt SELBST hergestellt hat.
#:
#: Die Ruhewache in server.py sieht alle fuenf Sekunden nach, ob sich die
#: Markierung geaendert hat, und schaltet den Bildausgang nach, wenn sie
#: verschwunden ist. Sie konnte ihr eigenes Haus nicht von draussen
#: unterscheiden: Entfernte der Einschaltknopf die Markierung, hielt die
#: Wache das fuer eine fremde Aenderung und schaltete ein zweites Mal ein.
#:
#: Im Protokoll der Box stand das 15 Mal, bei JEDEM Weckvorgang:
#:
#:     21:59:00  Ruhe beendet: 1 Bildausgang/-aenge eingeschaltet
#:     21:59:02  Ruhezustand von aussen geaendert: aus
#:     21:59:02  Ruhe beendet: 1 Bildausgang/-aenge eingeschaltet
#:
#: Zwei DisplayPort-Neuaufbauten im Abstand von zwei Sekunden. Vierzehn Mal
#: ging es gut, beim fuenfzehnten brach die Verbindung zusammen.
#: Gefuehrt wird (Zustand, Zeitpunkt) - die Uhrzeit gehoert dazu.
#:
#: OHNE SIE VERALTET DER VERMERK. Setzt der Server morgens auf "wach" und
#: raeumt abends jemand die Markierung von Hand weg, passt der alte Stand
#: rein zufaellig wieder, und die Wache hielte eine fremde Aenderung fuer
#: ihr eigenes Werk - also genau der Fehler, nur andersherum.
_eigener_stand: tuple[bool, float] | None = None

#: Wie lange ein Vermerk gilt. Die Ruhewache sieht alle fuenf Sekunden
#: nach, eine eigene Aenderung faellt ihr also spaetestens nach fuenf
#: Sekunden auf. Fuenfzehn sind reichlich Luft und trotzdem kurz genug,
#: dass keine Aenderung von spaeter darunter rutscht.
VERMERK_GILT = 15.0


def eigener_stand() -> bool | None:
    """Der Ruhezustand, den der Server zuletzt selbst hergestellt hat.

    None heisst: seit dem Start hat er noch nichts geschaltet, jede
    Aenderung kommt also wirklich von aussen.
    """
    return _eigener_stand[0] if _eigener_stand else None


def selbst_geschaltet(zustand: bool, frist: float = VERMERK_GILT) -> bool:
    """Hat der Server diesen Zustand gerade eben selbst hergestellt?

    Danach fragt die Ruhewache in server.py, bevor sie nachschaltet. Sagt
    diese Funktion ja, war es kein fremder Eingriff und es gibt nichts zu
    tun - der Bildausgang steht bereits so, wie er stehen soll.
    """
    if _eigener_stand is None:
        return False
    stand, wann = _eigener_stand
    return stand == zustand and (time.time() - wann) <= frist


def verfuegbar() -> bool:
    """Laesst sich der Bildschirm hier ueberhaupt schalten?"""
    return bool(shutil.which("xrandr")) and bool(os.environ.get("DISPLAY"))


def ausgaenge() -> list[str]:
    """Die angeschlossenen Bildausgaenge, so wie xrandr sie nennt."""
    if not shutil.which("xrandr"):
        return []
    try:
        aus = subprocess.run(["xrandr", "--query"], capture_output=True,
                             text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("xrandr nicht befragbar: %s", exc)
        return []
    return _VERBUNDEN.findall(aus.stdout or "")


def gilt() -> bool:
    """Ist die Ruhe gerade in Kraft?

    Liegt die Markierung, gilt sie - ohne Ablaufdatum. Wie alt sie ist,
    spielt keine Rolle: wer ausgeschaltet hat, hat ausgeschaltet.
    """
    return MARKE.exists()


def zustand() -> dict:
    """Was die Oberflaeche wissen muss."""
    an = gilt()
    seit = 0.0
    if an:
        try:
            seit = round(time.time() - MARKE.stat().st_mtime, 1)
        except OSError:                                # pragma: no cover
            pass
    return {"on": an, "seconds": seit, "available": verfuegbar(),
            "outputs": ausgaenge()}


def _schalten(an_lassen: bool) -> tuple[int, str]:
    """Alle angeschlossenen Ausgaenge schalten. Gibt (Anzahl, Fehler)."""
    liste = ausgaenge()
    if not liste:
        return 0, "kein angeschlossener Bildausgang gefunden"
    befehl = ["xrandr"]
    for name in liste:
        befehl += ["--output", name, "--auto" if an_lassen else "--off"]
    try:
        lauf = subprocess.run(befehl, capture_output=True, text=True,
                              timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 0, "xrandr fehlgeschlagen: %s" % exc
    if lauf.returncode != 0:
        return 0, (lauf.stderr or "xrandr meldet Fehler").strip()[:200]
    return len(liste), ""


def setzen(an: bool) -> tuple[bool, str]:
    """Ruhe einschalten oder beenden. Gibt (gelungen, Meldung).

    DIE REIHENFOLGE IST NICHT BELIEBIG, und beide Male faellt sie zur
    sicheren Seite - also dahin, wo wieder ein Bild entsteht:

    Beim Einschalten wird ZUERST der Ausgang abgeschaltet und erst bei
    Erfolg die Markierung geschrieben. Scheitert xrandr, bleibt alles
    wie es war; eine Markierung ohne dunklen Schirm waere ein halber
    Zustand, den niemand sieht und der die Wache lahmlegt.

    Beim Ausschalten wird ZUERST die Markierung entfernt und dann
    eingeschaltet. Scheitert xrandr dabei, holt die Wache das Bild
    binnen zehn Sekunden selbst zurueck - sie darf dafuer nur nicht
    mehr gefesselt sein.
    """
    global _eigener_stand

    if not verfuegbar():
        return False, ("Bildschirm laesst sich hier nicht schalten "
                       "(xrandr oder DISPLAY fehlt)")

    if an:
        anzahl, fehler = _schalten(False)
        if fehler:
            log.warning("Ruhe nicht moeglich: %s", fehler)
            return False, fehler
        try:
            MARKE.write_text("%d\n" % int(time.time()), encoding="utf-8")
        except OSError as exc:
            # Markierung ging nicht - dann den Schirm wieder an, sonst
            # schaltet die Wache ihn ohnehin gleich ein und niemand
            # versteht, warum es geblinkt hat.
            _schalten(True)
            return False, "Markierung nicht schreibbar: %s" % exc
        _eigener_stand = (True, time.time())
        log.info("Ruhe: %d Bildausgang/-aenge abgeschaltet", anzahl)
        return True, "%d Ausgang/Ausgaenge abgeschaltet" % anzahl

    # SCHON WACH UND DAS BILD STEHT? DANN NICHTS ANFASSEN.
    #
    # Jedes "--auto" baut die DisplayPort-Verbindung neu auf, und das
    # vertraegt keine Wiederholung im Sekundentakt. Am 18.12.2026 kamen
    # zwei Aufrufe zwei Sekunden hintereinander, und der zweite traf die
    # Verbindung mitten im Aushandeln:
    #
    #     [drm:radeon_dp_link_train] *ERROR* clock recovery failed
    #
    # Danach stand der Ausgang auf 320x240, der Fernseher meldete "kein
    # Signal", und spaeter haengte sich sogar das Befehlswerk der Karte auf
    # ("atombios stuck in loop"). Nur ein Kaltstart der Box holte das Bild
    # zurueck.
    #
    # Die Ursache ist in server.py behoben - die Ruhewache kennt ihr
    # eigenes Haus jetzt. Das hier ist der zweite Guertel: Wer einschaltet,
    # was bereits an ist, soll die Leitung nicht anruehren. So bleibt es
    # harmlos, wenn irgendwann ein dritter Aufrufer dazukommt.
    if not MARKE.exists():
        steht, grund = bild_steht()
        if steht:
            _eigener_stand = (False, time.time())
            return True, "Bild steht schon (%s)" % grund

    try:
        MARKE.unlink(missing_ok=True)
    except OSError as exc:                             # pragma: no cover
        log.warning("Ruhemarkierung nicht entfernbar: %s", exc)
    _eigener_stand = (False, time.time())
    anzahl, fehler = _schalten(True)
    if fehler:
        # Kein Rueckgabefehler: die Wache richtet es gleich. Gemeldet
        # wird es trotzdem, damit es im Protokoll steht.
        log.warning("Einschalten ueber xrandr misslang (%s) - die "
                    "Bildschirmwache uebernimmt", fehler)
        return True, "Bildschirmwache schaltet ein"

    # NACHSEHEN, OB WIRKLICH EIN BILD ENTSTANDEN IST.
    #
    # Bis zum 18.12.2026 stand hier gleich die Erfolgsmeldung. xrandr hatte
    # ohne Fehlercode geantwortet, also galt die Sache als erledigt - und
    # ins Protokoll kam "Ruhe beendet: 1 Bildausgang eingeschaltet",
    # waehrend der Anwender vor einem dunklen Fernseher sass. Er konnte
    # nicht einmal die Kopplungs-PIN lesen, denn die steht dort.
    #
    # Ein kurzer Atemzug, weil die Verbindung Zeit zum Aushandeln braucht.
    # Gemessen wurde das Bild an jenem Abend nach dem Kaltstart nach rund
    # einer Sekunde; zwei sind also reichlich und fallen niemandem auf.
    time.sleep(WARTE_AUF_BILD)
    steht, grund = bild_steht()
    if not steht:
        # NICHT gleich noch einmal schalten. Genau diese Wiederholung hat
        # die Verbindung zerlegt. Die Bildschirmwache sieht alle zehn
        # Sekunden nach - mit Abstand, nicht im Nacken des ersten Versuchs.
        log.warning("Ruhe beendet, aber es kam KEIN Bild (%s) - "
                    "die Bildschirmwache versucht es weiter", grund)
        return True, "eingeschaltet, aber ohne Bild: %s" % grund
    log.info("Ruhe beendet: %d Bildausgang/-aenge eingeschaltet, Bild steht "
             "(%s)", anzahl, grund)
    return True, "%d Ausgang/Ausgaenge eingeschaltet" % anzahl
