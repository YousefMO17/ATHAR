"""Central configuration. Nothing else in the code names a host, port or data folder."""
import json
import os
from pathlib import Path

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from simulation.config import SimConfig

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.0"


class Deployment(BaseModel):
    """Fixed for the life of the process; read from environment variables."""

    host: str = "127.0.0.1"  # loopback only, deliberately not configurable
    port: int = Field(8765, ge=1024, le=65535)
    broker_port: int = Field(1884, ge=1024, le=65535)  # ATHAR's own Mosquitto, never 1883
    data_dir: Path = ROOT / "data"
    dashboard_dir: Path = ROOT / "dashboard" / "dist"

    @classmethod
    def from_env(cls) -> "Deployment":
        values = {}
        if port := os.environ.get("ATHAR_PORT"):
            values["port"] = port
        if broker_port := os.environ.get("ATHAR_BROKER_PORT"):
            values["broker_port"] = broker_port
        if data_dir := os.environ.get("ATHAR_DATA_DIR"):
            values["data_dir"] = Path(data_dir).resolve()
        return cls(**values)


class Preferences(BaseModel):
    """Editable on the Settings page and saved locally."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    mission_id: str = Field("M-DEV", pattern=r"^[A-Za-z0-9_-]{1,32}$")
    # mqtt: every client goes through ATHAR's own Mosquitto (ATH-201); falls back to local IPC,
    # visibly, if the broker cannot start. local-ipc: queues, for exactly repeatable experiments.
    transport: Literal["local-ipc", "mqtt"] = "mqtt"
    default_speed: float = Field(1.0, ge=0.1, le=10)
    stale_after_s: float = Field(3.0, ge=1.5, le=60)
    auto_record: bool = False
    recording_max_mb: int = Field(200, ge=1, le=2000)
    # The lower area limits keep every built-in scenario valid.
    area_width_m: float = Field(20.0, ge=16, le=500)
    area_height_m: float = Field(12.0, ge=10, le=500)
    dt_s: float = Field(0.05, ge=0.01, le=0.1)
    pose_rate_hz: float = Field(5.0, ge=0.5, le=10)
    battery_period_s: float = Field(1.0, ge=0.2, le=60)
    # The experiment ATHAR opens at start-up. Operational Rescue is the proposed default (D-36).
    start_scenario: str = Field("rescue_docked", pattern=r"^[a-z0-9_-]{1,40}$")

    def apply_to(self, config: SimConfig) -> SimConfig:
        shared = ("area_width_m", "area_height_m", "dt_s", "pose_rate_hz", "battery_period_s")
        return SimConfig.model_validate(
            {**config.model_dump(), **{name: getattr(self, name) for name in shared}})


class PreferenceStore:
    def __init__(self, path: Path):
        self._path = path

    def load(self) -> tuple[Preferences, str | None]:
        """Return the preferences and a warning if the saved file could not be used."""
        if not self._path.exists():
            return Preferences(), None
        try:
            return Preferences.model_validate_json(self._path.read_text(encoding="utf-8")), None
        except ValueError:
            return Preferences(), f"{self._path.name} is invalid; default settings are in use"

    def save(self, preferences: Preferences) -> None:
        write_json(self._path, preferences.model_dump())


CODE_FOLDERS = ("backend", "communication", "robotics", "simulation", "ai_interfaces", "mapping")


def code_fingerprint(dashboard_dir: Path | None = None) -> str:
    """A short hash of the Python code and the built dashboard as they are on disk now.

    ATHAR records it when it starts; comparing it again later tells whether the running instance
    is older than the files (for example after a rebuild or a branch switch)."""
    import hashlib
    digest = hashlib.sha256()
    files = sorted(f for folder in CODE_FOLDERS for f in (ROOT / folder).rglob("*.py"))
    index = (dashboard_dir or ROOT / "dashboard" / "dist") / "index.html"
    for path in [*files, index]:
        try:
            digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes())
        except OSError:
            digest.update(b"missing:" + path.name.encode())
    return digest.hexdigest()[:12]


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
