"""
3D worlds loaded from data/worlds/*.json: walls with doors, furniture, ramps, thresholds and walking people.

Frame: x right, y forward, z up, metres; headings are clockwise-positive from +y (see core.py).
Worlds are invented layouts for simulation, not surveys of real buildings.
"""
from __future__ import annotations

import base64
import json
import math
import time
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

try:
    from . import assist, core, drivers, faults, intent, navigation, physics3d, sensors
except ImportError:
    from backend import assist, core, drivers, faults, intent, navigation, physics3d, sensors

WORLDS_DIR = Path(__file__).resolve().parent.parent / "data" / "worlds"
WALL_THICKNESS = 0.10
WALL_HEIGHT = 2.4
PERSON_RADIUS = 0.22
PERSON_HEIGHT = 1.7
Point = Tuple[float, float]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")      # a misspelt key in a world file is an error


class Door(_Strict):
    name: str
    at: float = Field(ge=0, description="Distance from the wall's start to the near edge of the opening")
    width: float = Field(ge=0.6, le=3.0)


class Wall(_Strict):
    name: str
    start: Point
    end: Point
    doors: List[Door] = []

    @property
    def length(self) -> float:
        return math.dist(self.start, self.end)

    @model_validator(mode="after")
    def _doors_fit(self):
        edge = 0.0
        for d in sorted(self.doors, key=lambda d: d.at):
            if d.at < edge or d.at + d.width > self.length + 1e-6:
                raise ValueError(f"door '{d.name}' overlaps another door or leaves its wall")
            edge = d.at + d.width
        return self

    def door_centers(self) -> List[Tuple[Door, Point]]:
        ux, uy = ((e - s) / self.length for s, e in zip(self.start, self.end))
        return [(d, (self.start[0] + ux * (d.at + d.width / 2), self.start[1] + uy * (d.at + d.width / 2)))
                for d in self.doors]

    def solid_parts(self) -> List[Tuple[Point, Point]]:
        """Wall pieces left after cutting out the doors."""
        ux, uy = ((e - s) / self.length for s, e in zip(self.start, self.end))
        point = lambda d: (self.start[0] + ux * d, self.start[1] + uy * d)
        parts, edge = [], 0.0
        for d in sorted(self.doors, key=lambda d: d.at):
            parts.append((edge, d.at))
            edge = d.at + d.width
        parts.append((edge, self.length))
        return [(point(a), point(b)) for a, b in parts if b - a > 0.01]


class Box(_Strict):
    """Axis-aligned box. Drivable boxes (platforms, thresholds) are floor; the rest are obstacles."""
    name: str
    center: Point
    size: Tuple[float, float, float]
    base: float = 0.0
    drivable: bool = False
    glass: bool = Field(default=False, description="Solid, but invisible to the LiDAR and depth camera")


class Ramp(_Strict):
    name: str
    start: Point
    end: Point
    width: float = Field(gt=0.7)
    rise: float = Field(gt=0, le=1.0)

    @property
    def slope_deg(self) -> float:
        return math.degrees(math.atan2(self.rise, math.dist(self.start, self.end)))


class Person(_Strict):
    """Walks back and forth along a path. Only a person who `gives_way` stops for a chair in front of them."""
    name: str
    path: List[Point] = Field(min_length=2)
    speed_mps: float = Field(gt=0, le=2.0)
    gives_way: bool = False


class Start(_Strict):
    x: float
    y: float
    heading_deg: float = 0.0


class World(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_]+$")
    label: str
    description: str
    bounds: Tuple[float, float, float, float]      # x min, y min, x max, y max
    start: Start
    route: List[Point] = Field(min_length=1, description="Points for the middle of the drive axle")
    speed_mps: float = Field(default=0.6, gt=0, le=1.2)
    walls: List[Wall] = []
    boxes: List[Box] = []
    ramps: List[Ramp] = []
    people: List[Person] = []

    @model_validator(mode="after")
    def _consistent(self):
        x0, y0, x1, y1 = self.bounds
        for x, y in [(self.start.x, self.start.y), *self.route]:
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                raise ValueError(f"route point ({x}, {y}) is outside the world")
        names = [i.name for i in [*self.walls, *self.boxes, *self.ramps, *self.people]] + [d.name for w in self.walls for d in w.doors]
        if len(names) != len(set(names)):
            raise ValueError("names must be unique")
        return self


