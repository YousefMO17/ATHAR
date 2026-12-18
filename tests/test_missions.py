"""Waypoint missions (ATH-105): executed by the robot itself, in exactly the order given."""
import json
import math
import uuid

import pytest

from communication.contracts import validate
from robotics.mission import MissionError, WaypointMission
from robotics.motion import ARRIVAL_TOLERANCE_M
from tests.test_robot_agent import Rig

FIVE = {"A": (1, 1), "B": (2, -1), "C": (-1, 2), "D": (0, -2), "E": (3, 1)}


def wp(waypoint_id, x, y, speed=None):
    point = {"waypoint_id": waypoint_id, "x_m": x, "y_m": y}
    if speed is not None:
        point["speed_mps"] = speed
    return point


def route(*ids):
    return [wp(i, *FIVE[i]) for i in ids]


def start(rig, points, replace=False):
    plan = str(uuid.uuid4())
    message = rig.send("MISSION_START", plan_id=plan, waypoints=points, replace=replace)
    return plan, message


def mission(rig):
    reports = [m for m in rig.transport.sent if m["type"] == "sim.mission"]
    return reports[-1]["payload"]["mission"] if reports else None


def statuses(rig):
    return {w["waypoint_id"]: w["status"] for w in mission(rig)["waypoints"]}


def reached_order(rig):
    reached = [w for w in mission(rig)["waypoints"] if w["status"] == "reached"]
    return [w["waypoint_id"] for w in sorted(reached, key=lambda w: w["at_s"])]


def pose(rig):
    return rig.hw.x, rig.hw.y


def near(rig, point, tolerance=ARRIVAL_TOLERANCE_M):
    return math.dist(pose(rig), point) <= tolerance + 1e-9


def run_until(rig, condition, limit_s=120):
    for _ in range(int(limit_s / 0.5)):
        if condition():
            return
        rig.run(0.5)
    raise AssertionError("condition not reached in simulated time")


def watch_arrivals(rig, points, limit_s=120):
    """Step tick by tick and note which waypoint the robot is physically at, in time order."""
    seen = []
    for _ in range(int(limit_s / rig.worker.config.dt_s)):
        rig.run(rig.worker.config.dt_s)
        for waypoint_id, xy in points.items():
            if near(rig, xy) and (not seen or seen[-1] != waypoint_id):
                seen.append(waypoint_id)
        if mission(rig)["state"] != "RUNNING":
            return seen
    raise AssertionError("mission did not finish")


@pytest.fixture
def rig():
    return Rig(setup={"x_m": 0, "y_m": 0, "target_speed_mps": 0.8})


# ---- 1, 2, 12, 16: five waypoints, in order, then a clean finish ---------
def test_five_waypoints_are_visited_in_the_given_order(rig):
    plan, message = start(rig, route("A", "B", "C", "D", "E"))
    assert rig.acks(message) == [("accepted", None), ("completed", None)]
    assert mission(rig)["active_waypoint_id"] == "A"
    physical = watch_arrivals(rig, FIVE)
    report = mission(rig)
    assert report["state"] == "COMPLETED" and report["plan_id"] == plan
    assert reached_order(rig) == ["A", "B", "C", "D", "E"]
    # The robot really drove there, one point after the other, and never skipped ahead.
    assert physical == ["A", "B", "C", "D", "E"]
    assert near(rig, FIVE["E"])
    assert report["progress"] == {"total": 5, "done": 5, "remaining": 0, "reached": 5}
    legs = [(0, 0), *FIVE.values()]
    straight = sum(math.dist(a, b) for a, b in zip(legs, legs[1:]))
    # Each stop may end up to the tolerance early, shortening the legs on both sides of it.
    assert straight - 10 * ARRIVAL_TOLERANCE_M <= report["distance_m"] <= straight * 1.1
    assert rig.events().count("MISSION_COMPLETED") == 1
    stopped = pose(rig)
    rig.run(3)
    assert pose(rig) == stopped and rig.worker.agent.movement == "stationary"
    assert all(not validate(m) for m in rig.transport.sent)


def test_single_waypoint_stops_within_the_arrival_tolerance(rig):
    start(rig, [wp("P", 2.5, -1.25)])
    run_until(rig, lambda: mission(rig)["state"] == "COMPLETED")
    assert math.dist(pose(rig), (2.5, -1.25)) <= ARRIVAL_TOLERANCE_M


