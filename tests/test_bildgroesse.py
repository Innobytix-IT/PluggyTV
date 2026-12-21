"""Die Einblendung der Bildgroesse beim Start einer Wiedergabe.

    python tests/test_bildgroesse.py

Der Anwender am 21.12.2026: die Box soll "immer fuer 4 sekunden
einblenden/anzeigen wenn ein stream startet (egal welche quelle, IPTV,
Streamingdienst, mediathek oder aufnahme) ob das gezeigte Bild SD, HD,
Full HD, 2k oder 4k ist" - und kurz darauf: "die pixeltahlen sollen
dennoch erhalten bleiben".

DIE BENENNUNG WIRD AUSGEFUEHRT, NICHT GELESEN

Eine Pruefung, die nur im Quelltext nach Zahlen sucht, haelt jede
Schwelle fuer richtig, solange sie dasteht. Darum wird die Funktion hier
aus tv.js herausgeschnitten und in einem Chrome ohne Fenster wirklich
laufen gelassen. Faellt Chrome aus, ueberspringt sich dieser Teil - der
Rest prueft weiter.

Die Verdrahtung dagegen ist Text: dass alle drei Wiedergabewege die
Einblendung anfordern, laesst sich nur so festhalten. Genau dort war der
Fehler, den der Umbau behoben hat - Aufnahmen bekamen gar keine.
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

WURZEL = Path(__file__).resolve().parent.parent
TV_JS = (WURZEL / "pluggytv" / "web" / "static" / "js"
         / "tv.js").read_text(encoding="utf-8")

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


def herausschneiden(quelle: str, anfang: str) -> str:
    """Einen Block ab 'anfang' bis zur passenden schliessenden Klammer."""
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


print("--- Alle Quellen fordern die Einblendung an ---")
# Drei Wege fuehren im Portal zu einer Wiedergabe. Vor dem Umbau hatte
# nur einer davon eine Einblendung.
rufe = re.findall(r"Bildgroesse\.erwarte\(", TV_JS)
pruefe("drei Wiedergabewege rufen sie", len(rufe) == 3, f"{len(rufe)} Rufe")
pruefe("hls.js fordert sie an",
       "Bildgroesse.erwarte(name);" in TV_JS, "")
pruefe("die Aufnahme auch - und behaelt ihr Wort",
       'Bildgroesse.erwarte(a.title || a.channel, "Aufnahme");' in TV_JS, "")
pruefe("die alte Einblendung ist weg",
       "overlay(name, hoehe" not in TV_JS, "")
pruefe("ein Zuhoerer am Videoelement, nicht drei",
       TV_JS.count('video.addEventListener("resize"') == 1, "")

print()
print("--- Vier Sekunden, wie bestellt ---")
ov = herausschneiden(TV_JS, "function overlay(name, sub)")
pruefe("die Einblendung steht 4000 ms", "4000" in ov, ov[-160:])

print()
print("--- Nach zwei Minuten wird nachgesehen ---")
pruefe("es gibt eine Nachpruefung",
       "NACHPRUEFEN_MS" in TV_JS and "_nachpruefen()" in TV_JS, "")
dauer = re.search(r"NACHPRUEFEN_MS: (\d+)", TV_JS)
pruefe("sie wartet rund zwei Minuten",
       bool(dauer) and 60000 <= int(dauer.group(1)) <= 300000,
       dauer.group(1) if dauer else "nicht gefunden")

print()
print("--- Faellt die Groesse aus, kommt trotzdem etwas ---")
erw = herausschneiden(TV_JS, "    erwarte(name, vorn) {")
pruefe("es gibt eine Frist", "setTimeout" in erw, erw)
pruefe("und sie ist kuerzer als die Einblendung",
       bool(re.search(r"_zeigen\(true\), (\d+)\)", erw))
       and int(re.search(r"_zeigen\(true\), (\d+)\)", erw).group(1)) < 4000,
       erw)

print()
print("--- Die ganze Einblendung, wirklich ausgefuehrt ---")
# Nicht nur die Benennung: geprueft wird, WAS am Ende dasteht. Die erste
# Fassung dieser Pruefung rief allein benennung() - dabei blieb sie gruen,
# als ich die Pixelzahlen aus der Einblendung entfernte. Die Gegenprobe
# hat das aufgedeckt.
#
# Zwei der Faelle sind eigens so gewaehlt, dass die HOEHE entscheiden
# muss: 1920x1440 und 2880x2160 liegen bei der Breite je eine Stufe
# tiefer. Ohne sie blieben die Schwellen fuer 2K und 4K ungeprueft - auch
# das kam aus der Gegenprobe.
FAELLE = [
    (640, 480, "SD"),          # alte Aufnahme
    (720, 576, "SD"),          # PAL
    (1024, 576, "SD"),         # was die Box entflechtet
    (1280, 720, "HD"),
    (960, 720, "HD"),          # nur die Hoehe reicht hin
    (1920, 1080, "Full HD"),
    (1440, 1080, "Full HD"),   # anamorph, Hoehe entscheidet
    (1920, 800, "Full HD"),    # Kinoformat - nach der Hoehe waere es HD
    (2560, 1440, "2K"),
    (1920, 1440, "2K"),        # nur die Hoehe reicht hin
    (2560, 1080, "2K"),        # nur die Breite reicht hin
    (3840, 2160, "4K"),
    (2880, 2160, "4K"),        # nur die Hoehe reicht hin
    (3840, 1600, "4K"),        # nur die Breite reicht hin
    (4096, 2160, "4K"),        # DCI
    (1280, 544, "HD"),         # nur die Breite reicht hin
]

chrome = shutil.which("chrome") or shutil.which("google-chrome")
if not chrome:
    for ort in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                "/usr/bin/google-chrome", "/usr/bin/chromium"):
        if Path(ort).exists():
            chrome = ort
            break

# Der GANZE Block, nicht nur die Benennung - samt _zeigen(), das die
# Einblendung zusammensetzt. video und overlay werden untergeschoben.
block = herausschneiden(TV_JS, "  const Bildgroesse = {")
pruefe("der Block liess sich herausschneiden", bool(block), "")

if not block:
    pass
elif not chrome:
    print("  [--]  kein Chrome gefunden - dieser Teil uebersprungen")
else:
    ordner = Path(tempfile.mkdtemp())
    seite = ordner / "probe.html"
    seite.write_text(
        "<!DOCTYPE html><html><body><pre id=\"a\"></pre><script>\n"
        "let video = { videoWidth: 0, videoHeight: 0,"
        " addEventListener() {} };\n"
        "let zuletzt = null;\n"
        "function overlay(name, sub) { zuletzt = [name, sub]; }\n"
        + block + "\n"
        "const F = " + json.dumps([[b, h] for b, h, _ in FAELLE]) + ";\n"
        "const aus = F.map(function (p) {\n"
        "  video.videoWidth = p[0]; video.videoHeight = p[1];\n"
        "  zuletzt = null;\n"
        "  Bildgroesse.erwarte('Sender X');\n"
        "  Bildgroesse.melde();\n"
        "  return zuletzt;\n"
        "});\n"
        # Die Aufnahme behaelt ihr Wort, und der Fall ohne Groesse.
        "video.videoWidth = 1280; video.videoHeight = 720; zuletzt = null;\n"
        "Bildgroesse.erwarte('Tatort', 'Aufnahme'); Bildgroesse.melde();\n"
        "aus.push(zuletzt);\n"
        "video.videoWidth = 0; video.videoHeight = 0; zuletzt = null;\n"
        "Bildgroesse.erwarte('Ohne Bild'); Bildgroesse.melde();\n"
        "aus.push(zuletzt);\n"
        "Bildgroesse._zeigen(true);\n"
        "aus.push(zuletzt);\n"
        # Die Nachpruefung nach zwei Minuten. Gerufen wird sie hier von
        # Hand - auf die Uhr zu warten waere keine Pruefung, sondern
        # Zeitvertreib.
        #
        # Fall 1: die Leiter faellt zurueck. Start HD, spaeter SD.
        "video.videoWidth = 1280; video.videoHeight = 720; zuletzt = null;\n"
        "Bildgroesse.erwarte('Sender X'); Bildgroesse.melde();\n"
        "video.videoWidth = 640; video.videoHeight = 360;\n"
        "Bildgroesse._nachpruefen();\n"
        "aus.push(zuletzt);\n"
        # Fall 2: nichts geaendert - dann auch keine Meldung.
        "video.videoWidth = 1920; video.videoHeight = 1080; zuletzt = null;\n"
        "Bildgroesse.erwarte('Sender Y'); Bildgroesse.melde();\n"
        "zuletzt = null; Bildgroesse._nachpruefen();\n"
        "aus.push(zuletzt);\n"
        # Fall 3: Pixel anders, Benennung gleich - auch keine Meldung.
        "video.videoWidth = 1920; video.videoHeight = 1080; zuletzt = null;\n"
        "Bildgroesse.erwarte('Sender Z'); Bildgroesse.melde();\n"
        "video.videoWidth = 1920; video.videoHeight = 1072;\n"
        "zuletzt = null; Bildgroesse._nachpruefen();\n"
        "aus.push(zuletzt);\n"
        # Fall 4: ein Senderwechsel loescht die haengende Nachpruefung.
        "Bildgroesse._nachher = 4711;\n"
        "Bildgroesse.erwarte('Neuer Sender');\n"
        "aus.push([String(Bildgroesse._nachher), String(Bildgroesse._gezeigt)]);\n"
        # Fall 5: wird sie ueberhaupt EINGEPLANT? Die Gegenprobe hat
        # gezeigt, dass die Faelle oben gruen blieben, als ich das
        # Einplanen entfernte - sie rufen _nachpruefen() ja von Hand.
        "video.videoWidth = 1280; video.videoHeight = 720;\n"
        "Bildgroesse.erwarte('Sender T'); Bildgroesse.melde();\n"
        "aus.push([String(typeof Bildgroesse._nachher), 'geplant']);\n"
        # Fall 6: faellt die Groesse weg, wird nichts gemeldet - sonst
        # staende dort "jetzt: SD · 0×0".
        "video.videoWidth = 1280; video.videoHeight = 720;\n"
        "Bildgroesse.erwarte('Sender U'); Bildgroesse.melde();\n"
        "video.videoWidth = 0; video.videoHeight = 0;\n"
        "zuletzt = null; Bildgroesse._nachpruefen();\n"
        "aus.push(zuletzt);\n"
        "document.getElementById('a').textContent = JSON.stringify(aus);\n"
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
        roh = treffer.group(1).replace("&quot;", '"').replace("&amp;", "&")
        ergebnis = json.loads(roh)
        for (b, h, soll), zeile in zip(FAELLE, ergebnis):
            ist = (zeile or [None, ""])[1]
            # So steht es auf dem Fernseher: "Full HD · 1920×1080"
            erwartet = f"{soll} \u00b7 {b}\u00d7{h}"
            pruefe(f"{b}x{h} zeigt '{erwartet}'", ist == erwartet,
                   f"zeigte '{ist}'")
        rest = ergebnis[len(FAELLE):]
        pruefe("die Aufnahme behaelt ihr Wort",
               rest and rest[0] == ["Tatort", "Aufnahme \u00b7 HD \u00b7 1280\u00d7720"],
               str(rest[0] if rest else None))
        pruefe("ohne Groesse wird nichts angezeigt",
               len(rest) > 1 and rest[1] is None, str(rest[1:2]))
        pruefe("nach Ablauf der Frist der Name allein",
               len(rest) > 2 and rest[2] == ["Ohne Bild", ""], str(rest[2:3]))

        # Die Nachpruefung nach zwei Minuten - der Anwender am
        # 21.12.2026: "so wird ein sender zubeginn vielleicht als HD
        # angezeigt, aber dann nach 2 Minuten als SD".
        pruefe("faellt die Leiter zurueck, wird berichtigt",
               len(rest) > 3
               and rest[3] == ["Sender X", "jetzt: SD \u00b7 640\u00d7360"],
               str(rest[3:4]))
        pruefe("aenderte sich nichts, schweigt sie",
               len(rest) > 4 and rest[4] is None, str(rest[4:5]))
        pruefe("gleiche Benennung bei anderer Pixelzahl: auch nichts",
               len(rest) > 5 and rest[5] is None, str(rest[5:6]))
        pruefe("ein Senderwechsel loescht die haengende Nachpruefung",
               len(rest) > 6 and rest[6] == ["null", ""], str(rest[6:7]))
        pruefe("sie wird beim Anzeigen wirklich eingeplant",
               len(rest) > 7 and rest[7] == ["number", "geplant"],
               str(rest[7:8]))
        pruefe("ohne Bildgroesse meldet sie nichts",
               len(rest) > 8 and rest[8] is None, str(rest[8:9]))
    shutil.rmtree(ordner, ignore_errors=True)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Jede Quelle meldet ihre Bildgroesse, und die Benennung stimmt.")
