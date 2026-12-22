"""Das rollende Diagnoseprotokoll.

    python tests/test_diagnose.py

DER ANLASS

Am 12.12.2026 fragte der Anwender: "was stimmt mit bibel TV nicht?"
Um das zu beantworten, musste ich die laufende Seite ausfragen - und
fand einen Puffer von 0,1 Sekunden. Haette er zwei Stunden spaeter
gefragt, waere nichts mehr zu finden gewesen.

Seine Antwort darauf: "koennen wir nicht eine log einfuegen welches
immer die letzten 3 Tage protokolliert? das wuerde bei debuggen
helfen."

WAS HIER GEPRUEFT WIRD

Vor allem die eine Entscheidung, an der alles haengt: Gemeldet wird
der SCHLECHTESTE Wert eines Zeitraums, nicht der letzte. Ein
Aussetzer dauert zwei Sekunden - zwischen zwei Meldungen im
Zwanzigsekundentakt waere er unsichtbar, weil davor und danach alles
einwandfrei laeuft.

Ein Protokoll, das Stockungen verschweigt, ist schlimmer als keines:
Es beweist scheinbar, dass nichts war.
"""

import pathlib
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import diagnose      # noqa: E402

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-58s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


print("Die Zeile")
z = diagnose.zeile_bauen({
    "sender": "Bibel TV", "bereit": 2, "puffer": 0.2, "stockungen": 3,
    "bilder": 3425, "verworfen": 79, "anteil": 2.31,
    "aufloesung": "1920x1080", "tempo": 1,
})
pruefe("traegt Datum UND Uhrzeit",
       z[:4].isdigit() and z[10] == " " and z[13] == ":",
       "ohne Datum ist eine Zeile in einem 3-Tage-Protokoll wertlos")
pruefe("  nennt den Sender", "Bibel TV" in z)
pruefe("  und ist eine einzige Zeile", "\n" not in z,
       "sonst bricht jede Auswertung mit grep")

for feld in ("bereit=", "puffer=", "stock=", "bilder=", "verworfen="):
    pruefe("  enthaelt %s" % feld, feld in z)

pruefe("Schluessel=Wert, damit grep damit arbeiten kann",
       z.count("=") >= 5)

print()
print("Was die Box dazu beitraegt")
for feld in ("last=", "ffmpeg=", "ram="):
    pruefe("  %s" % feld, feld in z,
           "ohne die Zahlen der Box steht die Ursache nicht daneben")
pruefe("  getrennt vom Rest durch einen Strich", "|" in z,
       "damit zu sehen ist, was die Seite meldet und was die Box misst")

print()
print("Besondere Zustaende sind sichtbar")
pruefe("Ruhe",
       "RUHE" in diagnose.zeile_bauen({"sender": "-", "ruhe": True}))
pruefe("kein Bild",
       "KEIN-BILD" in diagnose.zeile_bauen({"sender": "x",
                                            "kein_bild": True}))
pruefe("Umleiter",
       "umleiter" in diagnose.zeile_bauen({"sender": "BILD TV",
                                           "umleiter": True}))
pruefe("abweichendes Tempo",
       "tempo=1.05" in diagnose.zeile_bauen({"sender": "x", "tempo": 1.05}),
       "der Orks-Ton kam von einem veraenderten Tempo")
pruefe("  normales Tempo steht NICHT da",
       "tempo=" not in diagnose.zeile_bauen({"sender": "x", "tempo": 1}),
       "eine Zeile, in der alles steht, liest niemand")

print()
print("Eine leere Meldung darf nicht abstuerzen")
try:
    diagnose.zeile_bauen({})
    pruefe("leeres Woerterbuch ergibt eine Zeile", True)
except Exception as f:                      # noqa: BLE001
    pruefe("leeres Woerterbuch ergibt eine Zeile", False, str(f))

print()
print("Der schlechteste Wert, nicht der letzte")
tvjs = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js").read_text(
    encoding="utf-8")
pruefe("die Seite misst oefter als sie meldet",
       "TAKT_MS: 2000" in tvjs and "MELDE_MS: 20000" in tvjs,
       "sonst rutscht ein kurzer Aussetzer durch")
pruefe("  der kleinste Puffer wird behalten",
       "rest < this.puffer" in tvjs)
pruefe("  der niedrigste Bereitschaftsgrad auch",
       "v.readyState < this.bereit" in tvjs)
pruefe("  Stockungen werden gezaehlt",
       "this.stockungen += 1" in tvjs,
       "readyState unter 3 oder ein leerer Puffer")
pruefe("  im Ruhezustand zaehlt nichts als Stockung",
       "!schlaeft && !v.paused" in tvjs,
       "eine schlafende Box stockt nicht, sie schlaeft")
pruefe("  nach jeder Meldung faengt der Zeitraum neu an",
       "this.bereit = null;" in tvjs and "this.stockungen = 0;" in tvjs,
       "sonst beschreibt Zeile 300 noch den Aussetzer von Zeile 1")

print()
print("Acht Wochen, und keine volle Platte")
# Hier standen bis zum 22.12.2026 drei Tage - der urspruengliche
# Wunsch war "immer die letzten 3 Tage". Am selben Tag hat der
# Anwender daraus eine Regel fuer alles gemacht: "alle Protokolle und
# logs sollen maximal 8 wochen aufgehoben und dann durch den jeweils
# neusten eintrag ueberschrieben werden". Der TAGESSCHNITT bleibt -
# wer hier sucht, sucht einen bestimmten Tag -, nur die Anzahl geht
# von 3 auf 56. Acht Wochen unkomprimiert waeren bei gemessenen
# 500 KB am Tag rund 28 MB, deshalb jetzt mit compress; delaycompress
# haelt die juengsten lesbar, und in denen sucht man.
lr = (WURZEL / "box" / "logrotate-pluggytv").read_text(encoding="utf-8")
teil = lr[lr.index("/home/pluggy/diagnose.log"):]
pruefe("taeglich gedreht", "daily" in teil,
       "mit 'weekly' waere die Aufbewahrung nicht in Tagen ausgedrueckt")
pruefe("  56 Stuecke = acht Wochen", "rotate 56" in teil)
pruefe("  gepackt, aber die juengsten lesbar",
       "compress" in teil and "delaycompress" in teil,
       "acht Wochen unkomprimiert waeren rund 28 MB")
pruefe("  copytruncate, weil mit >> geschrieben wird",
       "copytruncate" in teil,
       "ohne das schreibt der Server in die umbenannte Datei weiter")
pruefe("eine Haertegrenze, falls logrotate ausfaellt",
       diagnose.HOECHSTGROESSE > 0 and "HOECHSTGROESSE" in
       (WURZEL / "pluggytv" / "diagnose.py").read_text(encoding="utf-8"),
       "ein Diagnosewerkzeug, das die Platte fuellt, ist ein schlechter Scherz")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sWas gestern stockte, steht morgen noch da." % chr(10))
