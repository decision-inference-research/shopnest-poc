"""Review regressions exercise real host and consumer boundaries, entirely offline."""
import asyncio
from copy import deepcopy
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.contract_app import create_app, create_mock_app
from backend.common.contract_runner import consume, run_pack, validate_final
from backend.common.contract_v1 import ContractViolation, FIXTURES, OPERATIONS, failure, http_status, load_json, route


def request_for(operation):
    return load_json(FIXTURES / f"operations/{operation}/request.json")


def result_for(operation):
    return load_json(FIXTURES / f"operations/{operation}/result.json")


def rewrite_identity(request, result, field):
    if field == "request":
        request["request_id"] = result["request_id"] = "rewritten-request"
    elif field == "ticket":
        request["ticket"]["support_ticket_id"] = result["support_ticket_id"] = "rewritten-ticket"
        if "artifact" in request:
            request["artifact"]["source_ticket_id"] = "rewritten-ticket"
    else:
        request["artifact"]["artifact_id"] = result["data"]["artifact_id"] = "rewritten-artifact"


@pytest.mark.parametrize("boundary", ["host", "consumer"])
@pytest.mark.parametrize("field", ["request", "ticket", "artifact"])
def test_adapter_cannot_redefine_identity_baseline(boundary, field):
    operation = "summary-evaluation"
    request = request_for(operation)
    original = deepcopy(request)
    async def component(operation, payload):
        result = result_for(operation)
        rewrite_identity(payload, result, field)
        return result
    if boundary == "host":
        response = TestClient(create_app(component=component)).post(OPERATIONS[operation]["path"], json=request)
        assert response.status_code == 502
        result = response.json()
    else:
        async def send(operation, payload):
            return httpx.Response(200, json=await component(operation, payload))
        result = asyncio.run(consume(operation, request, send))
    assert request == original
    assert result["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
    assert result["request_id"] == original["request_id"]
    assert result["support_ticket_id"] == original["ticket"]["support_ticket_id"]


def execute_pack(name="success"):
    pack = load_json(FIXTURES / f"scenarios/{name}.json")
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_mock_app()), base_url="http://offline.invalid") as client:
            async def send(operation, request):
                return await client.post(OPERATIONS[operation]["path"], json=request, headers={"X-Mock-Scenario": name})
            return await run_pack(pack["input"], send)
    return pack, asyncio.run(run())


