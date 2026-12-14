"""Das Einrichtungsskript fuer eine leere Box - prueft, was pruefbar ist.

    python tests/test_einrichten.py

box/einrichten.sh laesst sich hier nicht ausfuehren: Es braucht root,
Debian und eine leere Maschine. Pruefbar ist aber alles, was sich aus
der Datei selbst ergibt - und genau dort steckten die Fehler.

WAS DER TROCKENLAUF AM 14.12.2026 AUFDECKTE

  * box/openbox-medientasten.xml ist ein SCHNIPSEL von 577 Bytes, das
    vor </keyboard> eingesetzt gehoert. Der erste Entwurf kopierte es
    schlicht ueber die rc.xml der Box - 25 KB vollstaendige
    Konfiguration. Das haette openbox zerstoert.
  * box/chrome-richtlinie und box/journald sind ORDNER, keine Dateien.
  * Der Schutz vor dem Ueberschreiben einer laufenden Installation
    fragte nach $ZIEL/.git - die Box traegt aber nur das
    Anwendungspaket, keinen Git-Baum. Er haette nicht gegriffen.

Alle drei waeren auf der ersten neuen Box aufgefallen, und zwar als
kaputte Box. Darum stehen sie hier.
"""

import pathlib
import re
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
SKRIPT = WURZEL / "box" / "einrichten.sh"
fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-56s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append(was + (" - " + hinweis if hinweis else ""))


print("Gibt es das Skript ueberhaupt?")
pruefe("box/einrichten.sh liegt im Projekt", SKRIPT.is_file())
if not SKRIPT.is_file():
    sys.exit(1)
text = SKRIPT.read_text(encoding="utf-8")
pruefe("  es ist ausfuehrbar markiert oder zumindest ein bash-Skript",
       text.startswith("#!/bin/bash"))
pruefe("  keine CRLF-Zeilenenden", "\r" not in text,
       "bash bricht sonst mit \"$'\\r': command not found\" ab - "
       "dieselbe Falle wie bei den anderen Skripten dieses Projekts")

print()
print("Jede Datei, die es ablegen will, muss es auch geben")
# Genau hier lagen zwei der drei Fehler: chrome-richtlinie und journald
# sind Ordner, nicht Dateien.
quellen = re.findall(r"^ablegen\s+(box/\S+)", text, re.M)
pruefe("mindestens zehn Dateien werden abgelegt", len(quellen) >= 10,
       repr(quellen))
for q in quellen:
    pfad = WURZEL / q
    pruefe("  %s" % q, pfad.is_file(),
           "fehlt, oder ist ein Ordner statt einer Datei")

print()
print("Der Schnipsel wird eingesetzt, nicht darueberkopiert")
pruefe("openbox-medientasten.xml wird NICHT mit ablegen kopiert",
       "ablegen box/openbox-medientasten.xml" not in text,
       "das haette die 25-KB-rc.xml der Box durch 577 Bytes ersetzt")
pruefe("  stattdessen wird vor </keyboard> eingesetzt",
       "</keyboard>" in text and "rfind" in text)
pruefe("  und vorher geprueft, ob es schon drinsteht",
       'grep -q "lautstaerke.sh"' in text,
       "sonst stehen die Tasten nach dem zweiten Lauf doppelt drin")
pruefe("  die Vorlage kommt von openbox selbst",
       "/etc/xdg/openbox/rc.xml" in text)

schnipsel = (WURZEL / "box" / "openbox-medientasten.xml").read_text(encoding="utf-8")
pruefe("der Schnipsel ist wirklich nur ein Schnipsel",
       "<openbox_config" not in schnipsel and "<keybind" in schnipsel,
       "waere es eine vollstaendige Datei, waere Kopieren richtig")

print()
print("Eine laufende Installation wird nicht ueberschrieben")
pruefe("gefragt wird nach dem Inhalt, nicht nach .git",
       '[ -e "$ZIEL/pluggytv" ]' in text,
       "die Box traegt nur das Anwendungspaket - ein .git-Test griffe nie")
pruefe("  und dann wird NICHT angefasst",
       "ich fasse es NICHT an" in text)

print()
print("Firmware wird geprueft, nicht mitgeliefert")
pruefe("kein dvb-demod-Blob im Projekt",
       not list(WURZEL.rglob("dvb-demod-*.fw")),
       "fuer diese Dateien gibt es keine dokumentierte Weitergabeerlaubnis")
pruefe("das Skript sagt, was die Hardware verlangt",
       "luecken_der_hardware" in text)
pruefe("  und fragt nur nach DVB",
       "luecken_der_hardware(nur_dvb=True)" in text,
       "sonst meldet es drei Dateien des WLAN-Treibers, die dieser gar "
       "nicht braucht - das WLAN laeuft nachweislich ohne sie")
pruefe("  und erklaert, warum sie fehlen duerfen",
       "Weitergabeerlaubnis" in text)

print()
print("Wiederholbar und vorsichtig")
pruefe("es gibt einen Trockenlauf", "--trocken" in text)
pruefe("  und der veraendert nichts", "[waere]" in text)
pruefe("ueberschriebene Dateien werden gesichert",
       ".vor-einrichten" in text)
pruefe("es besteht auf root", 'id -u)" = 0' in text)
pruefe("  und auf Debian", "debian|raspbian" in text)
pruefe("eine schon eingerichtete Box wird erkannt",
       "schon eingerichtet" in text)
pruefe("  und dann wird nachgefragt", 'antwort" = "JA"' in text)

print()
print("Was es bewusst NICHT tut, steht auch drin")
for was in ("WLAN", "BIOS", "Firmware"):
    pruefe("  %s wird als Handarbeit benannt" % was,
           was.lower() in text.lower().split("Das Skript ist")[0].lower(),
           "wer das Skript liest, soll die Luecken kennen")

print()
print("Die Anleitung dazu")
doku = WURZEL / "box" / "NEUE-BOX.md"
pruefe("box/NEUE-BOX.md liegt daneben", doku.is_file())
if doku.is_file():
    d = doku.read_text(encoding="utf-8")
    pruefe("  sie sagt, dass es nie auf leerer Hardware lief",
           "nie gelaufen" in d or "noch nie" in d,
           "eine ungetestete Anleitung, die sich getestet gibt, ist "
           "schlimmer als gar keine")
    pruefe("  sie warnt vor dem BIOS-Passwort",
           "Passwort" in d and "Jumper" in d)
    pruefe("  sie nennt den Desktop als Fehler bei der Installation",
           "Debian desktop environment" in d)
    pruefe("  und erklaert Chrome statt Chromium",
           "Chromium" in d and "/etc/opt/chrome" in d)

if fehler:
    print()
    for z in fehler:
        print("  [!!]  " + z)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEine leere Box findet ihren Weg." % chr(10))
