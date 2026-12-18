"""Simulated robot body: planar kinematics, linear battery drain and virtual sensor faults."""
import math
import random

from robotics.hardware import Battery, Pose, RobotHardware, wrap_angle
from simulation.config import Overrides, SimConfig


class SimulatedHardware(RobotHardware):
    source = "simulated"

    def __init__(self, config: SimConfig, robot_id: str, world=None):
        setup = config.robots[robot_id]
        self._config = config
        self.world = world  # simulation.world.World: ground truth for collision and sensing only
        self.radius = config.radius(robot_id)
        self.carried = False  # a docked scout rides inside Jaafar and cannot hit anything
        self._random = random.Random(f"{config.seed}:{robot_id}")
        self.x, self.y = setup.x_m, setup.y_m
        self.yaw = wrap_angle(math.radians(setup.heading_deg))
        self.soc = setup.battery_pct
        self.distance = 0.0
        self.overrides = Overrides()
        self._v = self._w = 0.0
        self._motors = False
        self._blocked: str | None = None
        self._noise = (0.0, 0.0)

    # ---- simulation only -------------------------------------------------
    def step(self, dt: float) -> None:
        """Advance the true state by one tick.

        x' = x + v dt cos(yaw + w dt / 2),  y' = y + v dt sin(yaw + w dt / 2),  yaw' = yaw + w dt
        """
        self._blocked = None
        mid = self.yaw + self._w * dt / 2
        nx, ny = self.x + self._v * dt * math.cos(mid), self.y + self._v * dt * math.sin(mid)
        if self._v and not self._config.contains(nx, ny):
            self._blocked = "operating area limit"
            self._v = self._w = 0.0
            nx, ny = self.x, self.y
        elif self._v and self.world and not self.carried and not self.world.fits(nx, ny, self.radius) \
                and self.world.clearance_at(nx, ny) < self.world.clearance_at(self.x, self.y) + 1e-9:
            # moving deeper into a wall or obstacle; moving away from one is always allowed
            self._blocked = "collision: a wall or obstacle is in the way"
            self._v = self._w = 0.0
            nx, ny = self.x, self.y
        moved, turned = abs(self._v) * dt, abs(self._w) * dt
        self.x, self.y, self.yaw = nx, ny, wrap_angle(self.yaw + self._w * dt)
        self.distance += moved
        b = self._config.battery
        drain = b.idle_pct_per_s * dt + b.drive_pct_per_m * moved + b.turn_pct_per_rad * turned
        self.soc = max(0.0, self.soc - drain)
        if std := self._config.position_noise_m:
            self._noise = (self._random.gauss(0, std), self._random.gauss(0, std))

    # ---- RobotHardware ---------------------------------------------------
    def read_pose(self) -> Pose:
        o = self.overrides
        return Pose(self.x + self._noise[0] + (o.position_bias_x_m or 0),
                    self.y + self._noise[1] + (o.position_bias_y_m or 0),
                    wrap_angle(self.yaw + (o.heading_bias_rad or 0)))

    def read_velocity(self) -> tuple[float, float]:
        return self._v, self._w

    def read_battery(self) -> Battery:
        forced = self.overrides.battery_soc_pct
        soc = self.soc if forced is None else forced
        b = self._config.battery
        voltage = b.empty_voltage_v + (b.full_voltage_v - b.empty_voltage_v) * soc / 100
        return Battery(soc, voltage, None, False)

    def read_distance(self) -> float:
        return self.distance

    def set_velocity(self, linear_mps: float, angular_radps: float) -> None:
        self._v, self._w = (linear_mps, angular_radps) if self._motors else (0.0, 0.0)

    def set_motors_enabled(self, enabled: bool) -> None:
        self._motors = enabled
        if not enabled:
            self._v = self._w = 0.0

    def blocked(self) -> str | None:
        return self._blocked
