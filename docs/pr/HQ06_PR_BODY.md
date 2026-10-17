Refs decision-inference-research/HQ#32

Parent: decision-inference-research/HQ#10 (HQ55). Requirements: decision-inference-research/HQ#17 (HQ28), decision-inference-research/HQ#18 (HQ29), decision-inference-research/HQ#21 (HQ32), decision-inference-research/HQ#22 (HQ33), decision-inference-research/HQ#26 (HQ41).

Stacked on HQ05. Merge in order: HQ02 → HQ03 → HQ04 → HQ05 → HQ06.

**HQ06: live endpoints wired into the n8n workflow.** No workflow redesign: the HQ05 orchestrator switches to live through **Pipeline Config** (`mode: live`, or `"mode":"live"` per ticket) and calls the WS1 FastAPI host at `host.docker.internal:8000`. Orchestration stays in n8n.

## What is live and what is not

| Stage | Live target | Status in this PR |
|---|---|---|
| Decision (HQ02) | `POST /v1/decisions` | Wired to WS1. **No real Jev call yet: no `TYPESAFE_API_KEY` was available.** |
| Agent summary (HQ03) | `POST /v1/summaries` | Wired to WS1. **No real gpt-4o-mini call yet: no `OPENAI_API_KEY`.** |
| Customer response (HQ04) | `POST /v1/customer-responses` | Wired to WS1. Same as above. |
| Summary judge (HQ07) | `POST /v1/evaluations/summary` | **Stubbed**: endpoint not implemented yet. Served by the mock and flagged `summary_evaluation:served_by_mock_in_live_mode`. |
| Response judge (HQ08) | `POST /v1/evaluations/response` | **Stubbed**, flagged the same way. |

A stage served by the mock in a live run always adds a review reason, so no live run can come back `completed` until every stage is really live.

## Changes

* `tests/workflows/ws1_stub_provider_server.py`: runs the real WS1 app (`create_app`) with only Jev and OpenAI replaced by `httpx.MockTransport`, the same pattern as `tests/conftest.py`. WS1 request validation, Jev mapping, generation flow, grounding guards and envelopes all run for real. Model versions read `jev-STUB-not-live` / `gpt-4o-mini-STUB-not-live`.
* `tests/workflows/runs/hq06-live-runs.json`: the live run log below (requests, final `result.v1`, routes).
* Runbook: "Mock and live" and "Live run against WS1" in `workflows/README.md`.

## Live evidence (local n8n 2.43.7 → WS1 on the host, Oct 17, 2026)

| Run | Setup | Final | Route | Notes |
|---|---|---|---|---|
| live-nokey-01 | Real WS1, no keys | failed, HTTP 503 | `dependency_unavailable` | `provider_not_configured: TYPESAFE_API_KEY is not set`; four downstream stages `skipped` |
| live-nokey-02 | Real WS1, no keys, incomplete ticket | failed, HTTP 503 | `dependency_unavailable` | Same typed failure; nothing skipped is shown as run |
| live-nokey-03 | Live mode, whitespace description | failed, HTTP 400 | `rejected_invalid_input` | No stage called |
| live-stub-01 | Real WS1 code, faked providers | needs_review, 200 | `review_other` | All five stages usable; only reasons are the two stubbed judges |
| live-stub-02 | Same, `not working. please help.` | needs_review, 200 | `review_incomplete_ticket` | WS1 maps Jev to `unclear` / `request_clarification` with three missing items; clarification drafts still judged |
| live-stub-03 | Same, draft claims a refund was processed | needs_review, 200 | `review_quality_flagged` | WS1 guards `possible_unsupported_action_claim`, `timeline_not_in_supplied_policy` persist through aggregation |
| live-down-01 | WS1 stopped | failed, HTTP 503 | `dependency_unavailable` | `ECONNREFUSED`, retried once (bounded), typed `PROVIDER_UNAVAILABLE` |

Every run kept `request_id`, `support_ticket_id` and artifact correlation; the run log (`shopnest_ticket_runs`) records stage sources, stage HTTP codes and component versions per run.

Independent endpoint smoke before wiring: `GET /healthz` from the host and from inside the n8n container both returned 200.

## Tests

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest` | **183 passed, 2 skipped** |
| Mock regression: `python3 tests/workflows/run_scenarios.py` | **21 / 21 passed**, including judge timeout, conflicting verdict/score, 504 no-body and transport errors |
| Live runs above | Expected route on all 7 |

## Acceptance status (honest)

- [ ] Normal live ticket shows functioning decision, summary, response and **both LLM evaluations**: **not met yet.** It needs API keys and the HQ07/HQ08 judge endpoints. Wiring is in place; rerun live-stub-01's request with keys and real judges.
- [x] Incomplete ticket yields safe clarification/review, and quality flags persist (live-stub-02, live-stub-03, mock MOCK-02/03/04/14).
- [x] Timeout, refusal, invalid output and mismatched IDs produce typed failures or review; unavailable stages are skipped, never falsely complete (live-nokey, live-down, mock pack).
- [x] Branches and mock mode retained for offline reproduction; sanitized export and run log supplied.

## Unresolved / needs approval

* API keys and a spend budget for the first real live run (Jev + gpt-4o-mini).
* Judge endpoint location: config assumes the WS1 host (`host.docker.internal:8000`) for `/v1/evaluations/*`; change `live_base_urls` if WS3 runs elsewhere.
* Live timeouts (30 s decision, 45 s generation/judges) and the retry budget (2 tries, transport failures only).
* Course-lab connectivity (HQ11): `host.docker.internal` is a Docker Desktop name; the lab needs its own base URLs.
