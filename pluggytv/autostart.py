"""Automatischer Start beim Hochfahren einrichten.

Auf dem Surface an der Wand lief die alte Fassung ueber die Aufgabenplanung -
das soll so bleiben, nur eingerichtet per Befehl statt von Hand geklickt:

    python -m pluggytv autostart install
    python -m pluggytv autostart status
    python -m pluggytv autostart uninstall

Je Plattform:

Windows
    Eintrag in der Aufgabenplanung, ausgeloest bei der Anmeldung. Bewusst
    nicht der Autostart-Ordner: ein Eintrag dort oeffnet ein Konsolenfenster,
    und genau das will man auf einem Geraet, das neben dem Fernseher haengt,
    nicht sehen.

Linux
    Nutzerdienst unter systemd (``systemctl --user``). Kein Systemdienst, weil
    das Programm die grafische Sitzung des angemeldeten Nutzers braucht.

macOS
    LaunchAgent im Heimatverzeichnis, aus demselben Grund kein LaunchDaemon.

Zusaetzlich sucht ``status`` nach Ueberbleibseln des Vorgaengerprojekts. Laufen
beide Fassungen gleichzeitig, streiten sie sich um den Port, und die neue
startet gar nicht erst.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

#: Name des Eintrags. Bewusst anders als alles, was das Vorgaengerprojekt
#: angelegt haben koennte, damit nichts versehentlich ueberschrieben wird.
TASK_NAME = "PluggyTV"

#: Namen aus frueheren Fassungen.
#:
#: Auf dem Surface an der Wand laeuft der Autostart seit Monaten unter dem
#: alten Namen. Wuerde nur noch der neue gesucht, liesse sich die alte
#: Aufgabe nie mehr entfernen - sie startete weiter ein Programm, das es so
#: nicht mehr gibt, und niemand faende den Grund.
ALTE_TASK_NAMEN = ("ZuseRemote",)

#: Danach wird bei der Suche nach alten Eintraegen Ausschau gehalten.
LEGACY_HINTS = (
    "SurfaceFernbedienung", "SurfaceRemote", "surface_remote",
    "Toggle_Surface", "Floating_Button", "Monitor_Toggle",
    "Monitor_Watcher", "Click_Watcher", "TV Modus",
)


@dataclass
class Result:
    """Ergebnis einer Einrichtung."""

    ok: bool
    message: str
    detail: str = ""


def launch_command() -> list[str]:
    """Befehl ermitteln, mit dem sich PluggyTV starten laesst."""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve())]

    project = Path(__file__).resolve().parent.parent

    # Wenn eine virtuelle Umgebung daneben liegt, deren Python nehmen -
    # dort stecken die Abhaengigkeiten.
    if sys.platform == "win32":
        candidates = [project / ".venv" / "Scripts" / "pythonw.exe",
                      project / ".venv" / "Scripts" / "python.exe"]
    else:
        candidates = [project / ".venv" / "bin" / "python"]

    python = next((c for c in candidates if c.exists()), Path(sys.executable))
    return [str(python), "-m", "pluggytv"]


def working_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


# --- Windows ----------------------------------------------------------------

#: PowerShell-Skript, das die Aufgabe anlegt.
#:
#: Bewusst nicht ueber schtasks.exe: dessen /Create scheitert auf einem
#: gewoehnlichen Konto mit "Zugriff verweigert", selbst mit /RU auf den eigenen
#: Benutzer. Register-ScheduledTask mit einem interaktiven Prinzipal kommt
#: dagegen ohne Administratorrechte aus - auf dem Zielgeraet nachgemessen.
_WIN_REGISTER = r"""
$ErrorActionPreference = 'Stop'
$exe  = {exe}
$args = {args}
$dir  = {dir}

$action = New-ScheduledTaskAction -Execute $exe -Argument $args -WorkingDirectory $dir

# Bei der Anmeldung, mit etwas Vorlauf: startet der Dienst sofort, steht das
# Netz oft noch nicht und er findet keine brauchbare Adresse fuers LAN.
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$trigger.Delay = 'PT20S'

