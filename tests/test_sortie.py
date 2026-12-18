"""ATH-401 scout sortie with real robot processes and a real Mosquitto broker.

Jaafar's and Sfaroot's own MQTT clients carry every command, acknowledgement and report. The wake
pulse, lock, bay sensor and power contacts are the simulated dock in simulation/dock.py.
"""
import json
import os
import time
import uuid

import pytest

from backend.broker import BrokerManager
from backend.core import Core, Refused
from backend.settings import Deployment, write_json
from tests.test_mqtt import free_port

pytestmark = pytest.mark.skipif(not BrokerManager.locate() and not os.environ.get("ATHAR_REQUIRE_MOSQUITTO"),
                                reason="Mosquitto is not installed")
PLAN = [{"waypoint_id": "S1", "x_m": -8.0, "y_m": -1.5}, {"waypoint_id": "S2", "x_m": -8.5, "y_m": 1.0}]


@pytest.fixture
def rescue(tmp_path):
    """Start a Core in Operational Rescue with the given built-in scenario."""
    cores = []

    def start(scenario="rescue_docked"):
        data_dir = tmp_path / f"data{len(cores)}"
        write_json(data_dir / "settings.json", {"transport": "mqtt", "start_scenario": scenario})
        core = Core(Deployment(data_dir=data_dir, broker_port=free_port()), realtime=False)
        core.start()
        cores.append(core)
        assert core.transport_name == "mqtt", core.broker_failure
        return core
    yield start
    for core in cores:
        core.stop()


def report(core):
    return ((core.snapshot()["sortie"] or {}).get("report")) or {}


def run(core, until, sim_limit_s=150.0):
    """Advance simulated time in small steps, letting messages flow, until `until(report)` holds."""
    t = 0.0
    while t < sim_limit_s:
        core.advance(0.5)
        t += 0.5
        time.sleep(0.03)
        with core._lock:
            core._receive()
        if until(report(core)):
            return report(core)
    raise AssertionError(f"not reached within {sim_limit_s} s; sortie is {report(core).get('state')}: "
                         f"{report(core).get('reason')}")


def codes(core):
    return [e["code"] for e in core.snapshot()["events"]]


def saved_records(core):
    folder = core.deployment.data_dir / "robots" / "R02" / "sorties"
    return sorted(folder.glob("*.json")) if folder.exists() else []


