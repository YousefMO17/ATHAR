"""The robot's perception step (ATH-601): camera blobs → classifier → map coordinates.

Runs on the robot. The camera gives (bearing, range, angular width, appearance features); the
backend from `ai_interfaces/` gives a class and a confidence; the robot projects each detection with
its own pose. Nothing here knows what the simulator placed in the world.

A detection is an observation, not a fact: a "person" detection is a possible person, never a
confirmed victim (spec section 9). Backgrounds are dropped; unknowns are kept and reported as such.
"""
from __future__ import annotations

import math
from collections import deque

RECENT = 40


class Perception:
    """Every model's output goes through `ModelOutputAdapter` (ai_interfaces, D-62): the simulated
    classifier now, a Raspberry Pi model at hardware integration, with the same result shape."""

    def __init__(self, backend, robot_id: str):
        from ai_interfaces.perception import ModelOutputAdapter
        self.adapter = ModelOutputAdapter()
        self.backend = backend
        self.robot_id = robot_id
        self.frames = 0
        self.detections = 0
        self.by_class: dict[str, int] = {}
        self.recent: deque[dict] = deque(maxlen=RECENT)
        self.error: str | None = None

    def process(self, pose, blobs: list[dict], sim_time_s: float) -> list[dict]:
        """Classify one simulated camera frame; returns the detections worth reporting (not backgrounds)."""
        try:
            document = self.backend.model_output(blobs, sim_time_s)
        except Exception as error:  # noqa: BLE001 - a failing backend is reported, never replaced
            self.frames += 1
            self.error = str(error)[:200]
            return []
        return self.process_model_output(pose, document, sim_time_s)

    def process_model_output(self, pose, document: dict, sim_time_s: float) -> list[dict]:
        """One frame of any model's `athar-model-detections-1` output (simulated or hardware)."""
        self.frames += 1
        try:
            results = self.adapter.convert(document)
        except Exception as error:  # noqa: BLE001 - invalid model output is reported, never guessed
            self.error = str(error)[:200]
            return []
        out = []
        for blob, det in results:
            self.by_class[det.cls] = self.by_class.get(det.cls, 0) + 1
            if det.cls == "background":
                continue
            a = pose.yaw_rad + blob["bearing_rad"]
            r = blob["range_m"]
            observation = {
                "class": det.cls, "confidence": det.confidence, "backend": det.backend,
                "source": det.source, "model_version": det.model_version,
                "x_m": round(pose.x_m + r * math.cos(a), 3), "y_m": round(pose.y_m + r * math.sin(a), 3),
                "range_m": round(r, 3), "bearing_rad": round(blob["bearing_rad"], 4),
                "size_m": round(2 * r * math.tan(blob["width_rad"] / 2), 3), "sim_time_s": round(sim_time_s, 3),
            }
            out.append(observation)
            self.recent.append(observation)
        self.detections += len(out)
        return out

    def view(self) -> dict:
        return {"backend": getattr(self.backend, "name", "?"), "frames": self.frames, "detections": self.detections,
                "by_class": dict(self.by_class), "recent": list(self.recent)[-10:], "error": self.error}
