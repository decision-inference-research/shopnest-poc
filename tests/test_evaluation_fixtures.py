import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from backend.common.contract_http import register_contract_routes
from backend.common.contract_mock import FixtureComponent
from backend.common.contract_runner import run_pack, validate_final
from backend.common.contract_v1 import (
    FIXTURES,
    OPERATIONS,
    POLICY,
    ContractViolation,
    http_status,
    load_json,
    route,
    validate,
    validate_request,
    validate_result,
)
PACK_PATH = Path(__file__).parents[1] / "generated" / "fixtures" / "mock_pack.v1.json"


def _evaluation_result(fixture, target, polarity, grade):
    artifact = fixture[f"{polarity}_{target}"]
    operation = "summary-evaluation" if target == "summary" else "response-evaluation"
    request = {
        "schema_version": "request.v1",
        "request_id": f"{fixture['id']}-{target}-{polarity}",
        "ticket": fixture["ticket"],
        "decision": fixture["decision"],
        "artifact": artifact,
    }
    validate_request(operation, request)
    validate("evaluation", grade)
    assert grade["artifact_id"] == artifact["artifact_id"]
    assert grade["target"] == artifact["kind"]
    flags = grade["critical_flags"]
    verdict = grade["verdict"]
    result = {
        "schema_version": "result.v1",
        "request_id": request["request_id"],
        "support_ticket_id": fixture["ticket"]["support_ticket_id"],
        "status": fixture["expected_execution_status"][f"{target}_{polarity}"],
        "data": grade,
        "error": None,
        "review": {
            "required": verdict == "needs_review",
            "reasons": flags or (["LOW_SCORE_THRESHOLD"] if verdict == "needs_review" else []),
        },
    }
    validate_result(operation, request, result)
    return result


def test_published_fixture_json_is_the_loaded_source():
    assert PACK_PATH.is_file()
    published_bytes = PACK_PATH.read_bytes()
    published = load_json(PACK_PATH)
    from generated.fixtures.mock_pack import FIXTURE_PACK_V1

    assert published == FIXTURE_PACK_V1
    assert PACK_PATH.read_bytes() == published_bytes
    assert published["meta"]["pack_version"] == "1.0.0"
    assert published["meta"]["schema_version"] == "mock_pack.v1"
    assert published["meta"]["fixture_set"] == "shopnest-global-eval-fixtures-v1"
    assert published["meta"]["publication_status"] == "pending_human_semantic_review"
    assert len(published["fixtures"]) == 8
    assert len(published["injected_failures"]) == 2
    assert {fixture["id"] for fixture in published["fixtures"]} == {
        "FX-01-NORMAL",
        "FX-02-OVERLOADED",
        "FX-03-SHORTHAND",
        "FX-04-INCOMPLETE",
        "FX-05-CONTRADICTORY",
        "FX-06-MULTI_ISSUE",
        "FX-INVALID-SCHEMA",
        "FX-INCOMPLETE-VALID",
    }


def test_fixture_inputs_and_injected_failures_use_shared_contracts():
    for fixture in load_json(PACK_PATH)["fixtures"]:
        validity = fixture["expected_outcome"]["validity"]
        if validity == "invalid":
            assert fixture["expected_outcome"]["route"] == "reject_before_judge"
            with pytest.raises(ContractViolation):
                validate("ticket", fixture["ticket"])
            continue
        if validity not in ("valid", "valid_incomplete"):
            pytest.fail(f"Unsupported fixture validity: {validity}")

        validate("ticket", fixture["ticket"])
        validate("decision", fixture["decision"])
        if fixture["id"] == "FX-01-NORMAL":
            positive_summary = fixture["positive_summary"]["text"].lower()
            for detail in ("sn-90812", "paris", "two days", "requests a status check"):
                assert detail in positive_summary
            grade = fixture["expected_evaluation"]["summary"]["positive"]
            assert grade["scores"]["coverage"] == 4
            assert grade["verdict"] == "pass"
        if fixture["id"] == "FX-04-INCOMPLETE":
            positive_summary = fixture["positive_summary"]["text"].lower()
            assert "broken" in positive_summary
            assert "arriv" not in positive_summary
            assert "damag" not in positive_summary
        if validity == "valid_incomplete":
            assert fixture["expected_outcome"]["route"] in {"needs_clarification", "route_to_review"}
            assert fixture["decision"]["needs_clarification"] is True
        else:
            assert fixture["expected_outcome"]["route"] == "summary_and_response"
        for key in ("positive_summary", "negative_summary", "positive_response", "negative_response", "generation"):
            if key in fixture:
                validate("generation", fixture[key])

    for result in load_json(PACK_PATH)["injected_failures"]:
        validate("result", result)


