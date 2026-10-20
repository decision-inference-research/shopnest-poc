"""Run the exported stage checks offline against valid and malformed contract replies."""

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / "workflows" / "shopnest-ws2-orchestrator.json"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node to run the n8n Code node offline")

RUN_CHECKS = r"""
const fs = require('fs');
const wf = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const inputs = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = inputs.map(input => {
  const code = wf.nodes.find(n => n.name === input.node).parameters.jsCode;
  const lookup = () => ({item: {json: input.context}, first: () => ({json: input.context})});
  return new Function('$json', '$', code)(input.response, lookup).json.stages[input.stage];
});
process.stdout.write(JSON.stringify(out));
"""

RUN_INTAKE = r"""
const fs = require('fs');
const wf = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const code = wf.nodes.find(n => n.name === 'Validate & Normalize Intake').parameters.jsCode;
const inputs = JSON.parse(fs.readFileSync(0, 'utf8'));
const $ = () => ({isExecuted: false});
process.stdout.write(JSON.stringify(inputs.map(json => new Function('$json', '$', '$execution', code)(json, $, {id: '1'}).json)));
"""

STAGES = {
    "decision": ("Check Decision Result", {"schema_version": "decision.v1", "provider": {"id": "p", "version": "1"}, "issue_type": "other", "customer_intent": "other", "next_action": "route_to_agent", "needs_clarification": False, "missing_information": [], "uncertainty_reasons": []}),
    "agent_summary": ("Check Summary Result", {"schema_version": "generation.v1", "artifact_id": "a1", "kind": "agent_summary", "text": "Summary", "generator": {"id": "g", "version": "1"}, "prompt_version": "1", "source_ticket_id": "t1", "unknowns": []}),
    "customer_response": ("Check Response Result", {"schema_version": "generation.v1", "artifact_id": "a2", "kind": "customer_response", "text": "Reply", "generator": {"id": "g", "version": "1"}, "prompt_version": "1", "source_ticket_id": "t1", "unknowns": []}),
    "summary_evaluation": ("Check Summary Evaluation", {"schema_version": "evaluation.v1", "artifact_id": "a1", "target": "agent_summary", "rubric_version": "1", "judge": {"id": "j", "version": "1"}, "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4}, "critical_flags": [], "rationale": "Good", "verdict": "pass"}),
    "response_evaluation": ("Check Response Evaluation", {"schema_version": "evaluation.v1", "artifact_id": "a2", "target": "customer_response", "rubric_version": "1", "judge": {"id": "j", "version": "1"}, "scores": {"grounding": 4, "empathy": 4, "clarity": 4, "next_step": 4}, "critical_flags": [], "rationale": "Good", "verdict": "pass"}),
}


def context(stage):
    stages = {
        "decision": {"data": STAGES["decision"][1]},
        "agent_summary": {"data": STAGES["agent_summary"][1]},
        "customer_response": {"data": STAGES["customer_response"][1]},
    }
    return {
        "request": {"request_id": "req1", "ticket": {"support_ticket_id": "t1"}},
        "stage_sources": {name: "mock" for name in STAGES},
        "stages": stages,
        "labels": {"issue_type": ["other"], "customer_intent": ["other"], "next_action": ["route_to_agent"]},
        "run": {"mode": "mock"},
        "endpoints": {name: "http://mock/" + name for name in STAGES},
    }


def run_checks(cases):
    result = subprocess.run(
        [NODE, "-e", RUN_CHECKS, str(WORKFLOW)], input=json.dumps(cases),
        capture_output=True, text=True, check=True, timeout=60,
    )
    return json.loads(result.stdout)


def test_public_webhook_cannot_select_live_mode():
    payload = {"support_ticket_id": "t1", "support_ticket_desc": "Ticket"}
    cases = [
        {"headers": {}, "body": {**payload, "mode": "live"}, "config": {"mode": "live"}},
        {"headers": {}, "body": payload, "config": {"mode": "live"}},
    ]
    result = subprocess.run(
        [NODE, "-e", RUN_INTAKE, str(WORKFLOW)], input=json.dumps(cases),
        capture_output=True, text=True, check=True, timeout=60,
    )
    rejected, configured_live = json.loads(result.stdout)
    assert rejected["ok"] is False and rejected["intake_error"]["code"] == "INVALID_INPUT"
    assert rejected["run"]["mode"] == "mock"
    assert configured_live["ok"] is True and configured_live["run"]["mode"] == "mock"


def make_case(stage):
    node, data = STAGES[stage]
    return {
        "stage": stage,
        "node": node,
        "context": context(stage),
        "response": {"statusCode": 200, "body": {"schema_version": "result.v1", "request_id": "req1", "support_ticket_id": "t1", "status": "completed", "data": copy.deepcopy(data), "error": None, "review": {"required": False, "reasons": []}}},
    }


def test_all_five_stage_checks_reject_review_flag_loss_and_open_contracts():
    cases = []
    for stage in STAGES:
        valid = make_case(stage)
        cases.append(valid)
        lost_signal = copy.deepcopy(valid)
        lost_signal["response"]["body"]["review"] = {"required": True, "reasons": ["lost"]}
        cases.append(lost_signal)
        required_without_reasons = copy.deepcopy(valid)
        required_without_reasons["response"]["body"]["review"]["required"] = True
        cases.append(required_without_reasons)
        extra_data = copy.deepcopy(valid)
        extra_data["response"]["body"]["data"]["unexpected"] = True
        cases.append(extra_data)
        extra_envelope = copy.deepcopy(valid)
        extra_envelope["response"]["body"]["unexpected"] = True
        cases.append(extra_envelope)

    results = run_checks(cases)
    for i in range(0, len(results), 5):
        assert results[i]["status"] == "completed"
        for rejected in results[i + 1:i + 5]:
            assert rejected["status"] == "failed", (cases[i]["stage"], rejected)
            assert rejected["result"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"


@pytest.mark.parametrize("stage", ["summary_evaluation", "response_evaluation"])
def test_evaluation_checks_accept_review_required_completion_and_reject_mismatches(stage):
    valid = make_case(stage)
    valid_data = valid["response"]["body"]["data"]
    valid_data["scores"][next(iter(valid_data["scores"]))] = 2
    valid_data["verdict"] = "needs_review"
    valid["response"]["body"]["review"] = {
        "required": True,
        "reasons": ["Low score requires review."],
    }

    score_verdict_mismatch = copy.deepcopy(valid)
    score_verdict_mismatch["response"]["body"]["data"]["verdict"] = "pass"
    score_verdict_mismatch["response"]["body"]["review"] = {"required": False, "reasons": []}

    review_verdict_mismatch = copy.deepcopy(valid)
    review_verdict_mismatch["response"]["body"]["review"] = {"required": False, "reasons": []}

    results = run_checks([valid, score_verdict_mismatch, review_verdict_mismatch])
    assert results[0]["status"] == "completed"
    assert results[0]["verdict"] == "needs_review"
    assert results[0]["result"]["review"]["required"] is True
    for rejected in results[1:]:
        assert rejected["status"] == "failed", (stage, rejected)
        assert rejected["result"]["error"]["code"] == "INVALID_PROVIDER_OUTPUT"
