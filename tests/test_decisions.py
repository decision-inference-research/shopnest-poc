"""HQ28: Jev native mapping, review routing, canonical typed failures and the explicit fallback.

Every result produced by a real adapter here (Jev or OpenAI fallback) is run through
HQ27's validate_result("decisions", request, result) before any other assertion.
"""

import json

import httpx
import pytest

from backend.common import contract_v1
from backend.common.grounding import ESCALATION_REASON, OUT_OF_SCOPE_REASON
from backend.decisions.openai_fallback import OpenAIDecisionProvider
from backend.decisions.service import DecisionService
from tests.conftest import (
    assert_conforms,
    jev_body,
    jev_provider,
    json_response,
    load_fixture,
    op_request,
    openai_body,
    openai_model,
    raise_timeout,
)

FIXED_MESSAGES = {code: contract_v1.failure(None, code)["error"]["message"] for code in contract_v1.HTTP_ERRORS}


def run(handler, req=None, seen=None):
    req = req or op_request()
    result = DecisionService(jev_provider(handler, seen)).decide(req)
    assert_conforms("decisions", req, result)
    return result


def run_fallback(handler, req=None):
    req = req or op_request()
    result = DecisionService(OpenAIDecisionProvider(openai_model(handler))).decide(req)
    assert_conforms("decisions", req, result)
    return result


def fallback_content(**overrides):
    content = {
        "issue_type": "delivery_issue",
        "customer_intent": "replacement_request",
        "next_action": "route_to_agent",
        "needs_clarification": False,
        "missing_information": [],
        "uncertainty_reasons": [],
        "escalation_recommended": False,
        "out_of_scope": False,
    }
    content.update(overrides)
    return content


# ------------------------------------------------------------ request shape


def test_sends_one_fanout_request_with_canonical_labels(seen):
    run(json_response(jev_body()), seen=seen)
    assert len(seen) == 1
    req = seen[0]
    assert str(req.url) == "https://api.typesafe.ai/v1/systemone"
    assert req.headers["authorization"] == "Bearer test-key"
    body = json.loads(req.content)
    assert body["model"] == "jev-latest"
    assert "SNX-1234" in body["state"]["support_ticket"]
    q = body["questions"]
    assert set(q["issue_type"]["criteria"]) == {"delivery_issue", "damaged_item", "billing_issue", "return_request", "other", "unknown"}
    assert set(q["customer_intent"]["criteria"]) == {"status_update", "refund_request", "replacement_request", "other", "unknown"}
    assert set(q["next_action"]["criteria"]) == {"request_clarification", "check_order_status", "review_refund_request", "route_to_agent"}
    assert q["escalation_recommended"]["type"] == q["out_of_scope"]["type"] == "noul"


def test_missing_order_id_question_counts_unlabelled_snx_numbers(seen):
    """Live ticket 23 ('SNX-3301. DOA unit.') was reported as missing an order number."""
    run(json_response(jev_body()), seen=seen)
    q = json.loads(seen[0].content)["questions"]["missing_order_id"]
    assert q["type"] == "noul"
    assert "SNX-" in q["instructions"] and "does not call it an order number" in q["instructions"]
    assert "labelled or not" in q["criteria"]["false"]


# ------------------------------------------------------------ normal tickets


def _fx01():
    fx = load_fixture("FX-01_request.json")
    return op_request(fx["ticket"]["support_ticket_desc"], fx["ticket"]["support_ticket_id"], fx["request_id"])


def test_normal_ticket_completed_fx01_to_fx02():
    result = run(json_response(jev_body()), _fx01())
    assert result.model_dump(mode="json") == load_fixture("FX-02_decision_result.json")


def test_provider_version_comes_from_response():
    result = run(json_response(jev_body(model="jev-1.14.2")))
    assert (result.data.provider.id, result.data.provider.version) == ("typesafe-jev", "jev-1.14.2")


# ------------------------------------------- review routing (finding 3)


