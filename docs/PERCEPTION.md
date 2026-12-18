# Simulated perception (ATH-601)

Status: **Simulation verified**. The robots classify **synthetic appearance features**, not
images. Nothing here measures how well a real camera or model finds real people or hazards.

## Pipeline

```
simulator                                  │ robot (robotics/, ai_interfaces/)
camera.py: rays to walls and entity discs  │
  → blobs: bearing, range, width,          │ perception.py → backend.classify(blob)
    appearance features (appearance.py)  ──┼──→ class + confidence + backend name
  (kind and id never leave the simulator)  │ → project with the robot's own pose → detection
```

A static test keeps `robotics/` and `ai_interfaces/` from importing `simulation/`. Another test
checks that a blob carries only `bearing_rad`, `range_m`, `width_rad` and `features`.

## Camera (assumed values, D-55)

These are config values in `EnvironmentSetup`:

- forward field of view 90°, 91 rays;
- range 4 m;
- one frame every simulated second.

Walls and other entities hide what lies behind them. About 30% of frames also report one patch of
wall as a blob (clutter), so the classifier has to reject backgrounds. A docked scout sees nothing.

## Appearance model

Each blob gets six features: `width_m`, `height_m`, `thermal_c`, `hue`, `motion_mps` and
`texture`. They are drawn from per-class distributions that overlap on purpose:

- a person may be lying or standing;
- a hazard may be hot or not;
- objects and wall clutter look alike.

Noise grows with range. The distributions are invented simulation assumptions.

## Backends (`ai_interfaces/perception.py`)

| Backend | Status | What it is |
|---|---|---|
| `athar-sim-classifier` | Simulation verified | ATHAR's own model (D-45): scikit-learn random forest, 120 trees, on the six features plus range. Trained on 6,000 synthetic samples (seed 601) |
| `sctnet` | Blocked | The AI team's SCTNet (https://github.com/xzz777/SCTNet, MIT). It needs RGB images, which the 2D simulator cannot render, and an isolated PyTorch environment, which is not installed. The adapter reports this reason and never answers in SCTNet's place |

Every detection carries the name of the backend that made it.

If the best probability is below 0.55, the answer is `unknown`. A `person` detection is a
**possible person**, never a confirmed victim.

## Measured metrics (held-out synthetic set: 3,000 samples, seed 6010)

Produced by `python -m simulation.perception_training <folder>`. The run is deterministic.

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| person | 0.953 | 0.976 | 0.964 | 734 |
| hazard | 0.937 | 0.912 | 0.924 | 601 |
| object | 0.785 | 0.854 | 0.818 | 746 |
| background | 0.897 | 0.831 | 0.863 | 919 |

Summary of the same run:

- accuracy without `unknown`: 0.888;
- macro F1: 0.892;
- `unknown` rate: 7.2%;
- accuracy on the answers that were accepted: 0.919.

Confusion matrix (rows are the true class, columns the predicted class, in the order person,
hazard, object, background):

```
[[716,  13,   5,   0],
 [ 15, 548,  33,   5],
 [  7,  19, 637,  83],
 [ 13,   5, 137, 764]]
```

These numbers describe the synthetic task only.

## Where the model lives

ATHAR Core trains the model on its first start, in about 10 s. It writes it to `models/`, which
is git-ignored, and reuses it while `VERSION` in `simulation/perception_training.py` is unchanged.
To train it again, delete `models/`.
