"""HTTP and WebSocket interface with the real engine thread and robot processes."""
import csv
import io
import time

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app


@pytest.fixture
def stopped():
    return []


@pytest.fixture
def client(deployment, stopped):
    with TestClient(create_app(deployment, on_shutdown=lambda: stopped.append(True))) as client:
        yield client


def until(client, condition, timeout_s=8):
    deadline = time.monotonic() + timeout_s
    while True:
        state = client.get("/api/state").json()
        if condition(state):
            return state
        assert time.monotonic() < deadline, state["robots"]
        time.sleep(0.05)


def command(client, robot_id, name, **params):
    return client.post("/api/commands", json={"robot_id": robot_id, "name": name, "params": params})


def test_health_reports_both_runtimes(client):
    health = client.get("/api/health").json()
    assert health["app"] == "athar" and health["ready"]
    assert health["runtimes"] == {"R01": "running", "R02": "running"}


def test_health_tells_whether_the_running_code_is_older_than_the_files(client, monkeypatch):
    code = client.get("/api/health").json()["code"]
    assert code["running"] == code["on_disk"] and not code["stale"]
    import backend.app
    monkeypatch.setattr(backend.app, "code_fingerprint", lambda *_: "changed")
    code = client.get("/api/health").json()["code"]
    assert code["stale"] and code["running"] != "changed"


def test_live_updates_show_a_real_move(client):
    client.post("/api/simulation/run")
    sent = command(client, "R02", "GO_TO", x_m=-3, y_m=-1.5).json()
    assert sent["status"] == "submitted"
    xs = []
    with client.websocket_connect("/api/live") as live:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            update = live.receive_json()
            xs += [s["x_m"] for s in update["samples"] if s["robot_id"] == "R02"]
            status = next(c for c in update["commands"] if c["id"] == sent["id"])["status"]
            if status == "completed":
                break
    assert status == "completed"
    assert xs == sorted(xs) and len(xs) > 8 and xs[-1] == pytest.approx(-3, abs=0.06)
    assert update["robots"][0]["distance_m"] == 0


def test_pause_freezes_time_but_not_heartbeats(client):
    client.post("/api/simulation/run")
    until(client, lambda s: s["simulation"]["time_s"] > 0.3)
    paused = client.post("/api/simulation/pause").json()["time_s"]
    time.sleep(1.5)
    state = client.get("/api/state").json()
    assert state["simulation"]["time_s"] == paused
    assert state["robots"][0]["heartbeat_age_s"] < 1.5 and state["robots"][0]["data"] == "fresh"


def test_simulation_speed_scales_time(client):
    client.put("/api/simulation-speed", json={"speed": 5})
    client.post("/api/simulation/run")
    start = time.monotonic()
    time.sleep(2)
    elapsed = time.monotonic() - start
    simulated = client.post("/api/simulation/pause").json()["time_s"]
    assert 3.5 * elapsed < simulated < 5.5 * elapsed


@pytest.mark.parametrize("body", [
    {"robot_id": "R03", "name": "STOP"},
    {"robot_id": "R01", "name": "FORMAT_DISK"},
    {"robot_id": "R01", "name": "STOP", "extra": 1},
])
def test_unknown_robot_command_or_field_is_refused(client, body):
    assert client.post("/api/commands", json=body).status_code == 422


def test_numbers_that_json_cannot_carry_are_refused(client):
    refused = client.post("/api/commands", headers={"Content-Type": "application/json"}, content=
                          '{"robot_id": "R01", "name": "GO_TO", "params": {"x_m": 1e999, "y_m": 0}}')
    assert refused.status_code == 422
    assert client.get("/api/state").json()["commands"] == []


def test_experiment_configuration_is_validated_and_applied(client):
    scenario = client.get("/api/scenarios").json()[0]
    config = scenario["config"]
    config["robots"]["R01"].update(x_m=2, heading_deg=90, battery_pct=55)
    created = client.post("/api/experiment", json={"scenario_id": scenario["id"], "config": config})
    assert created.status_code == 200
    robot = client.get("/api/robots/R01").json()
    assert robot["pose"]["x_m"] == 2 and robot["battery"]["soc_pct"] == pytest.approx(55, abs=0.1)
    config["robots"]["R01"]["x_m"] = 9999
    assert client.post("/api/experiment", json={"scenario_id": scenario["id"], "config": config}
                       ).status_code == 422
    assert client.post("/api/experiment", json={"scenario_id": "nope"}).status_code == 404


@pytest.mark.parametrize("mode", ["hybrid", "hardware"])
def test_physical_modes_cannot_be_activated(client, mode):
    refused = client.put("/api/modes", json={"mode": mode})
    assert refused.status_code == 409 and "not implemented" in refused.json()["detail"]
    assert client.get("/api/modes").json()["active"] == "simulation"
    assert {r["source"] for r in client.get("/api/state").json()["robots"]} == {"simulated"}


def test_record_and_export_csv(client):
    recording = client.post("/api/recordings/start").json()["id"]
    client.post("/api/simulation/run")
    until(client, lambda s: s["simulation"]["time_s"] > 1)
    client.post("/api/recordings/stop")
    response = client.get(f"/api/recordings/{recording}/telemetry.csv")
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert {r["robot_id"] for r in rows} == {"R01", "R02"} and {r["source"] for r in rows} == {"simulated"}
    only = client.get(f"/api/recordings/{recording}/telemetry.csv?robot=R01").text
    assert {r["robot_id"] for r in csv.DictReader(io.StringIO(only))} == {"R01"}
    assert "SIM_STARTED" in client.get(f"/api/recordings/{recording}/events.csv").text
    assert client.get("/api/recordings/nope/telemetry.csv").status_code == 404


def test_messages_are_real_and_labelled_local_ipc(client):
    client.post("/api/simulation/run")
    command(client, "R01", "STOP")
    until(client, lambda s: any(c["name"] == "STOP" and c["status"] == "completed" for c in s["commands"]))
    messages = client.get("/api/messages").json()
    assert {m["transport"] for m in messages} == {"local-ipc"}
    assert {"out", "in"} == {m["direction"] for m in messages}
    stop = [m for m in messages if m["type"] in ("command", "command.ack")]
    assert len({m["command_id"] for m in stop}) == 1 and len(stop) == 3


def test_requests_from_other_sites_are_refused(client):
    assert client.post("/api/stop-all", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 403


def test_settings_validation(client):
    preferences = client.get("/api/settings").json()["preferences"]
    assert client.put("/api/settings", json={**preferences, "pose_rate_hz": 500}).status_code == 422
    assert client.put("/api/settings", json={**preferences, "area_width_m": 40}).status_code == 200
    assert client.get("/api/scenarios").json()[0]["config"]["area_width_m"] == 40


def test_shutdown_needs_the_right_instance(client, stopped):
    assert client.post("/api/shutdown", json={"instance_id": "other"}).status_code == 409
    assert not stopped
    instance = client.get("/api/health").json()["instance_id"]
    assert client.post("/api/shutdown", json={"instance_id": instance}).status_code == 200
    assert stopped == [True]


def test_unknown_api_path_is_json_404(client):
    assert client.get("/api/nothing").status_code == 404
