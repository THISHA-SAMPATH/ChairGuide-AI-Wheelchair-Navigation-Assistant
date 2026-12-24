"""
Closed-loop doorway simulation: an unassisted chair versus the same chair with the WAYLO copilot.

User model: the driver holds a heading offset ("drift") with a little hand tremor on top.
Copilot: reads a simulated LiDAR scan, finds the doorway, estimates risk and clearance,
raises its authority alpha smoothly, steers toward the gap centre and brakes with AEB if needed.
"""
from __future__ import annotations

import math
import time
from typing import Optional

import numpy as np

from . import core
from .core import CHAIR_LENGTH_M, CHAIR_WIDTH_M
from .perception import (DOOR_Y, SENSOR_OFFSET_M, WALL_THICKNESS, build_room, detect_gap, front_range,
                         lidar_scan, path_ahead, sensor_healthy, side_clearances,
                         update_scenario_geometry)

DT = 0.02
START = (0.0, 0.5)
HEADING_GAIN = 2.5           # first-order heading tracking, 1/s
ALPHA_TAU_S = 0.25           # smoothing of the authority weight (no chattering handover)
LOOKAHEAD_M = 0.35           # aim point beyond the door plane
ODOM_SPEED_ERR = 0.02        # 1-sigma odometry scale error, speed
ODOM_YAW_ERR = 0.03          # 1-sigma odometry scale error, yaw rate
ASSIST_GAIN = 3.5            # heading-tracking gain of the powered chair when the copilot steers


def footprint_points(x: float, y: float, phi: float, n: int = 10) -> np.ndarray:
    """Sample points around the chair rectangle (centre x, y; heading phi)."""
    hw, hl = CHAIR_WIDTH_M / 2, CHAIR_LENGTH_M / 2
    xs = np.linspace(-hw, hw, n)
    ys = np.linspace(-hl, hl, n)
    pts = [(a, hl) for a in xs] + [(a, -hl) for a in xs] + [(-hw, b) for b in ys] + [(hw, b) for b in ys]
    pts = np.array(pts)
    s, c = math.sin(phi), math.cos(phi)
    wx = x + pts[:, 0] * c + pts[:, 1] * s
    wy = y - pts[:, 0] * s + pts[:, 1] * c
    return np.stack([wx, wy], axis=1)


def collides(room, x, y, phi) -> bool:
    p = footprint_points(x, y, phi)
    for (x0, y0, x1, y1) in room.slabs:
        if np.any((p[:, 0] >= x0) & (p[:, 0] <= x1) & (p[:, 1] >= y0) & (p[:, 1] <= y1)):
            return True
    return False


def door_clearance(room, x, y, phi) -> Optional[float]:
    """Smallest edge-to-jamb gap while any part of the chair is inside the door slab, else None."""
    p = footprint_points(x, y, phi)
    inside = (p[:, 1] >= DOOR_Y - 0.02) & (p[:, 1] <= DOOR_Y + WALL_THICKNESS + 0.02)
    if not np.any(inside):
        return None
    return float(room.door_width / 2 - np.max(np.abs(p[inside, 0])))


def _to_estimated_frame(scan: dict, x: float, y: float, phi: float) -> dict:
    """Rebuild scan hit points from ranges and bearings using the chair's own pose estimate."""
    ox, oy = x + SENSOR_OFFSET_M * math.sin(phi), y + SENSOR_OFFSET_M * math.cos(phi)
    ang = phi + scan["rel_angles"]
    hits = np.stack([ox + np.sin(ang) * scan["ranges"], oy + np.cos(ang) * scan["ranges"]], axis=1)
    return {**scan, "hits": hits, "origin": (ox, oy)}


