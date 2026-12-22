"""Die Box herunterfahren oder neu starten - und vorher sagen, was dabei ausfällt.

WOZU

Der Anwender am 22.12.2026: *"vielleicht sollte man im Menü noch
'Herunterfahren' und 'Neustarten' hinzufügen. Allerdings sollte der
Hinweis auf der Fernbedienung auf poppen, dass eine ausgeschaltete Box
keine geplanten Aufnahmen Starten kann."*

Bis dahin gab es keinen Weg, die Box vom Sofa aus abzuschalten - man
zog den Stecker oder ging an die Tastatur. Beides ist unschoen, wenn
gerade aufgenommen wird.

WARUM DIE RUECKFRAGE KONKRET IST

Ein allgemeiner Satz ("geplante Aufnahmen koennen nicht starten") wird
nach dem dritten Mal weggeklickt. Diese Auskunft zaehlt nach, was
wirklich auf dem Spiel steht - eine laufende Aufnahme, drei vorgemerkte,
die naechste um 20:15 - und schweigt, wenn nichts ansteht. Dann ist das
Abschalten harmlos und soll auch so aussehen.

WARUM EIN EIGENES MODUL

Der Befehl, der die Box abschaltet, gehoert nicht zwischen die
Routen. Hier steht er allein, laesst sich mit einer Attrappe pruefen,
ohne dass irgendwo ein Rechner ausgeht, und traegt seine
Sicherheitsregel bei sich: NICHTS geschieht ohne ausdrueckliche
Bestaetigung im Aufruf.
"""
from __future__ import annotations

import logging
import platform
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)

#: Die beiden Wege und ihre Befehle je System.
#:
#: Linux geht ueber systemctl und nicht ueber "shutdown": Letzteres
#: braucht auf einem systemd-System ohnehin den Umweg, und systemctl
#: fragt polkit - am 22.12.2026 auf der Box geprueft, dass der Dienst
#: beides darf (pkcheck auf org.freedesktop.login1.power-off und
#: .reboot, beide rc=0).
BEFEHLE = {
    "Linux": {
        "aus": ["systemctl", "poweroff"],
        "neu": ["systemctl", "reboot"],
    },
    "Windows": {
        # /t 0 heisst sofort; ohne das wartet Windows 30 Sekunden und
        # zeigt dabei ein eigenes Fenster, das hier niemand sieht.
        "aus": ["shutdown", "/s", "/t", "0"],
        "neu": ["shutdown", "/r", "/t", "0"],
    },
    "Darwin": {
        "aus": ["shutdown", "-h", "now"],
        "neu": ["shutdown", "-r", "now"],
    },
}

WEGE = ("aus", "neu")

#: Wie lange die Box bei einem Neustart nicht erreichbar ist.
#:
#: Am 22.12.2026 am lebenden Geraet gemessen: Der Befehl ging um
#: 17:27:20 raus, der Dienst meldete sich um 17:28:13 zurueck - 53
#: Sekunden. systemd-analyze nennt 43,2 s reine Startzeit (Firmware
#: 13,4 + Loader 8,1 + Kernel 6,1 + Userspace 15,6).
#:
#: Hier stehen drei Minuten statt einer: Chrome und der Entflechter
#: brauchen danach noch, und eine zu frueh entwarnte Aufnahme ist
#: teurer als eine Warnung zu viel.
NEUSTART_FENSTER = timedelta(minutes=3)


def moeglich() -> tuple[bool, str]:
    """Kann dieses System ueberhaupt abgeschaltet werden - und womit?"""
    system = platform.system()
    eintrag = BEFEHLE.get(system)
    if not eintrag:
        # Anwendertext: Umlaute, keine Umschrift.
        return False, f"Kein Weg für {system} hinterlegt"
    werkzeug = eintrag["aus"][0]
    if not shutil.which(werkzeug):
        return False, f"{werkzeug} nicht gefunden"
    return True, ""


def _wann(text: str) -> datetime | None:
    """Einen Zeitpunkt aus der Liste lesen, ohne an einem Tippfehler zu scheitern."""
    if not text:
        return None
    try:
        zeit = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return zeit if zeit.tzinfo else zeit.replace(tzinfo=timezone.utc)


