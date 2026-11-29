"""World layout: airports, cities, lakes, routes, and the procedural terrain height field.

Everything here is generated from fixed seeds, so the world is identical on every run
and the physics and renderer always agree on where the ground is.

Coordinates: +X east, +Y up, -Z north (metres). Every runway points north (heading 360):
its threshold is at the airport's (x, z) and it runs to z - RUNWAY_LENGTH.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

import config


# ---------------------------------------------------------------------------
# Airports, cities and lakes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Airport:
    name: str
    code: str
    x: float  # runway threshold (south end)
    z: float
    city: str


@dataclass(frozen=True)
class City:
    name: str
    x: float  # city centre
    z: float
    radius: float  # built-up radius in metres
    style: str  # "downtown" | "town" | "mountain" | "desert"
    seed: int


AIRPORTS: tuple[Airport, ...] = (
    Airport("Skyline Field", "SKY", 0.0, 0.0, "Skyline"),
    Airport("Harbor City Intl", "HBR", 22000.0, -14000.0, "Harbor City"),
    Airport("Ridgeview Valley", "RDG", -20000.0, -24000.0, "Ridgeview"),
    Airport("Mesa Junction", "MSA", -6000.0, 26000.0, "Mesa Junction"),
)

CITIES: tuple[City, ...] = (
    City("Skyline", -2700.0, -1500.0, 1100.0, "town", 11),
    City("Harbor City", 26200.0, -15200.0, 2300.0, "downtown", 23),
    City("Ridgeview", -16900.0, -25200.0, 1000.0, "mountain", 37),
    City("Mesa Junction", -2600.0, 24600.0, 1300.0, "desert", 41),
)

# Lakes / harbour water: (centre x, centre z, radius x, radius z). Water is at Y = 0.
LAKES: tuple[tuple[float, float, float, float], ...] = (
    (33500.0, -15500.0, 4200.0, 7000.0),  # Harbor City's bay, east of downtown
    (-9000.0, -9000.0, 1800.0, 1100.0),  # small lake on the Skyline-Ridgeview route
)

WATER_COLOR = (0.16, 0.36, 0.52)

# Terrain mesh covers this rectangle
WORLD_X = (-42000.0, 42000.0)
WORLD_Z = (-46000.0, 44000.0)


def _smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _hash_noise(x, z, scale: float, seed: float):
    """Smooth value noise in roughly [-1, 1]; vectorised, deterministic."""
    xs = np.asarray(x, dtype=np.float64) / scale
    zs = np.asarray(z, dtype=np.float64) / scale
    xi = np.floor(xs)
    zi = np.floor(zs)
    xf = xs - xi
    zf = zs - zi

    def h(ix, iz):
        v = np.sin(ix * 127.1 + iz * 311.7 + seed * 74.7) * 43758.5453
        return (v - np.floor(v)) * 2.0 - 1.0

    u = xf * xf * (3.0 - 2.0 * xf)
    w = zf * zf * (3.0 - 2.0 * zf)
    a = h(xi, zi)
    b = h(xi + 1.0, zi)
    c = h(xi, zi + 1.0)
    d = h(xi + 1.0, zi + 1.0)
    return a + (b - a) * u + (c - a) * w + (a - b - c + d) * u * w


def _flatten_mask(xa, za):
    """0 on airport plateaus, city centres and lakes; 1 in open country."""
    m = np.ones_like(xa)
    for ap in AIRPORTS:
        dx = np.maximum(0.0, np.abs(xa - ap.x) - config.AIRPORT_FLAT_HALF_X)
        dz_min = np.maximum(0.0, (ap.z + config.AIRPORT_FLAT_Z_MIN) - za)
        dz_max = np.maximum(0.0, za - (ap.z + config.AIRPORT_FLAT_Z_MAX))
        d = np.hypot(dx, np.maximum(dz_min, dz_max))
        m = np.minimum(m, _smoothstep(d / 750.0))
    for c in CITIES:
        d = np.maximum(0.0, np.hypot(xa - c.x, za - c.z) - c.radius)
        m = np.minimum(m, _smoothstep(d / 900.0))
    for lx, lz, rx, rz in LAKES:
        e = np.sqrt(((xa - lx) / rx) ** 2 + ((za - lz) / rz) ** 2)
        m = np.minimum(m, _smoothstep((e - 1.0) / 0.25))
    return m


def lake_mask(x, z):
    """1 inside a lake, 0 outside (soft edge), for colouring."""
    xa = np.asarray(x, dtype=np.float64)
    za = np.asarray(z, dtype=np.float64)
    m = np.zeros_like(xa)
    for lx, lz, rx, rz in LAKES:
        e = np.sqrt(((xa - lx) / rx) ** 2 + ((za - lz) / rz) ** 2)
        m = np.maximum(m, 1.0 - _smoothstep((e - 0.92) / 0.08))
    return m


def terrain_height(x, z):
    """Terrain elevation (metres MSL) at world (x, z). Accepts scalars or NumPy arrays."""
    is_scalar = np.isscalar(x) and np.isscalar(z)
    xa = np.asarray(x, dtype=np.float64)
    za = np.asarray(z, dtype=np.float64)

    # Rolling farmland hills everywhere
    hills = (
        42.0 * np.sin(xa * 0.0011) * np.cos(za * 0.0010)
        + 26.0 * np.sin(xa * 0.0023 + 1.1) * np.sin(za * 0.0019 + 0.4)
        + 12.0 * np.cos((xa + za) * 0.0038)
        + 22.0 * _hash_noise(xa, za, 1700.0, 3.0)
        + 48.0
    )
    hills = np.maximum(0.0, hills)

    ridges = (
        420.0 * np.abs(np.sin(xa * 0.00055 + 0.7) * np.cos(za * 0.00052 - 0.3))
        + 210.0 * np.abs(np.sin((xa - za) * 0.00095))
        + 95.0 * np.sin(xa * 0.0021) * np.cos(za * 0.0024)
        + 140.0 * _hash_noise(xa, za, 2600.0, 9.0)
    )

    # Mountain ring around Skyline Field (fades out well before the other cities)
    rc = np.hypot(xa, za + 1500.0)
    home_m = _smoothstep((rc - 5000.0) / 5500.0) * _smoothstep((17000.0 - rc) / 4000.0)

    # Ridgeview: high peaks all around the town, with a north-south valley for the runway
    rv = AIRPORTS[2]
    rr = np.hypot(xa - (rv.x + 1500.0), za - (rv.z - 1500.0))
    valley = _smoothstep((np.abs(xa - rv.x) - 1800.0) / 2200.0)
    rv_m = 1.7 * _smoothstep((rr - 3200.0) / 3000.0) * _smoothstep((15000.0 - rr) / 4000.0) * np.maximum(valley, _smoothstep((rr - 9000.0) / 2000.0))

    mountains = (home_m + rv_m) * np.maximum(0.0, ridges + 120.0)

    # Mesa Junction: flat-topped desert mesas
    ms = AIRPORTS[3]
    rm = np.hypot(xa - ms.x, za - (ms.z - 1500.0))
    mesa_zone = _smoothstep((rm - 3500.0) / 1500.0) * _smoothstep((14000.0 - rm) / 3000.0)
    n = _hash_noise(xa, za, 1400.0, 21.0)
    mesas = mesa_zone * 190.0 * _smoothstep((n - 0.15) / 0.08)

    height = _flatten_mask(xa, za) * (hills + mountains + mesas)
    if is_scalar:
        return float(height)
    return height


def nearest_airport(x: float, z: float) -> Airport:
    """Airport whose runway centre is closest to (x, z)."""
    best = AIRPORTS[0]
    best_d = float("inf")
    for ap in AIRPORTS:
        d = math.hypot(x - ap.x, z - (ap.z - config.RUNWAY_LENGTH * 0.5))
        if d < best_d:
            best, best_d = ap, d
    return best


def airport_by_code(code: str) -> Airport:
    for ap in AIRPORTS:
        if ap.code == code:
            return ap
    raise KeyError(code)


# ---------------------------------------------------------------------------
# Routes: city-to-city flights through a chain of rings
# ---------------------------------------------------------------------------
Ring = tuple[float, float, float, float, float]  # x, y, z, heading_deg, radius


@dataclass
class Route:
    name: str
    origin: str  # airport code
    dest: str
    rings: list[Ring] = field(default_factory=list)
    distance_nm: float = 0.0


def _heading(x0: float, z0: float, x1: float, z1: float) -> float:
    return math.degrees(math.atan2(x1 - x0, -(z1 - z0))) % 360.0


def _max_terrain_along(x0: float, z0: float, x1: float, z1: float, samples: int = 60) -> float:
    t = np.linspace(0.0, 1.0, samples)
    xs = x0 + (x1 - x0) * t
    zs = z0 + (z1 - z0) * t
    # Widen the sample a little sideways so near-misses of peaks still count
    best = 0.0
    for off in (-400.0, 0.0, 400.0):
        h = terrain_height(xs + off, zs)
        best = max(best, float(np.max(h)))
    return best


def build_route(origin: str, dest: str) -> Route:
    """Rings for a departure north from origin, a cruise leg, and a straight-in final to dest."""
    a = airport_by_code(origin)
    b = airport_by_code(dest)
    radius = 60.0
    glide = math.tan(math.radians(config.PAPI_GLIDESLOPE_DEG))
    aim_z = b.z + config.IDEAL_TOUCHDOWN_Z

    dep = (a.x, a.z - config.RUNWAY_LENGTH - 2500.0)  # climb-out point past the runway's far end
    entry = (b.x, b.z + 9000.0)  # start of the straight-in final, 9 km south of the threshold
    final1 = (b.x, b.z + 4100.0)
    final2 = (b.x, b.z + 1900.0)

    pts: list[tuple[float, float]] = [dep]
    leg = math.hypot(entry[0] - dep[0], entry[1] - dep[1])
    n_mid = max(1, int(leg // 6000.0))
    for i in range(1, n_mid + 1):
        t = i / (n_mid + 1)
        pts.append((dep[0] + (entry[0] - dep[0]) * t, dep[1] + (entry[1] - dep[1]) * t))
    pts.append(entry)

    cruise = max(600.0, _max_terrain_along(dep[0], dep[1], entry[0], entry[1]) + 300.0)
    rings: list[Ring] = []
    for i, (px, pz) in enumerate(pts):
        nxt = pts[i + 1] if i + 1 < len(pts) else final1
        prv = pts[i - 1] if i > 0 else (a.x, a.z)
        hdg = _heading(prv[0], prv[1], nxt[0], nxt[1])
        if i == 0:
            alt = min(cruise, 450.0)
        elif i == len(pts) - 1:
            alt = max(450.0, _max_terrain_along(px, pz, final1[0], final1[1]) + 200.0)
        else:
            alt = cruise
        rings.append((px, alt, pz, hdg, radius))
    rings.append((final1[0], (final1[1] - aim_z) * glide, final1[1], 0.0, radius))
    rings.append((final2[0], (final2[1] - aim_z) * glide, final2[1], 0.0, radius))

    total = math.hypot(dep[0] - a.x, dep[1] - a.z)
    prev = dep
    for px, _y, pz, _h, _r in rings[1:]:
        total += math.hypot(px - prev[0], pz - prev[1])
        prev = (px, pz)
    total += math.hypot(final2[0] - b.x, final2[1] - b.z)

    return Route(
        name=f"{a.city} to {b.city}",
        origin=origin,
        dest=dest,
        rings=rings,
        distance_nm=total / config.NM_TO_METERS,
    )


ROUTE_PAIRS = (
    ("SKY", "HBR"),
    ("SKY", "RDG"),
    ("SKY", "MSA"),
    ("HBR", "SKY"),
    ("RDG", "MSA"),
    ("MSA", "HBR"),
)

_ROUTES: list[Route] | None = None


def routes() -> list[Route]:
    """All routes (built once, on first use)."""
    global _ROUTES
    if _ROUTES is None:
        _ROUTES = [build_route(o, d) for o, d in ROUTE_PAIRS]
    return _ROUTES


# ---------------------------------------------------------------------------
# City contents: buildings, roads, cars and people (all deterministic)
# ---------------------------------------------------------------------------
@dataclass
class CityLayout:
    buildings: np.ndarray  # (N, 7): x, z, width, depth, height, colour index, roof style
    roads: list[tuple[float, float, float, float, float]]  # x0, z0, x1, z1, width
    car_lanes: np.ndarray  # (M, 4): x0, z0, x1, z1 of straight lanes cars drive along
    sidewalks: np.ndarray  # (K, 4): segments people walk along


STYLE = {
    # block size, street width, (min, max) height, height falloff exponent, density
    "downtown": (110.0, 16.0, (12.0, 210.0), 2.2, 0.92),
    "town": (90.0, 12.0, (5.0, 22.0), 1.0, 0.70),
    "mountain": (80.0, 10.0, (5.0, 16.0), 1.0, 0.60),
    "desert": (100.0, 14.0, (4.0, 14.0), 1.0, 0.55),
}


def city_layout(city: City) -> CityLayout:
    rng = np.random.default_rng(city.seed)
    block, street, (hmin, hmax), fall, density = STYLE[city.style]
    pitch = block + street
    n = int(city.radius // pitch)
    buildings = []
    roads = []
    lanes = []
    walks = []

    span = n * pitch + street * 0.5
    # Street grid
    for i in range(-n, n + 1):
        off = i * pitch
        half = math.sqrt(max(0.0, (city.radius + street) ** 2 - off * off))
        if half < pitch:
            continue
        roads.append((city.x + off, city.z - half, city.x + off, city.z + half, street))
        roads.append((city.x - half, city.z + off, city.x + half, city.z + off, street))
        q = street * 0.22
        lanes.append((city.x + off + q, city.z + half, city.x + off + q, city.z - half))
        lanes.append((city.x + off - q, city.z - half, city.x + off - q, city.z + half))
        lanes.append((city.x - half, city.z + off + q, city.x + half, city.z + off + q))
        lanes.append((city.x + half, city.z + off - q, city.x - half, city.z + off - q))
        w = street * 0.5 + 1.5
        walks.append((city.x + off + w, city.z - half, city.x + off + w, city.z + half))
        walks.append((city.x - half, city.z + off - w, city.x + half, city.z + off - w))

    # Buildings fill each block (1-4 per block)
    for i in range(-n, n):
        for j in range(-n, n):
            bx0 = city.x + i * pitch + street * 0.5
            bz0 = city.z + j * pitch + street * 0.5
            cx = bx0 + block * 0.5
            cz = bz0 + block * 0.5
            r = math.hypot(cx - city.x, cz - city.z)
            if r > city.radius - block * 0.3:
                continue
            if rng.random() > density:
                continue
            centrality = max(0.0, 1.0 - r / city.radius)
            parts = rng.integers(1, 5)
            sub = 2 if parts > 1 else 1
            cell = block / sub
            for a in range(sub):
                for b in range(sub):
                    if sub > 1 and rng.random() < 0.15:
                        continue  # small plaza / parking lot
                    w = cell * rng.uniform(0.62, 0.9)
                    d = cell * rng.uniform(0.62, 0.9)
                    x = bx0 + cell * (a + 0.5)
                    z = bz0 + cell * (b + 0.5)
                    h = hmin + (hmax - hmin) * (centrality ** fall) * rng.uniform(0.35, 1.0)
                    if city.style == "downtown" and centrality > 0.55 and rng.random() < 0.25:
                        h *= 1.35
                    colour = rng.integers(0, 8)
                    roof = 1 if (city.style in ("town", "mountain") and h < 14.0 and rng.random() < 0.7) else 0
                    buildings.append((x, z, w, d, h, colour, roof))

    # A road from the city to its airport terminal area
    for ap in AIRPORTS:
        if ap.city == city.name:
            tx, tz = ap.x + 320.0, ap.z - 900.0
            roads.append((city.x, city.z, tx, city.z, street))
            roads.append((tx, city.z, tx, tz, street))
            q = street * 0.22
            lanes.append((city.x, city.z + q, tx, city.z + q))
            lanes.append((tx, city.z - q, city.x, city.z - q))
            lanes.append((tx + q, city.z, tx + q, tz))
            lanes.append((tx - q, tz, tx - q, city.z))
            # Terminal forecourt and apron walkways
            walks.append((ap.x + 222.0, tz - 70.0, ap.x + 222.0, tz + 70.0))
            walks.append((ap.x + 290.0, tz - 70.0, ap.x + 290.0, tz + 70.0))
            walks.append((ap.x + 200.0, tz - 60.0, ap.x + 200.0, tz + 60.0))

    return CityLayout(
        buildings=np.array(buildings, dtype=np.float64).reshape(-1, 7),
        roads=roads,
        car_lanes=np.array(lanes, dtype=np.float64).reshape(-1, 4),
        sidewalks=np.array(walks, dtype=np.float64).reshape(-1, 4),
    )
