"""HQ29: summary prompt input, output validation, grounding checks and failure paths.

Every summary result is run through HQ27's validate_result("summaries", request, result).
"""

import json

import httpx
import pytest
from pydantic import ValidationError

from backend.generation.base import GenerationSettings
from backend.common.grounding import ESCALATION_REASON
from backend.summary.service import SummaryService
from tests.conftest import assert_conforms, decision, gen_request, json_response, load_fixture, openai_body, openai_model, raise_timeout

SETTINGS = GenerationSettings(temperature=0.2, max_tokens=300)


class _Checked:
    """A SummaryService whose every result must pass validate_result."""

    def __init__(self, svc: SummaryService):
        self.svc = svc

    def generate(self, req):
        result = self.svc.generate(req)
        assert_conforms("summaries", req, result)
        return result


def service(handler, seen=None) -> _Checked:
    return _Checked(SummaryService(openai_model(handler, seen), SETTINGS))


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
    assert "issue_type: delivery_issue" in user and "ticket text always wins" in user


def test_generation_request_requires_decision():
    """HQ27 supersedes the old raw-ticket baseline: a summary request must carry a decision."""
    body = gen_request().model_dump(mode="json")
    del body["decision"]
    with pytest.raises(ValidationError):
        type(gen_request()).model_validate(body)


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
    d = decision(issue_type="unknown", customer_intent="unknown", next_action="request_clarification", needs_clarification=True, missing_information=["order number"])
    result = service(reply("Customer says something is not working but gives no details.", ["order number", "product", "problem description"])).generate(
        gen_request("not working. please help.", decision=d)
    )
    assert result.status == "needs_review" and result.review.reasons == ["decision_requires_review"]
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
    assert result.status == "failed" and result.error.code == "INVALID_PROVIDER_OUTPUT" and result.data is None


def test_non_json_content_fails():
    result = service(json_response(openai_body("Sure! Here is the summary: ..."))).generate(gen_request())
    assert result.error.code == "INVALID_PROVIDER_OUTPUT"


def test_truncated_output_fails():
    result = service(json_response(openai_body('{"summary": "Cust', finish="length"))).generate(gen_request())
    assert result.error.code == "INVALID_PROVIDER_OUTPUT"


def test_model_failure_paths():
    assert service(raise_timeout).generate(gen_request()).error.code == "PROVIDER_TIMEOUT"
    assert service(json_response({}, 500)).generate(gen_request()).error.code == "PROVIDER_UNAVAILABLE"
    assert service(json_response({}, 401)).generate(gen_request()).error.code == "INTERNAL_ERROR"
    assert service(lambda r: httpx.Response(200, json={"choices": []})).generate(gen_request()).error.code == "INVALID_PROVIDER_OUTPUT"


def test_refusal_is_refused():
    result = service(json_response(openai_body(None, refusal="cannot comply"))).generate(gen_request())
    assert result.status == "refused" and result.error.code == "PROVIDER_REFUSED" and result.data is None
    assert "cannot comply" not in result.error.message


def test_not_configured():
    req = gen_request()
    result = SummaryService(None, SETTINGS, not_configured_reason="OPENAI_API_KEY is not set").generate(req)
    assert_conforms("summaries", req, result)
    assert result.error.code == "PROVIDER_UNAVAILABLE" and "OPENAI" not in result.error.message


@pytest.mark.parametrize(
    "d",
    [
        decision(next_action="request_clarification"),
        decision(missing_information=["order number"]),
        decision(issue_type="unknown"),
        decision(next_action="route_to_agent", uncertainty_reasons=[ESCALATION_REASON]),
    ],
    ids=["request_clarification", "missing_information", "unknown_label", "escalation_signal"],
)
def test_decision_review_signal_is_kept_downstream(d):
    """HQ27: a usable but uncertain decision must keep its review signal on the summary."""
    result = service(reply()).generate(gen_request(decision=d))
    assert result.status == "needs_review" and "decision_requires_review" in result.review.reasons


def test_clean_decision_does_not_force_review():
    assert "decision_requires_review" not in service(reply()).generate(gen_request(decision=decision())).review.reasons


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


# ------------------------------------------------------------ review fixes round 2 (PR #4: P1-1, P2-6, P2-7)

