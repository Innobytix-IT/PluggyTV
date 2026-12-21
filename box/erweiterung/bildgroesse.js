/* Beim Start einer Wiedergabe vier Sekunden lang zeigen, wie gross das
 * Bild ist - in den Fremd-Apps, also Netflix, Disney+, Prime Video,
 * waipu.tv, Joyn und den Mediatheken.
 *
 * WARUM ES DIESE ERWEITERUNG UEBERHAUPT GIBT
 *
 * Im Fernsehportal macht tv.js dasselbe. Die Fremd-Apps laufen aber in
 * einem eigenen Chrome-Fenster mit eigenem Profil; das Portal sieht sie
 * nicht, und sie sehen das Portal nicht. Von aussen an ihren Inhalt zu
 * kommen ginge nur ueber einen offenen Debug-Anschluss - und der gaebe
 * jedem Prozess auf der Box Zugriff auf die angemeldeten Konten des
 * Anwenders. Eine Erweiterung laeuft stattdessen IN der Seite und
 * braucht dafuer gar nichts zu oeffnen.
 *
 * Eingebracht wird sie ueber die Chrome-Richtlinie, nicht ueber
 * --load-extension: diesen Schalter hat Google ab Chrome 137 aus den
 * eigenen Builds entfernt (gemessen an Chrome 155 auf der Box - er wird
 * stillschweigend ignoriert).
 *
 * DIE VORSCHAU-FALLE
 *
 * Netflix spielt auf der Uebersichtsseite laufend stumme Vorschauen ab,
 * jede davon ein video-Element mit eigener Groesse. Ohne Schranke kaeme
 * die Einblendung im Sekundentakt. Darum wird nur gemeldet, was den
 * Bildschirm auch wirklich ausfuellt - siehe GROSS_GENUG.
 */
