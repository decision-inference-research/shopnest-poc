"""Common generation flow: build prompt -> call model -> validate -> generation.v1 in result.v1.

HQ27: the request always carries the decision; any review signal on that decision
(HQ27 decision_reasons) is propagated as `decision_requires_review`, so a usable but
uncertain decision never yields a `completed` generation. Failures use canonical
codes and fixed messages.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from pydantic import ValidationError

from ..common import contract_v1
from ..common.contracts import Decision, Generation, GenerationKind, GenerationRequest, ProviderInfo, Result
from ..common.envelope import ProviderError, failure, from_provider_error, success
from ..common.openai_chat import JsonChatModel, ModelReply


def load_prompt(package_file: str, name: str) -> str:
    return (Path(package_file).parent / name).read_text(encoding="utf-8").strip()


# Models sometimes write a placeholder instead of an empty list (live: unknowns=['none'] on ticket 4).
PLACEHOLDER_UNKNOWNS = {"none", "n/a", "na", "null", "nothing", "-"}


def clean_unknowns(raw: list[str]) -> list[str]:
    """Strip whitespace and drop empty or placeholder entries (case-insensitive, trailing '.' ignored)."""
    cleaned = (u.strip() for u in raw)
    return [u for u in cleaned if u and u.lower().rstrip(".") not in PLACEHOLDER_UNKNOWNS]


def artifact_id(kind: str, support_ticket_id: str, request_id: str) -> str:
    """generation.v1 artifact_id: '<kind>:<ticket id>:<request id>', each caller ID percent-encoded.

    HQ27 allows ':' in both IDs, so a plain join is ambiguous: ('T:a', 'b') and ('T', 'a:b') would both give
    'agent_summary:T:a:b', and evaluations correlate by artifact_id (PR #4 round 7). quote(safe='') always
    encodes ':' and '%', so the mapping is injective; plain IDs (letters, digits, '-', '_', '.', '~') come out
    byte-for-byte unchanged.
    """
    return f"{kind}:{quote(support_ticket_id, safe='')}:{quote(request_id, safe='')}"


@dataclass(frozen=True)
class GenerationSettings:
    temperature: float
    max_tokens: int


def describe_decision(decision: Decision) -> str:
    lines = [
        "Classifier decision (a hint that may be wrong; the ticket text always wins):",
        f"- issue_type: {decision.issue_type}",
        f"- customer_intent: {decision.customer_intent}",
        f"- recommended next_action: {decision.next_action}",
        f"- needs_clarification: {str(decision.needs_clarification).lower()}",
        f"- missing_information: {', '.join(decision.missing_information) or 'none'}",
    ]
    if decision.uncertainty_reasons:
        lines.append(f"- uncertainty: {'; '.join(decision.uncertainty_reasons)}")
    return "\n".join(lines)


def build_user_message(req: GenerationRequest) -> str:
    return (
        f"Ticket ID: {req.ticket.support_ticket_id}\n\n"
        f"Ticket text (customer's own words, unverified):\n<<<\n{req.ticket.support_ticket_desc}\n>>>\n\n"
        f"{describe_decision(req.decision)}"
    )


class GenerationService:
    """Subclasses set kind/prompt/schema and implement parse() and checks()."""

    kind: GenerationKind
    prompt_version: str
    system_prompt: str
    schema_name: str
    schema: dict
    text_field: str

    def __init__(self, model: Optional[JsonChatModel], settings: GenerationSettings, *, not_configured_reason: str = ""):
        self.model = model
        self.settings = settings
        self._not_configured_reason = not_configured_reason

    @property
    def model_name(self) -> Optional[str]:
        return getattr(self.model, "model", None) if self.model else None

    def artifact_id(self, req: GenerationRequest) -> str:
        return artifact_id(self.kind, req.ticket.support_ticket_id, req.request_id)

    def checks(self, req: GenerationRequest, text: str, unknowns: list[str]) -> list[str]:
        return []

    @staticmethod
    def decision_review(req: GenerationRequest) -> list[str]:
        """HQ27: a decision that needs review keeps that signal downstream."""
        return ["decision_requires_review"] if contract_v1.decision_reasons(req.decision.model_dump(mode="json")) else []

    def generate(self, req: GenerationRequest) -> Result:
        rid, tid = req.request_id, req.ticket.support_ticket_id
        if self.model is None:
            return failure(rid, tid, "PROVIDER_UNAVAILABLE")
        try:
            reply: ModelReply = self.model.complete_json(
                system=self.system_prompt,
                user=build_user_message(req),
                schema_name=self.schema_name,
                schema=self.schema,
                temperature=self.settings.temperature,
                max_tokens=self.settings.max_tokens,
            )
        except ProviderError as err:
            return from_provider_error(rid, tid, err)

        text = reply.content.get(self.text_field)
        if "unknowns" not in reply.content:  # required by the schema; omission is not "no unknowns" (PR #4 round 3)
            return failure(rid, tid, "INVALID_PROVIDER_OUTPUT")
        raw_unknowns = reply.content["unknowns"]
        if not isinstance(text, str) or not text.strip():
            return failure(rid, tid, "INVALID_PROVIDER_OUTPUT")
        if not isinstance(raw_unknowns, list) or not all(isinstance(u, str) for u in raw_unknowns):
            return failure(rid, tid, "INVALID_PROVIDER_OUTPUT")
        text = text.strip()
        unknowns = clean_unknowns(raw_unknowns)

        try:
            generation = Generation(
                artifact_id=self.artifact_id(req),
                kind=self.kind,
                text=text,
                generator=ProviderInfo(id=self.model.provider_id, version=reply.model),
                prompt_version=self.prompt_version,
                source_ticket_id=tid,
                unknowns=unknowns,
            )
        except ValidationError:
            return failure(rid, tid, "INVALID_PROVIDER_OUTPUT")
        return success(rid, tid, generation, self.checks(req, text, unknowns) + self.decision_review(req))
