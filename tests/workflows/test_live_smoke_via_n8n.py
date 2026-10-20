"""Offline checks for `scripts/live_smoke.py --via-n8n` (no n8n, no network, no keys)."""

import copy
import importlib.util
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = Path(__file__).resolve().parent / "runs" / "hq06-live-phase3.json"
URL = "http://127.0.0.1:5678/webhook/shopnest/tickets-live"

spec = importlib.util.spec_from_file_location("live_smoke", ROOT / "scripts" / "live_smoke.py")
live_smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live_smoke)


def recorded_runs():
    return json.loads(PHASE3.read_text(encoding="utf-8"))["runs"]


def hq27_run(run):
    """Adapt ticket 1's historical labels for current-contract checker tests."""
    run = copy.deepcopy(run)
    run["result"]["data"]["decision"].update(
        issue_type="other", customer_intent="replacement_request", next_action="route_to_agent",
    )
    return run


def check(run):
    headers = {"x-shopnest-mode": run["mode"], "x-shopnest-route": run["route"]}
    return live_smoke.check_live_result(run["request"], run["http_status"], headers, run["result"])


def test_historical_run_fails_current_contract_but_canonical_shape_passes():
    run = recorded_runs()[0]
    assert any(p.startswith("final.result contract violation") for p in check(run))
    assert check(hq27_run(run)) == []


def mutate(path, value):
    run = hq27_run(recorded_runs()[0])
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
    run = mutate(path, value)
    if path == ["result", "status"]:
        run["result"].update(
            error={"code": "PROVIDER_UNAVAILABLE", "message": "down", "retryable": True},
            review={"required": True, "reasons": ["decision:PROVIDER_UNAVAILABLE"]},
        )
    problems = check(run)
    assert any(expected in p for p in problems), problems


def test_mock_served_ws1_stage_reason_is_reported():
    run = hq27_run(recorded_runs()[0])
    run["result"]["review"]["reasons"].append("decision:served_by_mock_in_live_mode")
    assert "decision was served by the mock" in check(run)


def test_missing_ws1_stage_output_fails_a_needs_review_run():
    run = hq27_run(recorded_runs()[0])
    assert (run["result"]["status"], run["http_status"]) == ("needs_review", 200)
    data = run["result"]["data"]
    data["agent_summary"] = data["customer_response"] = None
    data["stage_statuses"]["agent_summary"] = data["stage_statuses"]["customer_response"] = "failed"
    problems = check(run)
    assert any(p.startswith("agent_summary is missing") for p in problems), problems
    assert any(p.startswith("customer_response is missing") for p in problems), problems


def test_ws1_stage_without_a_provider_id_or_with_a_failed_stage_is_reported():
    run = hq27_run(recorded_runs()[0])
    data = run["result"]["data"]
    data["decision"]["provider"]["id"] = "mock"
    data["agent_summary"]["generator"]["id"] = "mock"
    data["customer_response"] = None
    data["stage_statuses"]["customer_response"] = "failed"
    problems = check(run)
    assert "decision was served by the mock" in problems
    assert "agent_summary was served by the mock" in problems
    assert "customer_response is missing (stage failed)" in problems


def test_completed_run_with_every_ws1_stage_null_is_reported():
    run = hq27_run(recorded_runs()[0])
    run["result"].update(status="completed", review={"required": False, "reasons": []})
    for stage in ("decision", "agent_summary", "customer_response"):
        run["result"]["data"][stage] = None
        run["result"]["data"]["stage_statuses"][stage] = "failed"
    missing = [p.split(" is missing")[0] for p in check(run) if " is missing" in p]
    assert missing == ["decision", "agent_summary", "customer_response"]


