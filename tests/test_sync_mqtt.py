"""ATH-303 with real robot processes and a real broker: final sync at docking, offline recovery,
and history that outlives ATHAR Core."""
import json
import sqlite3
import time

import pytest

from backend.broker import BrokerManager
from backend.core import Core
from backend.settings import Deployment, write_json
from tests.test_mqtt import free_port, mqtt_core, wait  # noqa: F401  (fixture)
from tests.test_sortie import PLAN, codes, report, rescue, run  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not BrokerManager.locate(), reason="Mosquitto is not installed")


def folders(core):
    robots = core.deployment.data_dir / "robots"
    return robots / "R02" / "sorties", robots / "R01" / "scout_data"


def sortie_files(folder, sortie_id):
    return sorted(p.name for p in folder.glob(f"{sortie_id}*")) if folder.exists() else []


def one_sortie(core, faults=None):
    if faults:
        core.set_sortie_faults(core.sortie_faults.model_copy(update=faults))
    core.sortie_action("prepare", {"waypoints": PLAN[:1], "auto_deploy": True})
    core.sortie_action("wake")
    run(core, lambda r: r.get("state") == "COOPERATING")
    return report(core)["sortie_id"]


def test_docking_syncs_every_sortie_file_verified_and_keeps_the_source(rescue):
    core = rescue()
    sortie_id = one_sortie(core)
    final = run(core, lambda r: r.get("state") == "DOCKED_OFF")
    scout, jaafar = folders(core)
    names = sortie_files(scout, sortie_id)
    assert names == [f"{sortie_id}.events.jsonl", f"{sortie_id}.json", f"{sortie_id}.track.csv"]
    assert sortie_files(jaafar, sortie_id) == names
    for name in names:  # identical bytes; Sfaroot still has its own copy
        assert (jaafar / name).read_bytes() == (scout / name).read_bytes()
    assert final["sync"]["phase"] == "complete" and final["sync"]["required_verified"] == 3
    track = (jaafar / f"{sortie_id}.track.csv").read_text(encoding="utf-8").splitlines()
    assert track[0].startswith("sim_time_s") and len(track) > 5 and track[1].endswith(",simulated")
    events = [json.loads(line)["payload"]["code"] for line in (jaafar / f"{sortie_id}.events.jsonl").open()]
    assert "SCOUT_HALTING" not in events or events.index("SCOUT_HALTING") == len(events) - 1
    statuses = [m for m in core.messages_after(0, 2000) if m["type"] == "sync.status"]
    assert statuses and statuses[-1]["source"] == "R01"
    assert "SCOUT_SYNC_COMPLETE" in codes(core)


def test_a_corrupted_copy_is_detected_and_sent_again(rescue):
    core = rescue()
    sortie_id = one_sortie(core, {"sync_corrupt": True})
    final = run(core, lambda r: r.get("state") == "DOCKED_OFF")
    assert final["sync"]["mismatches"] >= 3 and final["sync"]["phase"] == "complete"
    scout, jaafar = folders(core)
    for name in sortie_files(scout, sortie_id):
        assert (jaafar / name).read_bytes() == (scout / name).read_bytes()


def test_a_sync_that_cannot_finish_keeps_the_data_and_a_retry_completes_it(rescue):
    core = rescue()
    sortie_id = one_sortie(core, {"sync_stalls": True})
    final = run(core, lambda r: r.get("state") == "SYNC_INCOMPLETE", 300)
    scout, jaafar = folders(core)
    assert "files verified" in final["reason"] and final["lock"] == "engaged"
    assert core.snapshot()["robots"][1]["power"] == "on"  # not shut down on unverified data
    assert len(sortie_files(scout, sortie_id)) == 3 and sortie_files(jaafar, sortie_id) == []
    core.set_sortie_faults(core.sortie_faults.model_copy(update={"sync_stalls": False}))
    core.sortie_action("shutdown")  # the operator's retry: the same files, now delivered
    final = run(core, lambda r: r.get("state") == "DOCKED_OFF")
    assert final["sync"]["phase"] == "complete"
    assert sortie_files(jaafar, sortie_id) == sortie_files(scout, sortie_id)


