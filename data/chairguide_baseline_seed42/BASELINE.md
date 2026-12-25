# ChairGuide simulation baseline

**Captured:** 2026-12-04  
**Source:** `scripts/monte_carlo.py` and `backend/simulation.py`  
**Configuration:** 1,000 randomized trials, master seed 42; three conditions share the same sampled trial parameters. Door widths: 0.81, 0.91, 1.00, 1.10, and 1.40 m. Speed: 0.60–1.20 m/s. Drift: −25° to +25°. Simulated LiDAR noise: 0.02 m standard deviation, 2% dropout, and 0.10 s latency.  
**Artifacts:** `runs.csv` contains per-condition trial data; `summary.json` contains aggregate counts and 95% Wilson intervals. The sensitivity sweep was skipped for this run.

> **Historical record.** These numbers describe the original controller, before the braking, sensor-failure, deceleration and odometry fixes. Rerunning the commands below on current code gives different WAYLO results; check out commit `668db49` to reproduce this file. Current results are in `data/monte_carlo/`.

## Results

- **Uncorrected synthetic driver:** 875 / 1,000 collisions; 87.5% (95% Wilson CI: 85.3–89.4%); 125 passes (12.5%).
- **Corrective synthetic driver:** 664 / 1,000 collisions; 66.4% (95% Wilson CI: 63.4–69.3%); 336 passes (33.6%).
- **Existing WAYLO shared-autonomy controller:** 29 / 1,000 collisions; 2.9% (95% Wilson CI: 2.03–4.13%); 971 passes (97.1%).

All 29 assisted-condition collisions occurred at door widths of 0.81 m (27) or 0.91 m (2). AEB was not triggered in those 29 failures. See `summary.json` for per-width results and `runs.csv` for individual cases.

## Interpretation and limits

- This is a software simulation benchmark, not a wheelchair-user study, clinical evaluation, or real-world safety result.
- The corrective-driver behavior is hand-designed and synthetic. These results do not show how a learned model will perform.
- Only doorway traversal is represented in this run; it does not evaluate ramps, crowds, general indoor navigation, or hardware timing.
- The reported 95% intervals quantify trial proportions under this simulation and sampling setup; they do not quantify sim-to-real uncertainty.
- The run's wall-clock compute time is not a measure of per-cycle controller latency. A separate latency benchmark is still needed.
- The positive outcomes motivate additional evaluation; they do not establish a safety guarantee.

## Host-side simulator cycle timing

Captured with `scripts/benchmark_loop_latency.py` on Python 3.12.16 and NumPy 2.3.5, using 3 warm-up runs followed by 30 measured runs of one seeded 0.81 m doorway scenario (11,880 measured simulation cycles). The timed region includes Python simulation perception, arbitration, AEB, kinematic update, and collision checking.

- Mean: 0.499 ms; p50: 0.480 ms; p95: 0.611 ms; p99: 0.800 ms; maximum: 6.904 ms.
- Cycles above the 20 ms reference budget (50 Hz): 0 / 11,880.
- The exact timing summary and cycle samples are in `latency.json` and `loop_samples.csv`.
- These are measurements on this Windows host of the Python simulator. They do not measure wheelchair hardware, sensor/actuator I/O, operating-system scheduling guarantees, or a deployed 50 Hz controller.

## Reproduction

Check out commit `668db49` first. Write to another folder, so that this record is not overwritten:

```bash
python scripts/monte_carlo.py --n 1000 --seed 42 --out build/baseline --skip-sweep
python scripts/benchmark_loop_latency.py --repeats 30 --warmup 3 --seed 42 --out build/baseline
```
