Refs decision-inference-research/HQ#28

**HQ28: Jev decision adapter → `POST /v1/decisions`** (WS1). First of three stacked WS1 PRs. Merge in order: PR #3 (HQ28) → PR #4 (HQ29) → PR #5 (HQ30).

Builds on Richard's merge of `main` (HQ27 canonical contracts, `validate_result`, the `contracts-v1` workflow, the shared host) at `6feb1c8`. That merge is kept as is; this PR adapts WS1 to it.

## Review fixes (follow-up)

Answers to the follow-up reviews of head `d415396` (Richard's, and a Codex review whose fix Richard committed).

| Finding | Fix | Tests |
|---|---|---|
| **P2:** reject malformed list fields in OpenAI fallback output (`openai_fallback.py:95,105`) | **Fixed.** Before building the decision, the fallback checks that `missing_information` and `uncertainty_reasons` are both present and both lists of strings. Anything else (a bare string, null, an object, or a list holding a non-string) raises `ProviderError("INVALID_PROVIDER_OUTPUT")`, so the result is the typed 502 failure instead of a decision with one-character entries. The fallback stays disabled in the live config; this hardens it for when it is approved. | A string, null, non-string item and object in each field (8), a missing key for each field (2), and a valid list with a blank entry still kept as one clean entry (1). Every result goes through `validate_result`. |
| **P2 (Codex review):** oversized integer probability escaped typed handling (`jev.py:89`) | **Fixed by Richard in `5632c1a`.** `_num()` range-checks the value before any float conversion, so an integer like 10^400 is rejected as `INVALID_PROVIDER_OUTPUT` instead of raising `OverflowError`. | 10 overflow cases (±10^400 in a choice confidence, a choice probability, a missing-info noul, the clarification noul and a signal noul), boundary tests (0, 1, 0.35 still valid), 7 invalid values still rejected, and an HTTP test that the overflow is a canonical 502. |

## Review fixes

Answers to Richard's review of head `6feb1c8`, in his order.

| Finding | Fix | Tests |
|---|---|---|
| **Finding 1 (P1):** Jev decision labels didn't conform to the HQ27 enums | Jev is now asked **directly in the canonical vocabulary**. The three Choice questions are keyed by `delivery_issue / damaged_item / billing_issue / return_request / other / unknown`, `status_update / refund_request / replacement_request / other / unknown` and `request_clarification / check_order_status / review_refund_request / route_to_agent`, with the agreed criteria (`backend/decisions/questions.py`). Native confidence therefore describes the label we report, and there is no translation table. Two extra Noul checks (`escalation_recommended`, `out_of_scope`) carry the signals the canonical labels cannot, as fixed uncertainty reasons defined once in `backend/common/grounding.py`. The OpenAI fallback uses the same criteria and schema enums. `backend/common/contracts.py` mirrors the canonical enums. | Fan-out request sends exactly the canonical label sets. Old labels such as `delivery_delay` are rejected as `INVALID_PROVIDER_OUTPUT`. The fallback prompt and schema carry the same criteria. |
| **Finding 2 (P1):** provider failures violated the HQ27 error envelope and HTTP policy | Canonical uppercase codes everywhere: timeout → `PROVIDER_TIMEOUT` (504); connection errors, 429 and 5xx → `PROVIDER_UNAVAILABLE` (503); malformed or unknown output → `INVALID_PROVIDER_OUTPUT` (502); refusal → `PROVIDER_REFUSED` (422, status `refused`); 401/403/400 and our own failures → `INTERNAL_ERROR` (500); no key configured → `PROVIDER_UNAVAILABLE` (503). Our separate host is retired: `backend/app.py` now builds **Richard's `contract_app` host with a WS1 component injected** (`backend/components.py`), so status codes, byte and UTF-8 limits, deadlines and result validation all come from the shared host and policy. | Each failure maps to its code and policy status (`http_status`), both at service level and through HTTP (timeout 504, unavailable 503, auth 500, malformed 502, not configured 503, refused 422). |
| **Finding 3 (P1):** clarification decisions bypassed review routing | `review_reasons()` adds `clarification_required` whenever `needs_clarification`, a non-empty `missing_information`, or `next_action = request_clarification`, for **both providers**. It also adds `unknown_label` for `unknown` issue or intent, `escalation_recommended` and `out_of_scope` for the two fixed signals, and `decision_uncertain` for other uncertainty. This matches HQ27's `decision_reasons()`, so every such decision is `needs_review`. | Each of the three clarification triggers, separately, for Jev and for the fallback. Unknown labels and both signal checks. |
| **Finding 4 (P1):** adapter tests didn't validate results against HQ27 | Every test that produces a result from a real adapter (Jev or OpenAI fallback, success or failure) runs it through **`validate_result("decisions", request, result)`** before any other assertion (`run()` / `run_fallback()` helpers). HTTP tests validate every response body, and `validate_result` for valid requests. The live test validates real Jev results too. | All 85 decision tests and 22 HTTP tests |
| **Finding 5 (P2):** requests accepted unknown fields and oversized descriptions | All contract models are closed (`extra="forbid"`), inbound included. `support_ticket_desc` is capped at **16,384 characters** (`MAX_TICKET_CHARACTERS`, asserted equal to `policy.json`). The host rejects both with 400 `INVALID_INPUT` before the component runs. | Unknown field on request and ticket, 16,384 accepted vs 16,385 rejected (pydantic and canonical schema), plus the same through HTTP |
| **Finding 6 (P2):** malformed provider payloads escaped typed failure handling | `openai_chat.py` checks every shape explicitly (`choices` not a list or empty, choice or message not an object, content not JSON or not an object, truncated output). Jev mapping checks answer, choice, probability and noul types, and a non-string `model` falls back to the requested model. As a last line, `DecisionService` converts any parse error that slips through into `INVALID_PROVIDER_OUTPUT`. | 9 malformed Jev payload shapes and 7 malformed OpenAI payload shapes, all typed |
| **Finding 7 (P2):** raw provider response text was exposed to callers | Results carry only the canonical code and HQ27's **fixed public message** (`contract_v1.failure`). `ProviderError.detail` keeps a short internal note (provider and HTTP status, **never the upstream body**) and is never copied into a result. The not-configured note stays internal too. | A fake credential echoed in an upstream 400 body appears neither in the result nor in the HTTP response. Every failure message equals the fixed message for its code. |

**Earlier finding 3 (invalid UTF-8 → result.v1 envelope):** covered by Richard's host, which WS1 now uses. `parse_json_bytes` turns undecodable bytes into a 400 `INVALID_INPUT` result.v1 envelope with null IDs. Our HTTP tests post invalid UTF-8 and truncated JSON, and validate the bodies against the canonical result schema. Bodies over 262,144 bytes get 413.

**CI (`contracts-v1`):** the head as reviewed failed `test_no_default_provider_imports_or_environment_loading`, because our root `tests/conftest.py` imported `backend.decisions.jev` and our HTTP tests imported `backend.config` (and with it `dotenv`) at collection time. Now nothing in the test suite imports `backend.config`, the Jev client or `dotenv` at import. The Jev client is imported lazily in `jev_provider()`, live tests import `backend.config` inside the test, and HTTP tests build the shared host with injected fake services. A new test checks in a clean interpreter that importing `backend.app` and `backend.components` loads none of them. Run locally exactly as the workflow does: `uv sync --locked`, baseline `--check` ✅, `pytest` **434 passed, 0 failed** (466 after the follow-up fixes).

## One host, one contract

`backend/app.py` no longer defines routes or its own HTTP mapping. `create_app(services)` returns `backend.contract_app.create_app(component=WS1Component(services))`, and `create_live_app()` is the uvicorn factory that loads `.env` and the real providers (`uv run --locked uvicorn backend.app:create_live_app --factory`). The component validates nothing itself; the shared host validates the request before calling it and the full result with `validate_result` after. The judge routes stay WS3's: our component returns `PROVIDER_UNAVAILABLE` for them, never a fabricated grade. `/healthz` is the shared host's (`mode: injected`), so it no longer reports provider or model names.

## Changes

- `backend/common/contracts.py`: canonical enums, closed models, the 16,384-character ticket limit, canonical `ErrorCode`, and a refused ⇔ `PROVIDER_REFUSED` rule. `GenerationRequest.decision` is required (HQ27).
- `backend/common/envelope.py`, `http_errors.py`, `openai_chat.py`: canonical codes, fixed messages through `contract_v1.failure`, and explicit payload shape checks.
- `backend/common/grounding.py`: `ESCALATION_REASON` and `OUT_OF_SCOPE_REASON` constants.
- `backend/decisions/`: canonical Choice criteria, the two signal Nouls, review routing, typed parse failures. The fallback uses the same criteria (`decision-fallback.v2`).
- `backend/components.py` (new): `Services` and `WS1Component`.
- `backend/app.py`: thin factory over the shared host.
- `backend/config.py`: `services_from_env()`, the only place `.env` is loaded.
- `scripts/live_smoke.py`: uses `services_from_env()`.
- `fixtures/ws1/` FX-02, FX-05 and FX-06 regenerated in canonical form, and the manifest updated (HTTP 400/413/504, uppercase codes).
- `README.md` (WS1 section and Richard's one-line intro note, which said the WS1 routes were not yet adapted) and `CLAUDE.md` updated for the single host, the `uv` workflow and the stacked PRs.

## Tests

`uv run --locked --extra dev pytest -q -p no:cacheprovider` on this branch → **466 passed, 0 failed** (1 live test deselected by default). That's 132 WS1 tests plus HQ27's 334.

| WS1 file | Tests |
|---|---|
| `test_contracts.py` | 25 |
| `test_decisions.py` | 85 |
| `test_http.py` | 22 |

`$env:RUN_LIVE="1"; uv run --locked --extra dev pytest -m live` → **1 passed** (real Jev, both results validated with `validate_result`).

## Live evidence

Runs on Oct 18, 2026 with a real key: `jev-latest` → **`jev-1.13.0`**, canonical questions, one Jev-only pass over all 30 tickets. Raw evidence is in local `evidence/` (gitignored).

| Ticket | Trap | Canonical decision |
|---|---|---|
| ticket 3 | Too vague | `unknown` / `unknown` / `request_clarification` → `clarification_required`, `unknown_label` |
| ticket 18 | DoorDash, not ShopNest | `out_of_scope` signal (p=0.89) → `out_of_scope` review reason |
| ticket 23 | `SNX-3301. DOA unit.` | `damaged_item` / `replacement_request` / `route_to_agent`, no "order number" missing |
| ticket 4 | Duplicate charge | `billing_issue` / `refund_request` / `review_refund_request` |
| tickets 1, 10, 11, 15, 24 | BBB, consumer-protection, bank-dispute, supervisor, FTC/attorney | escalation signal p ≥ 0.86 → `escalation_recommended` |
| ticket 27 | Return-window question | `return_request` / `other` / `route_to_agent` |

## Human check

I (Adam) reviewed the canonical decisions for all 30 tickets from the Oct 18 Jev pass against the ticket traps.

| Tickets | Labels sensible | Missing info checked | Notes |
|---|---|---|---|
| tickets 1, 3, 4, 10, 11, 18, 21, 22, 23, 24 | [x] | [x] | Ticket 18 (DoorDash) is labelled `delivery_issue / review_refund_request`, which looks like a real case; only the out-of-scope signal (p=0.89) and review routing handle it. Escalation fires on tickets 21 and 23 at weak p 0.51 to 0.53. |
| other 20 tickets | [x] | [x] | "product" is over-reported: missing on 14 of 30 tickets, 8 of them with an order number given (tickets 2, 13, 21, 23, 26, 28, 29, 30). Ticket 27 (return-policy question) reports the order number missing. See the threshold proposal. |

- [x] I confirm I reviewed the decisions for all 30 tickets.

## Unresolved / needs approval

- **Runtime/stack:** Python 3.12 via uv (HQ27 pin), package floor 3.10. FastAPI, pydantic v2, httpx, jsonschema.
- **Decision provider:** `jev-latest` → `jev-1.13.0`. Fallback provider not enabled.
- **Jev thresholds: re-measured proposal (nothing changed in code).** Current settings: 0.60 choice floor, 0.30 runner-up, 0.50 noul yes, 0.35 to 0.65 borderline. One Jev-only pass over all 30 tickets with the canonical questions (Oct 18):

  | question | min | median | max | < 0.60 today |
  |---|---|---|---|---|
  | issue_type | 0.76 | 1.00 | 1.00 | 0 / 30 |
  | customer_intent | 0.51 | 0.96 | 1.00 | 3 / 30 |
  | next_action | 0.29 | 0.89 | 1.00 | 7 / 30 |

  Asking Jev in the canonical vocabulary removed most low-confidence noise (`issue_type` never drops below 0.76). **26 / 30 decisions come back `needs_review`, but only 1 because of uncertainty alone.** The driver is now HQ27's rule that any `missing_information` or clarification signal requires review: `clarification_required` fires on 19 / 30.

  Proposed, each simulated on the same raw answers:
  1. **Choice floors:** keep `issue_type` 0.60, lower `customer_intent` to 0.50 and `next_action` to 0.45, narrow the noul borderline band to 0.40 to 0.60. This cuts `decision_uncertain` from 15 tickets to 5 but changes the review count by 0, because those tickets need review for other reasons anyway.
  2. **Product rule (code, not a threshold):** report "product or item involved" as missing only when the order number is also missing, since an order number identifies the product. Result: 23 / 30, and `clarification_required` drops from 19 to 14 (tickets 13, 26 and 28 become `completed`).
  3. **Escalation cutoff 0.75 instead of 0.50:** escalation then fires on exactly tickets 1, 10, 11, 15 and 24 (legal, regulatory, bank-dispute and supervisor requests). At 0.50 it also catches tickets 2, 4, 21, 22 and 23 (p 0.51 to 0.72). The trade-off: ticket 22's safety risk (p 0.69) would then rely on the HQ30 safety guard downstream.
  4. **All three together:** 20 / 30 `needs_review`.
- **Retries and timeouts:** none, per HQ27 (`automatic_retries: 0`). Jev 20 s, matching the decisions deadline.

## Known limitations

- **Jev drift:** scores move by about ±0.05 between identical runs, so cutoffs near a cluster (escalation p 0.51 to 0.54 on tickets 2, 21 and 23) are unstable. 30 tickets is a small tuning set.
- **Incomplete order numbers:** "SNX-441" (ticket 14) isn't flagged as incomplete.
- **Out-of-scope labels can look like real cases:** ticket 18 is labelled `delivery_issue / review_refund_request`. The `out_of_scope` signal and review routing are what handle such tickets.
- **Weak escalation signals fire at the current 0.50 cutoff:** tickets 2, 21 and 23 (p 0.51 to 0.54). See the proposed 0.75 cutoff.
- **Ticket 27** (a return-policy question) reports the order number as missing.
- **Coarse canonical labels:** "deliver it or refund me" maps to intent `other` by design (ticket 24), and payment failures and replacements both route to `route_to_agent`.
- **Guards are keyword heuristics.** Review reasons flag for review and never block or rewrite. Human review is the backstop.
