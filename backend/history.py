"""Persistent mission history for the ground station (ATH-303).

One SQLite file, `<data>/history.sqlite`, survives restarts of ATHAR Core:

| Table | Row |
|---|---|
| `missions` | One waypoint mission record (as shown on the Mission and Network pages), by `plan_id` |
| `sorties` | The latest `sim.sortie` report of each sortie, by `sortie_id` |
| `experiments` | One archived experiment |
| `explorations` | One LOCAL autonomy run (ATH-402): map, mode, outcome, decisions, coverage, semantic entries, comms |

Durable robot messages received by the ground station are kept in `<data>/gs_inbox.sqlite`
(communication/durable.py `Inbox`); Jaafar's are confirmed with `sim.store.ack` so they leave
Jaafar's outbox only once stored here. Nothing here is deleted automatically.
"""
import json
import sqlite3
from pathlib import Path

from communication.contracts import utc_now


TABLES = {"missions": "plan_id", "sorties": "sortie_id", "experiments": "experiment_id",
          "explorations": "exploration_id"}

# Columns of each table's CSV export; the JSON export keeps every field.
CSV_COLUMNS = {
    "missions": ["plan_id", "robot", "coordinator", "status", "created_at", "finished_at", "reached", "remaining", "reason"],
    "sorties": ["sortie_id", "state", "stage", "profile", "reason", "reported_at"],
    "experiments": ["experiment_id", "title", "seed", "sim_time_s", "interventions", "archived_at"],
    "explorations": ["exploration_id", "experiment_id", "map_id", "knowledge", "deploy_scout", "link_profile", "state",
                     "reason", "started_at", "updated_at", "sim_time_s", "coverage_pct_jaafar", "coverage_pct_sfaroot",
                     "coverage_pct_combined", "free_marked_wrongly", "sortie_used", "rendezvous_version",
                     "possible_persons", "confirmed_victims", "rejected", "decisions"],
}


class HistoryStore:
    def __init__(self, path: Path | None):
        self.path = path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path) if path else ":memory:", isolation_level=None,
                                  check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        for table, key in TABLES.items():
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

    def all(self, table: str) -> list[dict]:
        """Every row, oldest first: for export."""
        rows = self.db.execute(f"SELECT body FROM {table} ORDER BY created, rowid")
        return [json.loads(body) for (body,) in rows]

    def csv(self, table: str):
        """The table as CSV lines (a generator), one row per record, fixed columns."""
        import csv
        import io
        columns = CSV_COLUMNS[table]
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(columns)
        for row in self.all(table):
            writer.writerow(["; ".join(map(str, v)) if isinstance(v, list) else ("" if v is None else v)
                             for v in (row.get(c) for c in columns)])
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
        yield buffer.getvalue()

    def count(self, table: str) -> int:
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def close(self) -> None:
        self.db.close()