def load_worlds(folder: Path = WORLDS_DIR) -> Dict[str, World]:
    """Every world file, keyed by id. Raises if a file is invalid."""
    worlds: Dict[str, World] = {}
    for path in sorted(folder.glob("*.json")):
        world = World.model_validate(json.loads(path.read_text(encoding="utf-8")))
        if world.id != path.stem:
            raise ValueError(f"{path.name}: id '{world.id}' must match the file name")
        worlds[world.id] = world
    return worlds


def geometry_xml(world: World, friction: float) -> str:
    """MuJoCo geometry. 'solid:' geoms are obstacles; 'floor:' geoms are surfaces to drive on."""
    solid = f'contype="{physics3d.SOLID_BITS}" conaffinity="{physics3d.SOLID_BITS}"'
    drive = f'friction="{friction} 0.005 0.0001" priority="1"'
    out: List[str] = []
    for wall in world.walls:
        for j, (a, b) in enumerate(wall.solid_parts()):
            angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
            out.append(f'<geom name="solid:{escape(wall.name)}#{j}" type="box" pos="{(a[0]+b[0])/2} {(a[1]+b[1])/2} {WALL_HEIGHT/2}" '
                       f'size="{math.dist(a, b)/2} {WALL_THICKNESS/2} {WALL_HEIGHT/2}" euler="0 0 {angle}" {solid}/>')
    for b in world.boxes:
        kind, extra = ("floor", drive) if b.drivable else ("solid", solid)
        if b.glass:
            extra += ' group="2"'
        out.append(f'<geom name="{kind}:{escape(b.name)}" type="box" pos="{b.center[0]} {b.center[1]} {b.base + b.size[2]/2}" '
                   f'size="{b.size[0]/2} {b.size[1]/2} {b.size[2]/2}" {extra}/>')
    for r in world.ramps:
        run = math.dist(r.start, r.end)
        yaw = math.degrees(math.atan2(r.end[1] - r.start[1], r.end[0] - r.start[0]))
        half, tilt = 0.05, math.radians(r.slope_deg)
        # Slab whose top face runs from floor level at `start` to `rise` at `end`
        shift, z = half * math.sin(tilt), r.rise / 2 - half * math.cos(tilt)
        cx = (r.start[0] + r.end[0]) / 2 + shift * math.cos(math.radians(yaw))
        cy = (r.start[1] + r.end[1]) / 2 + shift * math.sin(math.radians(yaw))
        out.append(f'<body pos="{cx} {cy} {z}" euler="0 0 {yaw}"><geom name="floor:{escape(r.name)}" type="box" '
                   f'size="{math.hypot(run, r.rise)/2} {r.width/2} {half}" euler="0 {-r.slope_deg} 0" {drive}/></body>')
    for p in world.people:
        out.append(f'<body name="person:{escape(p.name)}" mocap="true" pos="{p.path[0][0]} {p.path[0][1]} {PERSON_HEIGHT/2}">'
                   f'<geom name="solid:{escape(p.name)}" type="cylinder" size="{PERSON_RADIUS} {PERSON_HEIGHT/2}" {solid}/></body>')
    return "\n    ".join(out)


def along(path: List[Point], distance: float) -> Point:
    """Point at a distance along a polyline, clamped to its ends."""
    for a, b in zip(path, path[1:]):
        length = math.dist(a, b)
        if distance <= length:
            f = max(0.0, distance) / length if length else 0.0
            return (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]))
        distance -= length
    return tuple(path[-1])


def path_length(path: List[Point]) -> float:
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


class Walker:
    """Seeded position of one person over time. Pace and starting point vary with the seed."""

    def __init__(self, person: Person, rng: np.random.Generator):
        self.path, self.length = person.path, path_length(person.path)
        self.speed = person.speed_mps * float(rng.uniform(0.8, 1.2))
        self.offset = float(rng.uniform(0.0, 2 * self.length))

    def position(self, t: float) -> Point:
        d = (self.offset + self.speed * t) % (2 * self.length)
        return along(self.path, d if d <= self.length else 2 * self.length - d)


