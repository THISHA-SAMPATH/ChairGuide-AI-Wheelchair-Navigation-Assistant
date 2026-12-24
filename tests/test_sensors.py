"""Virtual LiDAR and depth camera: range accuracy, blind spots, faults, door widths and repeatability."""
import math

import numpy as np
import pytest

pytest.importorskip("mujoco", reason="install requirements-sim.txt for the sensor tests")

from backend import physics3d as p3, sensors as sn, worlds as wd
from scripts.validate_sensors import distance_to_solid, evaluate, is_real_gap, summarise

LIDAR, CAMERA = sn.LidarSpec(), sn.CameraSpec()


def _chair(boxes=(), walls=(), **chair):
    world = wd.World.model_validate({"id": "t", "label": "", "description": "", "bounds": [-9, -9, 9, 9],
                                     "start": {"x": 0, "y": 0}, "route": [[0, 1]],
                                     "boxes": list(boxes), "walls": list(walls)})
    return p3.Chair3D(world_xml=wd.geometry_xml(world, 0.9), **chair)


def _box(name, center, size, **kw):
    return {"name": name, "center": center, "size": size, **kw}


@pytest.mark.parametrize("spec", [LIDAR, CAMERA])
def test_distance_to_a_wall_is_right(spec):
    scan = sn.VirtualSensor(_chair([_box("wall", [0, 3.05], [6, 0.1, 2.4])]), spec, 1).read()
    ahead = sn.obstacle_outline(scan)
    middle = ahead[np.abs(ahead[:, 0]) < 0.5]
    assert np.median(middle[:, 1]) == pytest.approx(3.0, abs=0.06)


def test_nothing_behind_the_chair_is_seen():
    scan = sn.VirtualSensor(_chair([_box("behind", [0, -1.5], [2, 0.2, 1.5])]), LIDAR, 1).read()
    assert len(sn.obstacle_outline(scan)) == 0


@pytest.mark.parametrize("spec", [LIDAR, CAMERA])
def test_glass_is_solid_but_invisible(spec):
    glass = lambda on: _chair([_box("pane", [0, 2], [2, 0.05, 1.5], glass=on)])
    assert len(sn.obstacle_outline(sn.VirtualSensor(glass(True), spec, 1).read())) == 0
    assert len(sn.obstacle_outline(sn.VirtualSensor(glass(False), spec, 1).read())) > 20


def test_moving_people_are_seen():
    world = wd.load_worlds()["office_corridor"]
    sim = p3.Chair3D(start=(1.15, 2.0, 0.0), world_xml=wd.geometry_xml(world, 0.9))
    sim.set_mocap("person:person walking", 1.15, 4.0)
    sim.step(0, 0)
    ahead = sn.obstacle_outline(sn.VirtualSensor(sim, LIDAR, 1).read())
    assert np.any((np.abs(ahead[:, 0]) < 0.15) & (np.abs(ahead[:, 1] - 1.78) < 0.1))


@pytest.mark.parametrize("fault, sensor, problem", [
    ("lidar_dead", LIDAR, "no signal"), ("lidar_dirty", LIDAR, "view blocked"), ("lidar_frozen", LIDAR, "frozen"),
    ("camera_dead", CAMERA, "no signal"), ("camera_noisy", CAMERA, "too noisy")])
def test_each_fault_is_noticed_and_health_is_not_a_false_alarm(fault, sensor, problem):
    device = sn.VirtualSensor(_chair([_box("wall", [0, 3], [8, 0.1, 2.4])]), sensor, 2)
    assert device.read().problems == [] and device.read().problems == []
    assert problem in device.read(fault).problems


def test_partly_hidden_door_is_not_measured():
    wall = {"name": "w", "start": [-3, 3], "end": [3, 3], "doors": [{"name": "d", "at": 2.55, "width": 0.9}]}
    sensor = sn.VirtualSensor(_chair(walls=[wall]), LIDAR, 1)
    sensor.dirt_centre = math.atan2(0.45, 2.5)          # dirt covers the right edge of the door
    assert len(sn.detect_openings(sensor.read())) == 1
    assert sn.detect_openings(sensor.read("lidar_dirty")) == []


def test_door_width_accuracy_in_random_rooms():
    rows = [r for r in evaluate(60, seed=77) if r["fault"] == "none"]
    for sensor in ("lidar", "camera"):
        s = summarise([r for r in rows if r["sensor"] == sensor])
        assert s["door_found_rate"] > 0.8 and s["width_error_median_cm"] < 1.5 and s["width_error_p95_cm"] < 6
        assert s["imaginary_openings_per_reading"] < 0.05 and s["fault_reported_rate"] < 0.05


def test_benchmark_gap_check():
    world = wd.World.model_validate({"id": "t", "label": "", "description": "", "bounds": [-9, -9, 9, 9],
        "start": {"x": 0, "y": 0}, "route": [[0, 1]],
        "boxes": [_box("a", [-1, 0], [1, 1, 1]), _box("b", [1, 0], [1, 1, 1])]})
    assert distance_to_solid(world, (0, 0)) == pytest.approx(0.5)
    assert is_real_gap(world, [(-0.5, 0), (0.5, 0)])
    assert not is_real_gap(world, [(-0.5, 0), (1.4, 0)]) and not is_real_gap(world, [(-0.5, 3), (0.5, 3)])


def test_run_reports_door_widths_and_repeats_exactly():
    lift = wd.load_worlds()["lift"]
    a, b = (wd.run_world(lift, seed=5)["sensors"] for _ in range(2))
    assert a == b
    door = a["doors"][0]
    assert door["lidar_width"] == pytest.approx(0.9, abs=0.03) and door["camera_width"] == pytest.approx(0.9, abs=0.03)


def test_fault_starts_later_and_does_not_change_the_drive():
    lift = wd.load_worlds()["lift"]
    good, bad = wd.run_world(lift, seed=5), wd.run_world(lift, seed=5, sensor_fault="lidar_dead")
    assert good["frames"] == bad["frames"]               # sensors do not steer yet
    for r in bad["sensors"]["readings"]:
        assert r["problems"]["lidar"] == (["no signal"] if r["t"] >= wd.FAULT_STARTS_S else [])
    with pytest.raises(ValueError):
        wd.run_world(lift, sensor_fault="gremlins")
