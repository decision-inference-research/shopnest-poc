"""WS1 adapters for the shared HQ27 host (backend.contract_app).

The host validates every request before calling a component and validates the
full result (validate_result) before returning it, applies the byte/UTF-8 limits,
the operation deadlines and the HTTP status policy. WS1 only injects this async
component: it runs the synchronous service in a worker thread and returns a
canonical result.v1 dict.

No provider client, environment loader or .env access happens here; real
services are built by backend.config and injected (backend.app), and tests
inject fakes.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from .common import contract_v1
from .common.contracts import OperationRequest
from .decisions.service import DecisionService


@dataclass
class Services:
    decisions: DecisionService


class WS1Component:
    """async (operation, request) -> result.v1 for the WS1 operations; anything else is not ours."""

    is_mock = False

    def __init__(self, services: Services):
        self.services = services

    async def __call__(self, operation: str, request: dict) -> dict:
        if operation == "decisions":
            req = OperationRequest.model_validate(request)
            result = await asyncio.to_thread(self.services.decisions.decide, req)
            return result.model_dump(mode="json")
        # Judge operations belong to WS3; WS1 never fabricates them.
        return contract_v1.failure(request, "PROVIDER_UNAVAILABLE")
