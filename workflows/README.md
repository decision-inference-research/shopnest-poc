# WS2: n8n orchestration (HQ05 mock baseline, HQ06 live wiring)

n8n owns intake, the five stage calls, branching, aggregation, routing and the final `result.v1`.
WS1 (decision, summary, customer response) and WS3 (two judges) stay behind HTTP; n8n never
generates or grades text itself.

New to n8n? Follow [TESTING_GUIDE.md](TESTING_GUIDE.md): setup, a tour of the n8n screen and
step-by-step tests with ready-to-paste inputs.

| File | Workflow in n8n | Purpose |
|---|---|---|
| `shopnest-ws2-orchestrator.json` | ShopNest · Ticket Intelligence Orchestrator (WS2 · HQ05/HQ06) | The pipeline. `POST /webhook/shopnest/tickets` (mock only), `POST /webhook/shopnest/tickets-live` (live, needs the Header Auth key), a manual demo trigger, and an Execute Workflow trigger for the test runner. |
| `shopnest-ws1-ws3-mock-endpoints.json` | ShopNest · Mock WS1/WS3 Endpoints (HQ05) | Serves all five operations at `/webhook/shopnest-mock/v1/...` from `result.v1` fixtures, plus injectable faults. Validates every request against the closed HQ27 request schemas first, answering a violation like the shared HQ27 host (HTTP 400 `INVALID_INPUT` or `UNSUPPORTED_VERSION`). No credentials, no outbound calls. |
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
* Judge verdicts must match the scores and critical flags. Conflicting verdicts and review flags are rejected as invalid upstream output; a completed evaluation may still require review when its verdict is `needs_review`.
* Summary and response branches run independently. A judge runs only on a usable artifact;
  otherwise it is recorded as `skipped`, never as a pass.

## Final result

The webhook answers with `result.v1`. `data` always carries the five stage outputs (null when a
stage was skipped or failed), `stage_statuses` (`completed | needs_review | failed | refused | skipped`)
and `mode` (`mock | live`). Every review reason survives aggregation, prefixed with its stage,
for example `response_evaluation:critical_flag:fabricated_completed_action`.

This is the approved section 4 final-workflow envelope ("Outer envelope remains `result.v1`"), and
HQ27 defines it as `contracts/v1/final.result.schema.json`: `result.v1` whose `data` is the workflow
map, kept on failed/refused finals too. Each stage output inside `data` is a normal `decision.v1`,
`generation.v1` or `evaluation.v1` artifact.

