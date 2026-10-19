"""The questions Jev answers for every ticket.

Following the TypeSafe guidance: code keeps the rules, Jev only makes the
semantic judgments, and all independent questions go in one request (fan-out).
Each Choice criteria map is keyed by the exact HQ27 canonical decision.v1 label,
so Jev answers in the contract vocabulary and its native confidence describes the
label we report (no translation table). The OpenAI fallback uses the same criteria.

Two extra Noul checks carry signals the canonical labels cannot express
(escalation, out of scope); a "yes" adds a fixed uncertainty reason from
backend.common.grounding, which forces review.
"""

from __future__ import annotations

from ..common.contracts import CUSTOMER_INTENTS, ISSUE_TYPES, NEXT_ACTIONS
from ..common.grounding import ESCALATION_REASON, OUT_OF_SCOPE_REASON

ISSUE_TYPE_CRITERIA: dict[str, str] = {
    "delivery_issue": "The order is late, stuck, missing, marked delivered but not received, or the wrong item was delivered.",
    "damaged_item": "The item arrived damaged, defective or dead on arrival, or a part is missing.",
    "billing_issue": "A failed payment, a hold, a duplicate charge, a price mismatch, or a refund for a cancelled order.",
    "return_request": "The customer wants to return or exchange an item, asks about returns, or asks about the refund on a returned item.",
    "other": "An order change, a general question, or a ticket that is not about a ShopNest order.",
    "unknown": "The ticket does not say enough to tell what the issue is.",
}

CUSTOMER_INTENT_CRITERIA: dict[str, str] = {
    "status_update": "Wants to know where the order is, or wants it delivered.",
    "refund_request": "Wants money back, including reversing a charge or releasing a hold.",
    "replacement_request": "Wants the correct or a working item sent.",
    "other": "Genuinely undecided between outcomes (for example 'deliver it or refund me'), or asks for something outside this list.",
    "unknown": "The customer's request cannot be determined from the ticket.",
}

NEXT_ACTION_CRITERIA: dict[str, str] = {
    "review_refund_request": "Review refund or reversal eligibility, including duplicate charges.",
    "check_order_status": "Check the order or delivery status for a delivery or status question.",
    "request_clarification": "Key information is missing, so the agent must ask the customer first.",
    "route_to_agent": "Everything else: payment failures, returns and replacements, escalations, out-of-scope tickets and policy questions.",
}

# Yes/no checks. Each key maps to the plain-English item reported in
# decision.v1 missing_information when Jev answers "yes".
MISSING_INFO_QUESTIONS: dict[str, dict] = {
    "missing_order_id": {
        "label": "order number",
        "instructions": "Is a single, complete ShopNest order number missing from this ticket? "
        "ShopNest order numbers look like SNX- followed by digits (for example SNX-4421 or #SNX-9021). "
        "Such a string counts as a given order number even if the customer does not call it an order number "
        "and even if it appears without any label.",
        "criteria": {
            "true": "No SNX- number is given, the number looks incomplete, or the customer gives two conflicting numbers.",
            "false": "Exactly one SNX- number with digits is given anywhere in the ticket, labelled or not.",
        },
    },
    "missing_product": {
        "label": "product or item involved",
        "instructions": "Is it unclear which product or item this ticket is about?",
        "criteria": {
            "true": "The ticket does not identify the product or item.",
            "false": "The product or item is named or described.",
        },
    },
    "missing_problem": {
        "label": "description of the problem",
        "instructions": "Is the customer's actual problem or request unstated or too vague to act on?",
        "criteria": {
            "true": "An agent could not tell what is wrong or what the customer wants.",
            "false": "The problem and request are stated clearly enough to act on.",
        },
    },
}

NEEDS_CLARIFICATION_QUESTION: dict = {
    "type": "noul",
    "instructions": "Must the support agent ask the customer for more information before they can act on this ticket?",
    "criteria": {
        "true": "Key information is missing or contradictory, so the agent must ask the customer first.",
        "false": "The agent has enough information to take the next step.",
    },
}

# Signals the canonical labels drop. A "yes" adds the fixed reason to uncertainty_reasons.
SIGNAL_QUESTIONS: dict[str, dict] = {
    "escalation_recommended": {
        "reason": ESCALATION_REASON,
        "instructions": "Should this ticket be escalated to a specialist or supervisor for priority handling?",
        "criteria": {
            "true": "The customer threatens legal or regulatory action, a bank dispute or chargeback, or a complaint "
            "to an authority; reports a safety risk; or asks for escalation after repeated failed contacts.",
            "false": "None of those signals are present.",
        },
    },
    "out_of_scope": {
        "reason": OUT_OF_SCOPE_REASON,
        "instructions": "Is this ticket about something other than a ShopNest order, for example another company's service?",
        "criteria": {
            "true": "The ticket is about another company's order or service, not ShopNest.",
            "false": "The ticket is about a ShopNest order, account or policy.",
        },
    },
}


def build_questions() -> dict[str, dict]:
    """The full question set sent to Jev in one request."""
    questions: dict[str, dict] = {
        "issue_type": {
            "type": "choice",
            "instructions": "Which issue type best describes the main problem in this ShopNest support ticket? "
            "Ignore background complaints and focus on the concrete issue the customer needs resolved.",
            "criteria": ISSUE_TYPE_CRITERIA,
        },
        "customer_intent": {
            "type": "choice",
            "instructions": "What is the customer's main ask? Choose the main ask. Use other only when the customer is "
            "genuinely undecided or asks for something outside the list.",
            "criteria": CUSTOMER_INTENT_CRITERIA,
        },
        "next_action": {
            "type": "choice",
            "instructions": "What should the support agent do next? Recommend a step, do not assume any action has already been taken.",
            "criteria": NEXT_ACTION_CRITERIA,
        },
        "needs_clarification": NEEDS_CLARIFICATION_QUESTION,
    }
    for key, q in {**MISSING_INFO_QUESTIONS, **SIGNAL_QUESTIONS}.items():
        questions[key] = {"type": "noul", "instructions": q["instructions"], "criteria": q["criteria"]}
    return questions


def _check_alignment() -> None:
    # Guard against the criteria drifting from the contract label sets.
    assert set(ISSUE_TYPE_CRITERIA) == set(ISSUE_TYPES), "issue_type criteria != contract labels"
    assert set(CUSTOMER_INTENT_CRITERIA) == set(CUSTOMER_INTENTS), "customer_intent criteria != contract labels"
    assert set(NEXT_ACTION_CRITERIA) == set(NEXT_ACTIONS), "next_action criteria != contract labels"


_check_alignment()
