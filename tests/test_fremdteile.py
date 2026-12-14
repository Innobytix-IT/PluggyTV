"""Die Teile, die keinem Paket gehoeren - und still verschwinden koennen.

    python tests/test_fremdteile.py

Zwei Dinge dieser Box kommen weder aus Debian noch aus einem Paket:
die DVB-Firmware (dvb-demod-si2168-*.fw, die Debian aus
Lizenzgruenden nicht paketiert) und der WLAN-Treiber aic8800, ein
DKMS-Modul. Der WLAN-Stick ist die einzige Netzverbindung der Box.

Geloescht werden koennen beide nicht - dpkg raeumt nur weg, was es
selbst installiert hat. Gefaehrlich ist etwas anderes:

  * Ein DKMS-Neubau, der nach einem Kernwechsel scheitert, faellt
    niemandem auf. Die Box laeuft weiter, bis jemand neu startet, und
    steht dann ohne Netz da.
  * Die Tuner-Firmware wird erst beim ERSTEN ABSTIMMEN angefordert.
    Ihr Verlust zeigt sich Wochen spaeter bei einem Suchlauf, der
    nichts findet.

WARUM DIESE DATEI EXISTIERT: Eine Pruefung, die auf einer gesunden Box
nur "ok" sagen kann, beweist nichts. Sie koennte genauso gut kaputt
sein, und es faellt erst auf, wenn man sie braucht. Hier bekommt sie
die Faelle vorgelegt, deren Antwort feststeht.

Siehe box/UMZUG-NACH-DEBIAN.md.
"""

import pathlib
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv.selftest import (FAIL, INFO, OK, WARN,      # noqa: E402
                               dkms_befunde)

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-56s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


LAEUFT = "6.8.12-43-pve"

print("Der Normalfall")
b = dkms_befunde("aic8800/1.0.0, %s, x86_64: installed" % LAEUFT, LAEUFT)
pruefe("ein Modul fuer den laufenden Kern ist in Ordnung",
       len(b) == 1 and b[0][0] is OK, repr(b))

print()
print("Der stille Fall, auf den es ankommt")
b = dkms_befunde("aic8800/1.0.0, 6.1.0-21-amd64, x86_64: installed", LAEUFT)
pruefe("gebaut fuer einen ANDEREN Kern faellt auf",
       len(b) == 1 and b[0][0] is FAIL, repr(b))
pruefe("  und zwar als Fehler, nicht als Hinweis",
       b[0][0] is FAIL,
       "ohne WLAN ist die Box nach dem Neustart nicht erreichbar")
pruefe("  die Meldung nennt beide Kerne",
       LAEUFT in b[0][3] and "6.1.0-21-amd64" in b[0][3], repr(b[0][3]))
pruefe("  und sagt, wie man es behebt",
       "dkms autoinstall" in b[0][3], repr(b[0][3]))
pruefe("  und warum es hier besonders weh tut",
       "Netzverbindung" in b[0][3],
       "aic8800 ist nicht irgendein Modul")

print()
print("Ein anderes Modul waere nicht so schlimm")
b = dkms_befunde("irgendwas/2.0, 6.1.0-21-amd64, x86_64: installed", LAEUFT)
pruefe("ein fremdes Modul gibt nur eine Warnung",
       b[0][0] is WARN, repr(b))

print()
print("Mehrere Kerne, mehrere Module")
roh = ("aic8800/1.0.0, 6.1.0-21-amd64, x86_64: installed\n"
       "aic8800/1.0.0, %s, x86_64: installed\n"
       "zfs/2.2.2, %s, x86_64: installed\n" % (LAEUFT, LAEUFT))
b = dkms_befunde(roh, LAEUFT)
pruefe("zwei Module werden einzeln beurteilt", len(b) == 2, repr(b))
pruefe("  aic8800 ist in Ordnung - es gibt ja einen passenden Eintrag",
       [x for x in b if "aic8800" in x[1]][0][0] is OK, repr(b))
pruefe("  zfs ebenso", [x for x in b if "zfs" in x[1]][0][0] is OK, repr(b))

print()
print("Grenzfaelle")
pruefe("leere Ausgabe ist kein Fehler",
       dkms_befunde("", LAEUFT)[0][0] is INFO)
pruefe("  Leerzeilen stoeren nicht",
       dkms_befunde("\n\n  \n", LAEUFT)[0][0] is INFO)
b = dkms_befunde("aic8800/1.0.0, %s, x86_64: built" % LAEUFT, LAEUFT)
pruefe("nur gebaut, aber nicht eingespielt, zaehlt nicht als fertig",
       b[0][0] is FAIL,
       "'built' heisst, das Modul liegt noch nicht am Platz")

print()
print("Der Abschnitt haengt im Selbsttest")
st = (WURZEL / "pluggytv" / "selftest.py").read_text(encoding="utf-8")
pruefe("check_fremdteile ist angemeldet",
       '_sicher("Fremdteile", check_fremdteile)' in st)
