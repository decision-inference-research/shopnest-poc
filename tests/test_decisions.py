"""HQ02: Jev native mapping, uncertainty, typed failures and the explicit fallback."""

import json

import httpx
import pytest

from backend.decisions.jev import map_jev_response
from backend.decisions.openai_fallback import OpenAIDecisionProvider
from backend.decisions.service import DecisionService
from tests.conftest import (
    jev_body,
    jev_provider,
    json_response,
    load_fixture,
    op_request,
    openai_body,
    openai_model,
    raise_timeout,
)


def run(handler, req=None, seen=None):
    return DecisionService(jev_provider(handler, seen)).decide(req or op_request())


# ------------------------------------------------------------ request shape


def test_sends_one_fanout_request_with_bearer_auth(seen):
    run(json_response(jev_body()), seen=seen)
    assert len(seen) == 1
    req = seen[0]
    assert str(req.url) == "https://api.typesafe.ai/v1/systemone"
    assert req.headers["authorization"] == "Bearer test-key"
    body = json.loads(req.content)
    assert body["model"] == "jev-latest"
    assert "SNX-1234" in body["state"]["support_ticket"]
    assert {q["type"] for q in body["questions"].values()} == {"choice", "noul"}
    assert set(body["questions"]["issue_type"]["criteria"]) >= {"delivery_delay", "out_of_scope", "unclear"}


def test_missing_order_id_question_counts_unlabelled_snx_numbers(seen):
    """Live ticket 23 ('SNX-3301. DOA unit.') was reported as missing an order number."""
    run(json_response(jev_body()), seen=seen)
    q = json.loads(seen[0].content)["questions"]["missing_order_id"]
    assert q["type"] == "noul"
    assert "SNX-" in q["instructions"] and "does not call it an order number" in q["instructions"]
    assert "labelled or not" in q["criteria"]["false"]


# ------------------------------------------------------------ normal tickets


def test_normal_ticket_completed_fx01_to_fx02():
    req = op_request(**_fx01_args())
    result = run(json_response(jev_body()), req)
    expected = load_fixture("FX-02_decision_result.json")
    assert result.model_dump(mode="json") == expected


def _fx01_args():
    fx = load_fixture("FX-01_request.json")
    return dict(desc=fx["ticket"]["support_ticket_desc"], tid=fx["ticket"]["support_ticket_id"], rid=fx["request_id"])


def test_provider_version_comes_from_response():
    result = run(json_response(jev_body(model="jev-1.14.2")))
    assert result.data.provider.version == "jev-1.14.2"
    assert result.data.provider.id == "typesafe-jev"


# ------------------------------------------------------- incomplete tickets


def test_incomplete_ticket_fx04_to_fx05():
    fx = load_fixture("FX-04_request_incomplete.json")
    body = jev_body(
        issue="unclear",
        issue_conf=0.82,
        intent="unclear",
        intent_conf=0.8,
        action="request_clarification",
        action_conf=0.88,
        nouls={"needs_clarification": 0.97, "missing_order_id": 0.95, "missing_product": 0.93, "missing_problem": 0.96},
    )
    req = op_request(fx["ticket"]["support_ticket_desc"], fx["ticket"]["support_ticket_id"], fx["request_id"])
    result = run(json_response(body), req)
    assert result.model_dump(mode="json") == load_fixture("FX-05_decision_result_incomplete.json")


def test_request_clarification_action_implies_needs_clarification():
    result = run(json_response(jev_body(action="request_clarification", nouls={"needs_clarification": 0.1})))
    assert result.data.needs_clarification is True


# ---------------------------------------------------- uncertainty / multi-issue


def test_low_confidence_is_reported_not_hidden():
    body = jev_body(issue="refund_status", issue_conf=0.41, issue_probs={"refund_status": 0.48, "payment_failure": 0.44, "unclear": 0.08})
    result = run(json_response(body))
    assert result.status == "needs_review"
    assert result.data is not None  # semantic uncertainty keeps usable data
    reasons = " ".join(result.data.uncertainty_reasons)
    assert "low issue_type confidence (0.41)" in reasons and "payment_failure" in reasons
    assert "decision_uncertain" in result.review.reasons


def test_multi_issue_runner_up_reported():
    body = jev_body(issue="wrong_item", issue_conf=0.7, issue_probs={"wrong_item": 0.62, "duplicate_charge": 0.35, "unclear": 0.03})
    result = run(json_response(body))
    assert any("possible second issue: duplicate_charge" in r for r in result.data.uncertainty_reasons)


