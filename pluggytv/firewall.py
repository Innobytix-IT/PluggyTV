"""Nachsehen, ob das Handy ueberhaupt durchkommen kann.

Der haeufigste Fehler beim ersten Verbinden sieht aus wie ein Fehler von
PluggyTV, ist aber keiner: auf dem Fernseher laeuft alles, und das Handy
bekommt nichts. Drei Ursachen kommen dafuer in Frage, und nur eine davon
laesst sich vom Geraet selbst aus pruefen:

  1. Das Handy haengt am Mobilfunk statt am WLAN. Von hier nicht erkennbar.
  2. Das Netz trennt seine Geraete voneinander ("Geraeteisolation",
     ueblich bei Gastzugaengen). Von hier nicht erkennbar.
  3. Der Paketfilter laesst eingehende Verbindungen nicht durch. Das hier.

Jede Plattform hat ihren eigenen Weg, und keiner davon braucht Rechte, die
PluggyTV nicht ohnehin hat - gefragt wird nur, nie geaendert:

  Windows   Regeln fuer Port und Programm, fuer das Profil des aktuellen
            Netzes. Rund acht Sekunden, deshalb im Hintergrund.
  Linux     Laeuft ueberhaupt ein Paketfilterdienst? Auf einem Raspberry Pi
            im Auslieferungszustand nicht - dann ist die Frage beantwortet,
            ohne dass jemand sudo braucht.
  macOS     Zustand der Anwendungsfirewall. Ist sie aus, ist die Frage
            ebenfalls beantwortet.

Wo keine Antwort moeglich ist, wird nichts behauptet: der Bericht meldet
dann "unbekannt" und nennt den Befehl, mit dem man selbst nachsieht. Ein
stiller Fehlalarm waere schlimmer als keine Pruefung - er schickt die
Fehlersuche in die falsche Richtung.

Zur Aufteilung der Texte: `was` ist der Satz fuer den Fernseher und kommt
ohne Fachbegriffe und ohne Eigennamen aus. Wie eine gefundene Regel heisst,
steht in `regel` und gehoert in die Diagnose - auf einem fremden Rechner
kann dort alles Moegliche stehen, und ein unbekannter Name auf dem
Bildschirm verwirrt mehr, als er hilft.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading

log = logging.getLogger(__name__)

#: Wie es um den Weg von aussen steht.
FREI = "frei"            # nichts blockiert, oder eine passende Portregel
ENG = "eng"              # es traegt, aber nur fuer genau dieses Programm
ZU = "zu"                # keine Regel gefunden
UNBEKANNT = "unbekannt"  # von hier aus nicht feststellbar

_bericht: dict = {"geprueft": False, "stufe": UNBEKANNT,
                  "was": "noch nicht nachgesehen", "rat": "", "regel": "",
                  "netz": "", "kategorie": ""}
_sperre = threading.Lock()


def bericht() -> dict:
    with _sperre:
        return dict(_bericht)


def im_hintergrund(port: int) -> None:
    """Einmal beim Start nachsehen, ohne den Start aufzuhalten."""
    threading.Thread(target=lambda: _merken(pruefen(port)),
                     name="firewall", daemon=True).start()


def _merken(neu: dict) -> None:
    global _bericht
    with _sperre:
        _bericht = neu
    if neu.get("stufe") == ZU:
        log.warning("Firewall: %s - das Handy koennte draussen bleiben",
                    neu.get("was", ""))


def pruefen(port: int) -> dict:
    """Nachsehen. Unter Windows dauert das rund acht Sekunden."""
    try:
        if sys.platform.startswith("win"):
            return _windows(port)
        if sys.platform == "darwin":
            return _macos(port)
        if sys.platform.startswith("linux"):
            return _linux(port)
    except Exception as exc:      # noqa: BLE001 - ein Bericht darf nie stoeren
        log.debug("Firewall nicht pruefbar", exc_info=True)
        return _leer(f"nicht abfragbar ({type(exc).__name__})")

    return _leer(f"auf {sys.platform} nicht geprueft")


def _leer(grund: str, rat: str = "") -> dict:
    return {"geprueft": False, "stufe": UNBEKANNT, "was": grund, "rat": rat,
            "regel": "", "netz": "", "kategorie": ""}


def _lauf(befehl: list[str], frist: float = 60.0):
    """Befehl ausfuehren; None, wenn es ihn gar nicht gibt.

    Die Ausgabe wird ausdruecklich als UTF-8 gelesen. Ohne das kippt sie
    unter Windows an der ersten Regel mit Umlaut: die Konsole steht dort auf
    cp1252.
    """
    try:
        lauf = subprocess.run(befehl, capture_output=True, text=True,
                              timeout=frist, encoding="utf-8", errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return lauf.returncode, (lauf.stdout or "")


# --- Windows ----------------------------------------------------------------

# Fragt in einem Rutsch: an welchem Netz haengen wir, welche Regeln gelten
# fuer dieses Programm, und welche fuer diesen Port. Einzeln waere es
# dreimal der Aufwand, eine PowerShell zu starten.
#
# Die Werte werden in den Text eingesetzt, nicht als Argumente uebergeben:
# bei "powershell -Command" bleibt $args leer, und die Abfrage lief damit
# ins Nichts - sie meldete "keine Regel gefunden", obwohl eine da war.
_PS = r"""
$exe  = '{exe}'
$exe2 = '{exe2}'
$port = {port}
$netz = Get-NetConnectionProfile -ErrorAction SilentlyContinue | Select-Object -First 1

