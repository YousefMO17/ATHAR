"""Persistent mission history for the ground station (ATH-303).

One SQLite file, `<data>/history.sqlite`, survives restarts of ATHAR Core:

| Table | Row |
|---|---|
| `missions` | One waypoint mission record (as shown on the Mission and Network pages), by `plan_id` |
| `sorties` | The latest `sim.sortie` report of each sortie, by `sortie_id` |
| `experiments` | One archived experiment |

Durable robot messages received by the ground station are kept in `<data>/gs_inbox.sqlite`
(communication/durable.py `Inbox`); Jaafar's are confirmed with `sim.store.ack` so they leave
Jaafar's outbox only once stored here. Nothing here is deleted automatically.
"""
import json
import sqlite3
from pathlib import Path

from communication.contracts import utc_now


class HistoryStore:
    def __init__(self, path: Path | None):
        self.path = path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path) if path else ":memory:", isolation_level=None,
                                  check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        for table, key in (("missions", "plan_id"), ("sorties", "sortie_id"), ("experiments", "experiment_id")):
            self.db.execute(f"""CREATE TABLE IF NOT EXISTS {table} ({key} TEXT PRIMARY KEY, body TEXT NOT NULL,
                                created TEXT NOT NULL, updated TEXT NOT NULL)""")

    def put(self, table: str, key: str, body: dict) -> None:
        now = utc_now()
        self.db.execute(f"""INSERT INTO {table} VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE
                            SET body = excluded.body, updated = excluded.updated""",
                        (key, json.dumps(body, separators=(",", ":")), now, now))

    def latest(self, table: str, limit: int) -> list[dict]:
        """Newest first by creation."""
        rows = self.db.execute(f"SELECT body FROM {table} ORDER BY created DESC, rowid DESC LIMIT ?", (limit,))
        return [json.loads(body) for (body,) in rows]

    def count(self, table: str) -> int:
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def close(self) -> None:
        self.db.close()
