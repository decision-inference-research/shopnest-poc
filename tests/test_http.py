"""Standalone HTTP tests for the decisions endpoint with stub transports (no n8n, no keys)."""

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.config import Services
from backend.decisions.service import DecisionService
from tests.conftest import jev_body, jev_provider, json_response, load_fixture


def _client():
    services = Services(decisions=DecisionService(jev_provider(json_response(jev_body()))))
    return TestClient(create_app(services))


@pytest.fixture
def client():
    return _client()


def test_healthz(client):
    body = client.get("/healthz").json()
    assert body == {"status": "ok", "decision_provider": "typesafe-jev"}


def test_decisions_endpoint(client):
    r = client.post("/v1/decisions", json=load_fixture("FX-01_request.json"))
    assert r.status_code == 200 and r.json() == load_fixture("FX-02_decision_result.json")


@pytest.mark.parametrize("path", ["/v1/decisions"])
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


@pytest.mark.parametrize("path", ["/v1/decisions"])
def test_malformed_json_bytes_is_400_envelope(client, path):
    r = client.post(path, content=b'{"schema_version": "request.v1", ', headers={"content-type": "application/json"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "malformed_json"


def test_provider_failure_still_200_with_failed_status():
    services = Services(decisions=DecisionService(jev_provider(json_response({}, 401))))
    client = TestClient(create_app(services))
    d = client.post("/v1/decisions", json=load_fixture("FX-01_request.json"))
    assert d.status_code == 200 and d.json()["error"]["code"] == "provider_auth"
