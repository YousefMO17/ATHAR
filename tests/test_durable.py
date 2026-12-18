"""ATH-301 durable outbox and inbox on their own: disk, limits, backoff, confirmation."""
import uuid

from communication.durable import CONFIRM_WAIT_S, Inbox, Outbox


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def event(severity="info", replayed=False):
    return {"msg_id": str(uuid.uuid4()), "type": "event", "sender_id": "R02", "session_id": str(uuid.uuid4()),
            "seq": 1, "ts": "2026-12-18T10:00:00.000Z", "replayed": replayed,
            "payload": {"event_id": str(uuid.uuid4()), "code": "LINK_LOST", "severity": severity, "detail": "x"}}


def test_kept_until_the_receiver_confirms_and_survives_reopening(tmp_path):
    clock = Clock()
    path = tmp_path / "outbox.sqlite"
    box = Outbox(path, clock=clock)
    messages = [event() for _ in range(3)]
    for m in messages:
        assert box.put(m, "athar/v1/M/R02/event")
    box.sent(messages[0]["msg_id"])  # handed to MQTT: a PUBACK is not a confirmation
    box.db.close()
    again = Outbox(path, clock=clock)  # process restart
    assert sum(again.stats()["pending"].values()) == 3
    assert again.confirm([messages[0]["msg_id"]]) == 1
    assert sum(again.stats()["pending"].values()) == 2 and again.stats()["confirmed"] == 1


def test_retransmissions_keep_the_id_are_marked_replayed_and_back_off():
    clock = Clock()
    box = Outbox(None, clock=clock, seed=1)
    m = event()
    box.put(m, "t")
    box.sent(m["msg_id"])
    assert box.due(10) == []  # waiting for the confirmation
    waits = []
    for _ in range(6):
        before = clock.t
        while not box.due(10):
            clock.t += 0.1
        waits.append(clock.t - before)
        msg_id, _, again = box.due(10)[0]
        assert msg_id == m["msg_id"] and again["replayed"] is True and again["seq"] == m["seq"]
        box.sent(msg_id)
    assert waits[0] >= CONFIRM_WAIT_S * 0.8 - 0.1
    assert waits[-1] <= 30 * 1.2 + 0.1 and waits[3] > waits[1]  # exponential, bounded
    assert box.stats()["retransmitted"] == 6


def test_replay_is_rate_limited_and_oldest_first():
    clock = Clock()
    box = Outbox(None, clock=clock)
    ids = []
    for _ in range(12):
        m = event()
        ids.append(m["msg_id"])
        box.put(m, "t")
        clock.t += 0.01
    assert [d[0] for d in box.due(5)] == ids[:5]


def test_class_limits_discard_old_info_but_never_critical():
    box = Outbox(None, caps={"event": 2, "critical": 2})
    first = event()
    box.put(first, "t")
    box.put(event(), "t")
    box.put(event(), "t")
    s = box.stats()
    assert s["pending"]["event"] == 2 and s["discarded_oldest"] == 1
    assert first["msg_id"] not in [d[0] for d in box.due(10)]
    assert box.put(event("critical"), "t") and box.put(event("critical"), "t")
    assert not box.put(event("critical"), "t")  # refused, nothing critical is dropped
    assert box.stats()["pending"]["critical"] == 2 and box.stats()["refused_full"] == 1


def test_commands_are_never_stored():
    box = Outbox(None)
    command = event()
    command["type"] = "sim.command"
    try:
        box.put(command, "t")
    except ValueError:
        pass
    else:
        raise AssertionError("a command was accepted into the outbox")


def test_inbox_stores_once_and_counts_duplicates(tmp_path):
    inbox = Inbox(tmp_path / "inbox.sqlite")
    m = event()
    assert inbox.store(m) is True
    assert inbox.store({**m, "replayed": True}) is False
    s = inbox.stats()
    assert s["stored"] == 1 and s["duplicates"] == 1 and s["live"] == 1
    assert Inbox(tmp_path / "inbox.sqlite").stats()["stored"] == 1  # on disk
