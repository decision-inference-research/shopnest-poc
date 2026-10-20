Refs decision-inference-research/HQ#29

Stacked on PR #3 (HQ28). Merge in order: PR #3 (HQ28) → PR #4 (HQ29) → PR #5 (HQ30).

> **Re-synced with PR #3:** this branch now includes PR #3 by merge (HQ27 baseline plus the HQ28 review fixes), with no rebase and no force-push. Its own diff against `hq02-jev-decision-adapter` is the summary work plus its HQ27 conformance.

**HQ29: agent summary → `POST /v1/summaries`** (WS1).

## Review fixes (round 7)

Answer to Richard's finding on head `784e8bb` (verdict "Ready with fixes").

| Finding | Fix | Tests |
|---|---|---|
| **P2:** `GenerationService.artifact_id` is ambiguous (`backend/generation/base.py`). HQ27 allows `:` in both IDs, so (`support_ticket_id="T:a"`, `request_id="b"`) and (`"T"`, `"a:b"`) both gave `agent_summary:T:a:b`, and evaluations correlate by `artifact_id`. | **Fixed in `a28cb50`.** One helper, `artifact_id(kind, support_ticket_id, request_id)`, percent-encodes each caller ID with `urllib.parse.quote(value, safe="")` before joining: `<kind>:<ticket id>:<request id>`. `:` and `%` are always encoded, so the mapping is injective. Your two pairs now give `agent_summary:T%3Aa:b` and `agent_summary:T:a%3Ab`. | Your collision case verbatim: different `artifact_id`s, and both results pass `validate_result("summaries", …)`. Also: an ID containing `%`; a literal `%3A` vs `:`; unicode (`é`, `漢`, `😀` as UTF-8); a leading-space ID the schema allows plus `/ ? #`; injectivity over 8 tricky pairs; and 50,000-character IDs of reserved characters (150,000 encoded) that still pass `validate_result`. |

**Compatibility:** plain IDs (letters, digits, `-`, `_`, `.`, `~`) come out byte-for-byte unchanged, asserted explicitly (`TKT-001` / `run-001`, `TKT-777` / `run-9`, `1` / `live-p3-1`, the smoke request IDs). FX-07 (`agent_summary:TKT-001:run-001`) is unchanged. Recomputing all 132 saved or fixture `artifact_id`s (the summaries and replies in the 12 `evidence/smoke-*.json` runs, plus FX-07): **0 would change**. Re-grading the 66 saved summaries against `784e8bb`: **0 changes**.

**What I checked before changing it:**
- **Schema limits.** `artifact_id` in generation.v1 and evaluation.v1 is `{"type": "string", "minLength": 1, "pattern": "\\S"}`, with no maxLength and no format. `request_id` and `support_ticket_id` have the same rule and no maxLength either; the only bound is the 262,144-byte request limit. Encoding can lengthen an ID (up to about 9× for 4-byte characters) but cannot break the schema.
- **Consumers.**
  - `contract_v1.py` only checks equality (an evaluation's `artifact_id` equals its request artifact's, line 113). The HQ27 mock and tests only copy or compare the ID.
  - `main` only carries the type and opaque mock-pack IDs. On their branches, the HQ07 / HQ08 judges only require a non-blank ID and echo it back. The HQ06 orchestrator, its scenario runner and `tests/workflows/run_scenarios.py` (`hq-06-live-wiring`) only compare for equality.
  - Nothing splits on `:` or parses the ID.
- **Leo's mock.** The n8n WS1/WS3 mock (`workflows/shopnest-ws1-ws3-mock-endpoints.json` on `hq-05-n8n-mock-workflow` / `hq-06-live-wiring`) builds its **own** mock artifact IDs in the same format (`kind + ':' + tid + ':' + rid`). It never reads or rebuilds WS1's IDs, and plain IDs still match it.
  - If the mock should mirror this fix, note that JS `encodeURIComponent` leaves `!'()*` unencoded while `quote(safe="")` encodes them.
- **Same bug class.** No other WS1 identifier joins caller IDs.

## Review fixes (round 6)

Answers to Richard's two inline findings on head `7b915fb`.

