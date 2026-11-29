"""Procedural 3D OpenGL world, airport, terrain, sky, and aircraft renderer."""

from __future__ import annotations

import math
import time
from typing import Tuple

import numpy as np
from OpenGL.GL import (
    GL_AMBIENT,
    GL_AMBIENT_AND_DIFFUSE,
    GL_BACK,
    GL_BLEND,
    GL_COLOR_ARRAY,
    GL_COLOR_BUFFER_BIT,
    GL_COLOR_MATERIAL,
    GL_CULL_FACE,
    GL_DEPTH_BUFFER_BIT,
    GL_DEPTH_TEST,
    GL_DIFFUSE,
    GL_FLOAT,
    GL_FOG,
    GL_FOG_COLOR,
    GL_FOG_END,
    GL_FOG_MODE,
    GL_FOG_START,
    GL_FRONT_AND_BACK,
    GL_LIGHT0,
    GL_LIGHTING,
    GL_LINEAR,
    GL_LINES,
    GL_LINE_LOOP,
    GL_LINE_SMOOTH,
    GL_MODELVIEW,
    GL_NICEST,
    GL_NORMALIZE,
    GL_NORMAL_ARRAY,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_PERSPECTIVE_CORRECTION_HINT,
    GL_POSITION,
    GL_PROJECTION,
    GL_QUADS,
    GL_QUAD_STRIP,
    GL_SHININESS,
    GL_SMOOTH,
    GL_SPECULAR,
    GL_SRC_ALPHA,
    GL_TRIANGLES,
    GL_TRIANGLE_FAN,
    GL_UNSIGNED_INT,
    GL_VERTEX_ARRAY,
    GL_COMPILE,
    glBegin,
    glBlendFunc,
    glCallList,
    glClear,
    glClearColor,
    glColor3f,
    glColor4f,
    glColorMaterial,
    glColorPointer,
    glCullFace,
    glDepthMask,
    glDisable,
    glDisableClientState,
    glDrawArrays,
    glDrawElements,
    glEnable,
    glEnableClientState,
    glEnd,
    glEndList,
    glFogf,
    glFogfv,
    glFogi,
    glGenLists,
    glHint,
    glLightfv,
    glLineWidth,
    glLoadIdentity,
    glLoadMatrixf,
    glMaterialf,
    glMaterialfv,
    glMatrixMode,
    glMultMatrixf,
    glNewList,
    glNormal3f,
    glNormalPointer,
    glPopMatrix,
    glPushMatrix,
    glRotatef,
    glScalef,
    glShadeModel,
    glTranslatef,
    glVertex3f,
    glVertexPointer,
    glViewport,
)
from OpenGL.GLU import gluLookAt, gluPerspective

import config
from physics import AircraftState, quat_to_matrix, terrain_height


def _draw_box(cx: float, cy: float, cz: float, sx: float, sy: float, sz: float) -> None:
    """Draw an axis-aligned solid box centered at (cx, cy, cz) with full sizes (sx, sy, sz)."""
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    x0, x1 = cx - hx, cx + hx
    y0, y1 = cy - hy, cy + hy
    z0, z1 = cz - hz, cz + hz

    glBegin(GL_QUADS)
    # +Y top
    glNormal3f(0, 1, 0)
    glVertex3f(x0, y1, z1)
    glVertex3f(x1, y1, z1)
    glVertex3f(x1, y1, z0)
    glVertex3f(x0, y1, z0)
    # -Y bottom
    glNormal3f(0, -1, 0)
    glVertex3f(x0, y0, z0)
    glVertex3f(x1, y0, z0)
    glVertex3f(x1, y0, z1)
    glVertex3f(x0, y0, z1)
    # +Z front
    glNormal3f(0, 0, 1)
    glVertex3f(x0, y0, z1)
    glVertex3f(x1, y0, z1)
    glVertex3f(x1, y1, z1)
    glVertex3f(x0, y1, z1)
    # -Z back
    glNormal3f(0, 0, -1)
    glVertex3f(x1, y0, z0)
    glVertex3f(x0, y0, z0)
    glVertex3f(x0, y1, z0)
    glVertex3f(x1, y1, z0)
    # +X right
    glNormal3f(1, 0, 0)
    glVertex3f(x1, y0, z1)
    glVertex3f(x1, y0, z0)
    glVertex3f(x1, y1, z0)
    glVertex3f(x1, y1, z1)
    # -X left
    glNormal3f(-1, 0, 0)
    glVertex3f(x0, y0, z0)
    glVertex3f(x0, y0, z1)
    glVertex3f(x0, y1, z1)
    glVertex3f(x0, y1, z0)
    glEnd()


def _draw_cylinder_y(cx: float, y0: float, y1: float, cz: float, r0: float, r1: float, segs: int = 12) -> None:
    """Draw a vertical tapered cylinder along +Y."""
    glBegin(GL_QUAD_STRIP)
    for i in range(segs + 1):
        ang = (2.0 * math.pi * i) / segs
        ca, sa = math.cos(ang), math.sin(ang)
        glNormal3f(ca, 0.0, sa)
        glVertex3f(cx + r1 * ca, y1, cz + r1 * sa)
        glVertex3f(cx + r0 * ca, y0, cz + r0 * sa)
    glEnd()


