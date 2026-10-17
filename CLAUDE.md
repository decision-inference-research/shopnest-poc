# Agent notes for this repo (WS1)

- Read README.md first. Tasks are tracked in decision-inference-research/HQ (HQ02 #28, HQ03 #29, HQ04 #30).
- Jev is TypeSafe's System One model. Follow the TypeSafe skill (https://github.com/typesafe-ai/skills/blob/main/skills/typesafe-ai/SKILL.md) and the live docs (https://docs.typesafe.ai/llms.txt): rules in code, semantic judgment via Choice/Noul/Score, one fan-out request, confidence-based routing.
- Never commit `.env` or any key. Tests must stay offline: inject `httpx.MockTransport`, never call real APIs outside `tests/test_live_smoke.py` and `scripts/live_smoke.py`.
- Do not change `backend/common/contracts.py` label sets or fields without coordinating with HQ01 (#27).
- WS1 work lives on branch `ws1-hq02-hq03-hq04` and goes to `main` through one combined PR for HQ02/HQ03/HQ04 (they share the host and contract module), reviewed and merged by Richard. Never commit or push to `main`. PR body starts with `Refs decision-inference-research/HQ#28, decision-inference-research/HQ#29, decision-inference-research/HQ#30`. Never use Closes/Fixes keywords.
- Run `pytest` before every commit.
