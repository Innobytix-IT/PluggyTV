"""Welche Firmware diese Box braucht - und ob sie da ist.

Firmware ist nicht Treiber. Der Treiber ist Programmcode im Kern und
sagt dem System, WIE man mit einem Chip redet. Die Firmware ist ein
Datenblock, den der Treiber IN den Chip hineinlaedt. Fehlt sie, bleibt
der Chip stumm, obwohl der Treiber einwandfrei ist.

DER ANLASS

Am 14.12.2026 fehlte auf der Box `dvb-demod-mn88472-02.fw` - die Datei
des Demodulators, der dort wirklich steckt. Der Antennenempfang war
tot. Zwei Pruefungen haetten es melden sollen und meldeten nichts:

  * Der Selbsttest suchte nach einem FEST EINGETRAGENEN Namen
    ("si2168") und war gruen, weil diese Familie vollstaendig vorlag -
    nur steckt in der Box keine davon.
  * `dvb.firmware_fehlt()` las das Kernprotokoll, das der
    Dienstbenutzer gar nicht lesen darf (kernel.dmesg_restrict = 1).
    Rueckgabe 1, null Zeichen - und null Zeichen sahen aus wie
    "nichts fehlt".

Daraus die beiden Regeln dieses Moduls:

  1. Nicht nach Namen fragen, sondern die Hardware fragen.
  2. Keine Quelle heisst NICHT in Ordnung. Nur "nicht geprueft".

ZWEI QUELLEN, WEIL JEDE EINE SCHWAECHE HAT

  firmware_luecken(dmesg)    Der Kern raet nicht - die staerkste
                             Aussage. Aber er spricht erst, NACHDEM
                             jemand abgestimmt hat, und sein Protokoll
                             ist fuer den Dienstbenutzer gesperrt.

  erklaerte_luecken(...)     Fragt sysfs und modinfo: welcher Treiber
                             haengt an echter Hardware, und welche
                             Firmware erklaert er ueber MODULE_FIRMWARE
                             zu brauchen. Braucht keine Rechte und
                             spricht schon VOR dem ersten Abstimmen.
                             Dafuer darf ein Treiber Varianten
                             erklaeren, die er nicht braucht.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

FIRMWARE = Path("/lib/firmware")

_FEHLT = re.compile(
    r"firmware file '([^']+)' not found"
    r"|Direct firmware load for (\S+) failed"
    r"|firmware: failed to load (\S+) \(")
_KAM = re.compile(r"firmware: direct-loading firmware (\S+)")


def firmware_luecken(dmesg: str) -> list[str]:
    """Welche Firmware hat der Kern angefordert und NICHT gefunden?

    Der Kern sagt es selbst:

        mn88472 12-0018: firmware file 'dvb-demod-mn88472-02.fw' not found
        mn88472 12-0018: Direct firmware load for ... failed with error -2
        mn88472 12-0018: firmware: failed to load ... (-2)

    Und wenn sie spaeter da ist, sagt er auch das:

        mn88472 12-0018: firmware: direct-loading firmware dvb-demod-...

    Darum zaehlt die REIHENFOLGE: Eine Datei, die erst fehlte und dann
    geladen wurde, ist keine Luecke mehr. Sonst meldete die Pruefung
    nach jeder Reparatur weiter den alten Fehler - dmesg vergisst nicht.

    Gibt die Dateinamen zurueck, die zuletzt gefehlt haben.
    """
    offen: dict[str, None] = {}
    for zeile in dmesg.splitlines():
        treffer = _KAM.search(zeile)
        if treffer:
            offen.pop(treffer.group(1), None)
            continue
        treffer = _FEHLT.search(zeile)
        if treffer:
            name = treffer.group(1) or treffer.group(2) or treffer.group(3)
            offen[name] = None
    return sorted(offen)


def erklaerte_luecken(erklaerungen: dict[str, list[str]],
                      vorhanden: set[str]) -> list[tuple[str, str]]:
    """Welche Firmware erklaert ein gebundener Treiber zu brauchen, und fehlt?

    "erklaerungen" ist {Treibername: [Dateinamen]}, "vorhanden" die Menge
    der Dateien unter /lib/firmware - volle Namen UND blosse Dateinamen,
    denn ein Treiber nennt "fmacfw.bin", waehrend die Datei in
    "aic8800/fmacfw.bin" liegt. Ohne diese zweite Form meldete die
    Pruefung sechs Treffer fuer einen WLAN-Stick, der nachweislich
    laeuft.

    Gibt (Treiber, Datei) je Luecke zurueck.
    """
    luecken = []
    for treiber, dateien in sorted(erklaerungen.items()):
        for datei in dateien:
            if datei in vorhanden or datei.rsplit("/", 1)[-1] in vorhanden:
                continue
            luecken.append((treiber, datei))
    return luecken


def gebundene_treiber(nur_dvb: bool = False) -> set[str]:
    """Welche Treiber haengen laut sysfs an echter Hardware?

    Am i2c-Bus sitzen Demodulatoren und Tuner, am USB-Bus die Bruecken.
    Mit nur_dvb bleiben nur die, die fuer den Empfang zaehlen - der
    WLAN-Stick haengt an seinem eigenen DKMS-Befund.
    """
    gefunden: set[str] = set()
    for bus in ("i2c", "usb"):
        ordner = Path("/sys/bus/%s/devices" % bus)
        if not ordner.is_dir():
            continue
        try:
            geraete = list(ordner.iterdir())
        except OSError:
            continue
        for geraet in geraete:
            verweis = geraet / "driver"
            if not verweis.is_symlink():
                continue
            try:
                name = verweis.resolve().name
            except OSError:
                continue
            if nur_dvb and not (bus == "i2c" or name.startswith("dvb")):
                continue
            gefunden.add(name)
    return gefunden


def erklaerungen_lesen(treiber: set[str]) -> dict[str, list[str]]:
    """Was erklaert jeder dieser Treiber per MODULE_FIRMWARE zu brauchen?"""
    heraus: dict[str, list[str]] = {}
    for name in sorted(treiber):
        try:
            lauf = subprocess.run(["modinfo", "-F", "firmware", name],
                                  capture_output=True, text=True, timeout=10)
        except (FileNotFoundError, subprocess.SubprocessError, OSError):
            break                       # kein modinfo - Frage nicht stellbar
        if lauf.returncode == 0 and lauf.stdout.split():
            heraus[name] = lauf.stdout.split()
    return heraus


def vorhandene_dateien() -> set[str]:
    """Alles unter /lib/firmware - als voller Pfad UND als blosser Name."""
    da: set[str] = set()
    try:
        for pfad in FIRMWARE.rglob("*"):
            if pfad.is_file():
                da.add(pfad.relative_to(FIRMWARE).as_posix())
                da.add(pfad.name)
    except OSError:
        pass
    return da


def kernprotokoll() -> tuple[bool, str]:
    """Das Kernprotokoll, und ob es ueberhaupt lesbar war.

    NULL ZEICHEN SIND KEINE ENTWARNUNG. Als Dienstbenutzer gibt dmesg
    Rueckgabe 1 und einen leeren Text zurueck - genau das hat am
    14.12.2026 eine fehlende Firmware verschwiegen.
    """
    try:
        lauf = subprocess.run(["dmesg"], capture_output=True, text=True,
                              timeout=15)
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        return False, ""
    if lauf.returncode != 0 or not (lauf.stdout or "").strip():
        return False, ""
    return True, lauf.stdout


def luecken_der_hardware(nur_dvb: bool = False) -> list[tuple[str, str]]:
    """Die Hardware fragen, ohne Rechte und ohne Kernprotokoll."""
    treiber = gebundene_treiber(nur_dvb=nur_dvb)
    if not treiber:
        return []
    return erklaerte_luecken(erklaerungen_lesen(treiber), vorhandene_dateien())