| Route (`X-ShopNest-Route`) | Final status | HTTP | When |
|---|---|---|---|
| `draft_ready_for_agent` | completed | 200 | All five stages usable, both judges pass, no review reason. Still a draft for a human. |
| `review_incomplete_ticket` | needs_review | 200 | Decision asks for clarification, or its issue type or intent is `unknown` |
| `review_decision_flagged` | needs_review | 200 | Decision needs review for another reason (uncertain, escalation, out of scope) |
| `review_quality_flagged` | needs_review | 200 | A judge verdict is `needs_review` or a WS1 grounding guard flagged a draft (a draft that only carries HQ27's `decision_requires_review` follows the decision lanes) |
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
`request.v1`. Optional control fields: `request_id` (otherwise `req-<execution id>`) and three
mock-mode test hooks that live mode ignores. The public webhook always runs in mock mode; a
webhook request with `"mode": "live"` is rejected with HTTP 400. Live runs require an internal
workflow trigger and operator-controlled Pipeline Config.
`request.v1`. Optional control fields: `request_id` (otherwise `req-<execution id>`),
`mode` (`mock` or `live`), and three mock-mode test hooks that live mode ignores. This public webhook
is mock only: `"mode":"live"` gets HTTP 400 `rejected_invalid_input` before any stage is called (see
*Live run against WS1* for the authenticated live webhook).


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
uv run --locked python tests/workflows/run_scenarios.py --out tests/workflows/runs/mock-scenarios-run.json
```

```bash
.venv/bin/python -m pytest tests/workflows
```

The pytest files check the exports offline: sanitized, mock by default, the override allowlist, one
HTTP call with an error output per stage, a lane for every route, all five mock operations present,
decision labels equal to the canonical HQ27 sets, no automatic retries (HQ27 policy), the intake's
mock behaviour list equal to the mock's, the runner's embedded pack equal to `scenarios.json`, and
every recorded webhook body valid against HQ27's `final.result` schema. With Node.js installed,
`test_mock_contract_parity.py` also runs the mock's code: it must accept and reject the same requests
as the shared HQ27 host (same 400 envelope, code and fixed message), and every reply it serves, apart
from the listed deliberate faults, must pass HQ27's `validate_result`.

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

* `mode` controls internal workflow runs; the public webhook is pinned to mock mode and rejects
  caller-selected live mode.
* `mode` only applies to the triggers that need an n8n editor (the demo button and the Scenario
  Runner); a ticket from those can override it with `"mode"`. Webhook tickets never read it: the public
  webhook is always mock, and the live webhook is live (a caller there may still ask for `"mode":"mock"`).
* `mock_base_url_override_allowlist` (default `["http://127.0.0.1:9"]`, a closed local port used by
  MOCK-16) lists the only URLs a request may point a stage at. Set it to `[]` to turn the hook off.
* In live mode each stage goes to its `live_base_urls` entry unless `live_stage_sources` says
  `mock`. A mocked stage in a live run adds `<stage>:served_by_mock_in_live_mode` to the review
  reasons, so the run can never come back `completed`. The judges stay on the mock until HQ07/HQ08
  publish `/v1/evaluations/summary` and `/v1/evaluations/response`; then flip them to `live`.
* Timeouts come in two layers. The **operation deadlines** are HQ27's server-side limits
  (`contracts/v1/policy.json` `operation_deadline_seconds`): 20 s for decisions and 30 s for summaries,
  responses and both judges. The shared host enforces them and answers a breach itself with HTTP 504
  `PROVIDER_TIMEOUT`. The n8n `live_timeouts_ms` values (30 s for the decision, 45 s for the other four
  stages) are **caller-side transport ceilings**, not deadlines. They sit 10 s and 15 s above the
  operation deadlines, so the host's typed 504 reaches n8n before n8n gives up. They only fire on their
  own when the host never answers (network loss, a hung process); that case is reported as a
  transport timeout. `test_live_timeouts_are_outer_ceilings_over_the_hq27_deadlines` checks every live
  ceiling against `policy.json` with at least 5 s of headroom. Mock mode uses a 3 s ceiling per stage. No automatic retries (`contracts/v1/policy.json`
  `automatic_retries: 0`): a transport failure or timeout fails the stage once with a typed error,
  and there is no silent provider fallback.

### Live run against WS1 (HQ06)

```bash
.venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Docker Desktop forwards `host.docker.internal:8000` to the Mac's loopback, so the backend does not
need to listen on the LAN. Check from inside the container:

```bash
docker exec n8n-local-dev-n8n-1 node -e "require('http').get('http://host.docker.internal:8000/healthz',r=>{let d='';r.on('data',c=>d+=c);r.on('end',()=>console.log(r.statusCode,d))})"
```

Live tickets go to `POST /webhook/shopnest/tickets-live`. Live calls spend provider credits, so that
webhook uses n8n Header Auth: n8n compares the `X-ShopNest-Live-Key` header with the
**ShopNest live intake key** credential (`httpHeaderAuth`, id `ShopNestLiveKey1`) and answers 403
`Authorization data is wrong!` before the workflow runs when the header is missing or wrong. The
intake decides the mode from which trigger ran (`$('Live Ticket Intake (Header Auth)').isExecuted`),
never from a header or body field, and the public webhook rejects `"mode":"live"`. One-time setup:

1. Put a random key in `.env` as `SHOPNEST_N8N_LIVE_KEY` (see `.env.example`).
2. In n8n, create a **Header Auth** credential named `ShopNest live intake key`, header name
   `X-ShopNest-Live-Key`, value the same key. A CLI import of the orchestrator keeps the binding
   when the credential has id `ShopNestLiveKey1` (`n8n import:credentials`); otherwise pick it once on
   the **Live Ticket Intake (Header Auth)** node. Without the credential the live webhook stays closed.

The export carries only the credential's id and name, never the key. Without
`TYPESAFE_API_KEY` / `OPENAI_API_KEY` in `.env`, WS1 answers `failed / provider_not_configured`,
which n8n routes to `dependency_unavailable`.

To exercise the whole live path without keys, run the real WS1 app with only Jev and OpenAI faked:

```bash
.venv/bin/python tests/workflows/ws1_stub_provider_server.py --port 8000
```

Its model versions read `jev-STUB-not-live` and `gpt-4o-mini-STUB-not-live`, and they show up in
the run log's `component_versions`, so these runs cannot pass for real model output.

To send course dataset tickets through n8n in live mode and check every reply, use the repo's live
smoke script, the only path `CLAUDE.md` allows to spend credits (about $0.001 per ticket):

```bash
.venv/bin/python scripts/live_smoke.py --via-n8n --ids 1 3 4
```

Each ticket goes to the live webhook with `"mode":"live"`, its own `request_id` and the
`SHOPNEST_N8N_LIVE_KEY` header (never written to the run log); without the key the script sends
nothing and exits 1. The run fails (exit 1) when a reply
is not live, does not carry the sent `request_id` and `support_ticket_id`, lacks the output of a WS1
stage (decision, summary or response, each with its provider or generator id), comes from the mock for
a WS1 stage, grades the wrong artifact, or ends `failed`. It also fails when an `--ids` value is not in
the dataset or no ticket was sent. Connection errors and timeouts are recorded per ticket and the run
log is always written (`evidence/<run id>.json`, or `--out`).
`tests/workflows/test_live_smoke_via_n8n.py` checks this logic offline, including against the 10
recorded real-model runs.

## Decisions awaiting approval

* Intake: webhook (plus manual demo and Execute Workflow triggers). Numeric IDs are rejected, not coerced.
* Mock hosting: a separate n8n mock-endpoint workflow, so switching to live only changes base URLs.
* `review_other` is a live-mode fallback for review signals outside the dedicated lanes, including stages served by mocks during a live run. The mock-only scenario pack rejects noncanonical judge replies, so it does not exercise this lane.
* Timeouts above; HTTP status per route above.

Settled by HQ27 (on `main`): the final envelope is `final.result`; error codes are the canonical
uppercase set (a stage failure with any other code is `INVALID_PROVIDER_OUTPUT`); decision labels are
the canonical sets in `backend/common/contracts.py`; summaries, responses and judges require the
decision; and there are no automatic retries.

## Known limitations

* Real Jev and gpt-4o-mini are verified through n8n on 12 live tickets
  (`tests/workflows/runs/hq06-live-phases1-2.json`, `hq06-live-phase3.json`). The full 30-ticket live
  run and a run on the shared runtime (HQ10/HQ11) are still to do.
* HQ07/HQ08 judges do not exist yet; both judge stages run on the mock in live mode and are flagged.
* The judge mocks follow HQ27's evaluation request schemas (`request.v1` plus the decision and the
  `generation.v1` artifact being judged); the real HQ33/HQ34 endpoints are not wired yet.
* Mock generation text is fixture text about order SNX-1234 whatever the ticket says. Only the
  correlation IDs are echoed.
