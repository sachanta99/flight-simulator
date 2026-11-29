"""6-DOF rigid-body flight physics, aerodynamics, terrain elevation, and scoring."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

import config
import world
from aircraft import TRAINER, AircraftType
from world import terrain_height  # noqa: F401  (re-exported for the renderer)


def _clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def air_density_at_altitude(alt_m: float) -> float:
    """ISA tropospheric air density falloff with altitude (meters MSL)."""
    h = max(0.0, alt_m)
    factor = max(0.08, 1.0 - 2.25577e-5 * h)
    return config.AIR_DENSITY_SEA_LEVEL * (factor ** 4.25588)


def quat_normalize(q: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(q))
    if n < 1e-12:
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    return q / n


def quat_multiply(q1: np.ndarray, q2: np.ndarray) -> np.ndarray:
    w1, x1, y1, z1 = q1
    w2, x2, y2, z2 = q2
    return np.array(
        [
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        ],
        dtype=np.float64,
    )


def quat_from_axis_angle(axis: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 1e-12:
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    norm = float(np.linalg.norm(axis))
    if norm < 1e-12:
        return np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    ax = axis / norm
    half = 0.5 * angle
    s = math.sin(half)
    return np.array([math.cos(half), ax[0] * s, ax[1] * s, ax[2] * s], dtype=np.float64)


def quat_to_matrix(q: np.ndarray) -> np.ndarray:
    """Return 3x3 body-to-world rotation matrix R_wb."""
    w, x, y, z = quat_normalize(q)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array(
        [
            [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy)],
            [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)],
            [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy)],
        ],
        dtype=np.float64,
    )


def quat_from_euler(pitch_deg: float, heading_deg: float, roll_deg: float) -> np.ndarray:
    """Construct attitude quaternion for aerospace Euler angles.

    World axes: +X East, +Y Up, -Z North (heading 000 = -Z).
    pitch > 0: nose up (+X rotation).
    heading > 0: nose right / clockwise from North (-Y rotation).
    roll > 0: right wing down (-Z rotation).
    """
    q_yaw = quat_from_axis_angle(np.array([0.0, 1.0, 0.0]), -math.radians(heading_deg))
    q_pitch = quat_from_axis_angle(np.array([1.0, 0.0, 0.0]), math.radians(pitch_deg))
    q_roll = quat_from_axis_angle(np.array([0.0, 0.0, 1.0]), -math.radians(roll_deg))
    return quat_normalize(quat_multiply(quat_multiply(q_yaw, q_pitch), q_roll))


def extract_attitude(R_wb: np.ndarray) -> tuple[float, float, float]:
    """Return (pitch_deg, roll_deg, heading_deg) from body-to-world matrix."""
    fwd = -R_wb[:, 2]
    right = R_wb[:, 0]
    up = R_wb[:, 1]

    pitch_deg = math.degrees(math.asin(_clamp(float(fwd[1]), -1.0, 1.0)))
    if abs(fwd[1]) < 0.999:
        heading_deg = math.degrees(math.atan2(float(fwd[0]), float(-fwd[2]))) % 360.0
    else:
        heading_deg = math.degrees(math.atan2(float(right[2]), float(right[0]))) % 360.0

    roll_deg = math.degrees(math.atan2(float(-right[1]), float(up[1])))
    return pitch_deg, roll_deg, heading_deg


def wind_vector_mps(speed_kts: float, direction_from_deg: float) -> np.ndarray:
    """Convert meteorological wind (FROM direction_deg, speed in knots) to world velocity (m/s)."""
    speed_mps = max(0.0, speed_kts) * config.KNOTS_TO_MPS
    rad = math.radians(direction_from_deg)
    # Wind FROM North (0 deg) blows South (+Z); FROM East (90 deg) blows West (-X).
    return np.array([-math.sin(rad) * speed_mps, 0.0, math.cos(rad) * speed_mps], dtype=np.float64)


def _on_runway(x: float, z: float, airport_code: str) -> bool:
    """True if (x, z) is on the paved runway of the given airport."""
    if not airport_code:
        return False
    ap = world.airport_by_code(airport_code)
    return abs(x - ap.x) <= config.RUNWAY_WIDTH * 0.5 and -config.RUNWAY_LENGTH <= z - ap.z <= 0.0


def _ring_axis(heading_deg: float) -> np.ndarray:
    """Unit vector a ring faces along: the horizontal direction of flight for its heading."""
    rad = math.radians(heading_deg)
    return np.array([math.sin(rad), 0.0, -math.cos(rad)], dtype=np.float64)


@dataclass
class ControlInputs:
    """Normalized flight control inputs for one physics step."""

    pitch: float = 0.0  # -1 (nose down) to +1 (nose up)
    roll: float = 0.0  # -1 (left) to +1 (right)
    yaw: float = 0.0  # -1 (left) to +1 (right)
    throttle_delta: float = 0.0  # -1 to +1 slew rate multiplier
    throttle_direct: Optional[float] = None  # Optional absolute throttle (0..1) from joystick
    brakes: bool = False
    trim_delta: float = 0.0  # -1 (nose-down trim) to +1 (nose-up trim) slew rate multiplier
    trim_direct: Optional[float] = None  # Optional absolute trim setting (-1..1), e.g. auto-trim


@dataclass
class LandingScorecard:
    """Evaluation summary displayed when coming to a stop or crashing."""

    grade: str  # "S", "A", "B", "C", or "Crash"
    crash_reason: str
    touchdown_vs_fpm: float
    centerline_offset_m: float
    touchdown_dist_from_threshold_m: float
    zone_accuracy: str
    on_runway: bool
    airport: str = ""


@dataclass
class AircraftState:
    """Full 6-DOF aircraft state and derived telemetry."""

    pos: np.ndarray = field(default_factory=lambda: np.array([0.0, config.GEAR_DOWN_HEIGHT, -80.0]))
    vel: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=np.float64))
    quat: np.ndarray = field(default_factory=lambda: np.array([1.0, 0.0, 0.0, 0.0]))
    ang_vel: np.ndarray = field(default_factory=lambda: np.zeros(3, dtype=np.float64))  # (p, q, r) rad/s

    throttle: float = 0.0
    gear_down: bool = True
    gear_pos: float = 1.0  # 0.0 retracted .. 1.0 extended
    flaps_idx: int = 0
    brakes: bool = False
    pitch_trim: float = 0.0  # -1 (full nose-down) .. +1 (full nose-up)

    on_ground: bool = True
    was_airborne: bool = False
    has_taken_off: bool = False
    suspension_compression: float = 0.0

    crashed: bool = False
    crash_reason: str = ""

    touchdown_recorded: bool = False
    touchdown_vs_fpm: float = 0.0
    touchdown_offset_m: float = 0.0
    touchdown_z_m: float = 0.0
    touchdown_on_runway: bool = False
    touchdown_airport: str = ""
    stop_timer: float = 0.0
    scorecard: Optional[LandingScorecard] = None

    # Derived telemetry
    ias_kts: float = 0.0
    tas_kts: float = 0.0
    ground_speed_kts: float = 0.0
    altitude_ft: float = 0.0
    agl_ft: float = 0.0
    vs_fpm: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    heading_deg: float = 0.0
    aoa_deg: float = 0.0
    sideslip_deg: float = 0.0
    stall_warning: bool = False
    stall_speed_kts: float = 48.0
    stall_aoa_deg: float = config.STALL_AOA_DEG
    air_density: float = config.AIR_DENSITY_SEA_LEVEL
    g_load: float = 1.0

    # Control surface visual deflections (-1..+1)
    aileron_deflection: float = 0.0
    elevator_deflection: float = 0.0
    rudder_deflection: float = 0.0

    # Events consumed by audio/HUD
    touchdown_pulse: bool = False
    waypoints_passed: set[int] = field(default_factory=set)

    @property
    def flaps_deg(self) -> int:
        return config.FLAP_ANGLES_DEG[self.flaps_idx]


class FlightPhysics:
    """Fixed-timestep 6-DOF flight dynamics engine."""

    def __init__(self) -> None:
        self.ac: AircraftType = TRAINER
        self.state = AircraftState()
        self.wind_speed_kts: float = config.DEFAULT_WIND_SPEED_KTS
        self.wind_dir_deg: float = config.DEFAULT_WIND_DIR_DEG
        self.auto_coordination: bool = True
        self.mode: str = "free_flight"
        self.rings: list = list(config.WAYPOINT_RINGS)  # active waypoint rings
        self.start_airport: world.Airport = world.AIRPORTS[0]
        self.route: Optional[world.Route] = None
        self.reset_free_flight()

    def reset_free_flight(self, apply_default_wind: bool = True) -> None:
        """Reset aircraft to Runway 36 threshold for takeoff.

        With apply_default_wind the Free Flight wind from config.py is applied as well;
        a plain restart keeps whatever wind the pilot set in the settings overlay.
        """
        if self.mode != "route":
            self.mode = "free_flight"
            self.rings = list(config.WAYPOINT_RINGS)
            self.start_airport = world.AIRPORTS[0]
        if apply_default_wind:
            self.wind_speed_kts = config.DEFAULT_WIND_SPEED_KTS
            self.wind_dir_deg = config.DEFAULT_WIND_DIR_DEG
        ap = self.start_airport
        s = AircraftState(
            pos=np.array([ap.x, config.GEAR_DOWN_HEIGHT, ap.z - 80.0], dtype=np.float64),
            vel=np.zeros(3, dtype=np.float64),
            quat=quat_from_euler(0.0, 0.0, 0.0),
            ang_vel=np.zeros(3, dtype=np.float64),
            throttle=0.0,
            gear_down=True,
            gear_pos=1.0,
            flaps_idx=0,
            pitch_trim=self.ac.TAKEOFF_PITCH_TRIM,
            on_ground=True,
            was_airborne=False,
            has_taken_off=False,
        )
        self.state = s
        self._update_telemetry(np.array([0.0, config.GRAVITY, 0.0]))

    def reset_final_approach(self, apply_default_wind: bool = True) -> None:
        """Reset aircraft 3 NM out at 1,500 ft MSL aligned with Runway 36.

        The challenge's crosswind from config.py is applied unless apply_default_wind is False
        (used by a restart, so the pilot's own wind settings survive).
        """
        self.mode = "final_approach"
        self.route = None
        self.rings = list(config.WAYPOINT_RINGS)
        self.start_airport = world.AIRPORTS[0]
        if apply_default_wind:
            self.wind_speed_kts = config.APPROACH_WIND_SPEED_KTS
            self.wind_dir_deg = config.APPROACH_WIND_DIR_DEG
        dist_m = config.APPROACH_DISTANCE_NM * config.NM_TO_METERS
        alt_m = config.APPROACH_ALT_FT * config.FEET_TO_METERS
        speed_mps = self.ac.APPROACH_INITIAL_SPEED_KTS * config.KNOTS_TO_MPS

        # Slight nose-up pitch for stabilized 15-deg-flap approach
        init_pitch = 2.0
        s = AircraftState(
            pos=np.array([0.0, alt_m, dist_m], dtype=np.float64),
            vel=np.array([0.0, -2.5, -speed_mps], dtype=np.float64),
            quat=quat_from_euler(init_pitch, 0.0, 0.0),
            ang_vel=np.zeros(3, dtype=np.float64),
            throttle=self.ac.APPROACH_INITIAL_THROTTLE,
            gear_down=True,
            gear_pos=1.0,
            flaps_idx=config.APPROACH_INITIAL_FLAPS_IDX,
            pitch_trim=self.ac.APPROACH_PITCH_TRIM,
            on_ground=False,
            was_airborne=True,
            has_taken_off=True,
        )
        self.state = s
        self._update_telemetry(np.array([0.0, config.GRAVITY, 0.0]))

    def start_free_flight(self) -> None:
        """Free Flight from Skyline Field with the home waypoint circuit."""
        self.mode = "free_flight"
        self.route = None
        self.reset_free_flight()

    def start_route(self, route: "world.Route") -> None:
        """Take off from the route's origin and follow its rings to the destination."""
        self.mode = "route"
        self.route = route
        self.rings = list(route.rings)
        self.start_airport = world.airport_by_code(route.origin)
        self.reset_free_flight()

    def reset_current_mode(self) -> None:
        """Restart the current mode, keeping the wind the pilot has set."""
        if self.mode == "final_approach":
            self.reset_final_approach(apply_default_wind=False)
        else:
            self.reset_free_flight(apply_default_wind=False)

    def trim_for_current_aoa(self) -> float:
        """Trim setting that makes the current angle of attack the hands-off equilibrium."""
        aoa_rad = math.radians(self.state.aoa_deg)
        return _clamp(self.ac.AOA_PITCH_STABILITY * aoa_rad / self.ac.PITCH_AUTHORITY, -1.0, 1.0)

    def toggle_gear(self) -> None:
        if not self.state.on_ground and not self.state.crashed:
            self.state.gear_down = not self.state.gear_down

    def cycle_flaps(self) -> None:
        if not self.state.crashed:
            self.state.flaps_idx = (self.state.flaps_idx + 1) % len(config.FLAP_ANGLES_DEG)

    def _compute_lift_drag(self, aoa_rad: float, flaps_deg: int, gear_pos: float, airbrake: bool) -> tuple[float, float]:
        aoa_deg = math.degrees(aoa_rad)
        stall_deg = self.ac.STALL_AOA_DEG
        post_deg = self.ac.POST_STALL_AOA_DEG

        cl_linear = self.ac.CL_0 + self.ac.CL_ALPHA * aoa_rad + self.ac.FLAP_CL_PER_DEG * flaps_deg

        # Smooth stall drop-off above 18 deg AoA (symmetric for negative stall as well)
        abs_aoa = abs(aoa_deg)
        stall_extra_drag = 0.0
        if abs_aoa <= stall_deg:
            cl = cl_linear
        elif abs_aoa < post_deg:
            t = (abs_aoa - stall_deg) / (post_deg - stall_deg)
            s = t * t * (3.0 - 2.0 * t)
            target_cl = math.copysign(self.ac.POST_STALL_CL, aoa_deg)
            cl = cl_linear * (1.0 - s) + target_cl * s
            stall_extra_drag = self.ac.STALL_DRAG_COEFF * s
        else:
            cl = math.copysign(self.ac.POST_STALL_CL, aoa_deg) * math.cos(math.radians(min(abs_aoa - post_deg, 60.0)))
            stall_extra_drag = self.ac.STALL_DRAG_COEFF

        cd_parasitic = (
            self.ac.CD_0
            + self.ac.FLAP_CD_PER_DEG * flaps_deg
            + self.ac.CD_GEAR * gear_pos
            + (self.ac.CD_AIRBRAKE if airbrake else 0.0)
        )
        cd_induced = self.ac.INDUCED_DRAG_K * (cl * cl)
        cd = cd_parasitic + cd_induced + stall_extra_drag
        return cl, cd

    def _compute_stall_speed_kts(self, flaps_deg: int, rho: float) -> float:
        stall_rad = math.radians(self.ac.STALL_AOA_DEG)
        cl_max = self.ac.CL_0 + self.ac.CL_ALPHA * stall_rad + self.ac.FLAP_CL_PER_DEG * flaps_deg
        weight = self.ac.AIRCRAFT_MASS * config.GRAVITY
        v_stall_mps = math.sqrt((2.0 * weight) / max(1e-3, rho * self.ac.WING_AREA * cl_max))
        # Return as IAS in knots
        v_ias_mps = v_stall_mps * math.sqrt(rho / config.AIR_DENSITY_SEA_LEVEL)
        return v_ias_mps * config.MPS_TO_KNOTS

    def _evaluate_landing(self) -> LandingScorecard:
        s = self.state
        if s.crashed:
            return LandingScorecard(
                grade="Crash",
                crash_reason=s.crash_reason,
                touchdown_vs_fpm=s.touchdown_vs_fpm,
                centerline_offset_m=s.touchdown_offset_m,
                touchdown_dist_from_threshold_m=-s.touchdown_z_m,
                zone_accuracy="CRASH",
                on_runway=False,
                airport=s.touchdown_airport,
            )

        abs_offset = abs(s.touchdown_offset_m)
        dist_from_thresh = -s.touchdown_z_m
        vs_abs = abs(s.touchdown_vs_fpm)

        # Check final stopped position on the same runway as well
        stopped_on_runway = _on_runway(float(s.pos[0]), float(s.pos[2]), s.touchdown_airport)

        if not s.touchdown_on_runway:
            zone_str = "OFF RUNWAY"
        elif dist_from_thresh < -config.TOUCHDOWN_ZONE_START_Z:
            zone_str = f"SHORT ({dist_from_thresh:.0f} m)"
        elif dist_from_thresh > -config.TOUCHDOWN_ZONE_END_Z:
            zone_str = f"LONG ({dist_from_thresh:.0f} m)"
        else:
            aim_err = dist_from_thresh - (-config.IDEAL_TOUCHDOWN_Z)
            zone_str = f"IN ZONE ({aim_err:+.0f} m)"

        in_zone = (
            s.touchdown_on_runway
            and -config.TOUCHDOWN_ZONE_START_Z <= dist_from_thresh <= -config.TOUCHDOWN_ZONE_END_Z
        )

        if stopped_on_runway and in_zone and abs_offset <= 3.5 and vs_abs <= 190.0:
            grade = "S"
        elif stopped_on_runway and s.touchdown_on_runway and abs_offset <= 7.0 and vs_abs <= 340.0:
            grade = "A"
        elif stopped_on_runway and s.touchdown_on_runway and abs_offset <= 14.0 and vs_abs <= 580.0:
            grade = "B"
        else:
            grade = "C"

        return LandingScorecard(
            grade=grade,
            crash_reason="",
            touchdown_vs_fpm=s.touchdown_vs_fpm,
            centerline_offset_m=s.touchdown_offset_m,
            touchdown_dist_from_threshold_m=dist_from_thresh,
            zone_accuracy=zone_str,
            on_runway=stopped_on_runway and s.touchdown_on_runway,
            airport=s.touchdown_airport,
        )

    def step(self, dt: float, controls: ControlInputs) -> None:
        """Advance simulation by fixed timestep dt (seconds)."""
        s = self.state
        s.touchdown_pulse = False

        if s.crashed:
            # Allow crashed plane to sit still
            s.vel[:] = 0.0
            s.ang_vel[:] = 0.0
            self._update_telemetry(np.zeros(3))
            return

        # 1. Throttle & gear animation
        if controls.throttle_direct is not None:
            s.throttle = _clamp(controls.throttle_direct, 0.0, 1.0)
        else:
            s.throttle = _clamp(s.throttle + controls.throttle_delta * self.ac.THROTTLE_SLEW_RATE * dt, 0.0, 1.0)

        if controls.trim_direct is not None:
            s.pitch_trim = _clamp(controls.trim_direct, -1.0, 1.0)
        else:
            s.pitch_trim = _clamp(s.pitch_trim + controls.trim_delta * config.TRIM_SLEW_RATE * dt, -1.0, 1.0)

        s.brakes = controls.brakes
        gear_target = 1.0 if s.gear_down else 0.0
        if abs(s.gear_pos - gear_target) > 1e-4:
            step_g = dt / config.GEAR_TRANSITION_TIME
            if s.gear_pos < gear_target:
                s.gear_pos = min(1.0, s.gear_pos + step_g)
            else:
                s.gear_pos = max(0.0, s.gear_pos - step_g)

        # Visual control surface deflections
        s.elevator_deflection += (controls.pitch - s.elevator_deflection) * min(1.0, 12.0 * dt)
        s.aileron_deflection += (controls.roll - s.aileron_deflection) * min(1.0, 12.0 * dt)

        # 2. Orientation axes in world space
        R_wb = quat_to_matrix(s.quat)
        right = R_wb[:, 0]
        up = R_wb[:, 1]
        fwd = -R_wb[:, 2]

        # 3. Air-relative velocity, density, AoA, sideslip
        rho = air_density_at_altitude(float(s.pos[1]))
        s.air_density = rho
        v_wind = wind_vector_mps(self.wind_speed_kts, self.wind_dir_deg)
        v_air = s.vel - v_wind
        tas = float(np.linalg.norm(v_air))

        v_body = R_wb.T @ v_air
        u_fwd = float(-v_body[2])  # forward airspeed along nose
        v_lat = float(v_body[0])   # sideslip (+ right)
        w_up = float(v_body[1])    # normal airflow (+ dorsal)

        if tas > 1.0:
            aoa_rad = math.atan2(-w_up, max(0.5, abs(u_fwd)) if u_fwd >= 0 else -0.5)
            if u_fwd < 0.0:
                aoa_rad = math.atan2(-w_up, u_fwd)
            beta_rad = math.atan2(v_lat, max(1.0, tas))
        else:
            aoa_rad = 0.0
            beta_rad = 0.0

        # 4. Aerodynamic forces
        q_dyn = 0.5 * rho * tas * tas
        cl, cd = self._compute_lift_drag(aoa_rad, s.flaps_deg, s.gear_pos, s.brakes and not s.on_ground)

        if tas > 0.5:
            v_air_dir = v_air / tas
            lift_dir = np.cross(right, v_air_dir)
            lift_norm = float(np.linalg.norm(lift_dir))
            if lift_norm > 1e-6:
                lift_dir = lift_dir / lift_norm
            else:
                lift_dir = up
            lift_force = (q_dyn * self.ac.WING_AREA * cl) * lift_dir
            drag_force = (-q_dyn * self.ac.WING_AREA * cd) * v_air_dir
            side_force = (-q_dyn * self.ac.WING_AREA * self.ac.CY_BETA * beta_rad) * right
        else:
            lift_force = np.zeros(3)
            drag_force = np.zeros(3)
            side_force = np.zeros(3)

        # 5. Thrust (scales gently with air density) & Gravity
        thrust_mag = s.throttle * self.ac.MAX_THRUST * (rho / config.AIR_DENSITY_SEA_LEVEL) ** 0.7
        thrust_force = thrust_mag * fwd
        gravity_force = np.array([0.0, -self.ac.AIRCRAFT_MASS * config.GRAVITY, 0.0], dtype=np.float64)

        total_force = thrust_force + lift_force + drag_force + side_force + gravity_force

        # 6. Ground interaction, suspension, friction, and crash detection
        effective_height = config.BELLY_HEIGHT + s.gear_pos * (config.GEAR_DOWN_HEIGHT - config.BELLY_HEIGHT)
        ground_y = terrain_height(float(s.pos[0]), float(s.pos[2]))
        clearance = float(s.pos[1]) - (ground_y + effective_height)

        prev_on_ground = s.on_ground
        pitch_deg, roll_deg, heading_deg = extract_attitude(R_wb)

        if clearance <= 0.0:
            s.on_ground = True
            penetration = -clearance

            # Evaluate touchdown on transition from air to ground
            if not prev_on_ground and s.was_airborne:
                impact_vs = float(s.vel[1])
                if s.gear_pos < 0.7:
                    s.crashed = True
                    s.crash_reason = "GEAR UP LANDING"
                elif impact_vs < config.CRASH_DESCENT_RATE_MPS:
                    s.crashed = True
                    s.crash_reason = f"HARD LANDING ({impact_vs * config.MPS_TO_FPM:.0f} fpm)"
                elif abs(roll_deg) > config.CRASH_MAX_ROLL_DEG:
                    s.crashed = True
                    s.crash_reason = f"EXCESSIVE BANK ON IMPACT ({roll_deg:+.1f}°)"
                elif abs(pitch_deg) > config.CRASH_MAX_PITCH_DEG:
                    s.crashed = True
                    s.crash_reason = f"EXCESSIVE PITCH ON IMPACT ({pitch_deg:+.1f}°)"

                ap = world.nearest_airport(float(s.pos[0]), float(s.pos[2]))
                s.touchdown_airport = ap.code
                s.touchdown_vs_fpm = impact_vs * config.MPS_TO_FPM
                s.touchdown_offset_m = float(s.pos[0]) - ap.x
                s.touchdown_z_m = float(s.pos[2]) - ap.z
                s.touchdown_on_runway = _on_runway(float(s.pos[0]), float(s.pos[2]), ap.code)
                s.touchdown_recorded = True
                s.touchdown_pulse = True

                if s.crashed:
                    s.scorecard = self._evaluate_landing()
                    s.vel[:] = 0.0
                    s.ang_vel[:] = 0.0
                    self._update_telemetry(np.zeros(3))
                    return

            comp = min(penetration, config.SUSPENSION_MAX_COMP)
            s.suspension_compression = comp
            normal_force = max(0.0, config.SUSPENSION_SPRING * comp - config.SUSPENSION_DAMPER * float(s.vel[1]))
            total_force[1] += normal_force

            # Tire rolling friction, braking & lateral grip in ground XZ plane
            fwd_xz = np.array([fwd[0], 0.0, fwd[2]], dtype=np.float64)
            fn = float(np.linalg.norm(fwd_xz))
            if fn > 1e-6:
                fwd_xz /= fn
            else:
                fwd_xz = np.array([0.0, 0.0, -1.0])
            right_xz = np.array([-fwd_xz[2], 0.0, fwd_xz[0]], dtype=np.float64)

            vel_xz = np.array([s.vel[0], 0.0, s.vel[2]], dtype=np.float64)
            v_fwd_gnd = float(np.dot(vel_xz, fwd_xz))
            v_lat_gnd = float(np.dot(vel_xz, right_xz))

            # Lateral tire grip
            lat_accel = -v_lat_gnd * config.LATERAL_TIRE_GRIP
            total_force += self.ac.AIRCRAFT_MASS * lat_accel * right_xz

            # Longitudinal rolling/braking friction
            mu = config.WHEEL_BRAKE_FRICTION if s.brakes else config.WHEEL_ROLLING_FRICTION
            max_fric_force = mu * normal_force
            if abs(v_fwd_gnd) > 0.05:
                fric_dir = -math.copysign(1.0, v_fwd_gnd)
                # Cap friction so it doesn't reverse speed in one tick
                max_stop_force = self.ac.AIRCRAFT_MASS * abs(v_fwd_gnd) / dt
                fric_mag = min(max_fric_force, max_stop_force)
                total_force += (fric_dir * fric_mag) * fwd_xz
            else:
                # Static hold when stopped and thrust < static friction
                fwd_net = float(np.dot(total_force, fwd_xz))
                if abs(fwd_net) < max_fric_force:
                    total_force -= fwd_net * fwd_xz
                    s.vel[0] *= 0.5
                    s.vel[2] *= 0.5
        else:
            s.on_ground = False
            s.suspension_compression = 0.0
            if clearance > 0.8:
                s.was_airborne = True
                s.has_taken_off = True

        # 7. Integrate linear velocity & position
        accel = total_force / self.ac.AIRCRAFT_MASS
        s.vel += accel * dt
        s.pos += s.vel * dt

        # Clamp hard ground bottom-out after integration
        new_ground_y = terrain_height(float(s.pos[0]), float(s.pos[2]))
        min_y = new_ground_y + effective_height - config.SUSPENSION_MAX_COMP
        if s.pos[1] < min_y:
            s.pos[1] = min_y
            if s.vel[1] < 0.0:
                s.vel[1] = 0.0

        # 8. Angular dynamics (Pitch, Roll, Yaw)
        air_factor = _clamp(tas / self.ac.REF_AIRSPEED_MPS, config.MIN_CONTROL_AIR_FACTOR, config.MAX_CONTROL_AIR_FACTOR)

        yaw_cmd = controls.yaw
        if self.auto_coordination and not s.on_ground:
            yaw_cmd = _clamp(yaw_cmd + controls.roll * config.AUTO_COORD_RUDDER_GAIN, -1.0, 1.0)
        s.rudder_deflection += (yaw_cmd - s.rudder_deflection) * min(1.0, 12.0 * dt)

        p, q, r = s.ang_vel

        # Stall nose-drop moment above critical AoA
        stall_nose_drop = 0.0
        aoa_deg = math.degrees(aoa_rad)
        if not s.on_ground and abs(aoa_deg) > self.ac.STALL_AOA_DEG:
            excess = _clamp((abs(aoa_deg) - self.ac.STALL_AOA_DEG) / 12.0, 0.0, 1.0)
            stall_nose_drop = -math.copysign(self.ac.STALL_NOSE_DROP_GAIN * excess, aoa_deg)

        p_dot = (
            controls.roll * self.ac.ROLL_AUTHORITY * air_factor
            - self.ac.ROLL_DAMPING * air_factor * p
            - self.ac.DIHEDRAL_STABILITY * beta_rad * air_factor
        )
        # Elevator trim adds a steady pitch moment, so the aircraft holds an angle of attack
        # (and therefore a speed) hands-off instead of nosing over when the stick is released.
        q_dot = (
            _clamp(controls.pitch + s.pitch_trim, -1.0, 1.0) * self.ac.PITCH_AUTHORITY * air_factor
            - self.ac.PITCH_DAMPING * air_factor * q
            - self.ac.AOA_PITCH_STABILITY * aoa_rad * air_factor
            + stall_nose_drop
        )
        adverse_yaw = 0.0 if self.auto_coordination else -controls.roll * config.ADVERSE_YAW_GAIN * air_factor
        r_dot = (
            yaw_cmd * self.ac.YAW_AUTHORITY * air_factor
            - self.ac.YAW_DAMPING * air_factor * r
            + self.ac.WEATHERCOCK_STABILITY * beta_rad * air_factor
            + adverse_yaw
        )

        # Ground gear constraints on attitude & nosewheel steering
        if s.on_ground:
            roll_rad = math.radians(roll_deg)
            pitch_rad = math.radians(pitch_deg)
            p_dot += -22.0 * roll_rad - 7.5 * p
            if pitch_deg < -1.5:
                q_dot += -28.0 * (pitch_rad + math.radians(1.5)) - 8.0 * q
            elif abs(controls.pitch) < 0.05:
                q_dot += -10.0 * pitch_rad - 5.0 * q
            elif pitch_deg > 14.0:
                q_dot += -24.0 * (pitch_rad - math.radians(14.0)) - 7.0 * q

            # Nosewheel steering proportional to forward ground speed
            gnd_speed = math.hypot(s.vel[0], s.vel[2])
            steer_factor = _clamp(gnd_speed / 10.0, 0.0, 1.0)
            steer_cmd = yaw_cmd + (0.35 * controls.roll if self.auto_coordination else 0.0)
            target_r = _clamp(steer_cmd, -1.0, 1.0) * config.NOSEWHEEL_STEER_RATE * steer_factor
            r_dot += (target_r - r) * 8.0

        p += p_dot * dt
        q += q_dot * dt
        r += r_dot * dt
        s.ang_vel = np.array([p, q, r], dtype=np.float64)

        # Integrate quaternion: body omega = (q around +X, -r around +Y, -p around +Z)
        omega_body = np.array([q, -r, -p], dtype=np.float64)
        angle = float(np.linalg.norm(omega_body)) * dt
        if angle > 1e-9:
            dq = quat_from_axis_angle(omega_body, angle)
            s.quat = quat_normalize(quat_multiply(s.quat, dq))

        # 9. Waypoint ring pass-through check: the aircraft must cross the ring's plane
        #    (in either direction) inside its radius during this step.
        prev_pos = s.pos - s.vel * dt
        for idx, (wx, wy, wz, wh, wrad) in enumerate(self.rings):
            if idx in s.waypoints_passed:
                continue
            centre = np.array([wx, wy, wz], dtype=np.float64)
            axis = _ring_axis(wh)
            d0 = float(np.dot(prev_pos - centre, axis))
            d1 = float(np.dot(s.pos - centre, axis))
            if (d0 <= 0.0 < d1) or (d1 <= 0.0 < d0):
                frac = d0 / (d0 - d1)
                cross_pt = prev_pos + (s.pos - prev_pos) * frac
                if float(np.linalg.norm(cross_pt - centre)) <= wrad * config.WAYPOINT_CAPTURE_SCALE:
                    s.waypoints_passed.add(idx)

        # 10. Telemetry & Landing Scorecard trigger when stopped after flight
        self._update_telemetry(accel - np.array([0.0, -config.GRAVITY, 0.0]))

        gnd_spd = math.hypot(s.vel[0], s.vel[2])
        if s.touchdown_recorded and s.on_ground and gnd_spd < 0.75 and s.throttle < 0.08:
            s.stop_timer += dt
            if s.stop_timer >= 0.45 and s.scorecard is None:
                s.scorecard = self._evaluate_landing()
        else:
            s.stop_timer = 0.0

    def _update_telemetry(self, specific_force: np.ndarray) -> None:
        s = self.state
        R_wb = quat_to_matrix(s.quat)
        up = R_wb[:, 1]
        v_wind = wind_vector_mps(self.wind_speed_kts, self.wind_dir_deg)
        v_air = s.vel - v_wind
        tas_mps = float(np.linalg.norm(v_air))
        rho = air_density_at_altitude(float(s.pos[1]))
        ias_mps = tas_mps * math.sqrt(rho / config.AIR_DENSITY_SEA_LEVEL)

        s.air_density = rho
        s.tas_kts = tas_mps * config.MPS_TO_KNOTS
        s.ias_kts = ias_mps * config.MPS_TO_KNOTS
        s.ground_speed_kts = math.hypot(s.vel[0], s.vel[2]) * config.MPS_TO_KNOTS
        s.altitude_ft = float(s.pos[1]) * config.METERS_TO_FEET
        gnd_y = terrain_height(float(s.pos[0]), float(s.pos[2]))
        s.agl_ft = max(0.0, (float(s.pos[1]) - gnd_y) * config.METERS_TO_FEET)
        s.vs_fpm = float(s.vel[1]) * config.MPS_TO_FPM

        s.pitch_deg, s.roll_deg, s.heading_deg = extract_attitude(R_wb)

        v_body = R_wb.T @ v_air
        u_fwd = float(-v_body[2])
        v_lat = float(v_body[0])
        w_up = float(v_body[1])
        if tas_mps > 1.0:
            s.aoa_deg = math.degrees(math.atan2(-w_up, max(0.5, u_fwd) if u_fwd >= 0 else u_fwd))
            s.sideslip_deg = math.degrees(math.atan2(v_lat, max(1.0, tas_mps)))
        else:
            s.aoa_deg = 0.0
            s.sideslip_deg = 0.0

        s.stall_speed_kts = self._compute_stall_speed_kts(s.flaps_deg, rho)
        s.stall_aoa_deg = self.ac.STALL_AOA_DEG
        s.stall_warning = (
            not s.on_ground
            and not s.crashed
            and (abs(s.aoa_deg) >= self.ac.STALL_AOA_DEG * 0.86 or s.ias_kts < s.stall_speed_kts * 1.05)
        )
        s.g_load = float(np.dot(specific_force, up)) / config.GRAVITY
