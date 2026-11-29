"""Vectorised procedural geometry: buildings, roofs, trees, clouds, cars, people, airframes.

Every builder returns flat float32 arrays ready for glDrawArrays:
  verts (N, 3), norms (N, 3), cols (N, 3) and, for textured walls, uvs (N, 2).
"""

from __future__ import annotations

import math

import numpy as np

# Unit-cube faces (no bottom): each face as 4 corners in [-0.5, 0.5]^3 with an outward normal
_FACES = (
    ((0, 1, 0), ((-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1))),  # top
    ((0, 0, 1), ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1))),  # south (+Z)
    ((0, 0, -1), ((1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1))),  # north (-Z)
    ((1, 0, 0), ((1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1))),  # east
    ((-1, 0, 0), ((-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1))),  # west
)


def boxes(centers: np.ndarray, sizes: np.ndarray, colors: np.ndarray, top: bool = True, shade_sides: bool = True):
    """Axis-aligned boxes as GL_QUADS. centers/sizes (N,3), colors (N,3). Returns verts, norms, cols."""
    n = len(centers)
    if n == 0:
        z = np.zeros((0, 3), np.float32)
        return z, z, z
    faces = _FACES if top else _FACES[1:]
    vs, ns, cs = [], [], []
    for normal, corners in faces:
        c = np.array(corners, dtype=np.float64) * 0.5  # (4,3)
        v = centers[:, None, :] + c[None, :, :] * sizes[:, None, :]  # (N,4,3)
        vs.append(v)
        ns.append(np.broadcast_to(np.array(normal, np.float64), v.shape))
        k = 1.0
        if shade_sides and normal[1] == 0:
            k = 0.92 if normal[0] != 0 else 1.0
        cs.append(np.broadcast_to((colors * k)[:, None, :], v.shape))
    verts = np.concatenate(vs, axis=1).reshape(-1, 3)
    norms = np.concatenate(ns, axis=1).reshape(-1, 3)
    cols = np.concatenate(cs, axis=1).reshape(-1, 3)
    return verts.astype(np.float32), norms.astype(np.float32), cols.astype(np.float32)


def building_walls(centers: np.ndarray, sizes: np.ndarray, colors: np.ndarray, floor_h: float = 3.4, bay_w: float = 4.0):
    """Building side walls with UVs that tile a window texture (one tile = one window bay)."""
    n = len(centers)
    if n == 0:
        z = np.zeros((0, 3), np.float32)
        return z, z, z, np.zeros((0, 2), np.float32)
    vs, ns, cs, us = [], [], [], []
    w, h, d = sizes[:, 0], sizes[:, 1], sizes[:, 2]
    for normal, corners in _FACES[1:]:
        c = np.array(corners, dtype=np.float64) * 0.5
        v = centers[:, None, :] + c[None, :, :] * sizes[:, None, :]
        vs.append(v)
        ns.append(np.broadcast_to(np.array(normal, np.float64), v.shape))
        k = 0.88 if normal[0] != 0 else 1.0
        cs.append(np.broadcast_to((colors * k)[:, None, :], v.shape))
        span = (d if normal[0] != 0 else w) / bay_w
        floors = h / floor_h
        uv = np.zeros((n, 4, 2))
        uv[:, 1, 0] = span
        uv[:, 2, 0] = span
        uv[:, 2, 1] = floors
        uv[:, 3, 1] = floors
        us.append(uv)
    return (
        np.concatenate(vs, axis=1).reshape(-1, 3).astype(np.float32),
        np.concatenate(ns, axis=1).reshape(-1, 3).astype(np.float32),
        np.concatenate(cs, axis=1).reshape(-1, 3).astype(np.float32),
        np.concatenate(us, axis=1).reshape(-1, 2).astype(np.float32),
    )


