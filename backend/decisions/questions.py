"""The questions Jev answers for every ticket.

Following the TypeSafe guidance: code keeps the rules, Jev only makes the
semantic judgments, and all independent questions go in one request (fan-out).
Each Choice criteria map is keyed by the exact decision.v1 label, so mapping
an answer back to the contract needs no translation table.
"""

from __future__ import annotations

from ..common.contracts import CUSTOMER_INTENTS, ISSUE_TYPES, NEXT_ACTIONS

ISSUE_TYPE_CRITERIA: dict[str, str] = {
    "delivery_delay": "The order has not arrived yet: it is late, stuck in processing or transit, or tracking stopped updating.",
    "not_received_marked_delivered": "Tracking or the app says the order was delivered, but the customer did not receive it.",
    "wrong_item": "The customer received a different product, model, size or variant than the one ordered.",
    "damaged_or_defective": "The item arrived damaged, broken, dead on arrival, or does not work.",
    "missing_part": "The item arrived but a component or accessory (for example a charger) is missing from the box.",
    "payment_failure": "Payment could not be completed at checkout, or money is held or deducted without a confirmed order.",
    "duplicate_charge": "The customer was charged more than once for the same order.",
    "refund_status": "The customer is waiting for a refund on a cancelled or returned order.",
    "return_or_exchange": "The customer wants to return or exchange an item and the item itself is not reported as faulty.",
    "order_change": "The customer wants to change order details such as the delivery address before shipping.",
    "pricing_discrepancy": "The amount charged differs from the listed price or the invoice.",
    "general_inquiry": "A question about a policy or an order status with no problem reported.",
    "out_of_scope": "The ticket is not about a ShopNest order, for example a complaint about another company's service.",
    "unclear": "The ticket does not say what the problem is, so no issue type can be identified.",
}

CUSTOMER_INTENT_CRITERIA: dict[str, str] = {
    "refund": "Wants their money back.",
    "replacement": "Wants the correct or a working item sent.",
    "refund_or_replacement": "Explicitly accepts either a refund or a replacement, or is undecided between them.",
    "delivery_or_status_update": "Wants the order delivered or wants to know where it is.",
    "cancel_order": "Wants to cancel the order.",
    "payment_resolution": "Wants a failed or stuck payment resolved so the order can go through.",
    "charge_reversal": "Wants an incorrect, duplicate or held charge reversed or released.",
    "policy_information": "Wants information about a policy such as a return window.",
    "order_update": "Wants order details changed.",
    "escalation": "Mainly wants the case escalated to a supervisor or specialist team.",
    "unclear": "The customer's request cannot be determined from the ticket.",
}

NEXT_ACTION_CRITERIA: dict[str, str] = {
    "provide_status_update": "Look up the order and tell the customer its current status.",
    "investigate_shipment": "Open a carrier or warehouse investigation into a late, stuck or missing shipment.",
    "initiate_return_or_replacement": "Start a return, exchange or replacement for a wrong, damaged or incomplete item.",
    "investigate_payment": "Check payment records for a failed payment, hold or duplicate charge.",
    "review_refund_eligibility": "Check the refund status or eligibility under the refund policy.",
    "answer_policy_question": "Answer a policy question directly.",
    "update_order_details": "Update order details such as the address before shipping.",
    "escalate_to_specialist": "Hand to a specialist or supervisor because of legal or regulatory threats, safety risk, repeated failed contacts, or an explicit escalation request.",
    "request_clarification": "Ask the customer for the information needed before anything else can be done.",
    "redirect_out_of_scope": "Tell the customer this is not a ShopNest matter and point them to the right party.",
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
            "instructions": "What outcome is the customer asking ShopNest for?",
            "criteria": CUSTOMER_INTENT_CRITERIA,
        },
        "next_action": {
            "type": "choice",
            "instructions": "What should the support agent do next? Recommend a step, do not assume any action has already been taken.",
            "criteria": NEXT_ACTION_CRITERIA,
        },
        "needs_clarification": NEEDS_CLARIFICATION_QUESTION,
    }
    for key, q in MISSING_INFO_QUESTIONS.items():
        questions[key] = {"type": "noul", "instructions": q["instructions"], "criteria": q["criteria"]}
    return questions


def _check_alignment() -> None:
    # Guard against the criteria drifting from the contract label sets.
    assert set(ISSUE_TYPE_CRITERIA) == set(ISSUE_TYPES), "issue_type criteria != contract labels"
    assert set(CUSTOMER_INTENT_CRITERIA) == set(CUSTOMER_INTENTS), "customer_intent criteria != contract labels"
    assert set(NEXT_ACTION_CRITERIA) == set(NEXT_ACTIONS), "next_action criteria != contract labels"


_check_alignment()
