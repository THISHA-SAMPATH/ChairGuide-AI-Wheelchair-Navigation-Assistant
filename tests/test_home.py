"""Home accessibility checker: fit, suggestions, bad plans, and driving a plan in 3D."""
import copy
import json
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import home as hm, physics3d as p3
from backend.main import app

SAMPLE = json.loads((Path(__file__).parent.parent / "data" / "homes" / "small_flat.json").read_text(encoding="utf-8"))
client = TestClient(app)


def _rooms(door=0.9, step=0.0, furniture=(), wall_length=4.0):
    """Two 4 x 3 m rooms, one above the other, with a door between them."""
    w = wall_length
    return hm.Home.model_validate({
        "name": "two rooms", "start": (w / 2, 1.2), "places": [{"name": "far room", "at": (w / 2, 4.6)}],
        "furniture": list(furniture),
        "walls": [{"name": "s", "start": (0, 0), "end": (w, 0)}, {"name": "e", "start": (w, 0), "end": (w, 6)},
                  {"name": "n", "start": (0, 6), "end": (w, 6)}, {"name": "w", "start": (0, 0), "end": (0, 6)},
                  {"name": "middle", "start": (0, 3), "end": (w, 3),
                   "doors": [{"name": "door", "at": round(w / 2 - door / 2, 3), "width": door, "step_m": step}]}]})


def _result(home, suggest=False, **chair):
    report = hm.check(home, hm.ChairSize(**chair), suggest=suggest)
    return report["places"][0]["result"], report


@pytest.mark.parametrize("door,expected", [(0.64, "blocked"), (0.70, "blocked"), (0.73, "tight"), (0.78, "tight"),
                                           (0.80, "easy"), (1.10, "easy")])
def test_door_width_decides_the_result_for_a_65_cm_chair(door, expected):
    result, report = _result(_rooms(door))
    assert result == expected
    assert {"narrow": "blocked"}.get(report["doors"][0]["result"], report["doors"][0]["result"]) == expected


@pytest.mark.parametrize("offset", [0.0, 0.013, 0.021, 0.037])
def test_a_door_that_just_fits_is_found_wherever_it_stands(offset):
    home = _rooms(0.72).model_dump()
    home["walls"][4]["doors"][0]["at"] += offset
    assert _result(hm.Home.model_validate(home))[0] == "tight"


def test_wider_chair_needs_a_wider_door():
    assert _result(_rooms(0.8))[0] == "easy" and _result(_rooms(0.8), width=0.76, length=1.08)[0] == "blocked"


def test_step_blocks_unless_the_chair_can_climb_it():
    assert _result(_rooms(step=0.05))[0] == "blocked" and _result(_rooms(step=0.05), climb_m=0.06)[0] == "easy"


def test_route_starts_at_the_start_ends_at_the_place_and_never_jumps():
    _, report = _result(_rooms())
    route = report["places"][0]["route"]
    assert math.dist(route[0][:2], (2, 1.2)) <= 0.16 and math.dist(route[-1][:2], (2, 4.6)) <= 0.31
    assert all(math.dist(a[:2], b[:2]) < 0.25 for a, b in zip(route, route[1:]))


def _drives_backwards(route):
    return any((b[0] - a[0]) * math.sin(a[2]) + (b[1] - a[1]) * math.cos(a[2]) < -0.01
               for a, b in zip(route, route[1:]) if a[2] == b[2])


def test_easy_routes_never_back_up():
    size = hm.ChairSize()
    fixed = hm.Home.model_validate(hm.check(hm.Home.model_validate(SAMPLE), size)["changes"]["home_after_all"])
    easy = [p for p in hm.check(fixed, size, suggest=False)["places"] if p["result"] == "easy"]
    assert easy and not any(_drives_backwards(p["route"]) for p in easy)


@pytest.mark.parametrize("place", [p["name"] for p in SAMPLE["places"]])
def test_driving_starts_facing_the_front_door(place):
    size = hm.ChairSize()
    fixed = hm.Home.model_validate(hm.check(hm.Home.model_validate(SAMPLE), size)["changes"]["home_after_all"])
    for home in (fixed, fixed.model_copy(update={"furniture": []})):
        assert math.cos(math.radians(hm.start_heading(home, size, place))) > 0.5    # the door is straight up the plan


def test_no_room_to_turn_round_is_reported():
    walls = [{"name": "crate left", "center": (1.2, 4.6), "size": (0.7, 2.4)}, {"name": "crate right", "center": (2.8, 4.6), "size": (0.7, 2.4)}]
    result, report = _result(_rooms(furniture=walls))
    assert result != "blocked" and not report["places"][0]["can_turn_round"]
    assert _result(_rooms())[1]["places"][0]["can_turn_round"]


