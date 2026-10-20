"""Offline checks on the exported n8n workflows (no n8n, no network, no keys)."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from backend.common import contract_v1
from backend.common.contracts import CUSTOMER_INTENTS, ISSUE_TYPES, NEXT_ACTIONS, Decision, Generation

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / "workflows"
ORCHESTRATOR = WORKFLOWS / "shopnest-ws2-orchestrator.json"
MOCK = WORKFLOWS / "shopnest-ws1-ws3-mock-endpoints.json"
RUNNER = WORKFLOWS / "shopnest-hq05-scenario-runner.json"
SCENARIOS = Path(__file__).resolve().parent / "scenarios.json"
RUN_LOG = Path(__file__).resolve().parent / "runs" / "mock-scenarios-run.json"

PUBLIC_WEBHOOK = "Ticket Intake (Webhook)"
LIVE_WEBHOOK = "Live Ticket Intake (Header Auth)"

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


def code(wf: dict, node: str) -> str:
    return nodes_by_name(wf)[node]["parameters"]["jsCode"]


def embedded(js: str, const: str):
    """Value of a one-line `const NAME = <json>;` in a Code node."""
    prefix = f"const {const} = "
    line = next(line for line in js.splitlines() if line.startswith(prefix))
    return json.loads(line[len(prefix):].rstrip(";"))


@pytest.mark.parametrize("path", [ORCHESTRATOR, MOCK, RUNNER])
def test_export_is_sanitized(path):
    wf = load(path)
    text = path.read_text(encoding="utf-8")
    assert wf["active"] is False and wf["pinData"] == {}
    assert "id" not in wf and "shared" not in wf and "versionId" not in wf
    # The only credential is the live webhook's Header Auth reference: an id and a name, no secret.
    creds = {n["name"]: n["credentials"] for n in wf["nodes"] if n.get("credentials")}
    assert creds == ({LIVE_WEBHOOK: {"httpHeaderAuth": {"id": "ShopNestLiveKey1", "name": "ShopNest live intake key"}}}
                     if path == ORCHESTRATOR else {})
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


def test_live_mode_needs_the_authenticated_live_webhook():
    wf = load(ORCHESTRATOR)
    nodes = nodes_by_name(wf)
    webhooks = {n["name"]: n["parameters"] for n in wf["nodes"] if n["type"] == "n8n-nodes-base.webhook"}
    assert set(webhooks) == {PUBLIC_WEBHOOK, LIVE_WEBHOOK}
    public, live = webhooks[PUBLIC_WEBHOOK], webhooks[LIVE_WEBHOOK]
    assert public["path"] == "shopnest/tickets" and public.get("authentication", "none") == "none"
    assert live["path"] == "shopnest/tickets-live" and live["authentication"] == "headerAuth"
    assert public["responseMode"] == live["responseMode"] == "responseNode"
    for name in (PUBLIC_WEBHOOK, LIVE_WEBHOOK):
        assert wf["connections"][name]["main"] == [[{"node": "Pipeline Config", "type": "main", "index": 0}]]
    # The intake asks n8n which trigger ran; it never trusts a header or body field for this.
    assert "$('" + LIVE_WEBHOOK + "').isExecuted" in code(wf, "Validate & Normalize Intake")
    assert nodes[LIVE_WEBHOOK]["webhookId"] != nodes[PUBLIC_WEBHOOK]["webhookId"]


def test_no_automatic_retries_per_hq27_policy():
    assert contract_v1.POLICY["automatic_retries"] == 0
    assert config(load(ORCHESTRATOR))["retry_policy"].startswith("No automatic retries")


def test_intake_enforces_the_hq27_ticket_length_limit():
    # An overlong ticket is rejected at intake (400 rejected_invalid_input, MOCK-28), not by a stage.
    limit = embedded(code(load(ORCHESTRATOR), "Validate & Normalize Intake"), "MAX_TICKET_CHARACTERS")
    assert limit == contract_v1.POLICY["max_ticket_characters"]


def test_live_timeouts_are_outer_ceilings_over_the_hq27_deadlines():
    # n8n's live timeouts are caller-side transport ceilings. Each stays above the shared host's
    # operation deadline with headroom, so the host's own 504 PROVIDER_TIMEOUT reply reaches n8n first.
    live = config(load(ORCHESTRATOR))["live_timeouts_ms"]
    deadlines = contract_v1.POLICY["operation_deadline_seconds"]
    for stage, operation in contract_v1.STAGE_OPERATIONS.items():
        assert live[stage] >= deadlines[operation] * 1000 + 5000, stage


def test_mock_url_overrides_only_reach_allowlisted_local_urls():
    # Request-supplied stage URLs are a mock-mode test hook; anything off this list is rejected (SSRF guard).
    allow = config(load(ORCHESTRATOR))["mock_base_url_override_allowlist"]
    assert allow and all(urlsplit(u).hostname == "127.0.0.1" for u in allow)
    pack = load(SCENARIOS)
    rejected = 0
    for s in pack["scenarios"]:
        for url in (s["input"].get("mock_base_url_overrides") or {}).values():
            accepted = s["expect"]["route"] != "rejected_invalid_input"
            assert (url.rstrip("/") in allow) == accepted, s["id"]
            rejected += not accepted
    assert rejected, "the pack needs a case with an override that must be rejected"


def test_decision_labels_match_the_ws1_contract():
    want = {"issue_type": sorted(ISSUE_TYPES), "customer_intent": sorted(CUSTOMER_INTENTS), "next_action": sorted(NEXT_ACTIONS)}
    for labels in (config(load(ORCHESTRATOR))["decision_labels"], embedded(code(load(MOCK), "Build Mock Result"), "LABELS")):
        assert {k: sorted(v) for k, v in labels.items()} == want


def test_intake_accepts_exactly_the_mock_behaviours():
    # An unknown mock_scenario is rejected at intake, so the two lists must not drift.
    names = re.findall(r"case '([a-z0-9_]+)':", code(load(MOCK), "Build Mock Result"))
    assert embedded(code(load(ORCHESTRATOR), "Validate & Normalize Intake"), "MOCK_SCENARIOS") == names


def test_webhook_body_is_the_hq27_final_result():
    # Every recorded webhook body is HQ27's final.result: result.v1 with the section 4 workflow map as data
    # (kept on failed/refused finals too), validated with the shared contract schema.
    runs = load(RUN_LOG)["scenarios"]
    assert len(runs) == len(load(SCENARIOS)["scenarios"])
    for run in runs:
        body = run["result"]
        assert set(body) == {"schema_version", "request_id", "support_ticket_id", "status", "data", "error", "review"}
        assert body["schema_version"] == "result.v1"
        data = body["data"]
        assert set(data) == set(OPERATIONS) | {"stage_statuses", "mode"}, run["scenario"]
        assert set(data["stage_statuses"]) == set(OPERATIONS)
        assert set(data["stage_statuses"].values()) <= {"completed", "needs_review", "failed", "refused", "skipped"}
        assert data["mode"] in ("mock", "live")
        assert (body["error"] is None) == (body["status"] in ("completed", "needs_review"))
        assert body["review"]["required"] == (body["status"] != "completed")
        if data["decision"]:
            Decision.model_validate(data["decision"])
        for kind in ("agent_summary", "customer_response"):
            if data[kind]:
                Generation.model_validate(data[kind])
        contract_v1.validate("final.result", body)


def test_runner_embeds_the_scenario_pack_verbatim():
    # The n8n runner cannot read repo files; tests/workflows/sync_runner_pack.py writes its copy.
    assert embedded(code(load(RUNNER), "Load Scenario Pack"), "PACK") == load(SCENARIOS), (
        "runner export is stale: run python3 tests/workflows/sync_runner_pack.py"
    )


def test_each_stage_has_its_own_http_call_with_error_output_and_check():
    wf = load(ORCHESTRATOR)
    nodes = nodes_by_name(wf)
    for stage, path in OPERATIONS.items():
        http = nodes[f"POST {path}"]
        assert http["type"] == "n8n-nodes-base.httpRequest"
        assert http["onError"] == "continueErrorOutput"
        # contracts/v1/policy.json automatic_retries: 0, so n8n retries no stage call.
        assert not http.get("retryOnFail") and "maxTries" not in http
        response = http["parameters"]["options"]["response"]["response"]
        assert response == {"fullResponse": True, "neverError": True, "responseFormat": "text"}
        assert f"($json.request_faults || {{}}).{stage})" in http["parameters"]["jsonBody"]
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
    # review_other is reachable for mock-served stages in live mode, not this mock-only pack.
    assert routes == set(ROUTES) - {"review_other"}
    scenarios = {s["input"].get("mock_scenario") for s in pack["scenarios"]}
    for required in ("success", "incomplete_ticket", "summary_judge_low", "response_judge_critical", "decision_refused",
                     "decision_transport_timeout", "response_judge_timeout", "summary_malformed_json", "decision_id_mismatch",
                     "decision_flagged", "summary_judge_other_reason"):
        assert required in scenarios
    # Malformed outbound requests: every fault the pack uses is defined in the orchestrator.
    faults = {s["input"]["mock_request_fault"] for s in pack["scenarios"] if "mock_request_fault" in s["input"]}
    assert faults == {"summary_request_missing_ticket_desc", "response_judge_request_null_artifact"}
    normalizer = code(load(ORCHESTRATOR), "Validate & Normalize Intake")
    assert all(f"  {fault}: {{ stage: " in normalizer for fault in faults)
    # An unknown mock_scenario is caller error: rejected at intake before any stage is called.
    known = set(embedded(normalizer, "MOCK_SCENARIOS")) | {None}
    unknown = [s for s in pack["scenarios"] if s["input"].get("mock_scenario") not in known]
    assert unknown and all(s["expect"]["route"] == "rejected_invalid_input" for s in unknown)
