# Agent notes for this repo (WS1)

- Read README.md first. Tasks are tracked in decision-inference-research/HQ: HQ27 contracts (#27, Richard), HQ28 decisions (#28), HQ29 summary (#29), HQ30 response (#30).
- Jev is TypeSafe's System One model. Follow the TypeSafe skill (https://github.com/typesafe-ai/skills/blob/main/skills/typesafe-ai/SKILL.md) and the live docs (https://docs.typesafe.ai/llms.txt): rules in code, semantic judgment via Choice/Noul/Score, one fan-out request, confidence-based routing.
- Never commit `.env` or any key. Tests must stay offline: inject `httpx.MockTransport`, never call real APIs outside `tests/test_live_smoke.py` and `scripts/live_smoke.py`.
- HQ27 (`contracts/v1`, `backend/common/contract_*`, `backend/contract_app.py`, shared CI) is owned by Richard. WS1 conforms to it: canonical labels and error codes, `validate_result` on every result, one shared host with WS1 components injected. Do not change WS1 labels or fields without an HQ27 contract change.
- Test modules must not import `backend.config`, `backend.decisions.jev` or `dotenv` at import time (HQ27 workflow policy); import them lazily inside tests.
- WS1 PRs are stacked: PR #3 (`hq02-jev-decision-adapter`, HQ28) → PR #4 (`hq03-agent-summary`, HQ29) → PR #5 (`hq04-customer-response`, HQ30). Update them with merges only (no rebase, no force-push). Richard reviews and merges. Never commit or push to `main`. Each PR body starts with only its own `Refs decision-inference-research/HQ#<n>` line. Never use Closes/Fixes keywords.
- Before every commit run the CI check locally: `uv sync --locked --extra dev`, `uv run --locked --extra dev python scripts/build_contract_baseline.py --check`, `uv run --locked --extra dev pytest -q -p no:cacheprovider`.
