"""Eine Meldung des Servers darf keinen Befehl verschlucken.

    python tests/test_befehlsnamen.py

Die Portalseite verteilt eingehende Nachrichten so:

    if      (msg.t === "play")   play(...)
    else if (msg.t === "scan")   ...
    ...
    else if (actions[msg.t])     actions[msg.t]()

Die namentlichen Zweige kommen ZUERST. Heisst eine Meldung des Servers
wie eine Aktion, erreicht der Befehl die Aktion nie.

Genau das ist am 09.12.2026 passiert. Der Ausschaltknopf schickt
{t:"tv", action:"ruhe"}, der Server reicht das als {t:"ruhe"} weiter -
und eine Stunde zuvor war eine Zustandsmeldung mit demselben Namen
dazugekommen:

    else if (msg.t === "ruhe") ruheAnwenden(msg.on);

Ohne "on" wurde daraus ruheAnwenden(false), also "Zustand bleibt wie
er ist", also ein wortloses return. Der Knopf war tot.

UND ZWAR LAUTLOS. remote.js schickt bei einer Absage die Ersatztaste,
dieser Knopf hat keine, und hier kam nicht einmal eine Absage - die
Nachricht wurde ja zugestellt und nur falsch behandelt. Im Protokoll
stand nichts. Der Anwender merkte es, nicht die Technik.

Die Meldung heisst jetzt "ruhe-stand". Damit das so bleibt, prueft
diese Datei die Namen gegeneinander.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


TV_JS = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js").read_text(
    encoding="utf-8")
SERVER = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")


def aktionen() -> set[str]:
    """Die Namen aus dem actions-Block von tv.js.

    Geschnitten wird von "const actions = {" bis zur Zeile, die den
    Block schliesst - erkennbar an "};" ganz links in der Einrueckung
    des Blocks selbst.
    """
    anfang = TV_JS.index("const actions = {")
    rest = TV_JS[anfang:]
    ende = rest.index("\n  };")
    block = rest[:ende]
    # Methodenkurzform auf der Ebene des Blocks: vier Leerzeichen,
    # optional "async", dann Name und Klammer.
    return set(re.findall(r"^    (?:async\s+)?(\w+)\s*\(", block, re.MULTILINE))


def namentliche_zweige() -> set[str]:
    """Alles, was tv.js mit msg.t === "..." selbst abfaengt."""
    return set(re.findall(r'msg\.t\s*===\s*"([^"]+)"', TV_JS))


def gesendete_meldungen() -> set[str]:
    """Feste Namen, die der Server an die PORTALSEITEN schickt.

    Nur broadcast() - das geht an die Portalseiten. _send_json()
    antwortet dem Telefon, das gerade gefragt hat, und dessen
    Nachrichten ("status", "clip", "app", "display", "video") behandelt
    remote.js, nicht tv.js. Die zaehlen hier nicht mit; mein erster
    Versuch warf beides zusammen und meldete drei Fehlalarme.
    """
    return set(re.findall(r'broadcast\(\{\s*"t":\s*"([^"]+)"', SERVER))


A = aktionen()
Z = namentliche_zweige()
M = gesendete_meldungen()

print("--- Was gefunden wurde ---")
print("  %d Aktionen:        %s" % (len(A), ", ".join(sorted(A))))
print("  %d eigene Zweige:   %s" % (len(Z), ", ".join(sorted(Z))))
print("  %d feste Meldungen: %s" % (len(M), ", ".join(sorted(M))))

print()
print("--- Die Namen duerfen sich nicht ueberschneiden ---")
pruefe("es wurden ueberhaupt Aktionen gefunden", len(A) >= 8, str(sorted(A)))
pruefe("'ruhe' ist eine Aktion", "ruhe" in A, str(sorted(A)))
pruefe("'tonneu' auch", "tonneu" in A)

doppelt = A & Z
pruefe("KEIN eigener Zweig heisst wie eine Aktion", not doppelt,
       "doppelt vergeben: %s" % ", ".join(sorted(doppelt)))

pruefe("die Zustandsmeldung heisst 'ruhe-stand'", "ruhe-stand" in Z, str(sorted(Z)))
pruefe("und eben NICHT 'ruhe'", "ruhe" not in Z)

print()
print("--- Und der Server schickt nichts, was niemand kennt ---")
# Die Aktionen kommen ueber broadcast({"t": action}) herein, also
# dynamisch - deshalb zaehlen hier nur die festen Namen.
unbekannt = {n for n in M if n not in Z and n not in A}
pruefe("jede feste Meldung an das Portal wird dort behandelt",
       not unbekannt, "unbehandelt: %s" % ", ".join(sorted(unbekannt)))

print()
print("--- Und der Selbsttest sieht sie alle ---")
#
# Der Selbsttest sucht die Aktionen mit einem eigenen Suchmuster.
# Am 12.12.2026 las es "async" nicht mit und meldete deshalb den
# Ausschaltknopf als tot: "data-tv=ruhe kennt weder tv.js noch gibt
# es eine Ersatztaste". Er kannte sie sehr wohl - sie heisst nur
# "async ruhe()".
#
# Ein Fehlalarm im Gesundheitsbericht ist fast schlimmer als ein
# uebersehener Fehler: Man gewoehnt sich daran, ihn wegzulesen.
selbsttest = (WURZEL / "pluggytv" / "selftest.py").read_text(
    encoding="utf-8")
pruefe("der Selbsttest liest auch wartende Aktionen",
       "(?:async" in selbsttest,
       "ohne das bleibt jede Aktion mit async davor unsichtbar")

# Und die Gegenprobe am echten Code: Welche Aktion wuerde das
# Muster des Selbsttests uebersehen?
muster = re.compile(r"^    (?:async\s+)?(\w+)\(\)", re.M)
ab = TV_JS.find("const actions = {")
sichtbar = set(muster.findall(TV_JS[ab:]))
uebersehen = sorted(A - sichtbar)
pruefe("  und findet damit jede Aktion aus tv.js",
       not uebersehen,
       "unsichtbar: " + ", ".join(uebersehen))
if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sKein Name ist zweimal vergeben - kein Befehl wird verschluckt."
      % chr(10))
