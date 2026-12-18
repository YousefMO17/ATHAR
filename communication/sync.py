"""Final data synchronisation at docking (ATH-303): manifest, missing files only, verified persistence.

Sfaroot's side is `ScoutFiles`: one flat folder of sortie files on its own disk,

    <sortie_id>.json          the sortie record (also written by robotics/sortie_store.py)
    <sortie_id>.track.csv     sampled pose, appended while the sortie runs
    <sortie_id>.events.jsonl  events Sfaroot raised during the sortie, appended as they happen

and `synced.index` (JSON), the file IDs Jaafar has confirmed as persisted. Nothing is ever deleted here:
"persisted on Jaafar" only marks a file as no longer needed in the next manifest (CR-09).

Jaafar's side is `SyncReceiver`: it compares a manifest with what it already holds, asks only for
what is missing, rebuilds each file from chunks, and keeps it only if its size and SHA-256 match
the manifest. Only then does it count the file as verified (CR-08). A mismatch is asked for again,
up to `ATTEMPTS` times, then reported as failed.

The transfer itself runs over MQTT in chunks (`sim.sync.request`, `sim.sync.chunk`) as an interim
for the resumable HTTP transfer of INTERFACES section 4, which is ATH-302 (deferred). The manifest
and status are the v1 `sync.manifest` and `sync.status`.
"""
import base64
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

CHUNK_BYTES = 16 * 1024
ATTEMPTS = 3           # per file, on a checksum or size mismatch
REQUEST_WAIT_S = 3.0   # wall clock: no chunk for this long, ask again
KINDS = {".json": "other", ".track.csv": "log", ".events.jsonl": "events"}
NAMESPACE = uuid.UUID("6b7c1f0e-3c0a-4c1e-9d55-7a3a2f0f0303")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(path)


def _kind(name: str) -> str:
    return next((k for suffix, k in KINDS.items() if name.endswith(suffix)), "other")