def test_incomplete_ticket_fx04_to_fx05():
    fx = load_fixture("FX-04_request_incomplete.json")
    body = jev_body(
        issue="unknown",
        issue_conf=0.82,
        intent="unknown",
        intent_conf=0.8,
        action="request_clarification",
        action_conf=0.88,
        nouls={"needs_clarification": 0.97, "missing_order_id": 0.95, "missing_product": 0.93, "missing_problem": 0.96},
    )
    req = op_request(fx["ticket"]["support_ticket_desc"], fx["ticket"]["support_ticket_id"], fx["request_id"])
    result = run(json_response(body), req)
    assert result.model_dump(mode="json") == load_fixture("FX-05_decision_result_incomplete.json")
    assert {"clarification_required", "unknown_label"} <= set(result.review.reasons)


@pytest.mark.parametrize(
    "body",
    [
        jev_body(nouls={"needs_clarification": 0.9}),  # needs_clarification only
        jev_body(nouls={"missing_product": 0.9}),  # missing_information only
        jev_body(action="request_clarification", nouls={"needs_clarification": 0.1}),  # action only
    ],
    ids=["needs_clarification", "missing_information", "request_clarification"],
)
def test_jev_clarification_signals_route_to_review(body):
    result = run(json_response(body))
    assert result.status == "needs_review" and "clarification_required" in result.review.reasons


@pytest.mark.parametrize(
    "overrides",
    [{"needs_clarification": True}, {"missing_information": ["order number"]}, {"next_action": "request_clarification"}],
    ids=["needs_clarification", "missing_information", "request_clarification"],
)
def test_fallback_clarification_signals_route_to_review(overrides):
    result = run_fallback(json_response(openai_body(fallback_content(**overrides))))
    assert result.status == "needs_review" and "clarification_required" in result.review.reasons


def test_request_clarification_action_implies_needs_clarification():
    result = run(json_response(jev_body(action="request_clarification", nouls={"needs_clarification": 0.1})))
    assert result.data.needs_clarification is True


@pytest.mark.parametrize("field", ["issue", "intent"])
def test_unknown_label_routes_to_review(field):
    result = run(json_response(jev_body(**{field: "unknown"})))
    assert result.status == "needs_review" and "unknown_label" in result.review.reasons


@pytest.mark.parametrize(
    "noul, reason, review",
    [("escalation_recommended", ESCALATION_REASON, "escalation_recommended"), ("out_of_scope", OUT_OF_SCOPE_REASON, "out_of_scope")],
)
@pytest.mark.parametrize("p, borderline, positive", [(0.35, False, False), (0.49, True, False), (0.50, True, True), (0.65, False, True), (0.9, False, True)])
def test_signal_nouls_add_fixed_reason_and_review(noul, reason, review, p, borderline, positive):
    result = run(json_response(jev_body(action="route_to_agent", nouls={noul: p})))
    assert (reason in result.data.uncertainty_reasons) is positive
    assert (review in result.review.reasons) is positive
    assert ("decision_uncertain" in result.review.reasons) is borderline
    assert any(f"borderline check '{noul}'" in r for r in result.data.uncertainty_reasons) is borderline
    assert result.status == ("needs_review" if borderline or positive else "completed")
    assert result.review.required is (borderline or positive)


def test_fallback_signals_add_fixed_reasons():
    result = run_fallback(json_response(openai_body(fallback_content(escalation_recommended=True, out_of_scope=True))))
    assert {ESCALATION_REASON, OUT_OF_SCOPE_REASON} <= set(result.data.uncertainty_reasons)
    assert {"escalation_recommended", "out_of_scope"} <= set(result.review.reasons)


# ---------------------------------------------------- uncertainty / multi-issue


def test_low_confidence_is_reported_not_hidden():
    body = jev_body(issue="billing_issue", issue_conf=0.41, issue_probs={"billing_issue": 0.48, "return_request": 0.44, "unknown": 0.08})
    result = run(json_response(body))
    assert result.status == "needs_review" and result.data is not None
    reasons = " ".join(result.data.uncertainty_reasons)
    assert "low issue_type confidence (0.41)" in reasons and "return_request" in reasons
    assert "decision_uncertain" in result.review.reasons


