"""Helpers that build canonical result.v1 envelopes so every WS1 operation reports outcomes the same way.

Failures use HQ27's canonical error codes and the shared fixed public messages from
`backend.common.contract_v1.failure`. Provider detail (upstream bodies, exception
text) stays on ProviderError.detail for local debugging and never reaches a result.
"""

from __future__ import annotations

from typing import Iterable, Optional, Union

from . import contract_v1
from .contracts import ERROR_CODES, Decision, Generation, Result, Review


class ProviderError(Exception):
    """A typed provider failure with a canonical public code and a private detail."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code  # canonical HQ27 error code
        self.detail = detail  # internal only; never copied into a result


def success(
    request_id: str,
    ticket_id: str,
    data: Union[Decision, Generation],
    review_reasons: Iterable[str] = (),
) -> Result:
    """completed when there is nothing to review, otherwise needs_review with the data kept."""
    reasons = list(dict.fromkeys(r for r in review_reasons if r))  # de-duplicate, keep order
    return Result(
        request_id=request_id,
        support_ticket_id=ticket_id,
        status="needs_review" if reasons else "completed",
        data=data,
        error=None,
        review=Review(required=bool(reasons), reasons=reasons),
    )


def failure(request_id: Optional[str], ticket_id: Optional[str], code: str) -> Result:
    """failed (or refused, for PROVIDER_REFUSED) result: null data, canonical error, fixed message, review required."""
    if code not in ERROR_CODES:
        raise ValueError(f"not a canonical HQ27 error code: {code!r}")
    stub = {"request_id": request_id, "ticket": {"support_ticket_id": ticket_id}}
    return Result.model_validate(contract_v1.failure(stub, code))


def from_provider_error(request_id: str, ticket_id: str, err: ProviderError) -> Result:
    return failure(request_id, ticket_id, err.code)