pruefe("  er sucht nach der Tuner-Firmware",
       "dvb-demod-si2168-*.fw" in st)
pruefe("  und nennt den Weg zurueck",
       "Fremdteile-Box" in st,
       "ohne Hinweis sucht der Leser die Dateien vergeblich")
pruefe("  auf Nicht-Linux haelt er den Mund",
       'sys.platform.startswith("linux")' in st)

print()
print("Die Firmware, ohne die es kein Bild gibt")
# Am 14.12.2026 auf der Box nachgesehen: GENAU diese Dateien fordert der
# Kern beim Start an. Sie gehoerten alle pve-firmware - das Paket
# ersatzlos zu entfernen haette den Fernseher schwarz gemacht.
for datei in ("radeon/mullins_ce.bin", "radeon/mullins_rlc.bin",
              "radeon/bonaire_uvd.bin", "radeon/BONAIRE_vce.bin"):
    pruefe("  %s wird geprueft" % datei, datei in st,
           "fehlt sie, bleibt der Fernseher beim naechsten Start schwarz")
pruefe("  BONAIRE_vce gross geschrieben",
       "BONAIRE_vce.bin" in st and "bonaire_vce.bin" not in st,
       "die Datei heisst wirklich so - Linux unterscheidet Gross und Klein")
pruefe("  ein Fehlen ist ein Fehler, kein Hinweis",
       '"Grafik-Firmware fehlt"' in st and st.index("FAIL, \"Grafik-Firmware fehlt") > 0,
       "schwarzer Fernseher ist kein Hinweis")
pruefe("  und der Weg zurueck steht dabei",
       "firmware-amd-graphics" in st)

print()
print("Eingespielt, aber nicht gebaut - die stille Luecke seit dem 14.12.2026")
# Solange "apt-mark hold" auf dem Kern lag, kam gar kein neuer. Seit der
# Halt gelockert ist, kann einer ankommen, ohne gestartet zu werden -
# und ein gescheiterter Neubau bliebe unsichtbar, weil der LAUFENDE Kern
# sein Modul ja noch hat.
GEBAUT = "aic8800/1.0.0, %s, x86_64: installed" % LAEUFT

b = dkms_befunde(GEBAUT, LAEUFT, [LAEUFT])
pruefe("nur der laufende Kern da: keine Warnung",
       len(b) == 1 and b[0][0] is OK, repr(b))

b = dkms_befunde(GEBAUT, LAEUFT, [LAEUFT, "6.1.0-59-amd64"])
zusatz = [x for x in b if "ohne Bau" in x[1]]
pruefe("ein eingespielter Kern ohne Modul faellt auf", len(zusatz) == 1, repr(b))
pruefe("  der laufende bleibt trotzdem in Ordnung",
       [x for x in b if x[1] == "DKMS aic8800"][0][0] is OK, repr(b))
pruefe("  die Meldung nennt den Kern beim Namen",
       "6.1.0-59-amd64" in zusatz[0][2], repr(zusatz))
pruefe("  und sagt, wie man ihn nachbaut",
       "dkms autoinstall -k 6.1.0-59-amd64" in zusatz[0][3], repr(zusatz))
pruefe("  und warum es hier besonders weh tut",
       "ohne Netz" in zusatz[0][3], repr(zusatz))
pruefe("  es ist eine Warnung, kein Fehler - die Box laeuft ja",
       zusatz[0][0] is WARN, repr(zusatz))

b = dkms_befunde(GEBAUT + chr(10) + "aic8800/1.0.0, 6.8.12-43-pve, x86_64: installed",
                 LAEUFT, [LAEUFT, "6.8.12-43-pve"])
pruefe("der Rueckweg-Kern ist gebaut und schweigt",
       len(b) == 1 and b[0][0] is OK, repr(b))

b = dkms_befunde("aic8800/1.0.0, %s, x86_64: built" % LAEUFT, LAEUFT,
                 [LAEUFT, "6.1.0-59-amd64"])
pruefe("\"built\" ohne \"installed\" zaehlt nicht als gebaut",
       any("ohne Bau" in x[1] for x in b), repr(b))

b = dkms_befunde(GEBAUT, LAEUFT, None)
pruefe("ohne Kernliste verhaelt es sich wie bisher",
       len(b) == 1 and b[0][0] is OK, repr(b))

print()
print("Wem gehoert die Datei?")
pruefe("  dpkg -S wird gefragt", '"dpkg", "-S"' in st,
       "eine Datei ohne Paket ist nicht kaputt, sondern unsichtbar")
pruefe("  fehlendes dpkg bricht nicht ab",
       "break                       # kein dpkg" in st,
       "auf einem Rechner ohne dpkg ist die Frage nicht stellbar, "
       "kein Grund fuer einen Fehlbefund")
pruefe("  Herrenloses ist ein Hinweis, kein Fehler",
       'INFO, "Ohne Paket"' in st,
       "die aic8800-Firmware gehoert absichtlich keinem Paket")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sEin stiller Fehlschlag wird ein sichtbarer." % chr(10))
