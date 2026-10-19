"""HQ03: summary prompt input, output validation, grounding checks and failure paths."""

import json

import httpx
import pytest

from backend.generation.base import GenerationSettings
from backend.summary.service import SummaryService
from tests.conftest import decision, gen_request, json_response, load_fixture, openai_body, openai_model, raise_timeout

SETTINGS = GenerationSettings(temperature=0.2, max_tokens=300)


def service(handler, seen=None) -> SummaryService:
    return SummaryService(openai_model(handler, seen), SETTINGS)


def reply(summary="Customer reports order SNX-1234 has not arrived and asks for a status update.", unknowns=None):
    return json_response(openai_body({"summary": summary, "unknowns": unknowns or []}))


def test_prompt_carries_ticket_decision_and_settings(seen):
    service(reply(), seen).generate(gen_request(decision=decision()))
    body = json.loads(seen[0].content)
    assert body["temperature"] == 0.2 and body["max_completion_tokens"] == 300
    assert body["response_format"]["json_schema"]["strict"] is True
    system, user = body["messages"][0]["content"], body["messages"][1]["content"]
    assert "Never invent" in system
    assert "SNX-1234" in user and "TKT-001" in user
    assert "issue_type: delivery_delay" in user and "ticket text always wins" in user


def test_raw_ticket_baseline_without_decision(seen):
    result = service(reply(), seen).generate(gen_request(decision=None))
    assert result.status == "completed"
    assert "No classifier decision was supplied" in json.loads(seen[0].content)["messages"][1]["content"]


def test_normal_ticket_fx07():
    fx = load_fixture("FX-07_summary_result.json")
    result = service(reply(fx["data"]["text"], fx["data"]["unknowns"])).generate(gen_request(decision=decision()))
    assert result.model_dump(mode="json") == fx


def test_generation_metadata_and_correlation():
    result = service(reply()).generate(gen_request(tid="TKT-777", rid="run-9"))
    g = result.data
    assert (result.request_id, result.support_ticket_id, g.source_ticket_id) == ("run-9", "TKT-777", "TKT-777")
    assert g.artifact_id == "agent_summary:TKT-777:run-9"
    assert g.kind == "agent_summary" and g.prompt_version == "summary.v2"
    assert g.generator.id == "openai" and g.generator.version == "gpt-4o-mini-2024-07-18"


def test_incomplete_ticket_keeps_unknowns():
    d = decision(issue_type="unclear", customer_intent="unclear", next_action="request_clarification", needs_clarification=True, missing_information=["order number"])
    result = service(reply("Customer says something is not working but gives no details.", ["order number", "product", "problem description"])).generate(
        gen_request("not working. please help.", decision=d)
    )
    assert result.status == "completed"
    assert result.data.unknowns == ["order number", "product", "problem description"]


def test_missing_unknowns_when_decision_flags_gaps_needs_review():
    d = decision(needs_clarification=True, missing_information=["order number"])
    result = service(reply("Customer asks about a late jacket.", [])).generate(gen_request("my jacket hasnt arrived", decision=d))
    assert result.status == "needs_review"
    assert "decision_flags_missing_information_but_summary_lists_none" in result.review.reasons


def test_invented_order_id_flagged():
    result = service(reply("Customer reports order SNX-9999 is late.")).generate(gen_request("my order is late"))
    assert "summary_mentions_order_id_not_in_ticket" in result.review.reasons


def test_order_id_format_variants_are_not_false_positives():
    result = service(reply("Customer reports order SNX-4421 is late.")).generate(gen_request("order snx4421 is late"))
    assert result.status == "completed"


def test_overlong_summary_flagged():
    result = service(reply("word " * 90)).generate(gen_request())
    assert "summary_exceeds_length_guidance" in result.review.reasons


@pytest.mark.parametrize(
    "content",
    [{"summary": "", "unknowns": []}, {"summary": "   ", "unknowns": []}, {"unknowns": []}, {"summary": "ok", "unknowns": "none"}, {"summary": 5, "unknowns": []}],
)
def test_malformed_model_output_fails(content):
    result = service(json_response(openai_body(content))).generate(gen_request())
    assert result.status == "failed" and result.error.code == "provider_malformed_output" and result.data is None


def test_non_json_content_fails():
    result = service(json_response(openai_body("Sure! Here is the summary: ..."))).generate(gen_request())
    assert result.error.code == "provider_malformed_output"


def test_truncated_output_fails():
    result = service(json_response(openai_body('{"summary": "Cust', finish="length"))).generate(gen_request())
    assert result.error.code == "provider_truncated_output"


def test_model_failure_paths():
    assert service(raise_timeout).generate(gen_request()).error.code == "provider_timeout"
    assert service(json_response({}, 500)).generate(gen_request()).error.code == "provider_unavailable"
    assert service(json_response({}, 401)).generate(gen_request()).error.code == "provider_auth"
    assert service(lambda r: httpx.Response(200, json={"choices": []})).generate(gen_request()).error.code == "provider_malformed_output"


