"""ATH-602: tracked semantic observations, durable messaging, fusion and operator review."""
import time

import pytest

from backend.semantic import SemanticView
from communication.durable import data_class
from mapping.model import Entity
from robotics.semantic import SemanticMap


def det(cls, x, y, t, conf=0.9):
    return {"class": cls, "confidence": conf, "backend": "athar-sim-classifier", "x_m": x, "y_m": y,
            "range_m": 2.0, "bearing_rad": 0.0, "size_m": 0.5, "sim_time_s": t}


def test_noisy_detections_become_one_track_and_unknown_never_votes():
    m = SemanticMap("R02")
    m.add([det("person", 1.0, 1.0, 0)])
    assert m.tracks[0].status == "candidate" and m.tracks[0].payload("R02")["label"] == "possible person"
    m.add([det("unknown", 1.1, 0.9, 1, 0.4), det("person", 0.95, 1.05, 2)])
    m.add([det("object", 1.05, 1.0, 3), det("person", 1.0, 1.02, 4)])
    m.add([det("hazard", 5.0, 5.0, 5)])
    person = m.tracks[0]
    assert len(m.tracks) == 2 and person.votes == {"person": 3, "object": 1}
    assert person.cls == "person" and person.status == "observed"
    assert [t.id for t in m.changed()] == ["R02-T1", "R02-T2"] and m.changed() == []


def test_semantic_messages_are_durable():
    assert data_class({"type": "sim.semantic", "payload": {}}) == "semantic"


def test_core_fuses_both_robots_and_only_the_operator_confirms_a_victim():
    view = SemanticView([Entity("p1", "person", 1.0, 1.0), Entity("h1", "hazard", 4.0, 0.0)])
    m1, m2 = SemanticMap("R01"), SemanticMap("R02")
    for k in range(3):
        m1.add([det("person", 1.1, 1.0, k)])
        m2.add([det("person", 0.9, 1.05, k)])
    m2.add([det("object", 8.0, 8.0, 4)] * 1)
    view.ingest("R01", "m1", {"sim_time_s": 3, **m1.tracks[0].payload("R01")}, 500, False)
    view.ingest("R02", "m2", {"sim_time_s": 3, **m2.tracks[0].payload("R02")}, 500, True)
    view.ingest("R02", "m2", {"sim_time_s": 3, **m2.tracks[0].payload("R02")}, 500, True)  # duplicate
    view.ingest("R02", "m3", {"sim_time_s": 4, **m2.tracks[1].payload("R02")}, 500, False)
    entries = view.fused()
    person = next(e for e in entries if e["class"] == "person")
    assert person["observers"] == ["R01", "R02"] and person["label"] == "possible person"
    assert view.received == {"R01": 1, "R02": 2} and view.replayed == 1
    assert view.review(person["id"], "confirmed", "t")["label"] == "confirmed victim (operator)"
    with pytest.raises(ValueError):
        view.review(person["id"], "victim", "t")
    ev = view.evaluation()
    assert ev["people_found"] == 1 and ev["correct"] == 1 and ev["missed"] == 1 and ev["false_positives"] == 0


# ---- the whole path with real robot processes over MQTT ---------------------------------------
from backend.broker import BrokerManager  # noqa: E402
from tests.test_exploration import run_autonomy, start_when_ready  # noqa: E402
from tests.test_sortie import rescue  # noqa: E402,F401


@pytest.mark.skipif(not BrokerManager.locate(), reason="Mosquitto is not installed")
def test_the_robots_report_a_possible_person_that_the_operator_can_confirm(rescue):
    core = rescue()
    core.insert_map("synthetic-apartment-a01", "unknown")
    start_when_ready(core)
    run_autonomy(core, 1500)
    view = core.snapshot()["semantic"]
    people = [e for e in view["entries"] if e["class"] == "person" and e["status"] == "observed"]
    assert people, view["entries"]
    assert all(e["label"] == "possible person" for e in people)
    assert view["evaluation"]["people_found"] == 1
    assert view["comparison"]["semantic_bytes"]["R01"] > 0 and view["comparison"]["raw_bytes"]["R01"] > 0
    entry = core.review_semantic(people[0]["id"], "confirmed")
    assert entry["label"] == "confirmed victim (operator)"
    assert any(e["code"] == "SEMANTIC_REVIEWED" for e in core.snapshot()["events"])
