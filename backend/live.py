"""
Live driving: a real person drives the simulated chair with a keyboard, gamepad or on-screen buttons.

The browser sends the joystick position about 20 times a second. If those messages stop, the chair
stops (dead-man rule). Everything runs on this computer, and nothing the person does is stored.
Voice only changes the settings below. It never moves the chair, and it cannot weaken the safety check.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field

try:
    from . import assist, core, faults, home as homes, physics3d, worlds
except ImportError:
    from backend import assist, core, faults, home as homes, physics3d, worlds

HANDS_OFF_S = 0.4            # no message for this long means nobody is holding the joystick
TOP_SPEED_MPS = 0.6          # the copilot has only been benchmarked at about this speed
REVERSE_MPS = 0.3
TURN_RAD_S = 0.9
DEADZONE = 0.05


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class StartMessage(_Message):
    """Drive one of the built-in worlds, or a home plan with one of its places as the destination."""
    world_id: Optional[str] = Field(default=None, max_length=64)
    home: Optional[homes.Home] = None
    place: Optional[str] = Field(default=None, max_length=40)
    chair: Literal["compact", "standard", "wide"] = "standard"
    seed: int = Field(default=42, ge=0, le=1_000_000)
    assist: bool = True

    def world(self) -> Optional[worlds.World]:
        if self.home is None:
            return worlds.load_worlds().get(self.world_id)
        spec = physics3d.CHAIRS[self.chair]
        size = homes.ChairSize(width=spec.width, length=spec.length)
        return homes.to_world(self.home, self.place, homes.start_heading(self.home, size, self.place))


class Joystick(_Message):
    forward: float = Field(ge=-1, le=1)
    turn: float = Field(ge=-1, le=1, description="Positive turns right")
    override: bool = False


class Settings(_Message):
    """What a voice request may change. The bounds are enforced here, whatever produced the values."""
    speed_cap_mps: float = Field(default=TOP_SPEED_MPS, ge=0.2, le=1.0)
    clearance_margin_m: float = Field(default=0.15, ge=0.05, le=0.50)
    door_mode: Literal["standard", "narrow", "cautious"] = "standard"


class LiveMessage(_Message):
    """One message from the browser. Any part may be left out."""
    joystick: Optional[Joystick] = None
    settings: Optional[Settings] = None
    stop: Optional[bool] = None                 # True holds the chair still until False arrives
    goal: Optional[Tuple[float, float]] = None


class LiveDrive:
    """One live session. Call `step` every control period and `snapshot` to see the result."""

    def __init__(self, world: worlds.World, chair: str = "standard", seed: int = 42, assist: bool = True):
        # People in a live session step aside, because a session does not end at the first touch
        polite = [p.model_copy(update={"gives_way": True}) for p in world.people]
        self.world = world.model_copy(update={"people": polite})
        self.scene = worlds.Scene(self.world, chair, seed)
        self.log = worlds.SensorLog(self.world, self.scene.sim, seed, faults.Fault())
        self.pilot = worlds.Pilot("assisted" if assist else "driver", self.world, self.scene.sim, self.scene.state,
                                  self.log, seed, 0.0, False)
        if assist:
            self.pilot.controller.max_speed = TOP_SPEED_MPS
        self.settings, self.stopped = Settings(), False
        self.joystick, self.heard_at = Joystick(forward=0, turn=0), -math.inf
        self.control: Dict[str, Any] = {"alpha": 0.0, "status": "starting" if assist else "driver only"}
        self.touches: List[Dict[str, Any]] = []
        self.touching: Optional[str] = None
        self.clear_steps, self.distance, self.tipped = 0, 0.0, False

    def receive(self, message: LiveMessage, now: float) -> None:
        """`now` is wall-clock time in seconds; the dead-man rule must not depend on simulated time."""
        if message.joystick:
            self.joystick, self.heard_at = message.joystick, now
        if message.settings:
            self.settings = message.settings
            if self.pilot.controller:
                self.pilot.controller.max_speed = min(TOP_SPEED_MPS, self.settings.speed_cap_mps)
                self.pilot.controller.prefer(self.settings.clearance_margin_m, self.settings.door_mode != "standard")
        if message.stop is not None:
            self.stopped = message.stop
        if message.goal:
            x0, y0, x1, y1 = self.world.bounds
            goal = (core.clamp(message.goal[0], x0, x1), core.clamp(message.goal[1], y0, y1))
            self.pilot.goal = goal
            if self.pilot.controller:
                self.pilot.controller.set_goal(goal)

    def _asked(self, now: float) -> Tuple[float, float]:
        if self.stopped or self.tipped or now - self.heard_at > HANDS_OFF_S:
            return 0.0, 0.0
        forward, turn = (0.0 if abs(a) < DEADZONE else a for a in (self.joystick.forward, self.joystick.turn))
        cap = min(TOP_SPEED_MPS, self.settings.speed_cap_mps)
        return forward * (cap if forward > 0 else min(cap, REVERSE_MPS)), turn * TURN_RAD_S

    def step(self, now: float) -> None:
        user = self._asked(now)
        v, w, self.control = self.pilot.command(self.scene.state, self.scene.people, user, self.joystick.override)
        if user == (0.0, 0.0):                       # the copilot never moves the chair on its own
            v = w = 0.0
            if self.pilot.controller:
                self.pilot.controller.sent = (0.0, 0.0)
            if self.stopped:
                self.control["status"] = "stopped by you"
            elif self.pilot.controller and self.pilot.near_goal(self.scene.state) < worlds.ARRIVED_M:
                self.control["status"] = "arrived"
            elif self.pilot.controller and self.control["status"] not in ("arrived", "starting", *assist.FAULTS):
                self.control["status"] = "ready"
        before = self.scene.state
        state = self.scene.step(v, w, self.control["status"] == assist.DRIVE_FAULT)
        del self.log.readings[:-1]
        self.distance += abs(state["v"]) * physics3d.CONTROL_DT
        self.tipped = self.tipped or state["tilt_deg"] > physics3d.TIPPED_DEG
        self._count_touches(before)

    def _count_touches(self, before: Dict[str, float]) -> None:
        """One touch lasts until the chair has been clear for half a second, or touches something else."""
        hit = self.scene.sim.obstacle_contact()
        self.clear_steps = 0 if hit else self.clear_steps + 1
        if hit and hit != self.touching:
            self.touching = hit
            self.touches.append({"object": hit, "t": before["t"], "speed_mps": round(abs(before["v"]), 2)})
        elif not hit and self.clear_steps > 25:
            self.touching = None

    def snapshot(self) -> Dict[str, Any]:
        state = {k: round(v, 4) if isinstance(v, float) else v for k, v in self.scene.state.items()}
        return {
            "frame": {**state, "people": self.scene.people, **self.control},
            "reading": self.log.readings[-1] if self.log.readings else None,
            "goal": list(self.pilot.goal), "settings": self.settings.model_dump(), "stopped": self.stopped,
            "touches": len(self.touches), "last_touch": self.touches[-1] if self.touches else None,
            "distance_m": round(self.distance, 2), "tipped": self.tipped,
        }
