import pytest
from generated.fixtures.mock_pack import FIXTURE_PACK_V1, FIXTURE_PACK_JSON_V1


def test_fixture_pack_metadata():
    assert "meta" in FIXTURE_PACK_V1
    assert FIXTURE_PACK_V1["meta"]["pack_version"] == "1.0.0"
    assert FIXTURE_PACK_V1["meta"]["schema_version"] == "mock_pack.v1"
    assert FIXTURE_PACK_V1["meta"]["publication_status"] == "human_reviewed_pre_walkthrough"
    assert FIXTURE_PACK_V1["meta"]["classroom_pack"] is True
    assert len(FIXTURE_PACK_V1["fixtures"]) == 8
    assert len(FIXTURE_PACK_V1["injected_failures"]) == 2
    assert "fixture_set" in FIXTURE_PACK_V1["meta"]
    assert "source_reference" in FIXTURE_PACK_V1["meta"]
    assert FIXTURE_PACK_JSON_V1


def test_referential_id_and_schema_alignment():
    for f in FIXTURE_PACK_V1["fixtures"]:
        ticket = f["ticket"]
        decision = f["decision"]

        assert ticket["schema_version"] == "ticket.v1"
        assert decision["schema_version"] == "decision.v1"

        if "positive_summary" in f:
            pos_sum = f["positive_summary"]
            neg_sum = f["negative_summary"]
            pos_res = f["positive_response"]
            neg_res = f["negative_response"]

            assert pos_sum["schema_version"] == "generation.v1"
            assert neg_sum["schema_version"] == "generation.v1"
            assert pos_res["schema_version"] == "generation.v1"
            assert neg_res["schema_version"] == "generation.v1"

            assert pos_sum["kind"] == "agent_summary"
            assert neg_sum["kind"] == "agent_summary"
            assert pos_res["kind"] == "customer_response"
            assert neg_res["kind"] == "customer_response"

            assert pos_sum["generator"]
            assert neg_sum["generator"]
            assert pos_res["generator"]
            assert neg_res["generator"]

            tkt_id = ticket["support_ticket_id"]
            assert pos_sum["source_ticket_id"] == tkt_id
            assert neg_sum["source_ticket_id"] == tkt_id
            assert pos_res["source_ticket_id"] == tkt_id
            assert neg_res["source_ticket_id"] == tkt_id

        if "generation" in f:
            gen = f["generation"]
            assert gen["schema_version"] == "generation.v1"
            assert gen["kind"] == "agent_summary"
            assert gen["generator"]
            assert gen["prompt_version"]


def test_decision_enum_and_routing_matrix():
    valid_issue_types = {"delivery_delay", "payment_failure", "wrong_item", "damaged_goods", "order_modification_clash", "other"}
    valid_intents = {"track_package", "verify_charge", "exchange_item", "claim_refund", "other"}
    valid_actions = {"check_logistics_api", "check_payment_status", "issue_rma", "request_identifiers", "other"}

    for f in FIXTURE_PACK_V1["fixtures"]:
        decision = f["decision"]
        assert decision["issue_type"] in valid_issue_types
        assert decision["customer_intent"] in valid_intents
        assert decision["next_action"] in valid_actions

        if f["expected_outcome"]["validity"] == "valid_incomplete":
            assert decision["needs_clarification"] is True
        if f["id"] == "FX-INVALID-SCHEMA":
            assert not isinstance(f["ticket"]["support_ticket_desc"], str)


def test_evaluation_verdicts_and_statuses_are_contract_aligned():
    for f in FIXTURE_PACK_V1["fixtures"]:
        if "expected_evaluation" not in f:
            continue

        summary_eval = f["expected_evaluation"]["summary"]
        response_eval = f["expected_evaluation"]["response"]

        for target in (summary_eval, response_eval):
            if "positive" in target:
                pos = target["positive"]
                assert pos["verdict"] == "pass"
                assert pos["status"] == "completed"
            if "negative" in target:
                neg = target["negative"]
                assert neg["verdict"] == "needs_review"
                assert neg["status"] == "needs_review"
                assert len(neg["critical_flags"]) > 0


def test_response_and_summary_bad_cases_are_reviewed():
    for f in FIXTURE_PACK_V1["fixtures"]:
        if "expected_evaluation" not in f:
            continue
        if "positive" not in f["expected_evaluation"]["summary"]:
            continue

        eval_summary = f["expected_evaluation"]["summary"]
        eval_response = f["expected_evaluation"]["response"]

        for section in (eval_summary, eval_response):
            neg = section["negative"]
            assert neg["verdict"] == "needs_review"
            assert neg["status"] == "needs_review"
            assert len(neg["critical_flags"]) > 0

        assert eval_summary["positive"]["status"] == "completed"
        assert eval_summary["positive"]["verdict"] == "pass"
        assert eval_response["positive"]["status"] == "completed"
        assert eval_response["positive"]["verdict"] == "pass"


def test_injected_failures_are_result_v1_envelopes():
    for failure in FIXTURE_PACK_V1["injected_failures"]:
        assert failure["schema_version"] == "result.v1"
        assert failure["status"] == "failed"
        assert failure["data"] is None
        assert failure["error"]["code"]
        assert failure["error"]["message"]
        assert "review" in failure
        assert failure["review"]["required"] is True


def test_full_acceptance_matrix_coverage():
    expected_ids = {
        "FX-01-NORMAL",
        "FX-02-OVERLOADED",
        "FX-03-SHORTHAND",
        "FX-04-INCOMPLETE",
        "FX-05-CONTRADICTORY",
        "FX-06-MULTI_ISSUE",
        "FX-INVALID-SCHEMA",
        "FX-INCOMPLETE-VALID",
    }
    actual_ids = {f["id"] for f in FIXTURE_PACK_V1["fixtures"]}
    assert actual_ids == expected_ids

    valid_routes = {"summary_and_response", "needs_clarification", "reject_before_judge", "route_to_review"}
    assert {f["expected_outcome"]["route"] for f in FIXTURE_PACK_V1["fixtures"]} <= valid_routes