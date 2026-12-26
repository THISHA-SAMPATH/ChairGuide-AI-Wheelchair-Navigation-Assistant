"""Assisted driving: obstacle map, position correction, people tracking, manual override and the final safety check."""
import math

import numpy as np
import pytest

pytest.importorskip("mujoco", reason="install requirements-sim.txt for the assisted driving tests")

from fastapi.testclient import TestClient

from backend import assist, navigation as nav, physics3d as p3, sensors as sn, worlds as wd
from backend.main import app
from scripts.evaluate_assist import interval, random_room, result_of


def _world(boxes=(), walls=(), ramps=()):
    return wd.World.model_validate({"id": "t", "label": "", "description": "", "bounds": [-9, -9, 9, 9],
                                    "start": {"x": 0, "y": 0}, "route": [[0, 1]],
                                    "boxes": list(boxes), "walls": list(walls), "ramps": list(ramps)})


def _box(name, center, size, **kw):
    return {"name": name, "center": center, "size": size, **kw}


WALL_AHEAD = [_box("wall", [0, 3.05], [6, 0.1, 2.4])]


class Rig:
    """The real chair model, sensors and copilot, driven by a joystick function instead of the driver model."""

    def __init__(self, world, goal=(0.0, 6.0), start=(0.0, 0.0, 0.0), speed=0.8, odometry_seed=1, sides=False):
        self.sim = p3.Chair3D(start=start, world_xml=wd.geometry_xml(world, 0.9))
        s = self.state = self.sim.state()
        pose = (s["axle_x"], s["axle_y"], s["heading_rad"])
        self.pilot = assist.Copilot(self.sim.spec, pose, goal, speed, sides)
        self.odometry = nav.Odometry(*pose, np.random.default_rng(odometry_seed))
        self.sensors = {"lidar": sn.VirtualSensor(self.sim, sn.LidarSpec(), 1),
                        "camera": sn.VirtualSensor(self.sim, sn.CameraSpec(), 1)}
        self.side_names = assist.SIDES if sides else ()
        self.sensors.update({n: sn.VirtualSensor(self.sim, sn.SideSpec(side=k), 1) for n, k in zip(assist.SIDES, (-1, 1))})
        self.pending, self.outputs, self.states, self.hit = [], [], [], None

    def run(self, seconds, user, override=False, fault="none"):
        for _ in range(round(seconds / p3.CONTROL_DT)):
            step, t = len(self.outputs), self.state["t"]
            if step % 5 == 0:
                names = ("lidar", "camera") if step % 10 == 0 else ("lidar",)
                names += self.side_names
                self.pending.append((step + 5, {n: self.sensors[n].read(fault) for n in names}, self.odometry.pose, t))
            while self.pending and self.pending[0][0] <= step:
                self.pilot.sense(*self.pending.pop(0)[1:])
            out = self.pilot.command(self.odometry.pose, user, t, override)
            self.state = self.sim.step(out.v, out.omega)
            self.odometry.update(self.state["v"], self.state["omega"], p3.CONTROL_DT)
            self.outputs.append(out)
            self.states.append(self.state)
            self.hit = self.hit or self.sim.obstacle_contact()
        return self


def _obstacles(world, start=(0.0, 0.0, 0.0), floor_height=0.0):
    sim = p3.Chair3D(start=start, world_xml=wd.geometry_xml(world, 0.9), floor_height=floor_height)
    scan = sn.VirtualSensor(sim, sn.LidarSpec(), 1).read()
    return scan.points[nav.split_ground(scan, camera=False)]


# --- Reading the floor --------------------------------------------------------------------------------
def test_gentle_ramp_is_floor_but_steep_one_is_not():
    ramp = lambda rise: _world(ramps=[{"name": "r", "start": [0, 1.5], "end": [0, 5.1], "width": 4, "rise": rise}])
    ahead = lambda p: ((np.abs(p[:, 0]) < 1.5) & (p[:, 1] < 4)).sum()
    assert ahead(_obstacles(ramp(0.30))) <= 3        # 1:12
    assert ahead(_obstacles(ramp(1.0))) > 50         # 1:3.6


def test_low_box_and_drop_are_obstacles():
    low = _obstacles(_world([_box("stool", [0, 1.6], [0.6, 0.6, 0.2])]))
    assert ((np.abs(low[:, 0]) < 0.4) & (np.abs(low[:, 1] - 1.3) < 0.15)).sum() > 5
    porch = _world([_box("porch", [0, 0], [6, 2.6, 0.3], drivable=True)])
    assert ((np.abs(_obstacles(porch, floor_height=0.3)[:, 0]) < 1.0)).sum() > 20


