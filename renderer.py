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
from OpenGL.GL import (
    GL_LEQUAL,
    GL_LESS,
    GL_LINEAR_MIPMAP_LINEAR,
    GL_MULTISAMPLE,
    GL_POLYGON_OFFSET_FILL,
    GL_REPEAT,
    GL_RGB,
    GL_TEXTURE_2D,
    GL_TEXTURE_COORD_ARRAY,
    GL_TEXTURE_MAG_FILTER,
    GL_TEXTURE_MIN_FILTER,
    GL_TEXTURE_WRAP_S,
    GL_TEXTURE_WRAP_T,
    GL_UNSIGNED_BYTE,
    glBindTexture,
    glDepthFunc,
    glGenTextures,
    glPolygonOffset,
    glTexCoordPointer,
    glTexParameteri,
)
from OpenGL.GL import GL_TEXTURE0, GL_TEXTURE1, glActiveTexture, glClientActiveTexture
from OpenGL.GLU import gluBuild2DMipmaps, gluLookAt, gluPerspective

import config
import meshes
import world
from physics import AircraftState, quat_to_matrix, terrain_height


def _draw_arrays(mode: int, verts: np.ndarray, norms: np.ndarray | None, cols: np.ndarray, uvs: np.ndarray | None = None) -> None:
    """Draw (or compile into the current display list) flat vertex arrays."""
    if len(verts) == 0:
        return
    glEnableClientState(GL_VERTEX_ARRAY)
    glEnableClientState(GL_COLOR_ARRAY)
    glVertexPointer(3, GL_FLOAT, 0, np.ascontiguousarray(verts, dtype=np.float32))
    glColorPointer(3, GL_FLOAT, 0, np.ascontiguousarray(cols, dtype=np.float32))
    if norms is not None:
        glEnableClientState(GL_NORMAL_ARRAY)
        glNormalPointer(GL_FLOAT, 0, np.ascontiguousarray(norms, dtype=np.float32))
    if uvs is not None:
        glEnableClientState(GL_TEXTURE_COORD_ARRAY)
        glTexCoordPointer(2, GL_FLOAT, 0, np.ascontiguousarray(uvs, dtype=np.float32))
    glDrawArrays(mode, 0, len(verts))
    if uvs is not None:
        glDisableClientState(GL_TEXTURE_COORD_ARRAY)
    if norms is not None:
        glDisableClientState(GL_NORMAL_ARRAY)
    glDisableClientState(GL_COLOR_ARRAY)
    glDisableClientState(GL_VERTEX_ARRAY)


def _nearest(x: np.ndarray, z: np.ndarray, cam: np.ndarray, max_dist: float, max_count: int) -> np.ndarray:
    """Indices of the points within max_dist of the camera, closest first, at most max_count."""
    d2 = (x - cam[0]) ** 2 + (z - cam[2]) ** 2
    idx = np.nonzero(d2 < max_dist * max_dist)[0]
    if len(idx) > max_count:
        idx = idx[np.argpartition(d2[idx], max_count)[:max_count]]
    return idx


def _window_texture_rgb(size: int = 64) -> bytes:
    """One window bay (4 m x 3.4 m floor) for building facades: wall frame + glass, some lit."""
    img = np.full((size, size, 3), 225, dtype=np.uint8)  # wall (tinted by vertex colour)
    y0, y1 = int(size * 0.22), int(size * 0.82)
    x0, x1 = int(size * 0.14), int(size * 0.86)
    img[y0:y1, x0:x1] = (70, 92, 118)  # glass
    img[y0:y1, x0:x1][:, :, :] = np.clip(img[y0:y1, x0:x1] + np.linspace(0, 40, y1 - y0)[:, None, None], 0, 255).astype(np.uint8)
    img[y0 - 2:y0, x0:x1] = 160  # sill shadow
    return img.tobytes()


