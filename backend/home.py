"""
Home accessibility checker: does a wheelchair fit through a home plan, and what would have to change?

The chair is a rectangle that can drive straight (forwards or backwards) and turn on the spot. Its exact
outline is tested against every wall and piece of furniture on a 5 cm grid with 16 headings, so every
route found here is one the outline really fits along. The search can miss a route that needs finer
steering, so "cannot reach" means "not without squeezing".

Suggestions are never guesses: each one is applied to the plan and the whole plan is checked again.
It is plain geometry on measurements a person typed in. It does not replace an occupational therapist
or a builder, and it knows nothing about door swings, knee room under tables, transfers or load-bearing walls.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Literal, Optional, Set, Tuple

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

try:
    from . import physics3d, tavily_search, worlds
except ImportError:
    from backend import physics3d, tavily_search, worlds

CELL = 0.05
OUTSIDE_M = 1.5                  # floor assumed around the home, so an entrance can start outside
FIT_SIDE_M = 0.01                # smallest gap on every side for the chair to count as fitting at all
MIN_SPARE_M = 2 * FIT_SIDE_M + CELL      # narrowest passable gap minus chair width; the cell covers steering error
EASY_SIDE_M = 0.05               # room on every side that an easy route needs; it must also need no backing up
EASY_SPARE_M = 2 * EASY_SIDE_M + CELL
REACH_M = 0.30                   # the middle of the chair must get this close to a place
TURN_NEAR_M = 1.0
SHIFTS_M = (0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0)
REGIONS = tuple(tavily_search.REGION_CATALOG)

Name = Field(min_length=1, max_length=40, pattern=r"^[^\x00-\x1f#]+$")
Rect = Tuple[float, float, float, float]            # centre x, y and half sizes


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class HomeDoor(_Strict):
    name: str = Name
    at: float = Field(ge=0, le=30, description="Distance from the wall's start to the near edge of the opening")
    width: float = Field(ge=0.4, le=4.0, description="Clear opening with the door open")
    step_m: float = Field(default=0.0, ge=0, le=0.3, description="Height of a raised threshold")


class HomeWall(_Strict):
    name: str = Name
    start: Tuple[float, float]
    end: Tuple[float, float]
    doors: List[HomeDoor] = Field(default=[], max_length=10)

    @property
    def length(self) -> float:
        return math.dist(self.start, self.end)

    @model_validator(mode="after")
    def _valid(self):
        if min(abs(self.start[k] - self.end[k]) for k in (0, 1)) > 1e-6:
            raise ValueError(f"wall '{self.name}' must run straight across or straight up the plan")
        if self.length < 0.1:
            raise ValueError(f"wall '{self.name}' is too short")
        edge = 0.0
        for d in sorted(self.doors, key=lambda d: d.at):
            if d.at < edge - 1e-6 or d.at + d.width > self.length + 1e-6:
                raise ValueError(f"door '{d.name}' does not fit in wall '{self.name}'")
            edge = d.at + d.width
        return self


class Furniture(_Strict):
    name: str = Name
    center: Tuple[float, float]
    size: Tuple[float, float]
    height: float = Field(default=0.8, ge=0.05, le=3)
    movable: bool = True

    @model_validator(mode="after")
    def _valid(self):
        if not all(0.05 <= s <= 6 for s in self.size):
            raise ValueError(f"'{self.name}' must be between 5 cm and 6 m on each side")
        return self


class Place(_Strict):
    name: str = Name
    at: Tuple[float, float]


class Home(_Strict):
    name: str = Name
    start: Tuple[float, float] = Field(description="Where the chair begins, usually the entrance")
    walls: List[HomeWall] = Field(min_length=1, max_length=60)
    furniture: List[Furniture] = Field(default=[], max_length=60)
    places: List[Place] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _valid(self):
        names = [i.name for i in (*self.walls, *self.furniture, *self.places)] + [d.name for w in self.walls for d in w.doors]
        repeated = sorted({n for n in names if names.count(n) > 1})
        if repeated:
            raise ValueError(f"two things are called '{repeated[0]}'")
        x0, y0, x1, y1 = self.extent()
        if max(x1 - x0, y1 - y0) > 20:
            raise ValueError("the plan is larger than 20 m")
        for label, (x, y) in [("The starting point", self.start), *((f"'{p.name}'", p.at) for p in self.places),
                              *((f"'{f.name}'", f.center) for f in self.furniture)]:
            if not (x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1):
                raise ValueError(f"{label} is outside the home")
        return self

    def extent(self) -> Tuple[float, float, float, float]:
        xs, ys = zip(*(p for w in self.walls for p in (w.start, w.end)))
        return min(xs), min(ys), max(xs), max(ys)


class ChairSize(_Strict):
    width: float = Field(default=0.65, ge=0.4, le=1.2)
    length: float = Field(default=0.95, ge=0.5, le=1.6)
    drive: Literal["rear", "middle"] = Field(default="rear", description="Where the big drive wheels are")
    climb_m: float = Field(default=0.013, ge=0, le=0.2, description="Highest threshold the chair may cross")

    @property
    def axle(self) -> float:
        """Drive axle relative to the middle of the chair. Rear-wheel drive uses the same share as the 3D chairs."""
        return -0.19 * self.length if self.drive == "rear" else 0.0


# --- Geometry of one plan ----------------------------------------------------------------------------------
_LATTICE = [(0, 1), (1, 2), (1, 1), (2, 1)]         # whole-cell steps, so a straight move never drifts
STEPS = [(dx, dy) for dx, dy in _LATTICE]
for _ in range(3):
    STEPS += [(dy, -dx) for dx, dy in STEPS[-4:]]   # clockwise: 0 is +y (up the plan), then towards +x
HEADINGS = [math.atan2(dx, dy) % (2 * math.pi) for dx, dy in STEPS]


def _angles() -> Tuple[np.ndarray, List[List[int]]]:
    """The 16 headings first, then the in-between angles checked when turning from each heading to the next."""
    angles, between = list(HEADINGS), []
    for h, a in enumerate(HEADINGS):
        gap = (HEADINGS[(h + 1) % 16] - a) % (2 * math.pi)
        n = math.ceil(gap / math.radians(3.0))
        between.append(list(range(len(angles), len(angles) + n - 1)))
        angles += [a + gap * k / n for k in range(1, n)]
    return np.array(angles), between


ANGLES, BETWEEN = _angles()


def wall_rects(wall: HomeWall) -> List[Rect]:
    solid = worlds.Wall.model_construct(name=wall.name, start=wall.start, end=wall.end, doors=wall.doors)
    half = worlds.WALL_THICKNESS / 2
    return [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, max(abs(a[0] - b[0]) / 2, half), max(abs(a[1] - b[1]) / 2, half))
            for a, b in solid.solid_parts()]


def door_centre(wall: HomeWall, door: HomeDoor) -> Tuple[float, float]:
    f = (door.at + door.width / 2) / wall.length
    return tuple(wall.start[k] + f * (wall.end[k] - wall.start[k]) for k in (0, 1))


def door_rect(wall: HomeWall, door: HomeDoor) -> Rect:
    """The strip of floor in a doorway, where a raised threshold lies."""
    x, y = door_centre(wall, door)
    half = worlds.WALL_THICKNESS / 2
    return (x, y, half, door.width / 2) if wall.start[0] == wall.end[0] else (x, y, door.width / 2, half)


def obstacles(home: Home, climb: float, narrowest: float) -> Set[Rect]:
    """Everything the chair cannot cross, including doorways that are too narrow or have too high a threshold."""
    rects = {r for w in home.walls for r in wall_rects(w)}
    rects |= {door_rect(w, d) for w in home.walls for d in w.doors if d.step_m > climb + 1e-9 or d.width < narrowest - 1e-9}
    return rects | {(*f.center, f.size[0] / 2, f.size[1] / 2) for f in home.furniture}


class Space:
    """Every position and heading of one chair in one home. Obstacles can be swapped, which keeps rechecking fast."""

    def __init__(self, home: Home, chair: ChairSize, extra: float, spare: float, backs_up: bool = True):
        x0, y0, x1, y1 = home.extent()
        self.corner = np.array([x0, y0]) - OUTSIDE_M
        self.nx, self.ny = (int(round((b - a + 2 * OUTSIDE_M) / CELL)) + 1 for a, b in ((x0, x1), (y0, y1)))
        self.half_width, self.half_length = chair.width / 2 + extra, chair.length / 2 + extra
        self.backs_up = backs_up
        self.axle, self.climb, self.narrowest = chair.axle, chair.climb_m, chair.width + spare
        self.count = np.zeros((len(ANGLES), self.ny * self.nx), dtype=np.uint8)
        self.rects: Set[Rect] = set()
        self._cells: Dict[Rect, List[np.ndarray]] = {}
        # Cells are positions of the drive axle, the point the chair turns about. Keep a rim so moves cannot wrap round.
        rim = np.ones((self.ny, self.nx), dtype=bool)
        rim[3:-3, 3:-3] = False
        self.rim = rim.ravel()
        self.set(home)

    def set(self, home: Home) -> None:
        wanted = obstacles(home, self.climb, self.narrowest)
        for change, rects in ((-1, self.rects - wanted), (1, wanted - self.rects)):
            for rect in rects:
                for a, cells in enumerate(self._blocked_by(rect)):
                    self.count[a][cells] += np.uint8(change % 256)
        self.rects = wanted

    def _blocked_by(self, rect: Rect) -> List[np.ndarray]:
        """For each angle, the cells where the chair would overlap this rectangle (separating-axis test)."""
        if rect in self._cells:
            return self._cells[rect]
        x, y, hx, hy = rect
        reach = math.hypot(self.half_width, self.half_length) + abs(self.axle) + CELL
        lo = np.maximum(np.floor((np.array([x - hx, y - hy]) - reach - self.corner) / CELL), 0).astype(int)
        hi = np.minimum(np.ceil((np.array([x + hx, y + hy]) + reach - self.corner) / CELL) + 1, (self.nx, self.ny)).astype(int)
        cols, rows = np.arange(lo[0], hi[0]), np.arange(lo[1], hi[1])
        gx, gy = self.corner[0] + cols * CELL - x, (self.corner[1] + rows * CELL - y)[:, None]
        index = rows[:, None] * self.nx + cols
        out = []
        for a, angle in enumerate(ANGLES):
            s, c = math.sin(angle), math.cos(angle)
            grow = 0.0 if a < 16 else 0.01           # covers the arc a corner sweeps between two checked angles
            w, l = self.half_width + grow, self.half_length + grow
            dx, dy = gx - self.axle * s, gy - self.axle * c      # middle of the chair relative to the rectangle
            hit = ((np.abs(dx) < hx + w * abs(c) + l * abs(s) - 1e-9) & (np.abs(dy) < hy + w * abs(s) + l * abs(c) - 1e-9)
                   & (np.abs(dx * c - dy * s) < w + hx * abs(c) + hy * abs(s) - 1e-9)
                   & (np.abs(dx * s + dy * c) < l + hx * abs(s) + hy * abs(c) - 1e-9))
            out.append(index[hit])
        self._cells[rect] = out
        return out

    def _middle(self, heading: int) -> Tuple[np.ndarray, np.ndarray]:
        """Middle of the chair for every cell at this heading."""
        s, c = math.sin(HEADINGS[heading]), math.cos(HEADINGS[heading])
        x = self.corner[0] + np.tile(np.arange(self.nx), self.ny) * CELL - self.axle * s
        y = self.corner[1] + np.repeat(np.arange(self.ny), self.nx) * CELL - self.axle * c
        return x, y

    def near(self, point: Tuple[float, float], reach: float) -> np.ndarray:
        """States (heading * cells + cell) whose chair is centred within `reach` of a point."""
        found = []
        for h in range(16):
            x, y = self._middle(h)
            found.append(np.flatnonzero((x - point[0]) ** 2 + (y - point[1]) ** 2 <= reach ** 2) + h * self.nx * self.ny)
        return np.concatenate(found)

    def explore(self, start: np.ndarray) -> "Reach":
        """Everything the chair can get to from the start states, by driving straight and turning on the spot.

        A space that does not back up only drives forwards, so its routes have no shuffling back and forth.
        """
        n = self.nx * self.ny
        free = (self.count[:16] == 0) & ~self.rim
        turn = np.array([(self.count[b] == 0).all(axis=0) for b in BETWEEN]) & free & np.roll(free, -1, axis=0)
        flat, turns = free.ravel(), turn.ravel()
        parent = np.full(16 * n, -1, dtype=np.int32)
        stamp = np.empty(16 * n, dtype=np.int32)
        ahead = np.array([dy * self.nx + dx for dx, dy in STEPS])
        frontier = start[flat[start]]
        parent[frontier] = frontier
        while len(frontier):
            h, cell = frontier // n, frontier % n
            left = (h - 1) % 16
            can_right, can_left = turns[frontier], turns[left * n + cell]
            back = slice(None) if self.backs_up else slice(0)
            to = np.concatenate([frontier + ahead[h], (frontier - ahead[h])[back],
                                 (((h + 1) % 16) * n + cell)[can_right], (left * n + cell)[can_left]])
            source = np.concatenate([frontier, frontier[back], frontier[can_right], frontier[can_left]])
            new = flat[to] & (parent[to] < 0)
            to, source = to[new], source[new]
            stamp[to] = np.arange(len(to))
            first = stamp[to] == np.arange(len(to))
            frontier = to[first]
            parent[frontier] = source[first]
        return Reach(self, parent, turn.all(axis=0))


class Reach:
    def __init__(self, space: Space, parent: np.ndarray, spin: np.ndarray):
        self.space, self.parent, self.spin = space, parent, spin

    def gets_to(self, states: np.ndarray) -> Optional[int]:
        """The reached state closest to the middle of the given ones, or None."""
        reached = states[self.parent[states] >= 0]
        return int(reached[0]) if len(reached) else None

    def can_turn_round(self, point: Tuple[float, float]) -> bool:
        n = self.space.nx * self.space.ny
        states = self.space.near(point, TURN_NEAR_M)
        return bool((self.spin[states % n] & (self.parent[states] >= 0)).any())

    def route(self, state: int) -> List[List[float]]:
        """Poses of the middle of the chair from the start: x, y, heading in radians (clockwise from up)."""
        space, n = self.space, self.space.nx * self.space.ny
        states = [state]
        while self.parent[states[-1]] != states[-1]:
            states.append(int(self.parent[states[-1]]))
        poses = []
        for s in states[::-1]:
            h, cell = s // n, s % n
            a = HEADINGS[h]
            x, y = space.corner + np.array([cell % space.nx, cell // space.nx]) * CELL
            poses.append([round(float(x - space.axle * math.sin(a)), 3), round(float(y - space.axle * math.cos(a)), 3), round(a, 4)])
        return poses


# --- Changes -----------------------------------------------------------------------------------------------
def widen_target(chair: ChairSize) -> float:
    """Clear width that is easy for this chair, rounded up to 5 cm."""
    return round(math.ceil((chair.width + EASY_SPARE_M) / 0.05 - 1e-6) * 0.05, 2)


def _overlap(a: Rect, b: Rect) -> bool:
    return abs(a[0] - b[0]) < a[2] + b[2] - 1e-6 and abs(a[1] - b[1]) < a[3] + b[3] - 1e-6


def possible_changes(home: Home, chair: ChairSize) -> List[Dict[str, Any]]:
    """Every single change worth trying, most disruptive first."""
    widen, ramps, target = [], [], widen_target(chair)
    for wall in home.walls:
        for door in wall.doors:
            if door.width < target - 1e-6:
                others = [(d.at, d.at + d.width) for d in wall.doors if d is not door]
                low = max([e for _, e in others if e <= door.at + 1e-6], default=0.0)
                high = min([s for s, _ in others if s >= door.at + door.width - 1e-6], default=wall.length)
                if high - low >= target - 1e-6:
                    at = min(max(door.at + door.width / 2 - target / 2, low), high - target)
                    widen.append({"kind": "widen", "item": door.name, "from_m": door.width, "to_m": target, "at": round(at, 3)})
            if door.step_m > chair.climb_m + 1e-9:
                ramps.append({"kind": "ramp", "item": door.name, "from_m": door.step_m, "to_m": 0.0})
    return widen + ramps + [{"kind": "remove", "item": f.name} for f in home.furniture if f.movable]


def apply_changes(home: Home, changes: List[Dict[str, Any]]) -> Home:
    data = home.model_dump()
    doors = {d["name"]: d for w in data["walls"] for d in w["doors"]}
    pieces = {f["name"]: f for f in data["furniture"]}
    for c in changes:
        if c["kind"] == "widen":
            doors[c["item"]].update(width=c["to_m"], at=c["at"])
        elif c["kind"] == "ramp":
            doors[c["item"]]["step_m"] = 0.0
        elif c["kind"] == "move":
            pieces[c["item"]]["center"] = c["to"]
        elif c["kind"] == "remove":
            data["furniture"] = [f for f in data["furniture"] if f["name"] != c["item"]]
    return Home.model_validate(data)


class Checker:
    """Checks one home for one chair, at two levels.

    tight: the outline fits, perhaps by backing up. easy: forwards all the way, with 5 cm to spare on every side.
    """

    def __init__(self, home: Home, chair: ChairSize):
        self.home, self.chair = home, chair
        self.spaces = {"tight": Space(home, chair, FIT_SIDE_M, MIN_SPARE_M),
                       "easy": Space(home, chair, EASY_SIDE_M, EASY_SPARE_M, backs_up=False)}
        self.targets = {level: {p.name: self._nearest_first(s, p.at) for p in home.places} for level, s in self.spaces.items()}
        self.starts = {level: s.near(home.start, 0.15) for level, s in self.spaces.items()}

    @staticmethod
    def _nearest_first(space: Space, point: Tuple[float, float]) -> np.ndarray:
        states = space.near(point, REACH_M)
        n = space.nx * space.ny
        gaps = np.empty(len(states))
        for h in range(16):
            x, y = space._middle(h)
            mine = states // n == h
            gaps[mine] = np.hypot(x[states[mine] % n] - point[0], y[states[mine] % n] - point[1])
        return states[np.argsort(gaps, kind="stable")]

    def explore(self, level: str, home: Home) -> Reach:
        self.spaces[level].set(home)
        return self.spaces[level].explore(self.starts[level])

    def reached(self, level: str, home: Home) -> Set[str]:
        reach = self.explore(level, home)
        return {name for name, states in self.targets[level].items() if reach.gets_to(states) is not None}

    def smallest_changes(self, level: str, home: Home, wanted: Optional[Set[str]] = None) -> Tuple[List[Dict[str, Any]], Set[str]]:
        """A set of changes that opens up every place that can be opened up, where none can be left out.

        Starts from every change at once and drops them one by one, building work first, as long as nothing is lost.
        Returns the changes and the places that stay out of reach whatever is changed.
        """
        changes = possible_changes(home, self.chair)
        best = self.reached(level, apply_changes(home, changes))
        for change in list(changes):
            fewer = [c for c in changes if c is not change]
            if self.reached(level, apply_changes(home, fewer)) >= best:
                changes = fewer
        for i, change in enumerate(changes):         # moving something a little beats taking it away
            if change["kind"] == "remove":
                changes[i] = self._small_move(level, home, changes, i, best) or change
        return changes, {p.name for p in home.places} - best

    def _small_move(self, level, home: Home, changes, i: int, best: Set[str]) -> Optional[Dict[str, Any]]:
        piece = next(f for f in home.furniture if f.name == changes[i]["item"])
        rest = apply_changes(home, changes)          # already without this piece
        x0, y0, x1, y1 = home.extent()
        solid = [r for w in rest.walls for r in wall_rects(w)] + [door_rect(w, d) for w in rest.walls for d in w.doors]
        solid += [(*f.center, f.size[0] / 2, f.size[1] / 2) for f in rest.furniture]
        for shift in SHIFTS_M:
            for dx, dy in ((-1, 0), (1, 0), (0, 1), (0, -1)):
                x, y = (round(piece.center[k] + shift * d, 3) for k, d in enumerate((dx, dy)))
                rect = (x, y, piece.size[0] / 2, piece.size[1] / 2)
                swept = (*(piece.center[k] + shift * d / 2 for k, d in enumerate((dx, dy))),
                         piece.size[0] / 2 + abs(dx) * shift / 2, piece.size[1] / 2 + abs(dy) * shift / 2)
                if not (x0 <= x <= x1 and y0 <= y <= y1) or any(_overlap(rect, s) for s in solid):
                    continue
                if any(_overlap(swept, r) for w in home.walls for r in wall_rects(w)):
                    continue                         # it would have to go through a wall
                move = {"kind": "move", "item": piece.name, "to": [x, y]}
                if self.reached(level, apply_changes(home, [*changes[:i], move, *changes[i + 1:]])) >= best:
                    return move
        return None


def check(home: Home, chair: ChairSize, region: str = "US", suggest: bool = True) -> Dict[str, Any]:
    """The report for one home and one chair. Looking for changes takes longest, so it can be left out."""
    checker = Checker(home, chair)
    reach = {level: checker.explore(level, home) for level in ("tight", "easy")}
    start_free = bool((reach["tight"].parent >= 0).any())
    places = []
    for p in home.places:
        state = {level: reach[level].gets_to(checker.targets[level][p.name]) for level in reach}
        level = "easy" if state["easy"] is not None else "tight" if state["tight"] is not None else None
        places.append({"name": p.name, "result": level or "blocked",
                       "can_turn_round": level is not None and reach["tight"].can_turn_round(p.at),
                       "route": reach[level].route(state[level]) if level else []})

    guide = tavily_search.REGION_CATALOG[region]
    doors = []
    for w in home.walls:
        for d in w.doors:
            spare = d.width - chair.width
            doors.append({"name": d.name, "width_m": d.width, "step_m": d.step_m,
                          "result": "step" if d.step_m > chair.climb_m + 1e-9 else "narrow" if spare < MIN_SPARE_M - 1e-9
                          else "tight" if spare < EASY_SPARE_M - 1e-9 else "easy",
                          "meets_guidance": d.width >= guide["min_doorway_width_m"] - 1e-9})

    report = {"start_free": start_free, "places": places, "doors": doors, "changes": None,
              "guidance": {"region": region, "standard": guide["standard_code"], "door_width_m": guide["min_doorway_width_m"],
                           "description": guide["description"]}}
    if suggest and start_free:
        report["changes"] = _suggest(checker, home, places)
    return report


def _suggest(checker: Checker, home: Home, places: List[Dict[str, Any]]) -> Dict[str, Any]:
    needed: List[Dict[str, Any]] = []
    comfort: List[Dict[str, Any]] = []
    never: Set[str] = set()
    if any(p["result"] == "blocked" for p in places):
        needed, never = checker.smallest_changes("tight", home)
    improved = apply_changes(home, needed)
    if len(checker.reached("easy", improved)) < len(home.places) - len(never):
        comfort, _ = checker.smallest_changes("easy", improved)
        first_needed = needed
        both = {c["item"] for c in needed} & {c["item"] for c in comfort if c["kind"] in ("move", "remove")}
        if both:                                     # never ask to move the same thing twice
            needed = [c for c in needed if c["item"] not in both] + [c for c in comfort if c["item"] in both]
            comfort = [c for c in comfort if c["item"] not in both]
        # The needed changes must work on their own, and extra room must never cost access to a place
        reachable = checker.reached("tight", improved)
        if not all(checker.reached("tight", apply_changes(home, c)) >= reachable for c in (needed, needed + comfort)):
            needed, comfort = first_needed, []
    centres = {f.name: f.center for f in home.furniture}
    for c in needed + comfort:                       # distances are measured from where things stand today
        if c["kind"] == "move":
            c["right_m"], c["up_m"] = (round(c["to"][k] - centres[c["item"]][k], 3) for k in (0, 1))
    # The final word: check the plan with the suggestions applied
    after = {}
    for label, changes in (("needed", needed), ("all", needed + comfort)):
        fixed = apply_changes(home, changes)
        tight, easy = checker.reached("tight", fixed), checker.reached("easy", fixed)
        after[label] = {p.name: "easy" if p.name in easy else "tight" if p.name in tight else "blocked" for p in home.places}
    return {"needed": needed, "comfort": comfort, "never": sorted(never), "after": after,
            "home_after_needed": apply_changes(home, needed).model_dump(),
            "home_after_all": apply_changes(home, needed + comfort).model_dump()}


# --- Driving a home plan in the simulator ------------------------------------------------------------------
def start_heading(home: Home, chair: ChairSize, place: Optional[str]) -> float:
    """A heading that fits at the start, in degrees: the one a route to the place begins with, forwards if possible."""
    checker = Checker(home, chair)
    for level, backs_up in (("easy", False), ("tight", False), ("tight", True)):
        checker.spaces[level].backs_up = backs_up
        reach = checker.explore(level, home)
        state = reach.gets_to(checker.targets[level].get(place, np.zeros(0, dtype=int)))
        if state is not None:
            return math.degrees(reach.route(state)[0][2])
    state = reach.gets_to(checker.starts["tight"])
    return math.degrees(reach.route(state)[0][2]) if state is not None else 0.0


def to_world(home: Home, place: Optional[str] = None, heading_deg: float = 0.0) -> worlds.World:
    """The same plan as a 3D world, with the chosen place as the destination."""
    target = next((p for p in home.places if p.name == place), home.places[0])
    x0, y0, x1, y1 = home.extent()
    steps = [(d, door_rect(w, d)) for w in home.walls for d in w.doors if d.step_m > 0]
    return worlds.World(
        id="my_home", label=home.name, description="Your own home plan.",
        bounds=(x0 - OUTSIDE_M, y0 - OUTSIDE_M, x1 + OUTSIDE_M, y1 + OUTSIDE_M),
        start=worlds.Start(x=home.start[0], y=home.start[1], heading_deg=heading_deg), route=[target.at],
        walls=[worlds.Wall(name=w.name, start=w.start, end=w.end,
                           doors=[worlds.Door.model_construct(name=d.name, at=d.at, width=d.width) for d in w.doors])
               for w in home.walls],
        boxes=[*(worlds.Box(name=f.name, center=f.center, size=(*f.size, f.height)) for f in home.furniture),
               *(worlds.Box(name=f"step at {d.name}", center=r[:2], size=(2 * r[2], 2 * r[3], d.step_m), drivable=True)
                 for d, r in steps)])


def closest_chair(chair: ChairSize) -> str:
    """The smallest 3D chair at least as large as this one, or the widest."""
    for name in ("compact", "standard", "wide"):
        spec = physics3d.CHAIRS[name]
        if spec.width >= chair.width - 1e-6 and spec.length >= chair.length - 1e-6:
            return name
    return "wide"