def test_suggests_the_smallest_furniture_move_and_not_building_work():
    crate = {"name": "crate", "center": (2.0, 3.7), "size": (1.0, 0.6)}
    _, report = _result(_rooms(0.9, furniture=[crate]), suggest=True)
    changes = report["changes"]
    assert [c["kind"] for c in changes["needed"]] == ["move"] and changes["after"]["needed"]["far room"] != "blocked"
    move = changes["needed"][0]
    assert 0 < abs(move["right_m"]) + abs(move["up_m"]) <= 1.0


def test_fixed_furniture_is_never_moved():
    crate = {"name": "crate", "center": (2.0, 3.7), "size": (3.8, 0.6), "movable": False}
    _, report = _result(_rooms(furniture=[crate]), suggest=True)
    assert report["changes"]["never"] == ["far room"] and report["changes"]["needed"] == []


def test_door_that_cannot_be_widened_is_not_suggested():
    assert not [c for c in hm.possible_changes(_rooms(0.64, wall_length=0.75), hm.ChairSize()) if c["kind"] == "widen"]


@pytest.mark.parametrize("chair", [{}, {"width": 0.76, "length": 1.08}, {"width": 0.58, "length": 0.88, "drive": "middle"}])
def test_suggestions_for_the_sample_home_do_what_they_promise(chair):
    size = hm.ChairSize(**chair)
    changes = hm.check(hm.Home.model_validate(SAMPLE), size)["changes"]
    for label in ("needed", "all"):
        again = hm.check(hm.Home.model_validate(changes[f"home_after_{label}"]), size, suggest=False)
        assert {p["name"]: p["result"] for p in again["places"]} == changes["after"][label]
    assert "blocked" not in changes["after"]["needed"].values()
    # None of the needed changes can be left out
    checker = hm.Checker(hm.Home.model_validate(SAMPLE), size)
    for c in changes["needed"]:
        rest = hm.apply_changes(checker.home, [x for x in changes["needed"] if x is not c])
        assert len(checker.reached("tight", rest)) < len(checker.home.places)


def test_routes_never_touch_anything_in_the_physics_model():
    pytest.importorskip("mujoco")
    from scripts.validate_home_check import chair_size, random_home, replay
    import numpy as np
    checked = 0
    for i, chair in enumerate(("compact", "standard", "wide")):
        home = random_home(np.random.default_rng([9, i]))
        home = hm.Home.model_validate(hm.check(home, chair_size(chair))["changes"]["home_after_needed"])
        poses, touching = replay(home, chair, [p["route"] for p in hm.check(home, chair_size(chair), suggest=False)["places"]])
        assert touching == 0
        checked += poses
    assert checked > 100


# --- API -----------------------------------------------------------------------------------------------
def _post(**changes):
    return client.post("/api/home/check", json={"home": SAMPLE, **changes})


def test_api_check_and_sample():
    assert client.get("/api/home/sample").json() == SAMPLE
    body = _post(region="UK").json()
    assert len(body["places"]) == 4 and body["changes"] is None and body["guidance"]["door_width_m"] == 0.8
    assert body["world"]["wall_parts"] and body["drive_chair"] == "standard"
    assert _post(chair={"width": 0.7, "length": 1.0}).json()["drive_chair"] == "wide"


def _broken(edit):
    plan = copy.deepcopy(SAMPLE)
    edit(plan)
    return plan


@pytest.mark.parametrize("edit,words", [
    (lambda h: h["furniture"][0].update(name="bed"), "two things are called 'bed'"),
    (lambda h: h["walls"][0].update(end=[7, 1]), "straight"),
    (lambda h: h["walls"][0]["doors"][0].update(at=6.5), "does not fit"),
    (lambda h: h["places"][0].update(at=[90, 0]), "outside the home"),
    (lambda h: h.update(places=[]), "at least 1"),
    (lambda h: h["walls"][1].update(end=[7, 700]), "larger than 20 m"),
])
def test_bad_plans_get_one_plain_sentence(edit, words):
    r = client.post("/api/home/check", json={"home": _broken(edit)})
    assert r.status_code == 422 and words in r.json()["detail"]


def test_blocked_start_is_reported():
    r = client.post("/api/home/check", json={"home": _broken(lambda h: h.update(start=[6.4, 1.6])), "suggest": True}).json()
    assert r["start_free"] is False and r["changes"] is None


def test_plan_can_be_driven_live_and_names_cannot_change_the_physics_model():
    pytest.importorskip("mujoco")
    plan = _broken(lambda h: h["furniture"][0].update(name='x"/><include file="secret.xml"/>'))
    with client.websocket_connect("/api/live") as ws:
        ws.send_json({"home": plan, "place": "by the kitchen"})
        first = ws.receive_json()
    assert "error" not in first and first["goal"] == [2.6, 1.25] and first["touches"] == 0
