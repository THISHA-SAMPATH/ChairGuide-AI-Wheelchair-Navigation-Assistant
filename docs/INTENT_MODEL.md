# The intent model: which way does the driver want to go?

**Result: not used in the app.** A small neural network guesses the driver's direction, so that the copilot can help without a chosen destination. In 180 new simulated rooms it was not reliably better than a simple rule, and it was too sure of itself with drivers unlike those in its training.

Everything here is simulation with invented drivers. No data from real people was used, and it says nothing about real wheelchair users.

## What it does

- **Input:** the last 1.6 s of the joystick, the chair's turning and speed, the average steering over 8 s, and the free distance the LiDAR sees in 18 directions.
- **Output:** far left, left, ahead, right, far right, stop, or "not sure".
- **Use:** the copilot turns the direction into a destination up to 1.8 m ahead. The fixed safety check still looks at every command. While the answer is "not sure", the copilot only follows the driver and bends around obstacles.
- **Size:** two hidden layers of 32 and 16. One guess takes about 0.06 ms on the development PC. It runs locally and stores nothing.

## Training

- **Data:** 1,200 simulated drives (seed 3001) in random rooms with two or three doors, made by `scripts/train_intent.py`. Four kinds of driver: steady, pulling to one side, shaky, and slow to react. In a quarter of the drives the copilot helped.
- **Split:** by whole drive, 4 of 5 to fit and 1 of 5 to choose the model, correct its confidence and set the "not sure" limit. That limit aimed at 92% right answers.
- **Candidates,** on the held-back drives of the same kinds of driver:

| Candidate | Right direction | Log loss |
| :--- | :--- | :--- |
| Logistic, joystick only | 81.0% | 0.604 |
| Logistic, joystick and surroundings | 85.8% | 0.414 |
| Network, joystick only | 84.4% | 0.515 |
| Network, joystick and surroundings | 88.2% | 0.337 |

The last one was chosen for its lowest log loss.

## Final test

210 new rooms (seed 4002), 180 of them with three kinds of driver that were not in the training: on/off presses, weak steering to one side, and letting go now and then. The other 30 had a familiar kind of driver. Doors were tighter than in training. "Time against the driver" is the share of the time in which the chair turned more than 0.3 rad/s differently from the joystick.

| | Arrived | Stopped before the end | Hit something | Time against the driver |
| :--- | :--- | :--- | :--- | :--- |
| Driver alone | 55% | 1% | 79 of 180 | 12% |
| Earlier hand-tuned controller | 12% | 79% | 15 of 180 | 83% |
| Copilot, never guesses | 76% | 24% | 0 of 180 | 17% |
| Copilot, goes where the joystick points | 87% | 13% | 0 of 180 | 26% |
| Copilot, trained model | 89% | 11% | 0 of 180 | 25% |
| Copilot, destination known | 89% | 11% | 0 of 180 | 27% |

- **Against the rule:** only the model arrived in 15 rooms, only the rule in 12. If both were equally good, a difference at least this large would appear 70% of the time, so no reliable difference was found.
- **Against never guessing:** 29 rooms to 6, a clear gain in arrivals, but it also works against the driver more often. The simple rule gets nearly the same gain, so this does not show that *learning* helped.
- **Repeated after a repair:** in the first run of this test the copilot touched a door wall twice, in the same room: once with the rule and once without guesses. A false reading inside the chair's outline had hidden the wall from the safety check. The check was repaired and all drives were repeated in the same rooms, so the missing hits here are no independent proof. The model itself did not change. The first run is in `data/intent_model/before_safety_fix.json` (90% arrived with the model, 89% with the rule).

How often each named the right direction, at the same moments:

| Kind of driver | Trained model | Joystick rule | Always "ahead" | Model's answers that were right |
| :--- | :--- | :--- | :--- | :--- |
| All three | 76% | 66% | 76% | 80% |
| On/off presses, like a keyboard | 73% | 50% | 64% | 76% |
| Steers weakly to one side | 88% | 77% | 80% | 91% |
| Lets go now and then | 68% | 70% | 82% | 73% |

The last column was meant to be 92%.

## Known defects

- **It hardly beats "always ahead"**, and does worse than that for drivers who let go now and then.
- **"Not sure" does not carry over to new kinds of driver.** It still answered 90% of the time, and 80% of those answers were right.
- **A stick held hard to one side** for 1.6 s in open space gets the answer "ahead", with a slight lean to the wrong side. `tests/test_intent.py` keeps this as a known failure.
- **The drivers are crude.** The one with on/off presses weaves more than a person probably would.

## What went wrong on the way

1. The rule set before the final test was: use the model in the app only if it arrives more often than both the rule and never guessing, without more hits or working against the driver more often. It failed both on the comparison with the rule and on working against the driver.
2. After the first final test (seed 4001), a check showed that the "slow" training driver swung from side to side and often held the stick the wrong way. It was repaired, and collection, training and the final test were repeated in new rooms with the same settings. The conclusion did not change: 89% arrived with the first model, 87% with the rule. The first results are in `data/intent_model/first_attempt.json`; the first model was overwritten.
3. The three test drivers were not used for fitting, but they did appear in two small tries during development. After the first try, the "not sure" limit was made stricter and the test doors tighter.
4. A learned policy without the safety check, part of the original research question, was not tested.

## Repeat it

```bash
pip install -r requirements-train.txt
python scripts/train_intent.py --collect     # about 15 minutes
python scripts/train_intent.py
python scripts/evaluate_intent.py            # 1 to 1.5 hours
```

The training drives were made before the safety check was repaired, and the model was not trained again. Collecting them now may therefore give a slightly different model.

Made with Python 3.14.2, NumPy 2.4.6 and scikit-learn 1.8.0. Other versions can change single drives slightly. The model and the data are covered by this project's MIT license.
