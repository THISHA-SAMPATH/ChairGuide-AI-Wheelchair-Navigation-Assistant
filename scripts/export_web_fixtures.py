"""
Export real API responses as fixtures for the web tests, so the UI is tested against the formats
the backend actually returns. Run offline after changing any API response:

    python scripts/export_web_fixtures.py
"""
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
FIXTURE_PATH = PROJECT_ROOT / "web" / "src" / "__tests__" / "fixtures.json"


def collect() -> dict:
    """Call each endpoint the web app uses, with cloud integrations disabled."""
    from fastapi.testclient import TestClient
    from backend import tavily_search
    from backend.ledger import get_global_ledger
    from backend.main import app
    from backend.nebius_client import clear_nebius_audit_log

    saved = {k: os.environ.pop(k, None) for k in ("NEBIUS_API_KEY", "TAVILY_API_KEY")}
    saved_tavily, tavily_search.TAVILY_API_KEY = tavily_search.TAVILY_API_KEY, ""
    get_global_ledger().clear()
    clear_nebius_audit_log()
    try:
        client = TestClient(app)

        def call(method, url, **kw):
            response = client.request(method, url, **kw)
            response.raise_for_status()
            return response.json()

        showcase = call("GET", "/api/showcase")
        for run in showcase["runs"].values():        # a few moments of each drive are enough for the tests
            run["frames"] = run["frames"][::40] + run["frames"][-1:]
            run["readings"] = run["readings"][::25]

        return {
            "/api/results": call("GET", "/api/results"),
            "/api/showcase": showcase,
            "/api/monte-carlo/summary": call("GET", "/api/monte-carlo/summary"),
            "/api/monte-carlo/sensitivity": call("GET", "/api/monte-carlo/sensitivity"),
            "/api/depth-benchmark/results": call("GET", "/api/depth-benchmark/results"),
            "/api/simulate/closed-loop": call("POST", "/api/simulate/closed-loop",
                                              json={"drift_deg": 14.0, "door_width_m": 1.1}),
            "/api/physics/maneuver": call("POST", "/api/physics/maneuver", json={"maneuver": "turn"}),
            "/api/worlds": call("GET", "/api/worlds"),
            "/api/worlds/run": call("POST", "/api/worlds/run", json={"world_id": "cafe_table", "mode": "assisted"}),
            "/api/home/sample": call("GET", "/api/home/sample"),
            "/api/home/check": call("POST", "/api/home/check", json={
                "home": call("GET", "/api/home/sample"), "chair": {"width": 0.76, "length": 1.08}, "suggest": True}),
            "/api/v1/voice-command": call("POST", "/api/v1/voice-command",
                                          json={"command": "Slow down through narrow doors"}),
            "/api/v1/narrate-incident": call("POST", "/api/v1/narrate-incident", json={
                "event": {"event_type": "near_miss", "min_clearance_m": 0.07, "alpha": 0.65}}),
            "/api/v1/ledger/metrics": call("GET", "/api/v1/ledger/metrics"),
            "/api/nebius/audit": call("GET", "/api/nebius/audit"),
            "/api/accessibility/search": call("POST", "/api/accessibility/search", json={"region": "UK"}),
        }
    finally:
        tavily_search.TAVILY_API_KEY = saved_tavily
        os.environ.update({k: v for k, v in saved.items() if v is not None})


if __name__ == "__main__":
    FIXTURE_PATH.write_text(json.dumps(collect(), indent=1), encoding="utf-8")
    print(f"Saved {FIXTURE_PATH}")
