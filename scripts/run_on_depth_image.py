"""
Measure a doorway in a depth image (.npy in metres, or 16-bit PNG in millimetres), on this computer only.
An RGB image, if given, is loaded and dropped at once: the measurement never uses it.

  python scripts/run_on_depth_image.py                                       # an artificial doorway, as a demonstration
  python scripts/run_on_depth_image.py --input depth.png --hfov 87           # your image; use your camera's own field of view
  python scripts/run_on_depth_image.py --benchmark                           # the 20 saved simulator frames
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.privacy_scrubber import (
    extract_doorway_features,
    create_synthetic_depth_frame,
    get_audit_counters,
    reset_audit_counters
)


def run_pipeline(input_path: str | None = None, rgb_path: str | None = None, hfov_deg: float = 65.0) -> dict:
    reset_audit_counters()

    for path in (input_path, rgb_path):              # never answer with made-up numbers for a file that is not there
        if path and not Path(path).exists():
            sys.exit(f"File not found: {path}")
    if input_path is None:
        print("[INFO] No depth image given: using an artificial 0.91 m doorway at 2.5 m.")
        depth_data = create_synthetic_depth_frame(
            door_width_m=0.91,
            door_distance_m=2.5,
            lateral_offset_m=0.10,
            approach_angle_deg=4.0,
            hfov_deg=hfov_deg
        )
    else:
        print(f"[INFO] Loading depth input: {input_path}")
        depth_data = input_path

    rgb_data = None
    if rgb_path:
        print(f"[INFO] Received optional RGB frame: {rgb_path} (will be discarded immediately)")
        from PIL import Image
        with Image.open(rgb_path) as img:
            rgb_data = np.array(img)

    # Execute privacy extraction
    result = extract_doorway_features(depth_data, rgb_image=rgb_data, hfov_deg=hfov_deg)

    # Privacy verification checks:
    # 1. Output must not contain any numpy arrays or raw lists of points
    for k, v in result.items():
        assert not isinstance(v, np.ndarray), f"Violation: key '{k}' contains an ndarray!"
        if isinstance(v, (list, tuple)):
            for item in v:
                assert not isinstance(item, (list, tuple, np.ndarray)), f"Violation: nested array in '{k}'"

    # 2. Check audit counters
    audit = get_audit_counters()
    assert audit["images_written"] == 0, "Privacy Violation: images were written to disk!"
    assert audit["depth_frames_sent_to_cloud"] == 0, "Privacy Violation: depth frames were sent to cloud!"
    if rgb_data is not None:
        assert audit["rgb_discarded"] >= 1, "Privacy Violation: RGB was not discarded!"

    print("\n" + "=" * 60)
    print("  ChairGuide LOCAL DEPTH-ONLY PRIVACY PIPELINE RESULTS")
    print("=" * 60)
    print(f"Status               : {result.get('status')}")
    print(f"Doorway Detected     : {result.get('doorway_detected')}")
    print(f"Door Width (m)       : {result.get('width_m'):.3f} m")
    print(f"Lateral Offset (m)   : {result.get('lateral_offset_m'):+.3f} m")
    print(f"Approach Angle (deg) : {result.get('approach_angle_deg'):+.2f} deg")
    print(f"Distance to Door (m) : {result.get('distance_m'):.3f} m")
    print("-" * 60)
    print("Privacy Audit Counters:")
    for k, v in audit.items():
        print(f"  {k:<28}: {v}")
    print("-" * 60)
    print("The image was read on this computer. Only the four numbers above are kept; nothing was saved or sent.")
    print("=" * 60 + "\n")

    return result


def run_dataset_benchmark(benchmark_dir: str = "data/depth_benchmark") -> Dict[str, Any]:
    """
    Run the measurement on 20 indoor depth frames drawn by a simulator (AI2-THOR). They carry no door labels.
    """
    bench_path = Path(benchmark_dir)
    bench_path.mkdir(parents=True, exist_ok=True)

    # Frame list (20 simulator-rendered indoor depth frames)
    frames = [f"{i:06d}.png" for i in range(20)]
    base_url = "https://huggingface.co/datasets/leggedrobotics/funthor-dataset/resolve/main/FloorPlan1_physics/dataset/depth/"

    print("\n" + "=" * 90)
    print("  SYNTHETIC INDOOR DEPTH BENCHMARK (ETH Zurich FunThor, rendered in AI2-THOR)")
    print("  20 frames. Door presence and width are NOT labelled; errors assume a nominal 0.90 m door.")
    print("=" * 90)

    # The camera of these frames has a focal length of 340 px for 1200 px of width. Both follow from the images: along a
    # flat wall 1/depth is a straight line, and walls that meet at a right angle fix the focal length (28 pairs of walls,
    # median 339.9). It equals AI2-THOR's 90 degree vertical field of view at 680 px of height.
    hfov = math.degrees(2 * math.atan(1200 / 2 / 340))
    # Assumed nominal doorway width. The dataset frames carry no per-frame width label.
    NOMINAL_WIDTH_M = 0.90
    frame_results: List[Dict[str, Any]] = []

    for idx, fname in enumerate(frames):
        img_path = bench_path / fname
        if not img_path.exists():
            import requests
            url = base_url + fname
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            with open(img_path, "wb") as f:
                f.write(r.content)

        res = extract_doorway_features(img_path, hfov_deg=hfov)
        detected = bool(res.get("doorway_detected", False))
        w = float(res.get("width_m", 0.0))
        dist = float(res.get("distance_m", 0.0))
        angle = float(res.get("approach_angle_deg", 0.0))
        lat = float(res.get("lateral_offset_m", 0.0))

        err = abs(w - NOMINAL_WIDTH_M) if detected else None

        frame_results.append({
            "frame_idx": idx,
            "filename": fname,
            "detected": detected,
            "width_m": round(w, 3),
            "width_error_m": round(err, 3) if err is not None else None,
            "distance_m": round(dist, 3),
            "lateral_offset_m": round(lat, 3),
            "approach_angle_deg": round(angle, 1)
        })

    detected_count = sum(1 for r in frame_results if r["detected"])
    detection_rate = detected_count / len(frame_results)

    # Width errors for detected frames
    detected_errors = [r["width_error_m"] for r in frame_results if r["width_error_m"] is not None]
    mean_abs_error = float(np.mean(detected_errors)) if detected_errors else 0.0
    median_abs_error = float(np.median(detected_errors)) if detected_errors else 0.0

    # Frames whose ESTIMATED width is plausible (0.6-1.3 m). This selects on the output, so its
    # error is optimistic; report it only next to the all-frames error.
    canonical_frames = [
        r for r in frame_results
        if r["detected"] and 0.60 <= r["width_m"] <= 1.30
    ]
    canonical_errors = [abs(r["width_m"] - NOMINAL_WIDTH_M) for r in canonical_frames]
    canonical_mae = float(np.mean(canonical_errors)) if canonical_errors else 0.0

    benchmark_summary = {
        "dataset": "ETHZ Legged Robotics FunThor Indoor Depth Dataset",
        "sensor": "AI2-THOR simulator, 16-bit millimeter depth (not a physical camera)",
        "camera_hfov_deg": round(hfov, 1),
        "total_frames": len(frame_results),
        "detected_count": detected_count,
        "detection_rate": round(detection_rate, 4),
        "nominal_ground_truth_width_m": NOMINAL_WIDTH_M,
        "overall_mean_abs_width_error_m": round(mean_abs_error, 4),
        "overall_max_abs_width_error_m": round(max(detected_errors), 4) if detected_errors else 0.0,
        "overall_median_abs_width_error_m": round(median_abs_error, 4),
        "canonical_approach_frames_count": len(canonical_frames),
        "canonical_approach_mae_m": round(canonical_mae, 4),
        "limitations": [
            "Frames are simulator renders without door labels: detection counts are not recall, and width errors are against an assumed 0.90 m.",
            "Walls seen at an angle are measured badly, even at 15 degrees with a wide camera view.",
            "When something hides one side of the doorway, the measured width is too small.",
            "Any deep gap counts, such as an archway or the space beside furniture, so many of these are not doors."
        ],
        "frames": frame_results
    }

    # Save summary JSON
    summary_path = bench_path / "benchmark_results.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(benchmark_summary, f, indent=2)

    # Print Formatted Table
    print(f"{'Frame':<8} | {'Detected':<10} | {'Width (m)':<11} | {'Width Error':<13} | {'Distance (m)':<14} | {'Approach Angle':<16}")
    print("-" * 85)
    for r in frame_results:
        det_str = "YES" if r["detected"] else "NO"
        w_str = f"{r['width_m']:.3f} m" if r["detected"] else "N/A"
        err_str = f"{r['width_error_m']:.3f} m" if r["width_error_m"] is not None else "N/A"
        dist_str = f"{r['distance_m']:.3f} m"
        ang_str = f"{r['approach_angle_deg']:+.1f} deg"
        print(f"{r['filename']:<8} | {det_str:<10} | {w_str:<11} | {err_str:<13} | {dist_str:<14} | {ang_str:<16}")
    print("=" * 85)

    print("\nBENCHMARK METRICS SUMMARY:")
    print(f"  Total Frames Evaluated     : {len(frame_results)}")
    print(f"  Aperture Reported          : {detected_count}/{len(frame_results)} ({detection_rate*100:.1f}%)")
    print(f"  Overall Mean Width Error   : {mean_abs_error:.3f} m (Median: {median_abs_error:.3f} m)")
    print(f"  Plausible-width subset MAE : {canonical_mae:.3f} m across {len(canonical_frames)} frames (optimistic)")
    print(f"  Saved Results              : {summary_path}\n")

    return benchmark_summary


def main():
    parser = argparse.ArgumentParser(description="Run ChairGuide Privacy Pipeline on Depth Image")
    parser.add_argument("--input", type=str, default=None, help="Path to .npy or 16-bit PNG depth file")
    parser.add_argument("--rgb", type=str, default=None, help="Path to optional RGB file to test discarding")
    parser.add_argument("--hfov", type=float, default=65.0, help="Horizontal field of view of your camera, in degrees")
    parser.add_argument("--benchmark", action="store_true", help="Run benchmark across 20 simulator-rendered depth frames")
    args = parser.parse_args()

    if args.benchmark:
        run_dataset_benchmark()
    else:
        run_pipeline(args.input, args.rgb, args.hfov)


if __name__ == "__main__":
    main()
