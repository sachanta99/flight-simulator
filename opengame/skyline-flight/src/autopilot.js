/* Skyline Flight: Demo Flight autopilot (port of the Python demo.py).
 * Takes off, flies the eight-ring circuit, intercepts the 3° glideslope, flares and stops.
 */
(function () {
  "use strict";
  const SF = window.SF;
  const C = SF.config;
  const { clamp, wrap180, mod, deg, rad } = SF.math;

  const VS_SLEW_FPM_S = 700; // how fast the commanded vertical speed may change
  const PITCH_SLEW_DEG_S = 3; // how fast the commanded pitch attitude may change
  const THROTTLE_SLEW_PER_S = 0.25; // how fast the autothrottle may move the lever
  const FLARE_AGL_FT = 30; // start of the landing flare
  const BANK_SLEW_DEG_S = 7; // how fast the commanded bank angle may change (smooth roll-in and roll-out)

  class Autopilot {
    constructor() { this.speedMult = 1; this.reset(); }

    reset(phase = "TAKEOFF_ROLL") {
      this.phase = phase;
      this.waypointIdx = 0;
      this.circuitTimer = 0;
      this.vsIntegral = 0;
      this.established = false;
      this.vsCmd = null; this.pitchCmd = null; this.thrCmd = null; this.bankCmd = null; this.rollPitch = null; this.flarePitch = null;
      this.status = { phase: "TAKEOFF ROLL", detail: "Full power on Runway 36", waypointTarget: 0 };
    }

    toggleSpeed() { this.speedMult = this.speedMult === 1 ? 2 : 1; return this.speedMult; }

    compute(physics) {
      const s = physics.state, rings = physics.rings, n = rings.length;
      const ap = SF.world.airport;
      const k = physics.ac.APPROACH_INITIAL_SPEED_KTS / 75;
      const st = this.status;

      if (s.crashed || s.scorecard) {
        st.phase = "COMPLETE"; st.detail = "Landing evaluated · press R to replay";
        return { throttleDirect: 0, brakes: true };
      }

      // Phase transitions
      if (this.phase === "TAKEOFF_ROLL") {
        if (s.flapsIdx !== 1) s.flapsIdx = 1; // 15° flaps for a shorter takeoff roll
        if (s.iasKts >= 55 * k) this.phase = "CLIMB_OUT";
      } else if (this.phase === "CLIMB_OUT") {
        if (s.aglFt >= 110 && s.gearDown) physics.toggleGear();
        if (s.aglFt >= 300 && s.flapsIdx !== 0) s.flapsIdx = 0;
        if (s.altitudeFt >= 420 || s.pos[2] - ap.z <= -2200) { this.phase = "WAYPOINT_CIRCUIT"; this.waypointIdx = 0; }
      } else if (this.phase === "WAYPOINT_CIRCUIT") {
        this.circuitTimer += C.PHYSICS_DT;
        if (this.waypointIdx < n) {
          if (s.waypointsPassed.has(this.waypointIdx)) { this.waypointIdx++; this.circuitTimer = 0; }
          else if (this.circuitTimer > 180) { this.waypointIdx++; this.circuitTimer = 0; }
        }
        if (this.waypointIdx >= n) this.phase = "FINAL_APPROACH";
      } else if (this.phase === "FINAL_APPROACH") {
        if (!s.gearDown) physics.toggleGear();
        if (s.flapsIdx !== 2) s.flapsIdx = 2;
        if (s.aglFt <= FLARE_AGL_FT && s.pos[2] - ap.z <= 60) this.phase = "FLARE";
      } else if (this.phase === "FLARE") {
        if (s.onGround) this.phase = "ROLLOUT";
      }

      // Control laws
      if (this.phase === "TAKEOFF_ROLL") {
        st.phase = "TAKEOFF ROLL"; st.detail = `Runway 36 · Rotating at ${(55 * k).toFixed(0)} kt (${s.iasKts.toFixed(0)} kt)`;
        return { pitch: 0, roll: this.rollHold(s, 0), yaw: this.centerlineYaw(s, ap.x), throttleDirect: 1 };
      }
      if (this.phase === "CLIMB_OUT") {
        st.phase = "INITIAL CLIMB"; st.detail = "Gear retracting · Climbing to pattern";
        // Climb at about 80 kt (best rate) by trading pitch for speed, full power
        const climbPitch = s.aglFt < 60 ? 10 : clamp(7 + (s.iasKts - 80 * k) * 0.35, 3, 11);
        return { pitch: this.pitchHold(s, climbPitch), roll: this.bankForHeading(s, 0, 15), yaw: 0, throttleDirect: 1 };
      }
      if (this.phase === "WAYPOINT_CIRCUIT") {
        const idx = Math.min(this.waypointIdx, n - 1);
        const [wx, wy, wz, wh] = rings[idx];
        st.phase = `CIRCUIT (RING ${idx + 1}/${n})`; st.detail = `Flying through ring ${idx + 1} · ${s.iasKts.toFixed(0)} kt`;
        st.waypointTarget = idx;
        let targetKts;
        if (idx >= n - 2) {
          targetKts = 75 * k;
          if (s.flapsIdx !== 1) s.flapsIdx = 1;
          if (!s.gearDown) physics.toggleGear();
        } else { targetKts = 95 * k; if (s.flapsIdx !== 0 && s.aglFt > 300) s.flapsIdx = 0; }
        const axX = Math.sin(rad(wh)), axZ = -Math.cos(rad(wh));
        const relX = s.pos[0] - wx, relZ = s.pos[2] - wz;
        const along = relX * axX + relZ * axZ, crossD = relX * axZ - relZ * axX, distXZ = Math.hypot(relX, relZ);
        const direct = mod(deg(Math.atan2(wx - s.pos[0], -(wz - s.pos[2]))), 360);
        let targetHdg;
        // turn radius grows with speed squared, so the capture distances scale with k² (1 for the Trainer)
        if (distXZ < 700 * k * k || Math.abs(crossD) > 1.6 * Math.abs(along) || along > 0) targetHdg = direct;
        else targetHdg = mod(wh - clamp((-crossD * 0.12) / (k * k), -50, 50), 360);
        const altErrFt = (wy - s.pos[1]) * C.METERS_TO_FEET;
        const gs = Math.max(20, s.groundSpeedKts * C.KNOTS_TO_MPS);
        const tGo = Math.max(10, distXZ / gs);
        const desiredVs = clamp((altErrFt * 60) / tGo + altErrFt * 1.5, -700 * k, 700 * k); // jets climb and descend faster
        return {
          pitch: this.vsHold(s, desiredVs, -10, 15),
          roll: this.bankForHeading(s, this.crabCorrected(s, targetHdg), 30),
          yaw: 0, throttleDirect: this.autothrottle(s, targetKts),
        };
      }
      if (this.phase === "FINAL_APPROACH") {
        st.phase = "FINAL APPROACH";
        const x = s.pos[0] - ap.x, z = s.pos[2] - ap.z;
        const distToAim = z - (C.IDEAL_TOUCHDOWN_Z + 100);
        let hdgOff = wrap180(s.headingDeg);
        if (!this.established && Math.abs(x) < 200 && Math.abs(hdgOff) < 25 && distToAim > 1200) this.established = true;
        if (!this.established) {
          const fixZ = C.IDEAL_TOUCHDOWN_Z + 2600;
          let targetHdg;
          if (z < fixZ) targetHdg = mod(deg(Math.atan2(-x + Math.sign(x || 1) * 700, -(fixZ + 900 - z))), 360);
          else targetHdg = mod(clamp(-x * 0.15, -70, 70), 360);
          const altErrFt = (1000 * C.FEET_TO_METERS - s.pos[1]) * C.METERS_TO_FEET;
          st.detail = "Positioning for a straight-in approach";
          return {
            pitch: this.vsHold(s, clamp(altErrFt * 2, -800, 800), -8, 12),
            roll: this.bankForHeading(s, this.crabCorrected(s, targetHdg), 25),
            yaw: 0, throttleDirect: this.autothrottle(s, 80 * k),
          };
        }
        st.detail = "3.0° PAPI glideslope · Flaps 30° · Gear down";
        const vxDes = clamp(-x * 0.12, -4, 4);
        const desiredHdg = clamp(hdgOff + clamp((vxDes - s.vel[0]) * 2.5, -12, 12), -30, 30);
        const gs = Math.max(20, s.groundSpeedKts * C.KNOTS_TO_MPS);
        const gsAlt = Math.max(0, distToAim) * Math.tan(rad(C.PAPI_GLIDESLOPE_DEG)) + SF.gearHeights(physics.ac)[0];
        const altErrFt = (gsAlt - s.pos[1]) * C.METERS_TO_FEET;
        const nominalVs = -gs * Math.tan(rad(C.PAPI_GLIDESLOPE_DEG)) * C.MPS_TO_FPM;
        const desiredVs = clamp(nominalVs + altErrFt * 3, -1000, 150);
        return {
          pitch: this.vsHold(s, desiredVs, -8, 9),
          roll: this.bankForHeading(s, desiredHdg, 15),
          yaw: 0, throttleDirect: this.autothrottle(s, 64 * k),
        };
      }
      if (this.phase === "FLARE") {
        st.phase = "LANDING FLARE"; st.detail = "Flaring for Runway 36 touchdown";
        const agl = s.aglFt;
        const targetVs = clamp(-80 - agl * 9, -450, -80);
        // raise the nose progressively so the mains touch first, nose high, as the speed bleeds off
        const minPitch = 1.5 + 4.5 * clamp(1 - agl / FLARE_AGL_FT, 0, 1);
        const flareWant = clamp(s.pitchDeg + (targetVs - s.vsFpm) * 0.02, minPitch, 9);
        // ease the nose up at a few degrees per second so the flare is a smooth rotation, not a jerk
        if (this.flarePitch == null) this.flarePitch = s.pitchDeg;
        this.flarePitch += clamp(flareWant - this.flarePitch, -PITCH_SLEW_DEG_S * 1.5 * C.PHYSICS_DT, PITCH_SLEW_DEG_S * 1.5 * C.PHYSICS_DT);
        const flarePitch = this.flarePitch;
        const x = s.pos[0] - ap.x;
        const hdgOff = wrap180(s.headingDeg);
        const vxDes = clamp(-x * 0.12, -3, 3);
        const desiredHdg = clamp(hdgOff + clamp((vxDes - s.vel[0]) * 2.5, -10, 10), -25, 25);
        const decrab = agl < 8;
        return {
          pitch: clamp((flarePitch - s.pitchDeg) * 0.35 - s.angVel[1] * 0.6 + 0.15, -1, 1),
          roll: decrab ? this.rollHold(s, 0) : this.bankForHeading(s, desiredHdg, 8),
          yaw: decrab ? this.centerlineYaw(s, ap.x) : 0,
          // ease the power off to idle through the flare rather than chopping it
          throttleDirect: agl < 20 ? (this.thrCmd = Math.max(0, (this.thrCmd || 0) - 0.3 * C.PHYSICS_DT)) : this.autothrottle(s, 62 * k),
        };
      }
      st.phase = "ROLLOUT & BRAKING"; st.detail = `Decelerating to full stop (${s.groundSpeedKts.toFixed(0)} kt)`;
      // lower the nosewheel gently after the mains touch, then brake
      if (this.rollPitch == null) this.rollPitch = s.pitchDeg;
      this.rollPitch = Math.max(0, this.rollPitch - 2.5 * C.PHYSICS_DT);
      return { pitch: this.pitchHold(s, this.rollPitch), roll: this.rollHold(s, 0), yaw: this.centerlineYaw(s, ap.x), throttleDirect: 0, brakes: this.rollPitch < 1 };
    }

    rollHold(s, target) { return clamp((target - s.rollDeg) * 0.095 - s.angVel[0] * 0.42, -1, 1); }
    crabCorrected(s, track) {
      if (s.groundSpeedKts < 20) return track;
      const actual = mod(deg(Math.atan2(s.vel[0], -s.vel[2])), 360);
      return mod(track - wrap180(actual - s.headingDeg), 360);
    }
    /** Bank towards a heading like a pilot would: bank angle eased in and out at a few degrees per second. */
    bankForHeading(s, hdg, maxBank = 25) {
      const want = clamp(wrap180(hdg - s.headingDeg) * 1.0, -maxBank, maxBank);
      if (this.bankCmd == null) this.bankCmd = s.rollDeg;
      const step = BANK_SLEW_DEG_S * C.PHYSICS_DT;
      this.bankCmd += clamp(want - this.bankCmd, -step, step);
      return this.rollHold(s, this.bankCmd);
    }
    pitchHold(s, target) { return clamp((target - s.pitchDeg) * 0.14 - s.angVel[1] * 0.5, -1, 1); }
    vsHold(s, targetVs, minPitch, maxPitch) {
      const dt = C.PHYSICS_DT;
      if (this.vsCmd === null) { this.vsCmd = s.vsFpm; this.pitchCmd = s.pitchDeg; this.vsIntegral = clamp(s.pitchDeg - 2, -6, 6); }
      this.vsCmd += clamp(targetVs - this.vsCmd, -VS_SLEW_FPM_S * dt, VS_SLEW_FPM_S * dt);
      const err = this.vsCmd - s.vsFpm;
      this.vsIntegral = clamp(this.vsIntegral + err * 0.0022 * dt, -6, 6);
      const targetPitch = clamp(2 + err * 0.011 + this.vsIntegral, minPitch, maxPitch);
      this.pitchCmd += clamp(targetPitch - this.pitchCmd, -PITCH_SLEW_DEG_S * dt, PITCH_SLEW_DEG_S * dt);
      return this.pitchHold(s, this.pitchCmd);
    }
    autothrottle(s, targetKts) {
      const want = clamp(0.4 + (targetKts - s.iasKts) * 0.038, 0, 1);
      if (this.thrCmd === null) this.thrCmd = s.throttle;
      const step = THROTTLE_SLEW_PER_S * C.PHYSICS_DT;
      this.thrCmd += clamp(want - this.thrCmd, -step, step);
      return this.thrCmd;
    }
    centerlineYaw(s, runwayX) {
      const target = clamp(-(s.pos[0] - runwayX) * 1.1, -12, 12);
      return clamp(wrap180(target - s.headingDeg) * 0.14 - s.angVel[2] * 0.35, -1, 1);
    }
  }

  SF.Autopilot = Autopilot;

  /** Fly the whole demo without rendering. Returns {time, scorecard, rings}. Used by tests. */
  SF.runHeadlessDemo = function (maxSeconds = 900, mode = "free", aircraft = "trainer") {
    const phys = new SF.FlightPhysics();
    phys.setAircraft(aircraft);
    const ap = new Autopilot();
    if (mode === "approach") { phys.resetFinalApproach(); ap.reset("FINAL_APPROACH"); }
    let t = 0;
    while (t < maxSeconds && !phys.state.scorecard) {
      phys.step(C.PHYSICS_DT, ap.compute(phys));
      t += C.PHYSICS_DT;
    }
    return { time: t, scorecard: phys.state.scorecard, rings: phys.state.waypointsPassed.size };
  };
})();
