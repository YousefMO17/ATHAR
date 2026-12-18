"""Build and validate ATHAR messages.

Two schemas are used:
- `athar-message-v1` is the accepted cross-device contract. It is not modified here.
- `athar-sim-v1` is a local simulator extension for what v1 cannot express yet (manual motion,
  go-to, waypoint missions, odometry). It shares the v1 envelope so it can be folded into v1 later (see O-15).
"""
import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
V1_SCHEMA = ROOT / "communication" / "schemas" / "athar-message-v1.schema.json"
SIM_SCHEMA = ROOT / "simulation" / "schemas" / "athar-sim-v1.schema.json"
SIM_VERSION = "sim-1.8"

PRIORITY = {
    "command": "critical",
    "command.ack": "critical",
    "sim.command": "critical",
    "sim.command.ack": "critical",
    "sim.mission": "operational",
    "sim.presence": "operational",
    "sim.lab.request": "normal",
    "sim.lab.response": "normal",
    "sim.lab.result": "normal",
    "sim.sortie": "operational",
    "sim.store.ack": "operational",
    "sim.buffer": "normal",
    "sim.map.update": "normal",
    "sim.autonomy": "normal",
    "sim.semantic": "operational",
    "sim.frame": "optional",
    "sim.edge": "normal",
    "sim.sync.request": "operational",
    "sim.sync.chunk": "normal",
    "sync.manifest": "operational",
    "sync.status": "operational",
    "state.sortie": "operational",
    "state.robot": "operational",
    "event": "operational",
    "telemetry.pose": "operational",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_ts(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _load(path: Path) -> Draft202012Validator:
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


_VALIDATORS = {"1.0": _load(V1_SCHEMA), SIM_VERSION: _load(SIM_SCHEMA)}


def validate(message: object) -> list[str]:
    """Return human-readable contract errors; an empty list means the message is valid."""
    if not isinstance(message, dict):
        return ["message is not a JSON object"]
    version = message.get("schema_version")
    validator = _VALIDATORS.get(version) if isinstance(version, str) else None
    if validator is None:
        return [f"unknown schema_version {version!r}"]
    return [
        f"{'/'.join(str(p) for p in e.absolute_path) or 'message'}: {e.message}"
        for e in validator.iter_errors(message)
    ]


def topic(mission_id: str, robot_id: str, message_type: str) -> str:
    """Routing key. Same layout as the MQTT topics in docs/INTERFACES.md section 2."""
    return f"athar/v1/{mission_id}/{robot_id}/{message_type.replace('.', '/')}"


class MessageBuilder:
    """Fills the common envelope and keeps one sequence counter per stream."""

    def __init__(self, sender_id: str, mission_id: str, source: str):
        self.sender_id = sender_id
        self.mission_id = mission_id
        self.source = source
        self.session_id = str(uuid.uuid4())
        self.sortie_id: str | None = None  # set while a scout sortie is open (ATH-401)
        self._seq: dict[str, int] = defaultdict(int)

    def new_session(self) -> str:
        self.session_id = str(uuid.uuid4())
        self._seq.clear()
        return self.session_id

    def build(self, type_: str, payload: dict, *, stream: str | None = None,
              session_id: str | None = None, frame: str | None = None,
              ttl_ms: int | None = None) -> dict:
        stream_id = f"{self.sender_id}.{stream or type_}"
        seq = self._seq[stream_id]
        self._seq[stream_id] += 1
        message = {
            "schema_version": SIM_VERSION if type_.startswith("sim.") else "1.0",
            "msg_id": str(uuid.uuid4()),
            "type": type_,
            "sender_id": self.sender_id,
            "mission_id": self.mission_id,
            "sortie_id": self.sortie_id,
            "session_id": session_id or self.session_id,
            "stream_id": stream_id,
            "seq": seq,
            "ts": utc_now(),
            "time_basis": "synced",
            "source": self.source,
            "replayed": False,
            "priority": PRIORITY.get(type_, "normal"),
            "payload": payload,
        }
        if frame:
            message["frame"] = frame
        if ttl_ms:
            message["ttl_ms"] = ttl_ms
        return message
