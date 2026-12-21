"""Die Chrome-Erweiterung fuer die Fremd-Apps.

    python tests/test_erweiterung.py

Der Anwender wollte die Einblendung der Bildgroesse auch in Netflix,
Disney+, Prime Video, waipu.tv, Joyn und den Mediatheken. Die laufen in
einem eigenen Chrome-Fenster, das das Portal nicht sieht - deshalb eine
Erweiterung, die IN der Seite laeuft.

DIE WICHTIGSTE PRUEFUNG HIER

Die Benennung (SD, HD, Full HD, 2K, 4K) steht zweimal im Projekt: in
tv.js fuer das Portal und in der Erweiterung fuer die Apps. Zwei
Fassungen derselben Regel koennen auseinanderlaufen, und dann hiesse
dasselbe Bild im Portal "Full HD" und in Joyn "HD". Darum werden BEIDE
herausgeschnitten, nebeneinander in einem Chrome ohne Fenster laufen
gelassen und auf Gleichheit geprueft.

Am 21.12.2026 auf der Box bewiesen: die Erweiterung wurde ueber die
Chrome-Richtlinie installiert (Kennung im Kioskprofil), und auf dem
Fernseher stand "Probe · HD" ueber einem Testbild von 1280x720.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv import erweiterung                               # noqa: E402

WURZEL = Path(__file__).resolve().parent.parent
EXT = WURZEL / "box" / "erweiterung"
EXT_JS = (EXT / "bildgroesse.js").read_text(encoding="utf-8")
EXT_CSS = (EXT / "bildgroesse.css").read_text(encoding="utf-8")
TV_JS = (WURZEL / "pluggytv" / "web" / "static" / "js"
         / "tv.js").read_text(encoding="utf-8")
APPS_PY = (WURZEL / "pluggytv" / "apps.py").read_text(encoding="utf-8")
EINRICHTEN = (WURZEL / "box" / "einrichten.sh").read_text(encoding="utf-8")

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


def quelltext_vorab() -> str:
    """Der Quelltext von erweiterung.py - wird mehrfach gebraucht."""
    return (WURZEL / "pluggytv" / "erweiterung.py").read_text(encoding="utf-8")


def herausschneiden(quelle: str, anfang: str) -> str:
    i = quelle.find(anfang)
    if i < 0:
        return ""
    j = quelle.find("{", i)
    tiefe, k = 0, j
    while k < len(quelle):
        if quelle[k] == "{":
            tiefe += 1
        elif quelle[k] == "}":
            tiefe -= 1
            if tiefe == 0:
                return quelle[i:k + 1]
        k += 1
    return ""


print("--- Das Manifest ---")
m = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
pruefe("Fassung 3", m.get("manifest_version") == 3,
       str(m.get("manifest_version")))
cs = (m.get("content_scripts") or [{}])[0]
pruefe("greift auf http und https",
       set(cs.get("matches", [])) == {"http://*/*", "https://*/*"},
       str(cs.get("matches")))
pruefe("bringt das Skript mit", cs.get("js") == ["bildgroesse.js"],
       str(cs.get("js")))
pruefe("und sein Stylesheet als DATEI",
       cs.get("css") == ["bildgroesse.css"], str(cs.get("css")))
pruefe("auch in eingebetteten Rahmen", cs.get("all_frames") is True,
       str(cs.get("all_frames")))
for datei in ("bildgroesse.js", "bildgroesse.css"):
    pruefe(f"{datei} liegt daneben", (EXT / datei).exists(), "")

print()
print("--- Was in fremden Seiten schiefgehen kann ---")
# Netflix und Disney+ verbieten eingebettete Stile. Ein style="..." waere
# dort wirkungslos - das Stylesheet aus dem Manifest nicht.
pruefe("keine eingebetteten Stile im Skript",
       "style.cssText" not in EXT_JS and ".style." not in EXT_JS, "")
pruefe("der Kasten liegt ueber allem",
       "2147483647" in EXT_CSS, "")
pruefe("und faengt keine Klicks ab",
       "pointer-events: none" in EXT_CSS, "")
# Im Vollbild zeichnet der Browser nur das Vollbildelement und seine
# Kinder. Ein Kasten am body waere genau dann unsichtbar, wenn jemand
# einen Film schaut.
pruefe("im Vollbild haengt er im Vollbildelement",
       "document.fullscreenElement || document.body" in EXT_JS, "")
pruefe("und zieht beim Wechsel mit",
       "fullscreenchange" in EXT_JS, "")
# Netflix spielt in der Uebersicht staendig stumme Vorschauen ab.
# Dass die Funktion dasteht, heisst nicht, dass jemand sie ruft. Die
# erste Fassung dieser Pruefung blieb gruen, als ich den Aufruf aus
# melden() entfernte - die Schranke waere wirkungslos gewesen, und
# Netflix haette bei jeder Vorschaukachel einen Kasten gezeigt.
pruefe("es gibt eine Schranke gegen Vorschauen",
       "GROSS_GENUG" in EXT_JS and "istDieWiedergabe" in EXT_JS, "")
pruefe("und sie wird beim Melden auch angewandt",
       "if (!istDieWiedergabe(v)) return;" in EXT_JS, "")
pruefe("spaeter angelegte Spieler werden gefunden",
       "MutationObserver" in EXT_JS, "")
pruefe("vier Sekunden wie im Portal",
       "VIER_SEKUNDEN = 4000" in EXT_JS, "")

print()
print("--- Auf unseren eigenen Seiten schweigt sie ---")
# Die Chrome-Richtlinie gilt systemweit, also laeuft die Erweiterung auch
# im Portal und in der Fernbedienung - und dort gibt es die Einblendung
# schon. Der Anwender sah am 21.12.2026 zwei Kaesten uebereinander.
MARKE = 'meta[name="pluggytv-assets"]'
pruefe("sie erkennt die eigene Seite",
       MARKE in EXT_JS, "")
pruefe("und steigt dann sofort aus",
       f"if (document.querySelector('{MARKE}')) return;" in EXT_JS, "")
# Der Ausstieg muss VOR der Arbeit stehen - danach waere er wirkungslos.
pruefe("der Ausstieg steht vor allem anderen",
       EXT_JS.find(MARKE) < EXT_JS.find("MutationObserver"),
       f"{EXT_JS.find(MARKE)} vs {EXT_JS.find('MutationObserver')}")
# Und die Marke muss in den Seiten auch wirklich stehen. Wird sie dort
# einmal entfernt, schweigt die Erweiterung nicht mehr - ohne dass es
# irgendwo auffiele.
for seite in ("tv.html", "remote.html"):
    text = (WURZEL / "pluggytv" / "web" / "templates"
            / seite).read_text(encoding="utf-8")
    pruefe(f"{seite} traegt die Marke",
           'name="pluggytv-assets"' in text, "")

# Zweite Sicherung, und sie wirkt sofort: Chrome sieht nur alle paar
# Stunden nach Aktualisierungen. Bis 1.0.1 ueberall angekommen ist,
# blendet das Portal den fremden Kasten aus. app.css laden BEIDE Seiten.
APP_CSS = (WURZEL / "pluggytv" / "web" / "static" / "css"
           / "app.css").read_text(encoding="utf-8")
pruefe("app.css blendet den fremden Kasten aus",
       ".pluggytv-bildgroesse { display: none !important; }" in APP_CSS, "")
for seite in ("tv.html", "remote.html"):
    text = (WURZEL / "pluggytv" / "web" / "templates"
            / seite).read_text(encoding="utf-8")
    pruefe(f"{seite} laedt app.css", "css/app.css" in text, "")

print()
print("--- Die Fassung steht nur im Manifest ---")
# Chrome holt eine Erweiterung nur neu, wenn das Verzeichnis eine
# hoehere Fassung nennt. Stuende sie an zwei Stellen, wuerde eine davon
# vergessen - und die alte Fassung bliebe fuer immer stehen.
# Nicht nach "version='1.0" suchen - das steht auch in der XML-Kopfzeile
# <?xml version='1.0'?>, und die hat damit nichts zu tun.
pruefe("die updatecheck-Zeile setzt sie ein, statt sie zu wiederholen",
       "f\" version='{fassung()}' />\\n\"" in quelltext_vorab(),
       "")
pruefe("sondern fragt beim Packen das Manifest",
       '(arbeit / "manifest.json")' in quelltext_vorab(), "")
pruefe("und es gibt eine fassung()",
       "def fassung() -> str:" in quelltext_vorab(), "")

print()
print("--- Packen, Kennung, Auslieferung ---")
quelltext = (WURZEL / "pluggytv" / "erweiterung.py").read_text(encoding="utf-8")
# Chrome legt crx und Schluessel NEBEN den Quellordner, und der gehoert
# auf der Box root. Ohne die Kopie scheitert das Packen mit "Failed to
# output private key" - am 21.12.2026 genau so passiert.
pruefe("gepackt wird aus einer Kopie",
       "shutil.copytree(quelle, arbeit)" in quelltext, "")
pruefe("ein vorhandener Schluessel wird wiederverwendet",
       "--pack-extension-key=" in quelltext, "")
pruefe("der Schluessel ist nur fuer den Eigentuemer lesbar",
       "chmod(0o600)" in quelltext, "")
pruefe("der Schluessel liegt NICHT im Lager",
       not (WURZEL / "box" / "erweiterung.pem").exists()
       and not list(WURZEL.glob("**/pluggytv.pem")), "")

# Die Kennung, die Chrome vergibt, laesst sich vorausberechnen - sonst
# koennte die Richtlinie sie nicht nennen.
ordner = Path(tempfile.mkdtemp())
pem = ordner / "probe.pem"
erzeugt = subprocess.run(["openssl", "genrsa", "-out", str(pem), "2048"],
                         capture_output=True)
if erzeugt.returncode == 0 and pem.exists():
    k = erweiterung.kennung_aus_schluessel(pem)
    pruefe("die Kennung ist 32 Zeichen lang", len(k) == 32, f"{len(k)}: {k}")
    pruefe("und benutzt nur a bis p",
           all("a" <= z <= "p" for z in k), k)
    pruefe("derselbe Schluessel gibt dieselbe Kennung",
           erweiterung.kennung_aus_schluessel(pem) == k, "")
else:
    print("  [--]  kein openssl - Kennung uebersprungen")
shutil.rmtree(ordner, ignore_errors=True)

xml = erweiterung.update_xml("http://127.0.0.1:5000")
pruefe("das Verzeichnis nennt die crx",
       "/erweiterung/pluggytv.crx" in xml, xml)
pruefe("und spricht Chromes altes Protokoll",
       "www.google.com/update2/response" in xml, xml)
r = erweiterung.richtlinie("http://127.0.0.1:5000")
pruefe("die Richtlinie erzwingt die Installation",
       "ExtensionInstallForcelist" in r, str(sorted(r)))
pruefe("und erlaubt die Quelle",
       "ExtensionInstallSources" in r, str(sorted(r)))

print()
print("--- Die Box laesst Erweiterungen zu, Windows nicht ---")
pruefe("--disable-extensions nur ausserhalb von Linux",
       'OHNE_BEIWERK = [] if platform.system() == "Linux"' in APPS_PY, "")
pruefe("einrichten.sh packt und schreibt die Richtlinie",
       "pluggytv.erweiterung packen" in EINRICHTEN
       and "pluggytv-erweiterung.json" in EINRICHTEN, "")
pruefe("und nennt die Kennung dieser Box",
       "ExtensionInstallForcelist" in EINRICHTEN, "")

print()
print("--- Die Vorschauschranke, ausgefuehrt ---")
schranke = herausschneiden(EXT_JS, "  function istDieWiedergabe(v) {")
pruefe("die Schranke liess sich herausschneiden", bool(schranke), "")

chrome_fuer_schranke = erweiterung.chrome_pfad()
if not chrome_fuer_schranke:
    for ort in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
        if Path(ort).exists():
            chrome_fuer_schranke = ort
            break

if schranke and chrome_fuer_schranke:
    ordner = Path(tempfile.mkdtemp())
    seite = ordner / "schranke.html"
    # Die Faelle werden aus der Fenstergroesse abgeleitet, damit sie
    # nicht davon abhaengen, wie gross das Fenster ohne Bildschirm ist.
    # GROSS_GENUG steht ausserhalb der Funktion. Ohne diese Zeile wirft
    # das Skript einen ReferenceError, und das <pre> bleibt leer - genau
    # so beim ersten Versuch geschehen. Der Wert wird aus der Quelle
    # geholt, nicht abgeschrieben: sonst pruefte man seine eigene Zahl.
    wert = re.search(r"var GROSS_GENUG = ([\d.]+);", EXT_JS)
    pruefe("GROSS_GENUG steht in der Quelle", bool(wert), "")
    seite.write_text(
        "<!DOCTYPE html><html><body><pre id=\"a\"></pre><script>\n"
        f"var GROSS_GENUG = {wert.group(1) if wert else '0.6'};\n"
        + schranke + "\n"
        "function mk(f) { return { getBoundingClientRect: function () {\n"
        "  return { width: window.innerWidth * f,"
        " height: window.innerHeight * f }; } }; }\n"
        "document.getElementById('a').textContent = JSON.stringify(\n"
        "  [1.0, 0.8, 0.59, 0.2, 0].map(f => istDieWiedergabe(mk(f))));\n"
        "</script></body></html>", encoding="utf-8")
    lauf = subprocess.run(
        [chrome_fuer_schranke, "--headless", "--disable-gpu", "--no-sandbox",
         "--dump-dom", seite.as_uri()],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=90)
    tr = re.search(r'<pre id="a">(\[.*?\])</pre>', lauf.stdout, re.S)
    if not tr:
        pruefe("Chrome lieferte eine Antwort zur Schranke", False,
               (lauf.stdout or lauf.stderr)[:200])
    else:
        ist = json.loads(tr.group(1))
        for anteil, soll, gemessen in zip(
                ["ganzes Fenster", "80 %", "59 %", "20 %", "nichts"],
                [True, True, False, False, False], ist):
            pruefe(f"{anteil}: {'zaehlt' if soll else 'zaehlt nicht'}",
                   gemessen is soll, f"bekam {gemessen}")
    shutil.rmtree(ordner, ignore_errors=True)

print()
print("--- Beide Benennungen sagen dasselbe ---")
FAELLE = [(640, 480), (720, 576), (1024, 576), (960, 720), (1280, 720),
          (1280, 544), (1440, 1080), (1920, 1080), (1920, 800),
          (1920, 1440), (2560, 1080), (2560, 1440), (2880, 2160),
          (3840, 1600), (3840, 2160), (4096, 2160)]

chrome = erweiterung.chrome_pfad()
if not chrome:
    for ort in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
        if Path(ort).exists():
            chrome = ort
            break

aus_ext = herausschneiden(EXT_JS, "  function benennung(breite, hoehe) {")
aus_tv = herausschneiden(TV_JS, "    benennung(breite, hoehe) {")
pruefe("beide liessen sich herausschneiden",
       bool(aus_ext) and bool(aus_tv),
       f"ext={len(aus_ext)}, tv={len(aus_tv)}")

if not (aus_ext and aus_tv):
    pass
elif not chrome:
    print("  [--]  kein Chrome gefunden - Vergleich uebersprungen")
else:
    ordner = Path(tempfile.mkdtemp())
    seite = ordner / "probe.html"
    seite.write_text(
        "<!DOCTYPE html><html><body><pre id=\"a\"></pre><script>\n"
        + aus_ext + "\n"
        "const TV = {\n" + aus_tv + "\n};\n"
        "const F = " + json.dumps([[b, h] for b, h in FAELLE]) + ";\n"
        "document.getElementById('a').textContent = JSON.stringify(\n"
        "  F.map(p => [benennung(p[0], p[1]), TV.benennung(p[0], p[1])]));\n"
        "</script></body></html>", encoding="utf-8")
    lauf = subprocess.run(
        [chrome, "--headless", "--disable-gpu", "--no-sandbox",
         "--dump-dom", seite.as_uri()],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=90)
    treffer = re.search(r'<pre id="a">(\[.*?\])</pre>', lauf.stdout, re.S)
    if not treffer:
        pruefe("Chrome lieferte eine Antwort", False,
               (lauf.stdout or lauf.stderr)[:300])
    else:
        paare = json.loads(treffer.group(1).replace("&quot;", '"'))
        for (b, h), (e, t) in zip(FAELLE, paare):
            pruefe(f"{b}x{h}: Erweiterung und Portal sagen {e}", e == t,
                   f"Erweiterung {e}, Portal {t}")
    shutil.rmtree(ordner, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Die Erweiterung sagt dasselbe wie das Portal.")
