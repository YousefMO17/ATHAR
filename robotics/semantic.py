"""The robot's semantic map (ATH-602): many noisy detections become a few tracked observations.

Detections within ASSOCIATE_M of a track of this robot join it: the position is the running mean,
each detection adds a vote for its class (unknowns add no vote), and the track's class is the
majority. A track becomes `observed` after MIN_OBSERVATIONS consistent detections, otherwise it stays
a `candidate`. A person track is a possible person: only an operator can confirm a victim (Core).

This is application-level semantic messaging: the robot sends what it concluded (a few hundred
bytes per track update) instead of its raw sensor stream. It is not a physical-layer semantic
communication or DeepJSCC system.
"""
from __future__ import annotations

import math

ASSOCIATE_M = 0.6
MIN_OBSERVATIONS = 3
MIN_SHARE = 0.6   # the majority class must hold this share of the votes to be `observed`


class Track:
    def __init__(self, track_id: str, det: dict):
        self.id = track_id
        self.x, self.y = det["x_m"], det["y_m"]
        self.n = 0
        self.votes: dict[str, int] = {}
        self.best_confidence = 0.0
        self.size_m = det["size_m"]
        self.first_s = self.last_s = det["sim_time_s"]
        self.backend = det["backend"]
        self.source = det.get("source", "simulated")   # simulated and hardware never share a track (D-62)
        self.model_version = det.get("model_version")
        self.sent: tuple | None = None
        self.add(det)

    def add(self, det: dict) -> None:
        self.n += 1
        self.x += (det["x_m"] - self.x) / self.n
        self.y += (det["y_m"] - self.y) / self.n
        self.size_m = max(self.size_m, det["size_m"])
        self.last_s = det["sim_time_s"]
        if det["class"] != "unknown":
            self.votes[det["class"]] = self.votes.get(det["class"], 0) + 1
            self.best_confidence = max(self.best_confidence, det["confidence"])

    @property
    def cls(self) -> str:
        return max(self.votes, key=self.votes.get) if self.votes else "unknown"

    @property
    def status(self) -> str:
        total = sum(self.votes.values())
        share = self.votes.get(self.cls, 0) / total if total else 0.0
        return "observed" if self.n >= MIN_OBSERVATIONS and share >= MIN_SHARE else "candidate"

    def payload(self, robot_id: str) -> dict:
        label = {"person": "possible person", "hazard": "possible hazard"}.get(self.cls, self.cls)
        return {"track_id": self.id, "observer": robot_id, "class": self.cls, "label": label, "status": self.status,
                "x_m": round(self.x, 3), "y_m": round(self.y, 3), "size_m": round(self.size_m, 3),
                "observations": self.n, "votes": dict(self.votes), "best_confidence": round(self.best_confidence, 4),
                "first_seen_s": round(self.first_s, 3), "last_seen_s": round(self.last_s, 3), "backend": self.backend,
                "source": self.source, "model_version": self.model_version}


class SemanticMap:
    def __init__(self, robot_id: str):
        self.robot_id = robot_id
        self.tracks: list[Track] = []
        self.raw_bytes = 0       # what sending every camera frame's blobs would have cost (measured)
        self.semantic_bytes = 0  # what the semantic messages actually cost (measured by the sender)
        self.messages = 0

    def add(self, detections: list[dict]) -> None:
        for det in detections:
            same = [t for t in self.tracks if t.source == det.get("source", "simulated")]
            near = min(same, key=lambda t: math.dist((t.x, t.y), (det["x_m"], det["y_m"])), default=None)
            if near and math.dist((near.x, near.y), (det["x_m"], det["y_m"])) <= ASSOCIATE_M:
                near.add(det)
            else:
                self.tracks.append(Track(f"{self.robot_id}-T{len(self.tracks) + 1}", det))

    def changed(self) -> list[Track]:
        """Tracks worth a message: new, a new class or status, or 5 more observations since the last one."""
        out = []
        for t in self.tracks:
            key = (t.cls, t.status, t.n // 5)
            if key != t.sent:
                t.sent = key
                out.append(t)
        return out

    def view(self) -> dict:
        return {"tracks": len(self.tracks), "observed": sum(t.status == "observed" for t in self.tracks),
                "raw_bytes": self.raw_bytes, "semantic_bytes": self.semantic_bytes, "messages": self.messages}
