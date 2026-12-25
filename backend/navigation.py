"""
What the assisted chair knows about its surroundings, built only from its own sensors and odometry:
a map of obstacles, tracks of moving people, and a route to the chosen destination.

Nothing here reads the simulator's true geometry. Positions are (x, y) in the odometry frame, which
starts out equal to the world frame and slowly drifts away from it, as real odometry does.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

try:
    from . import core, sensors
except ImportError:
    from backend import core, sensors

ODOM_SPEED_ERR = 0.02        # 1-sigma scale error of the wheel odometry
ODOM_YAW_ERR = 0.01          # 1-sigma scale error of the gyro
KNEE_HEIGHT_M = 0.66         # things higher than this pass over the footrests but not the driver
HEAD_HEIGHT_M = 1.8
MAX_GROUND_SLOPE = math.tan(math.radians(7.5))   # steeper than a 1:8 ramp counts as an obstacle
MAX_SEARCH_CELLS = 15_000    # give up on a route instead of searching the whole map
LINE_UP_ROOM_M = 0.20        # side room below which the chair lines up before entering
GRID_BLUR_M = 0.07           # how much the 5 cm grid can make a gap look narrower than it is
SPARE_WIDTH_M = 0.03         # a doorway must be at least this much wider than the chair
GROUND_STEP_M = 0.04         # height jump accepted as floor (thresholds, noise)


class Odometry:
    """Dead reckoning of the drive-axle midpoint with small constant scale errors."""

    def __init__(self, x: float, y: float, heading: float, rng: np.random.Generator):
        self.x, self.y, self.heading = x, y, heading
        self.speed_scale = 1.0 + float(rng.normal(0.0, ODOM_SPEED_ERR))
        self.yaw_scale = 1.0 + float(rng.normal(0.0, ODOM_YAW_ERR))

    def update(self, v: float, omega: float, dt: float) -> None:
        turn = omega * self.yaw_scale * dt
        middle, step = self.heading + turn / 2, v * self.speed_scale * dt
        self.x += step * math.sin(middle)
        self.y += step * math.cos(middle)
        self.heading += turn

    @property
    def pose(self) -> Tuple[float, float, float]:
        return self.x, self.y, self.heading


def to_map(points: np.ndarray, pose: Tuple[float, float, float], axle_offset: float) -> np.ndarray:
    """Sensor-frame points (origin at the footprint centre) to the odometry frame of an axle pose."""
    x, y, heading = pose
    c, s = math.cos(heading), math.sin(heading)
    forward = points[:, 1] - axle_offset
    return np.stack([x + points[:, 0] * c + forward * s, y - points[:, 0] * s + forward * c], axis=1)


def split_ground(scan: "sensors.Scan", camera: bool) -> np.ndarray:
    """Mask of readings that are obstacles: not floor, not a gentle ramp, and below head height.

    Works outwards along each column. A reading is ground if it can be reached from the last ground
    reading without a slope steeper than MAX_GROUND_SLOPE. A sudden drop is an obstacle too.
    """
    x, y, z = np.moveaxis(scan.points, -1, 0)
    distance = np.hypot(x - scan.origin[0], y - scan.origin[1])
    ground_d, ground_z = np.zeros(z.shape[1]), np.zeros(z.shape[1])
    obstacle = np.zeros(z.shape, dtype=bool)
    for row in range(z.shape[0]):                    # rows run from the lowest ray to the highest
        d, h = distance[row], z[row]
        valid = np.isfinite(d)
        d, h = np.where(valid, d, 0.0), np.where(valid, h, 0.0)
        noise = 0.01 * d ** 2 if camera else 0.0
        allowed = GROUND_STEP_M + noise + MAX_GROUND_SLOPE * np.maximum(d - ground_d, 0.0)
        ground = valid & (np.abs(h - ground_z) <= allowed)
        obstacle[row] = valid & ~ground & (h < HEAD_HEIGHT_M)
        ground_d, ground_z = np.where(ground, d, ground_d), np.where(ground, h, ground_z)
    return obstacle


class ObstacleMap:
    """Grid memory of obstacles. Each cell also keeps the averaged position of what was seen in it.

    `body` holds things seen at sensor height (walls, people, furniture) and is cleared as soon as a
    level ray passes through. `low` holds things only seen above or below that height; they vanish
    from view close to the chair, so they are only cleared at a distance where they would be visible.
    `high` is like `low` for table tops and shelves that pass over the footrests.
    """
    CELL = 0.05
    HALF = 12.0
    LAYERS = ("body", "low", "high")
    KEEP_NEAR_M = 1.1        # low and high things nearer than this are remembered, not cleared

    def __init__(self, x: float, y: float):
        self.n = round(2 * self.HALF / self.CELL)
        self.corner = np.array([x - self.HALF, y - self.HALF])
        shape = (self.n, self.n)
        self.score = {k: np.zeros(shape, dtype=np.int16) for k in self.LAYERS}
        self.spot = {k: np.zeros((*shape, 2), dtype=np.float32) for k in self.LAYERS}
        self.known = np.zeros(shape, dtype=bool)              # ever seen, or ever under the chair
        self.seen_free = np.zeros(shape, dtype=np.int16)      # how often a level ray passed through
        self.seen_solid = np.zeros(shape, dtype=np.int16)     # how often one stopped here
        self.hits = np.zeros(shape, dtype=np.float32)         # recent scans that hit something in this square
        self.crossed = np.zeros(shape, dtype=np.float32)      # recent scans that only looked straight through it

    def cells(self, points: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Row and column of each point, clipped to the grid."""
        ij = np.floor((points - self.corner) / self.CELL).astype(int)
        ij = np.clip(ij, 0, self.n - 1)
        return ij[:, 1], ij[:, 0]

    def around(self, rows: np.ndarray, cols: np.ndarray, reach: int = 1) -> Tuple[np.ndarray, np.ndarray]:
        """The squares within `reach` of each square, itself included, shaped (neighbours, squares)."""
        i, j = (g.reshape(-1, 1) for g in np.mgrid[-reach:reach + 1, -reach:reach + 1])
        return np.clip(rows + i, 0, self.n - 1), np.clip(cols + j, 0, self.n - 1)

    def add(self, layer: str, points: np.ndarray, gain: int = 2) -> None:
        if not len(points):
            return
        flat = np.ravel_multi_index(self.cells(points), (self.n, self.n))
        cells, inverse, count = np.unique(flat, return_inverse=True, return_counts=True)
        mean = np.stack([np.bincount(inverse, points[:, k]) / count for k in (0, 1)], axis=1)
        score, spot = self.score[layer].reshape(-1), self.spot[layer].reshape(-1, 2)
        old = np.clip(score[cells], 0, 6)[:, None] / 2.0
        spot[cells] = (spot[cells] * old + mean) / (old + 1.0)
        score[cells] = np.minimum(np.maximum(score[cells], 0) + gain, 12)

    def clear(self, origin: np.ndarray, directions: np.ndarray, reach: np.ndarray, surfaces: np.ndarray) -> None:
        """Lower the score of cells that level rays have just passed through.

        Cells touching a surface seen in the same scan are left alone: a ray that skims along a wall
        does not show that the wall is empty.
        """
        beside = np.zeros((self.n, self.n), dtype=bool)
        if len(surfaces) > 1:
            jumps = np.hypot(*np.diff(surfaces, axis=0).T) < 0.6
            a, b = surfaces[:-1][jumps], surfaces[1:][jumps]
            rows, cols = self.cells(np.concatenate([surfaces, *[a + f * (b - a) for f in np.arange(0.1, 1.0, 0.1)]]))
            beside[self.around(rows, cols)] = True
        beside = beside.reshape(-1)
        steps = np.arange(0.0, min(6.0, float(reach.max(initial=0.0)) + self.CELL), self.CELL)
        keep = steps[None, :] < (reach[:, None] - 0.12)
        points = origin + directions[:, None, :] * steps[None, :, None]
        where = np.ravel_multi_index(self.cells(points.reshape(-1, 2)), (self.n, self.n)).reshape(points.shape[:2])
        cells = self._once(where[keep])
        cells = cells[~beside[cells]]
        self.seen_free.reshape(-1)[cells] = np.minimum(self.seen_free.reshape(-1)[cells] + 1, 1000)
        body = self.score["body"].reshape(-1)
        body[cells] = np.maximum(body[cells] - 2, 0)
        self._count_noise(where, steps[None, :] < np.minimum(reach[:, None] - 0.02, 2.5), surfaces)
        far = keep & (steps[None, :] > self.KEEP_NEAR_M) & (steps[None, :] < 3.0)
        cells = self._once(where[far])
        for layer in ("low", "high"):
            score = self.score[layer].reshape(-1)
            score[cells] = np.maximum(score[cells] - 1, 0)

    def _once(self, cells: np.ndarray) -> np.ndarray:
        """Each square once, in order. Much faster here than np.unique."""
        mask = np.zeros(self.n * self.n, dtype=bool)
        mask[cells] = True
        return np.flatnonzero(mask)

    def _count_noise(self, where: np.ndarray, passed: np.ndarray, surfaces: np.ndarray) -> None:
        hits, crossed = self.hits.reshape(-1), self.crossed.reshape(-1)
        hit = self._once(np.ravel_multi_index(self.cells(surfaces), (self.n, self.n)))
        mask = np.zeros(self.n * self.n, dtype=bool)
        mask[where[passed]] = True
        mask[hit] = False
        through = np.flatnonzero(mask)
        hits[hit] += 1
        crossed[through] += 1
        both = np.concatenate([hit, through])
        full = both[hits[both] + crossed[both] > 40]          # let old readings fade
        hits[full] /= 2
        crossed[full] /= 2

    def noise(self, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
        """Squares that rays mostly pass through, right next to one that nearly always stops them.

        LiDAR noise scatters a few readings into the open side of a door frame. Counting those as solid would make the
        doorway look too narrow. Squares out of view keep their counts, so nothing beside the chair is forgotten.
        """
        rate = lambda r, c: self.hits[r, c] / np.maximum(self.hits[r, c] + self.crossed[r, c], 1.0)
        near = self.around(rows, cols)
        solid_beside = ((rate(*near) > 0.67) & (self.hits[near] >= 3)).any(axis=0)
        return solid_beside & (rate(rows, cols) < 0.33) & (self.crossed[rows, cols] >= 3)

    def note_known(self, points: np.ndarray, and_beside: bool = False) -> None:
        rows, cols = self.cells(points)
        for i, j in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0))[:5 if and_beside else 1]:
            self.known[np.clip(rows + i, 0, self.n - 1), np.clip(cols + j, 0, self.n - 1)] = True

    def note_view(self, origin: np.ndarray, directions: np.ndarray, reach: np.ndarray) -> None:
        """Everything along level rays has been seen, up to and including what they hit. Only nearby space matters."""
        steps = np.arange(0.0, 2.5, self.CELL)
        seen = steps[None, :] < np.where(reach > 0, reach + self.CELL, 0.0)[:, None]
        self.note_known((origin + directions[:, None, :] * steps[None, :, None])[seen])

    def near(self, layer: str, x: float, y: float, radius: float) -> np.ndarray:
        """Averaged obstacle positions within a square around a point."""
        (r0, r1), (c0, c1) = (self.cells(np.array([[x - radius, y - radius], [x + radius, y + radius]])))
        rows, cols = np.nonzero(self.score[layer][r0:r1 + 1, c0:c1 + 1] >= 4)
        rows, cols = rows + r0, cols + c0
        if layer == "body":
            real = ~self.noise(rows, cols)
            rows, cols = rows[real], cols[real]
        return self.spot[layer][rows, cols].astype(float)

    def beside_known(self, points: np.ndarray) -> np.ndarray:
        """Which points lie in or right next to a square that already holds an obstacle?"""
        return (self.score["body"][self.around(*self.cells(points))] >= 4).any(axis=0)

    def note_solid(self, points: np.ndarray) -> None:
        cells = np.unique(np.ravel_multi_index(self.cells(points), (self.n, self.n))) if len(points) else []
        self.seen_solid.reshape(-1)[cells] = np.minimum(self.seen_solid.reshape(-1)[cells] + 1, 1000)

    def clearance(self, extra: Optional[np.ndarray] = None) -> np.ndarray:
        """Distance from every cell to the nearest obstacle, up to 1 m."""
        solid = self.score["body"] >= 4
        rows, cols = np.nonzero(solid)
        solid[rows, cols] = ~self.noise(rows, cols)
        solid |= self.score["low"] >= 4
        if extra is not None and len(extra):
            solid = solid.copy()
            solid[self.cells(extra)] = True
        limit = round(1.0 / self.CELL)
        out = np.full(solid.shape, 1.0, dtype=np.float32)
        rows, cols = np.flatnonzero(solid.any(axis=1)), np.flatnonzero(solid.any(axis=0))
        if len(rows):                                # only work on the part of the grid that has something in it
            part = np.s_[max(0, rows[0] - limit):rows[-1] + limit, max(0, cols[0] - limit):cols[-1] + limit]
            out[part] = _distance(solid[part], limit) * self.CELL
        return out


