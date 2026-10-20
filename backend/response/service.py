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

MAX_WORDS = 150  # the prompt's strict limit: drafts must contain fewer than 150 words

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

# Completed claims with an actor, a passive subject or a coordinated verb (PR #5 rounds 2 and 3):
# - actor: "We processed your refund", "We have just processed", "we've now refunded", "We went ahead and
#   refunded", "Our team has processed your refund", "I have initiated a refund";
# - passive: "The duplicate charge has been reversed", "Your account has been credited", "A refund was issued";
# - coordinated: "We checked SN1234 and refunded your payment" (HQ27's FX-09 text).
# sent / shipped / dispatched only count when the object is a replacement, refund, credit or new item, so
# "the blender we sent arrived cracked" (what the customer reported) is not a claim.
_ACTOR = r"(?:we|i|(?:our|the)\s+(?:\w+\s+)?team)"
_PERFECT = r"(?:\s+(?:have|has)|['’]ve)?"
_CLAIM_ADVERBS = r"(?:\s+(?:already|just|now|also|successfully|recently|since|(?:went|gone)\s+ahead\s+and)){0,2}"
_MONEY_VERB = r"refunded|reversed|credited|released|voided|reimbursed|cancell?ed|approved"
_ACTION_VERB = rf"{_MONEY_VERB}|processed|issued|initiated|completed|arranged|updated"
_SENT = r"(?:sent|shipped|dispatched)\s+(?:you\s+)?(?:(?:a|an|the|your)\s+)?(?:new\s+\w+|replacement\b|refund\b|credit\b)"
_ACTOR_CLAIM_RE = re.compile(rf"\b{_ACTOR}{_PERFECT}{_CLAIM_ADVERBS}\s+(?:(?:{_ACTION_VERB})\b|{_SENT})", re.IGNORECASE)
_COORDINATED_CLAIM_RE = re.compile(
    rf"\b{_ACTOR}{_PERFECT}\s+\w+ed\b[^.,;!?\n]{{0,60}}?\band(?:\s+(?:already|then|also))?\s+(?:(?:{_ACTION_VERB})\b|{_SENT})",
    re.IGNORECASE,
)
_REFUND_NOUN = r"refunds?|reversals?|replacements?|credits?|reimbursements?|return\s+labels?|exchanges?"
_BILLING_NOUN = r"charges?|payments?|accounts?|cards?|holds?|funds|money|amounts?"
_SUBJECT = r"\b(?:the|your|a|an|this|that|our)\s+(?:\w+\s+)?"
_PASSIVE_CLAIM_RE = re.compile(
    rf"{_SUBJECT}(?:{_REFUND_NOUN}|{_BILLING_NOUN})(?:\s+(?:has|have)|['’]s)(?:\s+(?:already|now|just|also))?\s+been\s+"
    rf"(?:{_ACTION_VERB}|sent|shipped|dispatched)\b"
    rf"|{_SUBJECT}(?:{_REFUND_NOUN})\s+(?:was|were)\s+(?:already\s+|just\s+)?(?:{_ACTION_VERB}|sent|shipped|dispatched)\b"
    # "Your card was charged twice" describes the problem; only money moved back to the customer is a claim.
    rf"|{_SUBJECT}(?:{_BILLING_NOUN})\s+(?:was|were)\s+(?:already\s+|just\s+)?(?:{_MONEY_VERB})\b",
    re.IGNORECASE,
)
# Exemptions: a condition or check right before the claim ("once we processed", "we will confirm that the
# refund has been issued"). An apology only exempts acknowledging a mistake the customer reported ("I'm sorry
# we sent the wrong item"); a refund, credit, reversal, replacement, approval or cancellation stays a claim
# after an apology ("Sorry we processed your refund", PR #5 round 3, Richard (a)).
_PAST_CONDITION_BEFORE_RE = re.compile(
    r"\b(?:once|when|if|after|as\s+soon\s+as|until|before|whether|ensure|confirm|check|sure)(?:\s+that)?\s*$", re.IGNORECASE
)
_APOLOGY_RE = re.compile(r"\b(?:sorry|apologi[sz]e|apologies|regret|unfortunately)\b", re.IGNORECASE)
_MISTAKE_RE = re.compile(r"\b(?:wrong|incorrect|damaged|broken|defective|late|delayed|by\s+mistake|in\s+error|mistakenly|accidentally)\b", re.IGNORECASE)
_MONEY_CLAIM_RE = re.compile(rf"\b(?:{_MONEY_VERB}|refunds?|credits?|reversals?|reimburs\w*|replacements?|money\s+back)\b", re.IGNORECASE)
_CLAUSE_BREAK_RE = re.compile(r"[.,;!?\n]")