def sortie_action(core, action, params=None, timeout_s=8.0):
    """An operator request, once Jaafar has heard what it needs (D-34: nothing makes Core wait)."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return core.sortie_action(action, params)
        except Refused as refusal:
            if time.monotonic() > deadline or "READY over MQTT" not in str(refusal):
                raise
            core.advance(0.1)
            time.sleep(0.05)


def test_docked_scout_is_expected_offline_and_not_probed(rescue):
    core = rescue()
    run(core, lambda r: r.get("state") == "DOCKED_OFF")
    view = core.snapshot()
    scout = view["robots"][1]
    assert scout["power"] == "off" and scout["expected_off"] and scout["received"] == 0
    client = next(c for c in view["network"]["clients"] if c["identity"] == "R02")
    assert client["expected_off"] and not client["connected"]  # no MQTT connection while off
    links = {l["link"]: l for l in view["network"]["monitor"]["links"]}
    assert "expected" in links["R01→R02"]["not_applicable"]
    with pytest.raises(Refused, match="expected"):
        core.lab_request("R01", "R02", "ping")
    move = core.send_command("R02", "MOVE", {"direction": "forward", "lease_s": 5})
    assert move["status"] == "rejected" and "powered off" in move["detail"]  # never published to a powered-off scout


def test_jaafar_carries_the_docked_scout_and_the_scout_sends_nothing(rescue):
    core = rescue("rescue_carry")
    core.advance(1.0)
    run(core, lambda r: r.get("lock") == "engaged", 5)
    for _ in range(12):
        core.advance(0.5)
        time.sleep(0.03)
    with core._lock:
        core._receive()
    view = core.snapshot()
    jaafar, docked = view["robots"][0]["pose"], view["sortie"]["docked_pose"]
    assert abs(jaafar["x_m"] - (-6.0)) > 0.3  # Jaafar has driven
    assert docked == {"x_m": jaafar["x_m"], "y_m": jaafar["y_m"], "yaw_rad": jaafar["yaw_rad"]}
    assert view["robots"][1]["received"] == 0  # no fake telemetry from a powered-off scout


def test_full_sortie_over_mqtt(rescue):
    core = rescue("rescue_narrow_passage")
    run(core, lambda r: r.get("state") == "WAKING", 20)
    peer = [m for m in core.messages_after(0, 500) if m["direction"] == "peer" and m["destination"] == "R02"]
    assert peer == []  # nothing is sent to Sfaroot before it is awake
    run(core, lambda r: r.get("state") == "COOPERATING")
    assert core.snapshot()["robots"][1]["state"] == "EXPLORING"
    final = run(core, lambda r: r.get("state") == "DOCKED_OFF" and r.get("stages"))
    seen = [s["stage"] for s in final["stages"]]
    assert seen[:6] == ["wake_pulse", "booting", "connecting", "ready", "deploying", "exploring"]
    assert seen[-4:] == ["docked", "saving", "shutting_down", "docked_off"]
    events = codes(core)
    for code in ("WAKE_SIGNAL_SENT", "SCOUT_READY", "SCOUT_DEPLOYED", "SCOUT_MISSION_SENT", "SCOUT_RECALLED",
                 "SCOUT_DOCKED", "SCOUT_DATA_SAVED", "SCOUT_SHUTDOWN_COMPLETED"):
        assert code in events, code
    records = saved_records(core)
    assert len(records) == 1
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert record["source"] == "simulated" and record["mission"]["state"] == "COMPLETED"
    view = core.snapshot()
    assert view["robots"][1]["power"] == "off" and final["lock"] == "engaged" and final["in_bay"]
    assert core.supervisor["R01"].info["sortie"]["state"] == "DOCKED_OFF"


def test_two_sorties_in_a_row_each_save_their_own_record(rescue):
    core = rescue()
    ids = []
    for _ in range(2):
        run(core, lambda r: r.get("state") == "DOCKED_OFF", 10)
        core.sortie_action("prepare", {"waypoints": PLAN, "auto_deploy": True})
        core.sortie_action("wake")
        run(core, lambda r: r.get("state") == "COOPERATING")
        ids.append(report(core)["sortie_id"])
        run(core, lambda r: r.get("state") == "DOCKED_OFF")
    assert len(set(ids)) == 2
    assert sorted(p.stem for p in saved_records(core)) == sorted(ids)


def decided(core, command, timeout_s=8.0):
    """The robot's own answer to a command, which over MQTT arrives after the request returns."""
    deadline = time.monotonic() + timeout_s
    while True:
        with core._lock:
            core._receive()
        found = next(c for c in core.snapshot()["commands"] if c["id"] == command["id"])
        if found["status"] not in ("submitted", "sent") or time.monotonic() > deadline:
            return found
        time.sleep(0.05)


def test_ground_station_cannot_bypass_jaafar(rescue):
    core = rescue()
    core.sortie_action("wake")
    run(core, lambda r: r.get("state") == "PREPARING")
    plan = {"plan_id": str(uuid.uuid4()), "replace": False, "waypoints": PLAN}
    refused = decided(core, core.send_command("R02", "MISSION_START", plan))
    assert refused["status"] == "rejected" and "through Jaafar" in refused["detail"]
    deploy = decided(core, core.send_command("R02", "SCOUT_DEPLOY", {
        "sortie_id": str(uuid.uuid4()), "exit": {"x_m": -7.0, "y_m": 0.0},
        "rendezvous": {"x_m": -6.0, "y_m": 0.0, "yaw_rad": 0.0}}))
    assert deploy["status"] == "rejected" and "only Jaafar" in deploy["detail"]
    move = decided(core, core.send_command("R01", "MOVE", {"direction": "forward", "lease_s": 5}))
    assert move["status"] == "rejected" and "holds its position" in move["detail"]  # D-39
    assert report(core)["state"] == "PREPARING" and report(core)["lock"] == "engaged"


