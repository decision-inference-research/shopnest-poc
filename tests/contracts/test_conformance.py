"""Independent producers and consumers use the same HQ01 boundary checks."""
import asyncio
from copy import deepcopy
from hashlib import sha256
import csv

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from backend.contract_app import create_app, create_mock_app
from backend.common.contract_http import parse_json_bytes
from backend.common.contract_runner import consume, run_pack, validate_final
from backend.common.contract_v1 import (
    ContractViolation, FIXTURES, OPERATIONS, ROOT, SCHEMAS, STAGES, STAGE_OPERATIONS,
    http_status, load_json, route, validate, validate_request, validate_result,
)

MANIFEST = load_json(FIXTURES / "manifest.json")



@pytest.fixture
def client():
    with TestClient(create_mock_app()) as client:
        yield client


def request_for(operation):
    return load_json(FIXTURES / f"operations/{operation}/request.json")


def result_for(operation):
    return load_json(FIXTURES / f"operations/{operation}/result.json")


@pytest.mark.parametrize("path", sorted(SCHEMAS.glob("*.schema.json")), ids=lambda p: p.name)
def test_schema_is_valid_draft_2020_12(path):
    Draft202012Validator.check_schema(load_json(path))


@pytest.mark.parametrize("case", MANIFEST["cases"], ids=lambda x: x["id"])
def test_manifest_validity_and_routes(case, client):
    assert set(case["expected"]) >= {"http_status", "status", "route"}
    if case["id"].startswith("PACK-"):
        return  # Every pack is executed end to end below.
    path = FIXTURES / case["path"]
    if case["validity"] == "invalid-transport":
        with pytest.raises((ValueError, UnicodeDecodeError)):
            parse_json_bytes(path.read_bytes())
        response = client.post("/v1/decisions", content=path.read_bytes())
        assert response.status_code == case["expected"]["http_status"]
        assert route(response.json()) == case["expected"]["route"]
        validate("result", response.json())
        return
    value = load_json(path)
    if case["validity"] == "invalid":
        with pytest.raises(ContractViolation):
            validate(case["schema"], value)
    else:
        validate(case["schema"], value)
    if case["validity"] == "correlation-invalid":
        with pytest.raises(ContractViolation):
            if case["schema"].endswith(".request"):
                validate_request(case["operation"], value)
            else:
                validate_result(case["operation"], request_for(case["operation"]), value)


@pytest.mark.parametrize("case", [case for case in MANIFEST["cases"] if case["validity"] in ("valid", "semantic-review") and case["schema"] and case["schema"].endswith(".request")], ids=lambda x: x["id"])
def test_manifest_valid_fixture_outcomes(case, client):
    value = load_json(FIXTURES / case["path"])
    operation = case.get("operation") or "decisions"
    stage = next(stage for stage, op in STAGE_OPERATIONS.items() if op == operation)
    scenarios = [path.stem for path in (FIXTURES / "scenarios").glob("*.json")
                 if (fixture := load_json(path)["stages"][stage])
                 and fixture["request"] == value
                 and fixture["http_status"] == case["expected"]["http_status"]
                 and fixture["normalized_result"]["status"] == case["expected"]["status"]
                 and route(fixture["normalized_result"]) == case["expected"]["route"]]
    assert scenarios
    scenario = scenarios[0]
    response = client.post(OPERATIONS[operation]["path"], json=value, headers={"X-Mock-Scenario": scenario})
    result = response.json()
    assert response.status_code == case["expected"]["http_status"]
    assert result["status"] == case["expected"]["status"]
    assert route(result) == case["expected"]["route"]


def test_checksums_cover_every_schema_and_fixture():
    paths = {str(path.relative_to(ROOT)).replace("\\", "/")
             for directory in (SCHEMAS, FIXTURES) for path in directory.rglob("*")
             if path.is_file() and path.name != "manifest.json"}
    assert set(MANIFEST["sha256"]) == paths
    for path, digest in MANIFEST["sha256"].items():
        assert sha256((ROOT / path).read_bytes()).hexdigest() == digest, path


