/* Skyline Flight: the Three.js world — terrain, Skyline Field, Skyline town, trees, clouds,
 * waypoint rings, PAPI lights and the Trainer model. Everything is generated in code.
 */
(function () {
  "use strict";
  const SF = window.SF;
  const C = SF.config, W = SF.world;
  const { clamp, smoothstep, rad } = SF.math;

  /** Small deterministic RNG (mulberry32) so the world is identical on every load. */
  function rng(seed) {
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function canvasTexture(size, draw, repeat = true) {
    const cv = document.createElement("canvas");
    cv.width = cv.height = size;
    draw(cv.getContext("2d"), size);
    const tex = new THREE.CanvasTexture(cv);
    if (repeat) tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.anisotropy = 8;
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  // ---------------------------------------------------------------------------
  // Procedural textures
  // ---------------------------------------------------------------------------
  // Crop colours for the patchwork: wheat, gold, lime, emerald, mint, rust, rose, lavender, and plain meadow (weighted)
  const FIELD_COLOURS = ["#f6e3a1", "#f2cf5e", "#c9e86a", "#86d873", "#9fe8c4", "#f0a35e", "#f2a7b6", "#c7b4f2", "#a8d880", "#a8d880", "#b6e08a"];

  /** Multi-coloured field patchwork with hedgerows and fine speckle; tiles every GROUND_TILE metres. */
  function groundTexture() {
    return canvasTexture(1024, (g, n) => {
      const r = rng(7);
      const cells = 8, cs = n / cells;
      for (let i = 0; i < cells; i++) {
        for (let j = 0; j < cells; j++) {
          const split = cs * (0.25 + 0.5 * r());
          const vertical = r() < 0.5;
          for (let k = 0; k < 2; k++) {
            g.fillStyle = FIELD_COLOURS[Math.floor(r() * FIELD_COLOURS.length)];
            if (vertical) g.fillRect(i * cs + (k ? split : 0), j * cs, k ? cs - split : split, cs);
            else g.fillRect(i * cs, j * cs + (k ? split : 0), cs, k ? cs - split : split);
          }
          // furrows in about half the plots
          if (r() < 0.5) {
            g.strokeStyle = "rgba(0,0,0,0.06)"; g.lineWidth = 2;
            for (let f = 4; f < cs; f += 8) { g.beginPath(); g.moveTo(i * cs + f, j * cs); g.lineTo(i * cs + f, j * cs + cs); g.stroke(); }
          }
        }
      }
      g.strokeStyle = "rgba(40,60,30,0.28)"; g.lineWidth = 2;
      for (let i = 0; i <= cells; i++) {
        g.beginPath(); g.moveTo(i * cs, 0); g.lineTo(i * cs, n); g.stroke();
        g.beginPath(); g.moveTo(0, i * cs); g.lineTo(n, i * cs); g.stroke();
      }
      const img = g.getImageData(0, 0, n, n), d = img.data;
      for (let p = 0; p < d.length; p += 4) {
        const k = 0.86 + 0.14 * r();
        d[p] *= k; d[p + 1] *= k; d[p + 2] *= k;
      }
      g.putImageData(img, 0, 0);
    });
  }

  /** Tiling asphalt (one tile covers the runway width and 45 m of its length): aggregate speckle,
   * patch repairs and a darker rubber-streaked strip down the middle where wheels run. */
  function asphaltTexture() {
    return canvasTexture(512, (g, n) => {
      const r = rng(3);
      g.fillStyle = "#44474c"; g.fillRect(0, 0, n, n);
      // tyre-rubber band along the centre third
      const grd = g.createLinearGradient(0, 0, n, 0);
      grd.addColorStop(0.25, "rgba(20,20,22,0)"); grd.addColorStop(0.4, "rgba(20,20,22,0.28)");
      grd.addColorStop(0.6, "rgba(20,20,22,0.28)"); grd.addColorStop(0.75, "rgba(20,20,22,0)");
      g.fillStyle = grd; g.fillRect(0, 0, n, n);
      for (let i = 0; i < 26; i++) { const v = 52 + 22 * r(); g.fillStyle = `rgba(${v},${v},${v + 3},0.25)`; g.fillRect(r() * n, r() * n, 20 + 60 * r(), 14 + 40 * r()); }
      for (let i = 0; i < 26000; i++) { const v = 40 + 70 * r(); g.fillStyle = `rgba(${v},${v},${v + 3},0.5)`; g.fillRect(r() * n, r() * n, 1 + r() * 1.5, 1 + r() * 1.5); }
      // transverse joint
      g.fillStyle = "rgba(25,25,28,0.5)"; g.fillRect(0, n - 2, n, 2);
    });
  }

  /** Runway designator ("36") painted white on a transparent tile, read from the approach end. */
  function numberTexture(text) {
    return canvasTexture(256, (g, n) => {
      g.clearRect(0, 0, n, n);
      g.fillStyle = "#f2f2f2"; g.font = "bold 200px Arial, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
      g.save(); g.translate(n / 2, n / 2); g.scale(0.8, 1.15); g.fillText(text, 0, 8); g.restore();
    }, false);
  }

  /** Runway paint (edge lines, centreline, threshold keys, aiming point, touchdown zone, numbers) as
   * real geometry so it stays sharp at any distance instead of smearing across a long texture. */
  function runwayMarkings(len, wid) {
    const group = new THREE.Group();
    const paint = new THREE.MeshLambertMaterial({ color: 0xf0f0ec, polygonOffset: true, polygonOffsetFactor: -6, polygonOffsetUnits: -6 });
    const rects = []; // [centre x, distance from threshold (m), width, length]
    rects.push([-wid / 2 + 1.2, len / 2, 0.9, len], [wid / 2 - 1.2, len / 2, 0.9, len]);
    for (let m = 120; m < len - 120; m += 50) rects.push([0, m + 15, 0.9, 30]);
    const keyXs = []; for (let i = 0; i < 6; i++) { const x = 3.4 + i * 3.1; keyXs.push(x, -x); }
    for (const end of [0, len]) {
      const d0 = end === 0 ? 6 : len - 6 - 30;
      keyXs.forEach((x) => rects.push([x, d0 + 15, 1.8, 30]));
    }
    for (const end of [0, len]) {
      const s = end === 0 ? 1 : -1, b = end;
      rects.push([7.5, b + s * 322, 9, 45], [-7.5, b + s * 322, 9, 45]); // aiming point
      for (const [d, bars] of [[150, 3], [450, 2], [600, 2], [750, 1]]) {
        for (let k = 0; k < bars; k++) { const x = 7.5 + k * 2.6; rects.push([x, b + s * (d + 11), 1.6, 22], [-x, b + s * (d + 11), 1.6, 22]); }
      }
    }
    const geo = new THREE.PlaneGeometry(1, 1); geo.rotateX(-Math.PI / 2);
    const inst = new THREE.InstancedMesh(geo, paint, rects.length);
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion();
    rects.forEach(([x, d, w, l], i) => { m4.compose(new THREE.Vector3(x, 0.36, -d), q, new THREE.Vector3(w, 1, l)); inst.setMatrixAt(i, m4); });
    inst.receiveShadow = true;
    group.add(inst);
    for (const [txt, d, rot] of [["36", 56, 0], ["18", len - 56, Math.PI]]) {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(11, 16), new THREE.MeshLambertMaterial({ map: numberTexture(txt), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -6, polygonOffsetUnits: -6 }));
      m.rotation.set(-Math.PI / 2, 0, rot);
      m.position.set(0, 0.37, -d);
      m.receiveShadow = true;
      group.add(m);
    }
    return group;
  }

  function windowTexture() {
    return canvasTexture(64, (g, n) => {
      g.fillStyle = "#e1e1e1"; g.fillRect(0, 0, n, n);
      const grd = g.createLinearGradient(0, n * 0.22, 0, n * 0.82);
      grd.addColorStop(0, "#5f7894"); grd.addColorStop(1, "#8aa2bb");
      g.fillStyle = grd; g.fillRect(n * 0.14, n * 0.22, n * 0.72, n * 0.6);
      g.fillStyle = "#a0a0a0"; g.fillRect(n * 0.14, n * 0.2, n * 0.72, 2);
    });
  }

  // ---------------------------------------------------------------------------
  // World builders
  // ---------------------------------------------------------------------------
  function buildTerrain(scene) {
    const E = W.extent, N = 240;
    const geo = new THREE.PlaneGeometry(2 * E, 2 * E, N, N);
    geo.rotateX(-Math.PI / 2);
    const pos = geo.attributes.position;
    const cols = new Float32Array(pos.count * 3);
    const uv = geo.attributes.uv;
    const tile = 1600;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i), z = pos.getZ(i);
      const y = W.terrainHeight(x, z);
      pos.setY(i, y);
      uv.setXY(i, x / tile, z / tile);
      // colours: grass/fields low, forest higher, rock on steep, snow on peaks, water in the lake
      const patch = W.hashNoise(x, z, 520, 5), patch2 = W.hashNoise(x, z, 230, 8), fine = W.hashNoise(x, z, 90, 13);
      // Lowland is a light, warm base so the coloured field patchwork in the ground texture shows through
      // (golds, limes, rusts, lavenders); higher ground shades towards meadow green.
      let r = 0.30 + 0.06 * patch, g = 0.50 + 0.07 * patch2, b = 0.20 + 0.03 * patch;
      const fieldMix = clamp(1.2 - y / 160, 0, 1) * clamp(0.75 + 0.5 * patch2, 0, 1);
      r = r * (1 - fieldMix) + (0.50 + 0.06 * patch) * fieldMix;
      g = g * (1 - fieldMix) + (0.55 + 0.05 * patch2) * fieldMix;
      b = b * (1 - fieldMix) + (0.40 + 0.04 * fine) * fieldMix;
      const eps = 30;
      const gx = (W.terrainHeight(x + eps, z) - y) / eps, gz = (W.terrainHeight(x, z + eps) - y) / eps;
      const slope = 1 - 1 / Math.sqrt(1 + gx * gx + gz * gz); // 0 flat .. ~1 cliff, as in the Python renderer
      const forest = clamp((y - 110) / 120, 0, 1) * clamp(1.4 - slope * 4, 0, 1);
      r = r * (1 - forest) + 0.17 * forest; g = g * (1 - forest) + 0.33 * forest; b = b * (1 - forest) + 0.17 * forest;
      const rock = clamp((slope - 0.12) * 5, 0, 1) * clamp(y / 120, 0, 1);
      r = r * (1 - rock) + 0.47 * rock; g = g * (1 - rock) + 0.44 * rock; b = b * (1 - rock) + 0.40 * rock;
      const snow = clamp((y - 900 - 120 * fine) / 160, 0, 1) * clamp(1.2 - slope * 2, 0, 1);
      r = r * (1 - snow) + 0.93 * snow; g = g * (1 - snow) + 0.94 * snow; b = b * (1 - snow) + 0.96 * snow;
      const water = W.lakeMask(x, z);
      r = r * (1 - water) + 0.05 * water; g = g * (1 - water) + 0.42 * water; b = b * (1 - water) + 0.62 * water; // turquoise lake
      // the detail texture averages ~0.8, so brighten to keep the overall tone
      cols[i * 3] = Math.min(1, r * 1.25); cols[i * 3 + 1] = Math.min(1, g * 1.25); cols[i * 3 + 2] = Math.min(1, b * 1.25);
    }
    geo.setAttribute("color", new THREE.BufferAttribute(cols, 3));
    geo.computeVertexNormals();
    const mat = new THREE.MeshLambertMaterial({ vertexColors: true, map: groundTexture() });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.receiveShadow = true;
    scene.add(mesh);
  }

  function flatQuad(w, d, color, opts = {}) {
    const geo = new THREE.PlaneGeometry(w, d);
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshLambertMaterial({ color, polygonOffset: true, polygonOffsetFactor: -2 - (opts.layer || 0), polygonOffsetUnits: -2 - (opts.layer || 0), ...(opts.map ? { map: opts.map } : {}) });
    const m = new THREE.Mesh(geo, mat);
    m.receiveShadow = true;
    return m;
  }

  function box(w, h, d, color, x, y, z, parent) {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshLambertMaterial({ color }));
    m.position.set(x, y, z);
    m.castShadow = m.receiveShadow = true;
    parent.add(m);
    return m;
  }

  function buildAirport(scene) {
    const ap = W.airport, g = new THREE.Group();
    g.position.set(ap.x, 0.05, ap.z);
    const asphalt = asphaltTexture();
    asphalt.repeat.set(1, C.RUNWAY_LENGTH / 45);
    const rw = flatQuad(C.RUNWAY_WIDTH, C.RUNWAY_LENGTH, 0xffffff, { map: asphalt, layer: 1 });
    rw.position.set(0, 0.3, -C.RUNWAY_LENGTH / 2);
    g.add(rw);
    g.add(runwayMarkings(C.RUNWAY_LENGTH, C.RUNWAY_WIDTH));
    // shoulders, parallel taxiway, connectors, apron
    const sh = flatQuad(C.RUNWAY_WIDTH + 16, C.RUNWAY_LENGTH + 120, 0x6b6e63);
    sh.position.set(0, 0.06, -C.RUNWAY_LENGTH / 2);
    g.add(sh);
    const tw = flatQuad(22, C.RUNWAY_LENGTH - 200, 0x50535a, { layer: 1 });
    tw.position.set(150, 0.18, -C.RUNWAY_LENGTH / 2);
    g.add(tw);
    for (const z of [-120, -900, -1500, -2100, -2880]) {
      const c = flatQuad(130, 20, 0x50535a, { layer: 1 });
      c.position.set(85, 0.18, z);
      g.add(c);
    }
    const apron = flatQuad(260, 420, 0x5d6066, { layer: 1 });
    apron.position.set(290, 0.18, -900);
    g.add(apron);
    // terminal, tower, hangars
    box(70, 14, 260, 0xb9c2cc, 395, 7, -900, g);
    box(72, 1.5, 262, 0x7c8590, 395, 14.7, -900, g);
    const glass = box(1, 7, 240, 0x40607e, 359.5, 7.5, -900, g);
    glass.material = new THREE.MeshLambertMaterial({ color: 0x3b5b7a, emissive: 0x0a1520 });
    const [tx, ty, tz] = C.TOWER_POS;
    box(8, ty, 8, 0xcfd3d6, tx + 300, ty / 2, tz - 260, g);
    const cab = box(13, 6, 13, 0x2e4b66, tx + 300, ty + 3, tz - 260, g);
    cab.material = new THREE.MeshLambertMaterial({ color: 0x2e4b66, emissive: 0x0b1a28 });
    box(15, 1, 15, 0x9aa0a6, tx + 300, ty + 6.5, tz - 260, g);
    for (let i = 0; i < 3; i++) {
      const hx = 330, hz = -1300 - i * 75;
      const hg = new THREE.Mesh(new THREE.CylinderGeometry(22, 22, 60, 20, 1, false, 0, Math.PI), new THREE.MeshLambertMaterial({ color: 0x8d969e }));
      hg.rotation.z = Math.PI / 2; hg.rotation.y = Math.PI / 2;
      hg.position.set(hx, 0, hz);
      hg.castShadow = true;
      g.add(hg);
    }
    // windsock
    box(0.3, 8, 0.3, 0xdddddd, -50, 4, -60, g);
    const sock = new THREE.Mesh(new THREE.ConeGeometry(0.9, 5, 10, 1, true), new THREE.MeshLambertMaterial({ color: 0xff6a00, side: THREE.DoubleSide }));
    sock.rotation.z = Math.PI / 2; sock.position.set(-52.5, 7.6, -60);
    g.add(sock);
    // runway edge lights
    const lightGeo = new THREE.SphereGeometry(0.35, 6, 4);
    const lightMat = new THREE.MeshBasicMaterial({ color: 0xfff2c0 });
    const n = Math.floor(C.RUNWAY_LENGTH / 60) * 2;
    const lights = new THREE.InstancedMesh(lightGeo, lightMat, n);
    const m4 = new THREE.Matrix4();
    let k = 0;
    for (let z = 0; z < C.RUNWAY_LENGTH - 1 && k < n; z += 60) {
      for (const x of [-C.RUNWAY_WIDTH / 2 - 1.5, C.RUNWAY_WIDTH / 2 + 1.5]) { m4.makeTranslation(x, 0.4, -z); lights.setMatrixAt(k++, m4); }
    }
    g.add(lights);
    scene.add(g);

    // PAPI: four lights left of the runway, each white above its angle and red below
    const papi = [];
    const papiMat = () => new THREE.MeshBasicMaterial({ color: 0xffffff });
    C.PAPI_LIGHT_ANGLES_DEG.forEach((a, i) => {
      const m = new THREE.Mesh(new THREE.BoxGeometry(1.6, 1.0, 0.6), papiMat());
      m.position.set(ap.x + C.PAPI_X - i * 9, 0.8, ap.z + C.PAPI_Z);
      scene.add(m);
      const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), color: 0xffffff, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
      halo.scale.set(9, 9, 1);
      halo.position.copy(m.position);
      scene.add(halo);
      papi.push({ mesh: m, halo, angle: C.PAPI_LIGHT_ANGLES_DEG[3 - i] });
    });
    return papi;
  }

  let _glow = null;
  function glowTexture() {
    if (_glow) return _glow;
    _glow = canvasTexture(64, (g, n) => {
      const grd = g.createRadialGradient(n / 2, n / 2, 0, n / 2, n / 2, n / 2);
      grd.addColorStop(0, "rgba(255,255,255,1)"); grd.addColorStop(0.25, "rgba(255,255,255,0.5)"); grd.addColorStop(1, "rgba(255,255,255,0)");
      g.fillStyle = grd; g.fillRect(0, 0, n, n);
    }, false);
    return _glow;
  }

  /** A road ribbon that follows the terrain through a list of [x, z] points. */
  function roadStrip(points, width, mat) {
    const verts = [], idx = [];
    for (let k = 0; k < points.length - 1; k++) {
      const [x0, z0] = points[k], [x1, z1] = points[k + 1];
      const len = Math.hypot(x1 - x0, z1 - z0), n = Math.max(1, Math.ceil(len / 20));
      const nx = -(z1 - z0) / len * width / 2, nz = (x1 - x0) / len * width / 2;
      for (let i = 0; i <= n; i++) {
        const x = x0 + (x1 - x0) * i / n, z = z0 + (z1 - z0) * i / n;
        const base = verts.length / 3;
        verts.push(x - nx, W.terrainHeight(x - nx, z - nz) + 0.35, z - nz, x + nx, W.terrainHeight(x + nx, z + nz) + 0.35, z + nz);
        if (i > 0) idx.push(base - 2, base - 1, base, base - 1, base + 1, base);
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(verts, 3));
    geo.setIndex(idx);
    geo.computeVertexNormals();
    const m = new THREE.Mesh(geo, mat);
    m.material.side = THREE.DoubleSide;
    m.receiveShadow = true;
    return m;
  }

  function buildTown(scene) {
    const c = W.city, r = rng(c.seed);
    const block = 90, street = 12, pitch = block + street, n = Math.floor(c.radius / pitch);
    const roadMat = new THREE.MeshLambertMaterial({ color: 0x45484e, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
    const roads = new THREE.Group();
    for (let i = -n; i <= n; i++) {
      const off = i * pitch;
      const half = Math.sqrt(Math.max(0, (c.radius + street) ** 2 - off * off));
      if (half < pitch) continue;
      for (const vertical of [true, false]) {
        const geo = new THREE.PlaneGeometry(vertical ? street : 2 * half, vertical ? 2 * half : street);
        geo.rotateX(-Math.PI / 2);
        const m = new THREE.Mesh(geo, roadMat);
        m.position.set(vertical ? c.x + off : c.x, 0.25 + (vertical ? 0.05 : 0), vertical ? c.z : c.z + off);
        m.receiveShadow = true;
        roads.add(m);
      }
    }
    // road from town to the airport terminal
    const ap = W.airport, tx = ap.x + 520;
    roads.add(roadStrip([[c.x, c.z], [tx, c.z], [tx, ap.z - 900]], street, roadMat));
    scene.add(roads);

    // buildings
    const palette = [0xf7d488, 0xf2a65a, 0x7fd1c7, 0xe6a4c4, 0xa8c5f0, 0xf5efe0, 0xc7e39f, 0xf3b8a0].map((v) => new THREE.Color(v));
    const roofCols = [0xc8553d, 0x2f6690, 0xd98c2b, 0x6a4c93].map((v) => new THREE.Color(v));
    const flat = [], pitched = [];
    for (let i = -n; i < n; i++) {
      for (let j = -n; j < n; j++) {
        const bx0 = c.x + i * pitch + street / 2, bz0 = c.z + j * pitch + street / 2;
        const cx = bx0 + block / 2, cz = bz0 + block / 2;
        const rr = Math.hypot(cx - c.x, cz - c.z);
        if (rr > c.radius - block * 0.3 || r() > 0.72) continue;
        const central = Math.max(0, 1 - rr / c.radius);
        const sub = r() < 0.75 ? 2 : 1, cell = block / sub;
        for (let a = 0; a < sub; a++) for (let b = 0; b < sub; b++) {
          if (sub > 1 && r() < 0.15) continue;
          const w = cell * (0.62 + 0.28 * r()), d = cell * (0.62 + 0.28 * r());
          const h = 5 + 17 * central * (0.35 + 0.65 * r());
          const item = { x: bx0 + cell * (a + 0.5), z: bz0 + cell * (b + 0.5), w, d, h, col: palette[Math.floor(r() * palette.length)], roof: roofCols[Math.floor(r() * roofCols.length)] };
          (h < 14 && r() < 0.7 ? pitched : flat).push(item);
        }
      }
    }
    const all = flat.concat(pitched);
    const wallMat = new THREE.MeshLambertMaterial({ map: windowTexture() });
    // windows: scale UVs per instance via a shader tweak would be complex; instead one bay per 4 m using geometry UV scaling in onBeforeCompile
    wallMat.onBeforeCompile = (sh) => {
      sh.vertexShader = sh.vertexShader
        .replace("#include <common>", "#include <common>\nattribute vec3 instanceScaleUV;")
        .replace("#include <uv_vertex>", "#include <uv_vertex>\n#ifdef USE_MAP\nvec3 sUV = instanceScaleUV;\nvec3 an = abs(normal);\nvMapUv = an.y > 0.5 ? vec2(0.0) : vMapUv * vec2(an.x > 0.5 ? sUV.z : sUV.x, sUV.y);\n#endif");
    };
    const geo = new THREE.BoxGeometry(1, 1, 1);
    const walls = new THREE.InstancedMesh(geo, wallMat, all.length);
    const scaleUV = new Float32Array(all.length * 3);
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion();
    all.forEach((b, i) => {
      const ground = W.terrainHeight(b.x, b.z);
      m4.compose(new THREE.Vector3(b.x, ground + b.h / 2, b.z), q, new THREE.Vector3(b.w, b.h, b.d));
      walls.setMatrixAt(i, m4);
      walls.setColorAt(i, b.col);
      scaleUV[i * 3] = Math.max(1, Math.round(b.w / 4)); scaleUV[i * 3 + 1] = Math.max(1, Math.round(b.h / 3.4)); scaleUV[i * 3 + 2] = Math.max(1, Math.round(b.d / 4));
    });
    geo.setAttribute("instanceScaleUV", new THREE.InstancedBufferAttribute(scaleUV, 3));
    walls.castShadow = walls.receiveShadow = true;
    scene.add(walls);
    // pitched roofs on low houses
    const roofGeo = new THREE.ConeGeometry(0.72, 1, 4, 1);
    roofGeo.rotateY(Math.PI / 4);
    const roofs = new THREE.InstancedMesh(roofGeo, new THREE.MeshLambertMaterial(), pitched.length);
    pitched.forEach((b, i) => {
      const ground = W.terrainHeight(b.x, b.z), rh = Math.min(b.w, b.d) * 0.35;
      m4.compose(new THREE.Vector3(b.x, ground + b.h + rh / 2, b.z), q, new THREE.Vector3(b.w, rh, b.d));
      roofs.setMatrixAt(i, m4);
      roofs.setColorAt(i, b.roof);
    });
    roofs.castShadow = true;
    scene.add(roofs);
    return { count: all.length };
  }

  const TREE_COLOURS = [[0.10, 0.32, 0.12], [0.16, 0.40, 0.12], [0.08, 0.27, 0.16], [0.22, 0.45, 0.10], [0.13, 0.36, 0.20], [0.55, 0.42, 0.05], [0.62, 0.25, 0.04], [0.50, 0.10, 0.06]];
  function buildTrees(scene) {
    const r = rng(19), E = W.extent * 0.75;
    const spots = [];
    for (let i = 0; i < 26000 && spots.length < 9000; i++) {
      const x = (r() * 2 - 1) * E, z = (r() * 2 - 1) * E;
      // clumps: woods where the noise is high
      if (W.hashNoise(x, z, 700, 31) < 0.15) continue;
      if (Math.abs(x) < 520 && z < 520 && z > -3650) continue; // keep the airport clear
      if (Math.hypot(x - W.city.x, z - W.city.z) < W.city.radius + 60) continue;
      if (W.lakeMask(x, z) > 0.05) continue;
      const y = W.terrainHeight(x, z);
      if (y > 850) continue;
      spots.push([x, y, z, 7 + 9 * r()]);
    }
    const crownGeo = new THREE.ConeGeometry(2.6, 1, 7);
    const trunkGeo = new THREE.CylinderGeometry(0.35, 0.45, 1, 5);
    const crowns = new THREE.InstancedMesh(crownGeo, new THREE.MeshLambertMaterial(), spots.length);
    const trunks = new THREE.InstancedMesh(trunkGeo, new THREE.MeshLambertMaterial({ color: 0x5a4030 }), spots.length);
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), col = new THREE.Color();
    spots.forEach(([x, y, z, h], i) => {
      const s = h / 11;
      m4.compose(new THREE.Vector3(x, y + h * 0.25 + h * 0.375, z), q, new THREE.Vector3(s * 1.6, h * 0.75, s * 1.6));
      crowns.setMatrixAt(i, m4);
      // mostly greens with autumn golds, oranges and reds mixed in
      const tc = TREE_COLOURS[Math.floor(r() * TREE_COLOURS.length)], tv = 0.85 + 0.3 * r();
      col.setRGB(tc[0] * tv, tc[1] * tv, tc[2] * tv);
      crowns.setColorAt(i, col);
      m4.compose(new THREE.Vector3(x, y + h * 0.125, z), q, new THREE.Vector3(s, h * 0.25, s));
      trunks.setMatrixAt(i, m4);
    });
    crowns.castShadow = true;
    scene.add(crowns, trunks);
  }

  function buildClouds(scene) {
    const r = rng(29), group = new THREE.Group();
    const tex = canvasTexture(128, (g, n) => {
      for (let i = 0; i < 14; i++) {
        const x = n * (0.25 + 0.5 * Math.random()), y = n * (0.4 + 0.25 * Math.random()), rad0 = n * (0.12 + 0.12 * Math.random());
        const grd = g.createRadialGradient(x, y, 0, x, y, rad0);
        grd.addColorStop(0, "rgba(255,255,255,0.9)"); grd.addColorStop(1, "rgba(255,255,255,0)");
        g.fillStyle = grd; g.fillRect(0, 0, n, n);
      }
    }, false);
    for (let i = 0; i < 70; i++) {
      const cx = (r() * 2 - 1) * 20000, cz = (r() * 2 - 1) * 20000, cy = 1100 + 900 * r();
      const puffs = 3 + Math.floor(r() * 4);
      for (let p = 0; p < puffs; p++) {
        const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, opacity: 0.92, fog: true }));
        const sz = 500 + 600 * r();
        sp.scale.set(sz * 1.6, sz, 1);
        sp.position.set(cx + (r() - 0.5) * 900, cy + (r() - 0.5) * 120, cz + (r() - 0.5) * 900);
        group.add(sp);
      }
    }
    scene.add(group);
  }

  function buildRings(scene) {
    const rings = C.WAYPOINT_RINGS.map(([x, y, z, h, rr]) => {
      const m = new THREE.Mesh(new THREE.TorusGeometry(rr, 1.6, 10, 48), new THREE.MeshBasicMaterial({ color: 0xff5fd2, transparent: true, opacity: 0.85 }));
      m.position.set(x, y, z);
      m.rotation.y = -rad(h);
      scene.add(m);
      return m;
    });
    return rings;
  }

  // ---------------------------------------------------------------------------
  // The Trainer: high-wing single prop, built from primitives (length ~8 m, span ~11 m)
  // ---------------------------------------------------------------------------
  function buildTrainer() {
    const g = new THREE.Group();
    const white = new THREE.MeshLambertMaterial({ color: 0xf2f4f6 });
    const red = new THREE.MeshLambertMaterial({ color: 0xff7417 }); // orange livery
    const blue = new THREE.MeshLambertMaterial({ color: 0x12b5b0 }); // teal stripe
    const dark = new THREE.MeshLambertMaterial({ color: 0x22262c });
    const glass = new THREE.MeshLambertMaterial({ color: 0x2c5f8a, emissive: 0x0d2438 });
    const add = (geo, mat, x, y, z, rx = 0, ry = 0, rz = 0) => {
      const m = new THREE.Mesh(geo, mat);
      m.position.set(x, y, z); m.rotation.set(rx, ry, rz);
      m.castShadow = true;
      g.add(m);
      return m;
    };
    const metal = new THREE.MeshLambertMaterial({ color: 0x9aa1a8 });

    // Fuselage: a lathe profile (radius along the length) squashed into a taller-than-wide section.
    // Lathe runs along +Y; it is turned so +Y points to the tail (+Z). Stations from the spinner back.
    const prof = [[0, -4.25], [0.42, -4.05], [0.58, -3.6], [0.66, -2.8], [0.7, -1.6], [0.68, -0.6], [0.6, 0.4], [0.46, 1.6], [0.3, 2.9], [0.18, 3.9], [0.05, 4.25]];
    const lathe = new THREE.LatheGeometry(prof.map(([r, z]) => new THREE.Vector2(r, z)), 24);
    lathe.rotateX(Math.PI / 2);
    lathe.scale(0.92, 1.12, 1);
    add(lathe, white, 0, 0, 0);
    // painted stripe and red nose cowl
    const stripe = new THREE.LatheGeometry(prof.slice(2, 9).map(([r, z]) => new THREE.Vector2(r + 0.012, z)), 24, Math.PI * 0.42, Math.PI * 0.16);
    stripe.rotateX(Math.PI / 2); stripe.scale(0.92, 1.12, 1);
    add(stripe, blue, 0, 0, 0);
    const stripeL = new THREE.LatheGeometry(prof.slice(2, 9).map(([r, z]) => new THREE.Vector2(r + 0.012, z)), 24, Math.PI * 1.42, Math.PI * 0.16);
    stripeL.rotateX(Math.PI / 2); stripeL.scale(0.92, 1.12, 1);
    add(stripeL, blue, 0, 0, 0);
    const cowl = new THREE.LatheGeometry(prof.slice(0, 4).map(([r, z]) => new THREE.Vector2(r + 0.01, z)), 24);
    cowl.rotateX(Math.PI / 2); cowl.scale(0.92, 1.12, 1);
    add(cowl, red, 0, 0, 0);
    const spinner = new THREE.ConeGeometry(0.2, 0.42, 16); spinner.rotateX(-Math.PI / 2);
    add(spinner, red, 0, 0, -4.42);
    // cabin glazing: windscreen and side windows as a smooth canopy
    const canopy = new THREE.SphereGeometry(0.62, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2);
    canopy.scale(1.15, 0.9, 2.1);
    add(canopy, glass, 0, 0.3, -1.15);

    // High wing: airfoil section extruded along the span, with red tips and visible struts
    const af = new THREE.Shape();
    const chord = 1.55, tmax = 0.19;
    af.moveTo(0, 0);
    for (let i = 1; i <= 20; i++) { const x = i / 20; af.lineTo(x * chord, 5 * tmax * (0.2969 * Math.sqrt(x) - 0.126 * x - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1015 * x ** 4) * chord * 0.6); }
    for (let i = 19; i >= 0; i--) { const x = i / 20; af.lineTo(x * chord, -1.2 * tmax * (0.2969 * Math.sqrt(x) - 0.126 * x - 0.3516 * x * x + 0.2843 * x ** 3 - 0.1015 * x ** 4) * chord * 0.6); }
    const wingPanel = (span, mat, x0) => {
      const geo = new THREE.ExtrudeGeometry(af, { depth: span, bevelEnabled: false, steps: 1 });
      geo.rotateY(-Math.PI / 2); // chord along +Z (aft), span along X
      return add(geo, mat, x0, 0.98, -1.75);
    };
    wingPanel(4.6, white, 4.6); wingPanel(4.6, white, 0.0); // two inner panels meet at the centreline
    wingPanel(0.9, red, 5.5); wingPanel(0.9, red, -4.6);
    for (const sx of [1, -1]) {
      const strut = new THREE.CylinderGeometry(0.045, 0.045, 2.75, 6);
      const m = add(strut, metal, sx * 1.75, 0.27, -1.0);
      m.rotation.z = -sx * 1.04;
    }

    // Tail: swept fin and tapered tailplane as extruded outlines, with hinged control surfaces
    const fin = new THREE.Shape([new THREE.Vector2(0, 0), new THREE.Vector2(1.2, 0), new THREE.Vector2(1.2, 1.4), new THREE.Vector2(0.6, 1.4)].map((v) => v));
    const finGeo = new THREE.ExtrudeGeometry(fin, { depth: 0.08, bevelEnabled: false });
    finGeo.rotateY(-Math.PI / 2); finGeo.translate(0.04, 0, 0);
    const vfin = add(finGeo, white, 0, 0.2, 2.75);
    const hs = new THREE.Shape([new THREE.Vector2(-1.9, 0.75), new THREE.Vector2(-1.9, 0.25), new THREE.Vector2(-0.2, -0.1), new THREE.Vector2(0.2, -0.1), new THREE.Vector2(1.9, 0.25), new THREE.Vector2(1.9, 0.75)]);
    const hsGeo = new THREE.ExtrudeGeometry(hs, { depth: 0.07, bevelEnabled: false });
    hsGeo.rotateX(Math.PI / 2);
    const hstab = add(hsGeo, white, 0, 0.16, 2.95);
    const hinged = (geo, mat, x, y, z) => { const pivot = new THREE.Group(); pivot.position.set(x, y, z); const m = new THREE.Mesh(geo, mat); m.castShadow = true; pivot.add(m); g.add(pivot); return { pivot, m }; };
    const elevGeo = new THREE.BoxGeometry(3.7, 0.05, 0.42); elevGeo.translate(0, 0, 0.21);
    const elevator = hinged(elevGeo, red, 0, 0.13, 3.72).pivot;
    const rudGeo = new THREE.BoxGeometry(0.06, 1.4, 0.42); rudGeo.translate(0, 0.7, 0.21);
    const rudder = hinged(rudGeo, red, 0, 0.2, 3.95).pivot;
    const ailGeo = new THREE.BoxGeometry(2.3, 0.05, 0.36); ailGeo.translate(0, 0, 0.18);
    const aileronL = hinged(ailGeo, white, -3.5, 0.98, -0.57).pivot;
    const aileronR = hinged(ailGeo, white, 3.5, 0.98, -0.57).pivot;

    // Gear: spring-steel main legs with wheel fairings, and a nose leg (scaled with gearPos)
    const gear = new THREE.Group();
    const wheel = new THREE.CylinderGeometry(0.3, 0.3, 0.18, 16); wheel.rotateZ(Math.PI / 2);
    const fairing = new THREE.SphereGeometry(0.3, 14, 10); fairing.scale(0.55, 0.8, 1.6);
    for (const sx of [1, -1]) {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.07, 1.0, 0.16), metal);
      leg.position.set(sx * 0.8, -0.97, -0.55); leg.rotation.z = sx * 0.97;
      const w = new THREE.Mesh(wheel, dark); w.position.set(sx * 1.2, -1.33, -0.55);
      const f = new THREE.Mesh(fairing, white); f.position.set(sx * 1.2, -1.27, -0.55);
      gear.add(leg, w, f);
    }
    const nleg = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.75, 8), metal); nleg.position.set(0, -1.0, -3.35);
    const nw = new THREE.Mesh(wheel, dark); nw.position.set(0, -1.36, -3.35); nw.scale.set(0.9, 0.85, 0.85);
    gear.add(nleg, nw);
    gear.traverse((o) => { o.castShadow = true; });
    g.add(gear);

    // Propeller: two tapered blades plus a faint disc that shows when it spins fast
    const prop = new THREE.Group();
    prop.position.set(0, 0, -4.3);
    const bladeShape = new THREE.Shape([new THREE.Vector2(-0.07, 0), new THREE.Vector2(0.07, 0), new THREE.Vector2(0.1, 0.35), new THREE.Vector2(0.05, 0.95), new THREE.Vector2(-0.03, 0.95), new THREE.Vector2(-0.09, 0.35)]);
    const bladeGeo = new THREE.ExtrudeGeometry(bladeShape, { depth: 0.03, bevelEnabled: false });
    const b1 = new THREE.Mesh(bladeGeo, dark), b2 = new THREE.Mesh(bladeGeo, dark);
    b2.rotation.z = Math.PI;
    const blades = new THREE.Group(); blades.add(b1, b2);
    prop.add(blades);
    const disc = new THREE.Mesh(new THREE.RingGeometry(0.2, 0.95, 32), new THREE.MeshBasicMaterial({ color: 0x1a1a1a, transparent: true, opacity: 0.14, side: THREE.DoubleSide, depthWrite: false }));
    prop.add(disc);
    g.add(prop);
    // model origin sits at the CG; sim position is at gear height above ground
    g.userData = { prop, gear, elevator, rudder, aileronL, aileronR, hstab, vfin };
    return g;
  }

  // ---------------------------------------------------------------------------
  // Scene setup and per-frame update
  // ---------------------------------------------------------------------------
  class World3D {
    constructor(canvas) {
      this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true, logarithmicDepthBuffer: true });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;

      const scene = (this.scene = new THREE.Scene());
      const sky = new THREE.Color(0x8fc3f5);
      scene.background = sky;
      scene.fog = new THREE.Fog(0xf4cdb4, 5000, 30000); // warm peach haze: distant ridges turn rose and violet

      this.camera = new THREE.PerspectiveCamera(62, 16 / 9, 0.5, 60000);
      scene.add(new THREE.HemisphereLight(0xbfe0ff, 0x8a6a4a, 1.0));
      const sun = (this.sun = new THREE.DirectionalLight(0xffe0b0, 2.2));
      sun.position.set(450, 650, -600);
      sun.castShadow = true;
      sun.shadow.mapSize.set(2048, 2048);
      const sc = sun.shadow.camera;
      sc.left = sc.bottom = -60; sc.right = sc.top = 60; sc.near = 1; sc.far = 2500;
      sun.shadow.bias = -0.0006;
      scene.add(sun, sun.target);
      this.buildSky();

      buildTerrain(scene);
      this.papi = buildAirport(scene);
      buildTown(scene);
      buildTrees(scene);
      buildClouds(scene);
      this.rings = buildRings(scene);
      this.plane = buildTrainer();
      scene.add(this.plane);

      this.cameraMode = 0; // 0 chase, 1 cockpit, 2 orbit
      this.orbit = { yaw: 140, pitch: 12, dist: 28 };
      this.camPos = null; this.camLook = null;
      this.propAngle = 0;
    }

    buildSky() {
      // gradient dome that follows the camera
      const geo = new THREE.SphereGeometry(25000, 32, 16);
      const cols = [], pos = geo.attributes.position;
      const c0 = new THREE.Color(0xffc8a2), c1 = new THREE.Color(0x2a5fd6), tmp = new THREE.Color();
      for (let i = 0; i < pos.count; i++) {
        const t = clamp(pos.getY(i) / 25000, 0, 1);
        tmp.copy(c0).lerp(c1, Math.pow(t, 0.55));
        cols.push(tmp.r, tmp.g, tmp.b);
      }
      geo.setAttribute("color", new THREE.Float32BufferAttribute(cols, 3));
      this.sky = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.BackSide, fog: false, depthWrite: false }));
      this.sky.renderOrder = -1;
      this.scene.add(this.sky);
      const sunDisc = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), color: 0xfff1c8, fog: false, depthWrite: false, blending: THREE.AdditiveBlending }));
      sunDisc.scale.set(3000, 3000, 1);
      this.sunDisc = sunDisc;
      this.scene.add(sunDisc);
    }

    resize(w, h) {
      this.renderer.setSize(w, h, false);
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
    }

    resetCamera() { this.camPos = null; this.camOff = null; }

    /** state: render (interpolated) aircraft state; dt: frame time; nextRing: index of the ring to fly next */
    update(state, dt, nextRing, passed) {
      const p = state.pos, q = state.quat;
      const plane = this.plane, ud = plane.userData;
      plane.position.set(p[0], p[1], p[2]);
      plane.quaternion.set(q[1], q[2], q[3], q[0]);
      ud.gear.scale.y = Math.max(0.05, state.gearPos);
      ud.gear.visible = state.gearPos > 0.05;
      ud.elevator.rotation.x = -state.elevator * 0.4;
      ud.rudder.rotation.y = -state.rudder * 0.4;
      ud.aileronL.rotation.x = state.aileron * 0.35;
      ud.aileronR.rotation.x = -state.aileron * 0.35;
      this.propAngle += dt * (8 + 60 * state.throttle);
      ud.prop.rotation.z = this.propAngle;
      ud.prop.children[0].visible = state.throttle < 0.15;
      plane.visible = this.cameraMode !== 1;

      // rings: next one orange, passed ones dim
      this.rings.forEach((m, i) => {
        const done = passed.has(i);
        m.material.color.setHex(i === nextRing ? 0xff9a1a : done ? 0x6dff9a : 0xff5fd2);
        m.material.opacity = done ? 0.35 : 0.85;
      });

      // PAPI colours from the eye's angle above the light
      this.updateCamera(state, dt);
      const eye = this.camera.position;
      this.papi.forEach((l) => {
        const d = Math.hypot(eye.x - l.mesh.position.x, eye.z - l.mesh.position.z);
        const ang = (Math.atan2(eye.y - l.mesh.position.y, Math.max(1, d)) * 180) / Math.PI;
        const col = ang > l.angle ? 0xffffff : 0xff2a2a;
        l.mesh.material.color.setHex(col);
        l.halo.material.color.setHex(col);
        l.halo.scale.setScalar(clamp(d / 60, 6, 60));
      });

      // sky dome, sun and the shadow camera follow the viewer
      this.sky.position.copy(eye);
      this.sunDisc.position.set(eye.x + 9000, eye.y + 13000, eye.z - 12000);
      this.sun.target.position.set(p[0], p[1], p[2]);
      this.sun.position.set(p[0] + 450, p[1] + 650, p[2] - 600);
      this.renderer.render(this.scene, this.camera);
    }

    updateCamera(state, dt) {
      const ax = SF.quat.quatToAxes(state.quat);
      const fwd = [-ax.back[0], -ax.back[1], -ax.back[2]], up = ax.up;
      const p = state.pos, cam = this.camera;
      if (this.cameraMode === 1) {
        const eye = [0, 1, 2].map((i) => p[i] + up[i] * 0.78 + fwd[i] * 0.45);
        cam.position.set(eye[0], eye[1], eye[2]);
        cam.up.set(up[0], up[1], up[2]);
        cam.lookAt(eye[0] + fwd[0] * 100, eye[1] + fwd[1] * 100, eye[2] + fwd[2] * 100);
        return;
      }
      cam.up.set(0, 1, 0);
      if (this.cameraMode === 2) {
        const o = this.orbit, yr = rad(o.yaw), pr = rad(o.pitch);
        let ex = p[0] + o.dist * Math.cos(pr) * Math.sin(yr), ey = p[1] + o.dist * Math.sin(pr), ez = p[2] + o.dist * Math.cos(pr) * Math.cos(yr);
        ey = Math.max(ey, W.terrainHeight(ex, ez) + 1.5);
        cam.position.set(ex, ey, ez);
        cam.lookAt(p[0], p[1] + 0.5, p[2]);
        return;
      }
      // chase: spring-damped, tracking a blend of nose direction and flight path
      const v = state.vel, speed = Math.hypot(v[0], v[1], v[2]);
      const vd = speed > 6 ? [v[0] / speed, v[1] / speed, v[2] / speed] : fwd;
      const blend = Math.min(0.55, Math.max(0, (speed - 6) / 50) * 0.55);
      let tr = [fwd[0] * (1 - blend) + vd[0] * blend, fwd[1] * (1 - blend) + vd[1] * blend, fwd[2] * (1 - blend) + vd[2] * blend];
      const tn = Math.hypot(tr[0], tr[1], tr[2]) || 1;
      tr = tr.map((c) => c / tn);
      // The spring works on the camera's offset from the aircraft (not its world position), so it lags
      // behind turns and pitch changes like a real chase plane without falling behind at speed.
      const pv = new THREE.Vector3(p[0], p[1], p[2]);
      const wantOff = new THREE.Vector3(-tr[0] * C.CHASE_DISTANCE, -tr[1] * C.CHASE_DISTANCE + C.CHASE_HEIGHT, -tr[2] * C.CHASE_DISTANCE);
      const lookOff = new THREE.Vector3(fwd[0] * 14, fwd[1] * 14 + 0.6, fwd[2] * 14);
      // let the horizon tilt part of the way with the bank, as a chase pilot formating on the wing would see it
      const wantUp = new THREE.Vector3(up[0] * C.CHASE_ROLL_FOLLOW, 1 - C.CHASE_ROLL_FOLLOW + up[1] * C.CHASE_ROLL_FOLLOW, up[2] * C.CHASE_ROLL_FOLLOW).normalize();
      if (!this.camOff) { this.camOff = wantOff.clone(); this.camLookOff = lookOff.clone(); this.camUp = wantUp.clone(); }
      else {
        this.camOff.lerp(wantOff, 1 - Math.exp(-C.CHASE_POS_STIFFNESS * dt));
        this.camLookOff.lerp(lookOff, 1 - Math.exp(-C.CHASE_LOOK_STIFFNESS * dt));
        this.camUp.lerp(wantUp, 1 - Math.exp(-C.CHASE_POS_STIFFNESS * dt)).normalize();
      }
      this.camPos = pv.clone().add(this.camOff);
      this.camPos.y = Math.max(this.camPos.y, W.terrainHeight(this.camPos.x, this.camPos.z) + 1.2);
      this.camLook = pv.clone().add(this.camLookOff);
      cam.position.copy(this.camPos);
      cam.up.copy(this.camUp);
      cam.lookAt(this.camLook);
    }
  }

  SF.World3D = World3D;
})();
