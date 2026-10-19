from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from .evaluator import ResponseEvaluator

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
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    evaluator = ResponseEvaluator(getattr(request.app.state, "llm_client", None))
    result = evaluator.evaluate_response_api(payload)

    # Ensure contract envelope
    if not isinstance(result, dict) or result.get("schema_version") != "result.v1":
        fallback = {
            "schema_version": "result.v1",
            "request_id": payload.get("request_id", "unknown-id"),
            "support_ticket_id": payload.get("ticket", {}).get("support_ticket_id", "UNKNOWN"),
            "status": "failed",
            "data": None,
            "error": {"code": "invalid_result", "message": "Evaluator produced invalid envelope", "retryable": False},
            "review": {"required": True, "reasons": ["SYSTEM_ERROR"]}
        }
        return JSONResponse(status_code=500, content=fallback)

    # Map refused -> 403, otherwise return 200 (body contains result.v1 fields like status/verdict)
    http_status = 403 if result.get("status") == "refused" else 200
    return JSONResponse(status_code=http_status, content=result)