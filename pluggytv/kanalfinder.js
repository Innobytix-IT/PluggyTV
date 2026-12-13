/* Senderkandidaten auf einer Portalseite finden.
 *
 * DER ANLASS, am 13.12.2026
 *
 * Der Anwender wollte eine Seite aufnehmen, auf der beim Aufruf nichts
 * laeuft: lolmt2.com. Dort gibt es keine Adresse je Sender und keinen
 * Player, der von selbst startet - sondern ein Raster anklickbarer
 * Logos:
 *
 *     <div onclick="showPlayerHQ('ard')"><img alt="ard"></div>
 *     <div onclick="showPlayerHQ('zdf')"><img alt="zdf"></div>
 *
 * WIE HIER GESUCHT WIRD
 *
 * Nicht nach dieser Seite, sondern nach der Gestalt, die solche
 * Auswahlen ueberall haben: viele anklickbare Geschwister, jedes mit
 * einem kurzen Namen. Der Name kommt aus title, aria-label, dem
 * alt-Text eines Bildes oder dem sichtbaren Text - in dieser
 * Reihenfolge, weil ein alt-Text haeufiger der Sendername ist als
 * irgendein Beschriftungstext daneben.
 *
 * Gewaehlt wird die GROESSTE solche Gruppe. Am 13.12.2026 gemessen:
 * 56 Sender in einer Gruppe, und das Rauschen (Kopfzeile, Fusszeile)
 * bildete Gruppen von je einem Element.
 *
 * Unter vier Geschwistern wird gar nichts zurueckgegeben. Drei
 * Knoepfe nebeneinander sind eine Navigation, keine Senderliste.
 *
 * Die Elemente bleiben als window.__pluggy_kanaele liegen, damit der
 * Aufrufer sie einzeln anklicken kann, ohne sie neu suchen zu muessen.
 */
(function () {
  var kurz = function (s) {
    s = (s || "").replace(/\s+/g, " ").trim();
    return (s.length > 0 && s.length <= 28) ? s : "";
  };
  var name = function (el) {
    var bild = el.querySelector("img");
    return kurz(el.getAttribute("title"))
      || kurz(el.getAttribute("aria-label"))
      || (bild && (kurz(bild.alt) || kurz(bild.title)))
      || kurz(el.innerText);
  };
  var klickbar = function (el) {
    if (el.tagName === "A" || el.tagName === "BUTTON") return true;
    if (el.hasAttribute("onclick") || el.onclick) return true;
    if (el.getAttribute("role") === "button") return true;
    return getComputedStyle(el).cursor === "pointer";
  };
  var roh = [];
  var alle = document.querySelectorAll("*");
  for (var i = 0; i < alle.length; i++) {
    var el = alle[i];
    if (!klickbar(el)) continue;
    var r = el.getBoundingClientRect();
    if (r.width < 16 || r.height < 16) continue;
    var n = name(el);
    if (!n) continue;
    if (el.parentElement && klickbar(el.parentElement)
        && name(el.parentElement) === n) continue;
    roh.push({ el: el, n: n, p: el.parentElement });
  }
  var gruppen = new Map();
  for (var j = 0; j < roh.length; j++) {
    var p = roh[j].p;
    if (!gruppen.has(p)) gruppen.set(p, []);
    gruppen.get(p).push(roh[j]);
  }
  var beste = null;
  gruppen.forEach(function (liste) {
    if (!beste || liste.length > beste.length) beste = liste;
  });
  if (!beste || beste.length < 4) return JSON.stringify([]);
  window.__pluggy_kanaele = beste.map(function (x) { return x.el; });
  return JSON.stringify(beste.map(function (x) { return x.n; }));
})()
