"""Perception backends (ATH-601).

A backend turns one camera blob (bearing, range, angular width, appearance features) into a class
and a confidence. Every result names the backend that produced it, so a substitute is never shown
as another model.

- `athar-sim-classifier`: ATHAR's own small scikit-learn model (D-45), trained only on the
  simulator's synthetic appearance features. It is a simulation component: its metrics say nothing
  about recognising real people or hazards in camera images.
- `sctnet`: the AI team's SCTNet semantic segmentation (https://github.com/xzz777/SCTNet, MIT).
  Its deployment is **Deferred** to hardware integration: it will run on the Raspberry Pi (D-62),
  not on the ground-station laptop, and ATHAR Command Center does not depend on it. The adapter
  reports itself unavailable with the reason and never answers in its place.

Model-independent interface (ATH-604, D-62). Whatever the model, its output for one frame is an
`athar-model-detections-1` document (`schemas/model-detections.schema.json`): labels in the model's
own words, confidence, bearing, range and angular width in the camera frame, and the model's id,
version and `source` (simulated or hardware). `ModelOutputAdapter` validates it and maps the labels
to ATHAR's classes through a label map (`schemas/label-maps.json`). A label the map does not know
becomes `unknown`, never a guess. The simulated classifier goes through the same path, so a
Raspberry Pi model can replace it without changing the robot's tracking, the messages, the
dashboard or the reports.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

UNKNOWN = "unknown"
MODELS_DIR = Path(__file__).resolve().parents[1] / "models"  # git-ignored; trained per machine
MODEL_FILE = "athar-sim-classifier.joblib"
META_FILE = "athar-sim-classifier.json"


SOURCES = ("simulated", "hardware")
CLASSES = ("person", "hazard", "object", "background", UNKNOWN)
SCHEMAS = Path(__file__).resolve().parent / "schemas"


@dataclass
class Detection:
    cls: str            # person, hazard, object, background or unknown
    confidence: float   # the backend's probability for `cls` (for unknown: the best rejected one)
    backend: str
    source: str = "simulated"     # simulated or hardware (D-62)
    model_version: str | None = None


class InvalidModelOutput(ValueError):
    pass


def _validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(json.loads((SCHEMAS / "model-detections.schema.json").read_text(encoding="utf-8")))


def label_maps() -> dict[str, dict[str, str]]:
    maps = json.loads((SCHEMAS / "label-maps.json").read_text(encoding="utf-8"))
    out = {}
    for map_id, entry in maps.items():
        bad = {v for v in entry["map"].values() if v not in CLASSES}
        if bad:
            raise ValueError(f"label map {map_id} maps to unknown ATHAR classes {sorted(bad)}")
        out[map_id] = dict(entry["map"])
    return out


class ModelOutputAdapter:
    """Validates one frame of any model's output and maps its labels to ATHAR's classes."""

    def __init__(self):
        self.validator = _validator()
        self.maps = label_maps()

    def convert(self, document: dict) -> list[tuple[dict, Detection]]:
        """[(blob, detection)]: the blob is the detection's geometry in the camera frame."""
        errors = sorted(e.message for e in self.validator.iter_errors(document))
        if errors:
            raise InvalidModelOutput("; ".join(errors[:3]))
        label_map = self.maps.get(document["label_map_id"])
        if label_map is None:
            raise InvalidModelOutput(f"unknown label map {document['label_map_id']}")
        out = []
        for d in document["detections"]:
            cls = label_map.get(d["label"], UNKNOWN)
            blob = {"bearing_rad": d["bearing_rad"], "range_m": d["range_m"], "width_rad": d["width_rad"]}
            out.append((blob, Detection(cls, round(float(d["confidence"]), 4), document["model_id"],
                                        document["source"], document["model_version"])))
        return out


class SimClassifierBackend:
    name = "athar-sim-classifier"

    def __init__(self, folder: Path):
        import joblib
        self.model = joblib.load(folder / MODEL_FILE)
        self.meta = json.loads((folder / META_FILE).read_text(encoding="utf-8"))
        self.threshold = float(self.meta["unknown_threshold"])
        self.classes = [str(c) for c in self.model.classes_]

    def status(self) -> dict:
        return {"backend": self.name, "available": True, "version": self.meta["version"],
                "trained_on": self.meta["trained_on"], "metrics": self.meta["metrics"]}

    source = "simulated"

    def classify(self, blobs: list[dict]) -> list[Detection]:
        if not blobs:
            return []
        x = np.array([b["features"] + [b["range_m"]] for b in blobs], dtype=float)
        probs = self.model.predict_proba(x)
        out = []
        for p in probs:
            k = int(np.argmax(p))
            cls = self.classes[k] if p[k] >= self.threshold else UNKNOWN
            out.append(Detection(cls, round(float(p[k]), 4), self.name, "simulated", self.meta["version"]))
        return out

    def model_output(self, blobs: list[dict], frame_time_s: float) -> dict:
        """This classifier's result as an `athar-model-detections-1` document: the same shape a
        Raspberry Pi model will produce. Classes below the threshold are reported as `unknown`."""
        dets = self.classify(blobs)
        return {"format": "athar-model-detections-1", "source": "simulated", "model_id": self.name,
                "model_version": self.meta["version"], "label_map_id": "athar-sim-classes-1",
                "frame_time_s": round(frame_time_s, 3), "inference_ms": None,
                "detections": [{"label": d.cls, "confidence": d.confidence, "bearing_rad": round(b["bearing_rad"], 4),
                                "range_m": round(b["range_m"], 3), "width_rad": round(b["width_rad"], 4)}
                               for b, d in zip(blobs, dets)]}


class SCTNetBackend:
    name = "sctnet"
    source = "hardware"
    reason = ("deferred to hardware integration: SCTNet will run on the Raspberry Pi (D-62), not on the "
              "ground-station laptop; ATHAR Command Center does not depend on it. Its results will enter "
              "through ModelOutputAdapter as `athar-model-detections-1` documents")

    def status(self) -> dict:
        return {"backend": self.name, "available": False, "reason": self.reason}

    def classify(self, blobs: list[dict]) -> list[Detection]:
        raise RuntimeError(f"SCTNet {self.reason}")


def load(folder: Path | None) -> SimClassifierBackend | None:
    """The simulation classifier if it has been trained into `folder`, else None."""
    if folder and (folder / MODEL_FILE).exists() and (folder / META_FILE).exists():
        return SimClassifierBackend(folder)
    return None