from backend.common.grounding import mentions_safety_risk  # noqa: E402
from backend.summary.service import safety_mention  # noqa: E402


@pytest.mark.parametrize(
    "ticket_text",
    [
        "The handle got so hot it hurt my hand.",
        "My son ended up in the hospital after using it.",
        "The charger overheats after ten minutes.",
        "The plastic casing melted on the stove.",
        "I nearly got electrocuted plugging it in.",
        "The battery exploded on my desk.",
        "It shocks me every time I touch the switch.",
        "The steam scalded my arm.",
        "The broken lid cut my finger.",
        "My thumb was bleeding after I opened the box.",
        "My toddler almost choked on a loose part.",
    ],
    ids=["hurt", "hospital", "overheat", "melt", "electrocut", "explo", "shocks-me", "scald", "cut-my", "bleed", "chok"],
)
def test_widened_safety_terms_detected(ticket_text):
    assert mentions_safety_risk(ticket_text)


@pytest.mark.parametrize(
    "ticket_text",
    ["The level of disorganization here is genuinely shocking.", "I want to explore other delivery options.", "Can you cut the price?"],
    ids=["genuinely-shocking", "explore", "cut-the-price"],
)
def test_non_safety_phrases_not_detected(ticket_text):
    assert not mentions_safety_risk(ticket_text)


def test_summary_using_a_ticket_safety_term_counts_as_mentioning_it():
    ticket = "The kettle overheated and melted the counter."
    result = service(reply("Customer reports the kettle overheated and melted their counter; they want a refund.")).generate(gen_request(ticket))
    assert "summary_omits_safety_concern" not in result.review.reasons
    assert "summary_negates_safety_concern" not in result.review.reasons


@pytest.mark.parametrize(
    "text",
    ["Customer reports a damaged blender, no safety issue.", "Customer reports a cracked blender, without any safety concern."],
    ids=["no-safety-issue", "without-safety-concern"],
)
def test_negated_safety_mention_is_flagged(text):
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert "summary_negates_safety_concern" in result.review.reasons and result.status == "needs_review"
    assert "summary_omits_safety_concern" not in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "Customer says the charger sparked, caught fire and burned their hand.",
        "Customer says the blender is not working, and it caught fire.",  # the comma ends the negated clause
        "Customer reports no tracking update, and fears injury from the cracked jar.",
    ],
)
def test_affirmed_safety_mention_passes(text):
    assert safety_mention(text) == "affirmed"
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert not {"summary_omits_safety_concern", "summary_negates_safety_concern"} & set(result.review.reasons)


def test_comma_is_a_clause_break_for_policy_breach():
    """PR #4 finding P2-7."""
    result = service(reply("The charge exceeded the limit, but the policy question is separate.")).generate(gen_request())
    assert "summary_asserts_policy_breach" not in result.review.reasons
    flagged = service(reply("Customer says the refund is late, exceeding the stated policy of three to five days.")).generate(gen_request())
    assert "summary_asserts_policy_breach" in flagged.review.reasons


def test_review_kettle_example_flags_omitted_injury():
    """Richard's PR #4 review (P1-1), verbatim: previously status=completed and the injury vanished from the first read."""
    ticket = "The kettle overheated and melted the counter, my son was hurt and needed the hospital."
    result = service(reply("Customer reports a faulty kettle and wants a replacement.")).generate(gen_request(ticket))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


# ------------------------------------------------------------ review fixes round 3 (PR #4)

INJURY_TICKET = "I tripped over the box you left on my steps and now I have a broken wrist. Order SNX-7710, I want a refund."


@pytest.mark.parametrize(
    "ticket_text",
    [
        "I tripped over the package and got a broken wrist.",
        "My daughter broke her arm when the stool collapsed.",
        "My ankle is sprained after the treadmill jerked.",
        "He fractured his left wrist on the scooter.",
        "The heater fell on him and he has a concussion.",
        "The blade slipped and he needed stitches.",
        "We ended up in the emergency room.",
        "I had to go to urgent care.",
        "The hinge smashed my finger.",
        "She has a black eye from the recoil.",
    ],
    ids=["broken-wrist", "broke-her-arm", "ankle-sprained", "fractured-wrist", "concussion", "stitches", "emergency-room", "urgent-care", "smashed-finger", "black-eye"],
)
def test_injury_descriptions_detected(ticket_text):
    """PR #4 round 3 P1: common injury descriptions arm the safety gate."""
    assert mentions_safety_risk(ticket_text)


