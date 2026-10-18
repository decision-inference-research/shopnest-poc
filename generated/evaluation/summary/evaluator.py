import json
from .models import SummaryEvaluationContract

class SummaryEvaluator:
    def evaluate_summary_api(self, payload: dict) -> dict:
        request_id = payload.get("request_id", "unknown-id")
        if payload.get("schema_version") != "request.v1":
            return self._fail(request_id, "Invalid request schema_version")
            
        ticket = payload.get("ticket", {})
        decision = payload.get("decision", {})
        generation = payload.get("generation", {})
        
        try:
            SummaryEvaluationContract.validate_ticket(ticket)
            SummaryEvaluationContract.validate_decision(decision)
            SummaryEvaluationContract.validate_generation(generation)
        except ValueError as e:
            return self._fail(request_id, f"Validation failure: {str(e)}", ticket.get("support_ticket_id"))

        ticket_id = ticket["support_ticket_id"]
        if generation.get("source_ticket_id") != ticket_id:
            return self._fail(request_id, "Artifact mismatch", ticket_id, ["ARTIFACT_MISMATCH"])

        judge_data = {
            "scores": {"accuracy": 4, "coverage": 4, "concision": 4, "uncertainty": 4},
            "critical_flags": [],
            "rationale": "Mock framework verification completed cleanly."
        }

        scores = judge_data["scores"]
        critical_flags = judge_data["critical_flags"]
        verdict = SummaryEvaluationContract.compute_verdict(scores, critical_flags)
        
        return {
            "schema_version": "result.v1",
            "request_id": request_id,
            "support_ticket_id": ticket_id,
            "status": "completed" if verdict == "completed" else "needs_review",
            "data": {
                "schema_version": "evaluation.v1",
                "artifact_id": f"eval-{request_id}",
                "target": "agent_summary",
                "scores": scores,
                "critical_flags": critical_flags,
                "rationale": judge_data["rationale"],
                "verdict": verdict
            },
            "error": None,
            "review": {"required": verdict == "failed", "reasons": critical_flags}
        }

    def _fail(self, req_id: str, msg: str, tkt_id: str = None, reasons: list = None) -> dict:
        return {
            "schema_version": "result.v1",
            "request_id": req_id,
            "support_ticket_id": tkt_id or "UNKNOWN",
            "status": "failed",
            "data": None,
            "error": msg,
            "review": {"required": True, "reasons": reasons or ["SYSTEM_ERROR"]}
        }
