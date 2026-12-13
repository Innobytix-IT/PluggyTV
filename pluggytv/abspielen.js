/* Die Wiedergabe anstossen - so allgemein wie moeglich.
 *
 * DER ANLASS, am 13.12.2026
 *
 * Auf der Spielerseite einer Portalseite standen 29 beobachtete
 * Anfragen und kein einziger Strom. Der Grund war auf dem Bildschirm
 * zu sehen: ein grosser Abspielknopf, der noch gedrueckt werden will.
 * Ohne diesen Druck holt der Player nichts.
 *
 * Drei Wege, vom Sichersten zum Vagesten:
 *
 *   1. Ein <video> gibt es? Dann play() rufen - das ist kein Raten.
 *   2. Ein Element, das sich selbst als Abspielknopf bezeichnet
 *      (aria-label, title, Klasse, id).
 *   3. Das groesste anklickbare Element in der Mitte - so sehen
 *      Abspielflaechen aus, wenn sie sich nicht benennen.
 *
 * Zurueck kommt, was versucht wurde, damit im Protokoll steht, ob
 * ueberhaupt etwas zu druecken war.
 */
(function () {
  var versucht = [];

  // 1. Videoelemente direkt starten.
  var videos = document.querySelectorAll("video");
  for (var i = 0; i < videos.length; i++) {
    try {
      videos[i].muted = true;        // sonst verweigert der Browser
      var p = videos[i].play();
      if (p && p.catch) p.catch(function () {});
      versucht.push("video.play");
    } catch (e) { /* egal */ }
  }

  // 2. Was sich selbst Abspielknopf nennt.
  var benannt = document.querySelectorAll(
    '[aria-label*="lay" i],[title*="lay" i],[class*="play" i],' +
    '[id*="play" i],[class*="abspiel" i],[aria-label*="abspiel" i]');
  for (var j = 0; j < benannt.length && j < 4; j++) {
    var r = benannt[j].getBoundingClientRect();
    if (r.width < 12 || r.height < 12) continue;
    try { benannt[j].click(); versucht.push("knopf"); } catch (e) { }
  }

  // 3. Die groesste Flaeche in der Mitte - aber nur, wenn die ersten
  //    beiden Wege nichts gefunden haben. Blind in eine Seite zu
  //    klicken ist ein letztes Mittel, kein erstes.
  if (versucht.length === 0) {
    var mx = window.innerWidth / 2, my = window.innerHeight / 2;
    var mitte = document.elementFromPoint(mx, my);
    if (mitte) {
      try { mitte.click(); versucht.push("mitte"); } catch (e) { }
    }
  }
  return JSON.stringify(versucht);
})()
