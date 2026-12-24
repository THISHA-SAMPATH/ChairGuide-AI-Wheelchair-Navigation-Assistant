"""3D chair physics: agreement with hand calculations and believable behaviour outside them."""
import math

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("mujoco", reason="install requirements-sim.txt for the 3D physics tests")

import backend.main as main
from backend import core, physics3d as p3

client = TestClient(main.app)


@pytest.mark.parametrize("chair", list(p3.CHAIRS))
@pytest.mark.parametrize("maneuver", p3.MANEUVERS)
def test_matches_hand_calculations(chair, maneuver):
    r = p3.run_maneuver(maneuver, chair)
    assert r["checks"] and all(c["error_pct"] < 3.0 for c in r["checks"]), r["checks"]
    assert r["summary"]["stopped"] and not r["summary"]["tipped"]


@pytest.mark.parametrize("chair", list(p3.CHAIRS))
def test_model_has_the_declared_mass(chair):
    sim = p3.Chair3D(chair)
    assert sim.model.body("chair").subtreemass[0] == pytest.approx(p3.CHAIRS[chair].total_mass)


def test_standard_chair_uses_the_shared_dimensions():
    s = p3.CHAIRS["standard"]
    assert (s.width, s.length, s.track) == (core.CHAIR_WIDTH_M, core.CHAIR_LENGTH_M, core.WHEELBASE_M)


def test_positive_yaw_turns_right_and_mirrors_left():
    right = p3.run_maneuver("turn", yaw_rate=0.6)["states"][100]
    left = p3.run_maneuver("turn", yaw_rate=-0.6)["states"][100]
    assert right["heading_rad"] > 0 and right["x"] > 0
    assert left["x"] == pytest.approx(-right["x"], abs=0.01)


def test_casters_swing_round_when_turning():
    s = p3.run_maneuver("turn", yaw_rate=0.6)["states"][150]
    assert s["caster_left_deg"] > 5 and s["caster_right_deg"] > 5


@pytest.mark.parametrize("friction", [0.3, 0.1])
def test_slippery_floor_stop_cannot_beat_the_friction_limit(friction):
    v = 1.2
    dry = p3.run_maneuver("straight_stop", speed_mps=v)["checks"][-1]["measured"]
    wet = p3.run_maneuver("straight_stop", speed_mps=v, friction=friction)["checks"][-1]["measured"]
    assert wet > dry and wet >= v ** 2 / (2 * friction * p3.GRAVITY)


@pytest.mark.parametrize("slope", [8.0, -8.0])
def test_parking_brake_holds_on_a_ramp(slope):
    sim = p3.Chair3D(slope_deg=slope)
    start = sim.state()["axle_y"]
    for _ in range(250):
        end = sim.step(0.0, 0.0)
    assert abs(end["axle_y"] - start) < 0.005


def test_steep_ramp_exceeds_the_motors():
    r = p3.run_maneuver("straight_stop", slope_deg=15.0)
    assert r["checks"][0]["measured"] < 0.9 * r["checks"][0]["expected"]


def test_runs_repeat_exactly():
    assert p3.run_maneuver("turn")["states"] == p3.run_maneuver("turn")["states"]


def test_api_returns_playback_frames():
    r = client.post("/api/physics/maneuver", json={"maneuver": "turn", "chair": "wide"})
    assert r.status_code == 200
    body = r.json()
    assert body["frames"][0]["t"] == 0 and body["frames"][-1]["t"] == body["summary"]["duration_s"]
    assert all(math.isfinite(v) for f in body["frames"] for v in f.values())


def test_api_rejects_bad_input_and_explains_missing_engine(monkeypatch):
    assert client.post("/api/physics/maneuver", json={"speed_mps": 9}).status_code == 422
    assert client.post("/api/physics/maneuver", json={"maneuver": "spin", "yaw_rate": 0}).status_code == 422
    monkeypatch.setattr(p3, "AVAILABLE", False)
    r = client.post("/api/physics/maneuver", json={})
    assert r.status_code == 503 and "requirements-sim.txt" in r.json()["detail"]
