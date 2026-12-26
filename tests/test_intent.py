"""The model that guesses which way the driver wants to go. It may only propose; the safety check stays in charge."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("mujoco")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from backend import drivers, intent, live, worlds  # noqa: E402
from train_intent import room_with_choices  # noqa: E402

SIZE = intent.STICK_FEATURES + intent.SECTORS


def features(forward=1.0, steer=0.0, room=1.0):
    n = intent.HISTORY
    return np.concatenate([np.full(n, forward), np.full(n, steer), np.full(n // 2, steer), [forward, steer], np.full(intent.SECTORS, room)])


def test_chances_add_up():
    p = intent.Model.load().chances(np.stack([features(), features(steer=0.9), features(steer=-0.9)]))
    assert p.shape == (3, len(intent.CLASSES)) and np.allclose(p.sum(axis=1), 1)


@pytest.mark.xfail(strict=True, reason="Known defect of the saved model, one of the reasons why the app does not use it (docs/INTENT_MODEL.md)")
def test_a_stick_held_hard_to_one_side_means_that_side():
    p = intent.Model.load().chances(np.stack([features(), features(steer=0.9), features(steer=-0.9)]))
    left, right = p[:, :2].sum(axis=1), p[:, 3:5].sum(axis=1)
    assert right[1] > left[1] and left[2] > right[2]


def test_it_can_say_not_sure():
    model = intent.Model.load()
    assert model.guess(None) == (None, 0.0, None)
    assert model.guess(np.full(SIZE, np.nan)) == (None, 0.0, None)
    model.sure_from = 1.01
    name, _, bearing = model.guess(features())
    assert name is None and bearing is None


def test_a_model_for_other_classes_is_refused():
    saved = json.loads(intent.MODEL_FILE.read_text(encoding="utf-8"))
    with pytest.raises(ValueError):
        intent.Model({**saved, "classes": ["left", "right"]})


def test_the_right_answer_is_a_direction_or_stop():
    assert [intent.CLASSES[intent.label_of(math.radians(d), 5)] for d in (-90, -30, 5, 40, 80)] == ["far left", "left", "ahead", "right", "far right"]
    assert intent.CLASSES[intent.label_of(0.0, 0.3)] == "stop"


def test_joystick_memory_is_short():
    watcher = intent.Watcher()
    for _ in range(5000):
        watcher.hear((0.5, 0.1), 0.5, 0.1)
    assert len(watcher.stick) == intent.LONG_HISTORY and len(watcher.turning) == intent.HISTORY
    assert watcher.features() is None                # nothing seen yet, so no guess


def test_unseen_drivers_were_kept_out_of_training():
    about = json.loads(intent.MODEL_FILE.read_text(encoding="utf-8"))["about"]
    results = json.loads((ROOT / "data/intent_model/results.json").read_text(encoding="utf-8"))
    assert not set(about["training"]["driver_kinds"]) & set(results["unseen_kinds"])
    assert about["training"]["seed"] != results["seed"]


@pytest.mark.parametrize("kind", drivers.KINDS)
def test_every_kind_of_driver_repeats_and_stays_in_range(kind):
    def commands():
        driver = drivers.VariedDriver(kind, [(0, 0), (0, 3), (1, 5)], 0.6, np.random.default_rng(3))
        return [driver.command((0.0, 0.01 * k, 0.0), k * 0.02) for k in range(200)]
    first = commands()
    assert first == commands() and any(v > 0 for v, _ in first)
    assert all(0 <= v <= 0.6 and abs(w) <= 1.2 for v, w in first)


@pytest.mark.parametrize("kind", drivers.KINDS)
def test_a_driver_alone_settles_on_the_route(kind):
    """An early version of the slow driver swung from side to side for ever, and taught the model to answer the wrong side."""
    for seed in range(6):
        driver = drivers.VariedDriver(kind, [(0, 0), (0, 12)], 0.6, np.random.default_rng(seed))
        x, y, heading, turning, against = 0.0, 0.0, 0.5, 0.0, 0
        for k in range(700):
            v, w = driver.command((x, y, heading), k * 0.02)
            turning += float(np.clip(w - turning, -0.06, 0.06))
            heading += turning * 0.02
            x, y = x + v * math.sin(heading) * 0.02, y + v * math.cos(heading) * 0.02
            against += k > 300 and abs(heading) > (1.0 if kind == "presses" else 0.6)     # on/off steering always weaves
        assert y > 4 and against == 0


class Wrong:
    """The worst model: always certain, always wrong."""
    def __init__(self, bearing):
        self.bearing = bearing

    def guess(self, _):
        return "far left", 1.0, self.bearing


@pytest.mark.parametrize("bearing", [-1.05, 1.05])
def test_the_safety_check_holds_against_a_wrong_model_in_a_few_rooms(monkeypatch, bearing):
    monkeypatch.setitem(worlds.GUESSERS, "learned", lambda: Wrong(bearing))
    for index in range(2):
        world = room_with_choices(np.random.default_rng([77, index]))
        run = worlds.run_world(world, seed=index, mode="assisted", guess="learned", habit="drifting", max_time_s=20, keep_readings=False)
        assert run["contact"] is None


def test_without_a_destination_letting_go_stops_the_chair():
    world = room_with_choices(np.random.default_rng([77, 5]))
    scene = worlds.Scene(world, "standard", 1)
    pilot = worlds.Pilot("assisted", world, scene.sim, scene.state, worlds.SensorLog(world, scene.sim, 1, worlds.faults.Fault()),
                         1, 0.0, False, guess="learned")
    for step in range(200):
        v, w, _ = pilot.command(scene.state, [], (0.5, 0.0) if step < 150 else (0.0, 0.0))
        scene.step(v, w)
        if step == 149:
            assert pilot.controller.watcher.features() is not None
    assert (v, w) == (0.0, 0.0)


def test_the_app_does_not_guess():
    """It did not reliably beat the simple joystick rule, so live driving keeps the chosen destination."""
    drive = live.LiveDrive(worlds.load_worlds()["apartment"])
    assert drive.pilot.controller.guessing is False and drive.pilot.controller.guesser is None
