"""
Guesses which way the driver wants to go, for driving without a chosen destination.

It looks at the last 1.6 seconds of the joystick, how the chair turned, and how much room the LiDAR sees in each
direction. It answers with a direction, "stop", or "not sure". The answer is only a proposal: the copilot turns it
into a nearby destination, and the fixed safety check still has the last word on every command.

Everything runs on this computer. The joystick movement is kept for 8 seconds in memory and never stored.
The model is trained on invented drivers in simulated rooms (scripts/train_intent.py).
"""
from __future__ import annotations

import json
import math
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, Optional, Tuple

import numpy as np

try:
    from . import sensors
except ImportError:
    from backend import sensors

MODEL_FILE = Path(__file__).resolve().parent.parent / "data" / "intent_model" / "model.json"
DIRECTIONS_DEG = (-60, -30, 0, 30, 60)
CLASSES = ("far left", "left", "ahead", "right", "far right", "stop")
STOP = len(CLASSES) - 1
LOOK_M = 1.8                 # "where the driver wants to go" means the point this far along their way
STOP_WITHIN_M = 0.6
HISTORY = 16                 # joystick positions, 0.1 s apart
EVERY_STEPS = 5
LONG_HISTORY = 80
SECTORS = 18                 # 10 degrees each, over the front half circle
SEE_M = 4.0
TOP_SPEED = 0.6
STICK_FEATURES = 2 * HISTORY + HISTORY // 2 + 2      # the rest of the features describe the surroundings


def label_of(bearing: float, remaining: float) -> int:
    if remaining < STOP_WITHIN_M:
        return STOP
    return int(np.argmin([abs(math.degrees(bearing) - d) for d in DIRECTIONS_DEG]))


def room_by_direction(scan: sensors.Scan) -> np.ndarray:
    """Typical free distance in each 10 degree sector, left to right."""
    level = [i for i, deg in enumerate(sensors.LidarSpec().rings_deg) if deg in (-3, 0)]
    flat = np.where(np.isposinf(scan.ranges[level]), SEE_M, np.minimum(scan.ranges[level], SEE_M))
    flat = np.where(np.isnan(flat), 0.0, flat).max(axis=0)
    bearing = np.degrees(np.arctan2(scan.directions[level[-1], :, 0], scan.directions[level[-1], :, 1]))
    sector = np.clip(((bearing + 90) / (180 / SECTORS)).astype(int), 0, SECTORS - 1)
    return np.array([np.median(flat[sector == k]) if (sector == k).any() else 0.0 for k in range(SECTORS)])


class Watcher:
    """Collects what the model looks at. Call `hear` every control step and `see` with each good LiDAR scan."""

    def __init__(self):
        self.step = 0
        self.stick: Deque[Tuple[float, float]] = deque(maxlen=LONG_HISTORY)
        self.turning: Deque[float] = deque(maxlen=HISTORY)
        self.speed = 0.0
        self.room: Optional[np.ndarray] = None

    def hear(self, user: Tuple[float, float], speed: float, turning: float) -> None:
        if self.step % EVERY_STEPS == 0:
            self.stick.append((user[0] / TOP_SPEED, user[1]))
            self.turning.append(turning)
        self.speed = speed
        self.step += 1

    def see(self, scan: sensors.Scan) -> None:
        self.room = room_by_direction(scan)

    def features(self) -> Optional[np.ndarray]:
        if self.room is None or len(self.turning) < HISTORY:
            return None
        stick = np.array(self.stick)
        return np.concatenate([stick[-HISTORY:].T.ravel(), np.array(self.turning)[::2],
                               [self.speed / TOP_SPEED, stick[:, 1].mean()], self.room / SEE_M])


class Model:
    """A small network, or with no hidden layer a logistic regression, read from a JSON file."""

    def __init__(self, saved: Dict[str, Any]):
        self.saved = saved
        self.mean, self.scale = np.array(saved["mean"]), np.array(saved["scale"])
        self.layers = [(np.array(layer["weights"]), np.array(layer["bias"])) for layer in saved["layers"]]
        self.temperature, self.sure_from = float(saved["temperature"]), float(saved["sure_from"])
        self.columns = int(saved["columns"])
        if saved["classes"] != list(CLASSES) or self.columns != len(self.mean):
            raise ValueError("The intent model does not fit this version of the program")

    @classmethod
    def load(cls, path: Path = MODEL_FILE) -> "Model":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def chances(self, features: np.ndarray) -> np.ndarray:
        """How likely each class is. One row of features, or many."""
        x = (np.asarray(features)[..., :self.columns] - self.mean) / self.scale
        for i, (weights, bias) in enumerate(self.layers):
            x = x @ weights + bias
            if i < len(self.layers) - 1:
                x = np.maximum(x, 0.0)
        x = x / self.temperature
        e = np.exp(x - x.max(axis=-1, keepdims=True))
        return e / e.sum(axis=-1, keepdims=True)

    def guess(self, features: Optional[np.ndarray]) -> Tuple[Optional[str], float, Optional[float]]:
        """The answer, how sure it is, and the direction in radians. The answer is None when it is not sure."""
        if features is None or not np.isfinite(features).all():
            return None, 0.0, None
        p = self.chances(features)
        best = int(np.argmax(p))
        if p[best] < self.sure_from:
            return None, float(p[best]), None
        if best == STOP:
            return CLASSES[best], float(p[best]), None
        near = [k for k in (best - 1, best, best + 1) if 0 <= k < STOP]     # between two directions, aim in between
        bearing = float(np.average([DIRECTIONS_DEG[k] for k in near], weights=p[near]))
        return CLASSES[best], float(p[best]), math.radians(bearing)


class JoystickRule:
    """The simple rule the model has to beat: the driver wants to go where the joystick points right now."""
    AHEAD_S = 1.0

    def guess(self, features: Optional[np.ndarray]) -> Tuple[Optional[str], float, Optional[float]]:
        if features is None:
            return None, 0.0, None
        recent = features[:2 * HISTORY].reshape(2, HISTORY)[:, -5:].mean(axis=1)
        if recent[0] < 0.1 and abs(recent[1]) < 0.1:
            return CLASSES[STOP], 1.0, None
        bearing = float(np.clip(recent[1] * self.AHEAD_S, -math.radians(60), math.radians(60)))
        return CLASSES[label_of(bearing, math.inf)], 1.0, bearing

