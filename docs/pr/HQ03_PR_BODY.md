Refs decision-inference-research/HQ#29

Stacked on PR #3 (HQ28). Merge in order: PR #3 (HQ28) → PR #4 (HQ29) → PR #5 (HQ30).

> **Re-sync pending:** Richard is reworking PR #3 on new scaffolding. Once PR #3 is final, this branch will be re-synced with it (merge, no force-push), and the contract module will move to the HQ27 canonical version.

**HQ29: agent summary → `POST /v1/summaries`** (WS1).

## Review fixes

Answers to Richard's review of this PR (verdict "Not ready"), using his numbering.

| Finding | Fix | Tests |
|---|---|---|
| **Finding 1 (P2):** summaries of 61 to 80 words were marked `completed` | `MAX_WORDS = 60` in `backend/summary/service.py`, the same limit the prompt states. Anything longer gets `summary_exceeds_length_guidance` and `needs_review`. | Boundary: 60 words passes, 61 words is flagged |
| **Finding 2 (P2):** safety concerns could be omitted without review | New guard `summary_omits_safety_concern`. If the ticket has safety language and the summary never mentions safety, injury, risk, hazard or danger, the summary goes to `needs_review`. The safety pattern moved into `backend/common/grounding.py` (`SAFETY_RE`, `mentions_safety_risk`), so the summary and response guards share one definition. | Positive: a safety ticket whose summary drops the concern is flagged. Negatives: summaries that mention injury, a safety concern, risk or "unsafe" pass, and non-safety tickets (including "genuinely shocking service") need no mention. |

