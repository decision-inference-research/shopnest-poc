"""Five canonical routes registered in the existing FastAPI host.

Components are injected async callables (operation, request) -> result.v1.
Only an explicit contract-mode factory selects fixtures; no real judge or
provider is inferred from a missing client. Fault selection is mock-only.
"""
import asyncio
from copy import deepcopy
import json
import math

import httpx

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from .contract_v1 import (ContractViolation, OPERATIONS, POLICY, failure, http_status,
                          unsupported_version, validate_request, validate_result)


class ProviderRefused(Exception):
    pass


def parse_json_bytes(raw):
    def invalid_constant(_):
        raise ValueError("Non-JSON number")
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=invalid_constant)
    except RecursionError:
        raise ValueError("JSON nesting exceeds the decoding boundary.") from None


def register_contract_routes(app, component, *, timeouts=None):
    app.state.contract_component = component
    deadlines = POLICY["operation_deadline_seconds"] if timeouts is None else timeouts
    if set(deadlines) != set(OPERATIONS) or any(type(n) not in (int, float) or not math.isfinite(n) or n <= 0 for n in deadlines.values()):
        raise ValueError("A finite positive deadline is required for each operation.")

    @app.get("/healthz")
    def healthz():
        return {"status": "ok", "contract": "v1", "mode": "mock" if getattr(component, "is_mock", False) else "injected"}

    def endpoint(operation):
        async def invoke(request: Request):
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > POLICY["max_request_bytes"]:
                    return JSONResponse(status_code=413, content=failure(None, "INVALID_INPUT", "Request body exceeds the documented byte limit."))
                chunks.append(chunk)
            try:
                payload = parse_json_bytes(b"".join(chunks))
            except (UnicodeDecodeError, ValueError):
                result = failure(None, "INVALID_INPUT")
                return JSONResponse(status_code=400, content=result)
            try:
                validate_request(operation, payload)
            except ContractViolation:
                code = "UNSUPPORTED_VERSION" if unsupported_version(payload) else "INVALID_INPUT"
                result = failure(payload, code)
                return JSONResponse(status_code=400, content=result)
            # Injected adapters receive their own copy and cannot redefine the
            # validated correlation baseline by mutating their input.
            baseline = deepcopy(payload)
            component_request = deepcopy(baseline)
            try:
                # Fault headers never reach an injected production component.
                if getattr(component, "is_mock", False):
                    call = component(operation, component_request, request.headers.get("x-mock-scenario", "success"))
                else:
                    call = component(operation, component_request)
                result = await asyncio.wait_for(call, timeout=deadlines[operation])
                if isinstance(result, Response):
                    # Only the marked mock can inject no-body/malformed transport responses.
                    if getattr(component, "is_mock", False):
                        return result
                    raise ContractViolation("Component returned transport instead of result.")
                validate_result(operation, baseline, result)
            except (TimeoutError, httpx.TimeoutException):
                result = failure(baseline, "PROVIDER_TIMEOUT")
            except (ConnectionError, httpx.TransportError):
                result = failure(baseline, "PROVIDER_UNAVAILABLE")
            except ProviderRefused:
                result = failure(baseline, "PROVIDER_REFUSED")
            except ContractViolation:
                result = failure(baseline, "INVALID_PROVIDER_OUTPUT")
            except Exception:
                result = failure(baseline, "INTERNAL_ERROR")
            return JSONResponse(status_code=http_status(result), content=result)
        return invoke

    for operation, spec in OPERATIONS.items():
        app.add_api_route(spec["path"], endpoint(operation), methods=["POST"], name=f"contract-{operation}")