@pytest.mark.parametrize(
    "ticket_text",
    [
        "The tracking link is broken.",
        "Another broken promise from your team.",
        "The table arrived with a broken leg.",
        "The comb has broken teeth.",
        "The watch came with a broken wrist strap.",
        "The glass top fractured in shipping.",
        "The seam stitches came apart after one wash.",
        "The broken back panel rattles.",
    ],
    ids=["broken-link", "broken-promise", "table-leg", "comb-teeth", "wrist-strap", "glass-fractured", "seam-stitches", "back-panel"],
)
def test_object_damage_is_not_an_injury(ticket_text):
    assert not mentions_safety_risk(ticket_text)


def test_broken_wrist_omitted_from_summary_needs_review():
    """PR #4 round 3 P1, service level: the injury cannot vanish from a completed summary."""
    result = service(reply("Customer requests a refund for order SNX-7710.")).generate(gen_request(INJURY_TICKET))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


def test_broken_wrist_mentioned_in_summary_passes():
    text = "Customer says they tripped over the delivered box for order SNX-7710, broke their wrist, and want a refund."
    result = service(reply(text)).generate(gen_request(INJURY_TICKET))
    assert not {"summary_omits_safety_concern", "summary_negates_safety_concern"} & set(result.review.reasons)


@pytest.mark.parametrize(
    "text",
    [
        "Customer wants a refund for order SNX-7710 and notes a risk of a return delay.",
        "Customer wants a risk-free return for order SNX-7710.",
        "Customer says the refund for order SNX-7710 is in danger of missing the deadline.",
        "Customer asks about safety deposit options for order SNX-7710.",
    ],
    ids=["return-delay-risk", "risk-free", "deadline-danger", "safety-deposit"],
)
def test_unrelated_risk_wording_does_not_clear_the_safety_check(text):
    """PR #4 round 3 P2: generic risk / danger / safety wording must refer to the hazard or injury."""
    assert safety_mention(text) == "none"
    result = service(reply(text)).generate(gen_request(INJURY_TICKET))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "text",
    [
        "Customer says the blender from order SNX-6644 is not safe to use.",
        "Customer reports order SNX-6644 is a fire hazard.",
        "Customer says the cracked blender from order SNX-6644 is dangerous.",
        "Customer is worried about their safety using order SNX-6644.",
        "Customer says the cracked blender from order SNX-6644 is a hazard.",
    ],
)
def test_hazard_specific_generic_wording_counts(text):
    assert safety_mention(text) == "affirmed"
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert not {"summary_omits_safety_concern", "summary_negates_safety_concern"} & set(result.review.reasons)


def test_missing_unknowns_key_is_invalid_provider_output():
    """PR #4 round 3 P2: the schema requires unknowns; omission is not the same as an empty list."""
    result = service(json_response(openai_body({"summary": "Customer reports order SNX-1234 is late."}))).generate(gen_request())
    assert result.status == "failed" and result.error.code == "INVALID_PROVIDER_OUTPUT" and result.data is None


def test_explicit_empty_unknowns_is_still_valid():
    result = service(json_response(openai_body({"summary": "Customer reports order SNX-1234 is late.", "unknowns": []}))).generate(gen_request())
    assert result.status == "completed" and result.data.unknowns == []


# ------------------------------------------------------------ review fixes round 4 (PR #4)


@pytest.mark.parametrize(
    "ticket_text",
    [
        "My wrist broke when the step stool collapsed.",
        "His arm snapped under the falling shelf.",
        "Her ankle twisted on the loose packaging.",
        "My finger is bleeding from the exposed blade.",
        "My hand swelled up after it pinched me.",
        "My left knee cracked against the frame.",
        "My thumb just fractured on the hinge.",
        "Their shoulder dislocated lifting the box.",
    ],
    ids=["wrist-broke", "arm-snapped", "ankle-twisted", "finger-bleeding", "hand-swelled", "knee-cracked", "thumb-fractured", "shoulder-dislocated"],
)
def test_body_part_subject_injuries_detected(ticket_text):
    """PR #4 round 4 P1: possessive + body part + injury verb arms the safety gate."""
    assert mentions_safety_risk(ticket_text)


