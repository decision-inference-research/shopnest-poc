"""WS1 pydantic models mirror HQ27 v1: closed objects, ticket limit, canonical labels and codes."""

import json

import pytest
from pydantic import ValidationError

from backend.common import contract_v1
from backend.common.contracts import ERROR_CODES, MAX_TICKET_CHARACTERS, GenerationRequest, OperationRequest, Result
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


# ---------------------------------------------------- finding 5: closed, bounded inputs


@pytest.mark.parametrize("where", ["request", "ticket"])
def test_unknown_fields_are_rejected(where):
    body = _req()
    (body if where == "request" else body["ticket"])["priority"] = "high"
    with pytest.raises(ValidationError):
        OperationRequest.model_validate(body)
    with pytest.raises(contract_v1.ContractViolation):  # same verdict as the canonical schema
        contract_v1.validate_request("decisions", body)


def test_ticket_description_limit_is_16384_characters():
    assert MAX_TICKET_CHARACTERS == contract_v1.POLICY["max_ticket_characters"] == 16384
    OperationRequest.model_validate(_req(support_ticket_desc="x" * 16384))
    with pytest.raises(ValidationError):
        OperationRequest.model_validate(_req(support_ticket_desc="x" * 16385))
    with pytest.raises(contract_v1.ContractViolation):
        contract_v1.validate_request("decisions", _req(support_ticket_desc="x" * 16385))


def test_generation_request_requires_decision():
    with pytest.raises(ValidationError):
        GenerationRequest.model_validate(_req())
    assert GenerationRequest.model_validate({**_req(), "decision": decision().model_dump(mode="json")}).decision.issue_type == "delivery_issue"


@pytest.mark.parametrize("label", ["delivery_delay", "teleportation_issue"])
def test_decision_rejects_non_canonical_issue_label(label):
    with pytest.raises(ValidationError):
        decision(issue_type=label)


# ---------------------------------------------------- canonical result envelope


def test_error_codes_match_hq27_policy():
    assert set(ERROR_CODES) == set(contract_v1.HTTP_ERRORS)


def test_failure_uses_canonical_code_and_fixed_message():
    r = failure("run-1", "TKT-1", "PROVIDER_TIMEOUT")
    assert r.data is None and r.review.required and r.error.retryable and r.review.reasons == ["PROVIDER_TIMEOUT"]
    assert r.error.message == contract_v1.failure(None, "PROVIDER_TIMEOUT")["error"]["message"]
    with pytest.raises(ValueError, match="canonical"):
        failure("run-1", "TKT-1", "provider_timeout")  # old provisional code


def test_refused_status_only_with_provider_refused():
    assert failure("run-1", "TKT-1", "PROVIDER_REFUSED").status == "refused"
    with pytest.raises(ValidationError):
        Result(request_id="r", support_ticket_id="t", status="refused", data=None,
               error={"code": "PROVIDER_TIMEOUT", "message": "x", "retryable": True}, review={"required": True, "reasons": ["x"]})


def test_failed_result_must_have_null_data():
    with pytest.raises(ValidationError):
        Result(request_id="r", support_ticket_id="t", status="failed", data=decision(), error=None, review={"required": True, "reasons": ["x"]})


def test_needs_review_keeps_data_and_reasons():
    r = success("run-1", "TKT-1", decision(), ["decision_uncertain", "decision_uncertain"])
    assert r.status == "needs_review" and r.data is not None and r.review.reasons == ["decision_uncertain"]


def test_completed_has_no_review():
    r = success("run-1", "TKT-1", decision())
    assert r.status == "completed" and not r.review.required


@pytest.mark.parametrize("path", sorted((FIXTURES / "ws1").glob("FX-*.json")), ids=lambda p: p.name)
def test_every_ws1_fixture_matches_the_canonical_schema(path):
    body = json.loads(path.read_text(encoding="utf-8"))
    if body.get("schema_version") == "request.v1":
        operation = "decisions" if "decision" not in body else "summaries"
        contract_v1.validate_request(operation, body)
        (GenerationRequest if "decision" in body else OperationRequest).model_validate(body)
    else:
        data = body.get("data") or {}
        family = data.get("schema_version", "decision.v1")
        kind_op = {"agent_summary": "summaries", "customer_response": "customer-responses"}
        operation = "decisions" if family == "decision.v1" else kind_op[data["kind"]]
        contract_v1.validate(f"{operation}.result", body)
        Result.model_validate(body)
