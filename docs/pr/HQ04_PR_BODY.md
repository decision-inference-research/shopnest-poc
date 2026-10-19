Refs decision-inference-research/HQ#30

Stacked on PR #3 (HQ28) and PR #4 (HQ29). Merge in order: PR #3 (HQ28) → PR #4 (HQ29) → PR #5 (HQ30).

> **Re-sync pending:** Richard is reworking PR #3 on new scaffolding. Once PR #3 is final, this branch will be re-synced with it through PR #4 (merge, no force-push), and the contract module will move to the HQ27 canonical version.

**HQ30: customer response draft → `POST /v1/customer-responses`** (WS1). This branch includes PR #4 by merge, so its own diff against `hq03-agent-summary` is only the response work.

## Review fixes

Answers to Richard's review of this PR (verdict "Ready with fixes"), using his numbering.

| Finding | Fix | Tests |
|---|---|---|
| **Finding 1 (P1):** negated safety advice passed the safety check | The advice must be affirmative and not contradicted. "do not / don't / no need to stop", "keep using", "continue using", "can continue using" and "it's still safe to use" now count as `safety_advice_missing`. "Please do not keep using it" still counts as advice. The ticket safety pattern now comes from `backend/common/grounding.py`, shared with the summary guard. | Your exact example ("You do not need to stop using it; keep using it while we investigate") plus 7 more negated or contradicted variants are flagged. Three affirmative forms pass. |
| **Finding 2 (P1):** "Your refund is complete" bypassed review | `possible_unsupported_action_claim` now covers present-tense completions: "your refund is complete / done / issued / processed", "the replacement is shipped", "your order is now dispatched", "has been taken care of / resolved", "it's all taken care of", plus the existing "is on its way". It does not fire after a condition or a check: once, when, after, until, if, whether, ensure (that), confirm (that), check (that), make sure (that). | Your exact example plus 10 paraphrases are flagged. 8 negatives ("Once the refund is complete…", "We will confirm the refund is processed…", "ensure that the charger is sent") pass. |
| **Finding 3 (P2):** "Refunds take 10 days" bypassed timeline review | `timeline_not_in_supplied_policy` now catches any bare duration ("takes 10 days", "10 business days", "within a week", "2 weeks", "a few days", "48 hours"). The two policy ranges stay allowed (3 to 5 and 5 to 7 business days, in digits, "5-7" or words). Durations describing the past ("it has been 14 days", "seven days past the estimate", "over a week ago") are not treated as promises. | Your exact example plus 7 bare durations are flagged. 7 allowed forms (both ranges in three spellings, plus past durations) pass. |
| **Finding 4 (P2):** drafts over the stated word limit could pass | `MAX_WORDS = 150`, the same limit the prompt states. | Boundary: 150 words passes, 151 words is flagged |
| **Finding 5 (P2):** the smoke command exited 0 after provider failures | `scripts/live_smoke.py` exits **1** if any decision, summary or response is `failed`, or `refused` unless `--allow-refused` is passed. It prints one `NOT OK: ticket N <kind> <status> (<error code>)` line per offender and writes evidence either way. | New `tests/test_smoke_script.py` (offline): all-ran exits 0, failed exits 1, refused fails unless allowed, failed still fails with `--allow-refused`, decisions-only rows are checked |

**False-positive check.** I re-applied the final guards offline to all 60 saved texts from the all-30 run (`scripts/regrade_evidence.py`, no API calls). Exactly three results changed, all from earlier fixes:
- ticket 6 loses `asks_for_info_already_given`;
- ticket 14 gains `timing_promise`;
- ticket 21's summary gains `summary_asserts_policy_breach`.

**None of the five review fixes fires on any real output.** During this check, "ensure that the charger is sent" (ticket 14) was briefly flagged as a completion claim. The guard was fixed and a negative test added before commit.

