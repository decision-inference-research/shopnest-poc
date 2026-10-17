Refs decision-inference-research/HQ#31

Parent: decision-inference-research/HQ#9 (HQ54). Requirements: decision-inference-research/HQ#17 (HQ28), decision-inference-research/HQ#22 (HQ33), decision-inference-research/HQ#26 (HQ41).

Stacked on the WS1 PRs (HQ02 → HQ03 → HQ04). Merge in order: HQ02 → HQ03 → HQ04 → HQ05 → HQ06. This diff is only the WS2 workflow work; it uses WS1's provisional label sets and fixture shapes.

**HQ05: complete n8n workflow against mocks** (WS2). n8n owns intake, the five stage calls, branching, aggregation, routing and the final `result.v1`.

**Contract:** section 4 v1 as written in the HQ issues, with WS1's provisional decision labels (`backend/common/contracts.py`). Swap when HQ01 (#27) publishes canonical schemas.

## Workflows (`workflows/`)

| Export | What it does |
|---|---|
| `shopnest-ws2-orchestrator.json` | `POST /webhook/shopnest/tickets` → validate/normalize to `request.v1` → decision → (summary → summary judge) ∥ (response → response judge) → aggregate → 11 outcome lanes → respond → log to the `shopnest_ticket_runs` data table |
| `shopnest-ws1-ws3-mock-endpoints.json` | The five operations at `/webhook/shopnest-mock/v1/...` with `result.v1` fixtures and injectable faults: delay past the timeout, malformed bytes, 504 with no body, 503 envelope, refusal, schema-invalid data, correlation mismatch, low/conflicting judge scores |
| `shopnest-hq05-scenario-runner.json` | Runs the scenario pack through the orchestrator in mock mode and compares every result with its expected route |

* One HTTP node per stage: full response, never throws on status codes, error output for transport failures, bounded retry (2 tries, transport failures only).
* One Check node per stage validates the envelope, request/ticket/artifact correlation and data shape. Bad replies become typed failures (`INVALID_PROVIDER_OUTPUT`, `PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`).
* Judge verdicts are recomputed from scores and flags; a conflicting verdict is overridden and flagged.
* Skipped stages are recorded as `skipped` with null data; every review reason survives aggregation, prefixed with its stage.
* `mode` switch in **Pipeline Config** (default `mock`), per-ticket override with `"mode"`. Live base URLs and per-stage live/mock sources are already in the config, so HQ06 only changes configuration.

Runbook: `workflows/README.md`.

## Distinct routes

`draft_ready_for_agent`, `review_incomplete_ticket`, `review_decision_flagged`, `review_quality_flagged`, `review_stage_failure`, `review_other`, `rejected_invalid_input` (400), `agent_handling_required` (422), `dependency_timeout` (504), `dependency_unavailable` (503), `invalid_upstream_output` (502), plus an `unexpected` fallback. Each lane sets a queue and an agent instruction; the route is returned in `X-ShopNest-Route`.

## Tests

| Command | Result |
|---|---|
| n8n: **Mock Scenario Runner → Execute** (local n8n 2.43.7) | **21 / 21 passed** (pack `ws2-mock-scenarios.v2`) |
| `python3 tests/workflows/run_scenarios.py --out tests/workflows/runs/mock-scenarios-run.json` (same pack through the published webhook) | **21 / 21 passed** |
| `.venv/bin/python -m pytest` | **183 passed, 2 skipped** (175 WS1 + 8 new export checks; skips are WS1's opt-in live tests) |
| Re-import: `n8n import:workflow` of the sanitized orchestrator export as a new, inactive copy, then **Run Demo Ticket** | `completed`, all five stages, both judges pass, row logged (execution 194). Copy archived afterwards. |

Scenario coverage (`tests/workflows/scenarios.json`): (a) complete passing path with both judges passing (FX-01/02/07/08/10); (b) incomplete-information clarification (FX-04/05); (c) failed summary grade; (d) failed response grade with fabricated-action draft and critical flags (FX-09/11); (e) decision refusal (FX-12), failed-envelope timeout (FX-06) and transport timeout; (f) judge transport timeout and judge 504 with no body; (g) malformed JSON bytes, schema-invalid decision (FX-13), decision request_id mismatch and judge artifact mismatch; plus connection refused, response 503 envelope, conflicting judge verdict, whitespace-only/missing description (FX-03), numeric ID, unsupported version, and course intake fields only.

Evidence: `tests/workflows/runs/mock-scenarios-run.json` (every request, final result and verdict). Mock runs are not live milestone evidence.

## Unresolved / needs approval

* Intake node (webhook plus manual demo and Execute Workflow triggers) and the separate mock-endpoint workflow as the mock host.
* Final envelope keeps `data` (stage map, stage statuses, mode) on failed/refused finals alongside `error`, so skipped stages stay inspectable. Section 4's null-data rule is applied per operation, not to the aggregate.
* n8n-created error codes use section 4 names; upstream codes (for example WS1's lowercase `provider_timeout`) pass through unchanged.
* Decision labels validated against WS1's provisional sets until HQ01 lands.
* Timeouts (mock 3 s; live 30 s decision, 45 s generation/judges) and the retry budget.
* HTTP status per route (table in `workflows/README.md`).

## Known limitations

* Mock generation text is fixture text about order SNX-1234 whatever the ticket says; only correlation IDs are echoed.
* The scenario runner references the orchestrator by workflow ID; reselect it after importing elsewhere.
* The data table must exist (by name) on a new instance; logging continues on error so it never blocks a reply.
