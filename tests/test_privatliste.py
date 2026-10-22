"""Die private Senderliste bleibt privat.

Geprueft wird die Zusage, die das Geschaeftsmodell traegt: was der Betreiber
privat eintraegt, darf nicht in den Auslieferzustand geraten und nicht in ein
Programmupdate. Die Trennung macht eine eigene Datei - dieser Test haelt fest,
dass sie sie auch wirklich macht.

Gearbeitet wird in einem Wegwerfordner; die Listen des Anwenders werden nicht
angefasst. Ohne pytest, damit es ueberall laeuft, wo Python laeuft.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pluggytv.channels import ChannelStore                      # noqa: E402

fehler: list[str] = []


def pruefe(was: str, ist, soll) -> None:
    zeichen = "[ok]" if ist == soll else "[!!]"
    print(f"  {zeichen}  {was}")
    if ist != soll:
        print(f"         ist:  {ist!r}")
        print(f"         soll: {soll!r}")
        fehler.append(was)


def gelesen(pfad: Path) -> list[dict]:
    if not pfad.exists():
        return []
    return json.loads(pfad.read_text(encoding="utf-8")).get("channels", [])


def namen(eintraege) -> list[str]:
    return sorted(e["name"] if isinstance(e, dict) else e.name for e in eintraege)


ordner = Path(tempfile.mkdtemp(prefix="pluggytv-privat-"))
ziel = ordner / "channels.json"
privat_json = ordner / "privat.json"
privat_m3u = ordner / "privat.m3u"

# Leer anlegen, damit nicht der mitgelieferte Bestand hereinkopiert wird und
# die Zusicherungen unten in 138 Eintraegen untergehen.
ziel.write_text(json.dumps({"version": 2, "channels": []}) + "\n", encoding="utf-8")

print("\nGetrennt speichern")

store = ChannelStore(ziel)
store.add("Offener Kanal", "http://example.invalid/ok.m3u8", "Weitere")
store.add("Eigenes", "http://example.invalid/eigen.m3u8", "Privat", privat=True)
store.save()

pruefe("die eigene Liste enthaelt nur den offenen Eintrag",
       namen(gelesen(ziel)), ["Offener Kanal"])
pruefe("die private Liste enthaelt nur den privaten Eintrag",
       namen(gelesen(privat_json)), ["Eigenes"])

print("\nNeu laden")

wieder = ChannelStore(ziel)
pruefe("beide Eintraege sind wieder da",
       namen(wieder.channels), ["Eigenes", "Offener Kanal"])
pruefe("der private Eintrag ist weiterhin als privat gekennzeichnet",
       [k.privat for k in wieder.channels if k.name == "Eigenes"], [True])
pruefe("der offene Eintrag ist nicht privat geworden",
       [k.privat for k in wieder.channels if k.name == "Offener Kanal"], [False])

print("\nEine hineingelegte Wiedergabeliste wird aufgenommen")

privat_m3u.write_text(
    "#EXTM3U\n"
    '#EXTINF:-1 tvg-id="x.de" group-title="Privat",Hineingelegt\n'
    "http://example.invalid/hinein.m3u8\n",
    encoding="utf-8")

mitListe = ChannelStore(ziel)
pruefe("der Eintrag aus privat.m3u ist da",
       "Hineingelegt" in namen(mitListe.channels), True)
pruefe("und gilt als privat",
       [k.privat for k in mitListe.channels if k.name == "Hineingelegt"], [True])

mitListe.save()
pruefe("nach dem Speichern steht er in privat.json",
       "Hineingelegt" in namen(gelesen(privat_json)), True)
pruefe("und NICHT in der eigenen Liste",
       "Hineingelegt" in namen(gelesen(ziel)), False)

# Zweimal laden darf ihn nicht doppelt aufnehmen: er steht jetzt in beiden
# Dateien, im Zustand und im Eingang.
nochmal = ChannelStore(ziel)
pruefe("zweimal laden ergibt ihn nur einmal",
       [k.name for k in nochmal.channels].count("Hineingelegt"), 1)

print("\nDer Auslieferzustand kann nicht privat werden")


class MitPrivatemVorrat(ChannelStore):
    """Tut so, als waere versehentlich ein privater Eintrag mitgeliefert."""

    def _package_data(self) -> dict:
        return {"version": 2, "channels": [
            {"name": "Mitgeliefert", "url": "http://example.invalid/a.m3u8"},
            {"name": "Darf nicht mit", "url": "http://example.invalid/b.m3u8",
             "privat": True},
        ]}


frisch = ordner / "frisch.json"
angelegt = MitPrivatemVorrat(frisch)
pruefe("beim ersten Start wird der private Eintrag aussortiert",
       namen(gelesen(frisch)), ["Mitgeliefert"])
pruefe("und er taucht auch in der Liste nicht auf",
       "Darf nicht mit" in namen(angelegt.channels), False)

print("\nOhne private Liste passiert nichts")

leer = ordner / "ohne.json"
leer.write_text(json.dumps({"version": 2, "channels": []}) + "\n", encoding="utf-8")
ohne = ChannelStore(leer)
ohne.add("Nur offen", "http://example.invalid/c.m3u8")
ohne.save()
pruefe("es wird keine leere Privatliste angelegt",
       (ordner / "privat.json").exists() and not gelesen(ordner / "privat.json"),
       False)

print()
if fehler:
    for zeile in fehler:
        print("  [!!]  " + zeile)
    print(f"\n{len(fehler)} Fehler.")
    sys.exit(1)
print("Die private Liste bleibt in ihrer eigenen Datei.")
