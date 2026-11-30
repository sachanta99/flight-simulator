/* Skyline Flight: game loop, input, menus, audio and the test hooks. */
(function () {
  "use strict";
  const SF = window.SF;
  const C = SF.config;
  const { clamp } = SF.math;

  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(location.search);

  // ---------------------------------------------------------------------------
  // Input: keyboard (ramped like a real stick) and gamepad
  // ---------------------------------------------------------------------------
  const keys = new Set();
  const stick = { pitch: 0, roll: 0, yaw: 0 };
  function ramp(cur, target, dt) {
    const rate = Math.abs(target) > Math.abs(cur) || Math.sign(target) !== Math.sign(cur) ? C.KEY_RAMP_RATE : C.KEY_CENTER_RATE;
    const d = target - cur, step = rate * dt;
    return Math.abs(d) <= step ? target : cur + Math.sign(d) * step;
  }
  const down = (...codes) => codes.some((c) => keys.has(c));

  function readControls(dt) {
    const tp = (down("KeyS", "ArrowUp") ? 1 : 0) - (down("KeyW", "ArrowDown") ? 1 : 0); // S/Up = nose up
    const tr = (down("KeyD", "ArrowRight") ? 1 : 0) - (down("KeyA", "ArrowLeft") ? 1 : 0);
    const ty = (down("KeyE") ? 1 : 0) - (down("KeyQ") ? 1 : 0);
    stick.pitch = ramp(stick.pitch, tp, dt);
    stick.roll = ramp(stick.roll, tr, dt);
    stick.yaw = ramp(stick.yaw, ty, dt);
    const ctl = {
      pitch: stick.pitch, roll: stick.roll, yaw: stick.yaw,
      throttleDelta: (down("ShiftLeft", "ShiftRight") ? 1 : 0) - (down("ControlLeft", "ControlRight") ? 1 : 0),
      brakes: down("KeyB"),
      trimDelta: (down("BracketRight", "Numpad1") ? 1 : 0) - (down("BracketLeft", "Numpad7") ? 1 : 0),
    };
    // gamepad: left stick pitch/roll, right stick X rudder, triggers throttle
    const pads = navigator.getGamepads ? navigator.getGamepads() : [];
    for (const gp of pads) {
      if (!gp) continue;
      const dz = (v) => (Math.abs(v) < 0.08 ? 0 : v);
      if (dz(gp.axes[0]) || dz(gp.axes[1])) { ctl.roll = dz(gp.axes[0]); ctl.pitch = dz(gp.axes[1]); }
      if (dz(gp.axes[2] || 0)) ctl.yaw = dz(gp.axes[2]);
      const rt = gp.buttons[7] ? gp.buttons[7].value : 0, lt = gp.buttons[6] ? gp.buttons[6].value : 0;
      if (rt || lt) ctl.throttleDelta = rt - lt;
      if (gp.buttons[0] && gp.buttons[0].pressed) ctl.brakes = true;
      break;
    }
    return ctl;
  }

  // ---------------------------------------------------------------------------
  // Audio: a synthesized engine drone and a stall horn (WebAudio, no files)
  // ---------------------------------------------------------------------------
  const audio = {
    ctx: null, muted: false,
    start() {
      if (this.ctx) return;
      try {
        const ctx = (this.ctx = new (window.AudioContext || window.webkitAudioContext)());
        this.master = ctx.createGain(); this.master.gain.value = 0.25; this.master.connect(ctx.destination);
        this.eng = ctx.createOscillator(); this.eng.type = "sawtooth";
        this.engF = ctx.createBiquadFilter(); this.engF.type = "lowpass"; this.engF.frequency.value = 500;
        this.engG = ctx.createGain(); this.engG.gain.value = 0;
        this.eng.connect(this.engF).connect(this.engG).connect(this.master); this.eng.start();
        const len = ctx.sampleRate * 2, buf = ctx.createBuffer(1, len, ctx.sampleRate), d = buf.getChannelData(0);
        for (let i = 0; i < len; i++) d[i] = Math.random() * 2 - 1;
        this.wind = ctx.createBufferSource(); this.wind.buffer = buf; this.wind.loop = true;
        this.windF = ctx.createBiquadFilter(); this.windF.type = "bandpass"; this.windF.frequency.value = 700;
        this.windG = ctx.createGain(); this.windG.gain.value = 0;
        this.wind.connect(this.windF).connect(this.windG).connect(this.master); this.wind.start();
        this.horn = ctx.createOscillator(); this.horn.type = "square"; this.horn.frequency.value = 880;
        this.hornG = ctx.createGain(); this.hornG.gain.value = 0;
        this.horn.connect(this.hornG).connect(this.master); this.horn.start();
      } catch (e) { this.ctx = null; }
    },
    update(s, active) {
      if (!this.ctx) return;
      const t = this.ctx.currentTime, on = active && !this.muted && !s.crashed;
      this.eng.frequency.setTargetAtTime(48 + 70 * s.throttle, t, 0.1);
      this.engF.frequency.setTargetAtTime(300 + 900 * s.throttle, t, 0.1);
      this.engG.gain.setTargetAtTime(on ? 0.12 + 0.25 * s.throttle : 0, t, 0.1);
      this.windG.gain.setTargetAtTime(on ? clamp(s.tasKts / 140, 0, 1) * 0.35 : 0, t, 0.2);
      this.hornG.gain.setTargetAtTime(on && s.stallWarning ? 0.06 : 0, t, 0.03);
    },
  };

  // ---------------------------------------------------------------------------
  // Game
  // ---------------------------------------------------------------------------
  const CAMERA_NAMES = ["Chase Cam", "Cockpit", "Free Orbit"];

  class Game {
    constructor() {
      this.physics = new SF.FlightPhysics();
      this.autopilot = new SF.Autopilot();
      // time of day: ?tod=day|golden|sunset, else the last choice, else golden hour
      let tod = params.get("tod");
      if (!tod) { try { tod = localStorage.getItem("sf.tod"); } catch (e) { tod = null; } }
      SF.timeOfDay = SF.TIME_OF_DAY[tod] ? tod : "golden";
      this.world = new SF.World3D($("view"));
      this.updateTodButtons();
      // aircraft: ?aircraft=turboprop|trainer|bizjet|airliner, else the last choice, else the Turboprop
      let ac = params.get("aircraft");
      if (!ac) { try { ac = localStorage.getItem("sf.aircraft"); } catch (e) { ac = null; } }
      this.setAircraft(SF.AIRCRAFT[ac] ? ac : "turboprop", false);
      this.hud = new SF.HUD($("hud"));
      this.appState = "menu"; // menu | flying
      this.paused = false;
      this.demo = false;
      this.flightTime = 0;
      this.acc = 0;
      this.prevPos = this.physics.state.pos.slice();
      this.prevQuat = this.physics.state.quat.slice();
      this.showFps = params.has("fps");
      this.fps = 60; this._fpsN = 0; this._fpsT = performance.now();
      this.last = performance.now();
      this.resize();
      window.addEventListener("resize", () => this.resize());
      this.bindInput();
      this.bindMenus();
      requestAnimationFrame((t) => this.frame(t));
    }

    resize() {
      const w = window.innerWidth, h = window.innerHeight, dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.world.resize(w, h);
      this.hud.resize(w, h, dpr);
    }

    begin(mode) {
      this.demo = mode === "demo";
      if (mode === "approach") this.physics.resetFinalApproach();
      else this.physics.resetFreeFlight();
      if (this.demo) this.autopilot.reset();
      this.flightTime = 0; this.acc = 0;
      this.syncPrev();
      this.world.resetCamera();
      this.appState = "flying"; this.paused = false;
      this.showOverlay(null);
      audio.start();
    }

    restart() {
      this.physics.resetCurrentMode();
      if (this.demo) this.autopilot.reset();
      this.flightTime = 0; this.acc = 0;
      this.syncPrev(); this.world.resetCamera();
      this.paused = false; this.showOverlay(null);
    }

    toMenu() {
      this.appState = "menu"; this.paused = false; this.demo = false;
      this.physics.resetFreeFlight(); this.syncPrev(); this.world.resetCamera();
      this.showOverlay("menu");
    }

    syncPrev() { this.prevPos = this.physics.state.pos.slice(); this.prevQuat = this.physics.state.quat.slice(); }

    showOverlay(id) {
      for (const el of document.querySelectorAll(".overlay")) el.classList.toggle("show", el.id === id);
    }

    bindInput() {
      window.addEventListener("keydown", (e) => {
        if (["Space", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.code)) e.preventDefault();
        if (e.repeat) { keys.add(e.code); return; }
        keys.add(e.code);
        audio.start();
        if (this.appState === "menu") {
          if (e.code === "Digit1" || e.code === "Enter") this.begin("free");
          if (e.code === "Digit2") this.begin("approach");
          if (e.code === "Digit3") this.begin("demo");
          if (e.code === "KeyN") this.cycleTimeOfDay();
          if (e.code === "KeyK") this.cycleAircraft();
          return;
        }
        const ph = this.physics;
        switch (e.code) {
          case "Escape": case "KeyP": this.paused = !this.paused; this.showOverlay(this.paused ? "pause" : null); break;
          case "KeyR": this.restart(); break;
          case "KeyM": if (this.paused || ph.state.scorecard) this.toMenu(); else audio.muted = !audio.muted; break;
          case "KeyN": this.cycleTimeOfDay(); break;
          case "KeyC": this.world.cameraMode = (this.world.cameraMode + 1) % 3; this.world.resetCamera(); break;
          case "KeyG": if (!this.demo) ph.toggleGear(); break;
          case "KeyF": if (!this.demo) ph.cycleFlaps(); break;
          case "KeyT": if (!this.demo) this.pendingTrim = ph.trimForCurrentAoa(); break;
          case "Space": if (this.demo) this.autopilot.toggleSpeed(); break;
          case "F3": e.preventDefault(); this.showFps = !this.showFps; break;
        }
      });
      window.addEventListener("keyup", (e) => keys.delete(e.code));
      window.addEventListener("blur", () => keys.clear());
      // orbit camera: drag to rotate, wheel to zoom
      let drag = null;
      $("hud").addEventListener("pointerdown", (e) => { drag = [e.clientX, e.clientY]; });
      window.addEventListener("pointerup", () => { drag = null; });
      window.addEventListener("pointermove", (e) => {
        if (!drag || this.world.cameraMode !== 2) return;
        const o = this.world.orbit;
        o.yaw -= (e.clientX - drag[0]) * 0.3;
        o.pitch = clamp(o.pitch + (e.clientY - drag[1]) * 0.3, -10, 80);
        drag = [e.clientX, e.clientY];
      });
      window.addEventListener("wheel", (e) => { const o = this.world.orbit; o.dist = clamp(o.dist * (e.deltaY > 0 ? 1.1 : 0.9), 10, 400); }, { passive: true });
    }

    cycleTimeOfDay() {
      const names = Object.keys(SF.TIME_OF_DAY);
      const next = names[(names.indexOf(this.world.timeOfDay) + 1) % names.length];
      this.world.setTimeOfDay(next);
      try { localStorage.setItem("sf.tod", next); } catch (e) { /* storage unavailable */ }
      this.updateTodButtons();
    }

    /** Switch between the Trainer and the Airliner (physics, model, waypoint circuit and menu label). */
    setAircraft(name, remember = true) {
      this.aircraft = name;
      this.physics.setAircraft(name);
      this.world.setAircraft(name, this.physics.rings);
      this.syncPrev();
      if (remember) { try { localStorage.setItem("sf.aircraft", name); } catch (e) { /* storage unavailable */ } }
      const label = SF.AIRCRAFT[name].name;
      document.querySelectorAll('[data-action="aircraft"]').forEach((b) => (b.textContent = `Aircraft: ${label} (K)`));
    }

    cycleAircraft() {
      const names = Object.keys(SF.AIRCRAFT);
      this.setAircraft(names[(names.indexOf(this.aircraft) + 1) % names.length]);
    }

    updateTodButtons() {
      const label = SF.TIME_OF_DAY[this.world.timeOfDay].label;
      document.querySelectorAll('[data-action="tod"]').forEach((b) => (b.textContent = `Sky: ${label} (N)`));
    }

    bindMenus() {
      document.querySelectorAll("[data-action]").forEach((b) => b.addEventListener("click", () => {
        const a = b.dataset.action;
        if (a === "free" || a === "approach" || a === "demo") this.begin(a);
        if (a === "resume") { this.paused = false; this.showOverlay(null); }
        if (a === "restart") this.restart();
        if (a === "menu") this.toMenu();
        if (a === "wind") { const ph = this.physics; ph.windSpeedKts = (ph.windSpeedKts + 5) % 30; b.textContent = `Wind: ${ph.windSpeedKts} kt`; }
        if (a === "tod") this.cycleTimeOfDay();
        if (a === "aircraft") this.cycleAircraft();
        if (a === "mute") { audio.muted = !audio.muted; b.textContent = audio.muted ? "Sound: off" : "Sound: on"; }
      }));
    }

    step(frameDt) {
      const ph = this.physics;
      this.acc += frameDt * (this.demo ? this.autopilot.speedMult : 1);
      const pilot = this.demo ? null : readControls(frameDt);
      if (pilot && this.pendingTrim != null) { pilot.trimDirect = this.pendingTrim; this.pendingTrim = null; }
      while (this.acc >= C.PHYSICS_DT) {
        const ctl = this.demo ? this.autopilot.compute(ph) : pilot;
        this.prevPos = ph.state.pos.slice(); this.prevQuat = ph.state.quat.slice();
        ph.step(C.PHYSICS_DT, ctl);
        if (pilot) pilot.trimDirect = null;
        this.acc -= C.PHYSICS_DT;
        if (!ph.state.crashed && !ph.state.scorecard) this.flightTime += C.PHYSICS_DT;
      }
      if (ph.state.scorecard && !$("scorecard").classList.contains("show")) this.showScorecard(ph.state.scorecard);
    }

    renderState() {
      const s = this.physics.state;
      if (this.appState !== "flying" || this.paused || s.crashed) return s;
      const a = clamp(this.acc / C.PHYSICS_DT, 0, 1);
      const pos = [0, 1, 2].map((i) => this.prevPos[i] + (s.pos[i] - this.prevPos[i]) * a);
      let q0 = this.prevQuat, q1 = s.quat;
      if (q0[0] * q1[0] + q0[1] * q1[1] + q0[2] * q1[2] + q0[3] * q1[3] < 0) q1 = q1.map((v) => -v);
      const quat = SF.quat.quatNormalize([0, 1, 2, 3].map((i) => q0[i] + (q1[i] - q0[i]) * a));
      return Object.assign({}, s, { pos, quat });
    }

    showScorecard(sc) {
      $("sc-grade").textContent = sc.grade;
      $("sc-grade").className = "grade g" + sc.grade;
      const rows = sc.grade === "Crash"
        ? [["Outcome", sc.crashReason]]
        : [["Touchdown sink rate", `${Math.round(sc.vsFpm)} ft/min`], ["Centreline offset", `${Math.abs(sc.offsetM).toFixed(1)} m ${sc.offsetM < -0.5 ? "left" : sc.offsetM > 0.5 ? "right" : "centre"}`], ["Touchdown zone", sc.zone], ["Outcome", sc.onRunway ? "Full stop on runway" : "Stopped off the runway"]];
      $("sc-rows").innerHTML = rows.map(([k, v]) => `<div><span>${k}</span><b>${v}</b></div>`).join("");
      $("sc-time").textContent = `Flight time ${fmtTime(this.flightTime)}`;
      this.showOverlay("scorecard");
    }

    frame(now) {
      const frameDt = Math.min(0.1, (now - this.last) / 1000);
      this.last = now;
      this._fpsN++;
      if (now - this._fpsT > 500) { this.fps = (this._fpsN * 1000) / (now - this._fpsT); this._fpsN = 0; this._fpsT = now; }
      if (this.appState === "flying" && !this.paused) this.step(frameDt);
      else this.acc = 0;
      const s = this.physics.state;
      audio.update(s, this.appState === "flying" && !this.paused);
      const rs = this.renderState();
      const passed = s.waypointsPassed;
      let next = 0;
      while (next < this.physics.rings.length && passed.has(next)) next++;
      this.world.update(rs, frameDt, next, passed);
      if (this.appState === "flying") {
        this.hud.draw({
          state: rs, windSpeed: this.physics.windSpeedKts, windDir: this.physics.windDirDeg,
          camName: CAMERA_NAMES[this.world.cameraMode], aircraftName: this.physics.ac.name, cockpit: this.world.cameraMode === 1, demo: this.demo ? this.autopilot.status : null, speedMult: this.autopilot.speedMult,
          flightTime: this.flightTime, rings: this.physics.rings, nextRing: next, passed: passed.size, fps: this.showFps ? this.fps : null,
        });
      } else {
        this.hud.g.setTransform(1, 0, 0, 1, 0, 0);
        this.hud.g.clearRect(0, 0, this.hud.cv.width, this.hud.cv.height);
      }
      requestAnimationFrame((t) => this.frame(t));
    }
  }

  function fmtTime(t) { const m = Math.floor(t / 60); return `${String(m).padStart(2, "0")}:${(t - m * 60).toFixed(1).padStart(4, "0")}`; }

  window.addEventListener("load", () => {
    const game = (SF.game = new Game());
    $("loading").remove();
    if (params.has("demo")) game.begin("demo");
    else if (params.has("approach")) game.begin("approach");
    else if (params.has("free")) game.begin("free");
    else game.showOverlay("menu");
    // Test hook: advance the simulation by `seconds` without waiting for real time
    SF.advance = (seconds) => { const n = Math.round(seconds / C.PHYSICS_DT); for (let i = 0; i < n; i++) game.step(C.PHYSICS_DT); };
  });
})();
