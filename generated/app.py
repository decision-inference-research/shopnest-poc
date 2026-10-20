from fastapi import FastAPI

from generated.evaluation.response.app import create_app as create_response_app


def create_app(llm_client=None) -> FastAPI:
    """Create the serving app and register the HQ08 response judge endpoint."""
    # Reuse the response app factory so the exported serving app also gets
    # the bounded provider executor and its lifespan shutdown cleanup.
    return create_response_app(llm_client=llm_client)


app = create_app()
