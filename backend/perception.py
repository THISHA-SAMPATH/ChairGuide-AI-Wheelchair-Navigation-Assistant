"""
Simulated 2D LiDAR and gap perception.

The chair carries a forward-facing 180-degree range scanner. Ranges are produced by ray-casting
against the room geometry, and the doorway is *detected from the scan* (not read from the
scenario definition): the controller only sees ranges, like it would with real hardware.

World frame: x to the right, y forward. Heading phi is measured clockwise from +y, so a point
straight ahead of a chair at heading phi lies in direction (sin phi, cos phi).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

from .core import CHAIR_LENGTH_M, CHAIR_WIDTH_M, MIN_VALID_RAY_FRACTION

ROOM_HALF_WIDTH = 4.0
ROOM_DEPTH = 8.0
DOOR_Y = 4.5
WALL_THICKNESS = 0.15
SENSOR_OFFSET_M = 0.40       # scanner position ahead of the chair centre
BUMPER_AHEAD_OF_SENSOR_M = CHAIR_LENGTH_M / 2 - SENSOR_OFFSET_M
OBSTACLE_SIDE_MARGIN_M = 0.15  # extra half-width kept clear of anything that is not a door jamb


@dataclass
class Room:
    door_width: float
    segments: np.ndarray      # (K, 4) x1, y1, x2, y2 used for ray casting
    slabs: list               # door-wall rectangles (xmin, ymin, xmax, ymax) used for collision tests
    scenario_id: str = "doorway_centering"
    static_segments: Optional[np.ndarray] = None
    static_slabs: Optional[list] = None


SCENARIO_IDS = {"doorway_centering", "corridor_navigation", "table_docking", "dynamic_obstacle"}


def build_room(door_width: float = 1.4, scenario_id: str = "doorway_centering") -> Room:
    if scenario_id not in SCENARIO_IDS:
        raise ValueError(f"Unknown scenario_id {scenario_id!r}; expected one of {sorted(SCENARIO_IDS)}")
    w2 = door_width / 2.0
    H, D, Y, T = ROOM_HALF_WIDTH, ROOM_DEPTH, DOOR_Y, WALL_THICKNESS
    segs = [
        (-H, 0, -H, D), (H, 0, H, D), (-H, D, H, D), (-H, 0, H, 0),            # outer walls
        (-H, Y, -w2, Y), (w2, Y, H, Y),                                       # door wall, front face
        (-H, Y + T, -w2, Y + T), (w2, Y + T, H, Y + T),                       # door wall, back face
        (-w2, Y, -w2, Y + T), (w2, Y, w2, Y + T),                             # jamb edges
    ]
    slabs = [(-H, Y, -w2, Y + T), (w2, Y, H, Y + T)]

    if scenario_id == "corridor_navigation":
        corridor_half_width = 0.70
        corridor_start, corridor_end = 1.5, Y
        segs.extend([
            (-corridor_half_width, corridor_start, -corridor_half_width, corridor_end),
            (corridor_half_width, corridor_start, corridor_half_width, corridor_end),
        ])
        wall_half_thickness = 0.06
        slabs.extend([
            (-corridor_half_width - wall_half_thickness, corridor_start,
             -corridor_half_width + wall_half_thickness, corridor_end),
            (corridor_half_width - wall_half_thickness, corridor_start,
             corridor_half_width + wall_half_thickness, corridor_end),
        ])

    if scenario_id == "table_docking":
        # A desk face across the approach path; the controller should stop before contact.
        x0, x1, y0, y1 = -0.60, 0.60, 3.25, 3.45
        segs.extend([(x0, y0, x1, y0), (x1, y0, x1, y1),
                     (x1, y1, x0, y1), (x0, y1, x0, y0)])
        slabs.append((x0, y0, x1, y1))

    static_segments = np.array(segs, dtype=float)
    static_slabs = list(slabs)
    return Room(door_width, static_segments.copy(), list(static_slabs),
                scenario_id, static_segments, static_slabs)


def update_scenario_geometry(room: Room, t: float) -> None:
    """Update the crossing obstacle used by the dynamic-obstacle scenario."""
    if room.scenario_id != "dynamic_obstacle":
        return
    assert room.static_segments is not None and room.static_slabs is not None
    room.segments = room.static_segments.copy()
    room.slabs = list(room.static_slabs)
    if t < 1.5:
        return

    radius = 0.24
    progress = min(1.0, (t - 1.5) / 2.0)
    center_x = -0.75 + 1.5 * progress
    center_y = 3.2
    angles = np.linspace(0.0, 2.0 * math.pi, 13)
    points = np.column_stack((center_x + radius * np.cos(angles),
                              center_y + radius * np.sin(angles)))
    circle_segments = np.column_stack((points[:-1], points[1:]))
    room.segments = np.vstack((room.static_segments, circle_segments))
    room.slabs.append((center_x - radius, center_y - radius,
                       center_x + radius, center_y + radius))


def lidar_scan(room: Room, x: float, y: float, phi: float, n_rays: int = 61,
               fov_deg: float = 180.0, max_range: float = 7.0, sensor_offset: float = SENSOR_OFFSET_M,
               noise_sigma_m: float = 0.0, dropout_prob: float = 0.0,
               rng: Optional[np.random.Generator] = None) -> dict:
    """Ray-cast a forward scanner. Returns relative angles, ranges and world hit points."""
    rel = np.radians(np.linspace(-fov_deg / 2, fov_deg / 2, n_rays))
    ox, oy = x + sensor_offset * math.sin(phi), y + sensor_offset * math.cos(phi)
    dx, dy = np.sin(phi + rel), np.cos(phi + rel)                    # (n,)

    s = room.segments
    p1x, p1y = s[:, 0][None, :], s[:, 1][None, :]                    # (1, K)
    ex, ey = (s[:, 2] - s[:, 0])[None, :], (s[:, 3] - s[:, 1])[None, :]
    dxx, dyy = dx[:, None], dy[:, None]                              # (n, 1)

    denom = dxx * ey - dyy * ex
    with np.errstate(divide="ignore", invalid="ignore"):
        t = ((p1x - ox) * ey - (p1y - oy) * ex) / denom
        u = ((p1x - ox) * dyy - (p1y - oy) * dxx) / denom
    valid = (np.abs(denom) > 1e-9) & (t > 1e-6) & (u >= 0.0) & (u <= 1.0)
    t = np.where(valid, t, np.inf)
    ranges = np.minimum(t.min(axis=1), max_range)

    ray_ok = np.ones(ranges.shape, dtype=bool)
    if noise_sigma_m > 0.0 or dropout_prob > 0.0:
        gen = rng if rng is not None else np.random.default_rng()
        if noise_sigma_m > 0.0:
            ranges = np.clip(ranges + gen.normal(0.0, noise_sigma_m, size=ranges.shape), 0.0, max_range)
        if dropout_prob > 0.0:
            drop_mask = gen.uniform(0.0, 1.0, size=ranges.shape) < dropout_prob
            ranges[drop_mask] = max_range
            ray_ok = ~drop_mask

    hits = np.stack([ox + dx * ranges, oy + dy * ranges], axis=1)
    return {"rel_angles": rel, "ranges": ranges, "hits": hits, "origin": (ox, oy), "max_range": max_range,
            "valid": ray_ok}


def detect_gap(scan: dict, pose_y: float) -> Optional[dict]:
    """
    Find the doorway opening in a scan. The nearest forward wall plane is taken as the
    door wall; rays that pass through it form the gap; the wall hits on either side give its edges.
    Returns world-frame gap centre and width, or None if no gap is visible.
    """
    rel, r, hits = scan["rel_angles"], scan["ranges"], scan["hits"]
    fan = np.abs(rel) <= math.radians(60)
    idx = np.where(fan)[0]
    hy, hx = hits[idx, 1], hits[idx, 0]
    ahead = hy > pose_y + 0.3
    if not np.any(ahead):
        return None
    # The door wall is the nearest *horizontal* surface: many hits sharing (almost) the same y.
    # Side walls are vertical, so their hits are spread over many y values and are rejected.
    ys = np.sort(hy[ahead])
    wall_y, start = None, 0
    for i in range(1, len(ys) + 1):
        if i == len(ys) or ys[i] - ys[i - 1] > 0.08:
            if i - start >= 4:
                wall_y = float(np.mean(ys[start:i]))
                break
            start = i
    if wall_y is None:
        return None
    is_wall = np.abs(hy - wall_y) < 0.12
    at_max = r[idx] >= scan["max_range"] - 1e-6
    through = ((hy > wall_y + 0.6) | at_max) & ~is_wall
    if not np.any(through) or not np.any(is_wall):
        return None
    # longest contiguous run of through-rays
    best, cur = (0, -1), None
    for i, flag in enumerate(through):
        if flag and cur is None:
            cur = i
        if (not flag or i == len(through) - 1) and cur is not None:
            end = i if flag else i - 1
            if end - cur > best[1] - best[0]:
                best = (cur, end)
            cur = None
    a, b = best
    if b < a:
        return None
    left_wall = [i for i in range(a) if is_wall[i]]
    right_wall = [i for i in range(b + 1, len(is_wall)) if is_wall[i]]
    if not left_wall or not right_wall:
        return None
    xl = hx[left_wall[-1]]       # nearest wall hit left of the gap
    xr = hx[right_wall[0]]       # nearest wall hit right of the gap
    width = float(abs(xr - xl))
    if width < 0.50:             # filter out single ray dropouts on solid walls
        return None
    return {"center_x": float((xl + xr) / 2), "center_y": float(wall_y),
            "width": width, "left_edge_x": float(xl), "right_edge_x": float(xr)}


def front_range(scan: dict, half_angle_deg: float = 6.0) -> float:
    m = np.abs(scan["rel_angles"]) <= math.radians(half_angle_deg)
    return float(np.min(scan["ranges"][m]))


def sensor_healthy(scan: dict) -> bool:
    """False when too few rays return a usable range, overall or in the forward 60 degrees."""
    ok = np.isfinite(scan["ranges"]) & scan["valid"]
    ahead = np.abs(scan["rel_angles"]) <= math.radians(30)
    return bool(ok.mean() >= MIN_VALID_RAY_FRACTION and ok[ahead].mean() >= MIN_VALID_RAY_FRACTION)


def path_ahead(scan: dict, gap: Optional[dict] = None) -> tuple[float, bool]:
    """
    Distance from the front bumper to the nearest hit inside the strip the chair is about to sweep.
    Returns (distance_m, is_door_wall).

    The strip is the full chair width, not a narrow cone, plus a side margin. Hits on the plane of
    the detected door wall get no side margin, otherwise a legal narrow door would always read as blocked.
    """
    ok = np.isfinite(scan["ranges"]) & scan["valid"]
    r, rel = scan["ranges"][ok], scan["rel_angles"][ok]
    ahead = r * np.cos(rel) - BUMPER_AHEAD_OF_SENSOR_M
    lateral = np.abs(r * np.sin(rel))
    if gap is None:
        on_wall = np.zeros(r.shape, dtype=bool)
    else:
        hy = scan["hits"][ok, 1]
        on_wall = (hy > gap["center_y"] - 0.12) & (hy < gap["center_y"] + WALL_THICKNESS + 0.12)
    half = CHAIR_WIDTH_M / 2 + np.where(on_wall, 0.0, OBSTACLE_SIDE_MARGIN_M)
    blocking = (lateral <= half) & (ahead > -BUMPER_AHEAD_OF_SENSOR_M)
    if not np.any(blocking):
        return float(scan["max_range"]), False
    i = int(np.argmin(np.where(blocking, ahead, np.inf)))
    return max(0.0, float(ahead[i])), bool(on_wall[i])


def side_clearances(scan: dict) -> tuple[float, float]:
    """Edge-to-wall clearance on the left and right, from the two outermost rays."""
    r = scan["ranges"]
    return max(0.0, float(r[0]) - CHAIR_WIDTH_M / 2), max(0.0, float(r[-1]) - CHAIR_WIDTH_M / 2)


def scan_summary_text(scan: dict, gap: Optional[dict]) -> str:
    """Compact natural-language description of the scan, suitable for the Nemotron prompt."""
    fr = front_range(scan)
    left, right = side_clearances(scan)
    txt = f"2D LiDAR (61 rays, 180 deg): nearest obstacle ahead {fr:.2f} m; side clearance left {left:.2f} m, right {right:.2f} m."
    if gap:
        txt += (f" Opening detected {gap['center_y'] - scan['origin'][1]:.2f} m ahead, "
                f"{gap['width']:.2f} m wide, centred {gap['center_x'] - scan['origin'][0]:+.2f} m laterally.")
    else:
        txt += " No opening detected in the forward field of view."
    return txt
