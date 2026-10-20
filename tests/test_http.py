"""The WS1 decisions operation served by the shared HQ27 host, with injected fake services.

Status codes follow contracts/v1/policy.json; every body is a canonical result.v1.
"""

import json
import subprocess
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.common import contract_v1
from backend.components import Services
from backend.decisions.openai_fallback import OpenAIDecisionProvider
from backend.decisions.service import DecisionService
from tests.conftest import jev_body, jev_provider, json_response, load_fixture, openai_body, openai_model, raise_timeout


def client_for(decisions: DecisionService) -> TestClient:
    return TestClient(create_app(Services(decisions=decisions)))


@pytest.fixture
def client():
    return client_for(DecisionService(jev_provider(json_response(jev_body()))))


def post(client, body, path="/v1/decisions"):
    r = client.post(path, json=body)
    contract_v1.validate("result", r.json())  # every body is a canonical envelope
    return r


def test_healthz_is_the_shared_host(client):
    assert client.get("/healthz").json() == {"status": "ok", "contract": "v1", "mode": "injected"}


def test_decisions_endpoint(client):
    req = load_fixture("FX-01_request.json")
    r = post(client, req)
    assert r.status_code == 200 and r.json() == load_fixture("FX-02_decision_result.json")
    contract_v1.validate_result("decisions", req, r.json())


def test_clarification_decision_is_200_needs_review():
    c = client_for(DecisionService(jev_provider(json_response(jev_body(action="request_clarification")))))
    r = post(c, load_fixture("FX-01_request.json"))
    assert r.status_code == 200 and r.json()["status"] == "needs_review"
    assert "clarification_required" in r.json()["review"]["reasons"]


# ------------------------------------------------------------- invalid input (host boundary)


def _req(**ticket):
    t = {"schema_version": "ticket.v1", "support_ticket_id": "TKT-9", "support_ticket_desc": "late"}
    t.update(ticket)
    return {"schema_version": "request.v1", "request_id": "run-x", "ticket": t}


@pytest.mark.parametrize(
    "body",
    [_req(support_ticket_desc="   "), {**_req(), "priority": "high"}, _req(support_ticket_desc="x" * 16385)],
    ids=["blank-desc", "extra-field", "oversized-desc"],
)
def test_contract_violation_is_400_invalid_input(client, body):
    r = post(client, body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT" and r.json()["data"] is None
    assert (r.json()["request_id"], r.json()["support_ticket_id"]) == ("run-x", "TKT-9")


def test_wrong_type_id_is_400_without_echoing_it(client):
    r = post(client, _req(support_ticket_id=7))
    assert r.status_code == 400 and r.json()["support_ticket_id"] is None


def test_unsupported_version_is_400(client):
    r = post(client, _req(schema_version="ticket.v2"))
    assert r.status_code == 400 and r.json()["error"]["code"] == "UNSUPPORTED_VERSION"


@pytest.mark.parametrize(
    "raw", [b'{"schema_version": "request.v1", ', b'{"request_id": "\xff\xfe bad utf-8"}'], ids=["malformed-json", "invalid-utf8"]
)
def test_undecodable_body_is_400_result_envelope(client, raw):
    """Earlier finding 3: invalid UTF-8 (and malformed JSON) still returns a result.v1 envelope."""
    r = client.post("/v1/decisions", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 400
    contract_v1.validate("result", r.json())
    assert r.json()["error"]["code"] == "INVALID_INPUT" and r.json()["request_id"] is None


def test_oversized_body_is_413(client):
    raw = json.dumps(_req(support_ticket_desc="x" * 300_000)).encode()
    r = client.post("/v1/decisions", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "INVALID_INPUT"


# ------------------------------------------------------------- provider failures → policy status


@pytest.mark.parametrize(
    "service, status, code",
    [
        (lambda: DecisionService(jev_provider(raise_timeout)), 504, "PROVIDER_TIMEOUT"),
        (lambda: DecisionService(jev_provider(json_response({}, 503))), 503, "PROVIDER_UNAVAILABLE"),
        (lambda: DecisionService(jev_provider(json_response({}, 401))), 500, "INTERNAL_ERROR"),
        (lambda: DecisionService(jev_provider(lambda r: httpx.Response(200, text="oops"))), 502, "INVALID_PROVIDER_OUTPUT"),
        (lambda: DecisionService(None, not_configured_reason="TYPESAFE_API_KEY is not set"), 503, "PROVIDER_UNAVAILABLE"),
        (lambda: DecisionService(OpenAIDecisionProvider(openai_model(json_response(openai_body(None, refusal="no"))))), 422, "PROVIDER_REFUSED"),
    ],
    ids=["timeout", "unavailable", "auth", "malformed", "not-configured", "refused"],
)
def test_provider_failures_use_policy_status(service, status, code):
    req = load_fixture("FX-01_request.json")
    r = post(client_for(service()), req)
    assert r.status_code == status == contract_v1.http_status(r.json())
    assert r.json()["error"]["code"] == code
    contract_v1.validate_result("decisions", req, r.json())


def test_oversized_jev_probability_is_canonical_502():
    req = load_fixture("FX-01_request.json")
    service = DecisionService(jev_provider(json_response(jev_body(issue_conf=10**400))))
    r = post(client_for(service), req)
    result = r.json()
    assert r.status_code == 502 == contract_v1.http_status(result)
    assert result["error"] == {
        "code": "INVALID_PROVIDER_OUTPUT",
        "message": "Component output does not conform to contract v1.",
        "retryable": False,
    }
    assert result["data"] is None
    assert (result["request_id"], result["support_ticket_id"]) == (req["request_id"], req["ticket"]["support_ticket_id"])
    contract_v1.validate_result("decisions", req, result)


def test_upstream_secret_never_reaches_the_http_response():
    secret = "fake-cred-TEST-not-a-key-0123456789"
    upstream = lambda r: httpx.Response(400, json={"error": f"invalid api key {secret}"})  # noqa: E731
    r = post(client_for(DecisionService(jev_provider(upstream))), load_fixture("FX-01_request.json"))
    assert r.status_code == 500 and secret not in r.text and "invalid api key" not in r.text


@pytest.mark.parametrize("path", ["/v1/evaluations/summary", "/v1/evaluations/response"])
def test_judge_operations_are_not_ws1(client, path):
    req = load_fixture("FX-01_request.json")
    r = client.post(path, json=req)
    assert r.status_code in (400, 503)  # never a fabricated WS1 grade


def test_importing_the_app_loads_no_provider_or_env():
    """Mirrors HQ27's workflow policy for WS1 modules, in a clean interpreter."""
    code = (
        "import sys, backend.app, backend.components; "
        "bad = [m for m in ('backend.config', 'backend.decisions.jev', 'dotenv') if m in sys.modules]; "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
