import json
from pathlib import Path
from typing import Dict, List, Any

from jsonschema import Draft202012Validator, ValidationError


_BUNDLE_SCHEMA = json.loads(Path(__file__).with_name("contracts").joinpath("bundle.schema.json").read_text())
_POLICY = json.loads(Path(__file__).with_name("contracts").joinpath("policy.json").read_text())
OPERATION_DEADLINE_SECONDS = _POLICY["operation_deadline_seconds"]
MAX_REQUEST_BYTES = _POLICY["max_request_bytes"]
OVERSIZED_BODY_HTTP_STATUS = _POLICY["oversized_body_http_status"]
_REQUEST_VALIDATOR = Draft202012Validator({**_BUNDLE_SCHEMA, "$ref": "#/$defs/response-evaluation.request"})
_RESULT_VALIDATOR = Draft202012Validator({**_BUNDLE_SCHEMA, "$ref": "#/$defs/response-evaluation.result"})
HTTP_ERROR_STATUSES = _POLICY["http_errors"]


class ResponseEvaluationContract:
    """
    Enforces canonical v1 request, evaluation, and result contracts.
    """

    @staticmethod
    def validate_request(payload: Dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            raise ValueError("Request must be an object")
        for field in ("ticket", "decision", "artifact"):
            if field in payload and not isinstance(payload[field], dict):
                raise ValueError(f"{field} must be an object")
        try:
            _REQUEST_VALIDATOR.validate(payload)
        except ValidationError as exc:
            raise ValueError("Request does not conform to response-evaluation.request v1") from exc

    @staticmethod
    def validate_result(result: Dict[str, Any]) -> None:
        try:
            _RESULT_VALIDATOR.validate(result)
        except ValidationError as exc:
            raise ValueError("Result does not conform to response-evaluation.result v1") from exc
    @staticmethod
    def validate_ticket(ticket: Dict[str, Any]) -> None:
        if not isinstance(ticket, dict):
            raise ValueError("ticket must be an object")
        if ticket.get("schema_version") != "ticket.v1":
            raise ValueError("Invalid ticket schema_version")
        if not ticket.get("support_ticket_id") or not isinstance(ticket["support_ticket_id"], str):
            raise ValueError("support_ticket_id must be a nonblank string")
        if not ticket.get("support_ticket_desc") or not isinstance(ticket["support_ticket_desc"], str):
            raise ValueError("support_ticket_desc must be a nonblank string")

    @staticmethod
    def validate_decision(decision: Dict[str, Any]) -> None:
        if not isinstance(decision, dict):
            raise ValueError("decision must be an object")
        if decision.get("schema_version") != "decision.v1":
            raise ValueError("Invalid decision schema_version")
        if not isinstance(decision.get("provider"), dict) or "id" not in decision["provider"]:
            raise ValueError("Decision provider configuration metadata is missing")

    @staticmethod
    def validate_artifact(artifact: Dict[str, Any]) -> None:
        if not isinstance(artifact, dict):
            raise ValueError("artifact must be an object")
        if artifact.get("schema_version") != "generation.v1":
            raise ValueError("Invalid artifact schema_version")
        if artifact.get("kind") != "customer_response":
            raise ValueError("artifact kind must be customer_response")
        if not isinstance(artifact.get("artifact_id"), str) or not artifact["artifact_id"].strip():
            raise ValueError("artifact_id must be a nonblank string")
        if not isinstance(artifact.get("text"), str) or not artifact["text"].strip():
            raise ValueError("artifact text must be a nonblank string")

    @staticmethod
    def validate_evaluation_scores(scores: Dict[str, Any]) -> None:
        required_dimensions = {"grounding", "empathy", "clarity", "next_step"}
        if set(scores) != required_dimensions:
            raise ValueError("Scores must contain exactly the required dimensions")

        for dim in required_dimensions:
            val = scores[dim]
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
        for score in scores.values():
            if score < 3:
                return "needs_review"
        return "pass"