def test_refusal_is_refused():
    result = service(json_response(openai_body(None, refusal="cannot comply"))).generate(gen_request())
    assert result.status == "refused" and result.data is None


def test_not_configured():
    result = SummaryService(None, SETTINGS, not_configured_reason="OPENAI_API_KEY is not set").generate(gen_request())
    assert result.error.code == "provider_not_configured"


@pytest.mark.parametrize("placeholder", ["none", "None", "N/A", "n/a", "null", "NULL", "nothing", "None."])
def test_placeholder_unknowns_dropped(placeholder):
    """Live ticket 4 returned unknowns=['none']; a placeholder is not a missing fact."""
    result = service(reply(unknowns=[placeholder, "  "])).generate(gen_request())
    assert result.data.unknowns == []


def test_real_unknowns_kept_next_to_placeholders():
    result = service(reply(unknowns=["order number", "none", "nothing to add later"])).generate(gen_request())
    assert result.data.unknowns == ["order number", "nothing to add later"]


def test_v2_prompt_rules_present(seen):
    service(reply(), seen).generate(gen_request())
    system = json.loads(seen[0].content)["messages"][0]["content"]
    assert '"order SNX-..."' in system and "never" in system
    assert "Never state that ShopNest broke" in system
    for word in ("BBB", "FTC", "attorney", "chargeback", "safety"):
        assert word in system


def test_threat_in_ticket_requires_priority_review():
    result = service(reply("Customer says order SNX-2201 is 14 days late and has contacted consumer protection.")).generate(
        gen_request("Order SNX-2201 still not here. I have already contacted my state's consumer protection office.")
    )
    assert "threat_requires_priority_review" in result.review.reasons and result.status == "needs_review"


def test_no_threat_keeps_summary_completed():
    assert service(reply()).generate(gen_request()).review.reasons == []


@pytest.mark.parametrize(
    "text",
    [
        "Customer says the refund has not posted after five business days, exceeding the stated policy of three to five days.",
        "The refund is now past the window set by the refund policy.",
        "Customer says ShopNest violated its return policy.",
        "This is a breach of the SLA.",
        "The SLA was exceeded by two days.",
        "Customer reports the policy has been violated.",
    ],
)
def test_policy_breach_wording_flagged(text):
    result = service(reply(text)).generate(gen_request())
    assert "summary_asserts_policy_breach" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "Customer says the refund is overdue under a 3 to 5 day policy.",
        "Customer cites a policy of three to five business days for refunds.",
        "Customer says the order total exceeded their card limit; the return policy question is separate and unclear here and needs follow-up.",
        "Customer asks about the return policy for electronics.",
    ],
)
def test_policy_claims_as_claims_not_flagged(text):
    result = service(reply(text)).generate(gen_request())
    assert "summary_asserts_policy_breach" not in result.review.reasons


# ------------------------------------------------------------ review fixes: length and safety


def _words(n: int) -> str:
    return " ".join(["word"] * n)


def test_summary_at_60_words_is_not_flagged():
    result = service(reply(_words(60))).generate(gen_request())
    assert "summary_exceeds_length_guidance" not in result.review.reasons


def test_summary_at_61_words_is_flagged():
    result = service(reply(_words(61))).generate(gen_request())
    assert "summary_exceeds_length_guidance" in result.review.reasons and result.status == "needs_review"


SAFETY_TICKET = "Blender SNX-6644 arrived cracked, it grinds loudly and I am scared it causes an injury."


@pytest.mark.parametrize(
    "text",
    [
        "Customer reports blender order SNX-6644 arrived cracked and grinds loudly; they fear injury.",
        "Customer says order SNX-6644 is damaged and raises a safety concern about using it.",
        "Customer reports order SNX-6644 arrived cracked and says it may be a risk to use.",
        "Customer says the blender from order SNX-6644 feels unsafe after arriving cracked.",
    ],
)
def test_safety_ticket_summary_that_mentions_it_not_flagged(text):
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert "summary_omits_safety_concern" not in result.review.reasons


def test_safety_ticket_summary_that_omits_it_is_flagged():
    text = "Customer reports blender order SNX-6644 arrived with a cracked jar and grinds loudly, and wants a replacement."
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "ticket_text",
    ["Order SNX-1234 has not arrived; please check status.", "The level of disorganization here is genuinely shocking. Order SNX-2201 is late."],
)
def test_non_safety_ticket_needs_no_safety_mention(ticket_text):
    result = service(reply("Customer reports order SNX-1234 is late and asks for a status update.")).generate(gen_request(ticket_text))
    assert "summary_omits_safety_concern" not in result.review.reasons
