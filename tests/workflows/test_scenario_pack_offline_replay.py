"""Replay the mock endpoint and every exported stage check offline."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="needs node to run the n8n Code nodes offline")

REPLAY = r"""
const fs = require('fs');
const root = process.argv[1];
const wf = JSON.parse(fs.readFileSync(root + '/workflows/shopnest-ws2-orchestrator.json', 'utf8'));
const mockWf = JSON.parse(fs.readFileSync(root + '/workflows/shopnest-ws1-ws3-mock-endpoints.json', 'utf8'));
const pack = JSON.parse(fs.readFileSync(root + '/tests/workflows/scenarios.json', 'utf8'));
const nodes = Object.fromEntries(wf.nodes.map(n => [n.name, n]));
const mockCode = mockWf.nodes.find(n => n.name === 'Build Mock Result').parameters.jsCode;
const stages = ['decision', 'agent_summary', 'customer_response', 'summary_evaluation', 'response_evaluation'];
const checkNames = {
  decision: 'Check Decision Result', agent_summary: 'Check Summary Result',
  customer_response: 'Check Response Result', summary_evaluation: 'Check Summary Evaluation',
  response_evaluation: 'Check Response Evaluation',
};
const errorMessages = {
  INVALID_INPUT: 'Request does not conform to contract v1.',
  UNSUPPORTED_VERSION: 'Schema version is not supported.',
  PROVIDER_TIMEOUT: 'Component timed out.',
  PROVIDER_UNAVAILABLE: 'Component unavailable.',
  PROVIDER_REFUSED: 'Provider declined this request.',
  INVALID_PROVIDER_OUTPUT: 'Component output does not conform to contract v1.',
  INTERNAL_ERROR: 'Component could not complete this request.',
};
const executions = new Set();
const operationPaths = {decision: 'decisions', agent_summary: 'summaries', customer_response: 'customer-responses',
  summary_evaluation: 'evaluations/summary', response_evaluation: 'evaluations/response'};