def test_multi_issue_runner_up_reported():
    body = jev_body(issue="damaged_item", issue_conf=0.7, issue_probs={"damaged_item": 0.62, "billing_issue": 0.35, "unknown": 0.03})
    result = run(json_response(body))
    assert any("possible second issue: billing_issue" in r for r in result.data.uncertainty_reasons)


def test_borderline_noul_reported():
    result = run(json_response(jev_body(nouls={"missing_order_id": 0.5})))
    assert "order number" in result.data.missing_information
    assert any("borderline check 'missing_order_id'" in r for r in result.data.uncertainty_reasons)


def test_no_confidence_fields_are_invented():
    data = run(json_response(jev_body())).data.model_dump()
    assert "confidence" not in data and "probability" not in json.dumps(data)


# ------------------------------------- canonical typed failures (findings 2, 6, 7)


def test_timeout_fx06():
    fx = load_fixture("FX-06_decision_timeout.json")
    result = run(raise_timeout, op_request(rid=fx["request_id"], tid=fx["support_ticket_id"]))
    assert result.model_dump(mode="json") == fx
    assert contract_v1.http_status(fx) == 504


@pytest.mark.parametrize(
    "status, code, http",
    [(401, "INTERNAL_ERROR", 500), (403, "INTERNAL_ERROR", 500), (429, "PROVIDER_UNAVAILABLE", 503),
     (503, "PROVIDER_UNAVAILABLE", 503), (529, "PROVIDER_UNAVAILABLE", 503), (400, "INTERNAL_ERROR", 500)],
)
def test_http_failures_use_canonical_codes_and_status(status, code, http):
    result = run(json_response({"error": "x"}, status))
    assert (result.status, result.error.code) == ("failed", code)
    assert result.error.message == FIXED_MESSAGES[code]
    assert contract_v1.http_status(result.model_dump(mode="json")) == http


def test_connection_error_is_unavailable():
    def boom(request):
        raise httpx.ConnectError("no route", request=request)

    result = run(boom)
    assert result.error.code == "PROVIDER_UNAVAILABLE" and result.error.retryable


def test_upstream_error_body_never_reaches_the_result():
    """Finding 7: an upstream 400 that echoes a credential must not leak into the public result."""
    secret = "fake-cred-TEST-not-a-key-0123456789"
    result = run(lambda r: httpx.Response(400, json={"error": {"message": f"bad key {secret}", "auth": f"Bearer {secret}"}}))
    dumped = json.dumps(result.model_dump(mode="json"))
    assert secret not in dumped and "bad key" not in dumped
    assert result.error.message == FIXED_MESSAGES["INTERNAL_ERROR"]


def test_non_json_body_is_invalid_output():
    assert run(lambda r: httpx.Response(200, text="<html>oops</html>")).error.code == "INVALID_PROVIDER_OUTPUT"


def test_missing_answer_is_invalid_output():
    body = jev_body()
    del body["answers"]["next_action"]
    assert run(json_response(body)).error.code == "INVALID_PROVIDER_OUTPUT"


def test_unknown_native_label_is_invalid_output():
    body = jev_body()
    body["answers"]["issue_type"]["choice"] = "delivery_delay"  # an old provisional label is not canonical
    assert run(json_response(body)).error.code == "INVALID_PROVIDER_OUTPUT"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.update(answers=[1, 2]),
        lambda b: b["answers"].update(issue_type="delivery_issue"),
        lambda b: b["answers"]["issue_type"].update(choice=["delivery_issue"]),
        lambda b: b["answers"]["issue_type"].update(probabilities=[0.9]),
        lambda b: b["answers"]["issue_type"].update(probabilities={"delivery_issue": "high"}),
        lambda b: b["answers"]["needs_clarification"].update(noul="yes"),
        lambda b: b["answers"]["out_of_scope"].update(noul=True),
        lambda b: b["answers"]["missing_product"].update(noul=1.7),
        lambda b: b.update(model=["not", "a", "string"]),
    ],
    ids=["answers-list", "answer-string", "choice-list", "probs-list", "prob-string", "noul-string", "noul-bool", "noul-range", "model-list"],
)
def test_malformed_jev_payloads_are_typed(mutate):
    body = jev_body()
    mutate(body)
    result = run(json_response(body))
    if result.error:  # a non-string model falls back to the requested model rather than failing
        assert result.error.code == "INVALID_PROVIDER_OUTPUT" and result.error.message == FIXED_MESSAGES["INVALID_PROVIDER_OUTPUT"]
    else:
        assert result.data.provider.version == "jev-latest"