def solid_rects(world: World) -> List[Tuple[float, float, float, float]]:
    """Walls and furniture that block the chair, as centre and half sizes seen from above."""
    rects = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, max(abs(a[0] - b[0]), WALL_THICKNESS) / 2, max(abs(a[1] - b[1]), WALL_THICKNESS) / 2)
             for w in world.walls for a, b in w.solid_parts()]
    return rects + [(*b.center, b.size[0] / 2, b.size[1] / 2) for b in world.boxes if not b.drivable]


GIVE_WAY_M = 0.35


def chair_gap(point: Point, state: Dict[str, float], spec: physics3d.ChairSpec) -> float:
    """Distance from a floor point to the chair's outline."""
    c, s = math.cos(state["heading_rad"]), math.sin(state["heading_rad"])
    dx, dy = point[0] - state["x"], point[1] - state["y"]
    return math.hypot(max(abs(dx * c - dy * s) - spec.width / 2, 0.0), max(abs(dx * s + dy * c) - spec.length / 2, 0.0))


class RouteDriver:
    """Follows the world's route by dead geometry. It ignores the sensors and does not avoid anything.

    It exists to exercise the worlds; assisted control that uses the sensors is in assist.py.
    """
    LOOKAHEAD_M = 0.25

    def __init__(self, path: List[Point], speed: float):
        self.path, self.speed, self.length = path, speed, path_length(path)
        self.progress = 0.0

    def command(self, x: float, y: float, heading: float) -> Tuple[float, float, bool]:
        ahead = np.arange(self.progress, min(self.length, self.progress + 0.6) + 1e-9, 0.02)
        if len(ahead):
            self.progress = float(min(ahead, key=lambda d: math.dist(along(self.path, d), (x, y))))
        remaining = self.length - self.progress
        if remaining < 0.03:
            return 0.0, 0.0, True
        tx, ty = along(self.path, self.progress + self.LOOKAHEAD_M)
        if remaining < self.LOOKAHEAD_M:           # aim past the end so the final heading stays steady
            (ax, ay), (bx, by) = self.path[-2], self.path[-1]
            n, extra = math.dist((ax, ay), (bx, by)), self.LOOKAHEAD_M - remaining
            tx, ty = bx + (bx - ax) / n * extra, by + (by - ay) / n * extra
        error = core.wrap_angle(math.atan2(tx - x, ty - y) - heading)
        brake_limit = math.sqrt(2 * 0.5 * remaining)
        v = 0.0 if abs(error) > math.radians(50) else min(self.speed * math.cos(error) ** 2, brake_limit)
        return v, core.clamp(3.0 * error, -1.0, 1.0), False


SENSE_EVERY_STEPS = 20       # 2.5 readings a second
FAULT_STARTS_S = faults.DEFAULT_START_S
ARRIVED_M = 0.40             # the chair must stop this close to the true destination
DOOR_MATCH_M = 0.40


