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


# ------------------------------------------------------------- HQ29: summaries on the same host

from backend.generation.base import GenerationSettings  # noqa: E402
from backend.summary.service import SummaryService  # noqa: E402
from tests.conftest import decision as make_decision  # noqa: E402


def summary_client(summary_text="Customer reports order SNX-1234 has not arrived and asks for a status update.", model=True):
    handler = json_response(openai_body({"summary": summary_text, "unknowns": []}))
    summaries = SummaryService(openai_model(handler) if model else None, GenerationSettings(0.2, 300))
    return TestClient(create_app(Services(decisions=DecisionService(jev_provider(json_response(jev_body()))), summaries=summaries)))


def test_pipeline_decision_then_summary():
    c = summary_client()
    req = load_fixture("FX-01_request.json")
    decision = post(c, req).json()["data"]
    gen_req = {**req, "decision": decision}
    s = post(c, gen_req, "/v1/summaries")
    assert s.status_code == 200 and s.json()["status"] == "completed" and s.json()["data"]["kind"] == "agent_summary"
    contract_v1.validate_result("summaries", gen_req, s.json())


def test_summary_request_without_decision_is_400():
    """HQ27 supersedes the old raw-ticket baseline: summaries require a decision."""
    r = post(summary_client(), load_fixture("FX-01_request.json"), "/v1/summaries")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_summary_keeps_decision_review_signal():
    req = {**load_fixture("FX-01_request.json"), "decision": make_decision(next_action="request_clarification").model_dump(mode="json")}
    s = post(summary_client(), req, "/v1/summaries")
    assert s.status_code == 200 and s.json()["status"] == "needs_review"
    assert "decision_requires_review" in s.json()["review"]["reasons"]
    contract_v1.validate_result("summaries", req, s.json())


def test_summary_not_configured_is_503():
    req = {**load_fixture("FX-01_request.json"), "decision": make_decision().model_dump(mode="json")}
    r = post(summary_client(model=False), req, "/v1/summaries")
    assert r.status_code == 503 and r.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"


def test_summaries_without_service_is_503(client):
    req = {**load_fixture("FX-01_request.json"), "decision": make_decision().model_dump(mode="json")}
    assert post(client, req, "/v1/summaries").status_code == 503


# ------------------------------------------------------------- HQ30: customer responses on the same host

from backend.common.grounding import ESCALATION_REASON  # noqa: E402
from backend.response.service import ResponseService  # noqa: E402


def full_client(response_text="Sorry your order SNX-1234 is late. The team will check the carrier and update you."):
    def handler(request):
        name = json.loads(request.content)["response_format"]["json_schema"]["name"]
        content = {"summary": "Customer reports order SNX-1234 is late.", "unknowns": []} if name == "agent_summary" else {"response": response_text, "unknowns": []}
        return json_response(openai_body(content))(request)

    return TestClient(create_app(Services(
        decisions=DecisionService(jev_provider(json_response(jev_body()))),
        summaries=SummaryService(openai_model(handler), GenerationSettings(0.2, 300)),
        responses=ResponseService(openai_model(handler), GenerationSettings(0.4, 500)),
    )))


def test_pipeline_decision_then_summary_then_response():
    c = full_client()
    req = load_fixture("FX-01_request.json")
    gen_req = {**req, "decision": post(c, req).json()["data"]}
    s, r = post(c, gen_req, "/v1/summaries"), post(c, gen_req, "/v1/customer-responses")
    assert (s.status_code, r.status_code) == (200, 200)
    assert r.json()["status"] == "completed" and r.json()["data"]["kind"] == "customer_response"
    contract_v1.validate_result("customer-responses", gen_req, r.json())
    assert s.json()["support_ticket_id"] == r.json()["support_ticket_id"] == req["ticket"]["support_ticket_id"]


def test_response_guard_with_canonical_escalation_signal():
    req = {**load_fixture("FX-01_request.json"),
           "decision": make_decision(next_action="route_to_agent", uncertainty_reasons=[ESCALATION_REASON]).model_dump(mode="json")}
    r = post(full_client(), req, "/v1/customer-responses")
    assert r.status_code == 200 and r.json()["status"] == "needs_review"
    assert {"escalation_case_priority_review", "decision_requires_review"} <= set(r.json()["review"]["reasons"])
    contract_v1.validate_result("customer-responses", req, r.json())


def test_response_without_decision_is_400():
    r = post(full_client(), load_fixture("FX-01_request.json"), "/v1/customer-responses")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"
