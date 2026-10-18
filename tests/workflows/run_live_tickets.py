"""Send course dataset tickets to the WS2 orchestrator in LIVE mode and record the results.

This SPENDS API credits: every ticket makes one Jev call and two gpt-4o-mini calls
through the WS1 backend (about $0.001 per ticket). Standard library only.

Needs: n8n with the orchestrator and mock endpoints published, and the WS1 backend
running with TYPESAFE_API_KEY / OPENAI_API_KEY in .env.

Usage:
    python3 tests/workflows/run_live_tickets.py --ids 1 3 4 10 11 18 21 22 23 24 --out tests/workflows/runs/hq06-live-phase3.json
    python3 tests/workflows/run_live_tickets.py --all --out tests/workflows/runs/hq06-live-all30.json
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "fixtures" / "tickets" / "support_ticket_data.csv"


def post(url: str, payload: dict, timeout: float) -> tuple[int, dict, dict]:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, json.loads(err.read() or b"{}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Send dataset tickets to the orchestrator in live mode.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ids", nargs="+", help="support_ticket_id values from the dataset")
    group.add_argument("--all", action="store_true", help="all tickets in the dataset")
    parser.add_argument("--url", default="http://localhost:5678/webhook/shopnest/tickets")
    parser.add_argument("--prefix", default="live", help="request_id prefix")
    parser.add_argument("--out", default=None)
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args()

    rows = {r["support_ticket_id"]: r["support_ticket_desc"] for r in csv.DictReader(DATASET.open(encoding="utf-8-sig"))}
    ids = list(rows) if args.all else args.ids
    missing = [i for i in ids if i not in rows]
    if missing:
        print(f"unknown ticket ids: {missing}", file=sys.stderr)
        return 2

    runs = []
    for tid in ids:
        payload = {"support_ticket_id": tid, "support_ticket_desc": rows[tid], "request_id": f"{args.prefix}-{tid}", "mode": "live"}
        started = time.monotonic()
        http, headers, result = post(args.url, payload, args.timeout)
        data = result.get("data") or {}
        decision = data.get("decision") or {}
        runs.append({
            "support_ticket_id": tid,
            "http_status": http,
            "route": headers.get("x-shopnest-route"),
            "mode": headers.get("x-shopnest-mode"),
            "seconds": round(time.monotonic() - started, 1),
            "request": payload,
            "result": result,
        })
        labels = "/".join(str(decision.get(k)) for k in ("issue_type", "customer_intent", "next_action")) if decision else "-"
        print(f"#{tid:<3} {http}  {headers.get('x-shopnest-route', '-'):<26} {result.get('status', '-'):<13} {labels}")
        for reason in (result.get("review") or {}).get("reasons", []):
            if "served_by_mock_in_live_mode" not in reason:
                print(f"       - {reason}")

    if args.out:
        out = {
            "note": "Live runs through the WS2 orchestrator: real Jev and gpt-4o-mini via the WS1 backend; judges still served by the mock pack (HQ07/HQ08 not built).",
            "url": args.url,
            "ran_at": datetime.now(timezone.utc).isoformat(),
            "runs": runs,
        }
        Path(args.out).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {args.out}")
    failed = [r["support_ticket_id"] for r in runs if (r["result"] or {}).get("status") == "failed"]
    print(f"{len(runs)} tickets, {len(failed)} failed{': ' + ', '.join(failed) if failed else ''}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
