"""HQ27 shared FastAPI host, extracted from WS1's create_app injection pattern.

No provider imports, environment loading, or implicit live services. Consumers
inject an async callable (operation, request) -> result.v1. Fixture replay is
explicit: uv run uvicorn backend.contract_app:create_mock_app --factory --port 8000.
"""
from fastapi import FastAPI

from .common.contract_http import register_contract_routes
from .common.contract_v1 import failure


async def unavailable(operation, request):
    return failure(request, "PROVIDER_UNAVAILABLE")


def create_app(*, component=None, timeouts=None) -> FastAPI:
    app = FastAPI(title="ShopNest contract v1 component host", version="1.0.0")
    register_contract_routes(app, component if component is not None else unavailable, timeouts=timeouts)
    return app


def create_mock_app() -> FastAPI:
    from .common.contract_mock import FixtureComponent

    return create_app(component=FixtureComponent())


app = create_app()
