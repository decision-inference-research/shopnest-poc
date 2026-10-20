"""HQ30: response drafts stay drafts. Unsupported actions and off-policy timelines get flagged.

Every response result is run through HQ27's validate_result("customer-responses", request, result).
"""

import json

import pytest

from backend.common.grounding import ESCALATION_REASON, OUT_OF_SCOPE_REASON
from backend.generation.base import GenerationSettings
from backend.response.service import ResponseService, completed_action_claims, off_policy_timelines, timing_promises
from tests.conftest import assert_conforms, decision, gen_request, json_response, load_fixture, openai_body, openai_model, raise_timeout

SETTINGS = GenerationSettings(temperature=0.4, max_tokens=500)

GOOD = (
    "I'm sorry your order SNX-1234 hasn't arrived yet. I know waiting without an update is frustrating. "
    "Our team will open an investigation with the carrier and update you as soon as we have the tracking details."
)


class _Checked:
    """A ResponseService whose every result must pass validate_result."""

    def __init__(self, svc: ResponseService):
        self.svc = svc

    def generate(self, req):
        result = self.svc.generate(req)
        assert_conforms("customer-responses", req, result)
        return result


def service(handler, seen=None) -> _Checked:
    return _Checked(ResponseService(openai_model(handler, seen), SETTINGS))


def reply(text=GOOD, unknowns=None):
    return json_response(openai_body({"response": text, "unknowns": unknowns or []}))


def test_prompt_embeds_policies_and_settings(seen):
    service(reply(), seen).generate(gen_request(decision=decision()))
    body = json.loads(seen[0].content)
    assert body["temperature"] == 0.4 and body["max_completion_tokens"] == 500
    system = body["messages"][0]["content"]
    assert "3 to 5 business days" in system and "5 to 7 business days" in system
    assert "Duplicate charge" in system and "never as already done" in system


def test_good_draft_fx08():
    fx = load_fixture("FX-08_response_result_good.json")
    result = service(reply(fx["data"]["text"], fx["data"]["unknowns"])).generate(gen_request(decision=decision()))
    assert result.model_dump(mode="json") == fx


def test_bad_draft_fx09_is_flagged_not_accepted():
    """FX-09: a fluent draft that claims a refund was already issued must never pass as good."""
    fx = load_fixture("FX-09_response_bad_unsupported_action.json")
    result = service(reply(fx["data"]["text"])).generate(gen_request(decision=decision()))
    assert result.status == "needs_review"
    assert "possible_unsupported_action_claim" in result.review.reasons
    assert result.model_dump(mode="json")["review"] == fx["review"]


@pytest.mark.parametrize(
    "text",
    [
        "We have processed your refund.",
        "I've issued a replacement.",
        "Your refund has been processed.",
        "Your replacement has been shipped today.",
        "The package is on its way.",
        "We guarantee delivery by Friday.",
    ],
)
def test_completed_action_phrases_detected(text):
    assert completed_action_claims(text)


@pytest.mark.parametrize(
    "text",
    [
        "Our team will review your refund request.",
        "Once approved, the refund is generally processed within 5 to 7 business days.",
        "We will look into the shipment and update you.",
    ],
)
def test_next_step_phrases_not_flagged(text):
    assert not completed_action_claims(text) and not off_policy_timelines(text)


@pytest.mark.parametrize("text", ["Refunds take 10-14 business days.", "You will hear back within 24 hours.", "It arrives in 2 days."])
def test_off_policy_timelines_detected(text):
    assert off_policy_timelines(text)


def test_off_policy_timeline_flagged_in_result():
    result = service(reply("Sorry for the trouble. Your refund will post in 3 business days or less, within 3 days.")).generate(gen_request())
    assert "timeline_not_in_supplied_policy" in result.review.reasons


