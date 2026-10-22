"""Einen festen Namen im Netz ankuendigen: pluggytv.local.

Das Problem, gegen das dies gebaut ist: die Adresse aendert sich staendig.
Zu Hause 192.168.x.x, am Handy-Hotspot 192.168.43.x oder 172.20.10.x, im
Hotel wieder anders. Wer die Fernbedienung oeffnen will, muss also jedes Mal
nachsehen, welche Adresse gerade gilt - und der QR-Code beim Programmstart
zeigt nur die, die beim Starten galt.

Mit mDNS geht das anders herum: PluggyTV ruft ins lokale Netz "ich heisse
pluggytv.local und liege gerade unter dieser Adresse". Wer den Namen eingibt,
landet richtig, egal in welchem Netz.

**Wer das versteht und wer nicht** - das gehoert dazugesagt, sonst sucht man
den Fehler beim falschen:

* Windows loest .local selbst auf. Auf diesem Rechner geprueft: der eigene
  Rechnername war ueber .local erreichbar, bevor hier eine Zeile stand.
* iPhone und iPad koennen es seit jeher (Bonjour), Safari wie Chrome.
* macOS ebenso.
* **Android nicht zuverlaessig.** Das System hat zwar mDNS fuer Apps, der
  allgemeine Namensdienst nutzt es aber nicht - Chrome unter Android
  scheitert an .local-Namen meist. Dort bleibt der QR-Code der Weg.

Deshalb ersetzt das hier den QR-Code nicht, es tritt daneben.
"""

from __future__ import annotations

import logging
import socket
import threading

log = logging.getLogger(__name__)

#: Unter diesem Namen meldet sich PluggyTV.
HOSTNAME = "pluggytv"

#: Wie oft nachgesehen wird, ob sich die Adresse geaendert hat.
#:
#: Genau dafuer ist das da: verbindet sich das Geraet unterwegs mit einem
#: Handy-Hotspot, bekommt es eine voellig andere Adresse. Ohne diese
#: Nachschau kuendigte PluggyTV weiter die alte an - und der Name fuehrte ins
#: Leere, was schlimmer waere als gar kein Name.
NACHSCHAU_SEKUNDEN = 10.0


def eigene_adresse() -> str:
    """Die Adresse, unter der dieser Rechner im aktuellen Netz erreichbar ist.

    Ueber einen UDP-Socket, der nichts sendet: das Betriebssystem waehlt
    dafuer die Quelladresse der Standardroute, und genau die ist gemeint.
    Dasselbe Verfahren wie beim Startbildschirm.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        return ""
    finally:
        probe.close()


def eigene_adressen() -> list[str]:
    """Alle Adressen, unter denen dieser Rechner erreichbar ist.

    Eine Box mit Kabel UND WLAN hat zwei davon, und nur eine anzukuendigen
    ist schlimmer als es klingt: ausgerechnet die der Standardroute faellt
    beim Ziehen des Kabels weg. Der Name zeigte dann auf die tote Adresse,
    und wer ihm folgte, kam nirgends an - obwohl die Box lief.

    Ein mDNS-Eintrag darf mehrere Adressen tragen; die Gegenstelle probiert
    sie der Reihe nach durch. Die der Standardroute steht vorn, weil sie im
    Normalfall die schnellere ist.
    """
    liste: list[str] = []
    erste = eigene_adresse()
    if erste:
        liste.append(erste)
    try:
        from .pairing import adressen_vom_system
        for weitere in adressen_vom_system():
            if weitere not in liste:
                liste.append(weitere)
    except Exception:          # ohne "ip" bleibt es bei der einen
        pass
    return liste


class NameImNetz:
    """Kuendigt pluggytv.local an und haelt die Ankuendigung aktuell."""

    def __init__(self, port: int, name: str = HOSTNAME) -> None:
        self._port = port
        self._name = name
        self._zc = None
        self._info = None
        self._adresse = ""
        self._adressen: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # --- Aussenseite --------------------------------------------------------

    @property
    def adresse(self) -> str:
        return self._adresse

    @property
    def laeuft(self) -> bool:
        return self._zc is not None

    def hostname(self) -> str:
        return f"{self._name}.local"

    def start(self) -> tuple[bool, str]:
        """Ankuendigung starten. Gibt (Erfolg, Meldung) zurueck."""
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except ImportError:
            return False, "Paket zeroconf nicht installiert"

        liste = eigene_adressen()
        if not liste:
            return False, "Keine Netzwerkadresse gefunden"

        try:
            self._zc = Zeroconf()
            self._info = self._bauen(ServiceInfo, liste)
            self._zc.register_service(self._info)
        except Exception as exc:
            self._aufraeumen()
            return False, f"{type(exc).__name__}: {exc}"

        self._adressen = liste
        self._adresse = liste[0]
        self._thread = threading.Thread(target=self._nachschau, name="mdns",
                                        daemon=True)
        self._thread.start()
        log.info("Im Netz erreichbar als %s (%s)", self.hostname(),
                 ", ".join(liste))
        return True, ""

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self._aufraeumen()

    # --- Innenleben ---------------------------------------------------------

    def _bauen(self, ServiceInfo, liste: list[str]):
        """Die Ankuendigung zusammenstellen.

        `server` ist das Entscheidende: dort steht der Name, den andere
        Geraete aufloesen sollen. Der Dienstname davor ist nur das, was in
        Netzwerkuebersichten erscheint.
        """
        return ServiceInfo(
            "_http._tcp.local.",
            f"PluggyTV._http._tcp.local.",
            addresses=[socket.inet_aton(a) for a in liste],
            port=self._port,
            properties={"path": "/"},
            server=f"{self._name}.local.",
        )

    def _nachschau(self) -> None:
        """Adresse im Auge behalten und bei Wechsel neu ankuendigen."""
        from zeroconf import ServiceInfo

        while not self._stop.wait(NACHSCHAU_SEKUNDEN):
            jetzt = eigene_adressen()
            if not jetzt or jetzt == self._adressen:
                continue
            log.info("Adressen gewechselt: %s -> %s, kuendige neu an",
                     ", ".join(self._adressen) or "keine", ", ".join(jetzt))
            try:
                if self._info is not None:
                    self._zc.unregister_service(self._info)
                self._info = self._bauen(ServiceInfo, jetzt)
                self._zc.register_service(self._info)
                self._adressen = jetzt
                self._adresse = jetzt[0]
            except Exception as exc:
                log.warning("Neue Ankuendigung fehlgeschlagen: %s", exc)

    def _aufraeumen(self) -> None:
        try:
            if self._zc is not None and self._info is not None:
                self._zc.unregister_service(self._info)
        except Exception:
            pass
        try:
            if self._zc is not None:
                self._zc.close()
        except Exception:
            pass
        self._zc = None
        self._info = None
