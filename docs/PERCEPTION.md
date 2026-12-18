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
| `sctnet` | **Deferred** to hardware integration (D-62) | The AI team's SCTNet (https://github.com/xzz777/SCTNet, MIT) will run on the Raspberry Pi, not on the ground-station laptop. ATHAR Command Center does not depend on it (no PyTorch or mmsegmentation in the requirements; tested). The adapter reports this and never answers in SCTNet's place |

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

## Model-independent interface (ATH-604, D-62)

Perception results enter the robot software in one format, whatever the model:

| Part | File | What it does |
|---|---|---|
| Model output | `ai_interfaces/schemas/model-detections.schema.json` | One frame: `source` (simulated or hardware), `model_id`, `model_version`, `label_map_id`, and per detection the model's own `label`, `confidence`, `bearing_rad`, `range_m`, `width_rad` (camera frame) |
| Label maps | `ai_interfaces/schemas/label-maps.json` | Model labels → ATHAR classes (person, hazard, object, background). A label not in the map becomes `unknown`, never a guess |
| Adapter | `ModelOutputAdapter` in `ai_interfaces/perception.py` | Validates the document against the schema and maps the labels; invalid output is reported, never guessed |
| Robot step | `Perception.process_model_output` in `robotics/perception.py` | Projects detections with the robot's own pose; the simulated classifier uses the same path through `model_output()` |

From there the path is the same for both sources:

- tracks (`robotics/semantic.py`);
- `sim.semantic` with `source` and `model_version` (contract sim-1.9);
- Core's fusion;
- the dashboard's source badge;
- the reports' Source column.

Simulated and hardware observations never share a track or a fused entry. The engineer evaluation
counts only simulated ones, because only they have ground truth.

**At hardware integration**, the Raspberry Pi model adds three things:

- a converter from its own output (for SCTNet: a segmentation mask plus depth) to
  `athar-model-detections-1`;
- its label map, from the AI team (O-05);
- a call to `process_model_output`.

The dashboard, the messages and the reports do not change.

`example-hardware-labels-1` and `hardware_frame_example.json` are **examples only**, not the AI
team's model.

**Status:** the interface is Software verified (`tests/test_perception_interface.py`). Hardware
inference is Deferred: no real model output has been run through it yet.

## Where the model lives

ATHAR Core trains the model on its first start, in about 10 s. It writes it to `models/`, which
is git-ignored, and reuses it while `VERSION` in `simulation/perception_training.py` is unchanged.
To train it again, delete `models/`.
