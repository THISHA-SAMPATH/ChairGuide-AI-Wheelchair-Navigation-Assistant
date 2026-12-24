"""
Measure the virtual LiDAR and depth camera in random cluttered rooms where the true door width is known.

    python scripts/validate_sensors.py                 # 600 rooms, seed 2026
    python scripts/validate_sensors.py --n 200 --seed 1 --out ""   # quick try, nothing saved
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend import physics3d as p3, sensors as sn, worlds as wd  # noqa: E402

MATCH_M = 0.40      # a reading counts as the door if its centre is this close to the true centre
SENSORS = {"lidar": sn.LidarSpec(), "camera": sn.CameraSpec()}


def random_room(rng: np.random.Generator):
    """A room with one door in the far wall, another room behind it, and up to four pieces of furniture."""
    width = float(rng.uniform(0.70, 1.40))
    door_x = float(rng.uniform(-1.2, 1.2))
    distance, side = float(rng.uniform(1.0, 3.5)), float(rng.uniform(-1.0, 1.0))
    # Sensor position relative to the door, then the chair pose that puts the sensor there
    sensor = (door_x + side, 4.0 - distance)
    heading = math.atan2(door_x - sensor[0], distance) + math.radians(float(rng.uniform(-20, 20)))
    half = p3.CHAIRS["standard"].length / 2
    start = (sensor[0] - half * math.sin(heading), sensor[1] - half * math.cos(heading), heading)
    boxes = []
    for i in range(int(rng.integers(0, 5))):
        size = [float(rng.uniform(0.3, 1.2)), float(rng.uniform(0.3, 0.8)), float(rng.uniform(0.4, 1.9))]
        centre = [float(rng.uniform(-2.4, 2.4)), float(rng.uniform(-0.5, 3.5))]
        reach = math.hypot(size[0], size[1]) / 2
        if math.dist(centre, start[:2]) > reach + 0.7 and math.dist(centre, (door_x, 4.0)) > reach + 0.6:
            boxes.append({"name": f"box {i}", "center": centre, "size": size})
    world = wd.World.model_validate({
        "id": "random_room", "label": "", "description": "", "bounds": [-10, -10, 10, 10],
        "start": {"x": 0, "y": 0}, "route": [[0, 1]], "boxes": boxes,
        "walls": [
            {"name": "door wall", "start": [-3, 4], "end": [3, 4],
             "doors": [{"name": "door", "at": door_x + 3 - width / 2, "width": width}]},
            {"name": "left", "start": [-3, -2.5], "end": [-3, 7]}, {"name": "right", "start": [3, -2.5], "end": [3, 7]},
            {"name": "rear", "start": [-3, -2.5], "end": [3, -2.5]}, {"name": "end", "start": [-3, 7], "end": [3, 7]}]})
    angle = abs(math.degrees(math.atan2(side, distance)))
    return world, start, width, (door_x, 4.0), distance, angle


def distance_to_solid(world: wd.World, p) -> float:
    """Distance from a floor point to the nearest wall or piece of furniture (0 inside one)."""
    best = math.inf
    for wall in world.walls:
        for a, b in wall.solid_parts():
            length = math.dist(a, b)
            ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
            along = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
            across = abs((p[1] - a[1]) * ux - (p[0] - a[0]) * uy)
            best = min(best, math.hypot(max(0, -along, along - length), max(0, across - wd.WALL_THICKNESS / 2)))
    for box in world.boxes:
        best = min(best, math.hypot(*(max(0, abs(p[i] - box.center[i]) - box.size[i] / 2) for i in (0, 1))))
    return best


def is_real_gap(world: wd.World, ends) -> bool:
    """True if a reported opening is empty floor with something solid at both ends."""
    a, b = ends
    middle = [(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])) for f in np.linspace(0.1, 0.9, 17)]
    return max(distance_to_solid(world, e) for e in ends) < 0.12 and min(distance_to_solid(world, m) for m in middle) > 0


def evaluate(n: int, seed: int):
    rng = np.random.default_rng(seed)
    records = []
    for room in range(n):
        world, start, width, centre, distance, angle = random_room(rng)
        sim = p3.Chair3D("standard", start=start, world_xml=wd.geometry_xml(world, 0.9))
        pose = sim.state()
        for name, spec in SENSORS.items():
            for fault in sn.FAULTS:
                if fault != "none" and not fault.startswith(name):
                    continue
                sensor = sn.VirtualSensor(sim, spec, room)
                sensor.read()                        # a first good reading, so a frozen sensor has one to repeat
                scan = sensor.read(fault)
                near, gaps, imaginary = None, 0, 0
                for o in sn.detect_openings(scan):
                    miss = math.dist(sn.to_world(o["center"], pose), centre)
                    if miss < MATCH_M and (near is None or miss < near[0]):
                        near = (miss, o["width"] - width)
                    elif miss >= MATCH_M:
                        real = is_real_gap(world, [sn.to_world(e, pose) for e in o["ends"]])
                        gaps, imaginary = gaps + real, imaginary + (not real)
                records.append({"sensor": name, "fault": fault, "distance": distance, "angle": angle,
                                "furniture": len(world.boxes), "error": None if near is None else near[1],
                                "gaps": gaps, "imaginary": imaginary, "flagged": bool(scan.problems)})
    return records


def summarise(rows):
    err = np.array([r["error"] for r in rows if r["error"] is not None])
    out = {"readings": len(rows), "door_found_rate": round(len(err) / len(rows), 3),
           "furniture_gaps_per_reading": round(float(np.mean([r["gaps"] for r in rows])), 3),
           "imaginary_openings_per_reading": round(float(np.mean([r["imaginary"] for r in rows])), 3),
           "fault_reported_rate": round(float(np.mean([r["flagged"] for r in rows])), 3)}
    if len(err):
        out |= {"width_error_median_cm": round(100 * float(np.median(np.abs(err))), 2),
                "width_error_p95_cm": round(100 * float(np.percentile(np.abs(err), 95)), 2),
                "width_error_max_cm": round(100 * float(np.abs(err).max()), 2),
                "width_bias_cm": round(100 * float(err.mean()), 2)}
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--n", type=int, default=600)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--out", default="data/sensor_benchmark/results.json")
    args = parser.parse_args()
    records = evaluate(args.n, args.seed)
    result = {"rooms": args.n, "seed": args.seed, "door_widths_m": [0.70, 1.40], "sensors": {}, "faults": {}}
    for name in SENSORS:
        good = [r for r in records if r["sensor"] == name and r["fault"] == "none"]
        result["sensors"][name] = {
            "overall": summarise(good),
            "by_distance_m": {f"{a}-{b}": summarise([r for r in good if a <= r["distance"] < b])
                              for a, b in ((1.0, 1.5), (1.5, 2.5), (2.5, 3.5))},
            "by_viewing_angle_deg": {f"{a}-{b}": summarise([r for r in good if a <= r["angle"] < b])
                                     for a, b in ((0, 15), (15, 30), (30, 46))},
        }
    for fault in sn.FAULTS[1:]:
        result["faults"][fault] = summarise([r for r in records if r["fault"] == fault])
    result["limitations"] = [
        "Synthetic sensors in synthetic rooms with straight walls and open doorways; no real sensor data.",
        "Glass is invisible to both sensors and is not detected or reported.",
        "One stationary reading per room from the standard chair on a flat floor.",
    ]
    for group in ("sensors", "faults"):
        for name, value in result[group].items():
            print(f"{name:14s}", value["overall"] if group == "sensors" else value)
            if group == "sensors":
                for key in ("by_distance_m", "by_viewing_angle_deg"):
                    for k, v in value[key].items():
                        print("   ", k, v)
    if args.out:
        path = PROJECT_ROOT / args.out
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"Saved {path}")


if __name__ == "__main__":
    main()
