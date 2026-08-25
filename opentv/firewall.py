"""Nachsehen, ob das Handy ueberhaupt durchkommen kann.

Der haeufigste Fehler beim ersten Verbinden sieht aus wie ein Fehler von
OpenTV, ist aber keiner: auf dem Fernseher laeuft alles, und das Handy
bekommt nichts. Drei Ursachen kommen dafuer in Frage, und nur eine davon
laesst sich von hier aus pruefen:

  1. Das Handy haengt am Mobilfunk statt am WLAN. Von hier nicht erkennbar.
  2. Der Router trennt seine Geraete voneinander ("Geraeteisolation",
     ueblich bei Gastzugaengen). Von hier nicht erkennbar.
  3. Die Firewall laesst eingehende Verbindungen nicht durch. Das hier.

Gemessen: die Abfrage dauert rund acht Sekunden. Sie gehoert deshalb in
einen Hintergrundfaden beim Start und nicht in den Weg einer Anfrage.

Auf allem ausser Windows wird nicht geraten, sondern nichts behauptet -
dort meldet der Bericht schlicht "nicht geprueft".
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading

log = logging.getLogger(__name__)

# Fragt in einem Rutsch: an welchem Netz haengen wir, welche Regeln gelten
# fuer dieses Programm, und welche fuer diesen Port. Einzeln waere es
# dreimal der Aufwand, eine PowerShell zu starten.
#
# Die Werte werden in den Text eingesetzt, nicht als Argumente uebergeben:
# bei "powershell -Command" bleibt $args leer, und die Abfrage lief dann ins
# Nichts - sie meldete "keine Regel gefunden", obwohl eine da war. Ein
# stiller Fehlalarm ist schlimmer als gar keine Pruefung.
_SKRIPT = r"""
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

#: Letzter Befund, damit Anfragen nicht acht Sekunden warten muessen.
_bericht: dict = {"geprueft": False, "grund": "noch nicht nachgesehen"}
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
    if neu.get("geprueft") and not neu.get("offen"):
        log.warning("Firewall: keine Regel gefunden, die %s durchlaesst - "
                    "das Handy koennte draussen bleiben", neu.get("was", ""))


def _passt(profil: str, kategorie: str) -> bool:
    """Gilt eine Regel mit diesem Profil im aktuellen Netz?

    "Any" gilt immer; sonst muss die Einstufung des Netzes in der
    Profilliste vorkommen. Windows nennt ein Firmennetz "DomainAuthenticated",
    das Firewall-Profil heisst aber "Domain".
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


def pruefen(port: int) -> dict:
    """Nachsehen - dauert auf Windows rund acht Sekunden."""
    befehl_hilfe = (f'New-NetFirewallRule -DisplayName "OpenTV" -Direction Inbound '
                    f'-Action Allow -Protocol TCP -LocalPort {port} -Profile Any')

    if not sys.platform.startswith("win"):
        return {"geprueft": False, "grund": "nur unter Windows pruefbar",
                "befehl": ""}

    try:
        # Zwei Programme, nicht eines: in einer virtuellen Umgebung ist
        # python.exe nur ein Starter, der den eigentlichen Interpreter als
        # Kindprozess aufruft - und dieser haelt spaeter den Netzwerkanschluss.
        # Eine Regel kann an beiden haengen.
        eigen = sys.executable
        basis = getattr(sys, "_base_executable", "") or eigen
        skript = _SKRIPT.replace("{exe}", eigen.replace("'", "''"))
        skript = skript.replace("{exe2}", basis.replace("'", "''"))
        skript = skript.replace("{port}", str(int(port)))
        lauf = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
             "Bypass", "-Command", skript],
            capture_output=True, text=True, timeout=60,
            # Ohne das kippt die Ausgabe: die Konsole steht auf cp1252, und
            # Regelnamen enthalten Umlaute.
            encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        daten = json.loads(lauf.stdout.strip() or "{}")
    except Exception as exc:      # noqa: BLE001 - ein Bericht darf nie stoeren
        log.debug("Firewall nicht pruefbar", exc_info=True)
        return {"geprueft": False, "grund": f"nicht abfragbar ({type(exc).__name__})",
                "befehl": befehl_hilfe}

    kategorie = daten.get("kategorie") or ""

    hafenregeln = []
    for eintrag in _liste(daten.get("hafen")):
        name, _, profil = eintrag.partition("|")
        if _passt(profil, kategorie):
            hafenregeln.append(f"{name} ({profil})")

    programmregeln = [p for p in _liste(daten.get("programm")) if _passt(p, kategorie)]

    if hafenregeln:
        was = f"Port {port}: {hafenregeln[0]}"
    elif programmregeln:
        # Traegt nur, solange dieses Programm lauscht. Aus einer .exe heraus
        # ist es ein anderes - dann faellt der Weg weg, ohne dass sich
        # sonst etwas geaendert haette.
        was = (f"Programmregel ({programmregeln[0]}) - gilt nur fuer Python, "
               "nicht fuer eine spaetere .exe")
    else:
        was = ""

    return {
        "geprueft": True,
        "netz": daten.get("netz") or "",
        "kategorie": kategorie,
        "offen": bool(hafenregeln or programmregeln),
        "portregel": bool(hafenregeln),
        "was": was,
        "befehl": befehl_hilfe,
    }


def _liste(wert) -> list[str]:
    """PowerShell macht aus einer einelementigen Liste manchmal einen Text."""
    if not wert:
        return []
    if isinstance(wert, str):
        return [wert]
    return [str(x) for x in wert]


def _kurz(pfad: str) -> str:
    teile = pfad.replace("\\", "/").split("/")
    return "/".join(teile[-2:]) if len(teile) > 1 else pfad