def copilot_target(gap: dict, x: float, y: float, phi: float) -> dict:
    """
    Copilot proposal for one pose and one detected opening: risk, target authority, heading.
    Shared by the simulator and the single-step API so both use the same local control law.
    """
    dxw, dyw = gap["center_x"] - x, gap["center_y"] - y
    fwd = dyw * math.cos(phi) + dxw * math.sin(phi)
    lat = dxw * math.cos(phi) - dyw * math.sin(phi)
    slack = gap["width"] / 2 - CHAIR_WIDTH_M / 2
    proximity = core.clamp(1.1 - max(fwd, 0) / 5.0, 0.2, 1.0)
    risk = 100.0 * proximity * core.clamp(abs(lat) / max(slack, 0.05), 0.0, 1.0)
    out = {"fwd": fwd, "lat": lat, "risk": risk, "clear_left": slack - lat, "clear_right": slack + lat}
    if fwd > -0.2:                                  # approaching the door plane
        alpha = core.compute_alpha(risk, slack - abs(lat))
        # centring priority: take the authority needed to remove a visible lateral error
        if fwd < 3.0:
            alpha = max(alpha, min(1.0, abs(lat) / 0.15) * 0.95)
        return {**out, "alpha": alpha, "phi": phi + math.atan2(lat, max(fwd + LOOKAHEAD_M, 0.3))}
    return {**out, "alpha": 0.05, "phi": None}      # through the door: hand back


