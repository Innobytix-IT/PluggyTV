/* PluggyTV - Bedienung im Handy-Browser
 *
 * Gegenueber dem Vorgaengerprojekt aendern sich zwei Dinge grundlegend:
 *
 * 1. Statt eines HTTP-Aufrufs pro Mausbewegung laeuft alles ueber eine offene
 *    WebSocket-Verbindung. Die 40-Millisekunden-Drosselung von damals ist
 *    damit ueberfluessig - sie war nur noetig, weil sich sonst die Anfragen
 *    stauten.
 *
 * 2. Jedes empfangene Bild wird bestaetigt. Der Server schickt das naechste
 *    erst danach. Bei schlechter Verbindung kommen dadurch weniger Bilder an,
 *    aber es baut sich kein Rueckstand auf. Genau der war der Grund, warum
 *    sich die Fernbedienung frueher "sekundenlang hinterher" anfuehlte.
 */

(() => {
  "use strict";

  // --- Kurzhilfen -----------------------------------------------------------

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const dot = $("#dot");
  const stateLabel = $("#state");
  const statsLabel = $("#stats");
  const canvas = $("#screen");
  const ctx = canvas.getContext("2d", { alpha: false });
  const hint = $("#screen-hint");

  let toastTimer = null;
  /** Taste, die ans Betriebssystem geht, falls kein Portal geoeffnet ist. */
  let ersatzTaste = "";


  /* --- Selbstauffrischung --------------------------------------------------
   *
   * Eine offene Seite merkt nicht, dass der Server inzwischen neuere Dateien
   * hat. Ein geladenes Skript tauscht sich nicht aus, auch bei "no-cache"
   * nicht - gefragt wird nur beim Laden. Das Handy liegt tagelang mit
   * offener Seite herum; dort faellt das nie auf. Es sieht dann so aus, als
   * sei eine Aenderung wirkungslos, und man sucht den Fehler an der falschen
   * Stelle. Genau das ist passiert, bei Hoch/Runter/OK.
   */
  function versionsWache(vorAufFrischen) {
    const meta = document.querySelector('meta[name="pluggytv-assets"]');
    const meins = meta ? meta.content : "";
    if (!meins) return;                    // Vorlage ohne Kennung: nichts tun

    let laeuftSchon = false;
    async function pruefen() {
      if (laeuftSchon) return;
      let stand;
      try {
        const antwort = await fetch("/api/version", { credentials: "same-origin" });
        stand = (await antwort.json()).assets;
      } catch (err) { return; }            // Server weg - beim naechsten Mal
      if (!stand || stand === meins) return;

      laeuftSchon = true;
      if (typeof vorAufFrischen === "function") vorAufFrischen();
      setTimeout(() => location.reload(), 1200);
    }

    setInterval(pruefen, 60000);

    // Und immer dann, wenn die Seite wieder sichtbar wird.
    //
    // Der Takt oben steht still, solange das Handy schlaeft. Wer entsperrt
    // und sofort eine Taste drueckt, arbeitet sonst noch minutenlang mit dem
    // alten Stand - und es sieht aus, als sei eine Korrektur wirkungslos.
    // Genau diesen Eindruck hatte der Anwender.
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) pruefen();
    });

    pruefen();
  }


  /* --- Fremd-Apps ----------------------------------------------------------
   *
   * Ein Knopf, der eine Auswahl aufklappt - kein Knopf je Dienst. Nach dem
   * dritten waere das Bedienfeld sonst zu, und die Fernbedienung soll mit
   * dem Daumen bedienbar bleiben.
   *
   * Welche Dienste es gibt, sagt der Server. Geschickt wird nur deren
   * Kennung, nie eine Adresse: sonst waere das ein Knopf, mit dem sich der
   * Browser am Fernseher auf jede beliebige Seite schicken laesst.
   */
  const Apps = {
    async open() {
      const feld = $("#apps-list");
      feld.innerHTML = '<div style="color:var(--text-dim);padding:8px">Wird geladen\u2026</div>';
      $("#apps-sheet").classList.add("open");

      let daten;
      try {
        const antwort = await fetch("/api/apps", { credentials: "same-origin" });
        daten = await antwort.json();
      } catch (err) {
        feld.innerHTML = '<div style="color:var(--text-dim);padding:8px">Liste nicht abrufbar</div>';
        return;
      }

      feld.innerHTML = "";
      const laeuft = daten.state && daten.state.running;

      // Der Rueckweg steht oben, wenn etwas laeuft - das ist dann das
      // Wahrscheinlichste, was jemand hier sucht.
      if (laeuft) {
        feld.appendChild(this.zeile("\u21a9", "Zur\u00fcck zum Portal",
          (daten.state.name || "Fremd-App") + " schlie\u00dfen", "back", true));
      }

      (daten.entries || []).forEach((e) => {
        feld.appendChild(this.zeile(e.symbol || "\u25b6", e.name,
          laeuft ? "statt der laufenden App" : "im Vollbild starten", e.id, false));
      });

      if (!(daten.entries || []).length && !laeuft) {
        feld.innerHTML = '<div style="color:var(--text-dim);padding:8px">' +
          'Keine Dienste eingerichtet \u2013 siehe config.json</div>';
      }
    },

    zeile(symbol, text, unterzeile, kennung, zurueck) {
      const knopf = document.createElement("button");
      knopf.className = "appact" + (zurueck ? " back" : "");
      knopf.innerHTML = '<span class="sym">' + symbol + "</span>" +
                        "<span>" + text + '<span class="sub">' + unterzeile + "</span></span>";
      knopf.addEventListener("click", () => {
        this.close();
        if (zurueck) Link.send({ t: "app", action: "back" });
        else Link.send({ t: "app", action: "start", id: kennung });
      });
      return knopf;
    },

    close() { $("#apps-sheet").classList.remove("open"); },

    init() {
      $("#apps-open").addEventListener("click", () => this.open());
      $("#apps-cancel").addEventListener("click", () => this.close());
      $("#apps-sheet").addEventListener("click", (e) => {
        if (e.target.id === "apps-sheet") this.close();
      });
    },
  };

  /* --- Menue ---------------------------------------------------------------
   *
   * Eine Einblendung, kein sechster Reiter: sie legt sich ueber die
   * laufende Ansicht, statt sie zu ersetzen. Genau das war die
   * Beschwerde - wer das Menue aufrief, musste die Hauptansicht
   * verlassen und sich danach wieder zurueckarbeiten. Jetzt steht man
   * nach dem Schliessen wieder da, wo man war.
   */
  const Menu = {
    open() { $("#menu-sheet").classList.add("open"); },
    close() { $("#menu-sheet").classList.remove("open"); },

    /* Adresse und QR-Code fuer ein weiteres Handy.
     *
     * Die PIN ist nicht dabei, und das ist Absicht: /api/pairing gibt
     * sie nur an das Geraet selbst heraus. Sie gilt, bis man sie
     * aendert, und steckt in jeder Sitzung, die daraus entsteht - eine
     * erbeutete Fernbedienung soll daraus keinen Dauerschluessel machen
     * koennen. Siehe api_pairing() in server.py. Deshalb zeigt die
     * Einblendung nur den halben Weg und sagt, wo der Rest steht.
     */
    async kopplung() {
      this.close();
      const feld = $("#pair-qr-m");
      feld.textContent = "Wird geladen";
      $("#pair-adr-m").textContent = "";
      $("#pair-name-m").textContent = "";
      $("#pair-sheet").classList.add("open");

      let daten;
      try {
        const antwort = await fetch("/api/pairing", { credentials: "same-origin" });
        if (!antwort.ok) throw new Error(String(antwort.status));
        daten = await antwort.json();
      } catch (err) {
        feld.textContent = "Verbindungsdaten nicht abrufbar";
        return;
      }

      // Der Server liefert den QR-Code als fertiges SVG - genauso holt
      // ihn die Portalseite in tv.js ab.
      if (daten.qr) feld.innerHTML = daten.qr;
      else feld.textContent = "kein QR-Code";

      $("#pair-adr-m").textContent = (daten.addresses || [])[0] || "";
      // Der feste Name steht daneben, nicht anstelle der Adresse: er
      // funktioniert nicht in jedem Netz.
      $("#pair-name-m").textContent = daten.name || "";
    },

    init() {
      $("#menu-open").addEventListener("click", () => this.open());
      $("#menu-cancel").addEventListener("click", () => this.close());
      $("#pair-open").addEventListener("click", () => this.kopplung());
      $("#box-neu").addEventListener("click", () => Abschalten.fragen("neu"));
      $("#box-aus").addEventListener("click", () => Abschalten.fragen("aus"));
      $("#pair-cancel").addEventListener("click",
        () => $("#pair-sheet").classList.remove("open"));

      // Daneben tippen schliesst - dasselbe wie bei den Apps, damit es
      // sich nicht je Einblendung anders anfuehlt.
      ["menu-sheet", "pair-sheet"].forEach((kennung) => {
        $("#" + kennung).addEventListener("click", (e) => {
          if (e.target.id === kennung) e.target.classList.remove("open");
        });
      });

      // Was im Menue einen Befehl ausloest, schliesst es auch: sonst
      // steht man nach "PC sperren" noch vor einer Einblendung, die
      // ihren Zweck erfuellt hat. Den Befehl selbst schickt der Versand
      // an document; hier wird nur zugeraeumt.
      $("#menu-sheet").addEventListener("click", (e) => {
        if (e.target.closest("[data-hotkey]")) this.close();
      });
    },
  };

  /* --- Die Box abschalten oder neu starten ---------------------------------
   *
   * Dazugekommen am 22.12.2026. Zwei Zeilen im Menue, dazwischen eine
   * Rueckfrage, die NACHZAEHLT, was gerade auf dem Spiel steht.
   *
   * Der Anwender hat den Grund genannt: eine ausgeschaltete Box startet
   * keine geplanten Aufnahmen. Ein allgemeiner Satz dazu wird nach dem
   * dritten Mal weggeklickt - deshalb holt die Rueckfrage beim Oeffnen
   * den Stand und setzt ihn hinein. Steht nichts an, bleibt der Kasten
   * leer und die Frage allein; dann ist das Abschalten harmlos und soll
   * auch so aussehen.
   *
   * Das Flag "bestaetigt" geht erst mit dem zweiten Druck an den Server.
   * Abgelehnt wird dort, nicht hier - siehe abschalten.ausfuehren().
   */
  const Abschalten = {
    weg: "",

    async fragen(weg) {
      this.weg = weg;
      const neu = weg === "neu";
      $("#aus-titel").textContent =
        neu ? "Box neu starten?" : "Box wirklich abschalten?";
      $("#aus-frage").textContent = neu
        ? "M\u00f6chten Sie die Box neu starten? Sie ist etwa eine Minute weg."
        : "M\u00f6chten Sie die Box wirklich vollst\u00e4ndig abschalten?";
      $("#aus-ja").textContent = neu ? "Neu starten" : "Abschalten";

      // Erst leeren: Der Stand vom letzten Mal waere hier eine Luege.
      const warnung = $("#aus-warnung");
      warnung.style.display = "none";
      warnung.textContent = "";
      const posten = $("#aus-posten");
      posten.style.display = "none";
      posten.innerHTML = "";
      $("#aus-hinweis").textContent = "";
      $("#menu-sheet").classList.remove("open");
      $("#aus-sheet").classList.add("open");

      let stand;
      try {
        // Den Weg mitgeben: Ein Neustart kostet anderes als ein
        // Abschalten, und der Satz faellt entsprechend anders aus.
        const antwort = await fetch(
          "/api/abschalten?weg=" + encodeURIComponent(weg),
          { credentials: "same-origin" });
        stand = await antwort.json();
      } catch (err) {
        return;                         // ohne Auskunft bleibt die Frage allein
      }
      if (!stand.moeglich) {
        warnung.textContent = stand.grund
          || "Auf diesem Ger\u00e4t nicht m\u00f6glich";
        warnung.style.display = "";
        $("#aus-ja").disabled = true;
        return;
      }
      $("#aus-ja").disabled = false;
      if (stand.satz) {
        // Der Nachsatz richtet sich danach, was wirklich dasteht.
        // "Diese Aufnahmen koennen dann nicht starten" ueber einer
        // Liste, in der auch eine Erinnerung steht, waere falsch - und
        // genau das stand am 22.12.2026 kurz da.
        const nurAufnahmen = !(stand.erinnerungen > 0);
        // Beim Neustart hiess es bis zum 22.12.2026 "Waehrend des
        // Neustarts laeuft davon nichts" - wahr, aber viel zu milde.
        // Der Anwender hat daraufhin neu gestartet, und "Die
        // Restposten-Kings" brach nach 25 von 72 Minuten ab. Jetzt
        // sagt der Satz, was PASSIERT, und der Nachsatz, was davon
        // bleibt: Das Bruchstueck ist abspielbar, der Rest ist weg.
        let nachsatz;
        if (neu) {
          nachsatz = stand.laeuft > 0
            ? " Der bisherige Teil bleibt als Aufnahme erhalten:"
            : " W\u00e4hrend des Neustarts l\u00e4uft davon nichts:";
        } else {
          nachsatz = nurAufnahmen
            ? " Diese Aufnahmen k\u00f6nnen dann nicht starten:"
            : " Das f\u00e4llt dann aus \u2013 eine ausgeschaltete Box startet"
              + " davon nichts:";
        }
        warnung.textContent = stand.satz + nachsatz;
        warnung.style.display = "";
      }
      this.postenZeigen(posten, stand.posten || []);
      if (stand.naechstes) {
        const z = new Date(stand.naechstes);
        if (!isNaN(z)) {
          $("#aus-hinweis").textContent = "Das N\u00e4chste w\u00e4re um "
            + z.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
            + " Uhr.";
        }
      }
    },

    /** Was ausfaellt, einzeln und beim Namen.
     *
     * "2 Aufnahmen sind vorgemerkt" wiegt leichter als "Tatort, heute
     * 20:15 auf Das Erste" - genau deshalb steht das hier.
     *
     * Hoechstens fuenf, danach "und 3 weitere": Eine Liste, die laenger
     * ist als das Fenster, schiebt die Knoepfe aus dem Bild.
     */
    postenZeigen(ziel, liste) {
      if (!liste.length) return;
      const HOECHSTENS = 5;
      const heute = new Date();

      liste.slice(0, HOECHSTENS).forEach((p) => {
        const li = document.createElement("li");
        if (p.art === "laeuft") li.className = "jetzt";

        const wann = document.createElement("span");
        wann.className = "wann";
        if (p.art === "laeuft") {
          wann.textContent = "l\u00e4uft";
        } else {
          const z = new Date(p.start);
          if (isNaN(z)) {
            wann.textContent = "\u2013";
          } else {
            // Der Tag nur, wenn es nicht heute ist - sonst liest man
            // dreimal dasselbe Datum.
            const uhr = z.toLocaleTimeString([],
              { hour: "2-digit", minute: "2-digit" });
            wann.textContent = z.toDateString() === heute.toDateString()
              ? uhr
              : z.toLocaleDateString([], { weekday: "short" }) + " " + uhr;
          }
        }

        const was = document.createElement("span");
        was.className = "was";
        was.textContent = p.titel || (p.art === "erinnerung"
          ? "Erinnerung" : "Aufnahme");
        if (p.sender || p.art === "erinnerung") {
          const wo = document.createElement("span");
          wo.className = "wo";
          wo.textContent = (p.art === "erinnerung" ? "Erinnerung" : "Aufnahme")
            + (p.sender ? " \u00b7 " + p.sender : "");
          was.appendChild(wo);
        }

        li.append(wann, was);
        ziel.appendChild(li);
      });

      if (liste.length > HOECHSTENS) {
        const mehr = document.createElement("li");
        mehr.className = "mehr";
        mehr.textContent = "und " + (liste.length - HOECHSTENS) + " weitere";
        ziel.appendChild(mehr);
      }
      ziel.style.display = "";
    },

    schliessen() { $("#aus-sheet").classList.remove("open"); },

    async los() {
      const knopf = $("#aus-ja");
      knopf.disabled = true;
      knopf.textContent = "\u2026";
      try {
        const antwort = await fetch("/api/abschalten", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          // Genau hier entsteht die Zusage, und nur hier.
          body: JSON.stringify({ weg: this.weg, bestaetigt: true }),
        });
        const erg = await antwort.json();
        if (!erg.ok) {
          knopf.disabled = false;
          knopf.textContent = this.weg === "neu" ? "Neu starten" : "Abschalten";
          toast(erg.error || "Ging nicht");
          return;
        }
      } catch (err) {
        // Die Verbindung bricht beim Abschalten ohnehin ab - das ist
        // kein Fehler, sondern das erwartete Ende.
      }
      this.schliessen();
      toast(this.weg === "neu"
        ? "Die Box startet neu \u2013 gleich ist sie wieder da"
        : "Die Box f\u00e4hrt herunter");
    },

    init() {
      $("#aus-abbrechen").addEventListener("click", () => this.schliessen());
      $("#aus-ja").addEventListener("click", () => this.los());
      $("#aus-sheet").addEventListener("click", (e) => {
        if (e.target.id === "aus-sheet") this.schliessen();
      });
    },
  };

  /* --- Senderdatei von einem Datentraeger ----------------------------------
   *
   * Begruendung des Anwenders vom 07.12.2026: "im echten leben hat
   * niemand eine Tastatur an der PluggyTV Box." Eine ganze Senderliste
   * ueber eine Bildschirmtastatur einzugeben macht niemand - erst recht
   * kein Kunde, der eine fertige Box bekommt. Ein Stick dagegen ist in
   * zwei Sekunden eingesteckt.
   *
   * Hier wird nur gefragt und angezeigt. Eingehaengt hat das System
   * laengst (box/pluggytv-stick.sh), und uebernommen wird erst auf
   * Knopfdruck - mit Vorschau, was hereinkaeme.
   */
  const Stick = {
    funde: [],
    gemeldet: "",        // wofuer schon ein Hinweis kam
    gewaehlt: null,

    TAKT_MS: 8000,

    async pruefen() {
      // Im Hintergrund nicht fragen: die Fernbedienung liegt oft
      // minutenlang in der Tasche, und jeder Takt kostet Funk.
      if (document.hidden) return;
      let daten;
      try {
        const antwort = await fetch("/api/stick", { credentials: "same-origin" });
        if (!antwort.ok) return;
        daten = await antwort.json();
      } catch (err) { return; }

      this.funde = daten.found || [];
      this.standPruefen();
      const zeile = $("#stick-open");
      if (!this.funde.length) {
        zeile.style.display = "none";
        this.gemeldet = "";
        return;
      }

      const erster = this.funde[0];
      zeile.style.display = "";
      $("#stick-unterzeile").textContent = this.funde.length > 1
        ? this.funde.length + " Dateien gefunden"
        : erster.name + (erster.art === "quellen"
            ? " - Quellenliste, " + (erster.quellen || 0) + " Seiten"
            : (erster.sender ? " - " + erster.sender + " Sender" : ""));

      // Nur einmal je Datentraeger melden, nicht alle acht Sekunden.
      const kennung = this.funde.map((f) => f.traeger + "/" + f.name).join("|");
      if (kennung !== this.gemeldet) {
        this.gemeldet = kennung;
        // Auch hier beim Namen nennen: wer eine Quellenliste ansteckt,
        // soll nicht "Senderdatei" lesen und etwas anderes erwarten.
        const arten = new Set(this.funde.map((f) => f.art || "sender"));
        toast(arten.has("quellen") && arten.size === 1
          ? "Quellenliste erkannt"
          : (arten.size > 1 ? "Sender- und Quellenliste erkannt"
                            : "Neue Senderdatei erkannt"));
      }
    },

    zeile(fund, gewaehlt) {
      const knopf = document.createElement("button");
      knopf.className = "appact" + (gewaehlt ? " back" : "");
      /* Nicht die ersten sechs Namen - die sagen nichts darueber, was
         passieren wuerde. Am 08.12.2026 enthielt die zuletzt erzeugte
         Liste dieselben 16 Sender mit zehn Minuten Versatz; die Namen
         sahen richtig aus, die Adressen waren die schlechteren. */
      const v = fund.vergleich;
      const quellen = fund.art === "quellen";
      let unten;
      if (quellen) {
        // Eine Quellenliste zaehlt SEITEN, keine Sender. Dieselben
        // Zahlen mit denselben Woertern wie bei einer Senderliste zu
        // zeigen waere die sicherste Art, beides zu verwechseln.
        if (v) {
          const t = [];
          if (v.neu && v.neu.length) t.push(v.neu.length + " neue Seiten");
          if (v.bekannt && v.bekannt.length) t.push(v.bekannt.length + " schon bekannt");
          if (v.wegfallend && v.wegfallend.length) {
            t.push("bei Ersetzen weg: " + v.wegfallend.length);
          }
          unten = t.length ? t.join(" · ") : "nichts zu ändern";
        } else {
          unten = (fund.quellen || 0) + " Seiten";
        }
      } else if (fund.sender === null) {
        unten = "nicht lesbar";
      } else if (v) {
        const t = [];
        if (v.changed) t.push(v.changed + " Adressen aendern sich");
        if (v.new) t.push(v.new + " neu");
        if (v.same) t.push(v.same + " unveraendert");
        if (v.foreign) t.push(v.foreign + " schon in der Senderliste");
        if (v.gone) t.push("bei Ersetzen weg: " + v.gone_names.join(", "));
        unten = t.length ? t.join(" · ") : "nichts zu aendern";
      } else {
        unten = fund.sender + " Sender: " + (fund.namen || []).join(", ");
      }
      unten += " · " + fund.traeger;
      // Die Art steht VOR dem Dateinamen, nicht hinter den Zahlen:
      // Der Anwender soll sie sehen, bevor er den Namen liest.
      const marke = quellen
        ? '<b class="art art-quellen">Quellenliste</b> '
        : '<b class="art art-sender">Senderliste</b> ';
      knopf.innerHTML = '<span class="sym">' +
        (quellen ? "⌕" : (fund.bevorzugt ? "★" : "▸")) + "</span><span>" +
        marke + fund.name +
        '<span class="sub">' + unten + "</span></span>";
      knopf.addEventListener("click", () => {
        this.gewaehlt = fund;
        this.zeichnen();
      });
      return knopf;
    },

    zeichnen() {
      const feld = $("#stick-liste");
      feld.innerHTML = "";
      this.funde.forEach((f) => {
        feld.appendChild(
          this.zeile(f, this.gewaehlt && f.pfad === this.gewaehlt.pfad));
      });
      this.artAnzeigen();
    },

    // Titel, Hinweis und Knoepfe richten sich nach dem, was gewaehlt ist.
    artAnzeigen() {
      const quellen = Boolean(this.gewaehlt && this.gewaehlt.art === "quellen");
      $("#stick-titel").textContent = quellen
        ? "Quellenliste übernehmen"
        : "Sender einlesen";
      $("#stick-hinweis-sender").style.display = quellen ? "none" : "";
      $("#stick-hinweis-quellen").style.display = quellen ? "" : "none";
      $("#stick-suchzeile").style.display = quellen ? "" : "none";
    },

    oeffnen() {
      Menu.close();
      this.gewaehlt = this.funde.length ? this.funde[0] : null;
      this.zeichnen();
      $("#stick-sheet").classList.add("open");
    },

    schliessen() { $("#stick-sheet").classList.remove("open"); },

    // Liegt eine Quellenliste auf der Box, laesst sie sich jederzeit
    // erneut abarbeiten - ohne Stick. Genau das ist der Fall, der im
    // Alltag haeufiger vorkommt als der erste Import: Am 11.12.2026 war
    // wer.hopslan.com ueber Nacht eine geparkte Domain, und alle
    // sechzehn privaten Sender waren tot. Die Quellenliste hatte sich
    // dabei nicht geaendert, nur das, was hinter ihr liegt.
    async standPruefen() {
      let daten;
      try {
        const antwort = await fetch("/api/quellen", { credentials: "same-origin" });
        if (!antwort.ok) return;
        daten = await antwort.json();
      } catch (err) { return; }
      const zeile = $("#quellen-open");
      if (!zeile) return;
      if (!daten.count) { zeile.style.display = "none"; return; }
      zeile.style.display = "";
      $("#quellen-unterzeile").textContent =
        daten.count + " Seiten" + (daten.running ? " – Suche läuft" : "");
    },

    async suchen() {
      let daten;
      try {
        const antwort = await fetch("/api/quellen/suchen", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" }, body: "{}",
        });
        daten = await antwort.json();
      } catch (err) {
        toast("Suche konnte nicht starten");
        return;
      }
      if (!daten.ok) { toast(daten.error || "Suche konnte nicht starten"); return; }
      this.schliessen();
      toast(daten.total + " Seiten werden abgesucht…");
    },

    // Fortschritt kommt ueber die WebSocket-Verbindung, Seite fuer
    // Seite. Ueber Mobilfunk dauert das pro Seite Sekunden - ohne
    // Rueckmeldung sieht das aus, als sei nichts passiert.
    fortschritt(msg) {
      if (msg.phase === "progress") {
        toast(msg.done + "/" + msg.total + ": " + msg.quelle + " – " +
              (msg.gefunden ? ("gefunden: " + msg.name) : (msg.fehler || "nichts")));
        return;
      }
      if (msg.phase !== "done") return;
      // Die Unterzeile steht auf "Suche laeuft" - auch wenn die Suche
      // scheitert. Sonst bliebe sie fuer immer so stehen.
      this.quellenzeile();
      if (msg.fehler) { toast("Suche abgebrochen: " + msg.fehler); return; }
      const t = ["Suche fertig: " + msg.gefunden + " von " + msg.total + " Seiten"];
      if (msg.erneuert) t.push(msg.erneuert + " Adressen erneuert");
      if (msg.neu) t.push(msg.neu + " neu");
      if (msg.ohne_fund) t.push(msg.ohne_fund + " ohne Fund");
      toast(t.join(", "));
    },

    /* Zeigt die Menuezeile "Sender suchen", sobald eine Quellenliste
       auf der BOX liegt - ohne Stick.

       Vom Anwender angestossen: "dann koennte man das interne
       crawlertool auch dann laufen lassen wenn kein usb stick mit
       einer crawlerliste angesteckt ist." Der Server konnte das
       schon, der Knopf war angeschlossen - nur machte ihn niemand
       sichtbar. Er stand auf display:none, und das blieb er.

       Nicht im Achtsekundentakt: Eine gespeicherte Liste aendert sich
       nur beim Einlesen. Einmal beim Verbinden und danach genuegt. */
    async quellenzeile() {
      const zeile = $("#quellen-open");
      if (!zeile) return 0;
      let anzahl = 0;
      try {
        const antwort = await fetch("/api/quellen",
                                    { credentials: "same-origin" });
        const daten = await antwort.json();
        anzahl = daten.ok ? (daten.count || 0) : 0;
        // Laeuft gerade eine Suche, soll niemand eine zweite starten.
        if (daten.running) {
          zeile.style.display = "";
          $("#quellen-unterzeile").textContent = "Suche l\u00e4uft\u2026";
          return anzahl;
        }
      } catch (err) {
        // Kein Netz zur Box: dann lieber nichts anbieten, als einen
        // Knopf, der ins Leere greift.
        anzahl = 0;
      }
      zeile.style.display = anzahl ? "" : "none";
      if (anzahl) {
        $("#quellen-unterzeile").textContent =
          anzahl + (anzahl === 1 ? " Seite" : " Seiten") + " gespeichert";
      }
      return anzahl;
    },

    async einlesen(ersetzen) {
      if (!this.gewaehlt) { toast("Keine Datei gewaehlt"); return; }
      const name = this.gewaehlt.name;
      toast(ersetzen ? "Ersetze die private Liste..." : "Lese ein...");
      let daten;
      try {
        const antwort = await fetch("/api/stick/import", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ path: this.gewaehlt.pfad,
                                 replace: Boolean(ersetzen) }),
        });
        daten = await antwort.json();
      } catch (err) {
        toast("Einlesen fehlgeschlagen");
        return;
      }
      if (daten.art !== "quellen") this.schliessen();
      if (!daten.ok) {
        toast(daten.error || "Einlesen fehlgeschlagen");
        return;
      }
      if (daten.art === "quellen") {
        // Eine Quellenliste hat nichts eingelesen, sondern eine Aufgabe
        // abgelegt. Das muss die Meldung auch sagen - sonst sucht der
        // Anwender die neuen Sender in der Liste und findet keine.
        const q = [];
        if (daten.neu && daten.neu.length) q.push(daten.neu.length + " neue Seiten");
        if (daten.bekannt && daten.bekannt.length) q.push(daten.bekannt.length + " schon bekannt");
        if (daten.entfernt) q.push(daten.entfernt + " entfernt");
        q.push("jetzt " + daten.nachher + " Seiten");
        toast(name + ": " + q.join(", "));
        // Und gleich losgehen. So hat der Anwender es beschrieben:
        // "nach dem automatischen kopiervorgang, startet dann
        // automatisch das crawler-tool". Der Knopf bleibt trotzdem -
        // fuer den zweiten Durchlauf, wenn ein Anbieter umgezogen ist.
        // Die gespeicherte Liste ist gewachsen - die Menuezeile soll
        // das sofort zeigen, nicht erst beim naechsten Verbinden.
        this.quellenzeile();
        await this.suchen();
        return;
      }

      /* Zahlen fuer das, was sich geaendert hat - Namen fuer das, was
         verschwunden ist. Wer BILD TV verliert, soll lesen koennen, dass
         es BILD TV war, und nicht "1 entfernt". */
      const teile = [];
      if (daten.updated) teile.push(daten.updated + " erneuert");
      if (daten.added) teile.push(daten.added + " neu");
      if (daten.unchanged) teile.push(daten.unchanged + " unveraendert");
      if (daten.foreign) teile.push(daten.foreign + " schon in der Senderliste");
      if (daten.removed) {
        const fort = daten.removed_names || [];
        teile.push(fort.length && fort.length <= 3
          ? "entfernt: " + fort.join(", ")
          : daten.removed + " entfernt");
      }
      if (!teile.length) teile.push("alles schon so");
      toast(name + ": " + teile.join(", "));
    },

    init() {
      $("#stick-open").addEventListener("click", () => this.oeffnen());
      $("#stick-cancel").addEventListener("click", () => this.schliessen());
      $("#stick-ergaenzen").addEventListener("click", () => this.einlesen(false));
      $("#stick-ersetzen").addEventListener("click", () => this.einlesen(true));
      $("#stick-suchen").addEventListener("click", () => this.suchen());
      const q = $("#quellen-open");
      if (q) q.addEventListener("click", () => { Menu.close(); this.suchen(); });
      this.quellenzeile();
      this.standPruefen();
      $("#stick-sheet").addEventListener("click", (e) => {
        if (e.target.id === "stick-sheet") this.schliessen();
      });
      this.pruefen();
      setInterval(() => this.pruefen(), this.TAKT_MS);
      // Nach dem Zurueckholen sofort nachsehen, statt bis zum naechsten
      // Takt zu warten: eingesteckt wird meistens, waehrend das Handy
      // aus der Hand liegt.
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) this.pruefen();
      });
    },
  };

  function toast(message) {
    const el = $("#toast");
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
  }

  function buzz(ms) {
    if (navigator.vibrate) navigator.vibrate(ms);
  }

  // --- Verbindung -----------------------------------------------------------

  /* Der Entertain-Modus: Zeitversetzung fuer alle Sender.
   *
   * Eigener Weg statt "t: set" ueber den WebSocket, und das mit Absicht:
   * "set" traegt die Einstellungen der Bildvorschau, die im Speicher
   * leben und erst auf "Als Standard speichern" in die Datei wandern.
   * Dieser Schalter gehoert in die config.json, sobald er umgelegt wird -
   * wer ihn anfasst, fasst ihn einmal im Jahr an und erwartet nicht, ihn
   * danach noch speichern zu muessen.
   */
  /* --- Der Systemton der Box -----------------------------------------------
   *
   * Der Anwender geht vor die Tuer und moechte weiterhoeren. Uebertragen
   * wird nicht der Sendestrom, sondern was aus dem HDMI-Ausgang kommt -
   * damit traegt es auch Netflix, Joyn und abgespielte Aufnahmen. Die
   * Begruendung im Einzelnen steht in pluggytv/ton.py.
   *
   * DREI DINGE, DIE HIER ANDERS SIND ALS BEIM BILD
   *
   *   1. Ein gewoehnliches <audio>-Element, kein WebSocket. Der Fall ist
   *      "Handy in der Tasche, Bildschirm gesperrt"; ein von JavaScript
   *      gefuetterter Strom stirbt dann, besonders auf iOS.
   *
   *   2. Kein Blick auf den offenen Reiter. Beim Bild entscheidet
   *      videoPruefen() zusaetzlich, ob gerade jemand hinsieht - beim Ton
   *      waere das genau verkehrt.
   *
   *   3. Der Browser wird GEFRAGT, nicht erkannt. canPlayType sagt, was
   *      er wirklich abspielt; eine Kennungszeichenkette ist eine
   *      Behauptung. Dieselbe Lehre wie bei field_order und den
   *      Kammartefakten: nicht die Beschriftung lesen, sondern messen.
   */
  const Ton = {
    //: Welchen Weg dieser Browser kann. Einmal ermittelt, dann gemerkt.
    _weg: null,

    weg() {
      if (this._weg) return this._weg;
      const a = $("#ton");
      // canPlayType gibt "probably", "maybe" oder "" zurueck. Alles
      // ausser "" zaehlt: "maybe" heisst, der Browser traut es sich zu,
      // und mehr kann er vor dem ersten Byte nicht wissen.
      const kannOpus = a && (a.canPlayType('audio/ogg; codecs="opus"')
                             || a.canPlayType('audio/webm; codecs="opus"'));
      this._weg = kannOpus ? "opus" : "aac";
      return this._weg;
    },

    laeuft() {
      const a = $("#ton");
      return Boolean(a && a.src && !a.paused);
    },

    /** Anschalten. MUSS aus einem Klick heraus gerufen werden.
     *
     * Browser lassen Ton nur nach einer Beruehrung anlaufen. Der Klick
     * auf das Kaestchen ist diese Beruehrung - deshalb braucht es weder
     * einen zweiten Knopf noch ein "Antippen zum Hoeren" wie im Portal,
     * und deshalb wird der Schalter auch nicht gemerkt.
     */
    async an() {
      const a = $("#ton");
      if (!a) return false;
      // Mit Zeitstempel, damit ein zweiter Versuch nicht die
      // abgebrochene Antwort von eben aus dem Zwischenspeicher holt.
      a.src = `/api/ton.${this.weg()}?t=${Date.now()}`;
      try {
        await a.play();
        return true;
      } catch (err) {
        this.aus();
        return false;
      }
    },

    /** Ausschalten - und zwar wirklich.
     *
     * pause() allein genuegt NICHT: die Verbindung bliebe offen, und auf
     * der Box liefe der ffmpeg weiter. Erst das Entfernen der Quelle und
     * load() legen sie auf, und dann faellt drueben das finally in
     * ton.py.
     */
    aus() {
      const a = $("#ton");
      if (!a) return;
      a.pause();
      a.removeAttribute("src");
      try { a.load(); } catch (err) { /* nichts zu laden ist in Ordnung */ }
    },
  };

  const Zeitversetzung = {
    async laden() {
      try {
        const antwort = await fetch("/api/zeitversetzung",
                                    { credentials: "same-origin" });
        if (!antwort.ok) return;
        this.anwenden(await antwort.json());
      } catch (err) { /* ohne Stand bleibt der Schalter, wie er steht */ }
    },

    anwenden(stand) {
      const schalter = $("#opt-zeitversetzung");
      if (schalter) schalter.checked = Boolean(stand.an);
      const hinweis = $("#zeitversetzung-hinweis");
      if (!hinweis || !stand.an) return;
      // Wo die Segmente wirklich liegen, nicht wo sie liegen sollen:
      // ohne Arbeitsspeicher-Ordner landen sie doch auf der Platte, und
      // das darf hier nicht verschwiegen werden.
      const sekunden = Number(stand.sekunden) || 0;
      hinweis.innerHTML =
        "An. R&uuml;cklauf " + Math.round(sekunden / 60) + " Minuten, "
        + (stand.liegt_im_speicher
           ? "im Arbeitsspeicher &ndash; die SSD wird nicht beschrieben."
           : "auf der Platte &ndash; rund 1,9 GB je Stunde.")
        + " Zur&uuml;ck mit <b>&#9194; 30 s</b>.";
    },

    async schalten(an) {
      try {
        const antwort = await fetch("/api/zeitversetzung", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify({ an: Boolean(an) }),
        });
        const stand = await antwort.json();
        if (!antwort.ok || !stand.ok) {
          toast("Zeitversetzung liess sich nicht umstellen");
          this.laden();
          return;
        }
        this.anwenden(stand);
        toast(stand.an
              ? "Zeitversetzung an – der Fernseher startet neu"
              : "Zeitversetzung aus – Zappen ist wieder sofort");
      } catch (err) {
        toast("Zeitversetzung liess sich nicht umstellen");
        this.laden();
      }
    },
  };

  const Link = {
    ws: null,
    retry: 0,
    //: Ob gerade Bilder angefordert werden. Ergibt sich aus den beiden
    //: Werten darunter - nie von Hand setzen, sondern videoPruefen() rufen.
    wantVideo: false,

    //: Darf ueberhaupt ein Bild kommen? Der Schalter in den Einstellungen.
    //:
    //: Steht von sich aus auf AUS. Die Bildschirmaufnahme ist der teuerste
    //: Posten im ganzen System - die Messung steht bei videoPruefen()
    //: direkt darunter -, und wer nur umschalten, die Lautstaerke regeln
    //: oder einen Sender waehlen will, braucht sie nie. Wer sie will,
    //: setzt den Haken.
    //:
    //: Beim naechsten Aufruf steht er wieder auf aus, und das ist Absicht:
    //: eine teure Betriebsart soll man wollen muessen, nicht erben. Die
    //: Fernbedienung merkt sich ohnehin keine Einstellungen.
    videoErlaubt: false,

    //: Wird gerade eines gebraucht? Haengt am offenen Reiter.
    videoNoetig: false,

    /** Bilduebertragung an den tatsaechlichen Bedarf anpassen.
     *
     * Das Bild ist nicht umsonst zu haben. Gemessen auf der Fernsehbox
     * (Fujitsu S920, zwei Kerne), echter 1080p-Sender:
     *
     *     Bild an:   17,1 Prozent der Einzelbilder verworfen, 0,2 % CPU frei
     *     Bild aus:   0,27 Prozent verworfen,                45,6 % CPU frei
     *
     * Die Bildschirmaufnahme allein zog 40 Prozent der Maschine. Frueher
     * forderte jede verbundene Fernbedienung das Bild sofort an - auch wenn
     * sie in der Hosentasche lag und niemand hinsah.
     *
     * Gebraucht wird es nur dort, wo man ohne es blind waere: beim
     * Touchfeld (wohin zielt die Maus?) und bei der Tastatur (kommt an, was
     * ich tippe?). Auf der Tastenseite, in der Senderliste und in den
     * Einstellungen braucht es niemand - dort steuert man das Portal ueber
     * Befehle, nicht ueber den Zeiger.
     */
    videoPruefen() {
      const soll = this.videoErlaubt && this.videoNoetig;
      if (soll === this.wantVideo) return;
      this.wantVideo = soll;
      this.send({ t: "video", on: soll });
    },
    frames: 0,
    bytes: 0,
    lastStatsAt: 0,
    lastPingAt: 0,
    latency: null,
    pongPending: 0,
    waking: false,
    retryTimer: null,
    lastWakeToast: 0,

    url() {
      const scheme = location.protocol === "https:" ? "wss:" : "ws:";
      return `${scheme}//${location.host}/ws`;
    },

    connect() {
      // Immer nur eine Verbindung gleichzeitig aufbauen.
      //
      // Ohne diese Sperre entstehen parallele Wiederholungsketten: jeder
      // Aufruf legt eine neue an, und jede gescheiterte Verbindung startet
      // ueber onclose die naechste. Nach kurzer Zeit weigert sich der Browser
      // mit "Insufficient resources", weitere Sockets zu oeffnen - die
      // Fernbedienung verbindet sich dann nie wieder, auch wenn der Server
      // laengst zurueck ist.
      if (this.ws && (this.ws.readyState === WebSocket.CONNECTING ||
                      this.ws.readyState === WebSocket.OPEN)) return;
      clearTimeout(this.retryTimer);
      this.retryTimer = null;

      this.setState("warn", "verbinde…");
      let ws;
      try {
        ws = new WebSocket(this.url());
      } catch (err) {
        this.scheduleRetry();
        return;
      }
      ws.binaryType = "arraybuffer";
      this.ws = ws;

      ws.onopen = () => {
        this.retry = 0;
        this.pongPending = 0;
        this.waking = false;
        this.setState("on", "verbunden");
        this.send({ t: "video", on: this.wantVideo });
        this.send({ t: "status" });
        this.ping();
      };

      ws.onmessage = (event) => {
        if (typeof event.data === "string") this.onJson(event.data);
        else this.onFrame(event.data);
      };

      ws.onclose = () => {
        // Nur aufraeumen, wenn es die aktuelle Verbindung ist. Ein spaet
        // eintreffendes onclose einer alten wuerde sonst die frische
        // Verbindung aus this.ws loeschen.
        if (this.ws !== ws) return;
        this.ws = null;
        this.setState("off", "getrennt");
        this.scheduleRetry();
      };

      ws.onerror = () => { /* onclose folgt ohnehin */ };
    },

    scheduleRetry() {
      // Genau ein Zeitgeber. Mehrere gleichzeitig ergaeben parallele Ketten,
      // die sich gegenseitig hochschaukeln, bis dem Browser die Sockets
      // ausgehen.
      if (this.retryTimer) return;
      // Wachsender Abstand, gedeckelt bei fuenf Sekunden. Ohne Deckel wuerde
      // die Fernbedienung nach laengerem Standby minutenlang nicht zurueckkommen.
      const delay = Math.min(5000, 300 * Math.pow(1.6, this.retry++));
      this.retryTimer = setTimeout(() => {
        this.retryTimer = null;
        this.connect();
      }, delay);
    },

    setState(cls, text) {
      dot.className = cls;
      stateLabel.textContent = text;
    },

    get open() {
      return this.ws && this.ws.readyState === WebSocket.OPEN;
    },

    send(payload) {
      if (!this.open) {
        // Nicht stillschweigend verschlucken. Vorher verschwand ein
        // Tastendruck bei toter Verbindung spurlos - man drueckte und nichts
        // geschah, ohne jeden Hinweis worauf das zurueckging.
        this.wakeUp();
        return false;
      }
      try {
        this.ws.send(JSON.stringify(payload));
        return true;
      } catch (err) {
        this.wakeUp();
        return false;
      }
    },

    /** Verbindung absichtlich aufgeben, wenn die Seite aus dem Blick geraet.
     *
     * Der Grund ist ein gemeldeter Fehler, der wie ein Geist aussah: die
     * Senderliste am Fernseher blendete sich Minuten nach dem Weglegen des
     * Handys von selbst wieder ein. Im Protokoll kam der zugehoerige Befehl
     * 73 Sekunden nach dem letzten Tastendruck an.
     *
     * Die Erklaerung liegt unterhalb des Browsers: ein abgeschicktes Paket
     * liegt im Sendepuffer des Telefons, wenn das Funkmodul einschlaeft, und
     * geht erst hinaus, wenn es wieder aufwacht. Beim Server trifft es dann
     * ein, als waere die Taste gerade gedrueckt worden - nur eben zu einem
     * Zeitpunkt, an dem niemand mehr etwas anfassen wollte.
     *
     * Wird die Verbindung dagegen geschlossen, verwirft das Betriebssystem
     * den Rest. Was nicht rausging, geht auch spaeter nicht raus. Beim
     * Aufwachen wird ohnehin neu verbunden.
     */
    schlafen() {
      clearTimeout(this.retryTimer);
      this.retryTimer = null;
      const alt = this.ws;
      this.ws = null;
      if (!alt) return;
      try { alt.onclose = null; alt.close(); } catch (err) { /* schon zu */ }
      this.setState("off", "getrennt");
    },

    /** Sofort neu verbinden statt auf den naechsten Wiederholungsversuch zu warten.
     *
     * Mit hart=true auch dann, wenn der Browser die Verbindung noch fuer
     * offen haelt. Das ist der Fall, der die Fernbedienung nach dem Sperren
     * des Handys tot zuruecklaesst: der Socket steht auf OPEN, es fliesst
     * aber nichts mehr. heartbeat() erkannte das nach drei unbeantworteten
     * Lebenszeichen richtig - und rief dann wakeUp(), das wegen genau dieses
     * OPEN sofort wieder zurueckkehrte. Erkannt, nie repariert; es half nur
     * das Neuladen der Seite.
     */
    wakeUp(hart) {
      if (this.waking) return;
      if (this.open && !hart) return;
      // Baut gerade schon eine Verbindung auf - abwarten statt eine zweite
      // danebenzustellen.
      if (this.ws && this.ws.readyState === WebSocket.CONNECTING) return;

      // Einen scheinbar offenen Socket erst wegraeumen. Ohne das laesst die
      // Sperre in connect() keine neue Verbindung zu.
      if (this.ws && hart) {
        const tot = this.ws;
        this.ws = null;
        try { tot.onclose = null; tot.close(); } catch (err) { /* schon zu */ }
      }

      this.waking = true;
      this.setState("warn", "Verbindung weg – verbinde neu…");
      // Hoechstens alle paar Sekunden melden, sonst blinkt bei jedem
      // Tastendruck eine neue Meldung auf.
      const jetzt = Date.now();
      if (jetzt - this.lastWakeToast > 4000) {
        this.lastWakeToast = jetzt;
        toast("Verbindung war weg – bitte nochmal drücken");
      }

      clearTimeout(this.retryTimer);
      this.retryTimer = null;
      this.retry = 0;
      setTimeout(() => { this.waking = false; this.connect(); }, 50);
    },

    ping() {
      if (!this.open) return;
      this.lastPingAt = performance.now();
      this.pongPending += 1;
      this.send({ t: "ping", ts: this.lastPingAt });
    },

    /**
     * Regelmaessiges Lebenszeichen, unabhaengig vom Bildstrom.
     *
     * Vorher wurde nur aus updateStats() gepingt, und das lief ausschliesslich
     * beim Empfang eines Bildes. Im Blind-Modus floss also gar kein Verkehr;
     * die Verbindung lag still, bis der Router sie verwarf. Das Handy merkte
     * davon nichts, weil ws.send() auf eine halboffene Verbindung ohne Fehler
     * gelingt - der Punkt blieb gruen, die Tasten wirkungslos.
     */
    heartbeat() {
      if (!this.open) return;
      if (this.pongPending >= 3) {
        // Drei Lebenszeichen ohne Antwort: die Gegenstelle ist weg, auch wenn
        // der Browser die Verbindung noch fuer offen haelt. Deshalb hart.
        this.pongPending = 0;
        this.wakeUp(true);
        return;
      }
      this.ping();
    },

    onJson(raw) {
      let msg;
      try { msg = JSON.parse(raw); } catch (err) { return; }

      switch (msg.t) {
        case "hello":
          UI.applyStatus(msg.capture);
          UI.applyTv(msg.tv);
          UI.applyDisplay(msg.display);
          $("#info-line").textContent =
            `Eingabe: ${msg.input} · Aufnahme: ${msg.capture.backend}`;
          break;
        case "status":
          if (msg.capture) UI.applyStatus(msg.capture);
          if (msg.tv) UI.applyTv(msg.tv);
          if (msg.display) UI.applyDisplay(msg.display);
          break;
        case "display":
          if (msg.display) UI.applyDisplay(msg.display);
          if (msg.msg) toast(msg.msg);
          break;
        case "pong":
          this.latency = Math.round(performance.now() - msg.ts);
          this.pongPending = 0;
          break;
        case "clip":
          if (typeof msg.s === "string") {
            $("#text-input").value = msg.s;
            toast("Zwischenablage geholt");
          } else if (msg.ok) {
            toast("In die Zwischenablage kopiert");
          } else {
            toast("Zwischenablage nicht verfügbar");
          }
          break;
        case "app":
          if (!msg.ok) toast(msg.msg || "Fenster nicht gefunden");
          else if (msg.action === "start") toast(msg.msg || "Wird gestartet");
          else if (msg.action === "back" && msg.app && msg.app.closing)
            toast("Zur\u00fcck zum Portal");
          break;
        case "tv":
          // Kein Portal offen? Dann doch die Taste ans Betriebssystem.
          //
          // Play/Pause schickte frueher immer nur die Leertaste. Die landet
          // aber in dem Fenster, das gerade den Fokus hat - steht das Portal
          // nicht vorn, passiert nichts oder Falsches. Umgekehrt soll die
          // Fernbedienung eine Fernbedienung fuer den ganzen Rechner
          // bleiben. Also erst das Portal fragen, und nur wenn keines
          // antwortet, die Taste nehmen.
          if (msg.ok === false && ersatzTaste) {
            Link.send({ t: "key", k: ersatzTaste });
            ersatzTaste = "";
            break;                       // "Kein Portal offen" nicht melden
          }
          ersatzTaste = "";
          if (msg.msg) toast(msg.msg);
          if (msg.current) UI.markPlaying(msg.current);
          break;
        case "scan":
          UI.scanProgress(msg);
          break;
        case "dvb-scan":
          UI.dvbProgress(msg);
          break;
        case "quellensuche":
          Stick.fortschritt(msg);
          break;
        case "video":
          document.body.classList.toggle("no-video", !msg.on);
          break;
        case "error":
          toast(msg.msg || "Fehler");
          if (msg.msg && msg.msg.includes("angemeldet")) location.href = "/login";
          break;
      }
    },

    async onFrame(buffer) {
      this.frames += 1;
      this.bytes += buffer.byteLength;

      try {
        // createImageBitmap dekodiert ausserhalb des Hauptthreads. Ein
        // <img> mit Object-URL wuerde bei jedem Bild den Layoutbaum anfassen.
        const bitmap = await createImageBitmap(new Blob([buffer], { type: "image/jpeg" }));
        if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
          canvas.width = bitmap.width;
          canvas.height = bitmap.height;
          Screen.fit();
        }
        ctx.drawImage(bitmap, 0, 0);
        bitmap.close();
        hint.style.display = "none";
      } catch (err) {
        /* Beschaedigtes Bild einfach ueberspringen. */
      }

      // Erst jetzt bestaetigen - der Server schickt daraufhin das naechste.
      this.send({ t: "ack" });
      this.updateStats();
    },

    updateStats() {
      const now = performance.now();
      if (now - this.lastStatsAt < 1000) return;
      const seconds = (now - this.lastStatsAt) / 1000;
      const fps = this.frames / seconds;
      const kbps = this.bytes / seconds / 1024;
      statsLabel.textContent =
        `${fps.toFixed(1)}/s · ${kbps.toFixed(0)} kB/s` +
        (this.latency !== null ? ` · ${this.latency} ms` : "");
      this.frames = 0;
      this.bytes = 0;
      this.lastStatsAt = now;
      this.ping();
    },
  };

  // --- Bildbereich ----------------------------------------------------------

  const Screen = {
    fit() {
      // Das Canvas behaelt seine Pixelgroesse; die Anzeige passt sich an.
      canvas.style.width = "auto";
      canvas.style.height = "auto";
    },

    // Tippen ins Bild: Position als Anteil von 0 bis 1 schicken. Der Server
    // rechnet daraus die Desktop-Koordinate - so ist es egal, wie gross das
    // Bild dargestellt wird und in welcher Aufloesung es uebertragen kam.
    normalized(event) {
      const rect = canvas.getBoundingClientRect();
      const point = event.changedTouches ? event.changedTouches[0] : event;
      return {
        nx: (point.clientX - rect.left) / rect.width,
        ny: (point.clientY - rect.top) / rect.height,
      };
    },

    init() {
      let downAt = 0;
      let moved = false;
      let startPoint = null;

      canvas.addEventListener("touchstart", (e) => {
        downAt = Date.now();
        moved = false;
        startPoint = this.normalized(e);
      }, { passive: true });

      canvas.addEventListener("touchmove", (e) => {
        const now = this.normalized(e);
        if (startPoint &&
            (Math.abs(now.nx - startPoint.nx) > 0.02 ||
             Math.abs(now.ny - startPoint.ny) > 0.02)) {
          moved = true;
        }
      }, { passive: true });

      canvas.addEventListener("touchend", (e) => {
        if (moved || !startPoint) return;
        const long = Date.now() - downAt > 450;
        const point = this.normalized(e);
        Link.send({ t: "tap", nx: point.nx, ny: point.ny,
                    b: long ? "right" : "left" });
        buzz(long ? 40 : 12);
      });

      // Am Rechner mit Maus bedienbar halten.
      canvas.addEventListener("click", (e) => {
        if (e.pointerType === "touch") return;
        const point = this.normalized(e);
        Link.send({ t: "tap", nx: point.nx, ny: point.ny, b: "left" });
      });
    },
  };

  // --- Touchpad -------------------------------------------------------------

  const Touchpad = {
    //: Verstaerkung der Fingerbewegung. 2.5 stammt aus Version 9 und hat sich
    //: dort bewaehrt.
    SPEED: 2.5,

    //: Ab dieser Dauer gilt ein Druck ohne Bewegung als Rechtsklick.
    LONG_PRESS: 450,

    //: Innerhalb dieser Zeit nach einem Tippen leitet ein erneutes Auflegen
    //: das Ziehen ein (Doppeltippen und halten).
    DRAG_WINDOW: 300,

    init() {
      const pad = $("#touchpad");
      let last = null;
      let lastScroll = null;
      let startedAt = 0;
      let moved = false;
      let dragging = false;
      let lastTapAt = 0;
      let longPressTimer = null;

      const endDrag = () => {
        if (dragging) {
          Link.send({ t: "up", b: "left" });
          dragging = false;
          pad.classList.remove("active");
        }
      };

      pad.addEventListener("touchstart", (e) => {
        e.preventDefault();
        startedAt = Date.now();
        moved = false;
        pad.classList.add("active");

        if (e.touches.length === 1) {
          last = { x: e.touches[0].clientX, y: e.touches[0].clientY };
          lastScroll = null;

          // Zweites Auflegen kurz nach einem Tippen: Ziehen beginnen.
          if (Date.now() - lastTapAt < this.DRAG_WINDOW) {
            dragging = true;
            Link.send({ t: "down", b: "left" });
            buzz(25);
          } else {
            // Langer Druck ohne Bewegung ergibt einen Rechtsklick. Der Timer
            // loest schon waehrend des Druecks aus, damit die Ruecksprache am
            // Geraet sofort kommt statt erst beim Loslassen.
            longPressTimer = setTimeout(() => {
              if (!moved && !dragging) {
                Link.send({ t: "click", b: "right" });
                buzz(45);
                moved = true;   // verhindert den Linksklick beim Loslassen
              }
            }, this.LONG_PRESS);
          }
        } else if (e.touches.length === 2) {
          clearTimeout(longPressTimer);
          lastScroll = (e.touches[0].clientY + e.touches[1].clientY) / 2;
          last = null;
        }
      }, { passive: false });

      pad.addEventListener("touchmove", (e) => {
        e.preventDefault();

        if (e.touches.length === 1 && last) {
          const x = e.touches[0].clientX;
          const y = e.touches[0].clientY;
          const dx = x - last.x;
          const dy = y - last.y;

          if (Math.abs(dx) > 1 || Math.abs(dy) > 1) {
            moved = true;
            clearTimeout(longPressTimer);
            // Ohne Drosselung: die WebSocket-Verbindung steht bereits, es
            // entfaellt der Verbindungsaufbau, der frueher pro Bewegung anfiel.
            Link.send({ t: "move", dx: dx * this.SPEED, dy: dy * this.SPEED });
            last = { x, y };
          }
        } else if (e.touches.length === 2 && lastScroll !== null) {
          moved = true;
          clearTimeout(longPressTimer);
          const center = (e.touches[0].clientY + e.touches[1].clientY) / 2;
          const dy = center - lastScroll;
          if (Math.abs(dy) > 2) {
            Link.send({ t: "scroll", dy: dy });
            lastScroll = center;
          }
        }
      }, { passive: false });

      const finish = (e) => {
        clearTimeout(longPressTimer);
        if (e.touches.length > 0) return;

        pad.classList.remove("active");
        const held = Date.now() - startedAt;

        if (dragging) {
          endDrag();
        } else if (!moved && held < this.LONG_PRESS) {
          Link.send({ t: "click", b: "left" });
          buzz(12);
          lastTapAt = Date.now();
        }
        last = null;
        lastScroll = null;
      };

      pad.addEventListener("touchend", finish, { passive: true });
      pad.addEventListener("touchcancel", finish, { passive: true });
    },
  };

  // --- Bedienelemente -------------------------------------------------------

  const UI = {
    channels: [],
    groups: [],
    playing: "",
    dead: 0,
    showDead: false,

    init() {
      // Reiter
      //: Reiter, auf denen man ohne Bild blind waere.
      const BILD_NOETIG = new Set(["touch", "text"]);

      $$(".tab").forEach((tab) => {
        tab.addEventListener("click", () => {
          $$(".tab").forEach((t) => t.classList.remove("active"));
          $$(".view").forEach((v) => v.classList.remove("active"));
          tab.classList.add("active");
          $("#view-" + tab.dataset.view).classList.add("active");

          // Bild nur anfordern, wo es gebraucht wird - siehe videoPruefen().
          Link.videoNoetig = BILD_NOETIG.has(tab.dataset.view);
          Link.videoPruefen();

          // Wer auf das Touchfeld wechselt und kein Bild bekommt, steht
          // sonst vor einer leeren Flaeche und sucht den Fehler beim
          // Geraet. Der Haken steht von sich aus auf aus - das muss man
          // genau hier erfahren, nicht erst in den Einstellungen.
          if (Link.videoNoetig && !Link.videoErlaubt) {
            toast("Bild ist aus - Haken in den Einstellungen setzen");
          }
        });
      });

      /** Einen Knopf ausloesen - einmal. */
      function ausloesen(el) {
        if (el.dataset.app) { Link.send({ t: "app", action: el.dataset.app }); return; }
        // data-tv zuerst: Knoepfe, die beides tragen, gehoeren dem Portal.
        if (el.dataset.tv) {
          ersatzTaste = el.dataset.fallbackKey || "";
          Link.send({ t: "tv", action: el.dataset.tv });
        }
        else if (el.dataset.key) Link.send({ t: "key", k: el.dataset.key });
        else if (el.dataset.click) Link.send({ t: "click", b: el.dataset.click });
        else if (el.dataset.hotkey) Link.send({ t: "hotkey", name: el.dataset.hotkey });
      }

      const AUSWAHL = "[data-key],[data-click],[data-hotkey],[data-tv],[data-app]";

      /* --- Halten wiederholt ------------------------------------------------
       *
       * Ein Tastendruck bewegt eine Webseite um rund 40 Pixel. Bei Joyn hiess
       * das: einmal tippen je Zeile, und bis unten kommt man nie. Genau das
       * kann jede Fernbedienung seit jeher, meine bisher nicht.
       *
       * Die Wiederholung wird schneller, je laenger man haelt - langsam
       * genug, um eine einzelne Zeile zu treffen, schnell genug, um eine
       * lange Seite zu durchqueren.
       *
       * Nur fuer Knoepfe mit data-repeat. Bei "PC sperren" oder Alt+Tab waere
       * das eine schlechte Idee.
       */
      const HALT_BIS_WIEDERHOLUNG = 350;   // ms bis zur ersten Wiederholung
      const TAKT_START = 140;              // ms zwischen den ersten
      const TAKT_SCHNELL = 60;             // ms, wohin es sich steigert

      let wiederholTimer = null;
      let wiederholKnopf = null;

      function wiederholStop() {
        clearTimeout(wiederholTimer);
        wiederholTimer = null;
        wiederholKnopf = null;
      }

      function wiederholStart(el) {
        wiederholKnopf = el;
        let takt = TAKT_START;
        const naechster = () => {
          if (wiederholKnopf !== el) return;
          ausloesen(el);
          takt = Math.max(TAKT_SCHNELL, takt - 12);
          wiederholTimer = setTimeout(naechster, takt);
        };
        wiederholTimer = setTimeout(naechster, HALT_BIS_WIEDERHOLUNG);
      }

      document.addEventListener("pointerdown", (e) => {
        const el = e.target.closest(AUSWAHL);
        if (!el || el.dataset.repeat === undefined) return;
        if (e.pointerType === "mouse" && e.button !== 0) return;
        wiederholStart(el);
      });

      ["pointerup", "pointercancel", "pointerleave",
       "touchend", "touchcancel"].forEach((art) =>
        document.addEventListener(art, wiederholStop));

      /* Und immer dann, wenn die Seite aus dem Blick geraet.
       *
       * Bisher endete die Wiederholung nur, wenn der Finger sich meldete.
       * Sperrt jemand mitten im Druecken das Handy, oder wechselt er die
       * App, kommt dieses pointerup nie - der Takt laeuft weiter. Im
       * Hintergrund drosselt der Browser ihn auf etwa einen Schlag je
       * Minute, und jeder Schlag loest die Taste erneut aus.
       *
       * Bei den Pfeiltasten hiess das: der Auswahlbalken wandert von selbst
       * weiter, und weil Hoch/Runter die Senderliste absichtlich
       * einblenden, schiebt sie sich am Fernseher immer wieder ins Bild -
       * ohne dass jemand etwas angefasst haette. Genau so wurde es
       * gemeldet, und der Balken stand entsprechend weit vom laufenden
       * Sender entfernt. */
      document.addEventListener("visibilitychange", () => {
        if (document.hidden) wiederholStop();
      });
      window.addEventListener("blur", wiederholStop);
      window.addEventListener("pagehide", wiederholStop);

      document.addEventListener("click", (e) => {
        const el = e.target.closest(AUSWAHL);
        if (!el) return;
        ausloesen(el);
      });

      // Text
      $("#send-text").addEventListener("click", () => {
        const field = $("#text-input");
        const text = field.value;
        if (!text) return;
        Link.send({ t: "text", s: text });
        field.value = "";
        toast(`${text.length} Zeichen getippt`);
      });
      $("#clip-get").addEventListener("click", () => Link.send({ t: "clip" }));
      $("#clip-set").addEventListener("click", () => {
        Link.send({ t: "clip", s: $("#text-input").value });
      });

      // Einstellungen
      const bind = (id, label, key, transform = (v) => v) => {
        const input = $(id);
        input.addEventListener("input", () => { $(label).textContent = input.value; });
        input.addEventListener("change", () => {
          Link.send({ t: "set", [key]: transform(input.value) });
        });
      };
      bind("#opt-fps", "#lbl-fps", "fps", Number);
      bind("#opt-quality", "#lbl-quality", "quality", Number);
      bind("#opt-width", "#lbl-width", "max_width", Number);

      $("#opt-monitor").addEventListener("change", (e) => {
        Link.send({ t: "set", monitor: Number(e.target.value) });
      });
      $("#opt-cursor").addEventListener("change", (e) => {
        Link.send({ t: "set", cursor: e.target.checked });
      });
      $("#opt-video").addEventListener("change", (e) => {
        // Der Schalter erlaubt oder verbietet das Bild grundsaetzlich. Ob
        // es tatsaechlich flieszt, entscheidet zusaetzlich der offene
        // Reiter - siehe videoPruefen().
        Link.videoErlaubt = e.target.checked;
        Link.videoPruefen();
        toast(e.target.checked
              ? "Bild erlaubt – erscheint auf Touchfeld und Tastatur"
              : "Bild aus – spart Akku, Funk und Rechenzeit am Fernseher");
      });
      /* Der Ton aufs Handy - seit dem 22.12.2026 eine Menuezeile.
       *
       * Vorher ein Kaestchen in den Optionen und damit ein
       * change-Ereignis; jetzt ein Knopf und ein click. Fuer den
       * Browser ist beides dieselbe Beruehrung, und genau darauf kommt
       * es an: Ton laeuft nur an, wenn eine Geste ihn anwirft. Deshalb
       * steht Ton.an() hier im Klick selbst und nicht in einer Antwort
       * auf irgendeine Meldung.
       *
       * Den Zustand haelt die Zeile selbst (Klasse "back", wie bei den
       * uebrigen Menuezeilen), nicht eine Variable daneben - sonst
       * laufen Anzeige und Wirklichkeit auseinander, sobald der Ton
       * anderswo endet.
       */
      $("#opt-ton").addEventListener("click", async (e) => {
        const zeile = e.currentTarget;
        const stand = $("#opt-ton-stand");
        const laeuft = zeile.classList.contains("back");

        if (laeuft) {
          Ton.aus();
          zeile.classList.remove("back");
          stand.textContent = "aus \u2013 antippen, dann h\u00f6rt man mit";
          toast("Ton aus");
          return;
        }
        if (await Ton.an()) {
          zeile.classList.add("back");
          stand.textContent = "l\u00e4uft \u2013 auch wenn das Handy sperrt";
          toast("Ton l\u00e4uft \u2013 bleibt an, auch wenn das Handy sperrt");
          return;
        }
        // Lief es nicht an, dann meistens, weil die Box keinen Ton geben
        // kann - oder weil schon zwei zuhoeren. Den Grund holen, statt
        // "ging nicht" zu sagen.
        zeile.classList.remove("back");
        let grund = "Ton nicht moeglich";
        try {
          const antwort = await fetch("/api/ton", { credentials: "same-origin" });
          const sagt = await antwort.json();
          if (!sagt.moeglich && sagt.grund) grund = sagt.grund;
          else if (sagt.zuhoerer >= sagt.hoechstens) {
            grund = `Schon ${sagt.hoechstens} Zuh\u00f6rer`;
          }
        } catch (err) { /* dann bleibt es beim allgemeinen Satz */ }
        stand.textContent = grund;
        toast(grund);
      });
      $("#opt-zeitversetzung").addEventListener("change", (e) => {
        Zeitversetzung.schalten(e.target.checked);
      });
      $("#save-settings").addEventListener("click", () => {
        Link.send({ t: "set", save: true });
        toast("Als Standard gespeichert");
      });

      // Anzeige umschalten - dasselbe, was der schwebende Knopf am Gerät tut.
      // Beide Seiten arbeiten auf demselben Zustand im Server, die Anzeige
      // stimmt also immer überein.
      $("#display-toggle").addEventListener("click", () => {
        Link.send({ t: "display" });
        buzz(20);
      });

      $("#channel-filter").addEventListener("input", () => this.renderChannels());

      // Die Werkzeuge liegen seit dem 22.12.2026 hinter dem Punkt im
      // Senderreiter, nicht mehr als Knopfzeilen ueber der Liste.
      $("#sender-mehr").addEventListener("click",
        () => $("#sender-sheet").classList.add("open"));
      $("#sender-cancel").addEventListener("click",
        () => $("#sender-sheet").classList.remove("open"));
      $("#sender-sheet").addEventListener("click", (e) => {
        if (e.target.id === "sender-sheet") e.target.classList.remove("open");
      });

      $("#btn-scan").addEventListener("click", () => {
        // Das Blatt zumachen: Der Fortschrittsbalken steht darunter in
        // der Liste, und wer ihn nicht sieht, haelt den Lauf fuer tot.
        $("#sender-sheet").classList.remove("open");
        this.startScan();
      });
      $("#btn-dvb-antenne").addEventListener("click", () => {
        $("#sender-sheet").classList.remove("open");
        this.dvbScan("antenne");
      });
      $("#btn-dvb-kabel").addEventListener("click", () => {
        $("#sender-sheet").classList.remove("open");
        this.dvbScan("kabel");
      });
      this.dvbKnoepfeZeigen();
      $("#btn-showdead").addEventListener("click", (e) => {
        this.showDead = !this.showDead;
        // "back" statt "pressed": Das hier ist seit dem 22.12.2026 eine
        // Menuezeile im Blatt, kein Knopf - und "pressed" ist die Farbe
        // eines gedrueckten Knopfes.
        e.currentTarget.classList.toggle("back", this.showDead);
        this.renderChannels();
        // Dem Server sagen, damit der Fernseher dasselbe zeigt. Vorher
        // lebte der Schalter nur hier: im Handy verschwanden die toten
        // Sender, am Fernseher standen sie weiter da.
        fetch("/api/channels/tote", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ on: this.showDead }),
        }).catch(() => {});
      });

      $("#wlan-suchen").addEventListener("click", () => WLAN.laden(true));
      $("#wlan-verbinden").addEventListener("click", () => WLAN.verbinden());
      $("#wlan-abbrechen").addEventListener("click", () => {
        $("#wlan-passwort").value = "";
        $("#wlan-anmeldung").style.display = "none";
      });
      WLAN.laden(false);

      this.fetchChannels();
    },

    applyStatus(status) {
      if (!status) return;
      $("#opt-fps").value = status.fps;      $("#lbl-fps").textContent = status.fps;
      $("#opt-quality").value = status.quality; $("#lbl-quality").textContent = status.quality;
      $("#opt-width").value = status.max_width; $("#lbl-width").textContent = status.max_width;
      $("#opt-cursor").checked = status.show_cursor;

      const select = $("#opt-monitor");
      if (status.monitors && select.options.length !== status.monitors.length) {
        select.innerHTML = "";
        status.monitors.forEach((m) => {
          const option = document.createElement("option");
          option.value = m.index;
          option.textContent = m.label;
          select.appendChild(option);
        });
      }
      select.value = status.monitor;
    },

    applyDisplay(display) {
      if (!display) return;
      const btn = $("#display-toggle");
      const label = $("#display-label");
      const icon = $("#display-icon");

      if (!display.supported) {
        btn.disabled = true;
        label.textContent = "An diesem Gerät nicht möglich";
        btn.classList.remove("back");
        return;
      }
      btn.disabled = false;
      // Beschriftet wird, was der Tipp bewirkt - nicht, was gerade gilt.
      // Im Vorgänger stand immer nur "TV" auf dem Knopf, unabhängig vom
      // Modus.
      //
      // Seit dem 22.12.2026 steht die Taste im Menü und hat die volle
      // Breite. Vorher musste der Zustand in ein Wort passen ("Nur TV",
      // "Notebook"), weil der Knopf sich seine Zeile mit drei anderen
      // teilte; jetzt steht in der Unterzeile ein ganzer Satz. Die
      // Hervorhebung heißt hier "back" wie bei den übrigen Menüzeilen,
      // nicht "pressed" - "pressed" ist die Farbe eines gedrückten
      // Knopfes und säße auf einer Menüzeile falsch.
      if (display.tv_mode) {
        icon.innerHTML = "&#128187;";
        label.textContent = "Läuft nur am Fernseher – zurück auf beide";
        btn.classList.add("back");
      } else {
        icon.innerHTML = "&#128250;";
        label.textContent = "Läuft auf beiden – nur auf den Fernseher";
        btn.classList.remove("back");
      }
    },

    applyTv(tv) {
      if (!tv) return;
      const hintEl = $("#tv-hint");
      if (tv.displays > 0) {
        hintEl.innerHTML = `Portal verbunden${tv.current ? " · läuft: <b>" + tv.current + "</b>" : ""}`;
      } else {
        hintEl.innerHTML = "Die Portalseite muss auf dem PC unter <b>/tv</b> geöffnet sein.";
      }
      if (tv.current) this.markPlaying(tv.current);
    },

    async fetchChannels() {
      try {
        const response = await fetch("/api/channels", { credentials: "same-origin" });
        if (response.status === 401) { location.href = "/login"; return; }
        this.applyChannels(await response.json());
      } catch (err) {
        $("#channel-list").textContent = "Senderliste konnte nicht geladen werden.";
      }
    },

    // Favoriten liegen jetzt im Server, nicht im Browser. Nur so sehen Handy
    // und Portal dieselben - vorher hing das am jeweiligen Geraet.
    async setFlag(name, field, value) {
      try {
        const antwort = await fetch("/api/channels/flag", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, field, value }),
        });
        const daten = await antwort.json();
        if (daten.channels) this.applyChannels(daten.channels);
      } catch (err) { toast("\u00c4nderung fehlgeschlagen"); }
    },

    async startScan() {
      $("#btn-scan").disabled = true;
      try {
        const antwort = await fetch("/api/channels/scan", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" }, body: "{}",
        });
        if (!antwort.ok) {
          toast("Pr\u00fcflauf l\u00e4uft bereits");
          $("#btn-scan").disabled = false;
        }
      } catch (err) {
        toast("Pr\u00fcflauf nicht startbar");
        $("#btn-scan").disabled = false;
      }
    },

    /** Die Suchknoepfe nur zeigen, wenn ein Empfangsteil da ist.
     *
     * Ohne Tuner koennen sie nichts ausrichten; ein Knopf, der nur eine
     * Absage erzeugt, gehoert nicht auf eine Fernbedienung. Der Anwender
     * hat das am 24.10.2026 angemerkt, und er hat recht: die meisten
     * Boxen werden ohne Tuner laufen.
     *
     * Die Auskunft nennt auch, WELCHE Normen das Geraet beherrscht -
     * also wird gleich der einzelne Knopf ausgeblendet, wenn das Geraet
     * diese Norm nicht kann. Ein Empfangsteil ohne Kabelteil soll keinen
     * Kabelsuchlauf anbieten.
     *
     * Bei einer Stoerung der Auskunft bleibt die Zeile unsichtbar. Das
     * ist die richtige Richtung: lieber ein Knopf zu wenig als einer,
     * der ins Leere fuehrt.
     */
    async dvbKnoepfeZeigen() {
      // Seit dem 22.12.2026 sind es zwei Zeilen im Blatt hinter dem
      // Punkt, nicht mehr eine gemeinsame Knopfzeile - jede wird fuer
      // sich ein- oder ausgeblendet. Eine Huelle, die beide traegt,
      // gibt es nicht mehr.
      const antenne = $("#btn-dvb-antenne");
      const kabel = $("#btn-dvb-kabel");
      if (!antenne || !kabel) return;
      try {
        const antwort = await fetch("/api/dvb", { credentials: "same-origin" });
        if (!antwort.ok) return;
        const stand = await antwort.json();
        const geraete = stand.tuner || [];
        if (!geraete.length) return;

        const kann = (merkmal) => geraete.some((g) => g[merkmal]);
        antenne.style.display = kann("antenne") ? "" : "none";
        kabel.style.display = kann("kabel") ? "" : "none";
      } catch (fehler) {
        /* Auskunft nicht erreichbar: beide bleiben aus. */
      }
    },

    /** Suchlauf ueber Antenne oder Kabel anstossen. */
    async dvbScan(quelle) {
      $("#btn-dvb-antenne").disabled = true;
      $("#btn-dvb-kabel").disabled = true;
      try {
        const antwort = await fetch("/api/dvb/scan", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ quelle }),
        });
        if (!antwort.ok) throw new Error(antwort.status);
      } catch (e) {
        toast("Suchlauf liess sich nicht starten");
        $("#btn-dvb-antenne").disabled = false;
        $("#btn-dvb-kabel").disabled = false;
      }
    },

    /** Fortschritt des DVB-Suchlaufs anzeigen.
     *
     * Gezeigt wird jede gemessene Frequenz samt Urteil, nicht nur ein
     * Balken. Das ist Absicht: wer die Antenne ausrichtet, braucht genau
     * diese Rueckmeldung, waehrend er sie dreht. Ein blosser Fortschritt
     * sagt ihm nichts darueber, ob er sie besser oder schlechter stellt.
     */
    dvbProgress(msg) {
      const bar = $("#scanbar-m");
      const frei = () => {
        $("#btn-dvb-antenne").disabled = false;
        $("#btn-dvb-kabel").disabled = false;
      };

      if (msg.phase === "start") {
        bar.classList.add("on");
        $("#scanfill-m").style.width = "0%";
        $("#scantext-m").textContent = "Frequenzen werden gemessen…";
        return;
      }

      if (msg.phase === "messen") {
        $("#scanfill-m").style.width = Math.round(msg.nr / msg.total * 100) + "%";
        // Auf dem Handy ist mehr Platz als im Balken am Fernseher, aber
        // auch nicht viel: die Kurzfassung genuegt hier ebenso.
        const guete = (msg.cn || 0).toFixed(1).replace(".", ",");
        $("#scantext-m").textContent = msg.lock
          ? `${msg.mhz} MHz · ${guete} dB · ${msg.kurz || ""}`
          : `${msg.nr}/${msg.total} · ${msg.mhz} MHz`;
        return;
      }

      if (msg.phase === "done") {
        $("#scanfill-m").style.width = "100%";
        frei();
        if (msg.channels) this.applyChannels(msg.channels);
        if (msg.hinweis) {
          // Die Kurzfassung kommt fertig vom Server. Hier selbst am
          // Zeilenumbruch zu trennen waere eine Zeile mehr und eine
          // Fehlerquelle dazu.
          $("#scantext-m").textContent = msg.hinweis_kurz || msg.hinweis;
          toast(msg.hinweis_kurz || msg.hinweis);
        } else {
          $("#scantext-m").textContent =
            `${msg.gefunden} Sender gefunden, ${msg.uebernommen} neu`;
          toast(`${msg.uebernommen} Sender in die Liste aufgenommen`);
        }
        setTimeout(() => bar.classList.remove("on"), 10000);
      }
    },

    scanProgress(msg) {
      const bar = $("#scanbar-m");
      if (msg.phase === "start") {
        bar.classList.add("on");
        $("#scanfill-m").style.width = "0%";
        $("#scantext-m").textContent = "Pr\u00fcflauf l\u00e4uft\u2026";
      } else if (msg.phase === "progress") {
        $("#scanfill-m").style.width = Math.round(msg.done / msg.total * 100) + "%";
        $("#scantext-m").textContent = `${msg.done}/${msg.total} \u00b7 ${msg.name}`;
      } else if (msg.phase === "done") {
        $("#scanfill-m").style.width = "100%";
        $("#scantext-m").textContent =
          `${msg.ok} erreichbar, ${msg.dead} tot (${msg.duration}s)`;
        $("#btn-scan").disabled = false;
        if (msg.channels) this.applyChannels(msg.channels);
        toast(`${msg.ok} von ${msg.total} Sendern erreichbar`);
        setTimeout(() => bar.classList.remove("on"), 6000);
      }
    },

    applyChannels(data) {
      // Gruppierung und Favoriten kommen fertig vom Server - damit sehen
      // Handy und Portal dieselbe Ordnung. Vorher lagen die Favoriten im
      // Speicher des jeweiligen Browsers und wichen voneinander ab.
      // Den gemeinsamen Stand uebernehmen: nach einem Neuladen stuende
      // der Schalter hier sonst wieder auf aus, waehrend der Fernseher
      // die toten Sender noch zeigt.
      if ("tote" in data) {
        this.showDead = Boolean(data.tote);
        const knopf = $("#btn-showdead");
        // Siehe oben: seit dem 22.12.2026 eine Menuezeile, also "back".
        if (knopf) knopf.classList.toggle("back", this.showDead);
      }
      this.groups = data.groups || [];
      this.channels = [];
      this.groups.forEach((g) => g.channels.forEach((c) => this.channels.push(c)));
      this.dead = data.dead || 0;
      this.renderChannels();
    },

    renderChannels() {
      const filter = $("#channel-filter").value.trim().toLowerCase();
      const list = $("#channel-list");
      list.innerHTML = "";
      let gezeigt = 0;

      this.groups.forEach((group) => {
        const treffer = group.channels.filter((c) =>
          (!filter || c.name.toLowerCase().includes(filter)) &&
          (this.showDead || c.status !== "dead"));
        if (!treffer.length) return;

        /* Eigene Huelle je Gruppe: position:sticky klebt nur innerhalb des
         * Elternelements. Als Geschwister in einer flachen Liste blieb jede
         * Ueberschrift am oberen Rand haengen, sobald man an ihr vorbei war,
         * und am Ende lagen sie alle uebereinander. Gleiche Stelle wie im
         * Portal - siehe tv.js. */
        const huelle = document.createElement("div");
        huelle.className = "gruppe";
        list.appendChild(huelle);

        const title = document.createElement("div");
        title.className = "group-title";
        title.textContent = group.name;
        huelle.appendChild(title);

        treffer.forEach((channel) => {
          gezeigt += 1;
          const row = document.createElement("div");
          row.className = "channel"
            + (channel.name === this.playing ? " playing" : "")
            + (channel.status === "dead" ? " dead" : "");
          row.dataset.name = channel.name;

          const main = document.createElement("button");
          main.style.cssText = "flex:1;background:none;border:0;color:inherit;"
            + "font:inherit;text-align:left;padding:0;cursor:pointer";

          const teile = [];
          if (channel.resolution) {
            const hd = /x(\d+)$/.exec(channel.resolution);
            const istHd = hd && Number(hd[1]) >= 1080;
            teile.push(`<span class="${istHd ? "hd" : ""}">${channel.resolution}</span>`);
          }
          if (channel.status === "dead") {
            teile.push(`<span class="bad">${channel.error || "nicht erreichbar"}</span>`);
          }
          main.innerHTML = `<span class="cname">${channel.name}</span>`
            + (teile.length ? `<span class="meta">${teile.join(" · ")}</span>` : "");
          main.addEventListener("click", () => {
            Link.send({ t: "tv", action: "switch", channel: channel.name });
          });
          row.appendChild(main);

          const star = document.createElement("span");
          star.className = "fav" + (channel.favourite ? " on" : "");
          star.textContent = "★";
          star.addEventListener("click", (e) => {
            e.stopPropagation();
            this.setFlag(channel.name, "favourite", !channel.favourite);
          });
          row.appendChild(star);
          huelle.appendChild(row);
        });
      });

      if (!gezeigt) {
        const empty = document.createElement("div");
        empty.className = "hint";
        empty.textContent = filter
          ? "Kein Sender gefunden."
          : (this.dead ? `Alle sichtbaren Sender gelten als tot (${this.dead}).`
                       : "Keine Sender.");
        list.appendChild(empty);
      }
    },

    markPlaying(name) {
      this.playing = name;
      $$(".channel").forEach((el) => {
        el.classList.toggle("playing", el.dataset.name === name);
      });
    },
  };

  /** WLAN einrichten.
   *
   * Der Abschnitt bleibt verborgen, solange die Box kein Funkgeraet hat.
   * Gesucht wird nur auf Zuruf: eine Netzsuche kostet das Funkgeraet
   * mehrere Sekunden, in denen es nicht sendet - das waere bei jedem
   * Oeffnen der Einstellungen laestig.
   *
   * Das Passwort verlaesst dieses Feld nur in Richtung Server und wird
   * nirgends gemerkt. Nach einem Versuch wird es geleert, damit es nicht
   * im Eingabefeld stehen bleibt, wenn jemand anderes das Handy nimmt.
   */
  const WLAN = {
    gewaehlt: "",

    async laden(neuSuchen = false) {
      try {
        const antwort = await fetch("/api/wlan" + (neuSuchen ? "?scan=1" : ""),
                                    { credentials: "same-origin" });
        if (!antwort.ok) return;
        this.zeigen(await antwort.json());
      } catch (err) { /* ohne Netz kein WLAN-Abschnitt - das ist in Ordnung */ }
    },

    zeigen(daten) {
      const block = $("#wlan-block");
      const zustand = daten.status || {};
      if (!zustand.geraet) { block.style.display = "none"; return; }
      block.style.display = "";

      const zeile = $("#wlan-status");
      zeile.classList.toggle("verbunden", Boolean(zustand.verbunden));
      zeile.textContent = zustand.verbunden
        ? `${zustand.ssid}${zustand.adresse ? " · " + zustand.adresse : ""}`
        : "nicht verbunden";

      const liste = $("#wlan-liste");
      liste.innerHTML = "";
      (daten.netze || []).forEach((netz) => {
        const eintrag = document.createElement("button");
        eintrag.className = "wlan-netz" + (netz.aktiv ? " aktiv" : "");

        const name = document.createElement("span");
        name.className = "name";
        name.textContent = (netz.aktiv ? "✓ " : "") + netz.ssid;
        eintrag.appendChild(name);

        if (netz.gesichert) {
          const schloss = document.createElement("span");
          schloss.className = "schloss";
          schloss.textContent = "🔒";
          schloss.title = "verschluesselt";
          eintrag.appendChild(schloss);
        }

        // Vier Stufen. Die Grenzen sind grob mit Absicht: eine Prozentzahl
        // taeuscht eine Genauigkeit vor, die Funkempfang nicht hat.
        const stufen = netz.signal >= 75 ? 4
                     : netz.signal >= 50 ? 3
                     : netz.signal >= 25 ? 2 : 1;
        const balken = document.createElement("span");
        balken.className = "wlan-balken";
        balken.title = netz.signal + " %";
        for (let i = 1; i <= 4; i++) {
          const strich = document.createElement("i");
          if (i <= stufen) strich.className = "an";
          balken.appendChild(strich);
        }
        eintrag.appendChild(balken);

        eintrag.addEventListener("click", () => this.waehlen(netz));
        liste.appendChild(eintrag);
      });
    },

    waehlen(netz) {
      this.gewaehlt = netz.ssid;
      $("#wlan-ssid").textContent = netz.ssid;
      $("#wlan-anmeldung").style.display = netz.gesichert ? "" : "none";
      $("#wlan-passwort").value = "";
      if (netz.gesichert) $("#wlan-passwort").focus();
      else this.verbinden();
    },

    async verbinden() {
      if (!this.gewaehlt) return;
      const feld = $("#wlan-passwort");
      $("#wlan-status").textContent = `Verbinde mit ${this.gewaehlt}…`;
      try {
        const antwort = await fetch("/api/wlan/connect", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ssid: this.gewaehlt, password: feld.value }),
        });
        const ergebnis = await antwort.json();
        feld.value = "";                    // nicht stehen lassen
        toast(ergebnis.message || (ergebnis.ok ? "Verbunden" : "Gescheitert"));
        if (ergebnis.ok) $("#wlan-anmeldung").style.display = "none";
        this.zeigen({ status: ergebnis.status, netze: [] });
        this.laden(false);
      } catch (err) {
        feld.value = "";
        toast("Verbindung nicht m\u00f6glich");
      }
    },
  };

  // --- Start ----------------------------------------------------------------

  // Kneifen verhindern - die Fernbedienung soll sich nicht wie eine Webseite
  // anfassen lassen.
  document.addEventListener("gesturestart", (e) => e.preventDefault());
  document.addEventListener("contextmenu", (e) => e.preventDefault());

  /* Nach dem Entsperren nicht dem Browser glauben, sondern nachfragen.
   *
   * Die alte Bedingung lautete "nur wenn die Verbindung sichtbar zu ist".
   * Nach dem Sperren des Handys ist sie das aber gerade nicht: der Socket
   * steht auf OPEN und ist trotzdem tot. Es geschah also nichts, und die
   * Fernbedienung blieb stumm, bis jemand die Seite neu lud.
   *
   * Jetzt wird beim Aufwachen ein Lebenszeichen geschickt. Kommt binnen
   * anderthalb Sekunden keine Antwort, war die Verbindung tot und wird
   * erzwungen neu aufgebaut. Anderthalb Sekunden sind im eigenen WLAN
   * reichlich - eine Antwort braucht dort Millisekunden.
   */
  document.addEventListener("visibilitychange", () => {
    // Geht die Seite aus dem Blick, wird die Verbindung aufgegeben - siehe
    // Link.schlafen(). Sonst koennte ein noch nicht abgeschickter
    // Tastendruck Minuten spaeter beim Fernseher landen.
    if (document.hidden) { Link.schlafen(); return; }
    Link.retry = 0;
    if (!Link.open) { Link.connect(); return; }

    Link.pongPending = 0;
    Link.ping();
    setTimeout(() => {
      if (Link.pongPending > 0) Link.wakeUp(true);
    }, 1500);
  });

  // Lebenszeichen unabhaengig vom Bildstrom - siehe Link.heartbeat().
  setInterval(() => Link.heartbeat(), 10000);

  // Jede Beruehrung weckt eine tote Verbindung sofort, statt auf den naechsten
  // Wiederholungsversuch zu warten. Der Anwender merkte bisher erst am
  // ausbleibenden Ergebnis, dass etwas nicht stimmt.
  document.addEventListener("pointerdown", () => {
    if (!Link.open) Link.wakeUp();
  }, { capture: true, passive: true });

  Screen.init();
  Touchpad.init();
  UI.init();
  Apps.init();
  Menu.init();
  Abschalten.init();
  Stick.init();
  Zeitversetzung.laden();
  Link.connect();
  versionsWache(() => toast("Neue Fassung – wird geladen"));
})();
