# Demo video script (under 3 minutes)

Every number below comes from a saved result in this repository. If you rerun a benchmark, update the number here too.

## Before you record

1. Plug in the laptop and close other programs, so the live drive runs in real time.
2. Start with `start.bat` and open **3D Simulator**. In **Worlds**, run the apartment once so you know how long it takes.
3. Set the browser to 1920x1080 at 110% zoom. Hide bookmarks and notifications.
4. If you want to show Nebius and Nemotron, put your key in `.env` and run `python scripts/test_nebius_audit.py`. Keep its output visible. Without a key the app says that it uses a fallback. Do not present that as a cloud answer.

## Timeline

| Time | On screen | Say (in your own words) |
|---|---|---|
| 0:00 to 0:15 | Start page | "For someone with a tremor or weak hands, an ordinary doorway can mean a collision. This is ChairGuide, a copilot for power wheelchairs, in simulation." |
| 0:15 to 0:45 | **Worlds**: play the finished apartment drive. Point at the LiDAR points and the *copilot* bar | "The chair sees only what its simulated LiDAR and depth camera see. It plans a route and helps only as much as the driver needs. A separate safety check looks at every command." |
| 0:45 to 1:25 | **Drive it yourself**: drive badly towards a door, let the copilot straighten the chair, hold *take over* once, then let go | "I'm steering badly on purpose. The copilot lines me up. I can take over at any time, and when I let go, it stops." |
| 1:25 to 1:40 | Tick *I can't hold buttons* and drive with single presses | "Not everyone can hold a button, so one press is enough." |
| 1:40 to 2:10 | **Check your home**: example flat, narrow a door, show the report and suggested changes | "Draw your home, and it tells you where the chair fits, which door is the problem, and what to change." |
| 2:10 to 2:30 | **Worlds** with the fault *One motor stops pulling* (run it before recording) | "I also break things on purpose. Here a motor dies. The chair notices that it isn't moving as told, and brakes." |
| 2:30 to 2:50 | README results table | "In 134 simulated drives, the same driver hit something 48% of the time alone, 23% with my earlier controller, and 4% with the copilot. In 360 stress drives it still hit people coming from the side, where it has no sensors. That is the next thing to solve." |
| 2:50 to 3:00 | Repository page | "It's open source, and all results can be reproduced." |

**To show the cloud AI part too** (NVIDIA Nemotron on Nebius Token Factory), replace 2:10 to 2:30 with a voice request in **Voice Copilot** on the start page and the `test_nebius_audit.py` output. Say that the cloud only turns words into settings and never drives the chair.

## Do not say

- that it is safe, tested with patients, or ready for a real wheelchair
- that it "prevents" collisions; it had fewer of them in these simulations

## Upload checklist

1. MP4, 1080p, under 3:00.
2. YouTube, visibility **Public**, with captions. Read the automatic captions through and correct them.
3. Put the link at the top of `README.md`, and on your resume or portfolio.
