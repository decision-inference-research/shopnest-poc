import json

from fastapi.testclient import TestClient

from backend.evaluation.summary.component import create_summary_evaluator_app


class FakeJudgeClient:
    def __init__(self, result):
        self.result = result
        self.calls = []
        self.timeout = None

    def generate(self, prompt, payload, *, timeout):
        self.calls.append((prompt, json.loads(payload)))
        self.timeout = timeout
        return self.result


def request_payload():
    return {
        "schema_version": "request.v1",
        "request_id": "summary-evaluation-http-1",
        "ticket": {
            "schema_version": "ticket.v1",
            "support_ticket_id": "TKT-1",
            "support_ticket_desc": "The customer requested a refund for a delayed package.",
        },
        "decision": {
            "schema_version": "decision.v1",
            "provider": {"id": "fixture", "version": "1"},
            "issue_type": "delivery_issue",
            "customer_intent": "refund_request",
            "next_action": "review_refund_request",
            "needs_clarification": False,
            "missing_information": [],
            "uncertainty_reasons": [],
        },
        "artifact": {
            "schema_version": "generation.v1",
            "artifact_id": "summary-1",
            "kind": "agent_summary",
            "text": "The customer requested a refund for a delayed package.",
            "generator": {"id": "fixture", "version": "1"},
            "prompt_version": "summary.v1",
            "source_ticket_id": "TKT-1",
            "unknowns": [],
        },
    }


def test_summary_evaluator_is_injected_into_contract_http_route():
    judge = FakeJudgeClient({
        "scores": {"accuracy": 4, "coverage": 3, "concision": 4, "uncertainty": 3},
        "critical_flags": [],
        "rationale": "The summary matches the ticket and states its main request.",
    })
    app = create_summary_evaluator_app(llm_transport_client=judge, model_version="fake-model-v1")

    response = TestClient(app).post("/v1/evaluations/summary", json=request_payload())

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "completed"
    assert result["data"]["artifact_id"] == "summary-1"
    assert result["data"]["target"] == "agent_summary"
    assert result["data"]["judge"]["version"] == "fake-model-v1"
    assert result["data"]["verdict"] == "pass"
    assert result["review"] == {"required": False, "reasons": []}
    assert judge.calls[0][1]["artifact"]["artifact_id"] == "summary-1"
    assert judge.timeout == 25


def test_summary_evaluator_sanitizes_provider_errors_over_http():
    judge = FakeJudgeClient({"error": {"code": "unknown", "message": "secret provider stack"}})
    app = create_summary_evaluator_app(llm_transport_client=judge, model_version="fake-model-v1")

    response = TestClient(app).post("/v1/evaluations/summary", json=request_payload())

    assert response.status_code == 503
    result = response.json()
    assert result["error"]["code"] == "PROVIDER_UNAVAILABLE"
    assert "secret provider stack" not in result["error"]["message"]


def test_contract_rejects_partial_request_before_calling_judge():
    judge = FakeJudgeClient({})
    app = create_summary_evaluator_app(llm_transport_client=judge, model_version="fake-model-v1")
    payload = request_payload()
    del payload["decision"]["provider"]

    response = TestClient(app).post("/v1/evaluations/summary", json=payload)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not judge.calls


def test_contract_rejects_artifact_ticket_mismatch_before_calling_judge():
    judge = FakeJudgeClient({})
    app = create_summary_evaluator_app(llm_transport_client=judge, model_version="fake-model-v1")
    payload = request_payload()
    payload["artifact"]["source_ticket_id"] = "TKT-OTHER"

    response = TestClient(app).post("/v1/evaluations/summary", json=payload)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert not judge.calls
