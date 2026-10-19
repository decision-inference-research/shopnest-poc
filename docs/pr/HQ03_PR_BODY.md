Refs decision-inference-research/HQ#29

Stacked on PR #3 (HQ28). Merge in order: PR #3 (HQ28) → PR #4 (HQ29) → PR #5 (HQ30).

> **Re-synced with PR #3:** this branch now includes PR #3 by merge (HQ27 baseline plus the HQ28 review fixes), with no rebase and no force-push. Its own diff against `hq02-jev-decision-adapter` is the summary work plus its HQ27 conformance.

**HQ29: agent summary → `POST /v1/summaries`** (WS1).

## HQ27 conformance

| Change | Detail |
|---|---|
| Served by the shared host | `/v1/summaries` goes through `backend.contract_app` with the WS1 component injected, as set up in PR #3. Request validation, byte and UTF-8 limits, the 30 s deadline, `validate_result` and HTTP status all come from the host. |
| Canonical envelope and errors | Failures use canonical codes and fixed public messages: no key → `PROVIDER_UNAVAILABLE` (503), timeout → `PROVIDER_TIMEOUT` (504), malformed, empty, truncated or ill-typed model output → `INVALID_PROVIDER_OUTPUT` (502), refusal → `PROVIDER_REFUSED` (422, `refused`), auth → `INTERNAL_ERROR` (500). |
| **Decision required; raw-ticket baseline superseded** | HQ27 requires `decision` on `summaries.request`, so the shared contract supersedes the HQ29 ticket line about a raw-ticket baseline without a decision. A request without one is rejected with 400 `INVALID_INPUT`. `live_smoke.py` skips generation when a decision failed. |
| Canonical decision hints | The prompt's classifier hint now shows the canonical labels (`issue_type: delivery_issue`, …), including the fixed escalation and out-of-scope reasons when present. The summary prompt itself names no labels and is unchanged (`summary.v2`). |
| Review signal kept downstream | If HQ27's `decision_reasons()` fires on the request's decision (clarification, missing information, unknown label, any uncertainty or signal reason), the summary gets `decision_requires_review` and is `needs_review`, as `validate_result` requires. |
| Every result validated | Each summary test runs its result through `validate_result("summaries", request, result)`, and the HTTP tests validate every body. |

## Review fixes

From Richard's earlier review of this PR (verdict "Not ready"), using his numbering. Both are kept as they were.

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
  - `decision_requires_review` (new, HQ27)
- Wiring: `SummaryService` in `backend/components.py` and `backend/config.py`. `Services.summaries` is optional; when absent the operation answers `PROVIDER_UNAVAILABLE`.

**Fixtures, tests, scripts**
- FX-07 plus its manifest entry.
- `scripts/live_smoke.py` runs decision → summary.

## Settings

Model `gpt-4o-mini` (configurable), temperature 0.2, max 300 tokens. The OpenAI timeout is 30 s, matching the HQ27 deadline.

## Tests

The `contracts-v1` check, run locally as the workflow does: `uv sync --locked` ✅, baseline `--check` ✅, `pytest` **495 passed, 0 failed**. That's 161 WS1 tests plus HQ27's 334.

| WS1 file | Tests |
|---|---|
| `test_contracts.py` | 26 |
| `test_decisions.py` | 54 |
| `test_http.py` | 26 |
| `test_summary.py` | 55 |

`$env:RUN_LIVE="1"; uv run --locked --extra dev pytest -m live` → **2 passed** (real Jev and OpenAI, results validated with `validate_result`).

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
- **Narrow safety-mention check:** `summary_omits_safety_concern` accepts any mention of safety, injury, risk, hazard or danger, without checking that it refers to the product.
