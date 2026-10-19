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
        "generation": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Summary", "source_ticket_id": "MISMAPPED_ID"}
    }
    res = evaluator.evaluate_summary_api(bad_payload)
    assert res["status"] == "failed"


def test_evaluator_uses_judge_and_returns_completed_result():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-003",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-01", "support_ticket_desc": "Customer needs a refund and shipping update."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "generation": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Customer requested a refund and shipping update.", "source_ticket_id": "TKT-01"}
    }
    evaluator = SummaryEvaluator(FakeJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "completed"
    assert res["data"]["scores"]["accuracy"] == 4
    assert res["data"]["judge"]["id"] == "shopnest-summary-llm-judge"


def test_evaluator_rejects_invalid_judge_response():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-004",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-01", "support_ticket_desc": "Customer needs a refund."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "generation": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Customer asked for a refund.", "source_ticket_id": "TKT-01"}
    }
    evaluator = SummaryEvaluator(InvalidJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "failed"
    assert res["error"]["code"] == "invalid_judge_response"
    assert res["data"] is None


def test_evaluator_marks_unsupported_details_in_review_judge_response():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-005",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-02", "support_ticket_desc": "Customer inquired about order status."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "generation": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g2", "text": "Customer order is delayed due to a warehouse injury.", "source_ticket_id": "TKT-02"}
    }
    evaluator = SummaryEvaluator(ReviewJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "needs_review"
    assert res["data"]["scores"]["accuracy"] == 2
    assert "UNSUPPORTED_FACTS" in res["data"]["critical_flags"]
    assert res["review"]["required"] is True


def test_evaluator_requires_review_for_unsupported_facts():
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-005",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-01", "support_ticket_desc": "Customer reported a delayed package and asked for a refund."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "generation": {"schema_version": "generation.v1", "kind": "agent_summary", "artifact_id": "g1", "text": "Customer suffered a warehouse injury and is filing a lawsuit.", "source_ticket_id": "TKT-01"}
    }
    evaluator = SummaryEvaluator(ReviewJudgeClient())
    res = evaluator.evaluate_summary_api(payload)

    assert res["status"] == "needs_review"
    assert res["review"]["required"] is True
    assert "UNSUPPORTED_FACTS" in res["review"]["reasons"]
