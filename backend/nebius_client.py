"""
ChairGuide: Nebius AI Studio Client (NVIDIA Nemotron).

Handles non-control reasoning tasks via Nebius Token Factory (NVIDIA Nemotron):
1. compile_voice_command: Compiles natural-language voice instructions into bounded configuration
   parameters (speed_cap_mps in [0.2, 1.0], clearance_margin_m, door_mode), with the deterministic
   safety layer as final authority.
2. narrate_incident: Generates plain-English caregiver summaries from sanitized telemetry events.
3. Audit logging: Logs every call (model, latency, tokens, source) to an audit log exposed by the API.

Hard Constraint Architecture:
The real-time control loop (perception -> alpha blending -> differential command) runs LOCALLY
and NEVER calls the cloud. Clearance and alpha are computed deterministically by local core kinematics.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional

import requests
from dotenv import load_dotenv

from . import core

load_dotenv()

DEFAULT_NEBIUS_BASE_URL = os.getenv("NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1")
DEFAULT_MODEL = os.getenv("NEBIUS_MODEL", "nvidia/nemotron-3-ultra")

# In-memory audit trail of Nebius API calls
MAX_AUDIT_ENTRIES = 500
_NEBIUS_AUDIT_LOG: Deque[Dict[str, Any]] = deque(maxlen=MAX_AUDIT_ENTRIES)

# Each call costs money, so one server process makes at most this many a minute. After that the offline rules answer.
MAX_CLOUD_CALLS_PER_MINUTE = 30
_recent_calls: Deque[float] = deque(maxlen=MAX_CLOUD_CALLS_PER_MINUTE)


def _may_call_cloud() -> bool:
    now = time.monotonic()
    if len(_recent_calls) == MAX_CLOUD_CALLS_PER_MINUTE and now - _recent_calls[0] < 60.0:
        return False
    _recent_calls.append(now)
    return True


def _problem(error: Exception) -> str:
    """Kind of failure only: the full message can repeat request details."""
    return type(error).__name__


def get_api_key(api_key: Optional[str] = None) -> Optional[str]:
    """Retrieves and validates the Nebius API key."""
    key = api_key or os.getenv("NEBIUS_API_KEY")
    if key and key.strip() and key.strip() != "your_nebius_api_key_here":
        return key.strip()
    return None


def get_nebius_audit_log() -> List[Dict[str, Any]]:
    """Returns all recorded Nebius API calls."""
    return list(_NEBIUS_AUDIT_LOG)


def clear_nebius_audit_log() -> None:
    """Clears the Nebius API audit log."""
    _NEBIUS_AUDIT_LOG.clear()


def log_nebius_call(
    task: str,
    model: Optional[str],
    latency_ms: float,
    tokens: Dict[str, int],
    source: str,
    status: str = "SUCCESS"
) -> Dict[str, Any]:
    """Appends a call record to the audit log."""
    entry = {
        "timestamp": time.time(),
        "task": task,
        "model": model,
        "latency_ms": round(latency_ms, 2),
        "tokens": {
            "prompt_tokens": tokens.get("prompt_tokens", 0),
            "completion_tokens": tokens.get("completion_tokens", 0),
            "total_tokens": tokens.get("total_tokens", 0)
        },
        "source": source,
        "status": status
    }
    _NEBIUS_AUDIT_LOG.append(entry)
    return entry


def compute_shared_autonomy_arbitration(
    hazard_risk: int,
    clearance_left: float,
    clearance_right: float,
    is_emergency: bool = False
) -> float:
    """
    Local deterministic arbitration blending factor alpha in [0.0, 1.0].
    Executed strictly locally on the wheelchair compute unit.
    """
    if any(math.isnan(c) for c in (clearance_left, clearance_right)):
        return 1.0                                   # an invalid reading counts as danger
    return round(core.compute_alpha(hazard_risk, max(0.0, min(clearance_left, clearance_right)), is_emergency), 3)


def _extract_json(text: str) -> dict:
    """Parse JSON reply while stripping thinking tags (<think>...</think>), markdown fences, and prose."""
    clean = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\s*```$", "", clean)
    try:
        return json.loads(clean.strip())
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", clean, flags=re.S)
        if not match:
            raise
        return json.loads(match.group(0))


# ==============================================================================
# Non-Control Task 1: compile_voice_command
# ==============================================================================

_NEGATIONS = {"not", "don't", "dont", "never", "no", "without", "isn't", "won't", "can't", "cannot"}
_STOP_WORDS = {"stop", "halt", "pause", "wait", "brake", "freeze"}
_SLOW_WORDS = {"slow", "slower", "slowly", "careful", "carefully", "tight", "crawl", "cautious",
               "cautiously", "narrow", "gentle", "gently"}
_NORMAL_WORDS = {"normal", "normally", "standard", "usual", "default", "regular"}
_FAST_WORDS = {"fast", "faster", "hurry", "quick", "quickly", "quicker", "max", "maximum", "rush"}


def _command_polarity(words: List[str], vocabulary: set) -> Optional[bool]:
    """True if a word is requested, False if every mention is negated, None if it is absent."""
    found = None
    for i, word in enumerate(words):
        if word in vocabulary:
            if not _NEGATIONS & set(words[max(0, i - 3):i]):
                return True
            found = False
    return found


def _stop_requested(text: str) -> bool:
    """Whole-word stop detection. Decided locally, before any cloud call."""
    words = re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower().replace("\u2019", "'"))
    return _command_polarity(words, _STOP_WORDS) is True


def _stop_response() -> Dict[str, Any]:
    return {
        "status": "SUCCESS",
        "stop_requested": True,
        "speed_cap_mps": 0.0,
        "clearance_margin_m": 0.50,
        "door_mode": "cautious",
        "intent_summary": "Stop requested: speed cap set to zero. Voice is not an emergency stop; release the joystick.",
        "source": "local_stop_rule",
        "model": None
    }


def _fallback_compile_voice(text: str) -> Dict[str, Any]:
    """Deterministic offline fallback for voice command compilation. Labeled strictly as fallback."""
    if _stop_requested(text):
        return _stop_response()
    words = re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower().replace("\u2019", "'"))
    fast = _command_polarity(words, _FAST_WORDS)
    slow = _command_polarity(words, _SLOW_WORDS)
    more_room = "room" in words or "space" in words or "margin" in words
    if slow is True or fast is False:
        speed, clearance = 0.4, 0.25
        mode = "narrow" if {"narrow", "tight"} & set(words) else "cautious"
    elif more_room:
        speed, clearance, mode = 0.5, 0.30, "cautious"
    elif fast is True:
        speed, clearance, mode = 1.0, 0.10, "standard"
    else:
        speed, clearance, mode = 0.7, 0.15, "standard"
    understood = slow is not None or fast is not None or more_room or bool(_NORMAL_WORDS & set(words))

    return {
        "status": "SUCCESS",
        "stop_requested": False,
        "understood": understood,                    # False: these are only defaults, so change nothing
        "speed_cap_mps": speed,
        "clearance_margin_m": clearance,
        "door_mode": mode,
        "intent_summary": f"Deterministic fallback parser: {mode} mode at {speed} m/s",
        "source": "fallback",
        "model": None
    }


def compile_voice_command(
    text: str,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: str = DEFAULT_MODEL
) -> Dict[str, Any]:
    """
    Translates user spoken voice commands into bounded configuration parameters.
    The deterministic safety layer serves as final authority: clamps strictly enforce
    speed_cap_mps in [0.2, 1.0] (0.0 for a stop request, which is decided locally), clearance_margin_m in [0.05, 0.50], and valid door_mode.
    """
    if _stop_requested(text):
        return _stop_response()

    t0 = time.time()
    active_key = get_api_key(api_key)
    active_base_url = (base_url or DEFAULT_NEBIUS_BASE_URL).rstrip("/")

    if not active_key or not _may_call_cloud():
        fallback = _fallback_compile_voice(text)
        log_nebius_call("compile_voice_command", model=None, latency_ms=(time.time() - t0) * 1000,
                        tokens={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                        source="fallback")
        return fallback

    system_prompt = (
        "You are the ChairGuide Wheelchair Voice Command Compiler running on NVIDIA Nemotron on Nebius Token Factory. "
        "Translate the user's spoken mobility intent into a strictly bounded JSON configuration object.\n"
        "Allowed keys:\n"
        "{\n"
        '  "speed_cap_mps": <float between 0.2 and 1.0>,\n'
        '  "clearance_margin_m": <float between 0.05 and 0.50>,\n'
        '  "door_mode": "standard" | "narrow" | "cautious",\n'
        '  "intent_summary": "<clear 1-sentence description>",\n'
        '  "understood": <false if the text does not ask for a change of speed, room or door behaviour>\n'
        "}\n"
        "Respond ONLY with valid JSON."
    )

    headers = {
        "Authorization": f"Bearer {active_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": model or DEFAULT_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"User Voice Input: \"{text}\""}
        ],
        "temperature": 0.1
    }

    try:
        resp = requests.post(f"{active_base_url}/chat/completions", headers=headers, json=payload, timeout=20)
        resp.raise_for_status()
        resp_data = resp.json()
        latency_ms = (time.time() - t0) * 1000
        content = resp_data["choices"][0]["message"]["content"]
        tokens = resp_data.get("usage", {})

        parsed = _extract_json(content)
        # A reply that names no setting must not reset the driver's settings to the defaults
        understood = parsed.get("understood") is not False and bool(
            {"speed_cap_mps", "clearance_margin_m", "door_mode"} & parsed.keys())

        # Deterministic Safety Layer (Final Authority): clamp to hard physical limits
        raw_speed = float(parsed.get("speed_cap_mps", 0.7))
        speed_cap = float(core.clamp(round(raw_speed, 2), 0.2, 1.0))

        raw_margin = float(parsed.get("clearance_margin_m", 0.15))
        if math.isnan(raw_margin):
            raw_margin = 0.50
        clearance_margin = float(core.clamp(round(raw_margin, 2), 0.05, 0.50))

        door_mode = str(parsed.get("door_mode", "standard")).lower().strip()
        if door_mode not in ("standard", "narrow", "cautious"):
            door_mode = "standard"

        log_nebius_call("compile_voice_command", model=model, latency_ms=latency_ms,
                        tokens=tokens, source="nebius_cloud")

        return {
            "status": "SUCCESS",
            "stop_requested": False,
            "understood": understood,
            "speed_cap_mps": speed_cap,
            "clearance_margin_m": clearance_margin,
            "door_mode": door_mode,
            "intent_summary": str(parsed.get("intent_summary") or "Request translated into settings")[:300],
            "source": "nebius_cloud",
            "model": model or DEFAULT_MODEL,
            "latency_ms": round(latency_ms, 2)
        }

    except Exception as e:
        latency_ms = (time.time() - t0) * 1000
        fallback = _fallback_compile_voice(text)
        fallback["api_notice"] = f"Nebius call failed ({_problem(e)}), offline rules used"
        log_nebius_call("compile_voice_command", model=model, latency_ms=latency_ms,
                        tokens={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                        source="fallback", status=f"FAILED: {_problem(e)}")
        return fallback


# ==============================================================================
# Non-Control Task 2: narrate_incident
# ==============================================================================

def _fallback_narrate_incident(event: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic offline caregiver summary. Labeled strictly as fallback."""
    event_type = str(event.get("event_type", "incident")).lower()
    clearance = event.get("clearance_m", event.get("min_clearance_m"))
    door_w = event.get("door_width_m")
    alpha = event.get("copilot_alpha", event.get("alpha"))
    t = event.get("timestamp_s")

    # State only what the event actually contains.
    when = f"At t={t:.1f}s" if t is not None else "During this trip"
    facts = []
    if door_w is not None:
        facts.append(f"door width {door_w:.2f} m")
    if clearance is not None:
        facts.append(f"smallest clearance {clearance:.2f} m")
    if alpha is not None:
        facts.append(f"peak assistance {alpha * 100:.0f}%")
    detail = f" ({', '.join(facts)})" if facts else ""
    what = {
        "near_miss": "the chair passed close to an obstacle without contact",
        "collision": "the chair made contact with a boundary and stopped",
        "scrape": "the chair passed with almost no clearance and may have brushed the frame",
        "human_rescue": "the driver or a caregiver took over manual control",
        "assist_engaged": "steering assistance engaged",
    }.get(event_type, f"a '{event_type.replace('_', ' ')}' event was recorded")
    text = f"{when}, {what}{detail}."

    return {
        "status": "SUCCESS",
        "event_type": event_type,
        "narrative": text,
        "source": "fallback",
        "model": None
    }