# ---- 3: an explicit order is followed exactly ----------------------------
def test_reordered_waypoints_follow_the_new_order(rig):
    start(rig, route("C", "A", "E", "B", "D"))
    physical = watch_arrivals(rig, FIVE)
    assert reached_order(rig) == ["C", "A", "E", "B", "D"]
    assert physical == ["C", "A", "E", "B", "D"]


# ---- 4, 15: no silent replacement, defined manual override ---------------
def test_a_running_mission_is_never_replaced_silently(rig):
    start(rig, route("A", "B"))
    rig.run(1)
    go = rig.send("GO_TO", x_m=-3, y_m=-3)
    assert rig.acks(go) == [("rejected", "unsafe_state")]
    _, second = start(rig, route("C"))
    assert rig.acks(second) == [("rejected", "unsafe_state")]
    assert mission(rig)["active_waypoint_id"] == "A" and mission(rig)["state"] == "RUNNING"
    plan, replacing = start(rig, route("C"), replace=True)
    assert rig.acks(replacing) == [("accepted", None), ("completed", None)]
    old = [m["payload"]["mission"] for m in rig.transport.sent
           if m["type"] == "sim.mission" and m["payload"]["mission"]
           and m["payload"]["mission"]["plan_id"] != plan][-1]
    assert old["state"] == "CANCELLED" and old["reason"] == "replaced by a new mission"
    assert mission(rig)["active_waypoint_id"] == "C"


def test_manual_driving_needs_a_paused_mission(rig):
    plan, _ = start(rig, route("E"))
    rig.run(1)
    assert rig.acks(rig.send("MOVE", direction="left", lease_s=1)) == [("rejected", "unsafe_state")]
    rig.send("MISSION_PAUSE", plan_id=plan)
    move = rig.send("MOVE", direction="backward", lease_s=1)
    assert rig.acks(move)[:2] == [("accepted", None), ("executing", None)]
    resume = rig.send("MISSION_RESUME", plan_id=plan)
    assert rig.acks(resume) == [("rejected", "unsafe_state")]  # one controller at a time
    before = pose(rig)
    rig.run(1.5)
    assert pose(rig) != before and mission(rig)["state"] == "PAUSED"
    assert rig.acks(rig.send("MISSION_RESUME", plan_id=plan))[0] == ("accepted", None)
    run_until(rig, lambda: mission(rig)["state"] == "COMPLETED")
    assert near(rig, FIVE["E"])


def test_a_movement_in_progress_is_replaced_only_deliberately(rig):
    go = rig.send("GO_TO", x_m=-5, y_m=0)
    _, refused = start(rig, route("A"))
    assert rig.acks(refused) == [("rejected", "unsafe_state")]
    start(rig, route("A"), replace=True)
    assert rig.acks(go)[-1] == ("cancelled", "superseded")


# ---- 6, 7, 8 ---------------------------------------------------------------
def test_pause_freezes_and_resume_continues(rig):
    plan, _ = start(rig, route("A", "B", "C"))
    rig.run(2)
    rig.send("MISSION_PAUSE", plan_id=plan)
    held = pose(rig)
    rig.run(3)
    assert pose(rig) == held and mission(rig)["state"] == "PAUSED"
    assert rig.worker.agent.movement == "stationary"
    rig.send("MISSION_RESUME", plan_id=plan)
    run_until(rig, lambda: mission(rig)["state"] == "COMPLETED")
    assert reached_order(rig) == ["A", "B", "C"]


def test_cancel_stops_the_robot_and_keeps_history(rig):
    plan, _ = start(rig, route("A", "B", "C"))
    run_until(rig, lambda: statuses(rig)["A"] == "reached")
    rig.send("MISSION_CANCEL", plan_id=plan)
    held = pose(rig)
    rig.run(3)
    assert pose(rig) == held
    assert mission(rig)["state"] == "CANCELLED"
    assert statuses(rig) == {"A": "reached", "B": "cancelled", "C": "cancelled"}
    assert "MISSION_CANCELLED" in rig.events()
    again = rig.send("MISSION_RESUME", plan_id=plan)
    assert rig.acks(again) == [("rejected", "unsafe_state")]
    rig.send("MISSION_CLEAR", plan_id=plan)
    assert mission(rig) is None


def test_skip_needs_the_active_waypoint_and_moves_on(rig):
    plan, _ = start(rig, route("A", "B", "C"))
    rig.run(1)
    wrong = rig.send("MISSION_SKIP", plan_id=plan, waypoint_id="B")
    assert rig.acks(wrong) == [("rejected", "unsafe_state")]
    rig.send("MISSION_SKIP", plan_id=plan, waypoint_id="A")
    assert statuses(rig) == {"A": "skipped", "B": "active", "C": "pending"}
    physical = watch_arrivals(rig, {k: FIVE[k] for k in "ABC"})
    assert physical == ["B", "C"]
    assert mission(rig)["state"] == "COMPLETED" and mission(rig)["progress"]["reached"] == 2


