"""Built-in scenarios. Scripted commands go through the same path as dashboard commands."""
from pydantic import BaseModel

from simulation.config import RobotSetup, ScriptStep, SimConfig, SortieFaults, SortieSetup


class Scenario(BaseModel):
    id: str
    title: str
    description: str
    config: SimConfig
    builtin: bool = True


def _robots(r01: dict | None = None, r02: dict | None = None) -> dict:
    return {
        "R01": RobotSetup(**{"x_m": -4, "y_m": 1.5, **(r01 or {})}),
        "R02": RobotSetup(**{"x_m": -4, "y_m": -1.5, **(r02 or {})}),
    }


def _step(at_s: float, robot: str, command: str, **params) -> ScriptStep:
    return ScriptStep(at_s=at_s, robot=robot, command=command, params=params)


def _go(at_s: float, robot: str, x: float, y: float) -> ScriptStep:
    return _step(at_s, robot, "GO_TO", x_m=x, y_m=y)


def _mission(at_s: float, robot: str, plan_id: str, *points: tuple[str, float, float]) -> ScriptStep:
    waypoints = [{"waypoint_id": i, "x_m": x, "y_m": y} for i, x, y in points]
    return _step(at_s, robot, "MISSION_START", plan_id=plan_id, waypoints=waypoints, replace=False)


def _scenario(id_: str, title: str, description: str, **config) -> Scenario:
    config.setdefault("robots", _robots())
    return Scenario(id=id_, title=title, description=description, config=SimConfig(**config))


def _rescue(**sortie) -> dict:
    """Operational Rescue: Sfaroot starts locked in Jaafar's bay, powered off (ATH-401)."""
    return {"robots": _robots({"x_m": -6, "y_m": 0}, {"x_m": -6, "y_m": 0, "powered": False}),
            "sortie": SortieSetup(profile="operational_rescue", **sortie)}


SCOUT_PLAN = [{"waypoint_id": "S1", "x_m": -3.5, "y_m": -3.0}, {"waypoint_id": "S2", "x_m": -1.5, "y_m": -4.0},
              {"waypoint_id": "S3", "x_m": -3.0, "y_m": -4.5}]


def _sortie(at_s: float, trigger: str) -> ScriptStep:
    return _step(at_s, "R01", "SCOUT_SORTIE", trigger=trigger, waypoints=SCOUT_PLAN)


BUILTIN = [
    _scenario("rescue_docked", "Operational Rescue: Sfaroot docked in Jaafar",
              "The intended rescue workflow. Jaafar is on; Sfaroot is locked in its bay and powered off. "
              "Prepare a scout mission, wake Sfaroot through Jaafar, deploy, recall.", **_rescue()),
    _scenario("rescue_carry", "Operational Rescue: Jaafar carries Sfaroot",
              "Jaafar drives a route with Sfaroot docked and off: Sfaroot sends nothing and travels in the bay.",
              script=[_go(0.5, "R01", 0, 2), _go(14, "R01", 4, -1)], **_rescue()),
    _scenario("rescue_narrow_passage", "Operational Rescue: narrow passage sortie",
              "Jaafar drives to a passage too narrow for it. A simulated narrow-passage trigger makes Jaafar "
              "wake Sfaroot, deploy it with a prepared three-waypoint mission, recall it when done, dock it, "
              "and let it save its record and shut down.",
              script=[_go(0.5, "R01", -2, -1), _sortie(9, "narrow_passage")], **_rescue()),
    _scenario("rescue_boot_failure", "Operational Rescue: scout fails to boot",
              "Simulated: Sfaroot's controller hangs in BOOTING. Jaafar waits for BOOT_OK, then aborts the "
              "sortie and reports where it failed. Sfaroot stays locked in the bay.",
              script=[_sortie(1, "difficult_area")],
              **_rescue(wake_timeout_s=6, wake_retries=1, faults=SortieFaults(boot_hangs=True))),
    _scenario("rescue_docking_failure", "Operational Rescue: docking not confirmed",
              "Simulated: Jaafar's bay sensor never confirms Sfaroot in place. Sfaroot returns and stops, but "
              "the sortie ends in MECH_FAULT: no false docking and no automatic shutdown.",
              script=[_sortie(1, "difficult_area")],
              **_rescue(recover_timeout_s=20, faults=SortieFaults(dock_sensor_fails=True))),
    _scenario("stationary", "Both robots stationary",
              "Nothing moves until you send a command. Use it for manual driving."),
    _scenario("both_moving", "Both robots moving independently",
              "Jaafar and Sfaroot follow separate routes at different speeds.",
              robots=_robots({"target_speed_mps": 0.8}, {"target_speed_mps": 0.4}),
              script=[_go(0.5, "R01", 5, 4), _go(1, "R02", 3, -4), _go(18, "R01", 6, 0)]),
    _scenario("r01_only", "Jaafar moves, Sfaroot stays",
              "Shows that one robot's motion does not change the other's state.",
              script=[_go(0.5, "R01", 5, 2)]),
    _scenario("r02_only", "Sfaroot moves, Jaafar stays",
              "Same check with the roles exchanged.", script=[_go(0.5, "R02", 5, -2)]),
    _scenario("r02_off", "Sfaroot powered off",
              "The process runs but the virtual robot is off, so it sends no telemetry.",
              robots=_robots(None, {"powered": False}), script=[_go(0.5, "R01", 4, 2)]),
    _scenario("r01_off", "Jaafar powered off",
              "The process runs but the virtual robot is off, so it sends no telemetry.",
              robots=_robots({"powered": False}), script=[_go(0.5, "R02", 4, -2)]),
    _scenario("r02_low_battery", "Sfaroot low battery",
              "Sfaroot starts at 21 % and crosses the 20 % warning while driving.",
              robots=_robots(None, {"battery_pct": 21}), script=[_go(0.5, "R02", 5, -3)]),
    _scenario("two_targets", "Two different Go To targets",
              "Both robots receive targets at the same instant and arrive separately.",
              script=[_go(1, "R01", 2, 4.5), _go(1, "R02", 7, -1)]),
    _scenario("manual_stop", "Manual movement and stop",
              "Scripted manual driving, a turn, then STOP before the last move expires.",
              script=[_step(1, "R01", "MOVE", direction="forward", lease_s=3),
                      _step(5, "R01", "MOVE", direction="left", lease_s=1.5),
                      _step(7, "R01", "MOVE", direction="forward", lease_s=5),
                      _step(9, "R01", "STOP")]),
    _scenario("replay", "Deterministic replay",
              "Seeded sensor noise and a fixed 30 s run. Run it twice: the result fingerprints match.",
              seed=42, duration_s=30, position_noise_m=0.01,
              script=[_go(1, "R01", 4, 3), _go(2, "R02", 5, -3),
                      _step(12, "R02", "STOP"), _go(14, "R02", 0, -4)]),
    _scenario("waypoint_missions", "Two waypoint missions",
              "Jaafar visits five waypoints and Sfaroot three, each in its own order, at the same time.",
              robots=_robots({"target_speed_mps": 0.8}, {"target_speed_mps": 0.6}),
              script=[_mission(0.5, "R01", "0b6f3c52-5d0e-4f43-9a5e-1f2c3d4e5a01",
                               ("J1", -2, 4), ("J2", 2, 4.5), ("J3", 5, 2), ("J4", 2, 0.5), ("J5", 6, -1)),
                      _mission(0.5, "R02", "0b6f3c52-5d0e-4f43-9a5e-1f2c3d4e5a02",
                               ("S1", 0, -4), ("S2", 4, -4.5), ("S3", 7, -2.5))]),
]
