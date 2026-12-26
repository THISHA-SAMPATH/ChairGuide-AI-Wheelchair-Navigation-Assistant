import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import nebius_client
from backend.main import app

client = TestClient(app)
DATA = Path(__file__).resolve().parent.parent / "data"


def test_health():
    assert client.get("/health").json()["status"] == "HEALTHY"


def test_spatial_analyze_offline_defaults():
    r = client.post("/api/spatial/analyze", json={"user_intent": "Align with Doorway", "steering_angle_deg": 14}).json()
    assert 0 <= r["arbitration_alpha"] <= 1
    assert r["clearance_left"] > 0


def test_measured_sensor_distances_drive_alpha():
    base = client.post("/api/spatial/analyze", json={"user_intent": "Align with Doorway", "steering_angle_deg": 2}).json()
    tight = client.post("/api/spatial/analyze", json={"user_intent": "Align with Doorway", "steering_angle_deg": 2,
                                                       "left_sensor_dist": 0.05, "right_sensor_dist": 0.6}).json()
    assert tight["arbitration_alpha"] > base["arbitration_alpha"]


def test_blend_matches_equations():
    r = client.post("/api/kinematics/blend", json={"user_linear_vel": 0.8, "copilot_linear_vel": 0.4,
                                                    "arbitration_alpha": 0.5}).json()
    assert r["blended_linear_vel_mps"] == pytest.approx(0.6)


def test_blend_aeb_from_measured_obstacle():
    r = client.post("/api/kinematics/blend", json={"user_linear_vel": 0.9, "obstacle_distance_m": 0.3}).json()
    assert r["is_emergency_stop"] and r["blended_linear_vel_mps"] == 0.0


def test_closed_loop_endpoint():
    r = client.post("/api/simulate/closed-loop", json={"drift_deg": 14}).json()
    assert r["unassisted"]["summary"]["collision"] and r["waylo"]["summary"]["passed_door"]


def test_perception_scan_endpoint():
    r = client.post("/api/perception/scan", json={"x": 0.0, "y": 1.5}).json()
    assert len(r["ranges_m"]) == 61 and r["doorway"] is not None


def test_invalid_request_is_rejected():
    assert client.post("/api/simulate/closed-loop", json={"door_width_m": 0.2}).status_code == 422