def _draw_tapered_wing_panel(
    x_root: float,
    x_tip: float,
    y_root: float,
    y_tip: float,
    z_le_root: float,
    z_te_root: float,
    z_le_tip: float,
    z_te_tip: float,
    thick_root: float,
    thick_tip: float,
) -> None:
    """Draw a closed 3D trapezoidal airfoil slab between x_root and x_tip."""
    # Ensure consistent winding regardless of left vs right wing
    if x_tip < x_root:
        x_root, x_tip = x_tip, x_root
        y_root, y_tip = y_tip, y_root
        z_le_root, z_le_tip = z_le_tip, z_le_root
        z_te_root, z_te_tip = z_te_tip, z_te_root
        thick_root, thick_tip = thick_tip, thick_root

    hr = thick_root * 0.5
    ht = thick_tip * 0.5

    glBegin(GL_QUADS)
    # Top surface
    glNormal3f(0, 1, 0)
    glVertex3f(x_root, y_root + hr, z_te_root)
    glVertex3f(x_tip, y_tip + ht, z_te_tip)
    glVertex3f(x_tip, y_tip + ht, z_le_tip)
    glVertex3f(x_root, y_root + hr, z_le_root)

    # Bottom surface
    glNormal3f(0, -1, 0)
    glVertex3f(x_root, y_root - hr, z_le_root)
    glVertex3f(x_tip, y_tip - ht, z_le_tip)
    glVertex3f(x_tip, y_tip - ht, z_te_tip)
    glVertex3f(x_root, y_root - hr, z_te_root)

    # Leading edge (-Z)
    glNormal3f(0, 0, -1)
    glVertex3f(x_root, y_root - hr, z_le_root)
    glVertex3f(x_root, y_root + hr, z_le_root)
    glVertex3f(x_tip, y_tip + ht, z_le_tip)
    glVertex3f(x_tip, y_tip - ht, z_le_tip)

    # Trailing edge (+Z)
    glNormal3f(0, 0, 1)
    glVertex3f(x_tip, y_tip - ht, z_te_tip)
    glVertex3f(x_tip, y_tip + ht, z_te_tip)
    glVertex3f(x_root, y_root + hr, z_te_root)
    glVertex3f(x_root, y_root - hr, z_te_root)

    # Left cap
    glNormal3f(-1, 0, 0)
    glVertex3f(x_root, y_root - hr, z_le_root)
    glVertex3f(x_root, y_root - hr, z_te_root)
    glVertex3f(x_root, y_root + hr, z_te_root)
    glVertex3f(x_root, y_root + hr, z_le_root)

    # Right cap
    glNormal3f(1, 0, 0)
    glVertex3f(x_tip, y_tip - ht, z_te_tip)
    glVertex3f(x_tip, y_tip - ht, z_le_tip)
    glVertex3f(x_tip, y_tip + ht, z_le_tip)
    glVertex3f(x_tip, y_tip + ht, z_te_tip)
    glEnd()


