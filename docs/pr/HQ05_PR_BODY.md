Refs decision-inference-research/HQ#31

Parent: decision-inference-research/HQ#9 (HQ9). Requirements: decision-inference-research/HQ#17 (HQ17), decision-inference-research/HQ#22 (HQ22), decision-inference-research/HQ#26 (HQ26).

Based on `ws1-hq02-hq03-hq04` (the combined WS1 branch), so this diff is only the WS2 workflow work. Merge order: WS1 → HQ31 → HQ32 (HQ32 is stacked on this branch). It uses WS1's provisional label sets and fixture shapes. As agreed in review, this branch is rebased onto `main` only after PR #3 → #4 → #5 merge.

**HQ31: complete n8n workflow against mocks** (WS2). n8n owns intake, the five stage calls, branching, aggregation, routing and the final `result.v1`.

**Contract:** section 4 v1 as written in the HQ issues, with WS1's provisional decision labels (`backend/common/contracts.py`). Swap when HQ27 (#27) publishes canonical schemas.

## Review changes (2026-10-18)

| Finding | Fix |
|---|---|
| P1: caller-controlled `mock_base_url_overrides` let a webhook caller pick the hosts n8n calls (SSRF) | Overrides are honoured only in mock mode and only for exact base URLs listed in **Pipeline Config** `mock_base_url_override_allowlist` (default: the closed local port MOCK-16 needs). Anything else, including another path on an allowed host, is rejected with 400 `INVALID_INPUT` before any stage is called. New MOCK-22; offline test checks the allowlist holds only loopback URLs. |
| P2: mocks returned fixtures without validating requests | The mock endpoints now validate every request like WS1 before serving a fixture: `request.v1`/`ticket.v1` versions and fields, the forwarded `decision.v1` (fields, labels, no extra keys) and, for the judges, the `generation.v1` artifact (kind, ticket correlation). A violation gets WS1's reply: HTTP 422, `invalid_request` failure envelope. New mock-mode hook `mock_request_fault` breaks one outbound request on purpose: MOCK-23 (summary request without `support_ticket_desc`) and MOCK-24 (response judge sent a null artifact) both end in `review_stage_failure`. `test_mock_contract_parity.py` runs the mock's code with Node.js and checks it accepts and rejects the same 22 requests as WS1's pydantic models. |
| P2: runner embedded a second copy of the pack | The runner now embeds `tests/workflows/scenarios.json` verbatim. `tests/workflows/sync_runner_pack.py` writes the copy (`--check` reports drift) and `test_runner_embeds_the_scenario_pack_verbatim` asserts exact equality. Both runners pass every other input key through the same way. |
| Coverage: no runtime case for `review_decision_flagged` or `review_other` | MOCK-25 (borderline decision) and MOCK-26 (judge passes the rubric but asks for review) add them; the pack now covers all 11 routes and the test requires that. |

Second review (2026-10-19):

| Finding | Fix |
|---|---|
| P1-1: the webhook body is labelled `result.v1`, but its `data` is the stage map (also on failed/refused finals), so `contracts.Result` cannot parse it | Kept the shape and recorded the exception, the second option in the review. Approved section 4 specifies this body: the final workflow `data` is the stage map and the "Outer envelope remains `result.v1`". A separately versioned body (for example `aggregate.v1`) would be a contract change for HQ27. The README decision now states that WS1's `contracts.Result` models single-operation replies and cannot parse the webhook body. `test_webhook_body_is_the_section_4_final_envelope` checks every recorded webhook body against the section 4 final shape, confirms `contracts.Result` rejects it, and confirms each stage output inside it parses as a normal artifact. The Aggregate node's header comment says the same. |
| P2-1: an unknown `mock_scenario` reached the mock, came back as `{detail}` with HTTP 400 and surfaced as 502 `invalid_upstream_output` | Validate & Normalize Intake now rejects a `mock_scenario` (or `X-Mock-Scenario`) that the mock does not implement: 400 `INVALID_INPUT`, route `rejected_invalid_input`, no stage called (new MOCK-27). `test_intake_accepts_exactly_the_mock_behaviours` keeps the intake list equal to the mock's switch. For direct callers, the mock's fallback now answers with a `result.v1` failure envelope (`unknown_mock_scenario`) that WS1's `Result` model parses. |

Versions bumped so run logs show the change: pack `ws2-mock-scenarios.v4`, mock `hq05-mock-pack.v3`, orchestrator `ws2-orchestrator.v3`.

## Workflows (`workflows/`)

| Export | What it does |
|---|---|
| `shopnest-ws2-orchestrator.json` | `POST /webhook/shopnest/tickets` → validate/normalize to `request.v1` → decision → (summary → summary judge) ∥ (response → response judge) → aggregate → 11 outcome lanes → respond → log to the `shopnest_ticket_runs` data table |
| `shopnest-ws1-ws3-mock-endpoints.json` | The five operations at `/webhook/shopnest-mock/v1/...`. Validates each request like WS1 (422 `invalid_request`), then serves `result.v1` fixtures with injectable faults: delay past the timeout, malformed bytes, 504 with no body, 503 envelope, refusal, schema-invalid data, correlation mismatch, low/conflicting judge scores |
| `shopnest-hq05-scenario-runner.json` | Runs the scenario pack (verbatim copy of `tests/workflows/scenarios.json`) through the orchestrator in mock mode and compares every result with its expected route |

