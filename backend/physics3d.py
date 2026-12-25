"""
3D rigid-body wheelchair physics (MuJoCo): mass, motor torque limits, swivelling casters and tyre slip.

Frame: x right, y forward, z up, matching the 2D simulator. Headings and yaw rates are
clockwise-positive (see core.py); MuJoCo's own yaw is counter-clockwise, so it is negated here.

Chair dimensions and masses are representative round numbers, NOT any manufacturer's data, and the
model has not been validated against a real wheelchair. It is a simulation research tool.
"""
from __future__ import annotations

import importlib.util
import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Tuple

import numpy as np

try:
    from . import core
except ImportError:
    from backend import core

AVAILABLE = importlib.util.find_spec("mujoco") is not None
GRAVITY = 9.81
PHYSICS_DT = 0.002
CONTROL_DT = 0.02            # 50 Hz, same as the 2D simulator
STEPS_PER_CONTROL = round(CONTROL_DT / PHYSICS_DT)
MAX_YAW_ACCEL = 3.0          # rad/s^2, how quickly the chair may start or stop turning
MOTOR_KP = 40.0              # wheel-speed controller: N*m per rad/s
MOTOR_KI = 400.0             # N*m per rad of accumulated error
SETTLE_S = 0.5               # time for the chair to settle on its tyres before a manoeuvre
TIPPED_DEG = 20.0
FOOTPRINT_BIT = 2             # contact group shared only by the chair footprint and solid obstacles
SOLID_BITS = 1 | FOOTPRINT_BIT
MANEUVERS = ("straight_stop", "turn", "spin")


@dataclass(frozen=True)
class ChairSpec:
    """Geometry (metres), masses (kg) and motor limits of a rear-wheel-drive power chair."""
    label: str
    width: float
    length: float
    track: float             # distance between the drive-wheel centres
    chair_mass: float
    user_mass: float
    wheel_radius: float = core.WHEEL_RADIUS_M
    wheel_width: float = 0.05
    caster_radius: float = 0.08
    caster_trail: float = 0.05
    axle_offset: float = -0.18   # drive axle relative to the footprint centre (negative = behind)
    max_wheel_torque: float = 60.0
    brake_torque: float = 80.0   # parking brake, applied when stationary

    @property
    def total_mass(self) -> float:
        return self.chair_mass + self.user_mass

    @property
    def caster_x(self) -> float:
        return self.width / 2 - 0.09

    @property
    def caster_y(self) -> float:
        return self.length / 2 - 0.10


CHAIRS: Dict[str, ChairSpec] = {
    "compact": ChairSpec("Compact indoor chair", 0.58, 0.88, 0.53, 65.0, 65.0),
    "standard": ChairSpec("Standard power chair", core.CHAIR_WIDTH_M, core.CHAIR_LENGTH_M,
                          core.WHEELBASE_M, 90.0, 80.0),
    "wide": ChairSpec("Wide heavy-duty chair", 0.76, 1.08, 0.71, 130.0, 140.0,
                      axle_offset=-0.22, max_wheel_torque=100.0, brake_torque=130.0),
}


def spec_dict(spec: ChairSpec) -> Dict[str, Any]:
    return {**asdict(spec), "total_mass": spec.total_mass, "caster_x": spec.caster_x, "caster_y": spec.caster_y}


