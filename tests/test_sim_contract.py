"""Checks the simulator extension schema (sim-1.5) against its valid and invalid examples."""
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from communication.contracts import SIM_SCHEMA, validate

EXAMPLES = SIM_SCHEMA.parent / "examples"
VALID = sorted((EXAMPLES / "valid").glob("*.json"))
INVALID = sorted((EXAMPLES / "invalid").glob("*.json"))

# Where each invalid example must fail, so it cannot be "rejected" for an unrelated reason.
EXPECTED_ERROR = {
    "lab_request_unknown_kind": "'reboot' is not one of",
    "lab_result_from_gs": "'GS' is not one of ['R01', 'R02']",
    "lab_result_negative_rtt": "less than the minimum of 0",
    "mission_report_from_gs": "'GS' is not one of ['R01', 'R02']",
    "mission_unknown_state": "payload/mission",
    "old_sim_version": "unknown schema_version 'sim-1.0'",
    "scout_deploy_to_r01": "'R02' was expected",
    "scout_shutdown_without_reason": "'reason' is a required property",
    "skip_without_waypoint": "'waypoint_id' is a required property",
    "sortie_report_from_gs": "sender_id: 'R01' was expected",
    "store_ack_from_r02": "'R02' is not one of ['R01', 'GS']",
    "map_update_from_gs": "'GS' is not one of ['R01', 'R02']",
    "autonomy_from_r02": "'R01' was expected",
    "semantic_confirmed_victim_from_robot": "'victim' is not one of",
    "frame_from_gs": "'GS' is not one of ['R01', 'R02']",
    "semantic_without_source": "'source' is a required property",
    "frame_png": "'jpeg-base64' was expected",
    "store_ack_empty": "should be non-empty",
    "sync_chunk_from_r01": "sender_id: 'R02' was expected",
    "start_without_replace": "'replace' is a required property",
    "start_without_waypoints": "should be non-empty",
    "waypoint_id_with_space": "does not match",
}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_schema_is_well_formed():
    Draft202012Validator.check_schema(load(SIM_SCHEMA))


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_examples(path):
    assert validate(load(path)) == []


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_examples_fail_for_the_stated_reason(path):
    errors = validate(load(path))
    assert any(EXPECTED_ERROR[path.stem] in e for e in errors), errors


def test_every_example_is_covered():
    assert len(VALID) >= 5 and sorted(p.stem for p in INVALID) == sorted(EXPECTED_ERROR)