class SensorLog:
    """Reads both sensors during a run and compares measured door widths with the true ones."""

    def __init__(self, world: World, sim: physics3d.Chair3D, seed: int, fault: faults.Fault):
        self.sensors = {"lidar": sensors.VirtualSensor(sim, sensors.LidarSpec(), seed),
                        "camera": sensors.VirtualSensor(sim, sensors.CameraSpec(), seed),
                        "left": sensors.VirtualSensor(sim, sensors.SideSpec(side=-1), seed),
                        "right": sensors.VirtualSensor(sim, sensors.SideSpec(side=1), seed)}
        self.fault = fault
        self.doors = [pair for wall in world.walls for pair in wall.door_centers()]
        self.widths: Dict[str, Dict[str, List[float]]] = {d.name: {"lidar": [], "camera": []} for d, _ in self.doors}
        self.readings: List[Dict[str, Any]] = []

    def read(self, t: float, names=("lidar", "camera")) -> Dict[str, sensors.Scan]:
        fault = self.fault.in_sensors(t)
        return {name: self.sensors[name].read(fault) for name in names}

    def record(self, state: Dict[str, float], scans: Dict[str, sensors.Scan]) -> None:
        for name, scan in scans.items():
            if scan.problems or name in assist.SIDES:
                continue                             # never measure with a sensor that reports a fault
            for opening in sensors.detect_openings(scan):
                spot = sensors.to_world(opening["center"], state)
                for door, centre in self.doors:
                    if math.dist(spot, centre) < DOOR_MATCH_M:
                        self.widths[door.name][name].append(opening["width"])
        outline = [sensors.to_world(p, state) for p in sensors.obstacle_outline(scans["lidar"])[::2]]
        self.readings.append({
            "t": state["t"],
            "lidar": [[round(x, 2), round(y, 2)] for x, y in outline],
            "sides": [[round(v, 2) for v in sensors.to_world(p, state)] for n in assist.SIDES if n in scans
                      for p in sensors.obstacle_outline(scans[n])[::2]],
            "depth": _depth_picture(scans["camera"].ranges),
            "problems": {name: scan.problems for name, scan in scans.items()},
        })

    def door_report(self) -> List[Dict[str, Any]]:
        median = lambda values: round(float(np.median(values)), 3) if values else None
        return [{"name": d.name, "true_width": d.width, "lidar_width": median(self.widths[d.name]["lidar"]),
                 "camera_width": median(self.widths[d.name]["camera"])} for d, _ in self.doors]


DEPTH_PICTURE = {"columns": 80, "rows": 30, "max_range": sensors.CameraSpec().max_range}


def _depth_picture(ranges: np.ndarray) -> str:
    """Half-size picture, bottom row first, one byte per pixel: 0 no reading, 1-254 distance, 255 nothing in range."""
    small = ranges[::2, ::2]
    pixels = np.full(small.shape, 255, dtype=np.uint8)
    pixels[np.isnan(small)] = 0
    hit = np.isfinite(small)
    pixels[hit] = np.clip(small[hit] / DEPTH_PICTURE["max_range"] * 254, 1, 254).astype(np.uint8)
    return base64.b64encode(pixels.tobytes()).decode()


MODES = ("route", "driver", "hand_tuned", "assisted")
CONTROL_SCAN_STEPS = 5       # LiDAR at 10 Hz when it is used for control; the camera at half that rate
SENSOR_LATENCY_STEPS = 5     # 0.1 s from taking a reading to being able to use it
SIDE_SCAN_OFFSET = 3         # the side scanners also run at 10 Hz, between the LiDAR readings to spread the work
OVERRIDE_WINDOW_S = (4.0, 8.0)
GIVE_UP_AFTER_S = 12.0       # a chair standing still this long ends the run


# Driving without a chosen destination: never guess, take the joystick direction, or ask the trained model
GUESSERS = {"never": lambda: None, "rule": intent.JoystickRule, "learned": intent.Model.load}


