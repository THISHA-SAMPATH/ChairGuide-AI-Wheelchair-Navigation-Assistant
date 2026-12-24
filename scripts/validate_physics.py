"""
Compare the 3D chair physics with textbook hand calculations and save the results.
Deterministic: no random numbers are used.

    python scripts/validate_physics.py
"""
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend import physics3d as p3  # noqa: E402

TOLERANCE_PCT = 3.0


def main() -> int:
    import mujoco
    cases = []
    for chair in p3.CHAIRS:
        for speed in (0.4, 0.8, 1.2):
            cases.append(dict(maneuver="straight_stop", chair=chair, speed_mps=speed))
        for speed, yaw in ((0.4, 0.4), (0.8, -0.6), (1.2, 1.2)):
            cases.append(dict(maneuver="turn", chair=chair, speed_mps=speed, yaw_rate=yaw))
        cases.append(dict(maneuver="spin", chair=chair, yaw_rate=1.0))
        for slope in (5.0, -5.0):
            cases.append(dict(maneuver="straight_stop", chair=chair, slope_deg=slope))
    rows, worst = [], 0.0
    for case in cases:
        r = p3.run_maneuver(**case)
        for c in r["checks"]:
            worst = max(worst, c["error_pct"])
            rows.append({"chair": case["chair"], "maneuver": case["maneuver"], **r["settings"], **c})
    stress = [{**r["settings"], "chair": "standard", "checks": r["checks"], "summary": r["summary"]}
              for r in (p3.run_maneuver("straight_stop", "standard", speed_mps=1.2, **k)
                        for k in ({"friction": 0.3}, {"friction": 0.1}, {"slope_deg": 10.0}, {"slope_deg": 15.0}))]
    passed = worst <= TOLERANCE_PCT
    out = PROJECT_ROOT / "data" / "physics_validation" / "results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "engine": f"MuJoCo {mujoco.__version__}", "physics_dt_s": p3.PHYSICS_DT, "tolerance_pct": TOLERANCE_PCT,
        "passed": passed, "worst_error_pct": worst, "checks": rows, "outside_hand_calculation_assumptions": stress,
        "limitations": [
            "Compared with textbook formulas only, not with measurements of a real wheelchair.",
            "Chair sizes, masses and motor limits are representative round numbers, not manufacturer data.",
            "No suspension, seat cushion or user movement is modelled.",
        ],
    }, indent=1), encoding="utf-8")
    print(f"{len(rows)} checks, worst error {worst:.2f}% (limit {TOLERANCE_PCT}%): {'PASS' if passed else 'FAIL'}")
    print(f"Saved {out}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
