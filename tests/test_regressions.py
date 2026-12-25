"""Regression tests for the safety, security and API-contract bugs fixed after the project audit."""
import json
import math

import numpy as np
import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend import core, nebius_client as nc, perception, privacy_scrubber as ps, simulation as sim
from scripts.export_web_fixtures import FIXTURE_PATH, collect

client = TestClient(main.app, raise_server_exceptions=False)


# --- Security ---------------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/..%2f..%2f.env", "/..%5c..%5c.env", "/%2e%2e/%2e%2e/.env",
                                  "/..%2fdist-private%2fsecret.txt"])
def test_web_server_never_serves_files_outside_the_build(tmp_path, monkeypatch, path):
    dist = tmp_path / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("INDEX")
    (dist / "favicon.svg").write_text("ICON")
    (tmp_path / ".env").write_text("SECRET")
    (tmp_path / "web" / "dist-private").mkdir()
    (tmp_path / "web" / "dist-private" / "secret.txt").write_text("SECRET")
    monkeypatch.setattr(main, "WEB_DIST", dist)
    assert "SECRET" not in client.get(path).text
    assert client.get("/favicon.svg").text == "ICON"
    assert client.get("/some/page").text == "INDEX"


def test_absolute_path_is_not_served(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET")
    monkeypatch.setattr(main, "WEB_DIST", dist)
    assert "SECRET" not in client.get("/" + secret.as_posix()).text


# --- Fail-safe core ---------------------------------------------------------------------------
def test_invalid_readings_fail_safe():
    assert core.aeb_required(0.8, math.nan)
    assert core.compute_alpha(math.nan, 1.0) == 1.0
    assert core.clamp(math.nan, 0.2, 1.0) == 0.2


def test_braking_sees_the_full_chair_width():
    room = perception.build_room(1.4)
    # small object 0.28 m to the side: inside the chair's width, outside the old +/-6 degree cone
    room.segments = np.vstack([room.segments, [(0.25, 1.6, 0.31, 1.6)]])
    scan = perception.lidar_scan(room, 0.0, 0.5, 0.0, n_rays=181)
    assert perception.front_range(scan) > 3.0
    distance, on_wall = perception.path_ahead(scan, perception.detect_gap(scan, 0.5))
    assert distance == pytest.approx(1.6 - 0.5 - core.CHAIR_LENGTH_M / 2, abs=0.02)
    assert not on_wall


def test_lost_lidar_stops_the_chair():
    r = sim.run("waylo", drift_deg=20, lidar_dropout_prob=1.0)
    assert r["summary"]["sensor_fault"] and not r["summary"]["collision"]
    assert r["v"][-1] == 0.0


def test_speed_changes_respect_the_deceleration_limit():
    r = sim.run("waylo", scenario_id="table_docking")
    assert r["summary"]["aeb_triggered"] and not r["summary"]["collision"]
    assert np.diff(r["v"]).min() >= -core.MAX_DECEL_MPS2 * sim.DT - 1e-9


def test_moving_obstacle_collisions_stay_rare():
    speeds = np.linspace(0.6, 1.2, 12)
    hits = sum(sim.run("waylo", scenario_id="dynamic_obstacle", drift_deg=(-1) ** i * 12,
                       speed_mps=float(v), seed=i)["summary"]["collision"] for i, v in enumerate(speeds))
    assert hits <= 2


# --- API ----------------------------------------------------------------------------------------
def test_forward_sensor_triggers_a_stop():
    r = client.post("/api/spatial/analyze", json={"forward_sensor_dist": 0.05}).json()
    assert r["emergency_stop"] and r["arbitration_alpha"] == 1.0 and r["recommended_velocity"] == "0.0 m/s"
    assert not client.post("/api/spatial/analyze", json={"forward_sensor_dist": 5.0}).json()["emergency_stop"]


@pytest.mark.parametrize("distance", [0.3, 0.40, 0.43, 0.6])
def test_blend_brakes_exactly_when_core_does(distance):
    r = client.post("/api/kinematics/blend", json={"user_linear_vel": 0.9, "obstacle_distance_m": distance}).json()
    assert r["is_emergency_stop"] == core.aeb_required(0.9, distance)


def test_steering_right_drives_the_left_wheel_faster():
    r = client.post("/api/kinematics/blend", json={"user_steering_deg": 10}).json()
    assert r["left_wheel_mps"] > r["right_wheel_mps"]


def test_bad_input_is_a_client_error_not_a_crash():
    assert client.post("/api/kinematics/blend", json={"max_accel_mps2": 0}).status_code == 422
    assert client.post("/api/v1/ledger/event", json={"event_type": "oops"}).status_code == 422


def test_control_endpoints_use_the_pose_and_never_call_the_cloud(monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "test-key")

    def cloud(*a, **k):
        raise AssertionError("cloud call from a control endpoint")
    monkeypatch.setattr(nc.requests, "post", cloud)

    def step(x):
        r = client.post("/api/v1/copilot-step", json={"current_pose_x": x, "current_pose_y": 2.0})
        assert r.status_code == 200
        return r.json()
    left_of_door, centred, right_of_door = step(-0.4), step(0.0), step(0.4)
    assert left_of_door["copilot_correction_deg"] > 3 > abs(centred["copilot_correction_deg"])
    assert right_of_door["copilot_correction_deg"] < -3
    assert left_of_door["clearance_left"] < left_of_door["clearance_right"]
    assert client.post("/api/matlab/telemetry", json={"x": 0.2, "y": 1.5}).status_code == 200


def test_simulation_runs_reach_the_ledger():
    client.post("/api/v1/ledger/reset")
    client.post("/api/simulate/closed-loop", json={})
    m = client.get("/api/v1/ledger/metrics").json()
    assert m["total_operating_time_s"] > 0 and m["total_events_logged"] > 0


def test_near_miss_alone_is_not_money_saved():
    client.post("/api/v1/ledger/reset")
    client.post("/api/v1/ledger/event", json={"event_type": "near_miss"})
    assert client.get("/api/v1/ledger/metrics").json()["estimated_repair_cost_avoided_usd"] == 0


# --- Voice and narration --------------------------------------------------------------------------
@pytest.mark.parametrize("text, speed", [
    ("stop", 0.0), ("Please stop now", 0.0), ("do not go fast", 0.4), ("don\u2019t rush", 0.4),
    ("I finished breakfast", 0.7), ("go faster", 1.0), ("don't stop", 0.7), ("don't slow down", 0.7),
    ("Give me more room on the door", 0.5)])
def test_voice_phrases(text, speed):
    assert nc._fallback_compile_voice(text)["speed_cap_mps"] == speed


def test_stop_is_decided_before_any_cloud_call(monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "test-key")
    monkeypatch.setattr(nc.requests, "post", lambda *a, **k: pytest.fail("cloud called"))
    out = nc.compile_voice_command("stop")
    assert out["stop_requested"] and out["speed_cap_mps"] == 0.0


def test_health_details_never_reach_the_cloud(monkeypatch):
    sent = {}

    def capture(*a, **kw):
        sent.update(kw["json"])
        raise RuntimeError("offline")
    monkeypatch.setenv("NEBIUS_API_KEY", "test-key")
    monkeypatch.setattr(nc.requests, "post", capture)
    nc.narrate_incident({"event_type": "near_miss", "min_clearance_m": 0.07, "user_profile": "Parkinson tremor"})
    assert "0.07" in json.dumps(sent) and "Parkinson" not in json.dumps(sent)


def test_offline_narrative_invents_nothing():
    text = nc.narrate_incident({"event_type": "near_miss", "min_clearance_m": 0.07, "alpha": 0.65})["narrative"]
    assert "0.07 m" in text and "65%" in text and "0.91" not in text


# --- Depth, standards, web contract ---------------------------------------------------------------
@pytest.mark.parametrize("angle", [0, 10, -10])
def test_approach_angle_is_zero_when_straight_on(angle):
    frame = ps.create_synthetic_depth_frame(approach_angle_deg=angle)
    assert ps.extract_doorway_features(frame)["approach_angle_deg"] == pytest.approx(angle, abs=1.5)


def test_each_region_reports_its_own_standard(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr("backend.tavily_search.TAVILY_API_KEY", "")
    codes = {r: client.post("/api/accessibility/search", json={"region": r}).json()["standard_code"]
             for r in ("US", "UK", "EU", "AU")}
    assert "ADA" in codes["US"] and len(set(codes.values())) == 4


def _shape(value):
    if isinstance(value, dict):
        return {k: _shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_shape(value[0])] if value else []
    return "number" if isinstance(value, (int, float)) and not isinstance(value, bool) else type(value).__name__


def test_web_fixtures_match_the_live_api():
    pytest.importorskip("mujoco", reason="the 3D fixtures need requirements-sim.txt")
    """If this fails, run: python scripts/export_web_fixtures.py, then the web tests."""
    saved = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert _shape(saved) == _shape(collect())
