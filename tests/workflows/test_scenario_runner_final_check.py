"""The n8n Scenario Runner must judge webhook bodies the way HQ27's final.result schema does.

n8n has no JSON Schema library, so Compare With Expected Routes carries a hand-written structural
check. This runs that code with Node.js (offline) on every recorded webhook body and on mutated
copies, and requires the same verdict as backend.common.contract_v1.validate("final.result", ...).
Skipped when node is not installed.
"""

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.common import contract_v1

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parents[1] / "workflows" / "shopnest-hq05-scenario-runner.json"
RUN_LOG = HERE / "runs" / "mock-scenarios-run.json"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node to run the n8n Code node offline")

RUN_CHECK = """
const fs = require('fs');
const wf = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const code = wf.nodes.find(n => n.name === 'Compare With Expected Routes').parameters.jsCode;
const start = code.indexOf('// Structural check');
const end = code.indexOf('\\nconst rows = ');
const KEYS = ['decision', 'agent_summary', 'customer_response', 'summary_evaluation', 'response_evaluation'];
const finalProblems = new Function('KEYS', code.slice(start, end) + '\\nreturn finalProblems;')(KEYS);
const bodies = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(bodies.map(finalProblems)));
"""


def n8n_problems(bodies):
    out = subprocess.run([NODE, "-e", RUN_CHECK, str(RUNNER)], input=json.dumps(bodies), capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


def schema_ok(body):
    try:
        contract_v1.validate("final.result", body)
        return True
    except contract_v1.ContractViolation:
        return False


def recorded():
    return [run["result"] for run in json.loads(RUN_LOG.read_text(encoding="utf-8"))["scenarios"]]


def mutated():
    by_status = {}
    for body in recorded():
        by_status.setdefault(body["status"], body)
    ok, failed = by_status["completed"], by_status["failed"]
    cases = []

    def edit(base, fn):
        body = copy.deepcopy(base)
        fn(body)
        cases.append(body)

    edit(ok, lambda b: b["data"].update(decision={}))
    edit(ok, lambda b: b["data"].update(agent_summary={"artifact_id": b["data"]["agent_summary"]["artifact_id"]}))
    edit(ok, lambda b: b["data"].update(summary_evaluation={"artifact_id": b["data"]["summary_evaluation"]["artifact_id"]}))
    edit(ok, lambda b: b["data"]["decision"].update(issue_type="delivery_delay"))
    edit(ok, lambda b: b["data"]["decision"].update(extra=1))
    edit(ok, lambda b: b["data"]["customer_response"].update(kind="agent_summary"))
    edit(ok, lambda b: b["data"]["response_evaluation"]["scores"].update(grounding=1))
    edit(ok, lambda b: b["data"].update(extra=1))
    edit(ok, lambda b: b.update(extra=1))
    edit(ok, lambda b: b["data"]["stage_statuses"].update(decision="done"))
    edit(ok, lambda b: b["data"].update(mode="test"))
    edit(ok, lambda b: b.update(review={"required": True, "reasons": ["x"]}))
    edit(ok, lambda b: b.update(schema_version="result.v2"))
    edit(failed, lambda b: b["error"].update(code="provider_timeout"))
    edit(failed, lambda b: b.update(error=None))
    edit(failed, lambda b: b["data"]["stage_statuses"].update(decision="completed"))
    return cases


def test_n8n_runner_accepts_every_recorded_body():
    bodies = recorded()
    assert all(schema_ok(b) for b in bodies)
    assert n8n_problems(bodies) == [[] for _ in bodies]


def test_n8n_runner_rejects_what_the_final_schema_rejects():
    bodies = mutated()
    problems = n8n_problems(bodies)
    for body, found in zip(bodies, problems):
        assert not schema_ok(body), body
        assert found, body