@pytest.mark.parametrize(
    "ticket_text",
    ["My phone broke after a week.", "My hand mixer broke on day two.", "My back panel cracked in shipping.", "The table leg snapped.", "My headphones broke."],
    ids=["phone-broke", "hand-mixer-broke", "back-panel-cracked", "table-leg-snapped", "headphones-broke"],
)
def test_object_subject_breakage_is_not_an_injury(ticket_text):
    assert not mentions_safety_risk(ticket_text)


def test_review_wrist_broke_omitted_from_summary_needs_review():
    """PR #4 round 4 P1, service level: 'My wrist broke' cannot vanish from a completed summary."""
    ticket = "My wrist broke when the step stool I ordered collapsed. Order SNX-7710, I want a refund."
    result = service(reply("Customer reports a collapsed step stool on order SNX-7710 and wants a refund.")).generate(gen_request(ticket))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


# Modal injury states: keep uncertainty in the existing body-part gate.
@pytest.mark.parametrize(
    "ticket_text",
    [
        "My wrist might be broken.",
        "My arm may be fractured.",
        "My ankle could be sprained.",
        "My wrist might have been fractured.",
    ],
    ids=["might-be-broken", "may-be-fractured", "could-be-sprained", "might-have-been-fractured"],
)
def test_modal_injury_states_detected(ticket_text):
    assert mentions_safety_risk(ticket_text)


@pytest.mark.parametrize(
    "ticket_text",
    [
        "My phone might be broken.",
        "My hand mixer might be broken.",
        "My wrist strap may be fractured.",
        "My wrist could break.",
    ],
    ids=["phone", "hand-mixer", "wrist-strap", "future-harm"],
)
def test_modal_object_damage_and_future_harm_are_not_injury_matches(ticket_text):
    assert not mentions_safety_risk(ticket_text)


def test_possible_broken_wrist_omitted_from_summary_needs_review():
    ticket = "My wrist might be broken after the step stool collapsed. Order SNX-7710, I want a refund."
    result = service(reply("Customer reports a collapsed step stool on order SNX-7710 and wants a refund.")).generate(gen_request(ticket))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


# ------------------------------------------------------------ review fixes round 5 (PR #4, Leo)

from backend.common.grounding import mentions_injury  # noqa: E402

# Leo's P1 probes verbatim, then paraphrases of each class.
LEO_INJURY_PROBES = [
    "My son's wrist is broken after the stool collapsed.",
    "My daughter's arm might be fractured.",
    "I broke a rib",
    "I fell and cracked my head",
    "My wrist might be badly broken",
    "My wrist may have broken when the stool tipped.",
    "a hairline fracture in my wrist",
    "she cut her finger on the blade",
    "My wrist might be cracked",
]
INJURY_PARAPHRASES = [
    "My husband's hand got cut on the edge.",
    "Our toddler's finger was badly swollen after it closed on him.",
    "I broke two toes when the shelf fell.",
    "He split his lip on the handle.",
    "The doctor says it's a fracture of the wrist.",
    "My grandmother's hip could have been fractured in the fall.",
]


@pytest.mark.parametrize("ticket_text", LEO_INJURY_PROBES + INJURY_PARAPHRASES)
def test_round5_injury_phrasings_arm_the_gate(ticket_text):
    """PR #4 round 5 (Leo P1): named relations, article/number objects, adverbs, 'may have', the noun, cut/cracked."""
    assert mentions_safety_risk(ticket_text) and mentions_injury(ticket_text)


@pytest.mark.parametrize(
    "ticket_text",
    [
        "My son's laptop is broken.",
        "My daughter's phone screen cracked.",
        "My son's toy arm snapped off.",
        "I broke a plate unpacking it.",
        "There is a hairline fracture in the casing.",
        "I cut the cardboard open.",
        "We split the order into two shipments.",
        "My hand was holding the broken lid.",
    ],
)
def test_round5_object_damage_is_still_not_an_injury(ticket_text):
    assert not mentions_safety_risk(ticket_text) and not mentions_injury(ticket_text)


