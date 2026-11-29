"""Configuration and tunable constants for the 3D Flight Simulator."""

# ---------------------------------------------------------------------------
# Display & Simulation Timing
# ---------------------------------------------------------------------------
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
WINDOW_TITLE = "Skyline 3D Flight Simulator"
TARGET_FPS = 60
MAX_FPS = 240  # frame cap used only when vsync is unavailable
PHYSICS_HZ = 60
PHYSICS_DT = 1.0 / PHYSICS_HZ

FOV_DEG = 62.0
NEAR_CLIP = 0.5
FAR_CLIP = 60000.0
FOG_START = 7000.0  # haze begins (m)
FOG_END = 42000.0  # fully hazed out (m)

# World detail
GROUND_DETAIL_TILE_M = 1600.0  # one repeat of the field-patchwork ground texture
GROUND_FINE_TILE_M = 150.0  # one repeat of the fine ground speckle (gives height cues)
TERRAIN_GRID = (340, 364)  # terrain mesh vertices (x, z) over the whole map
TREE_CANDIDATES = 90000  # random tree spots tried; about a third end up as trees
CLOUD_COUNT = 90
CAR_SPACING_M = 90.0  # one car per this many metres of lane
PEDESTRIAN_SPACING_M = 35.0
TRAFFIC_DRAW_DIST = 2500.0  # cars are drawn within this distance of the camera...
MAX_CARS_DRAWN = 450  # ...but only the nearest ones, to keep the frame rate up
TRAFFIC_MAX_CAMERA_AGL = 1500.0  # cars are too small to see from higher up
PEOPLE_DRAW_DIST = 600.0
MAX_PEOPLE_DRAWN = 250
PEOPLE_MAX_CAMERA_AGL = 400.0

# ---------------------------------------------------------------------------
# Unit Conversions
# ---------------------------------------------------------------------------
MPS_TO_KNOTS = 1.94384449
KNOTS_TO_MPS = 1.0 / MPS_TO_KNOTS
METERS_TO_FEET = 3.2808399
FEET_TO_METERS = 1.0 / METERS_TO_FEET
MPS_TO_FPM = 196.850394
NM_TO_METERS = 1852.0

# ---------------------------------------------------------------------------
# Environment & Atmosphere
# ---------------------------------------------------------------------------
GRAVITY = 9.81  # m/s^2
AIR_DENSITY_SEA_LEVEL = 1.225  # kg/m^3

# Default wind (Free Flight)
DEFAULT_WIND_SPEED_KTS = 5.0
DEFAULT_WIND_DIR_DEG = 350.0  # Meteorological "from" direction in degrees

# Final Approach Challenge starting conditions
APPROACH_DISTANCE_NM = 3.0
APPROACH_ALT_FT = 1500.0
APPROACH_WIND_SPEED_KTS = 14.0
APPROACH_WIND_DIR_DEG = 280.0  # Crosswind from West-Northwest
APPROACH_INITIAL_SPEED_KTS = 82.0
APPROACH_INITIAL_THROTTLE = 0.38
APPROACH_INITIAL_FLAPS_IDX = 1  # 15 degrees

# ---------------------------------------------------------------------------
# Aircraft Mass, Geometry & Propulsion
# ---------------------------------------------------------------------------
AIRCRAFT_MASS = 1200.0  # kg
WING_AREA = 16.2  # m^2
MAX_THRUST = 4600.0  # N (sea-level static thrust)
THROTTLE_SLEW_RATE = 0.45  # per second (Shift / Ctrl)

# ---------------------------------------------------------------------------
# Aerodynamic Coefficients
# ---------------------------------------------------------------------------
CL_0 = 0.28  # Zero-AoA lift coefficient
CL_ALPHA = 4.6  # Lift curve slope (per radian)
STALL_AOA_DEG = 18.0  # Critical stall AoA (degrees)
POST_STALL_AOA_DEG = 30.0  # Deep stall AoA (degrees)
POST_STALL_CL = 0.42  # Residual lift coefficient in deep stall

FLAP_ANGLES_DEG = (0, 15, 30)
FLAP_CL_PER_DEG = 0.015  # Added CL per degree of flap
FLAP_CD_PER_DEG = 0.0018  # Added parasitic drag per degree of flap

CD_0 = 0.028  # Clean parasitic drag coefficient
CD_GEAR = 0.022  # Landing gear parasitic drag coefficient
CD_AIRBRAKE = 0.065  # Speedbrake/airbrake drag when holding B airborne
INDUCED_DRAG_K = 0.055  # Induced drag factor k in (k * CL^2)
STALL_DRAG_COEFF = 0.78  # Post-stall pressure drag multiplier
CY_BETA = 0.55  # Side-force derivative with sideslip (per radian)

# ---------------------------------------------------------------------------
# Flight Controls & Angular Damping
# ---------------------------------------------------------------------------
REF_AIRSPEED_MPS = 45.0
MIN_CONTROL_AIR_FACTOR = 0.12
MAX_CONTROL_AIR_FACTOR = 1.45

