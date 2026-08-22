/* ZuseRemote - Bedienung im Handy-Browser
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

  const Link = {
    ws: null,
    retry: 0,
    wantVideo: true,
    frames: 0,
    bytes: 0,
    lastStatsAt: 0,
    lastPingAt: 0,
    latency: null,

    url() {
      const scheme = location.protocol === "https:" ? "wss:" : "ws:";
      return `${scheme}//${location.host}/ws`;
    },

    connect() {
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
        this.ws = null;
        this.setState("off", "getrennt");
        this.scheduleRetry();
      };

      ws.onerror = () => { /* onclose folgt ohnehin */ };
    },

    scheduleRetry() {
      // Wachsender Abstand, gedeckelt bei fuenf Sekunden. Ohne Deckel wuerde
      // die Fernbedienung nach laengerem Standby minutenlang nicht zurueckkommen.
      const delay = Math.min(5000, 300 * Math.pow(1.6, this.retry++));
      setTimeout(() => this.connect(), delay);
    },

    setState(cls, text) {
      dot.className = cls;
      stateLabel.textContent = text;
    },

    get open() {
      return this.ws && this.ws.readyState === WebSocket.OPEN;
    },

    send(payload) {
      if (!this.open) return false;
      try {
        this.ws.send(JSON.stringify(payload));
        return true;
      } catch (err) {
        return false;
      }
    },

    ping() {
      if (!this.open) return;
      this.lastPingAt = performance.now();
      this.send({ t: "ping", ts: this.lastPingAt });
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
        case "tv":
          if (msg.msg) toast(msg.msg);
          if (msg.current) UI.markPlaying(msg.current);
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
    favourites: new Set(),
    playing: "",

    init() {
      // Reiter
      $$(".tab").forEach((tab) => {
        tab.addEventListener("click", () => {
          $$(".tab").forEach((t) => t.classList.remove("active"));
          $$(".view").forEach((v) => v.classList.remove("active"));
          tab.classList.add("active");
          $("#view-" + tab.dataset.view).classList.add("active");
        });
      });

      // Tasten, Klicks und Tastenkombinationen ueber Datenattribute
      document.addEventListener("click", (e) => {
        const el = e.target.closest("[data-key],[data-click],[data-hotkey],[data-tv]");
        if (!el) return;
        if (el.dataset.key) Link.send({ t: "key", k: el.dataset.key });
        else if (el.dataset.click) Link.send({ t: "click", b: el.dataset.click });
        else if (el.dataset.hotkey) Link.send({ t: "hotkey", name: el.dataset.hotkey });
        else if (el.dataset.tv) Link.send({ t: "tv", action: el.dataset.tv });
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
        Link.wantVideo = e.target.checked;
        Link.send({ t: "video", on: Link.wantVideo });
        toast(e.target.checked ? "Video an" : "Video aus – spart Akku und Funk");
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

      this.loadFavourites();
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
        label.textContent = "Umschalten nicht möglich";
        return;
      }
      btn.disabled = false;
      // Beschriftet wird, was der Tipp bewirkt - nicht, was gerade gilt.
      // Im Vorgänger stand immer nur "TV" auf dem Knopf, unabhängig vom Modus.
      if (display.tv_mode) {
        icon.innerHTML = "&#128187;";
        label.textContent = "Zurück auf Notebook + TV";
        btn.classList.add("pressed");
      } else {
        icon.innerHTML = "&#128250;";
        label.textContent = "Nur Fernseher (Display aus)";
        btn.classList.remove("pressed");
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
        const data = await response.json();
        this.channels = [];
        data.groups.forEach((g) => {
          g.channels.forEach((c) => this.channels.push({ ...c, group: g.name }));
        });
        this.renderChannels();
      } catch (err) {
        $("#channel-list").textContent = "Senderliste konnte nicht geladen werden.";
      }
    },

    loadFavourites() {
      try {
        const raw = localStorage.getItem("zuse.favourites");
        if (raw) this.favourites = new Set(JSON.parse(raw));
      } catch (err) { /* Speicher gesperrt - dann eben ohne */ }
    },

    saveFavourites() {
      try {
        localStorage.setItem("zuse.favourites", JSON.stringify([...this.favourites]));
      } catch (err) { /* egal */ }
    },

    renderChannels() {
      const filter = $("#channel-filter").value.trim().toLowerCase();
      const list = $("#channel-list");
      list.innerHTML = "";

      const matching = this.channels.filter(
        (c) => !filter || c.name.toLowerCase().includes(filter));

      const groups = new Map();
      // Favoriten immer zuoberst - das war der haeufigste Wunsch beim
      // Vorgaenger, wo man sich durch 40 Sender bloettern musste.
      const favs = matching.filter((c) => this.favourites.has(c.name));
      if (favs.length) groups.set("Favoriten", favs);
      matching.forEach((c) => {
        if (this.favourites.has(c.name)) return;
        if (!groups.has(c.group)) groups.set(c.group, []);
        groups.get(c.group).push(c);
      });

      groups.forEach((channels, group) => {
        const title = document.createElement("div");
        title.className = "group-title";
        title.textContent = group;
        list.appendChild(title);

        channels.forEach((channel) => {
          const row = document.createElement("button");
          row.className = "channel" + (channel.name === this.playing ? " playing" : "");
          row.dataset.name = channel.name;

          const name = document.createElement("span");
          name.textContent = channel.name;
          row.appendChild(name);

          const star = document.createElement("span");
          star.className = "fav" + (this.favourites.has(channel.name) ? " on" : "");
          star.textContent = "★";
          star.addEventListener("click", (e) => {
            e.stopPropagation();
            if (this.favourites.has(channel.name)) this.favourites.delete(channel.name);
            else this.favourites.add(channel.name);
            this.saveFavourites();
            this.renderChannels();
          });
          row.appendChild(star);

          row.addEventListener("click", () => {
            Link.send({ t: "tv", action: "switch", channel: channel.name });
          });
          list.appendChild(row);
        });
      });

      if (!matching.length) {
        const empty = document.createElement("div");
        empty.className = "hint";
        empty.textContent = "Kein Sender gefunden.";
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

  // --- Start ----------------------------------------------------------------

  // Kneifen verhindern - die Fernbedienung soll sich nicht wie eine Webseite
  // anfassen lassen.
  document.addEventListener("gesturestart", (e) => e.preventDefault());
  document.addEventListener("contextmenu", (e) => e.preventDefault());

  // Nach dem Aufwachen aus dem Standby sofort neu verbinden, statt auf den
  // naechsten Wiederholungsversuch zu warten.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && !Link.open) {
      Link.retry = 0;
      Link.connect();
    }
  });

  Screen.init();
  Touchpad.init();
  UI.init();
  Link.connect();
})();
