"""Welche Frequenzen der Suchlauf abklappert - und womit er sie abstimmt.

    python tests/test_suchraster.py

Der Suchlauf war auf Deutschland zugeschnitten und haette in halb Europa
nichts gefunden. Drei Luecken, die hier festgenagelt sind:

1. **VHF fehlte ganz.** Gesucht wurde nur im UHF-Band ab 474 MHz. In
   Skandinavien, Tschechien, Irland und Italien liegt Antennenfernsehen
   aber auch im VHF-Band III - und dort mit SIEBEN MHz Bandbreite, nicht
   acht. Wer das verwechselt, rastet nicht ein.
2. **Die Kabelliste endete bei 450 MHz.** Deutsche Kabelnetze belegen bis
   etwa 600 MHz, andere bis 858. Die obere Haelfte waere unsichtbar
   geblieben.
3. **Die Kanaldatei nannte fuer Kabel weder Symbolrate noch Modulation.**
   Beides steht nirgends im DVB-C-Signal. Ohne diese Angaben rastet kein
   Tuner ein, egal wie gut die Leitung ist - der Kabelweg waere auch in
   Deutschland nie gelaufen.

Kein Tuner noetig: geprueft werden die Listen und die Kanaldatei.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import shutil                                               # noqa: E402
import tempfile                                             # noqa: E402

from pluggytv import dvb, tuner                             # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


# --- Terrestrisch: zwei Baender, zwei Bandbreiten ------------------------
uhf = dvb.ABSTIMMUNGEN_UHF
vhf = dvb.ABSTIMMUNGEN_VHF

pruefe("UHF deckt Kanal 21 bis 48 ab",
       uhf[0].mhz == 474 and uhf[-1].mhz == 690, "%d..%d" % (uhf[0].mhz, uhf[-1].mhz))
pruefe("UHF hoert unter 694 MHz auf - darueber ist Mobilfunk",
       all(a.frequenz_hz < 694_000_000 for a in uhf))
pruefe("UHF faehrt 8 MHz Bandbreite",
       all(a.bandbreite_hz == 8_000_000 for a in uhf))

pruefe("VHF deckt Kanal 5 bis 12 ab",
       vhf[0].mhz == 178 and vhf[-1].mhz == 227 and len(vhf) == 8,
       "%d..%d, %d Stueck" % (vhf[0].mhz, vhf[-1].mhz, len(vhf)))
pruefe("VHF faehrt 7 MHz Bandbreite, nicht 8",
       all(a.bandbreite_hz == 7_000_000 for a in vhf),
       repr(sorted({a.bandbreite_hz for a in vhf})))

pruefe("UHF kommt zuerst - dort senden die meisten Laender",
       dvb.ABSTIMMUNGEN_TERRESTRISCH[0] == uhf[0])
pruefe("und VHF ist trotzdem dabei",
       vhf[0] in dvb.ABSTIMMUNGEN_TERRESTRISCH)


# --- Kabel: der ganze belegte Bereich ------------------------------------
kabel = dvb.FREQUENZEN_KABEL
pruefe("Kabel beginnt bei 114 MHz",
       kabel[0] == 114_000_000, str(kabel[0]))
pruefe("Kabel reicht ueber 600 MHz hinaus - die alte Liste endete bei 450",
       kabel[-1] >= 850_000_000, str(kabel[-1]))
pruefe("Kabel faehrt durchgehend 8-MHz-Raster",
       all(b - a == 8_000_000 for a, b in zip(kabel, kabel[1:])))


# --- Die Kanaldatei ------------------------------------------------------
terrestrisch = dvb._kanaldatei(vhf[0], "DVBT2")
pruefe("terrestrisch steht die Bandbreite drin",
       "BANDWIDTH_HZ = 7000000" in terrestrisch, repr(terrestrisch))
pruefe("und keine Symbolrate - die gibt es dort nicht",
       "SYMBOL_RATE" not in terrestrisch)

gruppen = dvb.abstimmungen_fuer("DVBC/ANNEX_A")
pruefe("im Kabel werden mehrere Varianten je Frequenz probiert",
       len(gruppen[0]) == len(dvb.KABEL_VARIANTEN) >= 3,
       str(len(gruppen[0])))

mit_kabel = dvb._kanaldatei(gruppen[0][0], "DVBC/ANNEX_A")
pruefe("im Kabel steht die Symbolrate drin",
       "SYMBOL_RATE = 6900000" in mit_kabel, repr(mit_kabel))
pruefe("und die Modulation",
       "MODULATION = QAM/256" in mit_kabel, repr(mit_kabel))

raten = {rate for rate, _ in dvb.KABEL_VARIANTEN}
pruefe("beide europaeischen Symbolraten sind dabei",
       {6_900_000, 6_875_000} <= raten, repr(raten))
arten = {art for _, art in dvb.KABEL_VARIANTEN}
pruefe("64QAM fuer aeltere Netze ist dabei",
       "QAM/64" in arten, repr(arten))


# --- Die bewaehrte Kombination kommt nach vorn ---------------------------
#
# Innerhalb eines Kabelnetzes fahren alle Multiplexe dieselbe Kombination.
# Ohne diesen Kniff waere jede der 94 Frequenzen vier Versuche wert.
gruppe = gruppen[0]
bewaehrt = gruppe[2]
reihe = dvb._bewaehrtes_zuerst(gruppe, bewaehrt)
pruefe("die zuletzt erfolgreiche Kombination wird zuerst probiert",
       reihe[0].symbolrate == bewaehrt.symbolrate
       and reihe[0].modulation == bewaehrt.modulation)
pruefe("und keine Variante geht dabei verloren",
       sorted(reihe, key=repr) == sorted(gruppe, key=repr))
pruefe("ohne Vorwissen bleibt die Reihenfolge wie sie ist",
       dvb._bewaehrtes_zuerst(gruppe, None) == gruppe)


# --- Zwei Kanaldateien, ein Sender je Name -------------------------------
#
# Im Grenzgebiet laufen zwei Suchlaeufe, DVB-T2 und DVB-T. Der erste
# findet die franzoesischen Sender ueber die Sendertabelle schon mit.
# Blosses Anhaengen ergab am 24.10.2026 78 Abschnitte fuer 39 Sender - und
# dvbv5-zap sucht sich bei gleichem Namen einen aus, womoeglich den mit
# der falschen Frequenz.
UM = chr(10)


def conf_text(*abschnitte) -> str:
    """Eine Kanaldatei bauen, aus (Name, Norm, Frequenz)."""
    zeilen = []
    for name, norm, frequenz in abschnitte:
        zeilen += ["[%s]" % name,
                   "    DELIVERY_SYSTEM = %s" % norm,
                   "    FREQUENCY = %d" % frequenz,
                   ""]
    return UM.join(zeilen)


ordner = Path(tempfile.mkdtemp())
haupt = ordner / "haupt.conf"
zweite = ordner / "zweite.conf"

haupt.write_text(conf_text(("tagesschau24 HD", "DVBT2", 594_000_000),
                           ("TF1", "DVBT", 506_000_000)), encoding="utf-8")
zweite.write_text(conf_text(("TF1", "DVBT", 999_000_000),
                            ("M6", "DVBT", 482_000_000)), encoding="utf-8")

anzahl = dvb.conf_zusammenfuehren(haupt, zweite)
inhalt = haupt.read_text(encoding="utf-8")
pruefe("zusammengefuehrt bleiben drei Sender, nicht vier",
       anzahl == 3, str(anzahl))
pruefe("kein Name steht doppelt in der Datei",
       inhalt.count("[TF1]") == 1, str(inhalt.count("[TF1]")))
pruefe("der erste Eintrag gewinnt, nicht der angehaengte",
       "506000000" in inhalt and "999000000" not in inhalt)
pruefe("der Sender aus der zweiten Datei kommt dazu", "[M6]" in inhalt)
pruefe("und die Parameterzeilen bleiben bei ihrem Abschnitt",
       "DELIVERY_SYSTEM = DVBT2" in inhalt and "482000000" in inhalt)

geladen = tuner.sender_laden(haupt)
pruefe("der Tuner liest daraus drei Sender",
       len(geladen) == 3, str(len(geladen)))

# Und selbst wenn doch einmal Doppelte in der Datei landen, darf der
# Tuner nicht ins Schleudern geraten - er soll nicht raten, welcher
# Abschnitt gemeint ist.
schmutzig = ordner / "schmutzig.conf"
schmutzig.write_text(conf_text(("TF1", "DVBT", 506_000_000),
                               ("TF1", "DVBT", 999_000_000),
                               ("TF1", "DVBT", 111_000_000)), encoding="utf-8")
unsauber = tuner.sender_laden(schmutzig)
pruefe("drei gleichnamige Abschnitte ergeben einen Sender",
       len(unsauber) == 1, str(len(unsauber)))
pruefe("und zwar den ersten",
       unsauber[0].frequenz_hz == 506_000_000,
       str(unsauber[0].frequenz_hz) if unsauber else "keiner")

shutil.rmtree(ordner, ignore_errors=True)


# --- Platzhalter und Doppelgaenger ---------------------------------------
#
# Auf 594 MHz standen am 24.10.2026 fuenfzehn Eintraege, die allesamt auf
# Bild-PID 8085 zeigten: die HbbTV-Platzhalter des deutschen
# DVB-T2-Angebots. Ein einziger Datenstrom unter fuenfzehn Namen - der
# Tuner kann sie nicht unterscheiden, wer einen waehlt bekommt immer
# dasselbe. Dazu sechs Eintraege, deren Namen dvbv5-scan selbst erfunden
# hatte, weil die Sendertabelle keinen hergab: "594.00MHz#1771".
#
# Beides wird AUSGEBLENDET, nicht geloescht. Wer nachsehen will, blendet
# tote Sender ein und findet sie samt Begruendung.


def conf_mit_pids(*abschnitte) -> str:
    """Kanaldatei aus (Name, Frequenz, Bild-PID)."""
    zeilen = []
    for name, frequenz, pid in abschnitte:
        zeilen += ["[%s]" % name,
                   "    DELIVERY_SYSTEM = DVBT2",
                   "    FREQUENCY = %d" % frequenz,
                   "    VIDEO_PID = %s" % pid,
                   ""]
    return UM.join(zeilen)


ordner2 = Path(tempfile.mkdtemp())
mux = ordner2 / "mux.conf"
mux.write_text(conf_mit_pids(
    ("tagesschau24 HD", 594_000_000, "401"),
    ("arte Mediathek (Internet)", 594_000_000, "8085"),
    ("SWR1 BW (Internet)", 594_000_000, "8085"),
    ("594.00MHz#1771", 594_000_000, "8085"),
    ("M6", 482_000_000, "120"),
    ("TF1", 506_000_000, "120")), encoding="utf-8")

eintraege = dvb._ergebnis_lesen(mux, "Antenne")
nach_namen = {e["name"]: e for e in eintraege}
sichtbar = [e["name"] for e in eintraege if not e.get("hidden")]

pruefe("alle Eintraege bleiben erhalten, keiner faellt weg",
       len(eintraege) == 6, str(len(eintraege)))
pruefe("der echte Sender bleibt sichtbar",
       "tagesschau24 HD" in sichtbar, repr(sichtbar))
pruefe("der erste des geteilten Stroms bleibt sichtbar",
       "arte Mediathek (Internet)" in sichtbar, repr(sichtbar))
pruefe("der zweite mit demselben Bild-PID wird ausgeblendet",
       nach_namen["SWR1 BW (Internet)"].get("hidden") is True)
pruefe("und sagt, wessen Strom er ist",
       "arte Mediathek" in nach_namen["SWR1 BW (Internet)"]["error"],
       nach_namen["SWR1 BW (Internet)"].get("error", ""))
pruefe("ein Platzhaltername wird ausgeblendet",
       nach_namen["594.00MHz#1771"].get("hidden") is True)
pruefe("und nennt den Grund",
       "lesbaren Namen" in nach_namen["594.00MHz#1771"]["error"],
       nach_namen["594.00MHz#1771"].get("error", ""))

# Derselbe Bild-PID auf einer ANDEREN Frequenz ist ein anderer Sender.
# M6 und TF1 liegen beide auf PID 120 - das ist in verschiedenen
# Multiplexen voellig normal und darf nichts ausblenden.
pruefe("gleicher PID auf anderer Frequenz ist ein eigener Sender",
       "M6" in sichtbar and "TF1" in sichtbar, repr(sichtbar))

shutil.rmtree(ordner2, ignore_errors=True)


# --- Was der Suchlauf insgesamt kostet -----------------------------------
#
# Nicht als Grenzwert gedacht, sondern als Warnung, falls jemand die
# Listen aufblaeht, ohne an die Wartezeit des Anwenders zu denken.
sondieren_t = len(dvb.ABSTIMMUNGEN_TERRESTRISCH) * dvb.SONDIER_SEKUNDEN
pruefe("Sondieren terrestrisch bleibt unter vier Minuten",
       sondieren_t < 240, "%d s" % sondieren_t)
sondieren_k = len(kabel) * dvb.SONDIER_SEKUNDEN
pruefe("Sondieren im Kabel bleibt unter zehn Minuten (nach dem 1. Treffer)",
       sondieren_k < 600, "%d s" % sondieren_k)


if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("\n%d Fehler." % len(fehler))
    sys.exit(1)
print("Der Suchlauf sucht europaweit - und weiss im Kabel, womit er abstimmt.")