def _distance(solid: np.ndarray, limit: int) -> np.ndarray:
    """Distance transform in cells, exact up to `limit`, one axis at a time."""
    big = np.float32(limit * limit)
    best = np.where(solid, np.float32(0), big)
    for axis in (0, 1):
        source = best.copy()
        for k in range(1, limit):
            cost = np.float32(k * k)
            lead, lag = [slice(None)] * 2, [slice(None)] * 2
            lead[axis], lag[axis] = slice(k, None), slice(None, -k)
            lead, lag = tuple(lead), tuple(lag)
            np.minimum(best[lead], source[lag] + cost, out=best[lead])
            np.minimum(best[lag], source[lead] + cost, out=best[lag])
    return np.sqrt(best)


class Localiser:
    """Corrects slow odometry drift by lining up each LiDAR scan with the obstacles already mapped."""
    TURNS = tuple(math.radians(a) for a in (0.0, -0.25, 0.25, -0.75, 0.75))
    OPTIONS = np.array([(dx, dy, a) for a in TURNS for dx in (0.0, -0.01, 0.01, -0.03, 0.03) for dy in (0.0, -0.01, 0.01, -0.03, 0.03)])
    OPTION_COST = np.abs(OPTIONS) @ np.array([0.02, 0.02, 0.05])       # small corrections are preferred
    SHIFT_PER_M, SHIFT_PER_RAD = 0.04, 0.002     # normal odometry drift, with some room
    TURN_PER_RAD, TURN_PER_M = 0.02, 0.01
    BEYOND_DRIFT_COST = 0.4
    SUSPICIOUS_M, FORGET_S = 0.04, 3.0           # corrections beyond normal drift that show a wheel-sensor fault
    CAP_M = 0.20             # points farther than this from anything known do not pull on the match

    def __init__(self):
        self.x, self.y, self.turn = 0.0, 0.0, 0.0          # correction applied to raw odometry
        self.field: Optional[np.ndarray] = None            # distance to the nearest mapped obstacle
        self.last_raw: Optional[Tuple[float, float, float]] = None
        self.shift_room, self.turn_room = 0.0, 0.0         # how much more normal drift could explain now
        self.beyond = 0.0                                  # recent corrections that normal drift cannot explain, in metres

    def _allow(self, raw: Tuple[float, float, float]) -> None:
        """Odometry normally drifts only while the chair moves, so corrections at other times are suspicious.

        Without this, noise next to a plain wall can slowly pull the position along the wall.
        """
        if self.last_raw is not None:
            moved, turned = math.dist(raw[:2], self.last_raw[:2]), abs(raw[2] - self.last_raw[2])
            self.shift_room = min(self.shift_room + self.SHIFT_PER_M * moved + self.SHIFT_PER_RAD * turned, 0.03)
            self.turn_room = min(self.turn_room + self.TURN_PER_RAD * turned + self.TURN_PER_M * moved, math.radians(1.0))
        self.last_raw = raw

    def correct(self, pose: Tuple[float, float, float]) -> Tuple[float, float, float]:
        c, s = math.cos(self.turn), math.sin(self.turn)
        return self.x + pose[0] * c + pose[1] * s, self.y - pose[0] * s + pose[1] * c, pose[2] + self.turn

    def match(self, grid: ObstacleMap, points: np.ndarray, raw: Tuple[float, float, float]) -> None:
        """Nudge the correction so that mapped points (already in the map frame) fit the map better."""
        self._allow(raw)
        if self.field is None or len(points) < 40:
            return
        pose = self.correct(raw)
        local = points[::3] - pose[:2]
        dx, dy, a = self.OPTIONS.T[..., None]
        c, s = np.cos(a), np.sin(a)
        moved = np.stack([local[:, 0] * c + local[:, 1] * s + pose[0] + dx,
                          local[:, 1] * c - local[:, 0] * s + pose[1] + dy], axis=-1)        # (options, points, 2)
        misfit = np.minimum(self._sample(grid, moved), self.CAP_M).mean(axis=1)
        # Corrections larger than normal drift are allowed too (a wheel sensor may be faulty), if they clearly fit better
        steps = 0.5 * np.abs(self.OPTIONS)
        beyond = np.maximum(steps[:, :2] - self.shift_room, 0.0).sum(axis=1) + np.maximum(steps[:, 2] - self.turn_room, 0.0)
        best = int(np.argmin(misfit + self.OPTION_COST + self.BEYOND_DRIFT_COST * beyond))
        dx, dy, a = 0.5 * self.OPTIONS[best]
        self.beyond = self.beyond * (1.0 - 0.1 / self.FORGET_S) + float(beyond[best])       # matching runs at 10 Hz
        self.shift_room = max(self.shift_room - math.hypot(dx, dy), 0.0)
        self.turn_room = max(self.turn_room - abs(a), 0.0)
        self.turn += a
        c, s = math.cos(self.turn), math.sin(self.turn)
        self.x = pose[0] + dx - (raw[0] * c + raw[1] * s)
        self.y = pose[1] + dy - (raw[1] * c - raw[0] * s)

    def _sample(self, grid: ObstacleMap, points: np.ndarray) -> np.ndarray:
        """Bilinear lookup in the distance field."""
        f = np.clip((points - grid.corner) / grid.CELL - 0.5, 0, grid.n - 1.001)
        i = f.astype(int)
        u, v = np.moveaxis(f - i, -1, 0)
        col, row = np.moveaxis(i, -1, 0)
        z = self.field
        return ((z[row, col] * (1 - u) + z[row, col + 1] * u) * (1 - v)
                + (z[row + 1, col] * (1 - u) + z[row + 1, col + 1] * u) * v)