def was_faellt_aus(aufnahmen: dict | None,
                   erinnerungen: dict | None,
                   jetzt: datetime | None = None,
                   weg: str = "aus") -> dict:
    """Was ein Abschalten gerade kosten wuerde.

    Nimmt die Statusdaten von Recorder und Wecker entgegen - nicht die
    Objekte selbst. So laesst sich jede Lage nachstellen, ohne eine
    Aufnahme anzuwerfen.

    Gibt zurueck:
        laeuft      Anzahl gerade laufender Aufnahmen
        geplant     Anzahl vorgemerkter Aufnahmen
        erinnerungen  Anzahl offener Erinnerungen
        naechstes   ISO-Zeitpunkt des naechsten Ereignisses, oder ""
        satz        Ein Satz fuer den Anwender, oder "" wenn nichts ansteht
        posten      Was genau ausfaellt, einzeln und beim Namen

    WARUM EINZELN UND NICHT NUR GEZAEHLT

    Der Anwender am 22.12.2026: *"in dem 'Box wirklich ausschalten'
    sollte explizit nochmal auf anstehende Aufnahmen hingewiesen werden,
    die dann nicht starten koennen."* - und er hat recht: "2 Aufnahmen
    sind vorgemerkt" wiegt leichter als "Tatort, heute 20:15 auf Das
    Erste". Der Zaehlsatz bleibt als Ueberschrift, darunter steht, was
    man wirklich verliert.
    """
    jetzt = jetzt or datetime.now(timezone.utc)

    # "jobs", nicht "recordings". Am 22.12.2026 geraten statt gemessen -
    # und der Dialog meldete "nichts steht an", WAEHREND eine Aufnahme
    # lief. Der Anwender hat es am Geraet gesehen, die Pruefung nicht:
    # Sie fuetterte diese Funktion mit meiner eigenen Erfindung und
    # bestaetigte damit nur die Annahme. Jetzt prueft sie gegen einen
    # echten Recorder.
    auftraege = (aufnahmen or {}).get("jobs") or []
    laeuft = sum(1 for a in auftraege if a.get("status") == "laeuft")
    geplant = [a for a in auftraege if a.get("status") == "geplant"]

    merker = (erinnerungen or {}).get("reminders") or []
    # Nur was noch bevorsteht. Eine Erinnerung von gestern faellt nicht
    # aus, sie ist vorbei.
    offen = []
    for e in merker:
        start = _wann(e.get("start"))
        if start and start > jetzt:
            offen.append(e)

    termine = [z for z in (_wann(a.get("start")) for a in geplant) if z]
    termine += [z for z in (_wann(e.get("start")) for e in offen) if z]
    naechstes = min(termine) if termine else None

    # EIN NEUSTART IST ETWAS ANDERES ALS ABSCHALTEN.
    #
    # Am 22.12.2026 hat der Anwender die Box neu gestartet, waehrend
    # "Die Restposten-Kings" lief. Der Dialog hatte gewarnt - aber mit
    # dem Satz "Diese Aufnahmen koennen dann nicht starten", und
    # darunter stand "2 Aufnahmen sind vorgemerkt". Das klingt nach
    # einem Hinweis auf spaeter, nicht nach "deine laufende Aufnahme
    # bricht jetzt ab". Sie brach ab, nach 25 von 72 Minuten.
    #
    # Gemessen an diesem Neustart: Befehl um 17:27:20, Dienst wieder
    # da um 17:28:13 - 53 Sekunden. Eine Aufnahme, die erst in einer
    # Stunde beginnt, uebersteht das muehelos; sie faellt gar nicht
    # aus. Was wirklich verlorengeht, ist die LAUFENDE - und alles,
    # was in das Loch faellt.
    #
    # NEUSTART_FENSTER grosszuegig bemessen: die reine Startzeit sind
    # 43 s (systemd-analyze), dazu Chrome und der Entflechter. Lieber
    # einmal zu viel warnen als eine Aufnahme verlieren.
    if weg == "neu":
        grenze = jetzt + NEUSTART_FENSTER
        geplant = [a for a in geplant
                   if (_wann(a.get("start")) or jetzt) <= grenze]
        offen = [e for e in offen
                 if (_wann(e.get("start")) or jetzt) <= grenze]

    # ACHTUNG, UMLAUTE: Alles hier landet unveraendert auf dem Schirm
    # des Anwenders. Der Quelltext dieses Projekts schreibt ae/oe/ue,
    # Anwendertexte nicht - am 22.12.2026 stand "1 Aufnahme laeuft
    # gerade" im Abschaltdialog, und der Anwender hat es fotografiert.
    # Was hier zwischen Anfuehrungszeichen steht, wird GELESEN.
    teile = []
    if laeuft:
        # Beim Neustart ist das die eigentliche Nachricht, und sie
        # sagt, was PASSIERT, nicht was vorliegt.
        if weg == "neu":
            teile.append("Die laufende Aufnahme wird abgebrochen"
                         if laeuft == 1
                         else f"{laeuft} laufende Aufnahmen werden abgebrochen")
        else:
            teile.append("1 Aufnahme läuft gerade" if laeuft == 1
                         else f"{laeuft} Aufnahmen laufen gerade")
    if geplant:
        if weg == "neu":
            teile.append("1 Aufnahme beginnt genau jetzt"
                         if len(geplant) == 1
                         else f"{len(geplant)} Aufnahmen beginnen genau jetzt")
        else:
            teile.append("1 Aufnahme ist vorgemerkt" if len(geplant) == 1
                         else f"{len(geplant)} Aufnahmen sind vorgemerkt")
    if offen:
        teile.append("1 Erinnerung steht aus" if len(offen) == 1
                     else f"{len(offen)} Erinnerungen stehen aus")

    satz = ""
    if teile:
        satz = ", ".join(teile[:-1])
        satz = f"{satz} und {teile[-1]}" if satz else teile[-1]
        satz = satz[0].upper() + satz[1:] + "."

    return {
        "laeuft": laeuft,
        "geplant": len(geplant),
        "erinnerungen": len(offen),
        "naechstes": naechstes.isoformat() if naechstes else "",
        "satz": satz,
        "posten": _posten(auftraege, geplant, offen),
    }


