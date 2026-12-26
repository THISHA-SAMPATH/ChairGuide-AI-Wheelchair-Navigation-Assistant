"""
Train the model that guesses which way the driver wants to go (backend/intent.py).

    python scripts/train_intent.py --collect    # drive the simulated rooms and save the examples in build/ (some minutes)
    python scripts/train_intent.py              # train on them, choose a model, and save it in data/intent_model/

Needs scikit-learn (requirements-train.txt). Using the trained model does not.

The examples come from invented drivers in invented rooms; no data from real people is used. The kinds of driver in
drivers.UNSEEN_KINDS were not used to fit the model, choose it or correct its confidence. They were seen in two small
tries during development, before the final test.
"""
import argparse
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")
import numpy as np  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PROJECT_ROOT), str(PROJECT_ROOT / "scripts")]

from backend import drivers, faults, intent, physics3d, worlds as wd  # noqa: E402
from evaluate_assist import point_to_segment  # noqa: E402

EXAMPLES = PROJECT_ROOT / "build" / "intent_examples.npz"
MODEL_DIR = intent.MODEL_FILE.parent
CHAIRS = ("standard", "standard", "compact", "wide")
PASSES = 40                  # a fixed number of passes over the examples; scikit-learn's early stopping would mix drives
SAMPLE_STEPS = 10            # an example every 0.2 s


def room_with_choices(rng: np.random.Generator, people: bool = False, doors_m=(0.90, 1.20)) -> wd.World:
    """A room with two doors ahead, sometimes a third at the side. The driver wants one of them, or a spot in the room."""
    doors = [float(rng.uniform(-2.2, -0.9)), float(rng.uniform(0.9, 2.2))]
    widths = [float(rng.uniform(*doors_m)) for _ in range(3)]
    side, side_y = int(rng.choice([-1, 1])), float(rng.uniform(0.8, 2.8))
    has_side = rng.random() < 0.6
    start = (float(rng.uniform(-1.8, 1.8)), float(rng.uniform(-1.4, 0.4)))
    wish = str(rng.choice(["ahead", "ahead", "ahead", "side", "room"] if has_side else ["ahead", "ahead", "ahead", "room"]))
    if wish == "ahead":
        x = float(rng.choice(doors))
        route = [(x, 3.0), (x, 4.7), (float(np.clip(x + rng.uniform(-0.6, 0.6), *((-2.4, -0.6) if x < 0 else (0.6, 2.4)))),
                                      float(rng.uniform(5.7, 6.5)))]
    elif wish == "side":
        route = [(side * 2.0, side_y), (side * 3.7, side_y), (side * float(rng.uniform(4.6, 5.2)), side_y + float(rng.uniform(-0.4, 0.4)))]
    else:
        route = [(float(rng.uniform(-2.0, 2.0)), float(rng.uniform(1.8, 2.8)))]
    heading = math.degrees(math.atan2(route[0][0] - start[0], route[0][1] - start[1])) + float(rng.uniform(-45, 45))
    legs, boxes = list(zip([start, *route], route)), []
    entrances = [(x, 4.0) for x in doors] + [(side * 3.0, side_y)]
    for i in range(int(rng.integers(0, 6))):
        size = (float(rng.uniform(0.3, 1.0)), float(rng.uniform(0.3, 0.8)), float(rng.uniform(0.3, 1.9)))
        centre, reach = (float(rng.uniform(-2.6, 2.6)), float(rng.uniform(-2.0, 6.8))), math.hypot(size[0], size[1]) / 2
        if abs(centre[1] - 4.0) > reach + 0.1 and min(math.dist(centre, e) for e in entrances) > reach + 0.9 \
                and min(point_to_segment(centre, a, b) for a, b in legs) > reach + 0.55 and math.dist(centre, start) > reach + 0.8:
            boxes.append({"name": f"box {i}", "center": centre, "size": size})
    walkers = [{"name": "person 0", "path": [(-2.6, 2.0), (2.6, 2.4)], "speed_mps": float(rng.uniform(0.4, 1.0)),
                "gives_way": True}] if people else []
    beside = [{"name": "side door", "at": side_y + 2.5 - widths[2] / 2, "width": widths[2]}] if has_side else []
    return wd.World.model_validate({
        "id": "room_with_choices", "label": "", "description": wish, "bounds": [-10, -10, 10, 10], "speed_mps": 0.6,
        "start": {"x": start[0], "y": start[1], "heading_deg": heading}, "route": route, "boxes": boxes, "people": walkers,
        "walls": [
            {"name": "front", "start": [-6, 4], "end": [6, 4],
             "doors": [{"name": f"door {k}", "at": x + 6 - w / 2, "width": w} for k, (x, w) in enumerate(zip(doors, widths))]},
            {"name": "left", "start": [-3, -2.5], "end": [-3, 4], "doors": beside if side < 0 else []},
            {"name": "right", "start": [3, -2.5], "end": [3, 4], "doors": beside if side > 0 else []},
            {"name": "between", "start": [0, 4], "end": [0, 7.5]},
            {"name": "far left", "start": [-6, -2.5], "end": [-6, 7.5]}, {"name": "far right", "start": [6, -2.5], "end": [6, 7.5]},
            {"name": "rear", "start": [-6, -2.5], "end": [6, -2.5]}, {"name": "end", "start": [-6, 7.5], "end": [6, 7.5]}]})


