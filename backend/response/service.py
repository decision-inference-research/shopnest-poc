"""POST /v1/customer-responses: reply draft as generation.v1 (kind=customer_response).

The draft is never sent anywhere. Deterministic guards add review reasons when
the text looks like it claims a completed action or states a timeline that is
not in the supplied policy.
"""

from __future__ import annotations

import re

from ..common.contracts import GenerationRequest
from ..common.grounding import mentions_threat, order_ids, unsupported_order_ids, word_count
from ..generation.base import GenerationService, load_prompt

MAX_WORDS = 180  # prompt asks for < 150

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["response", "unknowns"],
    "properties": {
        "response": {"type": "string"},
        "unknowns": {"type": "array", "items": {"type": "string"}},
    },
}

# Phrases that assert an action already happened. A draft must only promise next steps.
COMPLETED_ACTION_PATTERNS = [
    r"\b(?:we|i)(?:\s+have|['’]ve)\s+(?:already\s+)?(?:issued|processed|refunded|reversed|released|credited|shipped|sent|dispatched|cancelled|canceled|updated|arranged|approved)\b",
    r"\b(?:refund|reversal|replacement|credit|return label)\s+(?:has|have)\s+been\s+(?:issued|processed|initiated|approved|sent|shipped|credited|completed)\b",
    r"\b(?:your|the)\s+(?:order|item|package|replacement|refund)\s+(?:has|have)\s+been\s+(?:shipped|dispatched|refunded|processed|delivered|cancelled|canceled|approved)\b",
    r"\bis\s+on\s+(?:its|the)\s+way\b",
    r"\b(?:we\s+)?guarantee\b",
]
_COMPLETED_RE = [re.compile(p, re.IGNORECASE) for p in COMPLETED_ACTION_PATTERNS]

# Timelines allowed by the supplied policy: 3-5 and 5-7 business days.
ALLOWED_RANGES = {(3, 5), (5, 7)}
_RANGE_RE = re.compile(r"\b(\d+)\s*(?:-|–|to)\s*(\d+)\s+business\s+days?\b", re.IGNORECASE)
_SINGLE_RE = re.compile(r"\b(?:within|in)\s+(\d+)\s+(?:business\s+)?(?:days?|hours?)\b", re.IGNORECASE)


# Asking for an order number the customer already gave (live: ticket 23, "SNX-3301" read as a ticket id).
_ASKS_ORDER_NUMBER_RE = re.compile(
    r"\b(?:provide|share|send|give|include|confirm|tell\s+us|let\s+us\s+know|what\s+is|what's|need)\b[^.?!]{0,60}\border\s+(?:number|id|#)"
    r"|\border\s+(?:number|id|#)[^.?!]{0,30}\?",
    re.IGNORECASE,
)

# Safety language in the ticket means the draft must tell the customer to stop using the product (live: ticket 22).
# Only electric-shock phrasing counts: "genuinely shocking" service is not a hazard (live: ticket 10).
_SAFETY_RE = re.compile(
    r"\b(?:injur\w*|scared|unsafe|smok\w*|spark\w*|burn\w*|fire"
    r"|electric(?:al)?\s+shocks?|(?:gave|gives|give|got|get|getting)\s+(?:me\s+)?(?:an?\s+)?(?:electric\s+)?shocks?|shocked\s+me|got\s+shocked)\b",
    re.IGNORECASE,
)
# Accept the usual ways of saying it (live: ticket 22 wrote "hold off on using").
_STOP_USING_RE = re.compile(r"\b(?:stop|avoid|hold\s+off\s+on)\s+using\b|\b(?:do\s+not|don['’]t)\s+use\b", re.IGNORECASE)

# Timing promises the agent cannot back up (live: ticket 14 "as soon as possible"). "as soon as we have them"
# is a condition, not a promise, so a bare "soon" only counts when it is not followed by "as".
_TIMING_PROMISE_RE = re.compile(
    r"\b(?:shortly|as\s+soon\s+as\s+possible|soon(?!\s+as\b)|asap|immediately|right\s+away|in\s+no\s+time)\b",
    re.IGNORECASE,
)


def timing_promises(text: str) -> list[str]:
    return [m.group(0) for m in _TIMING_PROMISE_RE.finditer(text)]


def asks_for_order_number(text: str) -> bool:
    return bool(_ASKS_ORDER_NUMBER_RE.search(text))


def mentions_safety_risk(ticket_text: str) -> bool:
    return bool(_SAFETY_RE.search(ticket_text))


def completed_action_claims(text: str) -> list[str]:
    return [m.group(0) for rx in _COMPLETED_RE for m in rx.finditer(text)]


def off_policy_timelines(text: str) -> list[str]:
    bad = [m.group(0) for m in _RANGE_RE.finditer(text) if (int(m.group(1)), int(m.group(2))) not in ALLOWED_RANGES]
    bad += [m.group(0) for m in _SINGLE_RE.finditer(text)]
    return bad


class ResponseService(GenerationService):
    kind = "customer_response"
    prompt_version = "response.v2"
    system_prompt = load_prompt(__file__, "prompt_v2.md")
    schema_name = "customer_response"
    schema = SCHEMA
    text_field = "response"

    def checks(self, req: GenerationRequest, text: str, unknowns: list[str]) -> list[str]:
        reasons: list[str] = []
        if completed_action_claims(text):
            reasons.append("possible_unsupported_action_claim")
        if timing_promises(text):
            reasons.append("timing_promise")
        if off_policy_timelines(text):
            reasons.append("timeline_not_in_supplied_policy")
        if unsupported_order_ids(text, req.ticket.support_ticket_desc):
            reasons.append("response_mentions_order_id_not_in_ticket")
        ticket_text = req.ticket.support_ticket_desc
        # Two different SNX- numbers (live: ticket 6) means asking which one is correct, not redundant.
        if len(order_ids(ticket_text)) == 1 and asks_for_order_number(text):
            reasons.append("asks_for_info_already_given")
        if mentions_safety_risk(ticket_text) and not _STOP_USING_RE.search(text):
            reasons.append("safety_advice_missing")
        if mentions_threat(ticket_text):
            reasons.append("threat_requires_priority_review")
        if word_count(text) > MAX_WORDS:
            reasons.append("response_exceeds_length_guidance")
        d = req.decision
        if d is not None:
            if d.next_action == "escalate_to_specialist":
                reasons.append("escalation_case_priority_review")
            if d.issue_type == "out_of_scope":
                reasons.append("out_of_scope_ticket")
        return reasons
