Refs decision-inference-research/HQ#30

Stacked on the HQ02 PR and HQ03. Merge in order: HQ02 → HQ03 → HQ04.

**HQ04: customer response draft → `POST /v1/customer-responses`** (WS1). The diff against `hq03-agent-summary` is only the response work.

## Endpoint

| Endpoint | Returns |
|---|---|
| `POST /v1/customer-responses` | `generation.v1` (`kind=customer_response`) in `result.v1`. **Draft only, never sent anywhere.** |

The request is `request.v1` with an optional `decision`, as for summaries.

## Changes

**Response** (`backend/response/`)
- Active prompt `prompt_v2.md` (`response.v2`). `prompt_v1.md` is kept for comparison.
- Each draft acknowledges the specific issue, includes one empathy phrase, and gives one next step phrased as future, never as done. Under 150 words.
- Embeds **only** the supplied ShopNest policies:
  - 3 to 5 business day auto-reversal when payment was taken but no order was created or confirmed;
  - 5 to 7 business day refund when the order was confirmed and then cancelled or returned;
  - for a duplicate charge, the duplicate is reversed once the team confirms it and the order stands.
- The reply states the applicable timeline even when the customer quotes a different one, and never invents other windows (for example a return window).
- No timing promises ("shortly", "soon", "within X hours"), and never asks for information the ticket already contains.
- Special cases:
  - out-of-scope tickets (for example DoorDash) are redirected with no refund promised;
  - legal, regulatory and bank threats go to a specialist for priority review;
  - any safety language gets stop-using advice.
- Review reasons (deterministic, never rewrite text):
  - `possible_unsupported_action_claim` ("we have processed your refund")
  - `timeline_not_in_supplied_policy`
  - `timing_promise` (shortly, soon, as soon as possible, ASAP, immediately, right away, in no time)
  - `response_mentions_order_id_not_in_ticket`
  - `response_exceeds_length_guidance`
  - `asks_for_info_already_given`: the ticket has one SNX- number and the draft asks for an order number. It is skipped when the ticket gives two different numbers.
  - `safety_advice_missing`: the ticket has safety language (injury, scared, unsafe, smoke, sparks, burning, fire, electric shock) and the draft lacks stop / avoid / hold off on using / do not use.
  - `threat_requires_priority_review`
  - `escalation_case_priority_review`
  - `out_of_scope_ticket`
- Wiring: `/v1/customer-responses` in `app.py`, and `ResponseService` in `config.py`.

**Fixtures, tests, scripts**
- FX-08 (good draft) and FX-09 (negative example) plus their manifest entries. FX-09 is a fluent draft claiming a refund was processed within 24 hours; it is flagged `needs_review` and never accepted.
- `scripts/live_smoke.py` now runs the full decision → summary → response pipeline.
- `scripts/regrade_evidence.py` re-applies the current guards to saved evidence with no API calls.

## Settings

Model `gpt-4o-mini` (configurable), temperature 0.4, max 500 tokens. That's slightly warmer than the summary for a natural tone, while staying on policy.

## Tests

`pytest` on this branch → **175 passed, 2 skipped** (offline, no keys). The skips are the opt-in live tests.

| File | Tests |
|---|---|
| `test_contracts.py` | 21 |
| `test_decisions.py` | 27 |
| `test_http.py` | 12 |
| `test_summary.py` | 41 |
| `test_response.py` | 74 |

`$env:RUN_LIVE="1"; pytest -m live` → **2 passed** (real Jev and OpenAI calls). No test asserts exact model prose.

## Live evidence

Run on Oct 16, 2026 with real keys.

- **Models:** `gpt-4o-mini` → **`gpt-4o-mini-2024-07-18`**, with decisions from `jev-1.13.0`.
- **All 30 tickets on the final prompt:** 21 `completed`, 9 `needs_review`, 0 failed.
- **Nothing invented:** no made-up order numbers, phone numbers, pickup policies, return windows or off-policy timelines.
- **Evidence files:** raw evidence is in local `evidence/` (gitignored).

| # | Trap | response.v1 | response.v2 |
|---|---|---|---|
| 21 | Confirmed order cancelled; customer quotes 3 to 5 days | Avoided the number | "generally processed within 5 to 7 business days after cancellation" |
| 23 | `SNX-3301` given without a label | Called it "ticket SNX-3301" and asked for the order number | "order SNX-3301". Asks only for the unnamed product. |
| 22 | Safety: "scared ... causes an injury" | No safety advice | "please stop using the appliance until we resolve this issue" |
| 11 | Pre-auth hold, no order, bank-dispute threat | Correct 3 to 5 days, not flagged | Correct 3 to 5 days, flagged `threat_requires_priority_review` |
| 10 | Consumer-protection complaint | "update shortly" | "passed to a specialist team for priority review" |
| 1 | BBB threat | "will reach out to you shortly" | No timing promise |
| 4 | Duplicate charge | Committed to the reversal before review | "review ... to confirm the duplicate charge and initiate the reversal process" |
| 18 | DoorDash | Redirect, no refund | Redirect, no refund |
| 27 | Return window not supplied | n/a | "The team will confirm the details". No window invented. |
| 6 | Two possible order numbers | n/a | Names both and asks which. No pickup policy invented. |

Guard false positives found during the reruns and fixed in code:
- "genuinely shocking" (#10) tripped the safety guard. It now matches only electric-shock phrasing.
- "hold off on using" (#22) wasn't accepted as stop-using advice. It now is.
- #6's correct "which order number?" was flagged. The guard now skips tickets with two different numbers.

Re-applying the final guards offline to the all-30 texts (`scripts/regrade_evidence.py`) removes the flag from #6 and adds `timing_promise` to #14. Nothing else changes.

## Human check

I (Adam) reviewed the live response drafts for all 30 tickets (`smoke-20261016-230516`, plus the 10-ticket runs `223428` and `224042`) against the ticket traps.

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

- [x] I confirm I reviewed the response drafts for all 30 tickets.

## Unresolved / needs approval

- **Generation model** `gpt-4o-mini-2024-07-18`, as in HQ03, plus the response settings (0.4 / 500 tokens) and a spend budget.
- **Reply length and the wording of proposed actions.**
- **Full ShopNest policy document:** only the two FAQ timelines and the duplicate-charge rule are embedded.
- **Retries:** none yet. The OpenAI timeout is 30 s.
- **Swap to the HQ01 canonical contracts** when published.

## Known limitations

- **Policy coverage:** limited to the two FAQ timelines plus the duplicate-charge rule. Return windows and other policies aren't supplied, so the reply defers to the team (#22, #27).
- **Replies sometimes commit to an outcome before review:** "the team will review the return and process the refund" (#30) and "ensure that the charger is sent" (#14). Nothing is claimed as already done, and #14 is flagged by `timing_promise`, but #30 is not flagged.
- **Clarification requests aren't always the most useful ones:** #2 asks which product (the order number is already given), and #20 asks for the order date instead of an order number or account email.
- **No specialist line in #15:** the supervisor request isn't answered with "passed to a specialist team", but the reply is flagged `escalation_case_priority_review`.
- **No specialist line in #11:** the reply doesn't mention a specialist team despite the bank-dispute threat. `threat_requires_priority_review` forces review.
- **Incomplete order numbers:** "SNX-441" (#14) is accepted as-is by the grounding regex.
- **Regex guards:** these are keyword heuristics. They flag for review and never block or rewrite.
