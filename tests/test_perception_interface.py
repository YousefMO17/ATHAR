"""ATH-604 / D-62: model-independent perception output, label maps, simulated vs hardware observations."""
import json
import math
import pathlib

import pytest
from jsonschema import Draft202012Validator

from ai_interfaces import perception as backends
from backend.semantic import SemanticView
from mapping.model import Entity
from robotics.hardware import Pose
from robotics.perception import Perception
from robotics.semantic import SemanticMap
from simulation import perception_training
from simulation.camera import Camera
from mapping.provider import MapCatalog
from simulation.world import World

SCHEMAS = pathlib.Path(backends.SCHEMAS)
HARDWARE = json.loads((SCHEMAS / "examples/valid/hardware_frame_example.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("models")
    perception_training.train(folder)
    return folder


def test_model_output_examples_are_validated():
    v = Draft202012Validator(json.loads((SCHEMAS / "model-detections.schema.json").read_text(encoding="utf-8")))
    for f in (SCHEMAS / "examples/valid").glob("*.json"):
        assert not list(v.iter_errors(json.loads(f.read_text(encoding="utf-8")))), f.name
    for f in (SCHEMAS / "examples/invalid").glob("*.json"):
        assert list(v.iter_errors(json.loads(f.read_text(encoding="utf-8")))), f.name
    adapter = backends.ModelOutputAdapter()
    with pytest.raises(backends.InvalidModelOutput):
        adapter.convert(json.loads((SCHEMAS / "examples/invalid/no_source.json").read_text(encoding="utf-8")))


def test_labels_are_mapped_and_an_unmapped_label_is_unknown_never_a_guess():
    doc = json.loads(json.dumps(HARDWARE))
    doc["detections"].append({"label": "cat", "confidence": 0.9, "bearing_rad": 0.0, "range_m": 1.0, "width_rad": 0.1})
    classes = [d.cls for _, d in backends.ModelOutputAdapter().convert(doc)]
    assert classes == ["person", "hazard", "unknown"]
    assert all(v in backends.CLASSES for m in backends.label_maps().values() for v in m.values())


def test_the_simulated_classifier_speaks_the_same_format(model_dir):
    env = MapCatalog().load("synthetic-apartment-a01")
    cam = Camera(World(env), env.entities, seed=3)
    doc = backends.load(model_dir).model_output(cam.frame(-4.0, -1.5, 0.0), 1.0)
    v = Draft202012Validator(json.loads((SCHEMAS / "model-detections.schema.json").read_text(encoding="utf-8")))
    assert not list(v.iter_errors(doc)) and doc["source"] == "simulated"


def test_a_hardware_frame_replaces_simulation_without_other_changes(model_dir):
    """The same robot step takes a Raspberry Pi frame; observations say `hardware`, tracks and Core's
    entries never mix it with simulated perception, and the engineer evaluation ignores it."""
    perception = Perception(backends.load(model_dir), "R02")
    obs = perception.process_model_output(Pose(0.0, 0.0, 0.0), HARDWARE, 3.0)
    assert {o["source"] for o in obs} == {"hardware"} and obs[0]["model_version"] == "0.0-example"
    assert math.isclose(obs[0]["x_m"], 3.1 * math.cos(-0.3), abs_tol=1e-3)
    sim = dict(obs[0], source="simulated", backend="athar-sim-classifier", model_version="sim-classifier-1")
    m = SemanticMap("R02")
    for k in range(3):
        m.add([dict(obs[0], sim_time_s=k), dict(sim, sim_time_s=k)])
    assert sorted(t.source for t in m.tracks if t.cls == "person") == ["hardware", "simulated"]
    view = SemanticView([Entity("p", "person", obs[0]["x_m"], obs[0]["y_m"])])
    for i, t in enumerate(m.tracks):
        view.ingest("R02", f"m{i}", {"sim_time_s": 3, **t.payload("R02")}, 100, False)
    people = [e for e in view.fused() if e["class"] == "person"]
    assert sorted(e["source"] for e in people) == ["hardware", "simulated"]
    assert view.evaluation()["observed_entries"] == 1  # the simulated one only


def test_invalid_hardware_output_is_reported_not_guessed(model_dir):
    perception = Perception(backends.load(model_dir), "R01")
    bad = dict(HARDWARE, label_map_id="nobody-knows")
    assert perception.process_model_output(Pose(0, 0, 0), bad, 1.0) == []
    assert "unknown label map" in perception.view()["error"]


def test_command_center_does_not_depend_on_sctnet():
    root = pathlib.Path(__file__).resolve().parents[1]
    reqs = " ".join((root / f).read_text(encoding="utf-8").lower() for f in ("requirements.txt", "requirements-dev.txt"))
    assert not any(name in reqs for name in ("torch", "mmseg", "mmcv", "sctnet"))
    status = backends.SCTNetBackend().status()
    assert status["available"] is False and "Raspberry Pi" in status["reason"]
