"""Flyable aircraft types: physics tuning and which procedural model to draw.

Each field matches the constant of the same name in config.py; the trainer uses exactly
the config.py values, and the others override what makes them feel different.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import config


@dataclass(frozen=True)
class AircraftType:
    name: str
    description: str
    model: str  # "trainer" | "aerobatic" | "jet"

    AIRCRAFT_MASS: float = config.AIRCRAFT_MASS
    WING_AREA: float = config.WING_AREA
    MAX_THRUST: float = config.MAX_THRUST
    THROTTLE_SLEW_RATE: float = config.THROTTLE_SLEW_RATE

    CL_0: float = config.CL_0
    CL_ALPHA: float = config.CL_ALPHA
    STALL_AOA_DEG: float = config.STALL_AOA_DEG
    POST_STALL_AOA_DEG: float = config.POST_STALL_AOA_DEG
    POST_STALL_CL: float = config.POST_STALL_CL
    FLAP_CL_PER_DEG: float = config.FLAP_CL_PER_DEG
    FLAP_CD_PER_DEG: float = config.FLAP_CD_PER_DEG
    CD_0: float = config.CD_0
    CD_GEAR: float = config.CD_GEAR
    CD_AIRBRAKE: float = config.CD_AIRBRAKE
    INDUCED_DRAG_K: float = config.INDUCED_DRAG_K
    STALL_DRAG_COEFF: float = config.STALL_DRAG_COEFF
    CY_BETA: float = config.CY_BETA

    REF_AIRSPEED_MPS: float = config.REF_AIRSPEED_MPS
    PITCH_AUTHORITY: float = config.PITCH_AUTHORITY
    PITCH_DAMPING: float = config.PITCH_DAMPING
    AOA_PITCH_STABILITY: float = config.AOA_PITCH_STABILITY
    STALL_NOSE_DROP_GAIN: float = config.STALL_NOSE_DROP_GAIN
    ROLL_AUTHORITY: float = config.ROLL_AUTHORITY
    ROLL_DAMPING: float = config.ROLL_DAMPING
    DIHEDRAL_STABILITY: float = config.DIHEDRAL_STABILITY
    YAW_AUTHORITY: float = config.YAW_AUTHORITY
    YAW_DAMPING: float = config.YAW_DAMPING
    WEATHERCOCK_STABILITY: float = config.WEATHERCOCK_STABILITY

    TAKEOFF_PITCH_TRIM: float = config.TAKEOFF_PITCH_TRIM
    APPROACH_PITCH_TRIM: float = config.APPROACH_PITCH_TRIM
    APPROACH_INITIAL_SPEED_KTS: float = config.APPROACH_INITIAL_SPEED_KTS
    APPROACH_INITIAL_THROTTLE: float = config.APPROACH_INITIAL_THROTTLE


TRAINER = AircraftType(
    name="Trainer",
    description="Forgiving single-prop trainer. Lands slowly; the best plane to learn on.",
    model="trainer",
)

AEROBATIC = replace(
    TRAINER,
    name="Aerobatic",
    description="Light, powerful and twitchy. Rolls three times faster; easy to over-control.",
    model="aerobatic",
    AIRCRAFT_MASS=780.0,
    WING_AREA=11.5,
    MAX_THRUST=5200.0,
    THROTTLE_SLEW_RATE=0.7,
    CL_0=0.12,
    STALL_AOA_DEG=20.0,
    CD_0=0.030,
    INDUCED_DRAG_K=0.062,
    PITCH_AUTHORITY=2.9,
    PITCH_DAMPING=2.6,
    AOA_PITCH_STABILITY=4.0,
    ROLL_AUTHORITY=9.5,
    ROLL_DAMPING=3.2,
    DIHEDRAL_STABILITY=0.25,
    YAW_AUTHORITY=2.4,
    TAKEOFF_PITCH_TRIM=0.18,
    APPROACH_PITCH_TRIM=0.14,
    APPROACH_INITIAL_SPEED_KTS=80.0,
    APPROACH_INITIAL_THROTTLE=0.30,
)

JET = replace(
    TRAINER,
    name="Jet",
    description="Fast twin-engine jet. Climbs hard and cruises near 300 kt; approach at 130 kt.",
    model="jet",
    AIRCRAFT_MASS=5600.0,
    WING_AREA=24.0,
    MAX_THRUST=27000.0,
    THROTTLE_SLEW_RATE=0.35,
    CL_0=0.18,
    CL_ALPHA=4.3,
    STALL_AOA_DEG=17.0,
    FLAP_CL_PER_DEG=0.017,
    CD_0=0.019,
    CD_GEAR=0.018,
    CD_AIRBRAKE=0.09,
    INDUCED_DRAG_K=0.060,
    REF_AIRSPEED_MPS=75.0,
    PITCH_AUTHORITY=1.7,
    PITCH_DAMPING=3.0,
    AOA_PITCH_STABILITY=5.0,
    ROLL_AUTHORITY=4.4,
    ROLL_DAMPING=3.4,
    YAW_AUTHORITY=1.4,
    TAKEOFF_PITCH_TRIM=0.16,
    APPROACH_PITCH_TRIM=0.22,
    APPROACH_INITIAL_SPEED_KTS=135.0,
    APPROACH_INITIAL_THROTTLE=0.45,
)

AIRCRAFT_TYPES: tuple[AircraftType, ...] = (TRAINER, AEROBATIC, JET)