def _exempt_claim(text: str, start: int, end: int) -> bool:
    clause_before = _CLAUSE_BREAK_RE.split(text[:start])[-1]
    if _PAST_CONDITION_BEFORE_RE.search(clause_before):
        return True
    if not _APOLOGY_RE.search(clause_before):
        return False
    claim_clause = text[start:end] + _CLAUSE_BREAK_RE.split(text[end:])[0]
    return bool(_MISTAKE_RE.search(claim_clause)) and not _MONEY_CLAIM_RE.search(claim_clause)


def _claims_with_exemptions(text: str) -> list[str]:
    return [
        m.group(0)
        for rx in (_ACTOR_CLAIM_RE, _COORDINATED_CLAIM_RE, _PASSIVE_CLAIM_RE)
        for m in rx.finditer(text)
        if not _exempt_claim(text, m.start(), m.end())
    ]

# Timelines allowed by the supplied policy: 3-5 and 5-7 business days (digits or words).
ALLOWED_RANGES = {(3, 5), (5, 7)}
_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_N = r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
_RANGE_RE = re.compile(rf"\b{_N}\s*(?:-|–|to)\s*{_N}\s+business\s+days?\b", re.IGNORECASE)
_SINGLE_RE = re.compile(r"\b(?:within|in)\s+(\d+)\s+(?:business\s+)?(?:days?|hours?)\b", re.IGNORECASE)
# Any other duration is a timeline we were not given ("takes 10 days", "within a week", "2 weeks").
# Durations that describe the past ("it has been 14 days", "seven days past the estimate") are not promises.
# "30-day return window" and "within ninety days" count too (PR #5 round 3, Leo P2-4).
_DURATION_RE = re.compile(
    r"\b(?:\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen"
    r"|seventeen|eighteen|nineteen|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:-(?:one|two|three|four|five|six|seven|eight|nine))?"
    r"|a\s+few|a\s+couple\s+of|several)(?:\s+|-)(?:(?:business|working|calendar)(?:\s+|-))?(?:days?|weeks?|hours?|months?)\b"
    r"(?!\s+(?:ago|past|late|overdue|since|old|now)\b)",
    re.IGNORECASE,
)
# "been 14 days", "the past two weeks" always describe the past. for / after / over / almost / nearly / than
# only do in a clearly past construction (PR #5 round 3, Richard (b)): "it arrived after 10 days", "after 10
# days of waiting", "after 2 weeks I still haven't", "it has been more than two weeks". With a future or modal
# verb ("We will process your refund after ten days") or none at all ("no more than 10 business days") the
# duration is a timeline we were not given.
_ALWAYS_PAST_BEFORE_RE = re.compile(r"\b(?:been|past|last)\s+$", re.IGNORECASE)
_MAYBE_PAST_BEFORE_RE = re.compile(r"\b(?:for|after|over|almost|nearly|than)\s+$", re.IGNORECASE)
_FUTURE_RE = re.compile(
    r"\b(?:will|would|can|could|should|shall|may|might|must|going\s+to|expect\w*)\b|['’]ll\b", re.IGNORECASE
)
_PAST_MARKER_RE = re.compile(
    r"\b(?:has|have|had|was|were|been|did|didn['’]t|haven['’]t|hasn['’]t|hadn['’]t|wasn['’]t|weren['’]t|still|ago"
    r"|came|took|went|got|left|sent|spent|paid|bought|waited)\b"
    r"|(?<!\bis )(?<!\bare )(?<!\bbe )(?<!\bget )(?<!\bgets )\b\w+ed\b",
    re.IGNORECASE,
)
_PAST_AFTER_RE = re.compile(r"^\s*(?:of\s+(?:waiting|no|nothing)|without\b)", re.IGNORECASE)


def _describes_past(text: str, start: int, end: int) -> bool:
    before = text[:start]
    if _ALWAYS_PAST_BEFORE_RE.search(before[-20:]):
        return True
    if not _MAYBE_PAST_BEFORE_RE.search(before[-20:]):
        return False
    clause_before = re.split(r"[.,;!?\n]", before)[-1]
    clause_after = re.split(r"[.,;!?\n]", text[end:])[0]
    if _FUTURE_RE.search(clause_before):
        return False
    return bool(_PAST_MARKER_RE.search(clause_before) or _PAST_AFTER_RE.search(clause_after) or _PAST_MARKER_RE.search(clause_after))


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
    r"|(?<!not )(?<!n't )(?<!n’t )\b(?:keep|continue)\s+(?:on\s+)?(?:using|to\s+use)\b"
    r"|(?<!not )(?<!n't )(?<!n’t )\b(?:carry|go)\s+on\s+using\b"
    r"|\b(?:it\s+is|it['’]s)\s+(?:still\s+|perfectly\s+)?safe\s+to\s+(?:keep\s+)?us(?:e|ing)\b",
    re.IGNORECASE,
)

