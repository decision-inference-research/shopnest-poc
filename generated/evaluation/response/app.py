from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from fastapi import FastAPI

from generated.evaluation.response.api import router as response_evaluation_router


def create_app(llm_client=None, *, max_concurrent_provider_calls: int = 4) -> FastAPI:
    """Create the serving app and register the HQ08 response judge endpoint."""
    if type(max_concurrent_provider_calls) is not int or max_concurrent_provider_calls < 1:
        raise ValueError("max_concurrent_provider_calls must be a positive integer")

    provider_executor = ThreadPoolExecutor(
        max_workers=max_concurrent_provider_calls,
        thread_name_prefix="response-judge",
    )

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            provider_executor.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(lifespan=lifespan)
    app.state.llm_client = llm_client
    app.state.provider_executor = provider_executor
    # Slots cover running and submitted calls. Acquire before submit and
    # release only when the synchronous worker really finishes.
    app.state.provider_capacity = BoundedSemaphore(max_concurrent_provider_calls)
    app.include_router(response_evaluation_router)
    return app


app = create_app()
