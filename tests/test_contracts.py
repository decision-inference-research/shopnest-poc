"""Contract rules from HQ28 / result.v1, plus every WS1 fixture validates."""

import json

import pytest
from pydantic import ValidationError

from backend.common.contracts import GenerationRequest, OperationRequest, Result
from backend.common.envelope import failure, success
from tests.conftest import FIXTURES, decision


def _req(**ticket):
    t = {"schema_version": "ticket.v1", "support_ticket_id": "TKT-1", "support_ticket_desc": "Late order"}
    t.update(ticket)
    return {"schema_version": "request.v1", "request_id": "run-1", "ticket": t}


def test_valid_request_parses():
    assert OperationRequest.model_validate(_req()).ticket.support_ticket_id == "TKT-1"


@pytest.mark.parametrize(
    "ticket_patch",
    [
        {"support_ticket_desc": ""},
        {"support_ticket_desc": "   "},
        {"support_ticket_id": ""},
        {"support_ticket_id": 1},  # wrong type: ids are strings
        {"support_ticket_desc": 42},
        {"schema_version": "ticket.v2"},
    ],
)
def test_invalid_ticket_fields_rejected(ticket_patch):
    with pytest.raises(ValidationError):
        OperationRequest.model_validate(_req(**ticket_patch))


def test_missing_field_rejected():
    body = _req()
    del body["ticket"]["support_ticket_desc"]
    with pytest.raises(ValidationError):
        OperationRequest.model_validate(body)


def test_generation_request_decision_optional():
    assert GenerationRequest.model_validate(_req()).decision is None


def test_decision_rejects_unknown_label():
    with pytest.raises(ValidationError):
        decision(issue_type="teleportation_issue")


def test_failed_result_must_have_null_data_and_review():
    r = failure("run-1", "TKT-1", "provider_timeout", "x", retryable=True)
    assert r.data is None and r.review.required and r.error.retryable
    with pytest.raises(ValidationError):
        Result(request_id="r", support_ticket_id="t", status="failed", data=decision(), error=None, review={"required": True, "reasons": ["x"]})


def test_needs_review_keeps_data_and_reasons():
    r = success("run-1", "TKT-1", decision(), ["decision_uncertain", "decision_uncertain"])
    assert r.status == "needs_review" and r.data is not None and r.review.reasons == ["decision_uncertain"]


def test_completed_has_no_review():
    r = success("run-1", "TKT-1", decision())
    assert r.status == "completed" and not r.review.required


@pytest.mark.parametrize("path", sorted((FIXTURES / "ws1").glob("FX-*.json")), ids=lambda p: p.name)
def test_every_fixture_validates_against_contract(path):
    body = json.loads(path.read_text(encoding="utf-8"))
    if body.get("schema_version") == "request.v1":
        GenerationRequest.model_validate(body)
    else:
        Result.model_validate(body)