# ---- 9, 10: editing the queue during execution -----------------------------
def test_append_and_reorder_pending_waypoints(rig):
    plan, _ = start(rig, route("A", "B", "C"))
    rig.run(1)
    update = rig.send("MISSION_UPDATE", plan_id=plan, pending=[*route("C", "B"), wp("F", -2, -1)])
    assert rig.acks(update) == [("accepted", None), ("completed", None)]
    assert mission(rig)["active_waypoint_id"] == "A"  # the active target is not touched
    run_until(rig, lambda: mission(rig)["state"] == "COMPLETED")
    assert reached_order(rig) == ["A", "C", "B", "F"]
    assert near(rig, (-2, -1))


def test_started_waypoints_cannot_be_rewritten(rig):
    plan, _ = start(rig, route("A", "B", "C"))
    run_until(rig, lambda: statuses(rig)["A"] == "reached")
    for pending in ([wp("A", 5, 5), *route("C")], [wp("B", 0, 0), *route("C")]):  # reached, active
        update = rig.send("MISSION_UPDATE", plan_id=plan, pending=pending)
        assert rig.acks(update) == [("rejected", "unsafe_state")]
    removing = rig.send("MISSION_UPDATE", plan_id=plan, pending=[])
    assert rig.acks(removing)[0] == ("accepted", None)
    assert statuses(rig) == {"A": "reached", "B": "active", "C": "cancelled"}


# ---- 11: invalid input -----------------------------------------------------
@pytest.mark.parametrize("points, reason", [
    ([wp("A", 11, 0)], "invalid"),                    # outside the 20 x 12 m area
    ([wp("A", 0, -6.5)], "invalid"),
    ([wp("A", 1, 1, speed=9)], "invalid"),            # above the robot's speed limit
    ([wp("A", 1, 1), wp("A", 2, 2)], "unsafe_state"),  # duplicate ID
    ([wp("bad id!", 1, 1)], "invalid"),               # schema pattern
    ([], "invalid"),                                  # at least one waypoint
])
def test_invalid_waypoints_are_rejected(rig, points, reason):
    _, message = start(rig, points)
    assert rig.acks(message) == [("rejected", reason)]
    assert mission(rig) is None
    rig.run(1)
    assert pose(rig) == (0, 0)


def test_non_finite_coordinates_are_rejected(rig):
    plan = str(uuid.uuid4())
    message = rig.gs.build("sim.command", {
        "command_id": str(uuid.uuid4()), "target": "R01", "name": "MISSION_START",
        "params": {"plan_id": plan, "replace": False, "waypoints": [wp("A", float("nan"), 0)]}},
        stream="command", session_id=rig.worker.builder.session_id, ttl_ms=2000)
    rig.worker.agent.handle(json.dumps(message).encode())  # Python writes NaN into JSON
    assert rig.acks(message) == [("rejected", "invalid")]


def test_expired_and_old_session_mission_commands_do_nothing(rig):
    for change in ({"ttl_ms": 1, "ts": "2026-01-01T00:00:00.000Z"},
                   {"session_id": str(uuid.uuid4())}):
        message = rig.send("MISSION_START", change=change, plan_id=str(uuid.uuid4()),
                           waypoints=route("A"), replace=False)
        assert rig.acks(message)[0][0] == "rejected"
    rig.run(2)
    assert mission(rig) is None and pose(rig) == (0, 0)


# ---- 13: STOP --------------------------------------------------------------
def test_stop_pauses_the_mission_and_nothing_restarts_it(rig):
    plan, _ = start(rig, route("A", "B"))
    rig.run(1.5)
    stop = rig.send("STOP")
    assert rig.acks(stop)[-1] == ("completed", None)
    held = pose(rig)
    rig.run(5)
    assert pose(rig) == held
    assert mission(rig)["state"] == "PAUSED" and mission(rig)["reason"] == "paused by STOP"
    rig.send("MISSION_RESUME", plan_id=plan)
    run_until(rig, lambda: mission(rig)["state"] == "COMPLETED")


def test_power_off_cancels_the_mission(rig):
    start(rig, route("A", "B"))
    rig.run(1)
    rig.worker.handle({"op": "power", "on": False})
    assert mission(rig)["state"] == "CANCELLED"
    rig.worker.handle({"op": "power", "on": True})
    rig.run(3)
    assert mission(rig)["state"] == "CANCELLED"  # power on never resumes old motion