function check(stage, response, ctx, outputs) {
  const name = checkNames[stage];
  const code = nodes[name].parameters.jsCode;
  const lookup = () => ({item: {json: ctx}, first: () => ({json: ctx})});
  const checked = new Function('$json', '$', code)(response, lookup).json;
  ctx.stages = checked.stages;
  outputs[name] = {json: checked};
  executions.add(stage);
  return checked.stages[stage];
}
function mock(stage, behavior, request, ctx) {
  if (stage === 'decision' && ctx.run.mock_base_url_overrides && ctx.run.mock_base_url_overrides.decision)
    return {error: {message: 'connect ECONNREFUSED 127.0.0.1:9', code: 'ECONNREFUSED'}};
  request = JSON.parse(JSON.stringify(request));
  if (ctx.run.mock_request_fault === 'summary_request_missing_ticket_desc' && stage === 'agent_summary')
    delete request.ticket.support_ticket_desc;
  if (ctx.run.mock_request_fault === 'response_judge_request_null_artifact' && stage === 'response_evaluation')
    request.artifact = null;
  const output = new Function('$json', mockCode)({
    body: request, webhookUrl: '/v1/' + operationPaths[stage],
    headers: {'x-mock-scenario': behavior || 'success'},
  }).json;
  if (output.delay_seconds * 1000 > ctx.timeouts[stage])
    return {error: {message: 'timeout of ' + ctx.timeouts[stage] + 'ms exceeded', code: 'ETIMEDOUT'}};
  return {statusCode: output.http_status, body: output.respond_kind === 'text' ? output.body_text : output.body_json};
}
for (const scenario of pack.scenarios) {
  const expected = scenario.expect;
  const input = scenario.input;
  const payload = input.use_base
    ? {...pack.base_ticket, request_id: 'run-' + scenario.id.toLowerCase()}
    : (input.payload || {});
  const rawTicket = payload.ticket || input.ticket || {
    schema_version: 'ticket.v1', support_ticket_id: payload.support_ticket_id, support_ticket_desc: payload.support_ticket_desc,
  };
  const rid = payload.request_id || 'run-' + scenario.id.toLowerCase();
  const tid = typeof rawTicket.support_ticket_id === 'string' ? rawTicket.support_ticket_id : null;
  const request = {schema_version: 'request.v1', request_id: rid, ticket: rawTicket};
  const intakeRejected = expected.route === 'rejected_invalid_input';
  const config = JSON.parse(nodes['Pipeline Config'].parameters.assignments.assignments[0].value);
  const behavior = input.mock_scenario || 'success';
  const run = {request_id: rid, support_ticket_id: tid, mode: 'mock', mock_scenario: behavior,
    mock_base_url_overrides: input.mock_base_url_overrides || {}, mock_request_fault: input.mock_request_fault || '',
    started_at: '', workflow_version: ''};
  const ctx = {
    ok: !intakeRejected,
    request,
    intake_error: intakeRejected ? {code: expected.error_code, message: errorMessages[expected.error_code]} : null,
    run, stage_sources: Object.fromEntries(stages.map(s => [s, 'mock'])),
    endpoints: Object.fromEntries(stages.map(s => [s, config.mock_base_url + '/v1/' + s])),
    timeouts: Object.fromEntries(stages.map(s => [s, config.mock_timeout_ms || 3000])),
    labels: config.decision_labels, stages: {},
  };
  const outputs = {'Validate & Normalize Intake': {json: ctx}, 'Intake Valid?': {json: ctx}};
  if (!intakeRejected) {
    check('decision', mock('decision', behavior, request, ctx), ctx, outputs);
    if (ctx.stages.decision.usable) {
      const makeStageRequest = stage => ({...request, decision: ctx.stages.decision.data});
      check('agent_summary', mock('agent_summary', behavior, makeStageRequest('agent_summary'), ctx), ctx, outputs);
      check('customer_response', mock('customer_response', behavior, makeStageRequest('customer_response'), ctx), ctx, outputs);
      for (const [stage, artifactStage, skipName] of [
        ['summary_evaluation', 'agent_summary', 'Skip Summary Judge'],
        ['response_evaluation', 'customer_response', 'Skip Response Judge'],
      ]) {
        const artifact = ctx.stages[artifactStage];
        if (!artifact || !artifact.usable) {
          const skipped = new Function('$json', nodes[skipName].parameters.jsCode)(ctx).json;
          ctx.stages = skipped.stages;
          outputs[skipName] = {json: skipped};
          continue;
        }
        const stageRequest = {...request, decision: ctx.stages.decision.data,
          artifact: artifact.data};
        check(stage, mock(stage, behavior, stageRequest, ctx), ctx, outputs);
      }
    }
  }
  const aggregateCode = nodes['Aggregate Final Result'].parameters.jsCode;
  const lookup = name => {
    const value = outputs[name];
    return {isExecuted: !!value, first: () => value, get item() { return value; }};
  };
  const actual = new Function('$', aggregateCode)(lookup)[0].json;
  if (actual.route !== expected.route) throw new Error(`${scenario.id}: route ${actual.route} != ${expected.route}; ${JSON.stringify(actual.result.review.reasons)}`);
  if (actual.result.status !== expected.status) throw new Error(`${scenario.id}: status ${actual.result.status} != ${expected.status}`);
  for (const s of stages) {
    if (actual.result.data.stage_statuses[s] !== expected.stage_statuses[s])
      throw new Error(`${scenario.id}: ${s} ${actual.result.data.stage_statuses[s]} != ${expected.stage_statuses[s]}`);
  }
  for (const reason of expected.reasons_include || []) {
    if (!actual.result.review.reasons.includes(reason)) throw new Error(`${scenario.id}: missing ${reason}`);
  }
}
if (stages.some(s => !executions.has(s))) throw new Error('The pack did not execute every stage check.');
process.stdout.write(JSON.stringify({scenarios: pack.scenarios.length, stageChecks: [...executions]}));
"""


def test_scenario_pack_replays_stage_checks_and_final_aggregation_offline():
    run = subprocess.run(
        [NODE, "-e", REPLAY, str(ROOT)], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, run.stderr
    outcome = json.loads(run.stdout)
    assert outcome["scenarios"] == 29
    assert set(outcome["stageChecks"]) == {
        "decision", "agent_summary", "customer_response", "summary_evaluation", "response_evaluation"
    }
