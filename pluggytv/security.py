"""Zugriffsschutz.

Das Vorgaengerprojekt hatte keinen. Wer im selben WLAN war, konnte den
Bildschirm mitlesen und Maus und Tastatur uebernehmen - ohne jede Huerde.
Zwei Dinge machten das besonders unangenehm:

* Alle Befehle liefen ueber GET. Eine beliebige Webseite, die man am Handy
  offen hatte, konnte per ``<img src="http://192.168.1.50:5000/cmd?k=win">``
  Tasten auf dem Surface druecken. Der Browser laedt das Bild einfach,
  Antwort egal. Der Anwender merkt nichts davon.
* Auch der Bildschirminhalt selbst war voellig offen abrufbar.

Dagegen stehen hier vier Schichten:

1. **PIN.** Beim ersten Start zufaellig erzeugt und in der Konsole angezeigt.
2. **Sitzungsschluessel** in einem Cookie mit HttpOnly und SameSite=Strict.
   SameSite=Strict sorgt dafuer, dass der Browser das Cookie bei Anfragen von
   fremden Seiten gar nicht erst mitschickt - genau der Angriff von oben.
3. **Alle wirksamen Befehle nur ueber POST beziehungsweise WebSocket.** Ein
   img-Tag kann kein POST ausloesen.
4. **Herkunftspruefung.** Anfragen, deren Origin- oder Referer-Kopf auf eine
   fremde Seite zeigt, werden abgewiesen.

Dazu eine Bremse gegen das Durchprobieren der PIN.
"""

from __future__ import annotations

import functools
import hmac
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

import flask

from .config import SecurityConfig

log = logging.getLogger(__name__)

#: Name des Sitzungscookies.
COOKIE_NAME = "pluggytv_session"

#: Wie lange ein bekanntes Geraet bekannt bleibt: zehn Jahre.
#:
#: Also praktisch fuer immer. Eine Zahl statt "nie" zu nehmen kostet nichts
#: und haelt die Rechnung ueberall gleich - ein Datum laesst sich anzeigen,
#: vergleichen und abloesen, ein "nie" muesste ueberall gesondert behandelt
#: werden. Wer ein Geraet loswerden will, meldet es ab; darauf zu warten,
#: dass eine Anmeldung von selbst verfaellt, ist ohnehin keine Sicherheit.
DAUERHAFT = 10 * 365 * 24 * 3600


@dataclass
class Session:
    """Eine angemeldete Sitzung."""

    token: str
    created: float
    expires: float
    address: str
    label: str = ""        # Kurzbeschreibung des Geraets fuer die Anzeige

    @property
    def alive(self) -> bool:
        return time.time() < self.expires


