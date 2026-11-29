"""Main entry point, Windows DPI setup, input handling, and 60 Hz simulation loop."""

from __future__ import annotations

import ctypes
import dataclasses
import sys
import time

import numpy as np

# Enable crisp Windows DPI scaling before creating SDL/Pygame windows
if sys.platform == "win32":
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import pygame

import config
import world
from aircraft import AIRCRAFT_TYPES
from audio import FlightAudio
from demo import DemoAutopilot
from hud import HUDRenderer
from physics import AircraftState, ControlInputs, FlightPhysics, quat_normalize
from renderer import WorldRenderer


def _create_window(width: int, height: int) -> pygame.Surface:
    """Create a resizable OpenGL window with MSAA fallback."""
    flags = pygame.DOUBLEBUF | pygame.OPENGL | pygame.RESIZABLE
    pygame.display.gl_set_attribute(pygame.GL_DEPTH_SIZE, 24)
    pygame.display.gl_set_attribute(pygame.GL_DOUBLEBUFFER, 1)
    try:
        pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, 1)
        pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, 4)
        return _set_mode_vsync((width, height), flags)
    except pygame.error:
        pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, 0)
        pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, 0)
        return _set_mode_vsync((width, height), flags)


def _set_mode_vsync(size: tuple[int, int], flags: int) -> pygame.Surface:
    """Open the window synced to the monitor refresh (no tearing), falling back if unsupported."""
    try:
        return pygame.display.set_mode(size, flags, vsync=1)
    except (pygame.error, TypeError):
        return pygame.display.set_mode(size, flags)


def _interpolated_state(prev_pos: np.ndarray, prev_quat: np.ndarray, st: AircraftState, alpha: float) -> AircraftState:
    """Aircraft state blended between the last two physics steps for smooth rendering.

    Physics runs at a fixed 60 Hz but the screen may refresh at 60, 75, 144 Hz or vary
    frame to frame. Drawing the raw physics state makes motion stutter whenever a frame
    gets zero or two physics steps; blending by the leftover time removes that judder.
    """
    if alpha >= 0.999:
        return st
    q0, q1 = prev_quat, st.quat
    if float(np.dot(q0, q1)) < 0.0:
        q1 = -q1
    quat = quat_normalize(q0 + (q1 - q0) * alpha)
    pos = prev_pos + (st.pos - prev_pos) * alpha
    return dataclasses.replace(st, pos=pos, quat=quat)


