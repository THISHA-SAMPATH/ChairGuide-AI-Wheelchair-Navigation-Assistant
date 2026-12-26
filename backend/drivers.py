"""
Different invented ways of using a joystick, to train and test the intent model on more than one kind of driver.

They are made up from rules. None of them is data from, or a model of, real wheelchair users.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np

try:
    from . import assist, core
except ImportError:
    from backend import assist, core

# The intent model learns from the first group only. The second group is not used for training.
TRAINING_KINDS = ("steady", "drifting", "shaky", "slow")
UNSEEN_KINDS = ("presses", "one_sided", "letting_go")
KINDS = TRAINING_KINDS + UNSEEN_KINDS
LABELS = {
    "steady": "Steady hand", "drifting": "Hand pulls to one side", "shaky": "Strong tremor", "slow": "Reacts late",
    "presses": "On/off presses, like a keyboard", "one_sided": "Steers weakly to one side", "letting_go": "Lets go now and then",
}


class VariedDriver(assist.DriverModel):
    """The simulated driver with one of the habits above."""

    def __init__(self, kind: str, path: List[Tuple[float, float]], speed: float, rng: np.random.Generator):
        ranges: Dict[str, Any] = {                       # pull to one side (deg), tremor (deg)
            "steady": ((0, 4), (0.5, 2)), "drifting": ((6, 16), (1, 3)), "shaky": ((0, 6), (5, 12)), "slow": ((0, 8), (1, 3)),
            "presses": ((0, 6), (0.5, 2)), "one_sided": ((0, 6), (1, 3)), "letting_go": ((0, 10), (1, 3))}
        drift, tremor = (float(rng.uniform(*r)) for r in ranges[kind])
        super().__init__(path, speed, drift, tremor, rng)
        self.kind = kind
        self.DELAY_S = float(rng.uniform(0.6, 0.9) if kind == "slow" else rng.uniform(0.2, 0.45))
        self.weak_side = 1 if rng.random() < 0.5 else -1
        self.held, self.change_at = (0.0, 0.0), 0.0
        self.let_go_at = float(rng.uniform(1.0, 3.0))

    def command(self, pose: Tuple[float, float, float], t: float, clear_behind: bool = True) -> assist.Command:
        v, w = super().command(pose, t, clear_behind)
        if v < 0 or (v, w) == (0.0, 0.0):                # backing up on request, or finished
            return v, w
        if self.kind == "presses":                       # full or nothing, held for a moment
            if t >= self.change_at:
                self.held = (self.speed if v > 0.4 * self.speed else 0.0, 0.0 if abs(w) < 0.35 else math.copysign(0.9, w))
                if self.held == (0.0, 0.0):              # a slow approach is made of short taps
                    self.held = (self.speed * 0.5, 0.0)
                self.change_at = t + float(self.rng.uniform(0.15, 0.35))
            return self.held
        if self.kind == "slow":                          # someone who reacts late has to steer gently, or would swing from side to side
            return v, 0.4 * w
        if self.kind == "one_sided" and w * self.weak_side > 0:
            return v, 0.45 * w
        if self.kind == "letting_go":
            if t > self.let_go_at + 0.4:
                self.let_go_at = t + float(self.rng.uniform(1.0, 3.0))
            if t >= self.let_go_at:
                return 0.0, 0.0
        return v, w

    def where_to(self, pose: Tuple[float, float, float], look_m: float) -> Tuple[float, float]:
        """The true answer the intent model has to guess: direction (rad, right positive) of the route `look_m` ahead,
        and the distance left to the destination."""
        here = min(self.progress, len(self.points) - 1)
        x, y = self.points[min(here + round(look_m / 0.02), len(self.points) - 1)]
        return core.wrap_angle(math.atan2(x - pose[0], y - pose[1]) - pose[2]), float(self.arc[-1] - self.arc[here])

