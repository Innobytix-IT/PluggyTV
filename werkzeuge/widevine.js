// Hat die laufende Seite Widevine? Mit werkzeuge/frage.py auswerten.
//
// Die Anfuehrungszeichen werden ueber String.fromCharCode(34) gebaut, nicht
// hingeschrieben: auf dem Weg durch Shell, SSH und Python-Zeichenkette
// ueberlebt kein Anfuehrungszeichen unbeschadet.
(async function () {
  var z = String.fromCharCode(34);
  var video = "video/mp4; codecs=" + z + "avc1.42E01E" + z;
  var audio = "audio/mp4; codecs=" + z + "mp4a.40.2" + z;
  var ergebnis = {chrome: navigator.userAgent.indexOf("Chrome") >= 0};
  try {
    var zugang = await navigator.requestMediaKeySystemAccess("com.widevine.alpha", [{
      initDataTypes: ["cenc"],
      videoCapabilities: [{contentType: video}],
      audioCapabilities: [{contentType: audio}]
    }]);
    ergebnis.widevine = true;
    ergebnis.system = zugang.keySystem;
  } catch (e) {
    ergebnis.widevine = false;
    ergebnis.grund = String(e).slice(0, 90);
  }
  return JSON.stringify(ergebnis);
})()