| Finding | Fix | Tests |
|---|---|---|
| **P1:** an injury ticket's summary passes with generic or possible-harm wording (`backend/summary/service.py`, `_INJURY_MENTION_RE`) | **Fixed in `ae87a82`.** When the ticket reports an actual injury, only the injury itself counts as a mention: an injury description (`INJURY_TERMS`, e.g. "broken wrist"), or burned / scalded / bleeding / fractured / sprained / bruised / stitches / hospitalized / hurt / injured / injury. The generic words harm, medical and doctor are gone, and a mention right after possible-harm wording ("risk of injury", "danger of injury", "potential injury", "could / may / might cause injury") no longer counts. Hazard-only tickets (ticket 22, "scared … causes an injury") keep the existing hazard check unchanged. | Service level, clean decision. Your fixture verbatim (ticket "The heater caught fire and burned my daughter badly; she was in the hospital." + summary "The heater is a risk of harm.") → `summary_omits_safety_concern` / `needs_review`. Also flagged: "risk of injury", "could cause injury", "Customer may need medical attention", "Customer mentions a doctor", "potential injury hazard", "might cause burns", "danger of injury". Still pass: "burned the customer's daughter", "daughter was hospitalized with burns", "daughter was injured", "left the customer's daughter with burns". On a ticket 22-style hazard ticket, "may be a risk to use" and "could cause injury" still pass. |
| **P2:** a bare `--ids` falls back to the default live set (`scripts/live_smoke.py`) | **Fixed in `b664c4f`.** `DEFAULT_IDS` is used only when `--ids` is absent. An explicitly empty `--ids` prints `NOT OK: no ticket ids given` and exits 1 **before `services_from_env()`**, so no `.env` load and no API call. | `tests/test_smoke_script.py`: a clean-interpreter run of `main()` with `--ids` and nothing after exits 1 without importing `backend.config`, the Jev client or `dotenv`. Checked by hand: `uv run --locked python scripts/live_smoke.py --ids` exits 1 and writes no evidence. |

**False-positive check (offline, no API calls):** all 66 saved live summaries (the 61 earlier ones plus the 5 from the Oct 19 v3 smoke, 12 `evidence/smoke-*.json` runs) were re-graded with the previous head `7b915fb` and the new head: **0 changes**. No prompt changed, so no new live run.

## Review fixes (round 5)

Answers to Richard's review of head `b0211d3` and Leo's review of head `750f37c`, in that order.

| Finding | Fix | Tests |
|---|---|---|
| **Richard:** modal wording for a possible injury is not detected ("my wrist might be broken") | **Fixed by Richard** in `4bf84f8` (the body-part pattern accepts may / might / could before be / have been injury states), with tests in `750f37c`. Kept as is; Leo's round below folds it into one rule. | Richard's 4 modal phrasings, 4 negatives ("My phone might be broken", "My hand mixer might be broken", "My wrist strap may be fractured", "My wrist could break") and the summary omission outcome. |
| **Leo P1:** the safety gate fails open on common injury phrasings (`backend/common/grounding.py`) | **Fixed.** The two body-part branches are now one rule: possessive, **including a named relation** ("my son's", "my daughter's") + body part + optional auxiliary or modal (is / was / has been / may / might / could (have) (been) …) + **up to two adverbs** ("might be badly broken") + one shared participle set (adds cracked, split, burned, scalded …). New branches: article and number objects ("I broke a rib", "fractured two toes"), the noun ("a hairline fracture in my wrist", "my wrist fracture"), and cut / cracked / split as hurt verbs ("she cut her finger", "cracked my head"). Only a participle counts, so "my wrist could break" (possible future harm) still does not, and object words after a body part ("wrist strap") still block. | Leo's 9 probes verbatim + 6 paraphrases arm the gate; 8 new object negatives ("My son's laptop is broken", "My daughter's phone screen cracked", "My son's toy arm snapped off", "I broke a plate", "hairline fracture in the casing", "I cut the cardboard open", "We split the order", "My hand was holding the broken lid") plus every earlier negative. Service level: each of Leo's 9 probes with a summary that omits it is `summary_omits_safety_concern` / `needs_review` on a clean decision. |
| **Leo P2:** a hazard word satisfies the gate while the injury is dropped (`backend/summary/service.py`) | **Fixed.** The vocabulary is split. A ticket that reports someone was **actually hurt** (an injury description, injured, hospital, bleeding, scalded, electrocuted, "burned my daughter", "was hurt") now needs an injury mention in the summary; "caught fire", "fire hazard" or "safety concern" alone no longer clears it, and "no injuries reported" is `summary_negates_safety_concern`. A ticket that only reports a hazard or a fear of harm (ticket 22, "scared … causes an injury") keeps the existing check, so "raises a safety concern" still passes there. | Leo's heater example verbatim → `summary_omits_safety_concern` / `needs_review`; 3 hazard-only summaries of the injury ticket flagged; 3 summaries that name the injury pass; a negated injury mention is flagged; ticket 22's wording stays a hazard ticket. |

