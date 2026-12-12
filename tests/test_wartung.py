"""Was ein Geraet braucht, das jahrelang allein im Wohnzimmer steht.

    python tests/test_wartung.py

Bei der Gesamtpruefung am 12.12.2026 kamen drei Dinge heraus, die
nichts mit Fernsehen zu tun haben und trotzdem ueber Jahre
entscheiden, ob die Box laeuft:

  * Eine tote fstab-Zeile kostete bei jedem Start 90 Sekunden.
  * Protokolle wuchsen ohne Grenze - journald hielt 649 MB.
  * Der eigene Gesundheitsbericht gab auf der Box zwei Hinweise, die
    dort falsch sind.

Der dritte Punkt ist der heimtueckischste: Ein Bericht, der falsche
Hinweise gibt, erzieht seinen Leser zum Wegsehen. Danach faellt auch
der echte Fehler nicht mehr auf.
"""

import pathlib
import re
import sys

WURZEL = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

fehler = []


def pruefe(was, bedingung, hinweis=""):
    print("  %-56s %s" % (was, "ok" if bedingung else "FEHLER"))
    if not bedingung:
        fehler.append("%s%s" % (was, (" - " + hinweis) if hinweis else ""))


print("Die Protokolle haben eine Grenze")
dreh = (WURZEL / "box" / "logrotate-pluggytv")
pruefe("es gibt eine Rotationsregel", dreh.is_file(), str(dreh))
inhalt = dreh.read_text(encoding="utf-8") if dreh.is_file() else ""

pruefe("  sie erfasst das Serverprotokoll", "pluggytv.log" in inhalt)
pruefe("  und das des Browsers", "chrome.log" in inhalt)
pruefe("  sie benutzt copytruncate", "copytruncate" in inhalt,
       "die Protokolle werden mit >> geschrieben - die Schreibenden "
       "halten die Datei offen und erfahren vom Umbenennen nichts")
pruefe("  es gibt eine Hoechstgroesse",
       re.search(r"maxsize\s+\d+M", inhalt) is not None)
pruefe("  und eine Zahl aufzubewahrender Stuecke",
       re.search(r"rotate\s+\d+", inhalt) is not None)
pruefe("  sie laeuft als pluggy, nicht als root", "su pluggy pluggy" in inhalt,
       "sonst gehoeren die gedrehten Dateien hinterher root")

jrn = (WURZEL / "box" / "journald" / "pluggytv.conf")
pruefe("das Systemprotokoll ist gedeckelt", jrn.is_file())
if jrn.is_file():
    j = jrn.read_text(encoding="utf-8")
    treffer = re.search(r"SystemMaxUse=(\d+)M", j)
    pruefe("  mit einer Zahl, die auf die Platte passt",
           treffer is not None and int(treffer.group(1)) <= 1000,
           "ohne Grenze nimmt journald 10 % der Platte - hier 11 GB")

print()
print("Der Gesundheitsbericht stimmt auf der eigenen Plattform")
st = (WURZEL / "pluggytv" / "selftest.py").read_text(encoding="utf-8")
au = (WURZEL / "pluggytv" / "autostart.py").read_text(encoding="utf-8")

pruefe("dxcam wird nur unter Windows verlangt",
       'if sys.platform == "win32" else None' in st,
       "auf der Box scheitert 'pip install dxcam' schon beim Bauen - "
       "ein Hinweis, den niemand befolgen kann")
pruefe("  auch der Rat bei langsamer Aufnahme",
       st.count('sys.platform == "win32"') >= 2)

pruefe("die X-Sitzung zaehlt als Autostart", "_x_sitzung" in au,
       "die Box startet ueber .bash_profile -> startx -> .xinitrc, "
       "nicht ueber einen systemd-Dienst")
# Nur innerhalb von _linux_status() nachsehen: Der Satz "Kein Autostart
# eingerichtet" steht auch in der Erklaerung von _x_sitzung(), und die
# kommt vorher. Ein Suchlauf ueber die ganze Datei faellt darauf herein.
_anfang = au.find("def _linux_status()")
_ende = au.find("def ", _anfang + 10)
_rumpf = au[_anfang:_ende]
pruefe("  und wird vor dem Urteil gefragt",
       0 <= _rumpf.find("_x_sitzung()")
       < _rumpf.find('Result(False, "Kein Autostart eingerichtet")'),
       "sonst steht das Urteil, bevor nachgesehen wurde")
