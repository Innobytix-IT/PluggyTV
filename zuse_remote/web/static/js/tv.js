/* ZuseRemote - TV-Portal auf dem PC
 *
 * Im Vorgaengerprojekt war das Portal eine lose HTML-Datei ohne Verbindung zum
 * Server. Die Fernbedienung konnte es nur blind ueber Pfeiltasten steuern: Man
 * druckte am Handy mehrfach "runter" und sah ueber den Bildschirmstream, wo der
 * Auswahlbalken gerade stand.
 *
 * Hier meldet sich die Seite selbst beim Server an. Das Handy schickt dann den
 * Sendernamen, und der Server reicht ihn durch.
 */

(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const video = $("#player");
  const dot = $("#dot");
  const stateLabel = $("#state");

  let hls = null;
  let channels = [];
  let current = "";

  function showOverlay(name, sub) {
    $("#ov-name").textContent = name;
    $("#ov-sub").textContent = sub || "";
    const el = $("#overlay");
    el.classList.add("show");
    clearTimeout(showOverlay.timer);
    showOverlay.timer = setTimeout(() => el.classList.remove("show"), 3500);
  }

  // --- Wiedergabe -----------------------------------------------------------

  function play(name, url) {
    $("#idle").style.display = "none";
    current = name;
    markPlaying(name);
    showOverlay(name, "wird geladen…");

    if (hls) { hls.destroy(); hls = null; }

    if (video.canPlayType("application/vnd.apple.mpegurl")) {
      // Safari kann HLS von Haus aus.
      video.src = url;
      video.play().catch(() => {});
    } else if (window.Hls && Hls.isSupported()) {
      hls = new Hls({
        // Fuer Live-Fernsehen zaehlt kurze Verzoegerung mehr als ein
        // grosszuegiger Puffer.
        lowLatencyMode: true,
        backBufferLength: 30,
        maxBufferLength: 12,
      });
      hls.loadSource(url);
      hls.attachMedia(video);
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        video.play().catch(() => {});
        showOverlay(name, "");
      });
      hls.on(Hls.Events.ERROR, (evt, data) => {
        if (!data.fatal) return;
        // Netzwerk- und Medienfehler lassen sich oft im laufenden Betrieb
        // beheben; erst danach aufgeben.
        if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {
          showOverlay(name, "Netzwerkfehler – neuer Versuch");
          hls.startLoad();
        } else if (data.type === Hls.ErrorTypes.MEDIA_ERROR) {
          showOverlay(name, "Wiedergabefehler – wird behoben");
          hls.recoverMediaError();
        } else {
          showOverlay(name, "Sender nicht erreichbar");
          hls.destroy();
          hls = null;
        }
      });
    } else {
      showOverlay(name, "Dieser Browser kann kein HLS abspielen");
    }

    Link.send({ t: "playing", name: name });
  }

  function markPlaying(name) {
    document.querySelectorAll(".channel").forEach((el) => {
      el.classList.toggle("playing", el.dataset.name === name);
    });
  }

  // --- Steuerbefehle --------------------------------------------------------

  const actions = {
    playpause() {
      if (video.paused) video.play().catch(() => {});
      else video.pause();
      showOverlay(current || "TV", video.paused ? "Pause" : "Wiedergabe");
    },
    mute() {
      video.muted = !video.muted;
      showOverlay(current || "TV", video.muted ? "Ton aus" : "Ton an");
    },
    fullscreen() {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen().catch(() => {});
    },
    stop() {
      if (hls) { hls.destroy(); hls = null; }
      video.removeAttribute("src");
      video.load();
      current = "";
      markPlaying("");
      $("#idle").style.display = "";
    },
  };

  // --- Verbindung zum Server -------------------------------------------------

  const Link = {
    ws: null,
    retry: 0,

    connect() {
      const scheme = location.protocol === "https:" ? "wss:" : "ws:";
      let ws;
      try {
        ws = new WebSocket(`${scheme}//${location.host}/ws/tv`);
      } catch (err) {
        this.scheduleRetry();
        return;
      }
      this.ws = ws;

      ws.onopen = () => {
        this.retry = 0;
        dot.className = "on";
        stateLabel.textContent = "mit Fernbedienung verbunden";
        if (current) this.send({ t: "playing", name: current });
      };

      ws.onmessage = (event) => {
        let msg;
        try { msg = JSON.parse(event.data); } catch (err) { return; }

        if (msg.t === "play") {
          play(msg.name, msg.url);
        } else if (actions[msg.t]) {
          actions[msg.t]();
        }
      };

      ws.onclose = () => {
        this.ws = null;
        dot.className = "off";
        stateLabel.textContent = "getrennt";
        this.scheduleRetry();
      };
    },

    scheduleRetry() {
      const delay = Math.min(5000, 400 * Math.pow(1.6, this.retry++));
      setTimeout(() => this.connect(), delay);
    },

    send(payload) {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        try { this.ws.send(JSON.stringify(payload)); } catch (err) { /* egal */ }
      }
    },
  };

  // --- Senderliste in der Seitenleiste ---------------------------------------

  async function loadChannels() {
    try {
      const response = await fetch("/api/channels", { credentials: "same-origin" });
      if (response.status === 401) { location.href = "/login"; return; }
      const data = await response.json();

      const list = $("#channel-list");
      list.innerHTML = "";
      channels = [];

      data.groups.forEach((group) => {
        const title = document.createElement("div");
        title.className = "group-title";
        title.textContent = group.name;
        list.appendChild(title);

        group.channels.forEach((channel) => {
          channels.push(channel);
          const row = document.createElement("button");
          row.className = "channel";
          row.dataset.name = channel.name;
          row.textContent = channel.name;
          row.addEventListener("click", () => play(channel.name, channel.url));
          list.appendChild(row);
        });
      });
    } catch (err) {
      $("#channel-list").textContent = "Senderliste nicht ladbar.";
    }
  }

  // --- Tastatur am PC --------------------------------------------------------

  document.addEventListener("keydown", (e) => {
    if (e.key === " ") { e.preventDefault(); actions.playpause(); }
    else if (e.key === "f") actions.fullscreen();
    else if (e.key === "m") actions.mute();
  });

  loadChannels();
  Link.connect();
})();
