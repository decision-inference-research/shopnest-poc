Refs decision-inference-research/HQ#30

Stacked on PR #3 (HQ28) and PR #4 (HQ29). Merge in order: PR #3 (HQ28) → PR #4 (HQ29) → PR #5 (HQ30).

> **Re-synced with PR #3:** this branch now includes PR #3 and PR #4 by merge (HQ27 baseline, HQ28 review fixes, HQ29 conformance), with no rebase and no force-push. Its own diff against `hq03-agent-summary` is the response work plus its HQ27 conformance.
>
> **PR #4 review round 3 merged in:** the shared safety pattern now recognizes injury descriptions ("a broken wrist", "broke my arm", concussion, stitches, emergency room), and a model output missing `unknowns` is `INVALID_PROVIDER_OUTPUT`. Both apply to responses too. Re-grading every saved run gives the same summary and response guard results as the previous head `ec8d466`.
>
> **PR #4 review round 4 merged in:** injuries with the body part as the subject ("my wrist broke", "his arm snapped", "my finger is bleeding") now arm the shared safety gate, so `safety_advice_missing` covers them too, and `live_smoke.py` exits 1 on unknown ticket IDs (before any API call) and on runs that exercise no ticket. hq04's response pipeline in `live_smoke.py` is kept.
>
> **PR #4 review round 5 merged in** (with Richard's `4bf84f8` / `750f37c`): the shared safety pattern now also recognizes modal and adverb injury states ("might be badly broken"), named relations ("my son's wrist"), "I broke a rib", "a hairline fracture in my wrist" and "cut her finger", so `safety_advice_missing` covers them too.

**HQ30: customer response draft → `POST /v1/customer-responses`** (WS1).

## Review fixes (round 3)

Answers to Richard's four inline findings on head `5bbecca` (a to d), then Leo's review of the same head.

