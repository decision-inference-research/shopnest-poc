"""POST /v1/decisions business logic: call the configured provider, return canonical result.v1."""

from __future__ import annotations

from typing import Optional, Protocol

from pydantic import ValidationError

from ..common.contracts import Decision, OperationRequest, Result, Ticket
from ..common.envelope import ProviderError, failure, from_provider_error, success
from ..common.grounding import ESCALATION_REASON, OUT_OF_SCOPE_REASON


class DecisionProvider(Protocol):
    provider_id: str

    def decide(self, ticket: Ticket) -> Decision: ...


def review_reasons(decision: Decision) -> list[str]:
    """Why a human should look before acting. Data is kept either way.

    Covers every signal HQ27's decision_reasons() requires to route to review, for
    any provider: uncertainty, clarification (needs_clarification, missing
    information, or a request_clarification action) and unknown labels.
    """
    reasons: list[str] = []
    signals = {ESCALATION_REASON, OUT_OF_SCOPE_REASON}
    if any(r not in signals for r in decision.uncertainty_reasons):
        reasons.append("decision_uncertain")
    if ESCALATION_REASON in decision.uncertainty_reasons:
        reasons.append("escalation_recommended")
    if OUT_OF_SCOPE_REASON in decision.uncertainty_reasons:
        reasons.append("out_of_scope")
    if decision.needs_clarification or decision.missing_information or decision.next_action == "request_clarification":
        reasons.append("clarification_required")
    if "unknown" in (decision.issue_type, decision.customer_intent):
        reasons.append("unknown_label")
    return reasons


class DecisionService:
    def __init__(self, provider: Optional[DecisionProvider], *, not_configured_reason: str = ""):
        self.provider = provider
        self.not_configured_reason = not_configured_reason  # internal note for logs/healthz, never in results

    @property
    def provider_id(self) -> Optional[str]:
        return self.provider.provider_id if self.provider else None

    def decide(self, req: OperationRequest) -> Result:
        rid, tid = req.request_id, req.ticket.support_ticket_id
        if self.provider is None:
            return failure(rid, tid, "PROVIDER_UNAVAILABLE")
        try:
            decision = self.provider.decide(req.ticket)
        except ProviderError as err:
            return from_provider_error(rid, tid, err)
        except (ValidationError, KeyError, IndexError, TypeError, AttributeError, ValueError):
            # A provider payload that slipped past the explicit shape checks is still a typed failure.
            return failure(rid, tid, "INVALID_PROVIDER_OUTPUT")
        return success(rid, tid, decision, review_reasons(decision))