class SecurityManager:
    """Verwaltet PIN, Sitzungen und die Bremse gegen Rateversuche."""

    def __init__(self, config: SecurityConfig,
                 speicher: "Path | None" = None) -> None:
        self._cfg = config
        self._sessions: dict[str, Session] = {}
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self._datei = speicher
        self._laden()

    # --- Bekannte Geraete ueber Neustarts hinweg -----------------------------

    def _laden(self) -> None:
        """Bekannte Geraete von der Platte holen.

        Ohne das faengt der Server bei jedem Start mit leeren Haenden an, und
        jedes Handy muss die PIN neu eingeben - auch das, welches gestern
        schon gekoppelt war. Genau dafuer wurde gekoppelt.
        """
        if self._datei is None or not self._datei.exists():
            return
        try:
            roh = json.loads(self._datei.read_text(encoding="utf-8"))
        except (OSError, ValueError) as fehler:
            # Lieber ohne bekannte Geraete weiterlaufen als gar nicht starten.
            # Die Datei wird beim naechsten Anmelden neu geschrieben.
            log.warning("Geraeteliste unlesbar (%s) - sie wird neu angelegt",
                        fehler)
            return

        jetzt = time.time()
        for eintrag in roh if isinstance(roh, list) else []:
            if not isinstance(eintrag, dict):
                continue
            try:
                sitzung = Session(**eintrag)
            except TypeError:
                continue
            if sitzung.expires > jetzt:
                self._sessions[sitzung.token] = sitzung
        if self._sessions:
            log.info("%d bekannte Geraet(e) aus %s gelesen",
                     len(self._sessions), self._datei.name)

    def _sichern(self) -> None:
        """Bekannte Geraete wegschreiben. Der Aufrufer haelt die Sperre.

        Ueber eine Nebendatei, die erst am Ende an die Stelle der alten tritt:
        wer mitten im Schreiben abgeschaltet wird, hat sonst eine halbe Datei
        und beim naechsten Start kein einziges bekanntes Geraet mehr.
        """
        if self._datei is None:
            return
        try:
            self._datei.parent.mkdir(parents=True, exist_ok=True)
            vorlaeufig = self._datei.with_name(self._datei.name + ".neu")
            vorlaeufig.write_text(
                json.dumps([asdict(s) for s in self._sessions.values()],
                           ensure_ascii=False, indent=2),
                encoding="utf-8")
            vorlaeufig.replace(self._datei)
            if os.name == "posix":
                # Darin stehen Dauerschluessel - die gehen nur den Anwender an.
                os.chmod(self._datei, 0o600)
        except OSError as fehler:
            log.warning("Geraeteliste liess sich nicht schreiben: %s", fehler)

    # --- Anmeldung -----------------------------------------------------------

    def check_pin(self, pin: str, address: str) -> Session | None:
        """PIN pruefen und bei Erfolg eine Sitzung anlegen.

        Gibt None zurueck, wenn die PIN falsch ist oder die Adresse gerade
        gesperrt ist.
        """
        if self.is_locked(address):
            log.warning("Anmeldeversuch von gesperrter Adresse %s", address)
            return None

        # compare_digest statt "==": ein normaler Vergleich bricht beim ersten
        # abweichenden Zeichen ab und verraet ueber die Antwortzeit, wie viele
        # Stellen stimmen. Bei sechs Ziffern im LAN ist das theoretisch, aber
        # es kostet nichts, es richtig zu machen.
        if not hmac.compare_digest(str(pin), self._cfg.pin):
            self._record_failure(address)
            remaining = self.attempts_left(address)
            log.warning("Falsche PIN von %s - noch %d Versuche", address, remaining)
            return None

        self._clear_failures(address)
        return self._create_session(address)

    def _create_session(self, address: str) -> Session:
        now = time.time()
        dauer = (DAUERHAFT if self._cfg.remember_devices
                 else self._cfg.session_hours * 3600)
        session = Session(
            token=secrets.token_urlsafe(32),
            created=now,
            expires=now + dauer,
            address=address,
        )
        with self._lock:
            self._sessions[session.token] = session
            self._prune()
            self._sichern()
        log.info("Neue Sitzung fuer %s, gueltig bis %s", address,
                 time.strftime("%d.%m.%Y %H:%M", time.localtime(session.expires)))
        return session

    def get_session(self, token: str | None) -> Session | None:
        """Sitzung zu einem Schluessel holen, sofern sie noch gilt."""
        if not token:
            return None
        with self._lock:
            session = self._sessions.get(token)
            if session is None:
                return None
            if not session.alive:
                del self._sessions[token]
                return None
            return session

    def revoke(self, token: str | None) -> None:
        """Abmelden."""
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)
            self._sichern()

    def revoke_all(self) -> int:
        """Alle Sitzungen beenden - etwa nachdem die PIN geaendert wurde."""
        with self._lock:
            count = len(self._sessions)
            self._sessions.clear()
            self._sichern()
        return count

    def active_sessions(self) -> list[Session]:
        with self._lock:
            self._prune()
            return list(self._sessions.values())

    def _prune(self) -> None:
        """Abgelaufene Sitzungen entfernen. Aufrufer haelt die Sperre."""
        dead = [t for t, s in self._sessions.items() if not s.alive]
        for token in dead:
            del self._sessions[token]

    # --- Bremse gegen Durchprobieren -----------------------------------------

    def _record_failure(self, address: str) -> None:
        now = time.time()
        with self._lock:
            attempts = self._failures.setdefault(address, [])
            attempts.append(now)
            # Nur Versuche innerhalb des Sperrfensters zaehlen.
            cutoff = now - self._cfg.lockout_seconds
            self._failures[address] = [t for t in attempts if t > cutoff]

    def _clear_failures(self, address: str) -> None:
        with self._lock:
            self._failures.pop(address, None)

    def is_locked(self, address: str) -> bool:
        """True, wenn diese Adresse gerade keine PIN mehr probieren darf."""
        now = time.time()
        with self._lock:
            attempts = self._failures.get(address, [])
            cutoff = now - self._cfg.lockout_seconds
            recent = [t for t in attempts if t > cutoff]
            self._failures[address] = recent
            return len(recent) >= self._cfg.max_failed_attempts

    def attempts_left(self, address: str) -> int:
        with self._lock:
            recent = self._failures.get(address, [])
        return max(0, self._cfg.max_failed_attempts - len(recent))

    def lock_expires_in(self, address: str) -> int:
        """Restliche Sperrzeit in Sekunden."""
        with self._lock:
            attempts = self._failures.get(address, [])
        if not attempts:
            return 0
        return max(0, int(attempts[-1] + self._cfg.lockout_seconds - time.time()))

    # --- PIN aendern ---------------------------------------------------------

    def set_pin(self, pin: str) -> None:
        self._cfg.pin = str(pin)

    # --- Zugriff vom Geraet selbst -------------------------------------------

    #: Adressen, die als "dieser Rechner" gelten.
    LOCAL_ADDRESSES = frozenset({"127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"})

    def is_local(self, address: str) -> bool:
        """Kommt die Anfrage vom Rechner selbst?"""
        return address in self.LOCAL_ADDRESSES or address.startswith("127.")

    def allow_without_pin(self, address: str) -> bool:
        """Darf diese Anfrage ohne Anmeldung durch?

        Nur vom Geraet selbst, und nur wenn kein Reverse Proxy im Spiel ist.
        Diese zweite Bedingung ist wichtig: hinter einem Proxy ist die
        Absenderadresse immer die des Proxys - also 127.0.0.1 -, und die
        Ausnahme wuerde damit fuer jeden aus dem Internet gelten.
        """
        if not self._cfg.trust_local or self._cfg.trust_proxy:
            return False
        return self.is_local(address)


