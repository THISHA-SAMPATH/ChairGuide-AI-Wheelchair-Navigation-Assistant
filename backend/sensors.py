"""
Virtual LiDAR, depth camera and side scanners for the 3D simulator, with noise, blind spots and injected faults.

The LiDAR and the camera sit on the front edge of the chair and look forward. Two small scanners on the back corners
cover the sides and the back at one height only, so they miss lower and higher things. They assume that nothing on the
chair, such as an arm or a bag, blocks them. No sensor sees glass: rays pass straight through it. Noise levels are typical textbook values, not
measurements of a specific product. Readings are synthetic; no real images or people are involved.

Local frame used here: x right, y forward, z up from the floor under the chair, levelled with gravity.
Range codes: a number is a hit in metres, inf means nothing within range, NaN means no valid reading.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

try:
    from . import physics3d
except ImportError:
    from backend import physics3d

FAULTS = ("none", "lidar_dead", "lidar_dirty", "lidar_frozen", "camera_dead", "camera_noisy", "sides_dead")
MIN_VALID_FRACTION = 0.5     # below this the sensor is reported as failed
MAX_BLOCKED_DEG = 15.0       # widest unreadable sector tolerated before the LiDAR is reported as blocked
IMU_ERROR_DEG = 0.3          # error of the tilt estimate used to level the readings


@dataclass(frozen=True)
class SensorSpec:
    height: float
    min_range: float
    max_range: float
    dropout: float           # share of readings lost at random

    def directions(self) -> np.ndarray:
        raise NotImplementedError


@dataclass(frozen=True)
class LidarSpec(SensorSpec):
    """Eight-ring scanner, 180 degrees wide, 0.5 degree steps."""
    height: float = 0.45
    min_range: float = 0.10
    max_range: float = 10.0
    dropout: float = 0.02
    range_sigma: float = 0.02
    rings_deg: Tuple[float, ...] = (-25, -15, -8, -3, 0, 5, 12, 20)
    step_deg: float = 0.5

    def directions(self) -> np.ndarray:
        az = np.radians(np.arange(-90.0, 90.0 + 1e-9, self.step_deg))
        el = np.radians(self.rings_deg)[:, None]
        return np.stack([np.sin(az) * np.cos(el), np.cos(az) * np.cos(el),
                         np.broadcast_to(np.sin(el), (len(el), len(az)))], axis=-1)

    def noise(self, ranges: np.ndarray, forward: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        return rng.normal(0.0, self.range_sigma, ranges.shape)


@dataclass(frozen=True)
class SideSpec(LidarSpec):
    """Short-range scanner with a single level ring on one back corner, looking to its side and back."""
    height: float = 0.40
    min_range: float = 0.05
    max_range: float = 3.0
    rings_deg: Tuple[float, ...] = (0,)
    step_deg: float = 2.0
    side: int = 1                # 1 is the right corner, -1 the left one
    view_deg: float = 240.0      # from straight ahead, round the side, to past straight back
    inset: float = 0.06          # from the outer edges, so that a wall touching the chair is still in range

    def directions(self) -> np.ndarray:
        az = self.side * np.radians(np.arange(0.0, self.view_deg + 1e-9, self.step_deg))
        return np.stack([np.sin(az), np.cos(az), np.zeros_like(az)], axis=-1)[None]


@dataclass(frozen=True)
class CameraSpec(SensorSpec):
    """Stereo-style depth camera: depth error grows with the square of distance."""
    height: float = 0.60
    min_range: float = 0.30
    max_range: float = 6.0
    dropout: float = 0.03
    depth_sigma_at_1m: float = 0.0025
    columns: int = 160
    rows: int = 60
    hfov_deg: float = 87.0
    vfov_deg: float = 58.0

    def directions(self) -> np.ndarray:
        u = np.tan(math.radians(self.hfov_deg / 2)) * np.linspace(-1, 1, self.columns)
        v = np.tan(math.radians(self.vfov_deg / 2)) * np.linspace(-1, 1, self.rows)[:, None]
        d = np.stack([np.broadcast_to(u, (self.rows, self.columns)), np.ones((self.rows, self.columns)),
                      np.broadcast_to(v, (self.rows, self.columns))], axis=-1)
        return d / np.linalg.norm(d, axis=-1, keepdims=True)

    def noise(self, ranges: np.ndarray, forward: np.ndarray, rng: np.random.Generator) -> np.ndarray:
        depth = np.where(np.isfinite(ranges), ranges, 0.0) * forward
        return rng.normal(0.0, 1.0, ranges.shape) * self.depth_sigma_at_1m * depth ** 2 / forward


@dataclass
class Scan:
    """One reading: ranges and levelled points, both shaped (rows, columns)."""
    ranges: np.ndarray
    points: np.ndarray       # (rows, columns, 3); NaN where there is no hit
    directions: np.ndarray   # levelled unit vectors
    origin: np.ndarray       # sensor position in the local frame
    problems: List[str]


class VirtualSensor:
    """Ray-cast sensor attached to a Chair3D."""

    def __init__(self, sim: "physics3d.Chair3D", spec: SensorSpec, seed: int):
        self.sim, self.spec = sim, spec
        self.at_side = isinstance(spec, SideSpec)
        stream = 8 + (spec.side > 0) if self.at_side else 3 if isinstance(spec, LidarSpec) else 4
        self.rng = np.random.default_rng([seed, stream])
        self.body_dirs = spec.directions()
        self.mount = np.array([0.0, sim.spec.length / 2, spec.height])
        if self.at_side:
            self.mount[:2] = spec.side * (sim.spec.width / 2 - spec.inset), spec.inset - sim.spec.length / 2
        self.dirt_centre = float(self.rng.uniform(-0.6, 0.6))
        self._previous: Optional[np.ndarray] = None

    def _true_ranges(self, rot: np.ndarray, origin: np.ndarray) -> np.ndarray:
        """Distance to the first visible surface. The chair (group 1) and glass (group 2) are not seen."""
        mj, n = self.sim._mj, self.body_dirs.size // 3
        vec = (self.body_dirs.reshape(-1, 3) @ rot.T).reshape(-1, 1)
        dist, geom = np.zeros((n, 1)), np.zeros((n, 1), dtype=np.int32)
        visible = np.array([[1], [0], [0], [0], [0], [0]], dtype=np.uint8)
        mj.mj_multiRay(self.sim.model, self.sim.data, origin.reshape(3, 1), vec, visible, True, -1,
                       geom, dist, None, n, self.spec.max_range)
        dist = dist.reshape(self.body_dirs.shape[:2])
        return np.where((dist < 0) | (dist > self.spec.max_range), np.inf, dist)

    def read(self, fault: str = "none") -> Scan:
        if fault not in FAULTS:
            raise ValueError(f"Unknown sensor fault '{fault}'")
        body = self.sim.data.body("chair")
        rot, position = body.xmat.reshape(3, 3), body.xpos
        ranges = self._true_ranges(rot, position + rot @ self.mount)
        is_lidar = isinstance(self.spec, LidarSpec) and not self.at_side
        is_camera = isinstance(self.spec, CameraSpec)
        noise = self.spec.noise(ranges, self.body_dirs[..., 1], self.rng)
        ranges = ranges + noise * (8.0 if fault == "camera_noisy" and is_camera else 1.0)
        ranges[self.rng.random(ranges.shape) < self.spec.dropout] = np.nan
        ranges[ranges < self.spec.min_range] = np.nan
        ranges[np.isfinite(ranges) & (ranges > self.spec.max_range)] = np.inf
        if is_lidar and fault == "lidar_dirty":
            azimuth = np.arctan2(self.body_dirs[..., 0], self.body_dirs[..., 1])
            ranges[np.abs(azimuth - self.dirt_centre) < math.radians(20)] = np.nan
        if (is_lidar and fault == "lidar_dead") or (is_camera and fault == "camera_dead") \
                or (self.at_side and fault == "sides_dead"):
            ranges[:] = np.nan
        if is_lidar and fault == "lidar_frozen" and self._previous is not None:
            ranges = self._previous.copy()

        heading = math.atan2(rot[0, 1], rot[1, 1])
        c, s = math.cos(heading), math.sin(heading)
        level = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]) @ rot
        level = _small_tilt(*np.radians(self.rng.normal(0.0, IMU_ERROR_DEG, 2))) @ level
        directions, origin = self.body_dirs @ level.T, level @ self.mount
        with np.errstate(invalid="ignore"):
            points = origin + directions * np.where(np.isfinite(ranges), ranges, np.nan)[..., None]
        scan = Scan(ranges, points, directions, origin, self._problems(ranges))
        self._previous = ranges
        return scan

    def _problems(self, ranges: np.ndarray) -> List[str]:
        """Self-check using only the readings, as a real chair would have to."""
        found = []
        if np.mean(~np.isnan(ranges)) < MIN_VALID_FRACTION:
            return ["no signal"]
        if self._previous is not None and np.isfinite(ranges).any() and np.array_equal(ranges, self._previous, equal_nan=True):
            found.append("frozen")               # live readings always carry fresh noise
        if isinstance(self.spec, LidarSpec):
            blind, longest, current = np.isnan(ranges).all(axis=0), 0, 0
            for b in blind:
                current = current + 1 if b else 0
                longest = max(longest, current)
            if longest * self.spec.step_deg > MAX_BLOCKED_DEG:
                found.append("view blocked")
        else:
            # Neighbouring pixels on a surface should agree; compare the typical jump with the expected noise
            finite = np.where(np.isfinite(ranges), ranges, np.nan)
            jumps = np.abs(np.diff(finite, n=2, axis=1))
            level = np.nanmedian(finite) if np.isfinite(finite).any() else 0.0
            usable = jumps[np.isfinite(jumps)]
            expected = self.spec.depth_sigma_at_1m * level ** 2 * math.sqrt(6) * 0.6745
            if usable.size and np.median(usable) > 4 * expected + 0.01:
                found.append("too noisy")
        return found


def _small_tilt(pitch: float, roll: float) -> np.ndarray:
    cp, sp, cr, sr = math.cos(pitch), math.sin(pitch), math.cos(roll), math.sin(roll)
    return np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cr, 0, sr], [0, 1, 0], [-sr, 0, cr]])


# --- Interpreting the readings ----------------------------------------------------------------------
OBSTACLE_BAND_M = (0.05, 1.8)     # heights that matter to the chair
FLOOR_MARGIN_PER_M = 0.016        # tilt errors make distant floor look raised, so allow more height with distance
WALL_BAND_M = (0.30, 1.9)
LINE_TOLERANCE_M = 0.04
MIN_WALL_SUPPORT_M = 0.12         # wall that must be visible on each side of an opening
MAX_UNREAD_COLUMNS = 3            # unreadable columns tolerated in a row inside or beside an opening
OPENING_RANGE_M = (0.60, 1.90)


def obstacle_outline(scan: Scan) -> np.ndarray:
    """Nearest obstacle in each column, as (x, y) points in the local frame."""
    x, y, z = np.moveaxis(scan.points, -1, 0)
    distance = np.hypot(x - scan.origin[0], y - scan.origin[1])
    with np.errstate(invalid="ignore"):
        inside = (z > OBSTACLE_BAND_M[0] + FLOOR_MARGIN_PER_M * distance) & (z < OBSTACLE_BAND_M[1])
    reach = np.where(inside, distance, np.inf)
    row = np.argmin(reach, axis=0)
    cols = np.flatnonzero(np.isfinite(reach.min(axis=0)))
    return np.stack([x[row[cols], cols], y[row[cols], cols]], axis=-1)


def _wall_profile(scan: Scan) -> Tuple[np.ndarray, np.ndarray]:
    """For each column: azimuth and distance to the farthest surface in the wall band.

    The farthest surface looks past furniture that is lower than the sensor's upper rays.
    inf means the column is open; NaN means it is unknown.
    """
    x, y, z = np.moveaxis(scan.points - scan.origin, -1, 0)
    z = z + scan.origin[2]
    with np.errstate(invalid="ignore"):
        inside = (z > WALL_BAND_M[0]) & (z < WALL_BAND_M[1])
    azimuth = np.arctan2(scan.directions[..., 0], scan.directions[..., 1]).mean(axis=0)
    reach = np.where(inside, np.hypot(x, y), np.nan)
    farthest = np.nanmax(np.where(np.isfinite(reach), reach, -np.inf), axis=0)
    with np.errstate(invalid="ignore"):
        same_surface = reach > farthest - 0.10        # average that surface to reduce noise
    count = same_surface.sum(axis=0)
    reach = np.where(count > 0, np.where(same_surface, reach, 0.0).sum(axis=0) / np.maximum(count, 1), np.nan)
    near_level = np.abs(scan.directions[..., 2]) < math.sin(math.radians(6))
    open_column = (np.isposinf(scan.ranges) & near_level).any(axis=0)
    return azimuth, np.where(open_column, np.inf, np.where(np.isfinite(reach), reach, np.nan))


def detect_openings(scan: Scan, seed: int = 0) -> List[Dict[str, Any]]:
    """Doorway-sized gaps between straight surfaces: width, centre and ends (x, y) in the local frame.

    A gap between furniture and a wall counts too, since the chair could also drive through it.

    Fits wall lines, then finds runs of columns that see through a wall with visible wall on both sides.
    """
    rng = np.random.default_rng(seed)
    azimuth, reach = _wall_profile(scan)
    unit = np.stack([np.sin(azimuth), np.cos(azimuth)], axis=-1)
    hit = np.isfinite(reach)
    points = unit * np.where(hit, reach, np.nan)[:, None]
    available, openings = hit.copy(), []
    for _ in range(6):
        idx = np.flatnonzero(available)
        if len(idx) < 12:
            break
        line = _fit_line(points[idx], rng)
        if line is None:
            break
        normal, offset = line
        gap = np.abs(points @ normal - offset)
        with np.errstate(invalid="ignore"):
            on_line = hit & (gap < LINE_TOLERANCE_M)
        if (on_line & available).sum() < 12:
            break
        available &= ~on_line
        openings += _openings_on_line(unit, reach, on_line, normal, offset)
    unique: List[Dict[str, Any]] = []
    for o in sorted(openings, key=lambda o: -o["support"]):
        if all(math.dist(o["center"], u["center"]) > 0.4 for u in unique):
            unique.append(o)
    shift = lambda p: (p[0] + float(scan.origin[0]), p[1] + float(scan.origin[1]))
    return [{"width": o["width"], "center": shift(o["center"]), "ends": [shift(e) for e in o["ends"]]}
            for o in unique]


def _fit_line(points: np.ndarray, rng: np.random.Generator) -> Optional[Tuple[np.ndarray, float]]:
    """RANSAC line as (unit normal, offset), refined by least squares."""
    pairs = rng.integers(0, len(points), (150, 2))
    a, b = points[pairs[:, 0]], points[pairs[:, 1]]
    d = b - a
    length = np.hypot(d[:, 0], d[:, 1])
    keep = length > 0.15
    if not keep.any():
        return None
    normals = np.stack([-d[keep, 1], d[keep, 0]], axis=-1) / length[keep, None]
    offsets = np.einsum("ij,ij->i", normals, a[keep])
    counts = (np.abs(points @ normals.T - offsets) < LINE_TOLERANCE_M).sum(axis=0)
    best = int(np.argmax(counts))
    normal, offset = normals[best], offsets[best]
    for _ in range(2):
        inliers = points[np.abs(points @ normal - offset) < LINE_TOLERANCE_M]
        centre = inliers.mean(axis=0)
        normal = np.linalg.svd(inliers - centre, full_matrices=False)[2][1]
        offset = float(normal @ centre)
    return (normal, offset) if offset >= 0 else (-normal, -offset)


def _openings_on_line(unit: np.ndarray, reach: np.ndarray, on_line: np.ndarray,
                      normal: np.ndarray, offset: float) -> List[Dict[str, Any]]:
    facing = unit @ normal
    crossing = np.where(facing > 0.1, offset / np.maximum(facing, 0.1), np.nan)
    along = np.array([normal[1], -normal[0]])
    s = crossing * (unit @ along)                       # where each column's ray crosses the wall line
    at = np.where(np.isfinite(reach), reach, np.nan) * (unit @ along)   # where each column's surface really is
    with np.errstate(invalid="ignore"):
        through = (reach - crossing) * facing > LINE_TOLERANCE_M
    state = np.where(np.isnan(crossing) | np.isnan(reach), -1, np.where(on_line, 0, np.where(through, 1, 2)))
    known = np.flatnonzero(state >= 0)                  # 0 wall, 1 seen through, 2 hidden behind something
    out, i = [], 0
    while i < len(known):
        if state[known[i]] != 1:
            i += 1
            continue
        j = i
        while j + 1 < len(known) and state[known[j + 1]] == 1:
            j += 1
        if i > 0 and j + 1 < len(known) and state[known[i - 1]] == 0 and state[known[j + 1]] == 0:
            left, right = known[i - 1], known[j + 1]
            if np.diff(known[i - 1:j + 2]).max() > MAX_UNREAD_COLUMNS + 1:
                i = j + 1                            # part of the view is missing, so the width is unknown
                continue
            e1 = _edge(s, at, left, known[i:j + 1])
            e2 = _edge(s, at, right, known[i:j + 1][::-1])
            width = abs(e2 - e1)
            support = min(_support(s, state, known, i - 1, -1), _support(s, state, known, j + 1, 1))
            if OPENING_RANGE_M[0] <= width <= OPENING_RANGE_M[1] and support >= MIN_WALL_SUPPORT_M:
                place = lambda e: tuple(float(v) for v in normal * offset + along * e)
                out.append({"width": float(width), "center": place((e1 + e2) / 2), "ends": [place(e1), place(e2)],
                            "support": float(support)})
        i = j + 1
    return out


def _edge(s: np.ndarray, at: np.ndarray, wall: int, through: np.ndarray) -> float:
    """Position of one door edge along the wall.

    On the far side the sensor sees the inside face of the opening, whose points all sit at the edge.
    Otherwise the edge lies between the last ray on the wall and the first ray through it.
    """
    face = []
    for column in through:
        if not abs(at[column] - at[wall]) < 0.05:
            break
        face.append(at[column])
    return float(np.median(face)) if face else float((s[wall] + s[through[0]]) / 2)


def _support(s: np.ndarray, state: np.ndarray, known: np.ndarray, start: int, step: int) -> float:
    k = start
    while 0 <= k + step < len(known) and state[known[k + step]] == 0:
        k += step
    return abs(float(s[known[k]] - s[known[start]]))


def to_world(point: Tuple[float, float], state: Dict[str, float]) -> Tuple[float, float]:
    """Local (right, forward) coordinates to world coordinates for a chair state."""
    c, s = math.cos(state["heading_rad"]), math.sin(state["heading_rad"])
    return (state["x"] + point[0] * c + point[1] * s, state["y"] - point[0] * s + point[1] * c)
