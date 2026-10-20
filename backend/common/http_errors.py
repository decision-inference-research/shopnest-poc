"""Map transport and HTTP failures from any provider to typed ProviderErrors with canonical codes.

Public results only ever carry the canonical code and its fixed message. The
private detail names the provider and status but never includes the upstream body,
which can echo request content or credentials.
"""

from __future__ import annotations

import httpx

from .envelope import ProviderError


def post_json(client: httpx.Client, url: str, *, headers: dict, payload: dict, provider: str) -> dict:
    """POST JSON and return the decoded object, or raise a typed ProviderError."""
    try:
        resp = client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise ProviderError("PROVIDER_TIMEOUT", f"{provider} request timed out") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("PROVIDER_UNAVAILABLE", f"{provider} could not be reached ({type(exc).__name__})") from exc

    status = resp.status_code
    if status in (401, 403):
        # Our credential is wrong or missing: the component cannot complete, retrying will not help.
        raise ProviderError("INTERNAL_ERROR", f"{provider} rejected the credentials (HTTP {status})")
    if status == 429 or status >= 500:
        raise ProviderError("PROVIDER_UNAVAILABLE", f"{provider} unavailable (HTTP {status})")
    if status >= 400:
        raise ProviderError("INTERNAL_ERROR", f"{provider} rejected the request (HTTP {status})")

    try:
        body = resp.json()
    except ValueError as exc:
        raise ProviderError("INVALID_PROVIDER_OUTPUT", f"{provider} returned a non-JSON body") from exc
    if not isinstance(body, dict):
        raise ProviderError("INVALID_PROVIDER_OUTPUT", f"{provider} returned JSON that is not an object")
    return body
