"""Der Entertain-Modus: Zeitversetzung fuer alle Sender.

    python tests/test_zeitversetzung.py

Der Anwender am 16.12.2026: "bei der telekom entertain box hatte das ja
auch mal funktioniert". Gemeint ist durchgehender Mitschnitt, Ruecklauf
und Live-Taste - und zwar fuer alle 211 Sender, nicht nur fuer die zehn,
die ohnehin entflochten werden.

WAS AM 19.12.2026 AN DER BOX GEMESSEN WURDE, und warum es diesen Modus
zu einem SCHALTER macht statt zu einem Zustand:

    bis der Abspieler einsteigen kann   Welt 3,2 s · BR Nord 7,6 s
    Rechenzeit (-c:v copy, Ton neu)     35-41 % eines Kerns, Spitze 58 %
    Platte                              1,57-1,91 GB je Stunde
    Fenster von fuenf Minuten           134-163 MB

Die Erwartung war "ein bis zwei Sekunden und fast kostenlos". Beides
stimmte nicht. "-c:v copy" macht den Start nicht schneller, weil die
Zeit im Oeffnen der Quelle steckt und nicht im Kodieren - entflechter.py
nennt fuer seinen eigenen Weg dieselben "sieben Sekunden schwarz".

Darum pruefen die ersten beiden Abschnitte hier zwei Dinge, die nichts
mit Technik zu tun haben:

  * DER MODUS IST AUS. Wer nichts tut, bekommt das schnelle Zappen von
    heute. Ein Vorgabewert True waere eine Verschlechterung, die niemand
    bestellt hat.

  * DIE ZAHL STEHT IN DER OBERFLAECHE. Drei bis acht Sekunden je
    Senderwechsel sind der Preis; wer den Schalter umlegt, soll ihn
    vorher lesen und nicht hinterher erraten.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from pluggytv import entflechter                                # noqa: E402
from pluggytv.config import Config, ZeitversetzungConfig        # noqa: E402

fehler: list[str] = []


def pruefe(name: str, bedingung: bool, gefunden: str = "") -> None:
    if bedingung:
        print("  [ok]  " + name)
    else:
        fehler.append(name + (": " + gefunden if gefunden else ""))


ordner = Path(tempfile.mkdtemp(prefix="zeitversetzung-"))


# --- 1. Aus, bis jemand ihn einschaltet ---------------------------------
print("--- Der Modus ist aus ---")

pruefe("die Vorgabe ist AUS",
       ZeitversetzungConfig().an is False,
       "wer nichts tut, bekommt das schnelle Zappen von heute")
pruefe("  und die Segmente sollen in den Arbeitsspeicher",
       ZeitversetzungConfig().im_speicher is True,
       "das Fenster sind 163 MB, die Box hat 5,8 GB frei - so sieht die "
       "SSD von der Zeitversetzung gar nichts")

_leer = Config.load(ordner / "gibtsnicht.json")
pruefe("eine Konfiguration ohne den Abschnitt ist trotzdem aus",
       _leer.zeitversetzung.an is False,
       "eine alte config.json darf nicht dazu fuehren, dass der Modus "
       "faellt - oder dass der Server gar nicht erst startet")

_datei = ordner / "config.json"
_datei.write_text(json.dumps({"zeitversetzung": {"an": True}}),
                  encoding="utf-8")
_gelesen = Config.load(_datei)
pruefe("was in der Datei steht, wird gelesen",
       _gelesen.zeitversetzung.an is True)
pruefe("  und fehlende Felder werden ergaenzt",
       _gelesen.zeitversetzung.im_speicher is True,
       "halbe Abschnitte duerfen nicht in einen AttributeError laufen")

_datei.write_text(json.dumps(
    {"zeitversetzung": {"an": True, "erfunden": 1}}), encoding="utf-8")
pruefe("  ein unbekanntes Feld wirft die Datei nicht um",
       Config.load(_datei).zeitversetzung.an is True,
       "_known filtert; sonst stirbt der Start an einem Tippfehler")


# --- 2. Der Preis steht in der Oberflaeche ------------------------------
print()
print("--- Wer den Schalter sieht, sieht auch den Preis ---")

_remote = (WURZEL / "pluggytv" / "web" / "templates"
           / "remote.html").read_text(encoding="utf-8")
_rjs = (WURZEL / "pluggytv" / "web" / "static" / "js"
        / "remote.js").read_text(encoding="utf-8")

pruefe("es gibt den Schalter",
       'id="opt-zeitversetzung"' in _remote)
_block = _remote[_remote.index('id="opt-zeitversetzung"'):]
pruefe("  er ist NICHT vorgehakt",
       'id="opt-zeitversetzung" checked' not in _remote
       and 'checked id="opt-zeitversetzung"' not in _remote,
       "ein vorgehakter Schalter waere derselbe Zwang wie gar kein "
       "Schalter")
pruefe("  der Hinweis nennt den Preis",
       "zweimal" in _remote,
       "seit Weg B kostet der Modus keine Wartezeit mehr, sondern die "
       "doppelte Bandbreite - und das muss dort stehen, wo entschieden "
       "wird")
pruefe("  und sagt, wozu es gut ist",
       "zur&uuml;ck" in _remote or "zurück" in _remote)
pruefe("  und nennt den Knopf, der es tut",
       "30 s" in _remote,
       "ein Schalter, der eine Faehigkeit freischaltet, muss sagen, "
       "womit man sie abruft")
pruefe("die Fernbedienung holt den Stand beim Start",
       "Zeitversetzung.laden()" in _rjs,
       "sonst zeigt der Schalter nach dem Neuladen 'aus', waehrend der "
       "Modus laeuft")
pruefe("  und schaltet ueber den eigenen Weg, nicht ueber 'set'",
       '"/api/zeitversetzung"' in _rjs,
       "'set' traegt die Einstellungen der Bildvorschau; die wandern "
       "erst auf Knopfdruck in die Datei, dieser Schalter sofort")
pruefe("  der Hinweis sagt hinterher, WO die Segmente liegen",
       "liegt_im_speicher" in _rjs,
       "gewuenscht ist das eine, geworden das andere - unter Windows "
       "gibt es keinen Arbeitsspeicher-Ordner")


# --- 3. Entflechten oder nur umpacken -----------------------------------
print()
print("--- Zwei Wege durch die Box ---")

_der = entflechter.Entflechter(ordner=ordner / "segmente")
_kopie = _der._bild(False)
_voll = _der._bild(True)

pruefe("ohne Kaemme wird nur umgepackt",
       _kopie == ["-c:v", "copy"], str(_kopie))
pruefe("  also KEIN yadif auf progressivem Material",
       not any("yadif" in str(x) for x in _kopie),
       "yadif weicht ein progressives Bild auf, ohne etwas zu reparieren")
pruefe("  und kein Kodierer",
       "libx264" not in _kopie,
       "der Kodierer ist der Unterschied zwischen 60 und 40 Prozent "
       "eines Kerns")
pruefe("mit Kaemmen bleibt es beim gemessenen Filter",
       "-vf" in _voll and "idet,yadif=deint=interlaced" in _voll,
       "nicht einfach 'yadif': verwoben ist das MATERIAL, nicht der "
       "Sender")
pruefe("  samt Kodierer und gedeckelter Datenrate",
       "libx264" in _voll and "-maxrate" in _voll)

_b_kopie = _der._befehl("https://example.invalid/x.m3u8", False)
_b_voll = _der._befehl("https://example.invalid/x.m3u8", True)
pruefe("DER TON wird in BEIDEN Faellen neu kodiert",
       _b_kopie.count("aac") == 1 and _b_voll.count("aac") == 1,
       "bei '-c copy' wandert ein Wechsel der Tonkonfiguration "
       "unveraendert weiter - daran ist am 09.12.2026 eine "
       "37-Minuten-Aufnahme gestorben")
pruefe("  und '-c copy' steht nirgends",
       "copy" not in " ".join(
           x for i, x in enumerate(_b_kopie)
           if not (i and _b_kopie[i - 1] == "-c:v")),
       "'-c:v copy' ist gemeint, '-c copy' waere der Tonfehler")
pruefe("beide Wege schreiben dasselbe Fenster",
       _b_kopie[_b_kopie.index("-hls_list_size") + 1]
       == _b_voll[_b_voll.index("-hls_list_size") + 1]
       == str(entflechter.FENSTER_SEGMENTE),
       "sonst koennte man bei dem einen Weg zurueckspulen und bei dem "
       "anderen nicht")


# --- 4. Derselbe Sender, andere Behandlung ------------------------------
print()
print("--- Was als 'laeuft schon' gilt ---")

_quelle = (WURZEL / "pluggytv" / "entflechter.py").read_text(encoding="utf-8")
_starten = _quelle[_quelle.index("def starten("):
                   _quelle.index("def stoppen(")]
pruefe("starten() nimmt die Behandlung entgegen",
       "entflechten: bool = True" in _starten)
pruefe("  und vergleicht sie mit der laufenden",
       "self._entflechten == entflechten" in _starten,
       "derselbe Sender einmal entflochten und einmal umgepackt sind "
       "NICHT dieselbe Umwandlung - sonst bliebe nach dem Umlegen des "
       "Schalters die alte stehen")
pruefe("  und merkt sie sich",
       "self._entflechten = entflechten" in _starten)
pruefe("der Stand sagt, welcher Weg laeuft",
       '"deinterlacing"' in _quelle,
       "im Protokoll sieht ein Entflechter sonst aus wie ein blosses "
       "Umpacken, und die beiden kosten 60 gegen 40 Prozent")


# --- 5. Arbeitsspeicher, aber nie auf Kosten des Bildes ------------------
print()
print("--- Wohin die Segmente geschrieben werden ---")

_echte_wurzel = entflechter.SPEICHER_WURZEL
try:
    # Kein Arbeitsspeicher-Ordner da - etwa unter Windows.
    entflechter.SPEICHER_WURZEL = ordner / "gibt-es-nicht"
    _ohne = entflechter.Entflechter(ordner=ordner / "platte")
    _ziel = _ohne.speicherort_waehlen(True)
    pruefe("ohne Arbeitsspeicher-Ordner bleibt es bei der Platte",
           _ziel == ordner / "platte",
           "ein Fernsehbild ist wichtiger als ein geschonter "
           "Datentraeger - die Wahl faellt zur sicheren Seite")

    # Und mit.
    _speicher = ordner / "wie-ein-tmpfs"
    _speicher.mkdir(parents=True, exist_ok=True)
    entflechter.SPEICHER_WURZEL = _speicher
    _mit = entflechter.Entflechter(ordner=ordner / "platte2")
    _ziel2 = _mit.speicherort_waehlen(True)
    pruefe("mit Arbeitsspeicher-Ordner zieht es dorthin",
           str(_ziel2).startswith(str(_speicher)), str(_ziel2))
    pruefe("  und der Ordner ist wirklich da",
           _ziel2.is_dir(),
           "ffmpeg legt ihn nicht selbst an")
    pruefe("  zurueck auf die Platte geht auch",
           _mit.speicherort_waehlen(False) == ordner / "platte2")
finally:
    entflechter.SPEICHER_WURZEL = _echte_wurzel


# --- 6. Der Weg durch den Server ----------------------------------------
print()
print("--- Server und Portalseite ---")

_srv = (WURZEL / "pluggytv" / "server.py").read_text(encoding="utf-8")
_tvjs = (WURZEL / "pluggytv" / "web" / "static" / "js"
         / "tv.js").read_text(encoding="utf-8")

pruefe("es gibt die Route zum Umschalten",
       '@app.post("/api/zeitversetzung")' in _srv)
_route = _srv[_srv.index('@app.post("/api/zeitversetzung")'):]
_route = _route[:_route.index("@app.post", 40)]
pruefe("  sie verlangt Sitzung und Herkunft",
       "@require_session" in _route and "@require_origin" in _route,
       "sonst koennte eine fremde Seite den Fernseher umstellen")
pruefe("  sie schreibt die Wahl in die Datei",
       "config.save()" in _route,
       "wer den Schalter umlegt, meint ihn auch morgen noch")
pruefe("  ein Fehler beim Schreiben wirft den Modus NICHT um",
       "except OSError" in _route,
       "ein Schalter, der scheinbar nicht reagiert, ist schlimmer als "
       "einer, der den Neustart nicht ueberdauert")
pruefe("  und die Portalseiten erfahren davon",
       'tv.broadcast({"t": "zeitversetzung"' in _route)

pruefe("die Senderliste traegt den Stand mit",
       'daten["zeitversetzung"]' in _srv,
       "eine neu geladene Portalseite muss den Weg kennen, bevor der "
       "erste Sender startet")
pruefe("der Sender entscheidet ueber die Behandlung, nicht der Modus",
       "entflechten=bool(kanal.entflechten)" in _srv,
       "im Modus kommen auch Sender an, die nichts zu entflechten "
       "haben")

pruefe("die Portalseite laesst im Modus fuer JEDEN Sender mitschreiben",
       "if (eintrag && zeitversetzung) vorhaltBestellen(name);" in _tvjs)
pruefe("  aber sie WARTET nicht darauf",
       0 <= _tvjs.find("if (eintrag && zeitversetzung) vorhaltBestellen(name);")
       < _tvjs.find("starte(name, url, false);\n  }"),
       "Weg B heisst: das Bild kommt sofort vom Sendernetz, der "
       "Ruecklauf fuellt sich daneben. Ein await hier waere wieder Weg A")
pruefe("  Kaemme gehen weiter NUR ueber die Box",
       "if (eintrag && eintrag.entflechten) {" in _tvjs,
       "die sieht man sofort - da sind ein paar Sekunden schwarz "
       "besser als ein paar Sekunden Kammbild")
pruefe("  sie startet den laufenden Sender beim Umlegen neu",
       'msg.t === "zeitversetzung"' in _tvjs
       and "vorher !== zeitversetzung" in _tvjs,
       "sonst wirkt der Schalter erst beim naechsten Zappen - und dort "
       "dann unerklaert")


if fehler:
    print()
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print("%s%d Fehler." % (chr(10), len(fehler)))
    sys.exit(1)
print("%sDer Modus ist aus, bis jemand ihn will - und wer ihn will, "
      "liest vorher, was er kostet." % chr(10))
