"""Measure host-side per-cycle latency for the current shared-control simulation."""

from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.simulation import run


def benchmark(repeats: int, warmup: int, seed: int, out_dir: Path) -> dict:
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    if warmup < 0:
        raise ValueError("warmup cannot be negative")

    scenario = {
        "assist_or_mode": "waylo",
        "drift_deg": 14.0,
        "speed_mps": 0.85,
        "door_width_m": 0.81,
        "tremor_deg": 2.0,
        "duration_s": 9.0,
        "seed": seed,
        "reaction_delay_s": 0.35,
        "visual_gain": 1.2,
        "joystick_noise_deg": 1.0,
        "fatigue_rate": 0.05,
        "lidar_noise_m": 0.02,
        "lidar_dropout_prob": 0.02,
        "sensor_latency_s": 0.10,
    }

    for _ in range(warmup):
        run(**scenario)

    samples: list[dict[str, float | int]] = []
    outcomes: list[dict] = []
    for repeat in range(repeats):
        result = run(**scenario, measure_latency=True)
        outcomes.append(result["summary"])
        samples.extend(
            {"repeat": repeat, "cycle": cycle, "latency_ms": float(latency)}
            for cycle, latency in enumerate(result["loop_latency_ms"])
        )

    values = np.asarray([row["latency_ms"] for row in samples], dtype=float)
    budget_ms = 1000.0 / 50.0
    summary = {
        "measurement": "host-side simulated control cycle",
        "warning": (
            "Not a hardware, end-to-end device, or real-time scheduling guarantee. "
            "Includes Python simulation perception, arbitration, AEB, kinematic update, "
            "and simulated collision checking."
        ),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": np.__version__,
        },
        "configuration": {
            **scenario,
            "measure_latency": True,
            "warmup_runs": warmup,
            "measured_runs": repeats,
            "cycle_budget_ms_at_50_hz": budget_ms,
        },
        "cycles_measured": int(values.size),
        "latency_ms": {
            "mean": float(np.mean(values)),
            "p50": float(np.percentile(values, 50)),
            "p95": float(np.percentile(values, 95)),
            "p99": float(np.percentile(values, 99)),
            "max": float(np.max(values)),
        },
        "cycles_over_50_hz_budget": int(np.count_nonzero(values > budget_ms)),
        "over_budget_rate": float(np.mean(values > budget_ms)),
        "simulation_outcomes": {
            "collisions": sum(bool(item["collision"]) for item in outcomes),
            "doorway_passes": sum(bool(item["passed_door"]) for item in outcomes),
            "runs": len(outcomes),
        },
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "loop_samples.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["repeat", "cycle", "latency_ms"])
        writer.writeheader()
        writer.writerows(samples)
    with (out_dir / "latency.json").open("w", encoding="utf-8") as file:
        json.dump(summary, file, indent=2)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=30, help="Measured scenario repetitions")
    parser.add_argument("--warmup", type=int, default=3, help="Unmeasured warm-up repetitions")
    parser.add_argument("--seed", type=int, default=42, help="Scenario random seed")
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_ROOT / "build" / "latency",      # the baseline folder is a historical record: do not overwrite it
        help="Output directory for latency.json and loop_samples.csv",
    )
    args = parser.parse_args()

    summary = benchmark(args.repeats, args.warmup, args.seed, args.out)
    print(json.dumps(summary, indent=2))
    print(f"\nSaved: {args.out / 'latency.json'}")
    print(f"Saved: {args.out / 'loop_samples.csv'}")


if __name__ == "__main__":
    main()
