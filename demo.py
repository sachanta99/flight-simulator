"""Autonomous closed-loop autopilot controller for Demo Flight mode."""

from __future__ import annotations

import math
from dataclasses import dataclass

import config
import world
from physics import AircraftState, ControlInputs, FlightPhysics


VS_SLEW_FPM_S = 700.0  # how fast the commanded vertical speed may change
PITCH_SLEW_DEG_S = 3.0  # how fast the commanded pitch attitude may change
THROTTLE_SLEW_PER_S = 0.35  # how fast the autothrottle may move the lever


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def _wrap_angle_deg(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


@dataclass
class DemoStatus:
    phase: str = "TAKEOFF ROLL"
    detail: str = "Accelerating on Runway 36"
    waypoint_target: int = 0
    speed_mult: int = 1


class DemoAutopilot:
    """Flies a full takeoff, 8-waypoint circuit, PAPI final approach, flare, and landing."""

    def __init__(self) -> None:
        self.phase = "TAKEOFF_ROLL"
        self.waypoint_idx = 0
        self.speed_mult = 1
        self.status = DemoStatus()
        self._circuit_timer = 0.0
        self._vs_integral = 0.0
        self._established = False
        self._smooth_reset()

    def _smooth_reset(self) -> None:
        # Rate-limited commands so phase changes blend in instead of jerking the aircraft
        self._vs_cmd: float | None = None
        self._pitch_cmd: float | None = None
        self._thr_cmd: float | None = None

    def reset(self, phase: str = "TAKEOFF_ROLL") -> None:
        self.phase = phase
        self.waypoint_idx = 0
        self._circuit_timer = 0.0
        self._vs_integral = 0.0
        self._established = False
        self._smooth_reset()
        self.status = DemoStatus(
            phase="TAKEOFF ROLL",
            detail="Full power on Runway 36",
            waypoint_target=0,
            speed_mult=self.speed_mult,
        )

    def toggle_speed(self) -> int:
        self.speed_mult = 2 if self.speed_mult == 1 else 1
        self.status.speed_mult = self.speed_mult
        return self.speed_mult

    def compute_controls(self, physics: FlightPhysics) -> ControlInputs:
        s: AircraftState = physics.state
        rings = physics.rings
        n_rings = len(rings)
        origin = physics.start_airport
        dest = world.airport_by_code(physics.route.dest) if physics.route is not None else origin
        # Speeds below are tuned for the trainer; scale them for faster or slower aircraft
        k = physics.ac.APPROACH_INITIAL_SPEED_KTS / 82.0

        if s.crashed or s.scorecard is not None:
            self.status.phase = "COMPLETE"
            self.status.detail = "Landing evaluated — press R to replay"
            return ControlInputs(throttle_direct=0.0, brakes=True)

        # --- Phase Transitions ---
        if self.phase == "TAKEOFF_ROLL":
            if s.ias_kts >= 60.0 * k:
                self.phase = "CLIMB_OUT"
        elif self.phase == "CLIMB_OUT":
            if s.agl_ft >= 110.0 and s.gear_down:
                physics.toggle_gear()
            if s.altitude_ft >= 420.0 or s.pos[2] - origin.z <= -2200.0:
                self.phase = "WAYPOINT_CIRCUIT"
                self.waypoint_idx = 0
        elif self.phase == "WAYPOINT_CIRCUIT":
            self._circuit_timer += config.PHYSICS_DT
            if self.waypoint_idx < n_rings:
                if self.waypoint_idx in s.waypoints_passed:
                    self.waypoint_idx += 1
                    self._circuit_timer = 0.0
                elif self._circuit_timer > 180.0:
                    # Safety net: never circle forever chasing one ring
                    self.waypoint_idx += 1
                    self._circuit_timer = 0.0
            if self.waypoint_idx >= n_rings:
                self.phase = "FINAL_APPROACH"
        elif self.phase == "FINAL_APPROACH":
            if not s.gear_down:
                physics.toggle_gear()
            if s.flaps_idx != 2:
                s.flaps_idx = 2  # 30 deg landing flaps
            if s.agl_ft <= 55.0 and s.pos[2] - dest.z <= 60.0:
                self.phase = "FLARE"
        elif self.phase == "FLARE":
            if s.on_ground:
                self.phase = "ROLLOUT"

        # --- Guidance & Control Laws per Phase ---
        if self.phase == "TAKEOFF_ROLL":
            self.status.phase = "TAKEOFF ROLL"
            self.status.detail = f"Runway 36 • Rotating at {60 * k:.0f} kt ({s.ias_kts:.0f} kt)"
            yaw_cmd = self._runway_centerline_yaw(s, origin.x)
            return ControlInputs(
                pitch=0.0,
                roll=self._roll_hold(s, 0.0),
                yaw=yaw_cmd,
                throttle_direct=1.0,
                brakes=False,
            )

        if self.phase == "CLIMB_OUT":
            self.status.phase = "INITIAL CLIMB"
            self.status.detail = "Gear retracting • Climbing to pattern"
            return ControlInputs(
                pitch=self._pitch_hold(s, 10.5),
                roll=self._bank_for_heading(s, 0.0, max_bank=18.0),
                yaw=0.0,
                throttle_direct=1.0,
                brakes=False,
            )

        if self.phase == "WAYPOINT_CIRCUIT":
            idx = min(self.waypoint_idx, n_rings - 1)
            wx, wy, wz, wh, _wrad = rings[idx]
            self.status.phase = f"{'ROUTE' if physics.route else 'CIRCUIT'} (RING {idx + 1}/{n_rings})"
            self.status.detail = f"Flying through ring {idx + 1} • {s.ias_kts:.0f} kt"
            self.status.waypoint_target = idx

            # Slow down and configure on the two glideslope rings before final
            if idx >= n_rings - 2:
                target_kts = 80.0 * k
                if s.flaps_idx != 1:
                    s.flaps_idx = 1
                if not s.gear_down:
                    physics.toggle_gear()
            else:
                target_kts = 96.0 * k

            # Lateral: aim at a point on the ring's axis ahead of the ring so the
            # aircraft lines up with the ring's heading and passes through its centre.
            ax_x, ax_z = math.sin(math.radians(wh)), -math.cos(math.radians(wh))
            rel_x, rel_z = float(s.pos[0]) - wx, float(s.pos[2]) - wz
            along = rel_x * ax_x + rel_z * ax_z  # negative = still before the ring
            cross = rel_x * ax_z - rel_z * ax_x  # signed distance from the ring's axis line
            dist_xz = math.hypot(rel_x, rel_z)
            direct = math.degrees(math.atan2(wx - s.pos[0], -(wz - s.pos[2]))) % 360.0
            if dist_xz < 700.0 or abs(cross) > 1.6 * abs(along) or along > 0.0:
                # Close in (or well off to the side): pursue the ring centre directly
                target_hdg = direct
            else:
                # Further out: localiser-style intercept of the ring's axis so the
                # aircraft arrives lined up with the ring's heading
                intercept = _clamp(-cross * 0.12, -50.0, 50.0)
                target_hdg = (wh - intercept) % 360.0

            # Vertical: a straight path from here to the ring's height
            alt_err_ft = (wy - float(s.pos[1])) * config.METERS_TO_FEET
            gs_mps = max(20.0, s.ground_speed_kts * config.KNOTS_TO_MPS)
            t_go = max(10.0, dist_xz / gs_mps)
            desired_vs = _clamp(alt_err_ft * 60.0 / t_go + alt_err_ft * 1.5, -1100.0, 1500.0)

            return ControlInputs(
                pitch=self._vs_hold(s, desired_vs, min_pitch=-10.0, max_pitch=15.0),
                roll=self._bank_for_heading(s, self._crab_corrected(s, target_hdg), max_bank=35.0),
                yaw=0.0,
                throttle_direct=self._autothrottle(s, target_kts),
                brakes=False,
            )

        if self.phase == "FINAL_APPROACH":
            self.status.phase = "FINAL APPROACH"
            if not s.gear_down:
                physics.toggle_gear()
            if s.flaps_idx != 2:
                s.flaps_idx = 2  # 30 deg landing flaps

            x = float(s.pos[0]) - dest.x  # runway-local coordinates
            z = float(s.pos[2]) - dest.z
            # The glideslope aims short of the ideal touchdown point because the flare floats
            dist_to_aim = z - (config.IDEAL_TOUCHDOWN_Z + 200.0)  # metres along the extended centreline
            hdg_off = _wrap_angle_deg(s.heading_deg)

            # Established once roughly lined up; from then on track the centreline only,
            # so passing the aim point can never turn the aircraft around.
            if not self._established and abs(x) < 200.0 and abs(hdg_off) < 25.0 and dist_to_aim > 1200.0:
                self._established = True

            if not self._established:
                # Intercept: get south of a fix on the extended centreline, then turn
                # onto the centreline heading north, holding pattern altitude.
                fix_z = config.IDEAL_TOUCHDOWN_Z + 2600.0
                if z < fix_z:
                    target_hdg = math.degrees(math.atan2(-x + math.copysign(700.0, x if x != 0 else 1.0), -(fix_z + 900.0 - z))) % 360.0
                else:
                    target_hdg = _clamp(-x * 0.15, -70.0, 70.0) % 360.0
                pattern_alt_m = 1000.0 * config.FEET_TO_METERS
                alt_err_ft = (pattern_alt_m - float(s.pos[1])) * config.METERS_TO_FEET
                desired_vs = _clamp(alt_err_ft * 2.0, -800.0, 800.0)
                self.status.detail = "Positioning for a straight-in approach"
                return ControlInputs(
                    pitch=self._vs_hold(s, desired_vs, min_pitch=-8.0, max_pitch=12.0),
                    roll=self._bank_for_heading(s, self._crab_corrected(s, target_hdg), max_bank=30.0),
                    yaw=0.0,
                    throttle_direct=self._autothrottle(s, 85.0 * k),
                    brakes=False,
                )

            self.status.detail = "3.0° PAPI glideslope • Flaps 30° • Gear Down"

            # Localiser: command a sideways drift back toward the centreline and turn until the
            # actual drift matches it. Holding the resulting heading keeps the crosswind crab angle.
            vx_des = _clamp(-x * 0.12, -4.0, 4.0)
            desired_hdg = _clamp(hdg_off + _clamp((vx_des - float(s.vel[0])) * 2.5, -12.0, 12.0), -30.0, 30.0)

            # Glideslope to the aim point, with the nominal 3-degree sink rate as feed-forward
            gs_mps = max(20.0, s.ground_speed_kts * config.KNOTS_TO_MPS)
            gs_dist = max(0.0, dist_to_aim)
            gs_alt_m = gs_dist * math.tan(math.radians(config.PAPI_GLIDESLOPE_DEG)) + config.GEAR_DOWN_HEIGHT
            alt_err_ft = (gs_alt_m - float(s.pos[1])) * config.METERS_TO_FEET
            nominal_vs = -gs_mps * math.tan(math.radians(config.PAPI_GLIDESLOPE_DEG)) * config.MPS_TO_FPM
            desired_vs = _clamp(nominal_vs + alt_err_ft * 3.0, -1000.0, 150.0)

            return ControlInputs(
                pitch=self._vs_hold(s, desired_vs, min_pitch=-8.0, max_pitch=9.0),
                roll=self._bank_for_heading(s, desired_hdg, max_bank=15.0),
                yaw=0.0,
                throttle_direct=self._autothrottle(s, 70.0 * k),
                brakes=False,
            )

        if self.phase == "FLARE":
            self.status.phase = "LANDING FLARE"
            self.status.detail = "Flaring for Runway 36 touchdown"
            # Progressively soften the descent as the wheels approach the runway
            agl = s.agl_ft
            target_vs = _clamp(-90.0 - agl * 5.0, -360.0, -90.0)
            vs_err = target_vs - s.vs_fpm
            flare_pitch = _clamp(s.pitch_deg + vs_err * 0.02, 1.5, 9.0)
            # Keep tracking the centreline in the crosswind; take the crab out just before touchdown
            x = float(s.pos[0]) - dest.x
            hdg_off = _wrap_angle_deg(s.heading_deg)
            vx_des = _clamp(-x * 0.12, -3.0, 3.0)
            desired_hdg = _clamp(hdg_off + _clamp((vx_des - float(s.vel[0])) * 2.5, -10.0, 10.0), -25.0, 25.0)
            decrab = agl < 8.0
            return ControlInputs(
                pitch=_clamp((flare_pitch - s.pitch_deg) * 0.35 - float(s.ang_vel[1]) * 0.6 + 0.15, -1.0, 1.0),
                roll=self._roll_hold(s, 0.0) if decrab else self._bank_for_heading(s, desired_hdg, max_bank=8.0),
                yaw=self._runway_centerline_yaw(s, dest.x) if decrab else 0.0,
                throttle_direct=0.0 if agl < 12.0 else self._autothrottle(s, 64.0 * k),
                brakes=False,
            )

        # ROLLOUT
        self.status.phase = "ROLLOUT & BRAKING"
        self.status.detail = f"Decelerating to full stop ({s.ground_speed_kts:.0f} kt)"
        return ControlInputs(
            pitch=self._pitch_hold(s, 0.0),
            roll=self._roll_hold(s, 0.0),
            yaw=self._runway_centerline_yaw(s, dest.x),
            throttle_direct=0.0,
            brakes=True,
        )

    @staticmethod
    def _roll_hold(s: AircraftState, target_roll_deg: float) -> float:
        err = target_roll_deg - s.roll_deg
        return _clamp(err * 0.095 - float(s.ang_vel[0]) * 0.42, -1.0, 1.0)

    @staticmethod
    def _crab_corrected(s: AircraftState, desired_track_deg: float) -> float:
        """Heading that makes the ground track (not the nose) point along desired_track_deg."""
        if s.ground_speed_kts < 20.0:
            return desired_track_deg
        track = math.degrees(math.atan2(float(s.vel[0]), -float(s.vel[2]))) % 360.0
        drift = _wrap_angle_deg(track - s.heading_deg)
        return (desired_track_deg - drift) % 360.0

    def _bank_for_heading(self, s: AircraftState, target_hdg_deg: float, max_bank: float = 28.0) -> float:
        hdg_err = _wrap_angle_deg(target_hdg_deg - s.heading_deg)
        target_roll = _clamp(hdg_err * 1.15, -max_bank, max_bank)
        return self._roll_hold(s, target_roll)

    @staticmethod
    def _pitch_hold(s: AircraftState, target_pitch_deg: float) -> float:
        err = target_pitch_deg - s.pitch_deg
        return _clamp(err * 0.14 - float(s.ang_vel[1]) * 0.50, -1.0, 1.0)

    def _vs_hold(self, s: AircraftState, target_vs_fpm: float, min_pitch: float, max_pitch: float) -> float:
        dt = config.PHYSICS_DT
        if self._vs_cmd is None:
            # Bumpless hand-over: start from what the aircraft is doing now
            self._vs_cmd, self._pitch_cmd = s.vs_fpm, s.pitch_deg
            self._vs_integral = _clamp(s.pitch_deg - 2.0, -6.0, 6.0)
        self._vs_cmd += _clamp(target_vs_fpm - self._vs_cmd, -VS_SLEW_FPM_S * dt, VS_SLEW_FPM_S * dt)
        target_vs_fpm = self._vs_cmd
        vs_err = target_vs_fpm - s.vs_fpm
        # PI control on vertical speed: the integral removes the steady-state error that a
        # proportional-only loop leaves when the aircraft's pitch stability fights the stick.
        self._vs_integral = _clamp(self._vs_integral + vs_err * 0.0022 * config.PHYSICS_DT, -6.0, 6.0)
        target_pitch = _clamp(2.0 + vs_err * 0.011 + self._vs_integral, min_pitch, max_pitch)
        self._pitch_cmd += _clamp(target_pitch - self._pitch_cmd, -PITCH_SLEW_DEG_S * dt, PITCH_SLEW_DEG_S * dt)
        return self._pitch_hold(s, self._pitch_cmd)

    def _autothrottle(self, s: AircraftState, target_ias_kts: float) -> float:
        err = target_ias_kts - s.ias_kts
        want = _clamp(0.40 + err * 0.038, 0.0, 1.0)
        if self._thr_cmd is None:
            self._thr_cmd = s.throttle
        step = THROTTLE_SLEW_PER_S * config.PHYSICS_DT
        self._thr_cmd += _clamp(want - self._thr_cmd, -step, step)
        return self._thr_cmd

    @staticmethod
    def _runway_centerline_yaw(s: AircraftState, runway_x: float = 0.0) -> float:
        target_hdg = _clamp(-(float(s.pos[0]) - runway_x) * 1.1, -12.0, 12.0)
        hdg_err = _wrap_angle_deg(target_hdg - s.heading_deg)
        return _clamp(hdg_err * 0.14 - float(s.ang_vel[2]) * 0.35, -1.0, 1.0)
