"""Validated experiment configuration.

Every physical-looking number here is a simulator placeholder, not a measurement and not a
hardware specification.
"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

RobotId = Literal["R01", "R02"]
ROBOTS: dict[str, dict[str, str]] = {
    "R01": {"name": "Jaafar", "role": "Main rover and mission coordinator"},
    "R02": {"name": "Sfaroot", "role": "Secondary scout rover"},
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class RobotSetup(Strict):
    """Initial condition of one virtual robot."""

    x_m: float = 0.0
    y_m: float = 0.0
    heading_deg: float = Field(0.0, ge=-360, le=360)
    target_speed_mps: float = Field(0.5, gt=0)
    max_speed_mps: float = Field(1.0, gt=0, le=5)
    turn_rate_radps: float = Field(1.0, gt=0, le=6)
    battery_pct: float = Field(100.0, ge=0, le=100)
    powered: bool = True

    @model_validator(mode="after")
    def speed_within_limit(self):
        if self.target_speed_mps > self.max_speed_mps:
            raise ValueError("target_speed_mps is above max_speed_mps")
        return self


class BatteryModel(Strict):
    """Linear drain. Shape chosen for demonstration, not for endurance estimates."""

    idle_pct_per_s: float = Field(0.01, ge=0, le=10)
    drive_pct_per_m: float = Field(0.15, ge=0, le=100)
    turn_pct_per_rad: float = Field(0.02, ge=0, le=100)
    low_pct: float = Field(20.0, ge=0, le=100)
    empty_voltage_v: float = Field(10.0, ge=0, le=100)
    full_voltage_v: float = Field(12.0, gt=0, le=100)


class ScriptStep(Strict):
    """A command issued automatically at a simulated time."""

    at_s: float = Field(ge=0)
    robot: RobotId
    command: Literal["MOVE", "SET_SPEED", "GO_TO", "STOP", "POWER_ON", "POWER_OFF", "MISSION_START"]
    params: dict = {}


class SimConfig(Strict):
    seed: int = Field(1, ge=0, le=2**31 - 1)
    dt_s: float = Field(0.05, ge=0.01, le=0.2)
    duration_s: float | None = Field(None, gt=0, le=86400)
    area_width_m: float = Field(20.0, ge=2, le=500)
    area_height_m: float = Field(12.0, ge=2, le=500)
    pose_rate_hz: float = Field(5.0, ge=0.5, le=20)
    battery_period_s: float = Field(1.0, ge=0.2, le=60)
    position_noise_m: float = Field(0.0, ge=0, le=0.5)
    battery: BatteryModel = BatteryModel()
    robots: dict[RobotId, RobotSetup]
    script: Annotated[list[ScriptStep], Field(max_length=200)] = []

    @model_validator(mode="after")
    def consistent(self):
        if set(self.robots) != set(ROBOTS):
            raise ValueError("robots must contain exactly R01 and R02")
        for robot_id, robot in self.robots.items():
            if not self.contains(robot.x_m, robot.y_m):
                raise ValueError(f"{robot_id} starts outside the operating area")
        if self.pose_rate_hz * self.dt_s > 1:
            raise ValueError("pose_rate_hz is faster than the simulation time step")
        return self

    def contains(self, x_m: float, y_m: float) -> bool:
        return abs(x_m) <= self.area_width_m / 2 and abs(y_m) <= self.area_height_m / 2


class Overrides(Strict):
    """Virtual sensor faults. None means the sensor reports the simulated truth."""

    battery_soc_pct: float | None = Field(None, ge=0, le=100)
    heading_bias_rad: float | None = Field(None, ge=-3.15, le=3.15)
    position_bias_x_m: float | None = Field(None, ge=-50, le=50)
    position_bias_y_m: float | None = Field(None, ge=-50, le=50)
