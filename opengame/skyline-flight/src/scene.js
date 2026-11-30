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
  // Crop tints (multiplied with the terrain colour), each with a weight: grass, lush, dark, wheat, canola,
  // ploughed, plus brighter accents for a multi-coloured patchwork: lime, rust, rose, lavender, mint
  const FIELD_TINTS = [[0.76, 0.84, 0.66], [0.70, 0.88, 0.58], [0.56, 0.72, 0.50], [1.0, 0.86, 0.50], [1.0, 0.95, 0.34], [0.86, 0.66, 0.50],
    [0.80, 0.95, 0.40], [1.0, 0.64, 0.38], [1.0, 0.68, 0.74], [0.80, 0.72, 1.0], [0.62, 0.95, 0.80]];
  const FIELD_WEIGHTS = [0.2, 0.14, 0.08, 0.14, 0.07, 0.09, 0.08, 0.06, 0.05, 0.05, 0.04];
  function pickFieldTint(u) {
    for (let i = 0; i < FIELD_WEIGHTS.length; i++) { if (u < FIELD_WEIGHTS[i]) return FIELD_TINTS[i]; u -= FIELD_WEIGHTS[i]; }
    return FIELD_TINTS[0];
  }
  /** Field patchwork with hedgerows and fine speckle; tiles every GROUND_TILE metres. */
  function groundTexture() {
    return canvasTexture(1024, (g, n) => {
      const r = rng(7);
      const cells = 8, cs = n / cells;
      for (let i = 0; i < cells; i++) {
        for (let j = 0; j < cells; j++) {
          const split = cs * (0.25 + 0.5 * r());
          const vertical = r() < 0.5;
          for (let k = 0; k < 2; k++) {
            const c = pickFieldTint(r());
            const v = 0.9 + 0.1 * r();
            g.fillStyle = `rgb(${Math.floor(c[0] * v * 255)},${Math.floor(c[1] * v * 255)},${Math.floor(c[2] * v * 255)})`;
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
    // Break up the visible tile repeat: blend the field texture with a second copy that is
    // rotated, offset and scaled, and fade the field pattern out with distance.
    mat.onBeforeCompile = (sh) => {
      sh.fragmentShader = sh.fragmentShader.replace("#include <map_fragment>", `
        #ifdef USE_MAP
          vec2 uvB = mat2(0.799, -0.602, 0.602, 0.799) * vMapUv * 0.43 + vec2(0.37, 0.11);
          vec3 tA = texture2D(map, vMapUv).rgb;
          vec3 tB = texture2D(map, uvB).rgb;
          float far = smoothstep(2500.0, 12000.0, length(vViewPosition));
          float lb = dot(tB, vec3(0.3, 0.5, 0.2)) / 0.75;
          vec3 tex = mix(mix(tA, tA * lb, 0.5), vec3(0.78, 0.82, 0.66), far * 0.7);
          diffuseColor.rgb *= tex;
        #endif`);
    };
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
    return group;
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
    const paint = (color, rough = 0.38, metal = 0.15) => new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal });
    const white = paint(0xf4f5f7), red = paint(0xff6a14), blue = paint(0x0fa8a8); // orange and teal livery
    const dark = paint(0x1d2025, 0.7, 0.3), tyre = paint(0x111214, 0.9, 0);
    const glass = new THREE.MeshStandardMaterial({ color: 0x0f1c2a, roughness: 0.05, metalness: 0.9, envMapIntensity: 1.5 });
    const add = (geo, mat, x = 0, y = 0, z = 0) => {
      const m = new THREE.Mesh(geo, mat);
      m.position.set(x, y, z);
      m.castShadow = true; m.receiveShadow = true;
      g.add(m);
      return m;
    };
    // Fuselage: a lathe profile (radius, station along the body; nose at -Z), slightly taller than wide
    const prof = [[0, -4.2], [0.36, -4.12], [0.55, -3.85], [0.63, -3.3], [0.67, -2.3], [0.67, -0.9], [0.6, 0.4], [0.45, 1.9], [0.28, 3.3], [0.14, 4.15], [0.02, 4.3]];
    const pts = prof.map(([r, y]) => new THREE.Vector2(r, y));
    const bodyGeo = new THREE.LatheGeometry(pts, 32);
    bodyGeo.rotateX(Math.PI / 2);
    bodyGeo.scale(0.92, 1.12, 1);
    add(bodyGeo, white, 0, 0, 0.3);
    // Cheat lines: thin slices of a slightly larger lathe along each side
    const stripePts = prof.slice(2, 9).map(([r, y]) => new THREE.Vector2(r * 1.012, y));
    for (const phi of [Math.PI * 0.47, Math.PI * 1.47]) {
      const sg = new THREE.LatheGeometry(stripePts, 32, phi, Math.PI * 0.06);
      sg.rotateX(Math.PI / 2); sg.scale(0.92, 1.12, 1);
      add(sg, blue, 0, 0, 0.3);
      const sg2 = new THREE.LatheGeometry(stripePts, 32, phi + Math.PI * 0.065, Math.PI * 0.025);
      sg2.rotateX(Math.PI / 2); sg2.scale(0.92, 1.12, 1);
      add(sg2, red, 0, 0, 0.3);
    }
    // Spinner and cowling lip
    const spin = new THREE.ConeGeometry(0.24, 0.55, 20);
    spin.rotateX(-Math.PI / 2);
    add(spin, red, 0, 0, -4.15);
    // Cabin glass: a flattened dome under the wing, plus side windows
    const canopy = new THREE.SphereGeometry(0.66, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2);
    canopy.scale(0.98, 0.62, 1.9);
    add(canopy, glass, 0, 0.42, -1.25);
    // Wing: extruded airfoil (leading edge forward), with red tips
    const airfoil = (chord, thick) => {
      const s = new THREE.Shape();
      s.moveTo(0, 0);
      s.bezierCurveTo(chord * 0.3, thick * 0.55, chord * 0.75, thick * 1.0, chord, thick * 0.25);
      s.bezierCurveTo(chord * 0.98, -thick * 0.2, chord * 0.6, -thick * 0.25, 0, 0);
      return s;
    };
    const wingGeo = (span, chord, thick) => {
      const geo = new THREE.ExtrudeGeometry(airfoil(chord, thick), { depth: span, bevelEnabled: false, curveSegments: 10 });
      geo.rotateY(Math.PI / 2); // chord along -Z (leading edge forward), span along +X
      geo.translate(-span / 2, 0, 0);
      return geo;
    };
    const wing = add(wingGeo(9.6, 1.6, 0.2), white, 0, 0.92, -0.25);
    const tipL = add(wingGeo(0.8, 1.6, 0.2), red, -5.2, 0.92, -0.25);
    const tipR = add(wingGeo(0.8, 1.6, 0.2), red, 5.2, 0.92, -0.25);
    // Struts from the lower fuselage to the wing
    for (const sx of [-1, 1]) {
      const strut = new THREE.CylinderGeometry(0.04, 0.05, 2.25, 8);
      const m = add(strut, white, sx * 1.35, 0.25, -1.05);
      m.rotation.z = sx * 1.06;
    }
    // Tail: horizontal stabiliser, fin with a rudder, painted red
    const hstab = add(wingGeo(3.6, 1.0, 0.09), white, 0, 0.18, 4.1);
    const elevator = add(new THREE.BoxGeometry(3.5, 0.05, 0.42), white, 0, 0.18, 4.32);
    const finShape = new THREE.Shape();
    finShape.moveTo(0, 0); finShape.lineTo(1.35, 0); finShape.lineTo(0.95, 1.45); finShape.lineTo(0.45, 1.45); finShape.lineTo(0, 0);
    const finGeo = new THREE.ExtrudeGeometry(finShape, { depth: 0.08, bevelEnabled: false });
    finGeo.rotateY(-Math.PI / 2);
    finGeo.translate(0.04, 0, 0);
    const vfin = add(finGeo, red, 0, 0.3, 3.0);
    const rudder = add(new THREE.BoxGeometry(0.07, 1.35, 0.38), red, 0, 1.0, 4.42);
    const aileronL = add(new THREE.BoxGeometry(2.4, 0.05, 0.32), white, -3.5, 0.95, 0.15);
    const aileronR = add(new THREE.BoxGeometry(2.4, 0.05, 0.32), white, 3.5, 0.95, 0.15);
    // Landing gear with wheel fairings (scaled out of sight when retracted)
    const gear = new THREE.Group();
    const wheel = new THREE.CylinderGeometry(0.3, 0.3, 0.18, 18);
    wheel.rotateZ(Math.PI / 2);
    const fairing = new THREE.SphereGeometry(0.34, 16, 10);
    fairing.scale(0.55, 0.75, 1.5);
    for (const [x, z, legLen] of [[-1.15, -0.55, 0.95], [1.15, -0.55, 0.95], [0, -3.25, 0.7]]) {
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.05, legLen, 8), dark);
      leg.position.set(x, -0.35 - legLen / 2, z);
      if (x) leg.rotation.z = -Math.sign(x) * 0.45, leg.position.x = x * 0.75;
      const w = new THREE.Mesh(wheel, tyre);
      w.position.set(x, -1.35, z);
      const f = new THREE.Mesh(fairing, white);
      f.position.set(x, -1.3, z - 0.05);
      for (const m of [leg, w, f]) { m.castShadow = true; gear.add(m); }
    }

    g.add(gear);
    // Propeller: two blades when idling, a translucent disc when spinning
    const prop = new THREE.Group();
    prop.position.set(0, 0, -4.35);
    const blade = new THREE.BoxGeometry(0.14, 1.85, 0.04);
    prop.add(new THREE.Mesh(blade, dark));
    const disc = new THREE.Mesh(new THREE.CircleGeometry(0.95, 32), new THREE.MeshBasicMaterial({ color: 0x30343a, transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false }));
    prop.add(disc);
    g.add(prop);
    // Navigation lights: red left tip, green right tip, white strobe on the tail
    const nav = (c, x, y, z) => { const m = new THREE.Mesh(new THREE.SphereGeometry(0.07, 8, 6), new THREE.MeshBasicMaterial({ color: c })); m.position.set(x, y, z); g.add(m); return m; };
    nav(0xff2020, -5.62, 0.98, -0.95); nav(0x20ff40, 5.62, 0.98, -0.95);
    const strobe = nav(0xffffff, 0, 1.78, 4.55);
    g.userData = { prop, gear, elevator, rudder, aileronL, aileronR, hstab, vfin, strobe };
    return g;
  }

  // ---------------------------------------------------------------------------
  // Scene setup and per-frame update
  // ---------------------------------------------------------------------------
  // Lighting presets: sun position (degrees), sky gradient, haze and light colours
  const TIME_OF_DAY = {
    day: { label: "Midday", elev: 52, azim: 145, zenith: 0x3f74ba, horizon: 0xc3d5e4, glow: 0xfff4dc, glowAmt: 0.25, curve: 0.45, fog: 0xc3d5e4, fogDensity: 0.000062,
      sun: 0xfff0d6, sunInt: 2.6, hemiSky: 0xcfe3f7, hemiGround: 0x828a64, hemiInt: 0.75, disc: 0xfff1c8, discSize: 3000, exposure: 1.05, cloud: 0xffffff, cloud2: 0xf4f7fb, envGround: 0x7a8658 },
    golden: { label: "Golden hour", elev: 19, azim: 250, zenith: 0x2a5cc0, horizon: 0xffc483, glow: 0xffa64a, glowAmt: 0.9, curve: 0.55, fog: 0xf0c99c, fogDensity: 0.000048,
      sun: 0xffc47e, sunInt: 3.8, hemiSky: 0xc4cff0, hemiGround: 0xa08a62, hemiInt: 0.95, disc: 0xffd089, discSize: 3600, exposure: 1.1, cloud: 0xffe2c0, cloud2: 0xffcfa6, envGround: 0x8a7a50 },
    sunset: { label: "Sunset", elev: 8, azim: 262, zenith: 0x2c3790, horizon: 0xff8a50, glow: 0xff5a30, glowAmt: 1.0, curve: 0.45, fog: 0xe39a86, fogDensity: 0.00005,
      sun: 0xff9a58, sunInt: 3.4, hemiSky: 0xb0a4e0, hemiGround: 0x8a6458, hemiInt: 1.0, disc: 0xff9a5a, discSize: 4200, exposure: 1.15, cloud: 0xffa98f, cloud2: 0xf28fae, envGround: 0x7a5a4e },
  };
  SF.TIME_OF_DAY = TIME_OF_DAY;

  class World3D {
    constructor(canvas) {
      this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true, logarithmicDepthBuffer: true });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      this.renderer.outputColorSpace = THREE.SRGBColorSpace;
      // Filmic tone mapping keeps the bright sky and sunlit paint from clipping to flat white
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.05;

      const scene = (this.scene = new THREE.Scene());
      scene.background = new THREE.Color();
      // Exponential-squared haze: crisp nearby, distance fades into the horizon colour (aerial perspective)
      scene.fog = new THREE.FogExp2(0xc3d5e4, 0.000062);

      this.camera = new THREE.PerspectiveCamera(62, 16 / 9, 0.5, 60000);
      this.hemi = new THREE.HemisphereLight(0xcfe3f7, 0x56603c, 0.75);
      scene.add(this.hemi);
      const sun = (this.sun = new THREE.DirectionalLight(0xfff0d6, 2.6));
      sun.castShadow = true;
      sun.shadow.mapSize.set(2048, 2048);
      const sc = sun.shadow.camera;
      sc.left = sc.bottom = -60; sc.right = sc.top = 60; sc.near = 1; sc.far = 2500;
      sun.shadow.bias = -0.0006;
      scene.add(sun, sun.target);
      this.sunDir = new THREE.Vector3(0.45, 0.65, -0.6).normalize();
      this.buildSky();
      buildTerrain(scene);
      this.papi = buildAirport(scene);
      buildTown(scene);
      buildTrees(scene);
      this.clouds = buildClouds(scene);
      this.setTimeOfDay(SF.timeOfDay || "day");
      this.rings = buildRings(scene);
      this.plane = buildTrainer();
      scene.add(this.plane);

      this.cameraMode = 0; // 0 chase, 1 cockpit, 2 orbit
      this.orbit = { yaw: 140, pitch: 12, dist: 28 };
      this.camPos = null; this.camLook = null;
      this.propAngle = 0;
    }

    buildSky() {
      // gradient dome that follows the camera; setTimeOfDay() colours it
      const geo = new THREE.SphereGeometry(25000, 48, 24);
      geo.setAttribute("color", new THREE.Float32BufferAttribute(new Float32Array(geo.attributes.position.count * 3), 3));
      this.sky = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.BackSide, fog: false, depthWrite: false }));
      this.sky.renderOrder = -1;
      this.scene.add(this.sky);
      const sunDisc = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), color: 0xfff1c8, fog: false, depthWrite: false, blending: THREE.AdditiveBlending }));
      sunDisc.scale.set(3000, 3000, 1);
      this.sunDisc = sunDisc;
      this.scene.add(sunDisc);
    }

    setTimeOfDay(name) {
      const P = TIME_OF_DAY[name] || TIME_OF_DAY.day;
      this.timeOfDay = TIME_OF_DAY[name] ? name : "day";
      const el = (P.elev * Math.PI) / 180, az = (P.azim * Math.PI) / 180;
      // azimuth measured clockwise from north (-Z)
      this.sunDir.set(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
      // sky dome: horizon to zenith, with a warm glow around the sun near the horizon
      const geo = this.sky.geometry, pos = geo.attributes.position, col = geo.attributes.color;
      const hor = new THREE.Color(P.horizon), zen = new THREE.Color(P.zenith), glow = new THREE.Color(P.glow), tmp = new THREE.Color(), v = new THREE.Vector3();
      for (let i = 0; i < pos.count; i++) {
        v.fromBufferAttribute(pos, i).normalize();
        const t = clamp(v.y, 0, 1);
        tmp.copy(hor).lerp(zen, Math.pow(t, P.curve));
        const near = Math.max(0, v.dot(this.sunDir));
        const g = Math.pow(near, 6) * P.glowAmt * (1 - 0.6 * t) + Math.pow(near, 60) * 0.5;
        tmp.lerp(glow, clamp(g, 0, 1));
        if (v.y < 0) tmp.copy(hor).lerp(new THREE.Color(P.fog), clamp(-v.y * 4, 0, 1));
        col.setXYZ(i, tmp.r, tmp.g, tmp.b);
      }
      col.needsUpdate = true;
      this.scene.background.setHex(P.fog);
      this.scene.fog.color.setHex(P.fog);
      this.scene.fog.density = P.fogDensity;
      this.hemi.color.setHex(P.hemiSky); this.hemi.groundColor.setHex(P.hemiGround); this.hemi.intensity = P.hemiInt;
      this.sun.color.setHex(P.sun); this.sun.intensity = P.sunInt;
      this.sunDisc.material.color.setHex(P.disc);
      this.sunDisc.scale.setScalar(P.discSize);
      this.renderer.toneMappingExposure = P.exposure;
      if (this.clouds) this.clouds.children.forEach((c, i) => c.material.color.setHex(i % 3 ? P.cloud : P.cloud2));
      // image-based lighting from this sky, so paint and glass pick up its colours
      const pm = new THREE.PMREMGenerator(this.renderer);
      const envScene = new THREE.Scene();
      envScene.add(this.sky.clone());
      const ground = new THREE.Mesh(new THREE.CircleGeometry(24000, 32), new THREE.MeshBasicMaterial({ color: P.envGround }));
      ground.rotation.x = -Math.PI / 2; ground.position.y = -200;
      envScene.add(ground);
      if (this.scene.environment) this.scene.environment.dispose();
      this.scene.environment = pm.fromScene(envScene, 0.02).texture;
      pm.dispose();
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
      this.strobeT = ((this.strobeT || 0) + dt) % 1.2;
      ud.strobe.visible = this.strobeT < 0.06;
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
      const sd = this.sunDir;
      this.sunDisc.position.set(eye.x + sd.x * 20000, eye.y + sd.y * 20000, eye.z + sd.z * 20000);
      this.sun.target.position.set(p[0], p[1], p[2]);
      this.sun.position.set(p[0] + sd.x * 1000, p[1] + sd.y * 1000, p[2] + sd.z * 1000);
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