def test_borderline_noul_reported():
    result = run(json_response(jev_body(nouls={"missing_order_id": 0.5})))
    assert "order number" in result.data.missing_information
    assert any("borderline check 'missing_order_id'" in r for r in result.data.uncertainty_reasons)


def test_no_confidence_fields_are_invented():
    data = run(json_response(jev_body())).data.model_dump()
    assert "confidence" not in data and "probability" not in json.dumps(data)


@pytest.mark.parametrize(
    "issue,action,reason",
    [
        ("out_of_scope", "redirect_out_of_scope", "issue_type_out_of_scope"),
        ("delivery_delay", "escalate_to_specialist", "escalation_recommended"),
    ],
)
def test_routing_cases_need_review(issue, action, reason):
    result = run(json_response(jev_body(issue=issue, action=action)))
    assert result.status == "needs_review" and reason in result.review.reasons


# ----------------------------------------------------------- typed failures


def test_timeout_fx06():
    fx = load_fixture("FX-06_decision_timeout.json")
    result = run(raise_timeout, op_request(rid=fx["request_id"], tid=fx["support_ticket_id"]))
    assert result.status == "failed" and result.data is None
    assert result.error.code == "provider_timeout" and result.error.retryable
    assert result.model_dump(mode="json")["review"] == fx["review"]


@pytest.mark.parametrize(
    "status,code,retryable",
    [(401, "provider_auth", False), (429, "provider_rate_limited", True), (529, "provider_unavailable", True), (422, "provider_bad_request", False)],
)
def test_http_failures_are_typed(status, code, retryable):
    result = run(json_response({"error": "x"}, status))
    assert (result.status, result.error.code, result.error.retryable) == ("failed", code, retryable)
    assert result.review.required


def test_connection_error_is_typed():
    def boom(request):
        raise httpx.ConnectError("no route", request=request)

    assert run(boom).error.code == "provider_unreachable"


def test_non_json_body_is_malformed():
    assert run(lambda r: httpx.Response(200, text="<html>oops</html>")).error.code == "provider_malformed_output"


def test_missing_answer_is_malformed():
    body = jev_body()
    del body["answers"]["next_action"]
    assert run(json_response(body)).error.code == "provider_malformed_output"


def test_unknown_native_label_is_typed():
    body = jev_body()
    body["answers"]["issue_type"]["choice"] = "alien_abduction"
    assert run(json_response(body)).error.code == "provider_unknown_label"


def test_out_of_range_probability_is_malformed():
    assert run(json_response(jev_body(nouls={"missing_product": 1.7}))).error.code == "provider_malformed_output"


def test_mapping_is_pure_function():
    d = map_jev_response(jev_body(), requested_model="jev-latest")
    assert d.issue_type == "delivery_delay" and d.missing_information == []


def test_not_configured_is_explicit_failure():
    result = DecisionService(None, not_configured_reason="TYPESAFE_API_KEY is not set").decide(op_request())
    assert result.error.code == "provider_not_configured" and "TYPESAFE" in result.error.message


# ---------------------------------------------------------------- fallback


def test_openai_fallback_maps_to_decision():
    content = {
        "issue_type": "wrong_item",
        "customer_intent": "replacement",
        "next_action": "initiate_return_or_replacement",
        "needs_clarification": False,
        "missing_information": [],
        "uncertainty_reasons": [],
    }
    service = DecisionService(OpenAIDecisionProvider(openai_model(json_response(openai_body(content)))))
    result = service.decide(op_request("Order SNX-6612 delivered wrong item"))
    assert result.status == "completed"
    assert result.data.provider.id == "openai-fallback"
    assert result.data.provider.version == "gpt-4o-mini-2024-07-18"


def test_openai_fallback_bad_label_is_typed():
    content = {
        "issue_type": "nonsense",
        "customer_intent": "refund",
        "next_action": "investigate_payment",
        "needs_clarification": False,
        "missing_information": [],
        "uncertainty_reasons": [],
    }
    service = DecisionService(OpenAIDecisionProvider(openai_model(json_response(openai_body(content)))))
    assert service.decide(op_request()).error.code == "provider_unknown_label"


def test_openai_fallback_refusal_is_refused_status():
    service = DecisionService(OpenAIDecisionProvider(openai_model(json_response(openai_body(None, refusal="I can't help")))))
    result = service.decide(op_request())
    assert result.status == "refused" and result.data is None and result.review.required
