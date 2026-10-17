"""Map transport and HTTP failures from any provider to typed ProviderErrors."""

from __future__ import annotations

import httpx

from .envelope import ProviderError


def post_json(client: httpx.Client, url: str, *, headers: dict, payload: dict, provider: str) -> dict:
    """POST JSON and return the decoded body, or raise a typed ProviderError."""
    try:
        resp = client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise ProviderError("provider_timeout", f"{provider} request timed out: {exc}", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise ProviderError("provider_unreachable", f"{provider} could not be reached: {exc}", retryable=True) from exc

    status = resp.status_code
    if status in (401, 403):
        raise ProviderError("provider_auth", f"{provider} rejected the credentials (HTTP {status})")
    if status == 429:
        raise ProviderError("provider_rate_limited", f"{provider} rate limit exceeded (HTTP 429)", retryable=True)
    if status >= 500:
        raise ProviderError("provider_unavailable", f"{provider} unavailable (HTTP {status})", retryable=True)
    if status >= 400:
        detail = resp.text[:300]
        raise ProviderError("provider_bad_request", f"{provider} rejected the request (HTTP {status}): {detail}")

    try:
        body = resp.json()
    except ValueError as exc:
        raise ProviderError("provider_malformed_output", f"{provider} returned a non-JSON body") from exc
    if not isinstance(body, dict):
        raise ProviderError("provider_malformed_output", f"{provider} returned JSON that is not an object")
    return body