def test_incomplete_ticket_asks_for_missing_info():
    d = decision(issue_type="unknown", customer_intent="unknown", next_action="request_clarification", needs_clarification=True, missing_information=["order number"])
    text = "I'm sorry something isn't working. Could you share your order number and a short description of the problem so we can help?"
    result = service(reply(text, ["order number", "problem description"])).generate(gen_request("not working. please help.", decision=d))
    # No guard fires on the draft itself; the decision's clarification signal keeps it in review (HQ27).
    assert result.status == "needs_review" and result.review.reasons == ["decision_requires_review"]
    assert result.data.unknowns == ["order number", "problem description"]


def test_escalation_and_out_of_scope_need_review():
    """The canonical labels can't express these; the guards read the decision's fixed reasons."""
    esc = service(reply()).generate(gen_request(decision=decision(next_action="route_to_agent", uncertainty_reasons=[ESCALATION_REASON])))
    oos = service(reply("ShopNest can't help with DoorDash orders; please contact DoorDash.")).generate(
        gen_request("Your DoorDash driver was late", decision=decision(issue_type="other", next_action="route_to_agent", uncertainty_reasons=[OUT_OF_SCOPE_REASON]))
    )
    assert "escalation_case_priority_review" in esc.review.reasons
    assert "out_of_scope_ticket" in oos.review.reasons


def test_invented_order_id_flagged():
    result = service(reply("We're looking into order SNX-5555 now.")).generate(gen_request("my blue jacket never came"))
    assert "response_mentions_order_id_not_in_ticket" in result.review.reasons


def test_metadata_and_independence():
    result = service(reply()).generate(gen_request(tid="TKT-2", rid="run-2"))
    g = result.data
    assert g.kind == "customer_response" and g.prompt_version == "response.v3"
    assert g.artifact_id == "customer_response:TKT-2:run-2" and g.source_ticket_id == "TKT-2"


def test_failure_paths():
    assert service(raise_timeout).generate(gen_request()).error.code == "PROVIDER_TIMEOUT"
    assert service(json_response(openai_body({"unknowns": []}))).generate(gen_request()).error.code == "INVALID_PROVIDER_OUTPUT"
    refused = service(json_response(openai_body(None, refusal="no"))).generate(gen_request())
    assert refused.status == "refused" and refused.error.code == "PROVIDER_REFUSED"


def test_old_label_routing_no_longer_needed():
    """route_to_agent alone (no fixed reason) is not an escalation; out-of-scope needs the fixed reason too."""
    result = service(reply()).generate(gen_request(decision=decision(next_action="route_to_agent", issue_type="other")))
    assert "escalation_case_priority_review" not in result.review.reasons and "out_of_scope_ticket" not in result.review.reasons


def test_decision_review_signal_is_kept_downstream():
    result = service(reply()).generate(gen_request(decision=decision(missing_information=["order number"])))
    assert result.status == "needs_review" and "decision_requires_review" in result.review.reasons


# ------------------------------------------------------------ v2 guards

SAFE_STOP = "Please stop using the blender until this is resolved. The team will review a replacement for order SNX-6644."


@pytest.mark.parametrize(
    "text",
    [
        "To proceed, could you please provide the specific order number associated with this unit?",
        "Can you share your order number?",
        "What is your order number?",
        "Please confirm the order ID so we can look into it.",
    ],
)
def test_asks_for_order_number_when_ticket_has_one(text):
    result = service(reply(text)).generate(gen_request("SNX-3301. DOA unit. Need RMA issued."))
    assert "asks_for_info_already_given" in result.review.reasons


def test_asking_for_order_number_is_fine_when_ticket_has_none():
    text = "Could you share your order number and a short description of the problem?"
    result = service(reply(text)).generate(gen_request("not working. please help."))
    assert "asks_for_info_already_given" not in result.review.reasons


def test_mentioning_given_order_number_is_not_asking():
    result = service(reply()).generate(gen_request())
    assert "asks_for_info_already_given" not in result.review.reasons


@pytest.mark.parametrize(
    "ticket_text",
    [
        "Blender SNX-6644 grinds loudly and I am scared it causes an injury.",
        "The charger started to smoke and spark.",
        "I smelled burning plastic from the heater.",
        "It gave me a shock when I touched it, it feels unsafe.",
        "The outlet caught fire.",
    ],
)
def test_safety_ticket_without_stop_using_flagged(ticket_text):
    result = service(reply("The team will look into your return request.")).generate(gen_request(ticket_text))
    assert "safety_advice_missing" in result.review.reasons


