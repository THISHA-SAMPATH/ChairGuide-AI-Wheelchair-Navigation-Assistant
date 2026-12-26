# Project review, 25 December 2026

A review of the whole repository: code, data, documents, tests and the app. It lists what was wrong, what was fixed, and what is still open. "Fixed" means the change is made and covered by a test or a check, unless a row says otherwise.

## Problems found and fixed

| Area | What was wrong | What changed |
| :--- | :--- | :--- |
| Evidence | **The depth-image result was wrong.** The mean width error was given as 0.56 m. The code assumed a 65 degree camera, but the wall geometry in the frames shows 121 degrees, and it read depth along each ray instead of straight ahead. | Geometry corrected and tested against independently drawn doorways. The true mean error is 2.56 m, so the detector does not work as a door detector. The README and the Results page say so. |
| Safety | With blind sensors and manual override on, the chair could still turn at full speed. | Turning is now limited to 0.4 rad/s, as it already was in the other override case. |
| Safety | In the older demo API, an invalid distance (not a number) could give no assistance. | It now counts as danger. |
| Voice | A cloud reply without any setting was accepted and reset the driver's settings to defaults. | Such a reply now counts as not understood and changes nothing. |
| Privacy | Free text sent to two API addresses could be passed on to the cloud model. | Only known event names and finite numbers are sent. Text and images from the caller are not. |
| Privacy | Error messages repeated the request, and a test script printed part of the API key. | Errors give only their type. The script never prints the key. |
| Privacy | The page loaded its fonts from Google. | The fonts are now part of the app. |
| Privacy | The privacy counters were constants, and the test for "no files written" could not fail. | The test now blocks file writes and network use during the measurement. |
| API | An invalid number caused a server error. Many fields had no limits. | Every request is checked and refused with a plain message. |
| API | The request logs grew without end, and cloud calls had no limit. | Logs keep the last 500 calls and 1,000 events. At most 30 cloud calls are made per minute. |
| Standards | EU, Canadian and general door widths were shown like the confirmed ones. | The app says that these three are not confirmed against the standard. |
| Consistency | The README described mainly the first 2D prototype, gave latencies nobody had measured, and had old test counts. | Rewritten around the 3D simulator, using saved results. Test counts are gone; a badge shows the real status. |
| Consistency | Some percentages were rounded twice (88% in the README, 89% on the page). | The page now calculates them from the counts. |
| Consistency | The version was 0.1.0, 0.0.0 or something else, depending on the file. | One version, checked by a test. |
| Tools | No code check, no check for known vulnerabilities and no fixed package versions. | Added `ruff`, `pip-audit`, `npm audit` and `constraints.txt`. The new GitHub steps have not run on GitHub yet. |
| Tools | The web packages had known vulnerabilities. | Updated; `npm audit` reports none. |
| Cleanup | Unused template pictures, unused code and an outdated web README. | Removed or rewritten. The old demos in `legacy/` were kept. |

`tests/test_docs.py` now compares the main README numbers with the saved results, so they cannot drift apart unnoticed.

## Done since the review

**Side and rear scanners.** At the time of the review, 23 of 28 hits in the stress test were people beside or behind the chair, where it had no sensors. It now has two simulated scanners there. In the same 360 drives, with new random numbers, the chair hit something 27 times without them and 2 times with them. All contact, including people who walked into the still chair, went from 68 to 61.

**A first trained model.** It guesses the driver's direction. It did not reliably beat a simple rule (89% against 87% arrived), so the app does not use it. See the [model description](INTENT_MODEL.md).

**The missed door wall.** In 2 of 630 drives without a known destination the chair touched the same door wall. When something was already closer than the safety margin, the check compared only the smallest gap. One false reading inside the chair's outline had the smallest gap, so the real wall beside it was ignored. The check now looks at each obstacle separately, and a test covers it. All benchmarks were repeated with the same drives: neither drive touches the wall any more, the main comparison ended the same in all 640 drives, and the stress test still has 2 hits. The price in the 360 stress-test drives: 213 arrivals instead of 216, and 59 drives instead of 56 ended with someone walking into the still chair.

## Still open

