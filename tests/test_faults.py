"""Injected faults: the chair must notice them and stop, and must not see faults that are not there."""
import math
import typing

import numpy as np
import pytest

pytest.importorskip("mujoco", reason="install requirements-sim.txt for the fault tests")

from backend import assist, faults, navigation as nav, physics3d as p3, worlds as wd
from backend.main import WorldRunRequest
from scripts import stress_test as st
from tests.test_assist import WALL_AHEAD, Rig, _world


def _open_road(**options):
    """A long straight drive with something to see on both sides."""
    side = lambda x: {"name": f"side {x}", "center": [x, 4], "size": [0.1, 14, 2.4]}
    end = {"name": "end", "center": [0, 9], "size": [4, 0.1, 2.4]}
    world = wd.World.model_validate({"id": "t", "label": "", "description": "", "bounds": [-3, -3, 3, 11], "speed_mps": 0.5,
                                     "start": {"x": 0, "y": 0}, "route": [[0, 7]], "boxes": [side(-1.5), side(1.5), end]})
    return wd.run_world(world, seed=3, mode="assisted", drift_deg=4, keep_readings=False, **options)


# --- Choosing faults ----------------------------------------------------------------------------------
def test_fault_is_present_only_between_its_start_and_end():
    fault = faults.Fault("motor_dead", 2.0, 3.0)
    assert [fault.now(t) for t in (1.9, 2.0, 2.9, 3.0)] == ["none", "motor_dead", "motor_dead", "none"]
    assert fault.in_sensors(2.5) == "none" and faults.Fault("lidar_dead", 2.0).in_sensors(2.5) == "lidar_dead"
    with pytest.raises(ValueError):
        faults.Fault("gremlins")


def test_every_fault_can_be_chosen_through_the_api():
    assert set(typing.get_args(WorldRunRequest.model_fields["sensor_fault"].annotation)) == set(faults.KINDS)


# --- Noticing them ------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind, within_s", [
    ("lidar_silent", 1.0), ("lidar_late", 1.0), ("odometry_stuck", 1.0), ("odometry_drift", 3.0),
    ("motor_dead", 5.0),     # driving straight on, the other motor still does most of the work, so it shows late
])
def test_chair_notices_the_fault_and_stops(kind, within_s):
    run = _open_road(sensor_fault=faults.Fault(kind, 3.0), max_time_s=10)
    status = next(f for f in run["frames"] if f.get("status") in assist.FAULTS)
    assert 3.0 <= status["t"] < 3.0 + within_s
    assert run["contact"] is None and abs(run["frames"][-1]["v"]) < 0.02


def test_no_fault_is_reported_on_a_normal_drive():
    run = _open_road(max_time_s=30)
    assert run["outcome"] == "arrived" and not {f.get("status") for f in run["frames"]} & set(assist.FAULTS)


def test_letting_go_of_the_joystick_clears_a_drive_fault():
    rig = Rig(_world(WALL_AHEAD)).run(0.5, (0.3, 0.0))
    rig.pilot.drive_fault = True
    assert rig.run(0.5, (0.3, 0.0)).outputs[-1].status == assist.DRIVE_FAULT
    assert rig.run(assist.HANDS_OFF_RESET_S + 0.2, (0.0, 0.0)).outputs[-1].status != assist.DRIVE_FAULT


def test_numbers_that_are_not_finite_never_reach_the_motors():
    rig = Rig(_world(WALL_AHEAD)).run(0.5, (0.3, 0.0))
    for pose, user in (((math.nan, 0, 0), (0.3, 0.0)), (rig.odometry.pose, (math.nan, math.inf))):
        out = rig.pilot.command(pose, user, rig.state["t"])
        assert out.v == 0 and math.isfinite(out.omega)


# --- Map noise ----------------------------------------------------------------------------------------
def test_stray_readings_do_not_narrow_a_doorway():
    grid = nav.ObstacleMap(0, 0)
    edge, stray = np.array([[0.42, 1.02], [0.47, 1.02], [0.52, 1.02]]), np.array([[0.37, 1.02]])
    through = np.array([[0.37, 1.02]]) / np.hypot(0.37, 1.02)          # a ray that passes just inside the edge
    for scan in range(30):
        hits = np.concatenate([edge, stray]) if scan % 8 == 0 else edge
        grid.clear(np.zeros(2), through, np.array([1.05 if scan % 8 == 0 else 3.0]), hits)
        grid.add("body", hits)
    assert grid.score["body"][grid.cells(stray)][0] >= 4                # it was remembered
    assert grid.near("body", 0.4, 1.0, 0.3)[:, 0].min() > 0.40         # but does not count as solid


def test_things_out_of_view_are_not_mistaken_for_noise():
    grid = nav.ObstacleMap(0, 0)
    seen, hidden = np.array([[0.42, 1.02]]), np.array([[0.37, 1.02]])
    grid.clear(np.zeros(2), np.zeros((0, 2)), np.zeros(0), np.concatenate([seen, hidden]))
    grid.add("body", np.concatenate([seen, hidden]), gain=4)
    for _ in range(50):                                                 # only its neighbour is still in view
        grid.clear(np.zeros(2), np.zeros((0, 2)), np.zeros(0), seen)
    assert len(grid.near("body", 0.4, 1.0, 0.3)) == 2


# --- The stress test itself ---------------------------------------------------------------------------
def test_scenarios_follow_from_their_seed_and_number():
    same, again, other = st.scenario(7, 13), st.scenario(7, 13), st.scenario(8, 13)
    assert same == again and same != other
    assert same["fault"].kind != "none" and st.scenario(7, 12)["fault"].kind == "none"
    assert {st.scenario(7, 2 * k + 1)["fault"].kind for k in range(len(st.FAULT_KINDS)) if st.KINDS[k % 5] != "home"} <= set(st.FAULT_KINDS)


def _row(index, result="arrived", fault="none", **more):
    person = {"object": "person 0", "speed_mps": 0.3, "t": 4.0}
    return {"index": index, "kind": "doorway", "chair": "wide", "fault": fault, "result": result, "finite": True,
            "false_alarm_s": 0.0, "fault_happened": True, "contact": person if result == "hit" else None, **more}


def test_check_fails_on_too_many_hits_or_a_tipped_chair():
    good = [_row(i) for i in range(20)]
    assert st.broken_limits(st.summary_of(good, 1)) == []
    report = lambda hits, **more: st.broken_limits(st.summary_of(good + [_row(20 + i, "hit", **more) for i in range(hits)], 1))
    assert report(2) == []                       # could be bad luck in so few runs
    assert len(report(8)) == 1 and "hit something" in report(8)[0]
    wall = report(4, contact={"object": "front", "speed_mps": 0.3, "t": 4.0})
    assert len(wall) == 1 and "walls or furniture" in wall[0]
    assert st.kind_of_hit(_row(0, "hit")) == "person in view"
    assert "tipped" in st.broken_limits(st.summary_of(good + [_row(20, "tipped")], 1))[0]
    assert "arrived" in st.broken_limits(st.summary_of([_row(i, "stopped") for i in range(5)], 1))[0]


def test_interrupted_stress_test_goes_on_where_it_stopped(tmp_path, monkeypatch):
    part = tmp_path / "part.jsonl"
    part.write_text('{"index": 0, "result": "arrived"}\n', encoding="utf-8")
    monkeypatch.setattr(st, "ProcessPoolExecutor", lambda *_: pytest.fail("nothing was left to run"))
    assert st.drive_all([(1, 0)], 2, part) == [{"index": 0, "result": "arrived"}]
