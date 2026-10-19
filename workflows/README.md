# WS2: n8n orchestration (HQ05 mock baseline, HQ06 live wiring)

n8n owns intake, the five stage calls, branching, aggregation, routing and the final `result.v1`.
WS1 (decision, summary, customer response) and WS3 (two judges) stay behind HTTP; n8n never
generates or grades text itself.

New to n8n? Follow [TESTING_GUIDE.md](TESTING_GUIDE.md): setup, a tour of the n8n screen and
step-by-step tests with ready-to-paste inputs.

| File | Workflow in n8n | Purpose |
|---|---|---|
| `shopnest-ws2-orchestrator.json` | ShopNest · Ticket Intelligence Orchestrator (WS2 · HQ05/HQ06) | The pipeline. `POST /webhook/shopnest/tickets`, a manual demo trigger, and an Execute Workflow trigger for the test runner. |
| `shopnest-ws1-ws3-mock-endpoints.json` | ShopNest · Mock WS1/WS3 Endpoints (HQ05) | Serves all five operations at `/webhook/shopnest-mock/v1/...` from `result.v1` fixtures, plus injectable faults. Validates every request the way WS1 does first (HTTP 422 `invalid_request`). No credentials, no outbound calls. |
| `shopnest-hq05-scenario-runner.json` | ShopNest · Mock Scenario Runner (HQ05 tests) | Runs every case in `tests/workflows/scenarios.json` through the orchestrator in mock mode and checks every route. It carries a verbatim copy of the file (see below). |

Verified on n8n **2.43.7** (Docker, SQLite, external task runners). The exports use only core nodes
(Webhook, Code, If, Switch, Merge, HTTP Request, Set, Respond to Webhook, Data table, Execute Workflow, Wait).

## Flow

```text
Webhook / Demo / Runner ─► Pipeline Config ─► Validate & Normalize Intake ─► Intake Valid?
                                                                        │ no ─────────────────────────────┐
                                                                        ▼ yes                             │
                                         POST /v1/decisions ─(ok|error)─► Check Decision Result ─► Decision Usable?
                                                                        │ no ─────────────────────────────┤
                    ┌───────────────────────────────────────────────────┴ yes                             │
                    ▼                                                   ▼                                 │
POST /v1/summaries ─► Check ─► Summary usable?        POST /v1/customer-responses ─► Check ─► Response usable?
      yes ▼              no ▼                                   yes ▼                   no ▼                  │
POST /v1/evaluations/summary ─► Check  Skip judge     POST /v1/evaluations/response ─► Check  Skip judge      │
                    └──────────────► Join Summary & Response Branches ◄──────────────┘                     │
                                                    ▼                                                       │
                                         Aggregate Final Result ◄───────────────────────────────────────────┘
                                                    ▼
                         Route by Outcome (11 lanes + fallback) ─► Respond to Caller ─► Log Run ─► Return
```

* Every HTTP node returns the full response, never throws on a status code, and sends transport
  failures (timeout, connection refused, no response) out of its error output. Both outputs go to
  the stage's **Check … Result** node.
* The Check nodes are the consumer contract. They validate the `result.v1` envelope, the
  request/ticket/artifact correlation, the data family (`decision.v1`, `generation.v1`,
  `evaluation.v1`) and the decision label sets. Malformed, mismatched, empty or contract-breaking
  replies become typed failures; nothing from them is used.
* Judge verdicts are recomputed from scores and flags (pass = every score ≥ 3 and no critical
  flags). A contradictory judge verdict is overridden and recorded as `judge_verdict_conflict`.
* Summary and response branches run independently. A judge runs only on a usable artifact;
  otherwise it is recorded as `skipped`, never as a pass.

## Final result

The webhook answers with `result.v1`. `data` always carries the five stage outputs (null when a
stage was skipped or failed), `stage_statuses` (`completed | needs_review | failed | refused | skipped`)
and `mode` (`mock | live`). Every review reason survives aggregation, prefixed with its stage,
for example `response_evaluation:critical_flag:fabricated_completed_action`.

This is the final-workflow envelope from approved section 4 ("Outer envelope remains `result.v1`"),
not a single-operation reply: WS1's `contracts.Result` cannot parse it (see Decisions awaiting
approval). Each stage output inside `data` is a normal `decision.v1`, `generation.v1` or
`evaluation.v1` artifact.

