"""Offline checks on the exported n8n workflows (no n8n, no network, no keys)."""

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / "workflows"
ORCHESTRATOR = WORKFLOWS / "shopnest-ws2-orchestrator.json"
MOCK = WORKFLOWS / "shopnest-ws1-ws3-mock-endpoints.json"
RUNNER = WORKFLOWS / "shopnest-hq05-scenario-runner.json"
SCENARIOS = Path(__file__).resolve().parent / "scenarios.json"

OPERATIONS = {
    "decision": "/v1/decisions",
    "agent_summary": "/v1/summaries",
    "customer_response": "/v1/customer-responses",
    "summary_evaluation": "/v1/evaluations/summary",
    "response_evaluation": "/v1/evaluations/response",
}
ROUTES = [
    "draft_ready_for_agent",
    "review_incomplete_ticket",
    "review_decision_flagged",
    "review_quality_flagged",
    "review_stage_failure",
    "review_other",
    "rejected_invalid_input",
    "agent_handling_required",
    "dependency_timeout",
    "dependency_unavailable",
    "invalid_upstream_output",
]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def nodes_by_name(wf: dict) -> dict:
    return {n["name"]: n for n in wf["nodes"]}


def config(wf: dict) -> dict:
    assignment = nodes_by_name(wf)["Pipeline Config"]["parameters"]["assignments"]["assignments"][0]
    return json.loads(assignment["value"])


@pytest.mark.parametrize("path", [ORCHESTRATOR, MOCK, RUNNER])
def test_export_is_sanitized(path):
    wf = load(path)
    text = path.read_text(encoding="utf-8")
    assert wf["active"] is False and wf["pinData"] == {}
    assert "id" not in wf and "shared" not in wf and "versionId" not in wf
    assert not any(n.get("credentials") for n in wf["nodes"])
    for secret_marker in ("Bearer ", "apiKey", "api_key", "password", "TYPESAFE_API_KEY=", "OPENAI_API_KEY="):
        assert secret_marker not in text


def test_orchestrator_defaults_to_mock_and_names_every_live_endpoint():
    cfg = config(load(ORCHESTRATOR))
    assert cfg["mode"] == "mock"
    assert cfg["mock_base_url"].endswith("/webhook/shopnest-mock")
    assert set(cfg["live_base_urls"]) == set(OPERATIONS)
    # Judges stay on the mock until HQ07/HQ08 publish their endpoints; the workflow flags this.
    assert cfg["live_stage_sources"] == {
        "decision": "live",
        "agent_summary": "live",
        "customer_response": "live",
        "summary_evaluation": "mock",
        "response_evaluation": "mock",
    }


def test_each_stage_has_its_own_http_call_with_error_output_and_check():
    wf = load(ORCHESTRATOR)
    nodes = nodes_by_name(wf)
    for stage, path in OPERATIONS.items():
        http = nodes[f"POST {path}"]
        assert http["type"] == "n8n-nodes-base.httpRequest"
        assert http["onError"] == "continueErrorOutput"
        assert http["retryOnFail"] is True and http["maxTries"] == 2
        response = http["parameters"]["options"]["response"]["response"]
        assert response == {"fullResponse": True, "neverError": True, "responseFormat": "text"}
        outs = wf["connections"][http["name"]]["main"]
        assert len(outs) == 2, f"{http['name']} needs a success and an error output"
        targets = {c["node"] for branch in outs for c in branch}
        assert len(targets) == 1 and next(iter(targets)).startswith("Check ")


def test_outcome_switch_has_a_lane_for_every_route():
    wf = load(ORCHESTRATOR)
    switch = nodes_by_name(wf)["Route by Outcome"]
    keys = [rule["outputKey"] for rule in switch["parameters"]["rules"]["values"]]
    assert keys == ROUTES
    assert switch["parameters"]["options"]["fallbackOutput"] == "extra"
    lanes = wf["connections"]["Route by Outcome"]["main"]
    assert len(lanes) == len(ROUTES) + 1 and all(lanes)


def test_mock_endpoints_cover_all_five_operations():
    wf = load(MOCK)
    paths = {n["parameters"]["path"] for n in wf["nodes"] if n["type"] == "n8n-nodes-base.webhook"}
    assert paths == {"shopnest-mock" + p for p in OPERATIONS.values()}


def test_scenario_pack_covers_every_route_and_the_mandatory_cases():
    pack = load(SCENARIOS)
    routes = {s["expect"]["route"] for s in pack["scenarios"]}
    # review_decision_flagged and review_other only occur with live providers / stubbed live stages.
    assert set(ROUTES) - routes == {"review_decision_flagged", "review_other"}
    scenarios = {s["input"].get("mock_scenario") for s in pack["scenarios"]}
    for required in ("success", "incomplete_ticket", "summary_judge_low", "response_judge_critical", "decision_refused",
                     "decision_transport_timeout", "response_judge_timeout", "summary_malformed_json", "decision_id_mismatch"):
        assert required in scenarios
