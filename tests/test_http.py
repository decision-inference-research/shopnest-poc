"""Standalone HTTP tests for all three endpoints with stub transports (no n8n, no keys)."""

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import Services
from backend.decisions.service import DecisionService
from backend.generation.base import GenerationSettings
from backend.response.service import ResponseService
from backend.summary.service import SummaryService
from tests.conftest import jev_body, jev_provider, json_response, load_fixture, openai_body, openai_model


def _client(summary_text="Customer reports order SNX-1234 is late.", response_text="Sorry for the delay. We will investigate and update you."):
    def openai_handler(request):
        import json as _json

        schema = _json.loads(request.content)["response_format"]["json_schema"]["name"]
        content = {"summary": summary_text, "unknowns": []} if schema == "agent_summary" else {"response": response_text, "unknowns": []}
        return json_response(openai_body(content))(request)

    services = Services(
        decisions=DecisionService(jev_provider(json_response(jev_body()))),
        summaries=SummaryService(openai_model(openai_handler), GenerationSettings(0.2, 300)),
        responses=ResponseService(openai_model(openai_handler), GenerationSettings(0.4, 500)),
    )
    return TestClient(create_app(services))


@pytest.fixture
def client():
    return _client()


def test_healthz(client):
    body = client.get("/healthz").json()
    assert body == {"status": "ok", "decision_provider": "typesafe-jev", "generation_model": "gpt-4o-mini"}


def test_decisions_endpoint(client):
    r = client.post("/v1/decisions", json=load_fixture("FX-01_request.json"))
    assert r.status_code == 200 and r.json() == load_fixture("FX-02_decision_result.json")


def test_pipeline_decision_then_summary_then_response(client):
    req = load_fixture("FX-01_request.json")
    decision = client.post("/v1/decisions", json=req).json()["data"]
    gen_req = {**req, "decision": decision}
    s = client.post("/v1/summaries", json=gen_req).json()
    c = client.post("/v1/customer-responses", json=gen_req).json()
    assert s["status"] == "completed" and s["data"]["kind"] == "agent_summary"
    assert c["status"] == "completed" and c["data"]["kind"] == "customer_response"
    assert s["support_ticket_id"] == c["support_ticket_id"] == req["ticket"]["support_ticket_id"]


def test_generation_endpoints_accept_raw_ticket_without_decision(client):
    req = load_fixture("FX-01_request.json")
    assert client.post("/v1/summaries", json=req).json()["status"] == "completed"
    assert client.post("/v1/customer-responses", json=req).json()["status"] == "completed"


@pytest.mark.parametrize("path", ["/v1/decisions", "/v1/summaries", "/v1/customer-responses"])
def test_contract_violation_is_422_envelope(client, path):
    body = {"schema_version": "request.v1", "request_id": "run-x", "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "TKT-9", "support_ticket_desc": "   "}}
    r = client.post(path, json=body)
    assert r.status_code == 422
    env = r.json()
    assert env["status"] == "failed" and env["error"]["code"] == "invalid_request" and env["data"] is None
    assert env["request_id"] == "run-x" and env["support_ticket_id"] == "TKT-9"


def test_wrong_type_id_is_422(client):
    body = {"schema_version": "request.v1", "request_id": "run-x", "ticket": {"schema_version": "ticket.v1", "support_ticket_id": 7, "support_ticket_desc": "late"}}
    r = client.post("/v1/decisions", json=body)
    assert r.status_code == 422 and r.json()["support_ticket_id"] is None


@pytest.mark.parametrize("path", ["/v1/decisions", "/v1/summaries", "/v1/customer-responses"])
def test_malformed_json_bytes_is_400_envelope(client, path):
    r = client.post(path, content=b'{"schema_version": "request.v1", ', headers={"content-type": "application/json"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "malformed_json"


def test_provider_failure_still_200_with_failed_status():
    services = Services(
        decisions=DecisionService(jev_provider(json_response({}, 401))),
        summaries=SummaryService(None, GenerationSettings(0.2, 300), not_configured_reason="OPENAI_API_KEY is not set"),
        responses=ResponseService(None, GenerationSettings(0.4, 500), not_configured_reason="OPENAI_API_KEY is not set"),
    )
    client = TestClient(create_app(services))
    req = load_fixture("FX-01_request.json")
    d = client.post("/v1/decisions", json=req)
    s = client.post("/v1/summaries", json=req)
    assert d.status_code == 200 and d.json()["error"]["code"] == "provider_auth"
    assert s.status_code == 200 and s.json()["error"]["code"] == "provider_not_configured"
