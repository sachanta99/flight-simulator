# Skyline Flight (OpenGame / browser version)

A browser port of the Skyline 3D Flight Simulator, packaged as an [OpenGame](https://github.com/nexu-io/opengame) game folder. It is plain HTML and JavaScript with Three.js for 3D. It has no build step, and every model, texture and sound is generated in code.

![Skyline Flight](cover.webp)

## Screenshots

**The four aircraft**

| | |
| --- | --- |
| ![Turboprop climbing out of Skyline Field](images/turboprop.jpg) | ![Trainer climbing past the tower and terminal](images/trainer.jpg) |
| Turboprop: single-engine, low wing (default) | Trainer: high-wing single prop |
| ![Business Jet climbing out](images/bizjet.jpg) | ![Airliner lifting off Runway 36](images/airliner.jpg) |
| Business Jet: twin rear engines, T-tail | Airliner: four-engine widebody |

**Flying**

| | |
| --- | --- |
| ![Main menu with aircraft and sky choices](images/menu.jpg) | ![Chase camera in a turn towards the next ring](images/chase-turn.jpg) |
| Main menu: modes, aircraft (K) and sky (N) | Chase camera in a turn, next ring ahead |
| ![Cockpit view with the HUD on final approach](images/cockpit-final.jpg) | ![Airliner flaring for touchdown at sunset](images/sunset-landing.jpg) |
| Cockpit view with the HUD on final | Sunset landing flare |
| ![Landing scorecard with an S grade](images/scorecard.jpg) | |
| Landing scorecard | |

All screenshots are from Demo Flight, rendered by the game itself.

## Play

- **Easiest:** double-click `index.html`. It runs from the file system in Chrome, Edge or Firefox.
- **From a local server:** `python -m http.server` in this folder, then open http://localhost:8000.
- **In OpenGame:** copy this folder to `$MOTION_DATA_DIR/games/skyline-flight/` and it shows up in the Game Studio. There you can run validate, playtest and publish on it.

Add `?demo`, `?free` or `?approach` to the URL to skip the menu, `?aircraft=turboprop`, `trainer`, `bizjet` or `airliner` to pick the plane, `?tod=day`, `?tod=golden` or `?tod=sunset` to pick the sky, and `?fps` to show the frame rate.

## What's in this first stage

- Four aircraft, picked on the menu or with K: a low-wing Turboprop (default), a high-wing Trainer, a twin-engine Business Jet and a four-engine Airliner. Each has its own 6-DOF tuning, practice circuit and camera distance, and a detailed model built in code (`src/aircraft.js` and `src/scene.js`).
- Skyline Field (runway with markings, PAPI lights, taxiway, terminal, tower and hangars), Skyline town, the lake, hills, the mountain ring, about 9,000 trees and clouds.
- Free Flight with the eight-ring practice circuit, the Final Approach Challenge, and Demo Flight (the autopilot flies the circuit and lands; Space gives 2x speed).
- Vector HUD with speed and altitude tapes, pitch ladder, flight path marker, heading tape, navigation box, trim, flight clock and a landing scorecard.
- Three skies (golden hour, sunset, midday) and colourful crop fields.
- Chase, cockpit and free-orbit cameras. Keyboard and gamepad. Synthesized engine, wind and stall-horn sound.

Still to port: the other three cities and their airports, the six city-to-city routes, the Aerobatic aircraft, and cars and people.

## Controls

| Key | Action |
| --- | --- |
| W / ↓, S / ↑ | Pitch down / up |
| A / ←, D / → | Roll |
| Q / E | Rudder |
| Shift / Ctrl | Throttle up / down |
| [ / ] | Trim nose-down / nose-up |
| T | Auto-trim |
| G, F, B | Gear, flaps, brakes (airbrake in the air) |
| C | Camera: chase, cockpit, free orbit (drag to orbit, wheel to zoom) |
| N | Sky: golden hour, sunset, midday (also on the menu; remembered) |
| K | Aircraft: Turboprop, Trainer, Business Jet, Airliner (menu; remembered) |
| R, Esc, M | Restart, pause, main menu (from pause or the scorecard) |
| F3 | Frame rate |

## Files

| File | Contents |
| --- | --- |
| `game.json` | OpenGame metadata (title, genre, style, controls, cover) |
| `index.html` | Entry page: canvases, menus, styles |
| `src/sim.js` | Configuration, terrain height field, 6-DOF flight physics |
| `src/autopilot.js` | Demo Flight autopilot and a headless test runner |
| `src/aircraft.js` | Spec-driven procedural models of the Turboprop, Trainer and Business Jet |
| `src/scene.js` | Three.js world, procedural textures, aircraft model, cameras |
| `src/hud.js` | Canvas HUD |
| `src/main.js` | Game loop, input, menus, audio |
| `vendor/three.min.js` | Three.js r160 (MIT, see `vendor/three.LICENSE`) |

## Testing

In the browser console, `SF.runHeadlessDemo()` flies the whole demo without rendering and returns the scorecard. Pass an aircraft id as the third argument, e.g. `SF.runHeadlessDemo(1400, 'free', 'bizjet')`. Every aircraft should land with grade A or S. `SF.advance(seconds)` jumps the running game forward.
