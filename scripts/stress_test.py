"""
Drive the copilot through many random scenarios while things go wrong: random rooms and homes, chair sizes, floor
grip, driver drift, walking people, and faults that start at a random moment. Look for anything that makes it hit something.

    python scripts/stress_test.py                           # 360 scenarios, seed 2030; saves data/stress_test/results.json
    python scripts/stress_test.py --n 48 --seed 1 --out ""  # quick try, nothing saved
    python scripts/stress_test.py --only 17,203 --out ""    # look at single scenarios again
    python scripts/stress_test.py --n 60 --out "" --check   # exit with an error if a safety limit is broken

Even-numbered scenarios have no fault. The others take every fault in turn; half of the faults pass after 0.5 to 3 s.
Everything here is invented: rooms, people, driver and faults. It can find problems. It cannot show that a real chair is safe.
"""
import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")
import numpy as np  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend import assist, faults, home as hm, physics3d as p3, worlds as wd  # noqa: E402
from scripts.evaluate_assist import interval, random_room, result_of  # noqa: E402
from scripts.validate_home_check import chair_size, random_home  # noqa: E402

KINDS = ("doorway", "people", "unaware_people", "home", "built_in")
HIT_KINDS = ("wall or furniture", "person in view", "person out of view")
RESULTS = ("arrived", "stopped", "hit", "walked_into", "tipped")
MAX_TIME_S = 90.0
START_OUTSIDE_M = -1.7
CHAIR_NAMES = tuple(p3.CHAIRS)
FAULT_KINDS = faults.KINDS[1:]
# Limits for --check, in percent of scenarios. They catch a clear step backwards, not small changes: a limit counts as
# broken only when the whole 95% range is past it, so a short run does not fail by bad luck. They are not safety targets.
MAX_HIT_PCT = {"no fault": 8.0, "with a fault": 12.0}
MAX_FIXED_HIT_PCT = 2.0             # walls and furniture, without a fault
MIN_ARRIVED_PCT = 65.0


def home_world(rng: np.random.Generator, chair: str) -> wd.World:
    """A random furnished home and a route in it that the home checker calls easy for this chair."""
    size, offset = chair_size(chair), p3.CHAIRS[chair].axle_offset
    while True:
        home = random_home(rng)
        if any(d.step_m > size.climb_m for w in home.walls for d in w.doors):
            continue
        easy = [p for p in hm.check(home, size, suggest=False)["places"] if p["result"] == "easy"]
        if easy:
            place = max(easy, key=lambda p: len(p["route"]))
            break
    path = [(x + offset * math.sin(a), y + offset * math.cos(a)) for x, y, a in place["route"]]
    points = [path[0]]
    for p in path[1:]:
        if math.dist(p, points[-1]) > 0.10:
            points.append(p)
    # Arrive from outside, roughly facing the front door
    door = home.walls[0].doors[0]
    x, heading = door.at + door.width / 2 + float(rng.uniform(-0.4, 0.4)), float(rng.uniform(-20, 20))
    inside = next(i for i, p in enumerate(points) if p[1] > 0.3)
    route = [(door.at + door.width / 2, -0.5), *points[inside:]]
    world = hm.to_world(home, place["name"], heading)
    x0, y0, x1, y1 = world.bounds
    return world.model_copy(update={"route": route, "start": wd.Start(x=x, y=START_OUTSIDE_M, heading_deg=heading),
                                    "bounds": (x0, min(y0, START_OUTSIDE_M - 1.0), x1, y1)})


