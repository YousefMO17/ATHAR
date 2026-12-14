"""Local Python interface between robot logic and whatever moves the robot.

This is an in-process interface, not a network contract. `simulation/hardware.py` implements it
now. A Raspberry Pi adapter that talks to the motor ESP32 would implement the same class later.

Conventions (ROS REP-103): metres, seconds, radians; +x forward at heading 0, +y left, heading
counter-clockwise from +x in (-pi, pi].
"""
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Pose:
    x_m: float
    y_m: float
    yaw_rad: float


@dataclass(frozen=True)
class Battery:
    soc_pct: float
    voltage_v: float
    current_a: float | None
    charging: bool


def wrap_angle(angle: float) -> float:
    wrapped = math.remainder(angle, math.tau)
    return math.pi if wrapped == -math.pi else wrapped


class RobotHardware(ABC):
    source: str  # "simulated" or "physical"; stamped on every message

    @abstractmethod
    def read_pose(self) -> Pose: ...

    @abstractmethod
    def read_velocity(self) -> tuple[float, float]:
        """Return (linear m/s, angular rad/s)."""

    @abstractmethod
    def read_battery(self) -> Battery: ...

    @abstractmethod
    def read_distance(self) -> float:
        """Return the distance travelled since start, in metres."""

    @abstractmethod
    def set_velocity(self, linear_mps: float, angular_radps: float) -> None: ...

    @abstractmethod
    def set_motors_enabled(self, enabled: bool) -> None:
        """Disabling must also bring the velocity to zero."""

    @abstractmethod
    def blocked(self) -> str | None:
        """Return why the last motion was refused by the platform, or None."""

    def stop(self) -> None:
        self.set_velocity(0.0, 0.0)