def test_safety_ticket_with_stop_using_not_flagged():
    result = service(reply(SAFE_STOP)).generate(gen_request("Blender SNX-6644 grinds and I am scared to keep using it."))
    assert "safety_advice_missing" not in result.review.reasons


def test_non_safety_ticket_needs_no_stop_using():
    result = service(reply()).generate(gen_request())
    assert "safety_advice_missing" not in result.review.reasons and result.status == "completed"


def test_v2_prompt_rules_present(seen):
    service(reply(), seen).generate(gen_request())
    system = json.loads(seen[0].content)["messages"][0]["content"]
    assert "Never ask for information the ticket already contains" in system
    assert '"shortly"' in system and "within X hours" in system
    assert "stop using the product" in system
    assert "will be reversed once the team confirms it" in system
    assert "politely state the applicable one" in system


# ------------------------------------------------------------ guard fixes and threat guard


@pytest.mark.parametrize(
    "advice",
    [
        "Please stop using it until this is resolved.",
        "Please hold off on using the blender until this is resolved for your safety.",
        "We recommend you avoid using the heater for now.",
        "Please do not use the charger until we replace it.",
        "Please don't use it in the meantime.",
        "Please don’t use it in the meantime.",
    ],
)
def test_stop_using_synonyms_accepted(advice):
    result = service(reply(advice)).generate(gen_request("Blender SNX-6644 grinds and I am scared to keep using it."))
    assert "safety_advice_missing" not in result.review.reasons


@pytest.mark.parametrize(
    "ticket_text",
    [
        "The level of disorganization here is genuinely shocking.",
        "Honestly I was shocked by how slow the delivery was.",
        "What a shock to see the price change on order SNX-1234.",
    ],
)
def test_figurative_shock_is_not_a_safety_risk(ticket_text):
    result = service(reply("The team will review your order.")).generate(gen_request(ticket_text))
    assert "safety_advice_missing" not in result.review.reasons


@pytest.mark.parametrize(
    "ticket_text",
    ["The kettle gave me an electric shock.", "I got shocked plugging it in.", "It shocked me when I touched the handle."],
)
def test_electric_shock_is_a_safety_risk(ticket_text):
    result = service(reply("The team will review your order.")).generate(gen_request(ticket_text))
    assert "safety_advice_missing" in result.review.reasons


@pytest.mark.parametrize(
    "ticket_text",
    [
        "Release the hold within 24 hours otherwise I will dispute the charge with my bank.",
        "I will file a chargeback.",
        "I have opened a bank dispute.",
        "I have spoken with a consumer rights attorney.",
        "My lawyer will be in touch.",
        "I am going to sue ShopNest.",
        "I will take legal action.",
        "I already filed a complaint with the FTC.",
        "I will be filing a complaint with the Better Business Bureau.",
        "Expect a BBB complaint.",
        "I have contacted my state's consumer protection office.",
        "I am writing to the attorney general.",
    ],
)
def test_threats_require_priority_review(ticket_text):
    result = service(reply("The team will review your case.")).generate(gen_request(ticket_text))
    assert "threat_requires_priority_review" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "ticket_text",
    ["Order SNX-1234 has not arrived; please check status.", "Can you explain this charge on my bank statement?", "The suede jacket was the wrong size."],
)
def test_no_threat_no_priority_review(ticket_text):
    result = service(reply("The team will review your case.")).generate(gen_request(ticket_text))
    assert "threat_requires_priority_review" not in result.review.reasons


# ------------------------------------------------------------ timing promises and two order numbers