def test_stage_adapter_cannot_mutate_caller_or_earlier_stage_history():
    pack = load_json(FIXTURES / "scenarios/success.json")
    request = deepcopy(pack["input"])
    async def send(operation, payload):
        stage = next(value for value in pack["stages"].values() if value["operation"] == operation)
        result = deepcopy(stage["normalized_result"])
        if operation == "summary-evaluation":
            payload["ticket"]["support_ticket_id"] = "rewritten-ticket"
            payload["decision"]["missing_information"].append("rewritten decision")
            payload["artifact"]["artifact_id"] = "rewritten-artifact"
            result["support_ticket_id"] = "rewritten-ticket"
            result["data"]["artifact_id"] = "rewritten-artifact"
        return httpx.Response(200, json=result)
    actual = asyncio.run(run_pack(request, send))
    assert request == pack["input"]
    assert actual["records"]["summary_evaluation"]["result"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
    assert actual["records"]["decision"]["request"] == pack["input"]
    assert actual["records"]["decision"]["result"] == pack["stages"]["decision"]["normalized_result"]
    assert actual["records"]["agent_summary"]["result"] == pack["stages"]["agent_summary"]["normalized_result"]


@pytest.mark.parametrize("source", ["final", "record", "next-request", "statuses"])
def test_returned_diagnostics_do_not_alias_one_another(source):
    pack, actual = execute_pack()
    if source == "final":
        actual["final"]["data"]["agent_summary"]["artifact_id"] = "changed"
        assert actual["records"]["agent_summary"]["result"]["data"] == pack["final"]["data"]["agent_summary"]
    elif source == "record":
        actual["records"]["agent_summary"]["result"]["data"]["artifact_id"] = "changed"
        assert actual["final"]["data"]["agent_summary"] == pack["final"]["data"]["agent_summary"]
        assert actual["records"]["summary_evaluation"]["request"]["artifact"] == pack["final"]["data"]["agent_summary"]
    elif source == "next-request":
        actual["records"]["summary_evaluation"]["request"]["decision"]["missing_information"].append("changed")
        assert actual["records"]["decision"]["result"]["data"] == pack["final"]["data"]["decision"]
    else:
        actual["stage_statuses"]["agent_summary"] = "failed"
        assert actual["final"]["data"]["stage_statuses"] == pack["stage_statuses"]


@pytest.mark.parametrize("mutation", ["code", "message", "retryable", "lost-reason", "extra-reason", "stage-request", "stage-result"])
def test_final_failure_requires_matching_complete_stage_evidence(mutation):
    pack, actual = execute_pack("judge-timeout")
    final, records = deepcopy(actual["final"]), deepcopy(actual["records"])
    if mutation == "code":
        final["error"].update(code="INVALID_INPUT", retryable=False)
    elif mutation == "message":
        final["error"]["message"] = "An unrelated failure."
    elif mutation == "retryable":
        final["error"]["retryable"] = False
    elif mutation == "lost-reason":
        final["review"]["reasons"] = ["unrelated reason"]
    elif mutation == "extra-reason":
        final["review"]["reasons"].append("unrecorded reason")
    elif mutation == "stage-request":
        records["summary_evaluation"]["request"]["artifact"]["artifact_id"] = "changed"
    else:
        records["response_evaluation"]["result"]["data"]["artifact_id"] = "changed"
    with pytest.raises(ContractViolation):
        validate_final(pack["input"], final, records)


def test_failure_validation_without_stage_evidence_cannot_certify_error():
    pack = load_json(FIXTURES / "scenarios/judge-timeout.json")
    with pytest.raises(ContractViolation):
        validate_final(pack["input"], pack["final"])


@pytest.mark.parametrize("mutation", ["missing", "extra", "null-record", "invented-skipped-record"])
def test_failure_validation_requires_every_executed_and_skipped_record(mutation):
    pack, actual = execute_pack("independent-failures")
    records = deepcopy(actual["records"])
    if mutation == "missing":
        del records["customer_response"]
    elif mutation == "extra":
        records["invented_stage"] = None
    elif mutation == "null-record":
        records["agent_summary"] = None
    else:
        records["summary_evaluation"] = deepcopy(records["agent_summary"])
    with pytest.raises(ContractViolation):
        validate_final(pack["input"], actual["final"], records=records)


@pytest.mark.parametrize("codes", [
    ("PROVIDER_UNAVAILABLE", "PROVIDER_TIMEOUT"),
    ("PROVIDER_REFUSED", "PROVIDER_TIMEOUT"),
    ("PROVIDER_REFUSED", "PROVIDER_REFUSED"),
])
def test_primary_error_preserves_failure_precedence_then_stage_order(codes):
    request = request_for("decisions")
    async def send(operation, payload):
        if operation == "decisions":
            result = result_for(operation)
        else:
            code = codes[0 if operation == "summaries" else 1]
            result = failure(payload, code, f"{operation} failed.")
        return httpx.Response(http_status(result), json=result)
    actual = asyncio.run(run_pack(request, send))
    primary_stage = "customer_response" if codes == ("PROVIDER_REFUSED", "PROVIDER_TIMEOUT") else "agent_summary"
    other_stage = "agent_summary" if primary_stage == "customer_response" else "customer_response"
    assert actual["final"]["error"] == actual["records"][primary_stage]["result"]["error"]
    assert actual["final"]["review"]["reasons"] == [
        f"agent_summary:{codes[0]}", f"customer_response:{codes[1]}",
    ]
    for mutation in ("primary-error", "lost-reason"):
        final = deepcopy(actual["final"])
        if mutation == "primary-error":
            final["error"] = deepcopy(actual["records"][other_stage]["result"]["error"])
        else:
            final["review"]["reasons"].pop()
        with pytest.raises(ContractViolation):
            validate_final(request, final, records=actual["records"])


@pytest.mark.parametrize("field", ["request_id", "ticket_id", "ticket_text"])
def test_http_rejects_unencodable_unicode_before_invoking_component(field):
    request = request_for("decisions")
    if field == "request_id":
        request["request_id"] = "bad-\ud800"
    elif field == "ticket_id":
        request["ticket"]["support_ticket_id"] = "bad-\ud800"
    else:
        request["ticket"]["support_ticket_desc"] = "bad-\ud800"
    calls = []
    async def component(*args):
        calls.append(args)
        return result_for("decisions")
    response = TestClient(create_app(component=component)).post("/v1/decisions", content=json.dumps(request).encode())
    assert response.status_code == 400
    result = response.json()
    assert result["error"]["code"] == "INVALID_INPUT"
    assert result["request_id"] == (None if field == "request_id" else request["request_id"])
    assert result["support_ticket_id"] == (None if field == "ticket_id" else request["ticket"]["support_ticket_id"])
    assert calls == []


@pytest.mark.parametrize("boundary", ["host", "consumer"])
def test_dependency_unencodable_unicode_is_normalized(boundary):
    request = request_for("decisions")
    invalid = result_for("decisions")
    invalid["data"]["provider"]["version"] = "bad-\ud800"
    if boundary == "host":
        async def component(*args):
            return invalid
        response = TestClient(create_app(component=component)).post("/v1/decisions", json=request)
        assert response.status_code == 502
        result = response.json()
    else:
        async def send(*args):
            return httpx.Response(200, content=json.dumps(invalid).encode())
        result = asyncio.run(consume("decisions", request, send))
    assert result["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
    assert result["request_id"] == request["request_id"]


@pytest.mark.parametrize("boundary", ["host", "consumer"])
def test_deep_json_never_escapes_normalization(boundary):
    raw = b"[" * 20_000 + b"0" + b"]" * 20_000
    if boundary == "host":
        calls = []
        async def component(*args):
            calls.append(args)
            raise AssertionError("request must be rejected")
        response = TestClient(create_app(component=component)).post("/v1/decisions", content=raw)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_INPUT"
        assert calls == []
    else:
        request = request_for("decisions")
        async def send(*args):
            return httpx.Response(200, content=raw)
        result = asyncio.run(consume("decisions", request, send))
        assert result["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
        pack = load_json(FIXTURES / "scenarios/success.json")
        final = asyncio.run(run_pack(pack["input"], send))
        assert final["final"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
        assert final["records"]["decision"]["result"] == result


NEGATIVE_CASES = [case for case in load_json(FIXTURES / "manifest.json")["cases"]
                  if case["validity"] in ("invalid", "correlation-invalid")]


@pytest.mark.parametrize("case", NEGATIVE_CASES, ids=lambda case: case["id"])
def test_manifest_negative_fixtures_at_public_http_boundary(case):
    schema, value = case["schema"], load_json(FIXTURES / case["path"])
    operation = case.get("operation", "summary-evaluation" if schema == "result" else schema.removesuffix(".request"))
    calls = []
    async def component(*args):
        calls.append(args)
        return value
    request = value if schema.endswith(".request") else request_for(operation)
    response = TestClient(create_app(component=component)).post(OPERATIONS[operation]["path"], json=request)
    result = response.json()
    assert response.status_code == case["expected"]["http_status"]
    assert result["status"] == case["expected"]["status"]
    assert route(result) == case["expected"]["route"]
    assert len(calls) == (0 if schema.endswith(".request") else 1)
    if not schema.endswith(".request"):
        assert result["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
        assert result["request_id"] == request["request_id"]
        assert result["support_ticket_id"] == request["ticket"]["support_ticket_id"]