def test_original_dataset_preserves_30_ids_and_exact_parsed_text():
    dataset_bytes = (ROOT / MANIFEST["dataset"]["path"]).read_bytes()
    assert sha256(dataset_bytes).hexdigest() == MANIFEST["dataset"]["sha256"]
    with (ROOT / "fixtures/tickets/support_ticket_data.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 30
    assert len({row["support_ticket_id"] for row in rows}) == 30
    for row in rows:
        validate("ticket", {"schema_version": "ticket.v1", **row})
    if (ROOT / "support_ticket_data.csv").exists():
        with (ROOT / "support_ticket_data.csv").open(encoding="utf-8-sig", newline="") as stream:
            assert rows == list(csv.DictReader(stream))


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("fault,code", [
    ("timeout", "PROVIDER_TIMEOUT"), ("refusal", "PROVIDER_REFUSED"),
    ("unavailable", "PROVIDER_UNAVAILABLE"), ("internal-error", "INTERNAL_ERROR"),
    ("malformed-output", "INVALID_PROVIDER_OUTPUT"), ("request-mismatch", "INVALID_PROVIDER_OUTPUT"),
    ("ticket-mismatch", "INVALID_PROVIDER_OUTPUT"), ("artifact-mismatch", "INVALID_PROVIDER_OUTPUT"),
])
def test_five_http_operations_selectable_failures(client, operation, fault, code):
    request = request_for(operation)
    response = client.post(OPERATIONS[operation]["path"], json=request, headers={"X-Mock-Scenario": f"fault:{fault}"})
    result = response.json()
    assert result["error"]["code"] == code
    assert response.status_code == http_status(result)
    assert result["data"] is None and result["review"]["required"] and result["review"]["reasons"]
    validate_result(operation, request, result)


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("raw", [b'{"schema_version":', b'\xff', b'null', b'[]', b'{"schema_version":NaN}'])
def test_invalid_bytes_and_json_values_never_invoke_component(operation, raw):
    calls = []
    async def component(*args):
        calls.append(args)
        raise AssertionError("must reject before invocation")
    response = TestClient(create_app(component=component)).post(OPERATIONS[operation]["path"], content=raw)
    assert response.status_code == 400 and response.json()["error"]["code"] == "INVALID_INPUT"
    assert calls == []


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("patch", ["extra", "nested-extra", "version", "numeric-id", "blank", "absent-description"])
def test_all_request_boundaries_fail_closed(operation, patch):
    request = request_for(operation)
    if patch == "extra":
        request["generation"] = {}
    elif patch == "nested-extra":
        request["ticket"]["surprise"] = True
    elif patch == "version":
        request["ticket"]["schema_version"] = "ticket.v2"
    elif patch == "numeric-id":
        request["ticket"]["support_ticket_id"] = 7
    elif patch == "blank":
        request["ticket"]["support_ticket_desc"] = " \t\n"
    else:
        del request["ticket"]["support_ticket_desc"]
    calls = []
    async def component(*args):
        calls.append(args)
        raise AssertionError("must reject before invocation")
    response = TestClient(create_app(component=component)).post(OPERATIONS[operation]["path"], json=request)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == ("UNSUPPORTED_VERSION" if patch == "version" else "INVALID_INPUT")
    assert calls == []


@pytest.mark.parametrize("operation", OPERATIONS)
def test_correlations_rebound_without_rewriting_ticket(client, operation):
    request = request_for(operation)
    request["request_id"] = "my-request"
    request["ticket"]["support_ticket_id"] = "my-ticket"
    if "artifact" in request:
        request["artifact"].update(source_ticket_id="my-ticket", artifact_id="exact-artifact")
    response = client.post(OPERATIONS[operation]["path"], json=request)
    assert response.status_code == 200
    validate_result(operation, request, response.json())


@pytest.mark.parametrize("operation", OPERATIONS)
def test_arbitrary_tickets_never_receive_canned_grades(client, operation):
    request = request_for(operation)
    request["ticket"]["support_ticket_desc"] = "A completely different ticket."
    response = client.post(OPERATIONS[operation]["path"], json=request)
    assert response.status_code == 400 and response.json()["error"]["code"] == "INVALID_INPUT"


@pytest.mark.parametrize("operation", ["summary-evaluation", "response-evaluation"])
@pytest.mark.parametrize("score", [True, False, -1, 5, "4", 3.0])
def test_judges_reject_wrong_score_types_and_bounds(operation, score):
    result = result_for(operation)
    result["data"]["scores"][next(iter(result["data"]["scores"]))] = score
    with pytest.raises(ContractViolation):
        validate_result(operation, request_for(operation), result)


@pytest.mark.parametrize("operation", ["summary-evaluation", "response-evaluation"])
def test_completed_judge_with_review_verdict_is_valid(operation):
    result = result_for(operation)
    result["data"]["scores"][next(iter(result["data"]["scores"]))] = 2
    result["data"]["verdict"] = "needs_review"
    result["review"] = {"required": True, "reasons": ["Low score requires review."]}
    validate_result(operation, request_for(operation), result)
    assert result["status"] == "completed"


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("fault", ["malformed-json", "invalid-utf8", "empty-body", "connection-reset"])
def test_consumer_handles_no_valid_json_response(operation, fault):
    async def run():
        async def send(op, request):
            if fault == "connection-reset":
                raise httpx.ConnectError("fake credential marker must not escape")
            raw = {"malformed-json": b'{"data":', "invalid-utf8": b'\xff', "empty-body": b''}[fault]
            return httpx.Response(200, content=raw)
        request = request_for(operation)
        result = await consume(operation, request, send)
        validate_result(operation, request, result)
        assert result["error"]["code"] == ("PROVIDER_UNAVAILABLE" if fault == "connection-reset" else "INVALID_PROVIDER_OUTPUT")
        assert "credential" not in result["error"]["message"]
    asyncio.run(run())


@pytest.mark.parametrize("path", sorted((FIXTURES / "scenarios").glob("*.json")), ids=lambda p: p.stem)
def test_complete_packs_through_host_and_consumer(path):
    pack = load_json(path)
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_mock_app()), base_url="http://contract.invalid") as client:
            async def send(operation, request):
                fixture = next(stage for stage in pack["stages"].values() if stage["operation"] == operation)
                assert request == fixture["request"]
                if fixture["transport_fault"] == "connection-reset":
                    raise httpx.ConnectError("simulated no-response failure")
                return await client.post(OPERATIONS[operation]["path"], json=request, headers={"X-Mock-Scenario": pack["id"]})
            actual = await run_pack(pack["input"], send)
        assert actual["final"] == pack["final"]
        assert actual["stage_statuses"] == pack["stage_statuses"]
        assert actual["route"] == pack["expected"]["route"]
        assert actual["http_status"] == pack["expected"]["http_status"]
        for stage in STAGES:
            record, expected = actual["records"][stage], pack["stages"][stage]
            if record is None:
                assert expected["request"] is expected["response"] is expected["normalized_result"] is None
            else:
                assert record["result"] == expected["normalized_result"]
        validate_final(pack["input"], actual["final"], records=actual["records"])
    asyncio.run(run())