def test_link_cut_while_exploring_events_and_files_arrive_once(rescue):
    """MVP-02, scaled down: Sfaroot's link is cut during the sortie, then restored."""
    core = rescue()
    sortie_id = one_sortie(core)
    core.set_faults("R02", {"link_down": True})
    wait(lambda: core.presence.get("R02", {}).get("online") is False, core)
    run(core, lambda r: r.get("scout", {}).get("link") == "lost", 20)
    core.set_faults("R02", {})
    wait(lambda: core.presence.get("R02", {}).get("online"), core, timeout_s=15)
    run(core, lambda r: r.get("scout", {}).get("link") == "connected", 20)
    core.sortie_action("recall")  # the mission paused on link loss (D-30); nothing resumes by itself
    run(core, lambda r: r.get("state") == "DOCKED_OFF")
    scout, jaafar = folders(core)
    events = [json.loads(line) for line in (jaafar / f"{sortie_id}.events.jsonl").open()]
    assert [e["payload"]["code"] for e in events].count("LINK_LOST") == 1
    inbox = sqlite3.connect(f"file:{core.deployment.data_dir / 'robots' / 'R01' / 'inbox.sqlite'}?mode=ro", uri=True)
    lost = inbox.execute("SELECT COUNT(*) FROM received WHERE sender='R02' AND body LIKE '%\"LINK_LOST\"%'").fetchone()[0]
    inbox.close()
    assert lost == 1  # exactly once in Jaafar's store, however often it was sent


def test_history_outlives_a_core_restart(tmp_path):
    data_dir = tmp_path / "data"
    write_json(data_dir / "settings.json", {"transport": "mqtt", "start_scenario": "rescue_docked"})
    core = Core(Deployment(data_dir=data_dir, broker_port=free_port()), realtime=False)
    core.start()
    try:
        sortie_id = one_sortie(core)
        run(core, lambda r: r.get("state") == "DOCKED_OFF")
        before = core.history_view()
    finally:
        core.stop()
    again = Core(Deployment(data_dir=data_dir, broker_port=free_port()), realtime=False)
    again.start()
    try:
        after = again.history_view()
        sortie = next(s for s in after["sorties"] if s["sortie_id"] == sortie_id)
        assert sortie["state"] == "DOCKED_OFF" and sortie["sync"]["phase"] == "complete"
        assert {m["plan_id"] for m in before["missions"]} <= {m["plan_id"] for m in after["missions"]}
        assert after["missions"] and after["experiments"]
        assert {m["plan_id"] for m in after["missions"]} <= set(again.network_view()["history"][i]["plan_id"]
                                                                for i in range(len(after["missions"])))
    finally:
        again.stop()


def test_the_ground_station_confirms_jaafars_events(mqtt_core):
    mqtt_core.set_faults("R01", {"link_down": True})  # Jaafar records LINK_LOST while it cannot send it
    wait(lambda: mqtt_core.presence.get("R01", {}).get("online") is False, mqtt_core)
    mqtt_core.set_faults("R01", {})
    outbox = mqtt_core.deployment.data_dir / "robots" / "R01" / "outbox.sqlite"

    def pending():
        db = sqlite3.connect(f"file:{outbox}?mode=ro", uri=True)
        try:
            return db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
        finally:
            db.close()

    def flowing():
        mqtt_core.advance(0.2)
        time.sleep(0.05)
        return True
    wait(lambda: flowing() and mqtt_core.gs_inbox.stats()["stored"] >= 2 and pending() == 0, mqtt_core, timeout_s=20)
    stored = [m["payload"]["code"] for m in mqtt_core.gs_inbox.messages("R01")]
    assert stored.count("LINK_LOST") == 1 and "LINK_RESTORED" in stored
