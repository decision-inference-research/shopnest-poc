# shopnest-poc
CUS-690 class implementation: n8n workflows, decision providers, LLM integration, and evaluation

HQ27 defines the canonical v1 contracts and offline component host. Its host
lives at `backend.contract_app`; the WS1 operations below are served by that same
host through injected WS1 components (`backend.app`).

## WS1: AI Backend & Integration

WS1 owns three HTTP operations that n8n calls for each support ticket:

| Task | Endpoint | Does |
|---|---|---|
| HQ28 | `POST /v1/decisions` | Jev (TypeSafe) classifies the ticket into the HQ27 canonical labels: issue type, intent, next action, missing info |
| HQ29 | `POST /v1/summaries` | LLM writes a 1 to 3 sentence agent summary that keeps unknowns explicit |
| HQ30 | `POST /v1/customer-responses` | LLM drafts an empathetic reply with one next step, never claiming an action happened |

Requests and results follow the HQ27 canonical v1 contracts (`contracts/v1`): summaries and responses require the `decision.v1` from `/v1/decisions`, every body is a `result.v1` envelope with `status` = `completed | needs_review | failed | refused`, and HTTP status follows `contracts/v1/policy.json`.

### Setup (Windows, PowerShell)

```powershell
cd shopnest-poc
py -3.11 -m venv .venv          # any Python 3.10+ works
.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
uv sync --locked --extra dev    # the shared environment (HQ27); avoid ad hoc pip installs
copy .env.example .env          # then fill in the keys
uv run --locked --extra dev pytest -q   # offline: no keys, no network, no n8n (same as CI)
```

### Run the API

```powershell
uv run --locked uvicorn backend.app:create_live_app --factory --port 8000
```
This is the shared HQ27 host with the real WS1 services injected (`.env` is loaded only by this factory). `GET /healthz` reports `mode: injected`.

Run the shared offline contract host with:

```powershell
uv run --locked uvicorn backend.contract_app:create_mock_app --factory --host 127.0.0.1 --port 8000
```

### Live smoke (needs real keys in .env)

```powershell
uv run --locked python scripts/live_smoke.py --decisions-only   # Jev only
uv run --locked python scripts/live_smoke.py                    # dev set: tickets 1, 3, 18, 21, 23
$env:RUN_LIVE="1"; uv run --locked --extra dev pytest -m live -s   # live pytest checks
```
Output lands in `evidence/` (gitignored). Read it, tick the Human check lines, and paste the relevant part into the PR.

### Design notes

- **Jev usage follows the TypeSafe skill guidance:** code holds the rules and thresholds, Jev only makes semantic judgments, and all nine questions (3 Choice keyed by the canonical labels, 6 Noul) go in one fan-out request. Two Nouls (escalation, out of scope) carry signals the canonical labels cannot, as fixed uncertainty reasons. Native confidence and probabilities are used only to write `uncertainty_reasons`; nothing is synthesized.
- **No silent provider switch.** `DECISION_PROVIDER=jev` is the default. The OpenAI fallback only runs if someone sets `DECISION_PROVIDER=openai`.
- **Missing keys never crash the app.** The affected endpoint returns `failed` with `error.code = PROVIDER_UNAVAILABLE` (HTTP 503).
- **Grounding guards** (deterministic, never rewrite text, only add review reasons): order numbers not in the ticket, completed-action claims ("we have refunded"), timelines outside the supplied policy (3 to 5 and 5 to 7 business days), length over guidance, escalation and out-of-scope cases, asking for an order number the ticket already gives, missing stop-using advice on safety tickets, legal/regulatory/payment-dispute threats (`threat_requires_priority_review`), timing promises (`timing_promise`), and summaries that assert a policy breach (`summary_asserts_policy_breach`). `python scripts/regrade_evidence.py <evidence.json>` re-applies the current guards to saved evidence without calling any API.
- **HTTP mapping (HQ27 policy):** 200 for completed / needs_review; 400 `INVALID_INPUT` / `UNSUPPORTED_VERSION`; 413 oversized body; 422 `PROVIDER_REFUSED`; 502 `INVALID_PROVIDER_OUTPUT`; 503 `PROVIDER_UNAVAILABLE`; 504 `PROVIDER_TIMEOUT`; 500 `INTERNAL_ERROR`. Error messages are fixed public strings; provider detail never reaches a result.
- **Contracts:** `backend/common/contracts.py` mirrors the HQ27 schemas in pydantic; `contract_v1.validate_result` is the authority and the host runs it on every WS1 result.

### Layout

```
backend/
  app.py              WS1 entry point: the shared HQ27 host (contract_app) with WS1 components injected
  components.py       WS1 async components + Services container (no env/provider imports)
  config.py           builds services from .env
  common/             contracts, result envelope, OpenAI JSON client, grounding checks
  decisions/          HQ02: Jev questions, Jev client + mapping, OpenAI fallback, service
  generation/base.py  shared generate -> validate -> envelope flow
  summary/            HQ03: prompt_v1.md, prompt_v2.md (active) + service
  response/           HQ04: prompt_v1.md, prompt_v2.md (active) + service
fixtures/ws1/         FX-01..FX-09 provisional fixtures + manifest.json
fixtures/tickets/     the 30-ticket course dataset
scripts/live_smoke.py bounded live run that writes human-review evidence
tests/                offline unit, contract and HTTP tests (+ opt-in live tests)
docs/pr/              WS1_PR_BODY.md: combined PR body for HQ02/HQ03/HQ04
```

### Decisions awaiting approval (Richard / HQ01)

- Runtime: Python 3.10+, FastAPI, pydantic v2, httpx, pytest.
- Label sets for `issue_type`, `customer_intent`, `next_action` (in `contracts.py`).
- Jev thresholds: choice confidence floor 0.60, runner-up issue 0.30, noul yes 0.50, borderline 0.35 to 0.65 (`decisions/jev.py`).
- Generation model `gpt-4o-mini` with temperature 0.2 / 300 tokens (summary) and 0.4 / 500 tokens (response).
- Retries: none built in yet (budget is an HQ01 decision). Timeouts: Jev 20 s, OpenAI 30 s.
- HTTP status mapping above.