* One HTTP node per stage: full response, never throws on status codes, error output for transport failures, bounded retry (2 tries, transport failures only).
* One Check node per stage validates the envelope, request/ticket/artifact correlation and data shape. Bad replies become typed failures (`INVALID_PROVIDER_OUTPUT`, `PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`).
* Judge verdicts are recomputed from scores and flags; a conflicting verdict is overridden and flagged.
* Skipped stages are recorded as `skipped` with null data; every review reason survives aggregation, prefixed with its stage.
* `mode` switch in **Pipeline Config** (default `mock`), per-ticket override with `"mode"`. Live base URLs and per-stage live/mock sources are already in the config, so HQ32 only changes configuration.
* Mock-mode test hooks (`mock_scenario`, allowlisted `mock_base_url_overrides`, `mock_request_fault`); live mode ignores all three.

Runbook: `workflows/README.md`. Step-by-step testing guide for someone new to n8n: `workflows/TESTING_GUIDE.md` (Tests 1–5, mock mode).

## Distinct routes

`draft_ready_for_agent`, `review_incomplete_ticket`, `review_decision_flagged`, `review_quality_flagged`, `review_stage_failure`, `review_other`, `rejected_invalid_input` (400), `agent_handling_required` (422), `dependency_timeout` (504), `dependency_unavailable` (503), `invalid_upstream_output` (502), plus an `unexpected` fallback. Each lane sets a queue and an agent instruction; the route is returned in `X-ShopNest-Route`.

## Tests

| Command | Result |
|---|---|
| n8n: **Mock Scenario Runner → Execute** (local n8n 2.43.7) | **27 / 27 passed** (pack `ws2-mock-scenarios.v4`, execution 774) |
| `python3 tests/workflows/run_scenarios.py --out tests/workflows/runs/mock-scenarios-run.json` (same pack through the published webhook) | **27 / 27 passed**, all 11 routes |
| `.venv/bin/python -m pytest` | **191 passed, 2 skipped** (175 WS1 + 16 workflow checks; skips are WS1's opt-in live tests) |
| `python3 tests/workflows/sync_runner_pack.py --check` | runner export embeds the current pack |
| Deploy check: `n8n import:workflow` of the three exports over the existing workflows, publish, export again | only the reviewed nodes changed; deployed code identical to the exports |

Scenario coverage (`tests/workflows/scenarios.json`): (a) complete passing path with both judges passing (FX-01/02/07/08/10); (b) incomplete-information clarification (FX-04/05); (c) failed summary grade; (d) failed response grade with fabricated-action draft and critical flags (FX-09/11); (e) decision refusal (FX-12), failed-envelope timeout (FX-06) and transport timeout; (f) judge transport timeout and judge 504 with no body; (g) malformed JSON bytes, schema-invalid decision (FX-13), decision request_id mismatch and judge artifact mismatch; plus connection refused, response 503 envelope, conflicting judge verdict, whitespace-only/missing description (FX-03), numeric ID, unsupported version, course intake fields only, override URL off the allowlist, unknown mock behaviour name, two malformed outbound requests, a flagged decision and a judge review reason outside the other lanes.

Evidence: `tests/workflows/runs/mock-scenarios-run.json` (every request, final result and verdict). Mock runs are not live milestone evidence.

## Unresolved / needs approval

* Intake node (webhook plus manual demo and Execute Workflow triggers) and the separate mock-endpoint workflow as the mock host.
* Final envelope: keeps the `result.v1` label section 4 specifies for the final workflow, with the stage map as `data`, also on failed/refused finals so skipped stages stay inspectable. WS1's `contracts.Result` (single-operation replies) cannot parse it; recorded under Decisions awaiting approval in `workflows/README.md`. The alternative, a separately versioned body such as `aggregate.v1`, needs HQ27.
* n8n-created error codes use section 4 names; upstream codes (for example WS1's lowercase `provider_timeout`) pass through unchanged.
* Decision labels validated against WS1's provisional sets until HQ27 lands.
* Judge request shape assumed by the mocks (`request.v1` + decision + `generation.v1` artifact) until WS3 publishes one.
* Timeouts (mock 3 s; live 30 s decision, 45 s generation/judges) and the retry budget.
* HTTP status per route (table in `workflows/README.md`).

## Known limitations

* Mock generation text is fixture text about order SNX-1234 whatever the ticket says; only correlation IDs are echoed.
* The scenario runner references the orchestrator by workflow ID; reselect it after importing elsewhere.
* The data table must exist (by name) on a new instance; logging continues on error so it never blocks a reply.
* The webhook itself has no authentication; add Header Auth or an IP allowlist before exposing it beyond localhost.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