@dataclass
class Track:
    x: float
    y: float
    t: float
    radius: float
    vx: float = 0.0
    vy: float = 0.0
    hits: int = 1
    travelled: float = 0.0   # net distance moved within the recent window
    path: List[Tuple[float, float, float]] = field(default_factory=list)

    @property
    def moving(self) -> bool:
        return self.hits >= 4 and math.hypot(self.vx, self.vy) > 0.2 and self.travelled > 0.10

    @property
    def confirmed(self) -> bool:
        return self.hits >= 3

    def at(self, t: float) -> Tuple[float, float]:
        if not self.moving:
            return self.x, self.y
        return self.x + self.vx * (t - self.t), self.y + self.vy * (t - self.t)


class PeopleTracker:
    """Follows person-sized things that show up in space previously seen empty, and their velocity.

    Someone who slips out of view beside the chair is assumed to keep walking for a while.
    """
    WINDOW_S = 0.8
    REMEMBER_UNSEEN_S = 2.5
    REMEMBER_PAUSED_S = 10.0 # someone standing beside the chair, out of view
    REMEMBER_MISSED_S = 0.5  # should have been visible but was not

    def __init__(self):
        self.tracks: List[Track] = []
        self.sightings: List[Tuple[float, float, float]] = []

    def update(self, outline: np.ndarray, origin: np.ndarray, facing: np.ndarray, grid: ObstacleMap, t: float) -> None:
        in_view = lambda place: float((np.array(place) - origin) @ facing) > 0.1
        self.follow(list(self.newcomers(outline, origin, grid)), t, in_view)

    def follow(self, found: List[Tuple[Tuple[float, float], float]], t: float, in_view) -> None:
        """Match sightings (centre, radius) to the people already followed. `in_view` tells whether a place can be seen."""
        for centre, radius in found:
            best = min(self.tracks, key=lambda k: math.dist(k.at(t), centre), default=None)
            if best is None or best.t == t or math.dist(best.at(t), centre) > 0.45:
                self.tracks.append(Track(*centre, t, radius, path=[(t, *centre)]))
                continue
            best.path = [p for p in best.path if p[0] > t - self.WINDOW_S] + [(t, *centre)]
            times, xs, ys = (np.array(v) for v in zip(*best.path))
            if times[-1] - times[0] > 0.25:
                best.vx, best.vy = (float(np.polyfit(times - t, v, 1)[0]) for v in (xs, ys))
            best.travelled = math.hypot(xs[-1] - xs[0], ys[-1] - ys[0])
            best.x, best.y, best.t = centre[0], centre[1], t
            best.radius = 0.7 * best.radius + 0.3 * radius
            best.hits += 1

        self.sightings += [(k.x, k.y, t) for k in self.tracks if k.moving and k.t == t]

        def keep(k: Track) -> bool:
            if not k.confirmed:
                return t - k.t < 0.35
            unseen = self.REMEMBER_UNSEEN_S if k.moving else self.REMEMBER_PAUSED_S
            return t - k.t < (self.REMEMBER_MISSED_S if in_view(k.at(t)) else unseen)
        self.tracks = [k for k in self.tracks if keep(k)]

    @staticmethod
    def newcomers(outline: np.ndarray, origin: np.ndarray, grid: ObstacleMap):
        if not len(outline):
            return
        cells = grid.cells(outline)
        near = grid.around(*cells)                   # right next to something that has always been there, such as a door frame
        fixed = ((grid.seen_solid[near] >= 4) & (grid.seen_solid[near] * 2 >= grid.seen_free[near])).any(axis=0)
        points = outline[(grid.seen_free[cells] >= 4) & ~fixed]
        points = points[np.hypot(*(points - origin).T) < 6.0]
        if len(points) < 4:
            return
        gaps = np.flatnonzero(np.hypot(*np.diff(points, axis=0).T) > 0.25) + 1
        for group in np.split(points, gaps):
            extent = float(np.hypot(*(group.max(axis=0) - group.min(axis=0))))
            if len(group) < 4 or not 0.10 < extent < 0.80:
                continue
            nearest = group[np.argmin(np.hypot(*(group - origin).T))]
            radius = core.clamp(extent / 2, 0.18, 0.30)
            away = (nearest - origin) / max(float(np.hypot(*(nearest - origin))), 1e-6)
            centre = nearest + away * radius
            yield (float(centre[0]), float(centre[1])), radius

    def recently_near(self, x: float, y: float, t: float) -> bool:
        """True if someone was close by in the last few seconds and may now stand in the blind area."""
        self.sightings = [s for s in self.sightings if t - s[2] < 10.0]
        return any(math.dist(s[:2], (x, y)) < 2.0 for s in self.sightings)

    def confirmed(self) -> List[Track]:
        """Everyone being followed, including people who have paused."""
        return [k for k in self.tracks if k.confirmed]

    def moving(self) -> List[Track]:
        return [k for k in self.tracks if k.moving]


