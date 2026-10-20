"""The mock endpoints must answer like the shared HQ27 host and serve canonical results.

Runs the mock workflow's Build Mock Result code with Node.js (offline: no n8n, no network) and
compares every answer with HQ27's own contract code (backend/common/contract_v1.py): the request
check, the error code and fixed message the host returns, and validate_result for every fixture the
mock serves. Skipped when node is not installed.
"""

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.common import contract_v1

MOCK = Path(__file__).resolve().parents[2] / "workflows" / "shopnest-ws1-ws3-mock-endpoints.json"
NODE = shutil.which("node")
RUN_MOCK = """
const fs = require('fs');
const wf = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const mock = new Function('$json', wf.nodes.find(n => n.name === 'Build Mock Result').parameters.jsCode);
const probes = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(probes.map(p => mock({ body: p[1], headers: p[2] || {}, webhookUrl: 'http://n8n/webhook/shopnest-mock' + p[0] }).json)));
"""
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node to run the n8n Code node offline")

PATHS = {
    "decisions": "/v1/decisions",
    "summaries": "/v1/summaries",
    "customer-responses": "/v1/customer-responses",
    "summary-evaluation": "/v1/evaluations/summary",
    "response-evaluation": "/v1/evaluations/response",
}
TICKET = {"schema_version": "ticket.v1", "support_ticket_id": "T1", "support_ticket_desc": "Box arrived crushed."}
GOOD = {"schema_version": "request.v1", "request_id": "r1", "ticket": TICKET}
DECISION = {
    "schema_version": "decision.v1", "provider": {"id": "typesafe-jev", "version": "jev-1.13.0"},
    "issue_type": "damaged_item", "customer_intent": "replacement_request", "next_action": "route_to_agent",
    "needs_clarification": False, "missing_information": [], "uncertainty_reasons": [],
}


