from typing import Dict, List, Any

class SummaryEvaluationContract:
    @staticmethod
    def validate_ticket(ticket: Dict[str, Any]) -> None:
        if ticket.get("schema_version") != "ticket.v1":
            raise ValueError("Invalid ticket schema_version")
        if not ticket.get("support_ticket_id") or not isinstance(ticket["support_ticket_id"], str):
            raise ValueError("support_ticket_id must be a nonblank string")
        if not ticket.get("support_ticket_desc") or not isinstance(ticket["support_ticket_desc"], str):
            raise ValueError("support_ticket_desc must be a nonblank string")

    @staticmethod
    def validate_decision(decision: Dict[str, Any]) -> None:
        if decision.get("schema_version") != "decision.v1":
            raise ValueError("Invalid decision schema_version")
        if "provider" not in decision or "id" not in decision["provider"]:
            raise ValueError("Decision provider id is required")

    @staticmethod
    def validate_artifact(artifact: Dict[str, Any]) -> None:
        if artifact.get("schema_version") != "generation.v1":
            raise ValueError("Invalid artifact schema_version")
        if artifact.get("kind") != "agent_summary":
            raise ValueError("artifact kind must be agent_summary")
        if not isinstance(artifact.get("artifact_id"), str) or not artifact["artifact_id"].strip():
            raise ValueError("artifact_id must be a nonblank string")
        if not isinstance(artifact.get("text"), str) or not artifact["text"].strip():
            raise ValueError("artifact text must be a nonblank string")

    @staticmethod
    def validate_evaluation_scores(scores: Dict[str, Any]) -> None:
        required_dimensions = {"accuracy", "coverage", "concision", "uncertainty"}
        if set(scores) != required_dimensions:
            raise ValueError("Scores must contain exactly the required dimensions")
        for dim in required_dimensions:
            val = scores[dim]
            if isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 4):
                raise ValueError(f"Dimension '{dim}' score must be an integer between 0 and 4")

    @staticmethod
    def compute_verdict(scores: Dict[str, int], critical_flags: List[str]) -> str:
        """
        HQ07 contract verdict values are limited to:
        - "pass": no blockers and all dimensions >= 3
        - "needs_review": any critical flag or any dimension < 3
        The outer result status is handled separately in the evaluator.
        """
        if critical_flags:
            return "needs_review"
        for dim, score in scores.items():
            if score < 3:
                return "needs_review"
        return "pass"