COMFORT_M = 0.15                 # gap to obstacles the copilot prefers unless the driver asks for another


def plan_route(grid: ObstacleMap, clearance: np.ndarray, start: Tuple[float, float], goal: Tuple[float, float],
               half_width: float, comfort: float = COMFORT_M) -> Optional[np.ndarray]:
    """A* on a 10 cm grid. Prefers the middle of open space and places already seen. None if blocked."""
    step = 2
    room = clearance[::step, ::step]
    known = grid.seen_free[::step, ::step] > 0
    size = grid.CELL * step
    needed = half_width - GRID_BLUR_M            # exact fit is judged later, on unrounded positions
    extra = comfort - COMFORT_M                  # a driver who asked for more room is worth a longer way round
    cost = 1.0 + 3.0 * np.clip((0.75 + extra - room) / (0.40 + extra), 0.0, 1.0) ** 2 + np.where(known, 0.0, 1.5)
    n = room.shape[0]
    cell = lambda p: tuple(int(core.clamp(round((p[k] - grid.corner[k]) / size), 0, n - 1)) for k in (1, 0))
    source, target = cell(start), cell(goal)
    blocked = room < needed
    rows, cols = np.ogrid[:n, :n]
    # The chair may start beside a wall: let the route leave the first 30 cm at a high price instead of failing
    around = (rows - source[0]) ** 2 + (cols - source[1]) ** 2 <= 9
    cost = np.where(blocked & around, 8.0, cost)
    blocked = blocked & ~around
    if blocked[target]:
        return None
    price, wall = cost.tolist(), blocked.tolist()
    best: Dict[Tuple[int, int], float] = {source: 0.0}
    parent: Dict[Tuple[int, int], Tuple[int, int]] = {}
    queue = [(math.dist(source, target), source)]
    moves = [(a, b, math.hypot(a, b)) for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]
    done = set()
    while queue and len(done) < MAX_SEARCH_CELLS:
        _, node = heapq.heappop(queue)
        if node in done:
            continue
        done.add(node)
        if node == target:
            break
        for a, b, length in moves:
            r, c = node[0] + a, node[1] + b
            if not (0 <= r < n and 0 <= c < n) or wall[r][c]:
                continue
            g = best[node] + length * price[r][c]
            if g < best.get((r, c), math.inf):
                best[(r, c)] = g
                parent[(r, c)] = node
                heapq.heappush(queue, (g + math.dist((r, c), target), (r, c)))
    if target not in done:
        return None
    path = [target]
    while path[-1] != source:
        path.append(parent[path[-1]])
    points = np.array([[c * size + grid.corner[0], r * size + grid.corner[1]] for r, c in path[::-1]])
    points = np.vstack([[start], points[1:-1], [goal]])
    for _ in range(6):                               # round off the grid corners
        points[1:-1] = 0.5 * points[1:-1] + 0.25 * (points[:-2] + points[2:])
    return points


