"""Checks the v1 message contract against its valid and invalid examples."""
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

SCHEMAS = Path(__file__).parents[1] / "communication" / "schemas"
SCHEMA = json.loads((SCHEMAS / "athar-message-v1.schema.json").read_text(encoding="utf-8"))
VALID = sorted((SCHEMAS / "examples" / "valid").glob("*.json"))
INVALID = sorted((SCHEMAS / "examples" / "invalid").glob("*.json"))

# Where each invalid example must fail, so it cannot be "rejected" for an unrelated reason.
EXPECTED_ERROR = {
    "assign_zone_without_fallback": "'fallback_pose' is a required property",
    "command_issued_by_r02": "'R02' is not one of ['R01', 'GS']",
    "command_marked_replayed": "False was expected",
    "command_without_ttl": "'ttl_ms' is a required property",
    "fallback_without_rgb": "'rgb' is a required property",
    "manifest_bad_hash": "'abc' does not match",
    "manifest_path_traversal": "'../../etc/passwd' does not match",
    "missing_session": "'session_id' is a required property",
    "mode_b_hidden_rgb": "should not be valid under",
    "mode_b_without_depth": "'depth' is a required property",
    "mode_b_without_mask": "'mask' is a required property",
    "pose_without_frame": "'frame' is a required property",
    "rejection_without_reason": "None is not of type 'string'",
    "unknown_field": "'extra' was unexpected",
    "unknown_schema_version": "'1.0' was expected",
    "unknown_source_label": "'live' is not one of",
}


def errors(path):
    message = json.loads(path.read_text(encoding="utf-8"))
    return [e.message for e in Draft202012Validator(SCHEMA).iter_errors(message)]


def test_schema_is_well_formed():
    Draft202012Validator.check_schema(SCHEMA)


def test_every_message_type_has_a_valid_example():
    covered = {json.loads(p.read_text(encoding="utf-8"))["type"] for p in VALID}
    assert covered == set(SCHEMA["properties"]["type"]["enum"])


def test_every_invalid_example_has_an_expected_error():
    assert {p.stem for p in INVALID} == set(EXPECTED_ERROR)


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_example_is_accepted(path):
    assert errors(path) == []


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_example_is_rejected_for_the_right_reason(path):
    found = errors(path)
    assert len(found) == 1, found
    assert EXPECTED_ERROR[path.stem] in found[0]