| Route (`X-ShopNest-Route`) | Final status | HTTP | When |
|---|---|---|---|
| `draft_ready_for_agent` | completed | 200 | All five stages usable, both judges pass, no review reason. Still a draft for a human. |
| `review_incomplete_ticket` | needs_review | 200 | Decision asks for clarification or the issue is unclear |
| `review_decision_flagged` | needs_review | 200 | Decision needs review for another reason (uncertain, escalation, out of scope) |
| `review_quality_flagged` | needs_review | 200 | A judge verdict is `needs_review` or a WS1 grounding guard flagged a draft |
| `review_stage_failure` | needs_review | 200 | A downstream stage failed or was skipped (partial result) |
| `review_other` | needs_review | 200 | Any other reason, for example a stage served by the mock in live mode |
| `rejected_invalid_input` | failed | 400 | Missing, blank or wrong-type intake field, or an unsupported schema version. No stage is called. |
| `agent_handling_required` | refused | 422 | Decision provider refused |
| `dependency_timeout` | failed | 504 | Decision timed out (transport timeout, 504 with no body, or a typed `*timeout` failure) |
| `dependency_unavailable` | failed | 503 | Decision unreachable, unavailable or not configured |
| `invalid_upstream_output` | failed | 502 | Decision output broke the contract (malformed, schema-invalid, correlation mismatch) |

Each lane sets a `queue` and an `agent_instruction` for the agent, and every run is written to the
`shopnest_ticket_runs` data table (status, route, stage statuses, stage sources, stage HTTP codes,
component versions, review reasons and the full `result_json`).

## Set up on a fresh n8n

1. Import the three JSON files (**Workflows → Import from file**, or
   `n8n import:workflow --input=<file>`). The exports hold no credentials and no secrets.
2. Create a data table named **`shopnest_ticket_runs`** with string columns `request_id`,
   `support_ticket_id`, `mode`, `mock_scenario`, `final_status`, `route`, `stage_statuses`,
   `stage_sources`, `stage_http`, `component_versions`, `review_reasons`, `result_json`,
   `workflow_version`, `started_at`, `finished_at` and a number column `http_status`.
   The log node finds it by name and is set to continue on error, so a missing table never blocks a reply.
3. Publish the mock endpoints workflow and the orchestrator so their production webhooks listen.
4. In the scenario runner, reselect the orchestrator in **Run Orchestrator per Scenario**
   (workflow IDs change on import).
5. If n8n does not listen on `127.0.0.1:5678` inside its container, update `mock_base_url` in
   **Pipeline Config**. Use `127.0.0.1`, not `localhost`: inside the container `localhost`
   resolves to `::1` and n8n listens on IPv4 only.

## Run it

```bash
curl -s -X POST http://localhost:5678/webhook/shopnest/tickets -H 'Content-Type: application/json' -d '{"support_ticket_id":"TKT-001","support_ticket_desc":"Order SNX-1234 has not arrived; please check status."}'
```

The body may be the course intake fields (`support_ticket_id`, `support_ticket_desc`) or a full
`request.v1`. Optional control fields: `request_id` (otherwise `req-<execution id>`),
`mode` (`mock` or `live`), and three mock-mode test hooks that live mode ignores:

* `mock_scenario` (or the `X-Mock-Scenario` header) picks a mock behaviour. An unknown name is a
  caller error: HTTP 400 `rejected_invalid_input`, and no stage is called.
* `mock_base_url_overrides` sends a stage to another URL, but only to an exact URL listed in
  **Pipeline Config** `mock_base_url_override_allowlist`. Anything else is rejected with HTTP 400
  before any stage is called, so a caller cannot make n8n reach a host of its choosing.
* `mock_request_fault` breaks one outbound request on purpose (`summary_request_missing_ticket_desc`,
  `response_judge_request_null_artifact`) to prove the mocks reject malformed requests.

Scenario pack (mock mode, no credentials), either from n8n (**Mock Scenario Runner → Execute**,
first output item is the summary) or from a terminal:

```bash
python3 tests/workflows/run_scenarios.py --out tests/workflows/runs/mock-scenarios-run.json
```