$erlaubt = { param($r) $r.Enabled -eq 'True' -and $r.Action -eq 'Allow' -and $r.Direction -eq 'Inbound' }

$programm = @(Get-NetFirewallApplicationFilter -ErrorAction SilentlyContinue |
  Where-Object { $_.Program -ieq $exe -or $_.Program -ieq $exe2 } |
  ForEach-Object { $_ | Get-NetFirewallRule } |
  Where-Object { & $erlaubt $_ } | ForEach-Object { "$($_.Profile)" })

$hafen = @(Get-NetFirewallPortFilter -ErrorAction SilentlyContinue |
  Where-Object { $_.Protocol -eq 'TCP' -and $_.LocalPort -contains "$port" } |
  ForEach-Object { $_ | Get-NetFirewallRule } |
  Where-Object { & $erlaubt $_ } |
  ForEach-Object { "$($_.DisplayName)|$($_.Profile)" })

[pscustomobject]@{
  netz      = if ($netz) { "$($netz.Name)" } else { '' }
  kategorie = if ($netz) { "$($netz.NetworkCategory)" } else { '' }
  programm  = $programm
  hafen     = $hafen
} | ConvertTo-Json -Compress
"""


def _windows(port: int) -> dict:
    rat = ('New-NetFirewallRule -DisplayName "PluggyTV" -Direction Inbound '
           f'-Action Allow -Protocol TCP -LocalPort {port} -Profile Any')

    # Zwei Programme, nicht eines: in einer virtuellen Umgebung ist
    # python.exe nur ein Starter, der den eigentlichen Interpreter als
    # Kindprozess aufruft - und dieser haelt spaeter den Netzwerkanschluss.
    eigen = sys.executable
    basis = getattr(sys, "_base_executable", "") or eigen
    skript = (_PS.replace("{exe}", eigen.replace("'", "''"))
                 .replace("{exe2}", basis.replace("'", "''"))
                 .replace("{port}", str(int(port))))

    ergebnis = _lauf(["powershell", "-NoProfile", "-NonInteractive",
                      "-ExecutionPolicy", "Bypass", "-Command", skript])
    if ergebnis is None:
        return _leer("PowerShell nicht erreichbar", rat)
    daten = json.loads((ergebnis[1] or "").strip() or "{}")

    kategorie = daten.get("kategorie") or ""
    hafen = [e for e in _liste(daten.get("hafen"))
             if _passt(e.partition("|")[2], kategorie)]
    programm = [p for p in _liste(daten.get("programm")) if _passt(p, kategorie)]

    gemeinsam = {"geprueft": True, "rat": rat, "regel": "",
                 "netz": daten.get("netz") or "", "kategorie": kategorie}

    if hafen:
        name, _, profil = hafen[0].partition("|")
        return {**gemeinsam, "stufe": FREI,
                "was": f"Port {port} ist freigegeben",
                "regel": f"{name} ({profil})"}
    if programm:
        # Traegt nur, solange dieses Programm lauscht. Aus einer .exe heraus
        # ist es ein anderes - dann faellt der Weg weg, ohne dass sich sonst
        # etwas geaendert haette.
        return {**gemeinsam, "stufe": ENG,
                "was": (f"Port {port} ist nicht freigegeben; herein kommt nur "
                        f"dieses eine Programm"),
                "regel": f"Programmregel ({programm[0]})"}
    return {**gemeinsam, "stufe": ZU,
            "was": f"keine Regel gefunden, die Port {port} durchlaesst"}


def _passt(profil: str, kategorie: str) -> bool:
    """Gilt eine Regel mit diesem Profil im aktuellen Netz?

    "Any" gilt immer; sonst muss die Einstufung des Netzes in der
    Profilliste vorkommen. Windows nennt ein Firmennetz
    "DomainAuthenticated", das Firewall-Profil heisst aber "Domain".
    """
    if not profil:
        return False
    offen = profil.lower()
    if "any" in offen:
        return True
    art = (kategorie or "").lower()
    if art.startswith("domain"):
        art = "domain"
    return bool(art) and art in offen


# --- Linux ------------------------------------------------------------------

#: Dienste, die unter Linux ueblicherweise eingehende Verbindungen filtern.
_LINUX_DIENSTE = ("ufw", "firewalld", "nftables", "iptables")

#: Wie man bei laufendem Dienst nachsieht - und wie man freigibt.
_LINUX_BEFEHLE = {
    "ufw": ("sudo ufw status", "sudo ufw allow {port}/tcp"),
    "firewalld": ("sudo firewall-cmd --list-ports",
                  "sudo firewall-cmd --add-port={port}/tcp --permanent"),
    "nftables": ("sudo nft list ruleset", ""),
    "iptables": ("sudo iptables -L INPUT -n", ""),
}


def _linux(port: int) -> dict:
    aktiv: list[str] = []
    erreichbar = False
    for dienst in _LINUX_DIENSTE:
        ergebnis = _lauf(["systemctl", "is-active", dienst], frist=5.0)
        if ergebnis is None:
            break                     # kein systemctl - hier ist Schluss
        erreichbar = True
        if ergebnis[1].strip() == "active":
            aktiv.append(dienst)

    if not erreichbar:
        return _leer("ohne systemctl von hier aus nicht feststellbar",
                     f"sudo ufw allow {port}/tcp")

    if not aktiv:
        # Der Auslieferungszustand von Raspberry Pi OS und der meisten
        # Arbeitsplatzsysteme. Damit ist die Frage beantwortet, ohne dass
        # jemand sudo braucht.
        return {"geprueft": True, "stufe": FREI, "rat": "", "regel": "",
                "netz": "", "kategorie": "",
                "was": "kein Paketfilter aktiv, eingehende Verbindungen sind frei"}

    # Laeuft einer, waeren fuer die Regeln selbst Rechte noetig, die PluggyTV
    # nicht hat und auch nicht haben soll. Also ehrlich bleiben.
    name = aktiv[0]
    nachsehen, freigeben = _LINUX_BEFEHLE.get(name, (f"sudo {name} -L", ""))
    return {"geprueft": True, "stufe": UNBEKANNT, "regel": name,
            "netz": "", "kategorie": "",
            "was": (f"ein Paketfilter laeuft; ob Port {port} offen ist, sagt "
                    f"nur ein Blick mit Administratorrechten"),
            "rat": (freigeben or nachsehen).format(port=port)}


# --- macOS ------------------------------------------------------------------

_SOCKETFILTERFW = "/usr/libexec/ApplicationFirewall/socketfilterfw"


def _macos(port: int) -> dict:
    rat = ("Systemeinstellungen > Netzwerk > Firewall > Optionen: "
           "eingehende Verbindungen fuer Python erlauben")

    ergebnis = _lauf([_SOCKETFILTERFW, "--getglobalstate"], frist=10.0)
    if ergebnis is None:
        return _leer("Anwendungsfirewall nicht abfragbar", rat)

    text = ergebnis[1].lower()
    if "disabled" in text or "deaktiviert" in text:
        return {"geprueft": True, "stufe": FREI, "rat": "", "regel": "",
                "netz": "", "kategorie": "",
                "was": "die Firewall ist ausgeschaltet, "
                       "eingehende Verbindungen sind frei"}
    if "enabled" in text or "aktiviert" in text:
        # macOS fragt beim ersten Lauschen nach. Wurde damals "Ablehnen"
        # geklickt, bleibt es dabei - und niemand erinnert sich daran.
        return {"geprueft": True, "stufe": UNBEKANNT, "regel": "",
                "netz": "", "kategorie": "",
                "was": ("die Firewall ist eingeschaltet - beim ersten Start "
                        "fragt macOS, ob Verbindungen angenommen werden duerfen"),
                "rat": rat}
    return _leer("Zustand der Firewall unklar", rat)


def _liste(wert) -> list[str]:
    """PowerShell macht aus einer einelementigen Liste manchmal einen Text."""
    if not wert:
        return []
    if isinstance(wert, str):
        return [wert]
    return [str(x) for x in wert]