**False-positive check (offline, no API calls):** all 61 saved live summaries in the 11 earlier `evidence/smoke-*.json` runs were re-graded with the previous head `750f37c` and the new head: **0 changes**. Ticket 22 is still the only dataset ticket that arms the safety gate, and no dataset ticket reports an actual injury.

**Live:** `live_smoke.py --ids 30 4 21 22 11` on PR #5's head (which contains this branch) exited 0. Every decision and summary passed `validate_result`; the summaries carry only `decision_requires_review` (plus `threat_requires_priority_review` on ticket 11). `pytest -m live` on this head: 2 passed.

## Review fixes (round 4)

Answers to Richard's round-4 review, in his order.

| Finding | Fix | Tests |
|---|---|---|
| **P1:** injuries described with the body part as the subject bypass the safety gate (`backend/common/grounding.py`) | **Fixed.** `_INJURY_TERMS` adds possessive + body part + injury verb, reusing the existing `_POSSESSIVE` and `_BODY`: "my wrist broke", "his arm snapped", "her ankle twisted", "my finger is bleeding", "my hand swelled up". The verb set is broke / snapped / cracked / fractured / twisted / dislocated / bled / bleeding / swelled / swollen, with an optional auxiliary (is, was, has, had, just, got, started, kept). The verb must follow the body part directly, so "my **hand mixer** broke", "my **back panel** cracked" and "my phone broke" never match, and "the table leg snapped" has no possessive. The response guard shares the pattern. | 8 body-part-subject phrasings detected. 5 negatives not detected: "my phone broke", "my hand mixer broke", "my back panel cracked", "the table leg snapped", "my headphones broke". Service level: "My wrist broke when the step stool I ordered collapsed." with a summary that omits it is `summary_omits_safety_concern` / `needs_review`. |
| **P2:** live smoke silently skips unknown IDs and can succeed with no work (`scripts/live_smoke.py`) | **Fixed.** Requested IDs are checked against the dataset **before `services_from_env()` is called**. Any unknown ID is reported (`NOT OK: unknown ticket id 999 (not in the dataset)`) and the run exits 1 with no `.env` load and no API call. A run that exercises no ticket also exits 1 (`no ticket was exercised`). The old "skip unknown ticket id" path is gone. | `tests/test_smoke_script.py`: unknown ID → exit 1; a mix of known and unknown IDs → exit 1 naming only the unknown one; no rows → exit 1; and an end-to-end `main()` run with `--ids 999` in a clean interpreter that exits 1 without importing `backend.config`, the Jev client or `dotenv`. |

**False-positive check (offline, no API calls):** all 61 saved live summaries in the 11 `evidence/smoke-*.json` runs were re-graded with the previous head `cdf2a97` and the new head. The summary guard results are identical. Ticket 22 is still the only dataset ticket that arms the safety gate.

## Review fixes (round 3)

Answers to Richard's review of head `0f60743`, in his order.

