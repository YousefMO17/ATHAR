"""ATHAR Core with two real robot processes connected over local IPC."""
import json
import os
import time

import pytest

from backend.core import Refused
from backend.registry import RobotRecord
from backend.settings import PreferenceStore, Preferences
from simulation.config import Overrides


def robot(core, robot_id):
    return next(r for r in core.snapshot()["robots"] if r["id"] == robot_id)


def wait_for(condition, timeout_s=5):
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.02)


def final_status(core, command):
    return core.commands[command["id"]]["status"], core.commands[command["id"]]["reason"]


def test_two_independent_processes(core):
    pids = {robot(core, r)["process"]["pid"] for r in ("R01", "R02")}
    assert len(pids) == 2 and os.getpid() not in pids
    sessions = {robot(core, r)["session_id"] for r in ("R01", "R02")}
    assert len(sessions) == 2 and None not in sessions
    assert core.ready


def test_moving_one_robot_leaves_the_other_alone(core):
    before = robot(core, "R02")["pose"]
    go = core.send_command("R01", "GO_TO", {"x_m": 0, "y_m": 1.5})
    assert go["status"] == "submitted"  # only the robot can accept it
    core.advance(2)
    assert robot(core, "R01")["movement"] == "go_to"
    assert robot(core, "R01")["remaining_m"] == pytest.approx(3.0, abs=0.1)
    core.advance(10)
    assert final_status(core, go) == ("completed", None)
    assert [h["status"] for h in core.commands[go["id"]]["history"]] == [
        "submitted", "accepted", "executing", "completed"]
    assert robot(core, "R01")["pose"]["x_m"] == pytest.approx(0, abs=0.06)
    assert robot(core, "R02")["pose"] == before


def test_stop_all_stops_both(core):
    moves = [core.send_command(r, "GO_TO", {"x_m": 6, "y_m": 0}) for r in ("R01", "R02")]
    core.advance(2)
    core.stop_all()
    core.advance(0.2)
    stopped_at = [robot(core, r)["pose"] for r in ("R01", "R02")]
    core.advance(3)
    assert [robot(core, r)["pose"] for r in ("R01", "R02")] == stopped_at
    assert [final_status(core, m) for m in moves] == [("cancelled", "stopped")] * 2


def test_invalid_commands_are_rejected_with_a_reason(core):
    bad = core.send_command("R01", "GO_TO", {"x_m": 1})
    assert (bad["status"], bad["reason"], bad["decided_by"]) == ("rejected", "invalid", "core")
    outside = core.send_command("R01", "GO_TO", {"x_m": 500, "y_m": 0})
    core.advance(0.1)
    assert final_status(core, outside) == ("rejected", "invalid")
    assert core.commands[outside["id"]]["decided_by"] == "R01"


def test_powered_off_robot_sends_nothing_but_its_process_lives(core):
    core.set_power("R02", False)
    received = core.records["R02"].received
    core.advance(5)
    view = robot(core, "R02")
    assert core.records["R02"].received == received
    assert (view["power"], view["data"], view["process"]["status"]) == ("off", "off", "running")
    refused = core.send_command("R02", "GO_TO", {"x_m": 0, "y_m": 0})
    assert (refused["status"], refused["detail"]) == ("rejected", "robot is powered off")
    old_session = view["session_id"]
    assert core.set_power("R02", True)["status"] == "completed"
    core.advance(1.5)
    assert robot(core, "R02")["state"] == "READY"
    assert robot(core, "R02")["session_id"] != old_session


def test_same_seed_gives_the_same_result(core):
    def play():
        core.new_experiment("replay")
        core.advance(60)
        assert core.run_state == "finished" and core.sim_time == 30
        track = [(s["robot_id"], s["t"], s["x_m"], s["y_m"], s["soc_pct"]) for s in core.samples_after(0)]
        return core.history[0]["fingerprints"], track

    first, second = play(), play()
    # 151 periodic samples each at 5 Hz, plus one per accepted command (4) and finished motion (3).
    assert first == second and len(first[1]) == 2 * 151 + 4 + 3
    scenario = next(s for s in core.scenarios() if s.id == "replay")
    core.new_experiment("replay", scenario.config.model_copy(update={"seed": 43}))
    core.advance(60)
    assert core.history[0]["fingerprints"] != first[0]


