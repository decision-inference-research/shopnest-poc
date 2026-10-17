"""POST /v1/summaries: agent-facing summary as generation.v1 (kind=agent_summary)."""

from __future__ import annotations

from ..common.contracts import GenerationRequest
from ..common.grounding import mentions_threat, unsupported_order_ids, word_count
from ..generation.base import GenerationService, load_prompt

MAX_WORDS = 80  # prompt asks for <= 60; anything past 80 is flagged for review, not rejected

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
        if mentions_threat(req.ticket.support_ticket_desc):
            reasons.append("threat_requires_priority_review")
        d = req.decision
        if d is not None and d.needs_clarification and not unknowns:
            reasons.append("decision_flags_missing_information_but_summary_lists_none")
        return reasons
