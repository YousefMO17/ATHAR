"""How things look to ATHAR's simulated camera (ATH-601). Simulator side only.

A 2D floor-plan simulator has no images. Instead, every blob the simulated camera sees (an entity,
or a patch of wall) is described by a few noisy appearance features drawn from per-kind
distributions that overlap on purpose, and that get noisier with distance. The robot receives the
features, never the kind; a classifier must infer it. These distributions are invented simulation
assumptions, not measurements of real people, hazards or rooms, so nothing here supports a claim
about real-world detection accuracy.

Features (in this order, FEATURES):
- width_m:    apparent width from the angular extent and range
- height_m:   apparent height
- thermal_c:  surface temperature as a thermal sensor might report it
- hue:        dominant colour hue, 0..1
- motion_mps: small apparent motion between frames
- texture:    edge density, 0..1
"""
from __future__ import annotations

import numpy as np

FEATURES = ("width_m", "height_m", "thermal_c", "hue", "motion_mps", "texture")
CLASSES = ("person", "hazard", "object", "background")

# Entity kinds of the maps mapped to the classifier's classes; anything else is an object.
KIND_CLASS = {"person": "person", "victim": "person", "hazard": "hazard", "fire": "hazard", "gas": "hazard"}


def class_of(kind: str) -> str:
    return KIND_CLASS.get(kind, "object")


def _person(rng):
    lying = rng.random() < 0.5  # a person in a disaster area is often lying down
    return [rng.normal(1.6 if lying else 0.5, 0.25), rng.normal(0.35 if lying else 1.6, 0.25),
            rng.normal(33.0, 2.5), rng.random(), abs(rng.normal(0.05, 0.08)), rng.normal(0.45, 0.15)]


def _hazard(rng):
    hot = rng.random() < 0.6
    return [rng.normal(0.9, 0.4), rng.normal(0.6, 0.35), rng.normal(70.0, 25.0) if hot else rng.normal(24.0, 4.0),
            rng.normal(0.06, 0.05) % 1.0, abs(rng.normal(0.08, 0.1)), rng.normal(0.6, 0.2)]


def _object(rng):
    return [rng.normal(0.6, 0.3), rng.normal(0.8, 0.4), rng.normal(22.0, 3.0),
            rng.normal(0.1, 0.12) % 1.0, abs(rng.normal(0.0, 0.02)), rng.normal(0.35, 0.15)]


def _background(rng):
    return [rng.normal(1.2, 0.6), rng.normal(1.0, 0.6), rng.normal(21.0, 3.5),
            rng.random(), abs(rng.normal(0.0, 0.02)), rng.normal(0.2, 0.12)]


DRAW = {"person": _person, "hazard": _hazard, "object": _object, "background": _background}


def features(cls: str, range_m: float, rng: np.random.Generator) -> np.ndarray:
    """One noisy observation of something of class `cls` seen at `range_m`."""
    f = np.array(DRAW[cls](rng), dtype=float)
    noise = 0.05 + 0.06 * max(0.0, range_m)  # farther away: less certain
    f += rng.normal(0.0, noise, size=f.size) * np.array([0.5, 0.5, 6.0, 0.15, 0.05, 0.3])
    f[0], f[1] = max(f[0], 0.05), max(f[1], 0.05)
    f[3], f[5] = f[3] % 1.0, float(np.clip(f[5], 0.0, 1.0))
    f[4] = max(f[4], 0.0)
    return f


def dataset(n: int, seed: int, max_range_m: float = 4.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Labelled training data: features, class labels and ranges. Labels exist only here, offline."""
    rng = np.random.default_rng(seed)
    weights = np.array([0.25, 0.2, 0.25, 0.3])
    labels = rng.choice(len(CLASSES), size=n, p=weights)
    ranges = rng.uniform(0.3, max_range_m, size=n)
    x = np.stack([features(CLASSES[c], r, rng) for c, r in zip(labels, ranges)])
    return x, np.array([CLASSES[c] for c in labels]), ranges
