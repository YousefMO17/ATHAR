"""ATH-201 against a real Eclipse Mosquitto broker: no mocked MQTT client anywhere in this file.

Each test starts ATHAR's own broker on a free loopback port with generated credentials. The tests are
skipped only where Mosquitto is not installed; CI sets ATHAR_REQUIRE_MOSQUITTO=1 so that a missing
broker fails the run instead of skipping it.
"""
import json
import os
import socket
import time
import uuid

import paho.mqtt.client as paho
import pytest

from backend.broker import BrokerManager, acl_text, port_open
from backend.core import Core, Refused
from backend.settings import Deployment, write_json
from communication.contracts import MessageBuilder, topic
from communication.mqtt import MqttTransport

MOSQUITTO = BrokerManager.locate()
pytestmark = pytest.mark.skipif(not MOSQUITTO and not os.environ.get("ATHAR_REQUIRE_MOSQUITTO"),
                                reason="Mosquitto is not installed")
WAYPOINTS = [{"waypoint_id": "A1", "x_m": 1.0, "y_m": -3.5}, {"waypoint_id": "A2", "x_m": 2.0, "y_m": -3.5}]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def broker(tmp_path):
    manager = BrokerManager(tmp_path, free_port())
    assert manager.start(), manager.detail
    yield manager
    manager.stop()


@pytest.fixture
def mqtt_core(tmp_path):
    data_dir = tmp_path / "data"
    write_json(data_dir / "settings.json", {"transport": "mqtt", "start_scenario": "stationary"})
    core = Core(Deployment(data_dir=data_dir, broker_port=free_port()), realtime=False)
    core.start()
    assert core.transport_name == "mqtt", core.broker_failure
    yield core
    core.stop()


