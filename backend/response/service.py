"""POST /v1/customer-responses: reply draft as generation.v1 (kind=customer_response).

The draft is never sent anywhere. Deterministic guards add review reasons when
the text looks like it claims a completed action or states a timeline that is
not in the supplied policy.
"""

from __future__ import annotations

import re

from ..common.contracts import GenerationRequest
from ..common.grounding import (
    ESCALATION_REASON,
    OUT_OF_SCOPE_REASON,
    mentions_safety_risk,
    mentions_threat,
    order_ids,
    unsupported_order_ids,
    word_count,
)
from ..generation.base import GenerationService, load_prompt

MAX_WORDS = 150  # same limit the prompt states; anything longer is flagged for review, not rejected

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
    # Present-tense completions ("your refund is complete"). Not after a condition or a check:
    # "once the refund is complete", "we will confirm the refund is processed".
    r"(?<!once )(?<!when )(?<!after )(?<!until )(?<!before )(?<!if )(?<!whether )(?<!ensure )(?<!confirm )(?<!check )(?<!sure )"
    r"(?<!ensure that )(?<!confirm that )(?<!sure that )(?<!check that )"
    r"\b(?:your|the)\s+(?:refund|reversal|replacement|credit|exchange|return|order|item|package|charger|issue|case)\s+(?:is|was)\s+(?:now\s+|already\s+)?"
    r"(?:complete|completed|done|issued|processed|approved|shipped|dispatched|sent|resolved|finali[sz]ed|taken\s+care\s+of)\b",
    r"\b(?:has|have)\s+(?:already\s+)?been\s+(?:taken\s+care\s+of|resolved|sorted(?:\s+out)?|handled|fixed)\b",
    r"\b(?:it|this|that)(?:\s+is|['’]s)\s+(?:all\s+)?(?:been\s+)?(?:taken\s+care\s+of|sorted(?:\s+out)?)\b",
]
_COMPLETED_RE = [re.compile(p, re.IGNORECASE) for p in COMPLETED_ACTION_PATTERNS]

# Simple-past completions (PR #5 round 2): "We processed your refund", "I refunded the charge", "We already
# credited your account". sent / shipped / dispatched only count when the object is a replacement, refund,
# credit or new item, so "I'm sorry we sent the wrong item" and "the blender we sent arrived cracked" (what the
# customer reported) are not claims.
_SIMPLE_PAST_RE = re.compile(
    r"\b(?:we|i)\s+(?:already\s+|just\s+)?"
    r"(?:(?:processed|refunded|reversed|released|credited|cancell?ed|approved|issued|arranged|updated)\b"
    r"|(?:sent|shipped|dispatched)\s+(?:you\s+)?(?:(?:a|an|the|your)\s+)?(?:new\s+\w+|replacement\b|refund\b|credit\b))",
    re.IGNORECASE,
)
# Same exemptions as the other completion patterns: a condition or check right before the subject
# ("once we processed", "we will confirm that we refunded"), or an apology in the same clause.
_PAST_CONDITION_BEFORE_RE = re.compile(
    r"\b(?:once|when|if|after|as\s+soon\s+as|until|before|whether|ensure|confirm|check|sure)(?:\s+that)?\s*$", re.IGNORECASE
)
_APOLOGY_RE = re.compile(r"\b(?:sorry|apologi[sz]e|apologies|regret|unfortunately)\b", re.IGNORECASE)
_CLAUSE_BREAK_RE = re.compile(r"[.,;!?\n]")


def _simple_past_claims(text: str) -> list[str]:
    claims = []
    for m in _SIMPLE_PAST_RE.finditer(text):
        clause_before = _CLAUSE_BREAK_RE.split(text[: m.start()])[-1]
        if _PAST_CONDITION_BEFORE_RE.search(clause_before) or _APOLOGY_RE.search(clause_before):
            continue
        claims.append(m.group(0))
    return claims

# Timelines allowed by the supplied policy: 3-5 and 5-7 business days (digits or words).
ALLOWED_RANGES = {(3, 5), (5, 7)}
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_N = r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
_RANGE_RE = re.compile(rf"\b{_N}\s*(?:-|–|to)\s*{_N}\s+business\s+days?\b", re.IGNORECASE)
_SINGLE_RE = re.compile(r"\b(?:within|in)\s+(\d+)\s+(?:business\s+)?(?:days?|hours?)\b", re.IGNORECASE)
# Any other duration is a timeline we were not given ("takes 10 days", "within a week", "2 weeks").
# Durations that describe the past ("it has been 14 days", "seven days past the estimate") are not promises.
_DURATION_RE = re.compile(
    r"\b(?:\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fourteen|fifteen|twenty|thirty"
    r"|a\s+few|a\s+couple\s+of|several)\s+(?:business\s+|working\s+|calendar\s+)?(?:days?|weeks?|hours?|months?)\b"
    r"(?!\s+(?:ago|past|late|overdue|since|old|now)\b)",
    re.IGNORECASE,
)
_PAST_CONTEXT_RE = re.compile(r"\b(?:been|for|after|past|last|over|almost|nearly|than)\s+$", re.IGNORECASE)


def _as_int(token: str) -> int:
    return int(token) if token.isdigit() else _NUMBER_WORDS[token.lower()]


