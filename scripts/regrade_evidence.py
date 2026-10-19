"""Re-apply the current deterministic guards to saved live-smoke evidence. No API calls.

Useful after changing a guard: shows which tickets' review reasons would change
without paying for (or waiting on) a new live run.

Evidence saved before the HQ27 contract (Oct 16 runs) carries the provisional WS1
labels. A mapping shim converts those decisions to canonical form, using the
agreed criteria, and turns the old routing labels (escalate_to_specialist,
out_of_scope / redirect_out_of_scope) into the fixed uncertainty reasons, so the
guards see the same signals as before. Canonical evidence is read as is.

Two kinds of change are reported separately:
- guard changes: what the deterministic guards say about the saved text now;
- propagation: `decision_requires_review` added because the decision itself needs
  review (HQ27). That is a contract rule, not a guard verdict on the text.

Usage (from the project root):
    uv run --locked python scripts/regrade_evidence.py evidence/smoke-20261016-230516.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.common.contracts import ISSUE_TYPES, Decision, GenerationRequest, Ticket  # noqa: E402
from backend.common.grounding import ESCALATION_REASON, OUT_OF_SCOPE_REASON  # noqa: E402
from backend.generation.base import GenerationService, GenerationSettings  # noqa: E402
from backend.response.service import ResponseService  # noqa: E402
from backend.summary.service import SummaryService  # noqa: E402

UNUSED = GenerationSettings(temperature=0.0, max_tokens=1)  # checks() never calls the model

# Provisional WS1 labels (before HQ27) -> canonical labels, per the agreed criteria.
OLD_ISSUE = {
    "delivery_delay": "delivery_issue", "not_received_marked_delivered": "delivery_issue", "wrong_item": "delivery_issue",
    "damaged_or_defective": "damaged_item", "missing_part": "damaged_item",
    "payment_failure": "billing_issue", "duplicate_charge": "billing_issue", "pricing_discrepancy": "billing_issue",
    "refund_status": "billing_issue", "return_or_exchange": "return_request",
    "order_change": "other", "general_inquiry": "other", "out_of_scope": "other", "unclear": "unknown",
}
OLD_INTENT = {
    "refund": "refund_request", "charge_reversal": "refund_request", "replacement": "replacement_request",
    "delivery_or_status_update": "status_update", "unclear": "unknown",
    "refund_or_replacement": "other", "cancel_order": "other", "payment_resolution": "other",
    "policy_information": "other", "order_update": "other", "escalation": "other",
}
OLD_ACTION = {
    "provide_status_update": "check_order_status", "investigate_shipment": "check_order_status",
    "review_refund_eligibility": "review_refund_request", "request_clarification": "request_clarification",
    "initiate_return_or_replacement": "route_to_agent", "investigate_payment": "route_to_agent",
    "answer_policy_question": "route_to_agent", "update_order_details": "route_to_agent",
    "escalate_to_specialist": "route_to_agent", "redirect_out_of_scope": "route_to_agent",
}


def canonical_decision(data: dict) -> Decision:
    """Read a saved decision.v1; convert provisional labels with the shim when needed."""
    if data["issue_type"] in ISSUE_TYPES:
        return Decision.model_validate(data)
    old_issue, old_action = data["issue_type"], data["next_action"]
    action = OLD_ACTION[old_action]
    if old_issue == "duplicate_charge" and action == "route_to_agent":
        action = "review_refund_request"  # criteria: duplicate charges are refund/reversal reviews
    reasons = list(data["uncertainty_reasons"])
    if old_action == "escalate_to_specialist":
        reasons.append(ESCALATION_REASON)
    if old_issue == "out_of_scope" or old_action == "redirect_out_of_scope":
        reasons.append(OUT_OF_SCOPE_REASON)
    return Decision.model_validate({
        **data,
        "issue_type": OLD_ISSUE[old_issue],
        "customer_intent": OLD_INTENT[data["customer_intent"]],
        "next_action": action,
        "uncertainty_reasons": list(dict.fromkeys(reasons)),
    })


def main(path: str) -> int:
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    services = {"summary": SummaryService(None, UNUSED), "response": ResponseService(None, UNUSED)}
    changed = propagated = total = 0
    for row in rows:
        tid = row["ticket_id"]
        d = row["decision"]
        if not d.get("data"):
            continue  # HQ27: no usable decision, no generation request
        ticket = Ticket(schema_version="ticket.v1", support_ticket_id=tid, support_ticket_desc=row["ticket"])
        req = GenerationRequest(schema_version="request.v1", request_id=f"regrade-{tid}", ticket=ticket, decision=canonical_decision(d["data"]))
        for kind, svc in services.items():
            saved = row.get(kind)
            if not saved or not saved.get("data"):
                continue
            total += 1
            old = saved["review"]["reasons"]
            new = svc.checks(req, saved["data"]["text"], saved["data"]["unknowns"])
            if GenerationService.decision_review(req) and "decision_requires_review" not in old:
                propagated += 1
            old_guards = [r for r in old if r != "decision_requires_review"]
            if old_guards != new:
                changed += 1
                print(f"#{tid} {kind}: +{[r for r in new if r not in old_guards]} -{[r for r in old_guards if r not in new]}")
    print(f"\n{changed} guard result(s) changed out of {total}")
    print(f"{propagated} result(s) would also carry decision_requires_review (HQ27 propagation)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "evidence/smoke-20261016-230516.json"))
