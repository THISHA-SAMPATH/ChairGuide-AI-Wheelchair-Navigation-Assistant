"""
Faults that can be injected into a simulated drive, to see whether the chair stays safe when something breaks.

A fault starts at a chosen time and either stays or passes. Several copy failures a real chair could have, but
how often real parts fail, and exactly how, is not modelled.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

try:
    from . import sensors
except ImportError:
    from backend import sensors

DEFAULT_START_S = 3.0
LATE_BY_S = 0.5
DRIVE_FAULTS = {
    "lidar_silent": "The LiDAR stops sending anything",
    "lidar_late": f"LiDAR readings arrive {LATE_BY_S} s later than usual",
    "lidar_flicker": "Half of the LiDAR readings are unusable",
    "odometry_stuck": "The wheel sensors report no movement",
    "odometry_drift": "The wheel sensors read 15% too fast and 2 degrees a second to one side",
    "joystick_stuck": "The joystick keeps sending the last command",
    "motor_dead": "One drive motor stops pulling",
}
SENSOR_FAULTS = sensors.FAULTS[1:]
KINDS = ("none", *SENSOR_FAULTS, *DRIVE_FAULTS)


@dataclass(frozen=True)
class Fault:
    kind: str = "none"
    start_s: float = DEFAULT_START_S
    end_s: float = math.inf

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"Unknown fault '{self.kind}'")

    def now(self, t: float) -> str:
        """The fault present at time t, or "none"."""
        return self.kind if self.start_s <= t < self.end_s else "none"

    def in_sensors(self, t: float) -> str:
        """The part of the fault that the virtual sensors themselves show."""
        kind = self.now(t)
        return kind if kind in SENSOR_FAULTS else "none"
