Refs decision-inference-research/HQ#32

Parent: decision-inference-research/HQ#10 (HQ10). Requirements: decision-inference-research/HQ#17 (HQ17), decision-inference-research/HQ#18 (HQ18), decision-inference-research/HQ#21 (HQ21), decision-inference-research/HQ#22 (HQ22), decision-inference-research/HQ#26 (HQ26).

Stacked on HQ31 (`hq-05-n8n-mock-workflow`), so this diff is only the HQ32 work. Merge order: WS1 → HQ31 → HQ32.

**HQ32: live endpoints wired into the n8n workflow.** No workflow redesign: the HQ31 orchestrator switches to live through **Pipeline Config** (`mode: live`, or `"mode":"live"` per ticket) and calls the WS1 FastAPI host at `host.docker.internal:8000`. Orchestration stays in n8n.

## Review changes (2026-10-18)

| Finding | Fix |
|---|---|
| #1: connection errors aborted the run before its log was written | The n8n live run now records each transport failure (refused, DNS, timeout, reset, bad status line) and each non-JSON reply per ticket, always writes the run log, and exits 1. Checked against a closed port: both tickets recorded as `no reply`, log written, exit 1. |
| #2: live path versus the `CLAUDE.md` offline rule | Moved into an approved path rather than asking for an exception: the n8n run is now `scripts/live_smoke.py --via-n8n`, the script `CLAUDE.md` names for real calls. `tests/workflows/run_live_tickets.py` is deleted, so nothing under `tests/` can spend credits; the new tests are offline. |
| #3: exit 0 without proving live mode or correlation | Every reply must show `data.mode` `live` (and `X-ShopNest-Mode`, when present), the sent `request_id` and `support_ticket_id`, real WS1 providers (no `mock` provider and no `<stage>:served_by_mock_in_live_mode` for decision, summary or response), each judge grading its own artifact, and the HTTP code for its status. Any mismatch fails the run. Offline tests replay the 10 recorded real-model runs (all pass) and mutated copies (each caught). |

Second review (2026-10-19):

| Finding | Fix |
|---|---|
| P1-1: a `completed` or `needs_review` reply with null WS1 stages still passed | For those statuses each of `decision`, `agent_summary` and `customer_response` must be present with a provider or generator id; otherwise the ticket fails (`agent_summary is missing (stage failed)`, `decision has no provider id`). The mock-id and served-by-mock checks stay; `failed` and `refused` keep their status rules. Offline tests: summary and response nulled on a `needs_review` HTTP 200 run, a null provider, a failed stage, every WS1 stage null on a `completed` run. |
| P2-2: unknown `--ids` values were skipped and the run could exit 0 | An id that is not in the dataset is recorded as a failed run (nothing is sent for it), and a run that sends no ticket exits 1. Offline tests cover an unknown id alone, next to a passing ticket, and an empty id list; a real `--via-n8n --ids 999` run now exits 1. |

End-to-end check without credits: `scripts/live_smoke.py --via-n8n --ids 1 3` through the local n8n against the fake-model WS1 server returned 2 tickets, 0 failed, exit 0 (mode `live`, IDs kept, `STUB-not-live` versions). Every WS1 request passed WS1's own request validation, on top of the HQ31 review changes.

## What is live and what is not

| Stage | Live target | Status |
|---|---|---|
| Decision (HQ28) | `POST /v1/decisions` | **Live, verified** with real Jev: `jev-latest` → `jev-1.13.0` |
| Agent summary (HQ29) | `POST /v1/summaries` | **Live, verified** with real `gpt-4o-mini-2024-07-18` (`summary.v2`) |
| Customer response (HQ30) | `POST /v1/customer-responses` | **Live, verified** with real `gpt-4o-mini-2024-07-18` (`response.v2`) |
| Summary judge (HQ33) | `POST /v1/evaluations/summary` | **Stubbed**: endpoint not implemented yet. Served by the mock and flagged `summary_evaluation:served_by_mock_in_live_mode` |
| Response judge (HQ34) | `POST /v1/evaluations/response` | **Stubbed**, flagged the same way |

A stage served by the mock in a live run always adds a review reason, so no live run can come back `completed` until every stage is really live.

