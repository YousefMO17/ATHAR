"""Robot logic and kinematics in one process, with an in-memory transport."""
import json
import math
import uuid

import pytest

from communication.contracts import MessageBuilder, validate
from communication.transport import Transport, TransportStatus
from robotics.hardware import Pose, wrap_angle
from robotics.motion import go_to
from simulation.config import RobotSetup, SimConfig
from simulation.robot_process import RobotWorker


class MemoryTransport(Transport):
    name = "memory"

    def __init__(self):
        self.sent, self.inbox = [], []

    def start(self): ...
    def stop(self): ...

    def publish(self, topic, payload, *, droppable=False, **_):
        self.sent.append(json.loads(payload))
        return True

    def receive(self, timeout_s=0.0):
        return self.inbox.pop(0) if self.inbox else None

    def status(self):
        return TransportStatus("memory", True)


class Rig:
    def __init__(self, robot_id="R01", **config):
        setup = config.pop("setup", {})
        self.transport = MemoryTransport()
        self.worker = RobotWorker(robot_id, "M-TEST", self.transport)
        robots = {"R01": RobotSetup(), "R02": RobotSetup()}
        robots[robot_id] = RobotSetup(**setup)
        self.worker.handle({"op": "reset", "config": SimConfig(robots=robots, **config).model_dump()})
        self.gs = MessageBuilder("GS", "M-TEST", "simulated")

    def send(self, name, change=None, **params):
        kind = "command" if name in ("STOP", "DISABLE_MOTORS", "RETURN") else "sim.command"
        message = self.gs.build(
            kind, {"command_id": str(uuid.uuid4()), "target": self.worker.robot_id, "name": name,
                   "params": params}, stream="command",
            session_id=self.worker.builder.session_id, ttl_ms=2000)
        for key, value in (change or {}).items():
            (message["payload"] if key in message["payload"] else message)[key] = value
        self.worker.agent.handle(json.dumps(message).encode())
        return message

    def run(self, seconds):
        self.worker.handle({"op": "step", "commands_sent": 0,
                            "ticks": round(seconds / self.worker.config.dt_s)})

    def acks(self, message):
        wanted = message["payload"]["command_id"]
        return [(m["payload"]["status"], m["payload"]["reason"]) for m in self.transport.sent
                if m["type"].endswith("command.ack") and m["payload"]["command_id"] == wanted]

    def events(self):
        return [m["payload"]["code"] for m in self.transport.sent if m["type"] == "event"]

    @property
    def hw(self):
        return self.worker.hw


def test_forward_and_backward_follow_the_heading():
    rig = Rig(setup={"heading_deg": 90, "target_speed_mps": 0.5})
    rig.send("MOVE", direction="forward", lease_s=2)
    rig.run(3)
    assert (rig.hw.x, rig.hw.y) == (pytest.approx(0, abs=1e-9), pytest.approx(1.0))
    rig.send("MOVE", direction="backward", lease_s=1)
    rig.run(2)
    assert rig.hw.y == pytest.approx(0.5)
    assert rig.hw.distance == pytest.approx(1.5)


@pytest.mark.parametrize("direction,sign", [("left", 1), ("right", -1)])
def test_rotation_is_counter_clockwise_positive_and_in_place(direction, sign):
    rig = Rig(setup={"turn_rate_radps": 1.0})
    rig.send("MOVE", direction=direction, lease_s=1)
    rig.run(2)
    assert rig.hw.yaw == pytest.approx(sign * 1.0)
    assert (rig.hw.x, rig.hw.y) == (0, 0)


def test_turning_while_driving_traces_a_circle():
    rig = Rig()
    rig.hw.set_velocity(0.5, 0.5)
    for _ in range(round(math.tau / 0.5 / 0.05)):
        rig.hw.step(0.05)
    assert math.hypot(rig.hw.x, rig.hw.y) < 0.02
    assert max(rig.hw.distance, 0) == pytest.approx(math.tau, abs=0.05)


