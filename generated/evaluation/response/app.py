from fastapi import FastAPI

from generated.evaluation.response.api import router as response_evaluation_router


def create_app(llm_client=None) -> FastAPI:
    """Create the serving app and register the HQ08 response judge endpoint."""
    app = FastAPI()
    app.state.llm_client = llm_client
    app.include_router(response_evaluation_router)
    return app


app = create_app()
