"""POST /v1/summaries: agent-facing summary as generation.v1 (kind=agent_summary)."""

from __future__ import annotations

import re

from ..common.contracts import GenerationRequest
from ..common.grounding import mentions_safety_risk, mentions_threat, unsupported_order_ids, word_count
from ..generation.base import GenerationService, load_prompt

MAX_WORDS = 60  # same limit the prompt states; anything longer is flagged for review, not rejected

# A safety ticket's summary must surface the concern (prompt rule 3), not just the product fault.
_SAFETY_MENTION_RE = re.compile(r"\b(?:safe(?:ty|ly)?|unsafe|injur\w*|risk\w*|hazard\w*|danger\w*)\b", re.IGNORECASE)

# The summary must report policy claims as claims, never as a ShopNest breach (live: ticket 21
# "exceeding the stated policy"). Breach wording within a few words of "policy" or "SLA", either order.
_BREACH = r"(?:exceed\w*|past\s+(?:the|that)\s+window|violat\w*|breach\w*)"
_POLICY = r"(?:polic(?:y|ies)|SLAs?)"
_NEAR = r"(?:[^\w.;!?]+\w+){0,5}?[^\w.;!?]+"  # up to 5 words, never across a sentence or clause break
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
        if mentions_safety_risk(req.ticket.support_ticket_desc) and not _SAFETY_MENTION_RE.search(text):
            reasons.append("summary_omits_safety_concern")
        d = req.decision
        if d is not None and d.needs_clarification and not unknowns:
            reasons.append("decision_flags_missing_information_but_summary_lists_none")
        return reasons