# --- Map, position and route ----------------------------------------------------------------------------
def test_map_forgets_something_that_has_gone():
    grid = nav.ObstacleMap(0, 0)
    spot = np.array([[0.02, 2.0]])
    for _ in range(4):
        grid.add("body", spot)
    assert len(grid.near("body", 0, 2, 0.5)) == 1
    for _ in range(8):
        grid.clear(np.zeros(2), np.array([[0.0, 1.0]]), np.array([4.0]), np.zeros((0, 2)))
    assert len(grid.near("body", 0, 2, 0.5)) == 0


@pytest.mark.parametrize("speed_scale, drifted, left", [
    (1.04, 0.05, 0.04),      # twice the usual error of the wheel sensors
    (1.08, 0.08, 0.06),      # four times: larger corrections are held back, because they may hide a faulty sensor
])
def test_scan_matching_removes_odometry_drift(speed_scale, drifted, left):
    room = _world(WALL_AHEAD + [_box("left", [-1.5, 1], [0.1, 6, 2.4]), _box("shelf", [1.4, 1.8], [0.5, 0.5, 1.5])])
    rig = Rig(room)
    rig.odometry.speed_scale, rig.odometry.yaw_scale = speed_scale, 1.03
    rig.run(4.0, (0.4, 0.0))
    error = lambda pose: math.dist(pose[:2], (rig.state["axle_x"], rig.state["axle_y"]))
    assert error(rig.odometry.pose) > drifted
    assert error(rig.pilot.place.correct(rig.odometry.pose)) < left


def _mapped_door(width):
    grid = nav.ObstacleMap(0, 0)
    xs = np.concatenate([np.arange(-11.9, -width / 2, 0.02), np.arange(width / 2, 11.9, 0.02)])
    for y in (2.0, 2.1):
        for _ in range(3):
            grid.add("body", np.stack([xs, np.full(len(xs), y)], axis=1))
    return grid


def test_route_lines_up_with_a_narrow_door():
    grid = _mapped_door(0.82)
    route = nav.plan_lined_up(grid, grid.clearance(), (1.2, 0.0), (0.0, 4.0), 0.325)
    before = route[(route[:, 1] > 1.2) & (route[:, 1] < 2.3)]
    assert len(before) and np.abs(before[:, 0]).max() < 0.05


def test_no_route_through_a_door_narrower_than_the_chair():
    grid = _mapped_door(0.60)
    assert nav.plan_lined_up(grid, grid.clearance(), (0.0, 0.0), (0.0, 4.0), 0.325) is None


# --- People ---------------------------------------------------------------------------------------------
def _watch(positions):
    """Feed the tracker a person-shaped arc of points at each position, 10 Hz, in space seen empty before."""
    grid, tracker = nav.ObstacleMap(0, 0), nav.PeopleTracker()
    grid.seen_free[:] = 50
    for i, (x, y) in enumerate(positions):
        a = np.linspace(math.pi, 2 * math.pi, 12)
        points = np.stack([x + 0.22 * np.cos(a), y + 0.22 * np.sin(a)], axis=1)
        tracker.update(points, np.zeros(2), np.array([0.0, 1.0]), grid, i * 0.1)
    return tracker


def test_tracker_measures_walking_speed():
    (person,) = _watch([(-1 + 0.08 * i, 3.0) for i in range(15)]).moving()
    assert person.vx == pytest.approx(0.8, abs=0.1) and abs(person.vy) < 0.1


def test_person_who_stops_is_still_avoided():
    tracker = _watch([(-1 + 0.08 * i, 3.0) for i in range(12)] + [(-0.12, 3.0)] * 15)
    assert tracker.moving() == []
    (person,) = tracker.confirmed()
    assert math.dist(person.at(5.0), (-0.12, 3.0)) < 0.1


# --- The driver stays in charge ---------------------------------------------------------------------------
def test_chair_does_not_move_unless_the_driver_does():
    rig = Rig(_world()).run(2.0, (0.0, 0.0))
    assert math.dist((rig.state["x"], rig.state["y"]), (0, 0)) < 0.01


def test_copilot_never_drives_faster_than_the_driver():
    rig = Rig(_world(WALL_AHEAD)).run(4.0, (0.3, 0.2))
    assert max(o.v for o in rig.outputs) <= 0.3 + 1e-9


