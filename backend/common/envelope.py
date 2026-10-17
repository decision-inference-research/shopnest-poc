"""Helpers that build result.v1 envelopes so every operation reports outcomes the same way."""

from __future__ import annotations

from typing import Iterable, Optional, Union

from .contracts import Decision, ErrorInfo, Generation, Result, Review


class ProviderError(Exception):
    """A typed failure from a model provider (timeout, auth, malformed output, refusal...)."""

    def __init__(self, code: str, message: str, *, retryable: bool = False, refused: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.refused = refused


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


def failure(
    request_id: Optional[str],
    ticket_id: Optional[str],
    code: str,
    message: str,
    *,
    retryable: bool = False,
    refused: bool = False,
) -> Result:
    """failed (or refused) result: null data, typed error, review required."""
    return Result(
        request_id=request_id,
        support_ticket_id=ticket_id,
        status="refused" if refused else "failed",
        data=None,
        error=ErrorInfo(code=code, message=message, retryable=retryable),
        review=Review(required=True, reasons=[code]),
    )


def from_provider_error(request_id: str, ticket_id: str, err: ProviderError) -> Result:
    return failure(request_id, ticket_id, err.code, err.message, retryable=err.retryable, refused=err.refused)
