/* Skyline Flight: detailed procedural aircraft models: a low-wing turboprop, a high-wing trainer
 * and a light business jet. Everything is generated in code: lofted fuselages and NACA-section wings,
 * painted livery textures with windows and panel lines, hinged control surfaces, propellers or jet
 * nacelles, landing gear and lights. Each model is described by a spec; one builder makes all three.
 *
 * Axes: nose toward -Z, up +Y, right wing toward +X. The main wheels touch the ground at y = -1.65.
 * SF.AIRCRAFT_MODELS lists the models; SF.buildAircraftModel(id) builds one. Its userData holds the moving parts:
 *   prop (children[0] blades, children[1] blur disc), gear, elevator, rudder, aileronL, aileronR,
 *   flapL, flapR, strobe, beacon. Every hinged part deflects with rotation.x (radians).
 */
(function () {
  "use strict";
  const SF = (window.SF = window.SF || {});
  const V3 = (x, y, z) => new THREE.Vector3(x, y, z);
  const lerp = (a, b, t) => a + (b - a) * t;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  // ---------------------------------------------------------------------------
  // Geometry helpers
  // ---------------------------------------------------------------------------
  /** Skin a list of closed rings (same point count) into a mesh. u runs along the rings, v around. */
  function loft(rings, opts = {}) {
    const n = rings.length, m = rings[0].length;
    const pos = [], uv = [], idx = [];
    const us = opts.u || rings.map((_, i) => i / (n - 1));
    for (let i = 0; i < n; i++) {
      for (let j = 0; j <= m; j++) {
        const p = rings[i][j % m];
        pos.push(p.x, p.y, p.z);
        uv.push(us[i], j / m);
      }
    }
    const w = m + 1;
    for (let i = 0; i < n - 1; i++) {
      for (let j = 0; j < m; j++) {
        const a = i * w + j, b = a + 1, c = a + w, d = c + 1;
        if (opts.flip) idx.push(a, b, c, b, d, c); else idx.push(a, c, b, b, c, d);
      }
    }
    // flat caps (fan from the ring centroid)
    const cap = (ring, uVal, reverse) => {
      const c = new THREE.Vector3();
      ring.forEach((p) => c.add(p));
      c.divideScalar(ring.length);
      const base = pos.length / 3;
      pos.push(c.x, c.y, c.z); uv.push(uVal, 0.5);
      ring.forEach((p) => { pos.push(p.x, p.y, p.z); uv.push(uVal, 0.5); });
      for (let j = 0; j < m; j++) {
        const a = base + 1 + j, b = base + 1 + ((j + 1) % m);
        if (reverse !== !!opts.flip) idx.push(base, a, b); else idx.push(base, b, a);
      }
    };
    if (opts.capStart) cap(rings[0], us[0], false);
    if (opts.capEnd) cap(rings[n - 1], us[n - 1], true);
    // orient every triangle outward: closed lofts are near-convex, so faces should point away from the centroid
    let cx = 0, cy = 0, cz = 0;
    const nv = pos.length / 3;
    for (let i = 0; i < nv; i++) { cx += pos[3 * i]; cy += pos[3 * i + 1]; cz += pos[3 * i + 2]; }
    cx /= nv; cy /= nv; cz /= nv;
    let score = 0;
    const P = (i) => [pos[3 * i], pos[3 * i + 1], pos[3 * i + 2]];
    for (let t = 0; t < idx.length; t += 3) {
      const a = P(idx[t]), b = P(idx[t + 1]), c = P(idx[t + 2]);
      const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
      const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
      score += nx * ((a[0] + b[0] + c[0]) / 3 - cx) + ny * ((a[1] + b[1] + c[1]) / 3 - cy) + nz * ((a[2] + b[2] + c[2]) / 3 - cz);
    }
    if (score < 0) for (let t = 0; t < idx.length; t += 3) { const tmp = idx[t + 1]; idx[t + 1] = idx[t + 2]; idx[t + 2] = tmp; }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    geo.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    return geo;
  }

  /** NACA 4-digit section as [x, y] pairs (chord 1): upper surface TE->LE, then lower LE->TE. */
  function naca(m, p, t, k = 22) {
    const pts = [];
    const surf = (x, upper) => {
      const yt = 5 * t * (0.2969 * Math.sqrt(x) - 0.126 * x - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1036 * x ** 4);
      let yc = 0, dy = 0;
      if (m > 0) {
        if (x < p) { yc = (m / (p * p)) * (2 * p * x - x * x); dy = ((2 * m) / (p * p)) * (p - x); }
        else { yc = (m / (1 - p) ** 2) * (1 - 2 * p + 2 * p * x - x * x); dy = ((2 * m) / (1 - p) ** 2) * (p - x); }
      }
      const th = Math.atan(dy), s = upper ? 1 : -1;
      return [x - s * yt * Math.sin(th), yc + s * yt * Math.cos(th)];
    };
    const xs = [];
    for (let i = 0; i <= k; i++) xs.push(0.5 * (1 - Math.cos((Math.PI * i) / k)));
    for (let i = k; i >= 0; i--) pts.push(surf(xs[i], true));
    for (let i = 1; i < k; i++) pts.push(surf(xs[i], false));
    return pts;
  }

  /** Points of a section between chord fractions a..b, ordered as a closed ring. */
  function sliceSection(sec, a, b) {
    const k = (sec.length + 2) / 2; // points per surface incl. LE
    const upper = sec.slice(0, k), lower = sec.slice(k - 1).concat([sec[0]]);
    const pick = (arr) => arr.filter(([x]) => x >= a - 1e-6 && x <= b + 1e-6);
    const interp = (arr, x) => {
      for (let i = 0; i < arr.length - 1; i++) {
        const [x0, y0] = arr[i], [x1, y1] = arr[i + 1];
        if ((x - x0) * (x - x1) <= 0 && x0 !== x1) return [x, y0 + ((y1 - y0) * (x - x0)) / (x1 - x0)];
      }
      return arr[0];
    };
    const up = pick(upper), lo = pick(lower);
    // make sure the cut edges are exact
    if (a > 0) { up.push(interp(upper, a)); lo.unshift(interp(lower, a)); }
    if (b < 1) { up.unshift(interp(upper, b)); lo.push(interp(lower, b)); }
    return up.concat(lo);
  }

  /** Place a 2-D section (x along chord, y thickness) as a 3-D ring of a horizontal surface. */
  function placeH(sec, x, y, zLE, chord, twistDeg = 0, thick = 1) {
    const tw = (twistDeg * Math.PI) / 180, qc = 0.25;
    return sec.map(([px, py]) => {
      const cx = (px - qc) * chord, cy = py * chord * thick;
      // twist about the quarter chord (positive = leading edge up)
      const zz = cx * Math.cos(tw) + cy * Math.sin(tw), yy = -cx * Math.sin(tw) + cy * Math.cos(tw);
      return V3(x, y + yy, zLE + qc * chord + zz);
    });
  }

  /** Wrap a geometry built in plane coordinates into a hinge: rotation.x of the returned inner object turns it about p0->p1. */
  function hinged(geo, mat, p0, p1) {
    const outer = new THREE.Group();
    outer.position.copy(p0);
    const dir = p1.clone().sub(p0).normalize();
    outer.quaternion.setFromUnitVectors(V3(1, 0, 0), dir);
    const inv = outer.quaternion.clone().invert();
    geo.translate(-p0.x, -p0.y, -p0.z);
    geo.applyQuaternion(inv);
    geo.computeVertexNormals();
    const inner = new THREE.Group();
    const mesh = new THREE.Mesh(geo, mat);
    mesh.castShadow = true; mesh.receiveShadow = true;
    inner.add(mesh);
    outer.add(inner);
    return { outer, inner };
  }

  /** A tapered rod between two points (struts, legs, antennas). */
  function rod(a, b, r0, r1, mat, segs = 8, flatten = 1) {
    const len = a.distanceTo(b);
    const geo = new THREE.CylinderGeometry(r1, r0, len, segs);
    geo.scale(1, 1, flatten);
    const m = new THREE.Mesh(geo, mat);
    m.position.copy(a).add(b).multiplyScalar(0.5);
    m.quaternion.setFromUnitVectors(V3(0, 1, 0), b.clone().sub(a).normalize());
    m.castShadow = true;
    return m;
  }

  function canvas(w, h, draw) {
    const cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    draw(cv.getContext("2d"), w, h);
    return cv;
  }

  // ---------------------------------------------------------------------------
  // Fuselage from a station table
  // ---------------------------------------------------------------------------
  // Station rows: z, half-width, height above centre, depth below centre, centre y, superellipse exponent
  function makeFuselage(table) {
    const Z0 = table[0][0], Z1 = table[table.length - 1][0];
    const station = (z) => {
      let i = 0;
      while (i < table.length - 2 && table[i + 1][0] < z) i++;
      const s0 = table[Math.max(0, i - 1)], s1 = table[i], s2 = table[i + 1], s3 = table[Math.min(table.length - 1, i + 2)];
      const t = clamp((z - s1[0]) / (s2[0] - s1[0]), 0, 1);
      const cr = (a, b, c, d) => 0.5 * (2 * b + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (-a + 3 * b - 3 * c + d) * t * t * t);
      const out = [z];
      for (let k = 1; k < 6; k++) out.push(cr(s0[k], s1[k], s2[k], s3[k]));
      return out;
    };
    const RING = 60;
    const ring = (z) => {
      const [, w, top, bot, yc, n] = station(z);
      const e = 2 / n, r = [];
      for (let j = 0; j < RING; j++) {
        const th = -Math.PI / 2 + (2 * Math.PI * j) / RING; // start at the belly so the seam hides underneath
        const c = Math.cos(th), s = Math.sin(th);
        r.push(V3(w * Math.sign(c) * Math.abs(c) ** e, yc + (s >= 0 ? top : bot) * Math.sign(s) * Math.abs(s) ** e, z));
      }
      return r;
    };
    /** texture v (0..1 from the belly, right side first) of the point at height yAbove the centre line */
    const vAt = (z, yAbove) => {
      const [, , top, bot, , n] = station(z);
      const sN = clamp(yAbove / (yAbove >= 0 ? top : bot), -1, 1);
      return (Math.sign(sN) * Math.asin(Math.abs(sN) ** (n / 2)) + Math.PI / 2) / (2 * Math.PI);
    };
    /** same, with the height given as a fraction of the local half-height (-1 belly .. 1 roof) */
    const vF = (z, fr) => { const st = station(z); return vAt(z, fr * (fr >= 0 ? st[2] : st[3])); };
    const top = (z) => { const st = station(z); return st[4] + st[2]; };
    const geometry = () => {
      const zs = [];
      const N = 90;
      for (let i = 0; i <= N; i++) { const t = i / N; zs.push(lerp(Z0, Z1, t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t)) * 0.35 + lerp(Z0, Z1, t) * 0.65); }
      return loft(zs.map(ring), { u: zs.map((z) => (z - Z0) / (Z1 - Z0)), capEnd: true });
    };
    return { Z0, Z1, station, vAt, vF, top, geometry };
  }

  /** Rounded-rectangle window outline centred on (zc, height yc). */
  function roundWin(zc, yc, hw, hh, sq = 0.5) {
    const p = [];
    for (let i = 0; i < 20; i++) {
      const a = (2 * Math.PI * i) / 20, c = Math.cos(a), s = Math.sin(a);
      p.push([zc + hw * Math.sign(c) * Math.abs(c) ** sq, yc + hh * Math.sign(s) * Math.abs(s) ** sq]);
    }
    return p;
  }

  /** Paint the fuselage livery: base colour, sweep, pinstripe, windows, panel lines and registration. */
  function fuselageTextures(F, spec) {
    const L = spec.livery, W = 2048, H = 1024;
    const U = (z) => ((z - F.Z0) / (F.Z1 - F.Z0)) * W;
    const Y = (v) => (1 - v) * H;
    const sides = (fn) => { fn((v) => Y(v), 1); fn((v) => Y(1 - v), -1); };
    const polySide = (g, pts, yf) => {
      g.beginPath();
      pts.forEach(([z, ya], i) => { const x = U(z), y = yf(F.vAt(z, ya)); i ? g.lineTo(x, y) : g.moveTo(x, y); });
      g.closePath();
    };
    const ws = spec.windshield; // [z0, frac at z0, z1, frac at z1]
    const windshieldPath = (g) => {
      g.beginPath();
      g.moveTo(U(ws[0]), Y(F.vF(ws[0], ws[1])));
      for (let i = 1; i <= 8; i++) { const t = i / 8, z = lerp(ws[0], ws[2], t); g.lineTo(U(z), Y(F.vF(z, lerp(ws[1], ws[3], Math.sqrt(t))))); }
      for (let i = 8; i >= 0; i--) { const t = i / 8, z = lerp(ws[0], ws[2], t); g.lineTo(U(z), Y(1 - F.vF(z, lerp(ws[1], ws[3], Math.sqrt(t))))); }
      g.closePath();
    };
    const sweepTop = (t) => { const k = clamp((t - L.sweepStart) / (1 - L.sweepStart), 0, 1); return L.sweepLow + (L.sweepHigh - L.sweepLow) * k * k * (3 - 2 * k); };
    const color = canvas(W, H, (g) => {
      g.fillStyle = L.base; g.fillRect(0, 0, W, H);
      sides((yf) => {
        const n = 70, z0 = F.Z0, z1 = F.Z1;
        g.fillStyle = L.main;
        g.beginPath();
        for (let i = 0; i <= n; i++) { const t = i / n, z = lerp(z0, z1, t); g.lineTo(U(z), yf(F.vF(z, sweepTop(t)))); }
        g.lineTo(U(z1), yf(0)); g.lineTo(U(z0), yf(0));
        g.fill();
        g.strokeStyle = L.accent; g.lineWidth = 7;
        g.beginPath();
        for (let i = 0; i <= n; i++) { const t = i / n, z = lerp(z0 + 0.1, z1 - 0.05, t); g.lineTo(U(z), yf(F.vF(z, sweepTop(t) + 0.1))); }
        g.stroke();
        if (L.accent2) {
          g.strokeStyle = L.accent2; g.lineWidth = 4;
          g.beginPath();
          for (let i = 0; i <= n; i++) { const t = i / n, z = lerp(z0 + 0.15, z1 - 0.1, t); g.lineTo(U(z), yf(F.vF(z, sweepTop(t) + 0.17))); }
          g.stroke();
        }
      });
      g.fillStyle = L.main; g.fillRect(0, Y(0.08), W, H); g.fillRect(0, 0, W, Y(0.92));
      if (L.nose) { g.fillStyle = L.nose; g.fillRect(0, 0, U(F.Z0 + L.noseLen), H); }
      // windows
      g.fillStyle = L.glass;
      sides((yf) => spec.windows.forEach((w) => { polySide(g, w, yf); g.fill(); }));
      windshieldPath(g); g.fill();
      g.strokeStyle = "#c3c9d0"; g.lineWidth = 4;
      sides((yf) => spec.windows.forEach((w) => { polySide(g, w, yf); g.stroke(); }));
      windshieldPath(g); g.stroke();
      g.fillStyle = "#c3c9d0"; g.fillRect(U(ws[0]), Y(0.5) - 3, U(ws[2]) - U(ws[0]), 6);
      // panel lines and doors
      g.strokeStyle = "rgba(55,65,78,0.42)"; g.lineWidth = 2;
      spec.frames.forEach((z) => { g.beginPath(); g.moveTo(U(z), 0); g.lineTo(U(z), H); g.stroke(); });
      sides((yf, side) => (spec.doors || []).forEach(([za, zb, ya, yb, which]) => {
        if (which && which !== side) return;
        const zc = (za + zb) / 2;
        g.strokeRect(U(za), yf(F.vAt(zc, yb)), U(zb) - U(za), yf(F.vAt(zc, ya)) - yf(F.vAt(zc, yb)));
      }));
      // registration, reading normally from each side
      g.font = "bold 46px Helvetica, Arial, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
      g.fillStyle = L.reg;
      const [zr, fr] = spec.regAt;
      g.save(); g.translate(U(zr), Y(F.vF(zr, fr))); g.scale(-1, 1.25); g.fillText(spec.registration, 0, 0); g.restore();
      g.save(); g.translate(U(zr), Y(1 - F.vF(zr, fr))); g.scale(1, -1.25); g.fillText(spec.registration, 0, 0); g.restore();
    });
    const rough = canvas(W, H, (g) => {
      g.fillStyle = "rgb(0,92,0)"; g.fillRect(0, 0, W, H);
      g.fillStyle = "rgb(0,10,0)";
      sides((yf) => spec.windows.forEach((w) => { polySide(g, w, yf); g.fill(); }));
      windshieldPath(g); g.fill();
    });
    const tex = (cv, srgb) => { const t = new THREE.CanvasTexture(cv); t.anisotropy = 8; if (srgb) t.colorSpace = THREE.SRGBColorSpace; return t; };
    return { map: tex(color, true), roughnessMap: tex(rough, false) };
  }

  /** A strip texture across a surface's span (u): base colour with bands [from, to, colour]. */
  function bandTexture(base, bands) {
    const cv = canvas(512, 8, (c, W, H) => {
      c.fillStyle = base; c.fillRect(0, 0, W, H);
      bands.forEach(([a, b, col]) => { c.fillStyle = col; c.fillRect(W * a, 0, W * (b - a), H); });
    });
    const t = new THREE.CanvasTexture(cv);
    t.colorSpace = THREE.SRGBColorSpace;
    return t;
  }

  // ---------------------------------------------------------------------------
  // Aircraft specs
  // ---------------------------------------------------------------------------
  const SPECS = {
    turboprop: {
      name: "Turboprop", blurb: "Sleek low-wing single, retractable gear",
      stations: [
        [-4.30, 0.25, 0.25, 0.25, 0.0, 2.2], [-4.05, 0.355, 0.355, 0.355, 0.0, 2.3], [-3.50, 0.44, 0.45, 0.44, 0.02, 2.4],
        [-2.80, 0.505, 0.53, 0.50, 0.04, 2.5], [-2.20, 0.56, 0.61, 0.55, 0.05, 2.6], [-1.60, 0.60, 0.74, 0.58, 0.06, 2.7],
        [-0.90, 0.62, 0.785, 0.60, 0.06, 2.8], [0.20, 0.62, 0.775, 0.60, 0.06, 2.8], [1.00, 0.56, 0.70, 0.54, 0.08, 2.7],
        [1.90, 0.44, 0.555, 0.43, 0.13, 2.5], [2.90, 0.31, 0.39, 0.30, 0.19, 2.4], [3.80, 0.19, 0.24, 0.18, 0.24, 2.2],
        [4.40, 0.09, 0.11, 0.08, 0.27, 2.1], [4.62, 0.03, 0.035, 0.03, 0.28, 2.0],
      ],
      livery: { base: "#f7f8fa", main: "#163f9a", accent: "#e0262f", glass: "#0b141d", reg: "#33415a", sweepStart: 0.42, sweepLow: -0.45, sweepHigh: 0.8 },
      windows: [[[-1.62, 0.36], [-1.5, 0.66], [-1.02, 0.74], [-0.98, 0.36]], roundWin(-0.45, 0.47, 0.17, 0.15), roundWin(0.05, 0.47, 0.17, 0.15), roundWin(0.55, 0.45, 0.16, 0.14), roundWin(1.02, 0.42, 0.13, 0.12)],
      windshield: [-2.22, 0.45, -1.55, 0.9],
      frames: [-3.9, -2.4, 1.45, 2.4, 3.4], doors: [[-0.82, -0.1, -0.2, 0.7, -1], [-3.75, -2.6, -0.1, 0.3]],
      registration: "N850SF", regAt: [1.75, 0.05],
      wing: {
        y0: -0.3, dihedral: 5, sec: [0.02, 0.4, 0.14], span: 6.0, xRoot: 0.15,
        at: (x) => ({ chord: 1.9 - (x / 6) * 0.85, zLE: -1.0 + x * 0.075 }),
        flap: [0.62, 3.0], aileron: [3.12, 5.5], tip: 5.62, bands: [[0.95, 1, "#163f9a"], [0.935, 0.947, "#e0262f"]],
        fairing: true, landingLight: 2.2,
      },
      htail: { y: 0.36, half: 1.8, at: (x) => ({ chord: 1.0 - (x / 1.8) * 0.38, zLE: 3.62 + (x / 1.8) * 0.3 }), dihedral: 0 },
      fin: { y0: 0.3, y1: 1.85, at: (t) => ({ chord: 1.55 - t * 0.75, zLE: 3.0 + t * 1.25 }), bands: [[0.18, 1, "#163f9a"], [0.12, 0.18, "#e0262f"]], dorsal: [1.3, 3.15, 0.36] },
      prop: { blades: 4, R: 1.15, z: -4.46, spinner: [0.245, 0.62, -4.32], spinnerColor: "white", sweep: 0.12 },
      exhaust: { z: [-3.45, -3.0] },
      gear: { type: "retract", mainX: 1.75, mainZ: null, noseZ: -3.2, noseTop: -0.45 },
      strobeTail: 4.64, eye: [0.62, 1.65], chaseScale: 1.1,
    },
    trainer: {
      name: "Trainer", blurb: "Classic high-wing four-seater, fixed gear",
      stations: [
        [-4.18, 0.27, 0.27, 0.27, -0.03, 2.2], [-4.02, 0.41, 0.39, 0.40, -0.03, 2.3], [-3.72, 0.51, 0.49, 0.50, -0.01, 2.5],
        [-3.22, 0.565, 0.56, 0.56, 0.01, 2.8], [-2.76, 0.585, 0.60, 0.60, 0.03, 3.0], [-2.36, 0.60, 0.70, 0.62, 0.05, 3.1],
        [-1.92, 0.61, 0.79, 0.62, 0.05, 3.2], [-1.20, 0.61, 0.815, 0.62, 0.05, 3.2], [-0.25, 0.60, 0.80, 0.60, 0.06, 3.1],
        [0.55, 0.52, 0.70, 0.52, 0.08, 2.9], [1.45, 0.40, 0.53, 0.42, 0.13, 2.7], [2.45, 0.285, 0.37, 0.30, 0.19, 2.5],
        [3.35, 0.185, 0.25, 0.185, 0.24, 2.3], [4.05, 0.105, 0.145, 0.10, 0.27, 2.2], [4.38, 0.035, 0.05, 0.035, 0.28, 2.0],
      ],
      livery: { base: "#f7f8fa", main: "#b5182b", accent: "#f2b233", accent2: "#1d2f6f", glass: "#0d1822", reg: "#1d2f6f", sweepStart: 0.25, sweepLow: -0.2, sweepHigh: 0.55 },
      windows: [[[-1.86, 0.30], [-1.86, 0.70], [-1.0, 0.74], [-0.98, 0.30]], [[-0.9, 0.30], [-0.9, 0.73], [-0.1, 0.70], [0.1, 0.32]], [[0.25, 0.33], [0.2, 0.62], [0.75, 0.52], [0.9, 0.36]]],
      windshield: [-2.42, 0.55, -1.86, 0.9],
      frames: [-3.0, -2.78, 1.2, 2.2, 3.1], doors: [[-1.95, -0.92, -0.45, 0.76]],
      registration: "N172SK", regAt: [1.95, 0.25],
      wing: {
        y0: 0.9, dihedral: 1.7, sec: [0.02, 0.4, 0.12], span: 5.5, xRoot: 0.2,
        at: (x) => { const out = Math.max(0, x - 2.5); return { chord: 1.63 - (out / 3.0) * 0.52, zLE: -1.12 + out * 0.055 }; },
        flap: [0.62, 2.55], aileron: [2.68, 4.98], tip: 5.15, bands: [[0.93, 1, "#b5182b"], [0.91, 0.925, "#f2b233"]],
        struts: true, landingLight: -1.9,
      },
      htail: { y: 0.24, half: 1.8, at: (x) => ({ chord: 0.98 - (x / 1.8) * 0.34, zLE: 3.5 + (x / 1.8) * 0.22 }), dihedral: 0 },
      fin: { y0: 0.3, y1: 1.85, at: (t) => ({ chord: 1.5 - t * 0.72, zLE: 2.95 + t * 1.02 }), bands: [[0.6, 0.66, "#f2b233"], [0.66, 1, "#b5182b"]], dorsal: [1.6, 3.1, 0.32] },
      prop: { blades: 2, R: 0.94, z: -4.36, spinner: [0.26, 0.42, -4.2], spinnerColor: "main", sweep: 0 },
      exhaust: null,
      gear: { type: "fixed", mainX: 1.18, mainZ: -0.5, noseZ: -3.3, noseTop: -0.5 },
      strobeTail: 4.42, eye: [0.68, 1.3], chaseScale: 1,
    },
    jet: {
      name: "Business Jet", blurb: "Swept wing, T-tail, twin rear engines",
      stations: [
        [-6.25, 0.04, 0.04, 0.04, -0.12, 2.0], [-6.05, 0.27, 0.25, 0.25, -0.13, 2.0], [-5.65, 0.47, 0.45, 0.44, -0.11, 2.0],
        [-5.05, 0.64, 0.63, 0.60, -0.07, 2.05], [-4.35, 0.76, 0.81, 0.72, -0.01, 2.1], [-3.6, 0.82, 0.89, 0.78, 0.02, 2.1],
        [-2.5, 0.84, 0.91, 0.80, 0.02, 2.1], [1.6, 0.84, 0.91, 0.80, 0.02, 2.1], [3.0, 0.78, 0.85, 0.70, 0.06, 2.1],
        [4.5, 0.63, 0.71, 0.52, 0.14, 2.1], [5.8, 0.43, 0.51, 0.32, 0.26, 2.1], [6.8, 0.23, 0.31, 0.16, 0.36, 2.0],
        [7.35, 0.06, 0.08, 0.05, 0.42, 2.0],
      ],
      livery: { base: "#f8f9fb", main: "#13306f", accent: "#5d8fd8", glass: "#0a1219", reg: "#13306f", sweepStart: 0.1, sweepLow: -0.3, sweepHigh: 0.62 },
      windows: [[[-4.15, 0.32], [-4.05, 0.62], [-3.5, 0.7], [-3.45, 0.32]], roundWin(-2.4, 0.38, 0.17, 0.2, 0.7), roundWin(-1.55, 0.38, 0.17, 0.2, 0.7), roundWin(-0.7, 0.38, 0.17, 0.2, 0.7), roundWin(0.15, 0.38, 0.17, 0.2, 0.7), roundWin(1.0, 0.38, 0.17, 0.2, 0.7)],
      windshield: [-4.75, 0.3, -4.1, 0.78],
      frames: [-5.4, 2.6, 4.2, 6.0], doors: [[-3.25, -2.75, -0.55, 0.75, -1]],
      registration: "N24PJ", regAt: [3.4, -0.1],
      wing: {
        y0: -0.45, dihedral: 4, sec: [0.02, 0.4, 0.12], span: 7.6, xRoot: 0.25,
        at: (x) => ({ chord: 2.7 - (x / 7.6) * 1.75, zLE: -0.6 + x * Math.tan((24 * Math.PI) / 180) }),
        flap: [0.85, 3.5], aileron: [3.62, 6.7], tip: 6.82, bands: [[0.965, 1, "#13306f"]],
        fairing: true, winglet: true, landingLight: 1.2,
      },
      htail: { y: 2.62, half: 2.7, at: (x) => ({ chord: 1.35 - (x / 2.7) * 0.65, zLE: 6.05 + x * Math.tan((30 * Math.PI) / 180) }), dihedral: 2, onFin: true },
      fin: { y0: 0.5, y1: 2.62, at: (t) => ({ chord: 2.5 - t * 1.15, zLE: 4.55 + t * 1.75 }), bands: [[0.0, 1, "#f8f9fb"], [0.35, 0.42, "#13306f"], [0.45, 0.48, "#8fb3e8"]], dorsal: [3.0, 4.7, 0.45], sec: 0.11 },
      prop: null,
      engines: { x: 1.42, y: 0.62, z0: 2.7, z1: 5.55, r: 0.43 },
      gear: { type: "retract", mainX: 1.55, mainZ: 1.25, noseZ: -4.7, noseTop: -0.62 },
      strobeTail: 7.4, eye: [0.55, 4.0], chaseScale: 1.6,
    },
  };

  // ---------------------------------------------------------------------------
  // The builder
  // ---------------------------------------------------------------------------
  function buildAircraft(id) {
    const spec = SPECS[id] || SPECS.turboprop;
    const L = spec.livery;
    const F = makeFuselage(spec.stations);
    const g = new THREE.Group();
    const add = (obj) => { obj.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } }); g.add(obj); return obj; };
    const physical = (o) => new THREE.MeshPhysicalMaterial(Object.assign({ roughness: 0.35, metalness: 0.05, clearcoat: 0.7, clearcoatRoughness: 0.14 }, o));
    const white = physical({ color: 0xf6f7f9 });
    const whiteDS = physical({ color: 0xf6f7f9, side: THREE.DoubleSide });
    const mainPaint = physical({ color: L.main });
    const metal = new THREE.MeshStandardMaterial({ color: 0xb8bec6, roughness: 0.3, metalness: 0.9 });
    const dark = new THREE.MeshStandardMaterial({ color: 0x24272c, roughness: 0.6, metalness: 0.3 });
    const rubber = new THREE.MeshStandardMaterial({ color: 0x141518, roughness: 0.92, metalness: 0 });
    const propMat = new THREE.MeshStandardMaterial({ color: 0x1b1d21, roughness: 0.5, metalness: 0.4 });
    const lamp = (color, x, y, z, r = 0.05) => { const m = new THREE.Mesh(new THREE.SphereGeometry(r, 10, 8), new THREE.MeshBasicMaterial({ color })); m.position.set(x, y, z); g.add(m); return m; };

    // fuselage
    add(new THREE.Mesh(F.geometry(), physical(Object.assign({ color: 0xffffff, roughness: 1 }, fuselageTextures(F, spec)))));

    // wing
    const W = spec.wing, sec = naca(W.sec[0], W.sec[1], W.sec[2]), HINGE = 0.72;
    const tanD = Math.tan((W.dihedral * Math.PI) / 180);
    const wingAt = (x) => Object.assign({ y: W.y0 + x * tanD, twist: -2 * clamp(x / W.span, 0, 1) }, W.at(x));
    const wingPiece = (x0, x1, a, b, n, side, opts = {}) => {
      const part = sliceSection(sec, a, b), rs = [], us = [];
      for (let i = 0; i <= n; i++) {
        const x = lerp(x0, x1, i / n), w = wingAt(x);
        rs.push(placeH(part, side * x, w.y, w.zLE, w.chord, w.twist));
        us.push(x / W.span);
      }
      return loft(rs, Object.assign({ u: us }, opts));
    };
    const wingMat = physical({ color: 0xffffff, map: bandTexture("#f7f8fa", W.bands) });
    const hingeOf = (x, side) => { const w = wingAt(x); return V3(side * x, w.y, w.zLE + HINGE * w.chord); };
    const surfaces = {};
    const [F0, F1] = W.flap, [A0, A1] = W.aileron, XT = W.tip;
    for (const side of [-1, 1]) {
      add(new THREE.Mesh(wingPiece(W.xRoot, XT, 0, HINGE, 30, side), wingMat));
      add(new THREE.Mesh(wingPiece(W.xRoot, F0, HINGE, 1, 2, side, { capEnd: true }), wingMat));
      add(new THREE.Mesh(wingPiece(F1, A0, HINGE, 1, 1, side, { capStart: true, capEnd: true }), wingMat));
      add(new THREE.Mesh(wingPiece(A1, XT, HINGE, 1, 1, side, { capStart: true }), wingMat));
      const tipLen = W.span - XT, tipRings = [], tipU = [];
      [[0, 1, 1], [0.45, 0.985, 0.8], [0.8, 0.95, 0.45], [1, 0.88, 0.1]].forEach(([f, cs, ts]) => {
        const x = XT + f * tipLen, w = wingAt(x);
        tipRings.push(placeH(sec, side * x, w.y, w.zLE + (1 - cs) * 0.25 * w.chord, w.chord * cs, w.twist, W.winglet ? 1 : ts));
        tipU.push(x / W.span);
      });
      if (W.winglet) {
        // blended winglet: sections turning upward and sweeping back
        const base = wingAt(W.span);
        for (let i = 1; i <= 6; i++) {
          const t = i / 6, ang = (Math.PI / 2) * Math.min(1, t * 1.6);
          const r = 0.35, x = W.span + r * Math.sin(Math.min(ang, Math.PI / 2)) * (t < 0.6 ? 1 : 1), y = base.y + (t * 0.95 + (1 - Math.cos(ang)) * 0.1);
          const chord = base.chord * lerp(0.9, 0.45, t), zLE = base.zLE + t * 0.55;
          const pts = sec.map(([px, py]) => {
            const cx = (px - 0.25) * chord, cy = py * chord * lerp(1, 0.7, t);
            // rotate the thickness direction from vertical toward horizontal as the winglet turns up
            return V3(side * (x + cy * Math.sin(ang)), y + cy * Math.cos(ang), zLE + 0.25 * chord + cx);
          });
          tipRings.push(pts); tipU.push(1);
        }
      }
      add(new THREE.Mesh(loft(tipRings, { u: tipU, capEnd: true }), wingMat));
      const flap = hinged(wingPiece(F0, F1, HINGE, 1, 8, side, { capStart: true, capEnd: true }), white, hingeOf(F0, side), hingeOf(F1, side));
      const ail = hinged(wingPiece(A0, A1, HINGE, 1, 10, side, { capStart: true, capEnd: true }), white, hingeOf(A0, side), hingeOf(A1, side));
      add(flap.outer); add(ail.outer);
      surfaces[side < 0 ? "flapL" : "flapR"] = flap.inner;
      surfaces[side < 0 ? "aileronL" : "aileronR"] = ail.inner;
      if (W.fairing) {
        const fr = [], w0 = wingAt(W.xRoot + 0.2), st = F.station(w0.zLE + w0.chord * 0.4);
        for (let i = 0; i <= 10; i++) {
          const t = i / 10, z = lerp(w0.zLE - 0.2, w0.zLE + w0.chord + 0.35, t), bulge = Math.sin(Math.PI * t) ** 0.6, sz = F.station(z);
          const belly = sz[4] - sz[3];
          fr.push([V3(side * 0.05, belly - 0.02 * bulge, z), V3(side * (sz[1] * 0.75 + 0.2 * bulge), belly + 0.08, z), V3(side * (sz[1] + 0.12 * bulge), w0.y + 0.12 + 0.05 * bulge, z)]);
        }
        void st;
        add(new THREE.Mesh(loft(fr, { u: fr.map(() => 0.01) }), whiteDS));
      }
      if (W.struts) {
        const wS = wingAt(2.45);
        add(rod(V3(side * 0.56, -0.32, -0.95), V3(side * 2.45, wS.y - 0.05, wS.zLE + 0.42), 0.055, 0.045, white, 10, 0.35));
      }
      const tipW = wingAt(W.span - 0.05);
      const tipX = W.winglet ? W.span + 0.02 : W.span - 0.02;
      lamp(side < 0 ? 0xff2a2a : 0x2aff5a, side * tipX, tipW.y, tipW.zLE + 0.15);
      surfaces["strobe" + side] = lamp(0xffffff, side * tipX, tipW.y, tipW.zLE + tipW.chord * 0.6, 0.045);
    }
    if (W.landingLight) { const x = Math.abs(W.landingLight), s2 = Math.sign(W.landingLight), w = wingAt(x); lamp(0xfff6d8, s2 * x, w.y, w.zLE + 0.02, 0.055); if (W.landingLight > 0) lamp(0xfff6d8, -x, w.y, w.zLE + 0.02, 0.055); }

    // fin and rudder
    const FN = spec.fin, fsec = naca(0, 0.4, FN.sec || 0.1), RH = 0.68;
    const finAt = (y) => FN.at((y - FN.y0) / (FN.y1 - FN.y0));
    const placeV = (s2, y, zLE, chord, thick = 1) => s2.map(([px, py]) => V3(py * chord * thick, y, zLE + px * chord));
    const finRings = [], rudRings = [], finU = [];
    for (let i = 0; i <= 12; i++) {
      const y = lerp(FN.y0, FN.y1, i / 12), f = finAt(y);
      finRings.push(placeV(sliceSection(fsec, 0, RH), y, f.zLE, f.chord));
      rudRings.push(placeV(sliceSection(fsec, RH, 1), y, f.zLE, f.chord));
      finU.push(i / 12);
    }
    const finMat = physical({ color: 0xffffff, map: bandTexture("#f7f8fa", FN.bands) });
    add(new THREE.Mesh(loft(finRings, {}), finMat));
    const fTop = finAt(FN.y1);
    if (!spec.htail.onFin) {
      const capR = [], capU = [];
      [[0, 1, 1], [0.05, 0.96, 0.6], [0.08, 0.9, 0.15]].forEach(([dy, cs, ts]) => { capR.push(placeV(fsec, FN.y1 + dy, fTop.zLE + (1 - cs) * 0.2 * fTop.chord, fTop.chord * cs, ts)); capU.push(1); });
      add(new THREE.Mesh(loft(capR, { u: capU, capEnd: true }), finMat));
    } else {
      // bullet fairing where the T-tail meets the fin
      const bul = [];
      for (let i = 0; i <= 10; i++) {
        const t = i / 10, z = lerp(fTop.zLE - 0.25, fTop.zLE + fTop.chord + 0.25, t), r = 0.13 * Math.sin(Math.PI * t) ** 0.5 + 0.005, ring = [];
        for (let j = 0; j < 14; j++) { const a = (2 * Math.PI * j) / 14; ring.push(V3(r * Math.cos(a), FN.y1 + r * 0.9 * Math.sin(a), z)); }
        bul.push(ring);
      }
      add(new THREE.Mesh(loft(bul, { u: bul.map(() => 0.9) }), mainPaint));
    }
    const dorsal = [], [dz0, dz1, dh] = FN.dorsal;
    for (let i = 0; i <= 8; i++) {
      const z = lerp(dz0, dz1, i / 8), topY = F.top(z), h = 0.02 + dh * (i / 8) ** 1.8, w = 0.05;
      dorsal.push([V3(w, topY - 0.03, z), V3(0.02, topY + h, z), V3(-0.02, topY + h, z), V3(-w, topY - 0.03, z)]);
    }
    add(new THREE.Mesh(loft(dorsal, { u: dorsal.map(() => 0.05) }), whiteDS));
    const rud = hinged(loft(rudRings, { u: finU, capStart: true, capEnd: true }), finMat, V3(0, FN.y0, finAt(FN.y0).zLE + RH * finAt(FN.y0).chord), V3(0, FN.y1, fTop.zLE + RH * fTop.chord));
    add(rud.outer);

    // horizontal tail with elevator
    const HT = spec.htail, tsec = naca(0, 0.4, 0.09), EH = 0.62;
    const tanH = Math.tan(((HT.dihedral || 0) * Math.PI) / 180);
    const elevator = new THREE.Group();
    const hinge0 = V3(0, HT.y, HT.at(0).zLE + EH * HT.at(0).chord);
    for (const side of [-1, 1]) {
      const rs = [], rsE = [], us = [];
      for (let i = 0; i <= 8; i++) {
        const x = 0.1 + ((HT.half - 0.1) * i) / 8, t = HT.at(x), y = HT.y + x * tanH;
        rs.push(placeH(sliceSection(tsec, 0, EH), side * x, y, t.zLE, t.chord));
        rsE.push(placeH(sliceSection(tsec, EH, 1), side * x, y, t.zLE, t.chord));
        us.push(x / HT.half);
      }
      const tr = [], tu = [], tE = HT.at(HT.half), yE = HT.y + HT.half * tanH;
      [[0, 1, 1], [0.08, 0.95, 0.6], [0.12, 0.85, 0.15]].forEach(([dx, cs, ts]) => { tr.push(placeH(tsec, side * (HT.half + dx), yE, tE.zLE + (1 - cs) * 0.2 * tE.chord, tE.chord * cs, 0, ts)); tu.push(1); });
      add(new THREE.Mesh(loft(rs, { u: us }), white));
      add(new THREE.Mesh(loft(tr, { u: tu, capEnd: true }), white));
      const geo = loft(rsE, { u: us, capStart: true, capEnd: true });
      geo.translate(-hinge0.x, -hinge0.y, -hinge0.z);
      const m = new THREE.Mesh(geo, white); m.castShadow = true; elevator.add(m);
    }
    { const outer = new THREE.Group(); outer.position.copy(hinge0); outer.add(elevator); add(outer); }

    // lights on the tail
    const beacon = lamp(0xff2020, 0, spec.htail.onFin ? FN.y1 + 0.16 : FN.y1 + 0.1, fTop.zLE + 0.3, 0.05);
    const tailStrobe = lamp(0xffffff, 0, F.station(F.Z1)[4], spec.strobeTail, 0.04);

    // propeller and spinner, or jet engines
    const prop = new THREE.Group();
    const blades = new THREE.Group();
    if (spec.prop) {
      const P = spec.prop;
      const [sr, sl, sz] = P.spinner, spinPts = [];
      for (let i = 0; i <= 18; i++) { const t = i / 18; spinPts.push(new THREE.Vector2(sr * Math.sin((t * Math.PI) / 2) ** 0.75, -sl * (1 - t))); }
      const spinGeo = new THREE.LatheGeometry(spinPts.reverse(), 32);
      spinGeo.rotateX(-Math.PI / 2);
      const spinner = new THREE.Mesh(spinGeo, P.spinnerColor === "main" ? mainPaint : white);
      spinner.position.set(0, F.station(F.Z0)[4], sz);
      add(spinner);
      prop.position.set(0, F.station(F.Z0)[4], P.z);
      const bsec = naca(0.03, 0.4, 0.12, 10);
      for (let k = 0; k < P.blades; k++) {
        const rs = [];
        for (let i = 0; i <= 12; i++) {
          const tt = i / 12, r = lerp(0.14, P.R, tt);
          const chord = (0.11 + 0.09 * Math.sin(Math.PI * Math.min(1, tt * 1.3))) * (i === 12 ? 0.45 : 1);
          const pitch = ((42 - 28 * tt) * Math.PI) / 180, sweep = P.sweep * tt * tt;
          rs.push(bsec.map(([px, py]) => {
            const cx = (px - 0.3) * chord - sweep, cy = py * chord;
            return V3(cx * Math.cos(pitch), r, -cx * Math.sin(pitch) - cy * Math.cos(pitch) * 0.6);
          }));
        }
        const geo = loft(rs, { u: rs.map(() => 0.5), capEnd: true });
        geo.rotateZ((k * 2 * Math.PI) / P.blades);
        const m = new THREE.Mesh(geo, propMat); m.castShadow = true;
        blades.add(m);
      }
      const disc = new THREE.Mesh(new THREE.CircleGeometry(P.R, 48), new THREE.MeshBasicMaterial({ color: 0x2a2d33, transparent: true, opacity: 0.12, side: THREE.DoubleSide, depthWrite: false }));
      prop.add(blades, disc);
    } else {
      prop.add(blades, new THREE.Group());
    }
    g.add(prop);
    if (spec.engines) {
      const E = spec.engines;
      for (const side of [-1, 1]) {
        const rs = [], us = [], n = 16;
        for (let i = 0; i <= n; i++) {
          const t = i / n, z = lerp(E.z0, E.z1, t);
          // nacelle profile: rounded intake lip, fat middle, tapering exhaust
          const r = E.r * (t < 0.12 ? 0.86 + 0.14 * Math.sin((t / 0.12) * Math.PI / 2) : 1 - 0.32 * ((t - 0.12) / 0.88) ** 1.6);
          const ring = [];
          for (let j = 0; j < 28; j++) { const a = (2 * Math.PI * j) / 28; ring.push(V3(side * E.x + r * Math.cos(a), E.y + r * Math.sin(a), z)); }
          rs.push(ring); us.push(t);
        }
        add(new THREE.Mesh(loft(rs, { u: us }), physical({ color: 0xffffff, map: bandTexture("#f7f8fa", [[0, 0.07, "#b8c0ca"], [0.5, 0.56, L.main]]) })));
        const fan = new THREE.Mesh(new THREE.CircleGeometry(E.r * 0.8, 24), dark); fan.position.set(side * E.x, E.y, E.z0 + 0.12); fan.rotation.y = Math.PI; add(fan);
        const spin = new THREE.Mesh(new THREE.ConeGeometry(E.r * 0.25, 0.3, 16), metal); spin.rotation.x = -Math.PI / 2; spin.position.set(side * E.x, E.y, E.z0 + 0.0); add(spin);
        const cone = new THREE.Mesh(new THREE.ConeGeometry(E.r * 0.4, 0.5, 18), dark); cone.rotation.x = Math.PI / 2; cone.position.set(side * E.x, E.y, E.z1 + 0.15); add(cone);
        // pylon from the nacelle to the fuselage
        const py = [], zm = (E.z0 + E.z1) / 2;
        for (let i = 0; i <= 4; i++) {
          const z = lerp(zm - 0.9, zm + 0.6, i / 4), st = F.station(z), xin = side * st[1] * 0.8, xout = side * (E.x - E.r * 0.8);
          py.push([V3(xin, E.y + 0.08, z), V3(xout, E.y + 0.08, z + 0.05), V3(xout, E.y - 0.06, z + 0.05), V3(xin, E.y - 0.06, z)]);
        }
        add(new THREE.Mesh(loft(py, { u: py.map(() => 0.5) }), whiteDS));
      }
    }

    // exhaust stacks (turboprop)
    if (spec.exhaust) {
      for (const side of [-1, 1]) {
        const ex = [];
        for (let i = 0; i <= 6; i++) {
          const t = i / 6, z = lerp(spec.exhaust.z[0], spec.exhaust.z[1], t), st = F.station(z);
          const r = 0.07 + 0.03 * t, cx = side * (st[1] + 0.02 + 0.08 * t), cy = st[4] + 0.05, ring = [];
          for (let j = 0; j < 14; j++) { const a2 = (2 * Math.PI * j) / 14; ring.push(V3(cx + r * 0.7 * Math.cos(a2), cy + r * Math.sin(a2), z)); }
          ex.push(ring);
        }
        add(new THREE.Mesh(loft(ex, { u: ex.map(() => 0.5) }), metal));
      }
    }
    // antennas
    add(rod(V3(0, F.top(0.6) - 0.02, 0.6), V3(0, F.top(0.6) + 0.22, 0.85), 0.014, 0.006, dark));
    add(rod(V3(0, F.station(0.9)[4] - F.station(0.9)[3] + 0.02, 0.9), V3(0, F.station(0.9)[4] - F.station(0.9)[3] - 0.2, 1.05), 0.01, 0.004, dark));

    // landing gear (wheel bottoms at y = -1.65)
    const G = spec.gear, gear = new THREE.Group();
    const wheel = (x, y, z, r, w = 0.17) => {
      const wh = new THREE.Group();
      const tyre = new THREE.Mesh(new THREE.TorusGeometry(r - w / 2, w / 2, 12, 28), rubber);
      tyre.rotation.y = Math.PI / 2; tyre.scale.z = 1.15;
      const hub = new THREE.Mesh(new THREE.CylinderGeometry(r - w * 0.65, r - w * 0.65, w * 0.9, 18), metal);
      hub.rotation.z = Math.PI / 2;
      wh.add(tyre, hub); wh.position.set(x, y, z);
      return wh;
    };
    const spat = (x, y, z, r) => {
      const rs = [];
      for (let i = 0; i <= 12; i++) {
        const t = i / 12, zz = z + lerp(-0.55, 0.62, t) * r * 1.6;
        const pr = Math.sin(Math.PI * Math.min(1, t * 1.15)) ** 0.7 * (1 - 0.35 * t);
        const hw = 0.13 * pr + 0.005, hh = r * 1.05 * pr + 0.005, ring = [];
        for (let j = 0; j < 16; j++) { const th = (2 * Math.PI * j) / 16; ring.push(V3(x + hw * Math.cos(th), y + 0.04 + hh * Math.sin(th), zz)); }
        rs.push(ring);
      }
      return new THREE.Mesh(loft(rs, { u: rs.map(() => 0.5) }), mainPaint);
    };
    for (const side of [-1, 1]) {
      if (G.type === "fixed") {
        const axle = V3(side * G.mainX, -1.35, G.mainZ);
        gear.add(rod(V3(side * 0.42, -0.58, G.mainZ - 0.05), axle.clone().add(V3(-side * 0.07, 0.08, 0)), 0.05, 0.035, white, 8, 0.4));
        gear.add(wheel(axle.x, axle.y, axle.z, 0.3), spat(axle.x, axle.y, axle.z, 0.3));
      } else {
        const wx = G.mainX, w = wingAt(wx), az = G.mainZ != null ? G.mainZ : w.zLE + 0.75, axle = V3(side * wx, -1.35, az);
        gear.add(rod(V3(side * wx, w.y - 0.05, az - 0.25), V3(side * wx, -1.05, az - 0.2), 0.06, 0.05, metal));
        gear.add(rod(V3(side * wx, -1.05, az - 0.2), axle, 0.05, 0.05, metal));
        gear.add(rod(V3(side * wx, w.y - 0.08, az - 0.55), V3(side * wx, -0.95, az - 0.25), 0.02, 0.02, dark));
        gear.add(wheel(axle.x - side * 0.08, axle.y, axle.z, 0.3));
        const door = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.62, 0.42), white);
        door.position.set(side * (wx + 0.13), -0.75, az - 0.22);
        gear.add(door);
      }
    }
    const nz = G.noseZ;
    gear.add(rod(V3(0, G.noseTop, nz - 0.08), V3(0, -1.05, nz - 0.04), 0.05, 0.05, metal));
    gear.add(rod(V3(0, -1.03, nz - 0.04), V3(0, -1.3, nz), 0.04, 0.04, metal));
    if (G.type === "fixed") {
      gear.add(wheel(0, -1.41, nz, 0.24, 0.13), spat(0, -1.41, nz, 0.24));
    } else {
      gear.add(rod(V3(-0.12, -1.25, nz), V3(0.12, -1.25, nz), 0.03, 0.03, metal));
      gear.add(wheel(0, -1.43, nz, 0.22, 0.13));
    }
    gear.traverse((o) => { if (o.isMesh) o.castShadow = true; });
    g.add(gear);

    const strobe = new THREE.Group();
    [surfaces["strobe-1"], surfaces.strobe1, tailStrobe].forEach((m) => { g.remove(m); strobe.add(m); });
    g.add(strobe);

    g.userData = {
      id, name: spec.name, prop, gear, elevator, rudder: rud.inner,
      aileronL: surfaces.aileronL, aileronR: surfaces.aileronR, flapL: surfaces.flapL, flapR: surfaces.flapR,
      strobe, beacon, hinged: true, hasProp: !!spec.prop, eye: spec.eye, chaseScale: spec.chaseScale || 1,
    };
    return g;
  }

  SF.AIRCRAFT_MODELS = Object.keys(SPECS).map((id) => ({ id, name: SPECS[id].name, blurb: SPECS[id].blurb }));
  SF.buildAircraftModel = buildAircraft;
  SF.buildTrainerModel = () => buildAircraft(SF.aircraftId || "turboprop");
})();