_NARRATION_FIELDS = {"timestamp_s", "door_width_m", "clearance_m", "min_clearance_m", "copilot_alpha",
                     "alpha", "speed_mps", "peak_risk", "duration_s", "aeb_triggered"}
_NARRATION_EVENTS = {"near_miss", "collision", "scrape", "human_rescue", "assist_engaged", "incident",
                     "doorway_centering_assist", "narrow_hallway_maneuver"}


def narrate_incident(
    sanitized_event: Dict[str, Any],
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: str = DEFAULT_MODEL
) -> Dict[str, Any]:
    """
    Produces a plain-English caregiver summary for a mobility event.
    Operates ONLY on sanitized event telemetry (no images or raw point clouds).
    """
    t0 = time.time()
    active_key = get_api_key(api_key)
    active_base_url = (base_url or DEFAULT_NEBIUS_BASE_URL).rstrip("/")

    # Allow-list: only these scalar fields may leave the device. Health descriptions, free text,
    # arrays and anything unrecognised are dropped.
    clean_event = {
        k: v for k, v in sanitized_event.items()
        if k in _NARRATION_FIELDS and isinstance(v, (int, float)) and math.isfinite(v)
    }
    # The name of the event is text as well, so only known names pass
    name = sanitized_event.get("event_type")
    clean_event["event_type"] = name if isinstance(name, str) and name in _NARRATION_EVENTS else "incident"

    if not active_key or not _may_call_cloud():
        fallback = _fallback_narrate_incident(clean_event)
        log_nebius_call("narrate_incident", model=None, latency_ms=(time.time() - t0) * 1000,
                        tokens={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                        source="fallback")
        return fallback

    headers = {
        "Authorization": f"Bearer {active_key}",
        "Content-Type": "application/json"
    }

    system_prompt = (
        "You are the ChairGuide Mobility Caregiver Assistant running on NVIDIA Nemotron on Nebius Token Factory. "
        "Analyze the provided sanitized wheelchair telemetry event and write a concise, compassionate, "
        "1-2 sentence plain-English summary for a family caregiver or clinician explaining what occurred "
        "and how ChairGuide's safety systems responded.\n"
        "Respond ONLY with a valid JSON object in this format:\n"
        "{\n"
        '  "narrative": "<1-2 sentence plain English summary>"\n'
        "}"
    )

    user_prompt = f"Sanitized Telemetry Event: {json.dumps(clean_event)}"

    payload = {
        "model": model or DEFAULT_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "temperature": 0.2
    }

    try:
        resp = requests.post(f"{active_base_url}/chat/completions", headers=headers, json=payload, timeout=20)
        resp.raise_for_status()
        resp_data = resp.json()
        latency_ms = (time.time() - t0) * 1000
        content = resp_data["choices"][0]["message"]["content"]
        tokens = resp_data.get("usage", {})

        parsed = _extract_json(content)
        narrative = parsed.get("narrative")
        if not isinstance(narrative, str) or not narrative.strip():
            narrative = _fallback_narrate_incident(clean_event)["narrative"]

        log_nebius_call("narrate_incident", model=model, latency_ms=latency_ms,
                        tokens=tokens, source="nebius_cloud")

        return {
            "status": "SUCCESS",
            "event_type": clean_event.get("event_type", "event"),
            "narrative": narrative,
            "source": "nebius_cloud",
            "model": model or DEFAULT_MODEL,
            "latency_ms": round(latency_ms, 2)
        }

    except Exception as e:
        latency_ms = (time.time() - t0) * 1000
        fallback = _fallback_narrate_incident(clean_event)
        fallback["api_notice"] = f"Nebius call failed ({_problem(e)}), offline template used"
        log_nebius_call("narrate_incident", model=model, latency_ms=latency_ms,
                        tokens={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                        source="fallback", status=f"FAILED: {_problem(e)}")
        return fallback


# ==============================================================================
# Deterministic Spatial Inference & High-Level Assistant
# ==============================================================================

def simulate_spatial_inference(
    user_intent: str = "align_doorway",
    steering_deg: float = 0.0,
    speed_mps: float = 0.8,
    accessibility_context: str | dict | None = None
) -> dict:
    """
    Deterministic spatial copilot simulation. Provides mathematically sound trajectory corrections
    without any cloud dependency.
    """
    intent_norm = user_intent.lower()

    if "corridor" in intent_norm:
        rad = math.radians(steering_deg)
        left_clearance = max(0.08, round(0.40 + (rad * 0.4), 2))
        right_clearance = max(0.08, round(0.40 - (rad * 0.4), 2))
        correction = -steering_deg
        hazard_risk = min(90, max(5, int(abs(steering_deg) * 1.8)))
        emergency_stop = hazard_risk > 75
        recommended_vel = 0.0 if emergency_stop else round(min(speed_mps, 0.6), 2)
        dist_to_hazard = 2.5
        summary = (
            f"Tight Corridor detected (width: 1.2m). Lateral deviation of {steering_deg:+.1f}° "
            f"requires a {correction:+.1f}° shared-autonomy correction to maintain safe wall clearance."
        )

    elif "table" in intent_norm or "dock" in intent_norm:
        left_clearance = round(max(0.15, 0.35 + (steering_deg * 0.005)), 2)
        right_clearance = round(max(0.15, 0.35 - (steering_deg * 0.005)), 2)
        correction = -steering_deg
        hazard_risk = min(80, max(10, int(abs(steering_deg) * 1.2 + (speed_mps * 20))))
        emergency_stop = False
        recommended_vel = round(min(speed_mps, 0.3), 2)
        dist_to_hazard = 1.8
        summary = (
            f"Docking bay at Table identified at Y=3.5m. Regulating approach speed to "
            f"{recommended_vel} m/s and applying {correction:+.1f}° centering vector."
        )

    elif "emergency" in intent_norm or "stop" in intent_norm:
        left_clearance = 0.12
        right_clearance = 0.14
        correction = 0.0
        hazard_risk = 96
        emergency_stop = True
        recommended_vel = 0.0
        dist_to_hazard = 0.45
        summary = (
            "CRITICAL: Dynamic hazard detected 0.45m ahead directly in trajectory path. "
            "Autonomous emergency braking (AEB) triggered. Wheelchair halted."
        )

    else:
        # Standard Doorway Intent
        if steering_deg == 0.0:
            left_clearance = 0.42
            right_clearance = 0.38
            correction = 0.0
            hazard_risk = 12
            emergency_stop = False
            recommended_vel = 0.7
            dist_to_hazard = 3.5
            summary = (
                "Doorway detected. Target clear opening aligned with the current heading; "
                "no steering correction needed."
            )
        else:
            left_clearance = round(max(0.10, 0.42 + (steering_deg * 0.008)), 2)
            right_clearance = round(max(0.10, 0.38 - (steering_deg * 0.008)), 2)
            correction = -steering_deg
            hazard_risk = min(85, max(8, int(abs(steering_deg) * 1.4)))
            emergency_stop = hazard_risk > 70
            recommended_vel = 0.0 if emergency_stop else round(min(speed_mps, 0.7), 2)
            dist_to_hazard = 3.5
            summary = (
                f"Doorway detected at Y=4.5m (1.4m opening). Compensating user steering "
                f"by {correction:+.1f}° to center trajectory through gateway."
            )

    alpha = compute_shared_autonomy_arbitration(
        hazard_risk=hazard_risk,
        clearance_left=left_clearance,
        clearance_right=right_clearance,
        is_emergency=emergency_stop
    )

    ttc = round(dist_to_hazard / max(0.05, speed_mps), 2) if not emergency_stop else 0.0

    res = {
        "status": "SUCCESS",
        "source": "simulated_copilot_engine",
        "model": "deterministic_safety_layer",
        "user_intent": user_intent,
        "clearance_left_m": left_clearance,
        "clearance_right_m": right_clearance,
        "clearance_left": left_clearance,
        "clearance_right": right_clearance,
        "steering_correction_deg": round(correction, 1),
        "emergency_stop": emergency_stop,
        "spatial_summary": summary,
        "arbitration_alpha": alpha,
        "speed_buffer_override": "EMERGENCY_BRAKE" if emergency_stop else ("ACTIVE" if recommended_vel < speed_mps else "NOMINAL"),
        "recommended_velocity": f"{recommended_vel} m/s",
        "hazard_risk_score": hazard_risk,
        "time_to_collision_sec": ttc,
    }
    if accessibility_context:
        res["accessibility_context"] = str(accessibility_context)
    return res


def sanitize_inference(parsed: dict, fallback: dict) -> dict:
    """Fill missing fields from deterministic engine and clamp values to safe physical ranges."""
    for key, value in fallback.items():
        parsed.setdefault(key, value)

    def num(key, lo, hi, cast=float):
        try:
            parsed[key] = cast(min(hi, max(lo, float(parsed[key]))))
        except (TypeError, ValueError):
            parsed[key] = fallback[key]

    num("arbitration_alpha", 0.0, 1.0)
    num("hazard_risk_score", 0, 100, int)
    num("clearance_left", 0.0, 5.0)
    num("clearance_right", 0.0, 5.0)
    if "clearance_left_m" in parsed:
        num("clearance_left_m", 0.0, 5.0)
    if "clearance_right_m" in parsed:
        num("clearance_right_m", 0.0, 5.0)
    num("time_to_collision_sec", 0.0, 60.0)
    num("steering_correction_deg", -45.0, 45.0)
    parsed["emergency_stop"] = bool(parsed.get("emergency_stop", False))
    if parsed["emergency_stop"]:
        parsed["arbitration_alpha"] = 1.0
    return parsed


def analyze_spatial_frame(
    scan_text: str = "",
    user_intent: str = "align_doorway",
    steering_deg: float = 0.0,
    speed_mps: float = 0.8,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model: str = DEFAULT_MODEL,
    accessibility_context: Optional[Any] = None
) -> dict:
    """
    Deterministic spatial inference wrapper.
    Ensures clearance and arbitration alpha values are ALWAYS determined by the local
    deterministic safety layer, never by the language model.

    `scan_text` is the short sentence that this program writes about a simulated scan. Never pass sensor data or
    anything received from a client: it goes to the cloud.
    """
    t0 = time.time()
    fallback = simulate_spatial_inference(
        user_intent=user_intent,
        steering_deg=steering_deg,
        speed_mps=speed_mps,
        accessibility_context=accessibility_context
    )

    active_key = get_api_key(api_key)
    if not active_key or not _may_call_cloud():
        return fallback

    active_base_url = (base_url or DEFAULT_NEBIUS_BASE_URL).rstrip("/")
    headers = {"Authorization": f"Bearer {active_key}", "Content-Type": "application/json"}
    system_prompt = (
        "You are ChairGuide High-Level Spatial Mobility Assistant on NVIDIA Nemotron on Nebius Token Factory. "
        "Provide a high-level situational summary for the user intent. "
        "Respond ONLY with valid JSON: {\"spatial_summary\": \"<clear 1-2 sentence description>\"}"
    )
    user_prompt = f"User Intent: {user_intent}, Steering: {steering_deg} deg, Speed: {speed_mps} m/s."
    if scan_text:
        user_prompt += f", Scene: {scan_text}"

    try:
        resp = requests.post(
            f"{active_base_url}/chat/completions",
            headers=headers,
            json={
                "model": model or DEFAULT_MODEL,
                "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                "temperature": 0.1
            },
            timeout=15
        )
        resp.raise_for_status()
        latency_ms = (time.time() - t0) * 1000
        content = resp.json()["choices"][0]["message"]["content"]
        tokens = resp.json().get("usage", {})
        parsed = _extract_json(content)

        # Merge summary but preserve deterministic clearances and alpha
        if isinstance(parsed.get("spatial_summary"), str):
            fallback["spatial_summary"] = parsed["spatial_summary"][:600]
        fallback["source"] = "nebius_cloud"
        fallback["model"] = model or DEFAULT_MODEL
        log_nebius_call("spatial_summary", model=model, latency_ms=latency_ms, tokens=tokens, source="nebius_cloud")
        return fallback

    except Exception as e:
        fallback["source"] = "simulated_copilot_engine (API fallback)"
        fallback["api_notice"] = f"Nebius API call failed: {_problem(e)}"
        return fallback


if __name__ == "__main__":
    print("Testing Nebius Client Non-Control Functions...")
    v = compile_voice_command("Slow down and carefully approach the narrow bathroom door")
    print("Voice Command Compilation:\n", json.dumps(v, indent=2))

    n = narrate_incident({
        "event_type": "near_miss",
        "timestamp_s": 2.4,
        "door_width_m": 0.81,
        "clearance_m": 0.06,
        "copilot_alpha": 0.82
    })
    print("Incident Narration:\n", json.dumps(n, indent=2))
    print("Audit Log:\n", json.dumps(get_nebius_audit_log(), indent=2))