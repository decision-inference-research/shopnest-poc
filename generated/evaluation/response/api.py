from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from .evaluator import ResponseEvaluator
from .models import HTTP_ERROR_STATUSES, ResponseEvaluationContract

router = APIRouter()

@router.post("/v1/evaluations/response")
async def post_evaluation_response(request: Request):
    """
    HQ08: Accepts request.v1 payload and returns result.v1 envelope.
    Uses app.state.llm_client if provided (set in your FastAPI app).
    """
    try:
        payload = await request.json()
    except Exception:
        result = ResponseEvaluator()._fail(
            "unknown-id",
            "Invalid JSON payload",
            code="INVALID_INPUT",
        )
        return JSONResponse(status_code=400, content=result)

    evaluator = ResponseEvaluator(getattr(request.app.state, "llm_client", None))
    result = evaluator.evaluate_response_api(payload)

    # Ensure contract envelope
    if not isinstance(result, dict) or result.get("schema_version") != "result.v1":
        request_id = payload.get("request_id") if isinstance(payload, dict) else None
        ticket = payload.get("ticket") if isinstance(payload, dict) else None
        support_ticket_id = ticket.get("support_ticket_id") if isinstance(ticket, dict) else None
        fallback = {
            "schema_version": "result.v1",
            "request_id": request_id if isinstance(request_id, str) and request_id.strip() else "unknown-id",
            "support_ticket_id": support_ticket_id if isinstance(support_ticket_id, str) and support_ticket_id.strip() else "UNKNOWN",
            "status": "failed",
            "data": None,
            "error": {"code": "INTERNAL_ERROR", "message": "Component could not complete this request.", "retryable": False},
            "review": {"required": True, "reasons": ["SYSTEM_ERROR"]}
        }
        ResponseEvaluationContract.validate_result(fallback)
        return JSONResponse(status_code=500, content=fallback)

    try:
        ResponseEvaluationContract.validate_result(result)
    except ValueError:
        fallback = ResponseEvaluator()._fail(
            result.get("request_id", "unknown-id"),
            "Evaluator produced invalid result",
            result.get("support_ticket_id"),
            code="INTERNAL_ERROR",
        )
        return JSONResponse(status_code=500, content=fallback)

    error = result.get("error")
    http_status = HTTP_ERROR_STATUSES.get(error.get("code"), 500) if isinstance(error, dict) else 200
    return JSONResponse(status_code=http_status, content=result)
