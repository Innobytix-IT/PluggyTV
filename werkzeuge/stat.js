(function () {
  var v = document.querySelector("video");
  if (!v) {
    return JSON.stringify({fehler: "kein Videoelement", titel: document.title,
                           koerper: document.body ? document.body.className : "?"});
  }
  var q = v.getVideoPlaybackQuality ? v.getVideoPlaybackQuality() : {};
  return JSON.stringify({
    laeuft: !v.paused && !v.ended,
    breite: v.videoWidth, hoehe: v.videoHeight,
    gesamt: q.totalVideoFrames || 0,
    verworfen: q.droppedVideoFrames || 0,
    zeit: +v.currentTime.toFixed(1),
    puffer: v.buffered.length ? +(v.buffered.end(v.buffered.length-1) - v.currentTime).toFixed(1) : 0
  });
})()
