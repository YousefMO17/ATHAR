"""Durable outbox and inbox (ATH-301): important data survives link loss and process restarts.

The sender keeps each durable message in its **outbox** (SQLite on disk) until the receiver's
application says it has stored it (`sim.store.ack`). An MQTT PUBACK never removes anything: it only
says the broker took the packet. The receiver keeps what it got in its **inbox**, ignores duplicates
by `msg_id`, commits to disk, and only then acknowledges.

A message sent again after its first attempt keeps its `msg_id`, session, sequence and timestamp and
is marked `replayed: true` (INTERFACES section 1): receivers must not treat it as live state.
Commands are never stored here (INTERFACES section 3).

Buffers are bounded per data class (REQUIREMENTS CR-06):

| Class | Holds | When full |
|---|---|---|
| `critical` | events of severity `critical` | nothing is discarded; the new message is refused and counted |
| `event` | other events | the oldest `event` entry is discarded and counted |
| `semantic` | `sim.semantic` track updates (ATH-602) | the oldest `semantic` entry is discarded and counted |

Retries use bounded exponential backoff with jitter (CR-07). Replay is rate-limited per call to
`due` (CR-11).
"""
import json
import random
import sqlite3
import time
from pathlib import Path

CONFIRM_WAIT_S = 3.0   # first wait for the application acknowledgement
BACKOFF_MAX_S = 30.0
JITTER = 0.2           # +/- 20 %
CAPS = {"critical": 1000, "event": 2000, "semantic": 2000}


def data_class(message: dict) -> str | None:
    """The durable class of a message, or None if it is not kept."""
    if message["type"] == "event":
        return "critical" if message["payload"]["severity"] == "critical" else "event"
    if message["type"] == "sim.semantic":  # what the robots concluded they saw (ATH-602)
        return "semantic"
    return None


def _connect(path: Path | None) -> sqlite3.Connection:
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread off: ATHAR Core uses it from several threads, always under its own lock
    db = sqlite3.connect(str(path) if path else ":memory:", isolation_level=None, check_same_thread=False)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")  # committed means on disk
    return db


