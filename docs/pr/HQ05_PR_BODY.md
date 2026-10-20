Refs decision-inference-research/HQ#31

Parent: decision-inference-research/HQ#9 (HQ9). Requirements: decision-inference-research/HQ#17 (HQ17), decision-inference-research/HQ#22 (HQ22), decision-inference-research/HQ#26 (HQ26).

Based on `main` (HQ27 baseline and PR #3, HQ28), so this diff is only the WS2 workflow work. HQ32 (PR #7) is stacked on this branch and is rebased onto it after PR #4 and PR #5 merge.

**HQ31: complete n8n workflow against mocks** (WS2). n8n owns intake, the five stage calls, branching, aggregation, routing and the final `result.v1`.

**Contract:** the canonical HQ27 v1 contract on `main` (`contracts/v1`): canonical decision labels and error codes, closed request schemas, the required decision for summaries, responses and judges, `final.result` for the webhook body, and `automatic_retries: 0`.

## Rebase onto main and HQ27 alignment (2026-10-20)

Per Richard's request, the four HQ31 commits were replayed onto current `main` (which includes PR #3). Nothing from the defunct `ws1-hq02-hq03-hq04` history or PR #4/#5 was carried over; the replay had no conflicts, because HQ31 only adds files. Then:

| Request | Change |
|---|---|
| Canonical labels and error codes | The mocks serve canonical `decision.v1` labels (`delivery_issue` / `status_update` / `check_order_status`; the incomplete case is `unknown` / `unknown` / `request_clarification`). Failures use HQ27's codes, fixed messages and HTTP statuses: refused 422, timeout 504, unavailable 503. Pipeline Config `decision_labels` is the canonical set. The Check nodes now accept a failure only with a canonical code (and `PROVIDER_REFUSED` exactly for `refused`), so the final result stays canonical. |
| Closed input models, required decision | The mocks validate every request against the closed HQ27 request schema for its operation: no extra keys, the 16,384-character ticket limit, and a required decision for summaries, responses and both judges (judges also require the artifact). A violation gets the shared host's reply: HTTP 400 `INVALID_INPUT`, or `UNSUPPORTED_VERSION` for a wrong `schema_version`. |
| `test_mock_contract_parity.py` | Now compares the mock with HQ27's own code. On 36 requests across all five operations, the mock must accept what `validate_request` accepts and reject the rest with exactly `contract_v1.failure(request, code)`. Every reply the mock serves, for a clean decision and for one that needs review, must pass `validate_result` and match `http_status`. The deliberate fault scenarios are listed, and a test checks that they really break the contract. |
| HQ27 review propagation | Generations built from a decision that needs review carry `decision_requires_review`, as `validate_result` requires. Routing ignores that reason when choosing the quality lane, so such tickets still go to `review_incomplete_ticket` / `review_decision_flagged`. The incomplete lane matches canonical `unknown` labels. |
| Zero automatic retries | The five stage HTTP nodes no longer retry. A transport failure or timeout fails the stage once with a typed error. Pipeline Config `retry_policy`, the tests and the docs say so. |
| Section 4 aggregate envelope | Kept unchanged. HQ27 now defines it as `final.result`, and every recorded webhook body validates against that schema (`test_webhook_body_is_the_hq27_final_result`). This replaces the earlier "recorded exception" note. |

One mock scenario still breaks HQ27 on purpose: `summary_judge_other_reason` (MOCK-26) sends a passing judge that asks for review, so the `review_other` lane keeps a mock-mode case. It is listed with the other fault injections.

## Review of `2996469` (2026-10-20)

| Finding | Fix |
|---|---|
| P2: decision uncertainty can pass as completed | Every Check node now applies HQ27's `decision_reasons` rule. A decision that comes back `completed` with clarification, missing information, uncertainty, `request_clarification` or an `unknown` label is a typed `INVALID_PROVIDER_OUTPUT` (`decision_review_signal_lost`) before any downstream stage runs. A summary or response that comes back `completed` from such a decision is too. New mock behaviour `decision_review_lost` and MOCK-29 (502 `invalid_upstream_output`). |
| P2: overlong descriptions miss intake rejection | Intake rejects a `support_ticket_desc` over 16,384 characters (counted in code points, like JSON Schema `maxLength`) with 400 `INVALID_INPUT`, and no stage is called. New MOCK-28. `test_intake_enforces_the_hq27_ticket_length_limit` keeps the constant equal to `policy.json`. |
| P2: scenario checks can pass contract-invalid results | `run_scenarios.py` validates every fresh webhook body with `contract_v1.validate("final.result", ...)`, so it now runs inside the project environment. The n8n runner's Compare node gained a structural `final.result` check: closed objects, required fields, enums, status/error/review rules and every stage artifact. `test_scenario_runner_final_check.py` runs that code under Node.js and requires the same verdict as the shared schema on all recorded bodies and 16 mutated ones (for example `decision: {}` or generations holding only `artifact_id`). |
| Timeout layers (separate comment) | The README now separates HQ27's 20/30 s server operation deadlines from n8n's 30/45 s caller-side transport ceilings. The ceilings sit 10 s and 15 s above the deadlines, so the host's own 504 `PROVIDER_TIMEOUT` reaches n8n first. `test_live_timeouts_are_outer_ceilings_over_the_hq27_deadlines` checks each ceiling against `policy.json`. |

Versions: pack `ws2-mock-scenarios.v6`, mock `hq05-mock-pack.v5`, orchestrator `ws2-orchestrator.v4`.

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

The two review tables above describe the branch before the rebase. The HQ27 alignment replaced the WS1-style 422 `invalid_request` mock reply with HQ27's 400 reply, replaced the P1-1 "recorded exception" with `final.result` validation, and replaced `unknown_mock_scenario` with `INVALID_INPUT`.

## Workflows (`workflows/`)

| Export | What it does |
|---|---|
| `shopnest-ws2-orchestrator.json` | `POST /webhook/shopnest/tickets` → validate/normalize to `request.v1` → decision → (summary → summary judge) ∥ (response → response judge) → aggregate → 11 outcome lanes → respond → log to the `shopnest_ticket_runs` data table |
| `shopnest-ws1-ws3-mock-endpoints.json` | The five operations at `/webhook/shopnest-mock/v1/...`. Validates each request against the closed HQ27 request schemas (400 `INVALID_INPUT` / `UNSUPPORTED_VERSION`, as the shared host answers), then serves canonical `result.v1` fixtures with injectable faults: delay past the timeout, malformed bytes, 504 with no body, 503 envelope, refusal, schema-invalid data, correlation mismatch, low/conflicting judge scores |
| `shopnest-hq05-scenario-runner.json` | Runs the scenario pack (verbatim copy of `tests/workflows/scenarios.json`) through the orchestrator in mock mode and compares every result with its expected route |

* One HTTP node per stage: full response, never throws on status codes, error output for transport failures, no automatic retries (HQ27 `automatic_retries: 0`).
* One Check node per stage validates the envelope (canonical error codes), request/ticket/artifact correlation and data shape (canonical labels). Bad replies become typed failures (`INVALID_PROVIDER_OUTPUT`, `PROVIDER_TIMEOUT`, `PROVIDER_UNAVAILABLE`).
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
| n8n: **Mock Scenario Runner → Execute** (local n8n 2.43.7, with the structural `final.result` check) | **29 / 29 passed** (pack `ws2-mock-scenarios.v6`, execution 1301) |
| `uv run --locked python tests/workflows/run_scenarios.py --out tests/workflows/runs/mock-scenarios-run.json` (same pack through the published webhook, each body validated against `final.result`) | **29 / 29 passed**, all 11 routes |
| `python scripts/build_contract_baseline.py --check` | baseline matches source |
| `pytest -q -p no:cacheprovider` (the CI test command; run locally with Python 3.11 in an existing virtualenv, not `uv`; CI runs it on push) | **514 passed**, 1 live test deselected (491 from `main` + 23 workflow checks) |
| `python3 tests/workflows/sync_runner_pack.py --check` | runner export embeds the current pack |
| Deploy check: `n8n import:workflow` of the three exports over the existing workflows, publish, export again | only the reviewed nodes changed; deployed code identical to the exports |

Scenario coverage (`tests/workflows/scenarios.json`): (a) complete passing path with both judges passing (FX-01/02/07/08/10); (b) incomplete-information clarification (FX-04/05); (c) failed summary grade; (d) failed response grade with fabricated-action draft and critical flags (FX-09/11); (e) decision refusal (FX-12), failed-envelope timeout (FX-06) and transport timeout; (f) judge transport timeout and judge 504 with no body; (g) malformed JSON bytes, schema-invalid decision (FX-13), decision request_id mismatch and judge artifact mismatch; plus connection refused, response 503 envelope, conflicting judge verdict, whitespace-only/missing description (FX-03), numeric ID, unsupported version, course intake fields only, override URL off the allowlist, unknown mock behaviour name, two malformed outbound requests, a flagged decision, a judge review reason outside the other lanes, an overlong description and a decision that drops its HQ27 review signal.

Evidence: `tests/workflows/runs/mock-scenarios-run.json` (every request, final result and verdict). Mock runs are not live milestone evidence.

## Unresolved / needs approval

* Intake node (webhook plus manual demo and Execute Workflow triggers) and the separate mock-endpoint workflow as the mock host.
* MOCK-26 keeps one deliberately non-conformant judge reply so `review_other` has a mock-mode case (alternative: drop the lane from the mock pack and cover it only in live mode).
* Timeouts: n8n ceilings (mock 3 s; live 30 s decision, 45 s generation/judges) over HQ27's 20/30 s operation deadlines, as documented in `workflows/README.md`.
* HTTP status per route (table in `workflows/README.md`).
* HQ31 acceptance gate still open: Data Table source-ticket intake. The workflow logs results to a Data Table but does not yet read source tickets from one.
* HQ27 engineering ratification and consumer conformance (owned by HQ27).

## Known limitations

* Mock generation text is fixture text about order SNX-1234 whatever the ticket says; only correlation IDs are echoed.
* The scenario runner references the orchestrator by workflow ID; reselect it after importing elsewhere.
* The data table must exist (by name) on a new instance; logging continues on error so it never blocks a reply.
* The webhook itself has no authentication; add Header Auth or an IP allowlist before exposing it beyond localhost.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