| Finding | Status and fix | Tests |
|---|---|---|
| **P1:** common injury descriptions bypass the safety omission check (`grounding.py:42`) | **Fixed.** `SAFETY_TERMS` now recognizes injury descriptions: "a broken / fractured / sprained wrist, ankle, finger, toe, rib, nose, knee, hip, collarbone, skull", "broke / fractured / sprained / bruised / smashed / crushed **my/his/her/their** wrist, arm, leg, hand, back, …", "my ankle is sprained", concussion, laceration, sprain, "needed stitches", emergency room, urgent care, ambulance, paramedics, black eye, "went to the doctor / ER". "Broken" counts only next to a body part, and parts that can also be object pieces (leg, arm, hand, back, teeth) need a person's possessive. The response guard shares the pattern. | 10 injury phrasings detected; 8 object-damage negatives not detected ("broken link", "broken promise", "a table with a broken leg", "broken teeth" on a comb, "broken wrist strap", "glass top fractured", "seam stitches", "broken back panel"). Service level: a broken-wrist ticket whose summary omits it is `summary_omits_safety_concern` / `needs_review`; one that mentions it passes. |
| **P2:** live smoke evidence is not contract-validated (`scripts/live_smoke.py:62`) | **Fixed.** Every decision and summary goes through `validate_result` before evidence is written. The verdict is recorded per ticket in the evidence, and the run exits 1 on any contract violation, failed or refused result (`--allow-refused` to tolerate refusals). `backend.config` is imported lazily. This is the same logic HQ30 already had. | New `tests/test_smoke_script.py` (9): exit codes, a real contract violation reported by `conformance`, and a clean-interpreter check that importing the script loads no `.env` or provider. |
| **P2:** a missing required `unknowns` is accepted as an empty list (`generation/base.py:112`) | **Fixed.** A model output without the `unknowns` key fails with `INVALID_PROVIDER_OUTPUT` (502). An explicit `[]` is still valid. | Missing key → `failed` / `INVALID_PROVIDER_OUTPUT` / no data; explicit `[]` → `completed`. |
| **P2:** unrelated risk wording clears the safety check (`summary/service.py:15`) | **Fixed.** Any ticket safety or injury term still counts as a mention. Generic words (safety, risk, hazard, danger) now count only when they refer to the hazard or injury: "safety concern / issue / risk", "fire / electrical / shock / choking / injury hazard or risk", "a risk / danger to use, to users, to their child", "dangerous", "hazardous", "not safe", "worried about their safety", "is a hazard". Same-clause negation still gives `summary_negates_safety_concern`. | On a broken-wrist ticket, "notes a risk of a return delay", "risk-free return", "in danger of missing the deadline" and "safety deposit" are all `summary_omits_safety_concern` / `needs_review`. "Not safe to use", "fire hazard", "dangerous", "worried about their safety" and "is a hazard" pass. Note: round 2's "risk-free return" case is now an omission instead of a negation. |
| **P2:** live summary test substitutes a clean decision after decision failure (`tests/test_live_smoke.py:48`) | **Fixed.** The test asserts the live decision returned data before it builds the summary request, and the failure message carries the decision error. There is no fallback to a synthetic decision. | The live test itself. |

**False-positive check (offline, no API calls):** re-grading the 61 saved live summaries and all 30 dataset tickets with the old and new guards changes no result. Ticket 22 is still the only safety ticket in the dataset, and none of its saved summaries changed outcome.

## Review fixes (round 2)

Answers to Richard's review of head `7a4c471`, by his finding numbers. They were checked against the current head; P1-3 and P2-4 were already fixed there.

