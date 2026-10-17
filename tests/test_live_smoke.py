"""Opt-in live checks. Skipped unless RUN_LIVE=1 and the relevant key is set.

    RUN_LIVE=1 pytest -m live -s        (PowerShell: $env:RUN_LIVE="1"; pytest -m live -s)

These prove the live path works. Language quality is judged by a human using
scripts/live_smoke.py output, never by exact-text assertions.
"""

import os

import pytest
from dotenv import load_dotenv

from backend.config import Services
from tests.conftest import gen_request, op_request

load_dotenv()
LIVE = os.getenv("RUN_LIVE") == "1"
pytestmark = pytest.mark.live


@pytest.mark.skipif(not (LIVE and os.getenv("TYPESAFE_API_KEY")), reason="set RUN_LIVE=1 and TYPESAFE_API_KEY")
def test_live_jev_normal_and_incomplete():
    services = Services.from_env()
    normal = services.decisions.decide(op_request("ORDER SNX-6612 DELIVERED WRONG ITEM. I ORDERED NIKE RUNNING SHOES SIZE 11 AND THEY SENT A SANDAL."))
    incomplete = services.decisions.decide(op_request("not working. please help.", tid="TKT-003"))
    print("\nnormal:", normal.model_dump_json(indent=2), "\nincomplete:", incomplete.model_dump_json(indent=2))
    assert normal.status in ("completed", "needs_review") and normal.data.provider.id == "typesafe-jev"
    assert incomplete.status in ("completed", "needs_review") and incomplete.data.needs_clarification


@pytest.mark.skipif(not (LIVE and os.getenv("OPENAI_API_KEY")), reason="set RUN_LIVE=1 and OPENAI_API_KEY")
def test_live_generation_runs():
    services = Services.from_env()
    req = gen_request("not working. please help.", tid="TKT-003")
    s, r = services.summaries.generate(req), services.responses.generate(req)
    print("\nsummary:", s.model_dump_json(indent=2), "\nresponse:", r.model_dump_json(indent=2))
    assert s.status in ("completed", "needs_review") and s.data.unknowns
    assert r.status in ("completed", "needs_review")