def hip_roofs(centers: np.ndarray, sizes: np.ndarray, colors: np.ndarray, pitch: float = 0.45):
    """Hip roofs as GL_TRIANGLES sitting on top of boxes (centers are box centres)."""
    n = len(centers)
    if n == 0:
        z = np.zeros((0, 3), np.float32)
        return z, z, z
    w, h, d = sizes[:, 0], sizes[:, 1], sizes[:, 2]
    base_y = centers[:, 1] + h * 0.5
    rise = np.minimum(w, d) * pitch
    long_x = w >= d
    cx, cz = centers[:, 0], centers[:, 2]
    # corners
    x0, x1 = cx - w / 2, cx + w / 2
    z0, z1 = cz - d / 2, cz + d / 2
    inset = np.minimum(w, d) / 2
    # ridge endpoints
    rax = np.where(long_x, x0 + inset, cx)
    rbx = np.where(long_x, x1 - inset, cx)
    raz = np.where(long_x, cz, z0 + inset)
    rbz = np.where(long_x, cz, z1 - inset)
    ry = base_y + rise
    A = np.stack([x0, base_y, z0], 1)
    B = np.stack([x1, base_y, z0], 1)
    C = np.stack([x1, base_y, z1], 1)
    D = np.stack([x0, base_y, z1], 1)
    Ra = np.stack([rax, ry, raz], 1)
    Rb = np.stack([rbx, ry, rbz], 1)
    # long_x: north face A,B,Rb,Ra ; south C,D,Ra,Rb ; east B,C,Rb ; west D,A,Ra
    # long_z: west D,A,Ra,Rb ; east B,C,Rb,Ra ; north A,B,Ra ; south C,D,Rb
    tri_list = []
    for sel, quads, tri3 in (
        (long_x, ((A, B, Rb, Ra), (C, D, Ra, Rb)), ((B, C, Rb), (D, A, Ra))),
        (~long_x, ((D, A, Ra, Rb), (B, C, Rb, Ra)), ((A, B, Ra), (C, D, Rb))),
    ):
        if not np.any(sel):
            continue
        for q in quads:
            p0, p1, p2, p3 = (v[sel] for v in q)
            tri_list.append(np.stack([p0, p1, p2], 1))
            tri_list.append(np.stack([p0, p2, p3], 1))
        for t in tri3:
            tri_list.append(np.stack([v[sel] for v in t], 1))
    verts_l, norms_l, cols_l = [], [], []
    # compute normals per triangle
    for t in tri_list:
        e1 = t[:, 1] - t[:, 0]
        e2 = t[:, 2] - t[:, 0]
        nrm = np.cross(e2, e1)
        nrm /= np.maximum(1e-9, np.linalg.norm(nrm, axis=1, keepdims=True))
        nrm = np.where(nrm[:, 1:2] < 0, -nrm, nrm)
        verts_l.append(t.reshape(-1, 3))
        norms_l.append(np.repeat(nrm, 3, axis=0))
    # colours: first 6 entries belong to long_x group, rest to long_z
    groups = []
    if np.any(long_x):
        groups += [colors[long_x]] * 6
    if np.any(~long_x):
        groups += [colors[~long_x]] * 6
    for g in groups:
        cols_l.append(np.repeat(g, 3, axis=0))
    return (
        np.concatenate(verts_l).astype(np.float32),
        np.concatenate(norms_l).astype(np.float32),
        np.concatenate(cols_l).astype(np.float32),
    )


def cones(bases: np.ndarray, heights: np.ndarray, radii: np.ndarray, colors: np.ndarray, segs: int = 6):
    """Cones (trees) as GL_TRIANGLES. bases (N,3) is the centre of the cone's base."""
    n = len(bases)
    if n == 0:
        z = np.zeros((0, 3), np.float32)
        return z, z, z
    ang = np.linspace(0.0, 2.0 * math.pi, segs + 1)
    ca, sa = np.cos(ang), np.sin(ang)
    vs, ns, cs = [], [], []
    for i in range(segs):
        p0 = bases + np.stack([radii * ca[i], np.zeros(n), radii * sa[i]], 1)
        p1 = bases + np.stack([radii * ca[i + 1], np.zeros(n), radii * sa[i + 1]], 1)
        apex = bases + np.stack([np.zeros(n), heights, np.zeros(n)], 1)
        mid = 0.5 * (ang[i] + ang[i + 1])
        slope = radii / np.maximum(1e-6, heights)
        nrm = np.stack([np.full(n, math.cos(mid)), slope, np.full(n, math.sin(mid))], 1)
        nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
        vs.append(np.stack([p0, apex, p1], 1).reshape(-1, 3))
        ns.append(np.repeat(nrm, 3, axis=0))
        shade = 0.85 + 0.15 * math.cos(mid - 0.8)
        cs.append(np.repeat(colors * shade, 3, axis=0))
    return (
        np.concatenate(vs).astype(np.float32),
        np.concatenate(ns).astype(np.float32),
        np.concatenate(cs).astype(np.float32),
    )