pruefe("  sie prueft beide Haelften des Weges",
       ".xinitrc" in au and "startx" in au,
       "eine .xinitrc, die niemand ruft, startet nichts")

print()
print("Der Browser wirbt nicht auf dem Fernseher")
#
# Am 12.12.2026 stand nach einem Neustart Chromes eigene Werbeseite auf
# dem Fernseher - "The browser that gets more done", mit Download-Knopf.
# Das Portal lief dahinter, aber davor lag eine Seite, die niemand
# bestellt hatte.
#
# Auf einem Fernsehgeraet ist das nicht nur haesslich: Es gibt keine
# Maus, keine Tastatur und keinen Weg, sie wegzuklicken.
import json as _json
rl = (WURZEL / "box" / "chrome-richtlinie" / "pluggytv.json")
pruefe("es gibt eine Richtliniendatei fuer Chrome", rl.is_file())
if rl.is_file():
    r = _json.loads(rl.read_text(encoding="utf-8"))
    pruefe("  sie ist gueltiges JSON", isinstance(r, dict))
    for schluessel, erwartet in (
            ("PromotionalTabsEnabled", False),
            ("WelcomePageOnOSUpgradeEnabled", False),
            ("DefaultBrowserSettingEnabled", False)):
        pruefe("  %s = %s" % (schluessel, erwartet),
               r.get(schluessel) is erwartet,
               "steht auf " + repr(r.get(schluessel)))
    pruefe("  und sie erklaert sich selbst",
           "_kommentar" in r and len(r["_kommentar"]) > 3,
           "eine Richtlinie ohne Begruendung wird beim naechsten "
           "Aufraeumen geloescht")

print()
print("Das Stilllegen von Proxmox sperrt niemanden aus")
#
# Am 12.12.2026 ist genau das passiert. Auf Proxmox-Systemen ist
# /root/.ssh/authorized_keys ein Verweis nach /etc/pve/priv/ - und
# /etc/pve stellt pve-cluster bereit. Dienst gestoppt, Verweis ins
# Leere, kein Schluessel mehr fuer sshd. Die Box lief weiter, der
# Fernseher zeigte Bild, nur herein kam niemand.
#
# Herausgeholfen hat eine Tastatur am Geraet, ein Start mit
# init=/bin/bash und ein neues Wurzelpasswort.
sk = (WURZEL / "box" / "proxmox-stilllegen.sh")
pruefe("es gibt ein Skript dafuer", sk.is_file())
s = sk.read_text(encoding="utf-8") if sk.is_file() else ""

pruefe("  es rettet die Schluesseldatei", "schluessel_retten" in s)
_rett = s.find("schluessel_retten()")
_ruf = s.find("if ! schluessel_retten; then")
_stop = s.find("systemctl stop")
pruefe("  und zwar BEVOR etwas gestoppt wird",
       0 < _ruf < _stop,
       "danach waere der Schluessel schon unerreichbar")
pruefe("  bricht es ab, wenn das Retten scheitert",
       "ABGEBROCHEN" in s and "exit 1" in s,
       "lieber nichts tun als den Zugang kappen")
pruefe("  es gibt einen Rueckweg", "zurueckholen" in s)
# Nach Befehlen fragen, nicht nach Woertern: Im Skript steht
# erklaerend, warum "apt purge proxmox-ve" hier NICHT gemacht wird -
# und ein Suchlauf ueber den ganzen Text faellt auf die eigene
# Begruendung herein.
_befehle = [z.strip() for z in s.splitlines()
            if z.strip() and not z.strip().startswith("#")]
pruefe("  und es ruehrt die Pakete nicht an",
       not any("apt " in z or "dpkg " in z for z in _befehle),
       "die Box startet ueber den UEFI-Eintrag proxmox und laeuft auf "
       "einem Proxmox-Kern - ein Fehlschlag waere nur mit Tastatur am "
       "Geraet zu beheben")

print()
print("Die Selbstpruefung sieht jede Aktion")
pruefe("sie liest auch wartende Aktionen", "(?:async" in st,
       "sonst meldet sie gesunde Knoepfe als tot - am 12.12.2026 traf "
       "es den Ausschaltknopf")

if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sProtokolle gedeckelt, Bericht ehrlich." % chr(10))