def _line(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    n = max(2, math.ceil(float(np.hypot(*(b - a))) / 0.1) + 1)
    return a + (b - a) * np.linspace(0.0, 1.0, n)[:, None]


def narrow_place(grid: ObstacleMap, clearance: np.ndarray, route: np.ndarray, half_width: float):
    """First doorway-like spot on the route: its centre, the direction straight through it and its width."""
    travelled = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(route, axis=0).T))])
    room = clearance[grid.cells(route)]
    tight = np.flatnonzero((room < half_width + LINE_UP_ROOM_M) & (travelled < 3.5))
    if not len(tight):
        return None
    end = int(tight[0])
    while end + 1 < len(route) and room[end + 1] < half_width + LINE_UP_ROOM_M:
        end += 1
    q = int(tight[0]) + int(np.argmin(room[tight[0]:end + 1]))
    heading = route[min(q + 2, len(route) - 1)] - route[max(q - 2, 0)]
    walls = grid.near("body", route[q][0], route[q][1], 0.9)
    if not len(walls) or not np.hypot(*heading):
        return None
    offset = walls - route[q]
    side = offset[:, 0] * heading[1] - offset[:, 1] * heading[0]
    distance = np.hypot(*offset.T)
    if not (side > 0).any() or not (side < 0).any():
        return None
    right = walls[np.argmin(np.where(side > 0, distance, np.inf))]
    left = walls[np.argmin(np.where(side < 0, distance, np.inf))]
    across = right - left
    width = float(np.hypot(*across))
    through = np.array([-across[1], across[0]]) / width
    if through @ heading < 0.5 * float(np.hypot(*heading)):
        return None                                  # not a doorway across the route
    return (left + right) / 2, through, width


