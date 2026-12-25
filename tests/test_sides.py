"""Side and rear scanners: what they see, and what the copilot does with it."""
import math

import numpy as np
import pytest

pytest.importorskip("mujoco", reason="install requirements-sim.txt for the side scanner tests")

from backend import assist, physics3d as p3, sensors as sn, worlds as wd
from scripts.evaluate_assist import result_of
from tests.test_assist import Rig, _box, _world


def _scan(world, side):
    sim = p3.Chair3D(world_xml=wd.geometry_xml(world, 0.9))
    return sn.VirtualSensor(sim, sn.SideSpec(side=side), 1).read()


# --- The scanners ------------------------------------------------------------------------------------
@pytest.mark.parametrize("angle", range(60, 301, 15))
def test_a_post_anywhere_beside_or_behind_is_seen(angle):
    a = math.radians(angle)
    x, y = 1.5 * math.sin(a), 1.5 * math.cos(a)
    points = np.concatenate([sn.obstacle_outline(_scan(_world([_box("post", [x, y], [0.3, 0.3, 1.5])]), side)) for side in (-1, 1)])
    assert len(points) >= 3 and np.hypot(*(points - (x, y)).T).max() < 0.35


def test_a_wall_touching_the_side_is_still_measured():
    wall = _world([_box("wall", [0.325 + 0.02 + 0.05, 0], [0.1, 4, 2.4])])
    scan = _scan(wall, 1)
    assert not scan.problems
    beside = scan.points[0, np.abs(scan.points[0, :, 1]) < 0.3, 0]
    assert float(np.nanmedian(beside)) == pytest.approx(0.345, abs=0.03)


def test_open_space_is_not_taken_for_a_frozen_scanner():
    sim = p3.Chair3D(world_xml=wd.geometry_xml(_world(), 0.9))
    scanner = sn.VirtualSensor(sim, sn.SideSpec(), 1)
    scanner.rng = np.random.default_rng(0)
    assert all(not scanner.read().problems for _ in range(200))
    assert scanner.read("sides_dead").problems == ["no signal"]


# --- Using them ----------------------------------------------------------------------------------------
def _person_from(side_x, y0, y1, speed):
    return wd.World.model_validate({
        "id": "t", "label": "", "description": "", "bounds": [-9, -9, 9, 12], "speed_mps": 0.5, "start": {"x": 0, "y": 0},
        "route": [[0, 7]], "people": [{"name": "person 0", "path": [[side_x, y0], [-side_x, y1]], "speed_mps": speed, "gives_way": False}],
        "walls": [{"name": "far", "start": [-4, 9], "end": [4, 9]}, {"name": "l", "start": [-4, -4], "end": [-4, 9]},
                  {"name": "r", "start": [4, -4], "end": [4, 9]}, {"name": "b", "start": [-4, -4], "end": [4, -4]}]})


@pytest.mark.parametrize("side_x, y0, y1, speed", [(3.0, 0.0, 2.2, 1.1), (-3.0, 0.0, 2.2, 1.1), (3.0, -1.5, 3.5, 1.0)])
def test_never_moving_when_someone_walks_in_from_the_side_or_back(side_x, y0, y1, speed):
    run = wd.run_world(_person_from(side_x, y0, y1, speed), seed=3, mode="assisted", drift_deg=2.0, max_time_s=20, keep_readings=False)
    assert result_of(run) != "hit", run["contact"]


def test_backing_up_stops_before_a_wall_behind():
    wall = _world([_box("wall", [0, -1.6], [6, 0.1, 2.4])])
    rig = Rig(wall, sides=True).run(1.0, (0.0, 0.0)).run(8.0, (-0.2, 0.0))
    assert rig.state["y"] < -0.5 and rig.hit is None and abs(rig.state["v"]) < 0.01


def test_a_low_stool_is_not_forgotten_when_only_the_side_scanners_could_look():
    rig = Rig(_world([_box("stool", [0.0, 1.6], [0.5, 0.4, 0.2])]), sides=True).run(1.5, (0.0, 0.0))
    before = len(rig.pilot.grid.near("low", 0.0, 1.5, 0.6))
    for _ in range(50):
        rig.pilot._use_sides([rig.sensors[n].read() for n in assist.SIDES], rig.odometry.pose, rig.state["t"])
    assert before > 0 and len(rig.pilot.grid.near("low", 0.0, 1.5, 0.6)) == before


def test_a_dead_side_scanner_slows_the_chair_but_does_not_stop_it():
    rig = Rig(_world(), sides=True).run(1.0, (0.6, 0.0)).run(5.0, (0.6, 0.0), fault="sides_dead")
    assert rig.pilot.problems["left"] == ["no signal"]
    assert 0.1 < rig.pilot.proposal[0] <= assist.CAMERA_FAULT_SPEED + 1e-9
    assert rig.outputs[-1].status not in assist.FAULTS


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_scanners_do_not_make_a_normal_door_look_too_narrow(seed):
    world = wd.World.model_validate({
        "id": "t", "label": "", "description": "", "bounds": [-9, -9, 9, 12], "speed_mps": 0.5, "start": {"x": 0.3, "y": 0},
        "route": [[0, 2.2], [0, 4.5], [0, 5]],
        "walls": [{"name": "w", "start": [-3, 3], "end": [3, 3], "doors": [{"name": "door", "at": 2.575, "width": 0.85}]}]})
    run = wd.run_world(world, seed=seed, mode="assisted", drift_deg=5.0, max_time_s=60, keep_readings=False)
    assert run["outcome"] == "arrived" and run["contact"] is None