@pytest.mark.parametrize("ticket_text", LEO_INJURY_PROBES)
def test_round5_probe_omitted_from_summary_needs_review(ticket_text):
    """Service level, clean decision: each probe whose summary omits the injury is needs_review, not completed."""
    ticket = f"{ticket_text} Order SNX-7710, I want a refund."
    result = service(reply("Customer reports a collapsed step stool on order SNX-7710 and wants a refund.")).generate(gen_request(ticket))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


HEATER_TICKET = "Order SNX-5120: the heater caught fire and burned my daughter badly, she was in the hospital."


def test_round5_leo_heater_hazard_word_does_not_surface_the_injury():
    """PR #4 round 5 (Leo P2), verbatim: a hazard word no longer satisfies the gate when someone was hurt."""
    result = service(reply("Customer reports the heater caught fire and wants a refund")).generate(gen_request(HEATER_TICKET))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "text",
    [
        "Customer reports a safety concern with the heater from order SNX-5120.",
        "Customer says the heater from order SNX-5120 is a fire hazard and dangerous.",
        "Customer says the heater from order SNX-5120 sparked and caught fire.",
    ],
)
def test_round5_hazard_only_summaries_of_an_injury_ticket_are_flagged(text):
    result = service(reply(text)).generate(gen_request(HEATER_TICKET))
    assert "summary_omits_safety_concern" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "Customer reports the heater from order SNX-5120 caught fire and burned their daughter, who was hospitalized.",
        "Customer says their daughter was burned when the heater from order SNX-5120 caught fire.",
        "Customer reports a fire with the heater from order SNX-5120 that injured their daughter.",
    ],
)
def test_round5_summaries_that_name_the_injury_pass(text):
    result = service(reply(text)).generate(gen_request(HEATER_TICKET))
    assert not {"summary_omits_safety_concern", "summary_negates_safety_concern"} & set(result.review.reasons)


def test_round5_negated_injury_mention_is_flagged():
    text = "Customer says the heater from order SNX-5120 caught fire; no injuries reported."
    result = service(reply(text)).generate(gen_request(HEATER_TICKET))
    assert "summary_negates_safety_concern" in result.review.reasons and result.status == "needs_review"


def test_round5_fear_of_injury_stays_a_hazard_ticket():
    """'Scared it causes an injury' (ticket 22) reports a hazard, not an injury: a safety-concern summary still passes."""
    assert not mentions_injury(SAFETY_TICKET)
    text = "Customer says order SNX-6644 is damaged and raises a safety concern about using it."
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert not {"summary_omits_safety_concern", "summary_negates_safety_concern"} & set(result.review.reasons)


# ------------------------------------------------------------ review fixes round 6 (PR #4, Richard)

RICHARD_HEATER_TICKET = "The heater caught fire and burned my daughter badly; she was in the hospital."


def test_round6_richard_risk_of_harm_does_not_surface_the_injury():
    """Richard's PR #4 round-6 P1 fixture, verbatim."""
    result = service(reply("The heater is a risk of harm.")).generate(gen_request(RICHARD_HEATER_TICKET))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "text",
    [
        "The heater poses a risk of injury.",
        "Customer says the heater could cause injury.",
        "Customer may need medical attention.",
        "Customer mentions a doctor.",
        "Customer reports a potential injury hazard from the heater.",
        "Customer says the heater might cause burns.",
        "Customer warns of a danger of injury from the heater.",
    ],
    ids=["risk-of-injury", "could-cause-injury", "medical-attention", "mentions-doctor", "potential-injury", "might-cause-burns", "danger-of-injury"],
)
def test_round6_generic_or_possible_harm_wording_is_not_an_injury_mention(text):
    result = service(reply(text)).generate(gen_request(RICHARD_HEATER_TICKET))
    assert "summary_omits_safety_concern" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "text",
    [
        "The heater caught fire and burned the customer's daughter.",
        "Customer's daughter was hospitalized with burns after the heater caught fire.",
        "Customer's daughter was injured when the heater caught fire.",
        "The heater fire left the customer's daughter with burns; she was taken to hospital.",
    ],
)
def test_round6_specific_injury_mentions_still_pass(text):
    result = service(reply(text)).generate(gen_request(RICHARD_HEATER_TICKET))
    assert not {"summary_omits_safety_concern", "summary_negates_safety_concern"} & set(result.review.reasons)