def chair_xml(spec: ChairSpec, friction: float = 0.9, slope_deg: float = 0.0, world_xml: str = "") -> str:
    """MuJoCo model of one chair on a floor. A slope is modelled by tilting gravity (positive = uphill).

    The massless "footprint" box covers the full width and length from footrest to armrest height, so
    obstacles meet the whole chair and not only its frame. It ignores floors, ramps and thresholds.
    Chair geoms are in group 1 so the virtual sensors can leave the chair itself out.
    """
    # Tyres are ellipsoids: a flat-edged cylinder rides on its rim and turns about 18% too slowly.
    s = math.radians(slope_deg)
    r, half = spec.wheel_radius, spec.wheel_width / 2
    caster_x, caster_y = spec.caster_x, spec.caster_y
    rc = spec.caster_radius
    wheels = "".join(f"""
      <body name="{side}_wheel" pos="{sign * spec.track / 2} {spec.axle_offset} {r}">
        <joint name="{side}_drive" axis="-1 0 0" frictionloss="0.4" armature="0.05"
               solimpfriction="0.9999 0.9999 0.001"/>
        <geom group="1" type="ellipsoid" size="{half} {r} {r}" mass="4"/>
      </body>""" for side, sign in (("left", -1), ("right", 1)))
    casters = "".join(f"""
      <body name="{side}_fork" pos="{sign * caster_x} {caster_y} {rc}">
        <joint name="{side}_swivel" axis="0 0 1" damping="0.05"/>
        <geom group="1" type="box" size="0.012 0.02 0.03" pos="0 0 0.09" mass="0.5" contype="0" conaffinity="0"/>
        <body pos="0 {-spec.caster_trail} 0">
          <joint axis="-1 0 0" damping="0.002"/>
          <geom group="1" type="ellipsoid" size="0.018 {rc} {rc}" mass="0.8"/>
        </body>
      </body>""" for side, sign in (("left", -1), ("right", 1)))
    tips = "".join(f"""
      <geom group="1" type="sphere" size="0.03" pos="{sign * 0.18} {-spec.length / 2 + 0.03} 0.055" mass="0.2"/>"""
                   for sign in (-1, 1))
    frame_mass = spec.chair_mass - 2 * 4 - 2 * 1.3 - 2 * 0.2
    limit = spec.max_wheel_torque
    return f"""<mujoco model="chairguide">
  <compiler angle="degree"/>
  <option timestep="{PHYSICS_DT}" integrator="implicitfast" cone="elliptic" impratio="10" noslip_iterations="10"
          gravity="0 {-GRAVITY * math.sin(s)} {-GRAVITY * math.cos(s)}"/>
  <worldbody>
    <geom name="floor" type="plane" size="50 50 0.1" friction="{friction} 0.005 0.0001" priority="1"/>
    {world_xml}
    <body name="chair">
      <freejoint name="root"/>
      <geom group="1" name="frame" type="box" pos="0 -0.03 0.29"
            size="{spec.track / 2 - half - 0.02} {spec.length / 2 - 0.12} 0.11" mass="{frame_mass}"/>
      <geom group="1" name="footprint" type="box" pos="0 0 0.36" size="{spec.width / 2} {spec.length / 2} 0.26" mass="0"
            contype="{FOOTPRINT_BIT}" conaffinity="{FOOTPRINT_BIT}"/>
      <geom group="1" name="user" type="box" pos="0 -0.05 0.75" size="0.19 0.16 0.35" mass="{spec.user_mass}"/>{tips}{wheels}{casters}
    </body>
  </worldbody>
  <actuator>
    <motor joint="left_drive" ctrllimited="true" ctrlrange="{-limit} {limit}"/>
    <motor joint="right_drive" ctrllimited="true" ctrlrange="{-limit} {limit}"/>
  </actuator>
</mujoco>"""


