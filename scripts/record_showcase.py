"""
Record the two drives that the start page of the web app replays: the same simulated driver in the same world,
once alone and once with the copilot.

    python scripts/record_showcase.py        # about 20 seconds

This is one example, chosen because it shows what the copilot is for. It is not evidence of how often the copilot
helps: data/assist_benchmark/results.json and data/stress_test/results.json are.
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")             # one thread per worker process

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
OUT = PROJECT_ROOT / "data" / "showcase" / "apartment.json"

WORLD, CHAIR, SEED, DRIFT_DEG = "apartment", "standard", 42, 10.0
FRAME_KEYS = ("t", "x", "y", "z", "heading_rad", "pitch_deg", "v", "slip_mps", "caster_left_deg", "caster_right_deg",
              "people", "alpha", "status")


def rounded(value, digits):
    if isinstance(value, float):
        return round(value, digits)
    return [rounded(v, digits) for v in value] if isinstance(value, (list, tuple)) else value


def record(mode: str) -> dict:
    from backend import worlds
    from backend.main import playback_frames

    run = worlds.run_world(worlds.load_worlds()[WORLD], CHAIR, SEED, mode=mode, drift_deg=DRIFT_DEG)
    return {
        "mode": mode, "outcome": run["outcome"], "contact": run["contact"], "spec": run["spec"], "summary": run["summary"],
        "frames": [{k: rounded(f[k], 3) for k in FRAME_KEYS if k in f} for f in playback_frames(run["frames"])],
        # the simulated depth pictures are left out: the start page does not show them
        "readings": [{k: rounded(r[k], 2) for k in ("t", "lidar", "sides", "plan", "people") if k in r} for r in run["sensors"]["readings"]],
    }


def main() -> None:
    with ProcessPoolExecutor(2) as pool:
        alone, assisted = pool.map(record, ("driver", "assisted"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "world_id": WORLD, "chair": CHAIR, "seed": SEED, "drift_deg": DRIFT_DEG,
        "made_by": "scripts/record_showcase.py", "runs": {"driver": alone, "assisted": assisted},
    }, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"Alone: {alone['outcome']} {alone['contact'] or ''}\nWith the copilot: {assisted['outcome']}")
    print(f"Saved {OUT} ({OUT.stat().st_size / 1000:.0f} kB)")


if __name__ == "__main__":
    main()