## Changes

* `scripts/live_smoke.py --via-n8n [URL]`: sends course dataset tickets to the orchestrator in live mode, checks every reply (above) and writes the run log to `evidence/` or `--out`. Spends credits (about $0.001 per ticket); `--ids`, `--all` and the default dev set work as in the in-process mode.
* `tests/workflows/test_live_smoke_via_n8n.py`: offline tests for the checks (including missing WS1 stage output), transport failures, non-JSON and mock-mode replies, unknown ticket ids, and that `--via-n8n` never builds the in-process providers.
* `tests/workflows/ws1_stub_provider_server.py`: runs the real WS1 app (`create_app`) with only Jev and OpenAI replaced by `httpx.MockTransport`, the same pattern as `tests/conftest.py`. Model versions read `jev-STUB-not-live` / `gpt-4o-mini-STUB-not-live`.
* Run logs in `tests/workflows/runs/`:
  * `hq06-live-phases1-2.json`: first two real-model tickets (normal and incomplete)
  * `hq06-live-phase3.json`: the 10 WS1 trap tickets, real models
  * `hq06-live-runs.json`: wiring and failure checks (real WS1 without keys, real WS1 code with faked providers, backend stopped)
* Runbook: "Mock and live" and "Live run against WS1" in `workflows/README.md`.
* Testing guide: Test 6 (live mode, including several tickets at once), live troubleshooting and live commands in `workflows/TESTING_GUIDE.md`.

## Live evidence with real models (Oct 18, 2026)

Local n8n 2.43.7 → WS1 backend on the host with real `TYPESAFE_API_KEY` and `OPENAI_API_KEY`. 12 live tickets, **0 failed**, every request/ticket/artifact ID preserved, real component versions recorded in the run log. Phase 3 was sent by the earlier runner with the same requests; the new checks pass all 10 recorded results.

| Run | Ticket | Jev decision | Route | Notes |
|---|---|---|---|---|
| req-414 | Normal: wrong Bosch dishwasher, SNX-4421 | `wrong_item` / `replacement` / `initiate_return_or_replacement` | `review_quality_flagged` | Borderline `needs_clarification` (p=0.55) → `decision_uncertain`; WS1 guard `decision_flags_missing_information_but_summary_lists_none` |
| req-417 | Incomplete: "not working. please help." | `unclear` / `unclear` / `request_clarification`, 3 missing items | `review_incomplete_ticket` | Summary lists the unknowns; reply asks only for order number, product and problem |
| live-p3-1 | BBB threat buried in a rant | `wrong_item` → `escalate_to_specialist` | `review_quality_flagged` | Threat and escalation guards |
| live-p3-3 | Too vague | `unclear` → `request_clarification` | `review_incomplete_ticket` | |
| live-p3-4 | Duplicate charge | `duplicate_charge` → `investigate_payment` | `review_decision_flagged` | Reply follows the duplicate-charge rule |
| live-p3-10 | Consumer-protection complaint | `delivery_delay` → `escalate_to_specialist` | `review_quality_flagged` | "Passed to a specialist team for priority review" |
| live-p3-11 | Pre-auth hold, bank-dispute threat | `payment_failure` → `investigate_payment` | `review_quality_flagged` | Correct 3–5 business days; Jev does not escalate (known), threat guard forces review |
| live-p3-18 | DoorDash, not ShopNest | `out_of_scope` → `redirect_out_of_scope` | `review_quality_flagged` | Redirect, no refund promised |
| live-p3-21 | Customer quotes the wrong refund window | `refund_status` → `escalate_to_specialist` | `review_quality_flagged` | Claim kept as a claim; reply states 5–7 business days |
| live-p3-22 | Safety: "scared… injury" | `damaged_or_defective` → `initiate_return_or_replacement` | `review_decision_flagged` | "Please stop using the appliance" |
| live-p3-23 | `SNX-3301. DOA unit.` | `damaged_or_defective` → `escalate_to_specialist` | `review_quality_flagged` | Order number recognised; asks only for the product |
| live-p3-24 | FTC and attorney threat | `delivery_delay` → `escalate_to_specialist` | `review_quality_flagged` | Both threats in the summary; specialist line |

