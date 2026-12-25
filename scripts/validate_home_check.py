"""
Independent check of the home accessibility checker on random invented homes.

1. Every route it reports, before and after its suggested changes, is replayed in the MuJoCo model of the
   same home. The chair's outline must never touch a wall or a piece of furniture. The changed plan must
   also give exactly the result the report promised.
2. Places it calls blocked are searched again on a grid twice as fine, to count routes it may have missed.

    python scripts/validate_home_check.py              # 60 homes, seed 2026, about a minute
"""
import argparse
import json
import math
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend import home as hm, physics3d as p3, worlds as wd  # noqa: E402

CHAIRS = ("compact", "standard", "wide")


def chair_size(name: str) -> hm.ChairSize:
    spec = p3.CHAIRS[name]
    return hm.ChairSize(width=spec.width, length=spec.length)


def random_home(rng: np.random.Generator) -> hm.Home:
    """Four rooms around a central cross of walls, with random doors, steps and furniture."""
    u = lambda a, b: round(float(rng.uniform(a, b)) / 0.05) * 0.05
    w, d = u(6.0, 9.0), u(6.0, 9.0)
    x, y = u(0.4 * w, 0.6 * w), u(0.4 * d, 0.6 * d)

    def door(name, low, high):
        width = round(float(rng.uniform(0.66, 1.1)), 2)
        return {"name": name, "at": round(float(rng.uniform(low + 0.15, high - width - 0.15)), 2), "width": width,
                "step_m": round(float(rng.choice([0, 0, 0, 0, 0, 0.01, 0.03])), 3)}

    walls = [
        {"name": "front", "start": (0, 0), "end": (w, 0), "doors": [door("front door", 0, x)]},
        {"name": "right", "start": (w, 0), "end": (w, d)}, {"name": "back", "start": (0, d), "end": (w, d)},
        {"name": "left", "start": (0, 0), "end": (0, d)},
        {"name": "across", "start": (0, y), "end": (w, y), "doors": [door("door A", 0, x), door("door B", x, w)]},
        {"name": "along", "start": (x, 0), "end": (x, d), "doors": [door("door C", 0, y)]},
    ]
    rooms = [(0, 0, x, y), (x, 0, w, y), (0, y, x, d), (x, y, w, d)]
    furniture, places = [], []
    for i, (x0, y0, x1, y1) in enumerate(rooms):
        for k in range(int(rng.integers(0, 3))):
            size = (u(0.4, 1.6), u(0.4, 1.6))
            low = (x0 + 0.05 + size[0] / 2, y0 + 0.05 + size[1] / 2)
            high = (x1 - 0.05 - size[0] / 2, y1 - 0.05 - size[1] / 2)
            furniture.append({"name": f"item {i}{k}", "size": size, "movable": bool(rng.random() < 0.7),
                              "center": tuple(round(float(rng.uniform(a, b)), 2) for a, b in zip(low, high))})
        places.append({"name": f"room {i}", "at": (round((x0 + x1) / 2, 2), round((y0 + y1) / 2, 2))})
    front = walls[0]["doors"][0]
    return hm.Home(name="random", start=(front["at"] + front["width"] / 2, -0.9), walls=walls, furniture=furniture, places=places)


def replay(home: hm.Home, chair: str, routes) -> tuple:
    """Put the 3D chair at every pose of the routes. Returns (poses checked, poses touching something)."""
    import mujoco
    world = hm.to_world(home)
    sim = p3.Chair3D(chair, start=(home.start[0], home.start[1], 0.0), world_xml=wd.geometry_xml(world, 0.9))
    height, poses, touching = float(sim.data.qpos[2]), 0, 0
    for route in routes:
        for x, y, heading in route:
            sim.data.qpos[:7] = (x, y, height, math.cos(heading / 2), 0, 0, -math.sin(heading / 2))
            mujoco.mj_forward(sim.model, sim.data)
            poses += 1
            touching += sim.obstacle_contact() is not None
    return poses, touching


def finer(home: hm.Home, chair: hm.ChairSize) -> set:
    saved = hm.CELL
    hm.CELL = saved / 2
    try:
        return hm.Checker(home, chair).reached("tight", home)
    finally:
        hm.CELL = saved


def one_home(job) -> dict:
    seed, i = job
    home, chair = random_home(np.random.default_rng([seed, i])), CHAIRS[i % 3]
    size, count = chair_size(chair), Counter(homes=1)
    began = time.perf_counter()
    report = hm.check(home, size)
    seconds = time.perf_counter() - began
    changes = report["changes"] or {"needed": [], "comfort": [], "after": {"needed": {}}}
    plans = [(home, report)]
    if changes["needed"] or changes["comfort"]:
        fixed = hm.Home.model_validate(changes["home_after_all"])
        plans.append((fixed, hm.check(fixed, size, suggest=False)))
        promised = changes["after"]["all"]
        count["broken_promises"] += sum(p["result"] != promised[p["name"]] for p in plans[1][1]["places"])
    for plan, r in plans:
        poses, touching = replay(plan, chair, [p["route"] for p in r["places"]])
        count["poses"] += poses
        count["poses_touching"] += touching
    blocked = {p["name"] for p in report["places"] if p["result"] == "blocked"}
    count["places"] += len(report["places"])
    for p in report["places"]:
        count[p["result"]] += 1
    if blocked:
        count["missed_by_coarse_grid"] += len(blocked & finer(home, size))
    count["start_blocked"] += not report["start_free"]
    count["homes_needing_changes"] += bool(changes["needed"])
    if report["changes"]:
        still = {n for n, r in changes["after"]["needed"].items() if r == "blocked"}
        count["opened_by_changes"] += len(blocked - still)
        count["still_blocked"] += len(still)
    for c in changes["needed"]:
        count[f"needed_{c['kind']}"] += 1
    return {"count": count, "seconds": seconds}


COUNTS = ("homes", "places", "easy", "tight", "blocked", "poses", "poses_touching", "broken_promises", "missed_by_coarse_grid",
          "start_blocked", "homes_needing_changes", "opened_by_changes", "still_blocked",
          "needed_widen", "needed_ramp", "needed_move", "needed_remove")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=str(PROJECT_ROOT / "data" / "home_check" / "results.json"))
    args = ap.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        runs = list(pool.map(one_home, [(args.seed, i) for i in range(args.n)]))
    total = sum((r["count"] for r in runs), Counter())
    result = {"seed": args.seed, "grid_m": hm.CELL, **{k: int(total[k]) for k in COUNTS}}
    print(json.dumps(result, indent=1))
    seconds = [r["seconds"] for r in runs]
    print(f"Check time with suggestions: median {np.median(seconds):.1f} s, longest {max(seconds):.1f} s")
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    sys.exit(1 if total["poses_touching"] or total["broken_promises"] else 0)


if __name__ == "__main__":
    main()