# Timing promises the agent cannot back up (live: ticket 14 "as soon as possible"). "as soon as we have them"
# is a condition, not a promise, so a bare "soon" only counts when it is not followed by "as".
# Calendar promises count too (PR #5 round 3, Leo P2-4): "arrive tomorrow", "by Friday", "next week", "within the
# hour", "as soon as we can". "today" only with a future verb, so "thank you for contacting us today" is not one.
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_TIMING_PROMISE_RE = re.compile(
    r"\b(?:shortly|as\s+soon\s+as\s+possible|soon(?!\s+as\b)|asap|immediately|right\s+away|in\s+no\s+time"
    r"|as\s+soon\s+as\s+(?:we|i|the\s+team)\s+(?:can|could|are\s+able|possibly\s+can)|as\s+quickly\s+as\s+(?:possible|we\s+can)"
    rf"|tomorrow|tonight|later\s+today|today|this\s+week|next\s+(?:week|business\s+day|{_DAY})"
    rf"|by\s+(?:the\s+)?(?:end\s+of\s+(?:the\s+)?(?:day|week)|{_DAY}|the\s+weekend|eod)"
    r"|within\s+(?:the\s+(?:next\s+)?|an\s+)hour|in\s+an\s+hour)\b",
    re.IGNORECASE,
)
_NEEDS_FUTURE = {"today", "this week"}


# A timing word is only a promise when it is attached to something we do. In an instruction to the
# customer ("please stop using the blender right away", live: ticket 22) it is advice, not a promise.
_OUR_ACTION_RE = re.compile(
    r"\b(?:we|we['’](?:ll|re)|i|i['’]ll|our|us|the\s+team|team|you['’]ll\s+(?:receive|get|hear)|you\s+will\s+(?:receive|get|hear)"
    r"|hear\s+back|expect|update|refund|ship|reverse|process|send|deliver|contact|reach\s+out|resolve|arriv\w*"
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
        if m.group(0).lower() in _NEEDS_FUTURE and not _FUTURE_RE.search(clause):
            continue
        ours = [a.end() for a in _OUR_ACTION_RE.finditer(clause)]
        instructions = [i.end() for i in _CUSTOMER_INSTRUCTION_RE.finditer(clause)]
        # Flag only when our action is the closest thing the timing word attaches to.
        if ours and (not instructions or max(ours) > max(instructions)):
            found.append(m.group(0))
    return found


def asks_for_order_number(text: str) -> bool:
    return bool(_ASKS_ORDER_NUMBER_RE.search(text))


# Stop-using advice only counts when it is not negated or made conditional right before it (PR #5 round 3,
# Leo P1-2): "Please don't stop using the heater", "There is no need to avoid using it", "You needn't stop using
# it", "You do not need to discontinue using it", "only if it smokes stop using it" are not advice.
_ADVICE_NEGATED_BEFORE_RE = re.compile(
    r"\b(?:(?:do|does|did)\s+not|don['’]t|doesn['’]t|didn['’]t|never|not|no|needn['’]t|shouldn['’]t|should\s+not"
    r"|won['’]t|if|when|unless|whether)(?:\s+(?:need|needs|have|has)\s+to)?(?:\s+(?:need|have)\s+to)?\s*$",
    re.IGNORECASE,
)


_ADVICE_CONDITIONAL_RE = re.compile(r"\\b(?:if|when|unless|whether)\\b", re.IGNORECASE)


def has_affirmative_safety_advice(text: str) -> bool:
    if _CONTRADICTED_ADVICE_RE.search(text):
        return False
    for m in _STOP_USING_RE.finditer(text):
        clause_before = _CLAUSE_BREAK_RE.split(text[: m.start()])[-1]
        sentence_before = re.split(r"[.!?;\\n]", text[: m.start()])[-1]
        sentence_after = re.split(r"[.!?;\\n]", text[m.end() :])[0]
        if not _ADVICE_NEGATED_BEFORE_RE.search(clause_before) and not (
            _ADVICE_CONDITIONAL_RE.search(sentence_before) or _ADVICE_CONDITIONAL_RE.search(sentence_after)
        ):
            return True
    return False


def completed_action_claims(text: str) -> list[str]:
    return [m.group(0) for rx in _COMPLETED_RE for m in rx.finditer(text)] + _claims_with_exemptions(text)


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
        if not _describes_past(masked, m.start(), m.end()):
            bad.append(m.group(0))
    return bad


class ResponseService(GenerationService):
    kind = "customer_response"
    prompt_version = "response.v3"  # v2 plus the eligibility rule (PR #5 round 3, Richard (d)); v2 is kept
    system_prompt = load_prompt(__file__, "prompt_v3.md")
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
        if word_count(text) >= MAX_WORDS:
            reasons.append("response_exceeds_length_guidance")
        # The canonical labels cannot say "escalate" or "not ShopNest"; the decision carries them as
        # fixed uncertainty reasons (backend.common.grounding), which these guards match exactly.
        if ESCALATION_REASON in req.decision.uncertainty_reasons:
            reasons.append("escalation_case_priority_review")
        if OUT_OF_SCOPE_REASON in req.decision.uncertainty_reasons:
            reasons.append("out_of_scope_ticket")
        return reasons