class Chair3D:
    """A simulated chair that accepts (speed, clockwise yaw rate) commands at 50 Hz."""

    def __init__(self, chair: str = "standard", friction: float = 0.9, slope_deg: float = 0.0,
                 start: Tuple[float, float, float] = (0.0, 0.0, 0.0), world_xml: str = "",
                 floor_height: float = 0.0):
        import mujoco
        self._mj = mujoco
        self.spec = CHAIRS[chair]
        self.model = mujoco.MjModel.from_xml_string(chair_xml(self.spec, friction, slope_deg, world_xml))
        self.data = mujoco.MjData(self.model)
        x, y, heading = start
        self.data.qpos[:7] = [x, y, floor_height, math.cos(-heading / 2), 0.0, 0.0, math.sin(-heading / 2)]
        chair_body = self.model.body("chair").id
        self._chair_geoms = {i for i in range(self.model.ngeom)
                             if self.model.body_rootid[self.model.geom_bodyid[i]] == chair_body}
        dof = lambda name: int(self.model.joint(name).dofadr[0])
        self._drive_dofs = [dof("left_drive"), dof("right_drive")]
        self._swivel = [int(self.model.joint(f"{s}_swivel").qposadr[0]) for s in ("left", "right")]
        self._base_friction = float(self.model.dof_frictionloss[self._drive_dofs[0]])
        self.v_cmd = 0.0
        self.w_cmd = 0.0
        self._integral = np.zeros(2)
        self.motor_strength = np.ones(2)         # left, right; 0 means the motor no longer pulls
        self._set_brake(True)
        for _ in range(round(SETTLE_S / PHYSICS_DT)):
            mujoco.mj_step(self.model, self.data)
        self.data.time = 0.0

    def _set_brake(self, on: bool) -> None:
        self.brake = on
        self.model.dof_frictionloss[self._drive_dofs] = self.spec.brake_torque if on else self._base_friction

    def _motor_torque(self, accel: float, wheel_speed: np.ndarray) -> np.ndarray:
        """Wheel-speed control: feed-forward for the planned acceleration plus PI correction."""
        if self.brake:
            self._integral[:] = 0.0
            return np.zeros(2)
        spec = self.spec
        target = core.wheel_speeds(self.v_cmd, self.w_cmd, spec.track, spec.wheel_radius)
        error = np.array([target["left_rad_s"], target["right_rad_s"]]) - wheel_speed
        torque = spec.total_mass * accel * spec.wheel_radius / 2 + MOTOR_KP * error + MOTOR_KI * self._integral
        limited = np.clip(torque, -spec.max_wheel_torque, spec.max_wheel_torque)
        self._integral += np.where(limited == torque, error * PHYSICS_DT, 0.0)   # no wind-up at the limit
        return limited * self.motor_strength

    def step(self, v_target: float, w_target: float, brake: bool = False) -> Dict[str, float]:
        """Advance 20 ms. The motor controller ramps toward the target within the accel/decel limits.

        `brake` is for a drive fault: the motors are switched off and both wheels are braked, without needing either motor.
        """
        if brake:
            return self._brake_to_stop()
        w_target = core.clamp(w_target, -core.MAX_YAW_RATE, core.MAX_YAW_RATE)
        dw = MAX_YAW_ACCEL * PHYSICS_DT
        for _ in range(STEPS_PER_CONTROL):
            rate = core.MAX_DECEL_MPS2 if abs(v_target) < abs(self.v_cmd) else core.MAX_ACCEL_MPS2
            dv = core.clamp(v_target - self.v_cmd, -rate * PHYSICS_DT, rate * PHYSICS_DT)
            self.v_cmd += dv
            self.w_cmd += core.clamp(w_target - self.w_cmd, -dw, dw)
            wheel_speed = self.data.qvel[self._drive_dofs]
            stationary = float(np.abs(wheel_speed).max()) < 0.05
            self._set_brake(self.v_cmd == 0.0 and self.w_cmd == 0.0 and (self.brake or stationary))
            self.data.ctrl[:] = self._motor_torque(dv / PHYSICS_DT, wheel_speed)
            self._mj.mj_step(self.model, self.data)
        return self.state()

    def _brake_to_stop(self) -> Dict[str, float]:
        """Brake both wheels about as hard as a normal stop, then hold with the parking brake."""
        spec = self.spec
        gentle = spec.total_mass * core.MAX_DECEL_MPS2 * spec.wheel_radius / 2
        self.v_cmd = self.w_cmd = 0.0
        self._integral[:] = 0.0
        self.data.ctrl[:] = 0.0
        for _ in range(STEPS_PER_CONTROL):
            stationary = float(np.abs(self.data.qvel[self._drive_dofs]).max()) < 0.05
            self.brake = self.brake or stationary
            self.model.dof_frictionloss[self._drive_dofs] = spec.brake_torque if self.brake else gentle
            self._mj.mj_step(self.model, self.data)
        return self.state()

    def set_mocap(self, body: str, x: float, y: float) -> None:
        """Move a scripted (kinematic) body, such as a walking person."""
        self.data.mocap_pos[self.model.body(body).mocapid[0], :2] = (x, y)

    def obstacle_contact(self) -> str | None:
        """Name of a solid obstacle touching the chair, or None."""
        for i in range(self.data.ncon):
            pair = {int(g) for g in self.data.contact[i].geom}
            others = pair - self._chair_geoms
            if len(others) == 1 and pair & self._chair_geoms:
                name = self.model.geom(others.pop()).name
                if name.startswith("solid:"):
                    return name.removeprefix("solid:").split("#")[0]
        return None

    def state(self) -> Dict[str, float]:
        """Pose of the footprint centre plus motion of the drive axle."""
        d, spec = self.data, self.spec
        rot = d.body("chair").xmat.reshape(3, 3)
        forward, up = rot[:, 1], rot[:, 2]
        axle = d.qpos[:3] + rot @ np.array([0.0, spec.axle_offset, 0.0])
        omega_world = rot @ d.qvel[3:6]           # free-joint angular velocity is in the body frame
        v_axle = d.qvel[:3] + np.cross(omega_world, axle - d.qpos[:3])
        v = float(v_axle @ forward)
        w_left, w_right = (float(d.qvel[i]) for i in self._drive_dofs)
        tyre = (w_left + w_right) / 2 * spec.wheel_radius
        return {
            "t": round(float(d.time), 4),
            "x": float(d.qpos[0]), "y": float(d.qpos[1]), "z": float(d.qpos[2]),
            "heading_rad": math.atan2(forward[0], forward[1]),
            "pitch_deg": math.degrees(math.asin(core.clamp(float(forward[2]), -1, 1))),
            "tilt_deg": math.degrees(math.acos(core.clamp(float(up[2]), -1, 1))),
            "v": v, "omega": -float(omega_world[2]),
            "axle_x": float(axle[0]), "axle_y": float(axle[1]),
            "slip_mps": tyre - v,
            "caster_left_deg": -math.degrees(float(d.qpos[self._swivel[0]])),
            "caster_right_deg": -math.degrees(float(d.qpos[self._swivel[1]])),
        }


