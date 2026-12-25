"""
WAYLO Shared-Autonomy Middleware API
FastAPI Middleware connecting Electric Wheelchair Kinematics, MATLAB 3D World,
NVIDIA Nemotron / Cosmos on Nebius AI Cloud, and Tavily Accessibility Search.
"""

import asyncio
import os
import math
import time
import json
import csv
from typing import Optional, Dict, Any, List, Literal
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from urllib.parse import urlsplit
from dotenv import load_dotenv

import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIST = PROJECT_ROOT / "web" / "dist"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from .nebius_client import (
        analyze_spatial_frame,
        simulate_spatial_inference,
        compile_voice_command,
        narrate_incident,
        get_nebius_audit_log,
        get_api_key,
        compute_shared_autonomy_arbitration,
        DEFAULT_MODEL,
        DEFAULT_NEBIUS_BASE_URL
    )
    from .tavily_search import fetch_accessibility_context, fetch_regional_doorway_spec, get_standard_specs
    from .privacy_scrubber import anonymize_spatial_feed
    from .ledger import get_global_ledger, VALID_EVENT_TYPES
    from . import core, home, live, perception, physics3d, simulation, worlds
except (ImportError, ValueError):
    from backend.nebius_client import (
        analyze_spatial_frame,
        simulate_spatial_inference,
        compile_voice_command,
        narrate_incident,
        get_nebius_audit_log,
        get_api_key,
        compute_shared_autonomy_arbitration,
        DEFAULT_MODEL,
        DEFAULT_NEBIUS_BASE_URL
    )
    from backend.tavily_search import fetch_accessibility_context, fetch_regional_doorway_spec, get_standard_specs
    from backend.privacy_scrubber import anonymize_spatial_feed
    from backend.ledger import get_global_ledger, VALID_EVENT_TYPES
    from backend import core, home, live, perception, physics3d, simulation, worlds


# Load environment configuration
load_dotenv()