def _ground_detail_rgb(size: int = 256, seed: int = 7) -> bytes:
    """Tileable grey detail texture for the terrain: a patchwork of fields plus fine speckle.

    The terrain mesh is coarse (~250 m per cell), so on its own the ground looks the same at
    300 ft and 3000 ft. Modulating it with this texture gives the eye a sense of height and speed.
    """
    rng = np.random.default_rng(seed)

    def periodic_noise(cells: int) -> np.ndarray:
        g = rng.random((cells, cells))
        t = np.arange(size) * cells / size
        i0 = np.floor(t).astype(int)
        f = t - i0
        f = f * f * (3 - 2 * f)
        i1 = (i0 + 1) % cells
        a = g[i0][:, i0] * (1 - f)[None, :] + g[i0][:, i1] * f[None, :]
        b = g[i1][:, i0] * (1 - f)[None, :] + g[i1][:, i1] * f[None, :]
        return a * (1 - f)[:, None] + b * f[:, None]

    # Fields: an 8x8 grid of plots, each split once along a random axis, each with its own shade
    cells = 8
    cs = size // cells
    fields = np.zeros((size, size))
    for i in range(cells):
        for j in range(cells):
            block = rng.uniform(0.70, 1.0, 2)
            split = int(rng.integers(cs // 4, 3 * cs // 4))
            if rng.random() < 0.5:
                fields[i * cs:i * cs + split, j * cs:(j + 1) * cs] = block[0]
                fields[i * cs + split:(i + 1) * cs, j * cs:(j + 1) * cs] = block[1]
            else:
                fields[i * cs:(i + 1) * cs, j * cs:j * cs + split] = block[0]
                fields[i * cs:(i + 1) * cs, j * cs + split:(j + 1) * cs] = block[1]
    # Hedgerows along plot edges
    edge = np.zeros((size, size), dtype=bool)
    edge[::cs, :] = edge[:, ::cs] = True
    fields[edge] *= 0.72
    lum = 0.55 * fields + 0.25 * periodic_noise(16) + 0.12 * periodic_noise(64) + 0.08 * rng.random((size, size))
    lum = 0.62 + 0.38 * (lum - lum.min()) / (lum.max() - lum.min())
    img = np.repeat((lum * 255).astype(np.uint8)[..., None], 3, axis=-1)
    return img.tobytes()


def _ground_fine_rgb(size: int = 128, seed: int = 11) -> bytes:
    """Tileable fine speckle averaging ~0.9, for the terrain's second texture unit."""
    rng = np.random.default_rng(seed)
    n = rng.random((size, size))
    # Blur a little (wrapping) so it reads as clumps rather than pixel noise
    n = (n + np.roll(n, 1, 0) + np.roll(n, -1, 0) + np.roll(n, 1, 1) + np.roll(n, -1, 1)) / 5.0
    n = (n - n.min()) / (n.max() - n.min())
    rows = 0.5 + 0.5 * np.sin(np.arange(size) * (2 * np.pi * 16 / size))  # faint furrows
    lum = 0.78 + 0.16 * n + 0.06 * rows[None, :]
    return np.repeat((np.clip(lum, 0, 1) * 255).astype(np.uint8)[..., None], 3, axis=-1).tobytes()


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
        self._sky_list: int = 0
        self._city_list: int = 0
        self._tree_list: int = 0
        self._cloud_list: int = 0
        self._window_tex: int = 0
        self._model_lists: dict[str, int] = {}
        self.aircraft_model = "trainer"

        # Moving traffic and pedestrians (positions computed each frame near the camera)
        self._car_lanes = np.zeros((0, 5))
        self._car_params = np.zeros((0, 4))
        self._car_cols = np.zeros((0, 3))
        self._walks = np.zeros((0, 5))
        self._ped_params = np.zeros((0, 3))
        self._ped_cols = np.zeros((0, 3))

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

        glClearColor(0.70, 0.82, 0.93, 1.0)
        glEnable(GL_MULTISAMPLE)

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
        glFogf(GL_FOG_START, config.FOG_START)
        glFogf(GL_FOG_END, config.FOG_END)
        glFogfv(GL_FOG_COLOR, (0.70, 0.82, 0.93, 1.0))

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
        self._build_window_texture()
        self._build_sky_list()
        self._build_terrain_list()
        self._build_airport_list()
        self._build_city_lists()
        self._build_tree_list()
        self._build_cloud_list()
        self._build_aircraft_models()

    def _build_window_texture(self) -> None:
        self._window_tex = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, self._window_tex)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        gluBuild2DMipmaps(GL_TEXTURE_2D, GL_RGB, 64, 64, GL_RGB, GL_UNSIGNED_BYTE, _window_texture_rgb(64))
        glBindTexture(GL_TEXTURE_2D, 0)

        self._ground_tex = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, self._ground_tex)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        gluBuild2DMipmaps(GL_TEXTURE_2D, GL_RGB, 256, 256, GL_RGB, GL_UNSIGNED_BYTE, _ground_detail_rgb(256))
        glBindTexture(GL_TEXTURE_2D, 0)

        # Fine speckle (grass clumps, furrows) on a second texture unit, repeating every ~150 m.
        # It shrinks visibly as you climb, which is what gives the ground a sense of height.
        self._ground_fine_tex = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, self._ground_fine_tex)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        gluBuild2DMipmaps(GL_TEXTURE_2D, GL_RGB, 128, 128, GL_RGB, GL_UNSIGNED_BYTE, _ground_fine_rgb(128))
        glBindTexture(GL_TEXTURE_2D, 0)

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
        nx, nz = config.TERRAIN_GRID
        xs = np.linspace(world.WORLD_X[0], world.WORLD_X[1], nx)
        zs = np.linspace(world.WORLD_Z[0], world.WORLD_Z[1], nz)
        Xg, Zg = np.meshgrid(xs, zs, indexing="ij")
        Yg = terrain_height(Xg, Zg)

        # Finite-difference normals
        dx = xs[1] - xs[0]
        dz = zs[1] - zs[0]
        dYdX = np.gradient(Yg, dx, axis=0)
        dYdZ = np.gradient(Yg, dz, axis=1)
        N = np.stack([-dYdX, np.ones_like(Yg), -dYdZ], axis=-1)
        N /= np.linalg.norm(N, axis=-1, keepdims=True)
        slope = 1.0 - N[..., 1]  # 0 flat .. ~1 cliff

        # Colour: farmland patchwork in the lowlands, forest-green hills, rock on steep
        # slopes, snow on high peaks, sand and red rock around Mesa Junction, water in lakes.
        patch = world._hash_noise(Xg, Zg, 520.0, 5.0)
        patch2 = world._hash_noise(Xg, Zg, 230.0, 8.0)
        fine = world._hash_noise(Xg, Zg, 90.0, 13.0)
        grass = np.stack([0.30 + 0.06 * patch, 0.47 + 0.07 * patch2, 0.22 + 0.03 * patch], -1)
        field_mix = np.clip((patch2 - 0.25) * 3.0, 0.0, 1.0)[..., None] * (Yg < 140.0)[..., None]
        fields = np.stack([0.55 + 0.08 * patch, 0.52 + 0.06 * patch2, 0.30 + 0.03 * fine], -1)
        col = grass * (1.0 - field_mix * 0.8) + fields * field_mix * 0.8
        forest = np.array([0.17, 0.33, 0.17]) * (1.0 + 0.08 * fine[..., None])
        forest_mix = np.clip((Yg - 110.0) / 120.0, 0.0, 1.0)[..., None] * np.clip(1.4 - slope[..., None] * 4.0, 0.0, 1.0)
        col = col * (1.0 - forest_mix) + forest * forest_mix
        rock = np.array([0.47, 0.44, 0.40]) * (1.0 + 0.10 * fine[..., None])
        rock_mix = np.clip((slope[..., None] - 0.12) * 5.0, 0.0, 1.0) * np.clip(Yg[..., None] / 120.0, 0.0, 1.0)
        col = col * (1.0 - rock_mix) + rock * rock_mix
        snow_mix = np.clip((Yg - 900.0 - 120.0 * fine) / 160.0, 0.0, 1.0)[..., None] * np.clip(1.2 - slope[..., None] * 2.0, 0.0, 1.0)
        col = col * (1.0 - snow_mix) + np.array([0.93, 0.94, 0.96]) * snow_mix
        ms = world.AIRPORTS[3]
        desert = (1.0 - world._smoothstep((np.hypot(Xg - ms.x, Zg - (ms.z - 1500.0)) - 9000.0) / 5000.0))[..., None]
        sand = np.stack([0.76 + 0.05 * patch, 0.62 + 0.05 * patch2, np.full_like(patch, 0.42)], -1)
        redrock = np.array([0.66, 0.38, 0.25]) * (1.0 + 0.08 * fine[..., None])
        desert_col = sand * (1.0 - np.clip((Yg[..., None] - 30.0) / 80.0, 0.0, 1.0)) + redrock * np.clip((Yg[..., None] - 30.0) / 80.0, 0.0, 1.0)
        col = col * (1.0 - desert) + desert_col * desert
        water = world.lake_mask(Xg, Zg)[..., None]
        col = col * (1.0 - water) + np.array(world.WATER_COLOR) * water
        N = N * (1.0 - water) + np.array([0.0, 1.0, 0.0]) * water

        verts = np.stack([Xg, Yg, Zg], axis=-1).reshape(-1, 3).astype(np.float32)
        norms = N.reshape(-1, 3).astype(np.float32)
        # The detail texture averages ~0.8, so brighten the base colour to keep overall tone
        cols = np.clip(col * 1.36, 0.0, 1.0).reshape(-1, 3).astype(np.float32)
        uvs = (np.stack([Xg, Zg], axis=-1).reshape(-1, 2) / config.GROUND_DETAIL_TILE_M).astype(np.float32)
        uvs_fine = (np.stack([Xg, Zg], axis=-1).reshape(-1, 2) / config.GROUND_FINE_TILE_M).astype(np.float32)

        ii, jj = np.meshgrid(np.arange(nx - 1), np.arange(nz - 1), indexing="ij")
        v00 = (ii * nz + jj).ravel()
        v01 = (ii * nz + (jj + 1)).ravel()
        v10 = ((ii + 1) * nz + jj).ravel()
        v11 = ((ii + 1) * nz + (jj + 1)).ravel()
        indices = np.concatenate(
            [np.stack([v00, v01, v10], axis=1), np.stack([v10, v01, v11], axis=1)],
            axis=0,
        ).astype(np.uint32).ravel()

        self._terrain_list = glGenLists(1)
        glNewList(self._terrain_list, GL_COMPILE)
        glEnableClientState(GL_VERTEX_ARRAY)
        glEnableClientState(GL_NORMAL_ARRAY)
        glEnableClientState(GL_COLOR_ARRAY)
        glVertexPointer(3, GL_FLOAT, 0, verts)
        glNormalPointer(GL_FLOAT, 0, norms)
        glColorPointer(3, GL_FLOAT, 0, cols)
        glEnableClientState(GL_TEXTURE_COORD_ARRAY)
        glTexCoordPointer(2, GL_FLOAT, 0, uvs)
        glEnable(GL_TEXTURE_2D)
        glBindTexture(GL_TEXTURE_2D, self._ground_tex)
        glClientActiveTexture(GL_TEXTURE1)
        glEnableClientState(GL_TEXTURE_COORD_ARRAY)
        glTexCoordPointer(2, GL_FLOAT, 0, uvs_fine)
        glActiveTexture(GL_TEXTURE1)
        glEnable(GL_TEXTURE_2D)
        glBindTexture(GL_TEXTURE_2D, self._ground_fine_tex)
        glDrawElements(GL_TRIANGLES, len(indices), GL_UNSIGNED_INT, indices)
        glBindTexture(GL_TEXTURE_2D, 0)
        glDisable(GL_TEXTURE_2D)
        glDisableClientState(GL_TEXTURE_COORD_ARRAY)
        glActiveTexture(GL_TEXTURE0)
        glClientActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, 0)
        glDisable(GL_TEXTURE_2D)
        glDisableClientState(GL_TEXTURE_COORD_ARRAY)
        glDisableClientState(GL_COLOR_ARRAY)
        glDisableClientState(GL_NORMAL_ARRAY)
        glDisableClientState(GL_VERTEX_ARRAY)
        glEndList()

    # ------------------------------------------------------------------
    # Cities: buildings, roads, and the data for moving cars and people
    # ------------------------------------------------------------------
    def _build_city_lists(self) -> None:
        palette = np.array(
            [
                (0.82, 0.80, 0.76), (0.72, 0.74, 0.78), (0.86, 0.78, 0.66), (0.62, 0.66, 0.72),
                (0.78, 0.70, 0.62), (0.90, 0.88, 0.84), (0.55, 0.62, 0.70), (0.74, 0.62, 0.55),
            ]
        )
        desert_palette = np.array(
            [(0.86, 0.74, 0.58), (0.80, 0.66, 0.50), (0.90, 0.82, 0.68), (0.76, 0.60, 0.46)] * 2
        )
        roof_cols = np.array([(0.55, 0.25, 0.20), (0.40, 0.30, 0.26), (0.30, 0.32, 0.36), (0.60, 0.35, 0.25)])
        rng = np.random.default_rng(99)

        wall_parts, roof_parts, flat_roofs, road_quads = [], [], [], []
        lanes, walks = [], []
        for city in world.CITIES:
            lay = world.city_layout(city)
            b = lay.buildings
            if len(b):
                pal = desert_palette if city.style == "desert" else palette
                cols = pal[b[:, 5].astype(int) % len(pal)]
                gy = 0.0  # cities sit on flattened ground
                centers = np.stack([b[:, 0], gy + b[:, 4] * 0.5, b[:, 1]], 1)
                sizes = np.stack([b[:, 2], b[:, 4], b[:, 3]], 1)
                wall_parts.append(meshes.building_walls(centers, sizes, cols))
                pitched = b[:, 6] > 0.5
                if np.any(pitched):
                    rc = roof_cols[rng.integers(0, len(roof_cols), int(pitched.sum()))]
                    roof_parts.append(meshes.hip_roofs(centers[pitched], sizes[pitched], rc))
                flat = ~pitched
                if np.any(flat):
                    top_c = np.stack([b[flat, 0], b[flat, 4] + 0.05, b[flat, 1]], 1)
                    top_s = np.stack([b[flat, 2], np.full(int(flat.sum()), 0.1), b[flat, 3]], 1)
                    flat_roofs.append(meshes.boxes(top_c, top_s, cols[flat] * 0.62))
            for x0, z0, x1, z1, w in lay.roads:
                road_quads.append((x0, z0, x1, z1, w))
            if len(lay.car_lanes):
                lanes.append(lay.car_lanes)
            if len(lay.sidewalks):
                walks.append(lay.sidewalks)

        self._city_list = glGenLists(1)
        glNewList(self._city_list, GL_COMPILE)
        # Roads first, pulled toward the camera so they never flicker into the ground
        glEnable(GL_POLYGON_OFFSET_FILL)
        glPolygonOffset(-2.0, -4.0)
        glBegin(GL_QUADS)
        glNormal3f(0.0, 1.0, 0.0)
        for x0, z0, x1, z1, w in road_quads:
            length = math.hypot(x1 - x0, z1 - z0)
            if length < 1.0:
                continue
            nx_, nz_ = -(z1 - z0) / length * w * 0.5, (x1 - x0) / length * w * 0.5
            steps = max(1, int(length // 60.0))
            glColor3f(0.20, 0.21, 0.23)
            for k in range(steps):
                t0, t1 = k / steps, (k + 1) / steps
                ax, az = x0 + (x1 - x0) * t0, z0 + (z1 - z0) * t0
                bx, bz = x0 + (x1 - x0) * t1, z0 + (z1 - z0) * t1
                ya = terrain_height(ax, az) + 0.15
                yb = terrain_height(bx, bz) + 0.15
                glVertex3f(ax - nx_, ya, az - nz_)
                glVertex3f(ax + nx_, ya, az + nz_)
                glVertex3f(bx + nx_, yb, bz + nz_)
                glVertex3f(bx - nx_, yb, bz - nz_)
        glEnd()
        glDisable(GL_POLYGON_OFFSET_FILL)

        glEnable(GL_TEXTURE_2D)
        glBindTexture(GL_TEXTURE_2D, self._window_tex)
        for v, n, c, uv in wall_parts:
            _draw_arrays(GL_QUADS, v, n, c, uv)
        glBindTexture(GL_TEXTURE_2D, 0)
        glDisable(GL_TEXTURE_2D)
        for v, n, c in flat_roofs:
            _draw_arrays(GL_QUADS, v, n, c)
        for v, n, c in roof_parts:
            _draw_arrays(GL_TRIANGLES, v, n, c)
        glEndList()

        # Car lanes: x0, z0, x1, z1, length; each car: lane index, phase, speed, colour index
        if lanes:
            L = np.concatenate(lanes)
            length = np.hypot(L[:, 2] - L[:, 0], L[:, 3] - L[:, 1])
            self._car_lanes = np.column_stack([L, length])
            counts = np.maximum(1, (length / config.CAR_SPACING_M).astype(int))
            lane_idx = np.repeat(np.arange(len(L)), counts)
            n_cars = len(lane_idx)
            car_rng = np.random.default_rng(7)
            self._car_params = np.column_stack(
                [lane_idx, car_rng.random(n_cars), car_rng.uniform(9.0, 16.0, n_cars), car_rng.integers(0, 8, n_cars)]
            )
            car_palette = np.array(
                [(0.80, 0.10, 0.10), (0.95, 0.95, 0.95), (0.10, 0.10, 0.12), (0.15, 0.30, 0.70),
                 (0.60, 0.62, 0.66), (0.95, 0.80, 0.15), (0.10, 0.45, 0.25), (0.45, 0.10, 0.40)]
            )
            self._car_cols = car_palette[self._car_params[:, 3].astype(int)]
        if walks:
            W = np.concatenate(walks)
            length = np.hypot(W[:, 2] - W[:, 0], W[:, 3] - W[:, 1])
            self._walks = np.column_stack([W, length])
            counts = np.maximum(2, (length / config.PEDESTRIAN_SPACING_M).astype(int))
            walk_idx = np.repeat(np.arange(len(W)), counts)
            n_ped = len(walk_idx)
            ped_rng = np.random.default_rng(17)
            self._ped_params = np.column_stack([walk_idx, ped_rng.random(n_ped), ped_rng.uniform(1.1, 1.7, n_ped)])
            shirts = np.array(
                [(0.85, 0.20, 0.20), (0.20, 0.40, 0.85), (0.95, 0.85, 0.30), (0.25, 0.65, 0.35),
                 (0.95, 0.95, 0.95), (0.15, 0.15, 0.18), (0.90, 0.50, 0.15), (0.60, 0.30, 0.70)]
            )
            self._ped_cols = shirts[ped_rng.integers(0, len(shirts), n_ped)]

    def _build_tree_list(self) -> None:
        """Scatter forests and lone trees over open countryside."""
        rng = np.random.default_rng(1234)
        n = config.TREE_CANDIDATES
        x = rng.uniform(world.WORLD_X[0] * 0.7, world.WORLD_X[1] * 0.7, n)
        z = rng.uniform(world.WORLD_Z[0] * 0.7, world.WORLD_Z[1] * 0.7, n)
        y = terrain_height(x, z)
        open_land = world._flatten_mask(x, z) > 0.85
        forest = world._hash_noise(x, z, 1500.0, 31.0) > 0.05
        ms = world.AIRPORTS[3]
        not_desert = np.hypot(x - ms.x, z - (ms.z - 1500.0)) > 12000.0
        keep = open_land & forest & not_desert & (y > 2.0) & (y < 820.0)
        # thin trees on steep ground
        eps = 25.0
        slope = np.abs(terrain_height(x + eps, z) - y) / eps + np.abs(terrain_height(x, z + eps) - y) / eps
        keep &= slope < 0.9
        x, y, z = x[keep], y[keep], z[keep]
        m = len(x)
        h = rng.uniform(9.0, 18.0, m)
        r = h * rng.uniform(0.28, 0.38, m)
        g = rng.uniform(0.0, 1.0, m)
        cols = np.stack([0.10 + 0.08 * g, 0.28 + 0.12 * g, 0.12 + 0.05 * g], 1)
        bases = np.stack([x, y + h * 0.18, z], 1)
        v, nrm, c = meshes.cones(bases, h, r, cols, segs=5)
        trunks = meshes.boxes(np.stack([x, y + h * 0.1, z], 1), np.stack([r * 0.25, h * 0.2, r * 0.25], 1), np.tile([0.35, 0.25, 0.15], (m, 1)), top=False)
        self._tree_list = glGenLists(1)
        glNewList(self._tree_list, GL_COMPILE)
        _draw_arrays(GL_TRIANGLES, v, nrm, c)
        _draw_arrays(GL_QUADS, *trunks)
        glEndList()

    def _build_cloud_list(self) -> None:
        """Fair-weather cumulus: clusters of flat-bottomed puffs around 1,800 m."""
        rng = np.random.default_rng(55)
        centres, radii = [], []
        for _ in range(config.CLOUD_COUNT):
            cx = rng.uniform(world.WORLD_X[0], world.WORLD_X[1])
            cz = rng.uniform(world.WORLD_Z[0], world.WORLD_Z[1])
            cy = rng.uniform(1700.0, 2300.0)
            size = rng.uniform(220.0, 520.0)
            for _p in range(rng.integers(4, 8)):
                off = rng.normal(0.0, size * 0.6, 2)
                rr = size * rng.uniform(0.5, 1.0)
                centres.append((cx + off[0], cy, cz + off[1]))
                radii.append((rr, rr * rng.uniform(0.55, 0.8), rr))
        c = np.array(centres)
        rad = np.array(radii)
        v, n, col = meshes.ellipsoids(c, rad, np.tile([1.0, 1.0, 1.0], (len(c), 1)), rings=4, segs=9)
        self._cloud_list = glGenLists(1)
        glNewList(self._cloud_list, GL_COMPILE)
        _draw_arrays(GL_TRIANGLES, v, None, col * 0.97)
        glEndList()

    def _draw_traffic(self, cam: np.ndarray, now: float) -> None:
        """Cars on city streets and people on pavements, only near the camera."""
        cam_agl = float(cam[1]) - terrain_height(float(cam[0]), float(cam[2]))
        if len(self._car_params) and cam_agl < config.TRAFFIC_MAX_CAMERA_AGL:
            P = self._car_params
            L = self._car_lanes[P[:, 0].astype(int)]
            frac = (P[:, 1] + now * P[:, 2] / np.maximum(1.0, L[:, 4])) % 1.0
            x = L[:, 0] + (L[:, 2] - L[:, 0]) * frac
            z = L[:, 1] + (L[:, 3] - L[:, 1]) * frac
            near = _nearest(x, z, cam, config.TRAFFIC_DRAW_DIST, config.MAX_CARS_DRAWN)
            if len(near):
                x, z, L, cols = x[near], z[near], L[near], self._car_cols[near]
                hdg = np.arctan2(L[:, 2] - L[:, 0], -(L[:, 3] - L[:, 1]))
                y = terrain_height(x, z) + 0.15
                k = len(x)
                centres = np.concatenate([np.stack([x, y + 0.55, z], 1), np.stack([x, y + 1.25, z], 1)])
                sizes = np.concatenate([np.tile([1.8, 0.8, 4.4], (k, 1)), np.tile([1.6, 0.6, 2.2], (k, 1))])
                colours = np.concatenate([cols, np.tile([0.20, 0.28, 0.36], (k, 1))])
                _draw_arrays(GL_QUADS, *meshes.oriented_boxes(centres, sizes, np.concatenate([-hdg, -hdg]), colours))
        if len(self._ped_params) and cam_agl < config.PEOPLE_MAX_CAMERA_AGL:
            P = self._ped_params
            W = self._walks[P[:, 0].astype(int)]
            # walk back and forth along the pavement
            t = (P[:, 1] + now * P[:, 2] / np.maximum(1.0, W[:, 4])) % 2.0
            frac = np.where(t < 1.0, t, 2.0 - t)
            x = W[:, 0] + (W[:, 2] - W[:, 0]) * frac
            z = W[:, 1] + (W[:, 3] - W[:, 1]) * frac
            near = _nearest(x, z, cam, config.PEOPLE_DRAW_DIST, config.MAX_PEOPLE_DRAWN)
            if len(near):
                x, z, cols = x[near], z[near], self._ped_cols[near]
                y = terrain_height(x, z) + 0.15
                k = len(x)
                bob = 0.04 * np.sin(now * 9.0 + P[near, 1] * 40.0)
                centres = np.concatenate([np.stack([x, y + 0.42, z], 1), np.stack([x, y + 1.15 + bob, z], 1), np.stack([x, y + 1.62 + bob, z], 1)])
                sizes = np.concatenate([np.tile([0.36, 0.84, 0.24], (k, 1)), np.tile([0.46, 0.62, 0.28], (k, 1)), np.tile([0.24, 0.26, 0.24], (k, 1))])
                colours = np.concatenate([np.tile([0.18, 0.20, 0.30], (k, 1)), cols, np.tile([0.86, 0.68, 0.55], (k, 1))])
                _draw_arrays(GL_QUADS, *meshes.oriented_boxes(centres, sizes, np.zeros(3 * k), colours))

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
        for ap in world.AIRPORTS:
            glPushMatrix()
            glTranslatef(ap.x, 0.0, ap.z)
            self._emit_airport_geometry()
            glPopMatrix()
        glEndList()

    def _emit_airport_geometry(self) -> None:
        """One airport in runway-local coordinates (threshold at the origin, runway to -Z)."""
        hw = config.RUNWAY_WIDTH * 0.5
        glEnable(GL_POLYGON_OFFSET_FILL)
        glPolygonOffset(-2.0, -4.0)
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

        # Terminal apron
        glColor3f(0.42, 0.43, 0.44)
        self._draw_quad_y(96.0, 215.0, -760.0, -1040.0, 0.07)
        glEnd()
        glDisable(GL_POLYGON_OFFSET_FILL)

        # Terminal building with a glass front facing the runway
        glColor3f(0.80, 0.82, 0.85)
        _draw_box(260.0, 7.0, -900.0, 70.0, 14.0, 150.0)
        glColor3f(0.25, 0.45, 0.62)
        _draw_box(224.6, 7.5, -900.0, 0.6, 10.0, 140.0)
        glColor3f(0.55, 0.57, 0.60)
        _draw_box(260.0, 14.4, -900.0, 74.0, 0.8, 154.0)
        # Jet bridges
        glColor3f(0.70, 0.72, 0.75)
        for bz in (-840.0, -900.0, -960.0):
            _draw_box(212.0, 5.0, bz, 26.0, 3.2, 3.4)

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

        # Control tower (TOWER_POS is relative to the runway threshold)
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

    # ------------------------------------------------------------------
    # Aircraft models (body space: -Z nose, +X right wing, +Y up)
    # ------------------------------------------------------------------
    MODEL_PARTS = {
        # Moving parts: (x, y, z, width, depth) for flaps / ailerons; elevator (y, z, span);
        # rudder (y, z, height); gear (nose z, main x, main z, leg length); prop z or None;
        # nav-light x; strobe (y, z)
        "trainer": dict(flap=(1.75, -0.04, 0.52, 2.1, 0.42), ail=(4.05, 0.07, 0.48, 2.1, 0.34),
                        elev=(0.24, 3.98, 3.5), rud=(0.95, 4.08, 1.32), gear=(-2.35, 1.35, -0.15, 1.0),
                        prop=-3.62, nav=5.45, strobe=(1.72, 4.02)),
        "aerobatic": dict(flap=(1.35, 0.06, 0.42, 1.6, 0.36), ail=(3.0, 0.12, 0.40, 1.9, 0.34),
                          elev=(0.22, 3.30, 3.0), rud=(0.95, 3.40, 1.30), gear=(-2.0, 1.05, -0.4, 0.95),
                          prop=-3.05, nav=4.15, strobe=(1.62, 3.36)),
        "jet": dict(flap=(2.3, -0.12, 2.35, 2.4, 0.5), ail=(4.6, -0.02, 3.05, 1.8, 0.4),
                    elev=(1.0, 6.05, 5.0), rud=(2.05, 6.35, 1.9), gear=(-4.6, 1.7, 1.2, 1.2),
                    prop=None, nav=5.95, strobe=(3.2, 6.45)),
    }

    @staticmethod
    def _vertical(part):
        """Turn a wing built along +X into a fin along +Y."""
        v, n, c = part
        return v[:, [1, 0, 2]], n[:, [1, 0, 2]], c

    @staticmethod
    def _mirror(part):
        v, n, c = part
        v2 = v.copy()
        n2 = n.copy()
        v2[:, 0] *= -1.0
        n2[:, 0] *= -1.0
        # flip winding so faces stay front-facing
        v2 = v2.reshape(-1, 3, 3)[:, ::-1].reshape(-1, 3)
        n2 = n2.reshape(-1, 3, 3)[:, ::-1].reshape(-1, 3)
        c2 = c.reshape(-1, 3, 3)[:, ::-1].reshape(-1, 3)
        return v2, n2, c2

    @staticmethod
    def _offset(part, dx=0.0, dy=0.0, dz=0.0):
        v, n, c = part
        return v + np.array([dx, dy, dz], np.float32), n, c

    def _model_trainer(self):
        white = (0.94, 0.95, 0.97)
        blue = (0.14, 0.34, 0.78)

        def livery(z, a):
            if z < -3.25:
                return (0.12, 0.20, 0.45)
            s = math.sin(a)
            if -0.18 < s < 0.06:
                return blue
            return white if s > -0.6 else (0.82, 0.84, 0.88)

        body = meshes.loft(
            [(-3.6, -0.06, 0.05, 0.05), (-3.45, -0.06, 0.30, 0.30), (-3.2, -0.05, 0.46, 0.44), (-2.5, -0.02, 0.55, 0.52),
             (-1.5, 0.03, 0.60, 0.58), (-0.3, 0.05, 0.60, 0.56), (1.2, 0.09, 0.42, 0.42), (2.6, 0.15, 0.26, 0.28),
             (3.9, 0.21, 0.12, 0.15), (4.2, 0.22, 0.03, 0.05)], white, segs=16, color_fn=livery)
        canopy = meshes.loft(
            [(-1.75, 0.44, 0.04, 0.03), (-1.3, 0.50, 0.40, 0.30), (-0.4, 0.53, 0.46, 0.36), (0.5, 0.48, 0.34, 0.24), (1.1, 0.42, 0.04, 0.03)],
            (0.16, 0.32, 0.48), segs=12)
        wing_r = meshes.wing(0.5, 5.35, -1.05, 0.55, -0.55, 0.45, -0.12, 0.14, 0.24, 0.10, white)
        tip_r = meshes.wing(5.3, 5.45, -0.6, 0.45, -0.5, 0.4, 0.14, 0.15, 0.12, 0.08, (0.85, 0.18, 0.18))
        stab_r = meshes.wing(0.15, 1.95, 3.25, 3.95, 3.55, 4.05, 0.22, 0.25, 0.10, 0.06, white)
        fin = self._vertical(meshes.wing(0.2, 1.7, 2.75, 4.05, 3.45, 4.10, 0.0, 0.0, 0.16, 0.08, blue))
        return meshes.concat(body, canopy, wing_r, self._mirror(wing_r), tip_r, self._mirror(tip_r), stab_r, self._mirror(stab_r), fin)

    def _model_aerobatic(self):
        red = (0.86, 0.12, 0.12)
        white = (0.96, 0.96, 0.96)

        def livery(z, a):
            if z < -2.75:
                return (0.95, 0.95, 0.95)
            band = (int((z + 3.0) / 0.55) % 2 == 0) and math.sin(a) > -0.2
            return white if band else red

        body = meshes.loft(
            [(-3.0, 0.0, 0.05, 0.05), (-2.85, 0.0, 0.30, 0.30), (-2.6, 0.02, 0.44, 0.44), (-1.8, 0.05, 0.50, 0.50),
             (-0.6, 0.08, 0.50, 0.48), (0.8, 0.12, 0.34, 0.36), (2.2, 0.18, 0.18, 0.22), (3.35, 0.24, 0.08, 0.12), (3.55, 0.25, 0.02, 0.04)],
            red, segs=16, color_fn=livery)
        canopy = meshes.loft(
            [(-1.35, 0.46, 0.04, 0.03), (-0.9, 0.52, 0.36, 0.30), (-0.2, 0.56, 0.38, 0.34), (0.5, 0.50, 0.26, 0.20), (1.0, 0.44, 0.04, 0.03)],
            (0.12, 0.14, 0.18), segs=12)
        wing_r = meshes.wing(0.45, 4.0, -0.95, 0.65, -0.55, 0.45, 0.08, 0.10, 0.30, 0.16, red)
        stab_r = meshes.wing(0.12, 1.6, 2.65, 3.25, 2.9, 3.35, 0.22, 0.24, 0.10, 0.06, white)
        fin = self._vertical(meshes.wing(0.2, 1.65, 2.3, 3.4, 2.95, 3.5, 0.0, 0.0, 0.16, 0.08, red))
        return meshes.concat(body, canopy, wing_r, self._mirror(wing_r), stab_r, self._mirror(stab_r), fin)

    def _model_jet(self):
        light = (0.90, 0.92, 0.94)
        grey = (0.42, 0.47, 0.54)

        def livery(z, a):
            if z < -6.3:
                return (0.18, 0.20, 0.24)
            s = math.sin(a)
            if s < -0.35:
                return grey
            if -0.05 < s < 0.08 and z < 3.0:
                return (0.10, 0.36, 0.70)
            return light

        body = meshes.loft(
            [(-7.0, -0.05, 0.03, 0.03), (-6.6, -0.03, 0.28, 0.26), (-5.8, 0.0, 0.62, 0.58), (-4.5, 0.05, 0.86, 0.80),
             (-2.0, 0.08, 0.92, 0.86), (2.0, 0.10, 0.90, 0.84), (4.5, 0.20, 0.66, 0.66), (6.0, 0.35, 0.34, 0.40), (6.7, 0.42, 0.06, 0.10)],
            light, segs=18, color_fn=livery)
        canopy = meshes.loft(
            [(-5.7, 0.52, 0.04, 0.03), (-5.2, 0.62, 0.48, 0.30), (-4.4, 0.70, 0.56, 0.36), (-3.6, 0.66, 0.40, 0.24), (-3.1, 0.60, 0.04, 0.03)],
            (0.10, 0.16, 0.24), segs=12)
        wing_r = meshes.wing(0.7, 5.9, -0.6, 2.6, 2.7, 3.7, -0.25, 0.05, 0.36, 0.12, light)
        nacelle = meshes.loft(
            [(1.8, 0.0, 0.05, 0.05), (2.0, 0.0, 0.42, 0.42), (2.6, 0.0, 0.48, 0.48), (4.8, 0.0, 0.44, 0.44), (5.5, 0.0, 0.34, 0.34)],
            grey, segs=14)
        nac_r = self._offset(nacelle, 1.35, 0.55, 0.0)
        stab_r = meshes.wing(0.3, 3.0, 5.0, 6.3, 6.2, 6.8, 0.42, 0.55, 0.16, 0.08, light)
        fin = self._vertical(meshes.wing(0.4, 3.1, 4.4, 6.6, 6.0, 6.9, 0.0, 0.0, 0.22, 0.10, (0.10, 0.36, 0.70)))
        return meshes.concat(body, canopy, wing_r, self._mirror(wing_r), nac_r, self._mirror(nac_r), stab_r, self._mirror(stab_r), fin)

    def _build_aircraft_models(self) -> None:
        for name, builder in (("trainer", self._model_trainer), ("aerobatic", self._model_aerobatic), ("jet", self._model_jet)):
            v, n, c = builder()
            lst = glGenLists(1)
            glNewList(lst, GL_COMPILE)
            glDisable(GL_CULL_FACE)  # thin surfaces should show from both sides
            _draw_arrays(GL_TRIANGLES, v, n, c)
            glEnable(GL_CULL_FACE)
            glEndList()
            self._model_lists[name] = lst

    def _draw_dynamic_aircraft(self, state: AircraftState, now: float) -> None:
        R_wb = quat_to_matrix(state.quat)
        mat4 = np.eye(4, dtype=np.float32)
        mat4[:3, :3] = R_wb.astype(np.float32)
        mat4[:3, 3] = state.pos.astype(np.float32)
        parts = self.MODEL_PARTS.get(self.aircraft_model, self.MODEL_PARTS["trainer"])

        glPushMatrix()
        glMultMatrixf(mat4.T.flatten())

        glCallList(self._model_lists.get(self.aircraft_model, self._model_lists["trainer"]))

        # Flaps (inboard trailing edge)
        fx, fy, fz, fw, fd = parts["flap"]
        glColor3f(0.76, 0.79, 0.84)
        for sign in (-1.0, 1.0):
            glPushMatrix()
            glTranslatef(sign * fx, fy, fz)
            glRotatef(float(state.flaps_deg), 1.0, 0.0, 0.0)
            _draw_box(0.0, 0.0, fd * 0.5, fw, 0.07, fd)
            glPopMatrix()

        # Ailerons (roll right -> right aileron up)
        ax, ay, az, aw, ad = parts["ail"]
        ail_deg = state.aileron_deflection * 20.0
        glColor3f(0.84, 0.25, 0.22)
        for sign in (-1.0, 1.0):
            glPushMatrix()
            glTranslatef(sign * ax, ay, az)
            glRotatef(-sign * ail_deg, 1.0, 0.0, 0.0)
            _draw_box(0.0, 0.0, ad * 0.5, aw, 0.06, ad)
            glPopMatrix()

        # Elevator (pitch up -> trailing edge up)
        ey, ez, espan = parts["elev"]
        glPushMatrix()
        glTranslatef(0.0, ey, ez)
        glRotatef(-state.elevator_deflection * 22.0, 1.0, 0.0, 0.0)
        _draw_box(0.0, 0.0, 0.18, espan, 0.06, 0.35)
        glPopMatrix()

        # Rudder (yaw right -> trailing edge right)
        ry, rz, rh = parts["rud"]
        glColor3f(0.86, 0.88, 0.92)
        glPushMatrix()
        glTranslatef(0.0, ry, rz)
        glRotatef(-state.rudder_deflection * 24.0, 0.0, 1.0, 0.0)
        _draw_box(0.0, 0.0, 0.22, 0.07, rh, 0.42)
        glPopMatrix()

        # Retractable landing gear
        if state.gear_pos > 0.02:
            nz, mx, mz, leg = parts["gear"]
            retract_angle = (1.0 - state.gear_pos) * 92.0
            comp_y = state.suspension_compression * 0.75
            glPushMatrix()
            glTranslatef(0.0, -0.45 + comp_y * 0.5, nz)
            glRotatef(-retract_angle, 1.0, 0.0, 0.0)
            glColor3f(0.32, 0.34, 0.38)
            _draw_box(0.0, -0.45 * leg, 0.0, 0.10, 0.90 * leg, 0.10)
            glColor3f(0.10, 0.10, 0.12)
            _draw_box(0.0, -0.94 * leg, 0.0, 0.20, 0.42, 0.42)
            glPopMatrix()
            for sign in (-1.0, 1.0):
                glPushMatrix()
                glTranslatef(sign * mx, -0.25 + comp_y, mz)
                glRotatef(sign * retract_angle, 0.0, 0.0, 1.0)
                glColor3f(0.32, 0.34, 0.38)
                _draw_box(0.0, -0.52 * leg, 0.0, 0.12, 1.05 * leg, 0.12)
                glColor3f(0.10, 0.10, 0.12)
                _draw_box(sign * 0.12, -1.10 * leg, 0.0, 0.24, 0.54, 0.54)
                glPopMatrix()

        glDisable(GL_LIGHTING)
        # Propeller: two blades plus a faint blur disc when spinning fast
        if parts["prop"] is not None:
            prop_angle = (now * (450.0 + 1800.0 * state.throttle)) % 360.0
            glPushMatrix()
            glTranslatef(0.0, -0.05, parts["prop"])
            glRotatef(prop_angle, 0.0, 0.0, 1.0)
            glColor3f(0.16, 0.16, 0.18)
            _draw_box(0.0, 0.0, 0.0, 1.95, 0.12, 0.04)
            glPopMatrix()
            if state.throttle > 0.15:
                glEnable(GL_BLEND)
                glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
                glColor4f(0.2, 0.2, 0.22, 0.18)
                glBegin(GL_TRIANGLE_FAN)
                glVertex3f(0.0, -0.05, parts["prop"] - 0.02)
                for k in range(25):
                    a = 2.0 * math.pi * k / 24
                    glVertex3f(0.98 * math.cos(a), -0.05 + 0.98 * math.sin(a), parts["prop"] - 0.02)
                glEnd()
                glDisable(GL_BLEND)
        else:
            # Jet exhaust glow scales with throttle
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            glColor4f(1.0, 0.55, 0.2, 0.25 + 0.6 * state.throttle)
            for sign in (-1.0, 1.0):
                _draw_box(sign * 1.35, 0.55, 5.55, 0.5, 0.5, 0.15)
            glDisable(GL_BLEND)

        # Wingtip navigation lights & blinking tail strobe
        nav = parts["nav"]
        glColor3f(1.0, 0.12, 0.12)
        _draw_box(-nav, 0.16, -0.2 if parts["prop"] is not None else 3.2, 0.18, 0.18, 0.18)
        glColor3f(0.12, 1.0, 0.25)
        _draw_box(nav, 0.16, -0.2 if parts["prop"] is not None else 3.2, 0.18, 0.18, 0.18)
        if (now % 1.2) < 0.12:
            sy, sz = parts["strobe"]
            glColor3f(1.0, 1.0, 1.0)
            _draw_box(0.0, sy, sz, 0.20, 0.20, 0.20)
        glEnable(GL_LIGHTING)

        glPopMatrix()

        # Ground contact shadow when within 120 m AGL
        gnd_y = terrain_height(float(state.pos[0]), float(state.pos[2]))
        agl = float(state.pos[1]) - gnd_y
        if 0.0 <= agl < 120.0:
            alpha = max(0.05, 0.42 * (1.0 - agl / 120.0))
            span = parts["nav"]
            glDisable(GL_LIGHTING)
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            glEnable(GL_POLYGON_OFFSET_FILL)
            glPolygonOffset(-3.0, -6.0)
            glColor4f(0.04, 0.05, 0.06, alpha)
            glPushMatrix()
            glTranslatef(float(state.pos[0]), gnd_y + 0.14, float(state.pos[2]))
            glRotatef(state.heading_deg * -1.0, 0.0, 1.0, 0.0)
            glBegin(GL_QUADS)
            glVertex3f(-span, 0.0, 0.6)
            glVertex3f(span, 0.0, 0.6)
            glVertex3f(span, 0.0, -0.9)
            glVertex3f(-span, 0.0, -0.9)
            glVertex3f(-0.7, 0.0, 4.1)
            glVertex3f(0.7, 0.0, 4.1)
            glVertex3f(0.7, 0.0, -3.4)
            glVertex3f(-0.7, 0.0, -3.4)
            glEnd()
            glPopMatrix()
            glDisable(GL_POLYGON_OFFSET_FILL)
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
        """4-light PAPI glide-slope arrays beside each nearby runway's touchdown zone."""
        glDisable(GL_LIGHTING)
        glDisable(GL_FOG)
        for ap in world.AIRPORTS:
            if math.hypot(cam_pos[0] - ap.x, cam_pos[2] - ap.z) > 16000.0:
                continue
            # Elevation angle of the aircraft seen from the PAPI bar
            dz = max(1.0, float(state.pos[2]) - (ap.z + config.PAPI_Z))
            elev_deg = math.degrees(math.atan2(max(0.0, float(state.pos[1])), dz))
            for i, thresh_deg in enumerate(config.PAPI_LIGHT_ANGLES_DEG):
                lx = ap.x + config.PAPI_X - i * 7.0
                lz = ap.z + config.PAPI_Z
                ly = 1.6
                glColor3f(0.12, 0.12, 0.14)
                _draw_box(lx, 0.8, lz, 2.2, 1.5, 2.0)
                if elev_deg >= thresh_deg:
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
        if (now % 1.4) < 0.45:
            tx, _ty, tz = config.TOWER_POS
            glDisable(GL_LIGHTING)
            glDisable(GL_FOG)
            glColor3f(1.0, 0.15, 0.12)
            for ap in world.AIRPORTS:
                _draw_box(ap.x + tx, 35.3, ap.z + tz, 0.9, 0.9, 0.9)
            glEnable(GL_FOG)
            glEnable(GL_LIGHTING)

    def _draw_waypoint_rings(self, state: AircraftState, now: float, rings) -> None:
        glDisable(GL_LIGHTING)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_LINE_SMOOTH)

        segs = 24
        next_idx = next((i for i in range(len(rings)) if i not in state.waypoints_passed), -1)
        for idx, (wx, wy, wz, wh_deg, rad) in enumerate(rings):
            passed = idx in state.waypoints_passed
            glPushMatrix()
            glTranslatef(wx, wy, wz)
            glRotatef(-wh_deg, 0.0, 1.0, 0.0)
            glRotatef(now * 28.0 + idx * 25.0, 0.0, 0.0, 1.0)

            if passed:
                glColor4f(0.25, 0.95, 0.45, 0.45)
            elif idx == next_idx:
                pulse = 0.75 + 0.25 * math.sin(now * 6.0)
                glColor4f(1.0, 0.75, 0.15, pulse)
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

    def render(self, state: AircraftState, dt: float, rings=None) -> None:
        """Render the complete 3D scene. rings: the active waypoint rings to draw."""
        if rings is None:
            rings = config.WAYPOINT_RINGS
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

        # 2. Terrain, airports, cities, trees, traffic, PAPI, waypoints
        glCallList(self._terrain_list)
        glCallList(self._airport_list)
        glCallList(self._city_list)
        glCallList(self._tree_list)
        self._draw_traffic(eye, now)
        self._draw_tower_beacon(now)
        self._draw_papi_lights(state, eye)

        # Clouds: unlit soft white, fogged with distance
        glDisable(GL_LIGHTING)
        glCallList(self._cloud_list)
        glEnable(GL_LIGHTING)

        self._draw_waypoint_rings(state, now, rings)

        # 3. Aircraft (skip full aircraft body in Cockpit mode so canopy doesn't clip camera)
        if self.camera_mode_idx != 1:
            self._draw_dynamic_aircraft(state, now)
        else:
            self._draw_cockpit_frame()