Offline re-grade of the saved all-30 run with the final guards: neither guard fires on any of the 30 saved summaries (none is over 60 words, and ticket 22's mentions injury). In a fresh live run (Oct 18), `summary_omits_safety_concern` correctly flagged a ticket 22 summary that dropped the customer's fear of injury ("concerned about using it due to a loud grinding noise").

## Endpoint

| Endpoint | Returns |
|---|---|
| `POST /v1/summaries` | `generation.v1` (`kind=agent_summary`) in `result.v1` |

The request is `request.v1` with an optional `decision` (the `decision.v1` from `/v1/decisions`). The decision is a hint only, so the summary also works from the raw ticket. `/healthz` also reports the generation model.

## Changes

**Shared generation flow** (`backend/generation/base.py`)
- Builds the prompt, calls the model through the strict `json_schema` client, validates the output, and wraps it as `generation.v1` in `result.v1`.
- Placeholder unknowns (`none`, `n/a`, `null`, `nothing`) are dropped.

**Summary** (`backend/summary/`)
- Active prompt `prompt_v2.md` (`summary.v2`). `prompt_v1.md` is kept for comparison.
- The prompt leads with the main issue and keeps claims as claims, including policy claims: it never says ShopNest broke a policy.
- It always labels `SNX-` numbers as "order SNX-...", expands jargon (DOA, RMA, L2, SLA, NDD, PG), and always mentions legal, regulatory, BBB, FTC, attorney, consumer-protection, bank-dispute, chargeback and safety concerns.
- Output is 1 to 3 sentences, at most 60 words, with missing facts in `unknowns`.
- Stable `artifact_id` (`agent_summary:<ticket>:<request>`), and the actual generator version comes from the provider response.
- Review reasons (deterministic, never rewrite text):
  - `summary_exceeds_length_guidance` (over 60 words)
  - `summary_mentions_order_id_not_in_ticket`
  - `decision_flags_missing_information_but_summary_lists_none`
  - `threat_requires_priority_review`: the ticket mentions a bank dispute, chargeback, attorney, lawyer, suing, legal action, the FTC, the BBB, consumer protection or the attorney general
  - `summary_asserts_policy_breach`: "exceed", "past the window", "violat…" or "breach…" within 5 words of "policy" or "SLA", in the same clause
  - `summary_omits_safety_concern` (new, Finding 2)
- `backend/common/grounding.py` gains the shared `SAFETY_RE` / `mentions_safety_risk`.
- Wiring: `/v1/summaries` in `app.py`, and `SummaryService` in `config.py`.

**Fixtures, tests, scripts**
- FX-07 plus its manifest entry.
- `scripts/live_smoke.py` runs decision → summary.

## Settings

Model `gpt-4o-mini` (configurable), temperature 0.2, max 300 tokens. The OpenAI timeout is 30 s.

## Tests

`pytest` on this branch → **106 passed, 2 skipped** (offline, no keys). The skips are the opt-in live tests.

| File | Tests |
|---|---|
| `test_contracts.py` | 19 |
| `test_decisions.py` | 27 |
| `test_http.py` | 10 |
| `test_summary.py` | 50 |

`$env:RUN_LIVE="1"; pytest -m live` → **2 passed** (real Jev and OpenAI calls, on this branch's final code).

## Live evidence

Runs on Oct 16 and Oct 18, 2026 with real keys.

- **Models:** `gpt-4o-mini` → **`gpt-4o-mini-2024-07-18`**, with decisions from `jev-1.13.0`.
- **All 30 tickets on the final prompt (Oct 16):** 26 `completed`, 4 `needs_review` (the threat tickets 1, 10, 11 and 24), 0 failed.
- **Evidence files:** raw evidence is in local `evidence/` (gitignored).

| Ticket | Trap | summary.v1 | summary.v2 |
|---|---|---|---|
| ticket 21 | Customer quotes 3 to 5 days for a confirmed, cancelled order | "refund ... exceeding the stated refund policy" | "Customer cites a policy of three to five business days". Wording varies run to run, so `summary_asserts_policy_breach` flags the breach phrasing. |
| ticket 23 | `SNX-3301. DOA unit. Need RMA. L2.` | "unit SNX-3301", RMA not expanded | "order SNX-3301 ... dead on arrival (DOA) ... return merchandise authorization (RMA) ... level 2 support" |
| ticket 10 | Consumer-protection complaint buried in a rant | Omitted | Mentioned, and flagged `threat_requires_priority_review` |
| ticket 4 | Duplicate charge buried in a rant | Leads with the issue, but `unknowns=['none']` | Leads with the issue, `unknowns=[]` |
| tickets 1, 24 | Real issue buried in praise or a rant | Lead with the issue | Lead with the issue, and include the BBB / FTC / attorney threat |
| ticket 2 | Jargon (NDD, PG, RMA) | n/a | Expands "next-day delivery", "payment gateway" and "previous return" |
| ticket 6 | Two possible order numbers | n/a | "SNX-3310 or SNX-3130". Neither is picked. |
| ticket 22 | Safety: "scared ... causes an injury" | n/a | Oct 16 run mentions injury (passes). Oct 18 run dropped it and was flagged `summary_omits_safety_concern`. |

## Human check

I (Adam) reviewed the live summaries for all 30 tickets (`smoke-20261016-230516`, plus the 10-ticket runs `223428` and `224042`) against the ticket traps.

| Tickets | Accurate | Nothing invented | Concise | Notes |
|---|---|---|---|---|
| tickets 1, 3, 4, 10, 11, 18, 21, 22, 23, 24 | [x] | [x] | [x] | Ticket 21 wording varies between runs (see Known limitations) |
| other 20 tickets | [x] | [x] | [x] | |

- [x] I confirm I reviewed the summaries for all 30 tickets.

## Unresolved / needs approval

- **Generation model that actually ran:** `OPENAI_MODEL=gpt-4o-mini`, resolved to `gpt-4o-mini-2024-07-18`. It is non-reasoning and supports `temperature` and strict `json_schema`. Needs approval as the team default, along with a spend budget.
- **Summary settings:** 0.2 / 300 tokens.
- **Retries:** none yet.
- **Swap to the HQ27 canonical contracts** as part of the PR #3 re-sync.

## Known limitations

- **Guards are keyword heuristics.** They flag for review and never block or rewrite. Human review is the backstop for anything they miss or over-flag.
- **Summary wording varies run to run:** ticket 21 was clean in one run and said "exceeding the stated policy" in the next, and ticket 22 mentioned injury in one run but not the next. The two guards catch those specific phrasings, not every variation.
- **Narrow safety-mention check:** `summary_omits_safety_concern` accepts any mention of safety, injury, risk, hazard or danger. It doesn't check that the mention refers to the product.