```bash
.venv/bin/python -m pytest tests/workflows
```

The pytest files check the exports offline: sanitized, mock by default, the override allowlist, one
HTTP call with an error output per stage, a lane for every route, all five mock operations present,
decision labels equal to WS1's, the intake's mock behaviour list equal to the mock's, the runner's
embedded pack equal to `scenarios.json`, and every recorded webhook body matching the section 4 final
envelope (which `contracts.Result` rejects, by design). With Node.js
installed, `test_mock_contract_parity.py` also runs the mock's code and checks it accepts and rejects
the same requests as WS1's pydantic models.

The n8n runner cannot read repo files, so after editing `tests/workflows/scenarios.json` run
`python3 tests/workflows/sync_runner_pack.py` and re-import the runner export.

## Mock and live

**Pipeline Config** holds the switch:

```json
"mode": "mock",
"mock_base_url": "http://127.0.0.1:5678/webhook/shopnest-mock",
"live_base_urls": { "decision": "http://host.docker.internal:8000", "...": "..." },
"live_stage_sources": { "decision": "live", "agent_summary": "live", "customer_response": "live",
                        "summary_evaluation": "mock", "response_evaluation": "mock" },
"live_timeouts_ms": { "decision": 30000, "agent_summary": 45000, "...": 45000 }
```

* `mode` is the default; a ticket can override it with `"mode"`.
* `mock_base_url_override_allowlist` (default `["http://127.0.0.1:9"]`, a closed local port used by
  MOCK-16) lists the only URLs a request may point a stage at. Set it to `[]` to turn the hook off.
* In live mode each stage goes to its `live_base_urls` entry unless `live_stage_sources` says
  `mock`. A mocked stage in a live run adds `<stage>:served_by_mock_in_live_mode` to the review
  reasons, so the run can never come back `completed`. The judges stay on the mock until HQ07/HQ08
  publish `/v1/evaluations/summary` and `/v1/evaluations/response`; then flip them to `live`.
* Timeouts: mock 3 s per stage; live 30 s for the decision (Jev's own timeout is 20 s) and 45 s for
  generation and judges (OpenAI's is 30 s). Retry: Retry On Fail, 2 tries, 1 s apart, transport
  failures only. HTTP status codes never retry and there is no silent provider fallback.

## Decisions awaiting approval

* Intake: webhook (plus manual demo and Execute Workflow triggers). Numeric IDs are rejected, not coerced.
* Mock hosting: a separate n8n mock-endpoint workflow, so switching to live only changes base URLs.
* Final envelope: the webhook body keeps the `result.v1` label, as approved section 4 specifies for
  the final workflow ("Outer envelope remains `result.v1`"), with the section 4 stage map as `data`.
  `data` is also kept on failed/refused finals (with `error`) so stage statuses stay inspectable;
  section 4's null-data rule is applied per operation, not to the aggregate. As a result WS1's
  `contracts.Result`, which models single-operation replies (data is a decision or generation, null
  on failure, no extra keys), cannot parse the webhook body. `test_webhook_body_is_the_section_4_final_envelope`
  pins the final shape instead. The alternative is a separately versioned body (for example
  `aggregate.v1`), which would be a contract change for HQ27.
* Error codes: n8n-created failures use the section 4 codes (`PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`,
  `INVALID_PROVIDER_OUTPUT`, `INVALID_INPUT`, `UNSUPPORTED_VERSION`); upstream codes such as WS1's
  `provider_not_configured` pass through unchanged.
* Decision labels: validated against WS1's provisional sets in `backend/common/contracts.py`, not the
  section 4 sets, because that is what the live provider returns. Swap when HQ01 publishes.
* Timeouts and retry budget above; HTTP status per route above.

## Known limitations

* Live mode is configured but not verified in this task; HQ06 wires and checks it against WS1.
* HQ07/HQ08 judges do not exist yet; both judge stages run on the mock in live mode and are flagged.
* HQ01 canonical schemas are not published; the Check nodes follow section 4 plus WS1's provisional labels.
* WS3 has not published a judge request contract; the judge mocks expect what n8n sends (`request.v1`
  plus the decision and the `generation.v1` artifact being judged).
* Mock generation text is fixture text about order SNX-1234 whatever the ticket says. Only the
  correlation IDs are echoed.