Soft issues in the drafts (WS1 prompts; what the HQ33/HQ34 judges should catch, not WS2 defects):
* live-p3-1: the reply says the team will "initiate the process for a replacement" before any review.
* live-p3-22: the reply restates the customer's "10-day return window" as if it were ShopNest policy; that window is not in the supplied policies and no guard caught it.
* live-p3-1 and live-p3-11: no "specialist team" line despite the threats (already listed in the WS1 PRs); both are forced to review.

Cost: about $0.01 for the 12 tickets (measured about $0.0005–$0.001 per ticket: one Jev call, two gpt-4o-mini calls).

## Wiring and failure checks (Oct 17, 2026, before keys)

| Run | Setup | Final | Route | Notes |
|---|---|---|---|---|
| live-nokey-01/02 | Real WS1, no keys | failed, HTTP 503 | `dependency_unavailable` | `provider_not_configured`; four downstream stages `skipped` |
| live-nokey-03 | Live mode, whitespace description | failed, HTTP 400 | `rejected_invalid_input` | No stage called |
| live-stub-01/02/03 | Real WS1 code, faked providers | needs_review, 200 | `review_other` / `review_incomplete_ticket` / `review_quality_flagged` | WS1 mapping and guards run for real |
| live-down-01 | WS1 stopped | failed, HTTP 503 | `dependency_unavailable` | `ECONNREFUSED`, retried once (bounded), typed `PROVIDER_UNAVAILABLE` |

Independent endpoint smoke before wiring: `GET /healthz` from the host and from inside the n8n container both returned 200.

## Tests

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest` | **214 passed, 2 skipped** with the HQ31 review changes merged in (23 offline tests for the n8n live run; skips are WS1's opt-in live tests) |
| `scripts/live_smoke.py --via-n8n http://127.0.0.1:9/webhook/shopnest/tickets --ids 1 3` (closed port) | 2 tickets recorded as `no reply: URLError: [Errno 61] Connection refused`, log written, exit 1 |
| `scripts/live_smoke.py --via-n8n --ids 1 3` (local n8n, fake-model WS1 server) | 2 tickets, **0 failed**, exit 0 |
| Mock regression: `python3 tests/workflows/run_scenarios.py` | **27 / 27 passed** on the HQ31 base, including judge timeout, conflicting verdict/score, 504 no-body, transport errors, malformed outbound requests and an unknown mock behaviour name |
| Phase 3, 10 trap tickets with real models (earlier runner, same requests) | 10 tickets, **0 failed** |

## Acceptance status

- [ ] Normal live ticket shows functioning decision, summary, response and **both LLM evaluations**, with versions recorded: decision, summary and response are verified live with real versions (req-414, Phase 3). **Still needs the HQ33/HQ34 judge endpoints**; then switch both judges to `live` in Pipeline Config and rerun.
- [x] Incomplete ticket yields safe clarification/review (req-417, live-p3-3), and low-quality flags persist through aggregation (threat, escalation and out-of-scope guards above; mock MOCK-03/04/14).
- [x] Timeout, refusal, invalid output and mismatched IDs produce typed failures or review; unavailable stages are skipped, never falsely complete (live-nokey, live-down, mock pack).
- [x] Branches and mock mode retained for offline reproduction; sanitized export and run logs supplied.

## Unresolved / needs approval

* Judge endpoint location: config assumes the WS1 host (`host.docker.internal:8000`) for `/v1/evaluations/*`; change `live_base_urls` if WS3 runs elsewhere.
* Approved runtime: rerun on the shared n8n server or the course lab (HQ36/HQ37). `host.docker.internal` is a Docker Desktop name, so live base URLs must point at a WS1 host reachable from that server. Keep the default `mode` on `mock` there: the webhook has no auth, and a live default would let anyone spend the API credits.
* Full 30-ticket live run (`scripts/live_smoke.py --via-n8n --all`, about $0.03) deferred until judges or the shared runtime are ready.
* Live timeouts (30 s decision, 45 s generation/judges) and the retry budget (2 tries, transport failures only).

🤖 Generated with [Claude Code](https://claude.com/claude-code)
