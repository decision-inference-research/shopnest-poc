"""WS1 entry point: the shared HQ27 host (backend.contract_app) with the WS1 component injected.

There is one host and one contract. This module no longer defines its own routes
or HTTP mapping; it only wires real (or injected) WS1 services into
backend.contract_app.create_app, which owns request validation, the byte and
UTF-8 limits, deadlines, result validation and the HTTP status policy.

Run with real providers (.env is loaded only by the factory call):
    uv run --locked uvicorn backend.app:create_live_app --factory --port 8000
"""

from __future__ import annotations

from typing import Optional

from fastapi import FastAPI

from .components import Services, WS1Component
from .contract_app import create_app as create_contract_app


def create_app(services: Services, *, timeouts: Optional[dict] = None) -> FastAPI:
    """The shared host serving the given WS1 services (tests inject fakes here)."""
    return create_contract_app(component=WS1Component(services), timeouts=timeouts)


def create_live_app() -> FastAPI:
    """Factory for uvicorn: builds the real services from the environment."""
    from .config import services_from_env  # lazy: loads .env and provider clients

    return create_app(services_from_env())