def run_mock(cases):
    out = subprocess.run([NODE, "-e", RUN_MOCK, str(MOCK)], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


def with_(base, **top):
    body = copy.deepcopy(base)
    body.update(top)
    return body


def ticket(**fields):
    return with_(GOOD, ticket={**TICKET, **fields})


def decision(drop=None, **fields):
    d = {**DECISION, **fields}
    if drop:
        d.pop(drop)
    return with_(GOOD, decision=d)


def artifact_for(kind, **fields):
    return {
        "schema_version": "generation.v1", "artifact_id": f"{kind}:T1:r1", "kind": kind, "text": "Customer reports a crushed box.",
        "generator": {"id": "mock", "version": "v"}, "prompt_version": "p.v1", "source_ticket_id": "T1", "unknowns": [], **fields,
    }


def judge(kind, **artifact_fields):
    return with_(GOOD, decision=DECISION, artifact=artifact_for(kind, **artifact_fields))


CASES = [
    ("decisions", GOOD),
    ("decisions", with_(GOOD, extra="not allowed")),
    ("decisions", with_(GOOD, decision=DECISION)),
    ("decisions", {"schema_version": "request.v1", "request_id": "r1"}),
    ("decisions", with_(GOOD, schema_version="request.v2")),
    ("decisions", with_(GOOD, request_id=" ")),
    ("decisions", ticket(support_ticket_desc="   ")),
    ("decisions", ticket(support_ticket_desc="x" * 16384)),
    ("decisions", ticket(support_ticket_desc="x" * 16385)),
    ("decisions", ticket(support_ticket_id=42)),
    ("decisions", ticket(schema_version="ticket.v2")),
    ("decisions", ticket(extra="not allowed")),
    ("decisions", [GOOD]),
    ("summaries", GOOD),
    ("summaries", with_(GOOD, decision=None)),
    ("summaries", decision()),
    ("summaries", decision(drop="schema_version")),
    ("summaries", decision(schema_version="decision.v2")),
    ("summaries", decision(drop="next_action")),
    ("summaries", decision(issue_type="delivery_delay")),
    ("summaries", decision(next_action="escalate_to_specialist")),
    ("summaries", decision(needs_clarification="false")),
    ("summaries", decision(missing_information=[" "])),
    ("summaries", decision(provider={"id": "x", "version": "y", "extra": 1})),
    ("customer-responses", decision(confidence=0.9)),
    ("customer-responses", with_(GOOD, decision={"status": "completed", "data": DECISION})),
    ("customer-responses", with_(decision(), artifact=artifact_for("customer_response"))),
    ("summary-evaluation", judge("agent_summary")),
    ("summary-evaluation", with_(GOOD, artifact=artifact_for("agent_summary"))),
    ("summary-evaluation", with_(GOOD, decision=DECISION)),
    ("summary-evaluation", with_(GOOD, decision=DECISION, artifact=None)),
    ("response-evaluation", judge("agent_summary")),
    ("response-evaluation", judge("customer_response")),
    ("response-evaluation", judge("customer_response", schema_version="generation.v2")),
    ("response-evaluation", judge("customer_response", extra=1)),
    ("summary-evaluation", judge("agent_summary", source_ticket_id="T2")),
]


def hq27_answer(operation, body):
    """The HQ27 host's verdict on a request: None when accepted, else the failure code it returns."""
    try:
        contract_v1.validate_request(operation, body)
        return None
    except contract_v1.ContractViolation:
        return "UNSUPPORTED_VERSION" if contract_v1.unsupported_version(body) else "INVALID_INPUT"


def test_mock_accepts_and_rejects_what_the_hq27_host_does():
    answers = run_mock([(PATHS[op], body) for op, body in CASES])
    for (op, body), answer in zip(CASES, answers):
        code = hq27_answer(op, body)
        if code is None:
            assert answer["http_status"] == 200, (op, body, answer["body_json"])
            continue
        # Same status, envelope, fixed message and IDs as contract_http's 400 reply.
        assert answer["http_status"] == 400, (op, body, answer["body_json"])
        assert answer["body_json"] == contract_v1.failure(body, code), (op, body)


def mock_scenarios():
    js = json.loads(MOCK.read_text(encoding="utf-8"))
    code = next(n for n in js["nodes"] if n["name"] == "Build Mock Result")["parameters"]["jsCode"]
    return re.findall(r"case '([a-z0-9_]+)':", code)


# Scenarios that inject a fault on purpose: the reply breaks the contract (or the transport), and the
# orchestrator must turn it into a typed failure or review. Every other reply must be canonical.
FAULTS = {
    "decision_transport_timeout": {"decisions"},
    "decision_schema_invalid": {"decisions"},
    "decision_id_mismatch": {"decisions"},
    "summary_malformed_json": {"summaries"},
    "summary_judge_no_body": {"summary-evaluation"},
    "response_judge_timeout": {"response-evaluation"},
    "judge_verdict_conflict": {"summary-evaluation"},
    "judge_artifact_mismatch": {"response-evaluation"},
    "decision_review_lost": {"decisions"},
    "summary_judge_other_reason": {"summary-evaluation"},
}


@pytest.mark.parametrize("decision_data", [DECISION, {**DECISION, "uncertainty_reasons": ["borderline"]}], ids=["clean", "needs-review"])
def test_every_mock_reply_is_canonical_hq27(decision_data):
    requests = {
        "decisions": GOOD,
        "summaries": with_(GOOD, decision=decision_data),
        "customer-responses": with_(GOOD, decision=decision_data),
        "summary-evaluation": with_(GOOD, decision=decision_data, artifact=artifact_for("agent_summary")),
        "response-evaluation": with_(GOOD, decision=decision_data, artifact=artifact_for("customer_response")),
    }
    probes = [(s, op) for s in mock_scenarios() for op in PATHS]
    answers = run_mock([(PATHS[op], requests[op], {"x-mock-scenario": s}) for s, op in probes])
    checked = 0
    for (s, op), answer in zip(probes, answers):
        if op in FAULTS.get(s, ()):
            continue
        result = answer["body_json"]
        contract_v1.validate_result(op, requests[op], result)
        assert answer["http_status"] == contract_v1.http_status(result), (s, op)
        checked += 1
    assert checked >= len(probes) - sum(len(v) for v in FAULTS.values())


def test_faults_really_break_the_contract():
    # Keeps FAULTS honest: a scenario listed there must not quietly become a canonical reply.
    requests = {"decisions": GOOD, "summaries": decision(), "summary-evaluation": judge("agent_summary"), "response-evaluation": judge("customer_response")}
    probes = [(s, op) for s, ops in FAULTS.items() for op in ops]
    for (s, op), answer in zip(probes, run_mock([(PATHS[op], requests[op], {"x-mock-scenario": s}) for s, op in probes])):
        result = answer["body_json"]
        if answer["respond_kind"] != "json" or answer["delay_seconds"]:
            continue  # malformed bytes, no body, or a reply after the stage timeout
        with pytest.raises(contract_v1.ContractViolation):
            contract_v1.validate_result(op, requests[op], result)


def test_an_unknown_mock_scenario_gets_an_hq27_failure():
    # Direct mock callers get the same kind of body as from the HQ27 host, never a bare {"detail": ...}.
    answer = run_mock([("/v1/decisions", GOOD, {"x-mock-scenario": "no_such_scenario"})])[0]
    assert answer["http_status"] == 400
    contract_v1.validate("result", answer["body_json"])
    assert answer["body_json"]["error"]["code"] == "INVALID_INPUT"
    assert answer["body_json"]["request_id"] == "r1"