def test_cors_rejects_unknown_origin():
    r = client.options("/health", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") is None


def test_lidar_scan_summary_reaches_the_model_prompt(monkeypatch):
    import backend.main as m
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return nebius_client.simulate_spatial_inference(kw["user_intent"], kw["steering_deg"], kw["speed_mps"])
    monkeypatch.setattr(m, "analyze_spatial_frame", fake)
    r = client.post("/api/spatial/analyze", json={"lidar_pose": {"x": 0.3, "y": 2.0, "heading_deg": 5}})
    assert r.status_code == 200
    assert "2D LiDAR" in seen["scan_text"] and "Opening detected" in seen["scan_text"]


def test_copilot_step_endpoint():
    payload = {
        "user_intent": "align_doorway",
        "manual_steering_deg": 10.0,
        "speed_input": 0.8,
        "current_pose_x": 0.1,
        "current_pose_y": 1.2
    }
    r = client.post("/api/v1/copilot-step", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "SUCCESS"
    assert "final_angle" in data
    assert "arbitration_alpha" in data
    assert 0.0 <= data["alpha"] <= 1.0


def test_matlab_telemetry_endpoint():
    payload = {
        "x": 0.2,
        "y": 1.5,
        "theta_rad": 0.05,
        "linear_velocity": 0.7,
        "user_steering_deg": 5.0,
        "scenario": "Doorway"
    }
    r = client.post("/api/matlab/telemetry", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ACK"
    assert "blended_linear_vel" in data
    assert "left_wheel_speed" in data
def test_voice_command_endpoint():
    r = client.post("/api/v1/voice-command", json={"command": "Slow down for tight door"})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "SUCCESS"
    assert 0.2 <= data["speed_cap_mps"] <= 1.0
    assert 0.05 <= data["clearance_margin_m"] <= 0.50


def test_narrate_incident_endpoint():
    event = {
        "event_type": "near_miss",
        "timestamp_s": 1.8,
        "door_width_m": 0.81,
        "clearance_m": 0.05,
        "copilot_alpha": 0.80
    }
    r = client.post("/api/v1/narrate-incident", json={"event": event})
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "SUCCESS"
    assert "narrative" in data
    assert len(data["narrative"]) > 10


def test_nebius_audit_endpoint():
    r = client.get("/api/nebius/audit")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "SUCCESS"
    assert "calls" in data
    assert isinstance(data["calls"], list)


def test_monte_carlo_summary_endpoint():
    r = client.get("/api/monte-carlo/summary")
    assert r.status_code == 200
    data = r.json()
    assert "metadata" in data
    assert "overall" in data
    assert "by_door_width" in data
    assert data["metadata"]["n_trials"] == 1000


def test_monte_carlo_sensitivity_endpoint():
    r = client.get("/api/monte-carlo/sensitivity")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "SUCCESS"
    assert "rows" in data
    assert len(data["rows"]) > 0


def test_depth_benchmark_results_endpoint():
    r = client.get("/api/depth-benchmark/results")
    assert r.status_code == 200
    data = r.json()
    assert data["total_frames"] == 20
    assert data["detected_count"] >= 18


def test_closed_loop_returns_corrective_condition():
    r = client.post("/api/simulate/closed-loop", json={"drift_deg": 12.0, "door_width_m": 1.1}).json()
    assert "corrective" in r
    assert "waylo" in r
    assert "unassisted" in r


def test_results_are_the_saved_files_without_the_single_runs():
    r = client.get("/api/results").json()
    saved = json.loads((DATA / "assist_benchmark" / "results.json").read_text(encoding="utf-8"))
    assert r["driving"]["modes"] == saved["modes"]
    assert "runs" not in r["driving"] and "runs" not in r["stress"]
    assert r["stress"]["groups"]["with a fault"]["runs"] == 180
    assert r["physics"]["passed"] and r["physics"]["checks"] == 60
    assert {"driving", "timing", "stress", "stress_front_only", "home", "sensors", "physics", "intent"} == set(r)


def test_showcase_shows_the_same_driver_with_and_without_the_copilot():
    r = client.get("/api/showcase").json()
    alone, assisted = r["runs"]["driver"], r["runs"]["assisted"]
    assert r["world"]["id"] == r["world_id"]
    assert all(alone["frames"][0][k] == assisted["frames"][0][k] for k in ("x", "y"))
    assert alone["outcome"] == "contact" and all(f.get("alpha", 0) == 0 for f in alone["frames"])
    assert assisted["outcome"] == "arrived" and max(f.get("alpha", 0) for f in assisted["frames"]) > 0
    assert len(assisted["frames"][0]["people"]) == len(r["world"]["people"])


@pytest.mark.parametrize("url,body", [
    ("/api/kinematics/blend", '{"user_linear_vel": NaN}'),
    ("/api/v1/copilot-step", '{"speed_input": Infinity}'),
    ("/api/perception/scan", '{"door_width_m": -3}'),
    ("/api/spatial/analyze", '{"lidar_pose": {"x": "left"}}'),
    ("/api/v1/voice-command", '{"command": "%s"}' % ("a" * 5000)),
    ("/api/v1/ledger/event", '{"event_type": "scrape", "details": {"note": "private words"}}'),
])
def test_bad_values_get_a_plain_refusal(url, body):
    r = client.post(url, content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert "private words" not in r.text and "aaaa" not in r.text


def test_client_text_is_not_passed_to_the_model_as_a_scene(monkeypatch):
    import backend.main as m
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return nebius_client.simulate_spatial_inference(kw["user_intent"], kw["steering_deg"], kw["speed_mps"])
    monkeypatch.setattr(m, "analyze_spatial_frame", fake)
    assert client.post("/api/spatial/analyze", json={"frame_metadata": "cHJpdmF0ZSBpbWFnZQ=="}).status_code == 200
    assert "cHJpdmF0" not in str(seen)


def test_every_listed_address_exists():
    paths = {route.path for route in client.app.routes}
    assert set(client.get("/api/overview").json()["endpoints"].values()) <= paths
