"""Where a robot keeps its sortie record before it halts (ATH-401).

The interface is what matters: `save(record)` either stores the record durably or raises `OSError`, so a
robot never reports "saved" for data that is not on disk. This first version writes one JSON file per
sortie with an atomic replace (write, flush, fsync, rename). ATH-301 replaces it with the durable
offline buffer; a future ESP32 would implement the same interface on its own flash.
"""
import json
import os
from pathlib import Path


class SortieStore:
    def __init__(self, folder: Path | None):
        self.folder = folder
        self.fail_next = False  # simulated storage failure (SortieFaults.storage_fails)

    def save(self, record: dict) -> Path:
        if self.fail_next:
            raise OSError("simulated storage failure")
        if self.folder is None:
            raise OSError("this robot has no storage folder")
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{record['sortie_id']}.json"
        temporary = path.with_suffix(".tmp")
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(record, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
        return path

    def load(self, sortie_id: str) -> dict | None:
        path = self.folder / f"{sortie_id}.json" if self.folder else None
        return json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else None