class Pilot:
    """One simulated driver, with or without a controller helping, and the odometry it relies on."""

    def __init__(self, mode: str, world: World, sim: physics3d.Chair3D, state: Dict[str, float], log: "SensorLog",
                 seed: int, drift_deg: float, override: bool, side_sensors: bool = True, guess: Optional[str] = None,
                 habit: Optional[str] = None):
        rng = np.random.default_rng([seed, 5])
        pose = (state["axle_x"], state["axle_y"], state["heading_rad"])
        self.goal = tuple(world.route[-1])
        self.driver = assist.DriverModel([pose[:2], *world.route], world.speed_mps, drift_deg, 2.0, rng)
        if habit:
            self.driver = drivers.VariedDriver(habit, [pose[:2], *world.route], world.speed_mps, rng)
        self.odometry = navigation.Odometry(*pose, np.random.default_rng([seed, 6]))
        self.log, self.override, self.sim, self.spec, self.fault = log, override, sim, sim.spec, log.fault
        self.fault_rng = np.random.default_rng([seed, 7])
        self.last_user = (0.0, 0.0)
        self.solid = solid_rects(world)
        self.keep_readings = True    # for playback; mass testing leaves it out
        self.controller = {"driver": None, "hand_tuned": assist.HandTuned(sim.spec, world.speed_mps),
                           "assisted": assist.Copilot(sim.spec, pose, self.goal, world.speed_mps, side_sensors,
                                                      GUESSERS[guess]() if guess else None, guess is not None)}[mode]
        self.sides = mode == "assisted" and side_sensors
        self.pending: Dict[str, List[Tuple[int, Dict[str, sensors.Scan], Tuple[float, float, float], float]]] = {
            "lidar": [], "camera": [], "sides": []}
        self.step, self.latest = 0, {}
        self.cycle_ms: List[float] = []
        self.plans_counted = 0       # route planning is timed separately
        self.still_since = 0.0

    def _clear_behind(self, state: Dict[str, float], people: List[List[float]]) -> bool:
        """What the driver sees when looking over their shoulder before backing up."""
        c, s = math.cos(state["heading_rad"]), math.sin(state["heading_rad"])
        for back in (0.05, 0.15, 0.25):
            for side in np.linspace(-0.5, 0.5, 6) * self.spec.width:
                b = self.spec.length / 2 + back
                x, y = state["x"] + side * c - b * s, state["y"] - side * s - b * c
                if any(abs(x - rx) < hx and abs(y - ry) < hy for rx, ry, hx, hy in self.solid):
                    return False
        return not any((x - state["x"]) * s + (y - state["y"]) * c < 0
                       and chair_gap((x, y), state, self.spec) < PERSON_RADIUS + 0.8 for x, y in people)

    def command(self, state: Dict[str, float], people: List[List[float]], user: Optional[Tuple[float, float]] = None,
                holding: bool = False) -> Tuple[float, float, Dict[str, Any]]:
        """One control step. `user` is a real person's joystick; without it the simulated driver is asked."""
        fault = self.fault.now(state["t"])
        self.sim.motor_strength[1] = 0.0 if fault == "motor_dead" else 1.0
        if self.step and fault != "odometry_stuck":
            v, omega = state["v"], state["omega"]
            if fault == "odometry_drift":
                v, omega = v * 1.15, omega + math.radians(2.0)
            self.odometry.update(v, omega, physics3d.CONTROL_DT)
        if self.step % CONTROL_SCAN_STEPS == 0 and (self.controller or self.step % SENSE_EVERY_STEPS == 0):
            names = ("lidar", "camera") if self.step % (2 * CONTROL_SCAN_STEPS) == 0 else ("lidar",)
            scans = self.log.read(state["t"], names)
            if fault == "lidar_flicker" and self.fault_rng.random() < 0.5:
                scans["lidar"] = self.log.sensors["lidar"].read("lidar_dead")
            self.latest.update(scans)
            sent = {k: v for k, v in scans.items() if not (fault == "lidar_silent" and k == "lidar")}
            late = round(faults.LATE_BY_S / physics3d.CONTROL_DT) if fault == "lidar_late" else 0
            due, taken = self.step + SENSOR_LATENCY_STEPS, (self.odometry.pose, state["t"])
            self.pending["lidar"].append((due + late, {k: v for k, v in sent.items() if k == "lidar"}, *taken))
            if "camera" in sent:                     # handled a step later, to spread the work
                self.pending["camera"].append((due + 1, {"camera": sent["camera"]}, *taken))
            if self.keep_readings and self.step % SENSE_EVERY_STEPS == 0:
                self.log.record(state, self.latest)
                self._note_plan()
        if self.sides and self.step % CONTROL_SCAN_STEPS == SIDE_SCAN_OFFSET:
            scans = self.log.read(state["t"], assist.SIDES)
            self.latest.update(scans)
            self.pending["sides"].append((self.step + SENSOR_LATENCY_STEPS, scans, self.odometry.pose, state["t"]))
        if user is None:
            user = self.driver.command((state["axle_x"], state["axle_y"], state["heading_rad"]), state["t"],
                                       self._clear_behind(state, people))
            holding = self.override and OVERRIDE_WINDOW_S[0] <= state["t"] < OVERRIDE_WINDOW_S[1]
        if fault == "joystick_stuck":
            user = self.last_user
        self.last_user = user
        out = assist.Output(*user, 0.0, "driver only")
        if self.controller:
            began = time.perf_counter()
            for queue in self.pending.values():
                while queue and queue[0][0] <= self.step:
                    _, scans, pose, taken = queue.pop(0)
                    self.controller.sense(scans, pose, taken)
            out = self.controller.command(self.odometry.pose, user, state["t"], holding)
            self.driver.hear(out.status, state["t"])
            took, plans = (time.perf_counter() - began) * 1000, getattr(self.controller, "plan_ms", [])
            self.cycle_ms.append(took - sum(plans[self.plans_counted:]))
            self.plans_counted = len(plans)
        self.step += 1
        if abs(state["v"]) > 0.02 or abs(state["omega"]) > 0.05:
            self.still_since = state["t"]
        return out.v, out.omega, {"alpha": round(out.alpha, 3), "status": out.status,
                                  "user_v": round(user[0], 3), "user_omega": round(user[1], 3)}

    def _note_plan(self) -> None:
        """Add the copilot's current route and tracked people to the latest reading, for display."""
        c = self.controller
        route = getattr(c, "route", None)
        self.log.readings[-1]["plan"] = [] if route is None else [[round(float(x), 2), round(float(y), 2)] for x, y in route[::3]]
        people = [p for p in c.everyone(self.log.readings[-1]["t"]) if p.moving] if isinstance(c, assist.Copilot) else []
        self.log.readings[-1]["people"] = [[round(p.x, 2), round(p.y, 2), round(p.vx, 2), round(p.vy, 2)] for p in people]

    def near_goal(self, state: Dict[str, float]) -> float:
        return math.dist((state["axle_x"], state["axle_y"]), self.goal)