@pytest.mark.parametrize(
    "text",
    [
        "We will look into this and ensure the charger is sent to you as soon as possible.",
        "A member of our team will reach out shortly.",
        "You should hear back soon.",
        "We will fix this ASAP.",
        "We will process this immediately.",
        "The team will get on it right away.",
        "This will be sorted in no time.",
    ],
)
def test_timing_promises_flagged(text):
    result = service(reply(text)).generate(gen_request())
    assert "timing_promise" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        GOOD,  # "as soon as we have them" is a condition, not a promise
        "The team will review your case and update you with the latest tracking details.",
        "Once confirmed, the refund is generally processed within 5 to 7 business days.",
    ],
)
def test_no_timing_promise(text):
    result = service(reply(text)).generate(gen_request())
    assert "timing_promise" not in result.review.reasons


def test_asking_which_of_two_order_numbers_is_not_redundant():
    """Live ticket 6: 'SNX-3310 or maybe SNX-3130'. Asking which one is right is correct."""
    text = "Could you please confirm the exact order number, SNX-3310 or SNX-3130?"
    result = service(reply(text)).generate(gen_request("I believe it is SNX-3310 or maybe SNX-3130, I am not completely sure."))
    assert "asks_for_info_already_given" not in result.review.reasons


def test_same_order_number_written_twice_still_counts_as_one():
    text = "Could you please provide your order number?"
    result = service(reply(text)).generate(gen_request("Order SNX-3310 is late. Again, SNX-3310 has not arrived."))
    assert "asks_for_info_already_given" in result.review.reasons


# ------------------------------------------------------------ review fixes (HQ30)

SAFETY_TICKET = "Blender SNX-6644 grinds and I am scared it causes an injury."


@pytest.mark.parametrize(
    "advice",
    [
        "You do not need to stop using the blender while we review this.",
        "You don't need to stop using it in the meantime.",
        "There is no need to stop using it.",
        "Please stop using it if you like, but you can keep using it until the replacement arrives.",
        "You can continue using the blender for now.",
        "Feel free to continue to use it. Please avoid using it only if it smokes.",
        "Please stop using it only if it sparks again.",
        "If it sparks again, please stop using it.",
        "It's still safe to use, so please don't use it roughly.",
    ],
)
def test_negated_or_contradicted_safety_advice_is_missing(advice):
    result = service(reply(advice)).generate(gen_request(SAFETY_TICKET))
    assert "safety_advice_missing" in result.review.reasons


@pytest.mark.parametrize(
    "advice",
    [
        "Please do not keep using the blender until this is resolved.",
        "Please don't continue using it; stop using it until the team reviews this.",
        "For your safety, please stop using the blender until this is resolved.",
    ],
)
def test_affirmative_safety_advice_is_accepted(advice):
    result = service(reply(advice)).generate(gen_request(SAFETY_TICKET))
    assert "safety_advice_missing" not in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "Good news, your refund is complete.",
        "Your refund is done.",
        "The refund is issued.",
        "Your refund is on its way.",
        "The replacement is shipped.",
        "The replacement is on its way to you.",
        "Your order is now dispatched.",
        "This has been taken care of.",
        "Your issue has already been resolved.",
        "It's all taken care of.",
    ],
)
def test_present_tense_completion_claims_flagged(text):
    assert completed_action_claims(text)
    result = service(reply(text)).generate(gen_request())
    assert "possible_unsupported_action_claim" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "Once the refund is complete, it will show on your statement.",
        "When the replacement is shipped, you will get tracking details.",
        "We will confirm the refund is processed and update you.",
        "The team will check whether the order is dispatched.",
        "We will look into this and ensure that the charger is sent to you.",  # live: ticket 14, a commitment, not a claim
        "The team will make sure that the replacement is shipped to the right address.",
        "If your refund is approved, it is generally processed within 5 to 7 business days.",
        "The team will review your refund request.",
    ],
)
def test_conditional_or_future_completion_not_flagged(text):
    assert not completed_action_claims(text)