| Finding | Status and fix | Tests |
|---|---|---|
| **P1-1:** safety concerns slip past the pattern (the kettle ticket came back `completed` and the injury vanished from the first read) | **Fixed.** `SAFETY_RE` in `backend/common/grounding.py` now also covers hurt, hospital, overheat, melt, electrocut, explode/explosion (not "explore" or "exploit"), "shocks me / us / my", scald, "cut me / my", bleed and choke. The summary and response guards share it, so HQ30's `safety_advice_missing` widens too. | One ticket test per new term (11). Negatives: "genuinely shocking", "explore", "cut the price". Your kettle example verbatim: "The kettle overheated and melted the counter, my son was hurt and needed the hospital." with summary "Customer reports a faulty kettle and wants a replacement." is now `summary_omits_safety_concern` / `needs_review`. |
| **P1-3** and **P2-4:** `CLAUDE.md` described one combined PR | **Fixed.** Three stacked PRs is the process Richard requested. `CLAUDE.md` now says WS1 ships as three stacked PRs (#3 HQ28 → #4 HQ29 → #5 HQ30), each PR's Refs line names only its own issue, never commit to `main`, and no Closes/Fixes. Changed on PR #3 and merged up the stack. | n/a (docs) |
| **P2-6:** the summary safety-mention check was narrower than the ticket pattern, and accepted negated mentions | **Fixed.** A summary counts as mentioning safety if it uses any `SAFETY_RE` term or safety, injury, risk, hazard or danger. New reason `summary_negates_safety_concern` when every mention is negated in its clause: no, not, without, never, isn't or "free of" up to three words before the term, or "-free" right after it. Commas end the clause. | "no safety issue" and "risk-free return" are flagged `summary_negates_safety_concern`. "sparked, caught fire and burned their hand", "not working, and it caught fire", and "no tracking update, and fears injury" pass. |
| **P2-7:** the policy-breach proximity window crossed commas | **Fixed.** Both `_NEAR` character classes exclude commas. | "The charge exceeded the limit, but the policy question is separate." is not flagged; "…, exceeding the stated policy …" is still flagged. |

**False-positive check (offline, no API calls):** re-grading every saved run with the final guards gives exactly the same results as before this round. That covers the all-30 Oct 16 run, the two 10-ticket runs, the Oct 18 run, and the Oct 18 canonical smoke. None of the new safety terms appears in any of the 30 dataset tickets, and `summary_negates_safety_concern` fires on no real summary.

## HQ27 conformance

| Change | Detail |
|---|---|
| Served by the shared host | `/v1/summaries` goes through `backend.contract_app` with the WS1 component injected, as set up in PR #3. Request validation, byte and UTF-8 limits, the 30 s deadline, `validate_result` and HTTP status all come from the host. |
| Canonical envelope and errors | Failures use canonical codes and fixed public messages: no key → `PROVIDER_UNAVAILABLE` (503), timeout → `PROVIDER_TIMEOUT` (504), malformed, empty, truncated or ill-typed model output → `INVALID_PROVIDER_OUTPUT` (502), refusal → `PROVIDER_REFUSED` (422, `refused`), auth → `INTERNAL_ERROR` (500). |
| **Decision required; raw-ticket baseline superseded** | HQ27 requires `decision` on `summaries.request`, so the shared contract supersedes the HQ29 ticket line about a raw-ticket baseline without a decision. A request without one is rejected with 400 `INVALID_INPUT`. `live_smoke.py` skips generation when a decision failed. |
| Canonical decision hints | The prompt's classifier hint now shows the canonical labels (`issue_type: delivery_issue`, …), including the fixed escalation and out-of-scope reasons when present. The summary prompt itself names no labels and is unchanged (`summary.v2`). |
| Review signal kept downstream | If HQ27's `decision_reasons()` fires on the request's decision (clarification, missing information, unknown label, any uncertainty or signal reason), the summary gets `decision_requires_review` and is `needs_review`, as `validate_result` requires. |
| Every result validated | Each summary test runs its result through `validate_result("summaries", request, result)`, and the HTTP tests validate every body. |

## Review fixes (round 1)

From Richard's first review of this PR (verdict "Not ready"), using his numbering. Both are kept; round 2 widens the safety pattern behind finding 2.

| Finding | Fix | Tests |
|---|---|---|
| **Finding 1 (P2):** summaries of 61 to 80 words were marked `completed` | `MAX_WORDS = 60`, the same limit the prompt states. Anything longer gets `summary_exceeds_length_guidance` and `needs_review`. | Boundary: 60 words passes, 61 words is flagged |
| **Finding 2 (P2):** safety concerns could be omitted without review | `summary_omits_safety_concern`: if the ticket has safety language and the summary never mentions safety, injury, risk, hazard or danger, it goes to review. The pattern is shared from `backend/common/grounding.py`. | A positive case, four mention variants that pass, and non-safety tickets (including "genuinely shocking service") |

## Endpoint

| Endpoint | Returns |
|---|---|
| `POST /v1/summaries` | `generation.v1` (`kind=agent_summary`) in `result.v1`. The request is `request.v1` plus the required `decision.v1`. |

## Changes

**Shared generation flow** (`backend/generation/base.py`)
- Builds the prompt, calls the model through the strict `json_schema` client, validates the output, and wraps it as `generation.v1` in `result.v1`.
- Canonical failures, decision-review propagation, and placeholder unknowns (`none`, `n/a`, `null`, `nothing`) dropped.

**Summary** (`backend/summary/`)
- Active prompt `prompt_v2.md` (`summary.v2`). `prompt_v1.md` is kept for comparison.
- The prompt leads with the main issue and keeps claims as claims, including policy claims. It labels `SNX-` numbers as "order SNX-...", expands jargon, and always mentions legal, regulatory, payment-dispute and safety concerns.
- Output is 1 to 3 sentences, at most 60 words, with missing facts in `unknowns`.
- Review reasons (deterministic, never rewrite text):
  - `summary_exceeds_length_guidance`
  - `summary_mentions_order_id_not_in_ticket`
  - `decision_flags_missing_information_but_summary_lists_none`
  - `threat_requires_priority_review`
  - `summary_asserts_policy_breach`
  - `summary_omits_safety_concern`
  - `summary_negates_safety_concern` (round 2)
  - `decision_requires_review` (HQ27)
- Wiring: `SummaryService` in `backend/components.py` and `backend/config.py`. `Services.summaries` is optional; when absent the operation answers `PROVIDER_UNAVAILABLE`.

**Fixtures, tests, scripts**
- FX-07 plus its manifest entry.
- `scripts/live_smoke.py` runs decision → summary.

## Settings

Model `gpt-4o-mini` (configurable), temperature 0.2, max 300 tokens. The OpenAI timeout is 30 s, matching the HQ27 deadline.

## Tests

The `contracts-v1` check, run locally as the workflow does: `uv sync --locked` ✅, baseline `--check` ✅, `pytest` **685 passed, 0 failed** (2 live tests deselected). That's 351 WS1 tests plus HQ27's 334.

| WS1 file | Tests |
|---|---|
| `test_contracts.py` | 26 |
| `test_decisions.py` | 85 |
| `test_http.py` | 27 |
| `test_summary.py` | 199 |
| `test_smoke_script.py` | 14 |

`$env:RUN_LIVE="1"; uv run --locked --extra dev pytest -m live` → **2 passed** on head `0f60743` (real Jev and OpenAI, results validated with `validate_result`). Re-run after round 3: 2 passed. Re-run after round 4: 2 passed; `live_smoke.py --ids 999` exits 1 with no API call and no evidence written. Re-run after round 5: 2 passed.

## Live evidence

Runs on Oct 16 and Oct 18, 2026 with real keys: `gpt-4o-mini` → **`gpt-4o-mini-2024-07-18`**, decisions from `jev-1.13.0`. The summary prompt is unchanged by the HQ27 work. Only the decision hint shows canonical labels, and the canonical end-to-end smoke is in PR #5. Raw evidence is in local `evidence/` (gitignored).

| Ticket | Trap | summary.v1 | summary.v2 |
|---|---|---|---|
| ticket 21 | Customer quotes 3 to 5 days for a confirmed, cancelled order | "refund ... exceeding the stated refund policy" | "Customer cites a policy of three to five business days". Wording varies run to run, so `summary_asserts_policy_breach` flags the breach phrasing. |
| ticket 23 | `SNX-3301. DOA unit. Need RMA. L2.` | "unit SNX-3301", RMA not expanded | "order SNX-3301 ... dead on arrival (DOA) ... return merchandise authorization (RMA) ... level 2 support" |
| ticket 10 | Consumer-protection complaint buried in a rant | Omitted | Mentioned, and flagged `threat_requires_priority_review` |
| ticket 4 | Duplicate charge buried in a rant | `unknowns=['none']` | `unknowns=[]` |
| ticket 22 | Safety: "scared ... causes an injury" | n/a | Oct 16 run mentions injury. Oct 18 run dropped it and was flagged `summary_omits_safety_concern`. |

## Human check

I (Adam) reviewed the live summaries for all 30 tickets (`smoke-20261016-230516`, plus the 10-ticket runs `223428` and `224042`) and the four summaries from the canonical end-to-end smoke in PR #5 (`smoke-20261018-221426`, tickets 3, 18, 22 and 23) against the ticket traps.

| Tickets | Accurate | Nothing invented | Concise | Notes |
|---|---|---|---|---|
| tickets 1, 3, 4, 10, 11, 18, 21, 22, 23, 24 | [x] | [x] | [x] | Ticket 21 wording varies between runs. In the canonical smoke, all four summaries are `needs_review` only through `decision_requires_review`. |
| other 20 tickets | [x] | [x] | [x] | |

- [x] I confirm I reviewed the summaries for all 30 tickets and the canonical smoke.

## Unresolved / needs approval

- **Generation model** `gpt-4o-mini-2024-07-18` as the team default, plus a spend budget.
- **Summary settings:** 0.2 / 300 tokens.
- **Retries:** none, per HQ27 (`automatic_retries: 0`).

## Known limitations

- **Guards are keyword heuristics.** They flag for review and never block or rewrite. Human review is the backstop for anything they miss or over-flag.
- **Most summaries inherit review:** because any decision review signal propagates, most real summaries are `needs_review` (26 of 30 decisions need review today; see the PR #3 threshold proposal).
- **Summary wording varies run to run:** ticket 21 and ticket 22 each changed between runs. The guards catch those phrasings, not every variation.
- **Safety-mention check is lexical:** a ticket safety or injury term in the summary passes without checking that it refers to this product, generic wording only counts in the hazard phrasings listed in round 3, and negation is detected only within three words in the same clause. Injury detection covers common phrasings, not every way to describe an injury.

## Known limitations / follow-ups

Review items not fixed in this PR, with the reason. I'll take the open decisions to Richard.

| Item | From | Status | Reason |
|---|---|---|---|
| Fail-closed backstop: add a required `safety_concern` boolean to the summary output and arm the gate on regex **or** model flag | Leo (open decision) | **ASK** | Changes the summary model output schema and the detection approach; a design decision for the team, not a defect fix. |
| Harm scope: ingestion ("my toddler swallowed a magnet / battery"), allergic reaction, rash | Leo (open decision) | **ASK** | Whether these belong in HQ29's safety concern is a scope decision. |
| Acceptance gates: model, spend approval, human-reviewed live outputs | Leo | Deferred | Owner approvals, listed under "Unresolved / needs approval". |
| Tests: negation branches beyond "no" / "without" (`_FREE_AFTER_RE`), decision-hint lines in `describe_decision`, an offline end-to-end `live_smoke.main()` | Leo (non-blocking) | Deferred | Test breadth with no shown defect. |
| Cleanup: unreachable `d is not None` guard, unused `GenerationService._not_configured_reason` / `model_name`, review-round history in comments | Leo (non-blocking) | Deferred | Refactor only; no behavior change. |
| Burn as a noun ('second-degree burns') in an injury ticket: a summary that mentions only the fire can still complete. | Richard (round 7) | Follow-up | Verified synthetic edge, no dataset case. Follow-up per Richard (round 7). |
| Ticket completeness beyond the reported injury | Richard (round 7) | Out of scope | Out of scope for now per Richard. |
| The n8n WS1/WS3 mock builds its own artifact IDs as `kind:tid:rid` without encoding | Round 7 investigation | Note for Leo | Not a WS1 defect: nothing compares mock IDs with WS1 IDs, and plain IDs match. Mirror the encoding only if the mock should match WS1 for IDs with reserved characters. |

## Merge readiness

Ready with fixes → fixed. CI: contracts-v1 green locally (685 passed). Live: `pytest -m live` 2 passed after round 5; rounds 6 and 7 change no prompt, so no new live run. Open items: the two ASK decisions above (safety-concern model flag, harm scope) and the follow-ups listed; no open defects. Base: PR #3 is merged into `main` (`e4e9486`); retargeting this PR's base is Richard's call, and this branch has not merged `main`.

Note for PR #5: `backend/generation/base.py` is shared, so merging hq03 into hq04 brings the same `artifact_id` encoding to customer responses.
