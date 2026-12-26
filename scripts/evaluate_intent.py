"""
Test the trained intent model (backend/intent.py) in new rooms, on kinds of driver that were not in its training.

    python scripts/evaluate_intent.py                      # 210 rooms x 6 ways of driving, 1 to 1.5 hours
    python scripts/evaluate_intent.py --n 28 --seed 1 --out ""   # quick try, nothing saved
    python scripts/evaluate_intent.py --recount            # work out the room by room comparison again from the saved drives

The same driver goes through the same room in six ways: alone; with the earlier hand-tuned controller; with the copilot
knowing the destination; and with the copilot not knowing it, and never guessing, using the simple joystick rule, or using
the trained model.

Rooms and drivers are invented. This says nothing about real wheelchair users.
"""
import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")
import numpy as np  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PROJECT_ROOT), str(PROJECT_ROOT / "scripts")]

from backend import drivers, intent, physics3d, worlds as wd  # noqa: E402
from evaluate_assist import interval, result_of  # noqa: E402
from train_intent import CHAIRS, room_with_choices, scores  # noqa: E402

WAYS = {"alone": ("driver", None), "known": ("assisted", None), "never": ("assisted", "never"),
        "rule": ("assisted", "rule"), "learned": ("assisted", "learned"),
        "hand_tuned": ("hand_tuned", None)}          # the earlier controller, which only helps at doorways
# Mostly unseen kinds; one familiar kind shows what is lost on the others
KINDS = (*drivers.UNSEEN_KINDS, "drifting", *drivers.UNSEEN_KINDS)


def drive(job):
    seed, index, way = job
    rng = np.random.default_rng([seed, index])
    kind, people = KINDS[index % len(KINDS)], index % 5 == 0
    chair = str(rng.choice(CHAIRS))
    wide = physics3d.CHAIRS[chair].width             # doors are tighter than in training: 6 to 16 cm to spare on each side
    world = room_with_choices(rng, people, (wide + 0.12, wide + 0.32))
    mode, guess = WAYS[way]
    seen = []                                        # what the model saw, with the right answer
    original = wd.Pilot.command

    def watched(pilot, state, walkers, *rest):
        out = original(pilot, state, walkers, *rest)
        c = pilot.controller
        if guess and pilot.step % 10 == 1 and pilot.last_user[0] >= 0 and (features := c.watcher.features()) is not None:
            bearing, left = pilot.driver.where_to((state["axle_x"], state["axle_y"], state["heading_rad"]), intent.LOOK_M)
            seen.append((features, intent.label_of(bearing, left)))
        return out

    wd.Pilot.command = watched
    try:
        run = wd.run_world(world, chair=chair, seed=seed * 10_000 + index, mode=mode, guess=guess, habit=kind,
                           max_time_s=60.0, keep_readings=False)
    finally:
        wd.Pilot.command = original
    moving = [f for f in run["frames"] if abs(f.get("user_v", 0)) + abs(f.get("user_omega", 0)) > 0.1]
    against = np.mean([abs(f["omega"] - f["user_omega"]) > 0.3 for f in moving]) if moving else 0.0
    return {"index": index, "driver": kind, "people": people, "wish": world.description, "way": way, "result": result_of(run),
            "contact": run["contact"], "time_s": run["summary"]["duration_s"], "against_driver_pct": round(100 * float(against), 1),
            "mean_alpha": run["summary"]["mean_alpha"], "final_status": run["summary"]["final_status"]}, seen


def summarise(rows):
    n, out = len(rows), {"runs": len(rows)}
    for key in ("arrived", "stopped", "hit", "walked_into", "tipped"):
        count = sum(r["result"] == key for r in rows)
        out[key] = {"count": count, "pct": round(100 * count / n, 1), "ci95": interval(count, n)}
    times = [r["time_s"] for r in rows if r["result"] == "arrived"]
    out["median_time_s"] = round(float(np.median(times)), 1) if times else None
    out["against_driver_pct"] = round(float(np.mean([r["against_driver_pct"] for r in rows])), 1)
    out["mean_authority"] = round(float(np.mean([r["mean_alpha"] for r in rows])), 2)
    return out