def test_manual_lease_expires_and_can_be_renewed():
    rig = Rig()
    move = rig.send("MOVE", direction="forward", lease_s=1)
    rig.run(0.8)
    renewal = rig.send("RENEW_LEASE", move_command_id=move["payload"]["command_id"], lease_s=1)
    assert rig.acks(renewal)[-1] == ("completed", None)
    rig.run(3)
    assert rig.hw.x == pytest.approx(0.9)  # 1.8 s at 0.5 m/s, then motionless
    assert rig.acks(move)[-1] == ("completed", None)
    late = rig.send("RENEW_LEASE", move_command_id=move["payload"]["command_id"], lease_s=1)
    assert rig.acks(late) == [("rejected", "unsafe_state")]


def test_go_to_moves_gradually_and_arrives():
    rig = Rig()
    go = rig.send("GO_TO", x_m=2, y_m=1.5)
    travelled = []
    for _ in range(200):
        before = (rig.hw.x, rig.hw.y)
        rig.run(0.05)
        travelled.append(math.dist(before, (rig.hw.x, rig.hw.y)))
    assert max(travelled) <= 0.5 * 0.05 + 1e-9  # never faster than the target speed
    assert math.dist((rig.hw.x, rig.hw.y), (2, 1.5)) <= 0.05
    assert rig.acks(go) == [("accepted", None), ("executing", None), ("completed", None)]


def test_go_to_controller_turns_first_when_facing_away():
    linear, angular, remaining = go_to(Pose(0, 0, math.pi), (1, 0), 0.5, 1.0)
    assert linear == 0 and abs(angular) == 1.0 and remaining == 1
    assert wrap_angle(3 * math.pi) == pytest.approx(math.pi)


@pytest.mark.parametrize("name,params", [("GO_TO", {"x_m": 5, "y_m": 0}),
                                         ("MOVE", {"direction": "forward", "lease_s": 5})])
def test_stop_cancels_motion(name, params):
    rig = Rig()
    motion = rig.send(name, **params)
    rig.run(1)
    stop = rig.send("STOP")
    x = rig.hw.x
    rig.run(3)
    assert x > 0 and rig.hw.x == x
    assert rig.acks(motion)[-1] == ("cancelled", "stopped")
    assert rig.acks(stop)[-1] == ("completed", None)
    assert rig.worker.agent.target is None


def test_new_motion_replaces_the_old_one():
    rig = Rig()
    first = rig.send("GO_TO", x_m=5, y_m=0)
    rig.send("MOVE", direction="left", lease_s=1)
    assert rig.acks(first)[-1] == ("cancelled", "superseded")


def test_operating_area_is_never_left():
    rig = Rig(area_width_m=4, area_height_m=4, setup={"target_speed_mps": 1})
    move = rig.send("MOVE", direction="forward", lease_s=5)
    rig.run(5)
    assert 1.9 < rig.hw.x <= 2
    assert rig.acks(move)[-1] == ("failed", "execution_error")
    assert "MOTION_BLOCKED" in rig.events()
    rig.send("MOVE", direction="backward", lease_s=1)
    rig.run(1)
    assert rig.hw.x < 1.5


@pytest.mark.parametrize("change,params,reason", [
    ({"session_id": str(uuid.uuid4())}, {}, "wrong_session"),
    ({"ts": "2020-01-01T00:00:00Z"}, {}, "expired"),
    ({"time_basis": "unsynced"}, {}, "clock_unsynced"),
    ({"target": "R02"}, {}, "invalid"),
    ({}, {"x_m": 999}, "invalid"),
    ({}, {"x_m": float("nan")}, "invalid"),
    ({}, {"x_m": "far"}, "invalid"),
])
def test_unsafe_go_to_is_rejected_with_a_reason(change, params, reason):
    rig = Rig()
    message = rig.send("GO_TO", change, **{"x_m": 1, "y_m": 0, **params})
    rig.run(1)
    assert rig.acks(message) == [("rejected", reason)]
    assert (rig.hw.x, rig.hw.y) == (0, 0)


def test_out_of_order_and_duplicate_commands():
    rig = Rig()
    first = rig.send("GO_TO", x_m=1, y_m=0)
    rig.worker.agent.handle(json.dumps(first).encode())
    assert len(rig.acks(first)) == 3  # the stored ACK is repeated, not a second execution
    old = rig.send("GO_TO", {"seq": 0}, x_m=2, y_m=0)
    assert rig.acks(old) == [("rejected", "out_of_order")]


