"""Wann ein Sender "gut" heissen darf - und wann das eine Luege waere.

    python tests/test_signalurteil.py

Am 24.10.2026 blieb der franzoesische Sender TF1 auf dem Fernseher grau,
obwohl der Suchlauf seine Frequenz mit "gut - traegt ein stabiles Bild"
bewertet hatte. Die Verarbeitungskette war in Ordnung: sie lieferte
gemessene 5,31 MBit/s an den Abspieler. Nur waren die Daten darin kaputt -
ffmpeg meldete "Missing reference picture" und "cabac decode failed" im
Sekundentakt.

Drei Fehler steckten in der Auswertung, und jeder einzelne hat an diesem
Tag eine falsche Antwort erzeugt:

1. Sie nahm die LETZTE Statuszeile. Auf 506 MHz schwankte die
   Paketfehlerrate zwischen 0 und 109x10^-3, und die letzte Zeile meldete
   zufaellig 0. Jetzt zaehlt der schlechteste Moment.
2. Sie wertete auch Zeilen AUS DER ABSTIMMPHASE aus. Weil der schlechteste
   Wert zaehlt, griff sie sich genau deren Unsinn: 690 MHz bekam einmal
   "C/N 2.0 dB" und kurz darauf "20.5 dB", bei unveraenderter Antenne.
   Jetzt zaehlen nur eingerastete Zeilen.
3. Sie rechnete den Blockverlust je STATUSZEILE statt je Sekunde. dvbv5-zap
   schrieb in zwoelf Sekunden vier Zeilen - das vervierfachte jede Rate.
   Jetzt wird ueber die Uhr gerechnet.

Keine Antenne noetig: geprueft wird die Auswertung, nicht die Hardware.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.dvb import messwert_aus_text                   # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


def zeilen(*werte: tuple[float, int, str, str]) -> str:
    """Statuszeilen bauen, wie dvbv5-zap sie schreibt."""
    return "\n".join(
        "Lock   (0x1f) Signal= 62.46%% C/N= %sdB UCB= %s PER= %s Quality= %s"
        % (cn, ucb, per, guete)
        for cn, ucb, per, guete in werte)


# --- Der Fall, der alles ausgeloest hat ---------------------------------
#
# Wortgetreu die sechs Zeilen von 506 MHz, 24.10.2026 gegen 11:20 Uhr,
# gemessen waehrend TF1 auf dem Fernseher grau blieb. Zwoelf Sekunden lang.
# Die erste Zeile ist die EINSCHWINGZEILE: schon "Lock", aber die
# Schaetzung des Demodulators steht noch nicht. Sie gehoert verworfen.
tf1 = zeilen(( 2.00, 675097, "0",          "Good"),
             (19.02, 675097, "0",          "Good"),
             (18.73, 675104, "5.86x10^-3", "Good"),
             (18.59, 675220, "109x10^-3",  "Poor"),
             (19.49, 675266, "0",          "Good"),
             (19.05, 675296, "27.3x10^-3", "Ok"),
             (19.22, 675296, "0",          "Good"))

m = messwert_aus_text(506_000_000, tf1, 12.0)
pruefe("TF1 auf 506 MHz heisst jetzt gestoert",
       m.urteil.startswith("gestoert"), m.urteil)
pruefe("die schlechteste Paketfehlerrate zaehlt, nicht die letzte",
       m.per is not None and abs(m.per - 0.109) < 1e-9, repr(m.per))
pruefe("das schlechteste Urteil des Werkzeugs zaehlt",
       m.qualitaet == "Poor", repr(m.qualitaet))
pruefe("das niedrigste C/N zaehlt",
       m.cn_db is not None and abs(m.cn_db - 18.59) < 1e-9, repr(m.cn_db))
pruefe("aber nicht die Einschwingzeile mit ihren 2 dB",
       m.cn_db is not None and m.cn_db > 10, repr(m.cn_db))
pruefe("der UCB-Zuwachs wird gezaehlt, nicht der Stand",
       m.ucb_zuwachs == 199, repr(m.ucb_zuwachs))
pruefe("die Rate kommt von der Uhr, nicht von der Zahl der Zeilen",
       m.ucb_je_sekunde is not None
       and abs(m.ucb_je_sekunde - 199 / 12) < 1e-9, repr(m.ucb_je_sekunde))


# --- Zeilen aus der Abstimmphase zaehlen nicht mit -----------------------
#
# Vor dem Einrasten schreibt dvbv5-zap Zeilen ohne "Lock" und mit
# unsinnigen Zahlen darin. Wer den schlechtesten Wert nimmt, faellt genau
# darauf herein.
vorlauf = ("    (0x00) Signal= 1.00% C/N= 2.00dB UCB= 0 PER= 999x10^-3\n"
           + zeilen((21.0, 300, "0", "Good"),
                    (21.4, 300, "0", "Good")))
v = messwert_aus_text(690_000_000, vorlauf, 6.0)
pruefe("der Unsinn vor dem Einrasten faellt heraus",
       v.cn_db is not None and abs(v.cn_db - 21.0) < 1e-9, repr(v.cn_db))
pruefe("und das Urteil bleibt gut", v.urteil.startswith("gut"), v.urteil)


# --- Die Falle, die das alte Verfahren stellte ---------------------------
#
# Alles sauber bis auf einen einzigen Einbruch in der Mitte.
einbruch = zeilen((22.0, 1000, "0",         "Good"),
                  (14.0, 1900, "250x10^-3", "Poor"),
                  (22.0, 1900, "0",         "Good"))
pruefe("ein Einbruch in der Mitte genuegt fuer gestoert",
       messwert_aus_text(500_000_000, einbruch, 6.0).urteil.startswith(
           "gestoert"))


# --- UCB allein reicht ---------------------------------------------------
#
# PER meldet durchgehend 0 und das Werkzeug sagt "Good" - aber Bloecke
# gehen verloren. Jeder davon ist ein sichtbares Loch im Bild.
stiller_verlust = zeilen(( 2.0, 4000, "0", "Good"),
                         (21.0, 4000, "0", "Good"),
                         (21.0, 4055, "0", "Good"),
                         (21.0, 4120, "0", "Good"))
w = messwert_aus_text(500_000_000, stiller_verlust, 6.0)
pruefe("wachsender UCB allein genuegt fuer gestoert",
       w.urteil.startswith("gestoert"), w.urteil)
pruefe("und zwar mit dem richtigen Zuwachs", w.ucb_zuwachs == 120,
       repr(w.ucb_zuwachs))


# --- Der Unterschied zwischen stocken und unbrauchbar --------------------
#
# Am 24.10.2026 an derselben Antenne gemessen: eine Frequenz verlor rund
# einen halben Block je Sekunde, eine andere mehrere hundert. Das erste ist
# gelegentliches Stocken, das zweite ist kein Bild mehr - und wer eine
# Antenne ausrichtet, braucht genau diesen Unterschied.
stocken = zeilen(( 2.0, 5000, "0", "Good"),
                 (20.4, 5000, "0", "Good"),
                 (20.6, 5003, "0", "Good"),
                 (20.5, 5006, "0", "Good"))
s = messwert_aus_text(482_000_000, stocken, 12.0)
pruefe("wenige verlorene Bloecke heissen grenzwertig, nicht unbrauchbar",
       s.urteil.startswith("grenzwertig"), s.urteil)
pruefe("und die Rate wird je Sekunde gerechnet",
       s.ucb_je_sekunde is not None and abs(s.ucb_je_sekunde - 0.5) < 1e-9,
       repr(s.ucb_je_sekunde))

unbrauchbar = zeilen((15.2, 1000, "0", "Good"),
                     (15.9, 4600, "0", "Good"),
                     (15.5, 8200, "0", "Good"))
pruefe("viele verlorene Bloecke heissen weiterhin unbrauchbar",
       messwert_aus_text(650_000_000, unbrauchbar, 12.0).urteil.startswith(
           "gestoert"))


# --- Der Zaehler springt zurueck -----------------------------------------
#
# UCB laeuft nicht monoton: beim Neuabstimmen faengt er wieder von vorn an.
# Am 24.10.2026 stand er in einer Sitzung bei 743515 und kurz darauf bei
# 491. "Letzter minus erster" ergibt dann Unsinn. Gezaehlt werden nur
# echte Zuwaechse; ein Ruecksprung zaehlt als null.
neustart = zeilen((21.0, 743515, "0", "Good"),
                  (21.0,    491, "0", "Good"),
                  (21.0,    500, "0", "Good"),
                  (21.0,    510, "0", "Good"))
n = messwert_aus_text(594_000_000, neustart, 24.0)
pruefe("ein Ruecksprung des Zaehlers zaehlt nicht als Verlust",
       n.ucb_zuwachs == 19, repr(n.ucb_zuwachs))
pruefe("und ergibt ein brauchbares Urteil statt Unsinn",
       n.urteil.startswith("grenzwertig"), n.urteil)


# --- Was weiterhin gut sein darf -----------------------------------------
sauber = zeilen((22.4, 9000, "0", "Good"),
                (22.1, 9000, "0", "Good"),
                (22.8, 9000, "0", "Good"))
g = messwert_aus_text(618_000_000, sauber, 6.0)
pruefe("sauberer Empfang heisst weiterhin gut",
       g.urteil == "gut - traegt ein stabiles Bild", g.urteil)
pruefe("ohne Zuwachs bleibt der Zuwachs null", g.ucb_zuwachs == 0,
       repr(g.ucb_zuwachs))

# CN_GUT liegt bei 17 dB, CN_GRENZE bei 10. Dazwischen rastet der Tuner
# ein und liefert auch Daten, nur nicht zuverlaessig.
grenzwertig = zeilen((14.2, 7000, "0", "Good"),
                     (14.0, 7000, "0", "Good"))
pruefe("mittelmaessiges C/N ohne Fehler bleibt grenzwertig",
       messwert_aus_text(500_000_000, grenzwertig, 6.0).urteil.startswith(
           "grenzwertig"))


# --- Ohne Messdauer kein Urteil ueber den Verlust ------------------------
#
# Wer keine Dauer mitgibt, bekommt keine erfundene Rate. Das Urteil
# stuetzt sich dann allein auf Paketfehlerrate und C/N.
ohne = messwert_aus_text(500_000_000, stiller_verlust)
pruefe("ohne Messdauer gibt es keine Rate", ohne.ucb_je_sekunde is None,
       repr(ohne.ucb_je_sekunde))
pruefe("und der Zuwachs steht trotzdem da", ohne.ucb_zuwachs == 120,
       repr(ohne.ucb_zuwachs))


# --- Suchen und beurteilen sind zwei Fragen ------------------------------
#
# Ein Multiplex, der kurz einbricht und sonst tadellos traegt, muss weiter
# durchsucht werden - sonst kostet die ehrlichere Bewertung Sender. Das
# Urteil darf trotzdem streng bleiben.
einbrecher = zeilen((21.5, 100, "0", "Good"),
                    ( 8.0, 100, "0", "Good"),
                    (21.9, 100, "0", "Good"))
e = messwert_aus_text(594_000_000, einbrecher, 12.0)
pruefe("auf einer kurz einbrechenden Frequenz wird weiter gesucht",
       e.taugt, "taugt=%s cn=%s hoch=%s" % (e.taugt, e.cn_db, e.cn_db_hoch))
pruefe("das Urteil nennt trotzdem den schlechtesten Moment",
       e.cn_db is not None and abs(e.cn_db - 8.0) < 1e-9, repr(e.cn_db))
pruefe("und das beste C/N steht daneben",
       e.cn_db_hoch is not None and abs(e.cn_db_hoch - 21.9) < 1e-9,
       repr(e.cn_db_hoch))

nichts = zeilen((4.0, 10, "0", "Poor"),
                (3.5, 10, "0", "Poor"))
pruefe("wo auch im besten Moment nichts ist, wird nicht gesucht",
       not messwert_aus_text(500_000_000, nichts, 12.0).taugt)


# --- Nichts empfangen ----------------------------------------------------
pruefe("ohne Lock wird nichts behauptet",
       messwert_aus_text(500_000_000, "").urteil == "nichts empfangen")
pruefe("und eine einzelne Zeile ergibt keinen Zuwachs",
       messwert_aus_text(500_000_000,
                         zeilen((22.0, 5, "0", "Good")),
                         6.0).ucb_zuwachs is None)


if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("\n%d Fehler." % len(fehler))
    sys.exit(1)
print("Ein Sender heisst nur gut, wenn auch sein schlechtester Moment es war.")
