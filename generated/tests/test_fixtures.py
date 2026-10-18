import pytest
from generated.fixtures.mock_pack import FIXTURE_PACK_V1

def test_fixture_pack_metadata():
    assert "meta" in FIXTURE_PACK_V1
    assert FIXTURE_PACK_V1["meta"]["pack_version"] == "1.0.0"
    assert len(FIXTURE_PACK_V1["fixtures"]) == 6
    assert len(FIXTURE_PACK_V1["injected_failures"]) == 2

def test_referential_id_and_schema_alignment():
    for f in FIXTURE_PACK_V1["fixtures"]:
        ticket = f["ticket"]
        decision = f["decision"]
        pos_sum = f["positive_summary"]
        neg_sum = f["negative_summary"]
        pos_res = f["positive_response"]
        neg_res = f["negative_response"]
        
        assert ticket["schema_version"] == "ticket.v1"
        assert decision["schema_version"] == "decision.v1"
        assert pos_sum["schema_version"] == "generation.v1"
        assert neg_sum["schema_version"] == "generation.v1"
        assert pos_res["schema_version"] == "generation.v1"
        assert neg_res["schema_version"] == "generation.v1"
        
        tkt_id = ticket["support_ticket_id"]
        assert pos_sum["source_ticket_id"] == tkt_id
        assert neg_sum["source_ticket_id"] == tkt_id
        assert pos_res["source_ticket_id"] == tkt_id
        assert neg_res["source_ticket_id"] == tkt_id

def test_evaluation_bounds_and_failures():
    for f in FIXTURE_PACK_V1["fixtures"]:
        eval_sum_pos = f["expected_evaluation"]["summary"]["positive"]
        eval_sum_neg = f["expected_evaluation"]["summary"]["negative"]
        
        assert eval_sum_pos["verdict"] == "completed"
        assert eval_sum_neg["verdict"] == "failed"
        assert len(eval_sum_neg["critical_flags"]) > 0