"""Bounded, opt-in live smoke test for WS1 (HQ02/HQ03/HQ04) and the WS2 n8n workflow (HQ32).

Runs real tickets through decision -> summary -> response using the keys in
.env, and writes sanitized evidence for human review. No API keys are written.
With --via-n8n the same tickets go through the n8n orchestrator in live mode
instead; n8n calls the WS1 host (uvicorn backend.app:app), which spends the credits. They go to
the live webhook (/webhook/shopnest/tickets-live) with SHOPNEST_N8N_LIVE_KEY from .env in the
X-ShopNest-Live-Key header; n8n refuses live runs without it.

Usage (from the project root, venv active):
    python scripts/live_smoke.py                 # default dev set: 1 3 18 21 23
    python scripts/live_smoke.py --ids 4 11 22   # pick tickets
    python scripts/live_smoke.py --all           # all 30 (costs more)
    python scripts/live_smoke.py --decisions-only   # Jev only, no OpenAI key needed
    python scripts/live_smoke.py --allow-refused    # do not fail the run on refused results
    python scripts/live_smoke.py --via-n8n --ids 1 3   # through n8n (WS1 host must be running)

Every live result is checked with HQ27's validate_result.
Exit code: 0 when every result ran and conforms; 1 if --ids is given with no IDs, or any requested ID is unknown (checked before
any provider is built, so no API call is made), no ticket was exercised, or any result is failed, refused
(unless --allow-refused) or breaks the HQ27 contract. Evidence is written whenever tickets ran.
"""

from __future__ import annotations

import argparse
import csv
import http.client
import ipaddress
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.common.contracts import GenerationRequest, OperationRequest, Ticket  # noqa: E402
from backend.common import contract_v1  # noqa: E402

DEFAULT_IDS = ["1", "3", "18", "21", "23"]
CSV_PATH = ROOT / "fixtures" / "tickets" / "support_ticket_data.csv"
N8N_URL = "http://localhost:5678/webhook/shopnest/tickets-live"
# n8n checks this header against its "ShopNest live intake key" credential before the workflow runs.
LIVE_KEY_HEADER = "X-ShopNest-Live-Key"
LIVE_KEY_ENV = "SHOPNEST_N8N_LIVE_KEY"
WS1_STAGES = {"decision": "provider", "agent_summary": "generator", "customer_response": "generator"}
HTTP_FOR_STATUS = {"completed": 200, "needs_review": 200, "refused": 422}