def test_refused_and_failed_replies_keep_their_status_rules():
    run = hq27_run(recorded_runs()[0])
    result = run["result"]
    for stage in ("decision", "agent_summary", "customer_response", "summary_evaluation", "response_evaluation"):
        result["data"][stage] = None
    result.update(status="refused", error={"code": "PROVIDER_REFUSED", "message": "Provider declined.", "retryable": False},
                  review={"required": True, "reasons": ["decision:refused:PROVIDER_REFUSED"]})
    run["http_status"] = 422
    statuses = result["data"]["stage_statuses"]
    for stage in statuses:
        statuses[stage] = "refused" if stage == "decision" else "skipped"
    assert check(run) == ["status refused (PROVIDER_REFUSED)"]
    headers = {"x-shopnest-mode": run["mode"], "x-shopnest-route": run["route"]}
    assert live_smoke.check_live_result(run["request"], 422, headers, result, allow_refused=True) == []
    result.update(status="failed", error={"code": "PROVIDER_UNAVAILABLE", "message": "down", "retryable": True})
    run["http_status"] = 503
    assert check(run) == ["status failed (PROVIDER_UNAVAILABLE)"]


def test_transport_failures_are_recorded_and_the_log_is_still_written(monkeypatch, tmp_path):
    errors = iter([urllib.error.URLError(ConnectionRefusedError(61, "Connection refused")), TimeoutError("timed out")])

    def fail(*args, **kwargs):
        raise next(errors)

    monkeypatch.setattr(live_smoke, "_open_request", fail)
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
        result = hq27_run(recorded_runs()[0])["result"]
        result.update(request_id=sent["request_id"], support_ticket_id=sent["support_ticket_id"])
        result["data"]["mode"] = "mock"
        return FakeResponse(200, json.dumps(result).encode(), {"X-ShopNest-Mode": "mock", "X-ShopNest-Route": "draft_ready_for_agent"})

    monkeypatch.setattr(live_smoke, "_open_request", reply)
    out = tmp_path / "run.json"
    assert live_smoke.run_via_n8n(URL, ["1"], {"1": "a ticket"}, str(out), timeout=1) == 1
    problems = json.loads(out.read_text(encoding="utf-8"))["runs"][0]["problems"]
    assert "mode 'mock', not 'live'" in problems and "X-ShopNest-Mode 'mock', not 'live'" in problems


def test_via_n8n_never_builds_the_in_process_providers(monkeypatch, tmp_path):
    def no_services():
        raise AssertionError("--via-n8n must not call the providers in-process")

    def refuse(*args, **kwargs):
        raise urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))

    import backend.config

    monkeypatch.setattr(backend.config, "services_from_env", no_services)
    monkeypatch.setattr(live_smoke, "n8n_live_key", lambda: "test-live-key")
    monkeypatch.setattr(live_smoke, "_open_request", refuse)
    out = tmp_path / "run.json"
    monkeypatch.setattr(sys, "argv", ["live_smoke.py", "--via-n8n", URL, "--ids", "1", "--out", str(out)])
    assert live_smoke.main() == 1
    assert json.loads(out.read_text(encoding="utf-8"))["tickets"] == 1


def never_send(*args, **kwargs):
    raise AssertionError("an unknown ticket id must not be sent")


def test_via_n8n_without_a_live_key_sends_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(live_smoke, "n8n_live_key", lambda: None)
    monkeypatch.setattr(live_smoke, "_open_request", never_send)
    out = tmp_path / "run.json"
    monkeypatch.setattr(sys, "argv", ["live_smoke.py", "--via-n8n", URL, "--ids", "1", "--out", str(out)])
    assert live_smoke.main() == 1
    assert not out.exists()


def test_the_live_key_goes_in_the_header_and_never_into_the_log(monkeypatch, tmp_path):
    seen = []

    def refuse(req, timeout):
        seen.append(req.get_header("X-shopnest-live-key"))
        raise urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))

    monkeypatch.setattr(live_smoke, "_open_request", refuse)
    out = tmp_path / "run.json"
    assert live_smoke.run_via_n8n(URL, ["1"], {"1": "a ticket"}, str(out), timeout=1, live_key="test-live-key") == 1
    assert seen == ["test-live-key"]
    assert "test-live-key" not in out.read_text(encoding="utf-8")


