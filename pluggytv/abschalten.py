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
from datetime import datetime, timezone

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


def moeglich() -> tuple[bool, str]:
    """Kann dieses System ueberhaupt abgeschaltet werden - und womit?"""
    system = platform.system()
    eintrag = BEFEHLE.get(system)
    if not eintrag:
        return False, f"Kein Weg fuer {system} hinterlegt"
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
                   jetzt: datetime | None = None) -> dict:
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
    """
    jetzt = jetzt or datetime.now(timezone.utc)

    auftraege = (aufnahmen or {}).get("recordings") or []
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

    teile = []
    if laeuft:
        teile.append("1 Aufnahme laeuft gerade" if laeuft == 1
                     else f"{laeuft} Aufnahmen laufen gerade")
    if geplant:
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
    }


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
        return False, "Nicht bestaetigt"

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