def room_by_room(rows):
    """The model against each other way in the same rooms, unseen drivers only. Only rooms that end differently say anything;
    the chance is the exact two-sided sign test: how often a difference this large appears if both are equally good."""
    arrived = {(r["index"], r["way"]): r["result"] == "arrived" for r in rows if r["driver"] in drivers.UNSEEN_KINDS}
    rooms, out = sorted({i for i, _ in arrived}), {}
    for way in WAYS:
        if way == "learned" or (rooms[0], way) not in arrived or (rooms[0], "learned") not in arrived:
            continue
        better = sum(arrived[i, "learned"] and not arrived[i, way] for i in rooms)
        worse = sum(arrived[i, way] and not arrived[i, "learned"] for i in rooms)
        n = better + worse
        chance = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(better, worse) + 1)) / 2 ** n)
        out[way] = {"only_the_model_arrived": better, "only_the_other_arrived": worse, "chance_if_equal": round(chance, 4)}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=210)
    ap.add_argument("--seed", type=int, default=4002)
    ap.add_argument("--ways", default=",".join(WAYS))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 3))
    ap.add_argument("--out", default=str(PROJECT_ROOT / "data" / "intent_model" / "results.json"))
    ap.add_argument("--recount", action="store_true")
    args = ap.parse_args()
    if args.recount:
        report = json.loads(Path(args.out).read_text(encoding="utf-8"))
        report = {**{k: v for k, v in report.items() if k != "runs"}, "room_by_room": room_by_room(report["runs"]), "runs": report["runs"]}
        Path(args.out).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
        return print(report["room_by_room"])
    ways = args.ways.split(",")
    with ProcessPoolExecutor(args.workers) as pool:
        done = list(pool.map(drive, [(args.seed, i, w) for i in range(args.n) for w in ways]))
    rows = [r for r, _ in done]
    model, rule = intent.Model.load(), intent.JoystickRule()
    report = {"rooms": args.n, "seed": args.seed, "unseen_kinds": list(drivers.UNSEEN_KINDS), "guesses": {}, "drives": {}}
    # Both are asked about the same moments, taken from the drives in which the copilot was not told the destination
    for kind in ("unseen", *dict.fromkeys(KINDS)):
        pairs = [p for r, seen in done for p in seen if r["driver"] == kind or (kind == "unseen" and r["driver"] in drivers.UNSEEN_KINDS)]
        if not pairs:
            continue
        x, y = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])
        said = np.array([intent.CLASSES.index(rule.guess(f)[0]) for f in x])
        report["guesses"][kind] = {"learned": scores(model.chances(x), y, model.sure_from),
                                   "rule": scores(np.eye(len(intent.CLASSES))[said], y), "always ahead": scores(np.eye(len(intent.CLASSES))[np.full(len(y), 2)], y)}
    if report["guesses"]:
        features, times = x[0], []
        for _ in range(3000):
            began = time.perf_counter()
            model.guess(features)
            times.append((time.perf_counter() - began) * 1000)
        report["guess_ms"] = {"median": round(float(np.median(times)), 3), "p99": round(float(np.percentile(times, 99)), 3)}
    for way in ways:
        mine = [r for r in rows if r["way"] == way]
        unseen = [r for r in mine if r["driver"] in drivers.UNSEEN_KINDS]
        report["drives"][way] = {"unseen": summarise(unseen), **{k: summarise([r for r in mine if r["driver"] == k]) for k in dict.fromkeys(KINDS)}}
        s = report["drives"][way]["unseen"]
        print(f"{way:9s}" + "  ".join(f"{k} {s[k]['pct']:5.1f}%" for k in ("arrived", "stopped", "hit", "walked_into"))
              + f"  n={s['runs']}  time {s['median_time_s']}s  against driver {s['against_driver_pct']}%  authority {s['mean_authority']}")
    for kind, g in report["guesses"].items():
        for name, s in g.items():
            print(f"{kind:12s}{name:13s}", {k: v for k, v in s.items() if k != "examples"})
    print(report.get("guess_ms"))
    report["room_by_room"] = room_by_room(rows)
    print(report["room_by_room"])
    report["runs"] = rows
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"Saved {out}")


if __name__ == "__main__":
    main()