# Initialize FastAPI Application
app = FastAPI(
    title="WAYLO Shared-Autonomy Middleware API",
    description=(
        "Physical AI middleware for power wheelchairs competing in the NVIDIA x Nebius Global AI Hackathon. "
        "Provides real-time spatial vision inferences, differential-drive kinematic arbitration, "
        "and ADA accessibility standards lookup."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Enable CORS for local origins (Streamlit, MATLAB, local frontends)
local_origins = [
    "http://localhost",
    "http://localhost:8501",
    "http://localhost:8000",
    "http://localhost:3000",
    "http://localhost:5173",                         # Vite development server
    "http://127.0.0.1",
    "http://127.0.0.1:8501",
    "http://127.0.0.1:8000",
    "http://127.0.0.1:3000",
]
env_origins = [o.strip() for o in os.getenv("WAYLO_CORS_ORIGINS", "").split(",") if o.strip()]
cors_origins = list(dict.fromkeys(local_origins + env_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==============================================================================
# Pydantic Schemas
# ==============================================================================

class SpatialInferenceRequest(BaseModel):
    frame_metadata: str = Field(
        default="frame_rgbd_001",
        description="Sensor frame identifier or base64 visual token"
    )
    user_intent: str = Field(
        default="Align with Doorway",
        description="Target intent: 'Align with Doorway', 'Navigate Tight Corridor', 'Dock at Table', 'Emergency Stop Test'"
    )
    lidar_pose: Optional[dict] = Field(
        default=None,
        description="Optional simulated LiDAR pose {x, y, heading_deg, door_width_m}. When given, the ray-cast scan "
                    "summary (ranges, detected opening) is added to the model prompt as real sensor context."
    )
    steering_angle_deg: float = Field(
        default=0.0,
        ge=-45.0,
        le=45.0,
        description="Manual steering angle command in degrees [-45, +45]"
    )
    velocity_mps: float = Field(
        default=0.8,
        ge=0.0,
        le=2.0,
        description="Desired forward velocity in m/s [0.0 to 2.0]"
    )
    left_sensor_dist: Optional[float] = Field(
        default=None,
        description="Optional ultrasonic/LiDAR rangefinder reading on the left side (meters)"
    )
    right_sensor_dist: Optional[float] = Field(
        default=None,
        description="Optional ultrasonic/LiDAR rangefinder reading on the right side (meters)"
    )
    forward_sensor_dist: Optional[float] = Field(
        default=None,
        description="Optional forward LiDAR rangefinder reading (meters)"
    )
    query_accessibility: bool = Field(
        default=False,
        description="Whether to query Tavily for real-time accessibility standards"
    )
    accessibility_query: Optional[str] = Field(
        default=None,
        description="Custom query for Tavily accessibility search"
    )

class SpatialInferenceResponse(BaseModel):
    status: str
    source: str
    model: str
    user_intent: str
    steering_correction_deg: float
    arbitration_alpha: float
    speed_buffer_override: str
    recommended_velocity: str
    clearance_left: float
    clearance_right: float
    hazard_risk_score: int
    emergency_stop: bool
    time_to_collision_sec: float
    spatial_summary: str
    accessibility_context: Optional[str] = None
    api_notice: Optional[str] = None

class KinematicsBlendRequest(BaseModel):
    user_linear_vel: float = Field(
        default=0.8,
        description="User commanded linear velocity (m/s)"
    )
    user_steering_deg: float = Field(
        default=0.0,
        description="User commanded steering angle in degrees"
    )
    copilot_correction_deg: float = Field(
        default=0.0,
        description="Copilot angular adjustment recommendation in degrees"
    )
    copilot_linear_vel: Optional[float] = Field(
        default=None,
        description="Copilot recommended safe velocity (m/s)"
    )
    arbitration_alpha: Optional[float] = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Shared-autonomy blending weight alpha in [0, 1]"
    )
    wheelbase_m: float = Field(
        default=0.60,
        gt=0.0,
        description="Wheelchair track width / wheelbase L in meters"
    )
    wheel_radius_m: float = Field(
        default=0.16,
        gt=0.0,
        description="Wheel radius r in meters"
    )
    max_accel_mps2: float = Field(
        default=2.0,
        gt=0.0,
        description="Maximum braking deceleration in m/s^2"
    )
    obstacle_distance_m: Optional[float] = Field(
        default=None,
        description="Measured distance to the nearest obstacle ahead (m). Triggers AEB when within stopping distance."
    )

class KinematicsBlendResponse(BaseModel):
    blended_linear_vel_mps: float
    blended_angular_vel_rad_s: float
    blended_steering_deg: float
    left_wheel_rad_s: float
    right_wheel_rad_s: float
    left_wheel_mps: float
    right_wheel_mps: float
    stopping_distance_m: float
    arbitration_alpha: float
    is_emergency_stop: bool

class AccessibilitySearchRequest(BaseModel):
    query: Optional[str] = Field(
        default=None,
        description="Custom search query. Omit it to search for the selected region's own standard."
    )
    region: str = Field(
        default="US",
        description="Regional standard jurisdiction (US, UK, EU, AU, CA, GLOBAL)"
    )

class AccessibilitySearchResponse(BaseModel):
    query: str
    region: str
    region_name: str
    standard_code: str
    min_doorway_width_m: float
    source: str
    standards_context: str
    standard_specs: Dict[str, Any]

class MatlabTelemetryPacket(BaseModel):
    timestamp: float = Field(default_factory=time.time)
    x: float = Field(default=0.0, description="X coordinate (m)")
    y: float = Field(default=0.0, description="Y coordinate (m)")
    z: Optional[float] = Field(default=0.0, description="Optional Z coordinate (m)")
    theta_rad: float = Field(default=0.0, description="Heading angle in radians")
    linear_velocity: float = Field(default=0.8, description="Linear velocity (m/s)")
    user_steering_deg: float = Field(default=0.0, description="User steering angle (deg)")
    left_clearance: Optional[float] = Field(default=0.4, description="Left clearance (m)")
    right_clearance: Optional[float] = Field(default=0.4, description="Right clearance (m)")
    scenario: Optional[str] = Field(default="Doorway", description="Scenario identifier")

class CopilotStepRequest(BaseModel):
    user_intent: str = Field(
        default="align_doorway",
        description="User navigational intent (e.g. align_doorway, navigate_corridor)"
    )
    manual_steering_deg: float = Field(
        default=0.0,
        description="Manual steering angle command in degrees"
    )
    speed_input: float = Field(
        default=0.8,
        description="Desired forward velocity in m/s"
    )
    current_pose_x: float = Field(
        default=0.0,
        description="Current wheelchair X coordinate in meters"
    )
    current_pose_y: float = Field(
        default=0.0,
        description="Current wheelchair Y coordinate in meters"
    )
    current_heading_deg: float = Field(
        default=0.0, description="Current heading in degrees, clockwise from +y (toward the door)"
    )
    door_width_m: float = Field(default=1.4, ge=0.70, le=2.0, description="Clear door opening in meters")

class VoiceCommandRequest(BaseModel):
    command: Optional[str] = Field(default=None, description="Natural language spoken mobility instruction from user")
    utterance: Optional[str] = Field(default=None, description="Spoken instruction alias")

    def get_text(self) -> str:
        return self.command or self.utterance or "Give me more room on the door"

class IncidentNarrationRequest(BaseModel):
    event: Optional[Dict[str, Any]] = Field(default=None, description="Sanitized mobility event telemetry dictionary")
    event_type: Optional[str] = None
    peak_risk: Optional[float] = None
    speed_mps: Optional[float] = None
    min_clearance_m: Optional[float] = None
    alpha: Optional[float] = None
    user_profile: Optional[str] = None

    def get_event(self) -> Dict[str, Any]:
        if self.event:
            return self.event
        return {
            "event_type": self.event_type or "doorway_centering_assist",
            "peak_risk": self.peak_risk if self.peak_risk is not None else 0.82,
            "speed_mps": self.speed_mps if self.speed_mps is not None else 0.85,
            "min_clearance_m": self.min_clearance_m if self.min_clearance_m is not None else 0.07,
            "alpha": self.alpha if self.alpha is not None else 0.65,
            "user_profile": self.user_profile or "Hand tremor 2.5 deg with heading drift"
        }

class LedgerEventRequest(BaseModel):
    event_type: str = Field(..., description="One of: assist_engaged, near_miss, scrape, collision, human_rescue")
    timestamp_s: Optional[float] = Field(default=None, description="Event timestamp in seconds")
    details: Optional[Dict[str, Any]] = Field(default=None, description="Optional telemetry metadata")

# ==============================================================================
# API Endpoints
# ==============================================================================

def get_system_overview():
    """Returns system status, active Nebius model, and API route index."""
    has_nebius = bool(get_api_key())
    return {
        "project": "WAYLO",
        "tagline": "YOUR WORLD. YOUR WAY.",
        "description": "Shared-Autonomy Spatial Copilot for Power Wheelchairs",
        "track": "NVIDIA x Nebius Global AI Hackathon (Physical AI)",
        "nebius_cloud_status": "ACTIVE_AUTHENTICATED" if has_nebius else "OFFLINE_SIMULATION_FALLBACK",
        "default_model": DEFAULT_MODEL,
        "endpoints": {
            "health": "/health",
            "overview": "/api/overview",
            "copilot_step": "/api/v1/copilot-step",
            "voice_command": "/api/v1/voice-command",
            "narrate_incident": "/api/v1/narrate-incident",
            "nebius_audit": "/api/nebius/audit",
            "ledger_events": "/api/v1/ledger/events",
            "ledger_metrics": "/api/v1/ledger/metrics",
            "ledger_reset": "/api/v1/ledger/reset",
            "spatial_analyze": "/api/spatial/analyze",
            "kinematics_blend": "/api/kinematics/blend",
            "accessibility_search": "/api/accessibility/search",
            "monte_carlo_summary": "/api/monte-carlo/summary",
            "monte_carlo_sensitivity": "/api/monte-carlo/sensitivity",
            "depth_benchmark": "/api/depth-benchmark/results",
            "scenarios": "/api/scenarios",
            "matlab_telemetry": "/api/matlab/telemetry",
            "documentation": "/docs"
        }
    }

root_overview = get_system_overview

@app.get("/", summary="WAYLO Unified Web Entrypoint", tags=["System"])
def root_entry():
    """Serves the unified web frontend SPA, or API overview if frontend is not built."""
    index_target = WEB_DIST / "index.html"
    if index_target.exists():
        return FileResponse(index_target)
    return get_system_overview()

@app.get("/health", summary="Healthcheck & Services Status", tags=["System"])
def healthcheck():
    """Verifies backend operational status and Nebius / Tavily integrations."""
    nebius_key = get_api_key()
    tavily_key = os.getenv("TAVILY_API_KEY")
    has_tavily = bool(tavily_key and tavily_key not in ("your_tavily_api_key_here", "tvly-your_tavily_key_here"))

    return {
        "status": "HEALTHY",
        "timestamp": time.time(),
        "services": {
            "nebius_ai_studio": {
                "configured": bool(nebius_key),
                "base_url": DEFAULT_NEBIUS_BASE_URL,
                "model": DEFAULT_MODEL
            },
            "tavily_search": {
                "configured": has_tavily
            },
            "kinematics_engine": {
                "status": "ONLINE",
                "model": "Differential Drive Unicycle (Wheelbase L=0.6m, r=0.16m)"
            }
        }
    }

@app.get("/api/nebius/audit", summary="Nebius Call Audit Log", tags=["System"])
def nebius_audit_endpoint():
    """Returns audit log of all Nebius Token Factory calls including model, latency, tokens, and source."""
    calls = get_nebius_audit_log()
    return {
        "status": "SUCCESS",
        "total_calls": len(calls),
        "calls": calls
    }

@app.post("/api/v1/voice-command", summary="Compile Voice Command via Nebius", tags=["Reasoning"])
def voice_command_endpoint(req: VoiceCommandRequest):
    """
    Translates spoken mobility instruction into bounded parameters via NVIDIA Nemotron.
    The deterministic safety layer strictly bounds speed_cap_mps to [0.2, 1.0].
    """
    return compile_voice_command(text=req.get_text())

@app.post("/api/v1/narrate-incident", summary="Caregiver Incident Summary via Nebius", tags=["Reasoning"])
def narrate_incident_endpoint(req: IncidentNarrationRequest):
    """
    Produces plain-English caregiver summary for a mobility event using only sanitized fields.
    """
    return narrate_incident(sanitized_event=req.get_event())

# --- Ledger Endpoints ---
@app.get("/api/v1/ledger/events", summary="Get Mobility Ledger Events", tags=["Ledger"])
def ledger_events_endpoint():
    """Returns all recorded mobility events from the ledger."""
    ledger = get_global_ledger()
    return {"status": "SUCCESS", "total_events": len(ledger.events), "events": ledger.events}

@app.post("/api/v1/ledger/event", summary="Log Mobility Event to Ledger", tags=["Ledger"])
def ledger_log_event_endpoint(req: LedgerEventRequest):
    """Logs a single event (assist_engaged, near_miss, scrape, collision, human_rescue)."""
    ledger = get_global_ledger()
    try:
        record = ledger.log_event(event_type=req.event_type, timestamp_s=req.timestamp_s, details=req.details)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "SUCCESS", "event": record}

@app.get("/api/v1/ledger/metrics", summary="Get Cumulative Mobility Metrics", tags=["Ledger"])
def ledger_metrics_endpoint(
    collision_cost_usd: Optional[float] = None,
    scrape_cost_usd: Optional[float] = None
):
    """
    Computes independence ratio, assisted time, corrections saved, and estimated repair cost avoided.
    Cost assumptions are fully configurable and labeled as assumptions.
    """
    ledger = get_global_ledger()
    custom_assumptions = None
    if collision_cost_usd is not None or scrape_cost_usd is not None:
        custom_assumptions = dict(ledger.cost_assumptions)
        if collision_cost_usd is not None:
            custom_assumptions["collision_repair_cost_usd"] = collision_cost_usd
        if scrape_cost_usd is not None:
            custom_assumptions["scrape_repair_cost_usd"] = scrape_cost_usd
    return ledger.compute_metrics(cost_assumptions=custom_assumptions)

@app.post("/api/v1/ledger/reset", summary="Reset Mobility Ledger", tags=["Ledger"])
def ledger_reset_endpoint():
    """Clears all logged events and resets metrics."""
    ledger = get_global_ledger()
    ledger.clear()
    return {"status": "SUCCESS", "message": "Mobility ledger reset successfully"}

def intent_is_stop(intent: str) -> bool:
    return any(w in intent.lower() for w in ("stop", "emergency", "halt"))


def local_copilot_step(x: float, y: float, heading_rad: float, steering_deg: float, speed_mps: float,
                       door_width_m: float = 1.4, stop_requested: bool = False,
                       measured_left: Optional[float] = None,
                       measured_right: Optional[float] = None) -> Dict[str, Any]:
    """
    One local control step at a given pose. Never calls the cloud.
    Steering and heading are clockwise-positive (positive = right).
    """
    scan = perception.lidar_scan(perception.build_room(door_width_m), x, y, heading_rad)
    gap = perception.detect_gap(scan, y)
    left, right = perception.side_clearances(scan)
    alpha, risk, correction = 0.0, 0.0, 0.0
    if gap is not None:
        target = simulation.copilot_target(gap, x, y, heading_rad)
        left, right = max(0.0, target["clear_left"]), max(0.0, target["clear_right"])
        alpha, risk = target["alpha"], target["risk"]
        if target["phi"] is not None:
            correction = math.degrees(target["phi"] - heading_rad) - steering_deg
    if measured_left is not None:
        left = measured_left
    if measured_right is not None:
        right = measured_right
    distance, _ = perception.path_ahead(scan, gap)
    is_stop = stop_requested or core.aeb_required(speed_mps, distance)
    alpha = max(alpha, core.compute_alpha(risk, min(left, right), is_stop))
    speed = 0.0 if is_stop else core.blend(speed_mps, min(speed_mps, 0.65), alpha)
    return {
        "copilot_correction_deg": round(correction, 2),
        "copilot_angle": round(steering_deg + correction, 2),
        "arbitration_alpha": round(alpha, 3),
        "clearance_deficit": round(max(0.0, core.SAFE_CLEARANCE_M - min(left, right)), 3),
        "final_angle": round(steering_deg + alpha * correction, 2),
        "final_speed": round(speed, 3),
        "clearance_left": round(left, 3),
        "clearance_right": round(right, 3),
        "obstacle_distance_m": round(distance, 3),
        "emergency_stop": is_stop,
        "hazard_risk_score": int(round(100 if is_stop else risk)),
        "spatial_summary": perception.scan_summary_text(scan, gap),
        "inference_source": "local_geometry"
    }


def yaw_rate(v: float, steering_deg: float, wheelbase_m: float = core.WHEELBASE_M) -> float:
    """Clockwise-positive yaw rate for a steering angle, held inside the comfort limit."""
    steer = math.radians(core.clamp(steering_deg, -80.0, 80.0))
    return core.clamp(v / wheelbase_m * math.tan(steer), -core.MAX_YAW_RATE, core.MAX_YAW_RATE)


@app.post(
    "/api/v1/copilot-step",
    summary="Shared-Autonomy Single Step Arbitration",
    tags=["Copilot"]
)
def copilot_step(req: CopilotStepRequest):
    """
    Step-by-step shared-autonomy arbitration endpoint. Runs entirely locally (no cloud call):
    - Ray-casts a simulated LiDAR scan at the supplied pose and detects the doorway from it.
    - Applies the same control law and emergency-braking check as the closed-loop simulator.
    - Blends human vs. AI inputs: final_angle = (1 - alpha) * user_angle + alpha * copilot_angle.
    """
    step = local_copilot_step(
        x=req.current_pose_x, y=req.current_pose_y, heading_rad=math.radians(req.current_heading_deg),
        steering_deg=req.manual_steering_deg, speed_mps=req.speed_input, door_width_m=req.door_width_m,
        stop_requested=intent_is_stop(req.user_intent))
    return {
        "status": "SUCCESS",
        "user_intent": req.user_intent,
        "current_pose": {"x": req.current_pose_x, "y": req.current_pose_y},
        "manual_steering_deg": req.manual_steering_deg,
        "user_angle": req.manual_steering_deg,
        "speed_input": req.speed_input,
        "alpha": step["arbitration_alpha"],
        "blended_steering_deg": step["final_angle"],
        "clearance_left_m": step["clearance_left"],
        "clearance_right_m": step["clearance_right"],
        **step
    }

@app.post(
    "/api/spatial/analyze",
    response_model=SpatialInferenceResponse,
    summary="Perception-to-Trajectory Copilot Inference",
    tags=["Perception"]
)
def analyze_spatial_telemetry(payload: SpatialInferenceRequest):
    """
    Submits user steering, velocity, and visual frame context to NVIDIA Nemotron / Cosmos on
    Nebius AI Cloud. Computes clearance buffers, hazard risk score, and shared-autonomy correction.
    """
    access_context = None
    if payload.query_accessibility or payload.accessibility_query:
        query = payload.accessibility_query or f"wheelchair standard for {payload.user_intent}"
        res = fetch_accessibility_context(query)
        access_context = res.get("formatted_context", str(res)) if isinstance(res, dict) else str(res)

    frame_text = payload.frame_metadata
    if payload.lidar_pose:
        lp = payload.lidar_pose
        room = perception.build_room(float(lp.get("door_width_m", 1.4)))
        scan = perception.lidar_scan(room, float(lp.get("x", 0.0)), float(lp.get("y", 0.5)),
                                     math.radians(float(lp.get("heading_deg", 0.0))))
        frame_text = f"{frame_text}. {perception.scan_summary_text(scan, perception.detect_gap(scan, float(lp.get('y', 0.5))))}"

    raw_result = analyze_spatial_frame(
        image_payload=frame_text,
        user_intent=payload.user_intent,
        steering_deg=payload.steering_angle_deg,
        speed_mps=payload.velocity_mps,
        accessibility_context=access_context
    )

    if payload.left_sensor_dist is not None:
        raw_result["clearance_left"] = round(payload.left_sensor_dist, 2)
    if payload.right_sensor_dist is not None:
        raw_result["clearance_right"] = round(payload.right_sensor_dist, 2)
    if payload.left_sensor_dist is not None or payload.right_sensor_dist is not None:
        min_clear = min(raw_result["clearance_left"], raw_result["clearance_right"])
        raw_result["arbitration_alpha"] = round(max(
            float(raw_result.get("arbitration_alpha", 0.0)),
            core.compute_alpha(float(raw_result.get("hazard_risk_score", 0)), min_clear,
                               bool(raw_result.get("emergency_stop", False)))), 3)

    if payload.forward_sensor_dist is not None:
        distance = payload.forward_sensor_dist
        if core.aeb_required(payload.velocity_mps, distance):
            raw_result.update({
                "emergency_stop": True, "arbitration_alpha": 1.0, "hazard_risk_score": 100,
                "recommended_velocity": "0.0 m/s", "speed_buffer_override": "EMERGENCY_BRAKE",
                "time_to_collision_sec": 0.0,
                "spatial_summary": f"Obstacle measured {distance:.2f} m ahead, inside the stopping distance. Stop."
            })
        elif not raw_result["emergency_stop"]:
            raw_result["time_to_collision_sec"] = round(distance / max(0.05, payload.velocity_mps), 2)

    return SpatialInferenceResponse(**raw_result)

@app.post(
    "/api/kinematics/blend",
    response_model=KinematicsBlendResponse,
    summary="Physical Shared-Autonomy Kinematic Blending",
    tags=["Kinematics"]
)
def blend_kinematics(req: KinematicsBlendRequest):
    """
    Executes the shared-autonomy mathematical arbitration model:
        v_final = (1 - alpha) * v_user + alpha * v_copilot
        theta_final = (1 - alpha) * theta_user + alpha * (theta_user + copilot_correction)

    Converts linear and angular velocities into differential drive wheel velocities:
        v_R = v - (omega * L) / 2
        v_L = v + (omega * L) / 2        (omega and steering are positive to the right)
        omega_wheel = v_wheel / r
    """
    alpha = max(0.0, min(1.0, req.arbitration_alpha if req.arbitration_alpha is not None else 0.5))
    copilot_vel = req.copilot_linear_vel if req.copilot_linear_vel is not None else req.user_linear_vel

    v = (1.0 - alpha) * req.user_linear_vel + alpha * copilot_vel
    # Brake for the faster of the current command and the blend: the chair is already moving at v_user.
    v_brake = max(v, req.user_linear_vel)
    stopping_dist = core.stopping_distance(v_brake, a_max=req.max_accel_mps2)
    is_emergency = core.aeb_required(v_brake, req.obstacle_distance_m, a_max=req.max_accel_mps2)
    if is_emergency:
        v = 0.0
        alpha = 1.0

    blended_steering_deg = req.user_steering_deg + (alpha * req.copilot_correction_deg)
    omega = yaw_rate(v, blended_steering_deg, req.wheelbase_m)
    wheels = core.wheel_speeds(v, omega, req.wheelbase_m, req.wheel_radius_m)

    return KinematicsBlendResponse(
        blended_linear_vel_mps=round(v, 3),
        blended_angular_vel_rad_s=round(omega, 3),
        blended_steering_deg=round(blended_steering_deg, 2),
        left_wheel_rad_s=round(wheels["left_rad_s"], 3),
        right_wheel_rad_s=round(wheels["right_rad_s"], 3),
        left_wheel_mps=round(wheels["left_mps"], 3),
        right_wheel_mps=round(wheels["right_mps"], 3),
        stopping_distance_m=round(stopping_dist, 3),
        arbitration_alpha=alpha,
        is_emergency_stop=is_emergency
    )

@app.post(
    "/api/accessibility/search",
    response_model=AccessibilitySearchResponse,
    summary="Live Accessibility Code Search via Tavily",
    tags=["Accessibility"]
)
def search_accessibility_standards(req: AccessibilitySearchRequest):
    """Queries Tavily API or standards catalog for regional doorway accessibility regulations."""
    spec = fetch_regional_doorway_spec(region=req.region, query_override=req.query)
    specs = get_standard_specs()
    return AccessibilitySearchResponse(
        query=req.query or "",
        region=spec["region"],
        region_name=spec["region_name"],
        standard_code=spec["standard_code"],
        min_doorway_width_m=spec["min_doorway_width_m"],
        source=spec["source"],
        standards_context=spec["formatted_context"],
        standard_specs=specs
    )

# ------------------------------------------------------------------------------
# Closed-loop simulation and simulated LiDAR perception
# ------------------------------------------------------------------------------
class ClosedLoopRequest(BaseModel):
    scenario_id: Literal["doorway_centering", "corridor_navigation", "table_docking", "dynamic_obstacle"] = Field(
        default="doorway_centering", description="Indoor navigation scenario to simulate"
    )
    drift_deg: float = Field(default=14.0, ge=-45, le=45, description="Driver heading drift (degrees)")
    speed_mps: float = Field(default=0.85, gt=0.1, le=1.8)
    door_width_m: float = Field(default=1.4, ge=0.80, le=2.0, description="Clear door opening (ADA minimum 0.815 m)")
    tremor_deg: float = Field(default=2.0, ge=0, le=8, description="Hand-tremor amplitude (degrees)")
    duration_s: float = Field(default=9.0, gt=1, le=20)
    reaction_delay_s: Optional[float] = Field(default=0.35, ge=0.05, le=1.0)
    visual_gain: Optional[float] = Field(default=1.2, ge=0.2, le=3.0)
    fatigue_rate: Optional[float] = Field(default=0.05, ge=0.0, le=0.2)

class ScanRequest(BaseModel):
    x: float = 0.0
    y: float = 0.5
    heading_deg: float = 0.0
    door_width_m: float = 1.4

def _downsample(sim: dict, step: int = 5) -> dict:
    out = {k: [round(float(x), 3) for x in v[::step]] for k, v in sim.items() if k != "summary"}
    out["summary"] = sim["summary"]
    n = len(out.get("t", []))
    phi_list = out.get("phi_deg", out.get("phi", [0.0] * n))
    cl_list = out.get("clear_left", out.get("clear_l", [0.5] * n))
    cr_list = out.get("clear_right", out.get("clear_r", [0.5] * n))
    fr_list = out.get("front_range", [4.0] * n)
    aeb_list = out.get("aeb", [0] * n)
    out["trajectory"] = [
        {
            "t": out["t"][i],
            "x": out["x"][i],
            "y": out["y"][i],
            "phi": float(phi_list[i]) if i < len(phi_list) else 0.0,
            "v": float(out["v"][i]) if i < len(out["v"]) else 0.8,
            "alpha": float(out["alpha"][i]) if i < len(out["alpha"]) else 0.0,
            "risk": float(out["risk"][i]) if i < len(out["risk"]) else 0.0,
            "clear_left": float(cl_list[i]) if i < len(cl_list) else 0.5,
            "clear_right": float(cr_list[i]) if i < len(cr_list) else 0.5,
            "front_range": float(fr_list[i]) if i < len(fr_list) else 4.0,
            "aeb": bool(aeb_list[i]) if i < len(aeb_list) else False,
        }
        for i in range(n)
    ]
    return out

@app.post("/api/simulate/closed-loop", summary="Unassisted vs WAYLO closed-loop doorway run", tags=["Simulation"])
def simulate_closed_loop(req: ClosedLoopRequest):
    """Runs the same driver input twice (no assist, then WAYLO) through a simulated LiDAR doorway."""
    params = req.model_dump()
    res = simulation.compare(**params)
    # Simulated runs feed the demo ledger. The fair baseline is the driver who corrects alone.
    get_global_ledger().record_sim_run(
        res["waylo"], door_width_m=req.door_width_m,
        unassisted_collision=res["corrective"]["summary"]["collision"])
    return {
        "params": params,
        "unassisted": _downsample(res["unassisted"]),
        "corrective": _downsample(res.get("corrective", res["unassisted"])),
        "waylo": _downsample(res["waylo"])
    }

PHYSICS_HINT = "3D physics is not installed. Run: pip install -r requirements-sim.txt"


def require_physics() -> None:
    if not physics3d.AVAILABLE:
        raise HTTPException(status_code=503, detail=PHYSICS_HINT)


def playback_frames(states: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every second 50 Hz state (25 Hz), always including the last, rounded for transport."""
    kept = states[::2] + ([states[-1]] if len(states) % 2 == 0 else [])
    return [{k: round(v, 4) if isinstance(v, float) else v for k, v in s.items()} for s in kept]


class PhysicsManeuverRequest(BaseModel):
    maneuver: Literal["straight_stop", "turn", "spin"] = "straight_stop"
    chair: Literal["compact", "standard", "wide"] = "standard"
    speed_mps: float = Field(default=0.8, ge=0.2, le=1.2)
    yaw_rate: float = Field(default=0.6, ge=-core.MAX_YAW_RATE, le=core.MAX_YAW_RATE,
                            description="rad/s, clockwise-positive. Ignored for straight_stop.")
    slope_deg: float = Field(default=0.0, ge=-15.0, le=15.0, description="Positive drives uphill")
    friction: float = Field(default=0.9, ge=0.05, le=1.0, description="Tyre-floor friction coefficient")


@app.post("/api/physics/maneuver", summary="3D rigid-body manoeuvre checked against hand calculations",
          tags=["Simulation"])
def physics_maneuver(req: PhysicsManeuverRequest):
    require_physics()
    if req.maneuver != "straight_stop" and abs(req.yaw_rate) < 0.1:
        raise HTTPException(status_code=422, detail="Turning manoeuvres need a turn rate of at least 0.1 rad/s")
    result = physics3d.run_maneuver(**req.model_dump())
    result["frames"] = playback_frames(result.pop("states"))
    return result


class WorldRunRequest(BaseModel):
    world_id: str
    chair: Literal["compact", "standard", "wide"] = "standard"
    seed: int = Field(default=42, ge=0, le=1_000_000)
    sensor_fault: Literal["none", "lidar_dead", "lidar_dirty", "lidar_frozen", "camera_dead", "camera_noisy",
                          "lidar_silent", "lidar_late", "lidar_flicker", "odometry_stuck", "odometry_drift",
                          "joystick_stuck", "motor_dead"] = Field(default="none", description="Starts after 3 s and stays")
    mode: Literal["route", "driver", "hand_tuned", "assisted"] = "route"
    drift_deg: float = Field(default=10.0, ge=0, le=20, description="How far the simulated driver pulls to one side")
    override: bool = Field(default=False, description="The driver holds manual override from 4 to 8 s")


@app.get("/api/worlds", summary="3D worlds the chair can drive through", tags=["Simulation"])
def list_worlds():
    return {"worlds": [worlds.describe(w) for w in worlds.load_worlds().values()]}


@app.post("/api/worlds/run", summary="Drive a 3D world on a fixed route, with the simulated driver alone, or with a controller helping",
          tags=["Simulation"])
def run_world(req: WorldRunRequest):
    world = worlds.load_worlds().get(req.world_id)
    if world is None:
        raise HTTPException(status_code=404, detail=f"Unknown world '{req.world_id}'")
    require_physics()
    result = worlds.run_world(world, req.chair, req.seed, sensor_fault=req.sensor_fault, mode=req.mode,
                              drift_deg=req.drift_deg, override=req.override)
    result.pop("timing_ms")                          # host timings differ on every run
    result["frames"] = playback_frames(result["frames"])
    return result


class HomeCheckRequest(BaseModel):
    home: Dict[str, Any]                             # checked below, to answer with one plain sentence
    chair: home.ChairSize = home.ChairSize()
    region: Literal["US", "UK", "EU", "AU", "CA", "GLOBAL"] = "US"
    suggest: bool = Field(default=False, description="Also look for changes that open up more of the home (slower)")


@app.get("/api/home/sample", summary="An invented home plan to start from", tags=["Home check"])
def home_sample():
    return json.loads((PROJECT_ROOT / "data" / "homes" / "small_flat.json").read_text(encoding="utf-8"))


@app.post("/api/home/check", summary="Where does this wheelchair fit in this home?", tags=["Home check"])
def home_check(req: HomeCheckRequest):
    """Geometry only, on this server. The plan is not stored and not sent anywhere else."""
    try:
        plan = home.Home.model_validate(req.home)
        world = home.to_world(plan)
    except ValidationError as exc:
        problem = exc.errors()[0]
        where = " > ".join(str(p + 1) if isinstance(p, int) else p for p in problem["loc"])
        text = problem["msg"].removeprefix("Value error, ")
        raise HTTPException(status_code=422, detail=f"Problem in the plan: {text}" + (f" ({where})" if where else "")) from exc
    report = home.check(plan, req.chair, req.region, req.suggest)
    return {**report, "world": worlds.describe(world), "drive_chair": home.closest_chair(req.chair)}


MAX_LIVE_SESSIONS = 2                # each one keeps a processor core busy
MAX_LIVE_S = 20 * 60
LIVE_STEPS = 2                       # control steps between pictures: 25 pictures a second
_live_sessions = 0


def _same_site(ws: WebSocket) -> bool:
    """Browsers do not apply CORS to WebSockets, so another website could otherwise connect to this computer."""
    origin = ws.headers.get("origin")
    return origin is None or origin in cors_origins or urlsplit(origin).netloc == ws.headers.get("host")


@app.websocket("/api/live")
async def live_drive(ws: WebSocket):
    """Drive a 3D world by hand. The first message starts the session; see backend/live.py for the rest."""
    global _live_sessions
    if not _same_site(ws):
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await ws.accept()

    async def refuse(reason: str):
        await ws.send_json({"error": reason})
        await ws.close()

    if _live_sessions >= MAX_LIVE_SESSIONS:
        return await refuse("Too many live sessions are open. Close another tab and try again.")
    _live_sessions += 1
    listener = None
    try:
        begin = live.StartMessage.model_validate_json(await asyncio.wait_for(ws.receive_text(), 10))
        world = await asyncio.to_thread(begin.world)
        if world is None:
            return await refuse("Unknown world")
        if not physics3d.AVAILABLE:
            return await refuse(PHYSICS_HINT)
        drive = await asyncio.to_thread(live.LiveDrive, world, begin.chair, begin.seed, begin.assist)
        inbox: List[live.LiveMessage] = []

        async def listen():
            while True:
                inbox.append(live.LiveMessage.model_validate_json(await ws.receive_text()))

        def advance():
            for _ in range(LIVE_STEPS):
                drive.step(time.monotonic())

        listener = asyncio.create_task(listen())
        await ws.send_json({"spec": physics3d.spec_dict(drive.scene.sim.spec), **drive.snapshot()})
        period = LIVE_STEPS * physics3d.CONTROL_DT
        began = due = time.monotonic()
        pace, last_reading = 1.0, None
        while not listener.done():
            if time.monotonic() - began > MAX_LIVE_S:
                return await refuse("This session reached its 20-minute limit. Start again to continue.")
            while inbox:
                drive.receive(inbox.pop(0), time.monotonic())
            started = time.monotonic()
            await asyncio.to_thread(advance)
            picture = drive.snapshot()
            if picture["reading"] is last_reading:
                picture.pop("reading")               # unchanged since the last picture
            else:
                last_reading = picture["reading"]
            due += period
            wait = due - time.monotonic()
            if wait < -0.25:                         # this computer is too slow: slow the world, never skip steps
                due = time.monotonic()
            pace += 0.05 * (min(1.0, period / max(time.monotonic() - started, 1e-6)) - pace)
            await ws.send_json({**picture, "pace": round(pace, 2)})
            await asyncio.sleep(max(0.0, wait))
        listener.result()                            # raises whatever ended the listener
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    except ValidationError:
        await refuse("The page sent a message the simulator does not understand. Reload the page.")
    finally:
        _live_sessions -= 1
        if listener:
            listener.cancel()


@app.post("/api/perception/scan", summary="Simulated 2D LiDAR scan and doorway detection", tags=["Perception"])
def perception_scan(req: ScanRequest):
    room = perception.build_room(req.door_width_m)
    scan = perception.lidar_scan(room, req.x, req.y, math.radians(req.heading_deg))
    gap = perception.detect_gap(scan, req.y)
    left, right = perception.side_clearances(scan)
    return {
        "ranges_m": [round(float(r), 3) for r in scan["ranges"]],
        "front_range_m": round(perception.front_range(scan), 3),
        "side_clearance_left_m": round(left, 3),
        "side_clearance_right_m": round(right, 3),
        "doorway": gap,
        "summary_text": perception.scan_summary_text(scan, gap)
    }

@app.get("/api/scenarios", summary="Predefined Indoor Physical Scenarios", tags=["Scenarios"])
def get_indoor_scenarios():
    """Returns geometric definitions of benchmark indoor testing scenarios."""
    return {
        "scenarios": [
            {
                "id": "doorway_centering",
                "name": "Align with Doorway",
                "description": "Centering through a 1.4m doorway threshold between two walls at Y=4.5m",
                "boundary_x": [-2.8, 2.8],
                "doorway_opening": [-0.7, 0.7],
                "doorway_y": 4.5,
                "target_point": [0.0, 5.0],
                "default_steering_deg": 12.0
            },
            {
                "id": "corridor_navigation",
                "name": "Navigate Tight Corridor",
                "description": "1.4m corridor bounded between X=-0.7m and X=+0.7m from Y=1.5m to the doorway at Y=4.5m",
                "boundary_x": [-0.7, 0.7],
                "corridor_length_m": 3.0,
                "target_point": [0.0, 5.0],
                "default_steering_deg": -15.0
            },
            {
                "id": "table_docking",
                "name": "Dock at Table",
                "description": "Approaching a desk face centered at Y=3.25m; evaluate collision avoidance and emergency stopping",
                "table_bounds": {"x_min": -0.6, "x_max": 0.6, "y_min": 3.25, "y_max": 3.45},
                "docking_point": [0.0, 2.6],
                "default_steering_deg": 8.0
            },
            {
                "id": "dynamic_obstacle",
                "name": "Emergency Stop Test",
                "description": "A 0.24m-radius obstacle appears at Y=3.2m after 1.5s and crosses the chair path",
                "obstacle_pos": [-0.75, 3.2],
                "safety_radius_m": 0.24,
                "default_steering_deg": 0.0
            }
        ]
    }

@app.post("/api/matlab/telemetry", summary="MATLAB / Simulink Telemetry Bridge", tags=["MATLAB"])
def matlab_telemetry_hook(packet: MatlabTelemetryPacket):
    """
    Dedicated endpoint optimized for high-frequency polling from MATLAB / Simulink.
    Receives current physical pose (x, y, theta) and computes optimal control corrections.
    """
    sent = packet.model_fields_set
    step = local_copilot_step(
        x=packet.x, y=packet.y, heading_rad=packet.theta_rad,
        steering_deg=packet.user_steering_deg, speed_mps=packet.linear_velocity,
        stop_requested=intent_is_stop(packet.scenario or ""),
        measured_left=packet.left_clearance if "left_clearance" in sent else None,
        measured_right=packet.right_clearance if "right_clearance" in sent else None)
    blended_v = step["final_speed"]
    omega = yaw_rate(blended_v, step["final_angle"])
    wheels = core.wheel_speeds(blended_v, omega)

    return {
        "status": "ACK",
        "timestamp": time.time(),
        "input_pose": {"x": packet.x, "y": packet.y, "z": packet.z, "theta": packet.theta_rad},
        "copilot_correction_deg": step["copilot_correction_deg"],
        "arbitration_alpha": step["arbitration_alpha"],
        "blended_linear_vel": round(blended_v, 3),
        "blended_angular_vel": round(omega, 3),
        "left_wheel_speed": round(wheels["left_rad_s"], 3),
        "right_wheel_speed": round(wheels["right_rad_s"], 3),
        "emergency_stop": step["emergency_stop"],
        "hazard_risk_score": step["hazard_risk_score"],
        "spatial_summary": step["spatial_summary"]
    }

# ------------------------------------------------------------------------------
# Evaluation & Benchmark Endpoints
# ------------------------------------------------------------------------------
@app.get("/api/overview", summary="API Overview", tags=["System"])
def api_overview():
    """Explicit JSON system overview endpoint."""
    return root_overview()

@app.get("/api/monte-carlo/summary", summary="Monte Carlo Aggregate Results", tags=["Evaluation"])
def get_monte_carlo_summary():
    """Serves the empirical Monte Carlo benchmark summary (N=1000, 95% Wilson CIs)."""
    summary_path = PROJECT_ROOT / "data" / "monte_carlo" / "summary.json"
    if not summary_path.exists():
        raise HTTPException(status_code=404, detail="Monte Carlo summary data not found")
    with open(summary_path, "r", encoding="utf-8") as f:
        return json.load(f)

@app.get("/api/monte-carlo/sensitivity", summary="Physiological Sensitivity Sweep Data", tags=["Evaluation"])
def get_sensitivity_sweep():
    """Serves parsed rows from the physiological sensitivity sweep CSV."""
    sweep_path = PROJECT_ROOT / "data" / "monte_carlo" / "sensitivity.csv"
    if not sweep_path.exists():
        raise HTTPException(status_code=404, detail="Sensitivity sweep data not found")
    with open(sweep_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return {"status": "SUCCESS", "rows": list(reader)}

@app.get("/api/depth-benchmark/results", summary="Synthetic Depth Image Benchmark", tags=["Evaluation"])
def get_depth_benchmark_results():
    """Serves the depth benchmark results across 20 simulator-rendered indoor frames."""
    bench_path = PROJECT_ROOT / "data" / "depth_benchmark" / "benchmark_results.json"
    if not bench_path.exists():
        raise HTTPException(status_code=404, detail="Depth benchmark results not found")
    with open(bench_path, "r", encoding="utf-8") as f:
        return json.load(f)

# ------------------------------------------------------------------------------
# Single-Port Web Frontend Serving (Vite SPA)
# ------------------------------------------------------------------------------
WEB_DIST = PROJECT_ROOT / "web" / "dist"
WEB_ASSETS = WEB_DIST / "assets"
if WEB_ASSETS.is_dir():
    app.mount("/assets", StaticFiles(directory=str(WEB_ASSETS)), name="assets")

@app.get("/{full_path:path}", include_in_schema=False)
def serve_web_spa(full_path: str):
    # Pass through API and system documentation routes
    clean_path = full_path.strip("/")
    if clean_path.startswith("api") or clean_path in ("health", "docs", "redoc", "openapi.json"):
        raise HTTPException(status_code=404, detail=f"API route not found: /{clean_path}")

    if WEB_DIST.exists():
        web_root = WEB_DIST.resolve()
        file_target = (web_root / clean_path).resolve()
        if not file_target.is_relative_to(web_root):      # never serve anything outside the web build
            raise HTTPException(status_code=404, detail="Not found")
        if clean_path and file_target.is_file():
            return FileResponse(file_target)
        index_target = WEB_DIST / "index.html"
        if index_target.exists():
            return FileResponse(index_target)

    # When web frontend is not yet built, serve the API overview
    return root_overview()

# ==============================================================================
# Main Runner
# ==============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.getenv("CHAIRGUIDE_HOST", "127.0.0.1"), port=8000)
