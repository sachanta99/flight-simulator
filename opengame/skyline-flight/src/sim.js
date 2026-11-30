/* Skyline Flight: configuration, world height field and 6-DOF flight physics.
 * A JavaScript port of the Python simulator's config.py, world.py and physics.py.
 * Coordinates: +X east, +Y up, -Z north (metres). Runway 36 threshold at (0, 0), runway to z = -3000.
 */
(function () {
  "use strict";
  const SF = (window.SF = window.SF || {});

  // ---------------------------------------------------------------------------
  // Configuration (same values as the Python config.py, Trainer aircraft)
  // ---------------------------------------------------------------------------
  const C = (SF.config = {
    PHYSICS_DT: 1 / 60,
    MPS_TO_KNOTS: 1.94384449,
    KNOTS_TO_MPS: 1 / 1.94384449,
    METERS_TO_FEET: 3.2808399,
    FEET_TO_METERS: 1 / 3.2808399,
    MPS_TO_FPM: 196.850394,
    NM_TO_METERS: 1852,
    GRAVITY: 9.81,
    AIR_DENSITY_SEA_LEVEL: 1.225,

    DEFAULT_WIND_SPEED_KTS: 5,
    DEFAULT_WIND_DIR_DEG: 350,
    APPROACH_DISTANCE_NM: 3,
    APPROACH_ALT_FT: 1500,
    APPROACH_WIND_SPEED_KTS: 14,
    APPROACH_WIND_DIR_DEG: 280,
    APPROACH_INITIAL_FLAPS_IDX: 1,

    FLAP_ANGLES_DEG: [0, 15, 30],
    KEY_RAMP_RATE: 3.0,
    KEY_CENTER_RATE: 6.0,
    TRIM_SLEW_RATE: 0.25,
    AUTO_COORD_RUDDER_GAIN: 0.48,
    ADVERSE_YAW_GAIN: 0.14,
    NOSEWHEEL_STEER_RATE: 1.25,
    MIN_CONTROL_AIR_FACTOR: 0.12,
    MAX_CONTROL_AIR_FACTOR: 1.45,

    GEAR_DOWN_HEIGHT: 1.65,
    BELLY_HEIGHT: 0.72,
    GEAR_TRANSITION_TIME: 1.4,
    SUSPENSION_MAX_COMP: 0.38,
    SUSPENSION_SPRING: 52000,
    SUSPENSION_DAMPER: 11500,
    WHEEL_ROLLING_FRICTION: 0.02,
    WHEEL_BRAKE_FRICTION: 0.52,
    LATERAL_TIRE_GRIP: 7.5,
    CRASH_DESCENT_RATE_MPS: -6.0,
    CRASH_MAX_ROLL_DEG: 25,
    CRASH_MAX_PITCH_DEG: 25,

    RUNWAY_LENGTH: 3000,
    RUNWAY_WIDTH: 45,
    TOUCHDOWN_ZONE_START_Z: -80,
    TOUCHDOWN_ZONE_END_Z: -680,
    IDEAL_TOUCHDOWN_Z: -300,
    AIRPORT_FLAT_HALF_X: 480,
    AIRPORT_FLAT_Z_MIN: -3600,
    AIRPORT_FLAT_Z_MAX: 480,
    PAPI_X: -34,
    PAPI_Z: -300,
    PAPI_GLIDESLOPE_DEG: 3.0,
    PAPI_LIGHT_ANGLES_DEG: [2.5, 2.83, 3.17, 3.5],
    TOWER_POS: [115, 28, -900],

    WAYPOINT_CAPTURE_SCALE: 1.15,
    // x, y, z, heading_deg, radius
    WAYPOINT_RINGS: [
      // A wide, realistic circuit flown at ~90 kt with 25-30° banks; the last two sit on the 3° glideslope
      [0, 180, -3400, 0, 48],
      [700, 300, -5300, 40, 48],
      [2400, 400, -5000, 125, 48],
      [2700, 430, -2000, 180, 48],
      [2500, 400, 1600, 190, 48],
      [1500, 290, 4900, 245, 48],
      [0, 205, 3600, 0, 48],
      [0, 118, 1900, 0, 48],
    ],

    CHASE_DISTANCE: 14.5,
    CHASE_HEIGHT: 3.2,
    CHASE_POS_STIFFNESS: 2.2,
    CHASE_LOOK_STIFFNESS: 4.0,
    CHASE_ROLL_FOLLOW: 0.35,
  });

  // The Trainer: forgiving single-prop (Python aircraft.TRAINER)
  SF.TRAINER = {
    name: "Trainer",
    // Propeller: static thrust MAX_THRUST, fading as ~power/speed above PROP_POWER_W / MAX_THRUST (≈160 hp at 80% efficiency)
    AIRCRAFT_MASS: 1200, WING_AREA: 16.2, MAX_THRUST: 2900, PROP_POWER_W: 95000, THROTTLE_SLEW_RATE: 0.45,
    FLAP_RATE_DEG_S: 6, COORD_SLIP_GAIN: 5.5,
    CL_0: 0.28, CL_ALPHA: 4.6, STALL_AOA_DEG: 18, POST_STALL_AOA_DEG: 30, POST_STALL_CL: 0.42,
    FLAP_CL_PER_DEG: 0.015, FLAP_CD_PER_DEG: 0.0018,
    CD_0: 0.034, CD_GEAR: 0.022, CD_AIRBRAKE: 0.065, INDUCED_DRAG_K: 0.055, STALL_DRAG_COEFF: 0.78, CY_BETA: 0.55,
    REF_AIRSPEED_MPS: 45,
    PITCH_AUTHORITY: 1.85, PITCH_DAMPING: 3.2, AOA_PITCH_STABILITY: 5.2, STALL_NOSE_DROP_GAIN: 2.1,
    ROLL_AUTHORITY: 3.85, ROLL_DAMPING: 3.7, DIHEDRAL_STABILITY: 0.65,
    YAW_AUTHORITY: 1.65, YAW_DAMPING: 2.45, WEATHERCOCK_STABILITY: 1.75,
    TAKEOFF_PITCH_TRIM: 0.15, APPROACH_PITCH_TRIM: 0.10,
    APPROACH_INITIAL_SPEED_KTS: 75, APPROACH_INITIAL_THROTTLE: 0.5,
  };

  // The Airliner: a four-engine widebody, scaled so the demo autopilot's speed schedule (which multiplies the
  // Trainer's speeds by APPROACH_INITIAL_SPEED_KTS / 75) gives ~95 kt rotation, ~150 kt circuit, ~100 kt touchdown.
  // Wing loading is the Trainer's times that factor squared, so the same aerodynamic coefficients carry over.
  SF.AIRLINER = {
    name: "Airliner",
    AIRCRAFT_MASS: 80000, WING_AREA: 420, MAX_THRUST: 190000, PROP_POWER_W: 1e12, THROTTLE_SLEW_RATE: 0.22, // turbofans: near-constant thrust, slow spool
    FLAP_RATE_DEG_S: 2.5, COORD_SLIP_GAIN: 5.5,
    CL_0: 0.28, CL_ALPHA: 4.6, STALL_AOA_DEG: 16, POST_STALL_AOA_DEG: 28, POST_STALL_CL: 0.42,
    FLAP_CL_PER_DEG: 0.015, FLAP_CD_PER_DEG: 0.0016,
    CD_0: 0.024, CD_GEAR: 0.018, CD_AIRBRAKE: 0.05, INDUCED_DRAG_K: 0.045, STALL_DRAG_COEFF: 0.78, CY_BETA: 0.5,
    REF_AIRSPEED_MPS: 72,
    PITCH_AUTHORITY: 1.15, PITCH_DAMPING: 2.6, AOA_PITCH_STABILITY: 3.25, STALL_NOSE_DROP_GAIN: 1.4,
    ROLL_AUTHORITY: 1.9, ROLL_DAMPING: 2.6, DIHEDRAL_STABILITY: 0.5,
    YAW_AUTHORITY: 1.0, YAW_DAMPING: 1.9, WEATHERCOCK_STABILITY: 1.4,
    TAKEOFF_PITCH_TRIM: 0.15, APPROACH_PITCH_TRIM: 0.10,
    APPROACH_INITIAL_SPEED_KTS: 120, APPROACH_INITIAL_THROTTLE: 0.35,
    GEAR_DOWN_HEIGHT: 4.6, BELLY_HEIGHT: 2.3, CHASE_SCALE: 4.0,
    // A wide traffic pattern for a jet (turn radius ~1.3 km at 150 kt, 30° bank): upwind, crosswind, a long
    // downwind east of the field, base, and two rings on the 3° glideslope. Bigger rings (140 m radius).
    RINGS: [
      [0, 350, -5500, 0, 140],
      [2200, 420, -6500, 90, 140],
      [3330, 520, -4500, 180, 140],
      [3200, 540, 0, 180, 140],
      [3200, 480, 3500, 180, 140],
      [1700, 380, 4950, 270, 140],
      [0, 200, 3300, 0, 140],
      [0, 120, 2000, 0, 140],
    ],
  };
  // The Business Jet: twin rear-engined T-tail jet. Same scaling idea with factor 110 / 75 (~80 kt rotation,
  // ~140 kt circuit, ~95 kt touchdown); flies the Airliner's wide traffic pattern.
  SF.BIZJET = {
    name: "Business Jet",
    AIRCRAFT_MASS: 8000, WING_AREA: 50, MAX_THRUST: 26000, PROP_POWER_W: 1e12, THROTTLE_SLEW_RATE: 0.3,
    FLAP_RATE_DEG_S: 4, COORD_SLIP_GAIN: 5.5,
    CL_0: 0.28, CL_ALPHA: 4.6, STALL_AOA_DEG: 17, POST_STALL_AOA_DEG: 29, POST_STALL_CL: 0.42,
    FLAP_CL_PER_DEG: 0.015, FLAP_CD_PER_DEG: 0.0017,
    CD_0: 0.024, CD_GEAR: 0.02, CD_AIRBRAKE: 0.06, INDUCED_DRAG_K: 0.047, STALL_DRAG_COEFF: 0.78, CY_BETA: 0.52,
    REF_AIRSPEED_MPS: 66,
    PITCH_AUTHORITY: 1.5, PITCH_DAMPING: 2.9, AOA_PITCH_STABILITY: 4.2, STALL_NOSE_DROP_GAIN: 1.8,
    ROLL_AUTHORITY: 2.8, ROLL_DAMPING: 3.0, DIHEDRAL_STABILITY: 0.55,
    YAW_AUTHORITY: 1.3, YAW_DAMPING: 2.2, WEATHERCOCK_STABILITY: 1.6,
    TAKEOFF_PITCH_TRIM: 0.15, APPROACH_PITCH_TRIM: 0.10,
    APPROACH_INITIAL_SPEED_KTS: 110, APPROACH_INITIAL_THROTTLE: 0.35,
    GEAR_DOWN_HEIGHT: 1.65, BELLY_HEIGHT: 0.85,
    RINGS: SF.AIRLINER.RINGS,
  };
  // The Turboprop: a sleek low-wing single with retractable gear. Speed factor 85 / 75 (~62 kt rotation,
  // ~108 kt circuit, ~85 kt approach); clean airframe and a strong turbine-driven propeller.
  SF.TURBOPROP = Object.assign({}, SF.TRAINER, {
    name: "Turboprop",
    AIRCRAFT_MASS: 2400, WING_AREA: 25.3, MAX_THRUST: 6800, PROP_POWER_W: 260000, THROTTLE_SLEW_RATE: 0.4,
    FLAP_RATE_DEG_S: 5,
    CD_0: 0.027, CD_GEAR: 0.024, INDUCED_DRAG_K: 0.05,
    REF_AIRSPEED_MPS: 52,
    PITCH_AUTHORITY: 1.7, PITCH_DAMPING: 3.1, AOA_PITCH_STABILITY: 5.0,
    ROLL_AUTHORITY: 3.5, ROLL_DAMPING: 3.5, DIHEDRAL_STABILITY: 0.6,
    YAW_AUTHORITY: 1.5, YAW_DAMPING: 2.4,
    APPROACH_INITIAL_SPEED_KTS: 85, APPROACH_INITIAL_THROTTLE: 0.4,
    GEAR_DOWN_HEIGHT: 1.65, BELLY_HEIGHT: 0.62,
  });
  SF.AIRCRAFT = { turboprop: SF.TURBOPROP, trainer: SF.TRAINER, bizjet: SF.BIZJET, airliner: SF.AIRLINER };
  /** Gear and belly heights (m of the aircraft origin above the ground) for an aircraft type. */
  SF.gearHeights = (ac) => [ac.GEAR_DOWN_HEIGHT || C.GEAR_DOWN_HEIGHT, ac.BELLY_HEIGHT || C.BELLY_HEIGHT];

  // ---------------------------------------------------------------------------
  // Small math helpers (vectors are [x, y, z], quaternions [w, x, y, z])
  // ---------------------------------------------------------------------------
  const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
  const smoothstep = (t) => { t = clamp(t, 0, 1); return t * t * (3 - 2 * t); };
  const deg = (r) => (r * 180) / Math.PI;
  const rad = (d) => (d * Math.PI) / 180;
  const mod = (a, n) => ((a % n) + n) % n;
  const wrap180 = (d) => mod(d + 180, 360) - 180;
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = (a) => Math.hypot(a[0], a[1], a[2]);
  const scale = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
  const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  SF.math = { clamp, smoothstep, deg, rad, mod, wrap180, dot, cross, norm, scale, add, sub };

  function quatNormalize(q) {
    const n = Math.hypot(q[0], q[1], q[2], q[3]);
    return n < 1e-12 ? [1, 0, 0, 0] : [q[0] / n, q[1] / n, q[2] / n, q[3] / n];
  }
  function quatMultiply(a, b) {
    const [w1, x1, y1, z1] = a, [w2, x2, y2, z2] = b;
    return [
      w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
      w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
      w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
      w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
    ];
  }
  function quatFromAxisAngle(axis, angle) {
    const n = norm(axis);
    if (Math.abs(angle) < 1e-12 || n < 1e-12) return [1, 0, 0, 0];
    const s = Math.sin(angle / 2);
    return [Math.cos(angle / 2), (axis[0] / n) * s, (axis[1] / n) * s, (axis[2] / n) * s];
  }
  /** Body-to-world rotation as columns {right, up, back} (body +X, +Y, +Z in world). */
  function quatToAxes(q) {
    const [w, x, y, z] = quatNormalize(q);
    const xx = x * x, yy = y * y, zz = z * z, xy = x * y, xz = x * z, yz = y * z, wx = w * x, wy = w * y, wz = w * z;
    return {
      right: [1 - 2 * (yy + zz), 2 * (xy + wz), 2 * (xz - wy)],
      up: [2 * (xy - wz), 1 - 2 * (xx + zz), 2 * (yz + wx)],
      back: [2 * (xz + wy), 2 * (yz - wx), 1 - 2 * (xx + yy)],
    };
  }
  function quatFromEuler(pitchDeg, headingDeg, rollDeg) {
    const qy = quatFromAxisAngle([0, 1, 0], -rad(headingDeg));
    const qp = quatFromAxisAngle([1, 0, 0], rad(pitchDeg));
    const qr = quatFromAxisAngle([0, 0, 1], -rad(rollDeg));
    return quatNormalize(quatMultiply(quatMultiply(qy, qp), qr));
  }
  function extractAttitude(ax) {
    const fwd = scale(ax.back, -1), right = ax.right, up = ax.up;
    const pitch = deg(Math.asin(clamp(fwd[1], -1, 1)));
    const heading = Math.abs(fwd[1]) < 0.999 ? mod(deg(Math.atan2(fwd[0], -fwd[2])), 360) : mod(deg(Math.atan2(right[2], right[0])), 360);
    const roll = deg(Math.atan2(-right[1], up[1]));
    return [pitch, roll, heading];
  }
  /** World vector into body frame: R^T v. */
  const toBody = (ax, v) => [dot(ax.right, v), dot(ax.up, v), dot(ax.back, v)];
  SF.quat = { quatNormalize, quatMultiply, quatFromAxisAngle, quatToAxes, quatFromEuler, extractAttitude };

  function windVector(speedKts, fromDeg) {
    const s = Math.max(0, speedKts) * C.KNOTS_TO_MPS, r = rad(fromDeg);
    return [-Math.sin(r) * s, 0, Math.cos(r) * s];
  }
  function airDensity(altM) {
    const f = Math.max(0.08, 1 - 2.25577e-5 * Math.max(0, altM));
    return C.AIR_DENSITY_SEA_LEVEL * Math.pow(f, 4.25588);
  }

  // ---------------------------------------------------------------------------
  // World: Skyline Field, Skyline town, the lake, and the terrain height field
  // ---------------------------------------------------------------------------
  const W = (SF.world = {
    airport: { name: "Skyline Field", code: "SKY", x: 0, z: 0 },
    city: { name: "Skyline", x: -2700, z: -1500, radius: 1100, seed: 11 },
    lakes: [[-9000, -9000, 1800, 1100]], // centre x, z, radius x, z
    // Region covered by the terrain mesh in this core version
    extent: 24000,
  });

  function hashNoise(x, z, sc, seed) {
    const xs = x / sc, zs = z / sc, xi = Math.floor(xs), zi = Math.floor(zs), xf = xs - xi, zf = zs - zi;
    const h = (ix, iz) => { const v = Math.sin(ix * 127.1 + iz * 311.7 + seed * 74.7) * 43758.5453; return (v - Math.floor(v)) * 2 - 1; };
    const u = xf * xf * (3 - 2 * xf), w = zf * zf * (3 - 2 * zf);
    const a = h(xi, zi), b = h(xi + 1, zi), c = h(xi, zi + 1), d = h(xi + 1, zi + 1);
    return a + (b - a) * u + (c - a) * w + (a - b - c + d) * u * w;
  }
  W.hashNoise = hashNoise;

  function flattenMask(x, z) {
    let m = 1;
    const ap = W.airport;
    const dx = Math.max(0, Math.abs(x - ap.x) - C.AIRPORT_FLAT_HALF_X);
    const dz = Math.max(Math.max(0, ap.z + C.AIRPORT_FLAT_Z_MIN - z), Math.max(0, z - (ap.z + C.AIRPORT_FLAT_Z_MAX)));
    m = Math.min(m, smoothstep(Math.hypot(dx, dz) / 750));
    const c = W.city;
    m = Math.min(m, smoothstep(Math.max(0, Math.hypot(x - c.x, z - c.z) - c.radius) / 900));
    for (const [lx, lz, rx, rz] of W.lakes) {
      const e = Math.sqrt(((x - lx) / rx) ** 2 + ((z - lz) / rz) ** 2);
      m = Math.min(m, smoothstep((e - 1) / 0.25));
    }
    return m;
  }

  W.lakeMask = function (x, z) {
    let m = 0;
    for (const [lx, lz, rx, rz] of W.lakes) {
      const e = Math.sqrt(((x - lx) / rx) ** 2 + ((z - lz) / rz) ** 2);
      m = Math.max(m, 1 - smoothstep((e - 0.92) / 0.08));
    }
    return m;
  };

  /** Terrain elevation (m) at (x, z): rolling hills plus the mountain ring around Skyline. */
  W.terrainHeight = function (x, z) {
    let hills = 42 * Math.sin(x * 0.0011) * Math.cos(z * 0.001) + 26 * Math.sin(x * 0.0023 + 1.1) * Math.sin(z * 0.0019 + 0.4)
      + 12 * Math.cos((x + z) * 0.0038) + 22 * hashNoise(x, z, 1700, 3) + 48;
    hills = Math.max(0, hills);
    const ridges = 420 * Math.abs(Math.sin(x * 0.00055 + 0.7) * Math.cos(z * 0.00052 - 0.3)) + 210 * Math.abs(Math.sin((x - z) * 0.00095))
      + 95 * Math.sin(x * 0.0021) * Math.cos(z * 0.0024) + 140 * hashNoise(x, z, 2600, 9);
    const rc = Math.hypot(x, z + 1500);
    const homeM = smoothstep((rc - 5000) / 5500) * smoothstep((17000 - rc) / 4000);
    const mountains = homeM * Math.max(0, ridges + 120);
    return flattenMask(x, z) * (hills + mountains);
  };

  function onRunway(x, z) {
    const ap = W.airport;
    return Math.abs(x - ap.x) <= C.RUNWAY_WIDTH / 2 && z - ap.z >= -C.RUNWAY_LENGTH && z - ap.z <= 0;
  }
  const ringAxis = (h) => [Math.sin(rad(h)), 0, -Math.cos(rad(h))];
  SF.ringAxis = ringAxis;

  // ---------------------------------------------------------------------------
  // Flight physics
  // ---------------------------------------------------------------------------
  function newState() {
    return {
      pos: [0, C.GEAR_DOWN_HEIGHT, -80], vel: [0, 0, 0], quat: [1, 0, 0, 0], angVel: [0, 0, 0],
      throttle: 0, gearDown: true, gearPos: 1, flapsIdx: 0, brakes: false, pitchTrim: 0,
      onGround: true, wasAirborne: false, hasTakenOff: false,
      crashed: false, crashReason: "",
      touchdownRecorded: false, touchdownVsFpm: 0, touchdownOffsetM: 0, touchdownZ: 0, touchdownOnRunway: false,
      stopTimer: 0, scorecard: null,
      iasKts: 0, tasKts: 0, groundSpeedKts: 0, altitudeFt: 0, aglFt: 0, vsFpm: 0,
      pitchDeg: 0, rollDeg: 0, headingDeg: 0, aoaDeg: 0, sideslipDeg: 0,
      stallWarning: false, stallSpeedKts: 48, gLoad: 1,
      aileron: 0, elevator: 0, rudder: 0,
      touchdownPulse: false, waypointsPassed: new Set(),
    };
  }

  class FlightPhysics {
    constructor() {
      this.ac = SF.TRAINER;
      this.windSpeedKts = C.DEFAULT_WIND_SPEED_KTS;
      this.windDirDeg = C.DEFAULT_WIND_DIR_DEG;
      this.autoCoordination = true;
      this.mode = "free_flight";
      this.rings = C.WAYPOINT_RINGS;
      this.resetFreeFlight();
    }

    /** Switch aircraft type ("trainer" or "airliner", or a type object) and restart the current mode. */
    setAircraft(type) {
      this.ac = typeof type === "string" ? SF.AIRCRAFT[type] || SF.TRAINER : type;
      this.rings = this.ac.RINGS || C.WAYPOINT_RINGS;
      this.resetCurrentMode();
    }

    /** Actual flap deflection: flaps travel towards the selected setting rather than snapping. */
    get flapsDeg() { const s = this.state; return s.flapPos != null ? s.flapPos : C.FLAP_ANGLES_DEG[s.flapsIdx]; }

    resetFreeFlight(applyDefaultWind = true) {
      this.mode = "free_flight";
      if (applyDefaultWind) { this.windSpeedKts = C.DEFAULT_WIND_SPEED_KTS; this.windDirDeg = C.DEFAULT_WIND_DIR_DEG; }
      const s = newState();
      s.pos = [W.airport.x, SF.gearHeights(this.ac)[0], W.airport.z - 80];
      s.quat = quatFromEuler(0, 0, 0);
      s.pitchTrim = this.ac.TAKEOFF_PITCH_TRIM;
      this.state = s;
      this.updateTelemetry([0, C.GRAVITY, 0]);
    }

    resetFinalApproach(applyDefaultWind = true) {
      this.mode = "final_approach";
      if (applyDefaultWind) { this.windSpeedKts = C.APPROACH_WIND_SPEED_KTS; this.windDirDeg = C.APPROACH_WIND_DIR_DEG; }
      const s = newState();
      const speed = this.ac.APPROACH_INITIAL_SPEED_KTS * C.KNOTS_TO_MPS;
      s.pos = [0, C.APPROACH_ALT_FT * C.FEET_TO_METERS, C.APPROACH_DISTANCE_NM * C.NM_TO_METERS];
      s.vel = [0, -2.5, -speed];
      s.quat = quatFromEuler(2, 0, 0);
      s.throttle = this.ac.APPROACH_INITIAL_THROTTLE;
      s.flapsIdx = C.APPROACH_INITIAL_FLAPS_IDX;
      s.pitchTrim = this.ac.APPROACH_PITCH_TRIM;
      s.onGround = false; s.wasAirborne = true; s.hasTakenOff = true;
      this.state = s;
      this.updateTelemetry([0, C.GRAVITY, 0]);
    }

    resetCurrentMode() {
      if (this.mode === "final_approach") this.resetFinalApproach(false);
      else this.resetFreeFlight(false);
    }

    trimForCurrentAoa() {
      return clamp((this.ac.AOA_PITCH_STABILITY * rad(this.state.aoaDeg)) / this.ac.PITCH_AUTHORITY, -1, 1);
    }

    toggleGear() { const s = this.state; if (!s.onGround && !s.crashed) s.gearDown = !s.gearDown; }
    cycleFlaps() { const s = this.state; if (!s.crashed) s.flapsIdx = (s.flapsIdx + 1) % C.FLAP_ANGLES_DEG.length; }

    liftDrag(aoaRad, flapsDeg, gearPos, airbrake) {
      const ac = this.ac, aoaDeg = deg(aoaRad), absAoa = Math.abs(aoaDeg);
      const clLin = ac.CL_0 + ac.CL_ALPHA * aoaRad + ac.FLAP_CL_PER_DEG * flapsDeg;
      let cl, stallDrag = 0;
      if (absAoa <= ac.STALL_AOA_DEG) cl = clLin;
      else if (absAoa < ac.POST_STALL_AOA_DEG) {
        const t = (absAoa - ac.STALL_AOA_DEG) / (ac.POST_STALL_AOA_DEG - ac.STALL_AOA_DEG), s = t * t * (3 - 2 * t);
        cl = clLin * (1 - s) + Math.sign(aoaDeg) * ac.POST_STALL_CL * s;
        stallDrag = ac.STALL_DRAG_COEFF * s;
      } else {
        cl = Math.sign(aoaDeg) * ac.POST_STALL_CL * Math.cos(rad(Math.min(absAoa - ac.POST_STALL_AOA_DEG, 60)));
        stallDrag = ac.STALL_DRAG_COEFF;
      }
      const cdPar = ac.CD_0 + ac.FLAP_CD_PER_DEG * flapsDeg + ac.CD_GEAR * gearPos + (airbrake ? ac.CD_AIRBRAKE : 0);
      return [cl, cdPar + ac.INDUCED_DRAG_K * cl * cl + stallDrag];
    }

    stallSpeedKts(flapsDeg, rho) {
      const ac = this.ac;
      const clMax = ac.CL_0 + ac.CL_ALPHA * rad(ac.STALL_AOA_DEG) + ac.FLAP_CL_PER_DEG * flapsDeg;
      const v = Math.sqrt((2 * ac.AIRCRAFT_MASS * C.GRAVITY) / Math.max(1e-3, rho * ac.WING_AREA * clMax));
      return v * Math.sqrt(rho / C.AIR_DENSITY_SEA_LEVEL) * C.MPS_TO_KNOTS;
    }

    evaluateLanding() {
      const s = this.state;
      if (s.crashed) return { grade: "Crash", crashReason: s.crashReason, vsFpm: s.touchdownVsFpm, offsetM: s.touchdownOffsetM, distM: -s.touchdownZ, zone: "CRASH", onRunway: false };
      const absOff = Math.abs(s.touchdownOffsetM), dist = -s.touchdownZ, vsAbs = Math.abs(s.touchdownVsFpm);
      const stopped = onRunway(s.pos[0], s.pos[2]);
      let zone;
      if (!s.touchdownOnRunway) zone = "OFF RUNWAY";
      else if (dist < -C.TOUCHDOWN_ZONE_START_Z) zone = `SHORT (${dist.toFixed(0)} m)`;
      else if (dist > -C.TOUCHDOWN_ZONE_END_Z) zone = `LONG (${dist.toFixed(0)} m)`;
      else { const e = dist + C.IDEAL_TOUCHDOWN_Z; zone = `IN ZONE (${e >= 0 ? "+" : ""}${e.toFixed(0)} m)`; }
      const inZone = s.touchdownOnRunway && dist >= -C.TOUCHDOWN_ZONE_START_Z && dist <= -C.TOUCHDOWN_ZONE_END_Z;
      let grade = "C";
      if (stopped && inZone && absOff <= 3.5 && vsAbs <= 190) grade = "S";
      else if (stopped && s.touchdownOnRunway && absOff <= 7 && vsAbs <= 340) grade = "A";
      else if (stopped && s.touchdownOnRunway && absOff <= 14 && vsAbs <= 580) grade = "B";
      return { grade, crashReason: "", vsFpm: s.touchdownVsFpm, offsetM: s.touchdownOffsetM, distM: dist, zone, onRunway: stopped && s.touchdownOnRunway };
    }

    /** Advance by dt seconds. controls: {pitch, roll, yaw, throttleDelta, throttleDirect, brakes, trimDelta, trimDirect} */
    step(dt, ctl) {
      const s = this.state, ac = this.ac;
      s.touchdownPulse = false;
      if (s.crashed) { s.vel = [0, 0, 0]; s.angVel = [0, 0, 0]; this.updateTelemetry([0, 0, 0]); return; }

      // 1. Throttle, trim, gear
      if (ctl.throttleDirect != null) s.throttle = clamp(ctl.throttleDirect, 0, 1);
      else s.throttle = clamp(s.throttle + (ctl.throttleDelta || 0) * ac.THROTTLE_SLEW_RATE * dt, 0, 1);
      if (ctl.trimDirect != null) s.pitchTrim = clamp(ctl.trimDirect, -1, 1);
      else s.pitchTrim = clamp(s.pitchTrim + (ctl.trimDelta || 0) * C.TRIM_SLEW_RATE * dt, -1, 1);
      s.brakes = !!ctl.brakes;
      const gearTarget = s.gearDown ? 1 : 0;
      if (Math.abs(s.gearPos - gearTarget) > 1e-4) {
        const g = dt / C.GEAR_TRANSITION_TIME;
        s.gearPos = s.gearPos < gearTarget ? Math.min(1, s.gearPos + g) : Math.max(0, s.gearPos - g);
      }
      const flapTarget = C.FLAP_ANGLES_DEG[s.flapsIdx];
      if (s.flapPos == null) s.flapPos = flapTarget;
      s.flapPos += clamp(flapTarget - s.flapPos, -ac.FLAP_RATE_DEG_S * dt, ac.FLAP_RATE_DEG_S * dt);
      const pitchIn = ctl.pitch || 0, rollIn = ctl.roll || 0, yawIn = ctl.yaw || 0;
      s.elevator += (pitchIn - s.elevator) * Math.min(1, 12 * dt);
      s.aileron += (rollIn - s.aileron) * Math.min(1, 12 * dt);

      // 2-3. Axes, air data
      const ax = quatToAxes(s.quat), right = ax.right, up = ax.up, fwd = scale(ax.back, -1);
      const rho = airDensity(s.pos[1]);
      const vAir = sub(s.vel, windVector(this.windSpeedKts, this.windDirDeg));
      const tas = norm(vAir);
      const vb = toBody(ax, vAir), uFwd = -vb[2], vLat = vb[0], wUp = vb[1];
      let aoaRad = 0, betaRad = 0;
      if (tas > 1) {
        aoaRad = u_fwdAtan(wUp, uFwd);
        betaRad = Math.atan2(vLat, Math.max(1, tas));
      }

      // 4. Aerodynamic forces
      const q = 0.5 * rho * tas * tas;
      const [cl, cd] = this.liftDrag(aoaRad, this.flapsDeg, s.gearPos, s.brakes && !s.onGround);
      let lift = [0, 0, 0], drag = [0, 0, 0], side = [0, 0, 0];
      if (tas > 0.5) {
        const dir = scale(vAir, 1 / tas);
        let ld = cross(right, dir); const ln = norm(ld);
        ld = ln > 1e-6 ? scale(ld, 1 / ln) : up;
        lift = scale(ld, q * ac.WING_AREA * cl);
        drag = scale(dir, -q * ac.WING_AREA * cd);
        side = scale(right, -q * ac.WING_AREA * ac.CY_BETA * betaRad);
      }

      // 5. Thrust and gravity
      // Fixed-pitch propeller: full static thrust at low speed, then roughly constant power (thrust ∝ 1/v)
      const propThrust = Math.min(ac.MAX_THRUST, ac.PROP_POWER_W / Math.max(1, Math.abs(uFwd)));
      const thrust = scale(fwd, s.throttle * propThrust * Math.pow(rho / C.AIR_DENSITY_SEA_LEVEL, 0.7));
      let F = add(add(add(thrust, lift), add(drag, side)), [0, -ac.AIRCRAFT_MASS * C.GRAVITY, 0]);

      // 6. Ground contact
      const [gearH, bellyH] = SF.gearHeights(ac);
      const effH = bellyH + s.gearPos * (gearH - bellyH);
      const groundY = W.terrainHeight(s.pos[0], s.pos[2]);
      const clearance = s.pos[1] - (groundY + effH);
      const prevOnGround = s.onGround;
      const [pitchDeg, rollDeg] = extractAttitude(ax);

      if (clearance <= 0) {
        s.onGround = true;
        const pen = -clearance;
        if (!prevOnGround && s.wasAirborne) {
          const impactVs = s.vel[1];
          if (s.gearPos < 0.7) { s.crashed = true; s.crashReason = "GEAR UP LANDING"; }
          else if (impactVs < C.CRASH_DESCENT_RATE_MPS) { s.crashed = true; s.crashReason = `HARD LANDING (${(impactVs * C.MPS_TO_FPM).toFixed(0)} fpm)`; }
          else if (Math.abs(rollDeg) > C.CRASH_MAX_ROLL_DEG) { s.crashed = true; s.crashReason = `EXCESSIVE BANK ON IMPACT (${rollDeg.toFixed(1)}°)`; }
          else if (Math.abs(pitchDeg) > C.CRASH_MAX_PITCH_DEG) { s.crashed = true; s.crashReason = `EXCESSIVE PITCH ON IMPACT (${pitchDeg.toFixed(1)}°)`; }
          s.touchdownVsFpm = impactVs * C.MPS_TO_FPM;
          s.touchdownOffsetM = s.pos[0] - W.airport.x;
          s.touchdownZ = s.pos[2] - W.airport.z;
          s.touchdownOnRunway = onRunway(s.pos[0], s.pos[2]);
          s.touchdownRecorded = true;
          s.touchdownPulse = true;
          if (s.crashed) { s.scorecard = this.evaluateLanding(); s.vel = [0, 0, 0]; s.angVel = [0, 0, 0]; this.updateTelemetry([0, 0, 0]); return; }
        }
        const comp = Math.min(pen, C.SUSPENSION_MAX_COMP);
        // spring and damper scale with weight so every aircraft sits on its gear the same way
        const massScale = ac.AIRCRAFT_MASS / SF.TRAINER.AIRCRAFT_MASS;
        const normal = Math.max(0, massScale * (C.SUSPENSION_SPRING * comp - C.SUSPENSION_DAMPER * s.vel[1]));
        F[1] += normal;
        let fx = [fwd[0], 0, fwd[2]]; const fn = norm(fx);
        fx = fn > 1e-6 ? scale(fx, 1 / fn) : [0, 0, -1];
        const rx = [-fx[2], 0, fx[0]];
        const vxz = [s.vel[0], 0, s.vel[2]];
        const vF = dot(vxz, fx), vL = dot(vxz, rx);
        F = add(F, scale(rx, ac.AIRCRAFT_MASS * -vL * C.LATERAL_TIRE_GRIP));
        const mu = s.brakes ? C.WHEEL_BRAKE_FRICTION : C.WHEEL_ROLLING_FRICTION;
        const maxFric = mu * normal;
        if (Math.abs(vF) > 0.05) {
          const mag = Math.min(maxFric, (ac.AIRCRAFT_MASS * Math.abs(vF)) / dt);
          F = add(F, scale(fx, -Math.sign(vF) * mag));
        } else {
          const fwdNet = dot(F, fx);
          if (Math.abs(fwdNet) < maxFric) { F = sub(F, scale(fx, fwdNet)); s.vel[0] *= 0.5; s.vel[2] *= 0.5; }
        }
      } else {
        s.onGround = false;
        if (clearance > 0.8) { s.wasAirborne = true; s.hasTakenOff = true; }
      }

      // 7. Integrate
      const accel = scale(F, 1 / ac.AIRCRAFT_MASS);
      s.vel = add(s.vel, scale(accel, dt));
      s.pos = add(s.pos, scale(s.vel, dt));
      const minY = W.terrainHeight(s.pos[0], s.pos[2]) + effH - C.SUSPENSION_MAX_COMP;
      if (s.pos[1] < minY) { s.pos[1] = minY; if (s.vel[1] < 0) s.vel[1] = 0; }

      // 8. Angular dynamics
      const airF = clamp(tas / ac.REF_AIRSPEED_MPS, C.MIN_CONTROL_AIR_FACTOR, C.MAX_CONTROL_AIR_FACTOR);
      let yawCmd = yawIn;
      if (this.autoCoordination && !s.onGround) yawCmd = clamp(yawCmd + rollIn * C.AUTO_COORD_RUDDER_GAIN, -1, 1);
      s.rudder += (yawCmd - s.rudder) * Math.min(1, 12 * dt);
      let [p, qq, r] = s.angVel;
      let stallDrop = 0;
      const aoaDeg = deg(aoaRad);
      if (!s.onGround && Math.abs(aoaDeg) > ac.STALL_AOA_DEG) {
        const excess = clamp((Math.abs(aoaDeg) - ac.STALL_AOA_DEG) / 12, 0, 1);
        stallDrop = -Math.sign(aoaDeg) * ac.STALL_NOSE_DROP_GAIN * excess;
      }
      let pDot = rollIn * ac.ROLL_AUTHORITY * airF - ac.ROLL_DAMPING * airF * p - ac.DIHEDRAL_STABILITY * betaRad * airF;
      let qDot = clamp(pitchIn + s.pitchTrim, -1, 1) * ac.PITCH_AUTHORITY * airF - ac.PITCH_DAMPING * airF * qq - ac.AOA_PITCH_STABILITY * aoaRad * airF + stallDrop;
      const adverse = this.autoCoordination ? 0 : -rollIn * C.ADVERSE_YAW_GAIN * airF;
      // Auto-coordination also works the rudder to keep the slip ball centred, so turns don't skid
      const coord = this.autoCoordination && !s.onGround ? ac.COORD_SLIP_GAIN * betaRad * airF : 0;
      let rDot = yawCmd * ac.YAW_AUTHORITY * airF - ac.YAW_DAMPING * airF * r + ac.WEATHERCOCK_STABILITY * betaRad * airF + adverse + coord;
      if (s.onGround) {
        const rr = rad(rollDeg), pr = rad(pitchDeg);
        pDot += -22 * rr - 7.5 * p;
        if (pitchDeg < -1.5) qDot += -28 * (pr + rad(1.5)) - 8 * qq;
        else if (Math.abs(pitchIn) < 0.05) qDot += -10 * pr - 5 * qq;
        else if (pitchDeg > 14) qDot += -24 * (pr - rad(14)) - 7 * qq;
        const steer = clamp(Math.hypot(s.vel[0], s.vel[2]) / 10, 0, 1);
        const steerCmd = yawCmd + (this.autoCoordination ? 0.35 * rollIn : 0);
        const targetR = clamp(steerCmd, -1, 1) * C.NOSEWHEEL_STEER_RATE * steer;
        rDot += (targetR - r) * 8;
      }
      p += pDot * dt; qq += qDot * dt; r += rDot * dt;
      s.angVel = [p, qq, r];
      const omega = [qq, -r, -p];
      const angle = norm(omega) * dt;
      if (angle > 1e-9) s.quat = quatNormalize(quatMultiply(s.quat, quatFromAxisAngle(omega, angle)));

      // 9. Rings: cross the ring's plane inside its radius
      const prevPos = sub(s.pos, scale(s.vel, dt));
      this.rings.forEach(([wx, wy, wz, wh, wr], idx) => {
        if (s.waypointsPassed.has(idx)) return;
        const c = [wx, wy, wz], a = ringAxis(wh);
        const d0 = dot(sub(prevPos, c), a), d1 = dot(sub(s.pos, c), a);
        if ((d0 <= 0 && d1 > 0) || (d1 <= 0 && d0 > 0)) {
          const f = d0 / (d0 - d1);
          const pt = add(prevPos, scale(sub(s.pos, prevPos), f));
          if (norm(sub(pt, c)) <= wr * C.WAYPOINT_CAPTURE_SCALE) s.waypointsPassed.add(idx);
        }
      });

      // 10. Telemetry and the scorecard once stopped
      this.updateTelemetry(sub(accel, [0, -C.GRAVITY, 0]));
      const gs = Math.hypot(s.vel[0], s.vel[2]);
      if (s.touchdownRecorded && s.onGround && gs < 0.75 && s.throttle < 0.08) {
        s.stopTimer += dt;
        if (s.stopTimer >= 0.45 && !s.scorecard) s.scorecard = this.evaluateLanding();
      } else s.stopTimer = 0;
    }

    updateTelemetry(specificForce) {
      const s = this.state, ax = quatToAxes(s.quat);
      const vAir = sub(s.vel, windVector(this.windSpeedKts, this.windDirDeg));
      const tas = norm(vAir), rho = airDensity(s.pos[1]);
      s.tasKts = tas * C.MPS_TO_KNOTS;
      s.iasKts = tas * Math.sqrt(rho / C.AIR_DENSITY_SEA_LEVEL) * C.MPS_TO_KNOTS;
      s.groundSpeedKts = Math.hypot(s.vel[0], s.vel[2]) * C.MPS_TO_KNOTS;
      s.altitudeFt = s.pos[1] * C.METERS_TO_FEET;
      // AGL is measured as for the Trainer (origin 1.65 m above the wheels), so it reads the same for every type
      s.aglFt = Math.max(0, (s.pos[1] - W.terrainHeight(s.pos[0], s.pos[2]) - (SF.gearHeights(this.ac)[0] - C.GEAR_DOWN_HEIGHT)) * C.METERS_TO_FEET);
      s.vsFpm = s.vel[1] * C.MPS_TO_FPM;
      [s.pitchDeg, s.rollDeg, s.headingDeg] = extractAttitude(ax);
      const vb = toBody(ax, vAir), uFwd = -vb[2];
      if (tas > 1) {
        s.aoaDeg = deg(Math.atan2(-vb[1], uFwd >= 0 ? Math.max(0.5, uFwd) : uFwd));
        s.sideslipDeg = deg(Math.atan2(vb[0], Math.max(1, tas)));
      } else { s.aoaDeg = 0; s.sideslipDeg = 0; }
      s.stallSpeedKts = this.stallSpeedKts(this.flapsDeg, rho);
      s.stallWarning = !s.onGround && !s.crashed && (Math.abs(s.aoaDeg) >= this.ac.STALL_AOA_DEG * 0.86 || s.iasKts < s.stallSpeedKts * 1.05);
      s.gLoad = dot(specificForce, ax.up) / C.GRAVITY;
    }
  }

  // Angle of attack as in the Python model (forward flow floored at 0.5 m/s)
  function u_fwdAtan(wUp, uFwd) {
    return uFwd < 0 ? Math.atan2(-wUp, uFwd) : Math.atan2(-wUp, Math.max(0.5, Math.abs(uFwd)));
  }

  SF.FlightPhysics = FlightPhysics;
})();
