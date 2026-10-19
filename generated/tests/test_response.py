import pytest
from generated.evaluation.response.models import ResponseEvaluationContract
from generated.evaluation.response.evaluator import ResponseEvaluator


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
    bad_payload = {
        "schema_version": "request.v1",
        "request_id": "req-res-999",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-100", "support_ticket_desc": "Desc"},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "generation": {
            "schema_version": "generation.v1",
            "kind": "customer_response",
            "artifact_id": "gen-1",
            "text": "Empathetic reply draft.",
            "source_ticket_id": "MISMAPPED_TKT_ID",
        },
    }
    res = evaluator.evaluate_response_api(bad_payload)
    assert res["status"] == "failed"
    assert "Artifact mismatch" in res["error"]["message"]
    assert res["review"]["required"] is True


def test_response_evaluator_no_judge_client_fails_closed():
    evaluator = ResponseEvaluator()
    payload = {
        "schema_version": "request.v1",
        "request_id": "req-res-no-judge",
        "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-101", "support_ticket_desc": "Customer needs help with a delayed shipment."},
        "decision": {"schema_version": "decision.v1", "provider": {"id": "p1"}},
        "artifact": {
            "schema_version": "generation.v1",
            "kind": "customer_response",
            "artifact_id": "gen-2",
            "text": "I can help track the shipment. Please share your order number.",
            "source_ticket_id": "TKT-101",
        },
    }
    res = evaluator.evaluate_response_api(payload)
    assert res["status"] == "failed"
    assert res["error"]["code"] == "judge_unavailable"
    assert res["review"]["required"] is True