#: So viele Einzelposten nennt die Rueckfrage beim Namen.
#:
#: Daneben steht dann "und 4 weitere". Eine Liste, die laenger ist als
#: das Fenster, schiebt die Knoepfe aus dem Bild - und wer zwoelf
#: Aufnahmen vorgemerkt hat, liest sie ohnehin nicht einzeln.
POSTEN_HOECHSTENS = 5


def _einer(eintrag: dict, art: str) -> dict:
    """Ein Posten in der Form, die die Rueckfrage anzeigt."""
    return {
        "art": art,
        "titel": str(eintrag.get("title") or eintrag.get("titel") or "").strip(),
        "sender": str(eintrag.get("channel") or eintrag.get("kanal") or "").strip(),
        "start": str(eintrag.get("start") or ""),
    }


def _posten(auftraege: list, geplant: list, offen: list) -> list[dict]:
    """Was ausfaellt, einzeln - das Dringendste zuerst.

    Reihenfolge mit Absicht: Eine LAUFENDE Aufnahme bricht sofort ab,
    das wiegt am schwersten. Dann die vorgemerkten nach Zeit, dann die
    Erinnerungen. Wer nur die erste Zeile liest, hat das Wichtigste.
    """
    liste = [_einer(a, "laeuft")
             for a in auftraege if a.get("status") == "laeuft"]
    liste += sorted((_einer(a, "geplant") for a in geplant),
                    key=lambda p: p["start"] or "")
    liste += sorted((_einer(e, "erinnerung") for e in offen),
                    key=lambda p: p["start"] or "")
    return liste


def ausfuehren(weg: str, bestaetigt: bool = False) -> tuple[bool, str]:
    """Die Box herunterfahren oder neu starten.

    `bestaetigt` ist kein Formalismus: Ohne dieses Flag geschieht
    NICHTS. Ein Tippfehler im Befehl, eine verirrte Nachricht, ein
    Aufruf aus einer Schleife - all das darf keinen Rechner
    ausschalten. Die Fernbedienung setzt es erst, wenn jemand die
    Rueckfrage beantwortet hat.
    """
    if weg not in WEGE:
        return False, f"Unbekannter Weg {weg!r}"
    if not bestaetigt:
        # Ausdruecklich als Fehler, nicht stillschweigend: Wer das Flag
        # vergisst, soll es merken, bevor er sich wundert.
        log.warning("Abschalten %r ohne Bestaetigung angefordert - abgelehnt", weg)
        # Das Protokoll oben darf Umschrift tragen, diese Meldung nicht:
        # Sie geht als "error" an die Fernbedienung und wird angezeigt.
        return False, "Nicht bestätigt"

    ok, grund = moeglich()
    if not ok:
        return False, grund

    befehl = BEFEHLE[platform.system()][weg]
    log.warning("Die Box wird %s: %s",
                "heruntergefahren" if weg == "aus" else "neu gestartet",
                " ".join(befehl))
    try:
        # Nicht auf das Ende warten: Der Befehl nimmt uns gleich selbst
        # mit, und ein wartender Aufruf bekaeme nie eine Antwort zurueck.
        subprocess.Popen(befehl,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError as fehler:
        log.error("Abschalten fehlgeschlagen: %s", fehler)
        return False, str(fehler)
    return True, ""