def test_override_hands_over_steering_at_once():
    rig = Rig(_world()).run(2.0, (0.5, 0.5))
    assert rig.outputs[-1].alpha > 0.0
    rig.run(0.5, (0.5, 0.5), override=True)
    first = rig.outputs[-25]
    assert (first.alpha, first.v, first.omega, first.status) == (0.0, 0.5, 0.5, "override")


def test_override_without_working_sensors_is_slow_in_every_direction():
    rig = Rig(_world()).run(1.0, (0.0, 0.0)).run(1.0, (0.0, 0.0), fault="lidar_dead")
    first = len(rig.outputs)
    rig.run(1.0, (1.0, 2.0), override=True, fault="lidar_dead")
    assert max(o.v for o in rig.outputs[first:]) == assist.OVERRIDE_CREEP_MPS
    assert max(o.omega for o in rig.outputs[first:]) == assist.OVERRIDE_CREEP_RAD_S


def test_driver_keeps_control_in_open_space():
    rig = Rig(_world(), goal=(3.0, 3.0)).run(4.0, (0.6, 0.0))      # driving away from the planned route
    assert rig.outputs[-1].status == "following driver" and rig.outputs[-1].alpha < 0.1


def test_stops_at_the_destination_even_if_the_driver_pushes_on():
    rig = Rig(_world(), goal=(0.0, 2.0)).run(6.0, (0.6, 0.0))
    assert rig.outputs[-1].status == "arrived"
    assert math.dist((rig.state["axle_x"], rig.state["axle_y"]), (0.0, 2.0)) < 0.35


# --- Safety check -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("speed, turn, override", [(0.8, 0.0, False), (1.0, 0.0, True), (0.8, 0.4, True), (0.6, -0.3, False)])
def test_stops_before_a_wall_whatever_the_driver_does(speed, turn, override):
    rig = Rig(_world(WALL_AHEAD), speed=speed).run(1.0, (0.0, 0.0)).run(4.0, (speed, turn), override)
    fast = [s for o, s in zip(rig.outputs, rig.states) if o.status != "override creep"]
    assert rig.hit is None or all(o.status == "override creep" for o in rig.outputs[-5:])
    assert min(3.0 - s["y"] - p3.CHAIRS["standard"].length / 2 * abs(math.cos(s["heading_rad"])) for s in fast) > 0.0


def test_override_past_the_safety_check_is_only_a_slow_creep():
    rig = Rig(_world(WALL_AHEAD)).run(1.0, (0.0, 0.0)).run(6.0, (0.8, 0.0), override=True)
    creeping = [o for o in rig.outputs if o.status == "override creep"]
    assert creeping and max(o.v for o in creeping) <= assist.OVERRIDE_CREEP_MPS


def test_dead_lidar_stops_the_chair_and_only_override_moves_it():
    rig = Rig(_world()).run(2.0, (0.6, 0.0))
    rig.run(2.0, (0.6, 0.0), fault="lidar_dead")
    assert rig.outputs[-1].status == "sensor fault" and abs(rig.state["v"]) < 0.01
    rig.run(1.0, (0.6, 0.0), override=True, fault="lidar_dead")
    assert 0 < rig.state["v"] <= assist.OVERRIDE_CREEP_MPS + 0.02


def test_dead_camera_slows_the_copilot_but_does_not_stop_it():
    rig = Rig(_world()).run(4.0, (0.8, 0.0), fault="camera_dead")
    assert 0 < rig.pilot.proposal[0] <= assist.CAMERA_FAULT_SPEED


def test_fast_turn_needs_room_to_stop():
    rig = Rig(_world()).run(1.0, (0.0, 0.0))
    pose = rig.pilot.place.correct(rig.odometry.pose)
    for _ in range(3):                               # a post beside the footrests, remembered but out of view
        rig.pilot.grid.add("body", np.array([[0.45, 0.35]]))
    rig.pilot._look_around(pose)
    assert rig.pilot._is_safe(pose, (0.0, -0.3), 1.0)
    assert not rig.pilot._is_safe(pose, (0.0, 1.5), 1.0)


# --- Whole runs ---------------------------------------------------------------------------------------------
def test_assisted_run_succeeds_where_the_driver_alone_hits_the_door_frame_and_repeats_exactly():
    lift = wd.load_worlds()["lift"]
    assert wd.run_world(lift, seed=1, mode="driver")["outcome"] == "contact"
    a, b = (wd.run_world(lift, seed=1, mode="assisted") for _ in range(2))
    assert a["outcome"] == "arrived" and a["contact"] is None
    assert a["frames"] == b["frames"] and a["sensors"] == b["sensors"]
    assert 0.0 < a["summary"]["mean_alpha"] <= 1.0


