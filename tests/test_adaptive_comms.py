"""ATH-603: token bucket with P0-P4 priorities, the robot's edge engine, and simulated camera frames."""
import time

import pytest

from communication.shaping import FRAME_MAX_AGE_S, PROFILES, LinkShaper, priority_of, profile_at
from robotics.edge import EdgeEngine


def sent_log():
    log = []
    return log, (lambda route, data: log.append(route) or True)


def test_priorities():
    assert [priority_of(t) for t in ("sim.command.ack", "sim.semantic", "telemetry.pose", "sim.buffer", "sim.frame")] \
        == [0, 1, 2, 3, 4]


def test_control_is_sent_even_with_an_empty_bucket_and_a_frame_never_delays_semantics():
    s = LinkShaper("LOW")
    log, publish = sent_log()
    s.drain(0.0, publish)
    s.offer("sim.frame", "frame", b"x" * 4000, 0.0)      # a frame fits LOW, but needs the bucket full
    s.offer("sim.semantic", "semantic", b"x" * 300, 0.0)
    s.offer("sim.command.ack", "ack", b"x" * 200, 0.0)
    s.drain(0.0, publish)
    assert log == ["ack"]                                 # P0 at once, even in debt
    s.drain(0.2, publish)
    assert log == ["ack", "semantic"]                     # semantic before the frame
    for k in range(3, 20):
        s.drain(k * 0.1, publish)
    assert log[-1] == "frame" and s.stats[1].max_wait_s <= 0.2


def test_only_the_newest_frame_waits_and_an_old_one_is_obsolete():
    s = LinkShaper("LOW")
    log, publish = sent_log()
    s.offer("sim.frame", "f1", b"x" * 100, 0.0)
    s.offer("sim.frame", "f2", b"x" * 100, 0.5)
    assert s.stats[4].dropped_obsolete == 1 and len(s.queues[4]) == 1
    s.tokens, s.last = -1e9, 0.5  # a link with no capacity left for a long time
    s.drain(0.5 + FRAME_MAX_AGE_S + 0.1, publish)
    assert s.stats[4].dropped_obsolete == 2 and log == []


def test_a_frame_larger_than_the_link_is_dropped_not_queued_forever():
    s = LinkShaper("LOW")
    s.offer("sim.frame", "big", b"x" * (PROFILES["LOW"] * 2), 0.0)
    s.drain(1.0, sent_log()[1])
    assert s.stats[4].dropped_obsolete == 1 and not s.queues[4]


def test_telemetry_keeps_only_the_latest_and_frames_do_not_survive_a_lost_link():
    s = LinkShaper("LOW")
    for k in range(5):
        s.offer("telemetry.pose", "pose", b"x" * 50, k * 0.1)
    assert len(s.queues[2]) == 1 and s.stats[2].coalesced == 4
    s.offer("sim.frame", "f", b"x" * 100, 0.0)
    s.link_lost()
    assert not s.queues[4] and s.stats[4].dropped_obsolete == 1


def test_auto_walks_the_capacity_cycle_in_simulated_time():
    assert [profile_at("AUTO", t) for t in (0, 61, 121, 181, 221)] == ["HIGH", "MEDIUM", "LOW", "MEDIUM", "HIGH"]
    assert profile_at("LOW", 999) == "LOW"


def view(dropped=0, sent=0, wait=0.0, p2_wait=0.0, queued=0):
    c = {"queued": 0, "sent": 0, "sent_bytes": 0, "dropped_obsolete": 0, "dropped_overflow": 0, "coalesced": 0,
         "last_wait_s": 0.0, "max_wait_s": 0.0}
    return {"classes": {"P0": c, "P1": c, "P2": {**c, "queued": queued, "last_wait_s": p2_wait}, "P3": c,
                        "P4": {**c, "dropped_obsolete": dropped, "sent": sent, "last_wait_s": wait}}}


def test_edge_steps_down_at_once_up_slowly_and_backs_off_after_a_failed_upgrade():
    e = EdgeEngine(0.0)
    e.update(1.0, view(dropped=1))
    assert e.mode == "MEDIUM" and "obsolete" in e.decisions[-1]["reason"]
    e.update(2.0, view(dropped=2))
    assert e.mode == "LOW"
    e.update(10.0, view(dropped=2))
    assert e.mode == "LOW"                      # not yet: hysteresis
    e.update(17.0, view(dropped=2))
    assert e.mode == "MEDIUM"                   # 15 s clean
    e.update(18.0, view(dropped=3))
    assert e.mode == "LOW" and e.up_after == 30.0  # the upgrade failed quickly: wait twice as long
    e.update(40.0, view(dropped=3))
    assert e.mode == "LOW"
    e.update(48.5, view(dropped=3))
    assert e.mode == "MEDIUM"
    assert e.frame_due(48.5)["size"] == (320, 240) and e.frame_due(49.0) is None


# ---- real robot processes over MQTT ----------------------------------------------------------
from backend.broker import BrokerManager  # noqa: E402
from tests.test_exploration import start_when_ready  # noqa: E402
from tests.test_sortie import rescue  # noqa: E402,F401

needs_broker = pytest.mark.skipif(not BrokerManager.locate(), reason="Mosquitto is not installed")


def run(core, seconds):
    for _ in range(int(seconds)):
        core.advance(1.0)
        time.sleep(0.02)
        with core._lock:
            core._receive()


@needs_broker
def test_high_to_low_the_robot_steps_media_down_and_semantics_keep_flowing(rescue):
    core = rescue()
    core.insert_map("synthetic-apartment-a01", "unknown")
    start_when_ready(core, deploy_scout=False)
    core.set_link_profile("HIGH")
    run(core, 20)
    jpeg = core.frame("R01")
    assert jpeg and jpeg[:2] == b"\xff\xd8"                      # a real JPEG from the robot
    assert core.comms_view()["robots"]["R01"]["edge"]["mode"] == "HIGH"
    core.set_link_profile("LOW")
    run(core, 40)
    edge = core.comms_view()["robots"]["R01"]["edge"]
    assert edge["mode"] == "LOW" and edge["shaper"]["in_force"] == "LOW"
    assert any(d["to"] == "MEDIUM" for d in edge["decisions"]) and any(d["to"] == "LOW" for d in edge["decisions"])
    assert edge["shaper"]["classes"]["P0"]["max_wait_s"] <= 0.1
    assert edge["shaper"]["classes"]["P1"]["max_wait_s"] <= 1.0   # semantics never wait behind media
    # no frame in the log carries image data: Core keeps one JPEG per robot
    assert all("bytes of JPEG" in m["message"]["payload"]["data"] for m in core.messages if m["type"] == "sim.frame")


@needs_broker
def test_frames_lost_to_a_cut_link_are_never_replayed(rescue):
    core = rescue()
    core.insert_map("synthetic-apartment-a01", "known")
    run(core, 3)
    core.set_link_profile("HIGH")
    run(core, 5)
    core.set_faults("R01", {"link_down": True})
    run(core, 10)
    before = core.frame_stats["R01"]["frames"]
    core.set_faults("R01", {"link_down": False})
    run(core, 10)
    assert core.frame_stats["R01"]["frames"] > before
    assert core.frames["R01"]["meta"]["age_on_arrival_s"] <= FRAME_MAX_AGE_S
