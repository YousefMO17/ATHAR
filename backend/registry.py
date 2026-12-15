"""Latest known state of each robot, built only from messages the robot sent."""
import time
from collections import deque

from simulation.config import ROBOTS

HISTORY = 6000  # telemetry samples per robot: 20 simulated minutes at 5 Hz


class RobotRecord:
    def __init__(self, robot_id: str):
        self.robot_id = robot_id
        self.samples: deque[dict] = deque(maxlen=HISTORY)
        self.session_id: str | None = None
        self._retired: set[str] = set()
        self.clear()

    def clear(self) -> None:
        self.latest: dict[str, dict] = {}
        self.received_at: dict[str, float] = {}
        self.last_seq: dict[str, int] = {}
        self.missed_seq = 0
        self.received = 0
        self.stale_dropped = 0
        self.source: str | None = None
        self.samples.clear()

    def adopt_session(self, session_id: str) -> None:
        if session_id == self.session_id:
            return
        if self.session_id:
            self._retired.add(self.session_id)
        self.session_id = session_id
        self.last_seq.clear()

    def ingest(self, message: dict) -> bool:
        """Store a valid message. Returns False if it belongs to a finished session."""
        if message["session_id"] in self._retired:
            self.stale_dropped += 1
            return False
        self.adopt_session(message["session_id"])
        previous = self.last_seq.get(message["stream_id"])
        if previous is not None and message["seq"] > previous + 1:
            self.missed_seq += message["seq"] - previous - 1
        self.last_seq[message["stream_id"]] = message["seq"]
        self.latest[message["type"]] = message
        self.received_at[message["type"]] = time.monotonic()
        self.received += 1
        self.source = message["source"]
        return True

    def sample(self, index: int) -> dict:
        """Flatten the latest motion and battery messages into one chart and CSV row."""
        pose_message = self.latest["telemetry.pose"]
        payload, pose = pose_message["payload"], pose_message["payload"]["pose"]
        status = self.payload("sim.status") or {}
        row = {
            "i": index, "robot_id": self.robot_id, "t": status.get("sim_time_s"),
            "ts": pose_message["ts"], "source": pose_message["source"], "seq": pose_message["seq"],
            "x_m": pose["x_m"], "y_m": pose["y_m"], "yaw_rad": pose["yaw_rad"],
            "linear_mps": payload["linear_mps"], "angular_radps": payload["angular_radps"],
            "soc_pct": (self.payload("telemetry.battery") or {}).get("soc_pct"),
            "distance_m": status.get("distance_m"), "movement": status.get("movement"),
            "state": (self.payload("state.robot") or {}).get("state"),
        }
        self.samples.append(row)
        return row

    def payload(self, type_: str) -> dict | None:
        message = self.latest.get(type_)
        return message["payload"] if message else None

    def _age(self, *types: str) -> float | None:
        times = [self.received_at[t] for t in types if t in self.received_at]
        return round(time.monotonic() - max(times), 2) if times else None

    def view(self, runtime, setup, stale_after_s: float) -> dict:
        """What the dashboard shows. Process health, power and data freshness stay separate."""
        powered = runtime.info.get("powered")
        age = self._age(*self.received_at)
        if not runtime.running or age is None:
            data = "unavailable"
        elif not powered:
            data = "off"
        else:
            data = "stale" if age > stale_after_s else "fresh"
        status = self.payload("sim.status") or {}
        pose = self.payload("telemetry.pose")
        return {
            "id": self.robot_id, **ROBOTS[self.robot_id],
            "source": self.source or "simulated",
            "process": {"status": runtime.status, "pid": runtime.info.get("pid"),
                        "error": runtime.error, "restarts": runtime.restarts},
            "power": "unknown" if not runtime.running or powered is None
                     else "on" if powered else "off",
            "data": data,
            "session_id": self.session_id,
            "last_message_age_s": age,
            "telemetry_age_s": self._age("telemetry.pose"),
            "heartbeat_age_s": self._age("heartbeat"),
            "state": (self.payload("state.robot") or {}).get("state"),
            "movement": status.get("movement"),
            "pose": pose["pose"] if pose else None,
            "linear_mps": pose["linear_mps"] if pose else None,
            "angular_radps": pose["angular_radps"] if pose else None,
            "battery": self.payload("telemetry.battery"),
            "distance_m": status.get("distance_m"),
            "target": status.get("target"),
            "remaining_m": status.get("remaining_m"),
            "target_speed_mps": status.get("target_speed_mps"),
            "mission": (self.payload("sim.mission") or {}).get("mission"),
            "max_speed_mps": setup.max_speed_mps,
            "overrides": runtime.info.get("overrides", {}),
            "seq": self.last_seq.get(f"{self.robot_id}.telemetry.pose"),
            "received": self.received,
            "samples": len(self.samples),
            "missed_seq": self.missed_seq,
            "stale_dropped": self.stale_dropped,
            "transport": {"core": runtime.transport.status().as_dict(),
                          "robot": runtime.info.get("transport")} if runtime.running else None,
        }