| Finding | Fix | Tests |
|---|---|---|
| **Richard (a):** the apology exemption hides "Sorry we processed your refund" | **Fixed.** An apology now only exempts acknowledging a mistake the customer reported (wrong, incorrect, damaged, broken, late, by mistake …): "I'm sorry we sent the wrong item", "Unfortunately we shipped the wrong model". A refund, credit, reversal, replacement, approval or cancellation stays a claim after an apology. This flips one round-2 negative: "I'm sorry we cancelled your order by mistake" is now flagged. One exemption helper covers the actor, passive and coordinated patterns. | Your example verbatim + 5 paraphrases flagged / `needs_review` (incl. "I'm sorry we cancelled your order by mistake"); 3 mistake acknowledgements still pass ("sent the wrong item", "shipped the wrong model", "processed your order late"). The round-2 negatives now also assert at service level. |
| **Richard (b):** "after ten days" is treated as past, so "We will process your refund after ten days" is not flagged | **Fixed.** "been", "past" and "last" before a duration still mean the past. for / after / over / almost / nearly / than only do in a clearly past construction: a past verb in the clause ("it arrived after 10 days", "has been more than two weeks"), or "of waiting" / "I still haven't" after it. A future or modal verb (will, would, can, should, may, going to, 'll) or no verb at all makes it a timeline we were not given. | Your example verbatim + 6 flagged (incl. Leo's "no more than 10 business days", "less than two weeks", "pending for 10 business days", and "Refunds are processed after 10 days"); 7 past constructions not flagged ("It arrived after 10 days", "After 10 days of waiting …", "After 2 weeks I still haven't …", "has been pending for 10 days" …), plus every earlier allowed form. |
| **Richard (c):** "We have just processed your refund" is not caught | **Fixed.** Actor + optional have / has / 've + up to two adverbs (already, just, now, also, successfully, recently, "went / gone ahead and") + verb. | Your example verbatim + 6 paraphrases ("We've just processed", "I have just refunded", "We have now processed", Leo's "We have now refunded" and "We went ahead and refunded", "We've gone ahead and issued"). |
| **Richard (d):** the prompt lets ticket 30 promise to "process the refund" before eligibility is confirmed | **Fixed in the prompt.** New `prompt_v3.md` (`response.v3`) = v2 plus one rule: returns and refunds that need an eligibility review say the team will review the request and confirm the available options, never that the refund will be processed, issued or approved. v3 is active; `prompt_v2.md` is kept. FX-08 / FX-09 now carry `response.v3`. Live, ticket 30's v3 reply says "The team will review your return and confirm the available options" (see Live evidence). | Prompt test for the new rule. |
| **Leo P1-1:** the completed-action guard misses HQ27's FX-09 text and passive or team claims | **Fixed.** New patterns: a team subject ("Our team has processed your refund"), `initiated`, a coordinated verb ("We checked SN1234 and refunded your payment"), and passives with billing nouns, `a`/`an` and `was` / `were` / `'s been` ("The duplicate charge has been reversed", "Your account has been credited", "A refund was issued to your card"). "Your card was charged twice" and "Your payment was processed twice" describe the problem and stay unflagged. | HQ27's FX-09 text verbatim → `possible_unsupported_action_claim` + `timing_promise`; Leo's 5 probes verbatim + 3 paraphrases; 7 negatives, incl. Leo's "will be reversed once the team confirms it". |
| **Leo P1-2:** negated stop-using advice counts as safety advice | **Fixed.** Stop-using advice only counts when the words right before it are not a negator or a condition (don't, do not, no need to, needn't, shouldn't, never, not, if, when, unless). "keep on / carry on / go on using" now count as contradictions. | Leo's 4 probes verbatim + 3 paraphrases → `safety_advice_missing`; 3 affirmative forms still accepted, plus every earlier case. |
| **Leo P2-3:** Richard's four threads still open on `5bbecca` | Answered by (a) to (d) above. | |
| **Leo P2-4:** calendar timing promises and some durations pass | **Fixed.** `timing_promise` adds tomorrow, tonight, by Friday / end of day, next week, within the hour and "as soon as we can", still only when attached to our action. "today" and "this week" need a future verb, so "Thank you for contacting us today" is not a promise. Durations accept a hyphen ("30-day return window") and number words up to ninety. | 7 calendar promises flagged; 4 non-promises not flagged; 4 durations flagged ("30-day", "ninety days", "forty-five days", "14-day"). |
| **Leo:** branch not re-synced with PR #4 | **Fixed** by merge of `hq03-agent-summary`, incl. `4bf84f8` / `750f37c`. | |

**False-positive check (offline, no API calls):** every saved run before this round (11 `evidence/smoke-*.json` files: 61 summaries and 60 replies) was re-graded with the previous head `5bbecca` and the new head: **0 changes**. No saved draft or summary gains or loses a reason.

## HQ27 conformance

| Change | Detail |
|---|---|
| Served by the shared host | `/v1/customer-responses` goes through `backend.contract_app` with the WS1 component injected. Validation, limits, the 30 s deadline, `validate_result` and HTTP status come from the host. |
| Canonical envelope and errors | Same canonical codes, statuses and fixed messages as HQ29. A request without a `decision` gets 400 `INVALID_INPUT`. |
| **Guards on canonical signals** | The canonical labels have no `escalate_to_specialist` or `out_of_scope`. `escalation_case_priority_review` and `out_of_scope_ticket` now fire on the decision's fixed reasons (`ESCALATION_REASON`, `OUT_OF_SCOPE_REASON` from `backend/common/grounding.py`), which PR #3's Jev and fallback providers write. `route_to_agent` alone is not treated as an escalation. |
| Review signal kept downstream | A decision that needs review (HQ27 `decision_reasons`) adds `decision_requires_review` to the draft, through the shared generation flow. |
| Every result validated | Each response test runs its result through `validate_result("customer-responses", request, result)`. `scripts/live_smoke.py` now checks every live decision, summary and response with `validate_result`, shows the verdict in the evidence, and exits 1 on any contract violation. |
| Import policy | `live_smoke.py` imports `backend.config` inside `main()`, so loading the script (as `tests/test_smoke_script.py` does) pulls in no `.env` or provider client. A clean-interpreter test checks this. |
| Old evidence | `scripts/regrade_evidence.py` has a mapping shim from the provisional labels to canonical ones, using the agreed criteria. Old escalate and out-of-scope labels become the fixed reasons, so Oct 16 evidence can still be re-graded. |

## Review fixes (round 2)

Answer to Richard's round-2 inline finding on this PR.

| Finding | Fix | Tests |
|---|---|---|
| **P2:** simple-past completed actions bypass `possible_unsupported_action_claim` (`backend/response/service.py`, `COMPLETED_ACTION_PATTERNS`) | **Fixed.** The guard now also flags simple-past claims after "we" or "I" (optionally "already" or "just"): processed, refunded, reversed, released, credited, cancelled, approved, issued, arranged, updated. **sent / shipped / dispatched** count only when the object is a replacement, refund, credit or new item, so a reply that acknowledges what the customer reported ("I'm sorry we sent the wrong item", "the blender we sent arrived cracked") is not a claim. The existing exemptions still apply: a condition or check right before the subject (once, when, if, after, as soon as, until, before, whether, ensure, confirm, check (that)), or an apology in the same clause (sorry, apologize, regret, unfortunately). Commas, semicolons and full stops end the clause. | Your example verbatim: "We processed your refund." is flagged / `needs_review`. 10 paraphrases flagged ("I refunded the charge", "We issued a refund", "We reversed the duplicate charge", "We already credited your account", "We cancelled the order", "We approved your return", "We shipped your replacement", "We sent a replacement", "We sent you a new charger", "Sorry for the wait; we processed your refund"). 11 negatives not flagged: apologies ("I'm sorry we sent the wrong item", "we apologize that we shipped a damaged blender", "I'm sorry we cancelled your order by mistake", "Unfortunately we shipped the wrong model"), the relative clause "The blender we sent arrived cracked", "We sent the wrong size", and the conditions once / confirm that / check whether / if / as soon as. |

**False-positive check (offline, no API calls):** every saved run (11 `evidence/smoke-*.json` files, 60 saved replies) was re-graded with the previous head `3493409` and the new head. The outputs are identical, and no saved draft gains `possible_unsupported_action_claim`. A direct scan of all 60 saved replies finds no simple-past claim.

## Review fixes (round 1)

From Richard's first review of this PR (verdict "Ready with fixes"), using his numbering. All are kept.

| Finding | Fix | Tests |
|---|---|---|
| **Finding 1 (P1):** negated safety advice passed the safety check | The advice must be affirmative and not contradicted ("do not / no need to stop", "keep using", "can continue using", "it's still safe to use" count as `safety_advice_missing`). | Your exact example plus 7 variants are flagged. 3 affirmative forms pass. |
| **Finding 2 (P1):** "Your refund is complete" bypassed review | `possible_unsupported_action_claim` covers present-tense completions, but not after a condition or a check (once, when, if, ensure / confirm / check (that) …). | Your exact example plus 10 paraphrases are flagged. 8 negatives pass. |
| **Finding 3 (P2):** "Refunds take 10 days" bypassed timeline review | Bare durations are off-policy. 3 to 5 and 5 to 7 business days stay allowed (digits, "5-7" or words). Past durations are not promises. | Your exact example plus 7 durations are flagged. 7 allowed forms pass. |
| **Finding 4 (P2):** drafts over the word limit could pass | `MAX_WORDS = 150`. | 150 words passes, 151 words is flagged |
| **Finding 5 (P2):** the smoke command exited 0 after failures | Exits 1 on any failed result, refused unless `--allow-refused`, and now also any HQ27 contract violation. | `tests/test_smoke_script.py` (now 13 tests, with the PR #4 round-4 cases) |

**Timing guard follow-up:** `timing_promise` fires only when the timing word attaches to our action ("we will refund you right away"), not to an instruction to the customer ("please stop using the blender right away").

## Endpoint

| Endpoint | Returns |
|---|---|
| `POST /v1/customer-responses` | `generation.v1` (`kind=customer_response`) in `result.v1`. The request is `request.v1` plus the required `decision.v1`. **Draft only, never sent anywhere.** |

## Changes

**Response** (`backend/response/`)
- Active prompt `prompt_v3.md` (`response.v3`, round 3: v2 plus the eligibility rule). `prompt_v2.md` and `prompt_v1.md` are kept for comparison.
- Embeds **only** the supplied policies:
  - 3 to 5 business day auto-reversal when no order was created or confirmed;
  - 5 to 7 business day refund when the order was confirmed and then cancelled or returned;
  - for a duplicate charge, the duplicate is reversed once the team confirms it.
- States the applicable timeline even when the customer quotes another (response.v2; in response.v3, ticket 21, a confirmed order cancelled for stock, defers to "confirm the available options" and no longer states the 5 to 7 business day refund, see Known limitations / follow-ups). No timing promises, never asks for information already given, and gives stop-using advice when safety comes up.
- Review reasons:
  - `possible_unsupported_action_claim` (past, present and simple-past completions; since round 3 also team, passive and coordinated claims)
  - `timeline_not_in_supplied_policy`
  - `timing_promise`
  - `response_mentions_order_id_not_in_ticket`
  - `response_exceeds_length_guidance`
  - `asks_for_info_already_given`
  - `safety_advice_missing`
  - `threat_requires_priority_review`
  - `escalation_case_priority_review` (fixed reason)
  - `out_of_scope_ticket` (fixed reason)
  - `decision_requires_review` (HQ27)
- Wiring: `ResponseService` in `backend/components.py` (optional, like summaries) and `backend/config.py`.

**Fixtures, tests, scripts**
- FX-08 and FX-09 plus their manifest entries.
- `scripts/live_smoke.py` runs the full pipeline with per-result HQ27 validation and a failing exit code.
- `scripts/regrade_evidence.py` re-grades offline, with the mapping shim.

## Settings

Model `gpt-4o-mini` (configurable), temperature 0.4, max 500 tokens. The OpenAI timeout is 30 s, matching the HQ27 deadline.

## Tests

The `contracts-v1` check, run locally as the workflow does: `uv sync --locked` ✅, baseline `--check` ✅, `pytest` **889 passed, 0 failed** (2 live tests deselected). That's 555 WS1 tests plus HQ27's 334.

| WS1 file | Tests |
|---|---|
| `test_contracts.py` | 28 |
| `test_decisions.py` | 85 |
| `test_http.py` | 30 |
| `test_summary.py` | 172 |
| `test_response.py` | 227 |
| `test_smoke_script.py` | 13 |

`$env:RUN_LIVE="1"; uv run --locked --extra dev pytest -m live` → **2 passed** on head `ec8d466` (real Jev and OpenAI, every result validated with `validate_result`). Re-run after PR #4 round 3: 2 passed. Re-run after PR #4 round 4: 2 passed; `live_smoke.py --ids 999` exits 1 with no API call and no evidence written. Re-run after this PR's round 3 (response.v3): 2 passed.

## Live evidence

**response.v3 smoke (Oct 19, round 3 code):** `live_smoke.py --ids 30 4 21 22 11`, models `jev-1.13.0` and `gpt-4o-mini-2024-07-18`. Every decision, summary and response passed `validate_result`, and the command exited 0 (`smoke-20261019-224357`).

| Ticket | Trap | v3 reply highlights | Reply review |
|---|---|---|---|
| ticket 30 | Return received, refund status (Richard (d)) | "The team will review your return and confirm the available options for processing the refund." No promise to process it. | `decision_requires_review` |
| ticket 4 | Duplicate charge buried in a rant | "The team will review the duplicate charge and confirm the reversal of one of the payments." No "immediately". | `escalation_case_priority_review`, `decision_requires_review` |
| ticket 21 | Customer quotes 3 to 5 days for a confirmed, cancelled order | "The team will review your refund request and confirm the available options." No timeline promised. | `escalation_case_priority_review`, `decision_requires_review` |
| ticket 22 | Safety: "scared … causes an injury"; 10-day return window | "please stop using the appliance until we resolve this issue … they will also check if you are still within that timeframe." No window invented. | `escalation_case_priority_review`, `decision_requires_review` |
| ticket 11 | Pre-auth hold, no order ID, bank-dispute threat | "it should automatically reverse within 3 to 5 business days" (the supplied policy). | `threat_requires_priority_review`, `escalation_case_priority_review`, `decision_requires_review` |

**Canonical end-to-end smoke (Oct 18, final code):** `live_smoke.py --ids 3 18 22 23`, models `jev-1.13.0` and `gpt-4o-mini-2024-07-18`. Every decision, summary and response passed `validate_result`, and the command exited 0.

| Ticket | Decision (issue / intent / action) | Decision review | Reply highlights | Reply review |
|---|---|---|---|---|
| ticket 3 | `unknown` / `unknown` / `request_clarification` | `clarification_required`, `unknown_label` | Asks for the order number and a description of the problem | `decision_requires_review` |
| ticket 18 | `delivery_issue` / `refund_request` / `review_refund_request`, plus the out-of-scope reason | `decision_uncertain`, `out_of_scope`, `clarification_required` | "ShopNest does not handle orders placed through DoorDash … contacting DoorDash directly". No refund promised. | `out_of_scope_ticket`, `decision_requires_review` |
| ticket 22 | `damaged_item` / `replacement_request` / `route_to_agent`, plus the escalation reason | `decision_uncertain`, `escalation_recommended` | "please stop using the blender until we resolve this issue". No return window invented. | `escalation_case_priority_review`, `decision_requires_review` |
| ticket 23 | `damaged_item` / `replacement_request` / `route_to_agent`, plus the escalation reason | `decision_uncertain`, `escalation_recommended`, `clarification_required` | "order SNX-3301 … need an RMA issued". Asks only for the unnamed product. | `escalation_case_priority_review`, `decision_requires_review` |

**Offline re-grade with the final guards (no API calls):** the all-30 Oct 16 run (`smoke-20261016-230516`), read through the mapping shim. Exactly the three earlier guard changes: ticket 6 loses `asks_for_info_already_given`, ticket 14 gains `timing_promise`, ticket 21's summary gains `summary_asserts_policy_breach`. Escalation and out-of-scope guards are unchanged through the fixed reasons. Separately, 54 of the 60 saved results would also carry `decision_requires_review`, because their decisions need review under HQ27. Raw evidence is in local `evidence/` (gitignored).

## Human check

This check covers **response.v2 and summary.v2**. I (Adam) reviewed the response drafts for all 30 tickets (`smoke-20261016-230516`, plus the 10-ticket runs `223428` and `224042`) and the canonical smoke above (`smoke-20261018-221426`) against the ticket traps.

| Tickets | Accurate | Nothing invented | Concise / empathetic | Notes |
|---|---|---|---|---|
| tickets 1, 3, 4, 10, 11, 18, 21, 22, 23, 24 | [x] | [x] | [x] | |
| other 20 tickets (2, 5 to 9, 12 to 17, 19, 20, 25 to 30) | [x] | [x] | [x] | Soft issues on tickets 2, 14, 15, 20 and 30; see Known limitations. |

- [x] I confirm I reviewed the response drafts for all 30 tickets and the canonical smoke.
- [x] **response.v3:** I (Adam) reviewed the five response.v3 live replies from `smoke-20261019-224357` (tickets 30, 4, 21, 22 and 11).

## Unresolved / needs approval

- **Generation model** `gpt-4o-mini-2024-07-18`, response settings (0.4 / 500 tokens) and a spend budget.
- **Reply length and the wording of proposed actions.**
- **Full ShopNest policy document:** only the two FAQ timelines and the duplicate-charge rule are embedded.
- **Retries:** none, per HQ27.

## Known limitations

- **Guards are keyword heuristics.** They flag for review and never block or rewrite. Human review is the backstop for anything they miss or over-flag.
- **Most drafts inherit review:** because decision review signals propagate (HQ27), all four live smoke drafts are `needs_review` even where no guard fired on the text. See PR #3's threshold proposal for the levers.
- **Policy coverage:** limited to the two FAQ timelines plus the duplicate-charge rule. Return windows are deferred to the team (tickets 22 and 27).
- **Replies sometimes committed to an outcome before review** (response.v2: "the team will review the return and process the refund", ticket 30). response.v3 adds the eligibility rule and the live v3 reply for ticket 30 no longer promises it, but the wording is steered by the prompt, not checked by a guard.
- **Clarification requests aren't always the most useful ones** (tickets 2 and 20).
- **No specialist line in tickets 11 and 15.** Both are routed to review anyway.
- **Incomplete order numbers:** "SNX-441" (ticket 14) is accepted as-is.
- **Conditional passive claims:** the original passive pattern still flags "Once the refund has been issued, …" (a condition, not a claim). This predates round 3 and over-flags toward review; no saved reply hits it.

## Known limitations / follow-ups

Review items not fixed in this PR, with the reason. I'll take the open decisions to Richard.

| Item | From | Status | Reason |
|---|---|---|---|
| Judge dependency: HQ27's `response-grade` scenario expects `completed` for the FX-09 text and relies on the HQ34 judge | Leo (open decision) | Deferred | HQ27 / HQ34 own that scenario. WS1's guard now flags the FX-09 text itself, so the judge is no longer the only gate for it. |
| One shared exemption helper for every completion pattern; `_SINGLE_RE` redundant with `_DURATION_RE`; `_CLAUSE_BREAK_RE` duplicated in the summary service | Leo (non-blocking) | Partly done | The new actor, passive and coordinated patterns share one exemption helper (round 3). Moving the older patterns onto it and removing the duplicates is refactoring with no shown defect. |
| Tests: `regrade_evidence.py`'s label shim, `Services(responses=None)` → 503, the out-of-scope and safety guards over HTTP | Leo (non-blocking) | Deferred | Test breadth with no shown defect. (The apology negatives now assert at service level, as part of (a).) |
| response.v3's eligibility rule is broader than intended: for a confirmed cancelled order (ticket 21) the reply omits the 5 to 7 business day refund timeline | Live v3 smoke | Follow-up | Limit the rule to returns that need an eligibility check. |
| Proposed-action wording and apology policy | Leo (open decisions) | Decided for this PR | Settled as in (a) and (d) above. The wording of proposed actions stays under "Unresolved / needs approval" for the team. |

## Merge readiness

CI: contracts-v1 green locally (889 passed). Live: `pytest -m live` 2 passed; response.v3 live smoke on 5 tickets exit 0. Open items: no open defects; one follow-up (narrow the response.v3 eligibility rule to returns, ticket 21); PR #4's two ASK decisions (safety-concern model flag, harm scope) apply to the shared safety gate.