@pytest.mark.parametrize("value", [10**400, -(10**400)], ids=["huge-positive", "huge-negative"])
@pytest.mark.parametrize(
    "mutate",
    [
        lambda b, v: b["answers"]["issue_type"].update(confidence=v),
        lambda b, v: b["answers"]["issue_type"].update(probabilities={"delivery_issue": v}),
        lambda b, v: b["answers"]["missing_product"].update(noul=v),
        lambda b, v: b["answers"]["needs_clarification"].update(noul=v),
        lambda b, v: b["answers"]["escalation_recommended"].update(noul=v),
    ],
    ids=["choice-confidence", "choice-probability", "missing-info-noul", "clarification-noul", "signal-noul"],
)
def test_oversized_jev_probabilities_are_typed(mutate, value):
    req = op_request()
    body = jev_body()
    mutate(body, value)
    result = run(json_response(body), req)
    assert result.status == "failed" and result.error.code == "INVALID_PROVIDER_OUTPUT"
    assert result.error.message == FIXED_MESSAGES["INVALID_PROVIDER_OUTPUT"]
    assert result.data is None


@pytest.mark.parametrize("value", [0, 1, 0.35], ids=["zero", "one", "fraction"])
def test_jev_probability_boundaries_remain_valid(value):
    from backend.decisions.jev import map_jev_response

    body = jev_body()
    body["answers"]["issue_type"]["confidence"] = value
    assert map_jev_response(body, requested_model="jev-latest").issue_type == "delivery_issue"


@pytest.mark.parametrize("value", [True, "0.5", -0.1, 1.1, float("nan"), float("inf"), float("-inf")])
def test_jev_probability_invalid_values_remain_rejected(value):
    from backend.common.envelope import ProviderError
    from backend.decisions.jev import map_jev_response

    body = jev_body()
    body["answers"]["issue_type"]["confidence"] = value
    with pytest.raises(ProviderError, match="is not a probability"):
        map_jev_response(body, requested_model="jev-latest")


def test_not_configured_is_unavailable_with_fixed_message():
    req = op_request()
    result = DecisionService(None, not_configured_reason="TYPESAFE_API_KEY is not set").decide(req)
    assert_conforms("decisions", req, result)
    assert result.error.code == "PROVIDER_UNAVAILABLE" and "TYPESAFE" not in result.error.message


# ---------------------------------------------------------------- fallback


def test_openai_fallback_maps_to_canonical_decision():
    result = run_fallback(json_response(openai_body(fallback_content())), op_request("Order SNX-6612 delivered wrong item"))
    assert result.status == "completed"
    assert (result.data.provider.id, result.data.provider.version) == ("openai-fallback", "gpt-4o-mini-2024-07-18")
    assert (result.data.issue_type, result.data.customer_intent, result.data.next_action) == ("delivery_issue", "replacement_request", "route_to_agent")


def test_openai_fallback_uses_same_canonical_criteria(seen):
    req = op_request()
    DecisionService(OpenAIDecisionProvider(openai_model(json_response(openai_body(fallback_content())), seen))).decide(req)
    body = json.loads(seen[0].content)
    system, schema = body["messages"][0]["content"], body["response_format"]["json_schema"]["schema"]
    assert "billing_issue: A failed payment, a hold, a duplicate charge" in system
    assert schema["properties"]["next_action"]["enum"] == ["request_clarification", "check_order_status", "review_refund_request", "route_to_agent"]
    assert {"escalation_recommended", "out_of_scope"} <= set(schema["required"])


def test_openai_fallback_bad_label_is_invalid_output():
    result = run_fallback(json_response(openai_body(fallback_content(issue_type="wrong_item"))))
    assert result.error.code == "INVALID_PROVIDER_OUTPUT"