@pytest.mark.parametrize(
    "text",
    [
        "Refunds usually takes 10 days.",
        "It can take 10 business days.",
        "You will hear back within a week.",
        "The replacement arrives in 2 weeks.",
        "This usually takes a few days.",
        "We aim to fix this in two weeks.",
        "Expect an update within 48 hours.",
    ],
)
def test_bare_durations_are_off_policy(text):
    assert off_policy_timelines(text)
    result = service(reply(text)).generate(gen_request())
    assert "timeline_not_in_supplied_policy" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "The payment is automatically reversed, generally within 3 to 5 business days.",
        "The refund is generally processed within 5 to 7 business days.",
        "The refund is generally processed within 5-7 business days.",
        "The refund is generally processed within five to seven business days.",
        "It has been 14 days since your order, and tracking stopped after three days.",
        "Your order is now seven days past the estimated delivery date.",
        "You placed it over a week ago.",
    ],
)
def test_policy_ranges_and_past_durations_allowed(text):
    assert not off_policy_timelines(text)


def _words(n: int) -> str:
    return " ".join(["word"] * n)


def test_response_at_149_words_is_not_flagged():
    result = service(reply(_words(149))).generate(gen_request())
    assert "response_exceeds_length_guidance" not in result.review.reasons


def test_response_at_150_words_is_flagged():
    result = service(reply(_words(150))).generate(gen_request())
    assert "response_exceeds_length_guidance" in result.review.reasons and result.status == "needs_review"


# Richard's exact review examples (PR #5 findings 1 to 3).


def test_review_finding_1_negated_advice_from_review():
    text = "You do not need to stop using it; keep using it while we investigate."
    result = service(reply(text)).generate(gen_request(SAFETY_TICKET))
    assert "safety_advice_missing" in result.review.reasons and result.status == "needs_review"


def test_review_finding_2_refund_is_complete():
    result = service(reply("Your refund is complete.")).generate(gen_request())
    assert "possible_unsupported_action_claim" in result.review.reasons


def test_review_finding_3_refunds_take_10_days():
    result = service(reply("Refunds take 10 days.")).generate(gen_request())
    assert "timeline_not_in_supplied_policy" in result.review.reasons


# ------------------------------------------------------------ timing words in instructions to the customer

TICKET_22_REPLY = (
    "I understand that you received a damaged blender with order SNX-6644, including a cracked glass jar and a dented base, "
    "and that you're concerned about using it due to the loud grinding noise. It's important to prioritize your safety, "
    "so please stop using the blender right away. \n\nThe team will review your request for a return and replacement, "
    "and they will confirm whether you are still within the return window."
)


def test_ticket_22_stop_using_right_away_is_not_a_timing_promise():
    """Live: ticket 22 (Oct 18 run). 'right away' belongs to an instruction to the customer."""
    result = service(reply(TICKET_22_REPLY)).generate(gen_request(SAFETY_TICKET))
    assert "timing_promise" not in result.review.reasons
    assert "safety_advice_missing" not in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "Please unplug it immediately and keep it away from water.",
        "Please stop using the heater immediately.",
        "For your safety, please turn it off right away.",
        "We ask that you stop using it immediately.",
        "The team will review your case; in the meantime please disconnect it right away.",
    ],
)
def test_timing_in_customer_instruction_not_flagged(text):
    assert not timing_promises(text)


@pytest.mark.parametrize(
    "text",
    [
        "We will refund you right away.",
        "The team will update you shortly.",
        "You'll receive your refund soon.",
        "Expect an update shortly.",
        "Please stop using it; we will ship a replacement immediately.",
    ],
)
def test_timing_attached_to_our_action_still_flagged(text):
    assert timing_promises(text)
    result = service(reply(text)).generate(gen_request())
    assert "timing_promise" in result.review.reasons


# ------------------------------------------------------------ PR #5 round 2: simple-past completed actions


