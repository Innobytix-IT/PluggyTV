"""Welche Adressen die Box von sich ankuendigt - und welche nicht.

    python tests/test_adressen.py

WAS AM 16.12.2026 AUFFIEL

Nach dem DSL-Ausfall bot /api/pairing zwei Adressen an:

    ["http://192.168.152.43:5000", "http://192.168.152.40:5000"]

Die zweite gehoerte zur Bruecke vmbr0, einem Rest aus der Proxmox-Zeit,
an der kein Kabel steckt. Gemessen: .43 antwortete in 0,09 s mit 302,
.40 gar nicht - HTTP 000 nach zwoelf Sekunden Wartezeit.

Mehrere Adressen anzukuendigen ist Absicht und bleibt es: Zieht man das
Kabel, faellt sonst ausgerechnet die Adresse der Standardroute weg. Falsch
ist nur, Adressen von Anschluessen anzubieten, die nachweislich unten sind.

ZWEI FALLEN, DIE HIER FESTGEHALTEN WERDEN

1. "ip ... show up" filtert die Bruecke NICHT weg. Sie ist verwaltungs-
   seitig oben, nur betrieblich tot: <NO-CARRIER,BROADCAST,MULTICAST,UP>.
   Gefragt ist operstate, nicht die Flagge.
2. operstate kennt mehr als up und down. Auf der Box meldet lo "unknown",
   und manche Tunnel tun das auch, obwohl sie arbeiten. Wer alles verwirft,
   was nicht "up" sagt, wirft Arbeitendes weg.

Die ip-Ausgabe unten ist nicht erfunden, sondern am 16.12.2026 auf der
Box abgelesen.

Ohne pytest, damit es ueberall laeuft, wo Python laeuft.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv import pairing          # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool) -> None:
    print("  [%s]  %s" % ("ok" if bedingung else "!!", name))
    if not bedingung:
        fehler.append(name)


#: Woertlich von der Box am 16.12.2026, 'ip -4 -o addr show scope global'.
ECHTE_AUSGABE = (
    "3: wlx8c772b020a4f    inet 192.168.152.43/24 brd 192.168.152.255 scope "
    "global dynamic noprefixroute wlx8c772b020a4f\\       valid_lft 856231sec "
    "preferred_lft 856231sec\n"
    "4: vmbr0    inet 192.168.152.40/24 scope global vmbr0\\       "
    "valid_lft forever preferred_lft forever\n"
)


class _Lauf:
    def __init__(self, ausgabe: str, rueck: int = 0) -> None:
        self.stdout, self.returncode = ausgabe, rueck


def spiele(ausgabe: str, zustaende: dict[str, str | None],
           rueck: int = 0) -> list[str]:
    """adressen_vom_system() mit untergeschobener Welt laufen lassen.

    ``zustaende`` bildet Anschlussnamen auf den Inhalt von operstate ab -
    oder auf None fuer "diese Datei gibt es nicht".
    """
    echt_run, echt_netz = pairing.subprocess.run, pairing.SYS_NETZ
    with tempfile.TemporaryDirectory() as ordner:
        for anschluss, stand in zustaende.items():
            if stand is None:
                continue
            ziel = Path(ordner) / anschluss
            ziel.mkdir(parents=True, exist_ok=True)
            (ziel / "operstate").write_text(stand + "\n", encoding="ascii")
        pairing.SYS_NETZ = ordner
        pairing.subprocess.run = lambda *a, **k: _Lauf(ausgabe, rueck)
        try:
            return pairing.adressen_vom_system()
        finally:
            pairing.subprocess.run = echt_run
            pairing.SYS_NETZ = echt_netz


print(__doc__.splitlines()[0])
print()

# --- Der Fall, der den Fehler ausgeloest hat ------------------------------
ergebnis = spiele(ECHTE_AUSGABE,
                  {"wlx8c772b020a4f": "up", "vmbr0": "down"})
pruefe("die lebende WLAN-Adresse bleibt", "192.168.152.43" in ergebnis)
pruefe("die tote Bruecke faellt weg", "192.168.152.40" not in ergebnis)
pruefe("und sonst steht nichts drin", ergebnis == ["192.168.152.43"])

# --- Die Falle mit "unknown" ----------------------------------------------
ergebnis = spiele(ECHTE_AUSGABE,
                  {"wlx8c772b020a4f": "unknown", "vmbr0": "unknown"})
pruefe("\"unknown\" gilt NICHT als unten",
       ergebnis == ["192.168.152.43", "192.168.152.40"])

# --- Keine Auskunft ist keine Anklage -------------------------------------
ergebnis = spiele(ECHTE_AUSGABE,
                  {"wlx8c772b020a4f": None, "vmbr0": None})
pruefe("fehlt operstate, bleibt die Adresse drin",
       ergebnis == ["192.168.152.43", "192.168.152.40"])

# --- Das Sicherheitsnetz ---------------------------------------------------
# Irrte sich die Pruefung, duerfte die Kopplungsanzeige nicht leer bleiben.
ergebnis = spiele(ECHTE_AUSGABE,
                  {"wlx8c772b020a4f": "down", "vmbr0": "down"})
pruefe("sind ALLE unten, wird trotzdem etwas angeboten", bool(ergebnis))
pruefe("naemlich beide, nicht nur eine",
       ergebnis == ["192.168.152.43", "192.168.152.40"])

# --- Was vorher schon galt, muss weiter gelten ----------------------------
ergebnis = spiele(
    "1: lo    inet 127.0.0.1/8 scope host lo\n"
    "3: wlan0    inet 10.0.0.5/24 scope global wlan0\n",
    {"lo": "unknown", "wlan0": "up"})
pruefe("127.* bleibt draussen", ergebnis == ["10.0.0.5"])

ergebnis = spiele(
    "3: wlan0    inet 10.0.0.5/24 scope global wlan0\n"
    "4: br0    inet 10.0.0.5/24 scope global br0\n",
    {"wlan0": "up", "br0": "up"})
pruefe("dieselbe Adresse zweimal zaehlt einmal", ergebnis == ["10.0.0.5"])

ergebnis = spiele("", {}, rueck=1)
pruefe("scheitert ip, gibt es nichts statt eines Absturzes", ergebnis == [])

# --- Der Helfer allein -----------------------------------------------------
echt_netz = pairing.SYS_NETZ
with tempfile.TemporaryDirectory() as ordner:
    (Path(ordner) / "tot").mkdir()
    (Path(ordner) / "tot" / "operstate").write_text("down\n", encoding="ascii")
    pairing.SYS_NETZ = ordner
    try:
        pruefe("_anschluss_unten erkennt \"down\"",
               pairing._anschluss_unten("tot") is True)
        pruefe("ein unbekannter Name ist kein Befund",
               pairing._anschluss_unten("gibtsnicht") is False)
        pruefe("ein leerer Name ist kein Befund",
               pairing._anschluss_unten("") is False)
        pruefe("ein Pfad greift nicht aus dem Verzeichnis heraus",
               pairing._anschluss_unten("../../etc") is False)
    finally:
        pairing.SYS_NETZ = echt_netz

# --- Die Begruendung muss im Quelltext stehen bleiben ---------------------
_q = (Path(__file__).resolve().parent.parent / "pluggytv" / "pairing.py"
      ).read_text(encoding="utf-8")
pruefe("die Flaggen-Falle ist im Quelltext erklaert", "NO-CARRIER" in _q)
pruefe("und die unknown-Falle auch", "unknown" in _q)

print()
if fehler:
    print("%d Fehler:" % len(fehler))
    for z in fehler:
        print("  [!!]  " + z)
    sys.exit(1)
print("Die Box kuendigt nur an, was sie auch bedienen kann.")