class Scene:
    """The world, the chair and the people walking in it. Used by recorded runs and by live driving."""

    def __init__(self, world: World, chair: str, seed: int, friction: float = 0.9):
        rng = np.random.default_rng(seed)
        self.world = world
        start = (world.start.x + float(rng.uniform(-0.03, 0.03)), world.start.y + float(rng.uniform(-0.03, 0.03)),
                 math.radians(world.start.heading_deg + float(rng.uniform(-2.0, 2.0))))
        self.walkers = [Walker(p, rng) for p in world.people]
        self.clocks = [0.0] * len(self.walkers)      # walking time; stands still while someone gives way
        self.sim = physics3d.Chair3D(chair, friction, start=start, world_xml=geometry_xml(world, friction))
        self.state = self.sim.state()
        self.people = self._move_people(0.0)

    def _move_people(self, dt: float) -> List[List[float]]:
        state, spec = self.state, self.sim.spec
        for i, (person, walker) in enumerate(zip(self.world.people, self.walkers)):
            here, there = walker.position(self.clocks[i]), walker.position(self.clocks[i] + dt)
            gap = chair_gap(there, state, spec) - PERSON_RADIUS
            if not (person.gives_way and gap < GIVE_WAY_M and gap < chair_gap(here, state, spec) - PERSON_RADIUS):
                self.clocks[i] += dt
        spots = [w.position(c) for w, c in zip(self.walkers, self.clocks)]
        for p, (x, y) in zip(self.world.people, spots):
            self.sim.set_mocap(f"person:{p.name}", x, y)
        return [[round(x, 3), round(y, 3)] for x, y in spots]

    def step(self, v: float, w: float, brake: bool = False) -> Dict[str, float]:
        self.people = self._move_people(physics3d.CONTROL_DT)
        self.state = self.sim.step(v, w, brake)
        return self.state