# --- Hilfen fuer Flask ------------------------------------------------------

def client_address(config: SecurityConfig) -> str:
    """Absenderadresse ermitteln.

    X-Forwarded-For wird nur ausgewertet, wenn das ausdruecklich eingeschaltet
    ist. Sonst koennte sich jeder Anrufer durch einen selbst gesetzten Kopf
    eine fremde Adresse geben und damit die Sperre umgehen.
    """
    if config.trust_proxy:
        forwarded = flask.request.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return flask.request.remote_addr or "unbekannt"


def same_origin(allowed_hosts: set[str] | None = None) -> bool:
    """Pruefen, ob die Anfrage von der eigenen Seite kommt.

    Fehlt der Origin-Kopf ganz, ist das in Ordnung: Browser setzen ihn bei
    einfachen Navigationen nicht, und genau die sollen funktionieren. Ist er
    aber gesetzt und zeigt woanders hin, wird abgelehnt.
    """
    origin = flask.request.headers.get("Origin")
    if not origin:
        # Kein Origin: notfalls den Referer heranziehen.
        referer = flask.request.headers.get("Referer")
        if not referer:
            return True
        origin = referer

    try:
        host = urlparse(origin).netloc.lower()
    except ValueError:
        return False
    if not host:
        return False

    own = (flask.request.host or "").lower()
    if host == own:
        return True
    if allowed_hosts and host in allowed_hosts:
        return True

    # Auch akzeptieren, wenn nur der Port abweicht und der Rechnername passt.
    return host.split(":")[0] == own.split(":")[0]


def require_session(view):
    """Dekorator: Route nur mit gueltiger Sitzung erreichbar.

    Erwartet, dass die App unter ``app.extensions["security"]`` einen
    SecurityManager bereitstellt.
    """

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        manager: SecurityManager = flask.current_app.extensions["security"]
        token = flask.request.cookies.get(COOKIE_NAME)
        session = manager.get_session(token)

        # Vom Geraet selbst ohne Anmeldung durchlassen. Sonst begruesst das
        # Surface an der Wand seinen Anwender nach dem Hochfahren mit einer
        # PIN-Maske auf dem Fernseher.
        if session is None:
            address = flask.request.remote_addr or ""
            if manager.allow_without_pin(address):
                flask.g.session = Session(token="lokal", created=time.time(),
                                          expires=time.time() + 3600,
                                          address=address, label="lokal")
                return view(*args, **kwargs)

        if session is None:
            # Bei Datenabrufen einen sauberen Fehlercode liefern, sonst bekaeme
            # der JavaScript-Teil eine HTML-Seite und meldete nur "kaputt".
            # Bei Seitenaufrufen zur Anmeldung weiterleiten.
            #
            # Entscheidend ist der Pfad, nicht der Accept-Kopf: den setzen
            # zwar alle Browser, aber nicht jeder andere Aufrufer, und dann
            # bekaeme jemand mitten im Bedienen eine rohe 401 statt der
            # Anmeldemaske.
            if flask.request.path.startswith("/api/"):
                return flask.jsonify(error="nicht angemeldet"), 401
            return flask.redirect(flask.url_for("login", next=flask.request.path))

        flask.g.session = session
        return view(*args, **kwargs)

    return wrapper


def require_origin(view):
    """Dekorator: Anfragen von fremden Seiten abweisen."""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        if not same_origin():
            log.warning("Anfrage von fremder Herkunft abgewiesen: Origin=%r Pfad=%s",
                        flask.request.headers.get("Origin"), flask.request.path)
            return flask.jsonify(error="fremde Herkunft"), 403
        return view(*args, **kwargs)

    return wrapper