# Interaktiv und mit normalen Rechten - so kommt kein UAC-Dialog, und das
# Programm sieht den Desktop des angemeldeten Benutzers. Ohne das koennte es
# weder den Bildschirm aufnehmen noch den schwebenden Knopf anzeigen.
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
                -LogonType Interactive -RunLevel Limited

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName {name} -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force | Out-Null
'ANGELEGT'
"""


def _ps_quote(text: str) -> str:
    """Zeichenkette fuer PowerShell in einfache Anfuehrungszeichen setzen."""
    return "'" + str(text).replace("'", "''") + "'"


def _run_powershell(script: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _win_install(extra_args: list[str]) -> Result:
    command = launch_command() + extra_args
    exe, rest = command[0], command[1:]
    # Pfade mit Leerzeichen kommen hier sicher vor - schon der Projektordner
    # heisst "Projekt Surface Fernbedienung".
    argument = " ".join(f'"{part}"' if " " in part else part for part in rest)

    script = _WIN_REGISTER.format(
        exe=_ps_quote(exe),
        args=_ps_quote(argument or " "),
        dir=_ps_quote(working_directory()),
        name=_ps_quote(TASK_NAME),
    )

    try:
        done = _run_powershell(script)
    except (subprocess.SubprocessError, OSError) as exc:
        return Result(False, f"PowerShell nicht erreichbar: {exc}")

    if done.returncode == 0 and "ANGELEGT" in done.stdout:
        return Result(
            True,
            f"Aufgabe {TASK_NAME!r} angelegt - startet 20 Sekunden nach der Anmeldung",
            f"{exe} {argument}".strip(),
        )

    # Rueckfallebene: der Run-Schluessel in der Registry. Braucht garantiert
    # keine erhoehten Rechte, kann dafuer weder Verzoegerung noch Neustart
    # nach einem Fehler.
    fehler = (done.stderr or done.stdout).strip().splitlines()
    grund = fehler[0] if fehler else "unbekannt"
    log.warning("Aufgabenplanung nicht nutzbar (%s) - weiche auf den Run-Schluessel aus", grund)

    ok, detail = _win_install_runkey(exe, argument)
    if ok:
        return Result(True, "Autostart ueber den Registry-Run-Schluessel eingerichtet",
                      f"Aufgabenplanung war nicht moeglich ({grund}).\n    {detail}")
    return Result(False, "Autostart konnte nicht eingerichtet werden",
                  f"Aufgabenplanung: {grund}\n    Registry: {detail}")


def _win_install_runkey(exe: str, argument: str) -> tuple[bool, str]:
    wert = f'"{exe}" {argument}'.strip()
    script = (
        "New-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' "
        f"-Name {_ps_quote(TASK_NAME)} -Value {_ps_quote(wert)} "
        "-PropertyType String -Force | Out-Null; 'OK'"
    )
    try:
        done = _run_powershell(script, timeout=30)
        if done.returncode == 0:
            return True, wert
        return False, (done.stderr or done.stdout).strip()
    except (subprocess.SubprocessError, OSError) as exc:
        return False, str(exc)


def _win_uninstall() -> Result:
    """Beide moeglichen Eintraege entfernen - Aufgabe und Run-Schluessel.

    Auch unter frueheren Namen. Auf dem Surface an der Wand laeuft der
    Autostart noch als "ZuseRemote"; wuerde nur der aktuelle Name gesucht,
    bliebe die alte Aufgabe fuer immer stehen und startete bei jedem
    Hochfahren ein Programm, das unter diesem Pfad nicht mehr liegt. Den
    Grund dafuer wuerde man Monate spaeter nicht mehr finden.
    """
    entfernt: list[str] = []

    for name in (TASK_NAME,) + ALTE_TASK_NAMEN:
        script = (
            f"if (Get-ScheduledTask -TaskName {_ps_quote(name)} "
            "-ErrorAction SilentlyContinue) { "
            f"  Unregister-ScheduledTask -TaskName {_ps_quote(name)} -Confirm:$false; "
            "  'AUFGABE' }"
        )
        try:
            done = _run_powershell(script, timeout=30)
            if "AUFGABE" in done.stdout:
                entfernt.append(f"Aufgabenplanung ({name})")
        except (subprocess.SubprocessError, OSError):
            pass

        script = (
            "$p='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run'; "
            f"if (Get-ItemProperty -Path $p -Name {_ps_quote(name)} "
            "-ErrorAction SilentlyContinue) { "
            f"  Remove-ItemProperty -Path $p -Name {_ps_quote(name)} -Force; 'REGISTRY' }}"
        )
        try:
            done = _run_powershell(script, timeout=30)
            if "REGISTRY" in done.stdout:
                entfernt.append(f"Registry-Run-Schluessel ({name})")
        except (subprocess.SubprocessError, OSError):
            pass

    if entfernt:
        return Result(True, "Autostart entfernt (" + ", ".join(entfernt) + ")")
    return Result(False, "Kein Autostart gefunden")


def _win_status() -> Result:
    """Nachsehen, ob und wie der Autostart eingerichtet ist."""
    script = (
        f"$t = Get-ScheduledTask -TaskName {_ps_quote(TASK_NAME)} -ErrorAction SilentlyContinue; "
        "if ($t) { "
        f"  $i = Get-ScheduledTaskInfo -TaskName {_ps_quote(TASK_NAME)}; "
        "  $a = $t.Actions[0]; "
        "  'AUFGABE|{0}|{1} {2}|{3}|{4}' -f $t.State, $a.Execute, $a.Arguments, "
        "     $i.LastRunTime, $i.LastTaskResult "
        "} "
        "$p='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run'; "
        f"$r = Get-ItemProperty -Path $p -Name {_ps_quote(TASK_NAME)} -ErrorAction SilentlyContinue; "
        f"if ($r) {{ 'REGISTRY|' + $r.{TASK_NAME} }}"
    )
    try:
        done = _run_powershell(script, timeout=30)
    except (subprocess.SubprocessError, OSError) as exc:
        return Result(False, f"PowerShell nicht erreichbar: {exc}")

    zeilen = [z.strip() for z in done.stdout.splitlines() if z.strip()]
    if not zeilen:
        return Result(False, "Kein Autostart eingerichtet")

    details = []
    for zeile in zeilen:
        teile = zeile.split("|")
        if teile[0] == "AUFGABE" and len(teile) >= 5:
            details.append(f"Aufgabenplanung: Zustand {teile[1]}")
            details.append(f"Befehl:          {teile[2].strip()}")
            details.append(f"Zuletzt:         {teile[3]} (Ergebnis {teile[4]})")
        elif teile[0] == "REGISTRY":
            details.append(f"Registry-Run:    {teile[1]}")

    return Result(True, "Autostart ist eingerichtet", "\n    ".join(details))


def _win_find_legacy() -> list[str]:
    """Nach Autostart-Eintraegen des Vorgaengerprojekts suchen."""
    gefunden: list[str] = []

    # 1. Aufgabenplanung
    script = (
        "Get-ScheduledTask | ForEach-Object { "
        "  $a = ($_.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments }) -join ' '; "
        "  '{0}|{1}' -f $_.TaskName, $a }"
    )
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                              capture_output=True, text=True, timeout=45)
        for zeile in done.stdout.splitlines():
            if "|" not in zeile:
                continue
            name, aktion = zeile.split("|", 1)
            if name.strip() == TASK_NAME:
                continue
            text = zeile
            if any(hinweis.lower() in text.lower() for hinweis in LEGACY_HINTS):
                gefunden.append(f"Aufgabenplanung: {name.strip()}  ->  {aktion.strip()[:90]}")
    except (subprocess.SubprocessError, OSError):
        pass

    # 2. Autostart-Ordner
    startup = Path(os.environ.get("APPDATA", "")) / \
        "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    if startup.is_dir():
        for eintrag in startup.iterdir():
            if eintrag.name.lower() == "desktop.ini":
                continue
            if any(h.lower() in eintrag.name.lower() for h in LEGACY_HINTS):
                gefunden.append(f"Autostart-Ordner: {eintrag.name}")
            elif eintrag.suffix.lower() in (".lnk", ".bat", ".cmd", ".ps1"):
                gefunden.append(f"Autostart-Ordner: {eintrag.name} (pruefen)")

    return gefunden


# --- Linux ------------------------------------------------------------------

SYSTEMD_UNIT = """\
[Unit]
Description=PluggyTV - Fernsteuerung ueber den Handy-Browser
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart={command}
WorkingDirectory={workdir}
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
"""


def _systemd_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
    return Path(base) / "systemd" / "user" / "pluggytv.service"


def _linux_install(extra_args: list[str]) -> Result:
    unit = _systemd_path()
    unit.parent.mkdir(parents=True, exist_ok=True)
    command = " ".join(launch_command() + extra_args)
    unit.write_text(SYSTEMD_UNIT.format(command=command, workdir=working_directory()),
                    encoding="utf-8")

    for args in (["systemctl", "--user", "daemon-reload"],
                 ["systemctl", "--user", "enable", "--now", "pluggytv.service"]):
        try:
            done = subprocess.run(args, capture_output=True, text=True, timeout=30)
            if done.returncode != 0:
                return Result(False, f"{' '.join(args)} fehlgeschlagen",
                              (done.stderr or done.stdout).strip())
        except (subprocess.SubprocessError, OSError) as exc:
            return Result(False, f"systemctl nicht erreichbar: {exc}")

    return Result(True, f"Nutzerdienst eingerichtet: {unit}",
                  "Damit der Dienst auch ohne Anmeldung laeuft:\n"
                  f"    sudo loginctl enable-linger {os.environ.get('USER', '')}")


def _linux_uninstall() -> Result:
    for args in (["systemctl", "--user", "disable", "--now", "pluggytv.service"],):
        try:
            subprocess.run(args, capture_output=True, text=True, timeout=30)
        except (subprocess.SubprocessError, OSError):
            pass
    unit = _systemd_path()
    if unit.exists():
        unit.unlink()
        return Result(True, f"Nutzerdienst entfernt: {unit}")
    return Result(False, "Kein Autostart eingerichtet")


def _x_sitzung() -> Result | None:
    """Startet PluggyTV ueber die X-Sitzung?

    So macht es die Box, und fuer ein Kioskgeraet ist das der richtige
    Weg: .bash_profile ruft startx, .xinitrc startet pluggytv-start.sh.
    Ein systemd-Dienst waere hier sogar schlechter - er laeuft los,
    bevor ein Bildschirm da ist.

    Bis zum 12.12.2026 kannte _linux_status() nur den Dienst und
    meldete deshalb auf der Box "Kein Autostart eingerichtet" samt dem
    Rat, einen einzurichten. Der Rat war falsch: Es gibt einen, und ein
    zweiter wuerde sich mit ihm um den Port streiten.
    """
    heim = Path.home()
    starter = heim / "pluggytv-start.sh"
    if not starter.is_file():
        return None
    xinit = heim / ".xinitrc"
    if not xinit.is_file() or "pluggytv-start.sh" not in xinit.read_text(
            encoding="utf-8", errors="replace"):
        return None
    # Und wird startx ueberhaupt gerufen?
    ueber = ""
    for name in (".bash_profile", ".profile", ".zprofile"):
        datei = heim / name
        if datei.is_file() and "startx" in datei.read_text(
                encoding="utf-8", errors="replace"):
            ueber = name
            break
    if not ueber:
        return Result(False, "X-Sitzung startet PluggyTV, aber niemand "
                             "startet die X-Sitzung",
                      str(xinit) + " ruft pluggytv-start.sh, doch weder "
                      ".bash_profile noch .profile rufen startx")
    return Result(True, "Autostart ueber die X-Sitzung",
                  "%s ruft startx, .xinitrc startet pluggytv-start.sh"
                  % ueber)


def _linux_status() -> Result:
    unit = _systemd_path()
    if not unit.exists():
        # Erst nachsehen, ob die Box ihren eigenen Weg geht.
        ueber_x = _x_sitzung()
        if ueber_x is not None:
            return ueber_x
        return Result(False, "Kein Autostart eingerichtet")
    try:
        done = subprocess.run(["systemctl", "--user", "is-active", "pluggytv.service"],
                              capture_output=True, text=True, timeout=15)
        zustand = done.stdout.strip() or "unbekannt"
    except (subprocess.SubprocessError, OSError):
        zustand = "nicht abfragbar"
    return Result(True, f"Autostart ist eingerichtet (Dienst: {zustand})", str(unit))


# --- macOS ------------------------------------------------------------------

LAUNCH_AGENT = """\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>            <string>de.pluggytv</string>
    <key>ProgramArguments</key> <array>{arguments}</array>
    <key>WorkingDirectory</key> <string>{workdir}</string>
    <key>RunAtLoad</key>        <true/>
    <key>KeepAlive</key>        <true/>
    <key>StandardOutPath</key>  <string>{log}</string>
    <key>StandardErrorPath</key><string>{log}</string>