# Asking for an order number the customer already gave (live: ticket 23, "SNX-3301" read as a ticket id).
_ASKS_ORDER_NUMBER_RE = re.compile(
    r"\b(?:provide|share|send|give|include|confirm|tell\s+us|let\s+us\s+know|what\s+is|what's|need)\b[^.?!]{0,60}\border\s+(?:number|id|#)"
    r"|\border\s+(?:number|id|#)[^.?!]{0,30}\?",
    re.IGNORECASE,
)

# Safety language in the ticket (backend.common.grounding.SAFETY_RE) means the draft must tell the
# customer to stop using the product (live: ticket 22). Accept the usual ways of saying it (live: ticket 22
# wrote "hold off on using"), but negated or contradicted advice does not count.
_STOP_USING_RE = re.compile(
    r"\b(?:stop|avoid|hold\s+off\s+on|discontinue)\s+using\b|\b(?:do\s+not|don['’]t)\s+(?:use|(?:keep|continue)\s+(?:using|to\s+use))\b",
    re.IGNORECASE,
)
_CONTRADICTED_ADVICE_RE = re.compile(
    r"\b(?:do\s+not|don['’]t|doesn['’]t|won['’]t|no)\s+(?:need|have)\s+to\s+stop\b"
    r"|(?<!not )(?<!n't )(?<!n’t )\b(?:keep|continue)\s+(?:using|to\s+use)\b"
    r"|\b(?:it\s+is|it['’]s)\s+(?:still\s+|perfectly\s+)?safe\s+to\s+(?:keep\s+)?us(?:e|ing)\b",
    re.IGNORECASE,
)

# Timing promises the agent cannot back up (live: ticket 14 "as soon as possible"). "as soon as we have them"
# is a condition, not a promise, so a bare "soon" only counts when it is not followed by "as".
_TIMING_PROMISE_RE = re.compile(
    r"\b(?:shortly|as\s+soon\s+as\s+possible|soon(?!\s+as\b)|asap|immediately|right\s+away|in\s+no\s+time)\b",
    re.IGNORECASE,
)


# A timing word is only a promise when it is attached to something we do. In an instruction to the
# customer ("please stop using the blender right away", live: ticket 22) it is advice, not a promise.
_OUR_ACTION_RE = re.compile(
    r"\b(?:we|we['’](?:ll|re)|i|i['’]ll|our|us|the\s+team|team|you['’]ll\s+(?:receive|get|hear)|you\s+will\s+(?:receive|get|hear)"
    r"|hear\s+back|expect|update|refund|ship|reverse|process|send|deliver|contact|reach\s+out|resolve"
    r"|will\s+be\s+(?:sorted|resolved|fixed|handled|done|processed|shipped|sent|refunded|reversed|delivered|updated))\b",
    re.IGNORECASE,
)
_CUSTOMER_INSTRUCTION_RE = re.compile(
    r"\b(?:stop\s+using|unplug|disconnect|turn\s+(?:it\s+)?off|switch\s+(?:it\s+)?off|discontinue|avoid\s+using|hold\s+off"
    r"|do\s+not\s+use|don['’]t\s+use|keep\s+it\s+away|move\s+away)\b",
    re.IGNORECASE,
)


def timing_promises(text: str) -> list[str]:
    found = []
    for m in _TIMING_PROMISE_RE.finditer(text):
        clause = re.split(r"[.;!?\n]", text[: m.start()])[-1]
        ours = [a.end() for a in _OUR_ACTION_RE.finditer(clause)]
        instructions = [i.end() for i in _CUSTOMER_INSTRUCTION_RE.finditer(clause)]
        # Flag only when our action is the closest thing the timing word attaches to.
        if ours and (not instructions or max(ours) > max(instructions)):
            found.append(m.group(0))
    return found


def asks_for_order_number(text: str) -> bool:
    return bool(_ASKS_ORDER_NUMBER_RE.search(text))


def has_affirmative_safety_advice(text: str) -> bool:
    return bool(_STOP_USING_RE.search(text)) and not _CONTRADICTED_ADVICE_RE.search(text)


def completed_action_claims(text: str) -> list[str]:
    return [m.group(0) for rx in _COMPLETED_RE for m in rx.finditer(text)] + _simple_past_claims(text)


def off_policy_timelines(text: str) -> list[str]:
    bad: list[str] = []
    masked = text
    for m in _RANGE_RE.finditer(text):
        if (_as_int(m.group(1)), _as_int(m.group(2))) in ALLOWED_RANGES:
            masked = masked[: m.start()] + " " * (m.end() - m.start()) + masked[m.end() :]
        else:
            bad.append(m.group(0))
    bad += [m.group(0) for m in _SINGLE_RE.finditer(masked)]
    for m in _DURATION_RE.finditer(masked):
        if not _PAST_CONTEXT_RE.search(masked[max(0, m.start() - 20) : m.start()]):
            bad.append(m.group(0))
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
        if mentions_safety_risk(ticket_text) and not has_affirmative_safety_advice(text):
            reasons.append("safety_advice_missing")
        if mentions_threat(ticket_text):
            reasons.append("threat_requires_priority_review")
        if word_count(text) > MAX_WORDS:
            reasons.append("response_exceeds_length_guidance")
        # The canonical labels cannot say "escalate" or "not ShopNest"; the decision carries them as
        # fixed uncertainty reasons (backend.common.grounding), which these guards match exactly.
        if ESCALATION_REASON in req.decision.uncertainty_reasons:
            reasons.append("escalation_case_priority_review")
        if OUT_OF_SCOPE_REASON in req.decision.uncertainty_reasons:
            reasons.append("out_of_scope_ticket")
        return reasons
