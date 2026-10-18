import pytest
from generated.evaluation.summary.models import SummaryEvaluationContract
from generated.evaluation.summary.evaluator import SummaryEvaluator

def test_deterministic_verdict_pass():
    scores = {"accuracy": 4, "coverage": 3, "concision": 3, "uncertainty": 4}
    assert SummaryEvaluationContract.compute_verdict(scores, []) == "completed"

def test_deterministic_verdict_fail_on_low_score():
    scores = {"accuracy": 2, "coverage": 4, "concision": 4, "uncertainty": 4}
    assert SummaryEvaluationContract.compute_verdict(scores, []) == "failed"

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
