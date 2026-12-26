# ChairGuide: a driving copilot for power wheelchairs

> **You steer. It helps you navigate.**

ChairGuide simulates a power wheelchair in 3D and tests a copilot that shares the steering with the person driving. The copilot maps the room from simulated sensors, plans a route, helps only as much as needed, and has a fixed safety check that can stop it. The same app can also check whether a wheelchair fits through a home, and what would have to change if it does not.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests](https://github.com/THISHA-SAMPATH/ChairGuide-AI-Wheelchair-Navigation-Assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/THISHA-SAMPATH/ChairGuide-AI-Wheelchair-Navigation-Assistant/actions/workflows/tests.yml)

> [!IMPORTANT]
> **Everything here is a simulation.** The rooms, people, faults and the driver are invented. No real wheelchair, sensor or wheelchair user has been involved. The results show how the software behaves in these scenarios. They are not clinical evidence and not a safety guarantee.

**What the tests found** (details, method and limits [below](#assisted-driving-in-3d-dataassist_benchmarkresultsjson)):

| In 134 simulated drives | Driver alone | Earlier controller | Copilot |
| :--- | :--- | :--- | :--- |
| Reached the destination | 46% | 37% | 84% |
| Hit something while moving | 54% | 23% | 1% |

In another 12% of the copilot's drives, a person who never stops walked into the chair while it stood still.

The copilot has known weak spots. It cannot see glass, it stops for people but does not get out of their way, it did not notice a stuck joystick, and about 1.5% of its control steps took too long for real-time use.

**More:** [user guide](docs/USER_GUIDE.md) · [review of the project, with open problems](docs/AUDIT.md) · [the trained model that did not make it](docs/INTENT_MODEL.md) · [implementation plan](IMPLEMENTATION_PLAN.md) · [putting it on Vercel](VERCEL_DEPLOY.md)

## Start it

You need Python 3.12 or newer, and Node.js 22 or newer to build the web app. Double-click `start.bat` on Windows, or run `./start.sh` on macOS and Linux. The app opens at `http://localhost:8000`. See [Quick start](#quick-start) for more.

## The app

| Start Page | Doorway Lab |
| :---: | :---: |
| ![Start page replaying a recorded 3D drive with the copilot](docs/hero_demo.png) | ![Doorway demo with the paths of the driver and the copilot](docs/live_3d_demo.png) |
| **3D Worlds** | **Drive It Yourself** |
| ![A chair crossing a small apartment in 3D, with its route and LiDAR points](docs/worlds.png) | ![Live driving with on-screen buttons and the copilot's share of the steering](docs/drive.png) |

**Check Your Home:** draw your rooms and see where a wheelchair fits.

![Floor plan with doors and places marked as reachable or not](docs/home_check.png)

<p align="center">
  <b>Results, including the failures:</b><br/>
  <img src="docs/evidence_page.png" alt="Results page comparing the driver alone, the earlier controller and the copilot" width="95%" />
</p>

## How it works

```mermaid
flowchart LR
  subgraph chair["On this computer, 50 times a second"]
    J[Driver's joystick] --> B[Shared control]
    S[Simulated LiDAR, depth camera and side scanners] --> M[Map, position and people]
    M --> R[Route and proposal]
    R --> B
    B --> C[Fixed safety check]
    M --> C
    C --> P[MuJoCo wheelchair]
    P --> S
  end
  P --> V[3D picture in the browser]
  T[Voice or text request] -. optional .-> N[Nemotron on Nebius]
  N -. speed limit, room to keep .-> L[Fixed limits] --> B
```

- **The driver decides.** The copilot never moves the chair by itself and never drives faster than the driver asks. Its share of the steering grows only when the driver's own command would come too close to something.
- **The safety check has the last word.** It is a fixed set of rules, with no learning in it, and it can slow, change or stop any command. The one exception is manual override: then the chair may still creep at 0.15 m/s, so that a false reading cannot trap the driver.
- **The cloud never drives.** It is optional and handles text only.

| Part | Where it runs | What it does |
| :--- | :--- | :--- |
| Map, route, shared control, safety check | This computer | A control step typically takes 6.4 ms on the development PC ([measured](data/assist_benchmark/timing.json)) |
| Home check | This computer | Geometry only, no AI model |
| Voice requests | This computer, or NVIDIA Nemotron on Nebius with a key | Turns a sentence into a speed limit, room to keep and care at doors, inside fixed limits. "Stop" is always recognised here |
| Event summary | This computer, or Nemotron with a key | One or two sentences about a simulated event. Only known event names and numbers are sent |
| Door-width lookup | A saved list, or Tavily with a key | Shows web results next to the list. The home check only uses the list |

**Built with:** Python, FastAPI, NumPy, MuJoCo, React, TypeScript, Three.js and Tailwind CSS.

## Results of the 3D simulator

### 3D Physics Check (`data/physics_validation/results.json`)
`backend/physics3d.py` models the chair in MuJoCo with mass, motor torque limits, swivelling casters and tyre slip, in three representative sizes. Speed, turning and braking are compared with textbook hand calculations (60 checks, worst difference 1.4%, limit 3%). It has not been compared with a real wheelchair.

```bash
pip install -r requirements-sim.txt
python scripts/validate_physics.py
```

### 3D Worlds (`data/worlds/*.json`)
Five invented layouts: an apartment, an office corridor with walking people, a 1:12 ramped entrance, a cafe table and a lift. Open **Watch** in the web app to drive them with any of the three chair sizes. The same world, chair and seed repeat exactly.

You can choose who drives: the simulated driver with the new copilot, with the earlier controller, or alone, or a fixed route with no driver. The fixed route ignores the sensors and can hit people; it only tests the worlds. To add a world, copy a JSON file and give it a new `id` that matches its file name.

### Virtual Sensors (`data/sensor_benchmark/results.json`)
`backend/sensors.py` gives the 3D chair a LiDAR and a depth camera with noise and lost readings, both looking forward. Tested in 600 random cluttered rooms (seed 2026) with known door widths of 70 to 140 cm:

| Sensor | Doors found | Typical width error | 95% of errors under | Worst error |
| :--- | :--- | :--- | :--- | :--- |
| LiDAR | 92% | 0.6 cm | 2.9 cm | 6.3 cm |
| Depth camera | 90% | 0.7 cm | 3.4 cm | 6.8 cm |

- **Faults:** the sensors' self-check reported a dead, dirty or frozen LiDAR and a dead camera every time, and a very noisy camera 96% of the time.
- **Side scanners:** two small scanners on the back corners cover the sides and the back up to 3 m, at 40 cm height. They were not part of this test. `tests/test_sides.py` checks them.
- **Blind spots:** no glass, no steps lower than about 5 cm, and beside and behind the chair nothing much lower or higher than 40 cm. The simulation assumes that no arm, bag or wheel blocks the side scanners.
- **Limits:** these are simulated sensors in simulated rooms. The copilot below uses them to steer.

Rerun with `python scripts/validate_sensors.py`.

### Assisted Driving in 3D (`data/assist_benchmark/results.json`)
`backend/assist.py` and `backend/navigation.py` let the 3D chair use its sensors. Everything runs locally:

1. **Map and position:** the chair builds a map from its LiDAR and depth camera, and corrects its position by matching each scan to that map.
2. **Route:** it plans a way to the chosen destination and lines up before narrow doors.
3. **Shared control:** the copilot takes more of the steering only when the driver needs it. It never drives faster than the driver asks.
4. **All-round view:** the side scanners add people and obstacles beside and behind the chair.
5. **Safety check:** 50 times a second, a fixed set of rules checks whether the chair could still stop in time, and slows or stops it if not.
6. **Manual override:** the driver can take over at once. If the safety check disagrees, the chair only creeps at 0.15 m/s.

The same simulated driver, whose hand pulls to one side, drove 134 random and built-in scenarios (seed 2029, not used during development) in four ways:

| | Arrived | Stopped before the end | Hit something | A person walked into the still chair |
| :--- | :--- | :--- | :--- | :--- |
| Driver alone | 46% | 0% | 54% | 1% |
| Earlier hand-tuned controller | 37% | 34% | 23% | 6% |
| Copilot, front sensors only | 82% | 3% | 4% | 10% |
| Copilot with side scanners | 84% | 3% | 1% | 12% |

Share of runs where the chair hit something, by type of scenario:

| Scenario | Runs | Driver alone | Earlier controller | Copilot, front only | Copilot with side scanners |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Doorways | 54 | 35% | 9% | 0% | 0% |
| Built-in worlds | 26 | 54% | 8% | 4% | 0% |
| People who stop for the chair | 27 | 63% | 44% | 0% | 4% |
| People who never stop | 27 | 81% | 44% | 19% | 0% |
| Glass panel in the way | 26 | 100% | 88% | 100% | 100% |

- **Hits:** any contact while the chair was moving or turning counts. The side scanners cut the copilot's hits from 6 to 1. The 95% range for the 1 is 0% to 4%.
- **All contact:** counting people who walked into the still chair too, it is 20 drives without the scanners and 17 with them. The chair stops in time, but someone who never looks up still walks into it.
- **Glass:** the sensors cannot see it, so the copilot does not help there. Those 26 runs are left out of the first table.
- **Tight doors:** an 80 cm door leaves a 65 cm chair 7.5 cm on each side. The chair sometimes refuses it and asks the driver to back up, most often at the slow voice setting.
- **Timing:** in the saved run a control step takes 6.4 ms typically, but 7.7% of steps took longer than the 20 ms available on the development PC. This changes a lot from run to run: two earlier runs gave 1.5% and 3.5%. A real chair could not wait for slow steps, so this is not real-time ready.
- **Limits:** the rooms, people and driver are invented. This is not a formal safety guarantee and says nothing about real wheelchair users.

Rerun with `python scripts/evaluate_assist.py` (several minutes).

### Stress Test with Faults (`data/stress_test/results.json`)
`scripts/stress_test.py` sends the chair through random rooms and homes with random chair sizes, floor grip, driver drift and walking people. In every other drive something breaks at a random moment (`backend/faults.py`).

Result of 360 drives (seed 2030, not used during development):

| | Arrived | Stopped before the end | Hit something | A person walked into the still chair |
| :--- | :--- | :--- | :--- | :--- |
| No fault (180) | 69% | 11% | 1% | 19% |
| With a fault (180) | 49% | 37% | 1% | 13% |

The same 360 drives with and without the side scanners (`data/stress_test/front_only.json`):

| | Without | With |
| :--- | :--- | :--- |
| Hit something while moving | 27 | 2 |
| Any contact, including people who walked into the still chair | 68 | 61 |
| Arrived | 206 | 213 |

- **The 2 hits left:** the chair touched a person while turning slowly on the spot, and a stuck joystick pushed it into glass, which the sensors cannot see.
- **False alarms:** the chair reported no fault in any drive without one. It did not tip over.

| Fault | Noticed before any contact | Typical delay |
| :--- | :--- | :--- |
| LiDAR dead, dirty, frozen, silent, late or flickering | 82 of 83 | 0.2 to 0.4 s |
| Wheel sensors stuck | 14 of 14 | 0.3 s |
| Wheel sensors reading 15% wrong | 8 of 14 | 2.2 s |
| One motor dead | 9 of 13 | 0.6 s |
| Depth camera or side scanners dead, or camera noisy | the chair drives on, more slowly | |
| Joystick stuck | 0 of 12: it looks like a normal command, so only the safety check helps | |

- **What it changed:** the test found that the chair ignored silent sensors and dead motors, and scraped door frames it had driven past. Both are fixed. When the chair does not move as told, it now brakes until the driver lets go of the joystick for a second.
- **Repeated after a repair:** the safety check had missed a door wall ([review](docs/AUDIT.md)). These are the same 360 drives with the repaired check. The repair has a price: the chair arrived 213 times instead of 216, and someone walked into the still chair 59 times instead of 56.
- **Still weak:** in 7 of the 36 homes without a fault, the chair stopped before the destination or ran out of time (90 s).
- **Limits:** half of the faults pass after 0.5 to 3 s. How often real parts fail, and how, is not modelled. Passing this test does not show that a real chair is safe.

Rerun with `python scripts/stress_test.py` (about 40 minutes). Add `--front-only --out data/stress_test/front_only.json` to leave out the side scanners, or `--n 48 --out ""` for a quick try. In the app, choose a fault under **Watch**.

### Guessing the Destination with a Trained Model (`data/intent_model/results.json`)
The copilot needs a chosen destination. A small neural network was trained to guess the driver's direction instead, from the joystick and the free space around the chair. **It is not used in the app, because it was not reliably better than a simple rule.**

Result of 180 drives in new rooms (seed 4002), with kinds of invented driver that were not in the training:

| | Arrived | Stopped before the end | Hit something | Time against the driver |
| :--- | :--- | :--- | :--- | :--- |
| Driver alone | 55% | 1% | 79 of 180 | 12% |
| Earlier hand-tuned controller | 12% | 79% | 15 of 180 | 83% |
| Copilot, never guesses | 76% | 24% | 0 of 180 | 17% |
| Copilot, goes where the joystick points | 87% | 13% | 0 of 180 | 26% |
| Copilot, trained model | 89% | 11% | 0 of 180 | 25% |
| Copilot, destination known | 89% | 11% | 0 of 180 | 27% |

Room by room, only the model arrived in 15 rooms and only the rule in 12, which could easily be chance. The [model description](docs/INTENT_MODEL.md) has the training, the defects and what went wrong on the way.

### Automatic Tests (`.github/workflows`)
GitHub runs the backend tests, linters, a check for known vulnerabilities, web tests, build, installer, accessibility check and a 48-drive stress test on every push to `main` and every pull request. A larger stress test with new random numbers runs every Monday and can be started by hand. The stress test fails only on a clear step backwards; its limits are not safety targets.

### Drive It Yourself (`backend/live.py`)
Open **Drive** to drive the 3D chair live with a keyboard, a gamepad or on-screen buttons, with or without the copilot. Click the floor to choose a new destination.

- **Letting go stops the chair:** the page reports the joystick 20 times a second. If the reports stop for 0.4 s, for example because the page froze, the chair stops. The copilot never moves the chair on its own.
- **Voice changes settings only:** a spoken or typed request can set the speed limit, the room to keep from obstacles and extra care at narrow doors. The limits are enforced on this computer. Voice cannot change the safety check, and a request that is not understood changes nothing.
- **Stop:** the Stop button, the X key, gamepad B or saying "stop" holds the chair until you press Resume. Voice is not an emergency stop.
- **Privacy:** driving input is not stored or sent anywhere else. Your browser may send speech to its maker to turn it into text, and requests go to Nebius if you set a key.
- **Limits:** top speed is 0.6 m/s, the speed the copilot was benchmarked at. People in live sessions step aside for the chair. Live driving needs the local server and does not work on Vercel.

### Home Accessibility Checker (`backend/home.py`)
Open **Check a home**, draw your rooms with their real measurements, and choose a wheelchair size. The report shows:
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

### No Network in the Control Loop
A test blocks every network connection while the 2D control loop runs, and fails if the loop tries to use one (`test_control_loop_makes_zero_network_calls`). The 3D copilot has no cloud code in it.

### Accessibility of the App (`web/check_accessibility.js`)
Every screen was checked in Chrome with axe-core against the WCAG 2.2 A and AA rules, at desktop and phone size, and for sideways scrolling at 320 pixels. The first run found 19 problems, such as low contrast and unlabelled sliders. They are fixed, and GitHub repeats the check on every push to `main` and every pull request.

- Everything can be done with a keyboard, except turning the 3D camera. People who cannot hold a button can switch to pressing once to go and again to stop.
- **Limits:** automatic checks find only part of all problems. Nobody with a disability has tested the app yet, and it has not been tried with a screen reader.

---

## The first 2D prototype

The project began with a flat 2D simulator of one doorway (`backend/simulation.py`). It is kept under **Doorway lab** for comparison. It is easier than the 3D worlds, so do not compare its numbers with the ones above.

Three drivers go through the same doorways:

1. **Uncorrected:** drifts steadily to one side, with a hand tremor, and never corrects.
2. **Corrective:** the same drift and tremor, but steers back to the middle after a delay of 0.2 to 0.6 s, with some joystick noise and growing fatigue.
3. **ChairGuide:** the corrective driver with the first controller helping. Its LiDAR has 2 cm of noise, loses 2% of its rays and is 0.1 s late.

**1,000 random trials** (seed 42), five door widths, speeds of 0.6 to 1.2 m/s and drift of up to 25 degrees, with 95% Wilson ranges. The clearance counts only runs that passed.

| Door Width (m) | Condition | Collision Rate (95% Wilson CI) | Pass Rate (95% Wilson CI) | Min Clearance (Passed Runs Only) |
| :--- | :--- | :--- | :--- | :--- |
| **0.81 m** (narrow) | Uncorrected | 95.3% [91.5%, 97.4%] | 4.7% [2.6%, 8.5%] | +0.037 m (N=10) |
|  | Corrective | 86.7% [81.5%, 90.7%] | 13.3% [9.3%, 18.5%] | +0.044 m (N=28) |
|  | **ChairGuide** | 0.0% [0.0%, 1.8%] | 99.1% [96.6%, 99.7%] | +0.035 m (N=209) |
| **0.91 m** (36") | Uncorrected | 93.2% [88.9%, 95.9%] | 6.8% [4.1%, 11.1%] | +0.060 m (N=14) |
|  | Corrective | 78.2% [72.0%, 83.3%] | 21.8% [16.8%, 28.0%] | +0.059 m (N=45) |
|  | **ChairGuide** | 0.0% [0.0%, 1.8%] | 100.0% [98.2%, 100.0%] | +0.053 m (N=206) |
| **1.00 m** | Uncorrected | 84.7% [79.1%, 89.0%] | 15.3% [11.0%, 20.9%] | +0.097 m (N=31) |
|  | Corrective | 68.5% [61.8%, 74.5%] | 31.5% [25.5%, 38.2%] | +0.102 m (N=64) |
|  | **ChairGuide** | 0.0% [0.0%, 1.9%] | 100.0% [98.1%, 100.0%] | +0.083 m (N=203) |
| **1.10 m** | Uncorrected | 87.2% [81.8%, 91.2%] | 12.8% [8.8%, 18.1%] | +0.097 m (N=25) |
|  | Corrective | 63.3% [56.3%, 69.7%] | 36.7% [30.3%, 43.7%] | +0.109 m (N=72) |
|  | **ChairGuide** | 0.0% [0.0%, 1.9%] | 100.0% [98.1%, 100.0%] | +0.127 m (N=196) |
| **1.40 m** | Uncorrected | 75.5% [68.8%, 81.2%] | 24.5% [18.8%, 31.1%] | +0.163 m (N=45) |
|  | Corrective | 31.0% [24.7%, 38.0%] | 69.0% [62.0%, 75.3%] | +0.185 m (N=127) |
|  | **ChairGuide** | 0.0% [0.0%, 2.1%] | 100.0% [98.0%, 100.0%] | +0.278 m (N=184) |
| **OVERALL (N=1000)** | Uncorrected | 87.5% [85.3%, 89.4%] | 12.5% [10.6%, 14.7%] | +0.112 m (N=125) |
|  | Corrective | 66.4% [63.4%, 69.3%] | 33.6% [30.7%, 36.6%] | +0.124 m (N=336) |
|  | **ChairGuide** | 0.0% [0.0%, 0.4%] | 99.8% [99.3%, 100.0%] | +0.111 m (N=998) |

**Changing the driver** (`data/monte_carlo/sensitivity.csv`)

Each setting is 50 trials, so single-setting rates carry wide confidence intervals (see the CSV).

| Parameter Swept | Values | Corrective collision rate (range) | ChairGuide collision rate (range) |
| :--- | :--- | :--- | :--- |
| Reaction delay (s) | 0.15 to 0.65 | 60% to 78% | 0% to 4% |
| Visual aiming gain | 0.6 to 1.8 | 36% to 94% | 0% |
| Hand tremor (deg) | 0.5 to 4.5 | 50% to 72% | 0% |
| Fatigue rate | 0.01 to 0.1 | 56% to 82% | 0% |

**Failures and limits**

- **ChairGuide failures:** 2 of 1000 trials: 0 collisions and 2 runs that stopped without finishing in time.
- **Narrow setup:** every trial starts centred on the door and facing it. Starting off-centre is harder and still causes some collisions. This table does not cover moving obstacles, ramps, crowds or tight turns.
- **Synthetic driver:** the driver model is hand-designed. It is not data from wheelchair users.
- **Braking model:** the chair decelerates at up to 2 m/s², brakes for anything in its swept width, and stops if more than half the LiDAR rays are lost. These are simulator assumptions, not measured hardware behaviour.
- The original controller's results (29 collisions) are kept in `data/chairguide_baseline_seed42/` for comparison.

```bash
python scripts/monte_carlo.py --n 1000 --seed 42 --out data/monte_carlo
```

The trials, summary and driver changes are saved in `runs.csv`, `summary.json` and `sensitivity.csv` in that folder.

### Doorway from a Depth Image (`backend/privacy_scrubber.py`)
An early detector reduces one depth image to four numbers: door width, sideways offset, angle and distance. It saves and sends no image, and drops an RGB image without reading it. The tests block file writes and network use while it runs.

It was run on 20 frames from the ETH Zurich FunThor dataset, drawn by the AI2-THOR simulator. The frames have no door labels, so this is not a measure of how many doors it finds.
- **Opening reported:** 19 of 20 frames.
- **Difference from an assumed 0.90 m door:** mean 2.56 m, worst 4.72 m.
- **Conclusion:** it reports the widest gap in view, which is most likely a room opening and not a door. It does not work as a door detector, and nothing in the 3D simulator uses it.
- **Correction (25 December 2026):** earlier versions gave a mean of 0.56 m. That was wrong. The code assumed a 65 degree camera, but these frames were drawn with 121 degrees, and it read the depth along each ray instead of straight ahead.

```bash
python scripts/run_on_depth_image.py --benchmark
```

### Totals of Simulated Runs (`backend/ledger.py`)
The Doorway lab adds up its simulated runs: time with and without help, near misses (under 15 cm), scrapes (under 4 cm), collisions, and runs the controller finished where the same driver alone collided. The "modelled cost avoided" multiplies those runs by assumed prices ($850 for a collision, $150 for a scrape). The prices have no source, and this is not a real saving. Totals are kept in memory and vanish when the server stops.

---

## Quick start

### Step 1: Get It and Start It
You need Python 3.12 or newer, and Node.js 22 or newer to build the web app.
```bash
git clone https://github.com/THISHA-SAMPATH/ChairGuide-AI-Wheelchair-Navigation-Assistant.git
cd ChairGuide-AI-Wheelchair-Navigation-Assistant
```
Then double-click `start.bat` on Windows, or run `./start.sh` on macOS and Linux. The first start installs everything into the project folder, builds the web app and opens it in your browser. This takes a few minutes; later starts take seconds.

The [user guide](docs/USER_GUIDE.md) explains every screen, the controls, privacy and common problems.

### Step 2: Add API Keys (Optional)
Copy [.env.example](.env.example) to `.env` and fill in the keys you have. Without keys the app uses its offline rules, and nothing leaves your computer.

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
The app is at `http://localhost:8000` and the API description at `http://localhost:8000/docs`. The server only accepts connections from this computer. It has no login, so think twice before opening it to your network with `CHAIRGUIDE_HOST=0.0.0.0`.

For the exact versions the tests ran with, add `-c constraints.txt` to the `pip install` command. The old Streamlit and MATLAB demos are in `legacy/`.

### Step 4: Run the Tests
```bash
pip install -r requirements-dev.txt -c constraints.txt

# Python code
ruff check .
python -m pytest -q

# Web app
cd web
npm run lint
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

## License
MIT. See [LICENSE](LICENSE). The 20 depth frames in `data/depth_benchmark` come from the [FunThor dataset](https://huggingface.co/datasets/leggedrobotics/funthor-dataset) and are not covered by this license.  
