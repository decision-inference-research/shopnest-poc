"""Re-apply the current deterministic guards to saved live-smoke evidence. No API calls.

Useful after changing a guard: shows which tickets' review reasons would change
without paying for (or waiting on) a new live run.

Usage (from the project root, venv active):
    python scripts/regrade_evidence.py evidence/smoke-20261016-230516.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.common.contracts import Decision, GenerationRequest, Ticket  # noqa: E402
from backend.generation.base import GenerationSettings  # noqa: E402
from backend.response.service import ResponseService  # noqa: E402
from backend.summary.service import SummaryService  # noqa: E402

UNUSED = GenerationSettings(temperature=0.0, max_tokens=1)  # checks() never calls the model


def main(path: str) -> int:
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    services = {"summary": SummaryService(None, UNUSED), "response": ResponseService(None, UNUSED)}
    changed = 0
    for row in rows:
        tid = row["ticket_id"]
        ticket = Ticket(schema_version="ticket.v1", support_ticket_id=tid, support_ticket_desc=row["ticket"])
        d = row["decision"]
        decision = Decision.model_validate(d["data"]) if d.get("data") and d["status"] in ("completed", "needs_review") else None
        req = GenerationRequest(schema_version="request.v1", request_id=f"regrade-{tid}", ticket=ticket, decision=decision)
        for kind, svc in services.items():
            saved = row.get(kind)
            if not saved or not saved.get("data"):
                continue
            old = saved["review"]["reasons"]
            new = svc.checks(req, saved["data"]["text"], saved["data"]["unknowns"])
            if old != new:
                changed += 1
                added = [r for r in new if r not in old]
                removed = [r for r in old if r not in new]
                print(f"#{tid} {kind}: +{added} -{removed}")
    print(f"\n{changed} result(s) changed out of {len(rows) * 2}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "evidence/smoke-20261016-230516.json"))
