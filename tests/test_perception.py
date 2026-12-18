"""ATH-601: simulated camera, the simulation classifier and the robot's perception step."""
import math

import numpy as np
import pytest

from ai_interfaces import perception as backends
from mapping.provider import MapCatalog
from robotics.hardware import Pose
from robotics.perception import Perception
from simulation import perception_training
from simulation.appearance import CLASSES, dataset
from simulation.camera import Camera
from simulation.world import World


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("models")
    perception_training.train(folder)
    return folder


def test_the_camera_never_hands_over_what_the_simulator_knows():
    env = MapCatalog().load("synthetic-apartment-a01")
    person = next(e for e in env.entities if e.kind == "person")
    cam = Camera(World(env), env.entities, seed=3)
    # stand 2 m west of the person, facing it
    blobs = cam.frame(person.x - 2.0, person.y, 0.0)
    near = [b for b in blobs if abs(b["bearing_rad"]) < 0.2]
    assert near and abs(near[0]["range_m"] - (2.0 - person.radius_m)) < 0.06
    for blob in blobs:
        assert set(blob) == {"bearing_rad", "range_m", "width_rad", "features"}  # no kind, no id


def test_walls_hide_entities():
    env = MapCatalog().load("synthetic-narrow-passage")
    person = next(e for e in env.entities if e.kind == "person")
    cam = Camera(World(env), env.entities, clutter_rate=0.0, seed=1)
    # from the start room, looking towards the person beyond the passage walls, off the passage axis
    blobs = cam.frame(-4.0, 2.0, math.atan2(person.y - 2.0, person.x + 4.0))
    assert all(b["range_m"] < math.dist((-4.0, 2.0), (person.x, person.y)) - 0.5 for b in blobs)


def test_classifier_metrics_are_measured_on_a_held_out_set(model_dir):
    meta = backends.load(model_dir).status()
    m = meta["metrics"]
    assert meta["backend"] == "athar-sim-classifier" and m["test_samples"] == 3000
    assert m["accuracy_without_unknown"] > 0.8 and m["per_class"]["person"]["recall"] > 0.9
    cm = np.array(m["confusion_matrix"]["rows_true_cols_predicted"])
    assert cm.sum() == 3000 and m["confusion_matrix"]["labels"] == list(CLASSES)
    # the same seeds give the same model and the same numbers
    again = perception_training.train(model_dir)["metrics"]
    assert again["accuracy_without_unknown"] == m["accuracy_without_unknown"]


def test_low_confidence_is_unknown_and_sctnet_never_answers(model_dir):
    backend = backends.load(model_dir)
    # an implausible blob halfway between every class
    odd = {"features": [1.0, 0.9, 45.0, 0.5, 0.05, 0.4], "range_m": 3.9}
    x, _, r = dataset(200, 99)
    results = backend.classify([{"features": list(f), "range_m": float(d)} for f, d in zip(x, r)] + [odd])
    assert all(d.backend == "athar-sim-classifier" for d in results)
    assert {d.cls for d in results} <= {*CLASSES, "unknown"}
    sct = backends.SCTNetBackend()
    assert sct.status()["available"] is False and "deferred to hardware integration" in sct.status()["reason"]
    with pytest.raises(RuntimeError):
        sct.classify([odd])


def test_robot_projects_detections_with_its_own_pose(model_dir):
    env = MapCatalog().load("synthetic-apartment-a01")
    person = next(e for e in env.entities if e.kind == "person")
    cam = Camera(World(env), env.entities, clutter_rate=0.0, seed=5)
    perception = Perception(backends.load(model_dir), "R01")
    found = []
    for k in range(10):
        pose = Pose(person.x - 2.0, person.y, 0.0)
        found += perception.process(pose, cam.frame(pose.x_m, pose.y_m, pose.yaw_rad), float(k))
    people = [d for d in found if d["class"] == "person"]
    assert len(people) >= 7  # measured with these seeds; a detection is a possible person only
    for d in people:
        assert math.dist((d["x_m"], d["y_m"]), (person.x, person.y)) < person.radius_m + 0.1
    assert perception.view()["backend"] == "athar-sim-classifier"
