"""Common generation flow: build prompt -> call model -> validate -> generation.v1 in result.v1."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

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


@dataclass(frozen=True)
class GenerationSettings:
    temperature: float
    max_tokens: int


def describe_decision(decision: Optional[Decision]) -> str:
    if decision is None:
        return "No classifier decision was supplied. Work from the ticket text alone."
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
        return f"{self.kind}:{req.ticket.support_ticket_id}:{req.request_id}"

    def checks(self, req: GenerationRequest, text: str, unknowns: list[str]) -> list[str]:
        return []

    def generate(self, req: GenerationRequest) -> Result:
        rid, tid = req.request_id, req.ticket.support_ticket_id
        if self.model is None:
            return failure(rid, tid, "provider_not_configured", self._not_configured_reason or "no generation model configured")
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
        raw_unknowns = reply.content.get("unknowns", [])
        if not isinstance(text, str) or not text.strip():
            return failure(rid, tid, "provider_malformed_output", f"model returned no usable '{self.text_field}' text")
        if not isinstance(raw_unknowns, list) or not all(isinstance(u, str) for u in raw_unknowns):
            return failure(rid, tid, "provider_malformed_output", "model 'unknowns' is not a list of strings")
        text = text.strip()
        unknowns = clean_unknowns(raw_unknowns)

        generation = Generation(
            artifact_id=self.artifact_id(req),
            kind=self.kind,
            text=text,
            generator=ProviderInfo(id=self.model.provider_id, version=reply.model),
            prompt_version=self.prompt_version,
            source_ticket_id=tid,
            unknowns=unknowns,
        )
        return success(rid, tid, generation, self.checks(req, text, unknowns))
