"""Thin HTTP host for the WS1 operations.

Run:  uvicorn backend.app:app --reload --port 8000

HTTP mapping (provisional until HQ01 approves the canonical one):
- 200: the operation ran; read result.status (completed | needs_review | failed | refused).
  Provider failures are still 200 so n8n can route on status without error branches.
- 400: body is not valid JSON (error.code = malformed_json).
- 422: valid JSON that breaks the request.v1 contract (error.code = invalid_request).
Every response body is a result.v1 envelope.
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .common.contracts import GenerationRequest, OperationRequest, Result
from .common.envelope import failure
from .config import Services


def _ids_from_body(body: Any) -> tuple[Optional[str], Optional[str]]:
    """Best-effort correlation IDs from an invalid request, only when they are strings."""
    if not isinstance(body, dict):
        return None, None
    rid = body.get("request_id") if isinstance(body.get("request_id"), str) else None
    ticket = body.get("ticket") if isinstance(body.get("ticket"), dict) else {}
    tid = ticket.get("support_ticket_id") if isinstance(ticket.get("support_ticket_id"), str) else None
    return rid, tid


def _describe(errors: list[dict]) -> str:
    parts = []
    for e in errors[:5]:
        loc = ".".join(str(p) for p in e.get("loc", ()) if p != "body")
        parts.append(f"{loc or 'body'}: {e.get('msg')}")
    return "; ".join(parts)


def create_app(services: Optional[Services] = None) -> FastAPI:
    services = services or Services.from_env()
    app = FastAPI(title="ShopNest POC - WS1 operations", version="0.1.0")
    app.state.services = services

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        malformed = any(e.get("type") in ("json_invalid", "json_type") for e in errors)
        rid, tid = (None, None) if malformed else _ids_from_body(exc.body)
        code = "malformed_json" if malformed else "invalid_request"
        result = failure(rid, tid, code, _describe(errors))
        return JSONResponse(status_code=400 if malformed else 422, content=result.model_dump(mode="json"))

    @app.get("/healthz")
    def healthz() -> dict:
        return {
            "status": "ok",
            "decision_provider": services.decisions.provider_id,
            "generation_model": services.summaries.model_name,
        }

    @app.post("/v1/decisions", response_model=Result)
    def decisions(req: OperationRequest) -> Result:
        return services.decisions.decide(req)

    @app.post("/v1/summaries", response_model=Result)
    def summaries(req: GenerationRequest) -> Result:
        return services.summaries.generate(req)

    @app.post("/v1/customer-responses", response_model=Result)
    def customer_responses(req: GenerationRequest) -> Result:
        return services.responses.generate(req)

    return app


app = create_app()
