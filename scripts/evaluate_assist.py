"""
Compare ways of driving through the same random rooms with the same simulated drifting driver:
the driver alone, the earlier hand-tuned doorway controller, and the new copilot (with and without its side scanners).

    python scripts/evaluate_assist.py                        # 160 scenarios, seed 2029, several minutes
    python scripts/evaluate_assist.py --n 24 --seed 1 --out ""   # quick try, nothing saved
    python scripts/evaluate_assist.py --timing               # time taken by each control step on this computer

The rooms, people and driver are invented. This shows behaviour in simulation only.
"""
import argparse
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")             # one thread per worker process
import numpy as np  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend import physics3d as p3, worlds as wd  # noqa: E402

MODES = ("driver", "hand_tuned", "assisted_front_only", "assisted")
KINDS = ("doorway", "doorway", "people", "unaware_people", "built_in", "glass")
STILL_MPS, STILL_RAD_S = 0.05, 0.10


def point_to_segment(p, a, b) -> float:
    d = (b[0] - a[0], b[1] - a[1])
    f = max(0.0, min(1.0, ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / max(d[0] ** 2 + d[1] ** 2, 1e-9)))
    return math.dist(p, (a[0] + f * d[0], a[1] + f * d[1]))


def random_room(rng: np.random.Generator, kind: str, min_door: float = 0.80) -> wd.World:
    """One door between two rooms, furniture beside the route, and optionally people or a glass panel."""
    width, door_x = float(rng.uniform(min_door, 1.20)), float(rng.uniform(-1.2, 1.2))
    start = (float(np.clip(door_x + rng.uniform(-1.3, 1.3), -2.3, 2.3)), float(rng.uniform(0.0, 1.8)))
    goal = (float(np.clip(door_x + rng.uniform(-1.2, 1.2), -2.2, 2.2)), float(rng.uniform(5.9, 6.5)))
    route = [(door_x, 3.0), (door_x, 4.7), goal]
    heading = math.degrees(math.atan2(door_x - start[0], 3.0 - start[1])) + float(rng.uniform(-25, 25))
    legs = list(zip([start, *route], route))
    boxes, people = [], []
    for i in range(int(rng.integers(1, 7))):
        size = (float(rng.uniform(0.3, 1.2)), float(rng.uniform(0.3, 0.8)), float(rng.uniform(0.15, 1.9)))
        centre = (float(rng.uniform(-2.5, 2.5)), float(rng.uniform(-0.5, 7.0)))
        reach = math.hypot(size[0], size[1]) / 2
        if abs(centre[1] - 4.0) > reach + 0.1 and min(point_to_segment(centre, a, b) for a, b in legs) > reach + 0.55 \
                and math.dist(centre, start) > reach + 0.8:
            boxes.append({"name": f"box {i}", "center": centre, "size": size})
    if "people" in kind:
        for i in range(int(rng.integers(1, 3))):
            y = float(rng.choice([rng.uniform(2.2, 3.4), rng.uniform(4.6, 5.8)]))
            people.append({"name": f"person {i}", "path": [(-2.6, y), (2.6, y + float(rng.uniform(-0.5, 0.5)))],
                           "speed_mps": float(rng.uniform(0.4, 1.2)), "gives_way": kind == "people"})
    if kind == "glass":
        boxes.append({"name": "glass panel", "center": (door_x, 5.0), "size": (0.5, 0.03, 1.5), "glass": True})
    return wd.World.model_validate({
        "id": "random_room", "label": "", "description": "", "bounds": [-10, -10, 10, 10], "speed_mps": 0.6,
        "start": {"x": start[0], "y": start[1], "heading_deg": heading}, "route": route, "boxes": boxes, "people": people,
        "walls": [
            {"name": "door wall", "start": [-3, 4], "end": [3, 4],
             "doors": [{"name": "door", "at": door_x + 3 - width / 2, "width": width}]},
            {"name": "left", "start": [-3, -2.5], "end": [-3, 7.5]}, {"name": "right", "start": [3, -2.5], "end": [3, 7.5]},
            {"name": "rear", "start": [-3, -2.5], "end": [3, -2.5]}, {"name": "end", "start": [-3, 7.5], "end": [3, 7.5]}]})