def test_step_size_of_the_driver_does_not_change_the_result(core):
    results = []
    for chunk in (1, 7, 600):
        core.new_experiment("replay")
        while core.run_state != "finished":
            core.step(chunk)
        results.append(core.history[0]["fingerprints"])
    assert results[0] == results[1] == results[2]


@pytest.mark.parametrize("scenario,moving", [("stationary", set()), ("both_moving", {"R01", "R02"}),
                                             ("r01_only", {"R01"}), ("r02_only", {"R02"}),
                                             ("r02_off", {"R01"}), ("r01_off", {"R02"}),
                                             ("r02_low_battery", {"R02"}), ("two_targets", {"R01", "R02"}),
                                             ("manual_stop", {"R01"}), ("replay", {"R01", "R02"})])
def test_every_builtin_scenario_runs(core, scenario, moving):
    core.new_experiment(scenario)
    core.advance(30)
    assert {r["id"] for r in core.snapshot()["robots"] if (r["distance_m"] or 0) > 0.5} == moving
    assert core.validation_failures == 0
    assert not [c for c in core.commands.values() if c["status"] in ("failed", "rejected", "submitted")]
    codes = {e["code"] for e in core.events}
    assert ("BATTERY_LOW" in codes) == (scenario == "r02_low_battery")


def test_reset_clears_motion_and_old_data(core):
    go = core.send_command("R01", "GO_TO", {"x_m": 6, "y_m": 0})
    core.advance(3)
    old = core.experiment["id"]
    stale = core.records["R01"].latest["telemetry.pose"]
    core.reset()
    assert final_status(core, go) == ("cancelled", "superseded")
    assert core.experiment["id"] != old and core.sim_time == 0
    samples = core.records["R01"].received
    core.ingest(core.supervisor["R01"], "athar/v1/M-DEV/R01/telemetry/pose", json.dumps(stale).encode())
    assert core.records["R01"].received == samples and core.records["R01"].stale_dropped == 1
    core.advance(3)
    assert robot(core, "R01")["pose"] == {"x_m": -4, "y_m": 1.5, "yaw_rad": 0}


def test_clock_controls(core):
    core.step(3)
    assert core.sim_time == pytest.approx(0.15) and core.run_state == "paused"
    core.run()
    with pytest.raises(Refused):
        core.step()
    core.pause()
    with pytest.raises(Refused):
        core.set_speed(100)


def test_ingest_rejects_bad_messages_and_wrong_identity(core):
    runtime = core.supervisor["R01"]
    good = core.records["R01"].latest["telemetry.pose"]
    route = "athar/v1/M-DEV/R01/telemetry/pose"
    core.ingest(runtime, route, b"{broken")
    core.ingest(runtime, route, json.dumps({**good, "sender_id": "R02"}).encode())
    core.ingest(runtime, "athar/v1/M-DEV/R02/telemetry/pose", json.dumps(good).encode())
    core.ingest(runtime, route, json.dumps({**good, "source": "live"}).encode())
    assert core.validation_failures == 4
    assert [m["valid"] for m in list(core.messages)[-4:]] == [False] * 4


def test_duplicate_runtime_identity_is_refused(core):
    with pytest.raises(RuntimeError, match="already has an active runtime"):
        core.supervisor["R01"].start("M-DEV")


