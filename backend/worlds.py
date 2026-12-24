"""
3D worlds loaded from data/worlds/*.json: walls with doors, furniture, ramps, thresholds and walking people.

Frame: x right, y forward, z up, metres; headings are clockwise-positive from +y (see core.py).
Worlds are invented layouts for simulation, not surveys of real buildings.
"""
from __future__ import annotations

import base64
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

try:
    from . import core, physics3d, sensors
except ImportError:
    from backend import core, physics3d, sensors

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
    """Walks back and forth along a path without reacting to the chair."""
    name: str
    path: List[Point] = Field(min_length=2)
    speed_mps: float = Field(gt=0, le=2.0)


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
            out.append(f'<geom name="solid:{wall.name}#{j}" type="box" pos="{(a[0]+b[0])/2} {(a[1]+b[1])/2} {WALL_HEIGHT/2}" '
                       f'size="{math.dist(a, b)/2} {WALL_THICKNESS/2} {WALL_HEIGHT/2}" euler="0 0 {angle}" {solid}/>')
    for b in world.boxes:
        kind, extra = ("floor", drive) if b.drivable else ("solid", solid)
        if b.glass:
            extra += ' group="2"'
        out.append(f'<geom name="{kind}:{b.name}" type="box" pos="{b.center[0]} {b.center[1]} {b.base + b.size[2]/2}" '
                   f'size="{b.size[0]/2} {b.size[1]/2} {b.size[2]/2}" {extra}/>')
    for r in world.ramps:
        run = math.dist(r.start, r.end)
        yaw = math.degrees(math.atan2(r.end[1] - r.start[1], r.end[0] - r.start[0]))
        half, tilt = 0.05, math.radians(r.slope_deg)
        # Slab whose top face runs from floor level at `start` to `rise` at `end`
        shift, z = half * math.sin(tilt), r.rise / 2 - half * math.cos(tilt)
        cx = (r.start[0] + r.end[0]) / 2 + shift * math.cos(math.radians(yaw))
        cy = (r.start[1] + r.end[1]) / 2 + shift * math.sin(math.radians(yaw))
        out.append(f'<body pos="{cx} {cy} {z}" euler="0 0 {yaw}"><geom name="floor:{r.name}" type="box" '
                   f'size="{math.hypot(run, r.rise)/2} {r.width/2} {half}" euler="0 {-r.slope_deg} 0" {drive}/></body>')
    for p in world.people:
        out.append(f'<body name="person:{p.name}" mocap="true" pos="{p.path[0][0]} {p.path[0][1]} {PERSON_HEIGHT/2}">'
                   f'<geom name="solid:{p.name}" type="cylinder" size="{PERSON_RADIUS} {PERSON_HEIGHT/2}" {solid}/></body>')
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


class RouteDriver:
    """Follows the world's route by dead geometry. It ignores the sensors and does not avoid anything.

    It exists to exercise the worlds; assisted control that uses the sensors is separate work.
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
FAULT_STARTS_S = 3.0
DOOR_MATCH_M = 0.40


class SensorLog:
    """Reads both sensors during a run and compares measured door widths with the true ones.

    The readings are recorded only. They do not steer or stop the chair yet.
    """

    def __init__(self, world: World, sim: physics3d.Chair3D, seed: int, fault: str):
        self.sensors = {"lidar": sensors.VirtualSensor(sim, sensors.LidarSpec(), seed),
                        "camera": sensors.VirtualSensor(sim, sensors.CameraSpec(), seed)}
        self.fault = fault
        self.doors = [pair for wall in world.walls for pair in wall.door_centers()]
        self.widths: Dict[str, Dict[str, List[float]]] = {d.name: {"lidar": [], "camera": []} for d, _ in self.doors}
        self.readings: List[Dict[str, Any]] = []

    def record(self, state: Dict[str, float]) -> None:
        fault = self.fault if state["t"] >= FAULT_STARTS_S else "none"
        scans = {name: s.read(fault) for name, s in self.sensors.items()}
        for name, scan in scans.items():
            if scan.problems:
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


def run_world(world: World, chair: str = "standard", seed: int = 42, friction: float = 0.9,
              max_time_s: float = 90.0, sensor_fault: str = "none") -> Dict[str, Any]:
    """Drive the scripted route once. The same inputs repeat exactly.

    A sensor fault, if chosen, starts after FAULT_STARTS_S so the change is visible.
    """
    if sensor_fault not in sensors.FAULTS:
        raise ValueError(f"Unknown sensor fault '{sensor_fault}'")
    rng = np.random.default_rng(seed)
    start = (world.start.x + float(rng.uniform(-0.03, 0.03)), world.start.y + float(rng.uniform(-0.03, 0.03)),
             math.radians(world.start.heading_deg + float(rng.uniform(-2.0, 2.0))))
    walkers = [Walker(p, rng) for p in world.people]
    sim = physics3d.Chair3D(chair, friction, start=start, world_xml=geometry_xml(world, friction))
    state = sim.state()
    driver = RouteDriver([(state["axle_x"], state["axle_y"]), *world.route], world.speed_mps)

    def move_people(t: float) -> List[List[float]]:
        spots = [w.position(t) for w in walkers]
        for p, (x, y) in zip(world.people, spots):
            sim.set_mocap(f"person:{p.name}", x, y)
        return [[round(x, 3), round(y, 3)] for x, y in spots]

    frames, contact, outcome = [{**state, "people": move_people(0.0)}], None, "timeout"
    log = SensorLog(world, sim, seed, sensor_fault)
    while state["t"] < max_time_s:
        v, w, arrived = driver.command(state["axle_x"], state["axle_y"], state["heading_rad"])
        if contact:
            v, w = 0.0, 0.0
        people = move_people(state["t"] + physics3d.CONTROL_DT)
        state = sim.step(v, w)
        frames.append({**state, "people": people})
        if (len(frames) - 2) % SENSE_EVERY_STEPS == 0:
            log.record(state)
        hit = sim.obstacle_contact()
        if hit and not contact:
            contact = {"object": hit, "t": state["t"], "speed_mps": round(abs(frames[-2]["v"]), 3)}
        if state["tilt_deg"] > physics3d.TIPPED_DEG:
            outcome = "tipped"
            break
        if contact and state["t"] > contact["t"] + 1.0:
            outcome = "contact"
            break
        if arrived and abs(state["v"]) < 0.01:
            outcome = "arrived"
            break
    return {
        "world_id": world.id, "chair": chair, "seed": seed,
        "outcome": outcome, "contact": contact,
        "spec": physics3d.spec_dict(sim.spec),
        "summary": {"duration_s": state["t"], "distance_m": round(driver.progress, 2),
                    "route_m": round(driver.length, 2),
                    "max_tilt_deg": round(max(f["tilt_deg"] for f in frames), 2),
                    "max_slip_mps": round(max(abs(f["slip_mps"]) for f in frames), 3)},
        "sensors": {"fault": sensor_fault, "fault_starts_s": FAULT_STARTS_S, "depth_picture": DEPTH_PICTURE,
                    "readings": log.readings, "doors": log.door_report()},
        "frames": frames,
    }


def describe(world: World) -> Dict[str, Any]:
    """World geometry for display, with doors and walls already resolved into solid pieces."""
    data = world.model_dump()
    data["wall_parts"] = [part for w in world.walls for part in w.solid_parts()]
    data["doors"] = [{"name": d.name, "width": d.width} for w in world.walls for d in w.doors]
    for r, dumped in zip(world.ramps, data["ramps"]):
        dumped["slope_deg"] = round(r.slope_deg, 2)
    return data
