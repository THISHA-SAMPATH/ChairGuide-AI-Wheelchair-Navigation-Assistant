import json

from backend import nebius_client as nc


def test_extract_json_handles_think_blocks_fences_and_prose():
    assert nc._extract_json('<think>hmm</think>{"a": 1}') == {"a": 1}
    assert nc._extract_json('```json\n{"a": 2}\n```') == {"a": 2}
    assert nc._extract_json('Sure! {"a": 3} hope that helps') == {"a": 3}


def test_sanitize_clamps_and_fills_missing_fields():
    fallback = nc.simulate_spatial_inference("Align with Doorway", 14, 0.85)
    out = nc.sanitize_inference({"arbitration_alpha": 7.5, "hazard_risk_score": 140, "clearance_left": -2}, fallback)
    assert out["arbitration_alpha"] == 1.0
    assert out["hazard_risk_score"] == 100
    assert out["clearance_left"] == 0.0
    assert "clearance_right" in out and "time_to_collision_sec" in out


def test_emergency_forces_full_authority():
    fallback = nc.simulate_spatial_inference("Align with Doorway", 14, 0.85)
    out = nc.sanitize_inference({"emergency_stop": True, "arbitration_alpha": 0.1}, fallback)
    assert out["arbitration_alpha"] == 1.0


def test_cloud_failure_falls_back_to_offline_engine(monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "test")
    def boom(*a, **k):
        raise RuntimeError("network down")
    monkeypatch.setattr(nc.requests, "post", boom)
    res = nc.analyze_spatial_frame(user_intent="Align with Doorway", steering_deg=14, speed_mps=0.85)
    assert "simulat" in res["source"]
    assert 0.0 <= res["arbitration_alpha"] <= 1.0


def test_compile_voice_command_offline_fallback():
    nc.clear_nebius_audit_log()
    out = nc.compile_voice_command("Please go very slow and careful through this tight doorway")
    assert out["status"] == "SUCCESS"
    assert out["source"] == "fallback"
    assert 0.2 <= out["speed_cap_mps"] <= 1.0
    assert 0.05 <= out["clearance_margin_m"] <= 0.50
    assert out["door_mode"] in ("cautious", "narrow", "standard")


def test_compile_voice_command_clamps_out_of_range_model_values(monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "mock_key")

    class MockResponse:
        def raise_for_status(self): pass
        def json(self):
            return {
                "choices": [{
                    "message": {
                        "content": json.dumps({
                            "speed_cap_mps": 99.0,          # wildly out of bounds
                            "clearance_margin_m": -5.0,     # negative out of bounds
                            "door_mode": "invalid_mode",
                            "intent_summary": "Unsafe test"
                        })
                    }
                }],
                "usage": {"prompt_tokens": 15, "completion_tokens": 10, "total_tokens": 25}
            }

    monkeypatch.setattr(nc.requests, "post", lambda *a, **kw: MockResponse())
    out = nc.compile_voice_command("Go supersonic")
    assert out["source"] == "nebius_cloud"
    # Safety clamps must strictly bound values
    assert out["speed_cap_mps"] == 1.0
    assert out["clearance_margin_m"] == 0.05
    assert out["door_mode"] == "standard"


def test_narrate_incident_sanitized_caregiver_summary(monkeypatch):
    nc.clear_nebius_audit_log()
    # Offline fallback
    event = {
        "event_type": "near_miss",
        "timestamp_s": 3.2,
        "door_width_m": 0.81,
        "clearance_m": 0.07,
        "copilot_alpha": 0.75
    }
    out = nc.narrate_incident(event)
    assert out["status"] == "SUCCESS"
    assert out["source"] == "fallback"
    assert "near-miss" in out["narrative"] or "clearance" in out["narrative"]

    # Check audit log
    audit = nc.get_nebius_audit_log()
    assert len(audit) >= 1
    assert audit[-1]["task"] == "narrate_incident"
    assert audit[-1]["source"] == "fallback"
    assert "latency_ms" in audit[-1]
    assert "tokens" in audit[-1]



def cloud_answers(monkeypatch, answer, sent=None):
    """A pretend cloud that always gives this answer and notes what it was sent."""
    monkeypatch.setenv("NEBIUS_API_KEY", "mock_key")
    monkeypatch.setattr(nc, "_recent_calls", nc.deque(maxlen=nc.MAX_CLOUD_CALLS_PER_MINUTE))

    class Response:
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": json.dumps(answer)}}]}

    def post(url, **kwargs):
        if sent is not None:
            sent.append(json.dumps(kwargs["json"]))
        return Response()
    monkeypatch.setattr(nc.requests, "post", post)


def test_only_known_names_and_numbers_reach_the_cloud(monkeypatch):
    sent = []
    cloud_answers(monkeypatch, {"narrative": "Fine."}, sent)
    nc.narrate_incident({"event_type": "Maria has ALS", "alpha": 0.5, "user_profile": "tremor", "speed_mps": float("nan"),
                         "clearance_m": [1, 2]})
    assert "Maria" not in sent[0] and "tremor" not in sent[0] and "NaN" not in sent[0]
    assert "incident" in sent[0] and "0.5" in sent[0]


def test_cloud_reply_without_settings_changes_nothing(monkeypatch):
    cloud_answers(monkeypatch, {"intent_summary": "A greeting"})
    assert nc.compile_voice_command("hello there")["understood"] is False
    cloud_answers(monkeypatch, {"speed_cap_mps": 0.7, "understood": False})
    assert nc.compile_voice_command("hello there")["understood"] is False
    cloud_answers(monkeypatch, {"speed_cap_mps": 0.4})
    assert nc.compile_voice_command("a bit calmer please")["understood"] is True


def test_cloud_calls_are_limited_and_the_log_stays_small(monkeypatch):
    sent = []
    cloud_answers(monkeypatch, {"speed_cap_mps": 0.4}, sent)
    nc.clear_nebius_audit_log()
    answers = [nc.compile_voice_command("a bit calmer please") for _ in range(nc.MAX_CLOUD_CALLS_PER_MINUTE + 5)]
    assert len(sent) == nc.MAX_CLOUD_CALLS_PER_MINUTE and answers[-1]["source"] == "fallback"
    for _ in range(nc.MAX_AUDIT_ENTRIES + 5):
        nc.log_nebius_call("test", None, 0.0, {}, "fallback")
    assert len(nc.get_nebius_audit_log()) == nc.MAX_AUDIT_ENTRIES


def test_error_text_does_not_repeat_the_request(monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "secret-key")

    def fail(*args, **kwargs):
        raise RuntimeError("Bearer secret-key was refused")
    monkeypatch.setattr(nc.requests, "post", fail)
    out = nc.compile_voice_command("a bit calmer please")
    assert "secret-key" not in json.dumps([out, nc.get_nebius_audit_log()])


def test_invalid_clearance_counts_as_danger():
    assert nc.compute_shared_autonomy_arbitration(10, float("nan"), 0.5) == 1.0