# ---- the state machine on its own -----------------------------------------
def test_state_machine_refuses_invalid_transitions():
    m = WaypointMission.start(str(uuid.uuid4()), route("A", "B"), 0.0, 0.0)
    with pytest.raises(MissionError):
        m.resume(0)
    m.pause(1, "operator")
    with pytest.raises(MissionError):
        m.pause(1, "again")
    m.cancel(2, "operator")
    for change in (lambda: m.resume(3), lambda: m.cancel(3, "x"), lambda: m.skip("A", 3),
                   lambda: m.replace_pending([], 3), lambda: m.fail(3, "x")):
        with pytest.raises(MissionError):
            change()
    assert m.state == "CANCELLED" and m.finished_at_s == 2


# ---- 5, 14: two robot processes through ATHAR Core ------------------------
def core_mission(core, robot_id):
    return next(r for r in core.snapshot()["robots"] if r["id"] == robot_id)["mission"]


def test_independent_missions_on_both_robots(core):
    jaafar = [wp(f"J{i}", x, y) for i, (x, y) in enumerate([(-2, 3), (0, 4), (2, 3), (3, 1), (1, 0)], 1)]
    sfaroot = [wp(f"S{i}", x, y) for i, (x, y) in enumerate([(-2, -3), (0, -4), (2, -2)], 1)]
    plans = {"R01": str(uuid.uuid4()), "R02": str(uuid.uuid4())}
    for robot_id, points in (("R01", jaafar), ("R02", sfaroot)):
        core.send_command(robot_id, "MISSION_START", {"plan_id": plans[robot_id], "waypoints": points,
                                                      "replace": False})
    core.advance(4)
    assert {r: core_mission(core, r)["state"] for r in plans} == {"R01": "RUNNING", "R02": "RUNNING"}
    # Pausing Jaafar changes nothing for Sfaroot.
    core.send_command("R01", "MISSION_PAUSE", {"plan_id": plans["R01"]})
    core.advance(0.2)
    sfaroot_before = core_mission(core, "R02")["revision"], core_mission(core, "R02")["state"]
    core.advance(3)
    assert core_mission(core, "R01")["state"] == "PAUSED"
    assert core_mission(core, "R02")["state"] == "RUNNING" and core_mission(core, "R02")["revision"] >= sfaroot_before[0]
    core.send_command("R01", "MISSION_RESUME", {"plan_id": plans["R01"]})
    core.advance(60)
    for robot_id, points in (("R01", jaafar), ("R02", sfaroot)):
        report = core_mission(core, robot_id)
        assert report["state"] == "COMPLETED" and report["plan_id"] == plans[robot_id]
        reached = sorted(report["waypoints"], key=lambda w: w["at_s"])
        assert [w["waypoint_id"] for w in reached] == [p["waypoint_id"] for p in points]


def test_stop_all_pauses_both_missions(core):
    for robot_id, y in (("R01", 4), ("R02", -4)):
        core.send_command(robot_id, "MISSION_START", {"plan_id": str(uuid.uuid4()), "replace": False,
                                                      "waypoints": [wp("A", 5, y), wp("B", -5, y)]})
    core.advance(2)
    core.stop_all()
    core.advance(0.2)
    held = [next(r for r in core.snapshot()["robots"] if r["id"] == i)["pose"] for i in ("R01", "R02")]
    core.advance(4)
    assert [next(r for r in core.snapshot()["robots"] if r["id"] == i)["pose"] for i in ("R01", "R02")] == held
    assert [core_mission(core, r)["state"] for r in ("R01", "R02")] == ["PAUSED", "PAUSED"]


def test_mission_scenario_completes_and_replays_identically(core):
    core.new_experiment("waypoint_missions")
    core.advance(60)
    first = {r: core_mission(core, r) for r in ("R01", "R02")}
    assert [first[r]["state"] for r in first] == ["COMPLETED", "COMPLETED"]
    assert [w["waypoint_id"] for w in sorted(first["R01"]["waypoints"], key=lambda w: w["at_s"])] == \
        ["J1", "J2", "J3", "J4", "J5"]
    fingerprints = {r: core.supervisor[r].info["fingerprint"] for r in ("R01", "R02")}
    core.reset()
    core.advance(60)
    assert {r: core.supervisor[r].info["fingerprint"] for r in ("R01", "R02")} == fingerprints
    assert {r: core_mission(core, r)["finished_at_s"] for r in first} == \
        {r: first[r]["finished_at_s"] for r in first}