def test_crash_is_detected_contained_and_recoverable(core):
    go = core.send_command("R02", "GO_TO", {"x_m": 5, "y_m": 0})
    core.advance(1)
    core.supervisor["R02"].process.terminate()
    core.supervisor["R02"].process.join()
    core.advance(1)
    view = robot(core, "R02")
    assert (view["process"]["status"], view["power"], view["data"]) == ("failed", "unknown", "unavailable")
    assert final_status(core, go) == ("failed", "execution_error")
    assert not core.ready and core.errors[-1]["code"] == "RUNTIME_FAILED"
    assert core.send_command("R02", "STOP", {})["status"] == "rejected"
    core.send_command("R01", "GO_TO", {"x_m": 5, "y_m": 0})
    core.advance(1)
    assert robot(core, "R01")["distance_m"] > 0
    core.restart_runtime("R02")
    core.advance(1)
    assert robot(core, "R02")["data"] == "fresh" and core.ready


def test_override_is_visible_and_restorable(core):
    core.set_overrides("R01", Overrides(battery_soc_pct=12))
    core.advance(0.2)
    assert robot(core, "R01")["battery"]["soc_pct"] == 12
    assert robot(core, "R01")["overrides"] == {"battery_soc_pct": 12}
    core.set_overrides("R01", Overrides())
    core.advance(0.2)
    assert robot(core, "R01")["battery"]["soc_pct"] > 99


def test_stale_data_is_reported(monkeypatch):
    from types import SimpleNamespace
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr("backend.registry.time.monotonic", lambda: clock.now)
    record = RobotRecord("R01")
    transport = SimpleNamespace(status=lambda: SimpleNamespace(as_dict=dict))
    runtime = SimpleNamespace(running=True, status="running", info={"powered": True}, error=None,
                              restarts=0, transport=transport)
    setup = SimpleNamespace(max_speed_mps=1)
    assert record.view(runtime, setup, 3)["data"] == "unavailable"
    record.ingest({"session_id": "a", "stream_id": "s", "seq": 0, "type": "heartbeat",
                   "source": "simulated", "payload": {}})
    assert record.view(runtime, setup, 3)["data"] == "fresh"
    clock.now += 3.5
    assert record.view(runtime, setup, 3)["data"] == "stale"


def test_recording_and_summary(core):
    core.new_experiment("two_targets")
    meta = core.start_recording()
    with pytest.raises(Refused):
        core.start_recording()
    core.advance(10)
    done = core.stop_recording()
    # 50 periodic samples per robot, plus one when each robot accepts its scripted GO_TO.
    assert done["counts"]["telemetry"] == 2 * (50 + 1)
    assert done["robots"]["R02"]["last_distance_m"] > 1
    rows = "".join(core.recorder.csv(meta["id"], "telemetry", "R02")).splitlines()
    assert rows[0].startswith("experiment_id,robot_id,source,sim_time_s") and len(rows) == 1 + 51
    assert all(",R02,simulated," in row for row in rows[1:])
    with pytest.raises(KeyError):
        core.recorder.csv("../../secret", "telemetry")


def test_recording_stops_at_its_size_limit(core):
    core.recorder.start(core.experiment, 1)
    core.recorder._max_bytes = 5000
    core.advance(5)
    assert core.recorder.active is None
    assert core.recorder.list()[0]["stop_reason"] == "size limit reached"


def test_preferences_are_validated_and_survive_a_bad_file(deployment):
    store = PreferenceStore(deployment.data_dir / "settings.json")
    store.save(Preferences(default_speed=2))
    assert store.load()[0].default_speed == 2
    (deployment.data_dir / "settings.json").write_text("{", encoding="utf-8")
    preferences, warning = store.load()
    assert preferences == Preferences() and warning


def test_custom_scenario_round_trip(core):
    config = core.scenarios()[0].config
    saved = core.save_scenario("My test", "", config)
    assert [s.id for s in core.scenarios() if not s.builtin] == [saved.id]
    core.new_experiment(saved.id)
    core.delete_scenario(saved.id)
    with pytest.raises(KeyError):
        core.delete_scenario("stationary")