def test_unknown_ticket_id_fails_the_run_without_sending_anything(monkeypatch, tmp_path):
    monkeypatch.setattr(live_smoke, "_open_request", never_send)
    out = tmp_path / "run.json"
    assert live_smoke.run_via_n8n(URL, ["999"], {"1": "a ticket"}, str(out), timeout=1) == 1
    log = json.loads(out.read_text(encoding="utf-8"))
    assert (log["tickets"], log["sent"], log["failed"]) == (1, 0, ["999"])
    assert log["runs"][0]["problems"][0].startswith("unknown ticket id '999'")


def test_an_unknown_id_fails_the_run_even_when_the_other_tickets_pass(monkeypatch, tmp_path):
    recorded = hq27_run(recorded_runs()[0])  # adapt old labels; preserve the historical evidence file

    def reply(req, timeout):
        result = copy.deepcopy(recorded["result"])
        result["request_id"] = json.loads(req.data)["request_id"]
        return FakeResponse(200, json.dumps(result).encode(), {"X-ShopNest-Mode": "live", "X-ShopNest-Route": recorded["route"]})

    monkeypatch.setattr(live_smoke, "_open_request", reply)
    out = tmp_path / "run.json"
    assert live_smoke.run_via_n8n(URL, ["1", "999"], {"1": "a ticket"}, str(out), timeout=1) == 1
    log = json.loads(out.read_text(encoding="utf-8"))
    assert (log["sent"], log["failed"]) == (1, ["999"])
    assert log["runs"][0]["problems"] == []


def test_a_run_that_sends_no_ticket_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(live_smoke, "_open_request", never_send)
    out = tmp_path / "run.json"
    assert live_smoke.run_via_n8n(URL, [], {}, str(out), timeout=1) == 1
    assert json.loads(out.read_text(encoding="utf-8"))["sent"] == 0


def test_malformed_final_result_fails_contract_validation():
    run = mutate(["result", "review"], None)
    assert any(p.startswith("final.result contract violation") for p in check(run))


def test_custom_remote_urls_require_https_and_local_http_is_allowed():
    with pytest.raises(ValueError, match="HTTPS is required"):
        live_smoke._validate_n8n_url("http://n8n.example.com/webhook/live")
    live_smoke._validate_n8n_url(URL)
    live_smoke._validate_n8n_url("https://n8n.example.com/webhook/live")


def test_cross_origin_redirect_is_not_followed_with_live_key(monkeypatch):
    def opener(handler):
        class FakeOpener:
            def open(self, req, timeout):
                assert req.get_header("X-shopnest-live-key") == "test-live-key"
                assert handler.redirect_request(
                    req, None, 302, "Found", {}, "https://other.example.com/live"
                ) is None
                raise urllib.error.HTTPError(req.full_url, 302, "Found", {}, io.BytesIO(b""))

        return FakeOpener()

    monkeypatch.setattr(live_smoke.urllib.request, "build_opener", opener)
    code, _, _ = live_smoke._post_json("https://n8n.example.com/webhook/live", {}, 1, "test-live-key")
    assert code == 302


def test_insecure_custom_url_is_logged_as_rejected_without_sending(monkeypatch, tmp_path):
    monkeypatch.setattr(live_smoke, "_open_request", never_send)
    out = tmp_path / "run.json"
    assert live_smoke.run_via_n8n(
        "http://n8n.example.com/webhook/live", ["1"], {"1": "ticket"}, str(out), timeout=1,
        live_key="test-live-key",
    ) == 1
    log = json.loads(out.read_text(encoding="utf-8"))
    assert log["runs"][0]["problems"] == ["request rejected: HTTPS is required for non-loopback n8n URLs"]
    assert "test-live-key" not in out.read_text(encoding="utf-8")


def test_allow_refused_flag_reaches_n8n_runner(monkeypatch):
    seen = {}
    monkeypatch.setattr(live_smoke, "n8n_live_key", lambda: "test-live-key")

    def run_via_n8n(*args, **kwargs):
        seen["allow_refused"] = kwargs["allow_refused"]
        return 0

    monkeypatch.setattr(live_smoke, "run_via_n8n", run_via_n8n)
    monkeypatch.setattr(sys, "argv", ["live_smoke.py", "--via-n8n", URL, "--ids", "1", "--allow-refused"])
    assert live_smoke.main() == 0
    assert seen["allow_refused"] is True
