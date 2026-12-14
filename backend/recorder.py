"""Experiment recording: JSON Lines while running, CSV on request.

Recording only listens. Live state never depends on these files.
"""
import csv
import io
import json
import re
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from backend.settings import write_json
from communication.contracts import utc_now

RECORDING_ID = re.compile(r"^\d{8}-\d{6}_[A-Za-z0-9-]{1,40}$")
TELEMETRY_COLUMNS = ["experiment_id", "robot_id", "source", "t", "ts", "seq", "x_m", "y_m", "yaw_rad",
                     "linear_mps", "angular_radps", "soc_pct", "distance_m", "movement", "state"]
EVENT_COLUMNS = ["ts", "t", "origin", "severity", "code", "detail"]
HEADERS = {"t": "sim_time_s", "ts": "timestamp_utc"}


class Recorder:
    def __init__(self, folder: Path):
        self.folder = folder
        self.active: dict | None = None
        self._files: dict = {}
        self._max_bytes = 0
        self._mark_interrupted()

    def _mark_interrupted(self) -> None:
        for meta in self.list():
            if meta["status"] == "recording":
                write_json(self.folder / meta["id"] / "metadata.json",
                           {**meta, "status": "interrupted"})

    # ---- writing -----------------------------------------------------------
    def start(self, experiment: dict, max_mb: int) -> dict:
        if self.active:
            raise ValueError("a recording is already running")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        recording_id = f"{stamp}_{experiment['id']}"
        path = self.folder / recording_id
        path.mkdir(parents=True, exist_ok=False)
        self.active = {
            "id": recording_id, "status": "recording", "experiment": experiment,
            "data_source": "simulated", "started_at": utc_now(), "stopped_at": None,
            "stop_reason": None, "size_bytes": 0, "counts": {},
            "robots": {},
        }
        self._files = {kind: open(path / f"{kind}.jsonl", "w", encoding="utf-8", newline="\n")
                       for kind in ("telemetry", "events", "messages")}
        self._max_bytes = max_mb * 1024 * 1024
        write_json(path / "metadata.json", self.active)
        return self.active

    def write(self, kind: str, row: dict) -> bool:
        """Append one row. Returns False when the size limit has just been reached."""
        if not self.active:
            return True
        line = json.dumps(row, separators=(",", ":"), ensure_ascii=False) + "\n"
        self._files[kind].write(line)
        meta = self.active
        meta["size_bytes"] += len(line.encode())
        meta["counts"][kind] = meta["counts"].get(kind, 0) + 1
        if kind == "telemetry":
            self._summarise(row)
        return meta["size_bytes"] < self._max_bytes

    def _summarise(self, row: dict) -> None:
        robot = self.active["robots"].setdefault(row["robot_id"], {
            "samples": 0, "first_t": row["t"], "max_speed_mps": 0.0,
            "first_distance_m": row["distance_m"], "first_soc_pct": row["soc_pct"]})
        robot["samples"] += 1
        robot["last_t"] = row["t"]
        robot["max_speed_mps"] = max(robot["max_speed_mps"], abs(row["linear_mps"]))
        robot["last_distance_m"] = row["distance_m"]
        robot["last_soc_pct"] = row["soc_pct"]

    def stop(self, reason: str) -> dict | None:
        if not self.active:
            return None
        for file in self._files.values():
            file.close()
        meta, self.active, self._files = self.active, None, {}
        meta.update(status="complete", stopped_at=utc_now(), stop_reason=reason)
        write_json(self.folder / meta["id"] / "metadata.json", meta)
        return meta

    # ---- reading -----------------------------------------------------------
    def list(self) -> list[dict]:
        found = []
        for path in sorted(self.folder.glob("*/metadata.json"), reverse=True):
            try:
                meta = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            current = self.active and self.active["id"] == meta["id"]
            found.append(dict(self.active) if current else meta)
        return found

    def csv(self, recording_id: str, kind: str, robot_id: str | None = None) -> Iterator[str]:
        if not RECORDING_ID.fullmatch(recording_id):
            raise KeyError(recording_id)
        folder = self.folder / recording_id
        if not (folder / "metadata.json").is_file():
            raise KeyError(recording_id)
        if self.active and self.active["id"] == recording_id:
            self._files[kind].flush()
        experiment_id = recording_id.split("_", 1)[1]
        return self._rows(folder / f"{kind}.jsonl", kind, robot_id, experiment_id)

    @staticmethod
    def _rows(path: Path, kind: str, robot_id: str | None, experiment_id: str) -> Iterator[str]:
        columns = TELEMETRY_COLUMNS if kind == "telemetry" else EVENT_COLUMNS
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")

        def take() -> str:
            text = buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
            return text

        writer.writerow([HEADERS.get(c, c) for c in columns])
        yield take()
        with path.open(encoding="utf-8") as lines:
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # last line of an interrupted recording
                if robot_id and row["robot_id"] != robot_id:
                    continue
                row["experiment_id"] = experiment_id
                writer.writerow([row.get(c) for c in columns])
                yield take()