def plan_lined_up(grid: ObstacleMap, clearance: np.ndarray, start: Tuple[float, float], goal: Tuple[float, float],
                  half_width: float, comfort: float = COMFORT_M) -> Optional[np.ndarray]:
    """Route that gets straight in front of a narrow doorway before entering it.

    The front of the chair is 65 cm ahead of the drive axle, so a chair that turns into a doorway
    catches its footrests on the frame. Returns None when it is too close and too far to one side to
    line up without backing away first.
    """
    route = plan_route(grid, clearance, start, goal, half_width, comfort=comfort)
    door = narrow_place(grid, clearance, route, half_width) if route is not None and len(route) > 3 else None
    if door is None:
        return route
    centre, through, width = door
    if width < 2 * half_width + SPARE_WIDTH_M:       # too narrow for this chair: look for another way round
        side = np.array([through[1], -through[0]]) * width / 2
        shut = clearance.copy()
        across = centre + side * np.linspace(-1, 1, 41)[:, None]
        for k in (-0.05, 0.0, 0.05):
            shut[grid.cells(across + k * through)] = 0
        return plan_route(grid, shut, start, goal, half_width, comfort=comfort)
    here = np.array(start)
    ahead = float((centre - here) @ through)         # distance still to go to the doorway
    after = centre + 0.45 * through
    if ahead < -0.3:
        return route
    aside = abs(float((here - centre) @ np.array([through[1], -through[0]])))
    for run_up in (1.15, 0.95, 0.75, 0.60):          # a hallway may not have room for the longest run-up
        if (ahead > run_up + 0.05 if aside < 0.5 else True):
            first = plan_route(grid, clearance, start, tuple(centre - run_up * through), half_width, comfort=comfort)
            if first is not None:
                break
    else:
        if ahead > 0.4 and aside > max(0.06, 0.8 * (width / 2 - half_width)):
            return None
        first = here[None]
    rest = plan_route(grid, clearance, tuple(after), goal, half_width, comfort=comfort)
    if rest is None:
        return route
    return np.concatenate([first, _line(first[-1], after)[1:], rest[1:]])