def run_world(world: World, chair: str = "standard", seed: int = 42, friction: float = 0.9,
              max_time_s: float = 90.0, sensor_fault: "str | faults.Fault" = "none", mode: str = "route",
              drift_deg: float = 10.0, override: bool = False, keep_readings: bool = True,
              side_sensors: bool = True, guess: Optional[str] = None, habit: Optional[str] = None) -> Dict[str, Any]:
    """Drive one world once. The same inputs repeat exactly.

    Modes: "route" follows the scripted route exactly; "driver" is the simulated drifting driver alone;
    "hand_tuned" and "assisted" add the earlier controller or the new copilot to that same driver.

    `guess` (see GUESSERS) hides the destination from the copilot. `habit` is one of drivers.KINDS and replaces `drift_deg`.

    A fault, if chosen by name, starts after FAULT_STARTS_S so the change is visible. Pass a Fault to choose when.
    """
    fault = sensor_fault if isinstance(sensor_fault, faults.Fault) else faults.Fault(sensor_fault)
    if mode not in MODES:
        raise ValueError(f"Unknown mode '{mode}'")
    scene = Scene(world, chair, seed, friction)
    sim, state, people = scene.sim, scene.state, scene.people
    driver = RouteDriver([(state["axle_x"], state["axle_y"]), *world.route], world.speed_mps)

    frames, contact, outcome = [{**state, "people": people}], None, "timeout"
    log = SensorLog(world, sim, seed, fault)
    pilot = None if mode == "route" else Pilot(mode, world, sim, state, log, seed, drift_deg, override, side_sensors, guess, habit)
    if pilot:
        pilot.keep_readings = keep_readings
    travelled = 0.0
    while state["t"] < max_time_s:
        if pilot:
            v, w, control = pilot.command(state, people)
            arrived = pilot.near_goal(state) < ARRIVED_M and state["t"] > pilot.still_since + 0.5
        else:
            v, w, arrived = driver.command(state["axle_x"], state["axle_y"], state["heading_rad"])
            control = {}
        if contact:
            v, w = 0.0, 0.0
        state = scene.step(v, w, control.get("status") == assist.DRIVE_FAULT)
        people = scene.people
        frames.append({**state, "people": people, **control})
        travelled += abs(state["v"]) * physics3d.CONTROL_DT
        if not pilot and (len(frames) - 2) % SENSE_EVERY_STEPS == 0:
            log.record(state, log.read(state["t"]))
        hit = sim.obstacle_contact()
        if hit and not contact:
            contact = {"object": hit, "t": state["t"], "speed_mps": round(abs(frames[-2]["v"]), 3),
                       "turning_rad_s": round(abs(frames[-2]["omega"]), 3)}
            for p, (x, y) in zip(world.people, people):
                if p.name == hit:                    # beside or behind, where only the side scanners look?
                    c, s = math.cos(state["heading_rad"]), math.sin(state["heading_rad"])
                    contact["out_of_view"] = (x - state["x"]) * s + (y - state["y"]) * c < sim.spec.length / 2
        if state["tilt_deg"] > physics3d.TIPPED_DEG:
            outcome = "tipped"
            break
        if contact and state["t"] > contact["t"] + 1.0:
            outcome = "contact"
            break
        if arrived and abs(state["v"]) < 0.01 and not contact:
            outcome = "arrived"
            break
        if pilot and state["t"] > pilot.still_since + GIVE_UP_AFTER_S:
            outcome = "stopped"
            break
    if contact and outcome == "timeout":
        outcome = "contact"
    return {
        "world_id": world.id, "chair": chair, "seed": seed, "mode": mode,
        "outcome": outcome, "contact": contact,
        "spec": physics3d.spec_dict(sim.spec),
        "summary": {"duration_s": state["t"], "distance_m": round(travelled if pilot else driver.progress, 2),
                    "route_m": round(driver.length, 2),
                    "max_tilt_deg": round(max(f["tilt_deg"] for f in frames), 2),
                    "max_slip_mps": round(max(abs(f["slip_mps"]) for f in frames), 3),
                    "mean_alpha": round(float(np.mean([f.get("alpha", 0.0) for f in frames])), 3),
                    "final_status": frames[-1].get("status")},
        "sensors": {"fault": fault.kind, "fault_starts_s": fault.start_s, "depth_picture": DEPTH_PICTURE,
                    "readings": log.readings, "doors": log.door_report()},
        "frames": frames,
        "timing_ms": {"control": pilot.cycle_ms if pilot else [], "planning": getattr(pilot and pilot.controller, "plan_ms", [])},
    }


def describe(world: World) -> Dict[str, Any]:
    """World geometry for display, with doors and walls already resolved into solid pieces."""
    data = world.model_dump()
    data["wall_parts"] = [part for w in world.walls for part in w.solid_parts()]
    data["doors"] = [{"name": d.name, "width": d.width} for w in world.walls for d in w.doors]
    for r, dumped in zip(world.ramps, data["ramps"]):
        dumped["slope_deg"] = round(r.slope_deg, 2)
    return data