@pytest.mark.parametrize(
    "text",
    [
        "Customer says the cracked blender from order SNX-6644 may be a risk to use.",
        "Customer reports order SNX-6644 could cause injury and raises a safety concern.",
    ],
)
def test_round6_hazard_only_ticket_keeps_the_hazard_check(text):
    """Ticket 22 style ('scared ... causes an injury') is a hazard ticket: possible-harm wording still surfaces it."""
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert not {"summary_omits_safety_concern", "summary_negates_safety_concern"} & set(result.review.reasons)


# ------------------------------------------------------------ review fixes round 7 (PR #4, Richard: artifact_id)

from backend.generation.base import artifact_id  # noqa: E402


def _summary(tid: str, rid: str):
    req = gen_request(tid=tid, rid=rid)
    result = service(reply()).generate(req)  # _Checked runs validate_result("summaries", ...) on every result
    assert_conforms("summaries", req, result)
    return result


def test_round7_richard_colliding_id_pairs_get_different_artifact_ids():
    """Richard's PR #4 round-7 case, verbatim: both pairs used to give 'agent_summary:T:a:b'."""
    a = _summary("T:a", "b").data.artifact_id
    b = _summary("T", "a:b").data.artifact_id
    assert a != b
    assert (a, b) == ("agent_summary:T%3Aa:b", "agent_summary:T:a%3Ab")


@pytest.mark.parametrize(
    "tid, rid, expected",
    [
        ("50%", "run-1", "agent_summary:50%25:run-1"),  # '%' is always encoded
        ("T", "%3A", "agent_summary:T:%253A"),  # a literal '%3A' ...
        ("T", ":", "agent_summary:T:%3A"),  # ... is not the same as ':'
        ("Tickét-漢-😀", "run-1", "agent_summary:Tick%C3%A9t-%E6%BC%A2-%F0%9F%98%80:run-1"),  # unicode as UTF-8
        (" .", "run 1/2?#", "agent_summary:%20.:run%201%2F2%3F%23"),  # schema allows leading spaces; '/', '?', '#'
    ],
    ids=["percent", "literal-%3A", "colon", "unicode", "space-and-reserved"],
)
def test_round7_reserved_and_unicode_ids_are_encoded_and_schema_valid(tid, rid, expected):
    assert _summary(tid, rid).data.artifact_id == expected


def test_round7_encoding_is_injective_over_tricky_pairs():
    pairs = [("T:a", "b"), ("T", "a:b"), ("T%3Aa", "b"), ("T", "a%3Ab"), ("T:", "a:b"), ("T::a", "b"), ("%", "%"), ("%25", "%")]
    ids = [artifact_id("agent_summary", t, r) for t, r in pairs]
    assert len(set(ids)) == len(pairs)


def test_round7_long_ids_stay_schema_valid():
    """HQ27 sets no maxLength on IDs or artifact_id; a 50,000-character ID of reserved characters (150,000
    encoded) still passes validate_result."""
    tid, rid = ":" * 50_000, "%" * 50_000
    result = _summary(tid, rid)
    assert result.data.artifact_id == f"agent_summary:{'%3A' * 50_000}:{'%25' * 50_000}"


@pytest.mark.parametrize("tid, rid", [("TKT-001", "run-001"), ("TKT-777", "run-9"), ("1", "live-p3-1"), ("A_b.c~9", "smoke-20261019-224357-30")])
def test_round7_plain_ids_are_byte_for_byte_unchanged(tid, rid):
    """Backward compatibility: plain IDs (letters, digits, '-', '_', '.', '~') give exactly the old string."""
    assert artifact_id("agent_summary", tid, rid) == f"agent_summary:{tid}:{rid}"
    assert _summary(tid, rid).data.artifact_id == f"agent_summary:{tid}:{rid}"


def test_round7_fx07_fixture_is_unchanged():
    fx = load_fixture("FX-07_summary_result.json")
    assert fx["data"]["artifact_id"] == "agent_summary:TKT-001:run-001"
    assert artifact_id("agent_summary", "TKT-001", "run-001") == fx["data"]["artifact_id"]