def load_tickets() -> dict[str, str]:
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:  # dataset has a BOM
        return {row["support_ticket_id"].strip(): row["support_ticket_desc"] for row in csv.DictReader(f)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--decisions-only", action="store_true")
    ap.add_argument("--allow-refused", action="store_true", help="refused results do not fail the run")
    ap.add_argument("--via-n8n", nargs="?", const=N8N_URL, default=None, metavar="URL",
                    help=f"send the tickets through the WS2 n8n orchestrator in live mode (default {N8N_URL})")
    ap.add_argument("--out", default=None, help="with --via-n8n: write the run log here instead of evidence/")
    ap.add_argument("--timeout", type=float, default=180.0, help="with --via-n8n: seconds to wait for each ticket")
    args = ap.parse_args()

    tickets = load_tickets()
    # The default set applies only when --ids is absent; a bare --ids is an empty selection, not "use the defaults".
    ids = list(tickets) if args.all else (DEFAULT_IDS if args.ids is None else args.ids)
    if not ids:
        print("NOT OK: no ticket ids given")
        return 1
    # Reject unknown IDs before any provider is built, so no API call is made.
    unknown = unknown_ids(ids, tickets)
    if args.via_n8n:
        live_key = n8n_live_key()
        if not live_key:
            print(f"NOT OK: set {LIVE_KEY_ENV} in .env to the n8n live intake key; nothing sent")
            return 1
        return run_via_n8n(
            args.via_n8n, ids, tickets, args.out, args.timeout,
            live_key=live_key, allow_refused=args.allow_refused,
        )
    if unknown or not ids:
        code, bad = exit_code([], allow_refused=args.allow_refused, unknown=unknown)
        for item in bad:
            print(f"NOT OK: {item}")
        return code
    from backend.config import services_from_env  # lazy: importing this script loads no .env or provider client

    services = services_from_env()
    run_id = datetime.now().strftime("smoke-%Y%m%d-%H%M%S")
    rows = []

    for tid in ids:
        ticket = Ticket(schema_version="ticket.v1", support_ticket_id=tid, support_ticket_desc=tickets[tid])
        req = OperationRequest(schema_version="request.v1", request_id=f"{run_id}-{tid}", ticket=ticket)
        d = services.decisions.decide(req)
        row = {"ticket_id": tid, "ticket": tickets[tid], "decision": d.model_dump(mode="json")}
        row["contract"] = conformance("decisions", req, d)
        # HQ27: generation requests require a usable decision; without one the generation step is skipped.
        if not args.decisions_only and d.data is not None:
            g = GenerationRequest(schema_version="request.v1", request_id=req.request_id, ticket=ticket, decision=d.data)
            s, r = services.summaries.generate(g), services.responses.generate(g)
            row["summary"], row["response"] = s.model_dump(mode="json"), r.model_dump(mode="json")
            row["contract"] += conformance("summaries", g, s) + conformance("customer-responses", g, r)
        rows.append(row)
        print(f"#{tid}: decision={d.status}" + (f" summary={row['summary']['status']} response={row['response']['status']}" if "summary" in row else ""))

    out_dir = ROOT / "evidence"
    out_dir.mkdir(exist_ok=True)
    (out_dir / f"{run_id}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (out_dir / f"{run_id}.md").write_text(render_md(run_id, rows), encoding="utf-8")
    print(f"\nEvidence written to evidence/{run_id}.md and .json")
    print("Fill in the 'Human check' lines in the .md before attaching it to a PR.")
    code, bad = exit_code(rows, allow_refused=args.allow_refused)
    for item in bad:
        print(f"NOT OK: {item}")
    return code


def conformance(operation: str, request, result) -> list[str]:
    """HQ27 validate_result on a live result; returns the violation (if any) as a short line."""
    try:
        contract_v1.validate_result(operation, request.model_dump(mode="json"), result.model_dump(mode="json"))
        return []
    except contract_v1.ContractViolation as exc:
        return [f"{operation}: {exc}"]


def unknown_ids(ids: list[str], tickets: dict[str, str]) -> list[str]:
    """Requested ticket IDs that are not in the dataset (PR #4 round 4: never skipped silently)."""
    return [tid for tid in ids if tid not in tickets]


def exit_code(rows: list[dict], *, allow_refused: bool = False, unknown: list[str] = ()) -> tuple[int, list[str]]:
    """1 if any requested ID is unknown, no ticket was exercised, or any result failed (or was refused,
    unless allowed) or broke the HQ27 contract."""
    bad_status = {"failed"} if allow_refused else {"failed", "refused"}
    bad = [f"unknown ticket id {tid} (not in the dataset)" for tid in unknown]
    if not rows:
        bad.append("no ticket was exercised")
    for r in rows:
        bad += [f"ticket {r['ticket_id']} contract violation ({v})" for v in r.get("contract", [])]
        for kind in ("decision", "summary", "response"):
            res = r.get(kind)
            if res and res.get("status") in bad_status:
                code = (res.get("error") or {}).get("code", "-")
                bad.append(f"ticket {r['ticket_id']} {kind} {res['status']} ({code})")
    return (1 if bad else 0), bad


def _data(result: dict, key: str, default="-"):
    return (result.get("data") or {}).get(key, default) if result else default


def render_md(run_id: str, rows: list[dict]) -> str:
    out = [f"# WS1 live smoke {run_id}", "", "Keys are never written to this file. Fill in each Human check line.", ""]
    for r in rows:
        d = r["decision"]
        out += [f"## Ticket {r['ticket_id']}", "", f"> {r['ticket']}", ""]
        out += [
            f"**Decision** ({d['status']}, provider {(_data(d, 'provider') or {}).get('version', '-') if d.get('data') else '-'}): "
            f"issue_type={_data(d, 'issue_type')}, intent={_data(d, 'customer_intent')}, next_action={_data(d, 'next_action')}, "
            f"needs_clarification={_data(d, 'needs_clarification')}, missing={_data(d, 'missing_information')}",
            f"uncertainty: {_data(d, 'uncertainty_reasons')}  review: {d['review']['reasons']}",
            f"error: {d['error']}" if d.get("error") else "",
        ]
        for key in ("summary", "response"):
            if key in r:
                res = r[key]
                out += [
                    "",
                    f"**{key.title()}** ({res['status']}, review {res['review']['reasons']}):",
                    "",
                    f"> {_data(res, 'text')}",
                    f"unknowns: {_data(res, 'unknowns')}",
                    f"error: {res['error']}" if res.get("error") else "",
                ]
        out += ["", f"Contract (HQ27 validate_result): {'ok' if not r.get('contract') else '; '.join(r['contract'])}"]
        out += ["", "Human check: [ ] accurate  [ ] nothing invented  [ ] concise/empathetic  Notes: ", "", "---", ""]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# --via-n8n: the same tickets through the WS2 n8n orchestrator (HQ32)
# ---------------------------------------------------------------------------


def n8n_live_key() -> str | None:
    """The live intake key from the environment or .env (never printed or logged)."""
    from dotenv import load_dotenv  # lazy, like services_from_env: importing this script loads no .env

    load_dotenv(ROOT / ".env")
    return os.environ.get(LIVE_KEY_ENV, "").strip() or None


def _validate_n8n_url(url: str) -> None:
    try:
        parsed = urllib.parse.urlsplit(url)
        host = parsed.hostname
    except ValueError:
        host = None
        parsed = None
    if not parsed or parsed.scheme not in ("http", "https") or not host:
        raise ValueError("n8n URL must be an absolute HTTP or HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("n8n URL must not contain credentials")
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host.lower() == "localhost"
    if parsed.scheme != "https" and not loopback:
        raise ValueError("HTTPS is required for non-loopback n8n URLs")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_request(req, timeout):
    return urllib.request.build_opener(_NoRedirectHandler()).open(req, timeout=timeout)


def _post_json(url: str, payload: dict, timeout: float, live_key: str | None = None) -> tuple[int, dict[str, str], bytes]:
    _validate_n8n_url(url)
    headers = {"Content-Type": "application/json"}
    if live_key:
        headers[LIVE_KEY_HEADER] = live_key
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with _open_request(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as err:  # n8n answers 4xx/5xx for rejected, refused or failed runs
        return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read()


def check_live_result(
    payload: dict, status_code: int, headers: dict[str, str], result, *, allow_refused: bool = False,
) -> list[str]:
    """Why this n8n reply does not prove a live run of the ticket that was sent (empty when it does)."""
    if not isinstance(result, dict):
        return [f"HTTP {status_code}: body is not a JSON object"]
    try:
        contract_v1.validate("final.result", result)
    except contract_v1.ContractViolation as exc:
        return [f"final.result contract violation ({exc})"]
    problems = []
    tid = payload["support_ticket_id"]
    data = _obj(result.get("data"))
    status = result.get("status")
    if status == "failed":
        problems.append(f"status failed ({_obj(result.get('error')).get('code')})")
    elif status == "refused" and not allow_refused:
        problems.append(f"status refused ({_obj(result.get('error')).get('code')})")
    elif status not in HTTP_FOR_STATUS:
        problems.append(f"unknown status {status!r}")
    elif status_code != HTTP_FOR_STATUS[status]:
        problems.append(f"HTTP {status_code} for status {status}")
    if result.get("request_id") != payload["request_id"]:
        problems.append(f"request_id {result.get('request_id')!r} != sent {payload['request_id']!r}")
    if result.get("support_ticket_id") != tid:
        problems.append(f"support_ticket_id {result.get('support_ticket_id')!r} != sent {tid!r}")
    if data.get("mode") != "live":
        problems.append(f"mode {data.get('mode')!r}, not 'live'")
    if headers.get("x-shopnest-mode", "live") != "live":
        problems.append(f"X-ShopNest-Mode {headers['x-shopnest-mode']!r}, not 'live'")
    reasons = _obj(result.get("review")).get("reasons") or []
    stage_statuses = _obj(data.get("stage_statuses"))
    for stage, key in WS1_STAGES.items():
        out = data.get(stage)
        who_id = _obj(_obj(out).get(key)).get("id")
        # A completed or needs_review run is only live proof when every WS1 stage produced output;
        # failed and refused replies are judged by their status rules above.
        if status in ("completed", "needs_review"):
            if not isinstance(out, dict):
                state = stage_statuses.get(stage)
                problems.append(f"{stage} is missing" + (f" (stage {state})" if state else ""))
            elif not (isinstance(who_id, str) and who_id.strip()):
                problems.append(f"{stage} has no {key} id")
        if who_id == "mock" or f"{stage}:served_by_mock_in_live_mode" in reasons:
            problems.append(f"{stage} was served by the mock")
    for art, judge in (("agent_summary", "summary_evaluation"), ("customer_response", "response_evaluation")):
        a, j = _obj(data.get(art)), _obj(data.get(judge))
        if a and a.get("source_ticket_id") != tid:
            problems.append(f"{art} source_ticket_id {a.get('source_ticket_id')!r} != sent {tid!r}")
        if a and j and j.get("artifact_id") != a.get("artifact_id"):
            problems.append(f"{judge} graded {j.get('artifact_id')!r}, not {a.get('artifact_id')!r}")
    return problems


def _obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def run_via_n8n(url: str, ids: list[str], tickets: dict[str, str], out: str | None, timeout: float,
                live_key: str | None = None, *, allow_refused: bool = False) -> int:
    """Send each ticket with "mode": "live" and the live intake key, check the reply, and always write the run log.

    A ticket fails when its id is not in the dataset, the transport fails (refused, timeout,
    reset), the reply is not JSON, the run failed, or the reply does not prove a live run with
    the sent request and ticket IDs. The run also fails when no ticket was sent at all.
    """
    run_id = datetime.now().strftime("n8n-smoke-%Y%m%d-%H%M%S")
    runs = []
    for tid in ids:
        if tid not in tickets:
            problem = f"unknown ticket id {tid!r}: not in {CSV_PATH.name}, nothing sent"
            runs.append({"support_ticket_id": tid, "http_status": None, "route": None, "mode": None, "seconds": 0.0,
                         "request": None, "result": None, "transport_error": None, "problems": [problem]})
            print(f"#{tid:<3} ---\n       ! {problem}")
            continue
        payload = {"support_ticket_id": tid, "support_ticket_desc": tickets[tid], "request_id": f"{run_id}-{tid}", "mode": "live"}
        started = time.monotonic()
        code, headers, result, transport_error = None, {}, None, None
        try:
            code, headers, raw = _post_json(url, payload, timeout, live_key)
            try:
                result = json.loads(raw or b"null")
            except ValueError:
                result = None
            problems = check_live_result(payload, code, headers, result, allow_refused=allow_refused)
        except (OSError, http.client.HTTPException) as err:  # URLError, refused, timeout, reset, bad status line
            transport_error = f"{type(err).__name__}: {getattr(err, 'reason', None) or err}"
            problems = [f"no reply: {transport_error}"]
        except ValueError as err:
            transport_error = str(err)
            problems = [f"request rejected: {transport_error}"]
        runs.append({
            "support_ticket_id": tid,
            "http_status": code,
            "route": headers.get("x-shopnest-route"),
            "mode": headers.get("x-shopnest-mode"),
            "seconds": round(time.monotonic() - started, 1),
            "request": payload,
            "result": result,
            "transport_error": transport_error,
            "problems": problems,
        })
        res = _obj(result)
        decision = _obj(_obj(res.get("data")).get("decision"))
        labels = "/".join(str(decision.get(k)) for k in ("issue_type", "customer_intent", "next_action")) if decision else "-"
        print(f"#{tid:<3} {code or '---'}  {headers.get('x-shopnest-route', '-'):<26} {str(res.get('status', '-')):<13} {labels}")
        for reason in _obj(res.get("review")).get("reasons") or []:
            if "served_by_mock_in_live_mode" not in reason:
                print(f"       - {reason}")
        for problem in problems:
            print(f"       ! {problem}")

    bad = [r["support_ticket_id"] for r in runs if r["problems"]]
    sent = sum(1 for r in runs if r["request"] is not None)
    log = {
        "note": "Live runs through the WS2 n8n orchestrator: WS1 stages call the real providers through the WS1 host; "
                "a stage still served by the mock is flagged <stage>:served_by_mock_in_live_mode.",
        "url": url,
        "run_id": run_id,
        "ran_at": datetime.now(timezone.utc).isoformat(),
        "tickets": len(runs),
        "sent": sent,
        "failed": bad,
        "runs": runs,
    }
    path = Path(out) if out else ROOT / "evidence" / f"{run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log, indent=2) + "\n", encoding="utf-8")
    print(f"\nRun log written to {path}")
    print(f"{len(runs)} tickets, {sent} sent, {len(bad)} failed{': ' + ', '.join(bad) if bad else ''}")
    if not sent:
        print("No ticket was sent, so nothing was proven live.")
    return 1 if bad or not sent else 0


if __name__ == "__main__":
    raise SystemExit(main())
