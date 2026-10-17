Refs decision-inference-research/HQ#29

Stacked on the HQ02 PR. Merge in order: HQ02 → HQ03 → HQ04.

**HQ03: agent summary → `POST /v1/summaries`** (WS1). The diff against `hq02-jev-decision-adapter` is only the summary work.

## Endpoint

| Endpoint | Returns |
|---|---|
| `POST /v1/summaries` | `generation.v1` (`kind=agent_summary`) in `result.v1` |

The request is `request.v1` with an optional `decision` (the `decision.v1` from `/v1/decisions`). The decision is a hint only, so the summary also works from the raw ticket. `/healthz` now also reports the generation model.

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
  - `summary_exceeds_length_guidance`
  - `summary_mentions_order_id_not_in_ticket`
  - `decision_flags_missing_information_but_summary_lists_none`
  - `threat_requires_priority_review`: the ticket mentions a bank dispute, chargeback, attorney, lawyer, suing, legal action, the FTC, the BBB, consumer protection or the attorney general
  - `summary_asserts_policy_breach`: "exceed", "past the window", "violat…" or "breach…" within 5 words of "policy" or "SLA", in the same clause
- Wiring: `/v1/summaries` in `app.py`, and `SummaryService` in `config.py`.

**Fixtures, tests, scripts**
- FX-07 plus its manifest entry.
- `scripts/live_smoke.py` now runs decision → summary.

## Settings

Model `gpt-4o-mini` (configurable), temperature 0.2, max 300 tokens. The temperature is low because this is faithful extraction, not writing. The OpenAI timeout is 30 s.

## Tests

`pytest` on this branch → **97 passed, 2 skipped** (offline, no keys). The skips are the opt-in live tests.

| File | Tests |
|---|---|
| `test_contracts.py` | 19 |
| `test_decisions.py` | 27 |
| `test_http.py` | 10 |
| `test_summary.py` | 41 |

`$env:RUN_LIVE="1"; pytest -m live` → **2 passed** (real Jev and OpenAI calls).

Coverage includes prompt inputs and v2 rules, the exact FX-07 shape, the raw-ticket baseline, correlation IDs, malformed, empty, truncated and refused output, timeout/5xx/401, placeholder unknowns, and every guard with positive and negative cases.

## Live evidence

Run on Oct 16, 2026 with real keys.

- **Models:** `gpt-4o-mini` → **`gpt-4o-mini-2024-07-18`**, with decisions from `jev-1.13.0`.
- **All 30 tickets on the final prompt:** 26 `completed`, 4 `needs_review` (the threat tickets #1, #10, #11, #24), 0 failed.
- **Evidence files:** raw evidence is in local `evidence/` (gitignored).

| # | Trap | summary.v1 | summary.v2 |
|---|---|---|---|
| 21 | Customer quotes 3 to 5 days for a confirmed, cancelled order | "refund ... exceeding the stated refund policy" | "Customer cites a policy of three to five business days". Wording varies run to run, so `summary_asserts_policy_breach` now flags the breach phrasing. |
| 23 | `SNX-3301. DOA unit. Need RMA. L2.` | "unit SNX-3301", RMA not expanded | "order SNX-3301 ... dead on arrival (DOA) ... return merchandise authorization (RMA) ... level 2 support" |
| 10 | Consumer-protection complaint buried in a rant | Omitted | Mentioned, and flagged `threat_requires_priority_review` |
| 4 | Duplicate charge buried in a rant | Leads with the issue, but `unknowns=['none']` | Leads with the issue, `unknowns=[]` |
| 1, 24 | Real issue buried in praise or a rant | Lead with the issue | Lead with the issue, and include the BBB / FTC / attorney threat |
| 2 | Jargon (NDD, PG, RMA) | n/a | Expands "next-day delivery", "payment gateway" and "previous return" |
| 6 | Two possible order numbers | n/a | "SNX-3310 or SNX-3130". Neither is picked. |

Against the full dataset, the threat guard fires on exactly #1, #10, #11 and #24. Re-applying the final guards offline to the all-30 texts adds `summary_asserts_policy_breach` to #21 only.

## Human check

I (Adam) reviewed the live summaries for all 30 tickets (`smoke-20261016-230516`, plus the 10-ticket runs `223428` and `224042`) against the ticket traps.

| Tickets | Accurate | Nothing invented | Concise | Notes |
|---|---|---|---|---|
| 1, 3, 4, 10, 11, 18, 21, 22, 23, 24 | [x] | [x] | [x] | #21 wording varies between runs (see Known limitations) |
| Other 20 | [x] | [x] | [x] | |

- [x] I confirm I reviewed the summaries for all 30 tickets.

## Unresolved / needs approval

- **Generation model that actually ran:** `OPENAI_MODEL=gpt-4o-mini`, resolved to `gpt-4o-mini-2024-07-18`. It is non-reasoning and supports `temperature` and strict `json_schema`. Needs approval as the team default, along with a spend budget.
- **Summary settings** (0.2 / 300 tokens) and length guidance (60 words, flagged past 80).
- **Retries:** none yet.
- **Swap to the HQ01 canonical contracts** when published.

## Known limitations

- **Summary wording varies run to run:** #21 was clean in one run and said "exceeding the stated policy" in the next. `summary_asserts_policy_breach` now flags that wording.
- **No summary-side safety guard:** the rule to always mention safety concerns is prompt-only on the summary side. The response guard in HQ04 covers stop-using advice.
- **Regex guards:** these are keyword heuristics. They flag for review and never block or rewrite.
