"""Agreed aggregate diagnostics, timeout and missing-provider behavior."""
import asyncio
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.contract_app import create_app, create_mock_app
from backend.common.contract_runner import run_pack, validate_final
from backend.common.contract_v1 import FIXTURES, OPERATIONS, ContractViolation, load_json, validate_result

@pytest.mark.parametrize("operation", list(OPERATIONS))
def test_semantic_review_through_http_for_each_operation(operation):
    request = load_json(FIXTURES / f"operations/{operation}/request.json")
    result = load_json(FIXTURES / f"operations/{operation}/result.json")
    if operation == "decisions":
        result["data"]["needs_clarification"] = True
        result["data"]["missing_information"] = ["order identifier"]
        result["status"] = "needs_review"
    elif operation in ("summaries", "customer-responses"):
        request["decision"]["uncertainty_reasons"] = ["Ambiguous customer request."]
        result["status"] = "needs_review"
    else:
        result["data"]["scores"][next(iter(result["data"]["scores"]))] = 2
        result["data"]["verdict"] = "needs_review"
    result["review"] = {"required": True, "reasons": ["Human review required."]}
    async def component(op, payload):
        return result
    response = TestClient(create_app(component=component)).post(OPERATIONS[operation]["path"], json=request)
    assert response.status_code == 200
    validate_result(operation, request, response.json())
    assert response.json() == result


def test_input_limits_reject_without_truncation_or_component_call():
    from backend.common.contract_v1 import POLICY
    request = load_json(FIXTURES / "operations/decisions/request.json")
    seen = []
    async def component(operation, payload):
        seen.append(payload)
        result = load_json(FIXTURES / "operations/decisions/result.json")
        return result
    client = TestClient(create_app(component=component))
    text = " x " + ("\u00e9" * (POLICY["max_ticket_characters"] - 4)) + "\n"
    request["ticket"]["support_ticket_desc"] = text
    assert len(text) == POLICY["max_ticket_characters"]
    assert client.post("/v1/decisions", json=request).status_code == 200
    assert seen[0]["ticket"]["support_ticket_desc"] == text
    request["ticket"]["support_ticket_desc"] += "x"
    assert client.post("/v1/decisions", json=request).status_code == 400
    assert len(seen) == 1
    response = client.post("/v1/decisions", content=b" " * (POLICY["max_request_bytes"] + 1))
    assert response.status_code == 413
    assert response.json()["data"] is None
    assert len(seen) == 1


def test_no_default_provider_imports_or_environment_loading():
    import sys
    assert "backend.config" not in sys.modules
    assert "backend.decisions.jev" not in sys.modules
    assert "dotenv" not in sys.modules


def test_consumer_does_not_accept_wrong_http_success_or_correlation():
    from backend.common.contract_runner import consume
    request = load_json(FIXTURES / "operations/decisions/request.json")
    async def run():
        for mutation in ("http", "request", "ticket"):
            result = load_json(FIXTURES / "operations/decisions/result.json")
            status = 503 if mutation == "http" else 200
            if mutation != "http":
                result["request_id" if mutation == "request" else "support_ticket_id"] = "wrong"
            async def send(operation, request):
                return httpx.Response(status, json=result)
            checked = await consume("decisions", request, send)
            assert checked["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
            assert checked["request_id"] == request["request_id"]
    asyncio.run(run())



def test_missing_component_is_unavailable_never_a_mock_grade():
    request = load_json(FIXTURES / "operations/summary-evaluation/request.json")
    response = TestClient(create_app()).post("/v1/evaluations/summary", json=request)
    assert response.status_code == 503
    assert response.json()["data"] is None
    assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"


def test_operation_deadline_is_total_and_attempted_once():
    calls = []
    async def slow(operation, request):
        calls.append(operation)
        await asyncio.sleep(0.05)
        raise AssertionError("should be cancelled")
    request = load_json(FIXTURES / "operations/decisions/request.json")
    client = TestClient(create_app(component=slow, timeouts={op: 0.005 for op in OPERATIONS}))
    response = client.post("/v1/decisions", json=request)
    assert response.status_code == 504
    assert calls == ["decisions"]
    validate_result("decisions", request, response.json())


def test_final_failure_preserves_usable_outputs_and_no_fabricated_judge_grade():
    pack = load_json(FIXTURES / "scenarios/judge-timeout.json")
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_mock_app()), base_url="http://test.invalid") as client:
            async def send(operation, request):
                return await client.post(OPERATIONS[operation]["path"], json=request, headers={"X-Mock-Scenario": "judge-timeout"})
            actual = await run_pack(pack["input"], send)
        final = actual["final"]
        assert final["status"] == "failed"
        assert final["data"]["summary_evaluation"] is None
        assert final["data"]["stage_statuses"]["summary_evaluation"] == "failed"
        assert final["data"]["response_evaluation"]["verdict"] == "pass"
        assert final["data"]["agent_summary"]["text"]
        assert final["review"]["required"]
        assert actual["http_status"] == 504
        validate_final(pack["input"], final, records=actual["records"])
        false_pass = deepcopy(final)
        false_pass.update(status="completed", error=None, review={"required": False, "reasons": []})
        with pytest.raises(ContractViolation):
            validate_final(pack["input"], false_pass, records=actual["records"])
    asyncio.run(run())
