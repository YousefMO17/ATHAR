"""ATH-403: deterministic mission reports, partial reports, Arabic RTL and PDF."""
import csv
import io
import json
import shutil

import pytest

from backend import report as reports

RECORD = {
    "exploration_id": "e0d6a1f2-0000-4000-8000-000000000001", "experiment_id": "EXP-1", "map_id": "synthetic-narrow-passage",
    "map_name": "Narrow Passage Test (synthetic)", "knowledge": "unknown", "deploy_scout": True, "link_profile": "OFF",
    "state": "COMPLETED", "reason": "scout recovered", "started_at": "2026-12-18T10:00:00.000Z",
    "updated_at": "2026-12-18T10:01:30.000Z", "sim_time_s": 81.0, "coverage_pct_jaafar": 53.9, "coverage_pct_sfaroot": 95.9,
    "coverage_pct_combined": 100.0, "free_marked_wrongly": 0, "sortie_used": True, "sortie_state": "DOCKED_OFF",
    "rendezvous_version": 1, "rendezvous": {"version": 1, "x_m": -1.53, "y_m": -0.24, "yaw_rad": -0.1, "reason": "deploy pose"},
    "decision_log": [{"at_s": 6.0, "decision": "DEPLOY_SCOUT", "reason": "narrow passage"}],
    "possible_persons": 1, "confirmed_victims": 0, "rejected": 0,
    "semantic_entries": [{"id": "S-R02-T1", "class": "person", "label": "possible person", "status": "observed",
                          "x_m": 4.0, "y_m": 1.5, "observers": ["R02"]}],
}


def test_the_same_record_gives_the_same_report_bytes():
    a, b = reports.build(RECORD), reports.build(json.loads(json.dumps(RECORD)))
    assert reports.to_json(a) == reports.to_json(b)
    assert reports.to_csv(a) == reports.to_csv(b)
    for lang in ("en", "ar"):
        assert reports.to_html(a, lang, b"png") == reports.to_html(b, lang, b"png")
    content = json.loads(reports.to_json(a))
    assert content["partial"] is False and content["source"] == "simulated"


def test_an_unfinished_run_gives_a_partial_report_that_says_so_and_invents_nothing():
    aborted = {**RECORD, "state": "ABORTED", "reason": "exploring mission cancelled", "coverage_pct_sfaroot": None}
    content = reports.build(aborted)
    assert content["partial"] is True
    page = reports.to_html(content, "en")
    assert 'data-partial="true"' in page and "Partial report" in page and "exploring mission cancelled" in page
    assert "unavailable%" not in page and ">unavailable<" in page
    rows = list(csv.reader(io.StringIO(reports.to_csv(content).decode("utf-8-sig"))))
    assert dict(zip(rows[0], rows[1]))["partial"] == "True"


def test_arabic_report_is_right_to_left_and_keeps_ids_and_numbers_isolated():
    page = reports.to_html(reports.build(RECORD), "ar")
    assert '<html lang="ar" dir="rtl">' in page and "تقرير مهمة أثر" in page
    assert "شخص" in page or "أشخاص محتملون" in page
    assert "<bdi>DEPLOY_SCOUT</bdi>" in page  # Latin identifiers inside Arabic text stay in order
    assert "الشخص المحتمل ليس ضحية مؤكدة" in page


@pytest.mark.skipif(shutil.which("chrome") is None and not __import__("pathlib").Path(
    r"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe").exists() and shutil.which("google-chrome") is None,
    reason="Google Chrome is not installed")
def test_pdf_in_arabic():
    pytest.importorskip("playwright")
    pdf = reports.to_pdf(reports.to_html(reports.build(RECORD), "ar"))
    assert pdf[:5] == b"%PDF-" and len(pdf) > 5000


def test_an_operator_review_after_the_end_reaches_the_saved_record(tmp_path):
    from backend.core import Core
    from backend.semantic import SemanticView
    from backend.settings import Deployment
    from mapping.model import Entity
    from robotics.semantic import SemanticMap
    core = Core(Deployment(data_dir=tmp_path), realtime=False)
    core.semantic = SemanticView([Entity("p", "person", 1.0, 1.0)])
    m = SemanticMap("R01")
    for k in range(3):
        m.add([{"class": "person", "confidence": 0.9, "backend": "x", "x_m": 1.0, "y_m": 1.0, "range_m": 2.0,
                "bearing_rad": 0.0, "size_m": 0.5, "sim_time_s": k}])
    core.semantic.ingest("R01", "m", {"sim_time_s": 3, **m.tracks[0].payload("R01")}, 100, False)
    core._exploration = {"exploration_id": "x1", "state": "COMPLETED", "confirmed_victims": 0}
    entry = core.semantic.fused()[0]
    core.review_semantic(entry["id"], "confirmed")
    saved = core.archive.all("explorations")[0]
    assert saved["confirmed_victims"] == 1 and saved["state"] == "COMPLETED"
    page = reports.to_html(reports.build(saved), "en")
    assert "confirmed victim (operator)" in page
