# Skyline 3D Flight Simulator

A Windows desktop flight simulator in Python. It uses `pygame-ce` for the window, input, HUD and audio, `PyOpenGL` for 3D, and `numpy` for the physics. Every model, texture and sound is generated in code, so there are no asset files.

![Jet approaching Harbor City](docs/images/harbor-city-jet.jpg)

## Features

- **6-DOF flight model** with lift, drag, stall and post-stall behaviour, flaps, gear drag, airbrake, pitch trim and wind, stepped at a fixed 60 Hz and interpolated for smooth rendering.
- **Three aircraft:** a forgiving Trainer, a twitchy Aerobatic plane and a fast twin-engine Jet, each with its own model and handling.
- **Four cities with airports** (Skyline, Harbor City, Ridgeview, Mesa Junction), with buildings, street grids, moving cars and people, lakes, hills, mountains and desert mesas.
- **Six city-to-city routes** marked by rings, plus an eight-ring practice circuit at the home airport.
- **Demo Flight autopilot** that takes off, flies the circuit and lands on its own.
- **Vector HUD** with speed and altitude tapes, pitch ladder, heading tape, navigation box, trim indicator, a flight clock and a landing scorecard.
- **Synthesised audio:** engine, wind, stall horn and touchdown sounds.
- **Joystick and gamepad support.**

## Run it (Windows 10/11, Python 3.11+)

First time, from this folder in PowerShell or Command Prompt:

```
py -3.11 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt
```

After that, one line launches the game:

```
.venv\Scripts\python main.py
```

Add `--demo` to open straight into Demo Flight.

## Play in the browser (OpenGame)

`opengame/skyline-flight/` is a browser version written in JavaScript and Three.js, packaged as an [OpenGame](https://github.com/nexu-io/opengame) game folder. Double-click its `index.html` to play. It has four aircraft to choose from (Turboprop, Trainer, Business Jet and Airliner), Skyline Field, Free Flight, the Final Approach Challenge, Demo Flight, three skies and the full HUD. See [its README](opengame/skyline-flight/README.md).

| | |
| --- | --- |
| ![Turboprop on the circuit](opengame/skyline-flight/docs/turboprop-circuit.jpg) | ![Business jet at sunset](opengame/skyline-flight/docs/bizjet-sunset.jpg) |
| ![Trainer climbing out](opengame/skyline-flight/docs/trainer-climb.jpg) | ![Airliner on final](opengame/skyline-flight/docs/airliner-final.jpg) |

## Screenshots

| | |
| --- | --- |
| ![Main menu](docs/images/menu.jpg) | ![Ready for takeoff at Skyline Field](docs/images/free-flight-runway.jpg) |
| Main menu: pick a mode, a city route and an aircraft | Lined up on Runway 36 at Skyline Field |
| ![Demo Flight takeoff](docs/images/demo-takeoff.jpg) | ![Demo Flight in the circuit](docs/images/demo-circuit.jpg) |
| Demo Flight lifting off | Banking through ring 3 of the practice circuit |
| ![Final approach](docs/images/demo-final-approach.jpg) | ![Landing scorecard](docs/images/scorecard.jpg) |
| Final approach on the 3° PAPI glideslope, flaps 30° | Landing scorecard after a full stop |
| ![Skyline town](docs/images/skyline-town.jpg) | ![Cockpit view over Harbor City](docs/images/cockpit-view.jpg) |
| Skyline town from the circuit | Cockpit view of the Jet over Harbor City |
| ![Ridgeview valley](docs/images/ridgeview-valley.jpg) | ![Mesa Junction](docs/images/mesa-junction.jpg) |
| Ridgeview, a mountain town in a valley | Mesa Junction's desert and mesas |

The screenshots in `docs/images` are rendered by the game itself.

## Modes

1. **Free Flight (runway takeoff):** start on the Runway 36 threshold at Skyline Field and fly anywhere. Eight waypoint rings make a practice circuit around the airport.
2. **Final Approach Challenge:** start 3 NM out at 1,500 ft with a 14 kt crosswind, then land using the PAPI lights.
3. **Demo Flight (autopilot):** sit back while the autopilot takes off, flies through all eight rings and lands. Space toggles 2x speed.
4. **City routes:** take off from one city's airport and follow a chain of rings to another city, then land there. Left/Right on the route row picks one of six routes.

Pick the aircraft on the menu's Aircraft row: **Trainer** (forgiving), **Aerobatic** (light and twitchy) or **Jet** (fast, approach at about 130 kt).

Come to a full stop on a runway and a scorecard grades your landing (S, A, B, C or Crash) on touchdown sink rate, centreline offset and touchdown zone.

## The world

Four cities, each with its own airport: Skyline (home), Harbor City (a downtown of high-rises beside a bay), Ridgeview (a mountain town in a valley) and Mesa Junction (desert and mesas). The cities have street grids, buildings with windows, cars driving the streets and people walking the pavements. Everything is generated in code from fixed seeds; `world.py` holds the layout.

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
| Space | 2x speed in Demo Flight |

The clock in the top-left corner (`T+ mm:ss.s`) shows the time since the flight started, which makes it easy to point at a moment in a screen recording. It resets with R and stops when you land or crash.

Joysticks and gamepads are picked up automatically. The stick controls pitch and roll, the twist or third axis is rudder, the fourth axis is throttle, and the hat switch trims.

## Tuning

All aerodynamic coefficients, mass, thrust, stall angles, trim, wind, runway and waypoint layout live in `config.py`; per-aircraft overrides are in `aircraft.py`. If the frame rate is low on an older PC, lower `TERRAIN_GRID`, `TREE_CANDIDATES`, `MAX_CARS_DRAWN` or `MAX_PEOPLE_DRAWN` in `config.py`.

## Checks

- `python tools/flight_test.py` runs the full Demo Flight without a window and prints the scorecard. Add `--approach` to fly the Final Approach Challenge, `--wind 20 90` to change the wind (speed in knots, direction it blows from), `--plane 1` or `--plane 2` for the other aircraft, or `--all-routes` to have the autopilot fly every city route.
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
| `world.py` | Airports, cities, lakes, routes and the terrain height field |
| `aircraft.py` | The three flyable aircraft and their handling |
| `meshes.py` | Vectorised geometry for buildings, trees, clouds, cars, people and airframes |
| `config.py` | Every tunable constant |

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