def examples_from(job):
    """One drive. In a quarter of them the copilot helps, because it changes how the driver steers: half of those with the
    destination known, half without."""
    seed, index = job
    rng = np.random.default_rng([seed, index])
    kind = drivers.TRAINING_KINDS[index % len(drivers.TRAINING_KINDS)]
    turn = (index // len(drivers.TRAINING_KINDS)) % 8
    helped, guess = turn in (0, 4), "never" if turn == 4 else None
    world = room_with_choices(rng)
    scene = wd.Scene(world, str(rng.choice(CHAIRS)), seed * 10_000 + index)
    log = wd.SensorLog(world, scene.sim, index, faults.Fault())
    pilot = wd.Pilot("assisted" if helped else "driver", world, scene.sim, scene.state, log, index, 0.0, False, guess=guess)
    pilot.keep_readings = False
    s = scene.state
    pilot.driver = drivers.VariedDriver(kind, [(s["axle_x"], s["axle_y"]), *world.route], world.speed_mps, rng)
    watcher, scan, xs, ys = intent.Watcher(), None, [], []
    for step in range(round(35 / physics3d.CONTROL_DT)):
        if step % wd.CONTROL_SCAN_STEPS == 0:
            if scan is not None and not scan.problems:
                watcher.see(scan)                    # 0.1 s old, as in the copilot
            scan = pilot.latest["lidar"] if helped and "lidar" in pilot.latest else log.read(s["t"], ("lidar",))["lidar"]
        v, w, _ = pilot.command(s, scene.people)
        user = pilot.last_user
        watcher.hear(user, s["v"], s["omega"])
        if step % SAMPLE_STEPS == 0 and user[0] >= 0 and (features := watcher.features()) is not None:
            bearing, left = pilot.driver.where_to((s["axle_x"], s["axle_y"], s["heading_rad"]), intent.LOOK_M)
            xs.append(features)
            ys.append(intent.label_of(bearing, left))
        s = scene.step(v, w)
        if scene.sim.obstacle_contact() or pilot.near_goal(s) < 0.15 or s["t"] > pilot.still_since + 4.0:
            break
    return np.array(xs, np.float32).reshape(-1, intent.STICK_FEATURES + intent.SECTORS), np.array(ys, np.int8), index, kind


def collect(n: int, seed: int, workers: int) -> None:
    with ProcessPoolExecutor(workers) as pool:
        parts = list(pool.map(examples_from, [(seed, i) for i in range(n)], chunksize=4))
    EXAMPLES.parent.mkdir(exist_ok=True)
    np.savez_compressed(EXAMPLES, x=np.concatenate([p[0] for p in parts]), y=np.concatenate([p[1] for p in parts]),
                        drive=np.repeat([p[2] for p in parts], [len(p[1]) for p in parts]), seed=seed, drives=n)
    y = np.concatenate([p[1] for p in parts])
    print(f"{len(y)} examples from {n} drives:", {c: int((y == k).sum()) for k, c in enumerate(intent.CLASSES)})


def export(classifier, scaler, columns: int):
    """scikit-learn model as plain numbers."""
    if hasattr(classifier, "coefs_"):
        layers = [{"weights": w, "bias": b} for w, b in zip(classifier.coefs_, classifier.intercepts_)]
    else:
        layers = [{"weights": classifier.coef_.T, "bias": classifier.intercept_}]
    short = lambda v: np.round(v, 5).tolist()
    return {"classes": list(intent.CLASSES), "columns": columns, "mean": short(scaler.mean_), "scale": short(scaler.scale_),
            "layers": [{k: short(v) for k, v in layer.items()} for layer in layers], "temperature": 1.0, "sure_from": 0.0}


def log_loss(p: np.ndarray, y: np.ndarray) -> float:
    return float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-9, 1)).mean())