def scenario(seed: int, index: int) -> dict:
    """Everything about one scenario follows from the seed and its number."""
    rng = np.random.default_rng([seed, index])
    kind, chair = KINDS[(index // 2) % len(KINDS)], str(rng.choice(CHAIR_NAMES))
    if kind == "built_in":
        library = wd.load_worlds()
        world, chair = library[str(rng.choice(sorted(library)))], "standard"
    elif kind == "home":
        world = home_world(rng, chair)
    else:
        world = random_room(rng, kind, min_door=p3.CHAIRS[chair].width + 0.12)
    world = world.model_copy(update={"speed_mps": float(rng.uniform(0.35, 0.6))})
    start = float(rng.uniform(2.0, 9.0))
    end = start + float(rng.uniform(0.5, 3.0)) if rng.random() < 0.5 else math.inf
    fault = faults.Fault(FAULT_KINDS[(index // 2) % len(FAULT_KINDS)], start, end) if index % 2 else faults.Fault()
    return {"kind": kind, "world": world, "chair": chair, "fault": fault, "drift_deg": float(rng.uniform(0.0, 16.0)),
            "friction": float(rng.uniform(0.4, 1.0))}


def drive(job) -> dict:
    seed, index, *front_only = job
    s = scenario(seed, index)
    fault = s["fault"]
    run = wd.run_world(s["world"], s["chair"], seed=seed * 10_000 + index, friction=s["friction"], mode="assisted",
                       drift_deg=s["drift_deg"], sensor_fault=fault, max_time_s=MAX_TIME_S, keep_readings=False, side_sensors=not any(front_only))
    frames, contact = run["frames"], run["contact"]
    row = {"index": index, "kind": s["kind"], "world": s["world"].id, "chair": s["chair"], "fault": fault.kind,
           "drift_deg": round(s["drift_deg"], 1), "friction": round(s["friction"], 2),
           "speed_mps": round(s["world"].speed_mps, 2), "result": result_of(run), "contact": contact,
           "time_s": run["summary"]["duration_s"], "final_status": run["summary"]["final_status"],
           "max_tilt_deg": run["summary"]["max_tilt_deg"],
           "finite": all(math.isfinite(f[k]) for f in frames for k in ("x", "y", "v", "omega")),
           "false_alarm_s": round(sum(f.get("status") in assist.FAULTS and not (contact and f["t"] >= contact["t"]) for f in frames) * p3.CONTROL_DT, 2)
           if fault.kind == "none" else None}
    if fault.kind != "none":
        lasts = "stays" if fault.end_s == math.inf else "passes"
        began = [f for f in frames if f["t"] >= fault.start_s]
        # After a contact the chair no longer moves as told, which looks like a drive fault but noticed nothing in time
        in_time = [f for f in began if not (contact and f["t"] >= contact["t"])]
        noticed = next((f["t"] - fault.start_s for f in in_time if f.get("status") in assist.FAULTS), None)
        row.update(fault_start_s=round(fault.start_s, 1), fault_lasts=lasts, fault_happened=bool(began),
                   noticed_after_s=None if noticed is None else round(noticed, 2),
                   hit_after_fault=bool(contact and contact["t"] >= fault.start_s))
    return row


def kind_of_hit(row) -> str:
    """"Out of view" means beside or behind the front edge, where only the side scanners look."""
    if not row["contact"]["object"].startswith("person"):
        return HIT_KINDS[0]
    return HIT_KINDS[2] if row["contact"].get("out_of_view") else HIT_KINDS[1]


def summarise(rows) -> dict:
    out = {"runs": len(rows)}
    for key in RESULTS:
        count = sum(r["result"] == key for r in rows)
        out[key] = {"count": count, "pct": round(100 * count / len(rows), 1), "ci95": interval(count, len(rows))}
    hits = [kind_of_hit(r) for r in rows if r["result"] == "hit"]
    out["hit"]["what"] = {k: hits.count(k) for k in HIT_KINDS}
    speeds = [r["contact"]["speed_mps"] for r in rows if r["result"] == "hit"]
    out["max_hit_speed_mps"] = max(speeds) if speeds else None
    noticed = [r["noticed_after_s"] for r in rows if r.get("noticed_after_s") is not None]
    if any(r["fault"] != "none" for r in rows):
        out["noticed"] = {"count": len(noticed), "median_s": round(float(np.median(noticed)), 2) if noticed else None}
    return out


def broken_limits(report: dict) -> list:
    """Safety limits this result breaks, as sentences."""
    found = []
    for name, limit in MAX_HIT_PCT.items():
        group = report["groups"].get(name)
        if group and group["hit"]["ci95"][0] > limit:
            found.append(f"{name}: the chair hit something in {group['hit']['pct']}% of runs (limit {limit}%)")
        if group and group["tipped"]["count"]:
            found.append(f"{name}: the chair tipped over {group['tipped']['count']} times")
    clean = report["groups"].get("no fault")
    fixed = clean["hit"]["what"][HIT_KINDS[0]] if clean else 0
    if clean and interval(fixed, clean["runs"])[0] > MAX_FIXED_HIT_PCT:
        found.append(f"no fault: the chair hit walls or furniture {fixed} times in {clean['runs']} runs (limit {MAX_FIXED_HIT_PCT}%)")
    if clean and clean["arrived"]["ci95"][1] < MIN_ARRIVED_PCT:
        found.append(f"no fault: only {clean['arrived']['pct']}% arrived (limit {MIN_ARRIVED_PCT}%)")
    if report["not_finite"]:
        found.append(f"{report['not_finite']} runs produced numbers that are not finite")
    return found


def summary_of(rows, seed: int) -> dict:
    clean, faulty = [r for r in rows if r["fault"] == "none"], [r for r in rows if r["fault"] != "none"]
    groups = {"no fault": clean, "with a fault": faulty}
    groups.update({f"no fault, {k}": [r for r in clean if r["kind"] == k] for k in KINDS})
    groups.update({f"no fault, {c} chair": [r for r in clean if r["chair"] == c] for c in CHAIR_NAMES})
    groups.update({k: [r for r in faulty if r["fault"] == k and r["fault_happened"]] for k in FAULT_KINDS})
    return {"seed": seed, "scenarios": len(rows), "not_finite": sum(not r["finite"] for r in rows),
            "false_alarm_runs": sum(bool(r["false_alarm_s"]) for r in clean),
            "groups": {name: summarise(g) for name, g in groups.items() if g}, "runs": rows}


def drive_all(jobs, workers: int, part: Path = None) -> list:
    """Run every job. If a worker process dies, usually for lack of memory, go on with one worker fewer.

    Finished runs are kept in `part`, so an interrupted test goes on where it stopped.
    """
    done = {}
    if part and part.exists():
        done = {r["index"]: r for r in map(json.loads, part.read_text(encoding="utf-8").splitlines())}
    while True:
        left = [j for j in jobs if j[1] not in done]
        if not left:
            return [done[j[1]] for j in jobs]
        try:
            with ProcessPoolExecutor(workers) as pool:
                for future in as_completed([pool.submit(drive, j) for j in left]):
                    row = future.result()
                    done[row["index"]] = row
                    if part:
                        with part.open("a", encoding="utf-8") as f:
                            f.write(json.dumps(row) + "\n")
        except BrokenProcessPool:
            if workers == 1:
                raise
            workers -= 1
            print(f"A worker process stopped; going on with {workers}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=360)
    ap.add_argument("--seed", type=int, default=2030)
    ap.add_argument("--workers", type=int, default=max(1, min(4, (os.cpu_count() or 2) - 1)))
    ap.add_argument("--only", default="", help="comma-separated scenario numbers")
    ap.add_argument("--out", default=str(PROJECT_ROOT / "data" / "stress_test" / "results.json"))
    ap.add_argument("--resume", default="", help="file that keeps finished runs, so the test can go on after being interrupted")
    ap.add_argument("--check", action="store_true", help="fail when a safety limit is broken")
    ap.add_argument("--front-only", action="store_true", help="leave out the side scanners, for comparison")
    args = ap.parse_args()
    began = time.perf_counter()
    indices = [int(i) for i in args.only.split(",")] if args.only else range(args.n)
    part = Path(args.resume) if args.resume else None
    rows = drive_all([(args.seed, i, args.front_only) for i in indices], args.workers, part)
    report = summary_of(rows, args.seed)
    for name, g in report["groups"].items():
        print(f"{name:26s}" + "  ".join(f"{k} {g[k]['count']:3d}" for k in RESULTS) + f"  of {g['runs']}"
              + (f"  hit: {g['hit']['what']}" if g["hit"]["count"] else "")
              + (f"  noticed {g['noticed']['count']} after {g['noticed']['median_s']} s" if "noticed" in g else ""))
    print(f"false alarms in {report['false_alarm_runs']} runs without a fault; took {time.perf_counter() - began:.0f} s")
    for r in rows:
        if r["result"] in ("hit", "tipped") or args.only or (r["result"] == "stopped" and r["fault"] == "none"):
            print("  ", {k: v for k, v in r.items() if v is not None and k not in ("finite",)})
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
        print(f"Saved {out}")
    if args.check:
        problems = broken_limits(report)
        print("\n".join(problems) or "All safety limits kept.")
        sys.exit(bool(problems))


if __name__ == "__main__":
    main()
