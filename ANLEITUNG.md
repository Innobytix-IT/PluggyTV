# PluggyTV — so fängst du an

Dieses Blatt liegt der Box bei. Es setzt nichts voraus: kein Terminal,
kein Konto, keine App. Wer die Box aufsetzen will, findet das in
[box/NEUE-BOX.md](box/NEUE-BOX.md) — hier geht es nur ums Benutzen.

---

## 1. Anschließen

Drei Kabel, mehr nicht:

| Buchse | wohin |
|---|---|
| **HDMI** | an den Fernseher |
| **Strom** | in die Steckdose |
| **Netzwerk** | ans Router-Kabel — fürs erste Einrichten nötig, siehe unten |

Dann den Fernseher auf den richtigen HDMI-Eingang stellen. Nach etwa
einer Minute steht **„TV-Portal bereit"** auf dem Bildschirm.

> **Für den allerersten Start brauchst du das Kabel.** Nicht, weil die
> Box kein WLAN könnte — sie kann es. Aber eingestellt wird das WLAN
> über das Handy, und das Handy erreicht die Box nur, wenn beide schon
> im selben Netz sind. Ohne Kabel kommst du also gar nicht erst an die
> Einrichtung heran.
>
> **Also:** einmal Kabel anstecken, WLAN einrichten (Schritt 5), Kabel
> wieder abziehen. Danach braucht es das Kabel nie wieder.
>
> Liegt der Box ein Netzwerkkabel bei, ist genau das der Grund. Reicht
> bei dir kein Kabel bis zum Fernseher, sag Bescheid — dann wird das
> WLAN vor dem Versand eingetragen.

---

## 2. Das Handy verbinden

Auf dem Fernseher steht ein **QR-Code**, darunter eine Adresse und eine
**PIN**.

1. QR-Code mit der Handy-Kamera scannen — oder die Adresse von Hand im
   Browser eingeben, meist `http://pluggytv.local:5000/`
2. Die PIN vom Fernseher eintippen
3. Fertig

Das Handy bleibt dann verbunden und fragt nicht wieder — auch nicht
nach Wochen. Erst wenn du den Browser-Speicher löschst oder ein anderes
Gerät nimmst, geht es noch einmal über die PIN.

> **Die PIN ist nicht zu sehen, weil eine App läuft?** Im Reiter
> **Maus** stehen drei Knöpfe: **ESC** schließt die App, **Kiosk** holt
> das Portal nach vorn. Danach steht die PIN wieder da.

Die PIN steht **nur am Fernseher**, unter „Handy verbinden". Die
Fernbedienung zeigt sie absichtlich nicht — sie gilt dauerhaft, und ein
fremdes Handy soll daraus keinen Dauerschlüssel machen können.

Es braucht keine App. Jeder Browser genügt, auf Android wie auf iPhone.
Das Handy muss nur im selben Netz sein wie die Box.

---

## 3. Die sechs Reiter

Unten auf der Fernbedienung stehen sechs Knöpfe. Jeder ist beschriftet:

| | wofür |
|---|---|
| **TV** | umschalten, Lautstärke, Programmzeitung, Aufnahmen |
| **Maus** | Mauszeiger schieben, klicken, scrollen |
| **Text** | Tastatur — für Suchfelder und Passwörter |
| **Sender** | Senderliste durchsuchen |
| **Optionen** | Bildübertragung, WLAN, Einstellungen |
| **Mehr** (☰) | Handy verbinden, Ton aufs Handy, Box herunterfahren |

---

## 4. Fernsehen

**Umschalten** geht im Reiter **TV**: *Sender +* und *Sender −*, oder
im Reiter **Sender** aus der Liste wählen. Das Suchfeld dort findet
einen Sender am Namen.

**Die Programmzeitung** öffnet der Knopf *Programm*. Darin:

* Oben stehen **Datums-Reiter** — heute, morgen, übermorgen. Das
  Programm reicht etwa vier Tage voraus.