class Outbox:
    def __init__(self, path: Path | None, caps: dict | None = None, seed: int = 0, clock=time.time):
        self.path, self.caps, self.clock = path, {**CAPS, **(caps or {})}, clock
        self.random = random.Random(seed)
        self.db = _connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS pending (
            msg_id TEXT PRIMARY KEY, class TEXT NOT NULL, topic TEXT NOT NULL, body TEXT NOT NULL,
            created REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_try REAL NOT NULL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL)""")
        self.last_confirmed_at: float | None = None

    # ---- counters (persist across restarts) ---------------------------------
    def _bump(self, name: str, by: int = 1) -> None:
        self.db.execute("INSERT INTO counters VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value = value + ?",
                        (name, by, by))

    def counters(self) -> dict:
        return dict(self.db.execute("SELECT name, value FROM counters"))

    # ---- sender side ------------------------------------------------------------
    def put(self, message: dict, topic: str) -> bool:
        """Keep a message until it is confirmed. False if refused by the class limit."""
        cls = data_class(message)
        if cls is None:
            raise ValueError(f"{message['type']} is not a durable message type")
        now = self.clock()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            count = self.db.execute("SELECT COUNT(*) FROM pending WHERE class = ?", (cls,)).fetchone()[0]
            if count >= self.caps[cls]:
                if cls == "critical":
                    self._bump("refused_full")
                    self.db.execute("COMMIT")
                    return False
                self.db.execute("""DELETE FROM pending WHERE msg_id =
                    (SELECT msg_id FROM pending WHERE class = ? ORDER BY created LIMIT 1)""", (cls,))
                self._bump("discarded_oldest")
            self.db.execute("INSERT OR IGNORE INTO pending VALUES (?, ?, ?, ?, ?, 0, ?)",
                            (message["msg_id"], cls, topic, json.dumps(message, separators=(",", ":")),
                             now, now))
            self._bump("stored")
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return True

    def sent(self, msg_id: str) -> None:
        """A transmission was handed to the transport: wait for the confirmation, then retry."""
        row = self.db.execute("SELECT attempts FROM pending WHERE msg_id = ?", (msg_id,)).fetchone()
        if not row:
            return
        attempts = row[0] + 1
        wait = CONFIRM_WAIT_S if attempts == 1 else min(BACKOFF_MAX_S, CONFIRM_WAIT_S * 2 ** (attempts - 1))
        wait *= 1 + self.random.uniform(-JITTER, JITTER)
        self.db.execute("UPDATE pending SET attempts = ?, next_try = ? WHERE msg_id = ?",
                        (attempts, self.clock() + wait, msg_id))
        if attempts > 1:
            self._bump("retransmitted")

    def due(self, limit: int) -> list[tuple[str, str, dict]]:
        """Up to `limit` messages to (re)send now, oldest first, marked replayed."""
        rows = self.db.execute("""SELECT msg_id, topic, body FROM pending WHERE next_try <= ?
                                  ORDER BY created LIMIT ?""", (self.clock(), limit)).fetchall()
        result = []
        for msg_id, topic, body in rows:
            message = json.loads(body)
            message["replayed"] = True
            result.append((msg_id, topic, message))
        return result

    def confirm(self, msg_ids: list[str]) -> int:
        """The receiver's application stored these. Only now are they removed."""
        removed = 0
        for msg_id in msg_ids:
            removed += self.db.execute("DELETE FROM pending WHERE msg_id = ?", (msg_id,)).rowcount
        if removed:
            self._bump("confirmed", removed)
            self.last_confirmed_at = self.clock()
        return removed

    def stats(self) -> dict:
        by_class = dict(self.db.execute("SELECT class, COUNT(*) FROM pending GROUP BY class"))
        oldest = self.db.execute("SELECT MIN(created) FROM pending").fetchone()[0]
        c = self.counters()
        return {
            "pending": {cls: by_class.get(cls, 0) for cls in self.caps},
            "capacity": dict(self.caps),
            "oldest_age_s": round(self.clock() - oldest, 3) if oldest else None,
            "stored": c.get("stored", 0), "confirmed": c.get("confirmed", 0),
            "retransmitted": c.get("retransmitted", 0), "discarded_oldest": c.get("discarded_oldest", 0),
            "refused_full": c.get("refused_full", 0),
            "persistent": self.path is not None,
        }


class Inbox:
    """What a receiver has durably stored, by `msg_id`."""

    def __init__(self, path: Path | None, clock=time.time):
        self.path, self.clock = path, clock
        self.db = _connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS received (
            msg_id TEXT PRIMARY KEY, sender TEXT NOT NULL, type TEXT NOT NULL, session_id TEXT NOT NULL,
            seq INTEGER NOT NULL, ts TEXT NOT NULL, replayed INTEGER NOT NULL, body TEXT NOT NULL,
            stored_at REAL NOT NULL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS counters (name TEXT PRIMARY KEY, value INTEGER NOT NULL)""")

    def store(self, message: dict) -> bool:
        """Commit a message to disk. True if new, False for a duplicate (already stored)."""
        new = self.db.execute("INSERT OR IGNORE INTO received VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            message["msg_id"], message["sender_id"], message["type"], message["session_id"], message["seq"],
            message["ts"], int(message["replayed"]), json.dumps(message, separators=(",", ":")),
            self.clock())).rowcount == 1
        name = "duplicates" if not new else ("replayed" if message["replayed"] else "live")
        self.db.execute("INSERT INTO counters VALUES (?, 1) ON CONFLICT(name) DO UPDATE SET value = value + 1",
                        (name,))
        return new

    def messages(self, sender: str | None = None) -> list[dict]:
        query = "SELECT body FROM received" + (" WHERE sender = ?" if sender else "") + " ORDER BY stored_at"
        return [json.loads(b) for (b,) in self.db.execute(query, (sender,) if sender else ())]

    def stats(self) -> dict:
        c = dict(self.db.execute("SELECT name, value FROM counters"))
        total = self.db.execute("SELECT COUNT(*) FROM received").fetchone()[0]
        return {"stored": total, "live": c.get("live", 0), "replayed": c.get("replayed", 0),
                "duplicates": c.get("duplicates", 0), "persistent": self.path is not None}