def scores(p: np.ndarray, y: np.ndarray, sure_from: float = 0.0):
    """Accuracy, how honest the confidence is, and what is left when the model may say "not sure"."""
    best, sure = p.argmax(axis=1), p.max(axis=1)
    right, answered = best == y, sure >= sure_from
    bins = np.minimum((sure * 10).astype(int), 9)
    gap = sum(abs(right[bins == b].mean() - sure[bins == b].mean()) * (bins == b).mean() for b in set(bins))
    turning = (y != 2) & (y != intent.STOP)
    opposite = ((best < 2) & (y > 2) | (best > 2) & (best != intent.STOP) & (y < 2)) & (y != intent.STOP)
    pct = lambda v: round(100 * float(v), 1)
    return {"examples": len(y), "accuracy_pct": pct(right.mean()), "accuracy_when_turning_pct": pct(right[turning].mean()),
            "opposite_side_pct": pct(opposite.mean()), "log_loss": round(log_loss(p, y), 3), "calibration_error_pct": pct(gap),
            "answered_pct": pct(answered.mean()), "accuracy_when_answered_pct": pct(right[answered].mean()) if answered.any() else None,
            "opposite_side_when_answered_pct": pct(opposite[answered].mean()) if answered.any() else None}


def train(right_when_sure: float) -> None:
    import warnings
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import LogisticRegression
    from sklearn.neural_network import MLPClassifier
    from sklearn.preprocessing import StandardScaler
    warnings.simplefilter("ignore", ConvergenceWarning)      # stopping after PASSES is intended
    saved = np.load(EXAMPLES)
    x, y, drive = saved["x"], saved["y"].astype(int), saved["drive"]
    # Whole drives go to one part, so that no drive is in both. The parts have the same mix of drivers.
    part = drive // len(drivers.TRAINING_KINDS) % 5
    fit, choose = part < 4, part == 4
    everything = x.shape[1]
    candidates, best = {}, None
    for name, columns, make in (
            ("logistic, joystick only", intent.STICK_FEATURES, lambda: LogisticRegression(max_iter=1000, C=0.3)),
            ("logistic, joystick and surroundings", everything, lambda: LogisticRegression(max_iter=1000, C=0.3)),
            ("network, joystick only", intent.STICK_FEATURES, lambda: MLPClassifier((32, 16), alpha=1e-2, max_iter=PASSES, random_state=0)),
            ("network, joystick and surroundings", everything, lambda: MLPClassifier((32, 16), alpha=1e-2, max_iter=PASSES, random_state=0))):
        scaler = StandardScaler().fit(x[fit][:, :columns])
        classifier = make().fit(scaler.transform(x[fit][:, :columns]), y[fit])
        model = export(classifier, scaler, columns)
        # Confidence is corrected with one number, on drives the model was not fitted on
        losses = {}
        for temperature in np.arange(0.7, 4.01, 0.05):
            model["temperature"] = round(float(temperature), 2)
            losses[model["temperature"]] = log_loss(intent.Model(model).chances(x[choose]), y[choose])
        model["temperature"] = min(losses, key=losses.get)
        p = intent.Model(model).chances(x[choose])
        # "Not sure" below the lowest confidence at which the answers given are right often enough
        levels = [round(float(v), 2) for v in np.arange(0.30, 0.96, 0.01)]
        good = [v for v in levels if (p.max(axis=1) >= v).any() and (p.argmax(axis=1) == y[choose])[p.max(axis=1) >= v].mean() >= right_when_sure]
        model["sure_from"] = good[0] if good else 0.95
        candidates[name] = {**scores(p, y[choose], model["sure_from"]), "temperature": model["temperature"], "sure_from": model["sure_from"]}
        print(f"{name:38s}", candidates[name], flush=True)
        if best is None or candidates[name]["log_loss"] < candidates[best[0]]["log_loss"]:
            best = (name, model)
    name, model = best
    model["about"] = {
        "kind": name, "purpose": "Guess which way the driver wants to go in the next 1.8 m, or 'not sure'",
        "training": {"source": "backend/drivers.py in random simulated rooms; no data from real people", "license": "MIT, made by this project",
                     "drives": int(saved["drives"]), "seed": int(saved["seed"]), "examples": int(fit.sum()), "driver_kinds": list(drivers.TRAINING_KINDS),
                     "split": "by whole drive: 4 of 5 to fit, 1 of 5 to choose and calibrate; a separate test uses other kinds of driver"},
        "chosen_by": "lowest log loss on drives not used for fitting", "right_when_sure_target": right_when_sure,
        "versions": {"numpy": np.__version__, "scikit-learn": __import__("sklearn").__version__}}
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    intent.MODEL_FILE.write_text(json.dumps(model) + "\n", encoding="utf-8", newline="\n")
    (MODEL_DIR / "training.json").write_text(json.dumps({"chosen": name, "candidates": candidates, **model["about"]}, indent=1) + "\n",
                                            encoding="utf-8", newline="\n")
    print("Chosen:", name)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--n", type=int, default=2400, help="drives to collect")
    ap.add_argument("--seed", type=int, default=3001)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 3))
    ap.add_argument("--right-when-sure", type=float, default=0.92, help="how often an answer must be right, on held-back drives")
    args = ap.parse_args()
    if args.collect:
        return collect(args.n, args.seed, args.workers)
    train(args.right_when_sure)


if __name__ == "__main__":
    main()