</dict>
</plist>
"""


def _agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "de.pluggytv.plist"


def _mac_install(extra_args: list[str]) -> Result:
    plist = _agent_path()
    plist.parent.mkdir(parents=True, exist_ok=True)
    arguments = "".join(f"\n        <string>{part}</string>"
                        for part in launch_command() + extra_args) + "\n    "
    plist.write_text(LAUNCH_AGENT.format(
        arguments=arguments,
        workdir=working_directory(),
        log=working_directory() / "pluggytv.log",
    ), encoding="utf-8")

    try:
        subprocess.run(["launchctl", "unload", str(plist)],
                       capture_output=True, timeout=20)
        done = subprocess.run(["launchctl", "load", str(plist)],
                              capture_output=True, text=True, timeout=20)
        if done.returncode != 0:
            return Result(False, "launchctl load fehlgeschlagen",
                          (done.stderr or done.stdout).strip())
    except (subprocess.SubprocessError, OSError) as exc:
        return Result(False, f"launchctl nicht erreichbar: {exc}")

    return Result(True, f"LaunchAgent eingerichtet: {plist}",
                  "Nicht vergessen: Bedienungshilfen und Bildschirmaufnahme "
                  "in den Systemeinstellungen freigeben.")


def _mac_uninstall() -> Result:
    plist = _agent_path()
    try:
        subprocess.run(["launchctl", "unload", str(plist)],
                       capture_output=True, timeout=20)
    except (subprocess.SubprocessError, OSError):
        pass
    if plist.exists():
        plist.unlink()
        return Result(True, f"LaunchAgent entfernt: {plist}")
    return Result(False, "Kein Autostart eingerichtet")


def _mac_status() -> Result:
    plist = _agent_path()
    if not plist.exists():
        return Result(False, "Kein Autostart eingerichtet")
    return Result(True, "Autostart ist eingerichtet", str(plist))


# --- Nach aussen ------------------------------------------------------------

def install(extra_args: list[str] | None = None) -> Result:
    extra_args = extra_args or []
    if sys.platform == "win32":
        return _win_install(extra_args)
    if sys.platform == "darwin":
        return _mac_install(extra_args)
    if sys.platform.startswith("linux"):
        return _linux_install(extra_args)
    return Result(False, f"Autostart auf {sys.platform} nicht unterstuetzt")


def uninstall() -> Result:
    if sys.platform == "win32":
        return _win_uninstall()
    if sys.platform == "darwin":
        return _mac_uninstall()
    if sys.platform.startswith("linux"):
        return _linux_uninstall()
    return Result(False, f"Autostart auf {sys.platform} nicht unterstuetzt")


def status() -> Result:
    if sys.platform == "win32":
        return _win_status()
    if sys.platform == "darwin":
        return _mac_status()
    if sys.platform.startswith("linux"):
        return _linux_status()
    return Result(False, f"Autostart auf {sys.platform} nicht unterstuetzt")


def find_legacy() -> list[str]:
    """Autostart-Eintraege des Vorgaengerprojekts aufspueren.

    Wichtig auf dem Surface: dort laeuft die alte Fassung noch. Startet die
    neue daneben, belegt eine von beiden den Port und die andere bleibt mit
    einer Fehlermeldung stehen.
    """
    if sys.platform == "win32":
        return _win_find_legacy()
    return []
