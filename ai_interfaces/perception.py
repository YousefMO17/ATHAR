"""Perception backends (ATH-601).

A backend turns one camera blob (bearing, range, angular width, appearance features) into a class
and a confidence. Every result names the backend that produced it, so a substitute is never shown
as another model.

- `athar-sim-classifier`: ATHAR's own small scikit-learn model (D-45), trained only on the
  simulator's synthetic appearance features. It is a simulation component: its metrics say nothing
  about recognising real people or hazards in camera images.
- `sctnet`: the AI team's SCTNet semantic segmentation (https://github.com/xzz777/SCTNet, MIT).
  It needs RGB images and its own isolated environment, neither of which exists here, so the
  adapter reports itself unavailable with the reason and never answers in its place.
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


@dataclass
class Detection:
    cls: str            # person, hazard, object, background or unknown
    confidence: float   # the backend's probability for `cls` (for unknown: the best rejected one)
    backend: str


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

    def classify(self, blobs: list[dict]) -> list[Detection]:
        if not blobs:
            return []
        x = np.array([b["features"] + [b["range_m"]] for b in blobs], dtype=float)
        probs = self.model.predict_proba(x)
        out = []
        for p in probs:
            k = int(np.argmax(p))
            cls = self.classes[k] if p[k] >= self.threshold else UNKNOWN
            out.append(Detection(cls, round(float(p[k]), 4), self.name))
        return out


class SCTNetBackend:
    name = "sctnet"
    reason = ("not available: SCTNet segments RGB images, and the ATHAR simulator renders no images; "
              "its isolated Python environment (PyTorch and the mmsegmentation stack) is not installed")

    def status(self) -> dict:
        return {"backend": self.name, "available": False, "reason": self.reason}

    def classify(self, blobs: list[dict]) -> list[Detection]:
        raise RuntimeError(f"SCTNet {self.reason}")


def load(folder: Path | None) -> SimClassifierBackend | None:
    """The simulation classifier if it has been trained into `folder`, else None."""
    if folder and (folder / MODEL_FILE).exists() and (folder / META_FILE).exists():
        return SimClassifierBackend(folder)
    return None
