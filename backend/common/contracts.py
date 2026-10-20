"""WS1 pydantic models for the HQ27 canonical v1 contract families.

`contracts/v1/*.schema.json` (HQ27, owned by WS5) is the structural authority;
`backend.common.contract_v1.validate_result` checks every WS1 result against it.
These models mirror it so services build only conforming values: closed objects
(extra="forbid"), canonical label enums, canonical uppercase error codes, and the
16,384-character ticket limit. Do not add fields or labels here without an HQ27
contract change.

Covered families: ticket.v1, request.v1, decision.v1, generation.v1, result.v1.
evaluation.v1 belongs to WS3 (judges) and is not modelled here.
"""

from __future__ import annotations

from typing import Annotated, Literal, Optional, Union, get_args

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, StringConstraints, model_validator

MAX_TICKET_CHARACTERS = 16384  # contracts/v1/policy.json max_ticket_characters

# A string that must contain at least one non-whitespace character.
# StrictStr means numbers are rejected rather than silently converted.
NonBlank = Annotated[StrictStr, StringConstraints(min_length=1, pattern=r"\S")]
TicketText = Annotated[StrictStr, StringConstraints(min_length=1, max_length=MAX_TICKET_CHARACTERS, pattern=r"\S")]


class _Closed(BaseModel):
    """Every contract object is closed, inbound and outbound (HQ27 additionalProperties: false)."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Canonical label sets (decision.v1, HQ27). Changing these is a contract change.
# ---------------------------------------------------------------------------

IssueType = Literal["delivery_issue", "damaged_item", "billing_issue", "return_request", "other", "unknown"]
CustomerIntent = Literal["status_update", "refund_request", "replacement_request", "other", "unknown"]
NextAction = Literal["request_clarification", "check_order_status", "review_refund_request", "route_to_agent"]

ISSUE_TYPES: tuple[str, ...] = get_args(IssueType)
CUSTOMER_INTENTS: tuple[str, ...] = get_args(CustomerIntent)
NEXT_ACTIONS: tuple[str, ...] = get_args(NextAction)

Status = Literal["completed", "needs_review", "failed", "refused"]

# Canonical error codes (HQ27 error.code). HTTP status per contracts/v1/policy.json.
ErrorCode = Literal[
    "INVALID_INPUT",
    "UNSUPPORTED_VERSION",
    "PROVIDER_TIMEOUT",
    "PROVIDER_UNAVAILABLE",
    "INVALID_PROVIDER_OUTPUT",
    "PROVIDER_REFUSED",
    "INTERNAL_ERROR",
]
ERROR_CODES: tuple[str, ...] = get_args(ErrorCode)


# ---------------------------------------------------------------------------
# ticket.v1 / request.v1
# ---------------------------------------------------------------------------


class Ticket(_Closed):
    schema_version: Literal["ticket.v1"]
    support_ticket_id: NonBlank
    support_ticket_desc: TicketText


class ProviderInfo(_Closed):
    id: NonBlank
    version: NonBlank


class Decision(_Closed):
    schema_version: Literal["decision.v1"] = "decision.v1"
    provider: ProviderInfo
    issue_type: IssueType
    customer_intent: CustomerIntent
    next_action: NextAction
    needs_clarification: StrictBool
    missing_information: list[NonBlank]
    uncertainty_reasons: list[NonBlank]


class OperationRequest(_Closed):
    """request.v1 as used by POST /v1/decisions."""

    schema_version: Literal["request.v1"]
    request_id: NonBlank
    ticket: Ticket


class GenerationRequest(OperationRequest):
    """request.v1 plus the required decision, for summaries and customer responses (HQ27)."""

    decision: Decision


# ---------------------------------------------------------------------------
# generation.v1
# ---------------------------------------------------------------------------

GenerationKind = Literal["agent_summary", "customer_response"]


class Generation(_Closed):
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


class ErrorInfo(_Closed):
    code: ErrorCode
    message: NonBlank
    retryable: StrictBool


class Review(_Closed):
    required: StrictBool
    reasons: list[NonBlank]


ResultData = Annotated[Union[Decision, Generation], Field(discriminator="schema_version")]


class Result(_Closed):
    schema_version: Literal["result.v1"] = "result.v1"
    request_id: Optional[NonBlank]
    support_ticket_id: Optional[NonBlank]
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
            if (self.status == "refused") != (self.error.code == "PROVIDER_REFUSED"):
                raise ValueError("refused results, and only they, carry PROVIDER_REFUSED")
        else:
            if self.data is None:
                raise ValueError(f"{self.status} results must carry data")
            if self.error is not None:
                raise ValueError(f"{self.status} results must not carry an error")
        if self.review.required != bool(self.review.reasons):
            raise ValueError("review.required must be true exactly when reasons are given")
        if self.status == "needs_review" and not self.review.required:
            raise ValueError("needs_review results must require review")
        if self.status == "completed" and self.review.required:
            raise ValueError("completed results must not require review")
        return self