class WorldRenderer:
    """Manages OpenGL scene setup, procedural world/aircraft geometry, and cameras."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.camera_mode_idx = 0  # 0=Chase Cam, 1=Cockpit, 2=Tower/Free Orbit

        # Spring-damped chase camera state
        self.cam_pos = np.array([0.0, 5.5, -64.0], dtype=np.float64)
        self.cam_look = np.array([0.0, 2.0, -90.0], dtype=np.float64)
        self.cam_initialized = False

        # Orbit camera spherical coordinates around aircraft
        self.orbit_yaw_deg = 32.0
        self.orbit_pitch_deg = 14.0
        self.orbit_dist = 22.0
        self.orbit_dragging = False

        self._terrain_list: int = 0
        self._airport_list: int = 0
        self._aircraft_body_list: int = 0
        self._sky_list: int = 0

        self._init_gl()
        self._build_static_lists()

    def _init_gl(self) -> None:
        glViewport(0, 0, self.width, self.height)
        glShadeModel(GL_SMOOTH)
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_NORMALIZE)
        glEnable(GL_CULL_FACE)
        glCullFace(GL_BACK)
        glHint(GL_PERSPECTIVE_CORRECTION_HINT, GL_NICEST)

        glClearColor(0.66, 0.81, 0.94, 1.0)

        # Sun directional lighting
        glEnable(GL_LIGHTING)
        glEnable(GL_LIGHT0)
        glLightfv(GL_LIGHT0, GL_POSITION, (0.45, 0.65, -0.60, 0.0))
        glLightfv(GL_LIGHT0, GL_AMBIENT, (0.38, 0.42, 0.48, 1.0))
        glLightfv(GL_LIGHT0, GL_DIFFUSE, (0.95, 0.92, 0.86, 1.0))
        glLightfv(GL_LIGHT0, GL_SPECULAR, (0.45, 0.45, 0.45, 1.0))

        glEnable(GL_COLOR_MATERIAL)
        glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)
        glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, (0.25, 0.25, 0.25, 1.0))
        glMaterialf(GL_FRONT_AND_BACK, GL_SHININESS, 24.0)

        # Horizon fog
        glEnable(GL_FOG)
        glFogi(GL_FOG_MODE, GL_LINEAR)
        glFogf(GL_FOG_START, 3800.0)
        glFogf(GL_FOG_END, 18500.0)
        glFogfv(GL_FOG_COLOR, (0.66, 0.81, 0.94, 1.0))

    def resize(self, width: int, height: int) -> None:
        self.width = max(1, width)
        self.height = max(1, height)
        glViewport(0, 0, self.width, self.height)

    def cycle_camera(self) -> str:
        self.camera_mode_idx = (self.camera_mode_idx + 1) % len(config.CAMERA_MODES)
        return config.CAMERA_MODES[self.camera_mode_idx]

    @property
    def camera_mode_name(self) -> str:
        return config.CAMERA_MODES[self.camera_mode_idx]

    def reset_camera(self, state: AircraftState) -> None:
        R = quat_to_matrix(state.quat)
        fwd = -R[:, 2]
        self.cam_pos = state.pos - fwd * config.CHASE_DISTANCE + np.array([0.0, config.CHASE_HEIGHT, 0.0])
        self.cam_look = state.pos + fwd * 10.0
        self.cam_initialized = True

    def handle_orbit_drag(self, dx: float, dy: float) -> None:
        if self.camera_mode_idx == 2:
            self.orbit_yaw_deg = (self.orbit_yaw_deg - dx * 0.35) % 360.0
            self.orbit_pitch_deg = max(-15.0, min(80.0, self.orbit_pitch_deg + dy * 0.30))

    def handle_orbit_zoom(self, delta: float) -> None:
        if self.camera_mode_idx == 2:
            self.orbit_dist = max(8.0, min(180.0, self.orbit_dist * (0.88 if delta > 0 else 1.13)))

    def _build_static_lists(self) -> None:
        self._build_sky_list()
        self._build_terrain_list()
        self._build_airport_list()
        self._build_aircraft_body_list()

    def _build_sky_list(self) -> None:
        self._sky_list = glGenLists(1)
        glNewList(self._sky_list, GL_COMPILE)

        # Sky dome hemisphere + lower haze skirt
        rings = [
            (-12.0, (0.66, 0.81, 0.94)),
            (0.0, (0.66, 0.81, 0.94)),
            (6.0, (0.50, 0.72, 0.92)),
            (18.0, (0.30, 0.56, 0.86)),
            (40.0, (0.16, 0.38, 0.74)),
            (72.0, (0.10, 0.24, 0.56)),
            (90.0, (0.08, 0.19, 0.48)),
        ]
        r_sky = 16000.0
        segs = 32
        for idx in range(len(rings) - 1):
            el0, c0 = rings[idx]
            el1, c1 = rings[idx + 1]
            e0, e1 = math.radians(el0), math.radians(el1)
            y0, h0 = r_sky * math.sin(e0), r_sky * math.cos(e0)
            y1, h1 = r_sky * math.sin(e1), r_sky * math.cos(e1)
            glBegin(GL_QUAD_STRIP)
            for s in range(segs + 1):
                ang = (2.0 * math.pi * s) / segs
                ca, sa = math.cos(ang), math.sin(ang)
                glColor3f(*c1)
                glVertex3f(h1 * ca, y1, h1 * sa)
                glColor3f(*c0)
                glVertex3f(h0 * ca, y0, h0 * sa)
            glEnd()

        # Sun disc in sky
        sun_dir = np.array([0.45, 0.65, -0.60], dtype=np.float64)
        sun_dir /= np.linalg.norm(sun_dir)
        sun_c = sun_dir * 14500.0
        u_ax = np.cross(sun_dir, np.array([0.0, 1.0, 0.0]))
        u_ax /= np.linalg.norm(u_ax)
        v_ax = np.cross(u_ax, sun_dir)

        glColor3f(1.0, 0.96, 0.82)
        glBegin(GL_TRIANGLE_FAN)
        glVertex3f(*sun_c)
        for s in range(21):
            ang = (2.0 * math.pi * s) / 20
            p = sun_c + (u_ax * math.cos(ang) + v_ax * math.sin(ang)) * 520.0
            glVertex3f(*p)
        glEnd()

        glEndList()

    def _build_terrain_list(self) -> None:
        nx, nz = 124, 124
        xs = np.linspace(-15000.0, 15000.0, nx)
        zs = np.linspace(-16500.0, 13500.0, nz)
        Xg, Zg = np.meshgrid(xs, zs, indexing="ij")
        Yg = terrain_height(Xg, Zg)

        # Finite-difference normals
        dx = xs[1] - xs[0]
        dz = zs[1] - zs[0]
        dYdX = np.gradient(Yg, dx, axis=0)
        dYdZ = np.gradient(Yg, dz, axis=1)
        Nx = -dYdX
        Ny = np.ones_like(Yg)
        Nz = -dYdZ
        n_len = np.sqrt(Nx * Nx + Ny * Ny + Nz * Nz)
        Nx /= n_len
        Ny /= n_len
        Nz /= n_len

        # Vectorized altitude-based vertex coloring
        R = np.empty_like(Yg, dtype=np.float32)
        G = np.empty_like(Yg, dtype=np.float32)
        B = np.empty_like(Yg, dtype=np.float32)

        m0 = Yg < 2.0
        m1 = (~m0) & (Yg < 90.0)
        m2 = (~m0) & (~m1) & (Yg < 280.0)
        m3 = (~m0) & (~m1) & (~m2) & (Yg < 520.0)
        m4 = (~m0) & (~m1) & (~m2) & (~m3)

        R[m0], G[m0], B[m0] = 0.20, 0.42, 0.22
        t1 = Yg[m1] / 90.0
        R[m1], G[m1], B[m1] = 0.20 + 0.16 * t1, 0.42 + 0.06 * t1, 0.22 + 0.05 * t1
        t2 = (Yg[m2] - 90.0) / 190.0
        R[m2], G[m2], B[m2] = 0.36 + 0.13 * t2, 0.48 - 0.04 * t2, 0.27 + 0.07 * t2
        t3 = (Yg[m3] - 280.0) / 240.0
        R[m3], G[m3], B[m3] = 0.49 + 0.04 * t3, 0.44 + 0.08 * t3, 0.34 + 0.19 * t3
        t4 = np.minimum(1.0, (Yg[m4] - 520.0) / 180.0)
        R[m4], G[m4], B[m4] = 0.53 + 0.39 * t4, 0.52 + 0.42 * t4, 0.53 + 0.44 * t4

        verts = np.stack([Xg, Yg, Zg], axis=-1).reshape(-1, 3).astype(np.float32)
        norms = np.stack([Nx, Ny, Nz], axis=-1).reshape(-1, 3).astype(np.float32)
        cols = np.stack([R, G, B], axis=-1).reshape(-1, 3).astype(np.float32)

        ii, jj = np.meshgrid(np.arange(nx - 1), np.arange(nz - 1), indexing="ij")
        v00 = (ii * nz + jj).ravel()
        v01 = (ii * nz + (jj + 1)).ravel()
        v10 = ((ii + 1) * nz + jj).ravel()
        v11 = ((ii + 1) * nz + (jj + 1)).ravel()
        indices = np.concatenate(
            [
                np.stack([v00, v01, v10], axis=1),
                np.stack([v10, v01, v11], axis=1),
            ],
            axis=0,
        ).astype(np.uint32).ravel()

        # Wireframe grid lines (every 2nd grid line)
        grid_lines = []
        grid_cols = []
        for i in range(0, nx, 2):
            p = np.stack([Xg[i, ::2], Yg[i, ::2] + 0.35, Zg[i, ::2]], axis=1)
            c = np.where(Yg[i, ::2, None] < 15.0, [0.30, 0.56, 0.34], [0.58, 0.62, 0.45])
            grid_lines.append(np.stack([p[:-1], p[1:]], axis=1).reshape(-1, 3))
            grid_cols.append(np.stack([c[:-1], c[1:]], axis=1).reshape(-1, 3))
        for j in range(0, nz, 2):
            p = np.stack([Xg[::2, j], Yg[::2, j] + 0.35, Zg[::2, j]], axis=1)
            c = np.where(Yg[::2, j, None] < 15.0, [0.30, 0.56, 0.34], [0.58, 0.62, 0.45])
            grid_lines.append(np.stack([p[:-1], p[1:]], axis=1).reshape(-1, 3))
            grid_cols.append(np.stack([c[:-1], c[1:]], axis=1).reshape(-1, 3))
        g_verts = np.concatenate(grid_lines, axis=0).astype(np.float32)
        g_cols = np.concatenate(grid_cols, axis=0).astype(np.float32)

        self._terrain_list = glGenLists(1)
        glNewList(self._terrain_list, GL_COMPILE)

        glEnableClientState(GL_VERTEX_ARRAY)
        glEnableClientState(GL_NORMAL_ARRAY)
        glEnableClientState(GL_COLOR_ARRAY)
        glVertexPointer(3, GL_FLOAT, 0, verts)
        glNormalPointer(GL_FLOAT, 0, norms)
        glColorPointer(3, GL_FLOAT, 0, cols)
        glDrawElements(GL_TRIANGLES, len(indices), GL_UNSIGNED_INT, indices)
        glDisableClientState(GL_NORMAL_ARRAY)

        glDisable(GL_LIGHTING)
        glLineWidth(1.0)
        glVertexPointer(3, GL_FLOAT, 0, g_verts)
        glColorPointer(3, GL_FLOAT, 0, g_cols)
        glDrawArrays(GL_LINES, 0, len(g_verts))
        glEnable(GL_LIGHTING)

        glDisableClientState(GL_COLOR_ARRAY)
        glDisableClientState(GL_VERTEX_ARRAY)
        glEndList()

    def _draw_quad_y(self, x0: float, x1: float, z0: float, z1: float, y: float) -> None:
        """Draw horizontal upward-facing quad spanning [x0..x1] and [z0..z1] (z0 > z1 or any)."""
        xmin, xmax = min(x0, x1), max(x0, x1)
        zmin, zmax = min(z0, z1), max(z0, z1)
        glNormal3f(0.0, 1.0, 0.0)
        glVertex3f(xmin, y, zmax)
        glVertex3f(xmax, y, zmax)
        glVertex3f(xmax, y, zmin)
        glVertex3f(xmin, y, zmin)

    def _draw_digit_3d(self, digit: str, cx: float, cz: float, y: float, w: float, h: float) -> None:
        """Draw blocky runway numeral on ground using 7-segment rectangles (facing North -Z)."""
        seg_map = {
            "0": (1, 1, 1, 1, 1, 1, 0),
            "1": (0, 1, 1, 0, 0, 0, 0),
            "3": (1, 1, 1, 1, 0, 0, 1),
            "6": (1, 0, 1, 1, 1, 1, 1),
            "8": (1, 1, 1, 1, 1, 1, 1),
        }
        segs = seg_map.get(digit, (0, 0, 0, 0, 0, 0, 0))
        t = w * 0.22
        hw, hh = w * 0.5, h * 0.5
        # a=top(-Z), b=tr, c=br, d=bot(+Z), e=bl, f=tl, g=mid
        rects = [
            (cx - hw, cx + hw, cz - hh, cz - hh + t),  # a
            (cx + hw - t, cx + hw, cz - hh, cz),       # b
            (cx + hw - t, cx + hw, cz, cz + hh),       # c
            (cx - hw, cx + hw, cz + hh - t, cz + hh),  # d
            (cx - hw, cx - hw + t, cz, cz + hh),       # e
            (cx - hw, cx - hw + t, cz - hh, cz),       # f
            (cx - hw, cx + hw, cz - t * 0.5, cz + t * 0.5),  # g
        ]
        for on, r in zip(segs, rects):
            if on:
                self._draw_quad_y(r[0], r[1], r[2], r[3], y)

    def _build_airport_list(self) -> None:
        self._airport_list = glGenLists(1)
        glNewList(self._airport_list, GL_COMPILE)

        hw = config.RUNWAY_WIDTH * 0.5
        rlen = config.RUNWAY_LENGTH

        # Shoulders & parallel taxiway
        glBegin(GL_QUADS)
        glColor3f(0.24, 0.25, 0.26)
        self._draw_quad_y(-hw - 5.0, hw + 5.0, 20.0, -rlen - 20.0, 0.05)

        # Taxiway at X = +85 m and 3 connectors
        self._draw_quad_y(76.0, 96.0, -40.0, -rlen + 40.0, 0.06)
        for cz in (-120.0, -1500.0, -2880.0):
            self._draw_quad_y(hw, 76.0, cz - 9.0, cz + 9.0, 0.06)

        # Main paved asphalt runway
        glColor3f(0.14, 0.15, 0.17)
        self._draw_quad_y(-hw, hw, 0.0, -rlen, 0.08)

        # Crisp white runway markings
        glColor3f(0.95, 0.96, 0.96)
        # Side stripes
        self._draw_quad_y(-hw + 0.8, -hw + 1.8, -2.0, -rlen + 2.0, 0.11)
        self._draw_quad_y(hw - 1.8, hw - 0.8, -2.0, -rlen + 2.0, 0.11)
        # Threshold end bars
        self._draw_quad_y(-hw + 1.5, hw - 1.5, -1.5, -4.0, 0.11)
        self._draw_quad_y(-hw + 1.5, hw - 1.5, -rlen + 4.0, -rlen + 1.5, 0.11)

        # Threshold piano keys (both ends)
        for kx in np.linspace(-hw + 4.0, hw - 4.0, 8):
            self._draw_quad_y(float(kx - 1.1), float(kx + 1.1), -8.0, -38.0, 0.11)
            self._draw_quad_y(float(kx - 1.1), float(kx + 1.1), -rlen + 38.0, -rlen + 8.0, 0.11)

        # Runway 36 numbers at south threshold
        self._draw_digit_3d("3", -4.2, -55.0, 0.11, 5.5, 13.0)
        self._draw_digit_3d("6", 4.2, -55.0, 0.11, 5.5, 13.0)

        # Aiming point blocks (300 m past threshold)
        self._draw_quad_y(-11.5, -6.5, -280.0, -330.0, 0.11)
        self._draw_quad_y(6.5, 11.5, -280.0, -330.0, 0.11)
        self._draw_quad_y(-11.5, -6.5, -rlen + 330.0, -rlen + 280.0, 0.11)
        self._draw_quad_y(6.5, 11.5, -rlen + 330.0, -rlen + 280.0, 0.11)

        # Centerline dashes
        z = -85.0
        while z > -rlen + 95.0:
            self._draw_quad_y(-0.65, 0.65, z, z - 30.0, 0.11)
            z -= 60.0

        # Taxiway yellow centerline
        glColor3f(0.92, 0.78, 0.14)
        self._draw_quad_y(85.7, 86.3, -45.0, -rlen + 45.0, 0.09)
        glEnd()

        # Runway edge / threshold lights
        glDisable(GL_LIGHTING)
        for lz in range(-10, -int(rlen), -100):
            glColor3f(0.98, 0.96, 0.80)
            _draw_box(-hw - 1.2, 0.35, float(lz), 0.7, 0.7, 0.7)
            _draw_box(hw + 1.2, 0.35, float(lz), 0.7, 0.7, 0.7)
        for lx in np.linspace(-hw + 3.0, hw - 3.0, 8):
            glColor3f(0.15, 0.98, 0.30)
            _draw_box(float(lx), 0.35, 0.5, 0.8, 0.7, 0.8)
            glColor3f(0.98, 0.15, 0.15)
            _draw_box(float(lx), 0.35, -rlen - 0.5, 0.8, 0.7, 0.8)
        glEnable(GL_LIGHTING)

        # Control Tower at TOWER_POS
        tx, _ty, tz = config.TOWER_POS
        glColor3f(0.68, 0.70, 0.73)
        _draw_box(tx, 3.0, tz, 18.0, 6.0, 16.0)
        glColor3f(0.76, 0.78, 0.80)
        _draw_cylinder_y(tx, 6.0, 22.0, tz, 3.8, 3.2, segs=8)
        # Flared cab support
        glColor3f(0.55, 0.58, 0.62)
        _draw_cylinder_y(tx, 22.0, 24.5, tz, 3.2, 6.2, segs=8)
        # Observation glass cab
        glColor3f(0.18, 0.42, 0.58)
        _draw_cylinder_y(tx, 24.5, 28.2, tz, 6.2, 6.6, segs=8)
        # Roof cap + mast
        glColor3f(0.32, 0.34, 0.38)
        _draw_cylinder_y(tx, 28.2, 29.2, tz, 7.0, 1.8, segs=8)
        _draw_cylinder_y(tx, 29.2, 35.0, tz, 0.25, 0.12, segs=6)

        # Airport Hangars
        for hz in (-680.0, -1140.0):
            hx = 150.0
            glColor3f(0.62, 0.65, 0.70)
            _draw_box(hx, 6.5, hz, 36.0, 13.0, 48.0)
            glColor3f(0.28, 0.36, 0.48)
            _draw_box(hx, 13.6, hz, 38.0, 1.5, 50.0)
            # Hangar door facing runway
            glColor3f(0.22, 0.24, 0.28)
            _draw_box(hx - 18.1, 5.2, hz, 0.4, 10.4, 34.0)

        glEndList()

    def _build_aircraft_body_list(self) -> None:
        """Build static parts of the procedural aircraft in body space (-Z nose, +X right, +Y up)."""
        self._aircraft_body_list = glGenLists(1)
        glNewList(self._aircraft_body_list, GL_COMPILE)

        # Main fuselage core
        glColor3f(0.93, 0.95, 0.97)
        _draw_box(0.0, 0.0, -0.3, 1.15, 1.05, 3.6)
        # Forward engine cowling
        glColor3f(0.86, 0.88, 0.91)
        _draw_box(0.0, -0.05, -2.55, 0.88, 0.82, 1.1)
        # Nose cone
        glColor3f(0.18, 0.28, 0.56)
        _draw_box(0.0, -0.06, -3.25, 0.52, 0.50, 0.45)

        # Racing accent stripes along fuselage sides
        glColor3f(0.14, 0.38, 0.82)
        _draw_box(0.59, 0.02, -0.4, 0.03, 0.18, 3.4)
        _draw_box(-0.59, 0.02, -0.4, 0.03, 0.18, 3.4)

        # Tapered aft tailboom
        glColor3f(0.90, 0.92, 0.95)
        _draw_box(0.0, 0.06, 2.35, 0.72, 0.72, 1.9)
        _draw_box(0.0, 0.10, 3.65, 0.42, 0.48, 1.0)

        # Main wings (inboard + outboard panels with subtle dihedral)
        glColor3f(0.93, 0.95, 0.97)
        # Right wing
        _draw_tapered_wing_panel(0.55, 5.35, -0.10, 0.12, -1.05, 0.55, -0.55, 0.45, 0.18, 0.09)
        # Left wing
        _draw_tapered_wing_panel(-5.35, -0.55, 0.12, -0.10, -0.55, 0.45, -1.05, 0.55, 0.09, 0.18)

        # Wingtip accent caps
        glColor3f(0.85, 0.18, 0.18)
        _draw_box(5.40, 0.14, -0.05, 0.18, 0.14, 1.0)
        _draw_box(-5.40, 0.14, -0.05, 0.18, 0.14, 1.0)

        # Horizontal stabilizer
        glColor3f(0.90, 0.92, 0.95)
        _draw_tapered_wing_panel(0.20, 1.95, 0.22, 0.25, 3.25, 3.95, 3.55, 4.05, 0.10, 0.06)
        _draw_tapered_wing_panel(-1.95, -0.20, 0.25, 0.22, 3.55, 4.05, 3.25, 3.95, 0.06, 0.10)

        # Vertical tail fin
        glColor3f(0.16, 0.36, 0.78)
        glBegin(GL_QUADS)
        # Left side
        glNormal3f(-1, 0, 0)
        glVertex3f(-0.07, 0.25, 2.75)
        glVertex3f(-0.07, 0.25, 4.05)
        glVertex3f(-0.05, 1.65, 4.10)
        glVertex3f(-0.05, 1.65, 3.45)
        # Right side
        glNormal3f(1, 0, 0)
        glVertex3f(0.07, 0.25, 4.05)
        glVertex3f(0.07, 0.25, 2.75)
        glVertex3f(0.05, 1.65, 3.45)
        glVertex3f(0.05, 1.65, 4.10)
        # Top cap
        glNormal3f(0, 1, 0)
        glVertex3f(-0.05, 1.65, 4.10)
        glVertex3f(0.05, 1.65, 4.10)
        glVertex3f(0.05, 1.65, 3.45)
        glVertex3f(-0.05, 1.65, 3.45)
        # Leading edge
        glNormal3f(0, 0.3, -1)
        glVertex3f(-0.07, 0.25, 2.75)
        glVertex3f(-0.05, 1.65, 3.45)
        glVertex3f(0.05, 1.65, 3.45)
        glVertex3f(0.07, 0.25, 2.75)
        glEnd()

        # Cockpit canopy (translucent tinted glass)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glColor4f(0.14, 0.38, 0.62, 0.78)
        _draw_box(0.0, 0.74, -0.75, 0.88, 0.56, 1.95)
        glDisable(GL_BLEND)

        glEndList()

    def _draw_dynamic_aircraft(self, state: AircraftState, now: float) -> None:
        R_wb = quat_to_matrix(state.quat)
        mat4 = np.eye(4, dtype=np.float32)
        mat4[:3, :3] = R_wb.astype(np.float32)
        mat4[:3, 3] = state.pos.astype(np.float32)

        glPushMatrix()
        glMultMatrixf(mat4.T.flatten())

        # Static fuselage, wings, canopy
        glCallList(self._aircraft_body_list)

        # Articulated Flaps (inboard trailing edge, deflect down +Z/+Y hinge)
        flap_deg = float(state.flaps_deg)
        glColor3f(0.76, 0.79, 0.84)
        for sign in (-1.0, 1.0):
            glPushMatrix()
            glTranslatef(sign * 1.75, -0.04, 0.52)
            glRotatef(flap_deg, 1.0, 0.0, 0.0)  # +X rotation lowers trailing edge (+Z)
            _draw_box(0.0, 0.0, 0.22, 2.1, 0.07, 0.42)
            glPopMatrix()

        # Articulated Ailerons (outboard trailing edge, roll right -> right aileron UP, left DOWN)
        ail_deg = state.aileron_deflection * 20.0
        glColor3f(0.84, 0.25, 0.22)
        for sign in (-1.0, 1.0):
            glPushMatrix()
            glTranslatef(sign * 4.05, 0.07, 0.48)
            glRotatef(-sign * ail_deg, 1.0, 0.0, 0.0)
            _draw_box(0.0, 0.0, 0.18, 2.1, 0.06, 0.34)
            glPopMatrix()

        # Articulated Elevator (pitch up -> trailing edge UP -> negative X rotation)
        elev_deg = -state.elevator_deflection * 22.0
        glColor3f(0.84, 0.25, 0.22)
        glPushMatrix()
        glTranslatef(0.0, 0.24, 3.98)
        glRotatef(elev_deg, 1.0, 0.0, 0.0)
        _draw_box(0.0, 0.0, 0.18, 3.5, 0.06, 0.35)
        glPopMatrix()

        # Articulated Rudder (yaw right -> trailing edge right (+X) -> negative Y rotation)
        rud_deg = -state.rudder_deflection * 24.0
        glColor3f(0.86, 0.88, 0.92)
        glPushMatrix()
        glTranslatef(0.0, 0.95, 4.08)
        glRotatef(rud_deg, 0.0, 1.0, 0.0)
        _draw_box(0.0, 0.0, 0.22, 0.07, 1.32, 0.42)
        glPopMatrix()

        # Retractable Landing Gear (animated with state.gear_pos and suspension_compression)
        if state.gear_pos > 0.02:
            retract_angle = (1.0 - state.gear_pos) * 92.0
            comp_y = state.suspension_compression * 0.75

            # Nose gear
            glPushMatrix()
            glTranslatef(0.0, -0.45 + comp_y * 0.5, -2.35)
            glRotatef(-retract_angle, 1.0, 0.0, 0.0)
            glColor3f(0.32, 0.34, 0.38)
            _draw_box(0.0, -0.45, 0.0, 0.10, 0.90, 0.10)
            glColor3f(0.10, 0.10, 0.12)
            _draw_box(0.0, -0.94, 0.0, 0.20, 0.42, 0.42)
            glPopMatrix()

            # Main gear (left & right)
            for sign in (-1.0, 1.0):
                glPushMatrix()
                glTranslatef(sign * 1.35, -0.25 + comp_y, -0.15)
                glRotatef(sign * retract_angle, 0.0, 0.0, 1.0)
                glColor3f(0.32, 0.34, 0.38)
                _draw_box(0.0, -0.52, 0.0, 0.12, 1.05, 0.12)
                glColor3f(0.10, 0.10, 0.12)
                _draw_box(sign * 0.12, -1.10, 0.0, 0.24, 0.54, 0.54)
                glPopMatrix()

        # Spinning propeller disc & blades
        glDisable(GL_LIGHTING)
        prop_angle = (now * (450.0 + 1800.0 * state.throttle)) % 360.0
        glPushMatrix()
        glTranslatef(0.0, -0.05, -3.52)
        glRotatef(prop_angle, 0.0, 0.0, 1.0)
        glColor3f(0.16, 0.16, 0.18)
        _draw_box(0.0, 0.0, 0.0, 1.95, 0.10, 0.04)
        _draw_box(0.0, 0.0, 0.0, 0.10, 1.95, 0.04)
        glPopMatrix()

        # Wingtip navigation lights & blinking tail strobe
        glColor3f(1.0, 0.12, 0.12)
        _draw_box(-5.45, 0.16, -0.2, 0.18, 0.18, 0.18)
        glColor3f(0.12, 1.0, 0.25)
        _draw_box(5.45, 0.16, -0.2, 0.18, 0.18, 0.18)
        if (now % 1.2) < 0.12:
            glColor3f(1.0, 1.0, 1.0)
            _draw_box(0.0, 1.72, 4.02, 0.20, 0.20, 0.20)
        glEnable(GL_LIGHTING)

        glPopMatrix()

        # Ground contact shadow when within 120 m AGL
        gnd_y = terrain_height(float(state.pos[0]), float(state.pos[2]))
        agl = float(state.pos[1]) - gnd_y
        if 0.0 <= agl < 120.0:
            alpha = max(0.05, 0.42 * (1.0 - agl / 120.0))
            glDisable(GL_LIGHTING)
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            glColor4f(0.04, 0.05, 0.06, alpha)
            glPushMatrix()
            glTranslatef(float(state.pos[0]), gnd_y + 0.14, float(state.pos[2]))
            glRotatef(state.heading_deg * -1.0, 0.0, 1.0, 0.0)
            glBegin(GL_QUADS)
            glVertex3f(-5.4, 0.0, 0.6)
            glVertex3f(5.4, 0.0, 0.6)
            glVertex3f(5.4, 0.0, -0.9)
            glVertex3f(-5.4, 0.0, -0.9)
            glVertex3f(-0.7, 0.0, 4.1)
            glVertex3f(0.7, 0.0, 4.1)
            glVertex3f(0.7, 0.0, -3.4)
            glVertex3f(-0.7, 0.0, -3.4)
            glEnd()
            glPopMatrix()
            glDisable(GL_BLEND)
            glEnable(GL_LIGHTING)

    def _draw_cockpit_frame(self) -> None:
        """Draw subtle cockpit windshield struts in Cockpit camera mode."""
        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()
        glDisable(GL_LIGHTING)
        glDisable(GL_DEPTH_TEST)
        glColor3f(0.08, 0.09, 0.11)
        # Left & right canopy pillars
        glBegin(GL_QUADS)
        glVertex3f(-0.92, -0.60, -1.0)
        glVertex3f(-0.85, -0.60, -1.0)
        glVertex3f(-0.56, 0.56, -1.0)
        glVertex3f(-0.62, 0.56, -1.0)

        glVertex3f(0.85, -0.60, -1.0)
        glVertex3f(0.92, -0.60, -1.0)
        glVertex3f(0.62, 0.56, -1.0)
        glVertex3f(0.56, 0.56, -1.0)

        # Lower cowling glare-shield rim
        glVertex3f(-0.95, -0.62, -1.0)
        glVertex3f(0.95, -0.62, -1.0)
        glVertex3f(0.68, -0.44, -1.0)
        glVertex3f(-0.68, -0.44, -1.0)
        glEnd()
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_LIGHTING)
        glPopMatrix()

    def _draw_papi_lights(self, state: AircraftState, cam_pos: np.ndarray) -> None:
        """Render the 4-light PAPI glide-slope array near the touchdown zone."""
        glDisable(GL_LIGHTING)
        glDisable(GL_FOG)

        # Approach distance along runway axis south of PAPI_Z
        dz = max(1.0, float(state.pos[2]) - config.PAPI_Z)
        elev_deg = math.degrees(math.atan2(max(0.0, float(state.pos[1])), dz))

        for i, thresh_deg in enumerate(config.PAPI_LIGHT_ANGLES_DEG):
            lx = config.PAPI_X - i * 7.0
            lz = config.PAPI_Z
            ly = 1.6

            # Light housing box
            glColor3f(0.12, 0.12, 0.14)
            _draw_box(lx, 0.8, lz, 2.2, 1.5, 2.0)

            is_white = elev_deg >= thresh_deg
            if is_white:
                glColor3f(1.0, 0.98, 0.92)
            else:
                glColor3f(1.0, 0.12, 0.10)

            # Scale glow size with distance so PAPI stays legible from 3+ NM out
            dist = float(np.linalg.norm(cam_pos - np.array([lx, ly, lz])))
            glow = max(0.85, min(9.5, dist * 0.0022))
            _draw_box(lx, ly, lz + 0.8, glow * 1.4, glow * 1.1, glow * 0.6)

        glEnable(GL_FOG)
        glEnable(GL_LIGHTING)

    def _draw_tower_beacon(self, now: float) -> None:
        tx, _ty, tz = config.TOWER_POS
        if (now % 1.4) < 0.45:
            glDisable(GL_LIGHTING)
            glDisable(GL_FOG)
            glColor3f(1.0, 0.15, 0.12)
            _draw_box(tx, 35.3, tz, 0.9, 0.9, 0.9)
            glEnable(GL_FOG)
            glEnable(GL_LIGHTING)

    def _draw_waypoint_rings(self, state: AircraftState, now: float) -> None:
        glDisable(GL_LIGHTING)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_LINE_SMOOTH)

        segs = 24
        for idx, (wx, wy, wz, wh_deg, rad) in enumerate(config.WAYPOINT_RINGS):
            passed = idx in state.waypoints_passed
            glPushMatrix()
            glTranslatef(wx, wy, wz)
            glRotatef(-wh_deg, 0.0, 1.0, 0.0)
            glRotatef(now * 28.0 + idx * 25.0, 0.0, 0.0, 1.0)

            if passed:
                glColor4f(0.25, 0.95, 0.45, 0.45)
            else:
                pulse = 0.68 + 0.25 * math.sin(now * 3.2 + idx)
                glColor4f(0.15, 0.90, 1.0, pulse)

            glLineWidth(3.0)
            glBegin(GL_LINE_LOOP)
            for s in range(segs):
                a = (2.0 * math.pi * s) / segs
                glVertex3f(rad * math.cos(a), rad * math.sin(a), 0.0)
            glEnd()

            # Inner thin ring
            glLineWidth(1.5)
            glBegin(GL_LINE_LOOP)
            for s in range(segs):
                a = (2.0 * math.pi * s) / segs
                glVertex3f(rad * 0.86 * math.cos(a), rad * 0.86 * math.sin(a), 0.0)
            glEnd()
            glPopMatrix()

        glLineWidth(1.0)
        glDisable(GL_LINE_SMOOTH)
        glDisable(GL_BLEND)
        glEnable(GL_LIGHTING)

    def _compute_camera(self, state: AircraftState, dt: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        R_wb = quat_to_matrix(state.quat)
        fwd = -R_wb[:, 2]
        up = R_wb[:, 1]

        if self.camera_mode_idx == 1:
            # Cockpit view: 1:1 aligned with aircraft orientation for true horizon alignment
            eye = state.pos + R_wb @ np.array([0.0, 0.78, -0.45], dtype=np.float64)
            target = eye + fwd * 120.0
            return eye, target, up

        if self.camera_mode_idx == 2:
            # Tower / Free Orbit around aircraft
            yaw_r = math.radians(self.orbit_yaw_deg)
            pitch_r = math.radians(self.orbit_pitch_deg)
            cp = math.cos(pitch_r)
            offset = np.array(
                [
                    self.orbit_dist * cp * math.sin(yaw_r),
                    self.orbit_dist * math.sin(pitch_r),
                    self.orbit_dist * cp * math.cos(yaw_r),
                ],
                dtype=np.float64,
            )
            eye = state.pos + offset
            gnd = terrain_height(float(eye[0]), float(eye[2]))
            if eye[1] < gnd + 1.5:
                eye[1] = gnd + 1.5
            return eye, state.pos + np.array([0.0, 0.5, 0.0]), np.array([0.0, 1.0, 0.0])

        # Default 0: Smooth spring-damped Chase Cam tracking velocity and orientation
        speed = float(np.linalg.norm(state.vel))
        vel_dir = state.vel / speed if speed > 6.0 else fwd
        blend = min(0.55, max(0.0, (speed - 6.0) / 50.0) * 0.55)
        track_dir = fwd * (1.0 - blend) + vel_dir * blend
        track_norm = float(np.linalg.norm(track_dir))
        if track_norm > 1e-6:
            track_dir /= track_norm
        else:
            track_dir = fwd

        desired_pos = state.pos - track_dir * config.CHASE_DISTANCE + np.array([0.0, config.CHASE_HEIGHT, 0.0])
        gnd_cam = terrain_height(float(desired_pos[0]), float(desired_pos[2]))
        if desired_pos[1] < gnd_cam + 1.8:
            desired_pos[1] = gnd_cam + 1.8

        desired_look = state.pos + fwd * 14.0 + np.array([0.0, 0.6, 0.0])

        if not self.cam_initialized:
            self.cam_pos = desired_pos.copy()
            self.cam_look = desired_look.copy()
            self.cam_initialized = True
        else:
            alpha_p = 1.0 - math.exp(-config.CHASE_POS_STIFFNESS * dt)
            alpha_l = 1.0 - math.exp(-config.CHASE_LOOK_STIFFNESS * dt)
            self.cam_pos += (desired_pos - self.cam_pos) * alpha_p
            self.cam_look += (desired_look - self.cam_look) * alpha_l

        cam_gnd = terrain_height(float(self.cam_pos[0]), float(self.cam_pos[2]))
        if self.cam_pos[1] < cam_gnd + 1.2:
            self.cam_pos[1] = cam_gnd + 1.2

        return self.cam_pos.copy(), self.cam_look.copy(), np.array([0.0, 1.0, 0.0])

    def render(self, state: AircraftState, dt: float) -> None:
        """Render the complete 3D scene."""
        now = time.perf_counter()

        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        gluPerspective(config.FOV_DEG, self.width / float(self.height), config.NEAR_CLIP, config.FAR_CLIP)

        eye, target, cam_up = self._compute_camera(state, dt)

        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()
        gluLookAt(
            float(eye[0]),
            float(eye[1]),
            float(eye[2]),
            float(target[0]),
            float(target[1]),
            float(target[2]),
            float(cam_up[0]),
            float(cam_up[1]),
            float(cam_up[2]),
        )

        # 1. Sky dome centered on camera (no depth write, no lighting, no fog)
        glDisable(GL_LIGHTING)
        glDisable(GL_FOG)
        glDepthMask(False)
        glPushMatrix()
        glTranslatef(float(eye[0]), float(eye[1]) * 0.25, float(eye[2]))
        glCallList(self._sky_list)
        glPopMatrix()
        glDepthMask(True)
        glEnable(GL_FOG)
        glEnable(GL_LIGHTING)

        # Restore sun directional light in world space
        glLightfv(GL_LIGHT0, GL_POSITION, (0.45, 0.65, -0.60, 0.0))

        # 2. Terrain, Airport, Tower Beacon, PAPI, Waypoints
        glCallList(self._terrain_list)
        glCallList(self._airport_list)
        self._draw_tower_beacon(now)
        self._draw_papi_lights(state, eye)
        self._draw_waypoint_rings(state, now)

        # 3. Aircraft (skip full aircraft body in Cockpit mode so canopy doesn't clip camera)
        if self.camera_mode_idx != 1:
            self._draw_dynamic_aircraft(state, now)
        else:
            self._draw_cockpit_frame()
