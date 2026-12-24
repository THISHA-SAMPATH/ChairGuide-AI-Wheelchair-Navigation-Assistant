"""3D worlds: file loading, geometry, exact repeatability and contact detection."""
import json
import math

import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend import physics3d, worlds as W

client = TestClient(main.app)
WORLDS = W.load_worlds()
STATIC = [k for k, w in WORLDS.items() if not w.people]
needs_physics = pytest.mark.skipif(not physics3d.AVAILABLE, reason="install requirements-sim.txt")


def _world(**changes):
    return W.World.model_validate({"id": "test", "label": "t", "description": "t", "bounds": [-5, -5, 5, 5],
                                   "start": {"x": 0, "y": 0}, "route": [[0, 3]], **changes})


def test_required_kinds_of_world_exist():
    assert {"apartment", "office_corridor", "ramp_entrance", "cafe_table", "lift"} <= set(WORLDS)
    assert WORLDS["office_corridor"].people and WORLDS["ramp_entrance"].ramps


def test_ramp_is_no_steeper_than_one_in_twelve():
    assert WORLDS["ramp_entrance"].ramps[0].slope_deg <= math.degrees(math.atan(1 / 12)) + 1e-6


def test_doors_cut_the_right_gap_in_a_wall():
    wall = W.Wall(name="w", start=(0, 0), end=(4, 0), doors=[{"name": "d", "at": 1.0, "width": 0.9}])
    (a, b), (c, d) = wall.solid_parts()
    assert (a, d) == ((0, 0), (4, 0)) and c[0] - b[0] == pytest.approx(0.9)


@pytest.mark.parametrize("bad", [
    {"colour": "red"}, {"route": [[0, 99]]}, {"id": "../etc"},
    {"walls": [{"name": "w", "start": [0, 0], "end": [1, 0], "doors": [{"name": "d", "at": 0.5, "width": 0.9}]}]},
    {"boxes": [{"name": "a", "center": [2, 2], "size": [1, 1, 1]}] * 2}])
def test_invalid_worlds_are_rejected(bad):
    with pytest.raises(ValueError):
        _world(**bad)


def test_file_name_must_match_id(tmp_path):
    (tmp_path / "other.json").write_text(json.dumps(_world().model_dump()))
    with pytest.raises(ValueError, match="match the file name"):
        W.load_worlds(tmp_path)


@needs_physics
@pytest.mark.parametrize("chair", list(physics3d.CHAIRS))
@pytest.mark.parametrize("world_id", STATIC)
def test_every_chair_completes_the_static_worlds(world_id, chair):
    r = W.run_world(WORLDS[world_id], chair, seed=7)
    assert r["outcome"] == "arrived", r["contact"]
    end, goal = r["frames"][-1], WORLDS[world_id].route[-1]
    assert math.dist((end["axle_x"], end["axle_y"]), goal) < 0.08


@needs_physics
def test_ramp_lifts_the_chair_to_porch_height():
    end = W.run_world(WORLDS["ramp_entrance"])["frames"][-1]
    assert end["z"] == pytest.approx(0.30, abs=0.01)


@needs_physics
def test_same_seed_repeats_exactly_and_other_seeds_differ():
    run = lambda seed: W.run_world(WORLDS["office_corridor"], seed=seed, max_time_s=4)["frames"]
    assert run(3) == run(3)
    assert run(3) != run(4)


@needs_physics
@pytest.mark.parametrize("offset, touches", [(0.30, True), (0.40, False)])
def test_contact_uses_the_full_chair_width(offset, touches):
    """The standard chair is 0.325 m to each side, wider than its frame."""
    post = {"name": "post", "center": [offset + 0.05, 1.6], "size": [0.1, 0.1, 1.0]}
    world = _world(boxes=[post], route=[[0, 3]])
    r = W.run_world(world, "standard", seed=1)
    assert (r["outcome"] == "contact") == touches
    if touches:
        assert r["contact"]["object"] == "post"


@needs_physics
def test_person_in_the_way_is_reported():
    world = _world(people=[{"name": "visitor", "path": [[-0.05, 2], [0.05, 2]], "speed_mps": 0.1}])
    r = W.run_world(world)
    assert r["outcome"] == "contact" and r["contact"]["object"] == "visitor"


def test_api_lists_worlds_and_rejects_unknown_ones():
    listed = client.get("/api/worlds").json()["worlds"]
    assert {w["id"] for w in listed} == set(WORLDS)
    assert client.post("/api/worlds/run", json={"world_id": "../../.env"}).status_code == 404


@needs_physics
def test_api_runs_a_world():
    r = client.post("/api/worlds/run", json={"world_id": "lift", "chair": "wide", "seed": 5})
    assert r.status_code == 200 and r.json()["outcome"] == "arrived"
