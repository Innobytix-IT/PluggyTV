# Was auf die Box gehört

Diese Dateien gehören zum ausgelieferten Gerät, nicht zur Entwicklung —
anders als `werkzeuge/`, das ausdrücklich nur Messwerkzeug ist.

| Datei im Repo | Ort auf der Box |
|---|---|
| `box/pluggytv-start.sh` | `/home/pluggy/pluggytv-start.sh` (ausführbar, Eigentümer `pluggy`) |
| `box/xinitrc` | `/home/pluggy/.xinitrc` |

```bash
install -o pluggy -g pluggy -m 755 box/pluggytv-start.sh /home/pluggy/pluggytv-start.sh
install -o pluggy -g pluggy -m 755 box/xinitrc           /home/pluggy/.xinitrc
```

## Die Startkette

```
Autologin auf tty1
  → ~/.bash_profile          startx, aber nur auf tty1
    → ~/.xinitrc             Bildschirmschoner aus, unclutter
      → ~/pluggytv-start.sh  Server, warten, Browser   (im Hintergrund)
      → openbox-session
```

Bis zum 21.10.2026 endete die Kette bei openbox. Server und Browser hat
beim Aufbau immer jemand von Hand über SSH gestartet — nach einem Neustart
kam die Box als leere openbox-Sitzung hoch, und das sah von außen wie ein
Hänger aus. Eine Box, die man verkauft, muss nach einem Stromausfall von
allein wiederkommen.

## Vier Entscheidungen, die nicht offensichtlich sind

**Der Browser läuft im Kioskmodus**, nicht nur formatfüllend.
`--start-fullscreen` macht das Fenster bildschirmgroß, lässt die
Bedienleiste aber stehen. Am 21.10.2026 auf der Box gemessen:

    aussen       1920x1080
    innen        1920x993
    rahmen_hoch  87

87 Zeilen Tableiste und Adresszeile über dem Fernsehbild. Mit `--kiosk`
steht dort 0, und das Bild bekommt die vollen 1080 Zeilen.

**Kein systemd-Dienst.** Der Server nimmt den Bildschirm auf und bewegt
Maus und Tastatur, braucht also `DISPLAY` und `XAUTHORITY`. Die
Berechtigungsdatei heißt nach jedem X-Start anders
(`/tmp/serverauth.XXXXXXXX`) — ein Dienst mit festem Pfad wäre nach dem
nächsten Neustart kaputt. In der X-Sitzung stehen beide Werte von selbst
richtig.

**Der Browser wartet auf das Portal.** Das Einlesen der Programmdaten
kostete auf dem FUTRO S920 34,7 Sekunden. Wer vorher startet, zeigt dem
Zuschauer eine Fehlerseite.

**Die Absturzmarken werden vor jedem Start gelöscht.** Eine Box wird nicht
herunterfahren, sondern ausgesteckt. Chrome hält das für einen Absturz und
blendet beim nächsten Start „Seiten wiederherstellen?" mitten über das
Fernsehbild — und dahinter steht niemand, der es wegklicken könnte. Dazu
`--disable-session-crashed-bubble` und `--disable-features=Translate`, denn
die Übersetzungsleiste kam aus demselben Grund.

Beide Teile laufen in einer Wiederanlaufschleife: stirbt der Server oder
der Browser, kommt er nach wenigen Sekunden von selbst zurück. Die
Protokolle liegen in `~/pluggytv.log` und `~/chrome.log`.

## Zum Umstellen von Hand

`werkzeuge/box-neustart.sh` und `werkzeuge/box-browser.sh` starten Server
beziehungsweise Browser neu, ohne die Box durchzustarten — gedacht fürs
Einspielen von Änderungen.

## Offen: das BIOS muss noch umgestellt werden

Der Autostart nützt nichts, solange das Gerät beim Hochfahren auf einen
Tastendruck wartet. Beim FUTRO S920 ist das am 21.10.2026 passiert: nach
einem `systemctl reboot` kam er nicht wieder ans Netz — der Router meldete
„Zielhost nicht erreichbar", es war also nicht einmal Linux erreicht. Vor
Ort hilft Enter auf einer angeschlossenen Tastatur.

Für ein Gerät, das beim Kunden steht, ist das untragbar. Im BIOS muss
deshalb erreicht werden:

- **nach Stromausfall von selbst einschalten** (bei Fujitsu „After Power
  Failure: Power On")
- **bei POST-Fehlern nicht anhalten**, sondern durchlaufen — insbesondere
  nicht bei fehlender Tastatur
- **keine Boot-Auswahl abwarten**

Bis dahin gilt: **die Box nicht aus der Ferne neu starten.** Änderungen mit
`werkzeuge/box-neustart.sh` beziehungsweise `werkzeuge/box-browser.sh`
einspielen, die ohne Durchstarten auskommen.
