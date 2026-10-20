"""Injected summary-judge component for the shared contract host."""
import asyncio

from fastapi import FastAPI

from ...common.contract_http import register_contract_routes
from ...common.contract_v1 import failure
from .evaluator import SummaryEvaluator


class SummaryEvaluationComponent:
    def __init__(self, llm_transport_client, model_version: str):
        self.evaluator = SummaryEvaluator(llm_transport_client, model_version)

    async def __call__(self, operation, request):
        if operation != "summary-evaluation":
            return failure(request, "PROVIDER_UNAVAILABLE")
        # The injected synchronous client must enforce this provider-side timeout.
        return await asyncio.to_thread(self.evaluator._evaluate_validated_request, request)


def create_summary_evaluator_app(*, llm_transport_client, model_version: str):
    """Build the shared host with an explicitly configured summary judge."""
    app = FastAPI(title="ShopNest contract v1 component host", version="1.0.0")
    register_contract_routes(app, SummaryEvaluationComponent(llm_transport_client, model_version))
    return app