| Priority | Problem | Evidence | What to do |
| :--- | :--- | :--- | :--- |
| 1 | The chair stops for people but does not get out of their way | 59 of 360 stress-test drives ended with someone walking into the still chair | Let the copilot step aside when there is room; predict where people walk |
| 1 | Some control steps are too slow | 7.7% took longer than 20 ms in the saved run, the longest 39 ms. Two earlier runs gave 1.5% and 3.5% | Move route planning out of the control loop, then measure again |
| 1 | A stuck joystick is not noticed | 0 of 12 noticed | Compare the joystick with its own recent pattern; ask the driver to let go when it looks stuck |
| 1 | Glass is invisible | Hit in 26 of 26 drives | Add a simulated ultrasonic sensor |
| 2 | The chair gives up too often | 7 of 36 homes without a fault not completed | Study the 7 drives; improve backing out of tight places |
| 2 | The copilot's own suggestions are still judged by the smallest gap only | `_best` in `backend/assist.py`. The repaired safety check looks at every command afterwards, so this is not a known cause of hits, but it may cause extra stops (not tested) | Judge each obstacle separately there too, then repeat the benchmarks |
| 2 | A dead motor is noticed late or not at all | 9 of 13 noticed | Compare each wheel with its command |
| 2 | No real people have used it | None | Talk to wheelchair users and an occupational therapist about the home check first |
| 2 | The license of the 20 depth frames is unclear | The dataset page names none | Ask the authors, or remove the frames and download them when needed |
| 2 | No login | By design the server accepts only this computer | Add a login before any public use beyond a demo |
| 3 | `backend/main.py` has more than 1,000 lines |  | Split it by topic |
| 3 | Saved results do not name the code version that made them |  | Let every benchmark script save the commit and package versions |
| 3 | The old name `waylo` is still in saved data and the API |  | Rename together with the next new benchmark run |
| 3 | A known problem in Pillow 13.0.0 has no fix yet | CVE-2026-137940, in a part this project does not use | Update when a fix is out, and remove the exception in `tests.yml` |
| 3 | Seven linter warnings in older pages |  | Load data without setting state inside effects |

## Plan

1. **Close the safety gaps in simulation:** ultrasonic sensor, stuck joystick, motor check, stepping aside for people. Done when the stress test, with new random numbers, shows clearly fewer hits and no new false alarms.
2. **Keep every step inside 20 ms:** planning outside the loop. Done when no step in the benchmark is over the limit on the development PC. This is still not proof for a chair's computer.
3. **Offer driving without a destination,** using the simple joystick rule. Done when it passes the stress test with new random numbers.
4. **Get the home check in front of people:** five wheelchair users or therapists, with their consent, checking a plan of a home they know.

## Machine learning

The app uses no learned model. Idea 1 was tried and not adopted. The rules fail in places where learning could help. In every case the fixed safety check keeps the last word, and the model must be able to say "not sure".

| Idea | Why here | Data | How to judge it | Risk |
| :--- | :--- | :--- | :--- | :--- |
| **1. What does the driver want?** A small model reads the last second or two of joystick movement and guesses: go on, turn, line up with the door, stop, or not sure | The copilot needs a chosen destination today. This is the project's own research question | Thousands of simulated drives with many invented drivers. Test only on kinds of driver not seen in training | Arrivals, hits, how often it goes against the driver, calibration, time per step, all next to today's copilot | The model may only learn our invented driver |
| **2. Where will that person walk?** Predict the next 1 to 2 seconds, with a range | People who do not stop are the main cause of contact | Public walking data such as ETH/UCY, after checking the license | Prediction error against straight-line walking, then hits in the stress test | People turn and stop without warning |
| **3. Is that a door?** A small network on depth images | The old detector is off by 2.56 m on average | Simulated rooms with exact labels, tested on rooms from another source | Doors found, false doors, width error | Simulated depth is cleaner than real depth |
| **4. Learn one driver's pull** and correct for it slowly | Drift differs for each person and day | The drive itself, kept on the computer | Driver effort and hits, with a limit on the correction | Could hide a change in the person's condition |
| **5. Is something broken?** Learn normal joystick and wheel behaviour | Stuck joystick 0 of 12, motor 9 of 13 | Drives without faults; test on the fault runs | Noticed faults, delay, false alarms | False alarms stop the chair |

Idea 1 would need more varied drivers, ideally recorded from people who agreed to it, before another try. Idea 5 may not need learning at all, so try a simple rule first. Do not use reinforcement learning to drive the chair: it is hard to check and needs far more realism than this simulator has.