def test_openai_fallback_refusal_is_refused_status():
    result = run_fallback(json_response(openai_body(None, refusal="I can't help")))
    assert result.status == "refused" and result.error.code == "PROVIDER_REFUSED" and result.data is None
    assert "can't help" not in result.error.message and contract_v1.http_status(result.model_dump(mode="json")) == 422


@pytest.mark.parametrize(
    "body",
    [
        {"choices": "nope"},
        {"choices": []},
        {"choices": ["a string choice"]},
        {"choices": [{"message": "a string message"}]},
        {"choices": [{"finish_reason": "stop", "message": {"content": "{not json"}}]},
        {"choices": [{"finish_reason": "stop", "message": {"content": "[1, 2]"}}]},
        {"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]},
    ],
    ids=["choices-string", "choices-empty", "choice-string", "message-string", "content-not-json", "content-not-object", "truncated"],
)
def test_malformed_openai_payloads_are_typed(body):
    result = run_fallback(json_response(body))
    assert result.error.code == "INVALID_PROVIDER_OUTPUT" and result.error.message == FIXED_MESSAGES["INVALID_PROVIDER_OUTPUT"]


# ------------------------------------------------------------ PR #3 follow-up review: fallback list fields


@pytest.mark.parametrize("field", ["missing_information", "uncertainty_reasons"])
@pytest.mark.parametrize(
    "value",
    ["order number", None, ["order number", 5], {"order": "number"}],
    ids=["string", "null", "non-string-item", "object"],
)
def test_fallback_rejects_malformed_list_fields(field, value):
    """A string must not be iterated into one-character entries; any non list-of-strings is typed INVALID_PROVIDER_OUTPUT."""
    result = run_fallback(json_response(openai_body(fallback_content(**{field: value}))))
    assert result.status == "failed" and result.data is None
    assert result.error.code == "INVALID_PROVIDER_OUTPUT" and result.error.message == FIXED_MESSAGES["INVALID_PROVIDER_OUTPUT"]


@pytest.mark.parametrize("field", ["missing_information", "uncertainty_reasons"])
def test_fallback_rejects_missing_list_field(field):
    content = fallback_content()
    del content[field]
    result = run_fallback(json_response(openai_body(content)))
    assert result.error.code == "INVALID_PROVIDER_OUTPUT"


def test_fallback_keeps_valid_list_fields():
    result = run_fallback(json_response(openai_body(fallback_content(missing_information=["order number", "  "]))))
    assert result.data.missing_information == ["order number"]


@pytest.mark.parametrize("field", ["escalation_recommended", "out_of_scope"])
@pytest.mark.parametrize("value", [None, "true", 1], ids=["null", "string", "integer"])
def test_fallback_rejects_malformed_signal_fields(field, value):
    result = run_fallback(json_response(openai_body(fallback_content(**{field: value}))))
    assert result.status == "failed" and result.data is None
    assert result.error.code == "INVALID_PROVIDER_OUTPUT"
    assert result.error.message == FIXED_MESSAGES["INVALID_PROVIDER_OUTPUT"]
    assert contract_v1.http_status(result.model_dump(mode="json")) == 502


@pytest.mark.parametrize("field", ["escalation_recommended", "out_of_scope"])
def test_fallback_rejects_missing_signal_field(field):
    content = fallback_content()
    del content[field]
    result = run_fallback(json_response(openai_body(content)))
    assert result.status == "failed" and result.data is None
    assert result.error.code == "INVALID_PROVIDER_OUTPUT"


@pytest.mark.parametrize(
    "field, reason",
    [("escalation_recommended", ESCALATION_REASON), ("out_of_scope", OUT_OF_SCOPE_REASON)],
)
@pytest.mark.parametrize("value", [False, True])
def test_fallback_preserves_boolean_signal_routing(field, reason, value):
    result = run_fallback(json_response(openai_body(fallback_content(**{field: value}))))
    assert result.status == ("needs_review" if value else "completed")
    assert result.data.uncertainty_reasons == ([reason] if value else [])
    assert result.review.reasons == ([field] if value else [])
