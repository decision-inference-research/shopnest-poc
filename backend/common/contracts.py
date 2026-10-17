"""Provisional WS1 copy of the section 4 contract families (v1).

HQ01 (#27) owns the canonical schemas. Until it publishes them, WS1 builds
against this copy, which uses the field names from the HQ issue text exactly
so the swap to the canonical package is mechanical. Do not add fields here
without coordinating with HQ01.

Covered families: ticket.v1, request.v1, decision.v1, generation.v1, result.v1.
evaluation.v1 belongs to WS3 (judges) and is not modelled here.
"""

from __future__ import annotations

from typing import Annotated, Literal, Optional, Union, get_args

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, StringConstraints, model_validator

# A string that must contain at least one non-whitespace character.
# StrictStr means numbers are rejected rather than silently converted.
NonBlank = Annotated[StrictStr, StringConstraints(min_length=1, pattern=r"\S")]


class _In(BaseModel):
    """Inbound models: ignore unknown keys, reject missing/blank/wrong-type fields."""

    model_config = ConfigDict(extra="ignore")


class _Out(BaseModel):
    """Outbound models: the shape we emit is exact."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Bounded label sets (decision.v1). Changing these is a contract change.
# ---------------------------------------------------------------------------

IssueType = Literal[
    "delivery_delay",
    "not_received_marked_delivered",
    "wrong_item",
    "damaged_or_defective",
    "missing_part",
    "payment_failure",
    "duplicate_charge",
    "refund_status",
    "return_or_exchange",
    "order_change",
    "pricing_discrepancy",
    "general_inquiry",
    "out_of_scope",
    "unclear",
]

CustomerIntent = Literal[
    "refund",
    "replacement",
    "refund_or_replacement",
    "delivery_or_status_update",
    "cancel_order",
    "payment_resolution",
    "charge_reversal",
    "policy_information",
    "order_update",
    "escalation",
    "unclear",
]

NextAction = Literal[
    "provide_status_update",
    "investigate_shipment",
    "initiate_return_or_replacement",
    "investigate_payment",
    "review_refund_eligibility",
    "answer_policy_question",
    "update_order_details",
    "escalate_to_specialist",
    "request_clarification",
    "redirect_out_of_scope",
]

ISSUE_TYPES: tuple[str, ...] = get_args(IssueType)
CUSTOMER_INTENTS: tuple[str, ...] = get_args(CustomerIntent)
NEXT_ACTIONS: tuple[str, ...] = get_args(NextAction)

Status = Literal["completed", "needs_review", "failed", "refused"]


# ---------------------------------------------------------------------------
# ticket.v1 / request.v1
# ---------------------------------------------------------------------------


class Ticket(_In):
    schema_version: Literal["ticket.v1"]
    support_ticket_id: NonBlank
    support_ticket_desc: NonBlank


class ProviderInfo(_Out):
    id: NonBlank
    version: NonBlank


class Decision(_Out):
    schema_version: Literal["decision.v1"] = "decision.v1"
    provider: ProviderInfo
    issue_type: IssueType
    customer_intent: CustomerIntent
    next_action: NextAction
    needs_clarification: StrictBool
    missing_information: list[NonBlank]
    uncertainty_reasons: list[NonBlank]


class OperationRequest(_In):
    """request.v1 as used by POST /v1/decisions."""

    schema_version: Literal["request.v1"]
    request_id: NonBlank
    ticket: Ticket


class GenerationRequest(OperationRequest):
    """request.v1 plus an optional usable decision, for summaries and responses.

    The decision is optional so the raw-ticket baseline works without a live
    decision provider (HQ03/HQ04 acceptance).
    """

    decision: Optional[Decision] = None


# ---------------------------------------------------------------------------
# generation.v1
# ---------------------------------------------------------------------------

GenerationKind = Literal["agent_summary", "customer_response"]


class Generation(_Out):
    schema_version: Literal["generation.v1"] = "generation.v1"
    artifact_id: NonBlank
    kind: GenerationKind
    text: NonBlank
    generator: ProviderInfo
    prompt_version: NonBlank
    source_ticket_id: NonBlank
    unknowns: list[NonBlank]


# ---------------------------------------------------------------------------
# result.v1
# ---------------------------------------------------------------------------


class ErrorInfo(_Out):
    code: NonBlank
    message: StrictStr
    retryable: StrictBool


class Review(_Out):
    required: StrictBool
    reasons: list[NonBlank]


ResultData = Annotated[Union[Decision, Generation], Field(discriminator="schema_version")]


class Result(_Out):
    schema_version: Literal["result.v1"] = "result.v1"
    request_id: Optional[StrictStr]
    support_ticket_id: Optional[StrictStr]
    status: Status
    data: Optional[ResultData]
    error: Optional[ErrorInfo]
    review: Review

    @model_validator(mode="after")
    def _envelope_rules(self) -> "Result":
        if self.status in ("failed", "refused"):
            if self.data is not None:
                raise ValueError(f"{self.status} results must have null data")
            if self.error is None:
                raise ValueError(f"{self.status} results must carry an error")
            if not self.review.required:
                raise ValueError(f"{self.status} results must require review")
        else:
            if self.data is None:
                raise ValueError(f"{self.status} results must carry data")
            if self.error is not None:
                raise ValueError(f"{self.status} results must not carry an error")
        if self.status == "needs_review" and not (self.review.required and self.review.reasons):
            raise ValueError("needs_review results must require review and give reasons")
        if self.status == "completed" and self.review.required:
            raise ValueError("completed results must not require review")
        return self
