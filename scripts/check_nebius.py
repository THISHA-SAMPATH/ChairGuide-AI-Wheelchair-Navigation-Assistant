"""
Make one voice request and one event summary, and show which model answered, how long it took and the tokens used.
With NEBIUS_API_KEY in .env this makes two paid cloud calls. Without a key it shows the offline answers.

  python scripts/check_nebius.py
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.nebius_client import (
    compile_voice_command,
    get_api_key,
    narrate_incident,
    get_nebius_audit_log,
    clear_nebius_audit_log
)


def main() -> None:
    clear_nebius_audit_log()
    print("Using the Nebius key from the environment." if get_api_key() else "No Nebius key found: showing the offline answers.")

    # 1. compile_voice_command
    print("\n1. Testing compile_voice_command...")
    voice_input = "Please slow down and be cautious through this narrow doorway"
    voice_res = compile_voice_command(voice_input)
    print("Voice Command Compilation Result:")
    print(json.dumps(voice_res, indent=2))

    # 2. narrate_incident
    print("\n2. Testing narrate_incident...")
    incident_event = {
        "event_type": "scrape",
        "door_width_m": 0.81,
        "clearance_m": 0.02,
        "speed_mps": 0.65
    }
    narration_res = narrate_incident(incident_event)
    print("Incident Caregiver Narration Result:")
    print(json.dumps(narration_res, indent=2))

    # 3. Print audit log entries
    audit_log = get_nebius_audit_log()
    print("\n" + "=" * 80)
    print("  NEBIUS API AUDIT LOG ENTRIES (Recorded in-memory and accessible via API)")
    print("=" * 80)
    print(json.dumps(audit_log, indent=2))
    print("=" * 80)


if __name__ == "__main__":
    main()