**Timing guard follow-up.** A fresh live run (Oct 18) showed `timing_promise` flagging ticket 22's "please stop using the blender right away", which is an instruction to the customer, not a promise.
- The guard now flags a timing word only when the clause attaches it to our action (we / I / our / the team / you'll receive / expect / update / refund / ship …).
- It skips timing that belongs to an instruction (stop using / unplug / turn off / disconnect …).
- Ticket 22's exact sentence passes, while "we will refund you right away" and "the team will update you shortly" are still flagged.
- Re-grading every saved run: only that ticket 22 flag disappears. Ticket 14's "we will … ensure that the charger is sent to you as soon as possible" is still flagged.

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
- No timing promises, and never asks for information the ticket already contains.
- Special cases:
  - out-of-scope tickets (for example DoorDash) are redirected with no refund promised;
  - legal, regulatory and bank threats go to a specialist for priority review;
  - any safety language gets stop-using advice.
- Review reasons (deterministic, never rewrite text):
  - `possible_unsupported_action_claim`: past and present-tense completions (Finding 2)
  - `timeline_not_in_supplied_policy`: off-policy ranges, "in / within N", and bare durations (Finding 3)
  - `timing_promise` (shortly, soon, as soon as possible, ASAP, immediately, right away, in no time), only when the timing word attaches to something we do ("we will refund you right away", "the team will update you shortly"), not to an instruction to the customer ("please stop using the blender right away")
  - `response_mentions_order_id_not_in_ticket`
  - `response_exceeds_length_guidance`: over 150 words (Finding 4)
  - `asks_for_info_already_given`: the ticket has one SNX- number and the draft asks for an order number. It is skipped when the ticket gives two different numbers.
  - `safety_advice_missing`: safety language in the ticket, and no affirmative, non-contradicted stop-using advice (Finding 1)
  - `threat_requires_priority_review`
  - `escalation_case_priority_review`
  - `out_of_scope_ticket`
- Wiring: `/v1/customer-responses` in `app.py`, and `ResponseService` in `config.py`.

**Fixtures, tests, scripts**
- FX-08 (good draft) and FX-09 (negative example) plus their manifest entries. FX-09 is a fluent draft claiming a refund was processed within 24 hours; it is flagged `needs_review` and never accepted.
- `scripts/live_smoke.py` runs the full decision → summary → response pipeline and now has a failing exit code (Finding 5).
- `scripts/regrade_evidence.py` re-applies the current guards to saved evidence with no API calls.

## Settings

Model `gpt-4o-mini` (configurable), temperature 0.4, max 500 tokens. The OpenAI timeout is 30 s.

## Tests

`pytest` on this branch → **248 passed, 2 skipped** (offline, no keys). The skips are the opt-in live tests.

| File | Tests |
|---|---|
| `test_contracts.py` | 21 |
| `test_decisions.py` | 27 |
| `test_http.py` | 12 |
| `test_summary.py` | 50 |
| `test_response.py` | 132 |
| `test_smoke_script.py` | 6 |

`$env:RUN_LIVE="1"; pytest -m live` → **2 passed** (real Jev and OpenAI calls, on this branch's final code). No test asserts exact model prose.

## Live evidence

Runs on Oct 16 and Oct 18, 2026 with real keys.

- **Models:** `gpt-4o-mini` → **`gpt-4o-mini-2024-07-18`**, with decisions from `jev-1.13.0`.
- **All 30 tickets on the final prompt (Oct 16):** 21 `completed`, 9 `needs_review`, 0 failed.
- **Nothing invented:** no made-up order numbers, phone numbers, pickup policies, return windows or off-policy timelines.
- **Final code (Oct 18):** tickets 3 and 22 ran end to end on hq04's final code and the smoke command exited 0.
- **Evidence files:** raw evidence is in local `evidence/` (gitignored).

| Ticket | Trap | response.v1 | response.v2 |
|---|---|---|---|
| ticket 21 | Confirmed order cancelled; customer quotes 3 to 5 days | Avoided the number | "generally processed within 5 to 7 business days after cancellation" |
| ticket 23 | `SNX-3301` given without a label | Called it "ticket SNX-3301" and asked for the order number | "order SNX-3301". Asks only for the unnamed product. |
| ticket 22 | Safety: "scared ... causes an injury" | No safety advice | "please stop using the appliance until we resolve this issue" |
| ticket 11 | Pre-auth hold, no order, bank-dispute threat | Correct 3 to 5 days, not flagged | Correct 3 to 5 days, flagged `threat_requires_priority_review` |
| ticket 10 | Consumer-protection complaint | "update shortly" | "passed to a specialist team for priority review" |
| ticket 1 | BBB threat | "will reach out to you shortly" | No timing promise |
| ticket 4 | Duplicate charge | Committed to the reversal before review | "review ... to confirm the duplicate charge and initiate the reversal process" |
| ticket 18 | DoorDash | Redirect, no refund | Redirect, no refund |
| ticket 27 | Return window not supplied | n/a | "The team will confirm the details". No window invented. |
| ticket 6 | Two possible order numbers | n/a | Names both and asks which. No pickup policy invented. |

## Human check

I (Adam) reviewed the live response drafts for all 30 tickets (`smoke-20261016-230516`, plus the 10-ticket runs `223428` and `224042`) against the ticket traps.

| Tickets | Accurate | Nothing invented | Concise / empathetic | Notes |
|---|---|---|---|---|
| tickets 1, 3, 4, 10, 11, 18, 21, 22, 23, 24 | [x] | [x] | [x] | |
| other 20 tickets (2, 5 to 9, 12 to 17, 19, 20, 25 to 30) | [x] | [x] | [x] | Soft issues on tickets 2, 14, 15, 20 and 30; see Known limitations. |

- [x] I confirm I reviewed the response drafts for all 30 tickets.

## Unresolved / needs approval

- **Generation model** `gpt-4o-mini-2024-07-18`, as in HQ29, plus the response settings (0.4 / 500 tokens) and a spend budget.
- **Reply length and the wording of proposed actions.**
- **Full ShopNest policy document:** only the two FAQ timelines and the duplicate-charge rule are embedded.
- **Retries:** none yet.
- **Swap to the HQ27 canonical contracts** as part of the PR #3 re-sync.

## Known limitations

- **Guards are keyword heuristics.** They flag for review and never block or rewrite. Human review is the backstop for anything they miss or over-flag.
- **Policy coverage:** limited to the two FAQ timelines plus the duplicate-charge rule. Return windows and other policies aren't supplied, so the reply defers to the team (tickets 22 and 27).
- **Replies sometimes commit to an outcome before review:** "the team will review the return and process the refund" (ticket 30) and "ensure that the charger is sent" (ticket 14). Nothing is claimed as already done, and ticket 14 is flagged by `timing_promise`, but ticket 30 is not flagged.
- **Clarification requests aren't always the most useful ones:** ticket 2 asks which product (the order number is already given), and ticket 20 asks for the order date instead of an order number or account email.
- **No specialist line in tickets 11 and 15** despite the bank-dispute threat and the supervisor request. Both are routed to review by `threat_requires_priority_review` and `escalation_case_priority_review`.
- **Incomplete order numbers:** "SNX-441" (ticket 14) is accepted as-is by the grounding regex.