def run(assist_or_mode: bool | str = False, drift_deg: float = 14.0, speed_mps: float = 0.85, door_width_m: float = 1.4,
        tremor_deg: float = 2.0, duration_s: float = 9.0, seed: int = 7,
        reaction_delay_s: float = 0.35, visual_gain: float = 1.2, joystick_noise_deg: float = 1.0,
        fatigue_rate: float = 0.05, driver_model: Optional[str] = None,
        lidar_noise_m: float = 0.02, lidar_dropout_prob: float = 0.02, sensor_latency_s: float = 0.1,
        measure_latency: bool = False, scenario_id: str = "doorway_centering") -> dict:
    """Run a simulation; optional cycle timings are host-side simulator measurements only."""
    if isinstance(assist_or_mode, str):
        norm = assist_or_mode.strip().lower()
        if norm in ("waylo", "assist", "assisted"):
            assist = True
            driver = driver_model or "corrective"
            mode_name = "waylo"
        elif norm in ("corrective", "human_corrective"):
            assist = False
            driver = driver_model or "corrective"
            mode_name = "corrective"
        else:
            assist = False
            driver = driver_model or "uncorrected"
            mode_name = "uncorrected"
    else:
        assist = bool(assist_or_mode)
        if assist:
            driver = driver_model or "corrective"
            mode_name = "waylo"
        else:
            driver = driver_model or "uncorrected"
            mode_name = "uncorrected"

    room = build_room(door_width_m, scenario_id)
    rng = np.random.default_rng(seed)
    tremor_phase = rng.uniform(0, 2 * math.pi)
    x, y = START
    phi, alpha, v_prev = 0.0, 0.0, speed_mps
    gap_world = None                       # last detected gap (the door is static in the world)
    rec = {k: [] for k in ["t", "x", "y", "phi_deg", "v", "alpha", "risk", "clear_left", "clear_right",
                           "front_range", "aeb", "gap_width", "sensor_fault"]}
    collision_t, min_door_clear, x_at_door, stopped = None, None, None, False
    prev_y = y

    # The copilot never sees the true pose. It dead-reckons from its own motion with small seeded
    # scale errors, and all scan geometry is expressed in that estimated frame.
    odo_rng = np.random.default_rng([seed, 1])
    odo_v, odo_w = 1.0 + odo_rng.normal(0.0, ODOM_SPEED_ERR), 1.0 + odo_rng.normal(0.0, ODOM_YAW_ERR)
    ex, ey, ephi = x, y, phi
    est_history = []

    # Buffer for human visual-motor reaction delay and sensor latency
    history = []
    loop_latency_ms = []
    delay_steps = max(1, int(round(reaction_delay_s / DT)))
    sensor_delay_steps = max(0, int(round(sensor_latency_s / DT)))

    for k in range(int(duration_s / DT)):
        cycle_start_ns = time.perf_counter_ns() if measure_latency else 0
        t = k * DT
        update_scenario_geometry(room, t)
        history.append((x, y, phi))
        est_history.append((ex, ey, ephi))

        if driver == "uncorrected":
            # Constant drift with hand tremor
            phi_user = math.radians(drift_deg + tremor_deg * math.sin(2 * math.pi * 4.5 * t + tremor_phase))
        else:
            # Corrective human model:
            # 1. Delayed visual perception
            delayed_idx = max(0, k - delay_steps)
            x_del, y_del, phi_del = history[delayed_idx]

            # 2. Visual aiming toward doorway center (x=0, y=DOOR_Y)
            dx_target = 0.0 - x_del
            dy_target = DOOR_Y - y_del
            if dy_target > -0.2:
                aim_angle = math.atan2(dx_target, max(dy_target, 0.3))
                angle_error = aim_angle - phi_del
                phi_intent = phi_del + visual_gain * angle_error
            else:
                phi_intent = phi_del

            # 3. Fatigue term increasing heading drift error over time
            fatigue_mult = 1.0 + fatigue_rate * t
            effective_drift = drift_deg * fatigue_mult

            # 4. Hand tremor
            tremor = tremor_deg * math.sin(2 * math.pi * 4.5 * t + tremor_phase)

            # 5. Sensor / joystick noise (zero if tremor_deg is 0 for disturbance-free test baselines)
            noise = float(rng.normal(0.0, joystick_noise_deg)) if tremor_deg > 0 else 0.0

            heading_error_deg = effective_drift + tremor + noise
            phi_user = phi_intent + math.radians(heading_error_deg)

        v_user = speed_mps
        risk, clear_l, clear_r, fr, aeb, a_tgt = 0.0, 9.0, 9.0, 9.0, False, 0.0
        fault = False

        if not assist:
            omega = HEADING_GAIN * (phi_user - phi)
            v = v_user
        else:
            # Query delayed sensor pose and add LiDAR range noise and ray dropouts
            sens_idx = max(0, k - sensor_delay_steps)
            x_s, y_s, phi_s = history[sens_idx]
            scan = lidar_scan(room, x_s, y_s, phi_s,
                              noise_sigma_m=lidar_noise_m, dropout_prob=lidar_dropout_prob, rng=rng)
            scan = _to_estimated_frame(scan, *est_history[sens_idx])
            fault = not sensor_healthy(scan)
            fr = front_range(scan)
            clear_l, clear_r = side_clearances(scan)
            gap = None if fault else detect_gap(scan, est_history[sens_idx][1])
            if gap:
                if gap_world is None or abs(gap["center_y"] - gap_world["center_y"]) < 1.0:
                    gap_world = gap
            phi_cop = phi_user
            if gap_world is not None:
                target = copilot_target(gap_world, ex, ey, ephi)
                risk, a_tgt = target["risk"], target["alpha"]
                if target["phi"] is not None:
                    phi_cop = phi + (target["phi"] - ephi)
            alpha += (a_tgt - alpha) * (DT / ALPHA_TAU_S)
            phi_cmd = core.blend(phi_user, phi_cop, alpha)
            omega = ASSIST_GAIN * (phi_cmd - phi)
            v_cop = min(speed_mps, 0.65) if (gap_world is not None and fr < 3.2) else speed_mps
            v = core.blend(v_user, v_cop, alpha)
            # Autonomous emergency braking over the full swept width, independent of alpha.
            # The distance is corrected for travel since the (delayed) scan was taken.
            dist, on_door_wall = path_ahead(scan, gap_world)
            sx, sy, _ = est_history[sens_idx]
            dist -= math.hypot(ex - sx, ey - sy)
            if fault:
                v, omega, alpha = 0.0, 0.0, 1.0             # blind: controlled stop
            elif core.aeb_required(v_prev, dist):
                aeb, v, alpha = True, 0.0, 1.0
                # Blocked only by the door frame: brake, but keep turning toward the opening.
                omega = ASSIST_GAIN * (phi_cop - phi) if on_door_wall else 0.0

        # The chair cannot change speed instantly.
        v = core.clamp(v, v_prev - core.MAX_DECEL_MPS2 * DT, v_prev + core.MAX_ACCEL_MPS2 * DT)
        v = max(0.0, v)
        v_prev = v
        omega = core.clamp(omega, -core.MAX_YAW_RATE, core.MAX_YAW_RATE)
        for key, val in zip(rec.keys(), [t, x, y, math.degrees(phi), v, alpha, risk, clear_l, clear_r, fr, aeb,
                                         gap_world["width"] if gap_world else 0.0, fault]):
            rec[key].append(float(val))

        x_new, y_new, phi_new = x + v * math.sin(phi) * DT, y + v * math.cos(phi) * DT, phi + omega * DT
        ex += v * odo_v * math.sin(ephi) * DT
        ey += v * odo_v * math.cos(ephi) * DT
        ephi += omega * odo_w * DT
        dc = door_clearance(room, x_new, y_new, phi_new)
        if dc is not None:
            min_door_clear = dc if min_door_clear is None else min(min_door_clear, dc)
        has_collision = collision_t is None and collides(room, x_new, y_new, phi_new)
        if measure_latency:
            loop_latency_ms.append((time.perf_counter_ns() - cycle_start_ns) / 1_000_000.0)
        if has_collision:
            collision_t = t
            stopped = True
            break                                           # chair is stopped by the wall
        if prev_y < DOOR_Y <= y_new and x_at_door is None:
            x_at_door = x
        prev_y, x, y, phi = y, x_new, y_new, phi_new
        if y > DOOR_Y + 2.0:
            break

    out = {k: np.array(v) for k, v in rec.items()}
    if measure_latency:
        out["loop_latency_ms"] = np.asarray(loop_latency_ms, dtype=float)
    passed_door = bool(y > DOOR_Y + WALL_THICKNESS + CHAIR_LENGTH_M / 2) and collision_t is None
    aeb_triggered = bool(out["aeb"].any()) if len(out["aeb"]) else False
    task_success = (passed_door if scenario_id in ("doorway_centering", "corridor_navigation")
                    else aeb_triggered and collision_t is None)
    out["summary"] = {
        "scenario_id": scenario_id,
        "assist": assist,
        "mode": mode_name,
        "collision": collision_t is not None,
        "collision_time_s": collision_t,
        "passed_door": passed_door,
        "task_success": task_success,
        "task_outcome": "collision" if collision_t is not None else "success" if task_success else "incomplete",
        "min_door_clearance_m": None if min_door_clear is None else round(min_door_clear, 3),
        "lateral_offset_at_door_m": None if x_at_door is None else round(x_at_door, 3),
        "peak_alpha": round(float(out["alpha"].max()), 3) if len(out["alpha"]) else 0.0,
        "aeb_triggered": aeb_triggered,
        "sensor_fault": bool(out["sensor_fault"].any()) if len(out["sensor_fault"]) else False,
        "duration_s": round(float(out["t"][-1]), 2) if len(out["t"]) else 0.0,
    }
    return out


def compare(**kw) -> dict:
    """Run uncorrected, corrective, and waylo simulations with identical random seeds."""
    seed = kw.get("seed", 7)
    kw_seed = {**kw, "seed": seed}
    uncorr = run("uncorrected", **kw_seed)
    corr = run("corrective", **kw_seed)
    waylo = run("waylo", **kw_seed)
    return {
        "uncorrected": uncorr,
        "unassisted": uncorr,
        "corrective": corr,
        "waylo": waylo,
        "params": kw
    }