PITCH_AUTHORITY = 1.85
PITCH_DAMPING = 3.20
AOA_PITCH_STABILITY = 5.20
STALL_NOSE_DROP_GAIN = 2.10

ROLL_AUTHORITY = 3.85
ROLL_DAMPING = 3.70
DIHEDRAL_STABILITY = 0.65

YAW_AUTHORITY = 1.65
YAW_DAMPING = 2.45
WEATHERCOCK_STABILITY = 1.75

# Keyboard inputs ramp like a real stick instead of snapping to full deflection
KEY_RAMP_RATE = 3.0  # stick travel per second while a key is held (full deflection in ~0.33 s)
KEY_CENTER_RATE = 6.0  # faster return to centre when the key is released

# Elevator trim: a steady nose-up/down bias added to the pitch input. Hands-off, the aircraft
# settles at the angle of attack where trim balances AOA_PITCH_STABILITY.
TRIM_SLEW_RATE = 0.25  # trim units per second while a trim key is held
TAKEOFF_PITCH_TRIM = 0.15  # trimmed for roughly a 90 kt climb after rotation
APPROACH_PITCH_TRIM = 0.10  # trimmed for the 82 kt Final Approach Challenge start

AUTO_COORD_RUDDER_GAIN = 0.48
ADVERSE_YAW_GAIN = 0.14
NOSEWHEEL_STEER_RATE = 1.25  # rad/s max ground steering rate

# ---------------------------------------------------------------------------
# Landing Gear, Suspension & Crash Detection
# ---------------------------------------------------------------------------
GEAR_DOWN_HEIGHT = 1.65  # m above ground when uncompressed
BELLY_HEIGHT = 0.72  # m above ground with gear retracted
GEAR_TRANSITION_TIME = 1.4  # seconds to extend/retract

SUSPENSION_MAX_COMP = 0.38  # m
SUSPENSION_SPRING = 52000.0  # N/m
SUSPENSION_DAMPER = 11500.0  # N*s/m

WHEEL_ROLLING_FRICTION = 0.020
WHEEL_BRAKE_FRICTION = 0.52
LATERAL_TIRE_GRIP = 7.5  # Ground lateral velocity damping (1/s)

CRASH_DESCENT_RATE_MPS = -6.0  # Crash if vertical speed < -6.0 m/s on ground contact
CRASH_MAX_ROLL_DEG = 25.0
CRASH_MAX_PITCH_DEG = 25.0

# ---------------------------------------------------------------------------
# World, Runway, PAPI & Navigation Waypoints
# ---------------------------------------------------------------------------
RUNWAY_LENGTH = 3000.0  # m (Z = 0 down to Z = -3000, heading 000 North)
RUNWAY_WIDTH = 45.0  # m
TOUCHDOWN_ZONE_START_Z = -80.0
TOUCHDOWN_ZONE_END_Z = -680.0
IDEAL_TOUCHDOWN_Z = -300.0

AIRPORT_FLAT_HALF_X = 480.0
AIRPORT_FLAT_Z_MIN = -3600.0
AIRPORT_FLAT_Z_MAX = 480.0

PAPI_X = -34.0
PAPI_Z = -300.0
PAPI_GLIDESLOPE_DEG = 3.0
PAPI_LIGHT_ANGLES_DEG = (2.50, 2.83, 3.17, 3.50)

TOWER_POS = (115.0, 28.0, -900.0)  # relative to each runway threshold

# Sky waypoint rings: (x, y, z, heading_deg, radius). A ring counts when the aircraft
# crosses its plane within radius * WAYPOINT_CAPTURE_SCALE of the centre.
# The last two rings sit on the 3-degree glideslope to Runway 36.
WAYPOINT_CAPTURE_SCALE = 1.15
WAYPOINT_RINGS = (
    (0.0, 180.0, -3400.0, 0.0, 48.0),
    (550.0, 320.0, -4500.0, 40.0, 48.0),
    (1650.0, 420.0, -3900.0, 120.0, 48.0),
    (2100.0, 450.0, -2000.0, 180.0, 48.0),
    (1950.0, 430.0, 200.0, 195.0, 48.0),
    (1300.0, 290.0, 4700.0, 200.0, 48.0),
    (0.0, 200.0, 3400.0, 355.0, 48.0),
    (0.0, 118.0, 1900.0, 0.0, 48.0),
)

# ---------------------------------------------------------------------------
# Camera
# ---------------------------------------------------------------------------
CAMERA_MODES = ("Chase Cam", "Cockpit", "Tower/Free Orbit")
CHASE_DISTANCE = 15.5
CHASE_HEIGHT = 3.6
CHASE_POS_STIFFNESS = 8.0
CHASE_LOOK_STIFFNESS = 11.0

# ---------------------------------------------------------------------------
# HUD & Audio
# ---------------------------------------------------------------------------
HUD_COLOR = (50, 255, 115)
HUD_DIM_COLOR = (30, 165, 75)
HUD_WARN_COLOR = (255, 195, 45)
HUD_ALERT_COLOR = (255, 65, 65)

AUDIO_SAMPLE_RATE = 44100