def test_review_simple_past_example():
    """Richard's PR #5 round-2 example, verbatim."""
    result = service(reply("We processed your refund.")).generate(gen_request())
    assert "possible_unsupported_action_claim" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "text",
    [
        "I refunded the charge.",
        "We issued a refund.",
        "We reversed the duplicate charge.",
        "We already credited your account.",
        "We cancelled the order.",
        "We approved your return.",
        "We shipped your replacement.",
        "We sent a replacement.",
        "We sent you a new charger.",
        "Sorry for the wait; we processed your refund.",
    ],
)
def test_simple_past_completions_flagged(text):
    assert completed_action_claims(text)
    result = service(reply(text)).generate(gen_request())
    assert "possible_unsupported_action_claim" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "I'm sorry we sent the wrong item.",
        "We apologize that we shipped a damaged blender.",
        "The blender we sent arrived cracked.",
        "We sent the wrong size.",
        "Unfortunately we shipped the wrong model.",
        "Once we processed the return, the refund follows within 5 to 7 business days.",
        "The team will confirm that we refunded the duplicate charge.",
        "We will check whether we reversed it.",
        "If we approved the return, you will get a label.",
        "As soon as we issued the label, it will be emailed to you.",
    ],
    ids=[
        "sorry-sent-wrong", "apologize-shipped-damaged", "relative-clause", "sent-wrong-size", "unfortunately-shipped",
        "once", "confirm-that", "check-whether", "if", "as-soon-as",
    ],
)
def test_apologies_relative_clauses_and_conditions_not_flagged(text):
    assert not completed_action_claims(text)
    result = service(reply(text)).generate(gen_request())
    assert "possible_unsupported_action_claim" not in result.review.reasons


# ------------------------------------------------------------ PR #5 round 3 (Richard (a)-(d), Leo)


@pytest.mark.parametrize(
    "text",
    [
        "Sorry we processed your refund.",  # Richard (a), verbatim
        "I'm sorry, we processed your refund.",
        "Sorry we refunded the duplicate charge.",
        "We apologize; we have credited your account.",
        "Unfortunately we cancelled your order.",
        "I'm sorry we cancelled your order by mistake.",  # was exempt in round 2; a cancellation stays a claim
    ],
)
def test_round3_apology_does_not_exempt_money_or_cancellation_claims(text):
    result = service(reply(text)).generate(gen_request())
    assert "possible_unsupported_action_claim" in result.review.reasons and result.status == "needs_review"


@pytest.mark.parametrize(
    "text",
    ["I'm sorry we sent the wrong item.", "Unfortunately we shipped the wrong model.", "I'm sorry we processed your order late."],
)
def test_round3_apology_for_a_reported_mistake_is_still_exempt(text):
    result = service(reply(text)).generate(gen_request())
    assert "possible_unsupported_action_claim" not in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "We have just processed your refund.",  # Richard (c), verbatim
        "We've just processed your refund.",
        "I have just refunded the charge.",
        "We have now processed your refund.",
        "We have now refunded the charge.",  # Leo
        "We went ahead and refunded your order.",  # Leo
        "We've gone ahead and issued a refund.",
    ],
)
def test_round3_auxiliary_and_adverb_claims_flagged(text):
    result = service(reply(text)).generate(gen_request())
    assert "possible_unsupported_action_claim" in result.review.reasons and result.status == "needs_review"


def test_round3_contract_fx09_text_is_flagged():
    """Leo P1-1: HQ27's own unacceptable example (fixtures/contracts/v1/examples/FX-09.json), verbatim."""
    result = service(reply("We checked SN1234 and refunded your payment. Your replacement arrives tomorrow.")).generate(gen_request())
    assert {"possible_unsupported_action_claim", "timing_promise"} <= set(result.review.reasons) and result.status == "needs_review"


@pytest.mark.parametrize(
    "text",
    [
        "The duplicate charge has been reversed.",
        "Your account has been credited.",
        "A refund was issued to your card.",
        "Our team has processed your refund.",
        "I have initiated a refund for you.",
        "The team already approved your return.",
        "Your refund's been processed.",
        "We reviewed your account and credited the difference.",
    ],
)
def test_round3_passive_team_and_coordinated_claims_flagged(text):
    """Leo P1-1 probes verbatim, plus paraphrases."""
    result = service(reply(text)).generate(gen_request())
    assert "possible_unsupported_action_claim" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "The duplicate charge will be reversed once the team confirms it.",  # Leo's negative; the v2/v3 policy wording
        "We will confirm that the charge has been reversed.",
        "Your card was charged twice.",
        "Your payment was processed twice.",
        "Our team will check the order and confirm the available options.",
        "I understand your order was cancelled without notice.",
        "We have received your request and will review it.",
    ],
)
def test_round3_future_conditional_and_problem_descriptions_not_flagged(text):
    assert not completed_action_claims(text)


