# Contributing

Thanks for your interest in Skyline 3D Flight Simulator. Bug reports, ideas and pull requests are all welcome.

## Reporting a bug

Open an issue with:
- what you did and what you expected,
- the flight clock time (`T+ mm:ss.s`, top-left of the screen) when it happened, if it was during a flight,
- your Windows version, Python version and the frame rate (press F3),
- any traceback from the console.

## Making a change

1. Fork the repo and create a branch.
2. Set up: `py -3.11 -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt`
3. Make your change. Tunable numbers belong in `config.py` (or `aircraft.py` for per-aircraft handling).
4. Check that the autopilot still lands: `python tools/flight_test.py` (and `--approach`, `--all-routes` if you touched physics, `demo.py` or `world.py`).
5. If you changed graphics, check the frame rate with `python main.py --bench`.
6. Open a pull request describing what changed and why, with a screenshot for visual changes.

## Ground rules

- Keep everything procedural: models, textures and sounds are generated in code, with no asset files.
- Keep dependencies to `pygame-ce`, `PyOpenGL` and `numpy` unless there is a strong reason.
- Be kind in issues and reviews.
