"""Headless flight test: lets the demo autopilot fly a full circuit with no window.

Usage:  python tools/flight_test.py [--approach] [--wind KTS DIR] [--quiet]
Exits with status 1 if the flight crashes or never finishes.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from demo import DemoAutopilot  # noqa: E402
from physics import FlightPhysics  # noqa: E402


def run(approach: bool = False, wind: tuple[float, float] | None = None, quiet: bool = False, max_s: float = 900.0):
    phys = FlightPhysics()
    if approach:
        phys.reset_final_approach()
    else:
        phys.reset_free_flight()
    if wind is not None:
        phys.wind_speed_kts, phys.wind_dir_deg = wind
    ap = DemoAutopilot()
    ap.reset()
    if approach:
        ap.phase = "FINAL_APPROACH"
    t = 0.0
    last_log = -5.0
    last_phase = None
    s = phys.state
    while t < max_s:
        c = ap.compute_controls(phys)
        phys.step(config.PHYSICS_DT, c)
        t += config.PHYSICS_DT
        s = phys.state
        if not quiet and (t - last_log >= 5.0 or ap.phase != last_phase):
            last_log = t
            last_phase = ap.phase
            print(f"{t:6.1f}s {ap.phase:16s} alt {s.altitude_ft:6.0f}ft ias {s.ias_kts:5.1f} vs {s.vs_fpm:6.0f} "
                  f"p {s.pitch_deg:5.1f} r {s.roll_deg:6.1f} h {s.heading_deg:5.1f} x {s.pos[0]:7.1f} z {s.pos[2]:7.0f} "
                  f"wp {len(s.waypoints_passed)}")
        if s.scorecard is not None:
            break
    return phys, ap, t


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--approach", action="store_true")
    ap.add_argument("--wind", nargs=2, type=float)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    phys, _ap, t = run(a.approach, tuple(a.wind) if a.wind else None, a.quiet)
    sc = phys.state.scorecard
    print(f"--- finished at {t:.1f}s, wind {phys.wind_speed_kts:.0f} kt from {phys.wind_dir_deg:.0f}, "
          f"waypoints {len(phys.state.waypoints_passed)}/{len(config.WAYPOINT_RINGS)}")
    if sc is None:
        print("NO SCORECARD (flight did not finish)")
        return 1
    print(f"grade {sc.grade} {sc.crash_reason} vs {sc.touchdown_vs_fpm:.0f} fpm offset {sc.centerline_offset_m:.1f} m "
          f"dist {sc.touchdown_dist_from_threshold_m:.0f} m zone {sc.zone_accuracy}")
    return 1 if sc.grade == "Crash" else 0


if __name__ == "__main__":
    sys.exit(main())