class FlightSimulatorApp:
    """Top-level application coordinating menu, 60 Hz physics, rendering, HUD, and audio."""

    def __init__(self) -> None:
        pygame.init()
        try:
            pygame.joystick.init()
        except Exception:
            pass

        self.screen = _create_window(config.WINDOW_WIDTH, config.WINDOW_HEIGHT)
        pygame.display.set_caption(config.WINDOW_TITLE)

        w, h = self.screen.get_size()
        self.physics = FlightPhysics()
        self.renderer = WorldRenderer(w, h)
        self.hud = HUDRenderer(w, h)
        self.audio = FlightAudio()

        self.clock = pygame.time.Clock()
        self.running = True
        self.app_state = "menu"  # "menu" | "flying"
        self.paused = False
        self.menu_selected = 0  # rows: 0 free, 1 approach, 2 demo, 3 route, 4 aircraft
        self.invert_pitch = False
        self.aircraft_idx = 0
        self.route_idx = 0

        # Demo Flight: the autopilot flies the whole circuit; Space toggles 2x speed
        self.demo_active = False
        self.flight_time = 0.0
        self.autopilot = DemoAutopilot()

        # Previous physics state for render interpolation, and smoothed keyboard inputs
        self._accumulator = 0.0
        self._prev_pos = self.physics.state.pos.copy()
        self._prev_quat = self.physics.state.quat.copy()
        self._smooth = {"pitch": 0.0, "roll": 0.0, "yaw": 0.0}
        self._last_input_t = time.perf_counter()

        # Frame-rate readout (F3)
        self.show_fps = False
        self.fps = 0.0

        self.joysticks: list[pygame.joystick.Joystick] = []
        self._joy_throttle_prev: float | None = None
        self._joy_throttle_engaged = False
        self._refresh_joysticks()

    def _refresh_joysticks(self) -> None:
        self.joysticks.clear()
        try:
            count = pygame.joystick.get_count()
            for i in range(count):
                js = pygame.joystick.Joystick(i)
                js.init()
                self.joysticks.append(js)
        except Exception:
            pass

    def _sync_prev_state(self) -> None:
        """After a reset, start interpolation from the new position instead of the old one."""
        self._prev_pos = self.physics.state.pos.copy()
        self._prev_quat = self.physics.state.quat.copy()
        self._accumulator = 0.0

    MENU_ROWS = 5

    def _begin_flight(self, demo: bool) -> None:
        self._sync_prev_state()
        self.flight_time = 0.0
        self.demo_active = demo
        if demo:
            self.autopilot.reset()
        self.renderer.aircraft_model = self.physics.ac.model
        self.renderer.reset_camera(self.physics.state)
        self.app_state = "flying"
        self.paused = False

    def _apply_aircraft(self, demo: bool = False) -> None:
        # The demo autopilot is tuned for the trainer, so Demo Flight always uses it
        self.physics.ac = AIRCRAFT_TYPES[0] if demo else AIRCRAFT_TYPES[self.aircraft_idx]

    def start_free_flight(self) -> None:
        self._apply_aircraft()
        self.physics.start_free_flight()  # also applies the Free Flight wind from config.py
        self._begin_flight(demo=False)

    def start_final_approach(self) -> None:
        self._apply_aircraft()
        self.physics.reset_final_approach()  # also applies the challenge crosswind
        self._begin_flight(demo=False)

    def start_demo_flight(self) -> None:
        self._apply_aircraft(demo=True)
        self.physics.start_free_flight()
        self._begin_flight(demo=True)

    def start_route(self) -> None:
        self._apply_aircraft()
        self.physics.start_route(world.routes()[self.route_idx])
        self._begin_flight(demo=False)

    def _cycle_menu_value(self, row: int, step: int) -> None:
        if row == 3:
            self.route_idx = (self.route_idx + step) % len(world.routes())
        elif row == 4:
            self.aircraft_idx = (self.aircraft_idx + step) % len(AIRCRAFT_TYPES)

    def _start_menu_item(self, idx: int) -> None:
        if idx == 4:
            idx = 0  # Enter on the aircraft row starts Free Flight with that aircraft
        (self.start_free_flight, self.start_final_approach, self.start_demo_flight, self.start_route)[idx]()

    def _handle_ui_action(self, action: str | None) -> None:
        if not action:
            return
        if action == "start_free":
            self.start_free_flight()
        elif action == "start_approach":
            self.start_final_approach()
        elif action == "start_demo":
            self.start_demo_flight()
        elif action == "start_route":
            self.start_route()
        elif action == "route_prev":
            self._cycle_menu_value(3, -1)
        elif action == "route_next":
            self._cycle_menu_value(3, 1)
        elif action == "plane_prev":
            self._cycle_menu_value(4, -1)
        elif action == "plane_next":
            self._cycle_menu_value(4, 1)
        elif action == "resume":
            self.paused = False
        elif action == "restart":
            self.physics.reset_current_mode()
            self._sync_prev_state()
            self.flight_time = 0.0
            if self.demo_active:
                self.autopilot.reset()
            self.renderer.reset_camera(self.physics.state)
            self.paused = False
        elif action == "menu":
            self.app_state = "menu"
            self.paused = False
            self.demo_active = False
            self.physics.start_free_flight()
            self.renderer.reset_camera(self.physics.state)
        elif action == "wind_spd_dec":
            self.physics.wind_speed_kts = max(0.0, self.physics.wind_speed_kts - 2.0)
        elif action == "wind_spd_inc":
            self.physics.wind_speed_kts = min(35.0, self.physics.wind_speed_kts + 2.0)
        elif action == "wind_dir_dec":
            self.physics.wind_dir_deg = (self.physics.wind_dir_deg - 10.0) % 360.0
        elif action == "wind_dir_inc":
            self.physics.wind_dir_deg = (self.physics.wind_dir_deg + 10.0) % 360.0
        elif action == "toggle_autocoord":
            self.physics.auto_coordination = not self.physics.auto_coordination
        elif action == "toggle_invert":
            self.invert_pitch = not self.invert_pitch
        elif action == "toggle_mute":
            self.audio.muted = not self.audio.muted

    def _read_controls(self) -> ControlInputs:
        keys = pygame.key.get_pressed()

        # W / Down -> Pitch down (-1); S / Up -> Pitch up (+1)
        pitch = 0.0
        if keys[pygame.K_w] or keys[pygame.K_DOWN]:
            pitch -= 1.0
        if keys[pygame.K_s] or keys[pygame.K_UP]:
            pitch += 1.0
        if self.invert_pitch:
            pitch = -pitch

        # A / Left -> Roll left (-1); D / Right -> Roll right (+1)
        roll = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            roll -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            roll += 1.0

        # Q / E -> Yaw left (-1) / Yaw right (+1)
        yaw = 0.0
        if keys[pygame.K_q]:
            yaw -= 1.0
        if keys[pygame.K_e]:
            yaw += 1.0

        # Shift / Ctrl -> Throttle slew
        throttle_delta = 0.0
        if keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]:
            throttle_delta += 1.0
        if keys[pygame.K_LCTRL] or keys[pygame.K_RCTRL]:
            throttle_delta -= 1.0

        # [ / ] or Keypad 7 / 1 -> Pitch trim nose-down / nose-up (held)
        trim_delta = 0.0
        if keys[pygame.K_LEFTBRACKET] or keys[pygame.K_KP7]:
            trim_delta -= 1.0
        if keys[pygame.K_RIGHTBRACKET] or keys[pygame.K_KP1]:
            trim_delta += 1.0

        brakes = bool(keys[pygame.K_b])
        throttle_direct = None

        # Optional USB Joystick / Gamepad axes
        if self.joysticks:
            js = self.joysticks[0]
            try:
                num_axes = js.get_numaxes()
                dz = 0.08
                if num_axes >= 2:
                    ax_roll = js.get_axis(0)
                    ax_pitch = js.get_axis(1)
                    if abs(ax_roll) > dz:
                        roll = max(-1.0, min(1.0, roll + ax_roll))
                    if abs(ax_pitch) > dz:
                        p_val = ax_pitch if self.invert_pitch else -ax_pitch
                        pitch = max(-1.0, min(1.0, pitch + p_val))
                if num_axes >= 4:
                    ax_yaw = js.get_axis(2)
                    if abs(ax_yaw) > dz:
                        yaw = max(-1.0, min(1.0, yaw + ax_yaw))
                    ax_thr = js.get_axis(3)
                    thr_mapped = max(0.0, min(1.0, (1.0 - ax_thr) * 0.5))
                    if self._joy_throttle_prev is None:
                        self._joy_throttle_prev = thr_mapped
                    elif abs(thr_mapped - self._joy_throttle_prev) > 0.04:
                        self._joy_throttle_engaged = True
                    if self._joy_throttle_engaged and throttle_delta == 0.0:
                        throttle_direct = thr_mapped
                if js.get_numbuttons() >= 1 and js.get_button(0):
                    brakes = True
                # Hat up/down trims nose-down/nose-up (like a yoke trim switch)
                if js.get_numhats() >= 1:
                    hat_y = js.get_hat(0)[1]
                    if hat_y != 0 and trim_delta == 0.0:
                        trim_delta = -float(hat_y)
            except Exception:
                pass

        pitch, roll, yaw = self._smooth_inputs(pitch, roll, yaw)

        return ControlInputs(
            pitch=pitch,
            roll=roll,
            yaw=yaw,
            throttle_delta=throttle_delta,
            throttle_direct=throttle_direct,
            brakes=brakes,
            trim_delta=trim_delta,
        )

    def _smooth_inputs(self, pitch: float, roll: float, yaw: float) -> tuple[float, float, float]:
        """Ramp keyboard stick inputs instead of snapping between -1, 0 and +1.

        A key press moves the virtual stick at KEY_RAMP_RATE per second (faster when
        centring), which takes the jolt out of tapping keys. Analog joystick values ramp
        too, but they are already smooth so the effect there is negligible.
        """
        now = time.perf_counter()
        dt = min(0.1, now - self._last_input_t)
        self._last_input_t = now
        out = []
        for name, target in (("pitch", pitch), ("roll", roll), ("yaw", yaw)):
            cur = self._smooth[name]
            centring = abs(target) < abs(cur) or target * cur < 0.0
            rate = config.KEY_CENTER_RATE if centring else config.KEY_RAMP_RATE
            step = rate * dt
            cur += max(-step, min(step, target - cur))
            self._smooth[name] = cur
            out.append(cur)
        return out[0], out[1], out[2]

    def _process_events(self) -> None:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
                return

            if ev.type == pygame.VIDEORESIZE:
                self.screen = pygame.display.set_mode(
                    (max(640, ev.w), max(480, ev.h)),
                    pygame.DOUBLEBUF | pygame.OPENGL | pygame.RESIZABLE,
                )
                w, h = self.screen.get_size()
                self.renderer.resize(w, h)
                self.hud.resize(w, h)
                continue

            if ev.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                self._refresh_joysticks()
                continue

            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                if self.app_state == "menu" or self.paused or self.physics.state.scorecard is not None:
                    action = self.hud.handle_click(ev.pos)
                    self._handle_ui_action(action)
                else:
                    self.renderer.orbit_dragging = True

            elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self.renderer.orbit_dragging = False

            elif ev.type == pygame.MOUSEMOTION:
                if self.app_state == "flying" and not self.paused and self.renderer.orbit_dragging:
                    self.renderer.handle_orbit_drag(ev.rel[0], ev.rel[1])

            elif ev.type == pygame.MOUSEWHEEL:
                if self.app_state == "flying" and not self.paused:
                    self.renderer.handle_orbit_zoom(ev.y)

            elif ev.type == pygame.JOYBUTTONDOWN:
                if self.app_state == "flying" and not self.paused:
                    if ev.button == 1:
                        self.physics.toggle_gear()
                    elif ev.button == 2:
                        self.physics.cycle_flaps()
                    elif ev.button == 3:
                        self.renderer.cycle_camera()

            elif ev.type == pygame.KEYDOWN:
                if self.app_state == "menu":
                    if ev.key in (pygame.K_1, pygame.K_KP1):
                        self.start_free_flight()
                    elif ev.key in (pygame.K_2, pygame.K_KP2):
                        self.start_final_approach()
                    elif ev.key in (pygame.K_3, pygame.K_KP3):
                        self.start_demo_flight()
                    elif ev.key in (pygame.K_4, pygame.K_KP4):
                        self.start_route()
                    elif ev.key in (pygame.K_UP, pygame.K_w):
                        self.menu_selected = (self.menu_selected - 1) % self.MENU_ROWS
                    elif ev.key in (pygame.K_DOWN, pygame.K_s):
                        self.menu_selected = (self.menu_selected + 1) % self.MENU_ROWS
                    elif ev.key in (pygame.K_LEFT, pygame.K_a):
                        self._cycle_menu_value(self.menu_selected if self.menu_selected >= 3 else 4, -1)
                    elif ev.key in (pygame.K_RIGHT, pygame.K_d):
                        self._cycle_menu_value(self.menu_selected if self.menu_selected >= 3 else 4, 1)
                    elif ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                        self._start_menu_item(self.menu_selected)
                    elif ev.key == pygame.K_ESCAPE:
                        self.running = False
                    continue

                if ev.key == pygame.K_F3:
                    self.show_fps = not self.show_fps
                    continue

                # Scorecard overlay shortcuts
                if self.physics.state.scorecard is not None:
                    if ev.key == pygame.K_r:
                        self._handle_ui_action("restart")
                    elif ev.key in (pygame.K_m, pygame.K_ESCAPE):
                        self._handle_ui_action("menu")
                    continue

                # Flying / Pause controls
                if ev.key == pygame.K_ESCAPE:
                    self.paused = not self.paused
                    self.renderer.orbit_dragging = False
                elif ev.key == pygame.K_r:
                    self._handle_ui_action("restart")
                elif not self.paused:
                    if self.demo_active:
                        # The autopilot owns the controls; only the camera and speed-up are live
                        if ev.key == pygame.K_c:
                            self.renderer.cycle_camera()
                        elif ev.key == pygame.K_SPACE:
                            self.autopilot.toggle_speed()
                        continue
                    if ev.key == pygame.K_t:
                        # Auto-trim: make the current angle of attack the hands-off attitude
                        self.physics.state.pitch_trim = self.physics.trim_for_current_aoa()
                    elif ev.key == pygame.K_g:
                        self.physics.toggle_gear()
                    elif ev.key == pygame.K_f:
                        self.physics.cycle_flaps()
                    elif ev.key == pygame.K_c:
                        self.renderer.cycle_camera()

    def _step_simulation(self, frame_dt: float) -> None:
        """Advance physics in fixed 60 Hz steps, using the autopilot's controls in Demo Flight."""
        sim_dt = frame_dt * (self.autopilot.speed_mult if self.demo_active else 1)
        self._accumulator += sim_dt
        pilot_controls = None if self.demo_active else self._read_controls()
        while self._accumulator >= config.PHYSICS_DT:
            controls = self.autopilot.compute_controls(self.physics) if self.demo_active else pilot_controls
            self._prev_pos = self.physics.state.pos.copy()
            self._prev_quat = self.physics.state.quat.copy()
            self.physics.step(config.PHYSICS_DT, controls)
            self._accumulator -= config.PHYSICS_DT
            if not self.physics.state.crashed and self.physics.state.scorecard is None:
                self.flight_time += config.PHYSICS_DT  # simulated seconds, shown on the HUD clock

    def run(self, bench_seconds: float = 0.0) -> None:
        """Main loop. With bench_seconds > 0, run a Demo Flight and print frame rates per view."""
        self._accumulator = 0.0
        bench = _Benchmark(self, bench_seconds) if bench_seconds > 0 else None
        fps_frames = 0
        fps_t0 = time.perf_counter()
        while self.running:
            # Vsync paces frames to the monitor; the cap only matters if vsync is unavailable
            frame_dt = min(0.1, self.clock.tick(0 if bench else config.MAX_FPS) / 1000.0)
            self._process_events()
            if bench is not None:
                bench.update()
            if not self.running:
                break

            fps_frames += 1
            now = time.perf_counter()
            if now - fps_t0 >= 0.5:
                self.fps = fps_frames / (now - fps_t0)
                fps_frames = 0
                fps_t0 = now

            if self.app_state == "flying" and not self.paused:
                self._step_simulation(frame_dt)
            else:
                self._accumulator = 0.0

            # Update procedural audio
            st = self.physics.state
            self.audio.update(
                throttle=st.throttle,
                tas_kts=st.tas_kts,
                stall_warning=st.stall_warning,
                touchdown_pulse=st.touchdown_pulse,
                paused=(self.app_state != "flying" or self.paused or st.crashed),
            )

            # Render 3D viewport
            if self.app_state == "flying" and not self.paused and not st.crashed:
                alpha = max(0.0, min(1.0, self._accumulator / config.PHYSICS_DT))
                render_state = _interpolated_state(self._prev_pos, self._prev_quat, st, alpha)
            else:
                render_state = st
            self.renderer.render(render_state, frame_dt, self.physics.rings)

            # Render 2D overlay (Menu, Pause, Scorecard, or Flight HUD)
            mouse_pos = pygame.mouse.get_pos()
            if self.app_state == "menu":
                self.hud.render_startup_menu(
                    self.menu_selected,
                    mouse_pos,
                    route=world.routes()[self.route_idx],
                    aircraft=AIRCRAFT_TYPES[self.aircraft_idx],
                )
            else:
                self.hud.render_flight_hud(
                    st,
                    self.physics.wind_speed_kts,
                    self.physics.wind_dir_deg,
                    self.physics.auto_coordination,
                    self.renderer.camera_mode_name,
                    demo_status=self.autopilot.status if self.demo_active else None,
                    rings=self.physics.rings,
                    route=self.physics.route,
                    aircraft_name=self.physics.ac.name,
                    flight_time=self.flight_time,
                )
                if st.scorecard is not None:
                    self.hud.render_scorecard(st, mouse_pos)
                elif self.paused:
                    self.hud.render_pause_overlay(
                        mouse_pos,
                        self.physics.wind_speed_kts,
                        self.physics.wind_dir_deg,
                        self.physics.auto_coordination,
                        self.invert_pitch,
                        self.audio.muted,
                    )

            if self.show_fps or bench is not None:
                self.hud.render_fps(self.fps)

            pygame.display.flip()

        if bench is not None:
            bench.report()
        self.audio.stop_all()
        self.hud.destroy()
        pygame.quit()


