/* PluggyTV - TV-Portal auf dem Surface
 *
 * Im Vorgaengerprojekt war das Portal eine lose HTML-Datei ohne Verbindung zum
 * Server. Die Fernbedienung konnte es nur blind ueber Pfeiltasten steuern.
 * Hier meldet sich die Seite beim Server an und bekommt Sendernamen geschickt.
 *
 * Vier Dinge aus LiveTV6.html sind hier wieder drin, die beim ersten Neubau
 * verlorengegangen waren:
 *
 *   - Untertitel ein- und ausschalten (der CC-Knopf am Handy lief ins Leere)
 *   - Untertitel beim Senderwechsel abschalten, sonst blenden manche Sender
 *     sie von sich aus ein
 *   - Auswahlbalken mit Pfeiltasten, getrennt vom laufenden Sender
 *   - Beim Start den zuletzt gesehenen Sender wieder aufnehmen
 */

(() => {
  "use strict";

  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  const video = $("#player");
  const dot = $("#dot");
  const stateLabel = $("#state");
  const linkstate = $("#linkstate");

  /* Der Verbindungspunkt oben rechts.
   *
   * WAS ER BIS ZUM 15.12.2026 ANZEIGTE, UND WARUM DAS SCHLIMM WAR
   *
   * Er wurde gruen, sobald die PORTALSEITE ihre eigene Verbindung zum
   * Server hatte - also praktisch immer, solange die Box laeuft. Dabei
   * stand daneben "mit Fernbedienung verbunden". An jenem Abend ging
   * dem Anwender mitten in der Sendung das Bild aus, und er schloss aus
   * dem gruenen Punkt, die Fernbedienung sei verbunden gewesen. Sie war
   * es nicht - das war ja gerade die Ursache.
   *
   * Ein Anzeiger, der immer "gut" sagt, ist schlimmer als keiner: Er
   * beantwortet eine Frage, die niemand gestellt hat, mit der Autoritaet
   * einer Antwort auf die, die gestellt wurde.
   *
   * Jetzt: rot = Portal hat keine Verbindung (echte Stoerung),
   *        gelb = Portal verbunden, aber keine Fernbedienung,
   *        gruen = mindestens eine Fernbedienung verbunden.
   * null bedeutet "noch unbekannt" und ist bewusst gelb, nicht gruen.
   *
   * UND DER TEXT BLEIBT NICHT STEHEN
   *
   * Die erste Fassung liess "keine Fernbedienung" dauerhaft im Bild.
   * Der Anwender noch am selben Abend: "wenn ich das Handy weg lege
   * steht jetzt permanent keine Fernbedienung als Dauerhinweis da. es
   * wuerde reichen wenn da nur ein gelber punkt gezeigt wird."
   *
   * Er hat recht, und zwar aus dem Grundsatz dieses Projekts heraus:
   * Ruhe im Wohnzimmer. Ein Hinweis, der immer dasteht, ist kein Hinweis
   * mehr, sondern Einrichtung - und das Handy wegzulegen ist der
   * Normalfall, keine Stoerung. Der Text erscheint deshalb nur beim
   * WECHSEL und verschwindet nach vier Sekunden wieder.
   *
   * Rot bleibt davon unberuehrt: Dass die Portalseite den Server nicht
   * erreicht, ist eine echte Stoerung und darf stehen bleiben.
   */
  let punktStand = null;          // "on" | "warn", zuletzt gezeigt
  let punktTextAus = null;        // Zeitgeber, der die Schrift wegnimmt

  function punktSetzen(anzahl) {
    const n = (anzahl === null || anzahl === undefined) ? 0 : Number(anzahl);
    const neuerStand = n > 0 ? "on" : "warn";
    const gewechselt = neuerStand !== punktStand;
    punktStand = neuerStand;

    dot.className = neuerStand;
    stateLabel.textContent =
      n > 1 ? n + " Fernbedienungen verbunden"
            : n === 1 ? "mit Fernbedienung verbunden"
                      : "keine Fernbedienung";

    clearTimeout(punktTextAus);
    if (gewechselt) {
      linkstate.classList.remove("ok");          // kurz lesbar machen
      punktTextAus = setTimeout(() => {
        linkstate.classList.add("ok");           // Text weg, Punkt bleibt
      }, 4000);
    } else {
      linkstate.classList.add("ok");
    }
  }

  let hls = null;
  let channels = [];          // flach, in Anzeigereihenfolge - ALLE
  /* Was tatsaechlich in der Liste steht, in genau dieser Reihenfolge.
   *
   * Zum Nachschlagen eines Namens taugt "channels"; zum Weiterschalten
   * nicht. renderChannels() laesst naemlich dreierlei weg: Sender, die
   * der Suchtext ausschliesst, tote Sender (solange "tote zeigen" aus
   * ist) und alles in zugeklappten Gruppen. Der Auswahlbalken lief
   * trotzdem ueber die volle Liste - und landete auf Sendern, die links
   * gar nicht zu sehen waren. Der Anwender hat das am 24.10.2026 beim
   * Durchzappen mit angeschlossener Antenne bemerkt.
   */
  let sichtbare = [];
  let grouped = [];           // wie vom Server gebuendelt
  let current = "";           // laufender Sender
  let cursor = 0;             // Auswahlbalken der Pfeiltasten
  let showHidden = false;
  let closedGroups = new Set(load("pluggytv.closedGroups", []));

  //: Will der Anwender Ton hoeren? Ueberdauert Senderwechsel und Neuladen.
  //: Getrennt vom tatsaechlichen muted-Zustand des Videoelements, weil der
  //: auch automatisch gesetzt wird, wenn der Browser die Wiedergabe sperrt.
  let tonGewuenscht = load("pluggytv.tonGewuenscht", true);

  //: True, solange die Stummschaltung von uns kommt und nicht vom Anwender.
  let automatischStumm = false;

  /* Einstellungen aus der Zeit vor der Umbenennung uebernehmen.
   *
   * Die Schluessel hiessen frueher "zuse.*". Ohne diesen Schritt faenge das
   * Portal nach der Umbenennung ohne Sender an, weil es den zuletzt
   * gesehenen nicht mehr findet - und die eingeklappte Senderliste waere
   * auch wieder da. Laeuft genau einmal; danach steht alles unter dem neuen
   * Namen und der alte wird geloescht.
   */
  (function alteEinstellungenUebernehmen() {
    try {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const schluessel = localStorage.key(i);
        if (!schluessel || !schluessel.startsWith("zuse.")) continue;
        const neuer = "pluggytv." + schluessel.slice(5);
        if (localStorage.getItem(neuer) === null) {
          localStorage.setItem(neuer, localStorage.getItem(schluessel));
        }
        localStorage.removeItem(schluessel);
      }
    } catch (err) { /* kein Speicher verfuegbar - dann eben Standardwerte */ }
  })();

  function load(key, fallback) {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; }
    catch (e) { return fallback; }
  }
  function store(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* egal */ }
  }

  let toastTimer = null;
  let toastAktion = null;

  /**
   * Kurze Meldung einblenden, wahlweise mit Ruecknahme.
   *
   * Die Ruecknahme gibt es, weil das Auge-Symbol direkt neben dem Stern sitzt
   * und beide fingergross sind. Ein Fehlgriff blendet den Sender aus, und ohne
   * Hinweis sucht man ihn anschliessend vergeblich - er steht dann nur noch
   * hinter dem Knopf "Alle".
   */
  function toast(text, aktion = null, dauer = 2600) {
    const el = $("#toast");
    toastAktion = aktion;
    el.textContent = text + (aktion ? "  ·  RÜCKGÄNGIG" : "");
    el.classList.toggle("clickable", !!aktion);
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.classList.remove("show", "clickable");
      toastAktion = null;
    }, aktion ? 7000 : dauer);
  }

  $("#toast").addEventListener("click", () => {
    if (!toastAktion) return;
    const aktion = toastAktion;
    toastAktion = null;
    $("#toast").classList.remove("show", "clickable");
    aktion();
  });

  // Der Anwender kann den Ton auch ueber die eingebauten Bedienelemente
  // umschalten. Das gilt als Wunsch und wird gemerkt - unsere eigene
  // Notstummschaltung dagegen nicht.
  video.addEventListener("volumechange", () => {
    if (automatischStumm) return;
    if (tonGewuenscht !== !video.muted) {
      tonGewuenscht = !video.muted;
      store("pluggytv.tonGewuenscht", tonGewuenscht);
    }
  });

  /* Die eingebauten Bedienelemente des Browsers - nur, solange jemand
     zeigt.
     *
     * Sie erscheinen bei Zeiger- oder Fingerbewegung und verschwinden
     * wieder, wenn eine Weile nichts passiert. Am Surface an der Wand
     * und im Mausmodus der Fernbedienung sind sie nuetzlich: Pause,
     * Lautstaerke, Vollbild ohne Umweg. Steht das Bild nur da, haben
     * sie nichts darin verloren.
     *
     * Das Ausblenden koennen wir Chrome nicht ueberlassen. Der Anwender
     * hat es am 12.12.2026 gemeldet: "manchmal bleibt die einblendung
     * der zeitlinie unten ... im bild stehen bis man den sender erneut
     * mit OK aufruft". Erst der Neuaufbau des Videoelements wurde sie
     * los.
     *
     * Die Zeit ist bewusst nicht knapp: Wer im Mausmodus auf die Leiste
     * zielt, haelt zwischendurch inne. Klappte sie ihm dabei weg, waere
     * die Reparatur schlimmer als der Fehler. */
  const BEDIENLEISTE_MS = 6000;
  let bedienTimer = null;

  function bedienleisteZeigen() {
    video.setAttribute("controls", "");
    clearTimeout(bedienTimer);
    bedienTimer = setTimeout(
      () => video.removeAttribute("controls"), BEDIENLEISTE_MS);
  }

  ["pointerdown", "pointerup", "pointermove", "touchstart",
   "click"].forEach((art) => {
    document.addEventListener(art, bedienleisteZeigen, { passive: true });
  });

  let overlayTimer = null;
  function overlay(name, sub) {
    $("#ov-name").textContent = name;
    $("#ov-sub").textContent = sub || "";
    const el = $("#overlay");
    el.classList.add("show");
    clearTimeout(overlayTimer);
    overlayTimer = setTimeout(() => el.classList.remove("show"), 4000);
  }

  /* --- Wie gross ist das Bild? -------------------------------------------
   *
   * Der Anwender wollte beim Start jeder Wiedergabe vier Sekunden lang
   * sehen, ob SD, HD, Full HD, 2K oder 4K laeuft - und die Pixelzahlen
   * dazu. Also "Full HD · 1920×1080".
   *
   * AN EINER STELLE, NICHT AN DREIEN
   *
   * Eine Wiedergabe beginnt im Portal auf drei Wegen: ueber hls.js, ueber
   * das Videoelement selbst (Safari), und bei einer fertigen Aufnahme. Die
   * Einblendung an jedem einzeln aufzuhaengen hiesse, den vierten Weg
   * spaeter zu vergessen. Das "resize"-Ereignis des Videoelements kommt bei
   * allen - es feuert, sobald die Bildgroesse bekannt ist.
   *
   * WARUM NICHT SOFORT BEIM START
   *
   * Vorher stand die Einblendung im MANIFEST_PARSED, und dort ist
   * videoHeight oft noch 0: die Playlist ist zerlegt, aber kein Bild
   * dekodiert. Darum stand da manchmal nichts. Jetzt wird gewartet, bis die
   * Groesse wirklich dasteht - und falls sie ausbleibt (Tonspur ohne Bild,
   * Fehlschlag), kommt die Einblendung nach 2,5 s trotzdem, dann eben ohne
   * Groesse. Lieber der Sendername allein als gar nichts.
   */
  const Bildgroesse = {
    //: Nach so langer Zeit wird nachgesehen, was wirklich laeuft.
    //:
    //: Ein Sender ist keine Aufloesung, sondern eine Leiter. Gemessen am
    //: 21.12.2026 an den Mediatheken-Stroemen: fuenf Stufen von 480x270
    //: bis 1920x1080. Welche laeuft, entscheidet hls.js nach gemessener
    //: Bandbreite - und es faengt mit einer Schaetzung an und klettert
    //: erst. Die Einblendung beim Start ist deshalb eine Momentaufnahme
    //: der ersten Sekunden.
    //:
    //: Zwei Minuten sind reichlich bemessen. Eingependelt hat sich die
    //: Leiter meist nach zehn bis dreissig Sekunden; der Rest ist
    //: Sicherheitsabstand, damit nicht mitten in einer Schwankung
    //: gemeldet wird.
    NACHPRUEFEN_MS: 120000,

    _name: "",
    _vorn: "",
    _wartet: false,
    _frist: null,
    _gezeigt: "",
    _nachher: null,

    /** Benennung zu einer Bildgroesse.
     *
     * Gemessen wird an der Hoehe, aber die Breite zaehlt mit: Kinoformate
     * laufen mit 1920 Bildpunkten Breite und nur 800 Hoehe - nach der Hoehe
     * allein waere das "HD", obwohl es Full-HD-Material ist. Darum gilt die
     * hoehere der beiden Einstufungen.
     *
     * "2K" steht hier fuer 1440 Zeilen. Streng genommen meint 2K rund 2048
     * Bildpunkte Breite, also eher Full HD - aber in der Reihe, die der
     * Anwender genannt hat ("SD, HD, Full HD, 2k, 4k"), steht es zwischen
     * Full HD und 4K, und so steht es auch auf den Kartons im Laden.
     */
    benennung(breite, hoehe) {
      const ausHoehe = hoehe >= 2160 ? 5
                     : hoehe >= 1440 ? 4
                     : hoehe >= 1080 ? 3
                     : hoehe >= 720  ? 2 : 1;
      const ausBreite = breite >= 3840 ? 5
                      : breite >= 2560 ? 4
                      : breite >= 1920 ? 3
                      : breite >= 1280 ? 2 : 1;
      return ["SD", "SD", "HD", "Full HD", "2K", "4K"][
        Math.max(ausHoehe, ausBreite)];
    },

    /** Vor dem Start einer Wiedergabe: worauf gewartet wird.
     *
     * "vorn" ist ein Zusatz, der vor der Groesse steht - bei einer Aufnahme
     * zum Beispiel das Wort "Aufnahme", das sonst verlorenginge.
     */
    erwarte(name, vorn) {
      this._name = name || "";
      this._vorn = vorn || "";
      this._wartet = true;
      clearTimeout(this._frist);
      this._frist = setTimeout(() => this._zeigen(true), 2500);
      // Eine Nachpruefung, die noch vom vorigen Sender stammt, gilt
      // nicht mehr. Ohne das meldete sie zwei Minuten spaeter die
      // Groesse eines Senders, den niemand mehr sieht.
      clearTimeout(this._nachher);
      this._nachher = null;
      this._gezeigt = "";
    },

    /** Kommt vom resize-Ereignis des Videoelements. */
    melde() {
      this._zeigen(false);
    },

    _zeigen(aufgegeben) {
      if (!this._wartet) return;
      const breite = video.videoWidth, hoehe = video.videoHeight;
      if (!hoehe && !aufgegeben) return;
      this._wartet = false;
      clearTimeout(this._frist);
      const teile = [];
      if (this._vorn) teile.push(this._vorn);
      if (hoehe) {
        this._gezeigt = this.benennung(breite, hoehe);
        teile.push(this._gezeigt);
        teile.push(breite + "\u00d7" + hoehe);
        clearTimeout(this._nachher);
        this._nachher = setTimeout(() => this._nachpruefen(),
                                   this.NACHPRUEFEN_MS);
      }
      overlay(this._name, teile.join(" \u00b7 "));
    },

    /** Nach zwei Minuten: was laeuft jetzt wirklich?
     *
     * Gemeldet wird NUR, wenn die Benennung sich geaendert hat. Dieselbe
     * Angabe ein zweites Mal waere keine Berichtigung, sondern eine
     * Stoerung mitten in der Sendung. Die blosse Pixelzahl genuegt nicht
     * als Anlass: 1920x1080 und 1920x1072 sind beide Full HD, und
     * niemand will deswegen einen Kasten auf dem Bild.
     */
    _nachpruefen() {
      this._nachher = null;
      const breite = video.videoWidth, hoehe = video.videoHeight;
      if (!hoehe) return;
      const jetzt = this.benennung(breite, hoehe);
      if (jetzt === this._gezeigt) return;
      this._gezeigt = jetzt;
      overlay(this._name,
              "jetzt: " + jetzt + " \u00b7 " + breite + "\u00d7" + hoehe);
    },
  };

  // Ein Zuhoerer fuer alle Quellen. resize feuert auch, wenn hls.js spaeter
  // die Stufe wechselt - dann wartet hier niemand mehr, und es geschieht
  // nichts. Gewollt: der Anwender wollte es beim START sehen, nicht bei
  // jedem Stufenwechsel mitten im Film.
  video.addEventListener("resize", () => Bildgroesse.melde());

  /** Lautstaerke kurz einblenden.
   *
   * Der Wert kommt vom Server. Geaendert wird die Lautstaerke auf der Box
   * vom Fenstermanager ueber pactl - diese Seite ist daran nicht beteiligt
   * und wuerde sonst nie erfahren, wohin geregelt wurde.
   */
  let volTimer = null;
  function lautstaerkeZeigen(wert, stumm) {
    const balken = $("#volbar");
    if (!balken) return;
    const prozent = Math.max(0, Math.min(100, Math.round(Number(wert) || 0)));
    $("#volfill").style.width = (stumm ? 0 : prozent) + "%";
    $("#voltext").textContent = stumm ? "Ton aus" : prozent + " %";
    balken.classList.toggle("stumm", Boolean(stumm));
    balken.classList.add("show");
    clearTimeout(volTimer);
    volTimer = setTimeout(() => balken.classList.remove("show"), 2200);
  }

  /* --- Untertitel ------------------------------------------------------------
   *
   * Wichtig ist, WEN man fragt. Bei hls.js reicht es nicht, am Videoelement
   * den Anzeigemodus umzulegen: hls.js laedt Untertiteldaten nur fuer die
   * ausgewaehlte Spur, und ausgewaehlt war keine. Gemessen bei ARD Das Erste
   * mit der alten Fassung - beide Untertitelspuren standen auf "showing" und
   * hatten vierundzwanzig Sekunden lang null Cues. Was anfangs kurz zu sehen
   * war, stammte aus dem ersten Segment; danach kam nichts mehr nach.
   *
   * Also wird hls.js gefragt, solange hls.js spielt, und nur beim direkten
   * Abspielen - Safari, oder eine fertige Aufnahme - das Videoelement selbst.
   *
   * Und: Metadatenspuren bleiben unangetastet. Die alte Fassung schaltete
   * auch die id3-Spur auf "showing", die jeder oeffentlich-rechtliche Sender
   * mitschickt. Sie war damit auch der Grund, warum der Knopf bei Sendern
   * ohne jeden Untertitel behauptete, es gaebe welche.
   */
  const Subtitles = {
    /** Die Untertitelspuren, die es wirklich gibt - ohne Metadatenspuren. */
    spuren() {
      if (hls) return hls.subtitleTracks || [];
      return [...video.textTracks].filter(
        (t) => t.kind === "subtitles" || t.kind === "captions");
    },

    get on() {
      if (hls) return hls.subtitleTrack >= 0 && hls.subtitleDisplay !== false;
      return [...video.textTracks].some(
        (t) => (t.kind === "subtitles" || t.kind === "captions")
               && t.mode === "showing");
    },

    /** Welche Spur? Deutsch, sonst die erste. */
    wahl() {
      const spuren = this.spuren();
      if (!spuren.length) return -1;
      const deutsch = spuren.findIndex((t) =>
        ((t.lang || t.language || "") + "").toLowerCase().startsWith("de"));
      return deutsch >= 0 ? deutsch : 0;
    },

    set(on) {
      if (hls) {
        const nummer = on ? this.wahl() : -1;
        hls.subtitleDisplay = on;
        // Kein Setzen ins Leere: ohne Spuren beschwert sich hls.js nur.
        if (!on || nummer >= 0) hls.subtitleTrack = nummer;
        on = on && nummer >= 0;
      } else {
        for (const t of video.textTracks) {
          if (t.kind !== "subtitles" && t.kind !== "captions") continue;
          t.mode = on ? "showing" : "disabled";
        }
      }
      $("#btn-subs").classList.toggle("on", on);
    },

    toggle() {
      // Ehrlich bleiben: viele Sender liefern gar keine Untertitelspur. Ohne
      // diese Pruefung wechselt der Knopf seinen Zustand und tut so, als
      // haette er etwas bewirkt.
      if (!this.spuren().length) {
        overlay(current || "Untertitel", "Dieser Sender bietet keine Untertitel");
        $("#btn-subs").classList.remove("on");
        return false;
      }
      const neu = !this.on;
      this.set(neu);
      // Beim Einschalten dauert es einen Moment: hls.js muss die Spur erst
      // holen. Ohne diesen Zusatz haelt man die Pause fuer einen Fehler.
      overlay(current || "Untertitel",
              neu ? "Untertitel an \u2013 werden geladen" : "Untertitel aus");
      return neu;
    },

    // Beim Senderwechsel abschalten. Manche Sender blenden sie sonst von
    // selbst ein, und man sitzt mit Untertiteln da, die niemand wollte.
    forceOff() {
      // Mehrmals: die Spuren stehen erst fest, nachdem das Manifest gelesen
      // ist, und hls.js waehlt eine mit DEFAULT=YES von sich aus.
      this.set(false);
      setTimeout(() => this.set(false), 600);
      setTimeout(() => this.set(false), 2000);
    },
  };

  // --- Wiedergabe -----------------------------------------------------------

  /**
   * Wiedergabe starten und den Fall abfangen, dass der Browser sie verweigert.
   *
   * Browser lassen Ton erst zu, wenn der Anwender die Seite einmal beruehrt
   * hat. Genau das ist beim Portal aber nicht gegeben: es oeffnet sich beim
   * Hochfahren von selbst und nimmt den letzten Sender wieder auf - ohne dass
   * jemand etwas angetippt haette. Ohne diese Behandlung stuende dort ein
   * schwarzes Bild ohne jeden Hinweis.
   *
   * Zwei Auswege, beide hier drin: erst stumm weiterversuchen, damit wenigstens
   * ein Bild da ist, und dazu einen deutlichen Hinweis einblenden.
   */
  function startPlayback(name) {
    // Bei JEDEM Start den gewuenschten Tonzustand wiederherstellen.
    //
    // Ohne diese Zeile bleibt das Stummschalten kleben: Lehnt der Browser die
    // Wiedergabe ein einziges Mal ab, schaltet der Rueckfall unten stumm - und
    // von da an gelingt play() immer, weil stumme Wiedergabe stets erlaubt
    // ist. Der Hinweis verschwindet also, der Ton bleibt aber weg, und zwar
    // bei jedem weiteren Senderwechsel. Genau so ist es im Betrieb aufgefallen.
    automatischStumm = false;
    video.muted = !tonGewuenscht;

    video.play().then(() => {
      $("#tapstart").classList.remove("show");
    }).catch(() => {
      // Zweiter Versuch stumm, damit wenigstens ein Bild da ist. Der Hinweis
      // bleibt stehen, bis jemand ihn wegtippt - er ist der einzige Weg
      // zurueck zum Ton.
      automatischStumm = true;
      video.muted = true;
      video.play().then(() => {
        $("#tapstart").classList.add("show");
        overlay(name, "Ton gesperrt – zum Einschalten antippen");
      }).catch(() => {
        $("#tapstart").classList.add("show");
        overlay(name, "Wiedergabe gesperrt – zum Starten antippen");
      });
    });
  }

  /** Zaehlt jeden Einschaltvorgang.
   *
   * Der Umweg ueber den Server darf bis zu einer halben Minute dauern. In der
   * Zeit kann der Anwender laengst weitergeschaltet haben - dann darf die
   * spaet eintreffende Antwort nicht mehr in ein fremdes Bild greifen.
   */
  let generation = 0;

  /** Lief der Sender, als die Fremd-App startete? Siehe actions.suspend. */
  let vorAppGelaufen = false;

  /** Server bitten, eine abspielbare Adresse zu besorgen.
   *
   * Manche Anbieter weisen die Master-Playlist fast immer ab und vergeben nur
   * gelegentlich einen Sitzungsplatz - labor14 etwa in rund zwei von hundert
   * Faellen. hls.js gibt da nach drei Fehlversuchen auf, voellig zu Recht:
   * im Browser laenger zu warten hiesse, die Oberflaeche zu blockieren. Der
   * Server darf das, und er merkt sich das Ergebnis.
   */
  async function resolveOnServer(name) {
    try {
      const antwort = await fetch("/api/channels/resolve", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const daten = await antwort.json();
      return daten.ok ? daten.url : "";
    } catch (err) { return ""; }
  }

  /* --- Verwobene Halbbilder ------------------------------------------
   *
   * Fuenf der sechzehn privaten Sender liefern zwei ineinander verwobene
   * Halbbilder als ein Vollbild und beschriften es trotzdem als
   * "progressive" - am 08.12.2026 mit ffmpeg idet nachgemessen:
   *
   *     RTL ZWEI 150/150 · VOX 150/150 · ntv 150/150 ·
   *     DMAX 150/150 · TLC 100/150        die anderen elf: sauber
   *
   * Der Browser glaubt die Beschriftung, und es gibt keinen Weg, ihn
   * zum Entflechten zu bewegen. Also tut es der Server vorher, oertlich.
   * Sichtbar wird es als Kamm an jeder bewegten Kante - der Anwender
   * bemerkte es an einem Brillenrand.
   */
  /* Wie oft der oertliche Entflechter je Senderaufruf neu angestossen
   * werden darf. Zweimal, dann ist Schluss: Laesst er sich gar nicht
   * starten, ist das Original die bessere Antwort als eine Schleife -
   * lieber Kaemme als kein Bild. */
  const MAX_ENTFLECHTER_NEU = 2;
  let entflechterNeu = 0;

  /** Den oertlichen Entflechter neu anstossen.
   *
   * Gibt false zurueck, wenn das Budget aufgebraucht ist - dann soll der
   * Aufrufer wie bisher weitermachen.
   *
   * WARUM HIER GEWARTET WIRD
   *
   * Beim Serverneustart ist der Server fuer rund neun Sekunden gar nicht
   * da (pluggytv-start.sh wartet fuenf, dann braucht Flask seine Zeit).
   * Ein einziger Versuch liefe also ins Leere und der Zuschauer bekaeme
   * das verwobene Original, obwohl der Entflechter Sekunden spaeter
   * wieder koennte. Darum wird mehrmals angeklopft, bevor aufgegeben
   * wird - und erst dann gilt wieder: lieber Kaemme als kein Bild.
   */
  async function entflechterNeuAnstossen(name) {
    if (entflechterNeu >= MAX_ENTFLECHTER_NEU) return false;
    entflechterNeu += 1;
    const meins = generation;
    if (hls) { hls.destroy(); hls = null; }
    overlay(name, "wird neu entflochten\u2026");

    for (let i = 0; i < 6; i += 1) {
      const ziel = await entflechtenAufServer(name);
      if (meins !== generation) return true;      // inzwischen weitergeschaltet
      if (ziel) { starte(name, ziel, true); return true; }
      await new Promise((f) => setTimeout(f, 4000));
      if (meins !== generation) return true;
    }

    const roh = (channels.find((c) => c.name === name) || {}).url || "";
    if (roh) {
      toast("Entflechten ging nicht \u2013 Original");
      starte(name, roh, false);
    } else {
      overlay(name, "Entflechter startet nicht");
    }
    return true;
  }

  /** Gehoert diese Adresse dem oertlichen Entflechter der Box? */
  function eigeneEntflechtung(u) {
    if (!u) return false;
    try {
      return new URL(u, location.href).pathname.indexOf("/entflochten/") === 0;
    } catch (err) {
      return false;
    }
  }

  async function entflechtenAufServer(name) {
    try {
      const antwort = await fetch("/api/channels/entflechten", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const daten = await antwort.json();
      return daten.ok ? daten.url : "";
    } catch (err) { return ""; }
  }

  /* Welche Sender verwoben sind, wird gemessen - nicht geraten und nicht
   * von Hand gepflegt. Gemessen wird einmal je Sender, im Hintergrund,
   * und erst nachdem das Bild laeuft: die Messung oeffnet eine zweite
   * Verbindung zum Anbieter, und die soll nicht mit dem Einschalten
   * konkurrieren. Das Ergebnis merkt sich der Server am Sender. */
  const gemessen = new Set();

  function kammMessen(name) {
    if (gemessen.has(name)) return;
    gemessen.add(name);
    fetch("/api/channels/kamm", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }).catch(() => { gemessen.delete(name); });
  }

  /** Die Wiedergabe an den Ruhezustand anpassen.
   *
   * Beim Einschalten der Ruhe wird die Quelle wirklich losgelassen
   * (removeAttribute + load) und nicht nur pausiert: ein pausiertes
   * Videoelement haelt Puffer und Verbindung, und genau die soll der
   * ausgeschaltete Fernseher nicht mehr kosten.
   */
  let schlaeft = false;

  // Wie lange das Logo beim Aufwachen stehen bleibt, bevor der Sender
  // startet.
  //
  // Gemessen am 11.12.2026 an der laufenden Box:
  //
  //     22.500  Ruhe aus angefordert
  //     22.659  Logo sichtbar
  //     22.899  Signal kommt zurueck   <- 0,24 s NACH dem Logo
  //     23.390  erstes Bild            <- Logo wieder weg
  //
  // Das Logo stand 0,73 s - und ueberwiegend, waehrend der Fernseher
  // noch gar kein Signal hatte. Bis ein Fernseher nach einem
  // Signalwechsel synchron ist, vergehen zwei bis fuenf Sekunden. Der
  // Zuschauer KONNTE es nicht sehen.
  //
  // Sechs Sekunden kosten nichts: der Fernseher braucht die ohnehin,
  // sie waren bisher nur verschenkt.
  const WECKEN_LOGO_MS = 6000;

  // Beim Ausschalten andersherum. Der Server kappt das Signal, sobald
  // die Anfrage bei ihm ankommt - frueher hielt die Seite das Bild
  // erst an, als der Schirm schon dunkel war. Jetzt wird erst
  // angehalten, dann gefragt.
  const ABSCHIED_LOGO_MS = 1300;

  // Der Wecklauf, damit er sich abbrechen laesst: wer waehrend der
  // Wartezeit einen Sender waehlt, soll nicht sechs Sekunden spaeter
  // auf den alten zurueckgeworfen werden.
  let weckLauf = null;

  // Schlaegt das Ausschalten fehl, nachdem das Bild schon angehalten
  // wurde, bleibt sonst das Logo stehen und niemand weiss warum.
  function wiederAnspielen(nurWenn, name) {
    if (!nurWenn || !name) return;
    const eintrag = channels.find((c) => c.name === name);
    if (eintrag) play(eintrag.name, eintrag.url);
  }

  function weckLaufAbbrechen() {
    if (weckLauf !== null) { clearTimeout(weckLauf); weckLauf = null; }
  }

  // Wann ist der Schirm leer, und das Logo soll her?
  //
  // Gefragt wird nicht "spielt etwas?", sondern "ist ueberhaupt ein
  // Bild da?". Wer von Hand anhaelt, sieht ein stehendes Bild - da
  // waere ein Logo davor nur im Weg. Erst wenn gar kein Bild
  // existiert, ist Platz dafuer.
  function bildzustandPruefen() {
    const q = video.getVideoPlaybackQuality
      ? video.getVideoPlaybackQuality().totalVideoFrames : 0;
    const hatStrom = Boolean(hls) || Boolean(video.getAttribute("src"));
    const leer = !hatStrom || q === 0;
    document.body.classList.toggle("kein-bild", leer && !schlaeft);
  }

  // Viermal in der Sekunde reicht: Es geht um Sekunden, nicht um
  // Bildgenauigkeit, und ein Ereignis gibt es dafuer nicht - "das
  // Videoelement hat sein erstes Bild" meldet der Browser nicht
  // zuverlaessig, wenn die Dekodierung in der Grafikkarte sitzt.
  setInterval(bildzustandPruefen, 250);

  /* --- Das rollende Diagnoseprotokoll ------------------------------------
   *
   * Vom Anwender angestossen: "koennen wir nicht eine log einfuegen
   * welches immer die letzten 3 Tage protokolliert? das wuerde bei
   * debuggen helfen."
   *
   * Gemeldet wird der SCHLECHTESTE Wert im Zeitraum, nicht der letzte.
   * Ein Aussetzer dauert zwei Sekunden - zwischen zwei Meldungen im
   * Zwanzigsekundentakt waere er unsichtbar, weil davor und danach
   * alles einwandfrei laeuft. Gesucht wird nicht, wie es im Schnitt
   * lief, sondern ob es irgendwann stand.
   */
  const Diagnose = {
    TAKT_MS: 2000,          // so oft wird hingesehen
    MELDE_MS: 20000,        // so oft geht eine Zeile an den Server

    bereit: null,           // der niedrigste Bereitschaftsgrad
    puffer: null,           // der kleinste Puffer
    stockungen: 0,          // wie oft es nicht weiterlief

    messen() {
      const v = video;
      if (!v) return;
      if (this.bereit === null || v.readyState < this.bereit) {
        this.bereit = v.readyState;
      }
      let rest = null;
      if (v.buffered.length) {
        rest = v.buffered.end(v.buffered.length - 1) - v.currentTime;
        if (this.puffer === null || rest < this.puffer) this.puffer = rest;
      }
      // readyState unter 3 heisst: nicht genug Daten, um weiterzuspielen.
      // Zusammen mit einem leeren Puffer ist das eine Stockung - auch
      // wenn das Videoelement sich nicht als "paused" meldet.
      const schlaeft = document.body.classList.contains("ruhe");
      if (!schlaeft && !v.paused
          && (v.readyState < 3 || (rest !== null && rest <= 0))) {
        this.stockungen += 1;
      }
    },

    melden() {
      const v = video;
      if (!v) return;
      const q = v.getVideoPlaybackQuality ? v.getVideoPlaybackQuality() : {};
      const name = (($("#overlay") || {}).textContent
                    || "").replace(/\s+/g, " ").trim().slice(0, 24);
      const gesamt = q.totalVideoFrames || 0;
      const vermerk = channels.find((c) => c.name === current) || {};
      Link.send({
        t: "zustand",
        sender: current || name || "-",
        bereit: this.bereit === null ? v.readyState : this.bereit,
        puffer: this.puffer === null ? null : +this.puffer.toFixed(1),
        stockungen: this.stockungen,
        bilder: gesamt,
        verworfen: q.droppedVideoFrames || 0,
        anteil: gesamt ? +(100 * (q.droppedVideoFrames || 0) / gesamt)
                          .toFixed(2) : null,
        aufloesung: v.videoWidth ? (v.videoWidth + "x" + v.videoHeight) : null,
        tempo: +v.playbackRate.toFixed(2),
        ruhe: document.body.classList.contains("ruhe"),
        kein_bild: document.body.classList.contains("kein-bild"),
        umleiter: Boolean(vermerk.umleiten),
      });
      // Zuruecksetzen: Jede Zeile beschreibt ihren eigenen Zeitraum.
      this.bereit = null;
      this.puffer = null;
      this.stockungen = 0;
    },

    start() {
      setInterval(() => this.messen(), this.TAKT_MS);
      setInterval(() => this.melden(), this.MELDE_MS);
    },
  };
  Diagnose.start();

  function bildAnhalten() {
    generation += 1;            // spaete Antworten laufen ins Leere
    if (hls) { hls.destroy(); hls = null; }
    video.pause();
    video.removeAttribute("src");
    video.load();
    bildzustandPruefen();   // sofort, nicht erst beim naechsten Takt
  }

  function ruheAnwenden(an) {
    an = Boolean(an);
    // Doppelt gerufen wird hier regelmaessig: wer den Knopf drueckt,
    // bekommt die Verkuendigung des Servers gleich hinterher. Ohne
    // diese Sperre wuerde der Sender zweimal gestartet.
    if (an === schlaeft) return;
    schlaeft = an;
    document.body.classList.toggle("ruhe", an);
    if (an) {
      weckLaufAbbrechen();
      bildAnhalten();
      // Auch das Lebenszeichen schweigt jetzt. Der Vorhalt endet damit
      // nach 45 Sekunden von selbst - ein ausgeschalteter Fernseher
      // soll keinen Ruecklauf vorhalten, den niemand abrufen kann.
      vorhalt = { name: "", ziel: "" };
      lebenszeichenStoppen();
      return;
    }
    // Aufwachen: NICHT sofort spielen. Das Logo steht so lange, bis der
    // Fernseher wieder synchron ist - siehe WECKEN_LOGO_MS.
    const eintrag = channels.find((c) => c.name === current);
    if (!eintrag) return;
    weckLaufAbbrechen();
    weckLauf = setTimeout(function () {
      weckLauf = null;
      // In der Zwischenzeit kann wieder ausgeschaltet worden sein.
      if (schlaeft) return;
      play(eintrag.name, eintrag.url);
    }, WECKEN_LOGO_MS);
  }

  function play(name, url) {
    // Wer selbst einen Sender waehlt, hat Vorrang vor dem Wecklauf.
    weckLaufAbbrechen();

    /* Braucht dieser Sender den Umleiter, dann gleich ueber ihn.
     *
     * Manche Anbieter senden keinen Access-Control-Allow-Origin. Dann
     * verweigert der Browser die Annahme, obwohl der Server der Box
     * problemlos an die Playlist kommt - gemessen am 12.12.2026 an
     * BILD TV. Der Umleiter holt beides selbst und liefert es unter
     * der eigenen Adresse aus; damit gibt es keine fremde Herkunft
     * mehr. Siehe pluggytv/umleiter.py. */
    const vermerk = channels.find((c) => c.name === name);
    if (vermerk && vermerk.umleiten && vermerk.umleiter_url) {
      url = vermerk.umleiter_url;
    }
    $("#idle").style.display = "none";
    generation += 1;
    entflechterNeu = 0;
    /* Das Eingriffsbudget der Stockwache gilt je Sender, nicht je
     * Sendung. Darum NUR beim echten Wechsel von vorn zaehlen: Baut die
     * Wache selbst das Bild neu auf, laeuft sie hier durch - und wuerde
     * sich dabei ihr eigenes Budget zuruecksetzen. Aus der Grenze von
     * drei Versuchen waeren damit unendlich viele geworden, alle 25
     * Sekunden einer. */
    if (name !== current) StockWache.zuruecksetzen();
    current = name;
    markPlaying(name);
    store("pluggytv.lastChannel", name);

    const eintrag = channels.find((c) => c.name === name);
    overlay(name, eintrag && eintrag.resolution ? eintrag.resolution : "wird geladen…");

    // Von diesem Sender ist bekannt, dass seine Master-Playlist fast immer
    // abweist. Dann gar nicht erst dort anklopfen - das kostet nur die
    // Sekunden, die hls.js bis zum Aufgeben braucht, und endet ohnehin beim
    // Server. Die Flagge setzt der Server selbst, sobald der Umweg einmal
    // noetig war.
    // Nachmessen, solange noch nie Verwobenes gesehen wurde - nicht
    // nur beim allerersten Mal.
    //
    // Ein sauberes Ergebnis beweist naemlich nichts: gemessen werden
    // sechs Sekunden, und ein Sender zeigt abwechselnd Film
    // (progressiv) und Studio oder Werbung (verwoben). Am 09.12.2026
    // fielen zwei Messungen derselben drei Sender im Abstand von zwei
    // Stunden gegenteilig aus. Also wird je Sitzung einmal nachgesehen,
    // bis es einmal zugetroffen hat; danach haftet das Kennzeichen.
    if (eintrag && !eintrag.entflechten) {
      const messmarke = generation;
      setTimeout(() => {
        if (messmarke !== generation) return;     // schon weitergeschaltet
        if (video.readyState < 3) return;         // laeuft gar nicht
        kammMessen(name);
      }, 20000);
    }

    // Verwoben? Dann gar nicht erst das Original nehmen - der Server
    // schiebt eine oertliche Umwandlung dazwischen. Geht die nicht an,
    // wird das Original gespielt: lieber Kaemme als kein Bild.
    //
    // Hier wird GEWARTET, und das muss so sein: Die Kaemme sieht man,
    // sobald das Original laeuft, und ein paar Sekunden schwarz sind
    // besser als ein paar Sekunden Kammbild. Fuer Sender ohne Kaemme
    // gilt das Gegenteil - siehe weiter unten, Weg B.
    if (eintrag && eintrag.entflechten) {
      if (hls) { hls.destroy(); hls = null; }
      const meins = generation;
      overlay(name, "wird entflochten…");
      entflechtenAufServer(name).then((ziel) => {
        if (meins !== generation) return;
        if (!ziel) {
          toast("Entflechten ging nicht – Original");
          starte(name, url, false);
          return;
        }
        starte(name, ziel, true);
      });
      return;
    }

    if (eintrag && eintrag.resolve_first) {
      if (hls) { hls.destroy(); hls = null; }
      warteAufPlatz(name);
      return;
    }

    /* Entertain-Modus, aber dieser Sender traegt keine Kaemme: Weg B.
     *
     * Das Bild kommt sofort vom Sendernetz - Zappen bleibt so schnell
     * wie ohne den Modus. Die Box schreibt daneben mit, und gewechselt
     * wird erst beim Zurueckspulen. Warum nicht von selbst uebergeben
     * wird, steht oben bei SPRUNG_SEKUNDEN; die kurze Fassung: die
     * Uebergabe waere ein Sprung nach vorn, dessen Groesse sich nicht
     * berechnen laesst.
     *
     * Der Vorhalt wird NICHT abgewartet. Er darf das Bild nicht
     * aufhalten, und kommt er gar nicht zustande, fehlt nur der
     * Ruecklauf.
     */
    if (eintrag && zeitversetzung) vorhaltBestellen(name);

    starte(name, url, false);
  }

  /** Warum der Tuner gerade nicht umschaltet - oder "".
   *
   * Der Server kennt den Grund wortgenau ("Der Tuner nimmt gerade X
   * auf"), nur kam er nie an: hls.js meldet bei einem 409 lediglich
   * MANIFEST_LOAD_ERROR und wirft den Antworttext weg. Auf dem
   * Fernseher stand dann "Sender vergibt gerade keinen Platz" -
   * sachlich richtig und trotzdem nutzlos. Wer eine Aufnahme laufen
   * hat, soll das lesen statt zu raten.
   *
   * Bei einer Stoerung der Auskunft wird nichts behauptet: lieber der
   * allgemeine Satz als ein erfundener Grund.
   */
  async function tunerHindernis() {
    try {
      const antwort = await fetch("/api/dvb", { credentials: "same-origin" });
      if (!antwort.ok) return "";
      const stand = await antwort.json();
      if (!stand.aufnahme) return "";
      return stand.aktueller_sender
        ? `Aufnahme l\u00e4uft: ${stand.aktueller_sender} \u2013 Umschalten nicht m\u00f6glich`
        : "Aufnahme l\u00e4uft \u2013 Umschalten nicht m\u00f6glich";
    } catch (fehler) {
      return "";
    }
  }

  /** Liegt es an der Herkunftsregel? Dann ueber den Umleiter.
   *
   * Gerufen, wenn das Laden der Playlist im Browser scheitert. Der
   * Server misst nach, ob der Anbieter eine fremde Herkunft erlaubt;
   * fehlt der Kopfeintrag, laeuft der Sender kuenftig ueber die eigene
   * Adresse.
   *
   * Entschieden wird an der MESSUNG, nicht am Anbieter. Damit gilt
   * dieselbe Regel fuer jede Quelle - auch fuer die, die es heute noch
   * nicht gibt.
   */
  async function umleiterVersuchen(name) {
    try {
      const antwort = await fetch("/api/channels/umleiten", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const daten = await antwort.json();
      if (!daten.ok || !daten.umleiten || !daten.url) return null;
      return daten.url;
    } catch (fehler) {
      return null;
    }
  }

  /** Auf einen freien Sitzungsplatz warten und dann anfangen.
   *
   * "status" ist der HTTP-Code, an dem die Playlist gescheitert ist,
   * sofern hls.js ihn mitgeliefert hat.
   *
   * WARUM DER CODE ZAEHLT: Bis zum 12.12.2026 galt jeder gescheiterte
   * Abruf als belegter Platz. Bei 403 stimmt das - der Anbieter
   * vergibt Sitzungen und die sind meist alle weg. Bei 404 stimmt es
   * nicht: Dann gibt es den Sender an dieser Adresse nicht mehr, und
   * Warten hilft nie.
   *
   * Aufgefallen an ntv: Die Box zeigte "Sender vergibt gerade keinen
   * Platz", waehrend die Quelle 404 lieferte. Der Anwender wartet
   * dann auf etwas, das nicht kommt, statt die Senderliste zu
   * erneuern.
   */
  function warteAufPlatz(name, status, quelle) {
    const meins = generation;

    /* Die EIGENE Adresse der Box ist weg - das ist KEIN defekter Sender.
     *
     * WAS AM 16.12.2026 PASSIERTE
     *
     * Beim Neustart des Servers beendet _aufraeumen() den Entflechter, und
     * zwar mit Absicht. Die Portalseite ueberlebt den Neustart aber: Sie
     * haelt ihre alte Adresse http://…/entflochten/index.m3u8, hinter der
     * nun keine Abspielliste mehr liegt. Das Protokoll:
     *
     *     22:05:00  Entflechter fuer Kabel Eins beendet (Server wird beendet)
     *     22:05:13  Portalseite 1 verbunden
     *     22:05:18  Kabel Eins: Wiedergabe meldet Fehler (liefert kein Bild)
     *
     * Der Zweig unten sagte dazu "Stream defekt - Senderliste erneuern".
     * Beides falsch: Der Sender ist in Ordnung, und eine neue Senderliste
     * hilft dagegen nicht das Geringste. Es laeuft nur der oertliche
     * Entflechter nicht mehr, und den kann die Seite selbst anstossen.
     *
     * WARUM DAS MEHR IST ALS EIN SCHOENHEITSFEHLER
     *
     * Der Server laeuft in einer Wiederanlaufschleife (pluggytv-start.sh).
     * Stuerzt er ab, waehrend einer der entflochtenen Sender laeuft, kommt
     * er binnen fuenf Sekunden zurueck - der Schirm aber bliebe schwarz,
     * bis jemand die Seite neu laedt. An der Wand im Wohnzimmer tut das
     * niemand.
     *
     * Der Entflechter kann auch ohne Neustart verschwinden: beim
     * Senderwechsel, durch die Leerlaufwache und durch die Hoechstlaufzeit.
     * Darum haengt die Reparatur am 404 und nicht am Neustart - so deckt
     * sie alle vier Faelle ab.
     */
    if ((status === 404 || status === 410) && eigeneEntflechtung(quelle)) {
      entflechterNeuAnstossen(name);
      return;
    }


    if (status === 404 || status === 410) {
      // Wortlaut vom Anwender: "404 muss als 'Stream defekt' angezeigt
      // werden". Kurz, und der Zuschauer weiss sofort, dass Warten
      // nichts bringt.
      overlay(name, "Stream defekt \u2013 Senderliste erneuern");
      toast(`${name}: Stream defekt (${status})`);
      return;
    }

    // Liegt es an der Herkunftsregel? Ein Sender, den der Browser
    // nicht holen DARF, wird durch Warten nicht frei.
    //
    // Erst NACH dem 404-Zweig: Eine Fehlerseite traegt auch keinen
    // Herkunftseintrag, und ein toter Sender bekaeme sonst ein
    // Kennzeichen, das ihn nicht rettet.
    umleiterVersuchen(name).then((ueber) => {
      if (meins !== generation || !ueber) return;
      toast(`${name}: läuft jetzt über die Box`);
      starte(name, ueber, true);
    });

    overlay(name, "Sender ist belegt \u2013 warte auf einen freien Platz\u2026");

    // Erst nachfragen, ob eine Aufnahme der Grund ist. Dann hat Warten
    // naemlich keinen Zweck - der Tuner wird nicht frei, solange
    // aufgenommen wird.
    tunerHindernis().then((grund) => {
      if (meins !== generation) return;   // inzwischen weitergeschaltet
      if (grund) {
        overlay(name, grund);
        toast(grund);
        return;
      }
      resolveOnServer(name).then((ziel) => {
        if (meins !== generation) return;
        if (!ziel) {
          overlay(name, "Sender vergibt gerade keinen Platz \u2013 sp\u00e4ter erneut");
          toast(`${name} ist belegt`);
          return;
        }
        starte(name, ziel, true);
      });
    });
  }

  /** Die eigentliche Wiedergabe aufsetzen.
   *
   * `schonAufgeloest` heisst: die Adresse kommt bereits vom Server und ist
   * eine Spurliste. Ein zweiter Umweg waere dann sinnlos.
   */
  function starte(name, url, schonAufgeloest) {
    const eintrag = channels.find((c) => c.name === name);

    if (hls) { hls.destroy(); hls = null; }

    // Reihenfolge: erst hls.js, nativ nur als Rueckfall.
    //
    // Andersherum geht es schief, und zwar unauffaellig. Chrome antwortet auf
    // canPlayType("application/vnd.apple.mpegurl") mit "maybe" - ein wahrer
    // Wert, obwohl es HLS in Wirklichkeit nicht abspielen kann. Wer zuerst
    // danach fragt, setzt also video.src und bekommt networkState 3, einen
    // leeren Puffer und ein schwarzes Bild. Genau das war hier der Fall, und
    // es kostete mehrere Sender.
    //
    // Das alte Portal hatte die Reihenfolge richtig; beim Neubau habe ich die
    // Zweige vertauscht. Nativ ist nur fuer Safari gedacht, das HLS
    // tatsaechlich kann und wo hls.js nicht unterstuetzt wird.
    if (window.Hls && Hls.isSupported()) {
      // Kein lowLatencyMode: keiner der Sender liefert LL-HLS-Teile
      // (EXT-X-PART), es braechte also nichts. Puffergroesse beim Standard
      // belassen - Welt etwa arbeitet mit 11 Sekunden langen Segmenten, da
      // ist ein knapp gesetzter Puffer riskant.
      hls = new Hls({
        backBufferLength: 60,

        // Loecher im Puffer ueberspringen duerfen.
        //
        // Gemessen bei ZDF: der Abspielkopf stand auf 9776,0, der Puffer
        // begann erst bei 9778,0 - zwei Sekunden davor, also im Nichts. Das
        // Videoelement meldete "laeuft", zeigte aber schwarz und blieb
        // stumm, weil es zu dieser Stelle kein einziges Bild gab. Der
        // Standardwert von 0,1 Sekunden ist fuer solche Luecken zu knapp.
        maxBufferHole: 2,

        /* --- Abstand zur Live-Kante ------------------------------------
         *
         * Der wichtigste Wert fuer langsame Sender, und der Grund ist
         * gemessen. Bei RiC sah der Netzverkehr so aus:
         *
         *     Spurliste  200   131 ms
         *     Segment      0  6000 ms   abgebrochen
         *     Spurliste  200   164 ms
         *     Segment      0  6062 ms   abgebrochen
         *     Segment      0  7541 ms   abgebrochen
         *
         * Die Listen kamen tadellos an, die Segmente wurden von hls.js
         * selbst abgebrochen. Mit dem Standardwert 3 zielt es auf eine
         * Stelle drei Segmente hinter der Live-Kante. Braucht ein Segment
         * laenger zum Laden, als es lang ist, rueckt die Kante waehrend des
         * Ladens davon - das ladende Segment gilt als veraltet, wird
         * verworfen, es wird nach vorn gesprungen, und das Spiel beginnt
         * von vorn. In 26 Sekunden wurde so kein einziges Segment fertig.
         *
         * Mit acht Segmenten Abstand hat ein Ladevorgang Zeit, fertig zu
         * werden. Der Preis ist ein spaeteres Bild - bei sechs Sekunden
         * langen Segmenten knapp eine Minute hinter der Live-Kante. Fuer
         * ein Fernsehportal ist das ein guter Tausch: eine Minute Verzug
         * bemerkt niemand, staendiges Stocken schon.
         */
        liveSyncDurationCount: 8,

        // Aufholen, indem etwas schneller abgespielt wird, statt zu
        // springen. Fuenf Prozent hoert man nicht, ein Sprung sieht man.
        maxLiveSyncPlaybackRate: 1.05,

        // Ein Segment darf lange brauchen, bevor aufgegeben wird. Gemessen
        // hat eines 19,4 Sekunden gebraucht und war dann vollstaendig da.
        fragLoadingMaxRetry: 6,

        /* Geduld fuer die Abspielliste.
         *
         * Ein Antennensender braucht Zeit, bevor es etwas zu holen gibt:
         * der Tuner muss einrasten, dann sammelt ffmpeg zwei Sekunden
         * Bild. Gemessen 8,8 Sekunden bis zur ersten tragfaehigen Liste.
         * hls.js bricht nach seinen voreingestellten 10 Sekunden ab -
         * knapp daneben ist auch vorbei. Darum eine halbe Minute Geduld.
         */
        manifestLoadingTimeOut: 30000,
        levelLoadingTimeOut: 30000,
      });
      hls.loadSource(url);
      hls.attachMedia(video);

      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        startPlayback(name);
        Subtitles.forceOff();
        Bildgroesse.erwarte(name);
        meldeWiedergabe(name, true, "");

        /* Wurde gerade auf den Ruecklauf umgestiegen, steht hier der
         * Sprung an. Nicht sofort: video.seekable ist unmittelbar nach
         * dem Zerlegen der Playlist noch leer, ein Sprung ginge ins
         * Nichts. Darum wird kurz nachgefasst, und nach zwei Sekunden
         * aufgegeben - dann bleibt es eben bei der Live-Kante, und
         * sichtbar ist nur, dass der Druck nichts bewirkt hat.
         */
        if (sprungNachStart) {
          const weite = sprungNachStart;
          sprungNachStart = 0;
          let versuche = 0;
          const nachfassen = () => {
            if (springen(weite)) return;
            if (++versuche > 20) return;
            setTimeout(nachfassen, 100);
          };
          nachfassen();
        }
      });

      // Wiederholungen begrenzen.
      //
      // Vorher rief jeder schwere Netzwerkfehler wieder startLoad() auf -
      // unbegrenzt. Bei einem Sender, dessen Streams gar nicht mehr
      // existieren, drehte sich das ewig im Kreis und zeigte immer wieder
      // "neuer Versuch", ohne je aufzugeben. Genau so verhielt sich DW: die
      // Master-Playlist kam noch, alle Varianten dahinter waren 404.
      let versuche = 0;
      const MAX_VERSUCHE = 4;

      // ... aber das Budget fuellt sich wieder auf.
      //
      // Vorher zaehlte "versuche" nur hoch und nie herunter. Ein Sender,
      // der stundenlang lief und dann kurz kein Netz hatte, verbrauchte
      // damit sein Budget und gab endgueltig auf - obwohl die Leitung
      // laengst zurueck war. Genau das passiert, wenn die Box beim
      // Ziehen des LAN-Kabels aufs WLAN wechselt: rund zehn Sekunden
      // ohne Gegenstelle, gemessen am 22.10.2026.
      //
      // Haelt der Sender danach eine halbe Minute am Stueck durch, faengt
      // die Zaehlung von vorn an. Ein wirklich toter Sender liefert nie
      // ein Fragment, erreicht diese Marke also nie und behaelt seine
      // vier Versuche - der Fall, fuer den die Grenze gebaut wurde.
      const ERHOLUNG_MS = 30000;
      let gesundSeit = 0;

      hls.on(Hls.Events.FRAG_BUFFERED, () => {
        if (!gesundSeit) gesundSeit = Date.now();
        if (versuche && Date.now() - gesundSeit >= ERHOLUNG_MS) versuche = 0;
      });

      // Der Umweg ueber den Server wird je Einschaltvorgang genau einmal
      // versucht - er dauert, und zweimal warten hilft nicht.
      let umwegVersucht = schonAufgeloest;

      hls.on(Hls.Events.ERROR, (evt, data) => {
        if (!data.fatal) return;

        /* Die EIGENE Adresse der Box kann nicht "vom Netz" sein.
         *
         * WAS AM 16.12.2026 ZWEIMAL GEMESSEN WURDE
         *
         * Beim Serverneustart nimmt _aufraeumen() den Entflechter mit und
         * loescht seine Segmente. Die Portalseite ueberlebt und haelt ihre
         * alte Adresse .../entflochten/index.m3u8. Sie bekommt dann aber
         * KEINEN 404, sondern Netzwerkfehler - der Server ist ja ein paar
         * Sekunden lang gar nicht da. Gemessen:
         *
         *     + 8s   "Netzwerkfehler - Versuch 2 von 4"
         *     +16s   "Netzwerkfehler - Versuch 3 von 4"
         *     +24s   "Sender liefert kein Bild - im Prueflauf nachsehen"
         *            und so blieb es, bis jemand die Seite neu lud
         *
         * Mein erster Anlauf sass im 404-Zweig von warteAufPlatz() und war
         * damit unerreichbar: Der Entflechter-Weg startet mit
         * schonAufgeloest = true, also ist umwegVersucht von Anfang an
         * gesetzt und warteAufPlatz() wird nie gerufen.
         *
         * Hier sitzt es richtig, und die Begruendung ist schaerfer als eine
         * Fehlernummer: Eine Adresse, die auf dieser Maschine selbst erzeugt
         * wird, faellt nicht wegen des Netzes aus. Faellt sie aus, ist der
         * Erzeuger weg - und dieselbe tote Adresse vier Mal erneut
         * abzufragen hilft dagegen nie.
         *
         * Reicht das Budget nicht mehr, faellt es durch zur bisherigen
         * Behandlung. Die endet beim Original, also bei Kaemmen statt
         * Schwarz.
         */
        if (eigeneEntflechtung(url) && entflechterNeu < MAX_ENTFLECHTER_NEU) {
          entflechterNeuAnstossen(name);
          return;
        }

        // Scheitert schon die Master-Playlist, ist Wiederholen im Browser
        // meist zwecklos. Dann lieber den Server fragen.
        const anMasterGescheitert =
          data.details === Hls.ErrorDetails.MANIFEST_LOAD_ERROR ||
          data.details === Hls.ErrorDetails.MANIFEST_LOAD_TIMEOUT ||
          data.details === Hls.ErrorDetails.LEVEL_LOAD_ERROR;

        if (anMasterGescheitert && !umwegVersucht) {
          umwegVersucht = true;
          // Diese Instanz ist an einem schweren Fehler gescheitert; ihr noch
          // eine neue Quelle unterzuschieben ist heikel. Lieber wegwerfen und
          // in warteAufPlatz() sauber neu aufsetzen.
          if (hls) { hls.destroy(); hls = null; }
          // Den HTTP-Code mitgeben, falls hls.js ihn kennt: 404 und 403
          // brauchen verschiedene Antworten.
          warteAufPlatz(name, data.response && data.response.code, url);
          return;
        }

        if (data.type === Hls.ErrorTypes.NETWORK_ERROR ||
            data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          // Die Erholungsuhr faengt nach jedem Fehler von vorn an, sonst
          // wuerde ein Sender, der alle zehn Sekunden kurz aussetzt, sein
          // Budget trotzdem immer wieder auffuellen.
          gesundSeit = 0;
          versuche += 1;
          if (versuche > MAX_VERSUCHE) {
            overlay(name, "Sender liefert kein Bild – im Prüflauf nachsehen");
            toast(`${name} antwortet nicht mehr`);
            meldeWiedergabe(name, false, "liefert kein Bild");
            if (hls) { hls.destroy(); hls = null; }
            return;
          }
          if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
            overlay(name, `Netzwerkfehler – Versuch ${versuche} von ${MAX_VERSUCHE}`);
            hls.startLoad();
          } else {
            overlay(name, `Wiedergabefehler – Versuch ${versuche} von ${MAX_VERSUCHE}`);
            hls.recoverMediaError();
          }
          return;
        }

        overlay(name, "Sender nicht erreichbar");
        hls.destroy(); hls = null;
      });
    } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
      // Safari kann HLS wirklich - und dort gibt es hls.js nicht.
      video.src = url;
      startPlayback(name);
      Subtitles.forceOff();
      Bildgroesse.erwarte(name);
    } else {
      overlay(name, "Dieser Browser kann kein HLS abspielen");
    }

    Programm.zeigeLaufende();
    Link.send({ t: "playing", name: name });
  }

  /** Senderliste ein- oder ausblenden. Eine Stelle fuer Griff und Vollbild. */
  function setSidebar(sichtbar) {
    document.body.classList.toggle("collapsed", !sichtbar);
    store("pluggytv.collapsed", !sichtbar);
    // Sicherheitsnetz: Falls doch einmal etwas die Seite seitlich gerollt
    // hat, wird das hier zurueckgenommen. Siehe mittigZeigen() - dort
    // steht, warum das ueberhaupt passieren kann.
    document.body.scrollLeft = 0;
    document.documentElement.scrollLeft = 0;
    // Ist die Liste da, gehoert der Griff dazu - sonst gaebe es keinen Weg,
    // sie wieder zuzuklappen.
    if (sichtbar) setHandle(true);
  }

  /** Dritte Stufe: auch den Griff ausblenden. */
  function setHandle(sichtbar) {
    document.body.classList.toggle("nohandle", !sichtbar);
    store("pluggytv.nohandle", !sichtbar);
  }

  function markPlaying(name) {
    $$(".chan").forEach((el) => el.classList.toggle("playing", el.dataset.name === name));
  }

  // --- Steuerbefehle vom Handy ----------------------------------------------

  const actions = {
    playpause() {
      if (video.paused) startPlayback(current || "TV"); else video.pause();
      overlay(current || "TV", video.paused ? "Pause" : "Wiedergabe");
    },
    /* Zurueck und vor im Ruecklauf der Box.
     *
     * Die beiden stehen hier und nicht als Tastendruck am
     * Betriebssystem, weil sie das Videoelement dieser Seite bewegen.
     * Dass die Fernbedienung sie anbietet, erfaehrt sie von selbst:
     * koennen() meldet alle Namen aus diesem Objekt.
     */
    zurueck() { rueckwaerts(-SPRUNG_SEKUNDEN); },
    vorwaerts() { rueckwaerts(+SPRUNG_SEKUNDEN); },
    /* Zurueck an die Live-Kante - in einem Druck statt in Schritten.
     *
     * Gesprungen wird an die Kante DES LAUFENDEN STROMS, nicht zurueck
     * aufs Sendernetz. Das ist nicht nur billiger (kein Neuaufbau des
     * Abspielers), es ist bei der Box sogar naeher an der Gegenwart:
     * Sie schneidet in 2-Sekunden-Stuecke und liegt rund 16 s hinter
     * ihrer Kante, der unmittelbare Weg je nach Sender 12 bis 80 s
     * (gemessen 19.12.2026).
     *
     * Die erste Fassung fragte hier laeuftUeberBox() und meldete sonst
     * "Schon live". Das war schon einen Tag spaeter falsch: Seit der
     * Ruecklauf auch im eigenen Vorhalt eines Senders laeuft, kann man
     * weit hinten stehen, ohne dass die Box beteiligt ist - und dann
     * ist "Schon live" schlicht gelogen. Gefragt wird jetzt der
     * Abstand, nicht die Herkunft.
     */
    live() {
      if (!current) return;
      if (spielraumVor() <= 2) { overlay(current, "Schon live"); return; }
      const bereich = video.seekable;
      if (!bereich || bereich.length === 0) return;
      video.currentTime = bereich.end(bereich.length - 1);
      overlay(current, "Live");
    },
    mute() {
      automatischStumm = false;
      tonGewuenscht = video.muted;          // umgekehrt: war stumm -> ab jetzt Ton
      store("pluggytv.tonGewuenscht", tonGewuenscht);
      video.muted = !tonGewuenscht;
      overlay(current || "TV", video.muted ? "Ton aus" : "Ton an");
      lautstaerkeZeigen(Math.round(video.volume * 100), video.muted);
    },
    /* Den Ton neu aufsetzen, ohne den Sender zu verlassen.
     *
     * Der Anwender am 08.12.2026: "der ton klingt gerade wieder wie Orks
     * aus Herr der Ringe" - und kurz darauf: "ich kenne das schon. wuerde
     * ich den sender neu laden, waere alles wieder normal."
     *
     * An der LAUFENDEN Seite gemessen, waehrend es so klang:
     *
     *     playbackRate         1           kein Aufholen
     *     Medienuhr/Wanduhr    1,0000      ueber 51 s
     *     Tonbitrate           16426 B/s   konstant
     *     verworfene Bilder    3 von 19398
     *     Tonpuffer            52-84 ms, kein Unterlauf in 50 Messungen
     *     gemeldeter Codec     AAC-LC 48 kHz Stereo = was im Strom steht
     *
     * Drei Verdachtsmomente sind daran gescheitert: ein Formatwechsel an
     * der Werbegrenze (der Codec stimmt), das Aufholen zur Live-Kante
     * (maxLiveSyncPlaybackRate 1,05 - playbackRate stand aber auf 1), und
     * eine falsche Abtastrate im Tonweg (dann muesste der Puffer stetig
     * leerlaufen oder anwachsen; er bleibt flach).
     *
     * Alles Messbare ist also in Ordnung, und es klingt trotzdem falsch,
     * bis man neu laedt. Der Fehler sitzt damit in einem Zustand, den
     * keine dieser Zahlen zeigt - im Tonwerk des Browsers. Dort hilft nur
     * der vollstaendige Neuaufbau des Abspielers, und genau das tut ein
     * Senderwechsel.
     *
     * Dieser Knopf behebt die Ursache nicht. Er macht aus dem Handgriff
     * "weg vom Sender und wieder hin" einen einzigen Druck - und er haelt
     * den Sender, statt durch die Liste zu wandern.
     */
    tonneu() {
      const eintrag = channels.find((c) => c.name === current);
      if (!eintrag) { overlay(current || "TV", "Kein Sender"); return; }
      play(eintrag.name, eintrag.url);
      overlay(eintrag.name, "Ton neu aufgesetzt");
    },
    /* Den Fernseher abschalten - aber nicht die Box.
     *
     * Der Anwender am 09.12.2026: "besteht die moeglichkeit pluggyTV
     * ueber die fernbedienung abzuschalten so das die Smartphone
     * Fernbedienung allerdings trotzdem weiterhin funktioniert um
     * pluggyTV wieder einzuschalten?"
     *
     * Das geht, weil die Fernbedienung nicht am Bild haengt: das Telefon
     * spricht mit dem Server, und der laeuft weiter. Abgeschaltet wird
     * nur das Bildsignal - und die Wiedergabe, denn ein Strom, den
     * niemand sieht, kostet trotzdem Rechenzeit, Datenvolumen und beim
     * Anbieter einen Sitzungsplatz.
     *
     * Ausprobiert am 09.12.2026, 53 Sekunden ohne Signal: der Fernseher
     * zeigt "Kein Signal", zaehlt herunter und schaltet dann ganz ab.
     * Solange der Countdown laeuft, holt dieser Knopf das Bild sofort
     * zurueck. Danach nicht mehr - ein Geraet in Bereitschaft wacht
     * nicht auf, weil wieder ein Signal anliegt, und CEC hat diese Box
     * nicht. Dann braucht es einmal die Fernbedienung des Fernsehers.
     */
    async ruhe() {
      // Welche Richtung es wird, weiss die Seite selbst - und muss es
      // wissen: Der Server kappt das Signal, sobald die Anfrage bei ihm
      // ankommt. Wer erst fragt und dann das Bild anhaelt, haelt es an,
      // wenn der Schirm schon dunkel ist. Also beim Ausschalten erst
      // anhalten, das Logo kurz zeigen, dann fragen.
      const schaltetAus = !schlaeft;
      const vorher = current;
      if (schaltetAus) {
        weckLaufAbbrechen();
        bildAnhalten();
        overlay(current || "TV", "Aus");
        await new Promise((fertig) => setTimeout(fertig, ABSCHIED_LOGO_MS));
      }
      let daten;
      try {
        const antwort = await fetch("/api/ruhe", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: "{}",
        });
        daten = await antwort.json();
      } catch (err) {
        toast("Umschalten ging nicht");
        wiederAnspielen(schaltetAus, vorher);
        return;
      }
      if (!daten.ok) {
        toast(daten.error || "Umschalten ging nicht");
        wiederAnspielen(schaltetAus, vorher);
        return;
      }
      ruheAnwenden(Boolean(daten.on));
      overlay(current || "TV", daten.on ? "Aus" : "An");
    },
    // Vollbild heisst hier auch: Senderliste weg.
    //
    // Im alten Portal rief die Taste video.requestFullscreen() auf - das
    // Videoelement fuellte den Schirm und die Liste war dadurch verdeckt.
    // Mein erster Neubau nahm stattdessen die ganze Seite, wodurch die Liste
    // stehenblieb und das Bild nie die volle Breite bekam. Hier wird beides
    // zusammen geschaltet: Seite auf Vollbild UND Liste einklappen. Anders
    // als beim alten Weg bleiben so die Einblendungen sichtbar, die im
    // Vollbild des Videoelements verschwinden wuerden.
    fullscreen() {
      // Drei Stufen, nicht zwei:
      //   1. Liste sichtbar
      //   2. Liste weg, Griff bleibt      - Vollbild
      //   3. Griff auch weg               - das Bild ganz frei
      // und von dort zurueck auf 1.
      //
      // Entschieden wird anhand der Klassen, nicht anhand des
      // Vollbildzustands. Verweigert der Browser das Vollbild - was ohne
      // vorherige Beruehrung vorkommt -, wuerde die Taste sonst immer nur
      // einklappen und nie wieder auf.
      const listeDa = !document.body.classList.contains("collapsed");
      const griffWeg = document.body.classList.contains("nohandle");

      if (listeDa) {
        setSidebar(false);
        document.documentElement.requestFullscreen().catch(() => {});
      } else if (!griffWeg) {
        setHandle(false);
      } else {
        setSidebar(true);            // holt den Griff mit zurueck
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      }
    },

    // Nur die Liste, ohne Vollbild - fuer den Griff am Rand.
    sidebar() { setSidebar(document.body.classList.contains("collapsed")); },
    subtitles() { Subtitles.toggle(); },
    next() { step(+1); enter(); },
    prev() { step(-1); enter(); },

    // Zweistufig blaettern, so wie die Pfeiltasten am Geraet selbst: erst den
    // Auswahlbalken bewegen, dann mit OK umschalten. Bisher konnte die
    // Fernbedienung das gar nicht anfragen - sie schickte nur Tastendruecke
    // ans Betriebssystem, und die landeten im Fenster mit dem Fokus. Stand
    // das Portal nicht vorn, passierte nichts.
    //
    // Die Senderliste wird dabei eingeblendet, falls sie weg ist. Sonst
    // wandert der Balken unsichtbar weiter und OK schaltet auf einen Sender,
    // den man nie gesehen hat.
    /* Hoch, Runter und OK bedeuten zweierlei - je nachdem, was offen ist.
     *
     * Steht die Programmuebersicht, wandert der Rahmen darin; sonst wird
     * umgeschaltet wie bisher. Links und Rechts gibt es nur in der
     * Uebersicht, und die Portalseite meldet sie auch nur dann als
     * Faehigkeit - siehe koennen(). Sonst wuerde sie die Pfeiltasten
     * verschlucken, die im Kioskbetrieb ans Betriebssystem gehoeren, und
     * die Kacheln bei Joyn liessen sich nicht mehr bedienen.
     */
    up() {
      if (Dialoge.wandern(-1)) return;
      if (Uebersicht.offen) { Uebersicht.senkrecht(-1); return; }
      setSidebar(true); step(-1);
    },
    down() {
      if (Dialoge.wandern(+1)) return;
      if (Uebersicht.offen) { Uebersicht.senkrecht(+1); return; }
      setSidebar(true); step(+1);
    },
    left() {
      if (Dialoge.wandern(-1)) return;
      if (Uebersicht.offen) Uebersicht.seitwaerts(-1);
    },
    right() {
      if (Dialoge.wandern(+1)) return;
      if (Uebersicht.offen) Uebersicht.seitwaerts(+1);
    },
    ok() {
      if (Dialoge.bestaetigen()) return;
      if (Uebersicht.offen) { Uebersicht.bestaetigen(); return; }
      enter();
    },

    /** Programmuebersicht auf- und zuklappen - die Programmtaste. */
    guide() {
      if (Uebersicht.offen) Uebersicht.schliessen();
      else Uebersicht.oeffnen();
    },

    /** Was laeuft gerade? Holt die Einblendung zurueck, die von selbst geht. */
    info() { Programm.kurzZeigen(); },

    /** Verbindungsdaten ein- und ausblenden. */
    pairing() { Kopplung.umschalten(); },

    /** Aufnahmenliste auf- und zuklappen. */
    recordings() {
      if ($("#recs").classList.contains("open")) Aufnahmen.schliessen();
      else Aufnahmen.oeffnen();
    },

    /** Den laufenden Sender ab sofort mitschneiden. */
    record() {
      if (!current) { toast("Es l\u00e4uft kein Sender"); return; }
      Aufnahmen.aufnehmen(current, Programm.jetzt(current));
    },
    stop() {
      if (hls) { hls.destroy(); hls = null; }
      video.removeAttribute("src"); video.load();
      current = ""; markPlaying(""); $("#idle").style.display = "";
    },

    /* Anhalten, solange eine Fremd-App vorn liegt.
     *
     * Ohne das laeuft der Sender hinter Joyn weiter und man hoert zwei
     * Sendungen gleichzeitig - der Fernseher hat ja nur einen Lautsprecher.
     *
     * Angehalten, nicht beendet: der Stream soll nachher genau da
     * weitergehen, ohne dass die Seite neu laden oder der Sender neu
     * anlaufen muss. Gemerkt wird nur, ob wir es waren - wer selbst
     * pausiert hat, soll nicht durch das Zurueckkommen ueberrascht werden.
     */
    suspend() {
      vorAppGelaufen = !video.paused;
      if (vorAppGelaufen) {
        video.pause();
        overlay(current || "TV", "angehalten \u2013 App im Vordergrund");
      }
    },

    resume() {
      if (!vorAppGelaufen) return;
      vorAppGelaufen = false;
      startPlayback(current || "TV");
      overlay(current || "TV", "");
    },
  };

  // --- Auswahlbalken --------------------------------------------------------

  function step(delta) {
    if (!sichtbare.length) return;
    cursor = (cursor + delta + sichtbare.length) % sichtbare.length;
    renderCursor();
  }

  function enter() {
    const ziel = sichtbare[cursor];
    if (ziel) play(ziel.name, ziel.url);
  }

  function renderCursor() {
    $$(".chan").forEach((el) => el.classList.remove("cursor"));
    const ziel = sichtbare[cursor];
    if (!ziel) return;
    const el = $(`.chan[data-name="${CSS.escape(ziel.name)}"]`);
    if (el) {
      el.classList.add("cursor");
      mittigZeigen(el);
    }
  }

  /** Den naechsten Vorfahren finden, der tatsaechlich rollt. */
  function rollbarerVorfahr(el) {
    for (let v = el.parentElement; v && v !== document.body; v = v.parentElement) {
      const art = getComputedStyle(v).overflowY;
      if ((art === "auto" || art === "scroll") && v.scrollHeight > v.clientHeight) {
        return v;
      }
    }
    return null;
  }

  /** Einen Eintrag in seiner Liste mittig zeigen - ohne die Seite zu bewegen.
   *
   * Hier stand lange das kuerzere scrollIntoView(). Es hat aber einen
   * Nebeneffekt, der auf einem Fernseher teuer ist: ohne Angabe von
   * "inline" gilt die Vorgabe "nearest", und die rollt AUCH WAAGERECHT.
   *
   * Ist die Senderliste eingeklappt, liegt sie dank margin-right: -400px
   * rechts ausserhalb des Bildes. Der Browser holt den Eintrag dann
   * pflichtschuldig ins Bild - indem er die ganze Seite dorthin zieht.
   * Fuer den Zuschauer sieht das so aus, als schoebe sich die Senderliste
   * von selbst wieder herein, ohne dass er etwas getan haette.
   *
   * Gemessen auf der Box am 20.10.2026, waehrend der Fehler sichtbar war:
   *
   *     klassen   portal collapsed nohandle   (also richtig gesetzt)
   *     rand      -400px                      (also richtig angewandt)
   *     buehne    -384..1536                  (um 384 nach links gerueckt)
   *     scrollX   0/0/384                     (document.body.scrollLeft)
   *
   * overflow-x: hidden half nicht: das verhindert nur das Rollen von Hand,
   * nicht das durch ein Programm.
   *
   * Deshalb wird jetzt die Liste selbst gerollt statt den Browser zu
   * bitten, etwas ins Bild zu holen. Dabei kann sich die Seite gar nicht
   * mehr bewegen - unabhaengig davon, wo die Liste gerade steht.
   */
  function mittigZeigen(el) {
    const kasten = rollbarerVorfahr(el);
    if (!kasten) return;
    const eintrag = el.getBoundingClientRect();
    const rahmen = kasten.getBoundingClientRect();
    const ziel = kasten.scrollTop + (eintrag.top - rahmen.top)
                 - (kasten.clientHeight - eintrag.height) / 2;
    kasten.scrollTo({ top: Math.max(0, ziel), behavior: "smooth" });
  }

  // --- Senderliste ----------------------------------------------------------

  async function loadChannels() {
    try {
      const url = "/api/channels" + (showHidden ? "?all=1" : "");
      const antwort = await fetch(url, { credentials: "same-origin" });
      if (antwort.status === 401) { location.href = "/login"; return; }
      applyChannels(await antwort.json());
    } catch (err) {
      $("#channel-list").textContent = "Senderliste nicht ladbar.";
    }
  }

  //: Sollen nicht erreichbare Sender in der Liste stehen? Kommt vom
  //: Server, nicht von dieser Seite - der Schalter sitzt auf der
  //: Fernbedienung, und beide Ansichten sollen dasselbe zeigen.
  let toteZeigen = false;

  //: Entertain-Modus: laeuft JEDER Sender ueber die Box?
  //:
  //: Aus heisst, dass nur die verwobenen Sender den Boxweg nehmen und
  //: alle uebrigen unmittelbar vom Sendernetz spielen - so wie bisher.
  //: An heisst Ruecklauf ueberall. Der Schalter sitzt in den
  //: Einstellungen; der Stand kommt vom Server, weil er einen Neustart
  //: ueberdauert.
  let zeitversetzung = false;

  /* --- Der Ruecklauf, der nebenher entsteht (Weg B) -------------------------
   *
   * WARUM NICHT EINFACH ALLES UEBER DIE BOX
   *
   * Laeuft ein Sender ueber die Box, kostet jeder Senderwechsel die Zeit,
   * die ffmpeg zum Anlaufen braucht. Am Geraet gemessen, 19.12.2026:
   *
   *     SUPER RTL   2,35 s     Welt   5,57 s     BR Nord   6,30 s
   *
   * Das zahlt man dann auch beim blossen Durchzappen, also fuer einen
   * Ruecklauf, den man in diesem Moment gar nicht will. Weg B dreht es
   * um: Das Bild kommt sofort vom Sendernetz, die Box schreibt daneben
   * mit, und gewechselt wird erst, wenn jemand wirklich zurueckspult.
   *
   * WARUM NICHT NACH EIN PAAR SEKUNDEN VON SELBST UEBERGEBEN
   *
   * Das war der erste Entwurf, und die Messung hat ihn verworfen. Die
   * beiden Wege stehen NICHT an derselben Stelle im Programm:
   *
   *     Quelle      Segment   Liste    direkt hinter der Live-Kante
   *     Welt         10,0 s     3        30 s
   *     Okto         10,0 s    10        80 s
   *     DMAX          6,0 s     4        24 s
   *     Bibel TV      2,0 s     6        12 s
   *
   * hls.js zielt auf liveSyncDurationCount (8) Segmente hinter die
   * Kante, begrenzt durch die Laenge der Liste. Die Box dagegen schneidet
   * in 2-Sekunden-Stuecke und liegt damit rund 16 s hinter IHRER Kante.
   * Eine Uebergabe waere also meist ein Sprung nach VORN - bei Okto um
   * rund eine Minute. Nicht ein Stueck doppelt sehen, sondern eines
   * ueberspringen.
   *
   * Genau rechnen laesst sich das nicht. Dazu braeuchten beide Seiten
   * dieselbe Zeitachse, und die gibt es nicht: ffmpeg schreibt mit
   * "+program_date_time" seine EIGENE Uhr in die Playlist, nicht die der
   * Quelle. Gemessen am 19.12.2026 mit einem Einstieg eine Stunde vor
   * der Live-Kante von BR Nord - in der Playlist stand trotzdem "jetzt".
   *
   * Beim Zurueckspulen stoert ein Sprung dagegen niemanden: man will ja
   * springen. Darum wird genau dann uebergeben und sonst nie.
   */
  const SPRUNG_SEKUNDEN = 30;

  //: Wie oft die Portalseite dem Vorhalt sagt, dass sie ihn noch braucht.
  //:
  //: Muss unter LEERLAUF_SEKUNDEN (45) des Entflechters bleiben, sonst
  //: schaltet er mitten im Betrieb ab. Zwanzig Sekunden lassen einen
  //: ausgefallenen Abruf zu, ohne dass es knapp wird.
  const LEBENSZEICHEN_MS = 20000;

  //: Was die Box gerade nebenher mitschreibt. "ziel" ist die Adresse
  //: ihrer Playlist - sie steht schon bereit, bevor jemand sie braucht.
  let vorhalt = { name: "", ziel: "" };
  let lebenszeichenTimer = null;

  /** Spielt der Abspieler gerade von der Box statt vom Sendernetz? */
  function laeuftUeberBox() {
    return eigeneEntflechtung(video.currentSrc || "");
  }

  /* --- Wie weit der LAUFENDE Strom selbst zurueckreicht ---------------------
   *
   * Viele Sender halten ihre letzten Stunden in der eigenen Playlist vor,
   * und zwar weit mehr, als die Box je koennte. Am 19.12.2026 bei allen
   * 161 Netzquellen nachgezaehlt: 33 tragen fuenf Minuten oder mehr, 29
   * davon volle zwei Stunden (saemtliche ARD-Anstalten, ARTE, DW), und
   * RT DE sogar zwoelf. Die Box haelt fuenf Minuten.
   *
   * Dass daraus auch ein springbarer Bereich wird, ist gemessen und nicht
   * angenommen - in einem echten Chrome, mit denselben hls.js-Werten wie
   * das Portal:
   *
   *     ARD Das Erste   3600 Segmente / 7200 s   ->  seekable  7202 s
   *     BR Nord         3600 Segmente / 7200 s   ->  seekable  7202 s
   *     RT DE          10800 Segmente / 43200 s  ->  seekable 43204 s
   *
   * Darum fragt der Ruecklauf nicht mehr, OB die Box spielt, sondern wie
   * weit der laufende Strom reicht. Das ist dieselbe Frage fuer beide
   * Wege - und wo der Sender selbst genug mitbringt, wird die Box gar
   * nicht erst bemueht: kein ffmpeg, keine doppelte Bandbreite, und
   * zwei Stunden statt fuenf Minuten.
   */

  /** Wie viele Sekunden von der jetzigen Stelle aus zurueck moeglich sind. */
  function spielraumZurueck() {
    const b = video.seekable;
    if (!b || !b.length) return 0;
    return Math.max(0, video.currentTime - b.start(0));
  }

  /** Und wie viele nach vorn, bis zur Kante. */
  function spielraumVor() {
    const b = video.seekable;
    if (!b || !b.length) return 0;
    return Math.max(0, b.end(b.length - 1) - video.currentTime);
  }

  /** Dem Vorhalt sagen, dass er noch gebraucht wird.
   *
   * Der Entflechter schaltet ab, wenn LEERLAUF_SEKUNDEN lang niemand
   * seine Playlist geholt hat - und im Vorhalt holt sie wirklich
   * niemand, der Abspieler haengt ja am Sendernetz. Dieser Abruf ist
   * das Lebenszeichen. Er ist keine Finte: Er sagt genau das, was er
   * heisst, naemlich "diesen Ruecklauf brauche ich noch".
   *
   * Hoert die Portalseite auf (Browser zu, Ruhe, Senderwechsel), hoert
   * das Lebenszeichen auf und der Vorhalt endet nach 45 Sekunden von
   * selbst. Genau deshalb wurde die Leerlaufabschaltung nicht
   * ausgesetzt: sonst liefe ffmpeg stundenlang fuer niemanden.
   */
  function lebenszeichenStarten() {
    lebenszeichenStoppen();
    if (!vorhalt.ziel) return;
    lebenszeichenTimer = setInterval(() => {
      if (!vorhalt.ziel || vorhalt.name !== current) {
        lebenszeichenStoppen();
        return;
      }
      // Spielt der Abspieler inzwischen selbst von der Box, holt er die
      // Playlist ohnehin - dann waere dieser Abruf nur Verkehr.
      if (laeuftUeberBox()) return;
      fetch(vorhalt.ziel, { cache: "no-store", credentials: "same-origin" })
        .catch(() => { /* ein ausgefallener Abruf ist kein Grund zu handeln */ });
    }, LEBENSZEICHEN_MS);
  }

  function lebenszeichenStoppen() {
    if (lebenszeichenTimer) clearInterval(lebenszeichenTimer);
    lebenszeichenTimer = null;
  }

  /** Die Box bitten, diesen Sender nebenher mitzuschreiben.
   *
   * Laeuft im Hintergrund und haelt das Bild nicht auf: Geht es schief,
   * fehlt nur der Ruecklauf, und das Bild laeuft weiter. Darum wird hier
   * auch nichts gemeldet - ein Fehlerhinweis fuer eine Funktion, die der
   * Zuschauer gerade nicht abruft, waere nur Laerm.
   */
  async function vorhaltBestellen(name) {
    vorhalt = { name: "", ziel: "" };
    lebenszeichenStoppen();
    const meins = generation;
    try {
      const antwort = await fetch("/api/channels/entflechten", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, vorhalt: true }),
      });
      const daten = await antwort.json();
      if (meins !== generation) return;          // inzwischen weitergeschaltet
      if (daten.ok && daten.url) {
        vorhalt = { name, ziel: daten.url };
        lebenszeichenStarten();
      }
    } catch (err) { /* kein Ruecklauf, aber Bild - das genuegt */ }
  }

  //: Wohin nach dem naechsten MANIFEST_PARSED gesprungen werden soll,
  //: in Sekunden vor der Kante. 0 heisst: gar nicht springen.
  //:
  //: Ein eigener Zustand muss es sein, weil die Playlist beim Wechsel
  //: auf die Box erst geladen werden will - zum Zeitpunkt des
  //: Tastendrucks gibt es noch nichts, worin man springen koennte.
  let sprungNachStart = 0;

  /** Eine Zeitspanne als -1:30 schreiben. */
  function alsAbstand(sekunden) {
    const s = Math.max(0, Math.round(sekunden));
    return "−" + Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  /** Im laufenden Ruecklauf springen und zeigen, wo man gelandet ist.
   *
   * "sekunden" ist negativ fuer zurueck. Gezeigt wird der Abstand zur
   * Live-Kante, nicht die Schrittweite: Wer dreimal zurueck drueckt,
   * will wissen, wie weit er insgesamt ist - und am Anfang des Vorhalts
   * geht ein Druck eben nicht mehr die vollen 30 Sekunden.
   */
  function springen(sekunden) {
    const bereich = video.seekable;
    if (!bereich || bereich.length === 0) return false;
    const anfang = bereich.start(0);
    const ende = bereich.end(bereich.length - 1);
    const ziel = Math.min(ende, Math.max(anfang, video.currentTime + sekunden));
    video.currentTime = ziel;
    const abstand = ende - ziel;
    overlay(current || "TV", abstand < 2 ? "Live" : alsAbstand(abstand));
    return true;
  }

  /** Auf den Vorhalt der Box umsteigen und dort zurueckspringen.
   *
   * Hier wird das laufende Bild wirklich weggeworfen und neu aufgebaut.
   * Das dauert, und es ist der Moment, fuer den Weg B gebaut ist: Beim
   * blossen Zappen zahlt niemand dafuer, nur wer wirklich zurueck will.
   *
   * Dass die Box an einer anderen Stelle im Programm steht als das
   * Sendernetz, laesst sich nicht ausrechnen (siehe SPRUNG_SEKUNDEN).
   * Darum wird von der Kante der BOX gerechnet und das Ergebnis
   * angezeigt. Wer weiter zurueck will, drueckt noch einmal - genau so
   * bedient man auch eine gekaufte Box.
   */
  function uebernehmen(sekunden) {
    if (!vorhalt.ziel || vorhalt.name !== current) return false;
    const eintrag = channels.find((c) => c.name === current);
    if (!eintrag) return false;
    overlay(current, "Ruecklauf…");
    sprungNachStart = sekunden;
    // Aus dem Vorhalt wird die Abspielquelle: derselbe ffmpeg laeuft
    // weiter, nur der Vermerk wird nachgezogen. Das Ergebnis wird nicht
    // abgewartet - die Adresse steht laengst fest, und der Abspieler
    // soll nicht erst auf eine Antwort warten.
    fetch("/api/channels/entflechten", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: current, vorhalt: false }),
    }).catch(() => { /* der Vermerk ist nicht lebenswichtig */ });
    starte(current, vorhalt.ziel, true);
    return true;
  }

  /** Zurueck oder vor - von wo aus auch immer.
   *
   * Drei Faelle, und nur der mittlere kostet etwas:
   *   1. Laeuft schon ueber die Box: einfach springen.
   *   2. Laeuft am Sendernetz, Vorhalt steht bereit: uebernehmen.
   *   3. Kein Vorhalt: sagen, dass es nicht geht. Nicht stillschweigend
   *      nichts tun - ein Knopf, der mal wirkt und mal nicht, ohne dass
   *      jemand erfaehrt warum, ist schlimmer als keiner.
   */
  function rueckwaerts(sekunden) {
    if (!current) return;

    // Vorwaerts: geht genau so weit, wie vorher zurueckgegangen wurde.
    if (sekunden > 0) {
      if (spielraumVor() > 2) { springen(sekunden); return; }
      overlay(current, "Schon live");
      return;
    }

    /* Zurueck: zuerst den Spielraum nutzen, den der laufende Strom
     * mitbringt. Bei den ARD-Sendern sind das zwei Stunden, und die Box
     * wird dafuer nie gebraucht. Reicht er nicht fuer diesen Schritt,
     * kommt die Box dran - aber nur, wenn sie nicht ohnehin schon
     * spielt: dann gibt es nichts zu uebernehmen, und ein Neuaufbau
     * waere ein schwarzes Bild fuer nichts. */
    if (spielraumZurueck() >= Math.abs(sekunden)) {
      springen(sekunden);
      return;
    }
    if (!laeuftUeberBox() && uebernehmen(sekunden)) return;

    /* Weder der Strom noch die Box haben genug. Dann wenigstens so weit
     * springen, wie es geht - zwei Sekunden Rest sind keine Reise wert,
     * und ein Knopf, der sichtbar nichts tut, ist schlechter als einer,
     * der sagt warum. */
    if (spielraumZurueck() > 2) { springen(sekunden); return; }
    overlay(current, laeuftUeberBox() || zeitversetzung
      ? "Ruecklauf noch nicht bereit"
      : "Zeitversetzung ist aus");
  }

  function applyChannels(daten) {
    toteZeigen = Boolean(daten.tote);
    zeitversetzung = Boolean(daten.zeitversetzung);
    grouped = daten.groups || [];
    channels = [];
    grouped.forEach((g) => g.channels.forEach((c) => channels.push(c)));
    renderChannels();

    zahlen = {
      count: daten.count || 0, total: daten.total || 0,
      dead: daten.dead || 0, hidden: daten.hidden || 0,
    };
    renderSummary();
  }

  /** Zaehlwerk der Fusszeile. Wird auch einzeln nachgezogen, wenn die
   *  Wiedergabe einen Sender rehabilitiert - sonst stuende dort weiter
   *  "1 nicht erreichbar" fuer etwas, das gerade laeuft. */
  let zahlen = { count: 0, total: 0, dead: 0, hidden: 0 };

  /* Zustand der Programmdaten, wie ihn /api/epg meldet.
   *
   * Am 07.12.2026 waren die Programmdaten stundenlang veraltet - alle
   * gespeicherten Sendungen lagen in der Vergangenheit, und die Spalte
   * "laeuft jetzt" blieb einfach leer. Die Seite holte sich damals zwar
   * "state" mit, las es aber nie aus, also stand nirgends, woran es lag.
   * Ein leeres Feld ohne Begruendung sieht aus wie ein kaputtes Geraet. */
  let programmlage = null;

  function programmHinweis() {
    const s = programmlage;
    if (!s || s.covers_now) return "";
    const farbe = "color:#ffcc80";
    if (s.loading) {
      return ` · <span style="${farbe}">Programm wird geladen</span>`;
    }
    const minuten = Math.ceil((s.retry_in || 0) / 60);
    const was = s.covers_until ? "Programmdaten veraltet"
                               : "Programmdaten fehlen";
    return ` · <span style="${farbe}">${was}` +
           (minuten > 0 ? `, neuer Versuch in ${minuten} min` : ", wird geholt") +
           "</span>";
  }

  function renderSummary() {
    $("#summary").innerHTML =
      `${zahlen.count} Sender sichtbar, ${zahlen.total} insgesamt` +
      (zahlen.dead ? ` · <span style="color:#ff8a80">${zahlen.dead} nicht erreichbar</span>` : "") +
      (zahlen.hidden ? ` · ${zahlen.hidden} ausgeblendet` : "") +
      programmHinweis();
  }

  function renderChannels() {
    const filter = $("#filter").value.trim().toLowerCase();
    const liste = $("#channel-list");
    liste.innerHTML = "";
    sichtbare = [];

    grouped.forEach((gruppe) => {
      const treffer = gruppe.channels.filter(
        (c) => (!filter || c.name.toLowerCase().includes(filter))
               && (toteZeigen || c.status !== "dead"));
      if (!treffer.length) return;

      const zu = closedGroups.has(gruppe.name) && !filter;

      /* Jede Gruppe bekommt eine eigene Huelle, und das ist keine Kosmetik:
       * position:sticky klebt nur innerhalb des Elternelements. Solange alle
       * Ueberschriften als Geschwister direkt in der Liste lagen, blieb jede
       * einzelne am oberen Rand haengen, sobald man an ihr vorbeigerollt war.
       * Nach sechs Gruppen lagen sechs Ueberschriften uebereinander und der
       * Anfang der Liste war Matsch. In der eigenen Huelle klebt eine
       * Ueberschrift nur so lange, wie ihre Gruppe zu sehen ist, und wird
       * danach von der naechsten verdraengt. */
      const huelle = document.createElement("div");
      huelle.className = "gruppe";
      liste.appendChild(huelle);

      const kopf = document.createElement("button");
      kopf.className = "group" + (zu ? " closed" : "");
      kopf.innerHTML = `<span class="caret">▼</span><span>${gruppe.name}</span>` +
                       `<span class="count">${treffer.length}</span>`;
      kopf.addEventListener("click", () => {
        if (closedGroups.has(gruppe.name)) closedGroups.delete(gruppe.name);
        else closedGroups.add(gruppe.name);
        store("pluggytv.closedGroups", [...closedGroups]);
        renderChannels();
      });
      huelle.appendChild(kopf);

      if (zu) return;
      treffer.forEach((kanal) => {
        sichtbare.push(kanal);
        huelle.appendChild(channelRow(kanal));
      });
    });

    // Der Balken darf nicht ins Leere zeigen, wenn die Liste
    // schrumpft - etwa weil eine Gruppe zugeklappt wurde.
    if (cursor >= sichtbare.length) {
      cursor = sichtbare.length ? sichtbare.length - 1 : 0;
    }

    if (!liste.children.length) {
      liste.innerHTML = `<div class="hint" style="padding:20px">Kein Sender gefunden.</div>`;
    }
    markPlaying(current);
    renderCursor();
  }


  /* --- Programmzeitschrift --------------------------------------------------
   *
   * Ein Abruf fuer alle Sender, nicht einer je Sender: die Liste zeigt zu
   * jedem Eintrag, was gerade laeuft, und 144 Einzelabfragen waeren Unsinn.
   *
   * Sender ohne Programmdaten kommen im Ergebnis schlicht nicht vor. Das ist
   * der Normalfall fuer Buergerkanaele und Radio-Bildschirme - dort bleibt
   * die Zeile eben so, wie sie war. Nichts bricht, und ein spaeter
   * hinzugefuegter Sender ist beim naechsten Abruf dabei, ohne dass hier
   * etwas geaendert werden muss.
   */
  const Programm = {
    daten: {},          // Sendername -> { programmes: [...], quality }
    timer: null,
    blendTimer: null,

    /** Alle zwei Minuten neu: der Fortschrittsbalken soll wandern. */
    start() {
      this.laden();
      clearInterval(this.timer);
      this.timer = setInterval(() => this.laden(), 120000);
    },

    async laden() {
      try {
        const antwort = await fetch("/api/epg", { credentials: "same-origin" });
        const inhalt = await antwort.json();
        this.daten = inhalt.epg || {};
        programmlage = inhalt.state || null;
      } catch (err) { return; }   // Server weg - beim naechsten Mal
      renderChannels();
      renderSummary();            // der Hinweis in der Fusszeile
      this.zeigeLaufende(true);   // nur auffrischen, nicht aufpoppen
      Uebersicht.auffrischen();
    },

    fuer(name) { return this.daten[name] || null; },

    /** Die laufende Sendung eines Senders, oder null. */
    jetzt(name) {
      const eintrag = this.fuer(name);
      if (!eintrag) return null;
      return (eintrag.programmes || []).find((p) => p.running) || null;
    },

    danach(name) {
      const eintrag = this.fuer(name);
      if (!eintrag) return null;
      return (eintrag.programmes || []).find((p) => !p.running) || null;
    },

    /** Zusatzzeile fuer eine Zeile in der Senderliste. */
    zeileHtml(name) {
      const laeuft = this.jetzt(name);
      if (!laeuft) return "";
      const eintrag = this.fuer(name);
      const etwa = eintrag.quality === "hauptsender"
        ? `<span class="etwa" title="Programm des Hauptsenders - regionale Fenster weichen ab">ca.</span>` : "";
      const balken = laeuft.progress !== undefined
        ? `<span class="cbar"><i style="width:${Math.round(laeuft.progress * 100)}%"></i></span>` : "";
      return `<span class="cnow"><span class="zeit">${uhrzeit(laeuft.start)}</span>` +
             `${escape(laeuft.title || "")}${etwa}</span>${balken}`;
    },

    /** Einblendung ueber dem Bild fuer den laufenden Sender.
     *
     * Sie verschwindet nach ein paar Sekunden von selbst - so, wie es ein
     * Fernseher macht. Dauerhaft stehenzubleiben war der Fehler der ersten
     * Fassung: was staendig da ist, liest niemand mehr, es steht nur im Bild
     * herum.
     *
     * `nurAuffrischen` heisst: den Inhalt erneuern, falls sie gerade sichtbar
     * ist, aber nicht von selbst aufpoppen. Sonst kaeme sie alle zwei Minuten
     * mit den neuen Daten zurueck, ohne dass jemand etwas getan haette.
     */
    zeigeLaufende(nurAuffrischen) {
      const feld = $("#epgnow");
      if (nurAuffrischen && !feld.classList.contains("show")) return;

      const laeuft = current ? this.jetzt(current) : null;
      if (!laeuft) { this.verbergen(); feld.innerHTML = ""; return; }

      const folgt = this.danach(current);
      const anteil = Math.round((laeuft.progress || 0) * 100);
      feld.innerHTML =
        `<div class="titel">${escape(laeuft.title || "")}</div>` +
        `<div class="zeile">${uhrzeit(laeuft.start)}\u2013${uhrzeit(laeuft.stop)}` +
        `${laeuft.category ? " \u00b7 " + escape(laeuft.category) : ""}` +
        `${laeuft.minutes ? " \u00b7 " + laeuft.minutes + " Min." : ""}</div>` +
        `<div class="balken"><i style="width:${anteil}%"></i></div>` +
        (folgt ? `<div class="zeile">danach ${uhrzeit(folgt.start)} ` +
                 `${escape(folgt.title || "")}</div>` : "");
      feld.classList.add("show");

      // Den laufenden Ausblendzeitgeber NICHT anfassen, wenn nur
      // aufgefrischt wird.
      //
      // Bis zum 12.12.2026 stand das clearTimeout vor dieser Abfrage.
      // Fiel die Auffrischung der Programmdaten in die sechs Sekunden,
      // in denen die Einblendung gerade sichtbar war, loeschte sie den
      // Zeitgeber - und setzte keinen neuen. Die Einblendung blieb
      // dann stehen, bis etwas anderes sie wegnahm.
      //
      // Der Anwender hat es so beschrieben: "manchmal bleibt die
      // einblendung der zeitlinie unten und/oder die einblendung mit
      // der programminfo im bild stehen bis man den sender erneut mit
      // OK aufruft". Das "manchmal" kam daher, dass beides
      // zusammentreffen musste.
      if (!nurAuffrischen) {
        clearTimeout(this.blendTimer);
        this.blendTimer = setTimeout(() => this.verbergen(), EINBLENDUNG_MS);
      }
    },

    verbergen() {
      clearTimeout(this.blendTimer);
      $("#epgnow").classList.remove("show");
    },

    /** Von Hand hervorholen - der Info-Knopf eines Fernsehers. */
    kurzZeigen() { this.zeigeLaufende(false); },
  };


  /* --- Programmuebersicht --------------------------------------------------
   *
   * Die Seite, die ein Fernseher zeigt, wenn man die Programmtaste drueckt:
   * Sender untereinander, Zeit nach rechts, ein Strich fuer den Augenblick.
   *
   * Gezeichnet wird mit absoluten Positionen statt mit einer Tabelle. Eine
   * Sendung dauert 5 Minuten oder 3 Stunden; in gleich breiten Spalten waere
   * beides gleich gross, und man saehe nicht, was gerade laeuft und was den
   * Abend fuellt.
   */
  //: Zwei Zeilenumbrueche, wie sie ein Tooltip als Absatz liest.
  const UMBRUCH = String.fromCharCode(10, 10);

  const Uebersicht = {
    STUNDEN: 4,                 // wie weit nach vorn geschaut wird

    //: Massstab des Zeitstrahls.
    //:
    //: 340 statt der ersten 240: bei Nachrichtensendern wie Welt folgen
    //: Beitraege von fuenf Minuten aufeinander, und die waren als
    //: 20-Pixel-Streifen nicht mehr zu lesen. Jetzt sind es 28 Pixel je
    //: fuenf Minuten - immer noch schmal, aber der Titel passt an.
    PX_JE_STUNDE: 340,

    //: Ab dieser Breite passt nur noch der Titel, darunter gar nichts mehr.
    SCHMAL_PX: 96,
    WINZIG_PX: 42,

    //: Zwischen diesen Werten laesst sich der Massstab verstellen.
    STUFEN: [180, 240, 340, 480, 680, 960],
    daten: null,
    beginn: null,
    timer: null,

    /* --- Datums-Reiter -----------------------------------------------------
     *
     * Bis zum 19.12.2026 zeigte die Uebersicht vier Stunden ab jetzt, und
     * mehr gab es nicht - obwohl die Programmdaten seit jeher vier Tage weit
     * reichen. Was vorhanden war, blieb also unsichtbar.
     */

    //: Welcher Reiter steht vorn. 0 ist heute.
    tag: 0,

    //: Wie viele Reiter es gibt, heute mitgezaehlt. Die Zahl kommt vom
    //: Server - nur er weiss, wie weit die Daten UNSERER Sender reichen.
    //: Siehe anzahl_tage in epg.py. Der Wert "covers_until" aus dem
    //: Zustandsbericht taugt dafuer nicht - er zaehlt auch die 1020 Sender
    //: mit, die wir gar nicht fuehren.

    tage: 1,

    //: Laenge des gezeichneten Fensters in Stunden. Haengt vom Reiter ab und
    //: ist deshalb keine Konstante mehr.
    stunden: 4,

    //: Steht der Rahmen gerade in der Reiterleiste statt im Raster?
    imReiter: false,

    //: Und steht er in der Kopfzeile darueber - bei Massstab und
    //: Schliessen?
    //:
    //: Drei Ebenen uebereinander, und Hoch/Runter wechselt zwischen
    //: ihnen: Kopfzeile, Datums-Reiter, Raster. Waagerecht bewegt man
    //: sich innerhalb der Ebene.
    //:
    //: Am 22.12.2026 gemessen: Die beiden Massstabknoepfe trugen NUR
    //: einen Klick-Empfaenger. Weder eine Taste noch ein Pfeilweg
    //: fuehrte dorthin - wer vor dem Fernseher sitzt, kam an den
    //: Massstab nicht heran. "Schliessen" daneben lag immerhin auf
    //: Escape. Der Anwender hat es zur Bedingung gemacht: alle Menues
    //: und das EPG samt seiner Menues muessen mit den Pfeiltasten UND
    //: mit der Maus bedienbar sein.
    imKopf: false,

    /** Wann das gezeichnete Fenster anfaengt. */
    fensterAnfang() {
      const jetzt = new Date();
      const b = new Date(jetzt);
      if (this.tag <= 0) {
        // Wie seit jeher: zur vollen halben Stunde vor jetzt, damit die
        // Beschriftungen des Zeitstrahls auf runden Zeiten liegen.
        b.setMinutes(jetzt.getMinutes() < 30 ? 0 : 30, 0, 0);
        return b;
      }
      // setDate vor setHours: so bleibt es der richtige Kalendertag, auch
      // ueber eine Zeitumstellung hinweg.
      b.setDate(b.getDate() + this.tag);
      b.setHours(0, 0, 0, 0);
      return b;
    },

    /** Wie viele Stunden gezeichnet werden.
     *
     * Heute reicht das Fenster bis Mitternacht statt nur vier Stunden weit.
     * Anfang und Blickpunkt bleiben, wo sie waren - es laesst sich nur
     * weiter nach rechts rollen. Haette "heute" allein vier Stunden und
     * "morgen" einen ganzen Tag, liest sich der Unterschied wie ein Fehler.
     *
     * Die vier Stunden bleiben als Untergrenze: um 23:00 waere "bis
     * Mitternacht" eine einzige Stunde, also weniger als bisher.
     */
    fensterStunden() {
      if (this.tag > 0) return 24;
      const anfang = this.fensterAnfang();
      const mitternacht = new Date(anfang);
      mitternacht.setHours(24, 0, 0, 0);
      const rest = (mitternacht.getTime() - anfang.getTime()) / 3600000;
      return Math.max(this.STUNDEN, Math.min(26, rest));
    },

    /** Wohin der Blick beim Oeffnen eines Reiters faellt.
     *
     * Heute: auf den Augenblick. An einem kuenftigen Tag gibt es keinen
     * Augenblick, und 00:00 waere das Nachtprogramm - wer "Morgen" antippt,
     * sucht den Abend. Deshalb 20:00.
     */
    blickZeit() {
      if (this.tag <= 0) return new Date();
      const b = this.fensterAnfang();
      b.setHours(20, 0, 0, 0);
      return b;
    },

    /** Was auf einem Reiter steht: gross die Benennung, klein das Datum. */
    reiterName(n) {
      const d = new Date();
      d.setDate(d.getDate() + n);
      d.setHours(0, 0, 0, 0);
      const gross = n === 0 ? "Heute"
        : n === 1 ? "Morgen"
        : n === 2 ? "\u00dcbermorgen"
        : d.toLocaleDateString("de-DE", { weekday: "long" });
      return { gross, klein: d.toLocaleDateString("de-DE",
                 { day: "2-digit", month: "2-digit" }) };
    },

    reiterZeichnen() {
      const leiste = $("#guide-tage");
      leiste.innerHTML = "";
      // Ein einzelner Reiter ist kein Reiter. Gibt es fuer morgen keine
      // Daten, bliebe "Heute" als Knopf stehen, der nichts tut.
      if (this.tage <= 1) { leiste.style.display = "none"; return; }
      leiste.style.display = "";
      for (let n = 0; n < this.tage; n++) {
        const { gross, klein } = this.reiterName(n);
        const knopf = document.createElement("button");
        knopf.type = "button";
        knopf.className = "tag" + (n === this.tag ? " aktiv" : "");
        knopf.setAttribute("role", "tab");
        knopf.setAttribute("aria-selected", n === this.tag ? "true" : "false");
        knopf.innerHTML = `${escape(gross)}<small>${escape(klein)}</small>`;
        knopf.addEventListener("click", () => this.tagWaehlen(n));
        leiste.appendChild(knopf);
      }
    },

    async tagWaehlen(n) {
      const neu = Math.max(0, Math.min(this.tage - 1, n));
      if (neu === this.tag) return;
      this.tag = neu;
      // Der Blick faengt auf jedem Reiter von vorn an - sonst stuende man
      // morgen an der Stelle, an der man heute aufgehoert hat zu rollen.
      $("#guide-liste").scrollLeft = 0;
      this.reiterZeichnen();
      await this.laden();
      this.zeichnen();
      this.startpunkt();
      if (this.imKopf) this.kopfRahmen();
      else if (this.imReiter) this.reiterRahmen();
    },

    /** Den Rahmen auf den gewaehlten Reiter setzen - fuer die Fernbedienung. */
    reiterRahmen() {
      const aktiv = $("#guide-tage").querySelector(".tag.aktiv");
      if (aktiv) aktiv.focus();
    },


    get offen() { return $("#guide").classList.contains("open"); },

    /* --- Wandern mit den Pfeiltasten ---------------------------------------
     *
     * Die Uebersicht ist ein Raster, kein Menue: waagerecht die Zeit,
     * senkrecht die Sender. Entsprechend wandert der Rahmen.
     */

    //: Ausgewaehlter Block - Zeile ist der Sender, Spalte die Sendung.
    zeile: 0,
    spalte: 0,

    zeilen() { return [...$("#guide-liste").querySelectorAll(".grow")]; },

    bloecke(i) {
      const z = this.zeilen()[i];
      return z ? [...z.querySelectorAll(".gitem")] : [];
    },

    gewaehlt() { return this.bloecke(this.zeile)[this.spalte] || null; },

    /** Rahmen setzen und in den Blick holen. */
    markieren(mitBlick = true) {
      $("#guide-liste").querySelectorAll(".gitem.gewaehlt")
        .forEach((e) => e.classList.remove("gewaehlt"));

      // Steht der Rahmen in der Reiterleiste, bleibt das Raster ohne.
      // Sonst leuchteten zwei Stellen zugleich - beim Neuzeichnen alle zwei
      // Minuten kaeme der Rasterrahmen von selbst zurueck -, und aus drei
      // Metern ist dann nicht mehr zu erkennen, worauf OK wirkt. Fuer
      // die Kopfzeile darueber gilt dasselbe.
      if (this.imReiter || this.imKopf) return;


      // Nach einem Neuzeichnen kann die alte Stelle fortgefallen sein.
      const zeilen = this.zeilen();
      if (!zeilen.length) return;
      this.zeile = Math.max(0, Math.min(zeilen.length - 1, this.zeile));
      const bloecke = this.bloecke(this.zeile);
      if (!bloecke.length) return;
      this.spalte = Math.max(0, Math.min(bloecke.length - 1, this.spalte));

      const block = bloecke[this.spalte];
      block.classList.add("gewaehlt");
      if (mitBlick) this.inDenBlick(block);
    },

    /** Den gewaehlten Block in den Blick holen.
     *
     * NICHT mit scrollIntoView. Die Namensspalte klebt mit
     * "position: sticky; left: 0" am linken Rand und liegt mit z-index 1
     * UEBER der Zeitspur - 170 Pixel breit, mit deckendem Hintergrund.
     * scrollIntoView weiss davon nichts: es schiebt den Block bis an den
     * Rand des Behaelters und haelt ihn dort fuer sichtbar. Sichtbar ist an
     * dieser Stelle aber die Senderliste.
     *
     * Der Anwender hat es am 19.12.2026 so beschrieben: "wenn ich dann
     * wieder zurueck nach links gehe wandert der EPG nicht vollstaendig
     * zurueck an den Anfang sondern springt dierekt auf die Senderliste auf
     * der linkenseite sobald der sichtbare rand zu sehen ist". Nach rechts
     * fiel es nicht auf - dort klebt nichts, und deshalb war es
     * asymmetrisch.
     *
     * Der Fehler steckte immer schon darin. Sichtbar wurde er erst, als das
     * Fenster von vier Stunden auf einen ganzen Tag wuchs: vorher war kaum
     * etwas zu rollen.
     *
     * Die Breite wird am Element gemessen, nicht aus --namensbreite
     * gelesen. Die Variable hat bei schmalen Schirmen einen anderen Wert
     * (108 statt 170), und ein zweiter Ort, an dem diese Zahl steht, geht
     * beim naechsten Mal auseinander.
     */
    inDenBlick(block) {
      const liste = $("#guide-liste");
      const zeile = block.closest(".grow");
      const spur = block.offsetParent;            // die .gspur dieser Zeile
      if (!liste || !zeile || !spur) return;

      const name = zeile.querySelector(".gname");
      const verdeckt = name ? name.offsetWidth : 0;
      const luft = 16;

      // Waagerecht. offsetLeft des Blocks zaehlt ab der Spur, die Spur
      // beginnt im Behaelter erst hinter der Namensspalte.
      const links = spur.offsetLeft + block.offsetLeft;
      const rechts = links + block.offsetWidth;
      const fenster = liste.clientWidth;
      const weitest = Math.max(0, liste.scrollWidth - fenster);

      if (links < liste.scrollLeft + verdeckt) {
        liste.scrollLeft = Math.max(0, Math.min(weitest,
          links - verdeckt - luft));
      } else if (rechts > liste.scrollLeft + fenster) {
        liste.scrollLeft = Math.max(0, Math.min(weitest,
          rechts - fenster + luft));
      }

      // Senkrecht bleibt es beim Naechstliegenden - oben klebt nichts.
      const oben = zeile.offsetTop;
      const unten = oben + zeile.offsetHeight;
      if (oben < liste.scrollTop) {
        liste.scrollTop = oben;
      } else if (unten > liste.scrollTop + liste.clientHeight) {
        liste.scrollTop = unten - liste.clientHeight;
      }
    },


    /** Den Rahmen in die Reiterleiste holen. */
    reiterBetreten() {
      this.imReiter = true;
      this.imKopf = false;
      $("#guide-liste").querySelectorAll(".gitem.gewaehlt")
        .forEach((e) => e.classList.remove("gewaehlt"));
      this.reiterRahmen();
    },

    /** Und wieder zurueck ins Raster. */
    reiterVerlassen() {
      this.imReiter = false;
      const aktiv = $("#guide-tage").querySelector(".tag.aktiv");
      if (aktiv) aktiv.blur();
      this.markieren();
    },

    /* --- Die Kopfzeile: Massstab und Schliessen -----------------------------
     *
     * Was dort steht, kommt aus dem HTML und nicht aus einer Liste hier -
     * sonst wandert der Rahmen eines Tages auf einen Knopf, den jemand
     * entfernt hat. Unsichtbares faellt heraus: "Schliessen" ist immer
     * da, die beiden Massstabknoepfe nur, solange es etwas zu zoomen
     * gibt.
     */

    kopfKnoepfe() {
      return [...$("#guide-kopf").querySelectorAll("button")]
        .filter((e) => !e.disabled && e.offsetParent !== null);
    },

    /** Den Rahmen in die Kopfzeile holen. */
    kopfBetreten() {
      const knoepfe = this.kopfKnoepfe();
      if (!knoepfe.length) return;
      this.imKopf = true;
      this.imReiter = false;
      // Beide Ebenen darunter geben ihren Rahmen ab - sonst leuchten
      // zwei Stellen, und aus drei Metern raet man, worauf OK wirkt.
      $("#guide-liste").querySelectorAll(".gitem.gewaehlt")
        .forEach((e) => e.classList.remove("gewaehlt"));
      const reiter = $("#guide-tage").querySelector(".tag.aktiv");
      if (reiter) reiter.blur();
      // Beim Hochkommen auf dem ERSTEN Knopf landen, nicht auf dem
      // zuletzt beruehrten: Von unten kommt man wegen des Massstabs,
      // und der steht links.
      this.kopfSpalte = 0;
      this.kopfRahmen();
    },

    /** Zurueck nach unten - in die Reiter, wo es welche gibt. */
    kopfVerlassen() {
      this.imKopf = false;
      const ziel = document.activeElement;
      if (ziel && $("#guide-kopf").contains(ziel)) ziel.blur();
      if (this.tage > 1) this.reiterBetreten();
      else this.markieren();
    },

    kopfRahmen() {
      const knoepfe = this.kopfKnoepfe();
      if (!knoepfe.length) return;
      this.kopfSpalte =
        Math.max(0, Math.min(knoepfe.length - 1, this.kopfSpalte || 0));
      knoepfe[this.kopfSpalte].focus();
    },

    /** Waagerecht, also in der Zeit. */
    seitwaerts(schritt) {
      // In der Kopfzeile wandert der Rahmen zwischen den Knoepfen. Anders
      // als bei den Reitern loest er dabei NICHTS aus: Ein Tag ist eine
      // Ansicht, die man im Vorbeigehen wechseln kann, der Massstab eine
      // Entscheidung - dort gehoert OK dazwischen.
      if (this.imKopf) {
        const knoepfe = this.kopfKnoepfe();
        if (!knoepfe.length) return;
        this.kopfSpalte = Math.max(
          0, Math.min(knoepfe.length - 1, (this.kopfSpalte || 0) + schritt));
        this.kopfRahmen();
        return;
      }
      // In der Reiterleiste blaettert Links/Rechts den Tag, nicht die Zeit.
      if (this.imReiter) { this.tagWaehlen(this.tag + schritt); return; }
      const bloecke = this.bloecke(this.zeile);

      if (!bloecke.length) return;
      this.spalte = Math.max(0, Math.min(bloecke.length - 1, this.spalte + schritt));
      this.markieren();
    },

    /** Senkrecht - und dabei die Uhrzeit halten.
     *
     * Nicht einfach dieselbe Spalte in der naechsten Zeile: wo ein Spielfilm
     * einen Block hat, hat ein Nachrichtensender dreissig. Man landete sonst
     * beim Wechsel von Welt auf ARD irgendwo am fruehen Vormittag. Gesucht
     * wird deshalb der Block, der an derselben Stelle des Zeitstrahls liegt.
     */
    senkrecht(schritt) {
      // Hoch aus der obersten Zeile fuehrt in die Reiterleiste, Runter
      // wieder ins Raster. Hoch tat dort bisher gar nichts - die Leiste
      // waere sonst nur mit dem Finger erreichbar, und am Geraet an der
      // Wand sitzt man drei Meter weit weg mit der Fernbedienung.
      if (this.imKopf) {
        if (schritt > 0) this.kopfVerlassen();
        return;                       // weiter hoch geht es nicht
      }
      if (this.imReiter) {
        if (schritt > 0) this.reiterVerlassen();
        else this.kopfBetreten();     // hoch in die Kopfzeile
        return;
      }
      const zeilen = this.zeilen();
      if (!zeilen.length) return;
      if (schritt < 0 && this.zeile === 0) {
        // Gibt es nur einen Tag, fehlt die Reiterleiste - dann fuehrt
        // Hoch aus der obersten Zeile gleich in die Kopfzeile. Sonst
        // waere der Massstab bei einem einzigen Tag wieder unerreichbar.
        if (this.tage > 1) this.reiterBetreten();
        else this.kopfBetreten();
        return;
      }
      const bisher = this.gewaehlt();

      const mitte = bisher ? bisher.offsetLeft + bisher.offsetWidth / 2 : 0;

      const neu = Math.max(0, Math.min(zeilen.length - 1, this.zeile + schritt));
      if (neu === this.zeile) return;
      this.zeile = neu;

      const bloecke = this.bloecke(neu);
      let naechster = 0;
      let beste = Infinity;
      bloecke.forEach((b, i) => {
        const abstand = Math.abs(b.offsetLeft + b.offsetWidth / 2 - mitte);
        if (abstand < beste) { beste = abstand; naechster = i; }
      });
      this.spalte = naechster;
      this.markieren();
    },

    /** OK nimmt denselben Weg wie ein Fingertipp - ein Weg, ein Verhalten. */
    bestaetigen() {
      // In der Kopfzeile loest OK den Knopf aus, auf dem der Rahmen steht.
      // Der Massstab bleibt danach erreichbar - zwei Stufen hintereinander
      // sind der Normalfall, und wer nach jedem Druck zurueckfiele, muesste
      // sich den Weg jedesmal neu hochsuchen. "Schliessen" nimmt das
      // Fenster ohnehin weg.
      if (this.imKopf) {
        const knoepfe = this.kopfKnoepfe();
        const knopf = knoepfe[this.kopfSpalte || 0];
        if (knopf) knopf.click();
        // Nach dem Zoomen wird neu gezeichnet; der Rahmen muss zurueck.
        if (this.imKopf) this.kopfRahmen();
        return;
      }
      // In der Reiterleiste ist der Tag schon beim Hinwandern gewechselt.
      // OK fuehrt dort also zurueck ins Raster, statt nichts zu tun.
      if (this.imReiter) { this.reiterVerlassen(); return; }
      const block = this.gewaehlt();
      if (block) block.click();
    },


    /** Wo der Rahmen beim Oeffnen steht: beim laufenden Sender, auf der
     *  laufenden Sendung. Das ist die Stelle, von der aus man denkt. */
    startpunkt() {
      const zeilen = this.zeilen();
      const laufend = zeilen.findIndex((z) => z.classList.contains("playing"));
      this.zeile = laufend >= 0 ? laufend : 0;
      const bloecke = this.bloecke(this.zeile);

      const jetzt = bloecke.findIndex((b) => b.classList.contains("jetzt"));
      if (jetzt >= 0) {
        this.spalte = jetzt;
      } else if (bloecke.length && this.beginn) {
        // An einem kuenftigen Tag laeuft nichts, es gibt also keinen Block
        // mit der Klasse "jetzt". Der erste waere das Nachtprogramm um
        // 00:00 - gesucht wird der, der zur Blickzeit dasteht.
        const ziel = (this.blickZeit().getTime() - this.beginn.getTime())
                     / 3600000 * this.PX_JE_STUNDE;
        let beste = Infinity;
        this.spalte = 0;
        bloecke.forEach((b, i) => {
          const abstand = Math.abs(b.offsetLeft - ziel);
          if (abstand < beste) { beste = abstand; this.spalte = i; }
        });
      } else {
        this.spalte = 0;
      }
      this.markieren();
    },


    /** Massstab aendern. Die Wahl bleibt erhalten - wer einmal breiter
     *  eingestellt hat, will das beim naechsten Mal auch. */
    massstab(richtung) {
      const i = this.STUFEN.indexOf(this.PX_JE_STUNDE);
      const neu = this.STUFEN[Math.min(this.STUFEN.length - 1,
                                       Math.max(0, (i < 0 ? 2 : i) + richtung))];
      if (neu === this.PX_JE_STUNDE) return;
      this.PX_JE_STUNDE = neu;
      store("pluggytv.guideZoom", neu);
      this.zeichnen();
    },

    async oeffnen() {
      const gemerkt = load("pluggytv.guideZoom", 0);
      if (this.STUFEN.includes(gemerkt)) this.PX_JE_STUNDE = gemerkt;
      // Jedes Oeffnen faengt bei heute an. Wer gestern Abend auf
      // "Uebermorgen" stand, will heute nicht dort weitermachen - und
      // "Uebermorgen" waere inzwischen ein anderer Tag.
      this.tag = 0;
      this.imReiter = false;
      this.imKopf = false;
      this.kopfSpalte = 0;
      $("#guide").classList.add("open");
      $("#guide-liste").innerHTML =
        '<div id="guide-leer">Programm wird geladen\u2026</div>';
      await this.laden();
      this.reiterZeichnen();
      this.zeichnen();
      this.startpunkt();

      Link.faehigkeitenMelden();     // ab jetzt gehoeren Links und Rechts hierher
      clearInterval(this.timer);
      this.timer = setInterval(() => this.jetztLinie(), 30000);
    },

    schliessen() {
      $("#guide").classList.remove("open");
      Link.faehigkeitenMelden();     // Pfeiltasten zurueck ans Betriebssystem
      clearInterval(this.timer);
      this.timer = null;
    },

    async laden() {
      let adresse = `/api/epg?hours=${this.fensterStunden().toFixed(2)}`;
      // Nur fuer kuenftige Tage: ohne "from" faengt das Fenster beim Server
      // jetzt an, und genau das soll der heutige Reiter.
      if (this.tag > 0) {
        adresse += "&from="
          + encodeURIComponent(isoMitVersatz(this.fensterAnfang()));
      }
      try {
        const antwort = await fetch(adresse, { credentials: "same-origin" });
        const inhalt = await antwort.json();
        this.daten = inhalt.epg || {};
        const tage = Number(inhalt.days) || 1;
        if (tage !== this.tage) {
          this.tage = tage;
          // Reichen die Daten ploetzlich weniger weit - der Anbieter
          // liefert eine kuerzere Datei -, darf der gewaehlte Reiter nicht
          // ins Leere zeigen.
          if (this.tag >= tage) this.tag = Math.max(0, tage - 1);
          this.reiterZeichnen();
        }
      } catch (err) { this.daten = {}; }
    },


    /** Nach einem Datenabruf im Hintergrund: nur neu zeichnen, wenn offen. */
    auffrischen() { if (this.offen) this.laden().then(() => this.zeichnen()); },

    zeichnen() {
      const liste = $("#guide-liste");
      // Die Ansicht darf beim Neuzeichnen nicht wegspringen. Die Uebersicht
      // wird jetzt oefter neu gebaut - bei neuen Programmdaten und immer
      // dann, wenn sich ein Aufnahmeauftrag aendert -, und wer weit nach
      // rechts geblaettert hat, will dort bleiben.
      const rollX = liste.scrollLeft;
      const rollY = liste.scrollTop;
      const namen = channels.filter((c) => this.daten && this.daten[c.name]);
      if (!namen.length) {
        liste.innerHTML = '<div id="guide-leer">Keine Programmdaten vorhanden.</div>';
        $("#guide-zeiten").innerHTML = "";
        return;
      }

      // Wo das Fenster anfaengt und wie weit es reicht, haengt am Reiter:
      // heute zur vollen halben Stunde vor jetzt, sonst um Mitternacht des
      // gewaehlten Tages.
      this.beginn = this.fensterAnfang();
      this.stunden = this.fensterStunden();

      const breite = this.stunden * this.PX_JE_STUNDE;
      const bis = new Date(this.beginn.getTime() + this.stunden * 3600000);

      // An einem kuenftigen Tag stand hier "00:00 bis 00:00".
      //
      // Richtig gerechnet - das Fenster reicht von Mitternacht bis
      // Mitternacht -, aber beide Enden sehen gleich aus, und das liest sich
      // wie ein Fehler oder wie eine leere Anzeige. Am Geraet am 19.12.2026
      // so dagestanden: "Morgen - 96 Sender - 00:00 bis 00:00".
      //
      // Eine Spanne hilft dort ohnehin nicht weiter: der Reiter heisst schon
      // "Morgen", und wie weit der Tag reicht, weiss jeder. Was fehlt, ist
      // das Datum - "Morgen" allein sagt nicht, ob das der 20. ist.
      const reiter = this.reiterName(this.tag);
      this.kopfText = this.tag > 0
        ? `${reiter.gross}, ${reiter.klein} \u00b7 ${namen.length} Sender `
          + `\u00b7 ganzer Tag`
        : `${namen.length} Sender \u00b7 ${uhrzeit(this.beginn)} bis `
          + `${uhrzeit(bis)}`;
      $("#guide-info").textContent = this.kopfText;


      const zeiten = $("#guide-zeiten");
      zeiten.innerHTML = "";
      const marken = Math.round(this.stunden * 2);
      for (let i = 0; i <= marken; i++) {

        const wann = new Date(this.beginn.getTime() + i * 1800000);
        const marke = document.createElement("span");
        marke.style.left = (i * this.PX_JE_STUNDE / 2) + "px";
        marke.textContent = uhrzeit(wann);
        zeiten.appendChild(marke);
      }

      liste.innerHTML = "";
      namen.forEach((kanal) => {
        const eintrag = this.daten[kanal.name];
        const zeile = document.createElement("div");
        zeile.className = "grow" + (kanal.name === current ? " playing" : "");

        const name = document.createElement("div");
        name.className = "gname";
        name.innerHTML = `${escape(kanal.name)}` +
          (eintrag.quality === "hauptsender"
            ? "<small>Programm des Hauptsenders</small>" : "");
        name.addEventListener("click", () => {
          this.schliessen();
          play(kanal.name, kanal.url);
        });
        zeile.appendChild(name);

        const spur = document.createElement("div");
        spur.className = "gspur";
        spur.style.width = breite + "px";
        (eintrag.programmes || []).forEach((sendung) => {
          const knopf = this.block(kanal, sendung, breite);
          if (knopf) spur.appendChild(knopf);
        });
        zeile.appendChild(spur);
        liste.appendChild(zeile);
      });

      // Wie viele Bloecke sind zu kurz fuer eine Beschriftung? Das ist der
      // Hinweis darauf, dass der Massstab verstellbar ist - sonst sucht man
      // den Fehler bei den Daten.
      const stumm = liste.querySelectorAll(".gitem.winzig").length;
      $("#guide-info").textContent = this.kopfText +
        (stumm ? ` \u00b7 ${stumm} zu kurz zum Beschriften \u2013 mit + breiter` : "");

      liste.scrollLeft = rollX;
      liste.scrollTop = rollY;

      // Ohne Blicksprung: ein Neuzeichnen im Hintergrund - neue
      // Programmdaten, anderer Massstab - soll die Ansicht nicht verruecken.
      this.markieren(false);
      this.jetztLinie();
    },

    block(kanal, sendung, breite) {
      const von = new Date(sendung.start).getTime();
      const bis = new Date(sendung.stop).getTime();
      const null_ = this.beginn.getTime();
      const links = ((von - null_) / 3600000) * this.PX_JE_STUNDE;
      const weit = ((bis - von) / 3600000) * this.PX_JE_STUNDE;
      if (links + weit <= 0 || links >= breite) return null;

      const sichtbar = Math.max(14, Math.min(weit + Math.min(0, links),
                                             breite - Math.max(0, links)));
      const knopf = document.createElement("button");
      knopf.className = "gitem" + (sendung.running ? " jetzt" : "")
        + (sichtbar < this.WINZIG_PX ? " winzig"
           : sichtbar < this.SCHMAL_PX ? " schmal" : "");
      knopf.style.left = Math.max(0, links) + "px";
      knopf.style.width = sichtbar + "px";
      knopf.innerHTML = `<b>${escape(sendung.title || "")}</b>` +
        `<small>${uhrzeit(sendung.start)}\u2013${uhrzeit(sendung.stop)}` +
        `${sendung.category ? " \u00b7 " + escape(sendung.category) : ""}</small>`;
      // Liegt ein Aufnahmeauftrag vor, bekommt der Block eine Plakette.
      const auftrag = Aufnahmen.fuerSendung(kanal.name, sendung);
      if (auftrag) {
        const punkt = document.createElement("span");
        punkt.className = "recmark" + (auftrag.status === "laeuft" ? " laeuft" : "");
        knopf.appendChild(punkt);
      }

      // Und eine zweite, wenn eine Erinnerung vorliegt. Neben dem roten
      // Punkt, nicht an seiner Stelle: beides kann zugleich gelten.
      const merker = Erinnerungen.fuerSendung(kanal.name, sendung);
      if (merker) {
        // "switches" und nicht "switch": was wirklich geschehen wird, nicht
        // was vorgemerkt wurde. Zielen zwei auf denselben Augenblick,
        // bekommt ihn nur eine - und die andere darf hier nichts anderes
        // behaupten.
        const glocke = document.createElement("span");
        glocke.className = "merkmark" + (merker.switches ? " schaltet" : "");
        glocke.textContent = merker.switches ? "\u{1F514}\u25b6" : "\u{1F514}";
        knopf.appendChild(glocke);
      }


      knopf.title = (sendung.title || "") +
        (auftrag ? (auftrag.status === "laeuft"
                    ? UMBRUCH + "Aufnahme laeuft"
                    : UMBRUCH + "Fuer die Aufnahme vorgemerkt") : "") +
        (merker ? UMBRUCH + (merker.switches
                             ? "Erinnerung - schaltet dann um"
                             : "Erinnerung 5 Minuten vorher") : "") +

        (sendung.desc ? "\n\n" + sendung.desc : "");

      knopf.addEventListener("click", () => Detail.zeigen(kanal, sendung));
      return knopf;
    },

    /** Der senkrechte Strich fuer den Augenblick. */
    jetztLinie() {
      const alt = $("#guide-jetzt");
      if (alt) alt.remove();
      if (!this.beginn) return;
      const versatz = (Date.now() - this.beginn.getTime()) / 3600000
                      * this.PX_JE_STUNDE;
      if (versatz < 0 || versatz > this.stunden * this.PX_JE_STUNDE) return;


      const liste = $("#guide-liste");
      const strich = document.createElement("div");
      strich.id = "guide-jetzt";
      strich.style.left = `calc(var(--namensbreite) + ${versatz}px)`;
      // Ueber alle Zeilen, nicht nur ueber die gerade sichtbaren.
      strich.style.height = liste.scrollHeight + "px";
      liste.appendChild(strich);
    },
  };


  /* --- Sendungsdetails -----------------------------------------------------
   *
   * Was ein Block in der Uebersicht ist, und was man damit tun kann.
   * Vorher schaltete ein Tippen sofort um - praktisch, aber dann gab es
   * keinen Ort fuer "aufnehmen", und die Beschreibung stand nur im Tooltip,
   * den auf einem Touchscreen niemand sieht.
   */
  const Detail = {
    sendung: null,
    kanal: null,

    zeigen(kanal, sendung) {
      this.kanal = kanal;
      this.sendung = sendung;
      $("#detail-titel").textContent = sendung.title || kanal.name;
      this.wannZeile(kanal, sendung);
      $("#detail-text").textContent = sendung.desc || "Keine Beschreibung vorhanden.";


      // Was laeuft, kann man nicht mehr vormerken - nur noch sofort
      // mitschneiden, und dann fehlt der Anfang.
      this.zeileBeschriften(
        $("#detail-rec"),
        sendung.running ? "Ab jetzt aufnehmen" : "Aufnehmen",
        sendung.running
          ? "Der Anfang fehlt \u2013 die Sendung l\u00e4uft schon"
          : "Mit Vor- und Nachlauf mitschneiden");
      this.merkKnoepfe(kanal, sendung);
      $("#detail").classList.add("open");
    },

    /** Die Zeile unter dem Titel: Sender, Zeitpunkt, Dauer - und ob eine
     *  Erinnerung vorliegt.
     *
     * Ob mit oder ohne Umschalten, steht HIER und nicht auf dem Knopf.
     * "Erinnerung mit Umschalten streichen" waren 38 Zeichen auf einem
     * Knopf von 135 Pixeln; am 19.12.2026 brach die Beschriftung auf dem
     * Fernseher auf drei Zeilen. Der Knopf nennt die Handlung, die Zeile
     * den Zustand - so herum passt beides.
     */
    wannZeile(kanal, sendung) {
      const merker = Erinnerungen.fuerSendung(kanal.name, sendung);
      $("#detail-wann").textContent =
        `${kanal.name} \u00b7 ${datumZeit(sendung.start)}\u2013${uhrzeit(sendung.stop)}` +
        (sendung.category ? ` \u00b7 ${sendung.category}` : "") +
        (sendung.minutes ? ` \u00b7 ${sendung.minutes} Min.` : "") +
        (merker ? (merker.switches
                   ? " \u00b7 \u{1F514} erinnert und schaltet um"
                   : " \u00b7 \u{1F514} erinnert") : "");

    },

    /** Die beiden Erinnerungsknoepfe in den richtigen Zustand bringen.

     *
     * Drei Lagen:
     *
     *   Nichts vorgemerkt - zwei Knoepfe: nur erinnern, oder erinnern und
     *   umschalten. Zwei Knoepfe statt einer Auswahlliste, weil man hier mit
     *   vier Pfeilen und OK bedient.
     *
     *   Schon vorgemerkt - ein Knopf zum Streichen, und er sagt dazu, was
     *   gestrichen wird. Sonst merkte man nicht, dass die Erinnerung mit dem
     *   Umschalten gemeint ist.
     *
     *   Laeuft oder vorbei - gar keiner. Der Augenblick, an dem erinnert
     *   werden soll, ist vergangen; der Server lehnt es ohnehin ab.
     *   Unsichtbare Knoepfe zaehlt Dialoge.ziele nicht mit, der Rahmen
     *   ueberspringt sie also von selbst.
     */
    /** Eine Zeile im Sendungsfenster beschriften.
     *
     * Seit dem 22.12.2026 bestehen diese Zeilen aus Symbol, Titel und
     * Unterzeile. Ein schlichtes textContent auf den Knopf wuerde alle
     * drei durch einen String ersetzen - der Knopf saehe danach aus wie
     * ein nackter Text, und die Erklaerung waere fort.
     */
    zeileBeschriften(knopf, titel, unterzeile) {
      if (!knopf) return;
      const kopf = knopf.querySelector("span:not(.sym):not(.sub)");
      const sub = knopf.querySelector(".sub");
      if (!kopf) { knopf.textContent = titel; return; }
      // Nur den ersten Textknoten ersetzen, damit das sub-span bleibt.
      if (kopf.firstChild && kopf.firstChild.nodeType === 3) {
        kopf.firstChild.textContent = titel;
      } else {
        kopf.insertBefore(document.createTextNode(titel), kopf.firstChild);
      }
      if (sub && unterzeile !== undefined) sub.textContent = unterzeile;
    },

    merkKnoepfe(kanal, sendung) {
      const nur = $("#detail-merk");
      const um = $("#detail-merk-um");
      if (!nur || !um) return;
      const merker = Erinnerungen.fuerSendung(kanal.name, sendung);
      const vorbei = Boolean(sendung.running)
        || new Date(sendung.start).getTime() <= Date.now();

      if (vorbei && !merker) {
        nur.style.display = "none";
        um.style.display = "none";
        return;
      }
      nur.style.display = "";
      if (merker) {
        // Eine Beschriftung fuer beide Faelle. Was gestrichen wird - mit
        // oder ohne Umschalten - steht in der Zeile unter dem Titel.
        this.zeileBeschriften(nur, "Nicht mehr erinnern",
                              "Die Vormerkung wieder streichen");
        um.style.display = "none";
        return;
      }

      this.zeileBeschriften(nur, "Erinnern",
                            "F\u00fcnf Minuten vorher eine Meldung im Bild");
      this.zeileBeschriften(um, "Erinnern und umschalten",
                            "Meldung \u2013 und zur vollen Zeit schaltet die Box um");
      um.style.display = "";
    },

    /** Vormerken oder streichen - je nachdem, was gerade dasteht. */
    async merken(umschalten) {
      if (!this.sendung || !this.kanal) return;
      const merker = Erinnerungen.fuerSendung(this.kanal.name, this.sendung);
      if (merker) {
        await Erinnerungen.streichen(merker.id);
      } else if (!await Erinnerungen.setzen(this.kanal.name, this.sendung,
                                            umschalten)) {
        return;                       // Fehlschlag: Knoepfe so lassen
      }
      // Der Dialog bleibt offen und zeigt den neuen Zustand. Zumachen waere
      // bequemer zu schreiben, nimmt aber die einzige Rueckmeldung weg, die
      // es ausser der kurzen Meldung gibt.
      this.merkKnoepfe(this.kanal, this.sendung);
      this.wannZeile(this.kanal, this.sendung);
      if (Uebersicht.offen) Uebersicht.zeichnen();

    },

    schliessen() { $("#detail").classList.remove("open"); },
  };


  /* --- Aufnahmen ------------------------------------------------------------ */

  const Aufnahmen = {
    stand: null,
    timer: null,
    auftragsstand: null,
    gezeichnet: null,
    zuLoeschen: null,

    /** Nachsehen, ob etwas mitgeschnitten wird, und den Punkt setzen.
     *
     * Laeuft dauernd im Hintergrund, auch wenn die Liste zu ist - sonst
     * wuesste man nach dem Schliessen nicht mehr, ob die Aufnahme noch
     * laeuft.
     */
    async punktPruefen() {
      let jobs = [];
      try {
        const antwort = await fetch("/api/recordings", { credentials: "same-origin" });
        // Den ganzen Stand merken, nicht nur die Auftraege: die
        // Programmuebersicht fragt ihn, um ihre roten Punkte zu setzen, und
        // sie soll das auch koennen, wenn die Aufnahmenliste nie offen war.
        this.stand = await antwort.json();
        jobs = this.stand.jobs || [];
      } catch (err) { return; }

      // Aendert sich etwas an den Auftraegen, muessen die roten Punkte in
      // der Programmuebersicht nachgezogen werden. Nur dann - ein
      // Neuzeichnen alle zwanzig Sekunden waere sonst reine Unruhe.
      const auftragsstand = JSON.stringify(jobs.map((a) => [a.id, a.status]));
      if (auftragsstand !== this.auftragsstand) {
        this.auftragsstand = auftragsstand;
        if (Uebersicht.offen) Uebersicht.zeichnen();
      }

      const laufende = jobs.filter((a) => a.status === "laeuft");
      const punkt = $("#recdot");
      punkt.classList.toggle("show", laufende.length > 0);
      if (laufende.length) {
        $("#recdot-text").textContent = laufende.length === 1
          ? laufende[0].channel : `${laufende.length} Aufnahmen`;
      }
    },

    /** Regelmaessig nachsehen - eine geplante Aufnahme faengt von selbst an,
     *  und dann soll der Punkt auch von selbst erscheinen. */
    punktWache() {
      this.punktPruefen();
      setInterval(() => this.punktPruefen(), 20000);
    },

    async oeffnen() {
      $("#recs").classList.add("open");
      await this.laden();
      // Waehrend etwas laeuft, waechst die Datei - also nachfuehren.
      clearInterval(this.timer);
      this.timer = setInterval(() => this.laden(), 5000);
    },

    schliessen() {
      $("#recs").classList.remove("open");
      clearInterval(this.timer);
      this.timer = null;
    },

    async laden() {
      try {
        const antwort = await fetch("/api/recordings", { credentials: "same-origin" });
        this.stand = await antwort.json();
      } catch (err) { return; }
      this.zeichnen();
    },

    zeichnen() {
      const st = this.stand || {};
      const feld = $("#recs-liste");

      // Der Knopf traegt den Sendernamen, damit klar ist, was aufgenommen
      // wird - "Aufnehmen" allein laesst offen, wovon.
      const jetzt = $("#rec-jetzt");
      const laeuftSchon = (st.jobs || []).some(
        (a) => a.status === "laeuft" && a.channel === current);
      jetzt.disabled = !current || laeuftSchon;
      jetzt.textContent = !current
        ? "\u23fa Kein Sender aktiv"
        : laeuftSchon ? `\u23fa ${current} wird bereits aufgenommen`
                      : `\u23fa ${current} jetzt aufnehmen`;

      $("#recs-pfad").value = st.folder || "";
      $("#recs-platz").textContent = st.available
        ? `${groesse(st.free_bytes)} frei \u00b7 Vorlauf ${st.pre_minutes} Min., ` +
          `Nachlauf ${st.post_minutes} Min. \u00b7 rund 1,3 GB je Stunde`
        : st.message || "";

      const auftraege = st.jobs || [];
      if (!auftraege.length) {
        feld.innerHTML = '<div id="recs-leer">Noch keine Aufnahmen. ' +
          'In der Programm\u00fcbersicht eine Sendung antippen und ' +
          '"Aufnehmen" w\u00e4hlen.</div>';
        this.gezeichnet = "";
        return;
      }

      /* Neu gebaut wird nur, wenn sich der Aufbau aendert.
       *
       * Vorher steckte die Dauer im Vergleich - und die waechst waehrend
       * einer Aufnahme jede Sekunde. Der Vergleich schlug also immer an,
       * die Liste wurde alle fuenf Sekunden vollstaendig neu gebaut, und
       * dabei flogen die Knoepfe weg. Wer im falschen Augenblick auf
       * "Beenden" tippte, traf einen Knopf, den es zwischen Druecken und
       * Loslassen nicht mehr gab - und nichts passierte.
       *
       * Jetzt entscheidet nur, welche Auftraege es gibt und in welchem
       * Zustand sie sind. Was sich staendig aendert - Dauer und Groesse -
       * wird in die bestehende Zeile geschrieben, ohne sie zu ersetzen.
       */
      const kennung = JSON.stringify(auftraege.map((a) => [a.id, a.status]));
      if (kennung === this.gezeichnet && feld.children.length) {
        auftraege.forEach((a) => {
          const zeile = feld.querySelector(`.rec[data-id="${a.id}"] .nebentext`);
          if (zeile) zeile.innerHTML = this.nebentext(a);
        });
        return;
      }
      this.gezeichnet = kennung;

      feld.innerHTML = "";
      auftraege.forEach((a) => feld.appendChild(this.zeile(a)));
    },

    /** Gibt es fuer diese Sendung einen Auftrag - vorgemerkt oder laufend?
     *
     * Zwei Bauarten, zwei Regeln, weil die gespeicherten Zeiten
     * unterschiedlich zustande kommen:
     *
     *   Vorgemerkt: planen() legt Vor- und Nachlauf um die Sendung herum,
     *   die gespeicherte Spanne reicht also in die Nachbarsendungen hinein.
     *   Ein einfacher Ueberlapptest wuerde sie mitmarkieren. Entscheidend
     *   ist deshalb die Mitte der Sendung - die liegt nur bei der gemeinten
     *   Sendung in der Spanne.
     *
     *   Sofort aufgenommen: kein Ende, die Aufnahme laeuft weiter. Sie hat
     *   alles erfasst, was seit ihrem Start lief - also gilt der Ueberlapp
     *   mit der Spanne von ihrem Beginn bis jetzt.
     */
    fuerSendung(kanalName, sendung) {
      const jobs = (this.stand && this.stand.jobs) || [];
      const von = new Date(sendung.start).getTime();
      const bis = new Date(sendung.stop).getTime();
      if (!von || !bis) return null;
      const mitte = von + (bis - von) / 2;

      return jobs.find((a) => {
        if (a.status !== "laeuft" && a.status !== "geplant") return false;
        if (a.channel !== kanalName) return false;
        const beginn = new Date(a.start).getTime();
        if (!a.stop) return beginn < bis && Date.now() > von;
        if (mitte < beginn || mitte > new Date(a.stop).getTime()) return false;
        // Der Titel gibt den Ausschlag, sofern beide einen haben.
        // Die Mitte allein reicht bei kurzen Sendungen nicht: bei
        // "Wetter vor acht" - fuenf Minuten - liegt auch die Mitte der
        // Nachbarsendung noch im Vor- und Nachlauf, und dann trugen zwei
        // Bloecke nebeneinander einen roten Punkt. Genau so gesehen.
        if (a.title && sendung.title) return a.title === sendung.title;
        return true;
      }) || null;
    },

    /** Die Zeile unter dem Titel: Sender, Zeitpunkt, Dauer, Groesse.
     *  Alles, was sich waehrend einer laufenden Aufnahme veraendert. */
    nebentext(a) {
      const wann = a.start ? datumZeit(a.start) : "";
      const groessen = a.size ? ` \u00b7 ${groesse(a.size)}` : "";
      const dauer = a.seconds ? ` \u00b7 ${laenge(a.seconds)}` : "";

      // Bei einer laufenden Aufnahme ist die wichtigste Auskunft, ob sie
      // von selbst aufhoert - und wenn ja, wann. Stand das nicht da, blieb
      // unklar, ob man spaeter noch etwas tun muss. Genau so gemeldet am
      // 23.10.2026: "mir ist nicht klar, ob die Aufnahme automatisch
      // laeuft". Eine Aufnahme, bei der man das nicht weiss, muss man
      // bewachen - und dann nimmt einem der Recorder nichts ab.
      const bis = !a.abschluss && (a.status === "laeuft" || a.status === "geplant")
                ? (a.stop ? ` \u00b7 bis ${uhrzeit(a.stop)}` : " \u00b7 bis Sie stoppen")
                : "";

      return `${escape(a.channel)} \u00b7 ${wann}${bis}${dauer}${groessen}` +
        (a.error ? " \u00b7 " + escape(a.error.split("\n")[0].slice(0, 60)) : "");
    },

    zeile(a) {
      const z = document.createElement("div");
      z.className = "rec";
      z.dataset.id = a.id;          // damit sich die Zeile wiederfinden laesst

      const was = document.createElement("div");
      was.className = "was";
      was.innerHTML = `<b>${escape(a.title || a.channel)}</b>` +
        `<small class="nebentext">${this.nebentext(a)}</small>`;
      z.appendChild(was);

      const zustand = document.createElement("span");
      zustand.className = "zustand " + a.status;
      // "wird abgeschlossen" geht vor: zwischen Stopp und fertig wird
      // die Datei umgepackt, und das dauert bei einem Film knapp eine
      // Minute. Ohne diesen Hinweis stand dort weiter "nimmt auf", und
      // es sah aus, als sei der Stopp wirkungslos geblieben.
      zustand.textContent = a.abschluss ? "wird abgeschlossen"
        : { laeuft: "nimmt auf", geplant: "vorgemerkt",
            fertig: "fertig", fehler: "Fehler",
            abgebrochen: "abgebrochen" }[a.status] || a.status;
      z.appendChild(zustand);

      if (a.status === "fertig") {
        z.appendChild(this.knopf("\u25b6", "Ansehen", () => this.ansehen(a)));
      }
      if (a.status === "laeuft" || a.status === "geplant") {
        const halt = this.knopf("\u23f9", "Beenden", () => this.stoppen(a, halt));
        z.appendChild(halt);
      }
      z.appendChild(this.knopf("\u{1f5d1}", "Aus der Liste nehmen",
                               () => this.entfernen(a)));
      return z;
    },

    knopf(zeichen, titel, tun) {
      const b = document.createElement("button");
      b.textContent = zeichen;
      b.title = titel;
      b.addEventListener("click", tun);
      return b;
    },

    /** Eine Aufnahme im Portal abspielen.
     *
     * Ueber denselben Abspieler wie das Fernsehen, nur ohne hls.js - eine
     * MP4-Datei kann der Browser selbst. */
    ansehen(a) {
      this.schliessen();
      if (hls) { hls.destroy(); hls = null; }
      generation += 1;
      current = "";
      markPlaying("");
      $("#idle").style.display = "none";
      video.src = `/recordings/${a.id}`;
      video.play().catch(() => {});
      Bildgroesse.erwarte(a.title || a.channel, "Aufnahme");
    },

    /** Eine laufende Aufnahme beenden.
     *
     * Der Knopf antwortet sofort, noch bevor der Server etwas sagt: er
     * sperrt sich und die Zeile schreibt "wird beendet". Vorher gab es bis
     * zum Ende von ffmpeg ueberhaupt keine Rueckmeldung - man hielt den
     * Klick fuer verloren und tippte weiter. Genau so wurde es gemeldet.
     */
    async stoppen(a, knopf) {
      if (knopf) { knopf.disabled = true; knopf.textContent = "\u22ef"; }
      const zeile = $(`#recs-liste .rec[data-id="${a.id}"] .zustand`);
      if (zeile) { zeile.textContent = "wird beendet\u2026"; zeile.className = "zustand"; }
      toast(`${a.title || a.channel} wird beendet\u2026`);
      await this.senden("/api/recordings/stop", { id: a.id });
    },

    /** Vor dem Entfernen fragen - mit drei Ausgaengen.
     *
     * Vorher fragte ein confirm() nur, ob die Datei mitsoll; auf "Abbrechen"
     * verschwand der Eintrag trotzdem aus der Liste. Es gab also gar kein
     * "doch nicht" - der Knopf war unwiderruflich, ohne es zu sagen.
     */
    entfernen(a) {
      this.zuLoeschen = a;
      const laeuftNoch = a.status === "laeuft" || a.status === "geplant";
      const hatDatei = Boolean(a.file) && a.size > 0;

      $("#del-kopf").textContent = laeuftNoch
        ? "Aufnahme abbrechen?" : "Aufnahme entfernen?";
      $("#del-was").innerHTML =
        `<b>${escape(a.title || a.channel)}</b><br>${escape(a.channel)}` +
        (hatDatei ? ` \u00b7 ${groesse(a.size)}` : "") +
        (a.seconds ? ` \u00b7 ${laenge(a.seconds)}` : "") +
        (laeuftNoch ? "<br><br>Die Aufnahme wird beendet."
                    : hatDatei ? "" : "<br><br>Zu diesem Eintrag gibt es keine Datei.");

      // Ohne Datei gibt es nichts zu loeschen - dann waere der Knopf eine
      // leere Drohung.
      $("#del-datei").style.display = hatDatei ? "" : "none";
      $("#del").classList.add("open");
    },

    async wirklichEntfernen(mitDatei) {
      const a = this.zuLoeschen;
      $("#del").classList.remove("open");
      if (!a) return;
      this.zuLoeschen = null;
      if (a.status === "laeuft" || a.status === "geplant") {
        await this.senden("/api/recordings/stop", { id: a.id });
      }
      await this.senden("/api/recordings/delete", { id: a.id, file: mitDatei });
      toast(mitDatei ? "Aufnahme und Datei gel\u00f6scht"
                     : "Aus der Liste genommen, Datei bleibt");
    },

    async senden(pfad, daten) {
      try {
        const antwort = await fetch(pfad, {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(daten),
        });
        const inhalt = await antwort.json();
        if (!inhalt.ok && inhalt.error) toast(inhalt.error);
      } catch (err) { toast("Ging nicht"); }
      await this.laden();
      await this.punktPruefen();
    },

    /** Aufnehmen - vorgemerkt, bis zum Sendungsende, oder frei.
     *
     * `bisEnde` ist die Wahl des Zuschauers: soll am Sendungsende Schluss
     * sein, oder laeuft die Aufnahme, bis er selbst sie beendet?
     *
     * Eine LAUFENDE Sendung laesst sich nicht mehr vormerken - ihr Anfang
     * ist vorbei. Ihr ENDE gilt trotzdem weiter, und genau das ging bis
     * zum 23.10.2026 verloren. Hier stand
     *
     *     if (!sendung.running) { daten.start = ...; daten.stop = ...; }
     *
     * also wurden bei einer laufenden Sendung Anfang UND Ende verworfen.
     * Der Server bekam nur den Sendernamen und schnitt frei mit. "Die
     * Bruecke am Kwai" lief deshalb acht Stunden weiter, bis jemand sie
     * von Hand beendete. Jetzt faellt nur noch der Anfang weg.
     */
    async aufnehmen(kanalName, sendung, bisEnde = true) {
      const daten = { channel: kanalName };
      if (sendung) {
        daten.title = sendung.title;
        if (bisEnde && sendung.stop) {
          daten.stop = sendung.stop;
          if (!sendung.running) daten.start = sendung.start;
        }
      }
      try {
        const antwort = await fetch("/api/recordings", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(daten),
        });
        const inhalt = await antwort.json();
        if (!inhalt.ok) { toast(inhalt.error || "Aufnahme nicht m\u00f6glich"); return; }
        toast(daten.start ? `${daten.title} vorgemerkt`
              : daten.stop ? `Nimmt auf bis Sendungsende: ${daten.title}`
                           : `Aufnahme laeuft: ${daten.title || kanalName}`);
      } catch (err) { toast("Aufnahme nicht m\u00f6glich"); }
    },

    /** Ordner setzen - von Hand eingetippt. */
    async ordnerSetzen() {
      const pfad = $("#recs-pfad").value.trim();
      if (!pfad) return;
      const inhalt = await this.senden("/api/recordings/folder", { folder: pfad });
      await this.laden();
      toast(this.stand && this.stand.folder === pfad
            ? "Ordner gewechselt" : "Ordner nicht gewechselt");
    },

    /** Ordner mit dem Dialog des Betriebssystems waehlen. */
    async ordnerWaehlen() {
      toast("Dialog \u00f6ffnet sich am Fernseher\u2026");
      try {
        const antwort = await fetch("/api/recordings/browse", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" }, body: "{}",
        });
        const inhalt = await antwort.json();
        if (inhalt.cancelled) return;
        if (!inhalt.ok) { toast(inhalt.error || "Dialog nicht m\u00f6glich"); return; }
        $("#recs-pfad").value = inhalt.folder;
        await this.ordnerSetzen();
      } catch (err) { toast("Dialog nicht m\u00f6glich"); }
    },
  };

  /* --- Erinnerungen ---------------------------------------------------------
   *
   * Vorgemerkte Sendungen. Fuenf Minuten vorher kommt eine Einblendung, und
   * auf Wunsch schaltet die Box zum Beginn auch um.
   *
   * Hier steht KEIN Zeitgeber. Gezaehlt wird im Server (erinnerung.py) - eine
   * Seite, die sich selbst neu laedt, sobald eine Oberflaechendatei wechselt,
   * taugt nicht als Wecker. Diese Seite fuehrt nur die Liste mit, damit sie
   * Plaketten setzen und die richtigen Knoepfe anbieten kann.
   */
  const Erinnerungen = {
    stand: null,
    gezeichnet: null,

    async pruefen() {
      let liste = [];
      try {
        const antwort = await fetch("/api/erinnerungen",
                                    { credentials: "same-origin" });
        this.stand = await antwort.json();
        liste = this.stand.reminders || [];
      } catch (err) { return; }

      // Nur bei echter Aenderung neu zeichnen - sonst waere die Uebersicht
      // jede Minute unruhig, und der Rahmen spraenge beim Blaettern.
      const kennung = JSON.stringify(liste.map((e) => [e.id, e.status]));
      if (kennung !== this.gezeichnet) {
        this.gezeichnet = kennung;
        if (Uebersicht.offen) Uebersicht.zeichnen();
      }
    },

    /** Regelmaessig nachsehen. Eine Erinnerung wird vom Server erledigt,
     *  und dann soll die Plakette auch von selbst verschwinden. */
    wache() {
      this.pruefen();
      setInterval(() => this.pruefen(), 60000);
    },

    /** Liegt zu dieser Sendung eine Erinnerung vor?
     *
     * Verglichen werden Sender und Beginn als Zeitpunkt. Einen Vor- oder
     * Nachlauf wie beim Aufnehmer gibt es hier nicht - eine Erinnerung haengt
     * am Sendungsbeginn und an nichts sonst. Deshalb genuegt Gleichheit, und
     * der Mittenvergleich von Aufnahmen.fuerSendung entfaellt.
     */
    fuerSendung(kanalName, sendung) {
      const liste = (this.stand && this.stand.reminders) || [];
      const von = new Date(sendung.start).getTime();
      if (!von) return null;
      return liste.find((e) => {
        if (e.status !== "geplant" && e.status !== "gemeldet") return false;
        if (e.channel !== kanalName) return false;
        return new Date(e.start).getTime() === von;
      }) || null;
    },

    async setzen(kanalName, sendung, umschalten) {
      try {
        const antwort = await fetch("/api/erinnerungen", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            channel: kanalName,
            title: sendung.title || "",
            start: sendung.start,
            switch: Boolean(umschalten),
          }),
        });
        const inhalt = await antwort.json();
        if (!inhalt.ok) {
          toast(inhalt.error || "Erinnerung nicht m\u00f6glich");
          return false;
        }
        // Der Server kann das Umschalten abgelehnt haben, weil zur selben
        // Zeit schon eine andere Erinnerung umschaltet. Dann steht der
        // Grund in "note", und der gehoert dem Zuschauer gesagt - sonst
        // waehlt er "erinnern und umschalten" und bekommt still nur die
        // Haelfte davon.
        toast(inhalt.note || (umschalten
          ? `${sendung.title || kanalName}: erinnert und schaltet um`
          : `${sendung.title || kanalName}: erinnert 5 Minuten vorher`),
          null, inhalt.note ? 7000 : 2600);

        await this.pruefen();
        return true;
      } catch (err) { toast("Erinnerung nicht m\u00f6glich"); return false; }
    },

    async streichen(kennung) {
      try {
        const antwort = await fetch("/api/erinnerungen/weg", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: kennung }),
        });
        const inhalt = await antwort.json();
        if (!inhalt.ok) { toast(inhalt.error || "Nicht gestrichen"); return false; }
        toast("Erinnerung gestrichen");
        await this.pruefen();
        return true;
      } catch (err) { toast("Nicht gestrichen"); return false; }
    },
  };

  /* --- Die Erinnerung auf dem Bild ------------------------------------------
   *
   * Der Server meldet "noch fuenf Minuten"; hier wird es sichtbar.
   *
   * Eine Minute lang, nicht vier Sekunden wie eine Senderanzeige: eine
   * Erinnerung ist eine Nachricht, keine Bestaetigung eines Tastendrucks. Und
   * nicht dauerhaft - was staendig dasteht, liest niemand mehr. Dieselbe
   * Lehre steckt in Programm.zeigeLaufende.
   */
  const Wecker = {
    MS: 60000,
    HOECHSTENS: 3,
    timer: null,

    //: Was gerade eingeblendet ist. Mehrzahl, weil zwei Sendungen zur
    //: selben Minute anfangen koennen - am 19.12.2026 standen zwei
    //: Erinnerungen auf 20:15:00. Vorher ueberschrieb die zweite die
    //: erste, und von der einen erfuhr der Zuschauer nie etwas.
    eintraege: [],

    zeigen(msg) {
      const feld = $("#wecker");
      const liste = $("#wecker-liste");
      if (!feld || !liste) return;

      this.eintraege.push({
        titel: msg.titel || msg.kanal || "Sendung",
        kanal: msg.kanal || "",
        minuten: Number(msg.minuten) || 1,
        // Was WIRKLICH geschieht, nicht was vorgemerkt wurde: fallen zwei
        // Umschaltwuensche auf denselben Augenblick, gewinnt nur einer,
        // und der Server schickt das hier schon entschieden mit.
        umschalten: Boolean(msg.umschalten),
      });
      // Aus drei Metern liest ohnehin niemand mehr als drei.
      while (this.eintraege.length > this.HOECHSTENS) this.eintraege.shift();

      $("#wecker-kopf").textContent =
        this.eintraege.length > 1 ? "Erinnerungen" : "Erinnerung";
      liste.innerHTML = this.eintraege.map((e) => {
        // "in 1 Minuten" hat im Trockenlauf dagestanden, als der Rest
        // unter eine Minute fiel.
        const wann = `${e.minuten} ${e.minuten === 1 ? "Minute" : "Minuten"}`;
        return `<div class="w-eintrag">`
          + `<div class="w-titel">${escape(e.titel)}</div>`
          + `<div class="w-zeile">${escape(e.kanal)} \u00b7 beginnt in ${wann}`
          + `${e.umschalten ? " \u00b7 wird dann eingeschaltet" : ""}</div>`
          + `</div>`;
      }).join("");

      // Schaltet die Box gleich selbst um, sagt das auch die Farbe. Ein
      // Fernseher, der von sich aus den Sender wechselt, muss es vorher
      // angesagt haben - sonst ist es ein Geist in der Maschine.
      feld.classList.toggle("schaltet",
                            this.eintraege.some((e) => e.umschalten));
      feld.classList.add("show");
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.verbergen(), this.MS);
    },

    verbergen() {
      clearTimeout(this.timer);
      this.eintraege = [];
      const feld = $("#wecker");
      if (feld) feld.classList.remove("show");
    },
  };


  /** Datum und Uhrzeit, kurz. */

  function datumZeit(iso) {
    try {
      const d = new Date(iso);
      const heute = new Date();
      const gleich = d.toDateString() === heute.toDateString();
      return (gleich ? "" : d.toLocaleDateString("de-DE",
                { day: "2-digit", month: "2-digit" }) + " ") + uhrzeit(d);
    } catch (err) { return ""; }
  }

  /** Laenge lesbar machen.
   *
   * Nicht auf ganze Minuten runden: eine Aufnahme von 35 Sekunden stand
   * sonst als "0 Min." in der Liste und sah aus, als sei nichts
   * aufgenommen worden. */
  function laenge(sekunden) {
    if (sekunden < 60) return `${Math.round(sekunden)} Sek.`;
    const min = Math.floor(sekunden / 60);
    if (min < 60) return `${min} Min.`;
    return `${Math.floor(min / 60)} Std. ${String(min % 60).padStart(2, "0")} Min.`;
  }

  /** Bytes lesbar machen. */
  function groesse(bytes) {
    if (!bytes) return "0 MB";
    const gb = bytes / 1073741824;
    return gb >= 1 ? `${gb.toFixed(1)} GB` : `${Math.round(bytes / 1048576)} MB`;
  }


  /* --- Wache gegen einen stehenden Abspielkopf -------------------------------
   *
   * hls.js hat eine eigene Erkennung fuer solche Faelle, und meistens greift
   * sie. Bei ZDF griff sie nicht: der Kopf stand zwei Sekunden vor dem
   * Puffer, das Element meldete "laeuft", und es blieb bei schwarzem Bild
   * ohne Ton - achtzehn Sekunden lang, ohne dass sich etwas ruehrte.
   *
   * Deshalb dieser Rueckfall. Er greift nur, wenn drei Dinge zugleich
   * zutreffen: es soll laufen, es gibt Daten im Puffer, und die Zeit steht
   * trotzdem. Dann wird in den Puffer gesprungen. Ein Sprung von zwei
   * Sekunden faellt niemandem auf; ein schwarzes Bild schon.
   *
   * ZWEITER FALL, seit dem 19.12.2026: Es gibt gar kein Loch.
   *
   * Dann liegt der Kopf am Ende des Puffers und es kommt nichts mehr nach.
   * Dafuer hatte diese Wache bisher nur ein Achselzucken - sie setzte den
   * Zaehler zurueck und sah weiter zu. Das reichte, solange ein stehender
   * Kopf von selbst aus der Playlist rutschte: hls.js warf dann einen
   * Fehler, und der Sender startete neu. Seit FENSTER_SEGMENTE = 150 umfasst
   * die Playlist der Box aber fuenf Minuten - der Kopf bleibt darin
   * gueltig, es gibt keinen Fehler, und das Bild steht, bis jemand von Hand
   * umschaltet.
   *
   * WORAN EIN HAENGER ZU ERKENNEN IST - und woran nicht
   *
   * Nicht am Rueckstand zur Live-Kante. Das war meine erste Vermutung und
   * sie ist falsch: Wer zurueckspult, steht absichtlich weit hinten, und
   * seit es den Ruecklauf gibt (Weg B), ist das der Normalfall und kein
   * Fehler. Eine Obergrenze fuer den Rueckstand wuerde genau den Zuschauer
   * stoeren, der die Funktion benutzt.
   *
   * Sondern daran, ob die ABSPIELPOSITION laeuft. Das trifft alle drei
   * Faelle richtig, ohne sie zu unterscheiden:
   *
   *     im Ruecklauf, laufend     Position laeuft   -> kein Haenger
   *     im Ruecklauf, pausiert    paused            -> kein Haenger
   *     live, Bild steht          Position steht    -> Haenger
   */
  const StockWache = {
    LETZTE_CHANCE_S: 3,       // so lange darf die Zeit stehen
    //: So lange darf gar nichts nachkommen, bevor eingegriffen wird.
    //:
    //: Grosszuegig, und das mit Absicht: hls.js holt bis zu vier Mal
    //: nach, mit wachsenden Pausen dazwischen, und ein Segment hat
    //: gemessen schon 19,4 Sekunden gebraucht und war dann vollstaendig
    //: da (siehe fragLoadingMaxRetry weiter oben). Wer frueher
    //: eingreift, wirft ein Bild weg, das von selbst wiedergekommen
    //: waere - und ein Neustart kostet mehr als zehn Sekunden Warten.
    //:
    //: Gemessen im Trockenlauf greift der Eingriff nach 26 Takten, nicht
    //: nach 25: Der erste Takt stellt nur "letzteZeit" ein und kann noch
    //: gar nichts vergleichen. Die eine Sekunde Unterschied ist
    //: gleichgueltig - hier steht sie, damit niemand sie fuer einen
    //: Fehler haelt und "korrigiert".
    GEDULD_S: 25,
    //: So oft wird eingegriffen, dann ist Schluss. Ein Sender, dessen
    //: Quelle wirklich tot ist, soll nicht alle 25 Sekunden das Bild
    //: neu aufbauen - dann steht lieber ein Hinweis da.
    EINGRIFFE_HOECHSTENS: 3,
    letzteZeit: -1,
    steht: 0,
    eingriffe: 0,
    timer: null,

    start() {
      clearInterval(this.timer);
      this.timer = setInterval(() => this.pruefen(), 1000);
    },

    /** Von vorn zaehlen - nach jedem Senderwechsel. */
    zuruecksetzen() {
      this.letzteZeit = -1;
      this.steht = 0;
      this.eingriffe = 0;
    },

    pruefen() {
      if (video.paused || video.seeking || !video.buffered.length) {
        this.letzteZeit = video.currentTime;
        this.steht = 0;
        return;
      }

      if (Math.abs(video.currentTime - this.letzteZeit) > 0.05) {
        this.letzteZeit = video.currentTime;
        this.steht = 0;
        return;
      }

      this.steht += 1;
      if (this.steht < this.LETZTE_CHANCE_S) return;

      // Gibt es weiter vorn Daten? Dann liegt der Kopf in einem Loch.
      const ziel = this.naechsterPuffer(video.currentTime);
      if (ziel !== null) {
        console.warn(`PluggyTV: Abspielkopf steht bei ${video.currentTime.toFixed(1)}, `
                     + `springe auf ${ziel.toFixed(1)}`);
        video.currentTime = ziel;
        this.steht = 0;
        this.letzteZeit = ziel;
        return;
      }

      /* Kein Loch: Der Kopf liegt am Ende des Puffers und es kommt nichts
       * nach. Hier wird der Zaehler bewusst NICHT zurueckgesetzt - er ist
       * die einzige Uhr, die misst, wie lange das Bild schon steht. Genau
       * das tat die alte Fassung, und damit konnte dieser Fall nie
       * auffallen.
       */
      if (this.steht < this.GEDULD_S) return;
      this.eingreifen();
    },

    /** Das Bild steht zu lange. Neu aufbauen - und den Platz behalten.
     *
     * Wer im Ruecklauf stand, soll nicht an der Live-Kante wieder
     * herauskommen: Das waere ein zweiter Verlust nach dem ersten. Darum
     * wird der Abstand zur Kante gemerkt und nach dem Neuaufbau wieder
     * eingenommen - ueber denselben Weg, den auch der Zurueck-Knopf
     * nimmt (sprungNachStart, relativ zur Position nach dem Start).
     *
     * Das gelingt, solange der Strom den Platz noch hergibt - bei der
     * Box aus ihren Segmenten, bei einem Sender mit eigenem Vorhalt aus
     * dessen Playlist. Gefragt wird deshalb der Spielraum und nicht die
     * Herkunft: Die ARD-Anstalten halten zwei Stunden vor, da waere es
     * besonders aergerlich, jemanden an die Live-Kante zu werfen.
     */
    eingreifen() {
      const stelle = video.currentTime;
      this.steht = 0;
      this.eingriffe += 1;

      if (this.eingriffe > this.EINGRIFFE_HOECHSTENS) {
        console.warn("PluggyTV: Bild steht weiterhin - %d Versuche waren "
                     + "genug", this.EINGRIFFE_HOECHSTENS);
        overlay(current || "TV", "Sender liefert kein Bild");
        return;
      }

      const eintrag = channels.find((c) => c.name === current);
      if (!eintrag) return;

      // Abstand zur Kante merken, solange er noch abzulesen ist.
      let abstand = 0;
      if (video.seekable && video.seekable.length) {
        abstand = video.seekable.end(video.seekable.length - 1) - stelle;
        if (abstand < 2) abstand = 0;       // stand ohnehin an der Kante
      }

      console.warn(`PluggyTV: Bild steht seit ${this.GEDULD_S} s bei `
                   + `${stelle.toFixed(1)}, baue neu auf`
                   + (abstand ? ` (${Math.round(abstand)} s vor der Kante)` : ""));
      overlay(current, abstand
        ? "Bild stand \u2013 zur\u00fcck zur Stelle\u2026"
        : "Bild stand \u2013 neuer Versuch\u2026");
      if (abstand) sprungNachStart = -abstand;
      play(eintrag.name, eintrag.url);
    },

    /** Anfang des naechsten Pufferbereichs hinter der aktuellen Stelle. */
    naechsterPuffer(jetzt) {
      for (let i = 0; i < video.buffered.length; i++) {
        const von = video.buffered.start(i);
        const bis = video.buffered.end(i);
        if (bis <= jetzt) continue;
        // Schon mittendrin? Dann liegt es nicht am Loch.
        if (von <= jetzt) return null;
        return von + 0.1;
      }
      return null;
    },
  };


  /* --- Suchfeld --------------------------------------------------------------
   *
   * Zu bleibt es nicht, weil es unwichtig waere, sondern weil es dauerhaft
   * 52 Pixel kostete und bei 144 Sendern in Gruppen meist gescrollt und
   * nicht gesucht wird.
   *
   * Was es NICHT schliesst: der Verlust des Fokus. Das war der erste
   * Entwurf und im Versuch sofort aufgefallen - wechselt das Fenster in den
   * Hintergrund, verschwand das Feld unter dem Finger. Auf dem Surface
   * waere das noch schlimmer: dort holt sich die Bildschirmtastatur den
   * Fokus, und die Suche waere damit gar nicht zu benutzen.
   */
  const Suche = {
    get offen() { return document.body.classList.contains("suche"); },

    oeffnen() {
      document.body.classList.add("suche");
      $("#btn-more").title = "Suche schlie\u00dfen";
      $("#filter").focus();
    },

    schliessen() {
      if (!this.offen) return;
      document.body.classList.remove("suche");
      $("#btn-more").title = "Mehr";
      // Immer mitraeumen: ein verstecktes Feld mit Inhalt hielte die Liste
      // gefiltert, ohne dass man saehe, warum sie so kurz ist.
      if ($("#filter").value) { $("#filter").value = ""; renderChannels(); }
    },
  };

  /* --- Kopplung ---------------------------------------------------------------
   *
   * Adresse, QR-Code und PIN auf dem Fernseher statt im Terminal. An der Wand
   * gibt es keine Konsole; wer dort einschaltet, sieht einen Bildschirm.
   *
   * Zwei Regeln bestimmen, wann das Fenster kommt und wann es geht:
   *
   *   Es kommt nur, wenn es etwas zu tun gibt - also wenn keine
   *   Fernbedienung verbunden ist und auch kein Bild laeuft. Nach einem
   *   Neuladen mitten im Fernsehen darf es das Programm nicht zudecken.
   *
   *   Es geht in dem Moment, in dem sich die erste Fernbedienung meldet.
   *   Nicht nach einer Zeitschaltung - die haette das Fenster auch dann
   *   weggenommen, wenn es gerade nicht klappt. Erst die Verbindung selbst
   *   belegt, dass die Kopplung gelungen ist.
   */
  //: Merker: in welchem Serverlauf die Einblendung weggetippt wurde.
  //:
  //: Kein blosses "erledigt". Ein Ja-oder-Nein waere zu grob: wer die
  //: Einblendung einmal wegtippt, will sie beim naechsten Neuladen nicht
  //: wiedersehen - aber beim naechsten Einschalten des Fernsehers sehr wohl,
  //: solange noch keine Fernbedienung angelernt ist. Der Startzeitpunkt des
  //: Servers trennt beides sauber.
  const WEGGETIPPT = "pluggytv.kopplung-weg";

  /** Der Einrichtungs-Hotspot auf dem Fernseher.
   *
   * Bewusst viel einfacher als die Kopplung daneben: Es gibt nichts zu
   * holen und nichts abzufragen - der Server schickt alles mit, wenn er
   * den Hotspot auf- oder zumacht. Die Seite zeigt nur an.
   */
  const Hotspot = {
    anwenden(msg) {
      const blatt = $("#hotspot");
      if (!blatt) return;
      if (!msg || !msg.laeuft) {
        blatt.classList.remove("open");
        return;
      }
      // Der QR-Code kommt als fertiges SVG vom Server - genauso wie
      // bei der Kopplung.
      const feld = $("#hotspot-qr");
      if (feld) feld.innerHTML = msg.qr_svg || "";
      const netz = $("#hotspot-ssid");
      if (netz) netz.textContent = msg.ssid || "";
      const wort = $("#hotspot-passwort");
      if (wort) wort.textContent = msg.passwort || "";
      blatt.classList.add("open");
    },
  };

  const Kopplung = {
    offen: false,
    start: 0,                // Kennung des laufenden Servers
    vonHand: false,          // selbst geoeffnet? Dann nicht ungefragt zumachen
    hilfeTimer: null,

    async holen() {
      try {
        const antwort = await fetch("/api/pairing", { credentials: "same-origin" });
        if (!antwort.ok) return null;
        return await antwort.json();
      } catch (err) { return null; }
    },

    async zeigen(vonHand) {
      const daten = await this.holen();
      if (!daten) { if (vonHand) toast("Verbindungsdaten nicht abrufbar"); return; }
      this.fuellen(daten);
      this.vonHand = Boolean(vonHand);
      this.offen = true;
      this.hilfeSpaeter(daten);
      $("#pair").classList.add("open");
    },

    fuellen(daten) {
      const feld = $("#pair-qr");
      feld.innerHTML = daten.qr || "";
      feld.classList.toggle("leer", !daten.qr);

      $("#pair-adr").textContent = (daten.addresses || [])[0] || "";
      // Der feste Name steht daneben, nicht anstelle der Adresse: Android
      // loest .local-Namen bis heute nicht auf, und genau dort wird
      // gescannt. Siehe discovery.py.
      $("#pair-name").textContent = daten.name ? `oder ${daten.name}` : "";

      // Die PIN gibt der Server nur an das Geraet selbst heraus. Ist das
      // Portal von einem anderen Rechner geoeffnet, steht hier nichts -
      // dann waere eine leere Zeile mit der Ueberschrift "PIN" irrefuehrend.
      const hatPin = Boolean(daten.pin);
      $("#pair-pinzeile").style.display = hatPin ? "" : "none";
      if (hatPin) $("#pair-pin").textContent = daten.pin;
    },

    schliessen() {
      // Von selbst gekommen und weggetippt heisst: verstanden, danke -
      // fuer diesen Serverlauf.
      if (this.offen && !this.vonHand && this.start) store(WEGGETIPPT, this.start);
      this.offen = false;
      this.vonHand = false;
      clearTimeout(this.hilfeTimer);
      $("#pair-hilfe").classList.remove("zeigen");
      $("#pair").classList.remove("open");
    },

    /** Nach einer Weile ohne Verbindung die Fehlersuche anbieten.
     *
     * Ungefragt stuende dort dauerhaft eine Anleitung fuer einen Fehler,
     * den es meistens gar nicht gibt - und die schoene, ruhige Anzeige
     * waere eine Warnungssammlung. Wer aber eine halbe Minute vergeblich
     * wartet, hat ein Problem und soll es benannt bekommen.
     */
    hilfeSpaeter(daten) {
      clearTimeout(this.hilfeTimer);
      $("#pair-hilfe").classList.remove("zeigen");
      this.hilfeTimer = setTimeout(() => {
        $("#pair-fw").innerHTML = this.firewallSatz(daten && daten.firewall);
        $("#pair-hilfe").classList.add("zeigen");
      }, 25000);
    },

    /** Was das Geraet ueber seinen eigenen Weg von aussen sagen kann.
     *
     * Der wertvollste Fall ist der freundliche: steht die Freigabe, ist der
     * Paketfilter als Ursache raus, und man sucht nicht laenger an der
     * falschen Stelle.
     *
     * Hier steht nur der Satz, nie der Name einer gefundenen Regel. Wie die
     * heisst, haengt vom Rechner ab - auf diesem etwa traegt sie noch den
     * Namen eines Vorgaengerprojekts, und ein unbekannter Eigenname auf dem
     * Fernseher verwirrt mehr, als er hilft. Der Name steht im Bericht von
     * "python -m pluggytv check", wo er hingehoert.
     */
    firewallSatz(f) {
      if (!f || !f.geprueft || !f.was) return "";
      if (f.stufe === "frei") {
        return `Firewall: <span class="gut">${escape(f.was)}</span> ` +
               `&ndash; daran liegt es also nicht.`;
      }
      if (f.stufe === "zu") {
        return `<b>Firewall:</b> ${escape(f.was)}. Am Fernseher fällt das ` +
               `nicht auf &ndash; nur das Handy bleibt draußen.`;
      }
      return `Firewall: ${escape(f.was)}.`;
    },

    umschalten() {
      if (this.offen) this.schliessen(); else this.zeigen(true);
    },

    /** Der Server meldet, wie viele Fernbedienungen verbunden sind. */
    gekoppelt(anzahl) {
      if (!anzahl) return;
      if (!this.offen) return;
      if (this.vonHand) return;        // wer nachgeschlagen hat, liest zu Ende
      this.schliessen();
      toast("Fernbedienung verbunden");
    },

    /** Jemand hat sich abgemeldet - die Anzeige muss jetzt kommen.
     *
     * Bewusst ohne Ruecksicht auf das Weggetippte: dass die Anzeige vorhin
     * einmal weggetippt wurde, sagt nichts darueber, ob man nach einem
     * Abmelden noch hereinkommt. Das war die zweite Aussperrfalle - die
     * erste war die Rechnung in noetig(), siehe dort.
     */
    async zeigenWennNoetig() {
      if (this.offen) return;
      const daten = await this.holen();
      if (!daten || !this.noetig(daten)) return;
      store(WEGGETIPPT, 0);            // Weggetipptes gilt nicht mehr
      this.fuellen(daten);
      this.offen = true;
      this.hilfeSpaeter(daten);
      $("#pair").classList.add("open");
      this.wache();
    },

    /** Beim Laden der Seite - solange der Server noch kein Handy kennt.
     *
     * Nicht an "es laeuft nichts" geknuepft: das Portal startet immer sofort
     * einen Sender (siehe unten im Startteil), dieser Fall traete also nie
     * ein. Die Anzeige legt sich deshalb ueber das laufende Bild - so wie
     * ein Fernseher beim Auspacken nach der Fernbedienung fragt.
     *
     * Entschieden wird das am Server, nicht an einem Merker im Browser. Der
     * Merker wusste zu wenig: er ueberlebt kein neues Browserprofil, und er
     * kennt kein Handy, das an einem anderen Abend gekoppelt wurde. Der
     * Server dagegen fuehrt die Liste der bekannten Geraete und behaelt sie
     * ueber Neustarts hinweg.
     *
     * Ist erst einmal ein Handy gekoppelt, kommt die Einblendung nie wieder
     * von selbst - der Eintrag im Menue und die Taste P holen sie jederzeit
     * zurueck.
     */
    async beimStart() {
      const daten = await this.holen();
      if (!daten) return;
      this.start = daten.start || 0;
      if (this.start && load(WEGGETIPPT, 0) === this.start) return;
      if (!this.noetig(daten)) return;
      this.fuellen(daten);
      this.offen = true;
      this.hilfeSpaeter(daten);
      $("#pair").classList.add("open");
      this.wache();
    },

    /** Soll die PIN jetzt zu sehen sein?
     *
     * Hier stand einmal die Entscheidung selbst, aus vier Feldern
     * gerechnet. Fall 2 lautete "ist ueberhaupt keine angelernt, zeige sie
     * dauerhaft - das ist der Fall beim Auspacken UND NACH EINEM
     * ABMELDEN". Die Absicht war richtig, die Pruefung nicht: gemessen
     * wurde die Zahl gespeicherter Sitzungen, und die faellt beim Abmelden
     * nicht auf null, solange noch ein zweites Geraet eine Sitzung
     * gespeichert hat. Wer sein Handy abmeldete, stand dann vor einem
     * Fernseher ohne PIN.
     *
     * Die Regel liegt jetzt im Server, wo die Ereignisse anfallen. Siehe
     * pin_fenster und _pin_zeigen() in server.py.
     */
    noetig(daten) {
      // Der Server entscheidet, nicht diese Seite. Frueher rechnete sie es
      // sich hier aus vier Feldern zusammen und sah dabei das Abmelden
      // nicht: Abmelden ist ein Ereignis, kein Zustand. Die Begruendung
      // steht bei pin_fenster in server.py.
      return Boolean(daten.pin_zeigen);
    },

    /** Waehrend des Anlernfensters nachsehen, ob die Anzeige noch noetig ist.
     *
     * Die Entscheidung einmal beim Seitenaufbau zu treffen genuegt nicht:
     * Das Fenster laeuft ab, waehrend die Seite offen steht. Ohne diese
     * Wache bliebe die Nummer bis zum naechsten Neuladen stehen - also
     * womoeglich tagelang.
     *
     * Dass eine Fernbedienung sich meldet, faengt gekoppelt() ab; das kommt
     * ueber die offene Verbindung und braucht kein Nachfragen.
     */
    wache() {
      if (this.wacheTimer) return;
      this.wacheTimer = setInterval(async () => {
        if (!this.offen || this.vonHand) return;
        const daten = await this.holen();
        if (!daten || this.noetig(daten)) return;
        this.schliessen();
        clearInterval(this.wacheTimer);
        this.wacheTimer = null;
      }, 15000);
    },
  };

  /** Zeitpunkt als ISO-Angabe MIT Zeitversatz, etwa 2026-12-20T00:00:00+01:00.
   *
   * toISOString() gaebe UTC mit angehaengtem "Z". Das versteht Python erst
   * ab 3.11 - auf der Box laeuft genau 3.11.2, aber nicht jede Box wird das
   * tun, und ein Zeitversatz ist ohnehin das, was dasteht, wenn man die
   * Adresse im Protokoll liest. Welcher Tag gemeint ist, entscheidet damit
   * der Browser, der die Zeitzone des Zuschauers kennt; der Server rechnet
   * nicht nach.
   */
  function isoMitVersatz(d) {
    const p = (n, b = 2) => String(Math.abs(n)).padStart(b, "0");
    const v = -d.getTimezoneOffset();          // Minuten oestlich von UTC
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
      + `T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
      + `${v < 0 ? "-" : "+"}${p(Math.trunc(Math.abs(v) / 60))}:${p(Math.abs(v) % 60)}`;
  }

  /** Uhrzeit aus einer ISO-Angabe, in Ortszeit. */
  function uhrzeit(iso) {

    try {
      return new Date(iso).toLocaleTimeString("de-DE",
        { hour: "2-digit", minute: "2-digit" });
    } catch (err) { return ""; }
  }

  /** Fremden Text entschaerfen, bevor er ins Markup geht.
   *
   * Die Sendungstitel kommen von einem fremden Server. Ohne das koennte ein
   * praeparierter Titel Markup in die Seite schreiben. */
  function escape(text) {
    return String(text).replace(/[&<>"']/g, (z) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[z]));
  }

  /** Zusatzangaben unter dem Sendernamen: Aufloesung, Dauer oder Fehler. */
  function metaHtml(kanal) {
    const teile = [];
    if (kanal.resolution) {
      const hd = /x(\d+)$/.exec(kanal.resolution);
      const istHd = hd && Number(hd[1]) >= 1080;
      teile.push(`<span class="${istHd ? "hd" : ""}">${kanal.resolution}</span>`);
    }
    if (kanal.status === "dead") {
      teile.push(`<span class="bad">${kanal.error || "nicht erreichbar"}</span>`);
    } else if (kanal.latency_ms) {
      teile.push(`${kanal.latency_ms} ms`);
    }
    return teile.length ? `<span class="cmeta">${teile.join(" · ")}</span>` : "";
  }

  /** Melden, was beim Abspielen wirklich herauskam - und die Zeile richtigstellen.
   *
   * Der Prueflauf ist eine Stichprobe von vorhin, die Wiedergabe ist die
   * Gegenwart. Stand labor14 auf "HTTP 403" und spielt gerade, dann ist die
   * Liste falsch, nicht das Bild.
   *
   * Aufgefrischt wird nur die eine Zeile. Die ganze Liste neu aufzubauen
   * waere einfacher, wuerde aber bei jedem Senderwechsel den Bildlauf
   * verreissen - mitten im Zusehen.
   */
  async function meldeWiedergabe(name, laeuft, fehler) {
    const eintrag = channels.find((c) => c.name === name);
    if (!eintrag) return;
    const warTot = eintrag.status === "dead";
    if (warTot === !laeuft && (laeuft || eintrag.error === fehler)) return;

    eintrag.status = laeuft ? "ok" : "dead";
    eintrag.error = laeuft ? "" : (fehler || "spielt nicht ab");

    const zeile = document.querySelector(`.chan[data-name="${CSS.escape(name)}"]`);
    if (zeile) {
      zeile.classList.toggle("dead", !laeuft);
      const mitte = zeile.querySelector(".cmain");
      if (mitte) {
        mitte.innerHTML = `<span class="cname">${eintrag.name}</span>` + metaHtml(eintrag);
      }
    }
    zahlen.dead = Math.max(0, zahlen.dead + (laeuft ? -1 : 1));
    renderSummary();

    try {
      await fetch("/api/channels/playback", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, ok: laeuft, error: fehler || "" }),
      });
    } catch (err) { /* Anzeige stimmt schon; beim naechsten Mal erneut */ }
  }

  function channelRow(kanal) {
    const zeile = document.createElement("div");
    zeile.className = "chan"
      + (kanal.status === "dead" ? " dead" : "")
      + (kanal.hidden ? " hiddench" : "");
    zeile.dataset.name = kanal.name;

    const mitte = document.createElement("button");
    mitte.className = "cmain";
    mitte.style.cssText = "background:none;border:0;color:inherit;font:inherit;text-align:left;cursor:pointer;padding:0";

    mitte.innerHTML = `<span class="cname">${kanal.name}</span>` + metaHtml(kanal)
                    + Programm.zeileHtml(kanal.name);
    mitte.addEventListener("click", () => {
      // Index in der SICHTBAREN Liste - sonst zeigt der Balken nach
      // dem naechsten Tastendruck woanders hin als auf den Sender,
      // den man gerade angeklickt hat.
      cursor = sichtbare.findIndex((c) => c.name === kanal.name);
      play(kanal.name, kanal.url);
      // Gefunden heisst fertig gesucht. Bliebe der Filter stehen, suchte
      // man beim naechsten Umschalten die uebrigen Sender.
      Suche.schliessen();
    });
    zeile.appendChild(mitte);

    // Nur noch anzeigen, was zutrifft - und nichts, was man treffen kann.
    // Bedient wird ueber das lange Druecken.
    if (kanal.favourite || kanal.hidden) {
      const marke = document.createElement("span");
      marke.className = "cmark";
      marke.textContent = (kanal.favourite ? "★" : "") + (kanal.hidden ? "🚫" : "");
      zeile.appendChild(marke);
    }
    return zeile;
  }

  /** Kennzeichen am Server setzen und Liste auffrischen.
   *
   * `melden` steuert, ob es dazu eine Einblendung gibt.
   */
  async function setFlagRemote(name, feld, wert, melden = false) {
    try {
      const antwort = await fetch("/api/channels/flag", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, field: feld, value: wert }),
      });
      const daten = await antwort.json();
      if (!daten.channels) return;

      if (melden && feld === "hidden" && wert) {
        // Mit Ruecknahme, siehe toast(): einen Sender loszuwerden ist der
        // Griff, den man am ehesten bereut.
        toast(`${name} ausgeblendet`, () => setFlagRemote(name, "hidden", false));
      } else if (melden && feld === "favourite") {
        toast(wert ? `${name} als Favorit gemerkt` : `${name} ist kein Favorit mehr`);
      }
      applyChannels(filterHidden(daten.channels));
    } catch (err) { toast("Änderung fehlgeschlagen"); }
  }

  /* --- Zeilenmenue --------------------------------------------------------
   *
   * Frueher hatte jede der 145 Zeilen zwei Symbole am rechten Rand. Auf dem
   * Touchscreen an der Wand waren das vor allem zwei Knoepfe, die man traf,
   * wenn man eigentlich umschalten wollte - und einer davon blendet den
   * Sender aus. Jetzt gehoert die ganze Zeile dem Umschalten, alles andere
   * kommt beim langen Druecken.
   */

  /** Wie lange die Einblendung ueber dem Bild stehenbleibt.
   *
   * Sechs Sekunden: lang genug, um Titel, Zeit und Folgesendung zu lesen,
   * kurz genug, um nicht im Weg zu stehen. Fernseher liegen zwischen fuenf
   * und acht. */
  const EINBLENDUNG_MS = 6000;

  const HALTEDAUER = 500;     // ms, bis das Menue kommt
  const WACKELN = 12;         // px, die der Finger dabei abweichen darf

  let halteTimer = null, halteStart = null, halteZeile = null;
  let langGedrueckt = false;

  function halteAbbrechen() {
    clearTimeout(halteTimer);
    halteTimer = null;
    halteStart = null;
    if (halteZeile) halteZeile.classList.remove("pressing");
    halteZeile = null;
  }

  function openRowMenu(name) {
    const kanal = channels.find((c) => c.name === name);
    if (!kanal) return;

    $("#row-title").textContent = kanal.name;
    const felder = $("#row-actions");
    felder.innerHTML = "";

    // Was auf diesem Sender gerade laeuft. Steht nichts im Programm, wird
    // eben ab jetzt aufgenommen - ohne Titel, aber es geht.
    const laeuft = Programm.jetzt(kanal.name);

    const eintraege = [
      // Die Wahl gehoert hierher und nicht in eine Voreinstellung: beides
      // ist sinnvoll, nur zu verschiedenen Gelegenheiten. Wer einen Film
      // behalten will, moechte nicht um Mitternacht daran denken, die
      // Aufnahme zu beenden; wer ein Fussballspiel mitschneidet, moechte
      // nicht, dass sie in der Verlaengerung abbricht.
      ...(laeuft ? [{ sym: "⏺", klasse: "rec", text: "Diese Sendung aufnehmen",
                      sub: `${escape(laeuft.title)} – stoppt am Ende von selbst`,
                      tun: () => Aufnahmen.aufnehmen(kanal.name, laeuft, true) }] : []),
      { sym: "⏺", klasse: "rec", text: laeuft ? "Frei aufnehmen" : "Aufnehmen",
        sub: "ab jetzt, bis Sie die Aufnahme beenden",
        tun: () => Aufnahmen.aufnehmen(kanal.name, laeuft, false) },
      { sym: "★",
        text: kanal.favourite ? "Favorit aufheben" : "Als Favorit merken",
        sub: kanal.favourite ? "steht dann nicht mehr ganz oben"
                             : "steht dann ganz oben in der Liste",
        tun: () => setFlagRemote(kanal.name, "favourite", !kanal.favourite, true) },
      { sym: kanal.hidden ? "👁" : "🚫",
        text: kanal.hidden ? "Wieder einblenden" : "Ausblenden",
        sub: kanal.hidden ? "erscheint dann wieder in der Liste"
                          : "verschwindet aus der Liste, bleibt aber erhalten",
        tun: () => setFlagRemote(kanal.name, "hidden", !kanal.hidden, true) },
    ];

    eintraege.forEach((e) => {
      const knopf = document.createElement("button");
      knopf.className = "rowact";
      knopf.innerHTML = `<span class="sym ${e.klasse || ""}">${e.sym}</span>` +
                        `<span>${e.text}<span class="sub">${e.sub}</span></span>`;
      knopf.addEventListener("click", () => { closeRowMenu(); e.tun(); });
      felder.appendChild(knopf);
    });

    $("#row-sheet").classList.add("open");
  }

  function closeRowMenu() { $("#row-sheet").classList.remove("open"); }

  function filterHidden(daten) {
    // Der Server liefert bei Änderungen immer alles mit; hier wird gefiltert,
    // damit die Anzeige der Einstellung "Alle zeigen" folgt.
    if (showHidden) return daten;
    const gruppen = daten.groups
      .map((g) => ({ name: g.name, channels: g.channels.filter((c) => !c.hidden) }))
      .filter((g) => g.channels.length);
    return { ...daten, groups: gruppen,
             count: gruppen.reduce((n, g) => n + g.channels.length, 0) };
  }

  // --- Prüflauf und Import ---------------------------------------------------

  async function startScan() {
    $("#btn-scan").disabled = true;
    try {
      const antwort = await fetch("/api/channels/scan", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: "{}",
      });
      if (!antwort.ok) { toast("Prüflauf läuft bereits"); $("#btn-scan").disabled = false; }
    } catch (err) {
      toast("Prüflauf nicht startbar");
      $("#btn-scan").disabled = false;
    }
  }

  /** Suchlauf ueber Antenne oder Kabel - auf dem Fernseher mitlesbar.
   *
   * Dieselbe Leiste wie beim Prueflauf der Stroeme, und aus demselben
   * Grund: Wer am Geraet steht, soll sehen, was es tut. Beim DVB-Suchlauf
   * wiegt das sogar schwerer - dort richtet jemand womoeglich gerade die
   * Antenne aus, und genau dabei braucht er die Guete jeder Frequenz vor
   * Augen. Auf dem Handy nuetzt sie ihm nichts, wenn er hinter dem
   * Fernseher kniet.
   *
   * Angezeigt wird deshalb nicht nur ein Fortschritt, sondern zu jeder
   * eingerasteten Frequenz das Urteil: gut, grenzwertig, zu schwach.
   */
  function dvbProgress(msg) {
    const bar = $("#scanbar");
    if (msg.phase === "start") {
      bar.classList.add("on");
      $("#scanfill").style.width = "0%";
      $("#scantext").textContent = "Frequenzen werden gemessen…";
      return;
    }
    if (msg.phase === "messen") {
      $("#scanfill").style.width = Math.round(msg.nr / msg.total * 100) + "%";
      // Kurzfassung, nicht der ganze Satz: der Balken ist 22 Pixel hoch
      // und wird aus drei Metern angesehen.
      const guete = (msg.cn || 0).toFixed(1).replace(".", ",");
      $("#scantext").textContent = msg.lock
        ? `${msg.mhz} MHz · ${guete} dB · ${msg.kurz || ""}`
        : `${msg.nr} / ${msg.total} · ${msg.mhz} MHz`;
      return;
    }
    if (msg.phase === "done") {
      $("#scanfill").style.width = "100%";
      if (msg.channels) applyChannels(filterHidden(msg.channels));
      if (msg.hinweis) {
        $("#scantext").textContent = msg.hinweis_kurz || msg.hinweis;
        toast(msg.hinweis_kurz || msg.hinweis);
      } else {
        $("#scantext").textContent =
          `${msg.gefunden} Sender gefunden, ${msg.uebernommen} neu`;
        toast(`${msg.uebernommen} Sender in die Liste aufgenommen`);
      }
      // Laenger stehen lassen als beim Prueflauf: ein Hinweis zur Antenne
      // will gelesen werden, und wer gerade danebensteht, braucht Zeit.
      setTimeout(() => bar.classList.remove("on"), 15000);
    }
  }

  function scanProgress(msg) {
    const bar = $("#scanbar");
    if (msg.phase === "start") {
      bar.classList.add("on");
      $("#scanfill").style.width = "0%";
      $("#scantext").textContent = "Prüflauf läuft…";
      return;
    }
    if (msg.phase === "progress") {
      const anteil = Math.round(msg.done / msg.total * 100);
      $("#scanfill").style.width = anteil + "%";
      $("#scantext").textContent = `${msg.done} / ${msg.total} – ${msg.name}`;
      return;
    }
    if (msg.phase === "done") {
      $("#scanfill").style.width = "100%";
      $("#scantext").textContent = `${msg.ok} erreichbar, ${msg.dead} tot (${msg.duration}s)`;
      $("#btn-scan").disabled = false;
      if (msg.channels) applyChannels(filterHidden(msg.channels));
      toast(`Prüflauf fertig: ${msg.ok} von ${msg.total} erreichbar`);
      setTimeout(() => bar.classList.remove("on"), 6000);
    }
  }

  async function runImport() {
    const url = $("#import-url").value.trim();
    const text = $("#import-text").value.trim();
    const gruppe = $("#import-group").value.trim();
    const ergebnis = $("#import-result");

    const name = $("#import-name").value.trim();

    if (!url && !text) {
      ergebnis.className = "bad";
      ergebnis.textContent = "Adresse oder Playlist-Inhalt angeben.";
      return;
    }

    ergebnis.className = ""; ergebnis.textContent = "Wird gelesen…";
    try {
      const antwort = await fetch("/api/channels/import", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: url || undefined, text: text || undefined,
          group: gruppe, name: name || undefined,
        }),
      });
      const daten = await antwort.json();
      if (daten.error) {
        ergebnis.className = "bad"; ergebnis.textContent = daten.error; return;
      }

      if (daten.single) {
        // Es war die Adresse eines einzelnen Senders, keine Senderliste.
        ergebnis.className = daten.added ? "ok" : "";
        ergebnis.textContent = daten.message || "Als einzelner Sender aufgenommen.";
      } else if (!daten.found) {
        // Frueher stand hier stumm "0 neu, 0 gefunden", ohne zu sagen woran es lag.
        ergebnis.className = "bad";
        ergebnis.textContent = "Darin stand kein Sender. Ist das wirklich eine "
          + "Senderliste? Die Adresse eines einzelnen Streams wird ebenfalls "
          + "angenommen.";
      } else {
        ergebnis.className = "ok";
        ergebnis.textContent = `${daten.added} neu übernommen, ${daten.skipped} waren `
          + `schon da (${daten.found} in der Liste gefunden).`;
      }
      if (daten.channels) applyChannels(filterHidden(daten.channels));
    } catch (err) {
      ergebnis.className = "bad"; ergebnis.textContent = "Einlesen fehlgeschlagen.";
    }
  }

  // --- Verbindung zum Server -------------------------------------------------

  const Link = {
    ws: null,
    retry: 0,
    retryTimer: null,

    connect() {
      // Nur eine Verbindung gleichzeitig - siehe gleichnamige Stelle in
      // remote.js. Parallele Wiederholungsketten treiben den Browser sonst
      // in "Insufficient resources", und danach verbindet sich nichts mehr.
      if (this.ws && (this.ws.readyState === WebSocket.CONNECTING ||
                      this.ws.readyState === WebSocket.OPEN)) return;
      clearTimeout(this.retryTimer);
      this.retryTimer = null;

      const scheme = location.protocol === "https:" ? "wss:" : "ws:";
      let ws;
      try { ws = new WebSocket(`${scheme}//${location.host}/ws/tv`); }
      catch (err) { this.scheduleRetry(); return; }
      this.ws = ws;

      ws.onopen = () => {
        this.retry = 0;
        clearTimeout(this.retryTimer);
        this.retryTimer = null;
        /* Noch gruen zu werden waere gelogen: Diese Verbindung ist die
           der Portalseite zum Server, nicht die einer Fernbedienung. Bis
           der Server sagt, wie viele verbunden sind - und das tut er
           sofort nach dem Verbinden -, steht der Punkt auf gelb. */
        punktSetzen(null);
        // Melden, was diese Fassung kann. Der Server weiss sonst nicht, ob
        // ein Befehl hier ueberhaupt ankommt, und schickt ihn ins Leere.
        this.send({ t: "hello", actions: koennen() });
        if (current) this.send({ t: "playing", name: current });
      };

      ws.onmessage = (event) => {
        let msg;
        try { msg = JSON.parse(event.data); } catch (err) { return; }
        if (msg.t === "play") play(msg.name, msg.url);
        else if (msg.t === "scan") scanProgress(msg);
        else if (msg.t === "dvb-scan") dvbProgress(msg);
        else if (msg.t === "channels") loadChannels();
        else if (msg.t === "paired") {
          Kopplung.gekoppelt(msg.remotes);
          punktSetzen(msg.remotes);
        }
        else if (msg.t === "abgemeldet") Kopplung.zeigenWennNoetig();
        /* Jemand steht vor der Anmeldeseite und hat dort auf "PIN am
           Fernseher zeigen" getippt. Derselbe Ablauf wie nach dem
           Abmelden - nachsehen, ob die Anzeige noetig ist, und sie
           dann oeffnen. Deshalb heisst die Funktion nicht mehr
           nachAbmelden(): der Anlass ist ihr gleich. */
        else if (msg.t === "pin-zeigen") Kopplung.zeigenWennNoetig();
        else if (msg.t === "volume") lautstaerkeZeigen(msg.level, msg.muted);
        /* Eine vorgemerkte Sendung faengt gleich an.
         *
         * Gezaehlt hat der Server, nicht diese Seite - siehe erinnerung.py.
         * Umgeschaltet wird gegebenenfalls spaeter und ebenfalls von dort,
         * als gewoehnliches "play". Hier wird nur sichtbar gemacht. */
        else if (msg.t === "erinnerung") {
          Wecker.zeigen(msg);
          // Die Plakette in der Uebersicht gehoert nachgezogen: der Server
          // hat den Eintrag soeben auf "gemeldet" gesetzt.
          Erinnerungen.pruefen();
        }

        else if (msg.t === "tote") { toteZeigen = Boolean(msg.on); renderChannels(); }
        else if (msg.t === "zeitversetzung") {
          /* Der Entertain-Modus wurde umgelegt.
           *
           * Den laufenden Sender NEU starten, nicht bis zum naechsten
           * Senderwechsel warten: Wer den Schalter umlegt, will wissen,
           * ob er gegriffen hat. Bliebe das Bild unveraendert, waere die
           * einzige Rueckmeldung ein Haken in den Einstellungen - und
           * beim naechsten Zappen ginge dann unerklaert das Bild fuer
           * Sekunden weg.
           *
           * Nur bei echter Aenderung: der Server schickt den Stand auch,
           * wenn sich nur der Speicherort geaendert hat, und dafuer
           * braucht niemand ein schwarzes Bild. */
          const vorher = zeitversetzung;
          zeitversetzung = Boolean(msg.an);
          if (vorher !== zeitversetzung && current) {
            const e = channels.find((c) => c.name === current);
            if (e) play(e.name, e.url);
          }
        }
        /* "ruhe-stand" ist die Meldung des Servers ueber den Zustand.
           Der BEFEHL heisst "ruhe" und muss weiter unten bei
           actions[msg.t] ankommen - haetten beide denselben Namen,
           faengt diese Zeile den Befehl ab und der Knopf ist tot. */
        else if (msg.t === "hotspot") Hotspot.anwenden(msg);
        else if (msg.t === "ruhe-stand") ruheAnwenden(msg.on);
        /* Der Vorhalt ist gestorben, das Bild laeuft weiter.
         *
         * Hier wird ausdruecklich NICHT umgeschaltet - das Bild kommt ja
         * unmittelbar vom Sendernetz und ist in Ordnung. Nachbestellt
         * wird nur der Ruecklauf, und das still: der Zuschauer ruft ihn
         * in diesem Moment nicht ab, also braucht er auch keinen
         * Hinweis. Die paar Sekunden Pause verhindern, dass einer
         * abgewiesenen Verbindung sofort dieselbe Bitte folgt. */
        else if (msg.t === "vorhalt-weg") {
          if (msg.name && msg.name === current && zeitversetzung) {
            vorhalt = { name: "", ziel: "" };
            lebenszeichenStoppen();
            const meins = generation;
            setTimeout(() => {
              if (meins === generation && !schlaeft) vorhaltBestellen(current);
            }, 5000);
          }
        }
        else if (actions[msg.t]) actions[msg.t]();
      };

      ws.onclose = () => {
        if (this.ws !== ws) return;      // spaetes onclose einer alten Verbindung
        this.ws = null;
        dot.className = "off";
        linkstate.classList.remove("ok");   // Stoerung: Text wieder her
        stateLabel.textContent = "Portal getrennt";
        this.scheduleRetry();
      };
    },

    /** Dem Server sagen, was diese Seite gerade kann.
     *
     * Darf jederzeit erneut gesendet werden - der Server ueberschreibt die
     * gemerkte Liste damit. Genau davon lebt die Sonderrolle von Links und
     * Rechts: sie gelten nur, solange die Programmuebersicht offen ist.
     */
    faehigkeitenMelden() {
      this.send({ t: "hello", actions: koennen() });
    },

    scheduleRetry() {
      if (this.retryTimer) return;       // genau ein Zeitgeber
      const delay = Math.min(5000, 400 * Math.pow(1.6, this.retry++));
      this.retryTimer = setTimeout(() => {
        this.retryTimer = null;
        this.connect();
      }, delay);
    },

    send(payload) {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        try { this.ws.send(JSON.stringify(payload)); } catch (err) { /* egal */ }
      }
    },
  };

  /* --- Dialoge mit der Fernbedienung bedienen --------------------------------
   *
   * Jedes Fenster mit Knoepfen soll ohne Touchscreen benutzbar sein: mit den
   * Pfeiltasten den Knopf waehlen, mit OK bestaetigen. Am Surface an der Wand
   * ist das der Normalfall - dort liegt die Fernbedienung auf dem Sofa, und
   * aufstehen ist keine Bedienung.
   *
   * Alle vier Pfeiltasten wandern einen Schritt vor oder zurueck, nicht nach
   * Himmelsrichtung. Grund: manche Fenster reihen ihre Knoepfe nebeneinander
   * (Schliessen, Aufnehmen, Einschalten), andere untereinander (das Menue
   * hinter dem Punkt). Wer die Richtung nach Geometrie auswertet, muss beide
   * Faelle raten; ein Schritt vor und zurueck stimmt in beiden.
   *
   * Der Rahmen ist der Fokus des Browsers - kein zweiter Zustand, den man
   * mitfuehren muesste, und Tabulator und Maus arbeiten damit sofort mit.
   */
  const Dialoge = {
    offen() { return document.querySelector(".sheet.open"); },

    /** Was man in diesem Fenster ansteuern kann, in der Reihenfolge, in der
     *  es dasteht. Unsichtbares zaehlt nicht mit - der Knopf "Datei
     *  loeschen" etwa wird ausgeblendet, wenn es keine Datei gibt. */
    ziele(fenster) {
      return [...fenster.querySelectorAll(
        "button, input:not([type=hidden]), select, textarea, [href]")]
        .filter((e) => !e.disabled && e.offsetParent !== null);
    },

    wandern(schritt) {
      const fenster = this.offen();
      if (!fenster) return false;
      const liste = this.ziele(fenster);
      if (!liste.length) return false;
      const jetzt = liste.indexOf(document.activeElement);
      const neu = jetzt < 0
        ? (schritt > 0 ? 0 : liste.length - 1)
        : (jetzt + schritt + liste.length) % liste.length;
      liste[neu].focus();
      return true;
    },

    bestaetigen() {
      const fenster = this.offen();
      if (!fenster) return false;
      const ziel = document.activeElement;
      if (!ziel || !this.ziele(fenster).includes(ziel)) return false;
      // Texteingaben nimmt OK nicht an - dort waere ein Klick sinnlos.
      if (ziel.matches("input[type=text], input[type=search], textarea")) return true;
      ziel.click();
      return true;
    },

    /** Beim Oeffnen gleich auf den wahrscheinlichsten Knopf zeigen.
     *
     * Sonst muesste man erst blind eine Pfeiltaste druecken, um ueberhaupt
     * einen Rahmen zu sehen.
     *
     * Zwei Bauarten, zwei Regeln:
     *
     *   Listenfenster - das Menue hinter dem Punkt, das Zeilenmenue -
     *   beginnen beim ersten Eintrag. Der hervorgehobene Knopf ist dort
     *   "Schliessen", und darauf zu starten waere die Einladung, das
     *   Fenster gleich wieder zuzumachen.
     *
     *   Knopfleisten beginnen beim hervorgehobenen Knopf: im
     *   Sendungsfenster "Einschalten", beim Loeschen "Abbrechen" - also
     *   jeweils der, den man meistens will, und beim Loeschen zusaetzlich
     *   der harmloseste.
     */
    aufwecken(fenster) {
      const liste = this.ziele(fenster);
      if (!liste.length) return;
      const erster = fenster.querySelector(".appact:not([disabled])");
      const vorzug = erster || fenster.querySelector(".btn-ok:not([disabled])");
      (vorzug && liste.includes(vorzug) ? vorzug : liste[0]).focus();
    },

    /** Auf- und Zugehen beobachten, statt jede Oeffnungsstelle anzufassen.
     *
     * Die Fenster werden an einem guten Dutzend Stellen geoeffnet, immer
     * durch Setzen der Klasse "open". Ein Beobachter faengt sie alle - auch
     * die, die spaeter dazukommen.
     */
    beobachten() {
      const wache = new MutationObserver((meldungen) => {
        meldungen.forEach((m) => {
          const fenster = m.target;
          if (fenster.classList.contains("open")) this.aufwecken(fenster);
          // Der Server muss wissen, ob die Pfeiltasten gerade hierher
          // gehoeren oder ans Betriebssystem.
          Link.faehigkeitenMelden();
        });
      });
      document.querySelectorAll(".sheet").forEach((f) =>
        wache.observe(f, { attributes: true, attributeFilter: ["class"] }));
    },
  };

  /** Welche Befehle diese Seite entgegennimmt.
   *
   * Links und Rechts nur bei offener Programmuebersicht. Lehnt der Server
   * einen Befehl ab, schickt die Fernbedienung ihre Ersatztaste ans
   * Betriebssystem - und genau so sollen die Pfeiltasten wirken, wenn eine
   * Fremd-App vorn ist.
   */
  function koennen() {
    const liste = Object.keys(actions).filter(
      (a) => a !== "left" && a !== "right");
    if (Uebersicht.offen || Dialoge.offen()) liste.push("left", "right");
    return liste;
  }

  // --- Bedienelemente --------------------------------------------------------

  // Erster Tipp aufs Bild hebt die Ton- bzw. Wiedergabesperre auf.
  //
  // Ausdruecklich nur dann, wenn der Hinweis sichtbar ist - also wirklich
  // gesperrt wurde. Ohne diese Bedingung waere die Stummschalttaste der
  // eingebauten Bedienelemente kaputt: der Klick darauf schaltet stumm, das
  // Ereignis steigt zur Buehne auf, und hier wuerde es sofort wieder
  // aufgehoben.
  $("#stage").addEventListener("click", (e) => {
    if (e.target.closest("#handle")) return;

    // Ohne Griff gibt es sonst keinen Weg zurueck. Am Geraet an der Wand
    // liegt oft gar keine Fernbedienung in Reichweite; ein Zustand, aus dem
    // nur das Handy herausfuehrt, waere dort eine Falle.
    if (document.body.classList.contains("nohandle")) {
      setHandle(true);
      return;
    }

    if (!$("#tapstart").classList.contains("show")) return;

    automatischStumm = false;
    tonGewuenscht = true;
    store("pluggytv.tonGewuenscht", true);
    video.muted = false;
    video.play().then(() => {
      $("#tapstart").classList.remove("show");
      overlay(current || "TV", "Ton an");
    }).catch(() => {});
  });

  $("#handle").addEventListener("click", () => actions.sidebar());

  /* --- Selbstauffrischung --------------------------------------------------
   *
   * Eine offene Seite merkt nicht, dass der Server inzwischen neuere Dateien
   * hat. Ein geladenes Skript tauscht sich nicht aus, auch bei "no-cache"
   * nicht - gefragt wird nur beim Laden. Am Surface an der Wand laeuft die
   * Seite tagelang; dort faellt das nie auf. Es sieht dann so aus, als sei
   * eine Aenderung wirkungslos, und man sucht den Fehler an der falschen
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
    pruefen();
  }

  // Beim Portal mit Ansage: es laeuft ein Bild, und das bricht kurz ab. Der
  // zuletzt gesehene Sender startet danach von selbst wieder.
  versionsWache(() => overlay(current || "TV", "Neue Fassung – wird geladen"));
  StockWache.start();
  Programm.start();
  Aufnahmen.punktWache();
  Erinnerungen.wache();

  Dialoge.beobachten();
  Kopplung.beimStart();

  if (load("pluggytv.collapsed", false)) document.body.classList.add("collapsed");
  if (load("pluggytv.nohandle", false)) document.body.classList.add("nohandle");

  /* Verlaesst der Browser das Vollbild, kommt der Griff zurueck - die Liste
   * nicht.
   *
   * Vorher wurde hier die ganze Senderliste wieder eingeblendet. Das war als
   * Rettungsleine gedacht: wer mit Esc aus dem Vollbild geht, soll nicht vor
   * einem Bild ohne jede Bedienung stehen. Es hat aber mehr genommen als
   * gegeben, denn "fullscreenchange" feuert bei JEDEM Verlassen - auch wenn
   * bloss ein anderes Fenster den Fokus nimmt. Wer die Liste per
   * Fernbedienung weggeschaltet hatte, sah sie kurz darauf von selbst
   * zurueckkommen, ohne etwas gedrueckt zu haben. Seit das Portal ohnehin im
   * Vollbild startet, passiert das staendig.
   *
   * Der Griff allein erfuellt denselben Zweck: er ist der Weg zurueck, und
   * er nimmt keine Entscheidung zurueck, die der Anwender getroffen hat. */
  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement) setHandle(true);
  });

  $("#filter").addEventListener("input", renderChannels);

  /* --- Menue hinter dem Punkt ----------------------------------------------
   *
   * Jede Zeile macht das Menue wieder zu. Offen zu bleiben klingt zunaechst
   * hilfreich - man saehe den Schalter umspringen -, aber der abgedunkelte
   * Grund verdeckt genau das, worauf sich die Zeile auswirkt: das Bild bei
   * den Untertiteln, die Liste bei den ausgeblendeten Sendern. Zu heisst
   * hier also: hinsehen koennen.
   */
  $("#btn-more").addEventListener("click", () => {
    if (Suche.offen) Suche.schliessen();
    else $("#more").classList.add("open");
  });
  $("#more-zu").addEventListener("click", () => $("#more").classList.remove("open"));
  $("#more").addEventListener("click", (e) => {
    if (e.target.id === "more") { $("#more").classList.remove("open"); return; }
    // Der eigene Zuhoerer des Knopfes ist hier schon gelaufen - dies
    // bubbelt danach.
    if (e.target.closest(".appact")) $("#more").classList.remove("open");
  });

  /* --- Suchfeld: kommt auf Zuruf, geht von selbst --------------------------
   *
   * Dauerhaft stand es fuer 52 Pixel im Weg, obwohl bei 144 Sendern in
   * Gruppen meist gescrollt und nicht gesucht wird. Wer sucht, will es
   * ausserdem sofort beschriftet haben - deshalb wandert der Finger gleich
   * mit hinein.
   */
  $("#btn-suchen").addEventListener("click", () => Suche.oeffnen());
  $("#filter").addEventListener("keydown", (e) => {
    if (e.key === "Escape") Suche.schliessen();
  });
  $("#btn-pair").addEventListener("click", () => Kopplung.umschalten());
  $("#pair-zu").addEventListener("click", () => Kopplung.schliessen());
  $("#pair").addEventListener("click", (e) => {
    if (e.target.id === "pair") Kopplung.schliessen();
  });

  $("#btn-guide").addEventListener("click", () => Uebersicht.oeffnen());
  $("#guide-zu").addEventListener("click", () => Uebersicht.schliessen());
  $("#btn-rec").addEventListener("click", () => Aufnahmen.oeffnen());
  // Zwei Knoepfe, zwei Absichten. Der obere endet mit der Sendung, der
  // untere laeuft, bis jemand ihn beendet. Frueher gab es nur einen, und
  // der konnte beides nicht auseinanderhalten.
  $("#rec-frei").addEventListener("click", async () => {
    await Aufnahmen.aufnehmen(current, Programm.jetzt(current), false);
    Aufnahmen.schliessen();
    Aufnahmen.punktPruefen();
  });
  $("#rec-jetzt").addEventListener("click", async () => {
    await Aufnahmen.aufnehmen(current, Programm.jetzt(current), true);
    // Aus dem Weg gehen: wer auf Aufnahme drueckt, will weitersehen, nicht
    // eine Liste anstarren. Der rote Punkt oben links bleibt als Beleg,
    // dass es laeuft, und fuehrt zurueck.
    Aufnahmen.schliessen();
    Aufnahmen.punktPruefen();
  });
  $("#del-nein").addEventListener("click", () => {
    $("#del").classList.remove("open");
    Aufnahmen.zuLoeschen = null;
  });
  $("#del-liste").addEventListener("click", () => Aufnahmen.wirklichEntfernen(false));
  $("#del-datei").addEventListener("click", () => Aufnahmen.wirklichEntfernen(true));
  $("#del").addEventListener("click", (e) => {
    if (e.target.id === "del") {
      $("#del").classList.remove("open");
      Aufnahmen.zuLoeschen = null;
    }
  });

  $("#recdot").addEventListener("click", () => Aufnahmen.oeffnen());
  $("#recs-zu").addEventListener("click", () => Aufnahmen.schliessen());
  $("#recs-waehlen").addEventListener("click", () => Aufnahmen.ordnerWaehlen());
  $("#recs-uebernehmen").addEventListener("click", () => Aufnahmen.ordnerSetzen());
  $("#recs").addEventListener("click", (e) => {
    if (e.target.id === "recs") Aufnahmen.schliessen();
  });

  $("#detail-zu").addEventListener("click", () => Detail.schliessen());
  $("#detail").addEventListener("click", (e) => {
    if (e.target.id === "detail") Detail.schliessen();
  });
  $("#detail-an").addEventListener("click", () => {
    Detail.schliessen();
    Uebersicht.schliessen();
    if (Detail.kanal) play(Detail.kanal.name, Detail.kanal.url);
  });
  $("#detail-rec").addEventListener("click", () => {
    if (Detail.kanal) {
      Aufnahmen.aufnehmen(Detail.kanal.name, Detail.sendung)
        .then(() => Aufnahmen.punktPruefen());
    }
    Detail.schliessen();
  });
  // Beide Knoepfe fuehren in dieselbe Hand: liegt schon eine Erinnerung vor,
  // streicht jeder von beiden sie - und sichtbar ist dann ohnehin nur einer.
  $("#detail-merk").addEventListener("click", () => Detail.merken(false));
  $("#detail-merk-um").addEventListener("click", () => Detail.merken(true));
  // Ein Tipp auf die Erinnerung nimmt sie weg. Sie steht sonst eine Minute,
  // und wer sie gelesen hat, will nicht warten.
  $("#wecker").addEventListener("click", () => Wecker.verbergen());


  $("#guide-enger").addEventListener("click", () => Uebersicht.massstab(-1));
  $("#guide-weiter").addEventListener("click", () => Uebersicht.massstab(+1));
  $("#btn-scan").addEventListener("click", startScan);
  $("#btn-subs").addEventListener("click", () => Subtitles.toggle());
  $("#btn-showhidden").addEventListener("click", (e) => {
    showHidden = !showHidden;
    e.currentTarget.classList.toggle("on", showHidden);
    loadChannels();
  });

  $("#btn-import").addEventListener("click", () => $("#import-sheet").classList.add("open"));
  $("#import-cancel").addEventListener("click", () => $("#import-sheet").classList.remove("open"));
  $("#import-go").addEventListener("click", runImport);
  /* --- Langes Druecken ----------------------------------------------------
   *
   * An der Liste selbst, nicht an jeder Zeile: bei 145 Sendern waeren das
   * sonst hunderte Zuhoerer, die bei jedem Neuaufbau der Liste neu haengen.
   *
   * Der Finger darf dabei nicht wandern - sonst waere jedes Wischen durch
   * die Liste ein langes Druecken. Deshalb WACKELN als Toleranz und
   * pointercancel als Abbruch: genau das schickt der Browser, wenn er die
   * Geste als Bildlauf uebernimmt.
   */
  const liste = $("#channel-list");

  liste.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    const zeile = e.target.closest(".chan");
    if (!zeile) return;

    langGedrueckt = false;
    halteZeile = zeile;
    halteStart = { x: e.clientX, y: e.clientY };
    zeile.classList.add("pressing");

    halteTimer = setTimeout(() => {
      const name = zeile.dataset.name;
      langGedrueckt = true;               // den folgenden Klick verschlucken
      halteAbbrechen();
      if (navigator.vibrate) navigator.vibrate(12);
      openRowMenu(name);
    }, HALTEDAUER);
  });

  liste.addEventListener("pointermove", (e) => {
    if (!halteStart) return;
    if (Math.abs(e.clientX - halteStart.x) > WACKELN ||
        Math.abs(e.clientY - halteStart.y) > WACKELN) halteAbbrechen();
  });

  ["pointerup", "pointercancel", "pointerleave"].forEach((art) =>
    liste.addEventListener(art, halteAbbrechen));
  liste.addEventListener("scroll", halteAbbrechen, { passive: true });

  // Rechtsklick am Schreibtisch fuehrt zum selben Menue - und das des
  // Browsers bleibt weg, sonst erschienen beim Halten zwei uebereinander.
  liste.addEventListener("contextmenu", (e) => {
    const zeile = e.target.closest(".chan");
    if (!zeile) return;
    e.preventDefault();
    halteAbbrechen();
    openRowMenu(zeile.dataset.name);
  });

  // Der Klick nach einem langen Druecken darf nicht auch noch umschalten.
  liste.addEventListener("click", (e) => {
    if (!langGedrueckt) return;
    langGedrueckt = false;
    e.preventDefault();
    e.stopPropagation();
  }, true);

  $("#row-cancel").addEventListener("click", closeRowMenu);
  $("#row-sheet").addEventListener("click", (e) => {
    if (e.target.id === "row-sheet") closeRowMenu();
  });

  $("#import-sheet").addEventListener("click", (e) => {
    if (e.target.id === "import-sheet") e.currentTarget.classList.remove("open");
  });

  // Tastatur am Surface - wie im alten Portal
  document.addEventListener("keydown", (e) => {
    if (e.target.matches("input, textarea")) return;

    // Steht ein Dialog offen, gehoeren die Tasten ihm. Sonst schaltete die
    // Pfeiltaste hinter dem Zeilenmenue weiter und man aendert die Kennung
    // eines ganz anderen Senders.
    if (e.key === "Escape" && Uebersicht.offen) {
      e.preventDefault();
      Uebersicht.schliessen();
      return;
    }

    // In der Uebersicht gehoeren die Pfeiltasten dem Raster. Ein offener
    // Dialog geht vor - der Fall wird gleich darunter behandelt.
    if (Uebersicht.offen && !document.querySelector(".sheet.open")) {
      const wandern = {
        ArrowLeft: () => Uebersicht.seitwaerts(-1),
        ArrowRight: () => Uebersicht.seitwaerts(+1),
        ArrowUp: () => Uebersicht.senkrecht(-1),
        ArrowDown: () => Uebersicht.senkrecht(+1),
        Enter: () => Uebersicht.bestaetigen(),
        // Der Massstab direkt, ohne den Weg ueber die Kopfzeile. Wer
        // eine Tastatur am Geraet hat, erwartet Plus und Minus - und
        // "=" liegt auf einer amerikanischen Tastatur dort, wo hier
        // das Plus sitzt.
        "+": () => Uebersicht.massstab(+1),
        "=": () => Uebersicht.massstab(+1),
        "-": () => Uebersicht.massstab(-1),
      }[e.key];
      if (wandern) { e.preventDefault(); wandern(); return; }
    }

    const offen = document.querySelector(".sheet.open");
    if (offen) {
      const wandern = { ArrowLeft: -1, ArrowUp: -1,
                        ArrowRight: +1, ArrowDown: +1 }[e.key];
      if (wandern) { e.preventDefault(); Dialoge.wandern(wandern); return; }
      if (e.key === "Enter") { e.preventDefault(); Dialoge.bestaetigen(); return; }
      if (e.key === "Escape") {
        e.preventDefault();
        if (offen.id === "pair") Kopplung.schliessen();
        else offen.classList.remove("open");
      }
      return;
    }

    switch (e.key) {
      case " ":         e.preventDefault(); actions.playpause(); break;
      case "f": case "F": actions.fullscreen(); break;
      case "m": case "M": actions.mute(); break;
      case "t": case "T": actions.tonneu(); break;      // Ton neu aufsetzen
      case "s": case "S": Subtitles.toggle(); break;     // der CC-Knopf
      case "g": case "G": actions.guide(); break;       // Programmuebersicht
      case "i": case "I": actions.info(); break;        // Was laeuft gerade?
      case "r": case "R": actions.record(); break;      // sofort mitschneiden
      case "p": case "P": actions.pairing(); break;     // Handy verbinden
      case "ArrowDown": e.preventDefault(); step(+1); break;
      case "ArrowUp":   e.preventDefault(); step(-1); break;
      case "Enter":     e.preventDefault(); enter(); break;
    }
  });

  // --- Start -----------------------------------------------------------------

  (async () => {
    await loadChannels();

    // Es laeuft IMMER sofort ein Sender - das Portal soll nach dem Hochfahren
    // Fernsehen zeigen, keine Startseite. Bevorzugt der zuletzt gesehene;
    // beim allerersten Mal der erste der Liste, so wie im alten Portal.
    const zuletzt = load("pluggytv.lastChannel", "");
    let start = channels.find((c) => c.name === zuletzt);
    if (!start) {
      // Tote Sender ueberspringen - sonst startet das Portal ins Schwarze.
      start = channels.find((c) => c.status !== "dead") || channels[0];
    }
    /* Kommt die Seite waehrend der Ruhe hoch - etwa weil der Server
       neu gestartet hat -, soll sie nicht ins Dunkle hineinspielen.
       Der Zustand liegt beim Server, nicht in der Seite: eine
       Markierungsdatei ueberlebt den Neustart, eine Variable nicht. */
    try {
      const antwort = await fetch("/api/ruhe", { credentials: "same-origin" });
      const stand = await antwort.json();
      // Kein "let": das ist die Variable von oben, die ruheAnwenden
      // liest. Eine eigene hier wuerde sie verdecken, und der
      // Startzustand kaeme nie dort an.
      schlaeft = Boolean(stand && stand.on);
    } catch (err) { /* keine Auskunft - dann eben fernsehen */ }

    if (start) {
      cursor = sichtbare.findIndex((c) => c.name === start.name);
      if (schlaeft) {
        current = start.name;
        markPlaying(start.name);
        document.body.classList.add("ruhe");
      } else {
        play(start.name, start.url);
      }
    }
    Link.connect();
  })();
})();
