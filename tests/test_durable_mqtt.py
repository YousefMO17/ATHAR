"""ATH-301 over a real broker: Sfaroot's events survive a cut link and a process restart.

Real robot processes, real Mosquitto. What Jaafar stored is read from its own inbox file; what
Sfaroot still holds is read from its outbox file (SQLite allows reading while the robot writes).
"""
import sqlite3
import time

import pytest

from backend.broker import BrokerManager
from tests.test_mqtt import mqtt_core, wait  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not BrokerManager.locate(), reason="Mosquitto is not installed")


def rows(path, query):
    if not path.exists():
        return []
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return db.execute(query).fetchall()
    finally:
        db.close()


def stored_by_jaafar(core, code):
    path = core.deployment.data_dir / "robots" / "R01" / "inbox.sqlite"
    return rows(path, f"SELECT msg_id, replayed FROM received WHERE sender = 'R02' AND body LIKE '%\"{code}\"%'")


def pending_on_sfaroot(core):
    path = core.deployment.data_dir / "robots" / "R02" / "outbox.sqlite"
    return rows(path, "SELECT msg_id, body FROM pending")


def flowing(core):
    core.advance(0.2)
    time.sleep(0.05)
    return core


def test_event_from_a_cut_link_arrives_once_after_reconnection(mqtt_core):
    flowing(mqtt_core)
    mqtt_core.set_faults("R02", {"link_down": True})
    wait(lambda: mqtt_core.presence.get("R02", {}).get("online") is False, mqtt_core)
    wait(lambda: any("LINK_LOST" in body for _, body in pending_on_sfaroot(flowing(mqtt_core))), mqtt_core)
    assert stored_by_jaafar(mqtt_core, "LINK_LOST") == []  # nothing can have crossed a cut link

    mqtt_core.set_faults("R02", {})
    wait(lambda: stored_by_jaafar(flowing(mqtt_core), "LINK_LOST"), mqtt_core, timeout_s=20)
    wait(lambda: not pending_on_sfaroot(flowing(mqtt_core)), mqtt_core, timeout_s=20)  # confirmed, then removed
    for _ in range(10):
        flowing(mqtt_core)
    stored = stored_by_jaafar(mqtt_core, "LINK_LOST")
    assert len(stored) == 1 and stored[0][1] == 1  # exactly once, marked replayed
    shown = [e for e in mqtt_core.snapshot()["events"] if e["code"] == "LINK_LOST" and e["origin"] == "R02"]
    assert len(shown) == 1 and "replayed" in shown[0]["detail"]


def test_unconfirmed_events_survive_a_scout_process_restart(mqtt_core):
    flowing(mqtt_core)
    mqtt_core.set_faults("R02", {"link_down": True})
    wait(lambda: any("LINK_LOST" in body for _, body in pending_on_sfaroot(flowing(mqtt_core))), mqtt_core)
    kept = {msg_id for msg_id, body in pending_on_sfaroot(mqtt_core) if "LINK_LOST" in body}
    old_pid = mqtt_core.supervisor["R02"].request("status")["pid"]

    mqtt_core.restart_runtime("R02")  # the process dies with the event unsent
    assert mqtt_core.supervisor["R02"].request("status")["pid"] != old_pid
    wait(lambda: stored_by_jaafar(flowing(mqtt_core), "LINK_LOST"), mqtt_core, timeout_s=20)
    assert {msg_id for msg_id, _ in stored_by_jaafar(mqtt_core, "LINK_LOST")} == kept
    wait(lambda: not pending_on_sfaroot(flowing(mqtt_core)), mqtt_core, timeout_s=20)


def test_buffer_statistics_reach_the_dashboard(mqtt_core):
    wait(lambda: (flowing(mqtt_core).snapshot()["buffers"]["R02"]["report"] or {}).get("outbox"), mqtt_core)
    buffers = mqtt_core.snapshot()["buffers"]
    assert buffers["R02"]["report"]["outbox"]["persistent"] is True
    wait(lambda: (flowing(mqtt_core).snapshot()["buffers"]["R01"]["report"] or {}).get("inbox"), mqtt_core)


def test_only_jaafar_may_confirm_storage():
    from backend.broker import robot_topics
    r01_write, _ = robot_topics("R01")
    r02_write, r02_read = robot_topics("R02")
    assert "athar/v1/+/R01/sim/store/ack" in r01_write
    assert not any("store/ack" in t for t in r02_write)  # Sfaroot cannot clear its own outbox
    assert "athar/v1/+/R01/sim/store/ack" in r02_read