class ScoutFiles:
    def __init__(self, folder: Path | None):
        self.folder = folder
        self.corrupt_next = False  # simulated: the first transmission of each file has one byte flipped
        self.stalled = False       # simulated: Sfaroot sends no chunks at all
        self._corrupted: set[str] = set()

    # ---- written during a sortie --------------------------------------------------
    def append(self, name: str, line: str) -> None:
        if self.folder is None:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / name, "a", encoding="utf-8", newline="\n") as file:
            file.write(line.rstrip("\n") + "\n")
            file.flush()
            os.fsync(file.fileno())

    # ---- read for a sync ----------------------------------------------------------
    def _synced(self) -> set[str]:
        path = self.folder / "synced.index" if self.folder else None
        return set(json.loads(path.read_text(encoding="utf-8"))) if path and path.exists() else set()

    def manifest(self) -> list[dict]:
        """Every sortie file not yet persisted on Jaafar, oldest sortie first. All are required."""
        if self.folder is None or not self.folder.exists():
            return []
        done, files = self._synced(), []
        paths = [p for p in self.folder.iterdir() if p.is_file() and p.name != "synced.index"
                 and not p.name.endswith(".tmp") and any(p.name.endswith(s) for s in KINDS)]
        for path in sorted(paths, key=lambda p: (p.stat().st_mtime, p.name)):
            data = path.read_bytes()
            digest = sha256(data)
            file_id = str(uuid.uuid5(NAMESPACE, f"{path.name}:{digest}"))  # new content, new ID
            if file_id not in done:
                files.append({"file_id": file_id, "name": path.name, "kind": _kind(path.name),
                              "size_bytes": len(data), "sha256": digest, "required": True})
        return files

    def chunks(self, entry: dict) -> list[dict]:
        """The file as chunks, read from disk now. Empty if it changed since the manifest."""
        if self.stalled:
            return []
        data = (self.folder / entry["name"]).read_bytes()
        if sha256(data) != entry["sha256"]:
            return []
        if self.corrupt_next and data and entry["file_id"] not in self._corrupted:
            self._corrupted.add(entry["file_id"])
            data = bytes([data[0] ^ 0xFF]) + data[1:]
        count = max(1, -(-len(data) // CHUNK_BYTES))
        return [{"file_id": entry["file_id"], "index": i, "count": count, "offset": i * CHUNK_BYTES,
                 "data_b64": base64.b64encode(data[i * CHUNK_BYTES:(i + 1) * CHUNK_BYTES]).decode()}
                for i in range(count)]

    def mark_persisted(self, file_ids: list[str]) -> None:
        if self.folder is None:
            return
        done = self._synced() | set(file_ids)
        write_atomic(self.folder / "synced.index", json.dumps(sorted(done)).encode())


class SyncReceiver:
    """Jaafar's copy of Sfaroot's files: `<folder>/<name>`, each verified before it counts."""

    def __init__(self, folder: Path | None, clock=time.monotonic):
        self.folder, self.clock = folder, clock
        self.manifest_id: str | None = None
        self.files: dict[str, dict] = {}   # file_id -> entry plus state
        self.verified_total = 0            # files verified by this receiver, all manifests

    def _holds(self, entry: dict) -> bool:
        path = self.folder / entry["name"] if self.folder else None
        if not path or not path.exists():
            return False
        data = path.read_bytes()
        return len(data) == entry["size_bytes"] and sha256(data) == entry["sha256"]

    def start(self, manifest_id: str, files: list[dict]) -> list[str]:
        """A manifest. Returns the file IDs to request now (empty for a repeated manifest)."""
        if manifest_id == self.manifest_id:
            return []
        self.manifest_id, self.files = manifest_id, {}
        for entry in files:
            state = "verified" if self._holds(entry) else "missing"
            self.files[entry["file_id"]] = {**entry, "state": state, "attempts": 0, "parts": {},
                                           "asked_at": None}
        return self.due()

    def due(self) -> list[str]:
        """Files to ask for: never asked, or asked and silent for REQUEST_WAIT_S."""
        now, ask = self.clock(), []
        for file_id, f in self.files.items():
            if f["state"] == "missing" or (f["state"] == "transferring" and now - f["asked_at"] > REQUEST_WAIT_S):
                if f["attempts"] >= ATTEMPTS:
                    f["state"] = "failed"
                    continue
                f.update(state="transferring", attempts=f["attempts"] + 1, parts={}, asked_at=now)
                ask.append(file_id)
        return ask

    def chunk(self, manifest_id: str, chunk: dict) -> None:
        f = self.files.get(chunk["file_id"])
        if manifest_id != self.manifest_id or not f or f["state"] != "transferring":
            return  # late, duplicate or unknown: ignored
        f["asked_at"] = self.clock()
        f["parts"][chunk["index"]] = base64.b64decode(chunk["data_b64"])
        if len(f["parts"]) < chunk["count"]:
            return
        data = b"".join(f["parts"][i] for i in range(chunk["count"]))
        f["parts"] = {}
        if len(data) != f["size_bytes"] or sha256(data) != f["sha256"]:
            f["state"] = "missing" if f["attempts"] < ATTEMPTS else "failed"  # asked again by due()
            f["mismatches"] = f.get("mismatches", 0) + 1
            return
        write_atomic(self.folder / f["name"], data)  # on Jaafar's disk before it counts
        f["state"] = "verified"
        self.verified_total += 1

    def status(self) -> dict:
        """The v1 `sync.status` payload."""
        required = [f for f in self.files.values() if f["required"]]
        verified = sum(f["state"] == "verified" for f in required)
        failed = [i for i, f in self.files.items() if f["state"] == "failed"]
        if verified == len(required):
            phase = "complete"
        elif failed and all(f["state"] in ("verified", "failed") for f in required):
            phase = "incomplete"
        else:
            phase = "transferring"
        return {"manifest_id": self.manifest_id, "phase": phase, "required_total": len(required),
                "required_verified": verified, "failed_file_ids": failed}

    def mismatches(self) -> int:
        return sum(f.get("mismatches", 0) for f in self.files.values())