def test_speed_limit_and_unimplemented_contract_commands():
    rig = Rig(setup={"max_speed_mps": 1})
    assert rig.acks(rig.send("SET_SPEED", speed_mps=1.5)) == [("rejected", "invalid")]
    assert rig.acks(rig.send("SET_SPEED", speed_mps=0.8))[-1] == ("completed", None)
    assert rig.worker.agent.speed == 0.8
    assert rig.acks(rig.send("RETURN")) == [("rejected", "unsafe_state")]


def test_disable_motors_needs_a_power_cycle():
    rig = Rig()
    rig.send("DISABLE_MOTORS")
    assert rig.worker.agent.state == "SAFE_STOP"
    assert rig.acks(rig.send("GO_TO", x_m=1, y_m=0)) == [("rejected", "unsafe_state")]


def test_powered_off_robot_is_silent_and_still():
    rig = Rig()
    go = rig.send("GO_TO", x_m=5, y_m=0)
    rig.run(1)
    rig.worker.handle({"op": "power", "on": False})
    assert rig.acks(go)[-1] == ("cancelled", "stopped")
    count, x = len(rig.transport.sent), rig.hw.x
    rig.run(10)
    rig.worker.idle()
    assert len(rig.transport.sent) == count and rig.hw.x == x


def test_power_on_boots_through_self_check_with_a_new_session():
    rig = Rig(setup={"powered": False})
    before = rig.worker.builder.session_id
    rig.worker.handle({"op": "power", "on": True})
    assert rig.acks(rig.send("GO_TO", x_m=1, y_m=0)) == [("rejected", "unsafe_state")]
    rig.run(1.2)
    states = [m["payload"]["state"] for m in rig.transport.sent if m["type"] == "state.robot"]
    assert states == ["BOOTING", "SELF_CHECK", "READY"]
    assert rig.worker.builder.session_id != before


def test_battery_stays_in_bounds_and_empties_safely():
    rig = Rig(setup={"battery_pct": 1}, battery={"drive_pct_per_m": 1})
    rig.send("GO_TO", x_m=9, y_m=0)
    rig.run(20)
    levels = [m["payload"]["soc_pct"] for m in rig.transport.sent if m["type"] == "telemetry.battery"]
    assert levels and all(0 <= level <= 100 for level in levels)
    assert rig.hw.soc == 0 and rig.hw.x < 1.1 and not rig.worker.powered
    assert rig.events() == ["BATTERY_LOW", "BATTERY_EMPTY"]
    with pytest.raises(ValueError, match="empty"):
        rig.worker.handle({"op": "power", "on": True})


def test_sensor_override_changes_the_reading_not_the_truth():
    rig = Rig()
    rig.worker.handle({"op": "override", "values": {"battery_soc_pct": 10, "position_bias_x_m": 1}})
    rig.run(0.2)
    assert rig.hw.soc > 99 and rig.hw.x == 0
    latest = {m["type"]: m["payload"] for m in rig.transport.sent}
    assert latest["telemetry.battery"]["soc_pct"] == 10
    assert latest["telemetry.pose"]["pose"]["x_m"] == 1
    assert latest["sim.status"]["overrides"] == {"battery_soc_pct": 10, "position_bias_x_m": 1}
    assert rig.events() == ["BATTERY_LOW"]


def test_every_message_is_valid_labelled_and_in_sequence():
    rig = Rig("R02")
    rig.send("GO_TO", x_m=1, y_m=1)
    rig.run(6)
    rig.worker.idle()
    next_seq = {}
    for message in rig.transport.sent:
        assert validate(message) == []
        assert (message["sender_id"], message["source"]) == ("R02", "simulated")
        stream = message["stream_id"]
        assert message["seq"] == next_seq.get(stream, 0)
        next_seq[stream] = message["seq"] + 1
    assert {"heartbeat", "state.robot", "telemetry.pose", "telemetry.battery", "sim.status"} <= {
        m["type"] for m in rig.transport.sent}


def test_garbage_is_reported_not_fatal():
    rig = Rig()
    for raw in (b"not json", b"[]", b"{}", b'{"schema_version": []}'):
        rig.worker.agent.handle(raw)
    assert rig.events() == ["INVALID_MESSAGE"] * 4