def test_boot_failure_aborts_and_keeps_the_scout_locked(rescue):
    core = rescue("rescue_boot_failure")
    final = run(core, lambda r: r.get("state") == "SORTIE_ABORTED", 60)
    assert "did not finish booting" in final["reason"] and final["lock"] == "engaged"
    assert not [m for m in core.messages_after(0, 500) if m["direction"] == "peer" and m["destination"] == "R02"]


def test_docking_not_confirmed_is_a_fault_not_a_false_dock(rescue):
    core = rescue("rescue_docking_failure")
    final = run(core, lambda r: r.get("state") == "MECH_FAULT", 200)
    assert "bay sensor" in final["reason"] and final["lock"] == "released"
    assert "SCOUT_DOCKED" not in codes(core) and not saved_records(core)
    assert core.snapshot()["robots"][1]["power"] == "on"  # not shut down blindly


def test_failed_save_keeps_the_scout_on_then_a_retry_saves_and_halts(rescue):
    core = rescue()
    core.set_sortie_faults(core.sortie_faults.model_copy(update={"storage_fails": True}))
    core.sortie_action("prepare", {"waypoints": PLAN[:1], "auto_deploy": True})
    core.sortie_action("wake")
    final = run(core, lambda r: r.get("state") == "SYNC_INCOMPLETE")
    assert final["lock"] == "engaged" and core.snapshot()["robots"][1]["power"] == "on"
    assert "SCOUT_DATA_NOT_SAVED" in codes(core) and not saved_records(core)
    core.set_sortie_faults(core.sortie_faults.model_copy(update={"storage_fails": False}))
    core.sortie_action("shutdown")
    run(core, lambda r: r.get("state") == "DOCKED_OFF")
    assert len(saved_records(core)) == 1


def test_missing_halt_ok_is_a_power_fault_and_power_is_cut_only_on_acknowledge(rescue):
    core = rescue()
    core.set_sortie_faults(core.sortie_faults.model_copy(update={"halt_missing": True}))
    core.sortie_action("wake")
    run(core, lambda r: r.get("state") == "PREPARING")
    # no mission: recall is not possible from the bay; close the sortie the normal way
    core.sortie_action("deploy")
    run(core, lambda r: r.get("state") == "COOPERATING")
    core.sortie_action("recall")
    final = run(core, lambda r: r.get("state") == "POWER_FAULT", 200)
    assert "HALT_OK" in final["reason"] and core.snapshot()["robots"][1]["power"] == "on"
    core.sortie_action("acknowledge")
    run(core, lambda r: r.get("state") == "DOCKED_OFF" and not r["scout"]["power_good"], 10)
    assert "SCOUT_POWER_CUT" in codes(core)


def test_recall_while_the_scout_link_is_down_fails_visibly(rescue):
    core = rescue()
    core.sortie_action("wake")
    run(core, lambda r: r.get("state") == "PREPARING")
    core.sortie_action("deploy")
    run(core, lambda r: r.get("state") == "COOPERATING")
    core.set_faults("R02", {"link_down": True})
    run(core, lambda r: r["scout"]["link"] == "lost", 30)
    core.sortie_action("recall")
    final = run(core, lambda r: r.get("state") == "COOPERATING" and "SCOUT_RECALL_FAILED" in codes(core), 30)
    assert final["lock"] == "released"
    assert core.snapshot()["robots"][1]["state"] == "EXPLORING"  # it holds where it was, nothing resumes
