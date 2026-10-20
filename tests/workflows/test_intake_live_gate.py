"""A public webhook caller can never switch the orchestrator to paid live calls (HQ32 review).

Runs the orchestrator's Validate & Normalize Intake Code node with Node.js (offline), with the
n8n globals it reads stubbed: which trigger ran, the Pipeline Config output and the execution id.
Skipped when node is not installed.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ORCHESTRATOR = Path(__file__).resolve().parents[2] / "workflows" / "shopnest-ws2-orchestrator.json"
LIVE_WEBHOOK = "Live Ticket Intake (Header Auth)"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node to run the n8n Code node offline")

RUN_INTAKE = """
const fs = require('fs');
const wf = JSON.parse(fs.readFileSync(process.argv[1], 'utf8'));
const nodes = Object.fromEntries(wf.nodes.map(n => [n.name, n]));
const code = nodes['Validate & Normalize Intake'].parameters.jsCode;
const config = JSON.parse(nodes['Pipeline Config'].parameters.assignments.assignments[0].value);
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = cases.map(c => {
  const cfg = Object.assign({}, config, c.config || {});
  const $json = Object.assign({ config: cfg }, c.item);
  const $ = name => ({ isExecuted: name === c.trigger });
  return new Function('$json', '$', '$execution', code)($json, $, { id: '1' }).json;
});
process.stdout.write(JSON.stringify(out));
"""

TICKET = {"support_ticket_id": "1", "support_ticket_desc": "Order SNX-4421 has not arrived."}
HEADERS = {"content-type": "application/json"}


def webhook(body, trigger="Ticket Intake (Webhook)", config=None):
    return {"item": {"headers": HEADERS, "params": {}, "query": {}, "body": body}, "trigger": trigger, "config": config}


def internal(payload, config=None):
    return {"item": payload, "trigger": "Called by Scenario Runner", "config": config}


def intake(*cases):
    out = subprocess.run([NODE, "-e", RUN_INTAKE, str(ORCHESTRATOR)], input=json.dumps(cases),
                         capture_output=True, text=True, check=True, timeout=60)
    return json.loads(out.stdout)


def sources(result):
    return set(result["stage_sources"].values())


def test_public_webhook_rejects_live_mode_before_any_stage():
    (r,) = intake(webhook(dict(TICKET, mode="live")))
    assert r["ok"] is False and r["request"] is None
    assert r["intake_error"]["code"] == "INVALID_INPUT"
    assert "tickets-live" in r["intake_error"]["message"]
    assert r["run"]["mode"] == "mock" and sources(r) == {"mock"}


def test_public_webhook_stays_mock_even_when_the_config_says_live():
    plain, mock = intake(webhook(TICKET, config={"mode": "live"}), webhook(dict(TICKET, mode="mock"), config={"mode": "live"}))
    for r in (plain, mock):
        assert r["ok"] is True and r["run"]["mode"] == "mock" and sources(r) == {"mock"}
        assert r["run"]["trigger"] == "webhook"


def test_a_header_or_body_field_cannot_claim_the_live_webhook():
    item = webhook(dict(TICKET, trigger="live_webhook"))
    item["item"]["headers"] = dict(HEADERS, **{"x-shopnest-live-key": "guess", "x-shopnest-mode": "live"})
    (r,) = intake(item)
    assert r["ok"] is True and r["run"]["mode"] == "mock" and sources(r) == {"mock"}


def test_live_webhook_runs_the_ws1_stages_live():
    plain, explicit = intake(webhook(TICKET, trigger=LIVE_WEBHOOK), webhook(dict(TICKET, mode="live"), trigger=LIVE_WEBHOOK))
    for r in (plain, explicit):
        assert r["ok"] is True and r["run"]["mode"] == "live" and r["run"]["trigger"] == "live_webhook"
        assert {s for s, src in r["stage_sources"].items() if src == "live"} == {"decision", "agent_summary", "customer_response"}


def test_live_webhook_caller_may_still_ask_for_mock():
    (r,) = intake(webhook(dict(TICKET, mode="mock"), trigger=LIVE_WEBHOOK))
    assert r["ok"] is True and r["run"]["mode"] == "mock" and sources(r) == {"mock"}


def test_editor_only_triggers_follow_config_mode():
    default, configured, asked = intake(internal(TICKET), internal(TICKET, config={"mode": "live"}), internal(dict(TICKET, mode="live")))
    assert default["run"]["mode"] == "mock"
    assert configured["run"]["mode"] == "live" and asked["run"]["mode"] == "live"
    assert configured["run"]["trigger"] == "workflow"


def test_unknown_mode_is_still_invalid_input():
    (r,) = intake(webhook(dict(TICKET, mode="paid")))
    assert r["ok"] is False and r["intake_error"] == {"code": "INVALID_INPUT", "message": "mode must be mock or live."}
