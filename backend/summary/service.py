"""POST /v1/summaries: agent-facing summary as generation.v1 (kind=agent_summary)."""

from __future__ import annotations

import re

from ..common.contracts import GenerationRequest
from ..common.grounding import (
    INJURY_TERMS,
    SAFETY_TERMS,
    mentions_injury,
    mentions_safety_risk,
    mentions_threat,
    unsupported_order_ids,
    word_count,
)
from ..generation.base import GenerationService, load_prompt

MAX_WORDS = 60  # same limit the prompt states; anything longer is flagged for review, not rejected

# A safety ticket's summary must surface the concern (prompt rule 3), not just the product fault. Any
# ticket safety term counts (PR #4 finding P2-6). Generic words (safety, risk, hazard, danger) count only
# when they refer to a hazard or injury (PR #4 round 3): "safety concern", "fire hazard", "a risk to use",
# "dangerous", "not safe", "worried about their safety". A bare "risk" ("a risk of a return delay") does not.
_GENERIC_SAFETY = (
    r"safety\s+(?:concerns?|issues?|risks?|hazards?|problems?|complaints?|defects?|reasons?|recalls?)"
    r"|(?:fire|electrical|electric|shock|burn|choking|health|injury|physical|safety|tripping|cut)\s+(?:hazards?|risks?|dangers?)"
    r"|(?:risks?|dangers?|hazards?)\s+(?:to|for)\s+(?:use|using|users?|health|life|lives|children|kids|people|pets|anyone|someone"
    r"|him|her|them|me|us|(?:my|his|her|their|our|your)\s+(?:health|safety|child|children|kids|family|son|daughter|baby|toddler|pets?))"
    r"|(?:concern(?:ed|s)?|worr\w*|fear\w*|afraid)\s+(?:about|for)\s+(?:(?:my|his|her|their|our|your|the|its)\s+)?safety"
    r"|(?:not|isn['’]t|wasn['’]t|aren['’]t|never)\s+safe|dangerous|hazardous"
    r"|(?:a|the)\s+(?:potential\s+|serious\s+|real\s+)?(?:hazard|danger)(?=\s*(?:[.,;!?\n]|$))"
)
_SAFETY_MENTION_RE = re.compile(rf"\b(?:{SAFETY_TERMS}|{_GENERIC_SAFETY})\b", re.IGNORECASE)
# When the ticket reports that someone was hurt, the summary must name the injury: a hazard word ("caught
# fire") or a generic "safety concern" does not surface it (PR #4 round 5, Leo P2), and neither do generic
# words (harm, medical, doctor) or possible harm ("risk of injury", "could cause injury") (PR #4 round 6, P1).
_INJURY_MENTION_RE = re.compile(
    rf"\b(?:{INJURY_TERMS}|injur(?:ed|y|ies|ing)|hurt|burn(?:ed|t|s)(?!\s+out)|scald\w*|bleed\w*|bled|fractur\w*|sprain\w*"
    r"|bruis\w*|stitches|hospitali[sz]\w*|wounded|wounds)\b",
    re.IGNORECASE,
)
# A mention right after possible-harm wording describes a risk, not the injury: "risk of injury", "danger of
# injury", "potential injury", "could / may / might cause injury", "fears it could hurt someone".
_POSSIBLE_HARM_BEFORE_RE = re.compile(
    r"\b(?:risks?|danger|chance|potential|possible|possibly|could|may|might|can|would|cause|causes|causing|lead\s+to"
    r"|fear\w*|afraid|worried)\b(?:\W+\w+){0,2}?\W*$",
    re.IGNORECASE,
)
# A mention that is negated ("no safety issue", "without injury", "risk-free return") does not surface it:
# a negator up to 3 words before the term in the same clause, or "-free" / "free" right after it.
_NEGATOR_BEFORE_RE = re.compile(r"\b(?:no|not|without|never|isn['’]t|aren['’]t|wasn['’]t|free\s+of)\b(?:\W+\w+){0,3}?\W*$", re.IGNORECASE)
_FREE_AFTER_RE = re.compile(r"^(?:-|\s)?free\b", re.IGNORECASE)
_CLAUSE_BREAK_RE = re.compile(r"[.,;!?\n]")


def safety_mention(text: str, pattern: re.Pattern[str] = _SAFETY_MENTION_RE) -> str:
    """'none' (no mention), 'negated' (every mention negated) or 'affirmed'."""
    mentions = list(pattern.finditer(text))
    if pattern is _INJURY_MENTION_RE:  # possible harm does not surface an actual injury
        mentions = [m for m in mentions if not _POSSIBLE_HARM_BEFORE_RE.search(_CLAUSE_BREAK_RE.split(text[: m.start()])[-1])]
    if not mentions:
        return "none"
    for m in mentions:
        clause_before = _CLAUSE_BREAK_RE.split(text[: m.start()])[-1]
        if not (_NEGATOR_BEFORE_RE.search(clause_before) or _FREE_AFTER_RE.search(text[m.end() :])):
            return "affirmed"
    return "negated"


# The summary must report policy claims as claims, never as a ShopNest breach (live: ticket 21
# "exceeding the stated policy"). Breach wording within a few words of "policy" or "SLA", either order.
_BREACH = r"(?:exceed\w*|past\s+(?:the|that)\s+window|violat\w*|breach\w*)"
_POLICY = r"(?:polic(?:y|ies)|SLAs?)"
# Up to 5 words, never across a sentence or clause break; commas count as breaks (finding P2-7).
_NEAR = r"(?:[^\w.,;!?]+\w+){0,5}?[^\w.,;!?]+"
_POLICY_BREACH_RE = re.compile(rf"\b{_BREACH}{_NEAR}{_POLICY}\b|\b{_POLICY}{_NEAR}{_BREACH}", re.IGNORECASE)


def asserts_policy_breach(text: str) -> bool:
    return bool(_POLICY_BREACH_RE.search(text))


SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "unknowns"],
    "properties": {
        "summary": {"type": "string"},
        "unknowns": {"type": "array", "items": {"type": "string"}},
    },
}


class SummaryService(GenerationService):
    kind = "agent_summary"
    prompt_version = "summary.v2"
    system_prompt = load_prompt(__file__, "prompt_v2.md")
    schema_name = "agent_summary"
    schema = SCHEMA
    text_field = "summary"

    def checks(self, req: GenerationRequest, text: str, unknowns: list[str]) -> list[str]:
        reasons: list[str] = []
        if word_count(text) > MAX_WORDS:
            reasons.append("summary_exceeds_length_guidance")
        if unsupported_order_ids(text, req.ticket.support_ticket_desc):
            reasons.append("summary_mentions_order_id_not_in_ticket")
        if asserts_policy_breach(text):
            reasons.append("summary_asserts_policy_breach")
        if mentions_threat(req.ticket.support_ticket_desc):
            reasons.append("threat_requires_priority_review")
        ticket_text = req.ticket.support_ticket_desc
        if mentions_safety_risk(ticket_text) or mentions_injury(ticket_text):
            mention = safety_mention(text, _INJURY_MENTION_RE if mentions_injury(ticket_text) else _SAFETY_MENTION_RE)
            if mention == "none":
                reasons.append("summary_omits_safety_concern")
            elif mention == "negated":
                reasons.append("summary_negates_safety_concern")
        d = req.decision
        if d is not None and d.needs_clarification and not unknowns:
            reasons.append("decision_flags_missing_information_but_summary_lists_none")
        return reasons
