"""ATH-402: Exploration History is persistent, survives a Core restart and exports to CSV and JSON."""
import csv
import io

import pytest

from backend.broker import BrokerManager
from backend.core import Core
from backend.history import CSV_COLUMNS, HistoryStore
from backend.settings import Deployment, write_json
from tests.test_exploration import run_autonomy, start_when_ready
from tests.test_mqtt import free_port


def test_csv_export_has_fixed_columns_and_flattens_lists(tmp_path):
    store = HistoryStore(tmp_path / "h.sqlite")
    store.put("explorations", "e1", {"exploration_id": "e1", "state": "COMPLETED", "decisions": ["DEPLOY_SCOUT", "COMPLETED"],
                                      "sortie_used": True, "reason": "a, b"})
    rows = list(csv.reader(io.StringIO("".join(store.csv("explorations")))))
    assert rows[0] == CSV_COLUMNS["explorations"]
    row = dict(zip(rows[0], rows[1]))
    assert row["decisions"] == "DEPLOY_SCOUT; COMPLETED" and row["reason"] == "a, b" and row["sortie_used"] == "True"
    assert store.all("explorations")[0]["state"] == "COMPLETED"


@pytest.mark.skipif(not BrokerManager.locate(), reason="Mosquitto is not installed")
def test_an_exploration_is_saved_survives_a_restart_and_exports(tmp_path):
    data_dir = tmp_path / "data"
    write_json(data_dir / "settings.json", {"transport": "mqtt", "start_scenario": "rescue_docked"})
    core = Core(Deployment(data_dir=data_dir, broker_port=free_port()), realtime=False)
    core.start()
    try:
        core.insert_map("synthetic-narrow-passage", "unknown")
        plan_id = start_when_ready(core)["params"]["plan_id"]
        run_autonomy(core, 1500)
        core.advance(1.0)
        with core._lock:
            core._receive()
    finally:
        core.stop()
    from fastapi.testclient import TestClient
    from backend.app import create_app
    with TestClient(create_app(Deployment(data_dir=data_dir, broker_port=free_port()), realtime=False)) as client:
        history = client.get("/api/history").json()
        saved = next(e for e in history["explorations"] if e["exploration_id"] == plan_id)
        assert saved["state"] == "COMPLETED" and saved["sortie_used"] is True and saved["rendezvous_version"] >= 1
        assert saved["coverage_pct_combined"] > saved["coverage_pct_jaafar"]
        assert saved["map_id"] == "synthetic-narrow-passage" and saved["knowledge"] == "unknown"
        rows = list(csv.DictReader(io.StringIO(client.get("/api/history/explorations.csv").text)))
        assert any(r["exploration_id"] == plan_id and r["state"] == "COMPLETED" for r in rows)
        assert any(e["exploration_id"] == plan_id for e in client.get("/api/history/explorations.json").json())
        assert client.get("/api/history/nothing.csv").status_code == 422