def assign(core, points, timeout_s=8.0):
    """Jaafar's assignment, once Jaafar has heard Sfaroot on the network.

    Over MQTT nothing makes Core wait for the robots' messages (D-34), so right after start a slow
    machine may not yet have delivered Sfaroot's first message to Jaafar. Jaafar then refuses, as it
    should; an operator would retry, and so does this helper, only for that reason."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return core.assign_scout(points)
        except Refused as refusal:
            assert "has not been heard" in str(refusal) and time.monotonic() < deadline, refusal
            core.advance(0.1)
            time.sleep(0.05)


def wait(condition, core=None, timeout_s=8.0):
    deadline = time.monotonic() + timeout_s
    while not (result := condition()):
        assert time.monotonic() < deadline, "condition not met in time"
        if core:
            with core._lock:
                core._receive()
                core._expire_lab()
                core._expire_commands()
        time.sleep(0.02)
    return result


def raw_client(broker, user=None, password=None, client_id=None):
    """A plain paho client, used to act as an intruder or a late subscriber."""
    client = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=client_id or f"t-{uuid.uuid4().hex[:6]}",
                         protocol=paho.MQTTv5)
    result = {}
    client.on_connect = lambda c, u, f, reason, p: result.setdefault("reason", reason)
    if user:
        client.username_pw_set(user, password)
    client.connect("127.0.0.1", broker.port, 5)
    client.loop_start()
    wait(lambda: "reason" in result)
    return client, result["reason"]


def connect(broker, identity, mission="M-T"):
    transport = MqttTransport(broker.settings(identity, mission))
    transport.start()
    assert transport.wait_connected(), transport.status().detail
    return transport


def drain(transport, seconds=0.6):
    items, deadline = [], time.monotonic() + seconds
    while time.monotonic() < deadline:
        if item := transport.receive_item(0.05):
            items.append(item)
    return items


# ---- broker ------------------------------------------------------------------------
def test_broker_listens_on_loopback_only_with_its_own_config(broker):
    assert broker.running and port_open(broker.port)
    config = broker.config_path.read_text()
    assert f"listener {broker.port} 127.0.0.1" in config and "allow_anonymous false" in config
    assert broker.port != 1883  # never the port of a broker installed as a service


def test_passwords_are_stored_hashed_and_never_shown(broker):
    secrets = broker.credentials()
    stored = (broker.folder / "passwords").read_text()
    assert all(password not in stored for password in secrets.values())
    assert all(f"athar-{i.lower()}:$" in stored for i in ("GS", "R01", "R02"))
    assert all(password not in json.dumps(broker.info()) for password in secrets.values())


def test_anonymous_and_wrong_password_are_refused(broker):
    client, reason = raw_client(broker)
    assert reason.is_failure
    client.loop_stop()
    client, reason = raw_client(broker, "athar-r01", "not-the-password")
    assert reason.is_failure
    client.loop_stop()


def test_acl_blocks_what_an_identity_may_not_publish(broker):
    gs, r01, r02 = connect(broker, "GS"), connect(broker, "R01"), connect(broker, "R02")
    drain(gs), drain(r01)
    r02.publish("athar/v1/M-T/R01/command", b'{"x":1}')          # only R01 and GS command
    r02.publish("athar/v1/M-T/R01/telemetry/pose", b'{"x":1}')   # nobody writes under another ID
    assert drain(r01) == []
    assert [i[0] for i in drain(gs) if not i[0].startswith("$SYS")] == []
    r01.publish("athar/v1/M-T/R02/command", b'{"assign":1}')     # Jaafar may assign Sfaroot
    assert [i[:3] for i in drain(r02)] == [("athar/v1/M-T/R02/command", b'{"assign":1}', "R01")]
    for t in (gs, r01, r02):
        t.stop()


def test_commands_are_never_retained_for_late_subscribers(broker):
    gs = connect(broker, "GS")
    gs.publish("athar/v1/M-T/R01/command", b'{"late":1}', expiry_s=2)
    time.sleep(0.2)
    r01 = connect(broker, "R01")
    assert [i for i in drain(r01) if i[0].endswith("/command")] == []
    gs.stop(), r01.stop()


def test_publish_fails_honestly_while_disconnected(broker):
    r01 = connect(broker, "R01")
    broker.stop()
    wait(lambda: not r01.status().connected)
    assert r01.publish("athar/v1/M-T/R01/event", b"{}") is False
    assert r01.status().dropped >= 1
    assert broker.start()
    wait(lambda: r01.status().connected, timeout_s=15)
    assert r01.status().reconnects == 1
    r01.stop()


def test_acl_text_gives_each_robot_only_its_own_topics():
    acl = acl_text()
    r02 = acl.split("user athar-r02")[1]
    assert "topic write athar/v1/+/R02/telemetry/#" in r02
    lines = r02.splitlines()
    assert "topic write athar/v1/+/R01/command" not in lines and "topic read athar/v1/+/R01/command" not in lines


# ---- ATHAR over the broker -----------------------------------------------------------
def test_core_runs_both_robots_through_the_broker(mqtt_core):
    mqtt_core.advance(1.0)
    view = mqtt_core.network_view()
    assert view["active"] == "mqtt" and view["broker"]["state"] == "running"
    assert {c["identity"]: c["connected"] for c in view["clients"]} == {"GS": True, "R01": True, "R02": True}
    # the robots' telemetry reaches Core through the broker; Core does not block for it (D-34)
    wait(lambda: all(r["state"] == "READY" and r["received"] > 0 for r in mqtt_core.snapshot()["robots"]), mqtt_core)
    assert mqtt_core.snapshot()["diagnostics"]["transport"] == "mqtt"
    assert all(m["transport"] == "mqtt" for m in mqtt_core.messages)


def test_command_acknowledged_by_the_robot_over_mqtt(mqtt_core):
    command = mqtt_core.send_command("R01", "GO_TO", {"x_m": -3.0, "y_m": 1.5})
    mqtt_core.advance(0.2)
    wait(lambda: mqtt_core.commands[command["id"]]["status"] in ("executing", "completed"), mqtt_core)
    assert mqtt_core.commands[command["id"]]["decided_by"] == "R01"  # the robot's ACK, not PUBACK
    mqtt_core.advance(3.0)  # the robot's telemetry reaches Core through the broker a moment later
    wait(lambda: mqtt_core.snapshot()["robots"][0]["pose"]["x_m"] > -3.1, mqtt_core)


def test_expired_and_duplicate_commands_over_mqtt(mqtt_core):
    """A command that sat too long is refused; a repeated command ID only repeats the stored ACK."""
    record = mqtt_core.records["R02"]
    gs = mqtt_core.network.client
    builder = MessageBuilder("GS", mqtt_core.preferences.mission_id, source="simulated")
    route = topic(mqtt_core.preferences.mission_id, "R02", "command")
    stale = builder.build("sim.command", {"command_id": str(uuid.uuid4()), "target": "R02", "name": "SET_SPEED",
                                          "params": {"speed_mps": 0.5}},
                          stream="command.R02", session_id=record.session_id, ttl_ms=100)
    stale["ts"] = "2020-01-01T00:00:00.000Z"
    fresh_id = str(uuid.uuid4())
    fresh = builder.build("sim.command", {"command_id": fresh_id, "target": "R02", "name": "SET_SPEED",
                                          "params": {"speed_mps": 0.5}},
                          stream="command.R02", session_id=record.session_id, ttl_ms=2000)
    for message in (stale, fresh, fresh):
        gs.publish(route, json.dumps(message).encode())
    acks = lambda: [m["message"]["payload"] for m in mqtt_core.messages
                    if m["type"] == "sim.command.ack" and m["source"] == "R02"]
    wait(lambda: len(acks()) >= 4, mqtt_core)
    assert acks()[0]["status"] == "rejected" and acks()[0]["reason"] == "expired"
    # accepted and completed once; the duplicate only repeats the stored final ACK
    assert [a["status"] for a in acks() if a["command_id"] == fresh_id] == ["accepted", "completed", "completed"]


def test_communication_lab_measures_real_round_trips(mqtt_core):
    pairs = [("GS", "R01", "ping"), ("GS", "R02", "status"), ("R01", "R02", "ping"),
             ("R02", "R01", "position"), ("R01", "GS", "ping"), ("R02", "R01", "battery")]
    ids = [mqtt_core.lab_request(*pair)["request_id"] for pair in pairs]
    wait(lambda: all(mqtt_core.lab[i]["outcome"] != "pending" for i in ids), mqtt_core)
    for request_id in ids:
        entry = mqtt_core.lab[request_id]
        assert entry["outcome"] == "answered" and entry["rtt_ms"] > 0, entry
    summary = {row["pair"]: row for row in mqtt_core.network_view()["lab_summary"]}
    assert summary["GS→R01"]["answered"] == 1 and summary["R01→R02"]["min_ms"] > 0


def test_lab_request_to_a_powered_off_robot_times_out(mqtt_core):
    mqtt_core.set_power("R02", False)
    entry = mqtt_core.lab_request("R01", "R02", "ping")
    wait(lambda: mqtt_core.lab[entry["request_id"]]["outcome"] != "pending", mqtt_core, timeout_s=10)
    assert mqtt_core.lab[entry["request_id"]]["outcome"] == "timeout"
    assert mqtt_core.lab[entry["request_id"]]["rtt_ms"] is None  # never an invented value


def test_jaafar_assigns_sfaroot_through_the_broker(mqtt_core):
    mqtt_core.advance(0.5)
    sent = assign(mqtt_core, WAYPOINTS)
    mqtt_core.advance(0.5)
    wait(lambda: (mqtt_core.snapshot()["robots"][1]["mission"] or {}).get("plan_id") == sent["plan_id"], mqtt_core)
    peer = [m for m in mqtt_core.messages if m["direction"] == "peer" and m["type"] == "sim.command"]
    assert peer and peer[0]["source"] == "R01" and peer[0]["destination"] == "R02"
    mqtt_core.advance(25)
    wait(lambda: any(e["code"] == "SCOUT_COMPLETED" for e in mqtt_core.events), mqtt_core)
    mission = mqtt_core.snapshot()["robots"][1]["mission"]
    assert mission["state"] == "COMPLETED" and [w["status"] for w in mission["waypoints"]] == ["reached"] * 2


def test_busy_sfaroot_refuses_an_assignment(mqtt_core):
    mqtt_core.advance(0.5)
    mqtt_core.send_command("R02", "MISSION_START", {"plan_id": str(uuid.uuid4()), "replace": False,
                                                    "waypoints": [{"waypoint_id": "S1", "x_m": 5.0, "y_m": -4.0}]})
    mqtt_core.advance(0.5)
    assign(mqtt_core, WAYPOINTS)
    mqtt_core.advance(0.5)
    wait(lambda: any(e["code"] == "SCOUT_REFUSED" for e in mqtt_core.events), mqtt_core)
    assert mqtt_core.snapshot()["robots"][1]["mission"]["waypoints"][0]["waypoint_id"] == "S1"


def test_robot_to_robot_needs_mqtt(core):
    with pytest.raises(Refused):
        core.lab_request("R01", "R02", "ping")
    with pytest.raises(Refused):
        core.assign_scout(WAYPOINTS)


def test_last_will_reports_a_robot_that_vanished(mqtt_core):
    wait(lambda: (mqtt_core.presence.get("R02") or {}).get("online"), mqtt_core)
    mqtt_core.supervisor["R02"].process.kill()  # no clean disconnect, so the broker sends the will
    wait(lambda: mqtt_core.presence.get("R02", {}).get("online") is False, mqtt_core, timeout_s=15)


def test_link_loss_pauses_the_mission_and_nothing_resumes_by_itself(mqtt_core):
    mqtt_core.send_command("R01", "MISSION_START", {"plan_id": str(uuid.uuid4()), "replace": False,
                                                    "waypoints": [{"waypoint_id": "J1", "x_m": 6.0, "y_m": 4.0}]})
    mqtt_core.advance(1.0)
    wait(lambda: (mqtt_core.snapshot()["robots"][0]["mission"] or {}).get("state") == "RUNNING", mqtt_core)
    mqtt_core.broker_control("stop")
    runtime = mqtt_core.supervisor["R01"]
    wait(lambda: runtime.request("status")["transport"]["connected"] is False)
    mqtt_core.broker_control("start")
    wait(lambda: mqtt_core.network.client.status().connected, timeout_s=15)
    wait(lambda: runtime.request("status")["transport"]["connected"], timeout_s=15)
    mqtt_core.advance(1.0)
    wait(lambda: mqtt_core.snapshot()["robots"][0]["mission"]["state"] == "PAUSED", mqtt_core)
    assert "link" in mqtt_core.snapshot()["robots"][0]["mission"]["reason"]
    # Nothing resumes by itself: the link is back, time goes on, the mission stays paused and the
    # robot does not move. (LINK_RESTORED is sent at the moment of reconnection and can reach the
    # broker before GS has subscribed again, so it is not guaranteed to arrive; docs/MQTT.md 12.)
    # Core's last pose may predate the stop (the robot drove on until it noticed the lost link), so
    # take the reference from fresh telemetry received after reconnection.
    seen = mqtt_core.snapshot()["robots"][0]["received"]
    mqtt_core.advance(1.0)
    wait(lambda: mqtt_core.snapshot()["robots"][0]["received"] > seen, mqtt_core)
    paused_at = dict(mqtt_core.snapshot()["robots"][0]["pose"])
    mqtt_core.advance(3.0)
    wait(lambda: mqtt_core.snapshot()["robots"][0]["received"] > 0, mqtt_core)
    robot = mqtt_core.snapshot()["robots"][0]
    assert robot["mission"]["state"] == "PAUSED"
    assert abs(robot["pose"]["x_m"] - paused_at["x_m"]) < 0.05 and abs(robot["pose"]["y_m"] - paused_at["y_m"]) < 0.05


def test_broker_controls_manage_only_athar_own_process(mqtt_core):
    pid = mqtt_core.network.broker.pid
    info = mqtt_core.broker_control("restart")
    assert info["state"] == "running" and info["pid"] != pid and info["owned"]


def test_a_broker_left_by_a_crashed_athar_is_replaced(tmp_path):
    port = free_port()
    crashed = BrokerManager(tmp_path, port)
    assert crashed.start()
    orphan = crashed.process
    crashed.process = None  # ATHAR died without stopping it
    successor = BrokerManager(tmp_path, port)
    try:
        assert successor.start(), successor.detail
        assert orphan.wait(5) is not None and successor.pid != orphan.pid
    finally:
        successor.stop()
        if orphan.poll() is None:
            orphan.kill()


def test_falls_back_to_local_ipc_when_the_port_is_taken(tmp_path):
    with socket.socket() as squatter:
        squatter.bind(("127.0.0.1", 0))
        squatter.listen()
        data_dir = tmp_path / "data"
        write_json(data_dir / "settings.json", {"transport": "mqtt", "start_scenario": "stationary"})
        core = Core(Deployment(data_dir=data_dir, broker_port=squatter.getsockname()[1]), realtime=False)
        core.start()
        try:
            assert core.transport_name == "local-ipc"
            assert core.broker_failure["state"] == "port_in_use"
            assert any(e["code"] == "BROKER_UNAVAILABLE" for e in core.errors)
        finally:
            core.stop()


# ---- network monitoring and fault testing (ATH-103) ------------------------------------
from communication.faults import FaultInjector, FaultSettings  # noqa: E402


def test_fault_injector_is_inactive_by_default_and_seeded():
    sent = []
    injector = FaultInjector(seed=1)
    assert injector.outgoing("t", lambda: sent.append(1)) is True and injector.dropped_out == 0
    injector.configure(FaultSettings(drop_out_pct=30), seed=7)
    first = [injector.outgoing("t", lambda: None) for _ in range(1000)]
    injector.configure(FaultSettings(drop_out_pct=30), seed=7)
    assert first == [injector.outgoing("t", lambda: None) for _ in range(1000)]  # repeatable
    assert 250 < first.count(False) < 350


def test_fault_settings_are_bounded():
    for bad in (FaultSettings(delay_ms=-1), FaultSettings(delay_ms=6000), FaultSettings(drop_in_pct=101)):
        with pytest.raises(ValueError):
            bad.check()


def probe_until(core, link, count, timeout_s=20):
    core.set_probing(True, 0.2)
    def enough():
        with core._lock:
            core.monitor_tick(time.monotonic())
        row = next(r for r in core.network_view()["monitor"]["links"] if r["link"] == link)
        return row if row["probes"] >= count else None
    return wait(enough, core, timeout_s)


def test_probes_give_per_link_statistics(mqtt_core):
    row = probe_until(mqtt_core, "R01→R02", 5)
    assert row["answered"] == row["probes"] and row["unanswered_pct"] == 0
    assert 0 < row["min_ms"] <= row["avg_ms"] <= row["p95_ms"] <= row["max_ms"] and row["jitter_ms"] >= 0


def test_injected_delay_shows_in_the_measured_round_trip(mqtt_core):
    baseline = probe_until(mqtt_core, "GS→R02", 3)["min_ms"]
    mqtt_core.set_faults("R02", {"delay_ms": 200})
    mqtt_core.probes.clear()
    row = probe_until(mqtt_core, "GS→R02", 3)
    # 200 ms on the way in and 200 ms on the way out, both inside R02's client
    assert row["min_ms"] >= 400 > baseline
    assert mqtt_core.supervisor["R02"].request("status")["faults"]["delayed"] > 0


def test_injected_loss_is_counted_as_unanswered_probes_not_invented_times(mqtt_core):
    mqtt_core.set_faults("R02", {"drop_in_pct": 100})
    row = probe_until(mqtt_core, "GS→R02", 3, timeout_s=30)
    assert row["answered"] == 0 and row["unanswered_pct"] == 100 and row["avg_ms"] is None
    assert mqtt_core.supervisor["R02"].request("status")["faults"]["dropped_in"] > 0


def test_a_command_lost_to_injected_loss_is_reported_as_failed(mqtt_core):
    mqtt_core.set_faults("R01", {"drop_in_pct": 100})
    command = mqtt_core.send_command("R01", "SET_SPEED", {"speed_mps": 0.5})
    wait(lambda: mqtt_core.commands[command["id"]]["status"] != "submitted", mqtt_core, timeout_s=10)
    assert mqtt_core.commands[command["id"]]["status"] == "failed"  # never shown as completed


def test_cut_link_pauses_the_mission_and_restore_does_not_resume_it(mqtt_core):
    mqtt_core.send_command("R02", "MISSION_START", {"plan_id": str(uuid.uuid4()), "replace": False,
                                                    "waypoints": [{"waypoint_id": "S1", "x_m": 7.0, "y_m": -4.0}]})
    mqtt_core.advance(1.0)
    wait(lambda: (mqtt_core.snapshot()["robots"][1]["mission"] or {}).get("state") == "RUNNING", mqtt_core)
    mqtt_core.set_faults("R02", {"link_down": True})
    wait(lambda: mqtt_core.presence.get("R02", {}).get("online") is False, mqtt_core)
    assert mqtt_core.send_command("R02", "STOP", {})["status"] == "submitted"  # broker takes it, nobody acts
    mqtt_core.set_faults("R02", {})
    wait(lambda: mqtt_core.presence.get("R02", {}).get("online"), mqtt_core, timeout_s=15)
    mqtt_core.advance(1.0)
    wait(lambda: mqtt_core.snapshot()["robots"][1]["mission"]["state"] == "PAUSED", mqtt_core)
    assert mqtt_core.supervisor["R02"].request("status")["transport"]["reconnects"] == 1


def test_faults_are_cleared_by_a_new_experiment(mqtt_core):
    mqtt_core.set_faults("R01", {"delay_ms": 100, "drop_out_pct": 10})
    mqtt_core.reset()
    assert mqtt_core.supervisor["R01"].request("status")["faults"]["active"] is False


def test_throughput_is_measured_per_robot(mqtt_core):
    for _ in range(3):
        mqtt_core.advance(1.0)
        with mqtt_core._lock:
            mqtt_core._receive()
            mqtt_core._monitor_at = 0
            mqtt_core.monitor_tick(time.monotonic())
        time.sleep(0.3)
    rates = mqtt_core.network_view()["monitor"]["throughput"]
    assert rates and all(rates[-1][r]["messages_per_s"] > 0 for r in ("R01", "R02"))


def test_fault_testing_needs_mqtt(core):
    with pytest.raises(Refused):
        core.set_faults("R01", {"delay_ms": 10})


# ---- owner acceptance fixes: robot-to-robot Communication Lab --------------------------------
def test_repeated_peer_requests_are_all_answered_in_both_directions(mqtt_core):
    """Owner report: R01→R02 and R02→R01 requests showed timeouts although the robots answered.
    One request at a time, as an operator clicks, in every authorised direction and kind."""
    asked = []
    for _ in range(10):
        for source, to, kind in (("R01", "R02", "ping"), ("R02", "R01", "ping"), ("R01", "R02", "battery"),
                                 ("R02", "R01", "battery"), ("R01", "R02", "status"), ("R02", "R01", "notify")):
            entry = mqtt_core.lab_request(source, to, kind, "hello" if kind == "notify" else "")
            wait(lambda: mqtt_core.lab[entry["request_id"]]["outcome"] != "pending", mqtt_core)
            asked.append(mqtt_core.lab[entry["request_id"]])
    failed = [e for e in asked if e["outcome"] != "answered"]
    assert not failed, f"{len(failed)} of {len(asked)} not answered: {failed[:3]}"
    assert all(e["rtt_ms"] > 0 for e in asked)


def test_peer_requests_are_answered_after_fault_testing_lost_messages(mqtt_core):
    """The owner's exact sequence: fault testing dropped some of R01's messages, faults were cleared,
    then Lab requests R01→R02 showed timeouts although R02 answered and R01 reported 'answered'."""
    mqtt_core.set_faults("R01", {"drop_out_pct": 100})
    for _ in range(3):
        mqtt_core.lab_request("R01", "R02", "ping")  # lost on purpose by the injector
    mqtt_core.set_faults("R01", {})
    asked = []
    for source, to in (("R01", "R02"), ("R02", "R01")) * 5:
        entry = mqtt_core.lab_request(source, to, "ping")
        wait(lambda: mqtt_core.lab[entry["request_id"]]["outcome"] != "pending", mqtt_core, timeout_s=10)
        asked.append(mqtt_core.lab[entry["request_id"]])
    assert [e["outcome"] for e in asked] == ["answered"] * len(asked), asked


def test_lab_trace_shows_each_observed_stage_and_where_a_request_stopped(mqtt_core):
    entry = mqtt_core.lab_request("R01", "R02", "ping")
    wait(lambda: mqtt_core.lab[entry["request_id"]]["outcome"] != "pending", mqtt_core)
    stages = [s["stage"] for s in mqtt_core.lab[entry["request_id"]]["trace"]]
    assert stages == ["created", "published", "seen_on_broker", "destination_answered",
                      "response_received", "completed"], stages
    answer = [m for m in mqtt_core.messages if m["type"] == "sim.lab.response"
              and m["message"]["payload"]["request_id"] == entry["request_id"]]
    assert answer[0]["direction"] == "peer" and answer[0]["destination"] == "R01"  # not "GS"
    mqtt_core.set_power("R02", False)
    lost = mqtt_core.lab_request("R01", "R02", "ping")
    wait(lambda: mqtt_core.lab[lost["request_id"]]["outcome"] != "pending", mqtt_core, timeout_s=10)
    done = mqtt_core.lab[lost["request_id"]]
    assert done["outcome"] == "timeout" and done["stopped_at"] == "destination"
    assert "destination_answered" not in [s["stage"] for s in done["trace"]]  # nothing claimed without evidence


# ---- owner acceptance fixes: assignment status and mission history ----------------------------
MAP_POINTS = [{"waypoint_id": f"S{i + 1}", "x_m": x, "y_m": y}
              for i, (x, y) in enumerate([(1.0, -1.0), (2.5, -2.0), (1.5, -3.0)])]


def test_map_made_assignment_is_visited_in_order_and_reported_to_jaafar_and_gs(mqtt_core):
    mqtt_core.advance(0.5)
    sent = assign(mqtt_core, MAP_POINTS)
    record = mqtt_core.mission_history[sent["plan_id"]]
    assert record["status"] == "submitted" and record["coordinator"] == "R01" and record["waypoints"] == 3
    mqtt_core.advance(0.5)
    wait(lambda: record["ack"] == "accepted", mqtt_core)
    mqtt_core.advance(40)
    wait(lambda: record["status"] == "completed", mqtt_core)
    wait(lambda: (record["coordinator_informed"] or {}).get("code") == "SCOUT_COMPLETED", mqtt_core)
    mission = mqtt_core.snapshot()["robots"][1]["mission"]
    reached = [w for w in mission["waypoints"] if w["status"] == "reached"]
    assert [w["waypoint_id"] for w in sorted(reached, key=lambda w: w["at_s"])] == ["S1", "S2", "S3"]
    assert record["reached"] == 3 and record["remaining"] == 0 and record["finished_at"]
    assert mqtt_core.network_view()["history"][0]["plan_id"] == sent["plan_id"]


def test_busy_rejection_and_operator_missions_appear_in_history(mqtt_core):
    mqtt_core.advance(0.5)
    own = str(uuid.uuid4())
    mqtt_core.send_command("R02", "MISSION_START", {"plan_id": own, "replace": False,
                                                    "waypoints": [{"waypoint_id": "S1", "x_m": 5.0, "y_m": -4.0}]})
    mqtt_core.advance(0.5)
    wait(lambda: mqtt_core.mission_history[own]["status"] == "running", mqtt_core)
    assert mqtt_core.mission_history[own]["coordinator"] == "GS"
    refused = mqtt_core.assign_scout(MAP_POINTS)
    mqtt_core.advance(0.5)
    wait(lambda: mqtt_core.mission_history[refused["plan_id"]]["status"] == "rejected", mqtt_core)
    assert mqtt_core.mission_history[refused["plan_id"]]["reason"]  # the robot's reason, not invented
    mqtt_core.stop_all()
    mqtt_core.advance(0.5)
    wait(lambda: mqtt_core.mission_history[own]["status"] in ("paused", "cancelled"), mqtt_core)
