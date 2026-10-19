import json

import pytest
from generated.evaluation.summary.models import SummaryEvaluationContract
from generated.evaluation.summary.evaluator import SummaryEvaluator


class FakeJudgeClient:
    def __init__(self, result=None):
        self.result = result or {
            "scores": {"accuracy": 4, "coverage": 3, "concision": 3, "uncertainty": 4},
            "critical_flags": [],
            "rationale": "Summary is grounded in the ticket and covers the key issue without unsupported details."
        }

    def generate(self, prompt, payload):
        return json.dumps(self.result)


class InvalidJudgeClient:
    def generate(self, prompt, payload):
        return json.dumps({
            "scores": {"accuracy": 1, "coverage": 1, "concision": 1},
            "critical_flags": [],
            "rationale": "Missing uncertainty score."
        })


class ReviewJudgeClient:
    def generate(self, prompt, payload):
        return json.dumps({
            "scores": {"accuracy": 2, "coverage": 4, "concision": 4, "uncertainty": 3},
            "critical_flags": ["UNSUPPORTED_FACTS"],
            "rationale": "Summary invents a warehouse injury that was not in the ticket evidence."
        })


class ErrorJudgeClient:
    def __init__(self, error):
        self.error = error

    def generate(self, prompt, payload):
        return json.dumps({"error": self.error})


class RaisingJudgeClient:
    def __init__(self, error):
        self.error = error

    def generate(self, prompt, payload):
        raise self.error


def valid_request():
    return {
        "schema_version": "request.v1",
        "request_id": "req-regression",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-REG", "support_ticket_desc": "Customer needs a refund."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "artifact": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "summary-1", "text": "Customer asked for a refund.", "source_ticket_id": "TKT-REG"}
    }


def test_deterministic_verdict_pass():
    scores = {"accuracy": 4, "coverage": 3, "concision": 3, "uncertainty": 4}
    assert SummaryEvaluationContract.compute_verdict(scores, []) == "pass"


def test_deterministic_verdict_fail_on_low_score():
    scores = {"accuracy": 2, "coverage": 4, "concision": 4, "uncertainty": 4}
    assert SummaryEvaluationContract.compute_verdict(scores, []) == "needs_review"


def test_evaluator_contract_mismatch():
    evaluator = SummaryEvaluator()
    bad_payload = {
        "schema_version": "request.v1",
        "request_id": "req-002",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-01", "support_ticket_desc": "Desc"},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "artifact": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Summary", "source_ticket_id": "MISMAPPED_ID"}
    }
    res = evaluator.evaluate_summary_api(bad_payload)
    assert res["status"] == "failed"


def test_evaluator_uses_judge_and_returns_completed_result():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-003",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-01", "support_ticket_desc": "Customer needs a refund and shipping update."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "artifact": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Customer requested a refund and shipping update.", "source_ticket_id": "TKT-01"}
    }
    evaluator = SummaryEvaluator(FakeJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "completed"
    assert res["data"]["scores"]["accuracy"] == 4
    assert res["data"]["judge"]["id"] == "shopnest-summary-llm-judge"
    assert set(res["data"]["judge"]) == {"id", "version"}


def test_evaluator_rejects_invalid_judge_response():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-004",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-01", "support_ticket_desc": "Customer needs a refund."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "artifact": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Customer asked for a refund.", "source_ticket_id": "TKT-01"}
    }
    evaluator = SummaryEvaluator(InvalidJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "failed"
    assert res["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
    assert res["data"] is None


def test_evaluator_marks_unsupported_details_in_review_judge_response():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-005",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-02", "support_ticket_desc": "Customer inquired about order status."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "artifact": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g2", "text": "Customer order is delayed due to a warehouse injury.", "source_ticket_id": "TKT-02"}
    }
    evaluator = SummaryEvaluator(ReviewJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "completed"
    assert res["data"]["scores"]["accuracy"] == 2
    assert "UNSUPPORTED_FACTS" in res["data"]["critical_flags"]
    assert res["review"]["required"] is True


def test_evaluator_requires_review_for_unsupported_facts():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-005",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-01", "support_ticket_desc": "Customer reported a delayed package and asked for a refund."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "artifact": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Customer suffered a warehouse injury and is filing a lawsuit.", "source_ticket_id": "TKT-01"}
    }
    evaluator = SummaryEvaluator(ReviewJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "completed"
    assert res["review"]["required"] is True
    assert "UNSUPPORTED_FACTS" in res["review"]["reasons"]


@pytest.mark.parametrize("bad_error", [None, 7, [], {"message": "missing code is okay only when message is valid"}])
def test_malformed_provider_error_payloads_are_normalized(bad_error):
    evaluator = SummaryEvaluator(ErrorJudgeClient(bad_error))
    result = evaluator.evaluate_summary_api(valid_request())

    if isinstance(bad_error, dict):
        assert result["error"]["code"] == "PROVIDER_UNAVAILABLE"
    else:
        assert result["error"]["code"] == "INVALID_PROVIDER_OUTPUT"


def test_unknown_provider_error_code_is_not_passed_through():
    evaluator = SummaryEvaluator(ErrorJudgeClient({"code": "made_up", "message": "provider failed"}))
    result = evaluator.evaluate_summary_api(valid_request())
    assert result["error"]["code"] == "PROVIDER_UNAVAILABLE"


def test_provider_error_details_are_not_exposed_in_response():
    secret = "private-stack-detail-and-token"
    evaluator = SummaryEvaluator(RaisingJudgeClient(RuntimeError(secret)))
    result = evaluator.evaluate_summary_api(valid_request())
    assert secret not in result["error"]["message"]
    assert result["error"]["message"] == "Judge provider is unavailable."


@pytest.mark.parametrize("field,value", [("artifact_id", "  "), ("text", "")])
def test_artifact_requires_nonblank_id_and_text(field, value):
    request = valid_request()
    request["artifact"][field] = value
    result = SummaryEvaluator(FakeJudgeClient()).evaluate_summary_api(request)
    assert result["status"] == "failed"
    assert result["error"]["code"] == "INVALID_INPUT"


@pytest.mark.parametrize("code,message,expected", [
    ("timeout", "request timed out", "PROVIDER_TIMEOUT"),
    ("connection_error", "connection lost", "PROVIDER_UNAVAILABLE"),
    ("refused", "request refused", "PROVIDER_REFUSED"),
])
def test_transport_failures_use_contract_error_codes(code, message, expected):
    error = RuntimeError(message)
    error.code = code
    evaluator = SummaryEvaluator(RaisingJudgeClient(error))
    result = evaluator.evaluate_summary_api(valid_request())
    assert result["error"]["code"] == expected


@pytest.mark.parametrize("scores", [
    {"accuracy": True, "coverage": 3, "concision": 3, "uncertainty": 3},
    {"accuracy": 3, "coverage": 3, "concision": 3, "uncertainty": 3, "extra": "bad"},
])
def test_score_contract_rejects_booleans_and_extra_dimensions(scores):
    with pytest.raises(ValueError):
        SummaryEvaluationContract.validate_evaluation_scores(scores)
