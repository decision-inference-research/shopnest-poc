"""The mock endpoints must accept and reject the same requests as the real WS1 host.

Runs the mock workflow's Build Mock Result code with Node.js (offline: no n8n, no network) and
compares every answer with WS1's own pydantic request models. Skipped when node is not installed.
"""

import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.common.contracts import GenerationRequest, OperationRequest, Result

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

GOOD = {"schema_version": "request.v1", "request_id": "r1", "ticket": {"schema_version": "ticket.v1", "support_ticket_id": "T1", "support_ticket_desc": "Box arrived crushed."}}
DECISION = {
    "schema_version": "decision.v1", "provider": {"id": "typesafe-jev", "version": "jev-1.13.0"},
    "issue_type": "damaged_or_defective", "customer_intent": "replacement", "next_action": "initiate_return_or_replacement",
    "needs_clarification": False, "missing_information": [], "uncertainty_reasons": [],
}


def request(**top):
    body = copy.deepcopy(GOOD)
    body.update(top)
    return body


def ticket(**fields):
    body = copy.deepcopy(GOOD)
    body["ticket"].update(fields)
    return body


def decision(drop=None, **fields):
    d = copy.deepcopy(DECISION)
    d.update(fields)
    if drop:
        d.pop(drop)
    return request(decision=d)


def run_mock(cases):
    out = subprocess.run([NODE, "-e", RUN_MOCK, str(MOCK)], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


WS1_CASES = [
    ("/v1/decisions", GOOD),
    ("/v1/decisions", {"schema_version": "request.v1", "request_id": "r1"}),
    ("/v1/decisions", request(schema_version="request.v2")),
    ("/v1/decisions", request(request_id=" ")),
    ("/v1/decisions", request(extra="ignored")),
    ("/v1/decisions", ticket(support_ticket_desc="   ")),
    ("/v1/decisions", ticket(support_ticket_id=42)),
    ("/v1/decisions", ticket(schema_version="ticket.v2")),
    ("/v1/decisions", ticket(extra="ignored")),
    ("/v1/decisions", [GOOD]),
    ("/v1/summaries", GOOD),
    ("/v1/summaries", request(decision=None)),
    ("/v1/summaries", decision()),
    ("/v1/summaries", decision(drop="schema_version")),
    ("/v1/summaries", decision(drop="next_action")),
    ("/v1/summaries", decision(issue_type="approved_refund")),
    ("/v1/summaries", decision(needs_clarification="false")),
    ("/v1/summaries", decision(missing_information=[" "])),
    ("/v1/summaries", decision(provider={"id": "x", "version": "y", "extra": 1})),
    ("/v1/customer-responses", decision(confidence=0.9)),
    ("/v1/customer-responses", request(decision={"status": "completed", "data": DECISION})),
    ("/v1/customer-responses", ticket(support_ticket_desc=None)),
]


def test_mock_accepts_and_rejects_what_ws1_does():
    for (path, body), answer in zip(WS1_CASES, run_mock(WS1_CASES)):
        model = OperationRequest if path == "/v1/decisions" else GenerationRequest
        try:
            model.model_validate(body)
            want = 200
        except ValidationError:
            want = 422
        assert answer["http_status"] == want, (path, body, answer["body_json"])
        if want == 422:
            envelope = answer["body_json"]
            Result.model_validate(envelope)  # WS1's own failure-envelope rules
            assert envelope["status"] == "failed" and envelope["error"]["code"] == "invalid_request"
            assert envelope["review"] == {"required": True, "reasons": ["invalid_request"]}


def test_mock_judges_require_the_artifact_they_grade():
    # WS3 has not published a request contract; the mocks expect what n8n sends.
    summary = run_mock([("/v1/summaries", decision())])[0]["body_json"]["data"]
    cases = [
        ("/v1/evaluations/summary", request(decision=DECISION, artifact=summary), 200),
        ("/v1/evaluations/summary", request(decision=DECISION), 422),
        ("/v1/evaluations/summary", request(decision=DECISION, artifact=None), 422),
        ("/v1/evaluations/response", request(decision=DECISION, artifact=summary), 422),
        ("/v1/evaluations/summary", request(decision=DECISION, artifact={**summary, "source_ticket_id": "T2"}), 422),
        ("/v1/evaluations/summary", request(decision=DECISION, artifact={**summary, "extra": 1}), 422),
        ("/v1/evaluations/summary", request(decision={**DECISION, "next_action": "refund_now"}, artifact=summary), 422),
    ]
    answers = run_mock([(path, body) for path, body, _ in cases])
    assert [a["http_status"] for a in answers] == [want for _, _, want in cases]


def test_an_unknown_mock_scenario_gets_a_result_v1_failure():
    # Direct mock callers get the same kind of body as from WS1, never a bare {"detail": ...}.
    answer = run_mock([("/v1/decisions", GOOD, {"x-mock-scenario": "no_such_scenario"})])[0]
    assert answer["http_status"] == 400
    envelope = Result.model_validate(answer["body_json"])
    assert (envelope.status, envelope.error.code, envelope.request_id) == ("failed", "unknown_mock_scenario", "r1")