def scenario(seed: int, index: int):
    rng = np.random.default_rng([seed, index])
    kind = KINDS[index % len(KINDS)]
    if kind == "built_in":
        library = wd.load_worlds()
        world = library[sorted(library)[(index // len(KINDS)) % len(library)]]
    else:
        world = random_room(rng, kind)
    return kind, world, float(rng.uniform(4.0, 16.0))


def result_of(run) -> str:
    """hit: any contact while the chair was moving or turning. walked_into: a person walked into a chair that was standing still."""
    contact = run["contact"]
    if contact:
        return "walked_into" if "out_of_view" in contact and contact["speed_mps"] < STILL_MPS \
            and contact["turning_rad_s"] < STILL_RAD_S else "hit"
    return "tipped" if run["outcome"] == "tipped" else "arrived" if run["outcome"] == "arrived" else "stopped"


def drive(job):
    seed, index, mode = job
    kind, world, drift = scenario(seed, index)
    run = wd.run_world(world, seed=seed * 10_000 + index, mode=mode.removesuffix("_front_only"),
                       side_sensors=not mode.endswith("_front_only"), drift_deg=drift, max_time_s=60.0)
    return {"index": index, "kind": kind, "world": world.id, "mode": mode, "result": result_of(run),
            "drift_deg": round(drift, 1), "contact": run["contact"], "time_s": run["summary"]["duration_s"],
            "mean_alpha": run["summary"]["mean_alpha"], "final_status": run["summary"]["final_status"],
            "timing_ms": run["timing_ms"]}


def interval(successes: int, n: int):
    """95% Wilson interval for a share, in percent."""
    z, p = 1.96, successes / n
    centre, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(100 * max(0.0, (centre - half) / (1 + z * z / n)), 1), round(100 * (centre + half) / (1 + z * z / n), 1)]


def summarise(rows):
    n, out = len(rows), {"runs": len(rows)}
    for key in ("arrived", "stopped", "hit", "walked_into", "tipped"):
        count = sum(r["result"] == key for r in rows)
        out[key] = {"count": count, "pct": round(100 * count / n, 1), "ci95": interval(count, n)}
    done = [r["time_s"] for r in rows if r["result"] == "arrived"]
    hits = [r["contact"]["speed_mps"] for r in rows if r["result"] == "hit"]
    out["median_time_s"] = round(float(np.median(done)), 1) if done else None
    out["median_hit_speed_mps"] = round(float(np.median(hits)), 2) if hits else None
    out["mean_authority"] = round(float(np.mean([r["mean_alpha"] for r in rows])), 2)
    return out


def measure_timing(out: Path) -> None:
    """One run at a time on an otherwise idle computer, so the numbers are not inflated by parallel work."""
    control, planning = [], []
    for name in ("apartment", "office_corridor", "ramp_entrance"):
        times = wd.run_world(wd.load_worlds()[name], seed=2, mode="assisted")["timing_ms"]
        control += times["control"][50:]             # leave out the first second of warm-up
        planning += times["planning"][2:]
    summary = lambda v: {"median": round(float(np.median(v)), 1), "p99": round(float(np.percentile(v, 99)), 1),
                         "max": round(float(np.max(v)), 1), "samples": len(v)}
    report = {"unit": "ms", "control_step": summary(control), "route_planning": summary(planning),
              "control_budget": 1000 * p3.CONTROL_DT,
              "control_steps_over_budget_pct": round(100 * float(np.mean(np.array(control) > 1000 * p3.CONTROL_DT)), 2)}
    print(json.dumps(report))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=160)
    ap.add_argument("--seed", type=int, default=2029)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 3))
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--only", default="", help="comma-separated scenario numbers, for looking into single cases")
    ap.add_argument("--out", default=str(PROJECT_ROOT / "data" / "assist_benchmark" / "results.json"))
    ap.add_argument("--timing", action="store_true", help="only measure how long the controller takes")
    args = ap.parse_args()
    if args.timing:
        return measure_timing(PROJECT_ROOT / "data" / "assist_benchmark" / "timing.json")
    modes = args.modes.split(",")
    indices = [int(i) for i in args.only.split(",")] if args.only else range(args.n)
    jobs = [(args.seed, i, m) for i in indices for m in modes]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(drive, jobs))
    main_kinds = [k for k in dict.fromkeys(KINDS) if k != "glass"]
    report = {"scenarios": len(indices), "seed": args.seed, "still_below": {"mps": STILL_MPS, "rad_s": STILL_RAD_S}, "modes": {}}
    for m in modes:
        mine = [r for r in rows if r["mode"] == m]
        # Glass is a known blind spot, so it is reported on its own instead of hidden in the average
        report["modes"][m] = {"overall_without_glass": summarise([r for r in mine if r["kind"] != "glass"]),
                              **{k: summarise([r for r in mine if r["kind"] == k]) for k in [*main_kinds, "glass"]
                                 if any(r["kind"] == k for r in mine)}}
    for m in modes:
        for name, s in report["modes"][m].items():
            print(f"{m:20s}{name:23s}" + "  ".join(f"{k} {s[k]['pct']:5.1f}%" for k in ("arrived", "stopped", "hit", "walked_into"))
                  + f"  n={s['runs']}  time {s['median_time_s']}s  hit speed {s['median_hit_speed_mps']}  authority {s['mean_authority']}")
    for r in rows:
        if r["mode"] == "assisted" and r["result"] != "arrived":
            print("  ", r["index"], r["kind"], r["world"], r["result"], r["contact"], r["final_status"], r["time_s"])
    report["runs"] = [{k: v for k, v in r.items() if k != "timing_ms"} for r in rows]
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"Saved {out}")


if __name__ == "__main__":
    main()
