"""Crisp 2D vector HUD, bitmap font atlas, interactive menus, and landing scorecard."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Optional

import numpy as np
import pygame
from OpenGL.GL import (
    GL_BLEND,
    GL_CULL_FACE,
    GL_DEPTH_TEST,
    GL_FOG,
    GL_LIGHTING,
    GL_LINEAR,
    GL_LINES,
    GL_LINE_LOOP,
    GL_LINE_SMOOTH,
    GL_MODELVIEW,
    GL_ONE_MINUS_SRC_ALPHA,
    GL_PROJECTION,
    GL_QUADS,
    GL_RGBA,
    GL_SCISSOR_TEST,
    GL_SRC_ALPHA,
    GL_TEXTURE_2D,
    GL_TEXTURE_MAG_FILTER,
    GL_TEXTURE_MIN_FILTER,
    GL_UNSIGNED_BYTE,
    glBegin,
    glBindTexture,
    glBlendFunc,
    glColor3ub,
    glColor4f,
    glColor4ub,
    glDeleteTextures,
    glDisable,
    glEnable,
    glEnd,
    glGenTextures,
    glLineWidth,
    glLoadIdentity,
    glMatrixMode,
    glOrtho,
    glPopMatrix,
    glPushMatrix,
    glRotatef,
    glScissor,
    glTexCoord2f,
    glTexImage2D,
    glTexParameteri,
    glTranslatef,
    glVertex2f,
)

import config
import world
from physics import AircraftState, quat_to_matrix

if TYPE_CHECKING:
    from demo import DemoStatus


@dataclass
class UIButton:
    """Clickable UI region tracked each frame for mouse interaction."""

    action: str
    rect: tuple[float, float, float, float]  # x, y, w, h in window pixels

    def contains(self, mx: float, my: float) -> bool:
        x, y, w, h = self.rect
        return x <= mx <= x + w and y <= my <= y + h


class BitmapFontAtlas:
    """Pre-rendered OpenGL texture atlas for crisp Consolas text at any DPI."""

    CHARS = "".join(chr(c) for c in range(32, 127)) + "°•—→"

    def __init__(self, px_size: int, bold: bool = True) -> None:
        self.px_size = px_size
        self.tex_id = 0
        self.glyphs: dict[str, tuple[float, float, float, float, int, int]] = {}
        self.line_height = px_size
        self._build(px_size, bold)

    def _build(self, px_size: int, bold: bool) -> None:
        try:
            font = pygame.font.SysFont("consolas", px_size, bold=bold)
        except Exception:
            font = pygame.font.Font(None, px_size)

        self.line_height = font.get_height()
        rendered: list[tuple[str, pygame.Surface]] = []
        pad = 2
        cols = 16
        max_w = 1
        max_h = 1
        for ch in self.CHARS:
            surf = font.render(ch, True, (255, 255, 255))
            rendered.append((ch, surf))
            max_w = max(max_w, surf.get_width())
            max_h = max(max_h, surf.get_height())

        cell_w = max_w + pad * 2
        cell_h = max_h + pad * 2
        rows = (len(rendered) + cols - 1) // cols
        atlas_w = cell_w * cols
        atlas_h = cell_h * rows

        atlas = pygame.Surface((atlas_w, atlas_h), pygame.SRCALPHA)
        atlas.fill((0, 0, 0, 0))

        for idx, (ch, surf) in enumerate(rendered):
            c = idx % cols
            r = idx // cols
            x = c * cell_w + pad
            y = r * cell_h + pad
            atlas.blit(surf, (x, y))
            gw, gh = surf.get_width(), surf.get_height()
            u0 = x / atlas_w
            v0 = y / atlas_h
            u1 = (x + gw) / atlas_w
            v1 = (y + gh) / atlas_h
            self.glyphs[ch] = (u0, v0, u1, v1, gw, gh)

        tobytes_fn = getattr(pygame.image, "tobytes", pygame.image.tostring)
        raw = tobytes_fn(atlas, "RGBA", False)
        self.tex_id = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, self.tex_id)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, atlas_w, atlas_h, 0, GL_RGBA, GL_UNSIGNED_BYTE, raw)
        glBindTexture(GL_TEXTURE_2D, 0)

    def measure(self, text: str) -> tuple[float, float]:
        w = 0.0
        for ch in text:
            g = self.glyphs.get(ch) or self.glyphs[" "]
            w += g[4]
        return w, float(self.line_height)

    def draw(self, text: str, x: float, y: float, color: tuple[int, int, int], alpha: int = 255, shadow: bool = True) -> None:
        if not text or not self.tex_id:
            return
        glEnable(GL_TEXTURE_2D)
        glBindTexture(GL_TEXTURE_2D, self.tex_id)
        glBegin(GL_QUADS)

        if shadow:
            glColor4ub(0, 0, 0, int(alpha * 0.72))
            cx = x + 1.5
            cy = y + 1.5
            for ch in text:
                u0, v0, u1, v1, gw, gh = self.glyphs.get(ch) or self.glyphs[" "]
                glTexCoord2f(u0, v0)
                glVertex2f(cx, cy)
                glTexCoord2f(u1, v0)
                glVertex2f(cx + gw, cy)
                glTexCoord2f(u1, v1)
                glVertex2f(cx + gw, cy + gh)
                glTexCoord2f(u0, v1)
                glVertex2f(cx, cy + gh)
                cx += gw

        glColor4ub(color[0], color[1], color[2], alpha)
        cx = x
        cy = y
        for ch in text:
            u0, v0, u1, v1, gw, gh = self.glyphs.get(ch) or self.glyphs[" "]
            glTexCoord2f(u0, v0)
            glVertex2f(cx, cy)
            glTexCoord2f(u1, v0)
            glVertex2f(cx + gw, cy)
            glTexCoord2f(u1, v1)
            glVertex2f(cx + gw, cy + gh)
            glTexCoord2f(u0, v1)
            glVertex2f(cx, cy + gh)
            cx += gw

        glEnd()
        glBindTexture(GL_TEXTURE_2D, 0)
        glDisable(GL_TEXTURE_2D)

    def destroy(self) -> None:
        if self.tex_id:
            glDeleteTextures([self.tex_id])
            self.tex_id = 0


class HUDRenderer:
    """Renders 2D aviation HUD, startup menu, pause/settings, and scorecard."""

    def __init__(self, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.sc = 1.0
        self.fonts: dict[str, BitmapFontAtlas] = {}
        self.buttons: list[UIButton] = []
        self._rebuild_fonts()

    def _rebuild_fonts(self) -> None:
        for f in self.fonts.values():
            f.destroy()
        self.fonts.clear()
        self.sc = max(0.85, min(2.2, self.height / 720.0))
        self.fonts["xs"] = BitmapFontAtlas(max(12, int(round(13 * self.sc))), bold=False)
        self.fonts["sm"] = BitmapFontAtlas(max(14, int(round(16 * self.sc))), bold=True)
        self.fonts["md"] = BitmapFontAtlas(max(18, int(round(21 * self.sc))), bold=True)
        self.fonts["lg"] = BitmapFontAtlas(max(26, int(round(32 * self.sc))), bold=True)
        self.fonts["xl"] = BitmapFontAtlas(max(40, int(round(54 * self.sc))), bold=True)

    def resize(self, width: int, height: int) -> None:
        self.width = max(1, width)
        self.height = max(1, height)
        self._rebuild_fonts()

    def _begin_2d(self) -> None:
        glDisable(GL_LIGHTING)
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_FOG)
        glDisable(GL_CULL_FACE)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glEnable(GL_LINE_SMOOTH)

        glMatrixMode(GL_PROJECTION)
        glPushMatrix()
        glLoadIdentity()
        glOrtho(0.0, float(self.width), float(self.height), 0.0, -1.0, 1.0)

        glMatrixMode(GL_MODELVIEW)
        glPushMatrix()
        glLoadIdentity()

    def _end_2d(self) -> None:
        glLineWidth(1.0)
        glDisable(GL_LINE_SMOOTH)
        glDisable(GL_BLEND)
        glMatrixMode(GL_MODELVIEW)
        glPopMatrix()
        glMatrixMode(GL_PROJECTION)
        glPopMatrix()
        glEnable(GL_CULL_FACE)
        glEnable(GL_FOG)
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_LIGHTING)

    def _fill_rect(self, x: float, y: float, w: float, h: float, color: tuple[int, int, int], alpha: float) -> None:
        glColor4f(color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, alpha)
        glBegin(GL_QUADS)
        glVertex2f(x, y)
        glVertex2f(x + w, y)
        glVertex2f(x + w, y + h)
        glVertex2f(x, y + h)
        glEnd()

    def _stroke_rect(self, x: float, y: float, w: float, h: float, color: tuple[int, int, int], lw: float = 1.5, alpha: float = 0.95) -> None:
        glLineWidth(lw)
        glColor4f(color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, alpha)
        glBegin(GL_LINE_LOOP)
        glVertex2f(x, y)
        glVertex2f(x + w, y)
        glVertex2f(x + w, y + h)
        glVertex2f(x, y + h)
        glEnd()

    def _line(self, x0: float, y0: float, x1: float, y1: float, color: tuple[int, int, int], lw: float = 1.6, alpha: float = 0.95) -> None:
        glLineWidth(lw)
        glColor4f(color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, alpha)
        glBegin(GL_LINES)
        glVertex2f(x0, y0)
        glVertex2f(x1, y1)
        glEnd()

    def _draw_text_centered(self, font_key: str, text: str, cx: float, cy: float, color: tuple[int, int, int], alpha: int = 255) -> None:
        f = self.fonts[font_key]
        tw, th = f.measure(text)
        f.draw(text, cx - tw * 0.5, cy - th * 0.5, color, alpha=alpha)

    def _draw_text_right(self, font_key: str, text: str, rx: float, cy: float, color: tuple[int, int, int]) -> None:
        f = self.fonts[font_key]
        tw, th = f.measure(text)
        f.draw(text, rx - tw, cy - th * 0.5, color)

    def _draw_button(
        self,
        action: str,
        x: float,
        y: float,
        w: float,
        h: float,
        label: str,
        mouse_pos: tuple[int, int],
        accent: tuple[int, int, int] = config.HUD_COLOR,
        font_key: str = "md",
        selected: bool = False,
    ) -> None:
        btn = UIButton(action=action, rect=(x, y, w, h))
        self.buttons.append(btn)
        hovered = btn.contains(float(mouse_pos[0]), float(mouse_pos[1])) or selected
        bg_alpha = 0.85 if hovered else 0.60
        bg_col = (22, 46, 36) if hovered else (12, 22, 20)
        self._fill_rect(x, y, w, h, bg_col, bg_alpha)
        self._stroke_rect(x, y, w, h, accent if hovered else config.HUD_DIM_COLOR, lw=2.2 if hovered else 1.4)
        self._draw_text_centered(font_key, label, x + w * 0.5, y + h * 0.5, (245, 255, 248) if hovered else accent)

    def render_flight_hud(
        self,
        state: AircraftState,
        wind_speed_kts: float,
        wind_dir_deg: float,
        auto_coord: bool,
        cam_name: str,
        demo_status: "Optional[DemoStatus]" = None,
        rings=None,
        route=None,
        aircraft_name: str = "",
        flight_time: float | None = None,
    ) -> None:
        """Draw the full primary flight display HUD."""
        if rings is None:
            rings = config.WAYPOINT_RINGS
        sc = self.sc
        cx = self.width * 0.5
        cy = self.height * 0.5
        col = config.HUD_COLOR
        dim = config.HUD_DIM_COLOR
        warn = config.HUD_WARN_COLOR
        alert = config.HUD_ALERT_COLOR
        now = time.perf_counter()

        self._begin_2d()

        # ------------------------------------------------------------------
        # 1. Center Pitch Ladder, Artificial Horizon, Bank Arc & FPM
        # ------------------------------------------------------------------
        focal_px = (self.height * 0.5) / math.tan(math.radians(config.FOV_DEG * 0.5))
        hud_box_w = min(self.width * 0.44, 480.0 * sc)
        hud_box_h = min(self.height * 0.68, 460.0 * sc)

        glEnable(GL_SCISSOR_TEST)
        glScissor(
            int(cx - hud_box_w * 0.5),
            int(self.height - (cy + hud_box_h * 0.5)),
            int(hud_box_w),
            int(hud_box_h),
        )

        # Pitch ladder & horizon rotated around screen center by -roll_deg
        glPushMatrix()
        glTranslatef(cx, cy, 0.0)
        glRotatef(-state.roll_deg, 0.0, 0.0, 1.0)

        pitch_px = focal_px * math.tan(math.radians(max(-65.0, min(65.0, state.pitch_deg))))

        # Artificial horizon line (0 deg)
        horiz_y = pitch_px
        self._line(-220.0 * sc, horiz_y, -34.0 * sc, horiz_y, col, lw=2.0)
        self._line(34.0 * sc, horiz_y, 220.0 * sc, horiz_y, col, lw=2.0)

        # Pitch ladder rungs (-40 to +40 in 5-deg increments)
        for deg in range(-40, 45, 5):
            if deg == 0:
                continue
            y_off = pitch_px - focal_px * math.tan(math.radians(deg))
            if abs(y_off) > hud_box_h * 0.65:
                continue
            half_w = (72.0 if deg % 10 == 0 else 44.0) * sc
            gap = 28.0 * sc
            tick = 9.0 * sc * (1.0 if deg > 0 else -1.0)

            if deg > 0:
                # Solid upper rungs
                self._line(-half_w, y_off, -gap, y_off, col, lw=1.6)
                self._line(gap, y_off, half_w, y_off, col, lw=1.6)
            else:
                # Dashed negative pitch rungs
                for sgn in (-1.0, 1.0):
                    p0 = sgn * gap
                    p1 = sgn * half_w
                    segs = 3
                    for k in range(segs):
                        t0 = p0 + (p1 - p0) * (k / segs)
                        t1 = p0 + (p1 - p0) * ((k + 0.62) / segs)
                        self._line(t0, y_off, t1, y_off, col, lw=1.6)

            # Vertical end ticks pointing toward horizon
            self._line(-half_w, y_off, -half_w, y_off + tick, col, lw=1.6)
            self._line(half_w, y_off, half_w, y_off + tick, col, lw=1.6)

            if deg % 10 == 0:
                lbl = f"{deg:+d}"
                self.fonts["xs"].draw(lbl, half_w + 6 * sc, y_off - 7 * sc, col)
                tw, _ = self.fonts["xs"].measure(lbl)
                self.fonts["xs"].draw(lbl, -half_w - tw - 6 * sc, y_off - 7 * sc, col)

        glPopMatrix()

        # Flight Path Marker (Velocity Vector) projected from body velocity
        R_wb = quat_to_matrix(state.quat)
        v_body = R_wb.T @ state.vel
        u_fwd = float(-v_body[2])
        if float(np.linalg.norm(state.vel)) > 4.0 and u_fwd > 1.0:
            fx = cx + focal_px * (float(v_body[0]) / u_fwd)
            fy = cy - focal_px * (float(v_body[1]) / u_fwd)
            fx = max(cx - hud_box_w * 0.44, min(cx + hud_box_w * 0.44, fx))
            fy = max(cy - hud_box_h * 0.44, min(cy + hud_box_h * 0.44, fy))
            r_fpm = 8.0 * sc
            glLineWidth(2.0)
            glColor4f(col[0] / 255.0, col[1] / 255.0, col[2] / 255.0, 0.98)
            glBegin(GL_LINE_LOOP)
            for k in range(16):
                a = 2.0 * math.pi * k / 16
                glVertex2f(fx + r_fpm * math.cos(a), fy + r_fpm * math.sin(a))
            glEnd()
            self._line(fx - r_fpm, fy, fx - r_fpm * 2.3, fy, col, lw=2.0)
            self._line(fx + r_fpm, fy, fx + r_fpm * 2.3, fy, col, lw=2.0)
            self._line(fx, fy - r_fpm, fx, fy - r_fpm * 2.0, col, lw=2.0)

        glDisable(GL_SCISSOR_TEST)

        # Fixed boresight / waterline symbol at screen center
        self._line(cx - 22 * sc, cy, cx - 8 * sc, cy, col, lw=2.2)
        self._line(cx - 8 * sc, cy, cx, cy + 7 * sc, col, lw=2.2)
        self._line(cx, cy + 7 * sc, cx + 8 * sc, cy, col, lw=2.2)
        self._line(cx + 8 * sc, cy, cx + 22 * sc, cy, col, lw=2.2)

        # Bank angle arc at top of center HUD
        arc_r = 165.0 * sc
        for bdeg in (-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60):
            rad = math.radians(bdeg - 90.0)
            r_out = arc_r + (11.0 if bdeg % 30 == 0 else 6.0) * sc
            self._line(
                cx + arc_r * math.cos(rad),
                cy + arc_r * math.sin(rad),
                cx + r_out * math.cos(rad),
                cy + r_out * math.sin(rad),
                col,
                lw=1.6,
            )
        # Rotating bank pointer triangle
        roll_rad = math.radians(-state.roll_deg - 90.0)
        tip_x = cx + (arc_r - 3 * sc) * math.cos(roll_rad)
        tip_y = cy + (arc_r - 3 * sc) * math.sin(roll_rad)
        glColor4f(col[0] / 255.0, col[1] / 255.0, col[2] / 255.0, 0.95)
        glBegin(GL_LINE_LOOP)
        glVertex2f(tip_x, tip_y)
        glVertex2f(tip_x - 6 * sc, tip_y + 10 * sc)
        glVertex2f(tip_x + 6 * sc, tip_y + 10 * sc)
        glEnd()

        # ------------------------------------------------------------------
        # 2. Top Heading Compass Tape (000 - 360)
        # ------------------------------------------------------------------
        hdg_w = 380.0 * sc
        hdg_y = 44.0 * sc
        px_per_hdg = hdg_w / 70.0  # 70 deg visible span

        self._fill_rect(cx - hdg_w * 0.5, hdg_y - 26 * sc, hdg_w, 34 * sc, (6, 14, 12), 0.45)
        self._line(cx - hdg_w * 0.5, hdg_y + 8 * sc, cx + hdg_w * 0.5, hdg_y + 8 * sc, col, lw=1.4)

        glEnable(GL_SCISSOR_TEST)
        glScissor(int(cx - hdg_w * 0.5), int(self.height - (hdg_y + 12 * sc)), int(hdg_w), int(46 * sc))
        base_deg = int(math.floor(state.heading_deg / 5.0)) * 5
        cardinals = {0: "N", 90: "E", 180: "S", 270: "W"}
        for d in range(base_deg - 40, base_deg + 45, 5):
            diff = ((d - state.heading_deg + 540.0) % 360.0) - 180.0
            tx = cx + diff * px_per_hdg
            d_mod = d % 360
            tick_h = (10.0 if d_mod % 10 == 0 else 5.0) * sc
            self._line(tx, hdg_y + 8 * sc, tx, hdg_y + 8 * sc - tick_h, col, lw=1.5)
            if d_mod % 10 == 0:
                lbl = cardinals.get(d_mod, f"{d_mod:03d}")
                self._draw_text_centered("xs", lbl, tx, hdg_y - 12 * sc, col)
        glDisable(GL_SCISSOR_TEST)

        # Digital heading readout box
        self._fill_rect(cx - 28 * sc, hdg_y + 12 * sc, 56 * sc, 24 * sc, (8, 18, 15), 0.78)
        self._stroke_rect(cx - 28 * sc, hdg_y + 12 * sc, 56 * sc, 24 * sc, col, lw=1.6)
        self._draw_text_centered("sm", f"{int(round(state.heading_deg)) % 360:03d}°", cx, hdg_y + 24 * sc, col)

        # ------------------------------------------------------------------
        # 3. Left Tape: Airspeed (KTS) + Stall Threshold Marker
        # ------------------------------------------------------------------
        tape_h = 310.0 * sc
        tape_w = 78.0 * sc
        spd_x = max(14.0 * sc, cx - hud_box_w * 0.5 - tape_w - 22.0 * sc)
        tape_top = cy - tape_h * 0.5
        px_per_kt = 3.2 * sc

        self._fill_rect(spd_x, tape_top, tape_w, tape_h, (6, 14, 12), 0.42)
        self._line(spd_x + tape_w, tape_top, spd_x + tape_w, tape_top + tape_h, col, lw=1.6)
        self.fonts["xs"].draw("IAS KTS", spd_x + 4 * sc, tape_top - 18 * sc, col)

        glEnable(GL_SCISSOR_TEST)
        glScissor(int(spd_x), int(self.height - (tape_top + tape_h)), int(tape_w + 4), int(tape_h))

        # Red/amber stall zone below state.stall_speed_kts
        stall_y = cy + (state.ias_kts - state.stall_speed_kts) * px_per_kt
        if stall_y < tape_top + tape_h:
            band_top = max(tape_top, stall_y)
            band_h = (tape_top + tape_h) - band_top
            if band_h > 0:
                self._fill_rect(spd_x + tape_w - 8 * sc, band_top, 8 * sc, band_h, alert, 0.72)
                self._line(spd_x + tape_w - 14 * sc, stall_y, spd_x + tape_w, stall_y, warn, lw=2.2)

        min_kt = max(0, int(math.floor((state.ias_kts - 55) / 5.0)) * 5)
        max_kt = int(math.ceil((state.ias_kts + 55) / 5.0)) * 5
        for kt in range(min_kt, max_kt + 1, 5):
            ty = cy - (kt - state.ias_kts) * px_per_kt
            if tape_top - 10 <= ty <= tape_top + tape_h + 10:
                t_len = (14.0 if kt % 10 == 0 else 7.0) * sc
                self._line(spd_x + tape_w - t_len, ty, spd_x + tape_w, ty, col, lw=1.4)
                if kt % 10 == 0:
                    self._draw_text_right("xs", f"{kt:d}", spd_x + tape_w - 18 * sc, ty, col)
        glDisable(GL_SCISSOR_TEST)

        # Digital IAS box
        spd_col = alert if state.stall_warning else col
        self._fill_rect(spd_x + 4 * sc, cy - 15 * sc, tape_w - 10 * sc, 30 * sc, (8, 18, 15), 0.88)
        self._stroke_rect(spd_x + 4 * sc, cy - 15 * sc, tape_w - 10 * sc, 30 * sc, spd_col, lw=1.8)
        self._draw_text_centered("md", f"{int(round(state.ias_kts)):03d}", spd_x + (tape_w - 6 * sc) * 0.5, cy, spd_col)

        # AoA & Stall speed readout below speed tape
        aoa_col = alert if abs(state.aoa_deg) >= state.stall_aoa_deg * 0.86 else col
        self.fonts["xs"].draw(f"AOA {state.aoa_deg:+4.1f}°", spd_x, tape_top + tape_h + 8 * sc, aoa_col)
        self.fonts["xs"].draw(f"VS  {state.stall_speed_kts:4.0f} KT", spd_x, tape_top + tape_h + 24 * sc, warn)

        # ------------------------------------------------------------------
        # 4. Right Tape: Altitude MSL (FT) + VSI (FT/MIN)
        # ------------------------------------------------------------------
        alt_x = min(self.width - tape_w - 58 * sc, cx + hud_box_w * 0.5 + 22.0 * sc)
        px_per_ft = 0.36 * sc

        self._fill_rect(alt_x, tape_top, tape_w, tape_h, (6, 14, 12), 0.42)
        self._line(alt_x, tape_top, alt_x, tape_top + tape_h, col, lw=1.6)
        self.fonts["xs"].draw("ALT FT", alt_x + 6 * sc, tape_top - 18 * sc, col)

        glEnable(GL_SCISSOR_TEST)
        glScissor(int(alt_x - 2), int(self.height - (tape_top + tape_h)), int(tape_w + 4), int(tape_h))
        # The world has no terrain below sea level, so the tape stops at 0 ft
        min_ft = max(0, int(math.floor((state.altitude_ft - 500) / 50.0)) * 50)
        max_ft = int(math.ceil((state.altitude_ft + 500) / 50.0)) * 50
        for ft in range(min_ft, max_ft + 1, 50):
            ty = cy - (ft - state.altitude_ft) * px_per_ft
            if tape_top - 10 <= ty <= tape_top + tape_h + 10:
                t_len = (14.0 if ft % 100 == 0 else 7.0) * sc
                self._line(alt_x, ty, alt_x + t_len, ty, col, lw=1.4)
                if ft % 100 == 0:
                    self.fonts["xs"].draw(f"{ft:d}", alt_x + 18 * sc, ty - 7 * sc, col)
        glDisable(GL_SCISSOR_TEST)

        # Digital Altitude box
        self._fill_rect(alt_x + 6 * sc, cy - 15 * sc, tape_w + 4 * sc, 30 * sc, (8, 18, 15), 0.88)
        self._stroke_rect(alt_x + 6 * sc, cy - 15 * sc, tape_w + 4 * sc, 30 * sc, col, lw=1.8)
        self._draw_text_centered("sm", f"{int(round(state.altitude_ft)):04d}", alt_x + 6 * sc + (tape_w + 4 * sc) * 0.5, cy, col)

        # VSI Vertical Speed Bar right next to Altitude tape
        vsi_x = alt_x + tape_w + 18 * sc
        vsi_h = tape_h * 0.72
        vsi_top = cy - vsi_h * 0.5
        self._fill_rect(vsi_x, vsi_top, 12 * sc, vsi_h, (6, 14, 12), 0.45)
        self._stroke_rect(vsi_x, vsi_top, 12 * sc, vsi_h, dim, lw=1.0)
        self._line(vsi_x - 3 * sc, cy, vsi_x + 15 * sc, cy, col, lw=1.4)
        for vtick in (-2000, -1000, 1000, 2000):
            vy = cy - (vtick / 2000.0) * (vsi_h * 0.5)
            self._line(vsi_x + 8 * sc, vy, vsi_x + 15 * sc, vy, dim, lw=1.2)

        vs_clamped = max(-2000.0, min(2000.0, state.vs_fpm))
        vs_bar_h = -(vs_clamped / 2000.0) * (vsi_h * 0.5)
        vs_col = alert if state.vs_fpm < -1180.0 and state.agl_ft < 350.0 else col
        if vs_bar_h < 0:
            self._fill_rect(vsi_x + 2 * sc, cy + vs_bar_h, 8 * sc, -vs_bar_h, vs_col, 0.85)
        else:
            self._fill_rect(vsi_x + 2 * sc, cy, 8 * sc, vs_bar_h, vs_col, 0.85)

        self.fonts["xs"].draw(f"VSI {state.vs_fpm:+5.0f}", alt_x, tape_top + tape_h + 8 * sc, vs_col)
        self.fonts["xs"].draw(f"AGL {state.agl_ft:5.0f} FT", alt_x, tape_top + tape_h + 24 * sc, col)

        # ------------------------------------------------------------------
        # 5. Stall / Pull-Up Warnings
        # ------------------------------------------------------------------
        if state.stall_warning and (now % 0.45) < 0.30:
            bw, bh = 190 * sc, 32 * sc
            self._fill_rect(cx - bw * 0.5, cy - 115 * sc, bw, bh, (60, 10, 10), 0.85)
            self._stroke_rect(cx - bw * 0.5, cy - 115 * sc, bw, bh, alert, lw=2.0)
            self._draw_text_centered("md", "STALL WARNING", cx, cy - 115 * sc + bh * 0.5, alert)

        # ------------------------------------------------------------------
        # 6. Bottom-Left Status Block
        # ------------------------------------------------------------------
        pad = 16 * sc
        blk_w = 248 * sc
        blk_h = 159 * sc
        blk_x = pad
        blk_y = self.height - blk_h - pad

        self._fill_rect(blk_x, blk_y, blk_w, blk_h, (6, 14, 12), 0.62)
        self._stroke_rect(blk_x, blk_y, blk_w, blk_h, dim, lw=1.4)

        row_y = blk_y + 10 * sc
        lh = 21 * sc

        # Throttle bar + %
        thr_pct = int(round(state.throttle * 100.0))
        self.fonts["sm"].draw(f"THR  {thr_pct:3d}%", blk_x + 10 * sc, row_y, col)
        bar_x = blk_x + 114 * sc
        bar_w = 120 * sc
        self._stroke_rect(bar_x, row_y + 3 * sc, bar_w, 12 * sc, dim, lw=1.2)
        self._fill_rect(bar_x + 2, row_y + 5 * sc, (bar_w - 4) * state.throttle, 8 * sc, col, 0.9)
        row_y += lh

        # Flaps
        self.fonts["sm"].draw(f"FLAPS {state.flaps_deg:2d}°", blk_x + 10 * sc, row_y, col)
        row_y += lh

        # Pitch trim: centre-zero bar, nose-up to the right
        trim_pct = int(round(state.pitch_trim * 100.0))
        self.fonts["sm"].draw(f"TRIM {trim_pct:+4d}", blk_x + 10 * sc, row_y, col)
        tbar_x = blk_x + 114 * sc
        tbar_w = 120 * sc
        tmid = tbar_x + tbar_w * 0.5
        self._stroke_rect(tbar_x, row_y + 3 * sc, tbar_w, 12 * sc, dim, lw=1.2)
        self._line(tmid, row_y + 1 * sc, tmid, row_y + 17 * sc, dim, lw=1.2)
        t_w = (tbar_w * 0.5 - 2) * state.pitch_trim
        self._fill_rect(min(tmid, tmid + t_w), row_y + 5 * sc, abs(t_w), 8 * sc, col, 0.9)
        row_y += lh

        # Gear status
        if state.gear_pos > 0.98:
            g_str, g_col = "DOWN", col
        elif state.gear_pos < 0.02:
            g_str, g_col = "UP", warn
        else:
            g_str, g_col = "TRANSIT", warn
        self.fonts["sm"].draw("GEAR ", blk_x + 10 * sc, row_y, col)
        self.fonts["sm"].draw(g_str, blk_x + 76 * sc, row_y, g_col)

        # Brakes indicator on same line
        if state.brakes:
            self._fill_rect(blk_x + 160 * sc, row_y - 1 * sc, 76 * sc, 19 * sc, (90, 25, 18), 0.85)
            self._stroke_rect(blk_x + 160 * sc, row_y - 1 * sc, 76 * sc, 19 * sc, alert, lw=1.2)
            self._draw_text_centered("xs", "BRAKES", blk_x + 198 * sc, row_y + 8.5 * sc, alert)
        else:
            self.fonts["xs"].draw("BRK OFF", blk_x + 164 * sc, row_y + 2 * sc, dim)
        row_y += lh

        # Wind speed/direction
        self.fonts["sm"].draw(f"WIND {int(round(wind_dir_deg)) % 360:03d}° / {wind_speed_kts:2.0f} KT", blk_x + 10 * sc, row_y, col)
        row_y += lh

        # Auto-coord
        ac_str = "ON" if auto_coord else "OFF"
        self.fonts["xs"].draw(f"AUTO-COORD: {ac_str}   G-LOAD: {state.g_load:+.1f}G", blk_x + 10 * sc, row_y + 2 * sc, dim)

        # ------------------------------------------------------------------
        # 7. Bottom-Right Camera / Waypoint / Key Hints
        # ------------------------------------------------------------------
        info_w = 330 * sc
        info_h = 68 * sc
        info_x = self.width - info_w - pad
        info_y = self.height - info_h - pad
        self._fill_rect(info_x, info_y, info_w, info_h, (6, 14, 12), 0.55)
        self._stroke_rect(info_x, info_y, info_w, info_h, dim, lw=1.2)
        self.fonts["xs"].draw(f"CAM [C]: {cam_name.upper()}   {aircraft_name.upper()}", info_x + 10 * sc, info_y + 8 * sc, col)
        self.fonts["xs"].draw(
            f"WAYPOINTS: {len(state.waypoints_passed)}/{len(rings)}   GS: {state.ground_speed_kts:3.0f} KT",
            info_x + 10 * sc,
            info_y + 26 * sc,
            col,
        )
        hint = "[ESC] PAUSE  [R] RESTART  [SPACE] 2X" if demo_status else "[ESC] SETTINGS  [R] RESET  [T] AUTO-TRIM"
        self.fonts["xs"].draw(hint, info_x + 10 * sc, info_y + 44 * sc, dim)

        # ------------------------------------------------------------------
        # 7b. Navigation: bearing/distance to the next ring and to the destination
        # ------------------------------------------------------------------
        next_idx = next((i for i in range(len(rings)) if i not in state.waypoints_passed), None)
        nav_lines = []
        if next_idx is not None:
            wx, wy, wz, _wh, _wr = rings[next_idx]
            d_nm = math.hypot(wx - state.pos[0], wz - state.pos[2]) / config.NM_TO_METERS
            brg = math.degrees(math.atan2(wx - state.pos[0], -(wz - state.pos[2]))) % 360.0
            alt_ft = wy * config.METERS_TO_FEET
            nav_lines.append((f"RING {next_idx + 1}: {brg:03.0f}°  {d_nm:4.1f} NM  {alt_ft:5.0f} FT", warn))
        if route is not None:
            dest = world.airport_by_code(route.dest)
            d_nm = math.hypot(dest.x - state.pos[0], dest.z - state.pos[2]) / config.NM_TO_METERS
            brg = math.degrees(math.atan2(dest.x - state.pos[0], -(dest.z - state.pos[2]))) % 360.0
            nav_lines.append((f"DEST {dest.code}: {brg:03.0f}°  {d_nm:4.1f} NM  RWY 36", col))
            nav_lines.insert(0, (route.name.upper(), dim))
        if nav_lines:
            nw = 300 * sc
            nh = (10 + 18 * len(nav_lines)) * sc
            nx = self.width - nw - pad
            ny = 16 * sc
            self._fill_rect(nx, ny, nw, nh, (6, 14, 12), 0.55)
            self._stroke_rect(nx, ny, nw, nh, dim, lw=1.2)
            for k, (txt, c) in enumerate(nav_lines):
                self.fonts["xs"].draw(txt, nx + 10 * sc, ny + (6 + 18 * k) * sc, c)

        # ------------------------------------------------------------------
        # 8. Demo Flight banner (autopilot phase and what it's doing)
        # ------------------------------------------------------------------
        if demo_status is not None:
            # Bottom centre, between the status block and the camera/waypoint box
            bw = max(200 * sc, min(info_x - (blk_x + blk_w) - 24 * sc, 520 * sc))
            bh = 46 * sc
            bx = cx - bw * 0.5
            by = self.height - bh - pad
            self._fill_rect(bx, by, bw, bh, (8, 18, 28), 0.72)
            self._stroke_rect(bx, by, bw, bh, (120, 220, 255), lw=1.4)
            speed = f"  {demo_status.speed_mult}X" if demo_status.speed_mult > 1 else ""
            self._draw_text_centered("sm", f"DEMO FLIGHT • {demo_status.phase}{speed}", cx, by + 14 * sc, (150, 230, 255))
            self._draw_text_centered("xs", demo_status.detail, cx, by + 33 * sc, (205, 235, 245))

        # ------------------------------------------------------------------
        # 9. Flight clock (time since takeoff roll / reset), for pointing at moments in a recording
        # ------------------------------------------------------------------
        if flight_time is not None:
            mins, secs = divmod(flight_time, 60.0)
            self._fill_rect(8 * sc, 38 * sc, 128 * sc, 30 * sc, (6, 14, 12), 0.7)
            self._stroke_rect(8 * sc, 38 * sc, 128 * sc, 30 * sc, config.HUD_COLOR, lw=1.2)
            self.fonts["sm"].draw(f"T+ {int(mins):02d}:{secs:04.1f}", 16 * sc, 44 * sc, (255, 255, 255))

        self._end_2d()

    def render_fps(self, fps: float) -> None:
        """Small frame-rate readout in the top-left corner (toggle with F3)."""
        self._begin_2d()
        sc = self.sc
        self._fill_rect(8 * sc, 8 * sc, 92 * sc, 24 * sc, (6, 14, 12), 0.7)
        col = config.HUD_COLOR if fps >= 50 else (config.HUD_WARN_COLOR if fps >= 30 else config.HUD_ALERT_COLOR)
        self.fonts["xs"].draw(f"{fps:5.1f} FPS", 14 * sc, 13 * sc, col)
        self._end_2d()

    def render_startup_menu(self, selected_idx: int, mouse_pos: tuple[int, int], route=None, aircraft=None) -> None:
        """Mode selection, city route and aircraft pickers over the live 3D airport scene."""
        self.buttons.clear()
        sc = self.sc
        cx = self.width * 0.5
        cy = self.height * 0.5
        col = config.HUD_COLOR
        dim = config.HUD_DIM_COLOR
        cyan = (120, 220, 255)
        warn = config.HUD_WARN_COLOR

        self._begin_2d()
        self._fill_rect(0, 0, self.width, self.height, (4, 10, 14), 0.55)

        pw = min(self.width - 40 * sc, 760 * sc)
        ph = min(self.height - 24 * sc, 570 * sc)
        px = cx - pw * 0.5
        py = cy - ph * 0.5
        self._fill_rect(px, py, pw, ph, (8, 18, 18), 0.88)
        self._stroke_rect(px, py, pw, ph, col, lw=2.0)

        self._draw_text_centered("lg", "SKYLINE 3D FLIGHT SIMULATOR", cx, py + 36 * sc, col)
        self._draw_text_centered("xs", "6-DOF AERODYNAMICS • 4 CITIES • VECTOR HUD", cx, py + 64 * sc, dim)

        bw = pw - 80 * sc
        bh = 40 * sc
        bx = cx - bw * 0.5
        y = py + 84 * sc
        gap = 62 * sc

        if config.DEFAULT_WIND_SPEED_KTS < 0.5:
            free_wind = "Calm wind"
        else:
            free_wind = f"Wind {int(round(config.DEFAULT_WIND_DIR_DEG)) % 360:03d}° at {config.DEFAULT_WIND_SPEED_KTS:.0f} kt"
        rows = [
            ("start_free", "1. FREE FLIGHT (RUNWAY TAKEOFF)", f"Skyline Field • {free_wind} • 8-ring practice circuit", col, (200, 225, 210)),
            ("start_approach", "2. FINAL APPROACH CHALLENGE",
             f"{config.APPROACH_DISTANCE_NM:.0f} NM out at {config.APPROACH_ALT_FT:,.0f} ft • {config.APPROACH_WIND_SPEED_KTS:.0f} kt wind from "
             f"{int(round(config.APPROACH_WIND_DIR_DEG)) % 360:03d}° • 3° PAPI glideslope", warn, (235, 215, 175)),
            ("start_demo", "3. DEMO FLIGHT (AUTOPILOT)", "Watch a takeoff, 8-ring circuit and landing • Space for 2x speed", cyan, (190, 225, 240)),
        ]
        for i, (act, label, sub, acc, subcol) in enumerate(rows):
            self._draw_button(act, bx, y, bw, bh, label, mouse_pos, accent=acc, selected=(selected_idx == i))
            self._draw_text_centered("xs", sub, cx, y + bh + 9 * sc, subcol)
            y += gap

        # Route picker: [<] 4. CITY ROUTE: name [>]
        arrow_w = 44 * sc
        rname = route.name.upper() if route is not None else ""
        self._draw_button("route_prev", bx, y, arrow_w, bh, "<", mouse_pos, accent=(255, 170, 90))
        self._draw_button("start_route", bx + arrow_w + 8 * sc, y, bw - 2 * (arrow_w + 8 * sc), bh, f"4. ROUTE: {rname}", mouse_pos,
                          accent=(255, 170, 90), selected=(selected_idx == 3))
        self._draw_button("route_next", bx + bw - arrow_w, y, arrow_w, bh, ">", mouse_pos, accent=(255, 170, 90))
        if route is not None:
            o = world.airport_by_code(route.origin)
            d = world.airport_by_code(route.dest)
            self._draw_text_centered("xs", f"{o.name} → {d.name} • {route.distance_nm:.0f} NM • {len(route.rings)} rings • land on runway 36",
                                     cx, y + bh + 9 * sc, (240, 210, 180))
        y += gap

        # Aircraft picker
        aname = aircraft.name.upper() if aircraft is not None else ""
        self._draw_button("plane_prev", bx, y, arrow_w, bh, "<", mouse_pos, accent=col)
        self._draw_button("start_free", bx + arrow_w + 8 * sc, y, bw - 2 * (arrow_w + 8 * sc), bh, f"AIRCRAFT: {aname}", mouse_pos,
                          accent=col, selected=(selected_idx == 4))
        self._draw_button("plane_next", bx + bw - arrow_w, y, arrow_w, bh, ">", mouse_pos, accent=col)
        if aircraft is not None:
            self._draw_text_centered("xs", aircraft.description, cx, y + bh + 9 * sc, (200, 225, 210))
        y += gap

        # Controls summary box
        ctrl_h = 108 * sc
        self._fill_rect(bx, y, bw, ctrl_h, (5, 12, 12), 0.72)
        self._stroke_rect(bx, y, bw, ctrl_h, dim, lw=1.2)
        lines = [
            "W/S or Up/Down : Pitch     A/D or Left/Right : Roll     Q/E : Rudder",
            "Shift/Ctrl : Throttle   [ / ] : Trim   T : Auto-trim   G : Gear   F : Flaps",
            "B : Brakes   C : Camera   R : Restart   Esc : Pause   F3 : FPS",
            "Joystick/gamepad supported • Fly through the orange ring next",
        ]
        for i, line in enumerate(lines):
            self._draw_text_centered("xs", line, cx, y + (18 + i * 23) * sc, (205, 235, 215))

        self._draw_text_centered("xs", "Up/Down choose • Left/Right change route or aircraft • Enter or 1-4 to fly", cx, py + ph - 18 * sc, dim)
        self._end_2d()

    def render_pause_overlay(
        self,
        mouse_pos: tuple[int, int],
        wind_speed_kts: float,
        wind_dir_deg: float,
        auto_coord: bool,
        invert_pitch: bool,
        muted: bool,
    ) -> None:
        """Render the Esc Pause & Live Settings overlay."""
        self.buttons.clear()
        sc = self.sc
        cx = self.width * 0.5
        cy = self.height * 0.5
        col = config.HUD_COLOR
        dim = config.HUD_DIM_COLOR

        self._begin_2d()
        self._fill_rect(0, 0, self.width, self.height, (4, 10, 12), 0.64)

        pw = min(self.width - 40 * sc, 560 * sc)
        ph = min(self.height - 40 * sc, 480 * sc)
        px = cx - pw * 0.5
        py = cy - ph * 0.5

        self._fill_rect(px, py, pw, ph, (8, 18, 18), 0.92)
        self._stroke_rect(px, py, pw, ph, col, lw=2.0)

        self._draw_text_centered("lg", "PAUSED / SETTINGS", cx, py + 38 * sc, col)

        # Settings rows
        rx = px + 36 * sc
        rw = pw - 72 * sc
        row_h = 40 * sc
        y0 = py + 76 * sc

        def _setting_step_row(y: float, label: str, val_str: str, dec_act: str, inc_act: str) -> None:
            self._fill_rect(rx, y, rw, row_h, (10, 22, 20), 0.7)
            self._stroke_rect(rx, y, rw, row_h, dim, lw=1.0)
            self.fonts["sm"].draw(label, rx + 12 * sc, y + 11 * sc, (220, 245, 230))
            self._draw_button(dec_act, rx + rw - 165 * sc, y + 5 * sc, 36 * sc, 30 * sc, "-", mouse_pos, font_key="sm")
            self._draw_text_centered("sm", val_str, rx + rw - 88 * sc, y + 20 * sc, col)
            self._draw_button(inc_act, rx + rw - 46 * sc, y + 5 * sc, 36 * sc, 30 * sc, "+", mouse_pos, font_key="sm")

        def _setting_toggle_row(y: float, label: str, val_str: str, act: str, active: bool) -> None:
            self._fill_rect(rx, y, rw, row_h, (10, 22, 20), 0.7)
            self._stroke_rect(rx, y, rw, row_h, dim, lw=1.0)
            self.fonts["sm"].draw(label, rx + 12 * sc, y + 11 * sc, (220, 245, 230))
            self._draw_button(
                act,
                rx + rw - 115 * sc,
                y + 5 * sc,
                105 * sc,
                30 * sc,
                val_str,
                mouse_pos,
                accent=col if active else config.HUD_WARN_COLOR,
                font_key="sm",
            )

        _setting_step_row(y0, "WIND SPEED", f"{wind_speed_kts:2.0f} KT", "wind_spd_dec", "wind_spd_inc")
        _setting_step_row(y0 + 48 * sc, "WIND DIRECTION", f"{int(round(wind_dir_deg)) % 360:03d}°", "wind_dir_dec", "wind_dir_inc")
        _setting_toggle_row(y0 + 96 * sc, "AUTO-COORDINATION", "ON" if auto_coord else "OFF", "toggle_autocoord", auto_coord)
        _setting_toggle_row(y0 + 144 * sc, "INVERT PITCH AXIS", "ON" if invert_pitch else "OFF", "toggle_invert", not invert_pitch)
        _setting_toggle_row(y0 + 192 * sc, "AUDIO", "MUTED" if muted else "ON", "toggle_mute", not muted)

        # Action buttons
        btn_y = y0 + 252 * sc
        self._draw_button("resume", rx, btn_y, rw, 44 * sc, "RESUME FLIGHT (ESC)", mouse_pos, font_key="sm")
        self._draw_button("restart", rx, btn_y + 54 * sc, (rw - 14 * sc) * 0.5, 42 * sc, "RESTART (R)", mouse_pos, font_key="sm")
        self._draw_button("menu", rx + (rw + 14 * sc) * 0.5, btn_y + 54 * sc, (rw - 14 * sc) * 0.5, 42 * sc, "MAIN MENU", mouse_pos, accent=config.HUD_WARN_COLOR, font_key="sm")

        self._end_2d()

    def render_scorecard(self, state: AircraftState, mouse_pos: tuple[int, int]) -> None:
        """Render the Touchdown Evaluation Scorecard overlay."""
        sc_card = state.scorecard
        if sc_card is None:
            return
        self.buttons.clear()
        sc = self.sc
        cx = self.width * 0.5
        cy = self.height * 0.5
        col = config.HUD_COLOR
        warn = config.HUD_WARN_COLOR
        alert = config.HUD_ALERT_COLOR

        grade_colors = {
            "S": (80, 255, 160),
            "A": col,
            "B": (120, 220, 255),
            "C": warn,
            "Crash": alert,
        }
        g_col = grade_colors.get(sc_card.grade, col)

        self._begin_2d()
        self._fill_rect(0, 0, self.width, self.height, (4, 8, 12), 0.58)

        pw = min(self.width - 40 * sc, 540 * sc)
        ph = min(self.height - 40 * sc, 410 * sc)
        px = cx - pw * 0.5
        py = cy - ph * 0.5

        self._fill_rect(px, py, pw, ph, (8, 16, 18), 0.92)
        self._stroke_rect(px, py, pw, ph, g_col, lw=2.2)

        title = "CRASH REPORT" if sc_card.grade == "Crash" else "LANDING SCORECARD"
        self._draw_text_centered("lg", title, cx, py + 38 * sc, g_col)

        # Grade badge
        badge_w, badge_h = 110 * sc, 82 * sc
        self._fill_rect(cx - badge_w * 0.5, py + 64 * sc, badge_w, badge_h, (12, 24, 24), 0.9)
        self._stroke_rect(cx - badge_w * 0.5, py + 64 * sc, badge_w, badge_h, g_col, lw=2.4)
        self._draw_text_centered("xl" if sc_card.grade != "Crash" else "md", sc_card.grade.upper(), cx, py + 105 * sc, g_col)

        # Metrics table
        mx = px + 36 * sc
        mw = pw - 72 * sc
        my = py + 164 * sc
        self._fill_rect(mx, my, mw, 148 * sc, (6, 12, 14), 0.72)
        self._stroke_rect(mx, my, mw, 148 * sc, config.HUD_DIM_COLOR, lw=1.2)

        side = "CENTER" if abs(sc_card.centerline_offset_m) < 0.2 else ("RIGHT" if sc_card.centerline_offset_m > 0 else "LEFT")
        rows = [
            ("TOUCHDOWN VERTICAL SPEED", f"{sc_card.touchdown_vs_fpm:+.0f} FT/MIN"),
            ("CENTERLINE OFFSET", f"{abs(sc_card.centerline_offset_m):.1f} M {side}"),
            ("TOUCHDOWN ZONE ACCURACY", sc_card.zone_accuracy),
            ("OUTCOME", sc_card.crash_reason if sc_card.crash_reason else ("FULL STOP ON RUNWAY" if sc_card.on_runway else "STOPPED OFF RUNWAY")),
        ]
        for idx, (k, v) in enumerate(rows):
            ry = my + (18 + idx * 32) * sc
            self.fonts["xs"].draw(k, mx + 12 * sc, ry, (180, 210, 195))
            self._draw_text_right("sm", v, mx + mw - 12 * sc, ry + 7 * sc, g_col if idx == 3 else (240, 255, 245))

        btn_y = py + ph - 66 * sc
        bw = (mw - 16 * sc) * 0.5
        self._draw_button("restart", mx, btn_y, bw, 44 * sc, "FLY AGAIN (R)", mouse_pos, font_key="sm")
        self._draw_button("menu", mx + bw + 16 * sc, btn_y, bw, 44 * sc, "MAIN MENU (M)", mouse_pos, accent=warn, font_key="sm")

        self._end_2d()

    def handle_click(self, pos: tuple[int, int]) -> Optional[str]:
        for btn in self.buttons:
            if btn.contains(float(pos[0]), float(pos[1])):
                return btn.action
        return None

    def destroy(self) -> None:
        for f in self.fonts.values():
            f.destroy()
        self.fonts.clear()
