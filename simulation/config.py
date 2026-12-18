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
    # Disc footprint for collision and planning. An assumption until the chassis is measured;
    # None takes FOOTPRINT_M for the robot.
    radius_m: float | None = Field(None, gt=0.05, le=1.0)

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


Profile = Literal["engineering_lab", "operational_rescue"]
FOOTPRINT_M = {"R01": 0.30, "R02": 0.12}  # assumed radii (simulation), not measured chassis sizes


class EnvironmentSetup(Strict):
    """The indoor environment (ATH-501). None: the open rectangle of earlier milestones."""

    map_id: str | None = Field(None, max_length=120, pattern=r"^[A-Za-z0-9_.-]+$")
    # known: the robots receive the imported map. unknown: only the simulated world and the
    # evaluation see it; each robot maps what its range sensor sees (ATH-502).
    knowledge: Literal["known", "unknown"] = "known"
    safety_margin_m: float = Field(0.05, ge=0, le=0.5)
    # Simulated range sensor (ATH-502). Assumptions, not the specifications of a chosen LiDAR.
    sensor_period_s: float = Field(0.5, ge=0.1, le=5)
    sensor_rays: dict[str, int] = {"R01": 720, "R02": 720}
    sensor_range_m: dict[str, float] = {"R01": 5.0, "R02": 3.5}
    # Simulated camera (ATH-601), forward-looking. Assumptions, not a chosen camera's specifications.
    camera_period_s: float = Field(1.0, ge=0.2, le=10)
    camera_fov_deg: float = Field(90.0, ge=10, le=360)
    camera_range_m: float = Field(4.0, gt=0, le=20)


class SortieFaults(Strict):
    """Simulated failures of the scout sortie (ATH-401). Each one is a simulator switch, labelled as such."""

    wake_no_response: bool = False   # the WAKE pulse does not close Sfaroot's power rail
    boot_hangs: bool = False         # Sfaroot's controller never leaves BOOTING
    mqtt_refused: bool = False       # Sfaroot cannot connect to the broker
    dock_sensor_fails: bool = False  # Jaafar's bay sensor never reports Sfaroot in place
    storage_fails: bool = False      # Sfaroot cannot save its sortie record
    halt_missing: bool = False       # Sfaroot never raises HALT_OK
    sync_corrupt: bool = False       # the first copy of each file reaches Jaafar with one byte changed
    sync_stalls: bool = False        # Sfaroot sends no file data during the final sync


class SortieSetup(Strict):
    """Mother rover and deployable scout (ATH-401, docs/SORTIE_LIFECYCLE.md).

    Durations are simulation placeholders, not hardware figures: the real wake circuit, boot time
    and docking mechanism are not designed yet (ARCHITECTURE section 5, P6)."""

    profile: Profile = "engineering_lab"
    wake_pulse_s: float = Field(0.2, gt=0, le=5)
    boot_s: float = Field(1.0, gt=0, le=60)           # BOOTING: controller start
    self_check_s: float = Field(0.5, gt=0, le=60)     # SELF_CHECK: simulated sensors
    connect_timeout_s: float = Field(10.0, gt=0, le=120)  # wall clock: a real MQTT connection
    wake_timeout_s: float = Field(90.0, gt=0, le=600)  # ARCHITECTURE 4.1 starting points
    wake_retries: int = Field(2, ge=0, le=5)
    prepare_timeout_s: float = Field(60.0, gt=0, le=600)
    deploy_timeout_s: float = Field(60.0, gt=0, le=600)
    recover_timeout_s: float = Field(120.0, gt=0, le=1200)
    secure_timeout_s: float = Field(10.0, gt=0, le=120)
    sync_timeout_s: float = Field(30.0, gt=0, le=600)
    halt_timeout_s: float = Field(60.0, gt=0, le=600)
    deploy_distance_m: float = Field(1.0, gt=0.3, le=5)  # straight out of the rear hatch
    approach_distance_m: float = Field(1.0, gt=0.3, le=5)
    hatch_speed_mps: float = Field(0.2, gt=0, le=1)      # leaving and entering the bay
    dock_tolerance_m: float = Field(0.10, gt=0, le=1)
    dock_tolerance_deg: float = Field(10.0, gt=0, le=45)
    return_when_done: bool = True  # recall automatically once the scout's mission is completed
    faults: SortieFaults = SortieFaults()


class ScriptStep(Strict):
    """A command issued automatically at a simulated time."""

    at_s: float = Field(ge=0)
    robot: RobotId
    command: Literal["MOVE", "SET_SPEED", "GO_TO", "STOP", "POWER_ON", "POWER_OFF", "MISSION_START",
                     "SCOUT_SORTIE"]  # SCOUT_SORTIE: a simulated trigger, Jaafar decides (ATH-401)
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
    sortie: SortieSetup = SortieSetup()
    environment: EnvironmentSetup = EnvironmentSetup()
    script: Annotated[list[ScriptStep], Field(max_length=200)] = []

    @model_validator(mode="after")
    def consistent(self):
        if set(self.robots) != set(ROBOTS):
            raise ValueError("robots must contain exactly R01 and R02")
        for robot_id, robot in self.robots.items():
            if not self.contains(robot.x_m, robot.y_m):
                raise ValueError(f"{robot_id} starts outside the operating area")
        if self.rescue:
            if self.robots["R02"].powered:
                raise ValueError("in Operational Rescue Sfaroot starts docked and powered off")
            for step in self.script:
                if step.robot == "R02" and step.command not in ("STOP",):
                    raise ValueError("in Operational Rescue Sfaroot is reached only through Jaafar's sortie")
        if self.pose_rate_hz * self.dt_s > 1:
            raise ValueError("pose_rate_hz is faster than the simulation time step")
        return self

    def radius(self, robot_id: str) -> float:
        return self.robots[robot_id].radius_m or FOOTPRINT_M[robot_id]

    @property
    def rescue(self) -> bool:
        return self.sortie.profile == "operational_rescue"

    def contains(self, x_m: float, y_m: float) -> bool:
        return abs(x_m) <= self.area_width_m / 2 and abs(y_m) <= self.area_height_m / 2


class Overrides(Strict):
    """Virtual sensor faults. None means the sensor reports the simulated truth."""

    battery_soc_pct: float | None = Field(None, ge=0, le=100)
    heading_bias_rad: float | None = Field(None, ge=-3.15, le=3.15)
    position_bias_x_m: float | None = Field(None, ge=-50, le=50)
    position_bias_y_m: float | None = Field(None, ge=-50, le=50)
