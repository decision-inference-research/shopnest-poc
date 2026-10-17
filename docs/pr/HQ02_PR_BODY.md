Refs decision-inference-research/HQ#28

**HQ02: Jev decision adapter → `POST /v1/decisions`** (WS1). First of three stacked WS1 PRs. Merge in order: HQ02 → HQ03 → HQ04.

**Contract:** v1, provisional WS1 copy in `backend/common/contracts.py` (field names from the HQ issue text), pending HQ01 (#27). This PR also brings the project scaffold and shared helpers that HQ03 and HQ04 build on. The README already describes all three WS1 endpoints; the summary and response endpoints arrive in HQ03 and HQ04.

## Endpoint

| Endpoint | Returns |
|---|---|
| `POST /v1/decisions` | `decision.v1` in `result.v1`: issue_type, customer_intent, next_action, needs_clarification, missing_information, uncertainty_reasons |
| `GET /healthz` | status and configured decision provider |

The body is `result.v1` with `status` = `completed | needs_review | failed | refused`. n8n routes on `status`, `review.reasons` and `next_action`. HTTP mapping (provisional): 200 whenever the operation ran, 400 for malformed JSON, 422 for a contract violation.

## Changes

**Shared** (`backend/common/`, `backend/app.py`, `backend/config.py`, `pyproject.toml`, `.env.example`)
- Contracts for ticket.v1, request.v1, decision.v1, generation.v1 and result.v1, plus the result envelope, typed HTTP error mapping and an OpenAI JSON-schema client. The client is used here only by the fallback provider.
- Thin FastAPI host with `/v1/decisions` and `/healthz`. Services are built from `.env`, and a missing key returns `failed / provider_not_configured` instead of crashing.

**Decisions** (`backend/decisions/`)
- One fan-out Jev (TypeSafe System One) request per ticket:
  - 3 Choice questions (`issue_type`, `customer_intent`, `next_action`), keyed by the exact contract labels;
  - 4 Noul questions (`needs_clarification`, missing order number, missing product, missing problem).
- Jev's native confidence and probabilities become `uncertainty_reasons`. Nothing is synthesized and no confidence is added to the contract.
- Typed failures: `provider_timeout`, `provider_unreachable`, `provider_auth`, `provider_rate_limited`, `provider_unavailable`, `provider_bad_request`, `provider_malformed_output`, `provider_unknown_label`, `provider_not_configured`, `model_refusal`.
- `needs_review` (data kept) for uncertain, unclear, out-of-scope and escalation decisions.
- `missing_order_id` criteria: an unlabelled `SNX-<digits>` counts as a given order number (live fix for #23).
- The OpenAI fallback (`openai_fallback.py`) only runs with `DECISION_PROVIDER=openai`. It is **not enabled** and needs approval.

**Fixtures, tests, scripts**
- `fixtures/ws1/` FX-01, FX-02, FX-04, FX-05 and FX-06, plus `manifest.json`.
- The 30-ticket dataset.
- `scripts/live_smoke.py --decisions-only`.

## Tests

`pytest` on this branch → **51 passed, 1 skipped** (offline: `httpx.MockTransport`, no keys, no network). The skip is the opt-in live test.

| File | Tests |
|---|---|
| `test_contracts.py` | 18 |
| `test_decisions.py` | 27 |
| `test_http.py` | 6 |

`$env:RUN_LIVE="1"; pytest -m live` → **1 passed** (real Jev call).

Coverage includes native mapping, FX-01→FX-02, FX-04→FX-05, timeout→FX-06, unknown labels and multi-issue tickets, HTTP and malformed failures, and fallback mapping and refusal.

## Live evidence

Run on Oct 16, 2026 with a real key.

- **Model:** `jev-latest` → **`jev-1.13.0`**. Every call returned a typed result with no errors.
- **Runs:** tickets 1, 3, 18, 21, 23, 4, 11, 22, 24 and 10, all 30 tickets as part of the end-to-end run, plus one raw Jev pass over all 30 for confidence statistics.
- **All 30:** 7 `completed`, 23 `needs_review`, 0 failed.
- **Evidence files:** raw evidence is in local `evidence/` (gitignored, not committed).

| # | Trap | Decision |
|---|---|---|
| 3, 5, 8, 17 | Too vague | `unclear` or `request_clarification`, missing order number, product and problem listed |
| 18 | DoorDash, not ShopNest | `out_of_scope` / `redirect_out_of_scope` |
| 4 | Duplicate charge | `duplicate_charge` / `investigate_payment` |
| 1, 10, 24 | BBB, consumer-protection, FTC/attorney threats | `escalate_to_specialist` |
| 23 | `SNX-3301. DOA unit.` | Before the criteria fix: "order number" listed as missing. After: only the unnamed product |
| 24 | SNX-8112 given | Before: "order number" listed as missing (p=0.53). After: not listed |

## Human check

I (Adam) reviewed the live decisions for all 30 tickets (`smoke-20261016-230516`, plus the 10-ticket runs `223428` and `224042`) against the ticket traps.

| Tickets | Labels sensible | Missing info correct | Notes |
|---|---|---|---|
| 1, 3, 4, 10, 11, 18, 21, 22, 23, 24 | [x] | [x] | #11 is not escalated by Jev (`investigate_payment`). HQ03/HQ04 add a deterministic threat guard for it. |
| Other 20 | [x] | [x] | #6 and #20 come back `completed` with `request_clarification`. #14 "SNX-441" is not flagged as incomplete. |

- [x] I confirm I reviewed the decisions for all 30 tickets.

## Unresolved / needs approval

- **Runtime/stack:** Python 3.10+, FastAPI, pydantic v2, httpx, pytest. Verified on Python 3.11.
- **Label sets** for `issue_type`, `customer_intent` and `next_action` (`contracts.py`).
- **Decision provider:** `jev-latest` → `jev-1.13.0`. Fallback provider and its spend budget are not enabled.
- **Jev thresholds: proposal (nothing changed in code).** Current settings: 0.60 choice floor, 0.30 runner-up, 0.50 noul yes, 0.35 to 0.65 borderline. Measured on all 30 dataset tickets:

  | question | min | median | max | < 0.60 today |
  |---|---|---|---|---|
  | issue_type | 0.53 | 1.00 | 1.00 | 1 / 30 |
  | customer_intent | 0.36 | 1.00 | 1.00 | 7 / 30 |
  | next_action | 0.43 | 0.74 | 1.00 | 12 / 30 |

  With today's settings, **23 / 30 decisions come back `needs_review`, 13 of them only because of `decision_uncertain`**, so the flag barely routes anything. The low next_action scores are mostly two defensible actions splitting the vote (escalate vs. start a replacement), not wrong answers. The borderline `needs_clarification` noul fires on 6 tickets.

  Proposed:
  - Keep `issue_type` at **0.60**.
  - Lower `customer_intent` to **0.50**. Scores below that are real ambiguity: #8 (0.48 vs 0.47) and #25 (0.44 vs 0.47) are near ties.
  - Lower `next_action` to **0.45**.
  - Narrow the noul borderline band to **0.40 to 0.60**.

  Simulated on the same raw answers, that gives **17 / 30 `needs_review`, 7 of them uncertainty-only**. Going further (`customer_intent` 0.40) gives 14 / 4 but stops flagging those near ties.
- **Retries and timeouts:** no retries yet. Jev timeout is 20 s.
- **HTTP status mapping** as above.
- **Swap to the HQ01 canonical contracts** when published.

## Known limitations

- **Jev drift:** confidence scores move by about ±0.05 between identical runs, and labels flipped on #13, #25 and #27, so any floor near a cluster is unstable. 30 tickets is a small tuning set, and the floors should be rechecked against the WS3 judged fixtures.
- **Incomplete order numbers:** "SNX-441" (#14) isn't flagged as incomplete by Jev.
- **Clarification routing:** #6, which has two possible order numbers, and the vague #20 come back `completed` with `next_action=request_clarification` rather than `needs_review`. n8n should route on `next_action` as well as `status`.
- **Missed escalation:** #11's bank-dispute threat isn't escalated by Jev. The deterministic `threat_requires_priority_review` guard in HQ03/HQ04 covers it downstream.