class _Benchmark:
    """`python main.py --bench`: flies the demo and measures frame rate in each view and overlay."""

    STAGES = ("Chase Cam", "Cockpit", "Tower/Free Orbit", "Pause overlay", "Menu")

    def __init__(self, app: "FlightSimulatorApp", seconds_per_stage: float) -> None:
        self.app = app
        self.secs = seconds_per_stage
        self.stage = -1
        self.results: dict[str, float] = {}
        self._frames = 0
        self._t0 = 0.0
        app.start_demo_flight()
        app.audio.muted = True

    def _enter(self, idx: int) -> None:
        a = self.app
        self.stage = idx
        name = self.STAGES[idx]
        if name in config.CAMERA_MODES:
            a.renderer.camera_mode_idx = config.CAMERA_MODES.index(name)
        elif name == "Pause overlay":
            a.renderer.camera_mode_idx = 0
            a.paused = True
        elif name == "Menu":
            a.paused = False
            a.app_state = "menu"
        self._frames = 0
        self._t0 = time.perf_counter()

    def update(self) -> None:
        if self.stage < 0:
            self._enter(0)
            return
        self._frames += 1
        elapsed = time.perf_counter() - self._t0
        if elapsed >= self.secs:
            self.results[self.STAGES[self.stage]] = self._frames / elapsed
            if self.stage + 1 < len(self.STAGES):
                self._enter(self.stage + 1)
            else:
                self.app.running = False

    def report(self) -> None:
        print("Frame rate benchmark (uncapped, vsync permitting):")
        for name, fps in self.results.items():
            print(f"  {name:18s} {fps:6.1f} fps")


def main() -> None:
    bench = 0.0
    if "--bench" in sys.argv:
        bench = 6.0
        for arg in sys.argv:
            if arg.startswith("--bench-seconds="):
                bench = float(arg.split("=", 1)[1])
    app = FlightSimulatorApp()
    if "--demo" in sys.argv and not bench:
        app.start_demo_flight()  # `python main.py --demo` opens straight into Demo Flight
    app.run(bench_seconds=bench)


if __name__ == "__main__":
    main()
