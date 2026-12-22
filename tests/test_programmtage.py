"""Vier Tage Programm, nicht vier Stunden.

    python tests/test_programmtage.py

Die Programmdaten reichen seit jeher mehrere Tage voraus. Die
Programmuebersicht zeigte davon vier Stunden - was vorhanden war, blieb
unsichtbar. Seit dem 19.12.2026 stehen Datums-Reiter am oberen Rand:
Heute, Morgen, Uebermorgen und so weiter.

DIE MESSUNG, DIE DEN ENTWURF ENTSCHIEDEN HAT
--------------------------------------------
Wie viele Reiter es gibt, darf NICHT aus `status()["covers_until"]` kommen.
Das ist das Maximum ueber alle Sender der heruntergeladenen Dateien - am
19.12.2026 standen dort 1116 Sender und der 28.12., also 8,8 Tage voraus.
Von den 96 Sendern UNSERER Liste reichten aber 95 nur bis zum 22.12. und
genau einer bis zum 23.12. Reiter nach covers_until haetten neun Stueck
ergeben, davon fuenf leer.

Deshalb der Median: der Tag, den noch mindestens die Haelfte der Sender
traegt. Bei obiger Lage sind das vier Reiter - genau die vier, die der
Anwender erwartet hat.

Ohne pytest und ohne Flask, damit es auch auf der Box laeuft; dort fehlt
Flask im System-Python.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.epg import (TAGE_HOECHSTENS, EpgStore,       # noqa: E402
                          anzahl_tage)

WURZEL = Path(__file__).resolve().parent.parent
TV_JS = (WURZEL / "pluggytv" / "web" / "static" / "js" / "tv.js").read_text(
    encoding="utf-8")
TV_HTML = (WURZEL / "pluggytv" / "web" / "templates" / "tv.html").read_text(
    encoding="utf-8")
TV_CSS = (WURZEL / "pluggytv" / "web" / "static" / "css" / "tv.css").read_text(
    encoding="utf-8")

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print(f"  [ok]  {name}")
    else:
        fehler.append(f"{name}{': ' + gefunden if gefunden else ''}")


def ausschnitt(text: str, von: str, bis: str) -> str:
    """Der Teil zwischen zwei Marken, oder "" wenn eine fehlt.

    Nicht text.index(): das wirft einen ValueError und reisst die ganze
    Pruefdatei mit, statt einen einzelnen Befund zu melden. Genau so ist am
    19.12.2026 ein Befund verlorengegangen.
    """
    a = text.find(von)
    if a < 0:
        return ""
    b = text.find(bis, a)
    return text[a:b] if b > a else text[a:]


jetzt = datetime.now().astimezone()


def in_tagen(n: int, stunde: int = 23) -> datetime:
    return (jetzt + timedelta(days=n)).replace(
        hour=stunde, minute=0, second=0, microsecond=0)


print("--- Wie viele Reiter: die Lage vom 19.12.2026 ---")

echte_lage = [in_tagen(3)] * 95 + [in_tagen(4)]
pruefe("95 Sender bis +3 und einer bis +4 ergeben vier Reiter",
       anzahl_tage(echte_lage) == 4, str(anzahl_tage(echte_lage)))
pruefe("das Maximum haette fuenf ergeben - also nicht das Maximum",
       max((b.date() - jetzt.date()).days for b in echte_lage) + 1 == 5,
       "die Gegenrechnung stimmt nicht mehr")

print()
print("--- Grenzfaelle ---")
pruefe("ohne Programmdaten bleibt es bei einem Reiter",
       anzahl_tage([]) == 1, str(anzahl_tage([])))
pruefe("reicht alles nur bis heute, gibt es nur heute",
       anzahl_tage([in_tagen(0)] * 10) == 1,
       str(anzahl_tage([in_tagen(0)] * 10)))
pruefe("ein einzelner Ausreisser zieht die Zahl nicht hoch",
       anzahl_tage([in_tagen(0)] * 9 + [in_tagen(3650)]) == 1,
       str(anzahl_tage([in_tagen(0)] * 9 + [in_tagen(3650)])))
pruefe("abgelaufene Daten ergeben keinen negativen Wert",
       anzahl_tage([in_tagen(-5)] * 4) == 1,
       str(anzahl_tage([in_tagen(-5)] * 4)))
pruefe(f"der Deckel von {TAGE_HOECHSTENS} Tagen haelt",
       anzahl_tage([in_tagen(90)] * 8) == TAGE_HOECHSTENS,
       str(anzahl_tage([in_tagen(90)] * 8)))
pruefe("die Haelfte entscheidet, nicht der kleinste Wert",
       anzahl_tage([in_tagen(7)] * 50 + [in_tagen(3)] * 50) == 8,
       str(anzahl_tage([in_tagen(7)] * 50 + [in_tagen(3)] * 50)))

print()
print("--- Das Fenster laesst sich verschieben ---")

speicher = EpgStore()
morgen = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
    hour=0, minute=0, second=0, microsecond=0)


def sendung(von: datetime, dauer_min: int, titel: str):
    return (von, von + timedelta(minutes=dauer_min),
            {"title": titel, "start": von.isoformat(),
             "stop": (von + timedelta(minutes=dauer_min)).isoformat()})


speicher._sendungen["probe"] = [
    sendung(datetime.now(timezone.utc) - timedelta(minutes=10), 60, "laeuft"),
    sendung(morgen - timedelta(minutes=20), 40, "ueber Mitternacht"),
    sendung(morgen + timedelta(hours=20, minutes=15), 90, "morgen Abend"),
    sendung(morgen + timedelta(days=3), 60, "in vier Tagen"),
]

# Nicht auf Gleichheit pruefen. Die erste Fassung verlangte genau ["laeuft"]
# und ging jeden Abend ab etwa 20:40 Ortszeit kaputt: dann reicht das
# Vier-Stunden-Fenster von jetzt an bis ueber Mitternacht und nimmt die
# Sendung mit, die dort beginnt. Das ist richtiges Verhalten, keine
# Abweichung - die Behauptung lautet "faengt bei JETZT an", und belegt ist
# sie dadurch, dass die laufende drin steht und der morgige Abend nicht.
ohne = [s["title"] for s in speicher.fenster("probe", 4.0)]
pruefe("ohne Angabe ist die laufende Sendung dabei",
       "laeuft" in ohne, str(ohne))
pruefe("und der morgige Abend nicht",
       "morgen Abend" not in ohne, str(ohne))

mit = speicher.fenster("probe", 24.0, morgen)
titel = [s["title"] for s in mit]
pruefe("mit Angabe steht der kuenftige Tag darin",
       "morgen Abend" in titel, str(titel))
pruefe("die laufende Sendung von heute steht NICHT darin",
       "laeuft" not in titel, str(titel))
pruefe("der Tag danach steht auch nicht darin",
       "in vier Tagen" not in titel, str(titel))
pruefe("eine Sendung ueber Mitternacht gehoert in beide Tage",
       "ueber Mitternacht" in titel, str(titel))
pruefe("und sie steht auch im heutigen Fenster",
       any(s["title"] == "ueber Mitternacht"
           for s in speicher.fenster("probe", 26.0)),
       "fehlt im heutigen Fenster")

pruefe("an einem kuenftigen Tag laeuft nichts",
       all(not s.get("running") for s in mit),
       str([(s["title"], s.get("running")) for s in mit]))
pruefe("und nichts traegt einen Fortschrittsbalken",
       all("progress" not in s for s in mit),
       str([s["title"] for s in mit if "progress" in s]))

bis = speicher.reicht_bis("probe")
pruefe("reicht_bis nennt das Ende der letzten Sendung",
       bis is not None and bis > morgen + timedelta(days=2),
       str(bis))
pruefe("reicht_bis kennt einen unbekannten Sender nicht",
       speicher.reicht_bis("gibtsnicht") is None,
       str(speicher.reicht_bis("gibtsnicht")))

print()
print("--- Die Reiterleiste steht in der Seite ---")
pruefe("die Leiste hat ihren Platz im Markup",
       'id="guide-tage"' in TV_HTML, "")
pruefe("sie liegt zwischen Kopf und Zeitstrahl",
       TV_HTML.find('id="guide-tage"') > TV_HTML.find('id="guide-kopf"')
       and TV_HTML.find('id="guide-tage"') < TV_HTML.find('id="guide-zeiten"'),
       "Reihenfolge stimmt nicht")
pruefe("der gewaehlte Reiter ist gestaltet",
       "#guide-tage .tag.aktiv" in TV_CSS, "")
pruefe("und traegt aus drei Metern einen sichtbaren Rahmen",
       "#guide-tage .tag:focus" in TV_CSS, "")

print()
print("--- Wie die Seite die Reiter fuehrt ---")
pruefe("die Anzahl kommt vom Server",
       "Number(inhalt.days)" in TV_JS, "")
# Nicht auf "async laden() {" ankern: davon gibt es zwei - eines in Programm,
# eines in Uebersicht -, und find() nimmt das erste. Der Ausschnitt umfasste
# dann beide, und jede Pruefung darauf haette auch dann gehalten, wenn der
# Inhalt im falschen der beiden stuende. Genau so passiert am 19.12.2026.
laden = ausschnitt(TV_JS, "      let adresse = `/api/epg?hours=",
                   "    /** Nach einem Datenabruf")
pruefe("der Ausschnitt trifft wirklich das Laden der Uebersicht",
       bool(laden) and "fensterStunden" in laden, laden[:120])

pruefe("covers_until wird dafuer NICHT ausgewertet",
       "covers_until" not in laden, laden[:300])

pruefe("nur kuenftige Tage schicken einen Fensteranfang mit",
       "if (this.tag > 0)" in laden and "&from=" in laden, laden[:200])
pruefe("der Anfang geht mit Zeitversatz raus, nicht als UTC mit Z",
       "isoMitVersatz" in laden, laden[:200])
pruefe("isoMitVersatz haengt keinen Zeitzonen-Buchstaben an",
       'toISOString' not in ausschnitt(TV_JS, "function isoMitVersatz(d) {",
                                       "/** Uhrzeit aus"), "")

stunden = ausschnitt(TV_JS, "    fensterStunden() {", "    /** Wohin der Blick")
pruefe("ein kuenftiger Tag ist ein ganzer Tag",
       "return 24" in stunden, stunden[:200])
pruefe("heute reicht bis Mitternacht",
       "setHours(24, 0, 0, 0)" in stunden, stunden[:200])
pruefe("aber nie weniger als die vier Stunden von frueher",
       "Math.max(this.STUNDEN" in stunden, stunden[:200])

print()
print("--- Mit der Fernbedienung erreichbar ---")
senkrecht = ausschnitt(TV_JS, "    senkrecht(schritt) {", "    /** OK nimmt")
pruefe("Hoch aus der obersten Zeile fuehrt in die Leiste",
       "reiterBetreten()" in senkrecht, senkrecht[:300])
pruefe("Runter fuehrt zurueck ins Raster",
       "reiterVerlassen()" in senkrecht, senkrecht[:300])
pruefe("ohne zweiten Reiter passiert dabei nichts",
       "this.tage > 1" in senkrecht, senkrecht[:300])

seitwaerts = ausschnitt(TV_JS, "    seitwaerts(schritt) {", "    /** Senkrecht")
pruefe("Links und Rechts blaettern dort den Tag",
       "tagWaehlen" in seitwaerts, seitwaerts[:300])

markieren = ausschnitt(TV_JS, "    markieren(mitBlick = true) {",
                       "    /** Den gewaehlten Block in den Blick holen.")
# Nicht auf den Wortlaut festnageln, sondern auf die Absicht.
#
# Am 22.12.2026 kam eine dritte Ebene dazu - die Kopfzeile mit Massstab
# und Schliessen -, und die Bedingung wurde zu
# "if (this.imReiter || this.imKopf) return;". Diese Pruefung stand
# daraufhin rot, obwohl der Schutz nicht nur noch da war, sondern
# breiter. Gesucht wird deshalb die FORM: ein Ruecksprung, sobald der
# Rahmen irgendwo ausserhalb des Rasters steht.
pruefe("im Raster leuchtet dann kein zweiter Rahmen",
       re.search(r"if \(this\.imReiter[^)]*\) return;", markieren) is not None,
       markieren[:400])

print()
print("--- Der Rahmen verschwindet nicht hinter der Senderliste ---")
# Die Namensspalte klebt mit position:sticky am linken Rand und liegt mit
# z-index 1 ueber der Zeitspur. scrollIntoView weiss davon nichts und schiebt
# den Block dahinter. Am 19.12.2026 vom Anwender gemeldet: beim Zurueckgehen
# "springt dierekt auf die Senderliste auf der linkenseite".
pruefe("die Namensspalte klebt tatsaechlich",
       "position: sticky; left: 0;" in ausschnitt(TV_CSS, ".gname {", "}"),
       ausschnitt(TV_CSS, ".gname {", "}"))
blick = ausschnitt(TV_JS, "    inDenBlick(block) {", "    /** Waagerecht, also")
pruefe("es gibt ueberhaupt ein eigenes Hereinholen", bool(blick), "")
pruefe("scrollIntoView wird dafuer nicht mehr benutzt",
       "scrollIntoView" not in blick, blick[:300])
pruefe("die verdeckte Breite wird am Element gemessen",
       "name.offsetWidth" in blick, blick[:400])
pruefe("nicht aus der CSS-Variablen gelesen",
       "--namensbreite" not in blick, blick[:400])
pruefe("beide Richtungen werden behandelt",
       "liste.scrollLeft + verdeckt" in blick
       and "liste.scrollLeft + fenster" in blick, blick[:800])
pruefe("der Rollwert bleibt im erlaubten Bereich",
       "liste.scrollWidth - fenster" in blick, blick[:800])
pruefe("senkrecht wird weiter hereingeholt",
       "liste.scrollTop" in blick, blick[:900])
pruefe("markieren ruft es auf",
       "this.inDenBlick(block)" in markieren, markieren[:600])


print()
print("--- Der Blick faellt an die richtige Stelle ---")
blick = ausschnitt(TV_JS, "    blickZeit() {", "    /** Was auf einem Reiter")
pruefe("heute auf den Augenblick",
       "if (this.tag <= 0) return new Date();" in blick, blick[:200])
pruefe("an einem kuenftigen Tag auf den Abend",
       "setHours(20, 0, 0, 0)" in blick, blick[:200])

kopf = ausschnitt(TV_JS, "      const reiter = this.reiterName(this.tag);",
                  '      $("#guide-info").textContent')
pruefe("ein kuenftiger Tag zeigt sein Datum, keine Spanne",
       "ganzer Tag" in kopf and "reiter.klein" in kopf, kopf[:300])
pruefe("heute behaelt seine Spanne",
       "uhrzeit(this.beginn)" in kopf, kopf[:300])

oeffnen = ausschnitt(TV_JS, "    async oeffnen() {", "    schliessen() {")

pruefe("jedes Oeffnen faengt bei heute an",
       "this.tag = 0;" in oeffnen, oeffnen[:400])

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Vier Tage sind sichtbar, und die Reiter sind blind treffbar.")
