"""scripts/live_smoke.py must fail the run when any result failed (or was refused). Offline, no API calls."""

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("live_smoke", Path(__file__).resolve().parent.parent / "scripts" / "live_smoke.py")
live_smoke = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(live_smoke)


def _row(tid="3", decision="needs_review", summary="completed", response="completed", code=None):
    def res(status):
        return {"status": status, "error": {"code": code} if status in ("failed", "refused") else None}

    return {"ticket_id": tid, "decision": res(decision), "summary": res(summary), "response": res(response)}


def test_all_ran_exits_zero():
    assert live_smoke.exit_code([_row(), _row("4", decision="completed", response="needs_review")]) == (0, [])


def test_failed_result_exits_nonzero():
    code, bad = live_smoke.exit_code([_row(), _row("11", summary="failed", code="provider_timeout")])
    assert code == 1 and bad == ["ticket 11 summary failed (provider_timeout)"]


@pytest.mark.parametrize("allow, expected", [(False, 1), (True, 0)])
def test_refused_fails_unless_allowed(allow, expected):
    code, _ = live_smoke.exit_code([_row("18", response="refused", code="model_refusal")], allow_refused=allow)
    assert code == expected


def test_failed_still_fails_when_refused_allowed():
    code, _ = live_smoke.exit_code([_row(decision="failed", code="provider_auth")], allow_refused=True)
    assert code == 1


def test_contract_violation_fails_the_run():
    rows = [{**_row(), "contract": ["summaries: Decision review signal was lost."]}]
    code, bad = live_smoke.exit_code(rows)
    assert code == 1 and bad == ["ticket 3 contract violation (summaries: Decision review signal was lost.)"]


def test_importing_the_script_loads_no_env_or_provider():
    """HQ27 import policy: loading the script (as this test module does) must not import config, Jev or dotenv."""
    import subprocess
    import sys

    script = Path(__file__).resolve().parent.parent / "scripts" / "live_smoke.py"
    code = (
        "import importlib.util, sys; "
        f"spec = importlib.util.spec_from_file_location('live_smoke', r'{script}'); "
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        "bad = [n for n in ('backend.config', 'backend.decisions.jev', 'dotenv') if n in sys.modules]; "
        "print(bad); sys.exit(1 if bad else 0)"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_decisions_only_rows_are_checked():
    rows = [{"ticket_id": "3", "decision": {"status": "failed", "error": {"code": "provider_auth"}}}]
    assert live_smoke.exit_code(rows)[0] == 1


def test_conformance_reports_a_contract_violation():
    """PR #4 round 3 P2: live results are run through validate_result before evidence is saved."""
    from backend.common.grounding import ESCALATION_REASON
    from backend.generation.base import GenerationSettings
    from backend.summary.service import SummaryService
    from tests.conftest import decision, gen_request

    req = gen_request(decision=decision(uncertainty_reasons=[ESCALATION_REASON]))
    good = SummaryService(None, GenerationSettings(temperature=0.2, max_tokens=300)).generate(req)  # no model: a valid PROVIDER_UNAVAILABLE failure envelope
    assert live_smoke.conformance("summaries", req, good) == []
    broken = good.model_copy(update={"request_id": "someone-else"})
    violations = live_smoke.conformance("summaries", req, broken)
    assert len(violations) == 1 and violations[0].startswith("summaries: ")


# ------------------------------------------------------------ PR #4 round 4: no silent skips, no empty runs

TICKETS = {"3": "not working. please help.", "18": "Your DoorDash driver was over an hour late."}


def test_unknown_id_is_reported_and_fails():
    unknown = live_smoke.unknown_ids(["999"], TICKETS)
    code, bad = live_smoke.exit_code([], unknown=unknown)
    assert unknown == ["999"] and code == 1
    assert "unknown ticket id 999 (not in the dataset)" in bad


def test_mix_of_known_and_unknown_ids_fails_on_the_unknown_one():
    unknown = live_smoke.unknown_ids(["3", "999", "18"], TICKETS)
    assert unknown == ["999"]
    code, bad = live_smoke.exit_code([_row("3"), _row("18")], unknown=unknown)
    assert code == 1 and bad == ["unknown ticket id 999 (not in the dataset)"]


def test_no_rows_fails():
    assert live_smoke.exit_code([]) == (1, ["no ticket was exercised"])


def test_unknown_id_exits_before_any_provider_is_built():
    """`live_smoke.py --ids 999` exits 1 without importing backend.config, so no .env load and no API call."""
    import subprocess
    import sys

    script = Path(__file__).resolve().parent.parent / "scripts" / "live_smoke.py"
    code = (
        "import importlib.util, sys; "
        f"spec = importlib.util.spec_from_file_location('live_smoke', r'{script}'); "
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        "sys.argv = ['live_smoke.py', '--ids', '999']; rc = m.main(); "
        "loaded = [n for n in ('backend.config', 'backend.decisions.jev', 'dotenv') if n in sys.modules]; "
        "print('rc', rc, 'loaded', loaded); sys.exit(0 if rc == 1 and not loaded else 3)"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "NOT OK: unknown ticket id 999 (not in the dataset)" in proc.stdout


def test_bare_ids_exits_before_any_provider_is_built():
    """PR #4 round 6 (Richard P2): `live_smoke.py --ids` with nothing after it is an empty selection, not the
    default live set. It exits 1 without importing backend.config, the Jev client or dotenv."""
    import subprocess
    import sys

    script = Path(__file__).resolve().parent.parent / "scripts" / "live_smoke.py"
    code = (
        "import importlib.util, sys; "
        f"spec = importlib.util.spec_from_file_location('live_smoke', r'{script}'); "
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        "sys.argv = ['live_smoke.py', '--ids']; rc = m.main(); "
        "loaded = [n for n in ('backend.config', 'backend.decisions.jev', 'dotenv') if n in sys.modules]; "
        "print('rc', rc, 'loaded', loaded); sys.exit(0 if rc == 1 and not loaded else 3)"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "NOT OK: no ticket ids given" in proc.stdout
