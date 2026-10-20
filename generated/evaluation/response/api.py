import asyncio
import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from .evaluator import ResponseEvaluator
from .models import (
    HTTP_ERROR_STATUSES,
    MAX_REQUEST_BYTES,
    OPERATION_DEADLINE_SECONDS,
    OVERSIZED_BODY_HTTP_STATUS,
    ResponseEvaluationContract,
)

router = APIRouter()

@router.post("/v1/evaluations/response")
async def post_evaluation_response(request: Request):
    """
    HQ08: Accepts request.v1 payload and returns result.v1 envelope.
    Uses app.state.llm_client if provided (set in your FastAPI app).
    """
    body_chunks = []
    body_size = 0
    try:
        async for chunk in request.stream():
            body_size += len(chunk)
            if body_size > MAX_REQUEST_BYTES:
                result = ResponseEvaluator()._fail(
                    "unknown-id",
                    "Request body exceeds the documented byte limit",
                    code="INVALID_INPUT",
                )
                return JSONResponse(status_code=OVERSIZED_BODY_HTTP_STATUS, content=result)
            body_chunks.append(chunk)
        payload = json.loads(b"".join(body_chunks))
    except Exception:
        result = ResponseEvaluator()._fail(
            "unknown-id",
            "Invalid JSON payload",
            code="INVALID_INPUT",
        )
        return JSONResponse(status_code=400, content=result)

    evaluator = ResponseEvaluator(getattr(request.app.state, "llm_client", None))
    request_id = evaluator._request_id(payload)
    ticket = payload.get("ticket") if isinstance(payload, dict) else None
    ticket_id = ticket.get("support_ticket_id") if isinstance(ticket, dict) else None
    try:
        ResponseEvaluationContract.validate_request(payload)
    except ValueError:
        version = payload.get("schema_version") if isinstance(payload, dict) else None
        code = "UNSUPPORTED_VERSION" if version is not None and version != "request.v1" else "INVALID_INPUT"
        result = evaluator._fail(request_id, "Request validation failed", ticket_id, code=code)
        return JSONResponse(status_code=HTTP_ERROR_STATUSES[code], content=result)

    capacity = request.app.state.provider_capacity
    if not capacity.acquire(blocking=False):
        result = evaluator._fail(
            request_id,
            "Judge provider capacity is exhausted",
            ticket_id,
            reasons=["PROVIDER_UNAVAILABLE"],
            code="PROVIDER_UNAVAILABLE",
        )
        return JSONResponse(status_code=HTTP_ERROR_STATUSES["PROVIDER_UNAVAILABLE"], content=result)

    executor = request.app.state.provider_executor
    try:
        worker = executor.submit(evaluator.evaluate_response_api, payload)
    except RuntimeError:
        capacity.release()
        result = evaluator._fail(
            request_id,
            "Judge provider is unavailable",
            ticket_id,
            reasons=["PROVIDER_UNAVAILABLE"],
            code="PROVIDER_UNAVAILABLE",
        )
        return JSONResponse(status_code=HTTP_ERROR_STATUSES["PROVIDER_UNAVAILABLE"], content=result)

    # wait_for cancels only the asyncio wrapper when the deadline expires.
    # Tie capacity release to the concurrent worker's actual completion so
    # timed-out threads cannot cause unbounded submissions or queue growth.
    worker.add_done_callback(lambda _completed: capacity.release())
    try:
        result = await asyncio.wait_for(
            asyncio.wrap_future(worker),
            timeout=OPERATION_DEADLINE_SECONDS["response-evaluation"],
        )
    except asyncio.TimeoutError:
        ticket = payload.get("ticket") if isinstance(payload, dict) else None
        ticket_id = ticket.get("support_ticket_id") if isinstance(ticket, dict) else None
        result = evaluator._fail(
            evaluator._request_id(payload),
            "Judge provider timed out",
            ticket_id,
            reasons=["PROVIDER_TIMEOUT"],
            code="PROVIDER_TIMEOUT",
        )

    # Ensure contract envelope
    if not isinstance(result, dict) or result.get("schema_version") != "result.v1":
        request_id = payload.get("request_id") if isinstance(payload, dict) else None
        ticket = payload.get("ticket") if isinstance(payload, dict) else None
        support_ticket_id = ticket.get("support_ticket_id") if isinstance(ticket, dict) else None
        has_ticket_id = isinstance(support_ticket_id, str) and bool(support_ticket_id.strip())
        fallback_code = "INTERNAL_ERROR" if has_ticket_id else "INVALID_INPUT"
        fallback = ResponseEvaluator()._fail(
            request_id if isinstance(request_id, str) and request_id.strip() else "unknown-id",
            "Evaluator did not return a valid result",
            support_ticket_id,
            reasons=[fallback_code],
            code=fallback_code,
        )
        return JSONResponse(status_code=HTTP_ERROR_STATUSES[fallback_code], content=fallback)

    try:
        ResponseEvaluationContract.validate_result(result)
    except ValueError:
        fallback = ResponseEvaluator()._fail(
            result.get("request_id", "unknown-id"),
            "Evaluator produced invalid result",
            result.get("support_ticket_id"),
            code="INTERNAL_ERROR",
        )
        error = fallback.get("error")
        http_status = HTTP_ERROR_STATUSES.get(error.get("code"), 500) if isinstance(error, dict) else 500
        return JSONResponse(status_code=http_status, content=fallback)

    error = result.get("error")
    http_status = HTTP_ERROR_STATUSES.get(error.get("code"), 500) if isinstance(error, dict) else 200
    return JSONResponse(status_code=http_status, content=result)
