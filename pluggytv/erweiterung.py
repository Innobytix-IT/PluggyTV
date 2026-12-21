"""Die Chrome-Erweiterung fuer die Fremd-Apps: packen, kennen, ausliefern.

WOZU
----
In den Fremd-Apps (Netflix, Disney+, Prime Video, waipu.tv, Joyn, die
Mediatheken) soll beim Start einer Wiedergabe vier Sekunden lang stehen,
wie gross das Bild ist - genau wie im Portal. Diese Apps laufen aber in
einem eigenen Chrome-Fenster mit eigenem Profil, das das Portal nicht
sieht.

WARUM NICHT EINFACH --load-extension
------------------------------------
Google hat den Schalter ab Chrome 137 aus den eigenen Builds entfernt,
weil er von Schadsoftware missbraucht wurde. Gemessen an Chrome 155 auf
der Box: er wird stillschweigend ignoriert, die Erweiterung laedt nicht.
In Chromium wirkt er weiter - aber Debians Chromium bringt kein Widevine
mit, dort liefe Netflix gar nicht erst.

WARUM NICHT DER DEBUG-ANSCHLUSS
-------------------------------
Man koennte dem App-Browser --remote-debugging-port mitgeben und die
Einblendung von aussen hineinschreiben. Dann aber kann jeder Prozess auf
der Box diesen Browser fernsteuern - samt der dort angemeldeten Konten
des Anwenders. Fuer ein Geraet, das verkauft wird, ist das keine Option.

DER WEG, DER BLEIBT
-------------------
Die Erweiterung wird beim Einrichten AUF DER BOX gepackt und ueber die
Chrome-Richtlinie zwangsweise installiert. Am 21.12.2026 bewiesen: die
Kennung erschien im Profil, und das Inhaltsskript lief.

Gepackt wird auf dem Geraet, nicht hier im Lager - so liegt der private
Signierschluessel nie in einem oeffentlichen Repository. Jede Box hat
ihren eigenen; die Kennung unterscheidet sich deshalb von Geraet zu
Geraet, und die Richtlinie wird beim Einrichten mit der jeweiligen
Kennung geschrieben.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

#: Wo das Gepackte liegt. Im Heimverzeichnis des Dienstbenutzers, nicht
#: unter /opt: dort darf pluggy nicht schreiben, und das Packen laeuft
#: als pluggy.
ORDNER = Path(os.path.expanduser("~")) / ".pluggytv-erweiterung"

CRX = ORDNER / "pluggytv.crx"
SCHLUESSEL = ORDNER / "pluggytv.pem"
KENNUNG_DATEI = ORDNER / "kennung.txt"
FASSUNG_DATEI = ORDNER / "fassung.txt"

#: Woher die Quelle kommt, wenn nichts anderes gesagt wird.
QUELLE = Path(__file__).resolve().parent.parent / "box" / "erweiterung"


def chrome_pfad() -> str | None:
    """Welcher Chrome packen kann. Chromium taugt dafuer auch."""
    for name in ("google-chrome", "google-chrome-stable", "chromium",
                 "chromium-browser", "chrome"):
        pfad = shutil.which(name)
        if pfad:
            return pfad
    return None


def kennung_aus_schluessel(pem: Path) -> str:
    """Die Kennung, die Chrome der Erweiterung geben wird.

    Sie ist der SHA-256 des oeffentlichen Schluessels in DER-Form, die
    ersten 16 Bytes, und jede Hexziffer auf a..p abgebildet. Chrome
    rechnet genauso - deshalb laesst sich die Kennung vor der Installation
    ausrechnen, und die Richtlinie kann sie nennen.
    """
    der = subprocess.run(
        ["openssl", "rsa", "-in", str(pem), "-pubout", "-outform", "DER"],
        capture_output=True, check=True).stdout
    hex32 = hashlib.sha256(der).hexdigest()[:32]
    return "".join(chr(ord("a") + int(z, 16)) for z in hex32)


def packen(quelle: Path | None = None) -> tuple[bool, str]:
    """Die Erweiterung packen und die Kennung festhalten.

    Ein vorhandener Schluessel wird WIEDERVERWENDET. Sonst bekaeme die
    Erweiterung bei jedem Lauf eine neue Kennung, und die Richtlinie
    zeigte ins Leere - bei jedem Nachrichten-Update der Box aufs Neue.
    """
    quelle = quelle or QUELLE
    if not (quelle / "manifest.json").exists():
        return False, f"Keine Erweiterung unter {quelle}"

    pfad = chrome_pfad()
    if not pfad:
        return False, "Kein Chrome zum Packen gefunden"

    ORDNER.mkdir(parents=True, exist_ok=True)

    # ERST KOPIEREN, DANN PACKEN.
    #
    # Chrome legt crx und Schluessel NEBEN den Quellordner - es gibt
    # keinen Schalter, der das Ziel bestimmt. Die Quelle liegt aber im
    # Projektordner, und der gehoert root; pluggy darf dort nicht
    # schreiben. Am 21.12.2026 gemessen, Chromes ganze Auskunft dazu:
    # "Failed to output private key." Ohne diese Kopie ist das Packen
    # auf der Box unmoeglich.
    arbeit = ORDNER / "quelle"
    if arbeit.exists():
        shutil.rmtree(arbeit)
    shutil.copytree(quelle, arbeit)

    befehl = [pfad, "--no-sandbox", "--headless=new",
              f"--pack-extension={arbeit}"]
    if SCHLUESSEL.exists():
        befehl.append(f"--pack-extension-key={SCHLUESSEL}")

    lauf = subprocess.run(befehl, capture_output=True, timeout=180)

    gepackt = arbeit.parent / (arbeit.name + ".crx")
    schluessel = arbeit.parent / (arbeit.name + ".pem")
    if not gepackt.exists():
        meldung = (lauf.stderr or b"").decode("utf-8", "replace").strip()
        kurz = meldung.split("\n")[-1][-120:] if meldung else "keine Auskunft"
        return False, f"Chrome hat keine crx erzeugt: {kurz}"

    shutil.move(str(gepackt), str(CRX))
    if schluessel.exists() and not SCHLUESSEL.exists():
        shutil.move(str(schluessel), str(SCHLUESSEL))
        SCHLUESSEL.chmod(0o600)
    elif schluessel.exists():
        schluessel.unlink()

    kennung = kennung_aus_schluessel(SCHLUESSEL)
    KENNUNG_DATEI.write_text(kennung + "\n", encoding="utf-8")

    # Die Fassung kommt aus dem Manifest und wird NICHT noch einmal
    # hingeschrieben. Chrome holt eine Erweiterung nur dann neu, wenn das
    # Verzeichnis eine hoehere Fassung nennt als die installierte - stuende
    # sie an zwei Stellen, wuerde eine davon frueher oder spaeter vergessen,
    # und dann bliebe die alte Fassung fuer immer stehen.
    try:
        fassung = json.loads(
            (arbeit / "manifest.json").read_text(encoding="utf-8")
        ).get("version", "1.0.0")
    except (OSError, ValueError):
        fassung = "1.0.0"
    FASSUNG_DATEI.write_text(fassung + "\n", encoding="utf-8")
    return True, kennung


def kennung() -> str:
    """Die Kennung dieser Box - leer, wenn noch nicht gepackt wurde."""
    try:
        return KENNUNG_DATEI.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def fassung() -> str:
    """Welche Fassung gepackt wurde. Steht im Manifest, nicht hier."""
    try:
        return FASSUNG_DATEI.read_text(encoding="utf-8").strip() or "1.0.0"
    except OSError:
        return "1.0.0"


def update_xml(basis: str) -> str:
    """Das Verzeichnis, das Chrome beim Nachsehen erwartet.

    Chrome spricht hier sein altes Update-Protokoll; etwas Moderneres
    nimmt es an dieser Stelle nicht an.
    """
    return (
        "<?xml version='1.0' encoding='UTF-8'?>\n"
        "<gupdate xmlns='http://www.google.com/update2/response'"
        " protocol='2.0'>\n"
        f"  <app appid='{kennung()}'>\n"
        f"    <updatecheck codebase='{basis}/erweiterung/pluggytv.crx'"
        f" version='{fassung()}' />\n"
        "  </app>\n"
        "</gupdate>\n"
    )


def richtlinie(basis: str) -> dict:
    """Was in die Chrome-Richtlinie gehoert, damit Chrome sie holt."""
    k = kennung()
    return {
        "_kommentar": [
            "Von pluggytv erzeugt - NICHT von Hand aendern.",
            "Die Kennung gehoert zum Signierschluessel dieser Box und",
            "ist auf jedem Geraet eine andere.",
        ],
        "ExtensionInstallForcelist": [f"{k};{basis}/erweiterung/update.xml"],
        "ExtensionInstallSources": [f"{basis}/*"],
    }


if __name__ == "__main__":
    ziel = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    if len(sys.argv) > 1 and sys.argv[1] == "packen":
        ok, was = packen(ziel)
        print(was if ok else f"FEHLER: {was}")
        sys.exit(0 if ok else 1)
    print("Aufruf: python3 -m pluggytv.erweiterung packen [quellordner]")
    print("Kennung dieser Box:", kennung() or "(noch nicht gepackt)")