* Mit **Pfeiltasten** oder der **Maus** bewegst du dich darin.
* Die Knöpfe **+** und **−** ziehen die Zeitachse breiter oder enger.

**Eine Sendung antippen** öffnet ein Fenster mit drei Möglichkeiten:

* **Einschalten** — sofort auf diesen Sender umschalten
* **Aufnehmen** — die Sendung wird mitgeschnitten, mit etwas Vor- und
  Nachlauf
* **Erinnern** — fünf Minuten vorher erscheint ein Hinweis auf dem
  Fernseher. Auf Wunsch schaltet die Box dann auch selbst um.

**Aufnahmen ansehen** geht über den Knopf *Aufn.* im Reiter TV.

---

## 5. WLAN einrichten

Im Reiter **Optionen**, Abschnitt *Netzwerk*:

1. **Suchen** antippen — die Box listet die Netze in Reichweite
2. Dein Netz auswählen
3. Passwort eintippen, **Verbinden**

Danach kannst du das Netzwerkkabel abziehen — die Box merkt sich das
Netz und wählt sich bei jedem Start von selbst wieder ein.

Der Abschnitt bleibt verborgen, wenn die Box gar kein Funkgerät hat.

---

## 6. Eigene Senderliste

Hast du eine eigene Liste als `.m3u` oder `.txt`:

1. Datei auf einen **USB-Stick** kopieren
2. Stick in die Box stecken
3. Die Fernbedienung bietet den Import von selbst an

Der Stick wird **nur lesend** eingehängt — die Box schreibt nichts
darauf und verändert nichts.

---

## 7. Die Box ausschalten

Im Menü (☰) stehen **„Box neu starten"** und **„Box herunterfahren"**.

Beide fragen vorher nach, und sie sagen dir, was es kostet:

* Beim **Abschalten** zeigt die Box jede vorgemerkte Aufnahme mit
  Titel, Sender und Uhrzeit. Eine ausgeschaltete Box nimmt nichts auf.
* Beim **Neustart** nennt sie nur, was die nächste Minute wirklich
  trifft — vor allem eine **laufende** Aufnahme, die dabei abbricht.
  Der bis dahin aufgenommene Teil bleibt erhalten und ist abspielbar.

Die Box darf dauerhaft laufen. Sie braucht wenig Strom und schaltet den
Bildschirm von selbst ab, wenn niemand zusieht.

---

## 8. Wenn etwas klemmt

**Der Fernseher bleibt schwarz.** Richtiger HDMI-Eingang? Die Box
braucht nach dem Einschalten etwa eine Minute.

**Das Handy findet die Box nicht.** Beide müssen im selben Netz sein —
nicht das Handy im Gastnetz und die Box im Hauptnetz. Statt
`pluggytv.local` lässt sich auch die IP-Adresse eingeben; sie steht auf
dem Fernseher unter dem QR-Code.

**Ein Sender ruckelt oder startet nicht.** Oft liegt es am Anbieter,
nicht an der Box. Einmal weg- und wieder hinschalten hilft meistens.
Bleibt es, lass den Sender aus — in der Senderliste gibt es dafür einen
Schalter.

**Das Bild sieht aus wie gekämmt**, mit waagerechten Streifen bei
Bewegung: Im Senderfenster steht die Einstellung *Entflechten*. Auf
**automatisch** stellen, oder bei hartnäckigen Fällen auf **nie**.

**Die Fernbedienung zeigt eine alte Fassung.** Seite im Browser neu
laden.

---

## Was die Box nicht tut

* Sie sendet nichts nach außen und legt kein Konto an.
* Sie speichert keine Sehgewohnheiten.
* Sie braucht keine Internetverbindung, um zu funktionieren — nur für
  die Sender selbst und die Programmzeitung.

Die Software ist quelloffen (GPLv3). Wer nachsehen will, was sie tut,
kann das: <https://github.com/Innobytix-IT/PluggyTV>
