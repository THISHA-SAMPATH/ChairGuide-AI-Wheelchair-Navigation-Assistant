# ChairGuide — AI Wheelchair Assistant
> **You steer. It helps you navigate.**  
> *Research prototype for safety-bounded shared control of powered wheelchairs.*  
> Formerly developed as **WAYLO** for the NVIDIA x Nebius Global AI Hackathon.
> Powered by **NVIDIA Nemotron** on **Nebius Token Factory** & **Tavily Search API**

**Current roadmap:** [ChairGuide implementation plan](IMPLEMENTATION_PLAN.md)  
**First baseline:** [Seed-42 simulation report and artifacts](data/chairguide_baseline_seed42/BASELINE.md)
**Deployment:** [Vercel setup guide](VERCEL_DEPLOY.md)

[![Track: Physical AI](https://img.shields.io/badge/Track-Physical_AI-76B900?logo=nvidia&logoColor=white)](https://devpost.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Nebius AI Cloud](https://img.shields.io/badge/Nebius_AI-Token_Factory-00D4FF?logo=cloud&logoColor=white)](https://tokenfactory.nebius.com)
[![NVIDIA Nemotron](https://img.shields.io/badge/NVIDIA-Nemotron-76B900?logo=nvidia&logoColor=white)](https://tokenfactory.nebius.com)
[![FastAPI](https://img.shields.io/badge/FastAPI-Single_Port_8000-009688?logo=fastapi&logoColor=white)](http://localhost:8000/docs)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![Three.js](https://img.shields.io/badge/Three.js-Digital_Twin-black?logo=threedotjs&logoColor=white)](https://threejs.org)
[![Pytest](https://img.shields.io/badge/Pytest-297_Passed-0A9EDC?logo=pytest&logoColor=white)](tests/)
[![Vitest](https://img.shields.io/badge/Vitest-21_Passed-FCC72B?logo=vitest&logoColor=white)](web/)
[![Tavily Search](https://img.shields.io/badge/Tavily-Accessibility_Standards-4F46E5)](https://tavily.com)

---

> [!NOTE]
> **SIMULATION RESEARCH DISCLAIMER**: All performance benchmarks, collision statistics, pass rates, and kinematics reported in this repository are evaluated in simulated physical environments (closed-loop differential-drive kinematics with Euler integration, and simulated 2D LiDAR ray-casting in parameterized doorway scenarios). These results represent robotic software simulation benchmarks, not physical clinical road trials with human patients.

---

## 📸 Web Application & 3D Digital Twin

The existing WAYLO prototype provides a modern, accessible web interface served directly by FastAPI on a single port (`http://localhost:8000`). To start it, double-click `start.bat` or run `./start.sh`. ChairGuide is evolving this prototype toward the research plan linked above.

| Copilot Web Application | Interactive 3D Digital Twin |
| :---: | :---: |
| ![Start page with the doorway illustration](docs/hero_demo.png) | ![Doorway demo with the paths of the driver and the copilot](docs/live_3d_demo.png) |
| **3D Worlds** | **Drive It Yourself** |
| ![A chair crossing a small apartment in 3D, with its route and LiDAR points](docs/worlds.png) | ![Live driving with on-screen buttons and the copilot's share of the steering](docs/drive.png) |

**Check Your Home:** draw your rooms and see where a wheelchair fits.

![Floor plan with doors and places marked as reachable or not](docs/home_check.png)

<p align="center">
  <b>Comprehensive N=1000 Scientific Evidence & Limitations Dossier:</b><br/>
  <img src="docs/evidence_page.png" alt="WAYLO Empirical Evidence and Limitations Dossier" width="95%" />
</p>

---

## 📋 Executive Summary & Architecture Overview

| Parameter | Details |
| :--- | :--- |
| **Hackathon Track** | **Physical AI** (Robotic Kinematics, Shared Autonomy, Spatial Perception) |
| **Frontier Models** | NVIDIA **Nemotron-3-Ultra** (`nvidia/nemotron-3-ultra`) on Nebius Token Factory |
| **Local Real-Time Loop** | 50 Hz deterministic perception, alpha blending, unicycle kinematics (no cloud calls) |
| **Cloud Reasoning (Async)** | Natural language voice command compilation & caregiver incident narration on Nebius |
| **Accessibility Search** | **Tavily Search API** with regional jurisdiction standards (US/ADA, UK, EU, AU, CA) |
| **Kinematic Model** | Differential-drive unicycle ($L=0.60\,\text{m}, r=0.16\,\text{m}$), Euler integration at 50 Hz |
| **Privacy Pipeline** | Depth-only aperture extractor, tested on simulator-rendered depth (RGB dropped immediately; 0 images written; 0 frames sent to cloud) |
| **Mobility Ledger** | Event tracking (`near_miss`, `scrape`, `collision`), independence metrics, and modeled repair costs |
| **Software Stack** | Python (FastAPI, NumPy, Pillow, Pytest), React 19, Vite, Three.js (@react-three/fiber), TypeScript, Tailwind CSS |
| **Single-Port Serving** | `python run.py` serves both REST APIs and the React SPA on `http://localhost:8000` |
| **License** | [MIT License](LICENSE) |

---

## 🏛️ 1. Local Control Loop vs. Nebius Cloud Architecture

To keep control deterministic and responsive, WAYLO keeps the simulated 50 Hz steering loop separate from cloud inference. The latency figures below are approximate and were not measured on wheelchair hardware.

```text
====================================================================================================
                        LOCAL REAL-TIME CONTROL LOOP (Runs at 50 Hz on Chair Compute)
====================================================================================================

      +------------------------+
      |  HUMAN DRIVER JOYSTICK |
      |  - manual steering     |
      |  - speed input         |
      +-----------+------------+
                  |
                  | phi_user, v_user
                  v
      +------------------------+       LiDAR / Depth        +-------------------------------+
      |    SHARED AUTONOMY     | <------------------------- | LOCAL GEOMETRIC PERCEPTION    |
      |    ARBITRATION LAYER   |                            | - 2D LiDAR Scan (backend)     |
      | alpha = clip(risk, 0,1)|                            | - Depth Aperture (privacy)    |
      | phi = (1-a)u + a cop   |                            | - Autonomous Emergency Brake  |
      +-----------+------------+                            +-------------------------------+
                  |
                  v
      +------------------------+
      | DIFFERENTIAL UNICYCLE  |
      | KINEMATIC ACTUATION    |
      | - left/right wheel rad |
      +------------------------+

====================================================================================================
               NEBIUS TOKEN FACTORY (NVIDIA NEMOTRON) - Asynchronous Non-Control Tasks
====================================================================================================

  [User Spoken Audio] ----> compile_voice_command(text) ----> NVIDIA Nemotron on Nebius Token Factory
                                                                 |
                                                                 v
                                                 Bounded JSON (Speed Cap: 0.2-1.0 m/s,
                                                 Clearance Margin: 0.05-0.50m, Mode)
                                                                 |
                                                                 v
                                            [Deterministic Safety Layer: Final Authority]

  [Sanitized Telemetry] --> narrate_incident(event) --------> NVIDIA Nemotron on Nebius Token Factory
  (No images/points)                                             |
                                                                 v
                                                 1-2 Sentence Plain-English Caregiver Summary
                                                 (Logged to API Audit List with Model & Latency)
```

### Exact Breakdown: What Runs Locally vs. On Nebius

| Component | Execution Location | Latency | Cloud Dependency | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Perception & Gap Detection** | **Local (Wheelchair CPU)** | ~2 ms | **None (Never calls cloud)** | Real-time LiDAR raycasting and doorway detection |
| **Depth-Only Privacy Filter**| **Local (Wheelchair CPU)** | ~5 ms | **None (Never calls cloud)** | Extracts 4 scalar doorway features; drops RGB immediately |
| **Arbitration Blending ($\alpha$)** | **Local (Wheelchair CPU)** | <1 ms | **None (Never calls cloud)** | Proportional blending between human and copilot |
| **Emergency Braking (AEB)** | **Local (Wheelchair CPU)** | <1 ms | **None (Never calls cloud)** | Stopping distance safety override |
| **Voice Command Compiler** | **Nebius Token Factory** | ~400-800 ms | NVIDIA Nemotron | Compiles natural language into bounded control parameters |
| **Incident Narrator** | **Nebius Token Factory** | ~500-900 ms | NVIDIA Nemotron | Generates plain-English caregiver incident summaries |
| **Regional Standards Search** | **Tavily Search API** | ~600 ms | Tavily Search | Dynamically fetches regional accessibility building codes |

---

## 🔒 2. Depth-Only Local Privacy Pipeline

Rather than relying on vague "zero leakage" claims, WAYLO defines and tests specific code-level privacy properties in `backend/privacy_scrubber.py`:

1. **Immediate In-Memory RGB Discard**: If an optional RGB frame is passed to the pipeline, the reference is deleted immediately from memory (`del rgb_image`) upon entry. RGB data is never stored, logged, or serialized.
2. **Local Geometric Dimensionality Reduction**: Metric depth frames ($H \times W$ float meters from `.npy` arrays or 16-bit PNG depth images) are processed locally by geometric scanline aperture detection.
3. **Strict Scalar Output**: Only 4 scalar doorway features leave the module:
   - Doorway width ($m$)
   - Lateral offset ($m$)
   - Approach angle ($^\circ$)
   - Distance to door plane ($m$)
   *No image arrays, raw point clouds, or pixel grids ever leave this module.*
4. **Verified Audit Invariants**:
   - `images_written == 0` (strictly 0 files written to disk)
   - `depth_frames_sent_to_cloud == 0` (strictly 0 depth frames transmitted over network)
   - `rgb_discarded` increments whenever an RGB buffer is provided

Test verification is available via `tests/test_privacy_pipeline.py` and the CLI demonstration script:
```bash
python scripts/run_on_depth_image.py
```

---

## 📊 3. Honest Human Baseline & Reproducible Monte Carlo Evaluation

### The Three Experimental Conditions
Prior naive simulations assumed drivers hold an uncorrected constant steering error. In real life, wheelchair operators actively attempt to correct their path, but are constrained by sensory latency and neuromotor impairments. WAYLO evaluates three distinct conditions:

1. **Uncorrected**: Open-loop driver maintaining a constant drift bias plus hand tremor.
2. **Corrective**: Closed-loop human driver model incorporating:
   - Visual-motor reaction delay ($\tau \in [0.2, 0.6]\,\text{s}$)
   - Visual-feedback gain aiming at doorway center
   - Physiological/pathological hand tremor ($4.5\,\text{Hz}$)
   - Sensor / joystick noise
   - Neuromuscular fatigue term that increases heading drift error over time
3. **WAYLO**: The same corrective human driver supported by WAYLO's local shared-autonomy copilot, subject to realistic sensor noise (Gaussian range noise $\sigma = 0.02\,\text{m}$, 2.0% random ray dropouts, and 0.10s sensor latency).

### Reproducible Monte Carlo Benchmark Table ($N=1000$, Seed=42)
Below are the empirical simulation results across 1000 randomized trials (`--n 1000`, `--seed 42`) across 5 doorway widths $\{0.81\,\text{m}, 0.91\,\text{m}, 1.0\,\text{m}, 1.1\,\text{m}, 1.4\,\text{m}\}$, speeds up to $1.20\,\text{m/s}$, and drift up to $\pm 25.0^\circ$, reporting 95% Wilson confidence intervals.  
*Note: In accordance with rigorous evaluation standards, minimum clearance is reported strictly for passed runs only, excluding negative collision clearances.*

| Door Width ($m$) | Condition | Collision Rate (95% Wilson CI) | Pass Rate (95% Wilson CI) | Min Clearance (Passed Runs Only) |
| :--- | :--- | :--- | :--- | :--- |
| **0.81 m** (narrow) | Uncorrected | 95.3% [91.5%, 97.4%] | 4.7% [2.6%, 8.5%] | +0.037 m (N=10) |
|  | Corrective | 86.7% [81.5%, 90.7%] | 13.3% [9.3%, 18.5%] | +0.044 m (N=28) |
|  | **WAYLO** | 0.0% [0.0%, 1.8%] | 99.1% [96.6%, 99.7%] | +0.035 m (N=209) |
| **0.91 m** (36") | Uncorrected | 93.2% [88.9%, 95.9%] | 6.8% [4.1%, 11.1%] | +0.060 m (N=14) |
|  | Corrective | 78.2% [72.0%, 83.2%] | 21.8% [16.8%, 28.0%] | +0.059 m (N=45) |
|  | **WAYLO** | 0.0% [0.0%, 1.8%] | 100.0% [98.2%, 100.0%] | +0.053 m (N=206) |
| **1.00 m** | Uncorrected | 84.7% [79.1%, 89.0%] | 15.3% [11.0%, 20.9%] | +0.097 m (N=31) |
|  | Corrective | 68.5% [61.8%, 74.5%] | 31.5% [25.5%, 38.2%] | +0.102 m (N=64) |
|  | **WAYLO** | 0.0% [0.0%, 1.9%] | 100.0% [98.1%, 100.0%] | +0.083 m (N=203) |
| **1.10 m** | Uncorrected | 87.2% [81.8%, 91.2%] | 12.8% [8.8%, 18.1%] | +0.097 m (N=25) |
|  | Corrective | 63.3% [56.3%, 69.7%] | 36.7% [30.3%, 43.7%] | +0.109 m (N=72) |
|  | **WAYLO** | 0.0% [0.0%, 1.9%] | 100.0% [98.1%, 100.0%] | +0.127 m (N=196) |
| **1.40 m** | Uncorrected | 75.5% [68.8%, 81.2%] | 24.5% [18.8%, 31.1%] | +0.163 m (N=45) |
|  | Corrective | 31.0% [24.7%, 38.0%] | 69.0% [62.0%, 75.3%] | +0.185 m (N=127) |
|  | **WAYLO** | 0.0% [0.0%, 2.1%] | 100.0% [98.0%, 100.0%] | +0.278 m (N=184) |
| **OVERALL (N=1000)** | Uncorrected | 87.5% [85.3%, 89.4%] | 12.5% [10.6%, 14.7%] | +0.112 m (N=125) |
|  | Corrective | 66.4% [63.4%, 69.3%] | 33.6% [30.7%, 36.6%] | +0.124 m (N=336) |
|  | **WAYLO** | 0.0% [0.0%, 0.4%] | 99.8% [99.3%, 100.0%] | +0.111 m (N=998) |

### Driver-Model Sensitivity Sweep (`data/monte_carlo/sensitivity.csv`)
Each setting is 50 trials, so single-setting rates carry wide confidence intervals (see the CSV).

| Parameter Swept | Values | Corrective collision rate (range) | WAYLO collision rate (range) |
| :--- | :--- | :--- | :--- |
| Reaction delay (s) | 0.15 to 0.65 | 60% to 78% | 0% to 4% |
| Visual aiming gain | 0.6 to 1.8 | 36% to 94% | 0% to 0% |
| Hand tremor (deg) | 0.5 to 4.5 | 50% to 72% | 0% to 0% |
| Fatigue rate | 0.01 to 0.1 | 56% to 82% | 0% to 0% |

### Failure Cases and Limits
- **WAYLO failures:** 2 of 1000 trials: 0 collisions and 2 runs that stopped without finishing in time.
- **Narrow setup:** every trial starts centred on the door and facing it. Starting off-centre is harder and still causes some collisions. This table does not cover moving obstacles, ramps, crowds or tight turns.
- **Synthetic driver:** the driver model is hand-designed. It is not data from wheelchair users.
- **Braking model:** the chair decelerates at up to 2 m/s², brakes for anything in its swept width, and stops if more than half the LiDAR rays are lost. These are simulator assumptions, not measured hardware behaviour.
- The original controller's results (29 collisions) are kept in `data/chairguide_baseline_seed42/` for comparison.

### 3D Physics Check (`data/physics_validation/results.json`)
`backend/physics3d.py` models the chair in MuJoCo with mass, motor torque limits, swivelling casters and tyre slip, in three representative sizes. Speed, turning and braking are compared with textbook hand calculations (60 checks, worst difference 1.4%, limit 3%). It has not been compared with a real wheelchair, and the doorway benchmark above still uses the simpler 2D model.

```bash
pip install -r requirements-sim.txt
python scripts/validate_physics.py
```

### 3D Worlds (`data/worlds/*.json`)
Five invented layouts: an apartment, an office corridor with walking people, a 1:12 ramped entrance, a cafe table and a lift. Open **3D Simulator** in the web app to drive them with any of the three chair sizes. The same world, chair and seed repeat exactly.

You can choose who drives: the simulated driver with the new copilot, with the earlier controller, or alone, or a fixed route with no driver. The fixed route ignores the sensors and can hit people; it only tests the worlds. To add a world, copy a JSON file and give it a new `id` that matches its file name.

### Virtual Sensors (`data/sensor_benchmark/results.json`)
`backend/sensors.py` gives the 3D chair a LiDAR and a depth camera with noise, lost readings and a forward-only view. Tested in 600 random cluttered rooms (seed 2026) with known door widths of 70 to 140 cm:

| Sensor | Doors found | Typical width error | 95% of errors under | Worst error |
| :--- | :--- | :--- | :--- | :--- |
| LiDAR | 92% | 0.6 cm | 2.9 cm | 6.2 cm |
| Depth camera | 90% | 0.7 cm | 3.4 cm | 6.8 cm |

- **Faults:** the sensors' self-check reported a dead, dirty or frozen LiDAR and a dead camera every time, and a very noisy camera 96% of the time.
- **Blind spots:** nothing behind the chair, no glass, and no steps lower than about 5 cm.
- **Limits:** these are simulated sensors in simulated rooms. The copilot below uses them to steer.

Rerun with `python scripts/validate_sensors.py`.

### Assisted Driving in 3D (`data/assist_benchmark/results.json`)
`backend/assist.py` and `backend/navigation.py` let the 3D chair use its sensors. Everything runs locally:

1. **Map and position:** the chair builds a map from its LiDAR and depth camera, and corrects its position by matching each scan to that map.
2. **Route:** it plans a way to the chosen destination and lines up before narrow doors.
3. **Shared control:** the copilot takes more of the steering only when the driver needs it. It never drives faster than the driver asks.
4. **Safety check:** 50 times a second, a fixed set of rules checks whether the chair could still stop in time, and slows or stops it if not.
5. **Manual override:** the driver can take over at once. If the safety check disagrees, the chair only creeps at 0.15 m/s.

The same simulated driver, whose hand pulls to one side, drove 134 random and built-in scenarios (seed 2027, not used during development) in three ways:

| | Arrived | Stopped before the end | Hit something | A person walked into the still chair |
| :--- | :--- | :--- | :--- | :--- |
| Driver alone | 52% | 0% | 48% | 0% |
| Earlier hand-tuned controller | 43% | 31% | 23% | 3% |
| New copilot | 82% | 4% | 4% | 10% |

Share of runs where the chair hit something, by type of scenario:

| Scenario | Runs | Driver alone | Earlier controller | New copilot |
| :--- | :--- | :--- | :--- | :--- |
| Doorways | 54 | 37% | 4% | 0% |
| Built-in worlds | 26 | 42% | 8% | 0% |
| People who stop for the chair | 27 | 44% | 26% | 0% |
| People who never stop | 27 | 78% | 74% | 19% |
| Glass panel in the way | 26 | 100% | 88% | 92% |

- **Hits:** any contact while the chair was moving or turning counts. All 5 of the copilot's hits in the first table were people who never stop walking. Four of them were beside or behind the front of the chair at that moment. The 95% range for its hit rate is 2% to 8%.
- **Glass:** the sensors cannot see it, so the copilot does not help there. Those 26 runs are left out of the first table.
- **Tight doors:** an 80 cm door leaves a 65 cm chair 7.5 cm on each side. The chair sometimes refuses it and asks the driver to back up, most often at the slow voice setting.
- **Timing:** a control step takes 0.5 ms typically, but 1% of steps took longer than the 20 ms available on the development PC. A real chair could not wait for them, so this is not real-time ready.
- **Limits:** the rooms, people and driver are invented. This is not a formal safety guarantee and says nothing about real wheelchair users.

Rerun with `python scripts/evaluate_assist.py` (several minutes).

### Stress Test with Faults (`data/stress_test/results.json`)
`scripts/stress_test.py` sends the chair through random rooms and homes with random chair sizes, floor grip, driver drift and walking people. In every other drive something breaks at a random moment (`backend/faults.py`).

Result of 360 drives (seed 2028, not used during development):

| | Arrived | Stopped before the end | Hit something | A person walked into the still chair |
| :--- | :--- | :--- | :--- | :--- |
| No fault (180) | 71% | 14% | 7% | 8% |
| With a fault (180) | 42% | 42% | 9% | 7% |

- **Walls and furniture:** none touched in the 180 drives without a fault, and 3 in the 180 with one. A dead motor swung the chair into a door frame twice, and once a stuck joystick pushed it into glass, which the sensors cannot see.
- **People:** the other 25 hits were people. In 23 of them the person was beside or behind the front of the chair at that moment. A real chair would need sensors on its sides and back.
- **False alarms:** the chair reported no fault in any drive without one. It did not tip over.

| Fault | Noticed before any contact | Typical delay |
| :--- | :--- | :--- |
| LiDAR dead, dirty, frozen, silent, late or flickering | 88 of 88 | 0.2 to 0.4 s |
| Wheel sensors stuck | 13 of 14 | 0.3 s |
| Wheel sensors reading 15% wrong | 9 of 14 | 2.4 s |
| One motor dead | 9 of 15 | 1.2 s |
| Depth camera dead or noisy | the chair drives on, more slowly | |
| Joystick stuck | 0 of 14: it looks like a normal command, so only the safety check helps | |

- **What it changed:** the test found that the chair ignored silent sensors and dead motors, and scraped door frames it had driven past. Both are fixed. When the chair does not move as told, it now brakes until the driver lets go of the joystick for a second.
- **Still weak:** in 13 of the 36 homes without a fault, the chair stopped before the destination or ran out of time (90 s).
- **Limits:** half of the faults pass after 0.5 to 3 s. How often real parts fail, and how, is not modelled. Passing this test does not show that a real chair is safe.

Rerun with `python scripts/stress_test.py` (about half an hour), or add `--n 48 --out ""` for a quick try. In the app, choose a fault under **3D Simulator → Worlds**.

### Automatic Tests (`.github/workflows`)
GitHub runs the backend tests, web tests, build, installer, accessibility check and a 48-drive stress test on every push to `main` and every pull request. A larger stress test with new random numbers runs every Monday and can be started by hand. The stress test fails only on a clear step backwards; its limits are not safety targets.

### Drive It Yourself (`backend/live.py`)
Open **3D Simulator → Drive it yourself** to drive the 3D chair live with a keyboard, a gamepad or on-screen buttons, with or without the copilot. Click the floor to choose a new destination.

- **Letting go stops the chair:** the page reports the joystick 20 times a second. If the reports stop for 0.4 s, for example because the page froze, the chair stops. The copilot never moves the chair on its own.
- **Voice changes settings only:** a spoken or typed request can set the speed limit, the room to keep from obstacles and extra care at narrow doors. The limits are enforced on this computer. Voice cannot change the safety check, and a request that is not understood changes nothing.
- **Stop:** the Stop button, the X key, gamepad B or saying "stop" holds the chair until you press Resume. Voice is not an emergency stop.
- **Privacy:** driving input is not stored or sent anywhere else. Your browser may send speech to its maker to turn it into text, and requests go to Nebius if you set a key.
- **Limits:** top speed is 0.6 m/s, the speed the copilot was benchmarked at. People in live sessions step aside for the chair. Live driving needs the local server and does not work on Vercel.

### Home Accessibility Checker (`backend/home.py`)
Open **3D Simulator → Check your home**, draw your rooms with their real measurements, and choose a wheelchair size. The report shows:
- which places the chair can reach, with the route, and whether it can turn round there
- which doors are too narrow, tight or have too high a step, next to the door width in the chosen region's guidance
- a short list of changes (widen a door, remove a step, move or take out furniture), each tested by checking the plan again

*Easy* means driving forwards all the way with 5 cm to spare on every side. *Tight* means the chair fits, perhaps only by reversing. You can save the plan to a file, print the report, or drive the plan in 3D.

**Method:** the chair's rectangular outline is tested against every wall and piece of furniture on a 5 cm grid with 16 headings, driving straight or turning on the spot. No AI model or cloud service is involved.

**Validation** (`data/home_check/results.json`, 60 random homes, seed 2026): the routes were replayed in the MuJoCo model of the same homes.

| Check | Result |
|---|---|
| Chair positions replayed / touching something | 25,506 / 0 |
| Suggested changes that did not deliver what the report said | 0 |
| Places of 240 called blocked that a grid twice as fine could reach | 1 |
| Blocked places opened by the suggested changes | 144 of 173 |

These are random, deliberately cluttered homes, so the share of blocked places says nothing about real homes. The replay checks geometry, not whether a person could drive the route.

**Limits:** this is geometry on typed measurements, not a professional assessment. It covers one level and leaves out door swings, knee room under tables, transfers and load-bearing walls. The list has no change that could be left out, but it is not proven to be the cheapest. Guidance values are mostly for public buildings. Ask an occupational therapist, and a builder before changing a wall.

Rerun with `python scripts/validate_home_check.py`.

### Synthetic Depth Benchmark (ETH Zurich FunThor, rendered in AI2-THOR)
The depth pipeline was run on **20 simulator-rendered indoor frames**. They have no door labels, so this is a feasibility check, not a measure of recall.
- **Aperture reported:** 19 of 20 frames.
- **Width error, all frames:** mean 0.555 m, worst 1.052 m, against an assumed 0.90 m door.
- **Width error, 7 frames with a plausible estimate (0.6 to 1.3 m):** 0.177 m. This subset is picked by the output itself, so it is optimistic.
- **Conclusion:** this older detector is not accurate enough for control. The 3D simulator uses the virtual sensors above instead.

### Zero Network Calls Invariant (`test_control_loop_makes_zero_network_calls`)
Automated testing in `tests/test_simulation.py` mocks all network sockets (`socket.socket`, `socket.create_connection`, `urllib.request.urlopen`) to raise assertions if invoked. The test runs 100+ cycles of perception ray-casting, doorway detection, alpha computation, and closed-loop actuation, checking that **no network calls** are made by the simulated control loop.

### Reproducing the Simulation
Run the automated Monte Carlo CLI script:
```bash
python scripts/monte_carlo.py --n 1000 --seed 42 --out data/monte_carlo
```
Outputs:
- `data/monte_carlo/runs.csv` (1000 detailed per-trial telemetry rows)
- `data/monte_carlo/summary.json` (aggregate statistics, Wilson CIs, failure cases)
- `data/monte_carlo/sensitivity.csv` (physiological parameter sweep)

---

### Accessibility of the App (`web/check_accessibility.js`)
Every screen was checked in Chrome with axe-core against the WCAG 2.2 A and AA rules, at desktop and phone size, and for sideways scrolling at 320 pixels. The first run found 19 problems, such as low contrast and unlabelled sliders. They are fixed, and GitHub repeats the check on every push to `main` and every pull request.

- Everything can be done with a keyboard, except turning the 3D camera. People who cannot hold a button can switch to pressing once to go and again to stop.
- **Limits:** automatic checks find only part of all problems. Nobody with a disability has tested the app yet, and it has not been tried with a screen reader.

---

## 📈 4. Mobility & Cost Ledger (Simulated Runs)

Implemented in `backend/ledger.py` and exposed via `/api/v1/ledger/*`:

### Tracked Events
- `assist_engaged`: Copilot smoothly assumes guidance authority ($\alpha \ge 0.10$).
- `near_miss`: Proximity falls below safety buffer (clearance $< 0.15\,\text{m}$) without contact.
- `scrape`: Physical brush with door boundary (clearance $< 0.04\,\text{m}$).
- `collision`: Impact with door jamb or wall boundary.
- `human_rescue`: Driver takes back manual joystick authority.

### Cumulative Metrics
- **Independence Ratio**: Proportion of navigation time driven without copilot takeover.
- **Assisted Time**: Cumulative duration (seconds) under shared guidance.
- **Corrections Saved**: Simulated runs WAYLO completed where the driver correcting alone collided.
- **Estimated Repair Cost Avoided**: Modeled facility maintenance and hardware servicing costs avoided, based on configurable operational assumptions:
  > *Disclaimer: Labeled as Model Assumptions. Repair cost estimates ($150 scrape, $850 collision repair) are configurable assumptions without a cited source.*

---

## 🔄 5. What We Significantly Updated After Aug 26

Based on the Git commit history and technical evolution:

* **Decoupled Nemotron from the Real-Time Control Loop** (`feat(nebius)`): Removed LLM inference from sub-50ms steering commands. Shifted NVIDIA Nemotron to asynchronous voice command compilation, caregiver incident narration, and full API audit logging.
* **Modern Single-Port React 19 + Three.js Web App** (`feat(web)`): Replaced legacy Streamlit/MATLAB prototypes with a clean, light-mode, responsive web application (`/web`) featuring an interactive 3D digital twin room, real-time trajectory scrubbers, dynamic Monte Carlo stat cards, a caregiver summary, and an N=1000 simulation evidence page. Unified on a single port via `python run.py` (FastAPI `StaticFiles`).
* **Honest Corrective Human Baseline** (`feat(sim)`): Introduced a closed-loop human driver model featuring visual reaction delays (0.2–0.6s), visual-feedback gain, hand tremors, joystick noise, and cumulative neuromuscular fatigue.
* **Reproducible Monte Carlo Suite with Wilson CIs** (`feat(eval)`): Built `scripts/monte_carlo.py` to evaluate 3 conditions across 5 doorway widths with rigorous 95% Wilson score confidence intervals and limitation logging.
* **Depth-Only Privacy Filter** (`feat(privacy)`): Replaced mock token generators with a depth array and 16-bit PNG parser that immediately drops RGB in-memory and outputs only 4 scalar doorway features with verified audit counters (0 disk writes, 0 cloud frames).
* **Regional Standards Integration via Tavily** (`feat(standards)`): Added a regional parameter to Tavily search (US, UK, EU, AU, CA, GLOBAL) with automated regex width parsing and verified cached catalog fallbacks.
* **Mobility Safety & Independence Ledger** (`feat(ledger)`): Created an in-memory event logger and metric engine calculating user independence ratios, assisted duration, corrections saved, and modeled repair savings with labeled assumptions.
* **Codebase Pruning & Legacy Archive** (`chore(cleanup)`): Removed obsolete robot-arm code and archived legacy Streamlit and MATLAB prototypes into `/legacy`, focusing the repository squarely on shared-autonomy mobility copilot navigation.

---

## ⚡ 6. Quick Start Guide

### Step 1: Get It and Start It
You need Python 3.12 or newer, and Node.js 22 or newer to build the web app.
```bash
git clone https://github.com/THISHA-SAMPATH/ChairGuide-AI-Wheelchair-Navigation-Assistant.git
cd ChairGuide-AI-Wheelchair-Navigation-Assistant
```
Then double-click `start.bat` on Windows, or run `./start.sh` on macOS and Linux. The first start installs everything into the project folder, builds the web app and opens it in your browser. This takes a few minutes; later starts take seconds.

The [user guide](docs/USER_GUIDE.md) explains every screen, the controls, privacy and common problems.

### Step 2: Add API Keys (Optional)
Copy [.env.example](.env.example) to `.env`:
```bash
cp .env.example .env
```
Configure your credentials in `.env`:
```ini
NEBIUS_API_KEY=your_nebius_api_key_here
NEBIUS_BASE_URL=https://api.tokenfactory.nebius.com/v1
TAVILY_API_KEY=tvly-your_tavily_key_here
```
> *Note: If API keys are omitted or left as placeholders, WAYLO operates cleanly with verified deterministic fallbacks.*

### Step 3: Start It by Hand (for Developers)
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS and Linux: source .venv/bin/activate
pip install -r requirements-sim.txt    # or requirements.txt, without the 3D physics
cd web
npm ci
npm run build
cd ..
python run.py
```
* **Web Application & 3D Twin**: Navigate to **`http://localhost:8000`** in your browser.
* **Interactive OpenAPI Documentation**: `http://localhost:8000/docs`.
* **Single-Port Architecture**: FastAPI automatically hosts all REST endpoints (`/api/*`) and serves the built React 19 + Three.js application from `web/dist` on port 8000. No separate dev server or proxy needed. The server accepts local connections only; set `CHAIRGUIDE_HOST=0.0.0.0` to open it to your network.

*(Optional: Legacy Streamlit and MATLAB dashboards are archived in `/legacy` for reference).*

### Step 4: Run Automated Verification Tests
```bash
pip install -r requirements-dev.txt

# Python Backend Test Suite (297 passed)
python -m pytest -q

# Web Frontend Smoke Tests (21 Vitest passed)
cd web
npm test

# Accessibility check in Chrome, with the app running
npm run a11y

# New pictures for this README, with the app running
npm run screenshots
```

### Step 5: Pack a Release
After committing, this writes `build/ChairGuide-<version>.zip` with the web app already built, so whoever uses it does not need Node.js:
```bash
python launch.py --setup-only
python scripts/make_release.py
```

---

## 📄 License & Attribution
Distributed under the **MIT License**. See [LICENSE](LICENSE) for full details.  
Built for the **NVIDIA x Nebius Global AI Hackathon (Physical AI Track)**.
