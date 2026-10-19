import json

import pytest
from generated.evaluation.response.models import ResponseEvaluationContract
from generated.evaluation.response.evaluator import ResponseEvaluator


class FakeJudgeClient:
    def __init__(self, result):
        self.result = result

    def generate(self, prompt, payload):
        return json.dumps(self.result)


def valid_request():
    return {
        "schema_version": "request.v1",
        "request_id": "req-response-valid",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-VALID", "support_ticket_desc": "Customer asks for a delayed shipment update."},
        "decision": {
            "schema_version": "decision.v1",
            "provider": {"id": "test", "version": "1"},
            "issue_type": "delivery_issue",
            "customer_intent": "status_update",
            "next_action": "check_order_status",
            "needs_clarification": False,
            "missing_information": [],
            "uncertainty_reasons": [],
        },
        "artifact": {
            "schema_version": "generation.v1",
            "kind": "customer_response",
            "artifact_id": "reply-valid",
            "text": "I’m sorry for the delay. I’ll check the shipment status and update you.",
            "source_ticket_id": "TKT-VALID",
            "generator": {"id": "test", "version": "1"},
            "prompt_version": "response.v1",
            "unknowns": [],
        },
    }


def test_deterministic_response_verdict_pass():
    scores = {"grounding": 4, "empathy": 3, "clarity": 4, "next_step": 3}
    assert ResponseEvaluationContract.compute_verdict(scores, []) == "pass"


def test_deterministic_response_verdict_fail_on_low_score():
    scores = {"grounding": 2, "empathy": 4, "clarity": 4, "next_step": 4}
    assert ResponseEvaluationContract.compute_verdict(scores, []) == "needs_review"


def test_deterministic_response_verdict_fail_on_critical_flag():
    scores = {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}
    assert ResponseEvaluationContract.compute_verdict(scores, ["COMPLETED_ACTION_HALU"]) == "needs_review"


def test_response_evaluator_artifact_mismatch():
    evaluator = ResponseEvaluator()
    bad_payload = valid_request()
    bad_payload["artifact"]["source_ticket_id"] = "MISMAPPED_TKT_ID"
    res = evaluator.evaluate_response_api(bad_payload)
    assert res["status"] == "failed"
    assert res["error"]["code"] == "INVALID_INPUT"
    assert res["review"]["required"] is True


def test_response_evaluator_no_judge_client_fails_closed():
    evaluator = ResponseEvaluator()
    payload = valid_request()
    payload["request_id"] = "req-res-no-judge"
    res = evaluator.evaluate_response_api(payload)
    assert res["status"] == "failed"
    assert res["error"]["code"] == "PROVIDER_UNAVAILABLE"
    assert res["review"]["required"] is True


def test_successful_response_judge_preserves_artifact_id_and_validates_result():
    judge = FakeJudgeClient({
        "scores": {"grounding": 4, "empathy": 4, "clarity": 3, "next_step": 4},
        "critical_flags": [],
        "rationale": "The response is grounded, empathetic, clear, and gives an appropriate next step.",
    })
    result = ResponseEvaluator(judge).evaluate_response_api(valid_request())

    ResponseEvaluationContract.validate_result(result)
    assert result["status"] == "completed"
    assert result["data"]["artifact_id"] == "reply-valid"
    assert set(result["data"]["scores"]) == {"grounding", "empathy", "clarity", "next_step"}
    assert set(result["data"]["judge"]) == {"id", "version"}
