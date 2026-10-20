"""Run the HQ05 scenario pack against the WS2 orchestrator webhook and check every route.

Needs the project environment (every webhook body is validated against HQ27's final.result schema
with backend.common.contract_v1) and a running n8n with both workflows published:
  - ShopNest · Mock WS1/WS3 Endpoints (HQ05)
  - ShopNest · Ticket Intelligence Orchestrator (WS2 · HQ05/HQ06)

Usage:
    uv run --locked python tests/workflows/run_scenarios.py
    uv run --locked python tests/workflows/run_scenarios.py --url http://localhost:5678/webhook/shopnest/tickets --out tests/workflows/runs/mock-scenarios.json

Every case is sent with "mode": "mock", so no live service or credential is touched.
Exit status is 0 only when all scenarios pass.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from backend.common import contract_v1  # noqa: E402  (needs jsonschema: run inside the project environment)

STAGES =["decision", "agent_summary", "customer_response", "summary_evaluation", "response_evaluation"]


def build_payload(pack: dict, sc: dict) -> dict:
    src = pack["base_ticket"] if sc["input"].get("use_base") else sc["input"]["payload"]
    payload = copy.deepcopy(src)
    if sc["input"].get("use_base"):
        payload["request_id"] = "run-" + sc["id"].lower()
    payload["mode"] = "mock"
    # Every other input key (mock_scenario, mock_base_url_overrides, mock_request_fault) is sent as is,
    # the same way the n8n Scenario Runner builds its inputs.
    for key, value in sc["input"].items():
        if key not in ("use_base", "payload"):
            payload[key] = copy.deepcopy(value)
    return payload


def post(url: str, payload: dict, timeout: float) -> tuple[int, dict, dict]:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), json.loads(err.read() or b"{}")


def check(sc: dict, payload: dict, http: int, headers: dict, r: dict) -> list[str]:
    e = sc["expect"]
    d = r.get("data") or {}
    fails = []
    # The whole body must be HQ27's final.result: closed objects, required fields and every stage artifact.
    try:
        contract_v1.validate("final.result", r)
    except contract_v1.ContractViolation as exc:
        fails.append(f"final.result schema: {exc}")

    def eq(name, got, want):
        if got != want:
            fails.append(f"{name}: expected {want!r}, got {got!r}")

    eq("status", r.get("status"), e["status"])
    eq("http_status", http, e["http_status"])
    eq("route", headers.get("x-shopnest-route") or headers.get("X-ShopNest-Route"), e["route"])
    eq("stage_statuses", d.get("stage_statuses"), e["stage_statuses"])
    eq("mode", d.get("mode"), "mock")
    eq("error_code", (r.get("error") or {}).get("code"), e["error_code"])
    reasons = (r.get("review") or {}).get("reasons") or []
    fails += [f"missing reason {x}" for x in e["reasons_include"] if x not in reasons]
    required = (r.get("review") or {}).get("required")
    if r.get("status") == "completed" and (required or reasons):
        fails.append("completed result must not require review")
    if r.get("status") != "completed" and not (required and reasons):
        fails.append("non-completed result must require review with reasons")
    for k in STAGES:
        st = (d.get("stage_statuses") or {}).get(k)
        if st in ("skipped", "failed", "refused") and d.get(k) is not None:
            fails.append(f"{k} is {st} but carries data")
        if st in ("completed", "needs_review") and not d.get(k):
            fails.append(f"{k} is {st} but data is null")
    want_rid = e.get("request_id", payload.get("request_id"))
    if want_rid:
        eq("request_id", r.get("request_id"), want_rid)
    elif not str(r.get("request_id", "")).startswith("req-"):
        fails.append("generated request_id missing")
    ticket = payload.get("ticket") or payload
    eq("support_ticket_id", r.get("support_ticket_id"), e.get("support_ticket_id", ticket.get("support_ticket_id")))
    for art, judge in (("agent_summary", "summary_evaluation"), ("customer_response", "response_evaluation")):
        if d.get(art) and d.get(judge):
            eq(f"{judge} artifact correlation", d[judge]["artifact_id"], d[art]["artifact_id"])
    return fails


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the HQ05 scenario pack against the orchestrator webhook.")
    parser.add_argument("--url", default="http://localhost:5678/webhook/shopnest/tickets")
    parser.add_argument("--pack", default=str(HERE / "scenarios.json"))
    parser.add_argument("--out", default=None, help="write the full run (inputs, results, verdicts) to this JSON file")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args()

    pack = json.loads(Path(args.pack).read_text(encoding="utf-8"))
    rows = []
    for sc in pack["scenarios"]:
        payload = build_payload(pack, sc)
        started = time.monotonic()
        http, headers, result = post(args.url, payload, args.timeout)
        headers = {k.lower(): v for k, v in headers.items()}
        fails = check(sc, payload, http, headers, result)
        rows.append({
            "scenario": sc["id"],
            "title": sc["title"],
            "pass": not fails,
            "failures": fails,
            "http_status": http,
            "route": headers.get("x-shopnest-route"),
            "seconds": round(time.monotonic() - started, 2),
            "request": payload,
            "result": result,
        })
        print(f"{'PASS' if not fails else 'FAIL'}  {sc['id']}  {http}  {headers.get('x-shopnest-route', '-'):<26} {sc['title']}")
        for f in fails:
            print(f"      - {f}")

    passed = sum(r["pass"] for r in rows)
    print(f"\n{passed}/{len(rows)} scenarios passed ({pack['pack']})")
    if args.out:
        out = {"pack": pack["pack"], "url": args.url, "ran_at": datetime.now(timezone.utc).isoformat(), "passed": passed, "total": len(rows), "scenarios": rows}
        Path(args.out).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