def test_final_cannot_pass_with_missing_stage_wrong_target_or_lost_review():
    pack = load_json(FIXTURES / "scenarios/success.json")
    for mutation in ("missing", "target", "id", "review"):
        final = deepcopy(pack["final"])
        if mutation == "missing":
            final["data"]["response_evaluation"] = None
            final["data"]["stage_statuses"]["response_evaluation"] = "skipped"
        elif mutation == "target":
            final["data"]["response_evaluation"]["target"] = "agent_summary"
        elif mutation == "id":
            final["data"]["summary_evaluation"]["artifact_id"] = "another-artifact"
        else:
            final["data"]["stage_statuses"]["agent_summary"] = "needs_review"
        with pytest.raises(ContractViolation):
            validate_final(pack["input"], final)


def test_errors_sanitized_and_injected_components_ignore_mock_headers():
    calls = []
    async def component(operation, request):
        calls.append((operation, request))
        raise RuntimeError("secret=credential-value; provider stack trace")
    client = TestClient(create_app(component=component))
    response = client.post("/v1/decisions", json=request_for("decisions"), headers={"X-Mock-Scenario": "success"})
    assert response.status_code == 500 and len(calls) == 1
    assert "credential-value" not in response.text


def test_ws1_provisional_vocabulary_is_not_silently_ratified():
    provisional = result_for("decisions")["data"]
    provisional.update(issue_type="delivery_delay", customer_intent="delivery_or_status_update", next_action="investigate_shipment")
    with pytest.raises(ContractViolation):
        validate("decision", provisional)