def _check(quantity: str, unit: str, expected: float, measured: float) -> Dict[str, Any]:
    return {"quantity": quantity, "unit": unit, "expected": round(expected, 4), "measured": round(measured, 4),
            "error_pct": round(100 * abs(measured - expected) / abs(expected), 2)}


def run_maneuver(maneuver: str = "straight_stop", chair: str = "standard", speed_mps: float = 0.8,
                 yaw_rate: float = 0.6, slope_deg: float = 0.0, friction: float = 0.9) -> Dict[str, Any]:
    """Drive one open-loop manoeuvre and compare it with textbook hand calculations.

    The hand calculations assume no tyre slip and enough motor torque, so a large error on a slippery
    or steep floor is a real effect being shown, not a fault.
    """
    if maneuver not in MANEUVERS:
        raise ValueError(f"Unknown manoeuvre '{maneuver}'")
    sim = Chair3D(chair, friction, slope_deg)
    if maneuver == "spin":
        speed_mps = 0.0
    if maneuver == "straight_stop":
        yaw_rate = 0.0
    drive_s = 4.0
    states: List[Dict[str, float]] = [sim.state()]
    while states[-1]["t"] < drive_s - 1e-6:
        states.append(sim.step(speed_mps, yaw_rate))
    brake_index = len(states) - 1
    while states[-1]["t"] < drive_s + 4.0:
        states.append(sim.step(0.0, 0.0))
        s = states[-1]
        if abs(s["v"]) < 0.005 and abs(s["omega"]) < 0.01 and s["t"] > drive_s + 0.5:
            break

    steady = [s for s in states[:brake_index + 1] if s["t"] >= drive_s - 1.0]
    mean = lambda key: float(np.mean([s[key] for s in steady]))
    at_brake, end = states[brake_index], states[-1]
    travelled = math.hypot(end["axle_x"] - at_brake["axle_x"], end["axle_y"] - at_brake["axle_y"])
    checks = []
    if maneuver != "spin":
        checks.append(_check("Cruising speed", "m/s", speed_mps, mean("v")))
    if maneuver != "straight_stop":
        checks.append(_check("Turning rate", "rad/s", yaw_rate, mean("omega")))
    if maneuver == "turn":
        checks.append(_check("Turning radius", "m", abs(speed_mps / yaw_rate), abs(mean("v") / mean("omega"))))
    if maneuver == "straight_stop":
        checks.append(_check("Braking distance", "m", speed_mps ** 2 / (2 * core.MAX_DECEL_MPS2), travelled))

    max_tilt = max(s["tilt_deg"] for s in states)
    return {
        "maneuver": maneuver, "chair": chair, "spec": spec_dict(sim.spec),
        "settings": {"speed_mps": speed_mps, "yaw_rate": yaw_rate, "slope_deg": slope_deg, "friction": friction},
        "checks": checks,
        "summary": {
            "duration_s": end["t"], "max_tilt_deg": round(max_tilt, 2), "tipped": max_tilt > TIPPED_DEG,
            "max_slip_mps": round(max(abs(s["slip_mps"]) for s in states), 3),
            "stopped": abs(end["v"]) < 0.02 and abs(end["omega"]) < 0.02,
        },
        "states": states,
    }