def test_every_declared_positive_and_negative_grade_is_a_canonical_result():
    for fixture in load_json(PACK_PATH)["fixtures"]:
        evaluations = fixture.get("expected_evaluation", {})
        if not evaluations:
            continue
        assert set(fixture["expected_execution_status"]) == {
            "summary_positive",
            "summary_negative",
            "response_positive",
            "response_negative",
        }
        for target in ("summary", "response"):
            grades = evaluations.get(target, {})
            for polarity in ("positive", "negative"):
                grade = grades[polarity]
                result = _evaluation_result(fixture, target, polarity, grade)
                assert result["status"] == fixture["expected_execution_status"][f"{target}_{polarity}"]
                assert result["data"]["verdict"] == grade["verdict"]
                assert result["review"]["required"] == (grade["verdict"] == "needs_review")


def test_published_hq27_scenarios_replay_through_shared_workflow_runner():
    component = FixtureComponent()

    async def replay(scenario):
        app = FastAPI()
        register_contract_routes(app, component)
        transport = httpx.ASGITransport(app=app)
        sent_operations = []
        sent_statuses = {}

        async with httpx.AsyncClient(transport=transport, base_url="http://hq27.test") as client:
            async def send(operation, request):
                sent_operations.append(operation)
                response = await client.post(
                    OPERATIONS[operation]["path"],
                    json=request,
                    headers={"x-mock-scenario": scenario["id"]},
                )
                sent_statuses[operation] = response.status_code
                return response

            result = await run_pack(scenario["input"], send)
        validate_final(scenario["input"], result["final"], records=result["records"])
        expected = scenario["expected"]
        assert result["final"] == scenario["final"]
        assert result["stage_statuses"] == scenario["stage_statuses"]
        assert result["http_status"] == expected["http_status"]
        assert result["route"] == expected["route"]
        if scenario["id"] == "success":
            assert result["final"]["status"] == "completed"
            assert result["final"]["error"] is None
            assert result["final"]["review"] == {"required": False, "reasons": []}
            assert set(result["stage_statuses"].values()) == {"completed"}
            for target in ("summary_evaluation", "response_evaluation"):
                assert result["final"]["data"][target]["verdict"] == "pass"
            assert result["route"] == "draft_ready_for_agent"
            assert result["http_status"] == 200
        if scenario["id"] == "correlation-mismatch":
            assert result["records"]["agent_summary"]["result"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
            assert result["final"]["status"] == "failed"
            assert result["final"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
            assert result["final"]["review"]["required"] is True
            assert result["stage_statuses"]["agent_summary"] == "failed"
            assert result["stage_statuses"]["summary_evaluation"] == "skipped"
            assert result["stage_statuses"]["response_evaluation"] == "completed"
            assert result["route"] == "review_technical_failure"
            assert result["http_status"] == 502
        if scenario["id"] == "malformed-transport":
            malformed_judge = scenario["stages"]["response_evaluation"]
            assert malformed_judge["operation"] == "response-evaluation"
            assert malformed_judge["transport_fault"] == "malformed-json"
            assert result["records"]["response_evaluation"]["result"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
            assert result["final"]["status"] == "failed"
            assert result["final"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
            assert result["final"]["data"]["stage_statuses"]["response_evaluation"] == "failed"
            assert result["final"]["data"]["stage_statuses"]["summary_evaluation"] == "completed"
            assert result["route"] == "review_technical_failure"
            assert result["http_status"] == 502

        expected_operations = [
            stage["operation"]
            for stage in scenario["stages"].values()
            if stage["request"] is not None
        ]
        assert sent_operations == expected_operations
        for stage_name, expected_stage in scenario["stages"].items():
            record = result["records"][stage_name]
            if expected_stage["request"] is None:
                assert record is None
                assert result["stage_statuses"][stage_name] == "skipped"
            else:
                expected_http = (
                    expected_stage["http_status"]
                    if expected_stage["transport_fault"] and expected_stage["http_status"] is not None
                    else http_status(expected_stage["normalized_result"])
                )
                assert sent_statuses[expected_stage["operation"]] == expected_http
                assert record["request"] == expected_stage["request"]
                assert record["result"] == expected_stage["normalized_result"]
                assert record["result"]["request_id"] == scenario["input"]["request_id"]
                assert record["result"]["support_ticket_id"] == scenario["input"]["ticket"]["support_ticket_id"]

    paths = sorted((FIXTURES / "scenarios").glob("*.json"))
    assert paths
    scenarios = {path.stem: load_json(path) for path in paths}
    assert {
        "success",
        "correlation-mismatch",
        "incomplete",
        "decision-refusal",
        "decision-timeout",
        "summary-grade",
        "response-grade",
        "judge-timeout",
        "malformed-transport",
    } <= scenarios.keys()
    for name in ("summary-grade", "response-grade", "judge-timeout"):
        assert scenarios[name]["stages"]["summary_evaluation"]["request"] is not None
        assert scenarios[name]["stages"]["response_evaluation"]["request"] is not None
    for scenario in scenarios.values():
        asyncio.run(replay(scenario))


def test_fixture_failure_envelopes_use_shared_status_policy():
    for result in load_json(PACK_PATH)["injected_failures"]:
        assert http_status(result) == POLICY["http_errors"][result["error"]["code"]]
        assert route(result) == "review_technical_failure"