(function () {
  "use strict";

  /* AUF UNSEREN EIGENEN SEITEN NICHTS TUN.
   *
   * Die Chrome-Richtlinie gilt SYSTEMWEIT, nicht nur fuer das
   * Kioskprofil der Fremd-Apps. Die Erweiterung laeuft damit auch im
   * Fernsehportal und in der Fernbedienung - und dort gibt es die
   * Einblendung schon. Der Anwender hat es am 21.12.2026 gesehen: zwei
   * Kaesten oben links uebereinander, der untere nicht mehr lesbar.
   *
   * Erkannt wird die eigene Seite an der Marke, die der Server in jede
   * Seite schreibt - nicht an der Adresse. Das Portal ist unter
   * mehreren Namen erreichbar (127.0.0.1, pluggytv.local, die
   * LAN-Adresse), und eine Liste davon waere irgendwann unvollstaendig.
   */
  if (document.querySelector('meta[name="pluggytv-assets"]')) return;

  //: Wie lange die Einblendung steht. Dasselbe wie im Portal.
  var VIER_SEKUNDEN = 4000;

  //: Anteil des Fensters, den das Bild mindestens bedecken muss, damit es
  //: als "die Wiedergabe" gilt und nicht als Vorschaukaestchen. 0,6 ist
  //: grosszuegig genug fuer Spieler mit Rand und eng genug, um die
  //: Kacheln der Netflix-Uebersicht auszuschliessen.
  var GROSS_GENUG = 0.6;

  //: Spielt ein Bild weniger lang, war es keine Wiedergabe. Schuetzt vor
  //: Werbeeinspielern, die kurz gross werden.
  var MINDESTENS_MS = 1200;

  var kasten = null;
  var frist = null;

  /** Benennung zu einer Bildgroesse.
   *
   * Wortgleich mit tv.js im Portal - wer von Joyn auf einen DVB-Sender
   * wechselt, soll dieselbe Sprache lesen. Die Breite zaehlt mit, weil
   * Kinoformate mit 1920 Punkten Breite und 800 Hoehe laufen; nach der
   * Hoehe allein waere das "HD".
   */
  function benennung(breite, hoehe) {
    var ausHoehe = hoehe >= 2160 ? 5
                 : hoehe >= 1440 ? 4
                 : hoehe >= 1080 ? 3
                 : hoehe >= 720  ? 2 : 1;
    var ausBreite = breite >= 3840 ? 5
                  : breite >= 2560 ? 4
                  : breite >= 1920 ? 3
                  : breite >= 1280 ? 2 : 1;
    return ["SD", "SD", "HD", "Full HD", "2K", "4K"][
      Math.max(ausHoehe, ausBreite)];
  }

  /** Fuellt dieses Bild den Schirm aus, oder ist es eine Vorschau? */
  function istDieWiedergabe(v) {
    if (document.fullscreenElement === v) return true;
    var r = v.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    return r.width >= window.innerWidth * GROSS_GENUG
        && r.height >= window.innerHeight * GROSS_GENUG;
  }

  /** Den Kasten anlegen oder wiederverwenden.
   *
   * Er muss IN das Vollbildelement, nicht in den body: geht ein Spieler in
   * den Vollbildmodus, zeichnet der Browser nur noch dieses Element und
   * seine Kinder. Ein Kasten am body waere unsichtbar - und zwar genau
   * dann, wenn jemand einen Film schaut.
   */
  function heimat() {
    return document.fullscreenElement || document.body;
  }

  function zeigen(oben, unten) {
    var ziel = heimat();
    if (!ziel) return;
    if (!kasten) {
      kasten = document.createElement("div");
      kasten.className = "pluggytv-bildgroesse";
      kasten.appendChild(document.createElement("span"));
      var k = document.createElement("span");
      k.className = "pluggytv-klein";
      kasten.appendChild(k);
    }
    if (kasten.parentNode !== ziel) ziel.appendChild(kasten);
    kasten.firstChild.textContent = oben;
    kasten.lastChild.textContent = unten;
    // Erst im naechsten Bild sichtbar schalten, sonst springt der
    // Uebergang nicht an, wenn der Kasten gerade erst eingehaengt wurde.
    requestAnimationFrame(function () {
      kasten.classList.add("pluggytv-sichtbar");
    });
    clearTimeout(frist);
    frist = setTimeout(function () {
      if (kasten) kasten.classList.remove("pluggytv-sichtbar");
    }, VIER_SEKUNDEN);
  }

  /** Einen Spieler beobachten. Jedes video-Element nur einmal. */
  function beobachten(v) {
    if (v.dataset.pluggytvGesehen) return;
    v.dataset.pluggytvGesehen = "1";

    var wartet = false;
    var seit = 0;

    function anmelden() {
      wartet = true;
      seit = Date.now();
    }

    function melden() {
      if (!wartet) return;
      if (!v.videoWidth || !v.videoHeight) return;
      if (!istDieWiedergabe(v)) return;
      // Kurz laufende Einspieler ueberspringen.
      if (Date.now() - seit < MINDESTENS_MS && !document.fullscreenElement) {
        return;
      }
      wartet = false;
      zeigen(document.title.replace(/\s*[-|–]\s*(Netflix|Disney\+|Prime Video|Joyn|waipu\.tv).*$/i, "").trim()
             || location.hostname.replace(/^www\./, ""),
             benennung(v.videoWidth, v.videoHeight)
             + " \u00b7 " + v.videoWidth + "\u00d7" + v.videoHeight);
    }

    // loadedmetadata heisst: eine neue Quelle hat begonnen. Dann wird
    // wieder gemeldet, auch wenn dasselbe Element schon einmal lief -
    // die naechste Folge ist eine neue Wiedergabe.
    v.addEventListener("loadedmetadata", anmelden);
    v.addEventListener("playing", function () {
      anmelden();
      setTimeout(melden, MINDESTENS_MS);
    });
    v.addEventListener("resize", melden);
    v.addEventListener("timeupdate", melden);

    if (v.readyState >= 1) anmelden();
  }

  function durchsehen(wurzel) {
    var vs = (wurzel.querySelectorAll ? wurzel.querySelectorAll("video") : []);
    for (var i = 0; i < vs.length; i++) beobachten(vs[i]);
    if (wurzel.tagName === "VIDEO") beobachten(wurzel);
  }

  durchsehen(document);

  // Die Dienste bauen ihren Spieler erst nach dem Laden zusammen, und
  // tauschen ihn beim Wechsel der Sendung aus. Ohne Beobachter faende man
  // nur das, was beim ersten Blick schon dastand.
  new MutationObserver(function (aenderungen) {
    for (var i = 0; i < aenderungen.length; i++) {
      var neu = aenderungen[i].addedNodes;
      for (var j = 0; j < neu.length; j++) {
        if (neu[j].nodeType === 1) durchsehen(neu[j]);
      }
    }
  }).observe(document.documentElement, { childList: true, subtree: true });

  // Beim Wechsel in den Vollbildmodus zieht der Kasten mit.
  document.addEventListener("fullscreenchange", function () {
    if (kasten && kasten.classList.contains("pluggytv-sichtbar")) {
      var ziel = heimat();
      if (ziel && kasten.parentNode !== ziel) ziel.appendChild(kasten);
    }
  });
})();
