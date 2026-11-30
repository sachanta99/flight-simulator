/* Skyline Flight: vector HUD drawn on a 2D canvas over the 3D view. */
(function () {
  "use strict";
  const SF = window.SF;
  const C = SF.config;
  const { clamp, wrap180, mod, rad, deg } = SF.math;

  const GREEN = "#32ff73", DIM = "#1ea54b", WARN = "#ffc32d", ALERT = "#ff4141", CYAN = "#96e6ff";

  class HUD {
    constructor(canvas) { this.cv = canvas; this.g = canvas.getContext("2d"); }

    resize(w, h, dpr) {
      this.cv.width = Math.round(w * dpr); this.cv.height = Math.round(h * dpr);
      this.w = w; this.h = h; this.dpr = dpr;
    }

    text(t, x, y, size, col, align = "left", weight = "600") {
      const g = this.g;
      g.font = `${weight} ${size}px "Consolas", "DejaVu Sans Mono", monospace`;
      g.textAlign = align; g.textBaseline = "middle";
      g.lineWidth = 3; g.strokeStyle = "rgba(0,0,0,0.55)"; g.strokeText(t, x, y);
      g.fillStyle = col; g.fillText(t, x, y);
    }

    panel(x, y, w, h, stroke = DIM) {
      const g = this.g;
      g.fillStyle = "rgba(6,14,12,0.55)"; g.fillRect(x, y, w, h);
      g.strokeStyle = stroke; g.lineWidth = 1.2; g.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
    }

    /** info: {state, wind, camName, demo, flightTime, rings, nextRing, physics} */
    draw(info) {
      const g = this.g, s = info.state, W = this.w, H = this.h;
      const sc = clamp(Math.min(W / 1280, H / 720), 0.7, 1.8);
      g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      g.clearRect(0, 0, W, H);
      const cx = W / 2, cy = H / 2;
      const col = s.crashed ? ALERT : GREEN;
      const fs = (n) => Math.round(n * sc);

      // ---- pitch ladder and horizon (rotates with bank) ----
      // Drawn only in the cockpit view, where it lines up with the real horizon; in the outside views
      // it would sit over the aircraft and disagree with the scene.
      const pxPerDeg = (H / 62) * 1.0;
      if (info.cockpit) {
      g.save();
      g.beginPath(); g.rect(cx - 260 * sc, cy - 200 * sc, 520 * sc, 400 * sc); g.clip();
      g.translate(cx, cy); g.rotate(-rad(s.rollDeg));
      g.strokeStyle = col; g.lineWidth = 1.6;
      for (let p = -30; p <= 30; p += 5) {
        const y = (s.pitchDeg - p) * pxPerDeg;
        if (Math.abs(y) > 220 * sc) continue;
        g.strokeStyle = col; g.lineWidth = 1.6;
        if (p === 0) {
          g.beginPath(); g.moveTo(-230 * sc, y); g.lineTo(-40 * sc, y); g.moveTo(40 * sc, y); g.lineTo(230 * sc, y); g.stroke();
          continue;
        }
        const w = (p % 10 === 0 ? 70 : 45) * sc;
        g.setLineDash(p < 0 ? [8, 6] : []);
        g.beginPath(); g.moveTo(-w - 30 * sc, y); g.lineTo(-30 * sc, y); g.lineTo(-30 * sc, y + (p > 0 ? 8 : -8)); g.stroke();
        g.beginPath(); g.moveTo(w + 30 * sc, y); g.lineTo(30 * sc, y); g.lineTo(30 * sc, y + (p > 0 ? 8 : -8)); g.stroke();
        g.setLineDash([]);
        if (p % 10 === 0) { this.text(`${p}`, -w - 44 * sc, y, fs(13), col, "right"); this.text(`${p}`, w + 44 * sc, y, fs(13), col); }
      }
      g.restore();

      // aircraft reference (waterline) and flight path marker
      g.strokeStyle = col; g.lineWidth = 2;
      g.beginPath(); g.moveTo(cx - 28 * sc, cy); g.lineTo(cx - 12 * sc, cy); g.lineTo(cx - 6 * sc, cy + 8 * sc); g.lineTo(cx, cy); g.lineTo(cx + 6 * sc, cy + 8 * sc); g.lineTo(cx + 12 * sc, cy); g.lineTo(cx + 28 * sc, cy); g.stroke();
      const v = s.vel, sp = Math.hypot(v[0], v[1], v[2]);
      if (sp > 15) {
        const fpa = deg(Math.asin(clamp(v[1] / sp, -1, 1)));
        const trk = deg(Math.atan2(v[0], -v[2]));
        const fx = cx + clamp(wrap180(trk - s.headingDeg) * pxPerDeg, -200 * sc, 200 * sc);
        const fy = cy + clamp((s.pitchDeg - fpa) * pxPerDeg, -180 * sc, 180 * sc);
        g.strokeStyle = col; g.beginPath(); g.arc(fx, fy, 7 * sc, 0, Math.PI * 2);
        g.moveTo(fx - 18 * sc, fy); g.lineTo(fx - 7 * sc, fy); g.moveTo(fx + 7 * sc, fy); g.lineTo(fx + 18 * sc, fy); g.moveTo(fx, fy - 7 * sc); g.lineTo(fx, fy - 14 * sc);
        g.stroke();
      }
      }

      // ---- heading tape ----
      const hx = cx, hy = 34 * sc, hw = 380 * sc;
      this.panel(hx - hw / 2, hy - 18 * sc, hw, 36 * sc);
      g.save(); g.beginPath(); g.rect(hx - hw / 2, hy - 18 * sc, hw, 36 * sc); g.clip();
      const pxH = hw / 60;
      for (let d = Math.floor(s.headingDeg - 35); d <= s.headingDeg + 35; d++) {
        if (d % 5) continue;
        const x = hx + (d - s.headingDeg) * pxH, hd = mod(d, 360);
        g.strokeStyle = col; g.beginPath(); g.moveTo(x, hy + 18 * sc); g.lineTo(x, hy + (hd % 10 ? 12 : 8) * sc); g.stroke();
        if (hd % 10 === 0) {
          const lab = hd === 0 ? "N" : hd === 90 ? "E" : hd === 180 ? "S" : hd === 270 ? "W" : String(hd).padStart(3, "0");
          this.text(lab, x, hy - 4 * sc, fs(12), col, "center");
        }
      }
      g.restore();
      this.panel(hx - 30 * sc, hy + 22 * sc, 60 * sc, 24 * sc, col);
      this.text(`${String(Math.round(s.headingDeg) % 360).padStart(3, "0")}°`, hx, hy + 34 * sc, fs(16), col, "center", "700");

      // ---- speed and altitude tapes ----
      const tapeH = 300 * sc, tapeW = 74 * sc;
      const drawTape = (x, value, step, label, unitsPerPx, left) => {
        this.panel(x, cy - tapeH / 2, tapeW, tapeH);
        this.text(label, x + tapeW / 2, cy - tapeH / 2 - 12 * sc, fs(12), DIM, "center");
        g.save(); g.beginPath(); g.rect(x, cy - tapeH / 2, tapeW, tapeH); g.clip();
        const span = (tapeH / 2) * unitsPerPx;
        for (let t = Math.ceil((value - span) / step) * step; t <= value + span; t += step) {
          if (t < 0) continue;
          const y = cy - (t - value) / unitsPerPx;
          g.strokeStyle = col; g.beginPath();
          if (left) { g.moveTo(x + tapeW, y); g.lineTo(x + tapeW - 10 * sc, y); } else { g.moveTo(x, y); g.lineTo(x + 10 * sc, y); }
          g.stroke();
          this.text(`${t}`, left ? x + tapeW - 14 * sc : x + 14 * sc, y, fs(12), col, left ? "right" : "left");
        }
        g.restore();
        const bw = 78 * sc, bx = left ? x - 6 * sc : x + tapeW - bw + 6 * sc;
        g.fillStyle = "rgba(4,10,8,0.92)"; g.fillRect(bx, cy - 15 * sc, bw, 30 * sc);
        g.strokeStyle = col; g.lineWidth = 1.5; g.strokeRect(bx, cy - 15 * sc, bw, 30 * sc);
      };
      const tapeOff = info.cockpit ? 340 * sc : Math.max(340 * sc, Math.min(W / 2 - 40 * sc, 560 * sc));
      const spdX = cx - tapeOff, altX = cx + tapeOff - tapeW;
      drawTape(spdX, s.iasKts, 10, "IAS KTS", 40 / (tapeH / 2), true);
      this.text(`${Math.round(s.iasKts)}`.padStart(3, "0"), spdX + tapeW / 2 - 6 * sc, cy, fs(20), s.stallWarning ? ALERT : col, "center", "700");
      drawTape(altX, Math.max(0, s.altitudeFt), 100, "ALT FT", 400 / (tapeH / 2), false);
      this.text(`${Math.round(Math.max(0, s.altitudeFt))}`.padStart(4, "0"), altX + tapeW / 2 + 6 * sc, cy, fs(20), col, "center", "700");
      this.text(`AOA ${s.aoaDeg >= 0 ? "+" : ""}${s.aoaDeg.toFixed(1)}°`, spdX, cy + tapeH / 2 + 16 * sc, fs(12), col);
      this.text(`GS ${Math.round(s.groundSpeedKts)} KT`, spdX, cy + tapeH / 2 + 32 * sc, fs(12), col);
      this.text(`VSI ${s.vsFpm >= 0 ? "+" : ""}${Math.round(s.vsFpm)}`, altX, cy + tapeH / 2 + 16 * sc, fs(12), col);
      this.text(`AGL ${Math.round(s.aglFt)} FT`, altX, cy + tapeH / 2 + 32 * sc, fs(12), s.aglFt < 200 && !s.onGround ? WARN : col);

      // ---- warnings ----
      if (s.stallWarning && Math.floor(performance.now() / 300) % 2 === 0) this.text("STALL", cx, cy + 120 * sc, fs(28), ALERT, "center", "800");
      if (!s.gearDown && !s.onGround && s.aglFt < 300 && s.vsFpm < -100) this.text("GEAR UP", cx, cy + 150 * sc, fs(20), WARN, "center", "800");

      // ---- flight clock (top left) ----
      const ft = info.flightTime, mm = Math.floor(ft / 60), ss = ft - mm * 60;
      this.panel(10 * sc, 12 * sc, 136 * sc, 32 * sc, GREEN);
      this.text(`T+ ${String(mm).padStart(2, "0")}:${ss.toFixed(1).padStart(4, "0")}`, 20 * sc, 28 * sc, fs(17), "#ffffff", "left", "700");
      if (info.fps != null) this.text(`${info.fps.toFixed(0)} FPS`, 20 * sc, 58 * sc, fs(13), info.fps >= 50 ? GREEN : info.fps >= 30 ? WARN : ALERT);

      // ---- navigation box (top right) ----
      const nr = info.nextRing, rings = info.rings;
      const lines = [];
      if (nr < rings.length) {
        const [rx, ry, rz] = rings[nr];
        const brg = mod(deg(Math.atan2(rx - s.pos[0], -(rz - s.pos[2]))), 360);
        const dist = Math.hypot(rx - s.pos[0], rz - s.pos[2]) / C.NM_TO_METERS;
        lines.push([`RING ${nr + 1}: ${String(Math.round(brg)).padStart(3, "0")}°  ${dist.toFixed(1)} NM  ${Math.round(ry * C.METERS_TO_FEET)} FT`, WARN]);
      } else {
        const z = s.pos[2], x = s.pos[0];
        const brg = mod(deg(Math.atan2(-x, -(-1500 - z))), 360);
        lines.push([`RWY 36: ${String(Math.round(brg)).padStart(3, "0")}°  ${(Math.hypot(x, z) / C.NM_TO_METERS).toFixed(1)} NM  LAND`, WARN]);
      }
      const nw = 330 * sc;
      this.panel(W - nw - 12 * sc, 12 * sc, nw, (10 + 20 * lines.length) * sc);
      lines.forEach(([t, c], i) => this.text(t, W - nw - 2 * sc, (26 + 20 * i) * sc, fs(13), c));

      // ---- status block (bottom left) ----
      const bx = 14 * sc, bw = 250 * sc, bh = 152 * sc, by = H - bh - 14 * sc;
      this.panel(bx, by, bw, bh);
      const row = (i, label, val, c = col) => { this.text(label, bx + 10 * sc, by + (18 + 22 * i) * sc, fs(14), c); this.text(val, bx + 100 * sc, by + (18 + 22 * i) * sc, fs(14), c); };
      row(0, "THR", `${Math.round(s.throttle * 100)}%`);
      g.strokeStyle = col; g.strokeRect(bx + 160 * sc, by + 12 * sc, 80 * sc, 12 * sc); g.fillStyle = col; g.fillRect(bx + 160 * sc, by + 12 * sc, 80 * sc * s.throttle, 12 * sc);
      const flapSel = C.FLAP_ANGLES_DEG[s.flapsIdx], flapNow = s.flapPos != null ? s.flapPos : flapSel;
      row(1, "FLAPS", Math.abs(flapNow - flapSel) > 0.5 ? `${Math.round(flapNow)}° → ${flapSel}°` : `${flapSel}°`, Math.abs(flapNow - flapSel) > 0.5 ? WARN : col);
      row(2, "TRIM", `${s.pitchTrim >= 0 ? "+" : ""}${Math.round(s.pitchTrim * 100)}`);
      g.strokeRect(bx + 160 * sc, by + 56 * sc, 80 * sc, 12 * sc); g.fillRect(bx + 198 * sc + s.pitchTrim * 38 * sc, by + 56 * sc, 5 * sc, 12 * sc);
      row(3, "GEAR", s.gearPos > 0.99 ? "DOWN" : s.gearPos < 0.01 ? "UP" : "MOVING", s.gearPos > 0.99 ? col : WARN);
      if (s.brakes) this.text(s.onGround ? "BRAKES" : "AIRBRAKE", bx + 170 * sc, by + 84 * sc, fs(13), ALERT);
      row(4, "WIND", `${String(Math.round(info.windDir)).padStart(3, "0")}° / ${Math.round(info.windSpeed)} KT`);
      row(5, "G", `${s.gLoad >= 0 ? "+" : ""}${s.gLoad.toFixed(1)}`);

      // ---- camera / keys box (bottom right) ----
      const kw = 330 * sc, kh = 70 * sc, kx = W - kw - 14 * sc, ky = H - kh - 14 * sc;
      this.panel(kx, ky, kw, kh);
      this.text(`CAM [C]: ${info.camName.toUpperCase()}   ${(info.aircraftName || "Trainer").toUpperCase()}`, kx + 10 * sc, ky + 16 * sc, fs(13), col);
      this.text(`RINGS: ${info.passed}/${rings.length}`, kx + 10 * sc, ky + 36 * sc, fs(13), col);
      this.text(info.demo ? "[ESC] MENU  [R] RESTART  [SPACE] 2X" : "[ESC] MENU  [R] RESTART  [T] AUTO-TRIM", kx + 10 * sc, ky + 56 * sc, fs(12), DIM);

      // ---- demo banner (bottom centre) ----
      if (info.demo) {
        const dw = Math.min(520 * sc, W - 640 * sc), dh = 48 * sc, dx = cx - dw / 2, dy = H - dh - 14 * sc;
        if (dw > 160) {
          this.panel(dx, dy, dw, dh, "#78dcff");
          this.text(`DEMO FLIGHT · ${info.demo.phase}${info.speedMult > 1 ? "  2X" : ""}`, cx, dy + 15 * sc, fs(15), CYAN, "center", "700");
          this.text(info.demo.detail, cx, dy + 34 * sc, fs(12), "#cdebf5", "center");
        }
      }
      if (s.crashed && !s.scorecard) this.text(`CRASH: ${s.crashReason}`, cx, cy - 120 * sc, fs(24), ALERT, "center", "800");
    }
  }

  SF.HUD = HUD;
})();
