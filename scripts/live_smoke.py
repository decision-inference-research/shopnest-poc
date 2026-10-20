"""Bounded, opt-in live smoke test for WS1 (HQ02/HQ03/HQ04).

Runs real tickets through the Jev decision provider using the key in .env, and
writes sanitized evidence for human review. No API keys are written. Summary and
response generation are added by HQ03 and HQ04.

Usage (from the project root, venv active):
    python scripts/live_smoke.py --decisions-only              # default dev set: 1 3 18 21 23
    python scripts/live_smoke.py --decisions-only --ids 4 11   # pick tickets
    python scripts/live_smoke.py --decisions-only --all        # all 30
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.common.contracts import OperationRequest, Ticket  # noqa: E402
from backend.config import services_from_env  # noqa: E402

DEFAULT_IDS = ["1", "3", "18", "21", "23"]
CSV_PATH = ROOT / "fixtures" / "tickets" / "support_ticket_data.csv"


def load_tickets() -> dict[str, str]:
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:  # dataset has a BOM
        return {row["support_ticket_id"].strip(): row["support_ticket_desc"] for row in csv.DictReader(f)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--decisions-only", action="store_true", help="the only mode at this layer (HQ02)")
    args = ap.parse_args()

    tickets = load_tickets()
    ids = list(tickets) if args.all else (args.ids or DEFAULT_IDS)
    services = services_from_env()
    run_id = datetime.now().strftime("smoke-%Y%m%d-%H%M%S")
    rows = []

    for tid in ids:
        if tid not in tickets:
            print(f"skip unknown ticket id {tid}")
            continue
        ticket = Ticket(schema_version="ticket.v1", support_ticket_id=tid, support_ticket_desc=tickets[tid])
        req = OperationRequest(schema_version="request.v1", request_id=f"{run_id}-{tid}", ticket=ticket)
        d = services.decisions.decide(req)
        row = {"ticket_id": tid, "ticket": tickets[tid], "decision": d.model_dump(mode="json")}
        rows.append(row)
        print(f"#{tid}: decision={d.status}")

    out_dir = ROOT / "evidence"
    out_dir.mkdir(exist_ok=True)
    (out_dir / f"{run_id}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    (out_dir / f"{run_id}.md").write_text(render_md(run_id, rows), encoding="utf-8")
    print(f"\nEvidence written to evidence/{run_id}.md and .json")
    print("Fill in the 'Human check' lines in the .md before attaching it to a PR.")
    return 0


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
        out += ["", "Human check: [ ] accurate  [ ] nothing invented  [ ] concise/empathetic  Notes: ", "", "---", ""]
    return "\n".join(out)


if __name__ == "__main__":
    raise SystemExit(main())