def ellipsoids(centers: np.ndarray, radii: np.ndarray, colors: np.ndarray, rings: int = 5, segs: int = 8, flat_bottom: bool = True):
    """Low-poly ellipsoids (cloud puffs) as GL_TRIANGLES with smooth normals."""
    n = len(centers)
    if n == 0:
        z = np.zeros((0, 3), np.float32)
        return z, z, z
    lat0 = 0.0 if flat_bottom else -math.pi / 2
    lats = np.linspace(lat0, math.pi / 2, rings + 1)
    lons = np.linspace(0.0, 2 * math.pi, segs + 1)
    grid = np.stack(
        [np.cos(lats)[:, None] * np.cos(lons)[None, :], np.sin(lats)[:, None] * np.ones_like(lons)[None, :], np.cos(lats)[:, None] * np.sin(lons)[None, :]],
        -1,
    )  # (R+1, S+1, 3) unit sphere
    tri_idx = []
    for i in range(rings):
        for j in range(segs):
            a, b, c, d = (i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)
            tri_idx += [a, c, b, a, d, c]
    unit = np.array([grid[i, j] for i, j in tri_idx])  # (T*3, 3)
    verts = centers[:, None, :] + unit[None, :, :] * radii[:, None, :]
    norms = unit[None, :, :] / np.maximum(1e-6, radii[:, None, :])
    norms = norms / np.linalg.norm(norms, axis=2, keepdims=True)
    shade = 0.82 + 0.18 * np.clip(unit[:, 1], 0.0, 1.0)
    cols = colors[:, None, :] * shade[None, :, None]
    return (
        verts.reshape(-1, 3).astype(np.float32),
        norms.reshape(-1, 3).astype(np.float32),
        cols.reshape(-1, 3).astype(np.float32),
    )


_UNIT_CORNERS = np.array([c for _n, cs in _FACES for c in cs], dtype=np.float64) * 0.5  # (20, 3)
_UNIT_NORMALS = np.array([n for n, cs in _FACES for _c in cs], dtype=np.float64)  # (20, 3)
_UNIT_SHADE = np.where(_UNIT_NORMALS[:, 1] != 0, 1.0, 0.85)  # (20,)


def oriented_boxes(centers: np.ndarray, sizes: np.ndarray, headings: np.ndarray, colors: np.ndarray):
    """Boxes rotated about Y by heading (radians, 0 = facing -Z). For cars and people (fast path)."""
    n = len(centers)
    if n == 0:
        z = np.zeros((0, 3), np.float32)
        return z, z, z
    ch = np.cos(headings)[:, None]
    sh = np.sin(headings)[:, None]
    local = _UNIT_CORNERS[None, :, :] * sizes[:, None, :]  # (N,20,3)
    verts = np.empty((n, 20, 3), dtype=np.float32)
    verts[..., 0] = local[..., 0] * ch - local[..., 2] * sh + centers[:, 0:1]
    verts[..., 1] = local[..., 1] + centers[:, 1:2]
    verts[..., 2] = local[..., 0] * sh + local[..., 2] * ch + centers[:, 2:3]
    norms = np.empty((n, 20, 3), dtype=np.float32)
    norms[..., 0] = _UNIT_NORMALS[None, :, 0] * ch - _UNIT_NORMALS[None, :, 2] * sh
    norms[..., 1] = _UNIT_NORMALS[None, :, 1]
    norms[..., 2] = _UNIT_NORMALS[None, :, 0] * sh + _UNIT_NORMALS[None, :, 2] * ch
    cols = (colors[:, None, :] * _UNIT_SHADE[None, :, None]).astype(np.float32)
    return verts.reshape(-1, 3), norms.reshape(-1, 3), cols.reshape(-1, 3)


