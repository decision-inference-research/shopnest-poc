"""Opt-in live checks. Excluded by default (pytest addopts -m "not live"); also skipped without keys.

    $env:RUN_LIVE="1"; uv run --locked --extra dev pytest -m live -s

These prove the live path works and conforms to HQ27. Language quality is judged by a
human using scripts/live_smoke.py output, never by exact-text assertions. Provider
modules and .env are only loaded inside the tests (HQ27 import policy).
"""

import os

import pytest

from tests.conftest import assert_conforms, gen_request, op_request

pytestmark = pytest.mark.live
LIVE = os.getenv("RUN_LIVE") == "1"


def _services():
    from backend.config import services_from_env  # lazy: loads .env and provider clients

    return services_from_env()


@pytest.mark.skipif(not LIVE, reason="set RUN_LIVE=1 (and TYPESAFE_API_KEY in .env)")
def test_live_jev_normal_and_incomplete():
    services = _services()
    if services.decisions.provider is None:
        pytest.skip("TYPESAFE_API_KEY is not set")
    normal_req = op_request("ORDER SNX-6612 DELIVERED WRONG ITEM. I ORDERED NIKE RUNNING SHOES SIZE 11 AND THEY SENT A SANDAL.")
    incomplete_req = op_request("not working. please help.", tid="TKT-003")
    normal, incomplete = services.decisions.decide(normal_req), services.decisions.decide(incomplete_req)
    print("\nnormal:", normal.model_dump_json(indent=2), "\nincomplete:", incomplete.model_dump_json(indent=2))
    assert_conforms("decisions", normal_req, normal)
    assert_conforms("decisions", incomplete_req, incomplete)
    assert normal.status in ("completed", "needs_review") and normal.data.provider.id == "typesafe-jev"
    assert incomplete.status == "needs_review" and "clarification_required" in incomplete.review.reasons


@pytest.mark.skipif(not LIVE, reason="set RUN_LIVE=1 (and OPENAI_API_KEY in .env)")
def test_live_generation_runs_and_conforms():
    services = _services()
    if services.summaries is None or services.summaries.model is None:
        pytest.skip("OPENAI_API_KEY is not set")
    decision_req = op_request("not working. please help.", tid="TKT-003")
    decision = services.decisions.decide(decision_req)
    # The summary must run on the live decision, never a synthetic clean one (PR #4 round 3).
    assert decision.data is not None, f"live decision failed, so the decision-to-summary path was not exercised: {decision.error}"
    req = gen_request("not working. please help.", tid="TKT-003", decision=decision.data)
    s = services.summaries.generate(req)
    print("\nsummary:", s.model_dump_json(indent=2))
    assert_conforms("summaries", req, s)
    assert s.status in ("completed", "needs_review") and s.data.unknowns
    r = services.responses.generate(req)
    print("\nresponse:", r.model_dump_json(indent=2))
    assert_conforms("customer-responses", req, r)
    assert r.status in ("completed", "needs_review")
