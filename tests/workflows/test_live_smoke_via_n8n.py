"""Offline checks for `scripts/live_smoke.py --via-n8n` (no n8n, no network, no keys)."""

import copy
import importlib.util
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = Path(__file__).resolve().parent / "runs" / "hq06-live-phase3.json"
URL = "http://127.0.0.1:5678/webhook/shopnest/tickets"

spec = importlib.util.spec_from_file_location("live_smoke", ROOT / "scripts" / "live_smoke.py")
live_smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live_smoke)


def recorded_runs():
    return json.loads(PHASE3.read_text(encoding="utf-8"))["runs"]


def check(run):
    headers = {"x-shopnest-mode": run["mode"], "x-shopnest-route": run["route"]}
    return live_smoke.check_live_result(run["request"], run["http_status"], headers, run["result"])


def test_recorded_real_model_runs_pass_the_check():
    runs = recorded_runs()
    assert len(runs) == 10
    for run in runs:
        assert check(run) == [], run["support_ticket_id"]


def mutate(path, value):
    run = copy.deepcopy(recorded_runs()[0])
    target = run
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return run


@pytest.mark.parametrize("path, value, expected", [
    (["result", "data", "mode"], "mock", "mode 'mock', not 'live'"),
    (["mode"], "mock", "X-ShopNest-Mode 'mock', not 'live'"),
    (["result", "request_id"], "run-999", "request_id 'run-999' != sent"),
    (["result", "support_ticket_id"], "2", "support_ticket_id '2' != sent"),
    (["result", "data", "decision", "provider", "id"], "mock", "decision was served by the mock"),
    (["result", "data", "agent_summary", "generator", "id"], "mock", "agent_summary was served by the mock"),
    (["result", "data", "customer_response", "source_ticket_id"], "99", "customer_response source_ticket_id '99'"),
    (["result", "data", "response_evaluation", "artifact_id"], "customer_response:9:x", "response_evaluation graded"),
    (["result", "status"], "failed", "status failed"),
    (["http_status"], 500, "HTTP 500 for status needs_review"),
    (["result"], "<html>", "body is not a JSON object"),
])
def test_mock_mode_mismatches_and_failures_are_reported(path, value, expected):
    problems = check(mutate(path, value))
    assert any(expected in p for p in problems), problems


def test_mock_served_ws1_stage_reason_is_reported():
    run = copy.deepcopy(recorded_runs()[0])
    run["result"]["review"]["reasons"].append("decision:served_by_mock_in_live_mode")
    assert "decision was served by the mock" in check(run)


def test_transport_failures_are_recorded_and_the_log_is_still_written(monkeypatch, tmp_path):
    errors = iter([urllib.error.URLError(ConnectionRefusedError(61, "Connection refused")), TimeoutError("timed out")])

    def fail(*args, **kwargs):
        raise next(errors)

    monkeypatch.setattr(live_smoke.urllib.request, "urlopen", fail)
    out = tmp_path / "run.json"
    code = live_smoke.run_via_n8n(URL, ["1", "3"], {"1": "first ticket", "3": "second ticket"}, str(out), timeout=1)
    log = json.loads(out.read_text(encoding="utf-8"))
    assert code == 1
    assert log["failed"] == ["1", "3"]
    assert "Connection refused" in log["runs"][0]["transport_error"]
    assert log["runs"][1]["transport_error"] == "TimeoutError: timed out"
    assert all(r["result"] is None and r["problems"] for r in log["runs"])


class FakeResponse:
    def __init__(self, status, body, headers):
        self.status, self.body, self.headers = status, body, headers

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


def test_a_mock_mode_reply_fails_the_run(monkeypatch, tmp_path):
    def reply(req, timeout):
        sent = json.loads(req.data)
        result = {"schema_version": "result.v1", "request_id": sent["request_id"], "support_ticket_id": sent["support_ticket_id"],
                  "status": "completed", "data": {"mode": "mock", "stage_statuses": {}}, "error": None,
                  "review": {"required": False, "reasons": []}}
        return FakeResponse(200, json.dumps(result).encode(), {"X-ShopNest-Mode": "mock", "X-ShopNest-Route": "draft_ready_for_agent"})

    monkeypatch.setattr(live_smoke.urllib.request, "urlopen", reply)
    out = tmp_path / "run.json"
    assert live_smoke.run_via_n8n(URL, ["1"], {"1": "a ticket"}, str(out), timeout=1) == 1
    problems = json.loads(out.read_text(encoding="utf-8"))["runs"][0]["problems"]
    assert "mode 'mock', not 'live'" in problems and "X-ShopNest-Mode 'mock', not 'live'" in problems


def test_via_n8n_never_builds_the_in_process_providers(monkeypatch, tmp_path):
    def no_services():
        raise AssertionError("--via-n8n must not call the providers in-process")

    def refuse(*args, **kwargs):
        raise urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))

    monkeypatch.setattr(live_smoke.Services, "from_env", staticmethod(no_services))
    monkeypatch.setattr(live_smoke.urllib.request, "urlopen", refuse)
    out = tmp_path / "run.json"
    monkeypatch.setattr(sys, "argv", ["live_smoke.py", "--via-n8n", URL, "--ids", "1", "--out", str(out)])
    assert live_smoke.main() == 1
    assert json.loads(out.read_text(encoding="utf-8"))["tickets"] == 1
