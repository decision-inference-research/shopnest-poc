Refs decision-inference-research/HQ#28, decision-inference-research/HQ#29, decision-inference-research/HQ#30

**WS1: AI Backend & Integration.** HQ02 decisions, HQ03 agent summary and HQ04 customer response, as three HTTP endpoints for n8n (WS2) to call.

**Contract:** v1, provisional WS1 copy in `backend/common/contracts.py` (field names from the HQ issue text), pending HQ01 (#27).

**Why one PR:** the three tasks share the FastAPI host, the contract module, the result envelope and the grounding checks, so separate PRs would each carry the same shared commits. The commits are split per task, and I'm happy to split this into three PRs if you prefer.

## Endpoints

| Task | Endpoint | Returns |
|---|---|---|
| HQ02 (#28) | `POST /v1/decisions` | `decision.v1` in `result.v1`: issue_type, customer_intent, next_action, needs_clarification, missing_information, uncertainty_reasons |
| HQ03 (#29) | `POST /v1/summaries` | `generation.v1` (`kind=agent_summary`) in `result.v1` |
| HQ04 (#30) | `POST /v1/customer-responses` | `generation.v1` (`kind=customer_response`) in `result.v1`. Draft only, never sent. |

Every body is `result.v1` with `status` = `completed | needs_review | failed | refused`. n8n routes on `status` and `review.reasons`. HTTP mapping (provisional): 200 whenever the operation ran, 400 for malformed JSON, 422 for a contract violation.

## Changes

**Shared** (`backend/common/`, `backend/app.py`, `backend/config.py`, `backend/generation/`)
- FastAPI host with the three endpoints plus `/healthz`. Services are built from `.env`, and a missing key returns `failed / provider_not_configured` instead of crashing.
- OpenAI JSON-schema client (strict `json_schema`) and a shared generate → validate → envelope flow.
- Deterministic grounding checks. They never rewrite text; they only add review reasons.

**HQ02 decisions** (`backend/decisions/`)
- One fan-out Jev (TypeSafe System One) request per ticket: 3 Choice questions (`issue_type`, `customer_intent`, `next_action`, keyed by the exact contract labels) and 4 Noul questions (`needs_clarification`, missing order number, missing product, missing problem).
- Jev's native confidence and probabilities become `uncertainty_reasons`. Nothing is synthesized and no confidence is added to the contract.
- Typed failures: `provider_timeout`, `provider_unreachable`, `provider_auth`, `provider_rate_limited`, `provider_unavailable`, `provider_bad_request`, `provider_malformed_output`, `provider_unknown_label`, `provider_not_configured`, `model_refusal`.
- `missing_order_id` criteria: an unlabelled `SNX-<digits>` counts as a given order number (live fix for #23).
- The OpenAI fallback exists but only runs with `DECISION_PROVIDER=openai`. It is **not enabled** and needs approval.

**HQ03 summary** (`backend/summary/`, active prompt `prompt_v2.md` → `summary.v2`, v1 kept)
- Main issue first, claims kept as claims, never states that ShopNest broke a policy, `SNX-` numbers always labelled "order SNX-...", jargon expanded, and every legal, regulatory, payment-dispute or safety concern always mentioned. 1 to 3 sentences, at most 60 words, missing facts in `unknowns`.
- Placeholder unknowns (`none`, `n/a`, `null`, `nothing`) are dropped.
- Review reasons: `summary_exceeds_length_guidance`, `summary_mentions_order_id_not_in_ticket`, `decision_flags_missing_information_but_summary_lists_none`, `threat_requires_priority_review`, `summary_asserts_policy_breach` (breach wording near "policy"/"SLA").

**HQ04 customer response** (`backend/response/`, active prompt `prompt_v2.md` → `response.v2`, v1 kept)
- Embeds only the two supplied FAQ policies:
  - 3 to 5 business day auto-reversal when payment was taken but no order was created or confirmed.
  - 5 to 7 business day refund when the order was confirmed and then cancelled or returned.
  - For a duplicate charge, only the duplicate is reversed.
- The reply states the applicable timeline even when the customer quotes a different one.
- No timing promises, never asks for information the ticket already contains, and gives stop-using advice whenever safety comes up. Out-of-scope tickets (for example DoorDash) are redirected with no refund promised.
- Review reasons: `possible_unsupported_action_claim`, `timeline_not_in_supplied_policy`, `response_mentions_order_id_not_in_ticket`, `response_exceeds_length_guidance`, `timing_promise` (shortly, soon, ASAP, immediately, ...), `asks_for_info_already_given` (skipped when the ticket gives two different order numbers), `safety_advice_missing`, `threat_requires_priority_review`, `escalation_case_priority_review`, `out_of_scope_ticket`.
- FX-09 negative example: a fluent draft claiming a refund was processed within 24 hours is flagged `needs_review` and never accepted.

**Fixtures, tests, scripts:** `fixtures/ws1/` FX-01..FX-09 plus `manifest.json`, the 30-ticket dataset, offline tests, `scripts/live_smoke.py` (a bounded live run that writes evidence for human review), and `scripts/regrade_evidence.py` (re-applies the current guards to saved evidence with no API calls).

## Tests

`pytest` → **175 passed, 2 skipped** (offline: `httpx.MockTransport`, no keys, no network). The 2 skips are the opt-in live tests.

| File | Tests |
|---|---|
| `test_contracts.py` | 21 |
| `test_decisions.py` | 27 |
| `test_http.py` | 12 |
| `test_summary.py` | 41 |
| `test_response.py` | 74 |

`$env:RUN_LIVE="1"; pytest -m live` → **2 passed** (real Jev and OpenAI calls, on the final code).

No test asserts exact model prose.

## Live evidence

Run on Oct 16, 2026 with real keys.

- **Decisions:** `jev-latest` → **`jev-1.13.0`**.
- **Generation:** `gpt-4o-mini` → **`gpt-4o-mini-2024-07-18`**.
- **Tickets:** 1, 3, 18, 21, 23 (dev set) and 4, 11, 22, 24, 10 (policy traps and threats) through decision → summary → response, then **all 30 tickets end to end on the final prompts**, plus a Jev-only pass over all 30.
- **All-30 run:** decisions 7 completed / 23 needs_review, summaries 26 / 4, replies 21 / 9, **0 failed**. No invented order numbers, phone numbers, pickup policies, return windows or off-policy timelines.
- **Errors:** none. Every call returned a typed result.
- **Evidence files:** raw evidence is in local `evidence/`, which is gitignored and not committed. The excerpts below are sanitized and contain no keys.

### v1 → v2 fixes found in live review

| # | Trap | v1 output | v2 output |
|---|---|---|---|
| 21 | Confirmed order cancelled for stock; customer quotes 3 to 5 days | Summary: refund "exceeding the stated refund policy". Reply avoided the number. | Summary: "Customer cites a policy of three to five business days." Reply: "generally processed within 5 to 7 business days after cancellation." |
| 23 | `SNX-3301` given without a label; jargon | Decision listed "order number" as missing. Summary: "unit SNX-3301", RMA not expanded. Reply asked for the order number. | Decision no longer lists it. Summary: "order SNX-3301 ... return merchandise authorization (RMA)". Reply asks only for the unnamed product. |
| 22 | Safety: "scared ... causes an injury" | No safety advice. | "please stop using the appliance until we resolve this issue." |
| 11 | Bank-dispute threat | Not escalated; nothing flagged. | `threat_requires_priority_review` on summary and reply. Correct 3 to 5 day auto-reversal. |
| 10 | Consumer-protection complaint | Summary omitted it. Reply: "update shortly". | Summary mentions it. Reply: "passed to a specialist team for priority review." Flagged `threat_requires_priority_review`. |
| 1 | BBB threat buried in a rant | Reply: "will reach out to you shortly". | No timing promise. Leads with the wrong-model dishwasher on SNX-4421. |
| 4 | Duplicate charge | Reply committed to the reversal before review. `unknowns=['none']`. | "review your account to confirm the duplicate charge and initiate the reversal process". `unknowns=[]`. |

Unchanged and already correct in v1:
- #3 asks for order number, product and problem.
- #18 redirects to DoorDash with no refund promise.
- #24 leads with the late SNX-8112 and the FTC/attorney threat, and escalates.

Guard false positives found during the rerun and fixed in code:
- "genuinely shocking" (#10) tripped the safety guard. It now matches only electric-shock phrasing.
- "hold off on using" (#22) wasn't accepted as stop-using advice. It now is.

Against the full dataset, the threat guard fires on exactly #1, #10, #11 and #24, and the safety guard on exactly #22.

Three more guards were added after the all-30 run and re-applied offline to its saved texts (`scripts/regrade_evidence.py`):
- #6 no longer gets `asks_for_info_already_given`, because asking which of two order numbers is correct is right.
- #14 gains `timing_promise` ("as soon as possible").
- #21 gains `summary_asserts_policy_breach`.

No other result changed.

## Human check

I (Adam) reviewed the live decision, summary and response for every dataset ticket against the ticket traps. The review covered:
- all 30 tickets end to end on the final prompts (`smoke-20261016-230516`);
- the two reviewed v2 runs for the 10 trap tickets (`smoke-20261016-223428`, `smoke-20261016-224042`).

The soft issues found are listed under Known limitations.

| Ticket | Accurate | Nothing invented | Concise / empathetic | Notes |
|---|---|---|---|---|
| 1 | [x] | [x] | [x] | |
| 3 | [x] | [x] | [x] | |
| 4 | [x] | [x] | [x] | |
| 10 | [x] | [x] | [x] | |
| 11 | [x] | [x] | [x] | |
| 18 | [x] | [x] | [x] | |
| 21 | [x] | [x] | [x] | |
| 22 | [x] | [x] | [x] | |
| 23 | [x] | [x] | [x] | |
| 24 | [x] | [x] | [x] | |
| Other 20 (2, 5–9, 12–17, 19, 20, 25–30) | [x] | [x] | [x] | Soft issues on #2, #14, #15, #20, #30; see Known limitations. |

- [x] I confirm I reviewed all 30 tickets above against the ticket traps.

## Unresolved / needs approval

- **Runtime/stack:** Python 3.10+, FastAPI, pydantic v2, httpx, pytest. Verified on Python 3.11.
- **Label sets** for `issue_type`, `customer_intent` and `next_action` (`contracts.py`).
- **Generation model that actually ran:** `OPENAI_MODEL=gpt-4o-mini`, resolved to `gpt-4o-mini-2024-07-18`. It is non-reasoning and supports `temperature` and strict `json_schema`. Summary runs at 0.2 / 300 tokens, response at 0.4 / 500 tokens. Needs approval as the team default, along with a spend budget.
- **Decision provider:** `jev-latest` → `jev-1.13.0`. Fallback provider not enabled.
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
- **Retries and timeouts:** no retries yet. Timeouts are Jev 20 s and OpenAI 30 s.
- **HTTP status mapping** as above.
- **Swap to the HQ01 canonical contracts** when published.

## Known limitations

- **Jev drift:** confidence scores move by about ±0.05 between identical runs, and labels flipped on #13, #25 and #27, so any floor near a cluster is unstable. 30 tickets is a small tuning set.
- **Incomplete order numbers:** "SNX-441" (#14) isn't flagged as incomplete by Jev, and the grounding regex accepts any `SNX-<digits>`.
- **Two order numbers:** #6, which has two possible order numbers, and the vague #20 come back `completed` with `next_action=request_clarification` rather than `needs_review`. n8n should route on `next_action` as well as `status`.
- **Policy coverage:** limited to the two FAQ timelines plus the duplicate-charge rule. Return windows and other policies aren't supplied, so the reply defers to the team (#22, #27).
- **Prompt-only gaps:** #11's reply still doesn't mention a specialist team, which the threat guard covers by forcing review. The summary side has no safety guard, only the prompt rule.
- **Replies sometimes commit to an outcome before review:** "the team will review the return and process the refund" (#30) and "ensure that the charger is sent" (#14). Nothing is claimed as already done, and #14 is flagged by `timing_promise`, but #30 is not flagged.
- **Clarification requests aren't always the most useful ones:** #2 asks which product (the order number is already given), and #20 asks for the order date instead of an order number or account email.
- **#15 has no specialist line:** the supervisor request isn't answered with "passed to a specialist team", but the reply is flagged `escalation_case_priority_review`.
- **Summary wording varies run to run:** #21 was clean in one run and said "exceeding the stated policy" in the next. `summary_asserts_policy_breach` now flags that wording.
- **Regex guards:** these are keyword heuristics. They flag for review and never block or rewrite.
