"""Dock physics between the two simulated bodies (ATH-401).

On the real robots these are wires and mechanics: the `WAKE` contact that closes Sfaroot's power rail,
the bay lock, the `PWR_HOLD`, `BOOT_OK` and `HALT_OK` contacts back to Jaafar, Jaafar's bay sensor,
and the plain fact that a locked scout travels with the mother rover. In the simulator the two robots
are separate processes, so ATHAR Core plays that physical layer between them, once per step batch.
Nothing here is a message: both robots still talk to each other only over MQTT.

Each robot process reports, through the simulator-only control channel, its true body pose and the
contacts it drives. This module turns them into what the other robot senses. Simulated failures
(`SortieFaults`) are applied here or passed to the robot that owns them, and are labelled as such.
"""
import math

from robotics.hardware import wrap_angle
from simulation.config import SimConfig, SortieFaults


def bay_pose(r01_body: list[float]) -> tuple[float, float, float]:
    """Where a docked Sfaroot sits: at Jaafar's centre, facing the same way. A placeholder geometry
    until the real bay is designed (hardware TBD)."""
    return r01_body[0], r01_body[1], wrap_angle(r01_body[2])


def in_bay(config: SimConfig, r01_body: list[float] | None, r02_body: list[float] | None) -> bool:
    if not r01_body or not r02_body:
        return False
    x, y, yaw = bay_pose(r01_body)
    s = config.sortie
    return (math.hypot(r02_body[0] - x, r02_body[1] - y) <= s.dock_tolerance_m
            and abs(wrap_angle(r02_body[2] - yaw)) <= math.radians(s.dock_tolerance_deg))


def world(config: SimConfig, faults: SortieFaults, r01: dict, r02: dict) -> tuple[dict, dict]:
    """What each robot senses before the next step batch, from both robots' last reports."""
    jaafar, scout = r01.get("io") or {}, r02.get("io") or {}
    locked = bool(jaafar.get("lock"))
    sensed = in_bay(config, r01.get("body"), r02.get("body")) and not faults.dock_sensor_fails
    to_r01 = {"inputs": {
        "power_good": bool(r02.get("powered")) and bool(scout.get("pwr_hold")),
        "boot_ok": bool(r02.get("powered")) and bool(scout.get("boot_ok")),
        "halt_ok": bool(scout.get("halt_ok")),
        # the lock holds a scout in place, so a locked scout is in the bay; the sensor (and its
        # simulated fault) decide on the way in, before the lock closes
        "in_bay": sensed or locked,
    }}
    to_r02 = {
        "wake": bool(jaafar.get("wake")) and not faults.wake_no_response,
        "cut": bool(jaafar.get("cut")),
        "lock": locked,
        "carry": list(bay_pose(r01["body"])) if locked and r01.get("body") else None,
        "faults": faults.model_dump(),
    }
    return to_r01, to_r02