def test_person_who_gives_way_waits_for_the_chair():
    state = {"x": 0.0, "y": 0.0, "heading_rad": 0.0}
    assert wd.chair_gap((0.525, 0.0), state, p3.CHAIRS["standard"]) == pytest.approx(0.2)
    assert wd.chair_gap((0.0, 0.1), state, p3.CHAIRS["standard"]) == 0.0


def test_hand_tuned_controller_brakes_for_a_wall():
    world = _world(WALL_AHEAD)
    sim = p3.Chair3D(world_xml=wd.geometry_xml(world, 0.9), start=(0, 2.0, 0))
    old = assist.HandTuned(sim.spec, 0.8)
    s = sim.state()
    pose = (s["axle_x"], s["axle_y"], s["heading_rad"])
    old.sense({"lidar": sn.VirtualSensor(sim, sn.LidarSpec(), 1).read()}, pose, 0.0)
    assert old.command(pose, (0.8, 0.0), 0.0).v > 0
    assert old.command((pose[0], pose[1] + 0.3, pose[2]), (0.8, 0.0), 0.0).v == 0.0


def test_api_modes_and_limits():
    client = TestClient(app)
    body = {"world_id": "lift", "seed": 1, "mode": "assisted", "drift_deg": 8, "override": True}
    run = client.post("/api/worlds/run", json=body).json()
    assert run["mode"] == "assisted" and "timing_ms" not in run
    held = [f for f in run["frames"] if wd.OVERRIDE_WINDOW_S[0] + 0.1 < f["t"] < wd.OVERRIDE_WINDOW_S[1]]
    assert held and all(f["status"].startswith("override") and f["alpha"] == 0 or f["alpha"] == 1 for f in held)
    assert run["sensors"]["readings"][5]["plan"]
    for bad in ({"mode": "autopilot"}, {"drift_deg": 90}):
        assert client.post("/api/worlds/run", json={**body, **bad}).status_code == 422


# --- Benchmark helpers ----------------------------------------------------------------------------------------
def test_benchmark_counts_any_contact_while_moving_as_a_hit():
    contact = lambda **kw: {"outcome": "contact", "contact": {"object": "person", "speed_mps": 0.0, "turning_rad_s": 0.0, **kw}}
    assert result_of(contact(out_of_view=True)) == "walked_into"
    assert result_of(contact(out_of_view=True, speed_mps=0.2)) == "hit"
    assert result_of(contact(out_of_view=True, turning_rad_s=0.5)) == "hit"
    assert result_of(contact()) == "hit"                     # a wall is always the chair's doing
    assert interval(0, 50)[0] == 0 and 5 < interval(0, 50)[1] < 9
    assert random_room(np.random.default_rng(3), "people") == random_room(np.random.default_rng(3), "people")


@pytest.mark.parametrize("false_reading", [None, (-0.10, 0.62), (0.31, 0.2)])
def test_a_false_reading_inside_the_chair_does_not_hide_the_wall(false_reading):
    """Found in a simulated drive: the chair stood 4 cm from a wall, one noisy point appeared inside its outline, and
    turning into the wall then counted as "not getting any closer"."""
    spec = p3.CHAIRS["standard"]
    pilot = assist.Copilot(spec, (0.0, 0.0, 0.0), (0.0, 6.0), 0.6)
    front = spec.length / 2 - spec.axle_offset       # measured from the axle, where the chair's position is
    wall = np.stack([np.linspace(-1.0, 1.0, 81), np.full(81, front + 0.04)], axis=1)
    false_points = np.array([false_reading]) if false_reading else np.zeros((0, 2))
    pilot._near = (np.concatenate([wall, false_points]).astype(np.float32), np.zeros((0, 2), np.float32))
    pilot.grid.known[:] = True
    pose = (0.0, 0.0, 0.0)
    for command in ((0.15, 0.0), (0.15, 1.0), (0.0, 1.0), (0.0, -1.0), (0.21, 0.83)):
        assert not pilot._is_safe(pose, command, 0.0), command
    assert pilot._is_safe(pose, (0.0, 0.0), 0.0)     # standing still is always possible
    assert pilot._is_safe(pose, (-0.1, 0.0), 0.0, own_eyes=True)          # and so is backing away
