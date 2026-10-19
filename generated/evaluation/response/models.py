from typing import Dict, List, Any

class ResponseEvaluationContract:
    """
    Enforces contract validation for customer support responses according to 
    the result.v1 and evaluation.v1 schemas for ShopNest Global.
    """
    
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
            raise ValueError("Decision provider configuration metadata is missing")

    @staticmethod
    def validate_generation(generation: Dict[str, Any]) -> None:
        if generation.get("schema_version") != "generation.v1":
            raise ValueError("Invalid generation schema_version")
        if generation.get("kind") != "customer_response":
            raise ValueError("generation kind must be customer_response")
        if "artifact_id" not in generation or not generation.get("text"):
            raise ValueError("artifact_id and text are mandatory response metrics")

    @staticmethod
    def validate_evaluation_scores(scores: Dict[str, Any]) -> None:
        required_dimensions = {"grounding", "empathy", "clarity", "next_step"}
        if not required_dimensions.issubset(scores.keys()):
            missing = required_dimensions - scores.keys()
            raise ValueError(f"Missing score dimensions: {missing}")
        
        for dim in required_dimensions:
            val = scores[dim]
            # Reject booleans explicitly because bool is a subtype of int in Python
            if isinstance(val, bool) or not isinstance(val, int) or not (0 <= val <= 4):
                raise ValueError(f"Dimension '{dim}' score must be an integer between 0 and 4 (booleans are not allowed)")

    @staticmethod
    def compute_verdict(scores: Dict[str, int], critical_flags: List[str]) -> str:
        """
        Deterministic verification threshold gate.
        Pass requires every individual dimension score >= 3 and zero critical flags.
        """
        if critical_flags:
            return "needs_review"
        for dim, score in scores.items():
            if score < 3:
                return "needs_review"
        return "pass"
