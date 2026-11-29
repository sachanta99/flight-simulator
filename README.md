# Skyline 3D Flight Simulator

A Windows desktop flight simulator in Python. It uses `pygame-ce` for the window, input, HUD and audio, `PyOpenGL` for 3D, and `numpy` for the physics. Every model, texture and sound is generated in code, so there are no asset files.

## Run it (Windows 10/11, Python 3.11+)

First time, from this folder in PowerShell or Command Prompt:

```
py -3.11 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt
```

After that, one line launches the game:

```
.venv\Scripts\python main.py
```

## Modes

1. **Free Flight (runway takeoff):** start on the Runway 36 threshold and fly anywhere. Eight waypoint rings make a circuit around the airport.
2. **Final Approach Challenge:** start 3 NM out at 1,500 ft with a 14 kt crosswind, then land using the PAPI lights.
3. **Demo Flight (autopilot):** sit back while the autopilot takes off, flies through all eight rings and lands. Space toggles 2x speed.

Come to a full stop on the runway and a scorecard grades your landing (S, A, B, C or Crash) on touchdown sink rate, centreline offset and touchdown zone.

## Controls

| Key | Action |
| --- | --- |
| W / Down, S / Up | Pitch down / up |
| A / Left, D / Right | Roll left / right |
| Q / E | Yaw (rudder) left / right |
| Shift / Ctrl | Throttle up / down |
| [ / ] (or keypad 7 / 1) | Pitch trim nose-down / nose-up |
| T | Auto-trim: hold the current attitude hands-off |
| G | Landing gear |
| F | Flaps 0° / 15° / 30° |
| B | Wheel brakes on the ground, airbrake in the air |
| C | Camera: Chase, Cockpit, Free Orbit (drag to orbit, wheel to zoom) |
| R | Restart the current mode |
| Esc | Pause and settings (wind, auto-coordination, invert pitch, audio) |
| F3 | Frame-rate readout |

Joysticks and gamepads are picked up automatically. The stick controls pitch and roll, the twist or third axis is rudder, the fourth axis is throttle, and the hat switch trims.

## Tuning

All aerodynamic coefficients, mass, thrust, stall angles, trim, wind, runway and waypoint layout live in `config.py`.

## Checks

- `python tools/flight_test.py` runs the full Demo Flight without a window and prints the scorecard. Add `--approach` to fly the Final Approach Challenge, or `--wind 20 90` to change the wind (speed in knots, direction it blows from).
- `python main.py --bench` flies the demo and prints the frame rate for each camera view and overlay.

## Files

| File | Contents |
| --- | --- |
| `main.py` | Window, DPI awareness, input, 60 Hz fixed-step game loop |
| `physics.py` | 6-DOF flight model, ground handling, crash detection, landing grading |
| `renderer.py` | Procedural terrain, airport, PAPI lights, aircraft and cameras |
| `hud.py` | Vector HUD, menus, pause overlay, scorecard |
| `audio.py` | Synthesized engine, wind, stall horn and touchdown sounds |
| `demo.py` | Autopilot used by Demo Flight and the headless flight test |
| `config.py` | Every tunable constant |
