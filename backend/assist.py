"""
Shared control for the 3D chair. Runs locally at 50 Hz from the chair's own sensors and odometry.

1. The copilot plans a route to the destination the driver chose and proposes a speed and turning rate.
2. Authority alpha blends that proposal with the driver's joystick: low when the driver is doing fine.
3. A deterministic safety check looks at the final command. It can only slow, replace or stop it.

The driver can override the copilot at any time. The safety check still applies, but gives way to a
slow creep, so a false reading cannot trap the driver. This is simulation research code: the safety
check is tested in simulated scenarios and is not a formal guarantee. It cannot see glass, and the side
scanners see the sides and back at one height only, so the copilot never reverses by itself.

Without a chosen destination, a guess of the driver's direction (intent.py) sets a destination a little way ahead.
While that guess is "not sure", the copilot proposes only what the driver asks for, bent around obstacles.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

try:
    from . import core, intent, navigation as nav, physics3d, sensors
    from .simulation import ASSIST_GAIN, HEADING_GAIN, copilot_target
except ImportError:
    from backend import core, intent, navigation as nav, physics3d, sensors
    from backend.simulation import ASSIST_GAIN, HEADING_GAIN, copilot_target

Command = Tuple[float, float]           # speed (m/s), clockwise yaw rate (rad/s)
ALPHA_TAU_S = 0.25
MARGIN_M = 0.03                         # gap the safety check keeps to anything it can see
MARGIN_PER_MPS = 0.08                   # and more of it the faster the front corners go, above a crawl
CORNER_M, SLOW_CORNER_MPS, CRAWL_MPS = 0.4, 0.1, 0.10
PERSON_MARGIN_M = 0.15
LIDAR_MAX_AGE_S, CAMERA_MAX_AGE_S = 0.40, 0.70     # readings are normally at most 0.2 and 0.3 s old
DRIVE_MISMATCH = (0.10, 0.25)           # m/s and rad/s between what the chair was told and what it reports
DRIVE_MISMATCH_S = 0.30
HANDS_OFF_RESET_S = 1.0                 # letting go of the joystick this long clears a drive fault
REPLAN_EVERY_SCANS = 5
THINK_EVERY_STEPS = 5
SURE_WITHIN_M = 1.0                     # things nearer than this are remembered after a single scan
PLAN_DELAY_SCANS = 2
TOUCHING_M = 0.012                      # closer than this counts as touching
OVERRIDE_CREEP_MPS = 0.15               # speed allowed past the safety check while overriding
OVERRIDE_CREEP_RAD_S = 0.4              # and turning rate
OVERRIDE_WAIT_S = 1.0
STALEMATE_S, PLAN_WINS_S = 1.0, 3.0      # after this long cancelling each other out, the plan wins for a while
MOVING_AGAIN_STEPS = 15
REVERSE_MARGIN_M = 0.02                 # the driver watches while backing up, and must be able to get out of a tight spot
CREEP_MPS = 0.25                        # forward speed allowed when the driver only turns but the way is elsewhere
BACK_UP_AFTER_S = 2.0
SPIN_LIMIT, SPIN_LIMIT_NEAR_PEOPLE = 0.7, 0.35     # rad/s when turning on the spot
STEER_GAIN = 2.2                        # turning rate per radian of heading error, 1/s
CAMERA_FAULT_SPEED = 0.35                # also when a side scanner fails
SIDES = ("left", "right")
SIDE_FRESH_M = 1.5
GUESS_EVERY_THOUGHTS = 2     # five guesses a second
KEEP_GUESS_S = 0.6           # a short doubt does not throw the last guess away
LONG_WAY_ROUND = 1.5
CAREFUL_DOOR_SPEED = 0.30               # speed at narrow places when the driver asked for careful doors
REVERSE_MPS = 0.20
DRIVE_FAULT = "drive fault"              # the brakes are applied, because the motors cannot be trusted
FAULTS = ("sensor fault", DRIVE_FAULT)
BACK_UP, WAITING = "please back up", "waiting for a person"
BODY_HALF_WIDTH, BODY_FRONT, BODY_BACK = 0.19, 0.11, -0.21     # the driver, relative to the footprint centre


@dataclass
class Output:
    v: float
    omega: float
    alpha: float
    status: str


class Copilot:
    """Assisted driving. Feed it scans with `sense` and ask for a command every control step."""

    def __init__(self, spec: physics3d.ChairSpec, pose: Tuple[float, float, float], goal: Tuple[float, float],
                 max_speed: float, sides: bool = False, guesser=None, guessing: bool = False):
        self.spec, self.goal, self.max_speed = spec, goal, max_speed
        self.guessing, self.guesser = guessing, guesser       # guessing without a guesser: always "not sure"
        self.watcher = intent.Watcher() if guessing else None
        self.guess: Tuple[Optional[str], float] = (None, 0.0)
        self.guessed_at: Optional[Tuple[float, float]] = None  # the nearby destination
        self.unsure_since: Optional[float] = None
        self.guess_in = 0
        self.grid = nav.ObstacleMap(pose[0], pose[1])
        # The side scanners see one height only. Their map is kept apart, so that they can add obstacles but never
        # remove one that the front sensors found, such as a low stool.
        self.sides = sides
        self.side_grid = nav.ObstacleMap(pose[0], pose[1]) if sides else None
        self.side_people = nav.PeopleTracker()
        self.side_fresh = np.zeros((0, 2))
        self.people = nav.PeopleTracker()
        self.place = nav.Localiser()
        self.fresh = np.zeros((0, 2))               # latest readings not yet confirmed in the map
        self.route: Optional[np.ndarray] = None
        self.next_route: Optional[np.ndarray] = None
        self.missed_plans = 0
        self.plan_ms: List[float] = []
        self.scans = 0
        self.alpha, self.smooth_user, self.proposal = 0.0, (0.0, 0.0), (0.0, 0.0)
        self.problems: Dict[str, List[str]] = {"lidar": ["starting"], "camera": []}
        self.read_at = {"lidar": -math.inf, "camera": -math.inf}
        if sides:
            self.problems.update({name: ["starting"] for name in SIDES})
            self.read_at.update({name: -math.inf for name in SIDES})
        self.sent: Command = (0.0, 0.0)              # what the motors were last told
        self.expected, self.mismatch = (0.0, 0.0), (0.0, 0.0)
        self.last_pose: Optional[Tuple[float, float, float]] = None
        self.moving = (0.0, 0.0)                     # speed and turning rate from the wheel sensors
        self.drive_fault, self.hands_off_s = False, 0.0
        self.blocked_since: Optional[float] = None
        self.plan_wins_until = -math.inf
        self.steps_moving = 0
        self.arrived, self.crowded = False, False
        self.target_alpha, self.think_in = 0.0, 2     # offset from the scans, to spread the work
        self.comfort, self.careful_doors, self.at_narrow = nav.COMFORT_M, False, False
        half_w, half_l = spec.width / 2, spec.length / 2
        grid = np.meshgrid(np.linspace(-half_w, half_w, 18), np.linspace(-half_l, half_l, 26))
        self._floor_under = np.stack([g.ravel() for g in grid], axis=1)
        edge = (np.abs(self._floor_under[:, 0]) > half_w - 1e-6) | (np.abs(self._floor_under[:, 1]) > half_l - 1e-6)
        self._outline = self._floor_under[edge] - (0.0, spec.axle_offset)            # right, forward of the axle
        self._level_now = np.zeros((0, 2))
        self._near: Tuple[np.ndarray, np.ndarray] = (np.zeros((0, 2)), np.zeros((0, 2)))

    # --- Driver's choices ----------------------------------------------------------------------------
    def prefer(self, comfort: float, careful_doors: bool) -> None:
        """How much room the driver likes. This never changes the gap that the safety check keeps."""
        self.comfort, self.careful_doors = core.clamp(comfort, 0.05, 0.50), careful_doors

    def _wanted_gap(self) -> float:
        """Extra room is for open places. At a narrow one, insisting on it would keep the chair out."""
        return min(self.comfort, nav.COMFORT_M) if self.at_narrow else self.comfort

    def set_goal(self, goal: Tuple[float, float]) -> None:
        self.goal, self.arrived = goal, False
        self.guessing, self.guess, self.guessed_at = False, (None, 0.0), None
        self.route = self.next_route = None
        self.missed_plans = self.scans = 0           # plan again at the next scan

    # --- Sensing -------------------------------------------------------------------------------------
    def sense(self, scans: Dict[str, sensors.Scan], scan_pose: Tuple[float, float, float], t: float) -> None:
        """Take in readings made at odometry pose `scan_pose` at time t."""
        raw, scan_pose = scan_pose, self.place.correct(scan_pose)
        for name, scan in scans.items():
            self.problems[name] = scan.problems
            self.read_at[name] = t
        lidar, camera = scans.get("lidar"), scans.get("camera")
        if lidar is not None and not lidar.problems:
            self._use_lidar(lidar, raw, t)
            if self.guessing:
                self.watcher.see(lidar)
            scan_pose = self.place.correct(raw)
        if camera is not None and not camera.problems and not self.problems["lidar"]:
            obstacle = nav.split_ground(camera, camera=True) & (camera.ranges < 3.5)
            self._remember_low_and_high(camera, obstacle, scan_pose)
        if self.sides and any(name in scans for name in SIDES):
            self._use_sides([scans[n] for n in SIDES if n in scans and not scans[n].problems], self.place.correct(raw), t)

    def _sides_work(self) -> bool:
        return self.sides and not any(self.problems[name] for name in SIDES)

    def _use_sides(self, scans: List[sensors.Scan], pose, t: float) -> None:
        """People and obstacles beside and behind the chair."""
        self.side_fresh = np.zeros((0, 2))
        if not scans:
            return
        origins, directions, reaches, outlines, found = [], [], [], [], []
        for scan in scans:
            origin = nav.to_map(scan.origin[None, :2], pose, self.spec.axle_offset)[0]
            flat = np.hypot(*(scan.points[0, :, :2] - scan.origin[:2]).T)
            solid = nav.split_ground(scan, camera=False)[0]
            aim = nav.to_map(scan.origin[:2] + scan.directions[0, :, :2], pose, self.spec.axle_offset) - origin
            outline = nav.to_map(scan.points[0, solid, :2], pose, self.spec.axle_offset)
            origins.append(np.repeat(origin[None], len(aim), axis=0))
            directions.append(aim / np.linalg.norm(aim, axis=1, keepdims=True))
            reaches.append(np.where(np.isposinf(scan.ranges[0]), sensors.SideSpec().max_range, np.nan_to_num(flat)))
            outlines.append(outline)
            for centre, radius in nav.PeopleTracker.newcomers(outline, origin, self.side_grid):
                if all(math.dist(centre, other) > 0.45 for other, _ in found):       # both scanners see the same person
                    found.append((centre, radius))
        body = np.concatenate(outlines)
        self.side_grid.clear(np.concatenate(origins)[:, None], np.concatenate(directions), np.concatenate(reaches), body)
        self.side_people.follow(found, t, lambda place: True)
        self.side_grid.note_solid(body)
        still = body
        for person in self.side_people.moving():
            still = still[np.hypot(*(still - person.at(t)).T) > person.radius + 0.25]
        self.side_grid.add("body", still)
        near = body[np.hypot(*(body - pose[:2]).T) < SIDE_FRESH_M]
        self.side_fresh = self._only_new(near[self.side_grid.score["body"][self.side_grid.cells(near)] < 4])

    def _only_new(self, points: np.ndarray) -> np.ndarray:
        """Leave out what the front LiDAR has mapped already, and more exactly: noise would make a doorway look too narrow."""
        return points[~self.grid.beside_known(points)] if len(points) else points

    def _beside(self, x: float, y: float, radius: float) -> np.ndarray:
        """Obstacles that only the side scanners know about."""
        return self._only_new(self.side_grid.near("body", x, y, radius)) if self.sides else np.zeros((0, 2))

    def everyone(self, t: float) -> List[nav.Track]:
        """People to keep clear of. Side scanners also see a door frame up close, so only what moves there is a person."""
        ahead = self.people.confirmed()
        if not self._sides_work():
            return ahead + self.side_people.moving()
        centre = self.last_pose[:2] if self.last_pose else self.goal
        # Someone who left the front view is now followed by the side scanners, so there is no need to guess
        ahead = [p for p in ahead if t - p.t < 0.35 or math.dist(p.at(t), centre) > 2.5]
        return ahead + self.side_people.moving()

    def _use_lidar(self, scan: sensors.Scan, raw: Tuple[float, float, float], t: float) -> None:
        pose = self.place.correct(raw)
        offset = self.spec.axle_offset
        obstacle = nav.split_ground(scan, camera=False)
        level = [i for i, deg in enumerate(sensors.LidarSpec().rings_deg) if deg in (-3, 0)]
        flat = np.hypot(scan.points[level, :, 0] - scan.origin[0], scan.points[level, :, 1] - scan.origin[1])
        flat = np.where(np.isposinf(scan.ranges[level]), 10.0, flat)
        reach = np.where(np.isnan(flat).all(axis=0), 0.0, np.nanmin(np.where(np.isnan(flat), np.inf, flat), axis=0))
        hit = np.where(obstacle[level], flat, np.inf)
        row, cols = hit.argmin(axis=0), np.flatnonzero(np.isfinite(hit.min(axis=0)))
        seen = scan.points[np.array(level)[row[cols]], cols, :2]
        self.place.match(self.grid, self._away_from_people(nav.to_map(seen, pose, offset), t), raw)
        pose = self.place.correct(raw)
        body = nav.to_map(seen, pose, offset)
        origin = nav.to_map(scan.origin[None, :2], pose, offset)[0]
        middle = scan.origin[:2] + scan.directions[level[1], :, :2]
        directions = nav.to_map(middle, pose, offset) - origin
        directions = directions / np.linalg.norm(directions, axis=1, keepdims=True)
        self.grid.clear(origin, directions, reach, body)
        self.grid.note_view(origin, directions, reach)
        # At the start, take the few centimetres around the chair to be free as well, or it could not set off,
        # and so while backing up, when the driver watches. Otherwise a map square that the chair only partly covers does
        # not count, because something may stand in the rest.
        trusted = self.scans == 0 or self.sent[0] < 0
        under = self._floor_under if trusted else self._floor_under * (1 - 0.08 / np.array([self.spec.width, self.spec.length]))
        self.grid.note_known(nav.to_map(under, pose, offset), and_beside=trusted)
        self.people.update(body, origin, np.array([math.sin(pose[2]), math.cos(pose[2])]), self.grid, t)
        self.grid.note_solid(body)
        still = self._away_from_people(body, t)
        close = np.hypot(*(still - origin).T) < SURE_WITHIN_M
        # Something new and near may be beside the chair, out of view, by the next scan, so remember it at once. Next to
        # something already known, a single reading is more likely noise, and would make a doorway look too narrow.
        close &= ~self.grid.beside_known(still)
        self.grid.add("body", still[~close])
        self.grid.add("body", still[close], gain=4)
        self.fresh = body[np.hypot(*(body - origin).T) < 2.5]
        self._level_now = body
        self._remember_low_and_high(scan, obstacle & (np.arange(len(obstacle)) != level[0])[:, None]
                                    & (np.arange(len(obstacle)) != level[1])[:, None], pose)
        self.scans += 1
        if self.scans % REPLAN_EVERY_SCANS == 1:
            began = time.perf_counter()
            self.next_route = self._plan(pose, t)
            self.plan_ms.append((time.perf_counter() - began) * 1000)
        elif self.scans % REPLAN_EVERY_SCANS == 1 + PLAN_DELAY_SCANS:
            if self.next_route is not None or self.missed_plans >= 2:
                self.route = self.next_route
            self.missed_plans = 0 if self.next_route is not None else self.missed_plans + 1
            # planning runs beside the control loop, so its result comes late

    def _away_from_people(self, points: np.ndarray, t: float, reach: float = 0.25) -> np.ndarray:
        for person in self.people.confirmed():
            points = points[np.hypot(*(points - person.at(t)).T) > person.radius + reach]
        return points

    def _remember_low_and_high(self, scan: sensors.Scan, obstacle: np.ndarray, pose) -> None:
        points = scan.points[obstacle]
        if not len(points):
            return
        where = nav.to_map(points[:, :2], pose, self.spec.axle_offset)
        tall = np.zeros((self.grid.n, self.grid.n), dtype=bool)          # already known at sensor height
        rows, cols = self.grid.cells(self._level_now)
        tall[self.grid.around(rows, cols, 3)] = True
        keep = ~tall[self.grid.cells(where)]
        for person in self.people.tracks:
            keep &= np.hypot(*(where - (person.x, person.y)).T) > person.radius + 0.35
        low = points[:, 2] < nav.KNEE_HEIGHT_M
        self.grid.add("low", where[keep & low], gain=1)
        self.grid.add("high", where[keep & ~low], gain=1)

    def _plan(self, pose, t: float) -> Optional[np.ndarray]:
        half = self.spec.width / 2
        self.place.field = self.grid.clearance()
        if self.guessing and self.guessed_at is None:
            return None
        sweeps = [np.array([p.at(t + dt) for dt in np.arange(0.0, 2.0, 0.1)]) for p in self.everyone(t)]
        beside = self._beside(pose[0], pose[1], 4.0)
        free = self.grid.clearance(beside) if len(beside) else self.place.field
        route = None
        if sweeps:                                   # first try to go round where people are heading
            blocked = np.concatenate([s + off for s in sweeps for off in
                                      [(a * 0.2, b * 0.2) for a in (-1, 0, 1) for b in (-1, 0, 1)]])
            route = nav.plan_lined_up(self.grid, self.grid.clearance(np.concatenate([blocked, beside])), pose[:2], self.goal, half, self._wanted_gap())
        if route is None:
            route = nav.plan_lined_up(self.grid, free, pose[:2], self.goal, half, self._wanted_gap())
        if self.guessing and route is not None and \
                np.hypot(*np.diff(route, axis=0).T).sum() > LONG_WAY_ROUND * math.dist(pose[:2], self.goal) + 0.3:
            return None                              # the guess is behind something, so it was probably wrong
        return route

    # --- Guessing the destination --------------------------------------------------------------------
    def _guess(self, pose, user: Command, t: float) -> None:
        """Turn the guessed direction into a destination a little way ahead, at a spot where the chair fits."""
        self.guess = (None, 0.0)
        bearing = None
        if self.guesser is not None and user[0] >= 0:
            name, chance, bearing = self.guesser.guess(self.watcher.features())
            self.guess = (name, chance)
        if bearing is None:
            self.unsure_since = self.unsure_since if self.unsure_since is not None else t
            if self.guess[0] is not None or t - self.unsure_since > KEEP_GUESS_S:
                self.guessed_at = self.route = self.next_route = None
            return
        self.unsure_since = None
        room = self.place.field
        if room is None:
            return
        for far in (intent.LOOK_M, 1.4, 1.0):
            for aside in (0.0, -0.12, 0.12, -0.25, 0.25):
                angle = pose[2] + bearing + aside
                spot = (pose[0] + far * math.sin(angle), pose[1] + far * math.cos(angle))
                if room[self.grid.cells(np.array([spot]))][0] > self.spec.width / 2 + 0.05:
                    self.goal = self.guessed_at = spot
                    return
        self.guessed_at = self.route = self.next_route = None

    def _bend(self, pose, t: float) -> Command:
        """No destination: what the driver asks for, or the nearest command that keeps its distance."""
        v, w = max(self.smooth_user[0], 0.0), self.smooth_user[1]
        cruise = min(v, self.max_speed, CAMERA_FAULT_SPEED if self.problems["camera"] or (self.sides and not self._sides_work()) else math.inf)
        return self._best(pose, t, w, cruise, max(cruise, 0.1))

    # --- Predicting ----------------------------------------------------------------------------------
    def _look_around(self, pose) -> None:
        x, y, _ = pose
        low = np.concatenate([self.grid.near("body", x, y, 2.2), self.grid.near("low", x, y, 2.2)])
        if len(self.fresh):                          # a brand-new obstacle counts at once, before it is confirmed
            cells = self.grid.cells(self.fresh)
            new = (self.grid.score["body"][cells] < 4) & ~self.grid.noise(*cells)
            low = np.concatenate([low, self.fresh[new]])
        self.crowded = bool(len(low)) and float(self._gap_ahead(low, pose)) < 0.30
        low = np.concatenate([low, self._beside(x, y, 2.2), self.side_fresh])
        high = self.grid.near("high", x, y, 1.5)
        reach = 0.6 + self.spec.length / 2 - self.spec.axle_offset + 1.6 * self.max_speed
        self._near = tuple(_thin(p[np.hypot(*(p - (x, y)).T) < reach]).astype(np.float32) for p in (low, high))

    def _gap_ahead(self, points: np.ndarray, pose) -> float:
        """Distance from the front edge to the nearest thing directly in front."""
        d = points - (pose[0], pose[1])
        c, s = math.cos(pose[2]), math.sin(pose[2])
        right, forward = d[:, 0] * c - d[:, 1] * s, d[:, 0] * s + d[:, 1] * c + self.spec.axle_offset
        front = forward[(np.abs(right) < self.spec.width / 2) & (forward > 0)] - self.spec.length / 2
        return float(front.min()) if len(front) else math.inf

    def _clearances(self, poses: np.ndarray, times: np.ndarray, t: float, each: bool = False) -> np.ndarray:
        """Gap between the chair and anything known, for poses shaped (options, steps, 3).

        With `each`, the gap to every single obstacle point and person, along a last axis, instead of only the smallest.
        """
        offset, spec = self.spec.axle_offset, self.spec
        poses = poses.astype(np.float32)
        c, s = np.cos(poses[..., 2])[..., None], np.sin(poses[..., 2])[..., None]

        def gap(points, half_width, front, back):
            """Distance to the nearest of the points, or how deep one is inside (negative)."""
            dx, dy = points[..., 0] - poses[..., 0, None], points[..., 1] - poses[..., 1, None]
            right, forward = dx * c - dy * s, dx * s + dy * c + offset
            outside_x = np.abs(right) - half_width
            outside_y = np.abs(forward - (front + back) / 2) - (front - back) / 2
            if each:
                return np.where(np.maximum(outside_x, outside_y) < 0, np.maximum(outside_x, outside_y),
                                np.hypot(np.maximum(outside_x, 0), np.maximum(outside_y, 0)))
            deepest = np.maximum(outside_x, outside_y).min(axis=-1)
            np.maximum(outside_x, 0, out=outside_x)
            np.maximum(outside_y, 0, out=outside_y)
            outside_x *= outside_x
            outside_y *= outside_y
            outside_x += outside_y
            return np.where(deepest < 0, deepest, np.sqrt(outside_x.min(axis=-1)))

        low, high = self._near
        if each:
            parts = [np.full((*poses.shape[:2], 1), 2.0), gap(low, spec.width / 2, spec.length / 2, -spec.length / 2),
                     gap(high, BODY_HALF_WIDTH, BODY_FRONT, BODY_BACK)]
            for p in self.everyone(t):
                path = np.array([p.at(t + dt) for dt in times])
                for spots in (path, np.repeat(np.array([p.at(t)]), len(times), axis=0)) if p.moving else (path,):
                    parts.append(gap(spots[None, :, None, :], spec.width / 2, spec.length / 2, -spec.length / 2)
                                 - p.radius - PERSON_MARGIN_M + MARGIN_M)
            return np.concatenate(parts, axis=-1)
        result = np.full(poses.shape[:2], 2.0)
        if len(low):
            result = np.minimum(result, gap(low, spec.width / 2, spec.length / 2, -spec.length / 2))
        if len(high):
            result = np.minimum(result, gap(high, BODY_HALF_WIDTH, BODY_FRONT, BODY_BACK))
        for p in self.everyone(t):                   # they may keep walking, or stop where they are
            path = np.array([p.at(t + dt) for dt in times])
            for spots in (path, np.repeat(np.array([p.at(t)]), len(times), axis=0)) if p.moving else (path,):
                distance = gap(spots[None, :, None, :], spec.width / 2, spec.length / 2, -spec.length / 2)
                result = np.minimum(result, distance - p.radius - PERSON_MARGIN_M + MARGIN_M)
        return result

    @staticmethod
    def _arcs(pose, v: np.ndarray, w: np.ndarray, dt: float) -> np.ndarray:
        """Axle poses while driving per-step speeds and yaw rates shaped (options, steps)."""
        turn = np.cumsum(w * dt, axis=1)
        middle = pose[2] + turn - w * dt / 2
        return np.stack([pose[0] + np.cumsum(v * np.sin(middle) * dt, axis=1),
                         pose[1] + np.cumsum(v * np.cos(middle) * dt, axis=1), pose[2] + turn], axis=-1)

    def _enters_unseen(self, poses: np.ndarray) -> np.ndarray:
        """Would the chair's outline move over floor that no sensor has seen? For poses shaped (options, steps, 3).

        The sensors look forward, so a door frame right beside the chair at the start may never have been in view.
        """
        c, s = np.cos(poses[..., 2])[..., None], np.sin(poses[..., 2])[..., None]
        right, forward = self._outline.T
        points = np.stack([poses[..., 0, None] + right * c + forward * s, poses[..., 1, None] - right * s + forward * c], axis=-1)
        return ~self.grid.known[self.grid.cells(points.reshape(-1, 2))].reshape(points.shape[:-1]).all(axis=(1, 2))

    def _steady(self, pose, options: np.ndarray, horizon: float, t: float) -> np.ndarray:
        dt = 0.2
        steps = round(horizon / dt)
        v, w = (np.repeat(options[:, k:k + 1], steps, axis=1) for k in (0, 1))
        # Turning on the spot slows down as the chair lines up, so it does not sweep the full circle
        w = np.where(v == 0.0, w * np.exp(-STEER_GAIN * dt * (np.arange(steps) + 0.5)), w)
        return self._clearances(self._arcs(pose, v, w, dt), dt * np.arange(1, steps + 1), t)

    # --- Proposing -----------------------------------------------------------------------------------
    def _propose(self, pose, t: float) -> Command:
        """Follow the planned route, choosing the best of a fan of short arcs."""
        if self.route is None:
            return self._bend(pose, t) if self.guessing else (0.0, 0.0)
        gaps = np.hypot(*(self.route - pose[:2]).T)
        start = int(np.argmin(gaps))
        remaining = float(np.hypot(*(self.goal - np.array(pose[:2]))))
        ahead = start + int(np.argmax(gaps[start:] > 0.55)) if (gaps[start:] > 0.55).any() else len(self.route) - 1
        tx, ty = self.route[ahead]
        if ahead == len(self.route) - 1 and remaining < 0.55 and len(self.route) > 4:
            d = self.route[-1] - self.route[-4]      # aim past the end so the final heading stays steady
            n = float(np.hypot(*d))
            if n > 1e-3:
                tx, ty = self.route[-1] + d / n * (0.55 - remaining)
        error = core.wrap_angle(math.atan2(tx - pose[0], ty - pose[1]) - pose[2])
        aim = core.clamp(STEER_GAIN * error, -1.0, 1.0)
        cruise = self.max_speed                      # the speed allowed here, also the yardstick for the score below
        if self.problems["camera"] or (self.sides and not self._sides_work()):
            cruise = min(cruise, CAMERA_FAULT_SPEED)
        if self.careful_doors and self.at_narrow:
            cruise = min(cruise, CAREFUL_DOOR_SPEED)
        top = min(cruise, math.sqrt(2 * 0.5 * max(remaining - 0.05, 0.0)) + 0.02)
        top *= max(0.0, math.cos(error)) ** 2 if abs(error) < math.radians(50) else 0.0
        return self._best(pose, t, aim, top, cruise)

    def _best(self, pose, t: float, aim: float, top: float, cruise: float) -> Command:
        """The best of a fan of short arcs around the turning rate `aim`, at speeds up to `top`."""
        speeds = np.array([top, 0.7 * top, 0.4 * top, min(0.4 * top, 0.15), min(0.4 * top, 0.8 * CRAWL_MPS), 0.0])
        rates = np.clip(aim + np.array([0, -.1, .1, -.2, .2, -.35, .35, -.55, .55, -.8, .8]), -1.0, 1.0)
        options = np.array([(v, w) for v in speeds for w in rates] + [(0.0, 0.0)])
        clear = self._steady(pose, options, 1.6, t)
        now = float(self._clearances(np.array([[pose]]), np.zeros(1), t)[0, 0])
        closest, wanted = clear.min(axis=1), self._wanted_gap()
        # At a narrow place a tight but safe pass must beat stopping in front of it for ever
        closeness_cost = 0.35 if self.at_narrow else 1.5
        score = (options[:, 0] / max(cruise, 0.1) - 0.8 * np.abs(options[:, 1] - aim)
                 - closeness_cost * np.clip((wanted - closest) / wanted, 0.0, 1.0))
        safe = closest >= np.minimum(_margin(options[:, 0], options[:, 1]) + 0.01, now - 0.005)
        moving = np.flatnonzero(safe & (options[:, 0] > CRAWL_MPS))
        if len(moving):                              # only crawl where the floor has not been seen
            v, w = (np.repeat(options[moving, k:k + 1], 4, axis=1) for k in (0, 1))
            safe[moving[self._enters_unseen(self._arcs(pose, v, w, 0.2))]] = False
        if not safe.any():
            return 0.0, 0.0
        best = int(np.argmax(np.where(safe, score, -np.inf)))
        return float(options[best, 0]), float(options[best, 1])

    def _authority(self, pose, user: Command, t: float) -> float:
        """How much the driver needs help: from the gap their own command would leave, and the route ahead."""
        clear = self._steady(pose, np.array([user]), 1.6, t)[0]
        gap = float(clear.min()) - MARGIN_M - max(0.0, self._wanted_gap() - nav.COMFORT_M)
        soon = 1.0 - 0.4 * int(np.argmin(clear)) / len(clear)
        alpha = core.compute_alpha(100.0 * soon * core.clamp(1.0 - gap / core.SAFE_CLEARANCE_M, 0.0, 1.0), max(gap, 0.0))
        self.at_narrow = False
        if self.route is not None:
            # Off-centre recovery: line up early when a narrow place is coming, not when already in it
            near = self.route[np.hypot(*(self.route - pose[:2]).T) < 2.0]
            walls = self.grid.near("body", pose[0], pose[1], 2.6)
            if len(near) and len(walls):
                narrow = np.hypot(*(near[:, None] - walls[None]).transpose(2, 0, 1)).min() < self.spec.width / 2 + 0.25
                self.at_narrow = bool(narrow)
                if narrow:
                    disagreement = abs(user[1] - self.proposal[1]) / 0.35
                    alpha = max(alpha, 0.9 * core.clamp(disagreement, 0.35, 1.0))
        return alpha

    # --- Safety check --------------------------------------------------------------------------------
    def _is_safe(self, pose, command: Command, t: float, own_eyes: bool = False) -> bool:
        """Could the chair still brake to a stop without touching anything if it obeyed this command now?"""
        v, w = command
        dt, reaction = 0.08, core.REACTION_TIME_S
        stop_time = max(abs(v) / core.MAX_DECEL_MPS2, abs(w) / physics3d.MAX_YAW_ACCEL)
        steps = max(4, math.ceil((reaction + stop_time + 0.1) / dt))
        times = dt * np.arange(1, steps + 1)
        slow = np.maximum(times - reaction, 0.0)
        speed = np.sign(v) * np.maximum(abs(v) - core.MAX_DECEL_MPS2 * slow, 0.0)
        rate = np.sign(w) * np.maximum(abs(w) - physics3d.MAX_YAW_ACCEL * slow, 0.0)
        arc = self._arcs(pose, speed[None], rate[None], dt)
        # Over floor that no sensor has seen the chair may only crawl and turn slowly. Forbidding it completely would trap
        # a chair that starts next to a wall. When backing up or overriding, the driver is the one who looks.
        if not own_eyes and (abs(v) > CRAWL_MPS + 1e-6 or abs(w) > SPIN_LIMIT_NEAR_PEOPLE + 1e-6) and self._enters_unseen(arc)[0]:
            return False
        clear = self._clearances(arc, times, t)[0]
        now = float(self._clearances(np.array([[pose]]), np.zeros(1), t)[0, 0])
        margin = float(_margin(v, w))
        if v < 0 and own_eyes and float(clear.min()) >= REVERSE_MARGIN_M:
            return True
        if now >= MARGIN_M:
            return float(clear.min()) >= margin
        # Already closer than the margin to something: allow sliding along it or moving away, never closing in on it.
        # Every obstacle is judged by its own gap. Judging by the smallest gap alone let one false reading inside the
        # chair's outline hide the real wall next to it.
        gaps = self._clearances(arc, times, t, each=True)[0].min(axis=0)
        gaps_now = self._clearances(np.array([[pose]]), np.zeros(1), t, each=True)[0, 0]
        closing_in = (gaps < gaps_now - 1e-4) & (gaps < np.maximum(TOUCHING_M, gaps_now - 0.0004))
        return not (closing_in & (gaps < margin)).any()

    def command(self, pose: Tuple[float, float, float], user: Command, t: float, override: bool = False) -> Output:
        """The command to send to the motors for this control step. `pose` is raw odometry."""
        user = tuple(float(u) if math.isfinite(u) else 0.0 for u in user)
        if all(map(math.isfinite, pose)):
            self._watch_drive(pose, user)
            out = self._decide(pose, user, t, override)
        else:
            out = Output(0.0, 0.0, 1.0, DRIVE_FAULT)
        self.sent = (out.v, out.omega)
        return out

    def _watch_drive(self, pose: Tuple[float, float, float], user: Command) -> None:
        """Does the chair move as it was told, and do the wheel sensors agree with the LiDAR?"""
        dt = physics3d.CONTROL_DT
        if self.last_pose is not None:
            dx, dy = pose[0] - self.last_pose[0], pose[1] - self.last_pose[1]
            reported = ((dx * math.sin(pose[2]) + dy * math.cos(pose[2])) / dt, core.wrap_angle(pose[2] - self.last_pose[2]) / dt)
            self.moving = reported
            rate = core.MAX_DECEL_MPS2 if abs(self.sent[0]) < abs(self.expected[0]) else core.MAX_ACCEL_MPS2
            limits = (rate * dt, physics3d.MAX_YAW_ACCEL * dt)
            self.expected = tuple(e + core.clamp(s - e, -m, m) for e, s, m in zip(self.expected, self.sent, limits))
            self.mismatch = tuple(core.blend(old, r - e, dt / DRIVE_MISMATCH_S)
                                  for old, r, e in zip(self.mismatch, reported, self.expected))
        self.last_pose = pose
        self.hands_off_s = self.hands_off_s + dt if abs(user[0]) + abs(user[1]) < 0.02 else 0.0
        if any(abs(m) > limit for m, limit in zip(self.mismatch, DRIVE_MISMATCH)) or self.place.beyond > self.place.SUSPICIOUS_M:
            self.drive_fault = True
        elif self.hands_off_s > HANDS_OFF_RESET_S:
            self.drive_fault = False

    def _decide(self, pose: Tuple[float, float, float], user: Command, t: float, override: bool) -> Output:
        for name, oldest in (("lidar", LIDAR_MAX_AGE_S), ("camera", CAMERA_MAX_AGE_S), *((n, LIDAR_MAX_AGE_S) for n in SIDES if self.sides)):
            if t - self.read_at[name] > oldest and self.problems[name] != ["starting"]:
                self.problems[name] = ["late"]       # until a fresh reading arrives
        pose = self.place.correct(pose)
        dt = physics3d.CONTROL_DT
        k = dt / 0.2
        self.smooth_user = tuple(core.blend(old, new, k) for old, new in zip(self.smooth_user, user))
        if self.problems["lidar"] or self.drive_fault:
            self.alpha = 1.0
            if override:                             # blind: the driver may still creep, unprotected
                self.alpha = 0.0
                return Output(core.clamp(user[0], -OVERRIDE_CREEP_MPS, OVERRIDE_CREEP_MPS),
                              core.clamp(user[1], -OVERRIDE_CREEP_RAD_S, OVERRIDE_CREEP_RAD_S), 0.0, "override")
            if self.problems["lidar"] == ["starting"]:
                return Output(0.0, 0.0, 1.0, "starting")
            if self.drive_fault:
                return Output(0.0, 0.0, 1.0, DRIVE_FAULT)
            if self.crowded and not {"frozen", "late"} & set(self.problems["lidar"]):
                # Something was right in front, so it is probably just covering the scanner. Ask once to back away.
                if user[0] < 0:
                    return Output(max(user[0], -OVERRIDE_CREEP_MPS), 0.0, 0.0, "reversing")
                return Output(0.0, 0.0, 1.0, BACK_UP)
            return Output(0.0, 0.0, 1.0, "sensor fault")
        if self.guessing:
            self.watcher.hear(user, *self.moving)
            if abs(user[0]) + abs(user[1]) < 0.02 and not override:     # without a destination, letting go means stop
                self.alpha, self.blocked_since = 0.0, None
                if self.hands_off_s > KEEP_GUESS_S:
                    self.route = self.next_route = self.guessed_at = None
                return Output(0.0, 0.0, 0.0, "following driver")
        elif math.dist(pose[:2], self.goal) < 0.10:
            self.arrived = True
        if self.think_in == 0:                       # plan ahead at 10 Hz; the safety check runs at 50 Hz
            self._look_around(pose)
            if self.guessing:
                self.guess_in -= 1
                if self.guess_in <= 0:
                    self._guess(pose, user, t)
                    self.guess_in = GUESS_EVERY_THOUGHTS
            self.proposal = (0.0, 0.0) if self.arrived else self._propose(pose, t)
            self.target_alpha = 1.0 if self.arrived else self._authority(pose, self.smooth_user, t)
            # Driver and copilot pulling opposite ways can cancel out; after a second the copilot's plan wins
            if abs(user[0]) + abs(user[1]) > 0.1 and self.blocked_since and t - self.blocked_since > STALEMATE_S:
                self.plan_wins_until = t + PLAN_WINS_S
            if t < self.plan_wins_until:
                self.target_alpha = 1.0
            self.think_in = THINK_EVERY_STEPS
        self.think_in -= 1
        self.alpha = 0.0 if override else core.blend(self.alpha, self.target_alpha, dt / ALPHA_TAU_S)
        if user[0] < -0.02 and not override:
            return self._reverse(pose, user, t)
        stuck_s = t - self.blocked_since if self.blocked_since else 0.0
        limit = user[0] if (stuck_s < STALEMATE_S and t >= self.plan_wins_until) or abs(user[1]) < 0.3 else max(user[0], CREEP_MPS)
        w = core.blend(user[1], self.proposal[1], self.alpha)
        # The copilot may slow the driver down but never drives faster than the driver asks
        v = core.blend(user[0], min(limit, self.proposal[0]), self.alpha)
        if self.careful_doors and self.at_narrow and not override:
            v = min(v, CAREFUL_DOOR_SPEED)
        wants_to_move = abs(user[0]) > 0.02 or abs(user[1]) > 0.02
        slowly = lambda rate: core.clamp(rate, -SPIN_LIMIT_NEAR_PEOPLE, SPIN_LIMIT_NEAR_PEOPLE)
        allowed = [(v, w), (v * 0.5, w * 0.5)] if override else [
            (v, w), (v * 0.5, w), (min(limit, self.proposal[0]), self.proposal[1]), (min(v, CRAWL_MPS), slowly(w)),
            (min(limit, self.proposal[0], CRAWL_MPS), slowly(self.proposal[1])),
            (0.0, self.proposal[1]), (0.0, slowly(self.proposal[1]))]
        spin = SPIN_LIMIT_NEAR_PEOPLE if self.people.recently_near(pose[0], pose[1], t) else SPIN_LIMIT
        for i, option in enumerate(allowed):
            if abs(option[0]) < 0.15:                # the sides are out of view, so turn slowly enough to see and stop
                option = (option[0], core.clamp(option[1], -spin, spin))
            if self._is_safe(pose, option, t, override):
                self.steps_moving = self.steps_moving + 1 if abs(option[0]) + abs(option[1]) > 0.03 else 0
                if self.steps_moving == 0:
                    self.blocked_since = self.blocked_since or t
                elif self.steps_moving >= MOVING_AGAIN_STEPS:                # a short twitch is not progress
                    self.blocked_since = None
                status = ("arrived" if self.arrived else "override" if override
                          else "waiting" if wants_to_move and abs(option[0]) + abs(option[1]) < 0.03
                          else "steering clear" if i else "helping" if self.alpha > 0.5 else "following driver")
                if status == "waiting":
                    status = self._why(pose, t)
                    if status != WAITING and t - self.blocked_since > BACK_UP_AFTER_S:
                        status = BACK_UP
                return Output(*option, self.alpha if i < 2 else 1.0, status)
        self.blocked_since = self.blocked_since or t
        if not override and wants_to_move and t - self.blocked_since > BACK_UP_AFTER_S and self._why(pose, t) != WAITING:
            return Output(0.0, 0.0, 1.0, BACK_UP)
        if override and t - self.blocked_since > OVERRIDE_WAIT_S:
            return Output(core.clamp(user[0], -OVERRIDE_CREEP_MPS, OVERRIDE_CREEP_MPS),
                          core.clamp(user[1], -OVERRIDE_CREEP_RAD_S, OVERRIDE_CREEP_RAD_S), 0.0, "override creep")
        return Output(0.0, 0.0, 1.0, self._why(pose, t))

    def _reverse(self, pose, user: Command, t: float) -> Output:
        """The driver backs up. The side scanners miss low and high things, so this stays slow and the driver has to look."""
        command = (max(user[0], -REVERSE_MPS), core.clamp(user[1], -SPIN_LIMIT_NEAR_PEOPLE, SPIN_LIMIT_NEAR_PEOPLE))
        self.blocked_since = None
        if self._is_safe(pose, command, t, own_eyes=True):
            return Output(*command, 0.0, "reversing")
        return Output(0.0, 0.0, 1.0, self._why(pose, t))

    def _why(self, pose, t: float) -> str:
        if any(math.dist(p.at(t), pose[:2]) < 2.5 for p in self.everyone(t)):
            return WAITING
        return "no safe route" if self.route is None else "stopped for an obstacle"


def _margin(v, w):
    """Gap the safety check asks for at a speed and turning rate. Position and timing errors matter more at speed."""
    corner = np.abs(v) + CORNER_M * np.abs(w)
    return MARGIN_M + MARGIN_PER_MPS * np.maximum(corner - SLOW_CORNER_MPS, 0.0)


def _thin(points: np.ndarray, size: float = 0.03) -> np.ndarray:
    """At most one point per small square, to keep the checks fast."""
    if not len(points):
        return points
    cells = np.floor(points / size).astype(np.int64)
    return points[np.unique(cells[:, 0] * 1_000_003 + cells[:, 1], return_index=True)[1]]


class HandTuned:
    """The earlier 2D doorway controller, given the same sensors: centre on the nearest opening, brake if blocked."""

    def __init__(self, spec: physics3d.ChairSpec, max_speed: float):
        self.spec, self.max_speed = spec, max_speed
        self.gap: Optional[Dict[str, Any]] = None
        self.outline = np.zeros((0, 2))
        self.fault, self.alpha = True, 0.0

    def sense(self, scans: Dict[str, sensors.Scan], scan_pose, t: float) -> None:
        scan = scans.get("lidar")
        if scan is None:
            return
        self.fault = bool(scan.problems)
        if self.fault:
            return
        offset = self.spec.axle_offset
        obstacle = nav.split_ground(scan, camera=False)
        self.outline = nav.to_map(scan.points[obstacle][:, :2], scan_pose, offset)
        ahead = [o for o in sensors.detect_openings(scan) if o["center"][1] > 0.3 and math.hypot(*o["center"]) < 5.0]
        if ahead:
            nearest = min(ahead, key=lambda o: math.hypot(*o["center"]))
            self.gap = {"width": nearest["width"], "center": nav.to_map(np.array([nearest["center"]]), scan_pose, offset)[0],
                        "ends": nav.to_map(np.array(nearest["ends"]), scan_pose, offset)}

    def command(self, pose, user: Command, t: float, override: bool = False) -> Output:
        if self.fault:
            return Output(0.0, 0.0, 1.0, "sensor fault")
        if override:
            self.alpha = 0.0
            return Output(*user, 0.0, "override")
        c, s = math.cos(pose[2]), math.sin(pose[2])

        def local(points):
            d = np.atleast_2d(points) - pose[:2]
            return np.stack([d[:, 0] * c - d[:, 1] * s, d[:, 0] * s + d[:, 1] * c + self.spec.axle_offset], axis=1)

        steer_user, steer_cop, alpha = user[1] / HEADING_GAIN, user[1] / HEADING_GAIN, 0.0
        if self.gap is not None:
            x, y = local(self.gap["center"])[0]
            target = copilot_target({"width": self.gap["width"], "center_x": x, "center_y": y}, 0.0, 0.0, 0.0)
            alpha = target["alpha"]
            if target["phi"] is not None:
                steer_cop = target["phi"]
            else:
                self.gap = None
        self.alpha += (alpha - self.alpha) * physics3d.CONTROL_DT / ALPHA_TAU_S
        omega = ASSIST_GAIN * core.blend(steer_user, steer_cop, self.alpha)
        v = core.blend(user[0], min(user[0], 0.65), self.alpha)
        points = local(self.outline)
        on_wall = np.zeros(len(points), dtype=bool)
        if self.gap is not None:
            a, b = local(self.gap["ends"])
            along = (b - a) / max(float(np.hypot(*(b - a))), 1e-6)
            on_wall = np.abs((points[:, 0] - a[0]) * along[1] - (points[:, 1] - a[1]) * along[0]) < 0.12
        half = self.spec.width / 2 + np.where(on_wall, 0.0, 0.05)
        front = points[:, 1] - self.spec.length / 2
        blocking = (np.abs(points[:, 0]) <= half) & (front > -0.05)
        if blocking.any() and core.aeb_required(max(user[0], 0.0), float(front[blocking].min())):
            nearest = int(np.argmin(np.where(blocking, front, np.inf)))
            return Output(0.0, ASSIST_GAIN * steer_cop if on_wall[nearest] else 0.0, 1.0, "stopped for an obstacle")
        return Output(v, omega, self.alpha, "helping" if self.alpha > 0.5 else "following driver")


class DriverModel:
    """Invented driver: steers toward the route with a delay, a steady drift to one side and hand tremor.

    It sees the true scene, like a person would, but does not react to people or obstacles ahead. It is a
    test input, not a model of any real wheelchair user. When the chair asks, it backs up a little.
    """
    DELAY_S = 0.35
    NOTICE_S = 1.0           # time to notice the request and look behind
    BACK_UP_S = 5.0

    def __init__(self, path: List[Tuple[float, float]], speed: float, drift_deg: float, tremor_deg: float,
                 rng: np.random.Generator):
        self.path, self.speed, self.rng = path, speed, rng
        self.drift = math.radians(drift_deg) * (1 if rng.random() < 0.5 else -1)
        self.tremor, self.phase = math.radians(tremor_deg), float(rng.uniform(0, 2 * math.pi))
        lengths = [0.0]
        for a, b in zip(path, path[1:]):
            lengths.append(lengths[-1] + math.dist(a, b))
        self.arc = np.arange(0.0, lengths[-1] + 0.02, 0.02)
        self.points = np.stack([np.interp(self.arc, lengths, [p[k] for p in path]) for k in (0, 1)], axis=1)
        self.progress = 0
        self.seen: List[Tuple[float, float, float]] = []
        self.back_up_at: Optional[float] = None

    def hear(self, status: str, t: float) -> None:
        if status == BACK_UP and self.back_up_at is None:
            self.back_up_at = t + self.NOTICE_S

    def command(self, pose: Tuple[float, float, float], t: float, clear_behind: bool = True) -> Command:
        self.seen.append(pose)
        if self.back_up_at is not None:
            if self.back_up_at <= t < self.back_up_at + self.BACK_UP_S:
                return (-0.2 if clear_behind else 0.0), 0.0
            if t >= self.back_up_at + self.BACK_UP_S:
                self.back_up_at = None
        x, y, heading = self.seen[max(0, len(self.seen) - 1 - round(self.DELAY_S / physics3d.CONTROL_DT))]
        window = self.points[self.progress:self.progress + 60]
        self.progress += int(np.argmin(np.hypot(*(window - (x, y)).T)))
        remaining = self.arc[-1] - self.arc[self.progress]
        if remaining < 0.05 or math.dist(pose[:2], self.points[-1]) < 0.08:
            return 0.0, 0.0
        tx, ty = self.points[min(self.progress + 35, len(self.points) - 1)]
        if remaining < 0.3:
            tx, ty = self.points[-1] + (self.points[-1] - self.points[-20])
        error = core.wrap_angle(math.atan2(tx - x, ty - y) - heading)
        shake = self.tremor * math.sin(2 * math.pi * 4.5 * t + self.phase) + math.radians(float(self.rng.normal(0, 1)))
        steer = core.clamp(2.5 * (error + self.drift + shake), -1.2, 1.2)
        speed = 0.0 if abs(error) > math.radians(60) else self.speed * math.cos(error)
        return min(speed, math.sqrt(2 * 0.5 * remaining)), steer