def loft(stations, color, segs: int = 14, color_fn=None):
    """Smooth body of revolution-like shape through elliptical cross-sections.

    stations: list of (z, y_centre, half_width, half_height). Returns GL_TRIANGLES arrays
    with smooth normals. color_fn(z, angle) may return a per-vertex colour.
    """
    ang = np.linspace(0.0, 2 * math.pi, segs + 1)
    rings = []
    for z, yc, hw, hh in stations:
        x = hw * np.cos(ang)
        y = yc + hh * np.sin(ang)
        rings.append(np.stack([x, y, np.full_like(x, z)], 1))
    vs, ns, cs = [], [], []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        z0, yc0, hw0, hh0 = stations[i]
        z1, yc1, hw1, hh1 = stations[i + 1]
        for j in range(segs):
            quad = [r0[j], r0[j + 1], r1[j + 1], r1[j]]
            nq = []
            for (zz, yc, hw, hh), aidx in ((stations[i], j), (stations[i], j + 1), (stations[i + 1], j + 1), (stations[i + 1], j)):
                a = ang[aidx]
                nrm = np.array([math.cos(a) / max(hw, 1e-3), math.sin(a) / max(hh, 1e-3), 0.0])
                # tilt the normal along the body where the section changes size
                dz = (z1 - z0) or 1e-3
                taper = ((hw1 + hh1) - (hw0 + hh0)) * 0.5 / dz
                nrm[2] = -taper * float(np.linalg.norm(nrm[:2]))
                nq.append(nrm / max(1e-9, float(np.linalg.norm(nrm))))
            for k in (0, 1, 2, 0, 2, 3):
                vs.append(quad[k])
                ns.append(nq[k])
                if color_fn is not None:
                    zz = quad[k][2]
                    cs.append(color_fn(zz, ang[j if k in (0, 3) else j + 1]))
                else:
                    cs.append(color)
    return np.array(vs, np.float32), np.array(ns, np.float32), np.array(cs, np.float32)


def wing(root_x, tip_x, root_le, root_te, tip_le, tip_te, root_y, tip_y, root_t, tip_t, color):
    """Tapered wing panel with a rounded airfoil-ish section (GL_TRIANGLES)."""
    prof = np.array([[0.0, 0.0], [0.08, 0.55], [0.3, 1.0], [0.6, 0.7], [1.0, 0.0], [0.6, -0.25], [0.3, -0.35], [0.08, -0.25]])
    def section(x, le, te, y, t):
        c = te - le
        return np.stack([np.full(len(prof), x), y + prof[:, 1] * t * 0.5, le + prof[:, 0] * c], 1)
    a = section(root_x, root_le, root_te, root_y, root_t)
    b = section(tip_x, tip_le, tip_te, tip_y, tip_t)
    vs, ns = [], []
    m = len(prof)
    for i in range(m):
        j = (i + 1) % m
        quad = [a[i], a[j], b[j], b[i]]
        e1 = quad[1] - quad[0]
        e2 = quad[3] - quad[0]
        nrm = np.cross(e1, e2)
        nn = float(np.linalg.norm(nrm))
        nrm = nrm / nn if nn > 1e-9 else np.array([0.0, 1.0, 0.0])
        mid = (quad[0] + quad[2]) * 0.5
        centre = np.array([mid[0], (root_y + tip_y) * 0.5, (root_le + root_te) * 0.5])
        if np.dot(nrm, mid - centre) < 0:
            nrm = -nrm
        for k in (0, 1, 2, 0, 2, 3):
            vs.append(quad[k])
            ns.append(nrm)
    # tip cap
    tc = b.mean(axis=0)
    capn = np.array([1.0 if tip_x > root_x else -1.0, 0.0, 0.0])
    for i in range(m):
        j = (i + 1) % m
        vs += [b[i], b[j], tc]
        ns += [capn, capn, capn]
    cs = [color] * len(vs)
    return np.array(vs, np.float32), np.array(ns, np.float32), np.array(cs, np.float32)


def concat(*parts):
    """Join several (verts, norms, cols) tuples."""
    parts = [p for p in parts if len(p[0])]
    if not parts:
        z = np.zeros((0, 3), np.float32)
        return z, z, z
    return tuple(np.concatenate([p[k] for p in parts]).astype(np.float32) for k in range(3))