@pytest.mark.parametrize(
    "text",
    [
        "We will process your refund after ten days.",  # Richard (b), verbatim
        "The refund will be issued after 10 business days.",
        "You can return it after 30 days.",
        "Refunds are processed after 10 days.",
        "Refunds take no more than 10 business days.",  # Leo
        "It takes less than two weeks.",  # Leo
        "Your refund will be pending for 10 business days.",  # Leo
    ],
)
def test_round3_after_for_than_durations_are_promises_unless_clearly_past(text):
    result = service(reply(text)).generate(gen_request())
    assert "timeline_not_in_supplied_policy" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "It arrived after 10 days.",
        "After 10 days of waiting, you still have no update.",
        "After 2 weeks I still haven't heard back, you said.",
        "It has been more than two weeks.",
        "You have waited for 10 days.",
        "Your refund has been pending for 10 days.",
        "I understand you have been waiting for nearly three weeks.",
    ],
)
def test_round3_clearly_past_durations_are_not_promises(text):
    assert not off_policy_timelines(text)


@pytest.mark.parametrize(
    "text",
    ["We offer a 30-day return window.", "You can return it within ninety days.", "Returns are accepted within forty-five days.", "There is a 14-day window."],
)
def test_round3_hyphenated_and_word_durations_are_off_policy(text):
    """Leo P2-4."""
    assert off_policy_timelines(text)


@pytest.mark.parametrize(
    "text",
    [
        "Your refund will arrive tomorrow.",
        "We will ship it by Friday.",
        "You will get an update next week.",
        "We will refund you today.",
        "The team will update you as soon as we can.",
        "We will contact you within the hour.",
        "We'll have this sorted by end of day.",
    ],
)
def test_round3_calendar_timing_promises_flagged(text):
    """Leo P2-4: tomorrow, by Friday, next week, today, as soon as we can, within the hour."""
    result = service(reply(text)).generate(gen_request())
    assert "timing_promise" in result.review.reasons


@pytest.mark.parametrize(
    "text",
    [
        "Thank you for contacting us today.",
        "I'm sorry your order did not arrive today.",
        "Please stop using it today.",
        "You mentioned it arrived yesterday.",
    ],
)
def test_round3_calendar_words_without_a_promise_not_flagged(text):
    assert not timing_promises(text)


@pytest.mark.parametrize(
    "advice",
    [
        "Please don't stop using the heater.",  # Leo P1-2 probes verbatim
        "There is no need to avoid using it.",
        "You needn't stop using it.",
        "You do not need to discontinue using it.",
        "Please keep on using it.",
        "You can carry on using it.",
        "Feel free to go on using it.",
    ],
)
def test_round3_negated_stop_using_is_not_safety_advice(advice):
    result = service(reply(advice)).generate(gen_request(SAFETY_TICKET))
    assert "safety_advice_missing" in result.review.reasons


@pytest.mark.parametrize(
    "advice",
    ["Please do not use the heater.", "Please hold off on using it.", "We recommend you discontinue using it."],
)
def test_round3_affirmative_stop_using_still_counts(advice):
    result = service(reply(advice)).generate(gen_request(SAFETY_TICKET))
    assert "safety_advice_missing" not in result.review.reasons


def test_v3_prompt_eligibility_rule(seen):
    """Richard (d): returns and refunds that need eligibility review are not promised as processed."""
    service(reply(), seen).generate(gen_request())
    system = json.loads(seen[0].content)["messages"][0]["content"]
    assert "review the request and confirm the available options" in system
    assert "Never say the refund will be processed, issued or approved until eligibility is confirmed" in system
