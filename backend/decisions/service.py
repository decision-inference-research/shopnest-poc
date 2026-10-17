"""POST /v1/decisions business logic: call the configured provider, return result.v1."""

from __future__ import annotations

from typing import Optional, Protocol

from ..common.contracts import Decision, OperationRequest, Result, Ticket
from ..common.envelope import ProviderError, failure, from_provider_error, success


class DecisionProvider(Protocol):
    provider_id: str

    def decide(self, ticket: Ticket) -> Decision: ...


def review_reasons(decision: Decision) -> list[str]:
    """Why a human should look before acting. Data is kept either way."""
    reasons: list[str] = []
    if decision.uncertainty_reasons:
        reasons.append("decision_uncertain")
    if decision.issue_type in ("out_of_scope", "unclear"):
        reasons.append(f"issue_type_{decision.issue_type}")
    if decision.next_action == "escalate_to_specialist":
        reasons.append("escalation_recommended")
    return reasons


class DecisionService:
    def __init__(self, provider: Optional[DecisionProvider], *, not_configured_reason: str = ""):
        self.provider = provider
        self._not_configured_reason = not_configured_reason

    @property
    def provider_id(self) -> Optional[str]:
        return self.provider.provider_id if self.provider else None

    def decide(self, req: OperationRequest) -> Result:
        rid, tid = req.request_id, req.ticket.support_ticket_id
        if self.provider is None:
            return failure(rid, tid, "provider_not_configured", self._not_configured_reason or "no decision provider configured")
        try:
            decision = self.provider.decide(req.ticket)
        except ProviderError as err:
            return from_provider_error(rid, tid, err)
        return success(rid, tid, decision, review_reasons(decision))
