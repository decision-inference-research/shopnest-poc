"""HQ01 canonical boundary checks. JSON Schemas are the structural authority.

Cross-document identity and aggregation rules cannot be expressed by portable
JSON Schema; keep those checks here and use them for producers AND consumers.
No remote schema retrieval, coercion, provider calls, or label translation.
"""
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "contracts/v1"
FIXTURES = ROOT / "fixtures/contracts/v1"
OPERATIONS = json.loads((SCHEMAS / "operations.json").read_text(encoding="utf-8"))
POLICY = json.loads((SCHEMAS / "policy.json").read_text(encoding="utf-8"))
STAGES = ("decision", "agent_summary", "customer_response", "summary_evaluation", "response_evaluation")
STAGE_OPERATIONS = dict(zip(STAGES, (
    "decisions", "summaries", "customer-responses", "summary-evaluation", "response-evaluation",
)))
HTTP_ERRORS = POLICY["http_errors"]


class ContractViolation(ValueError):
    """Safe public description only; never embed untrusted values or stack traces."""


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def validator(name):
    registry = Registry()
    for path in SCHEMAS.glob("*.schema.json"):
        schema = load_json(path)
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    return Draft202012Validator(load_json(SCHEMAS / f"{name}.schema.json"), registry=registry)


def require(condition, message):
    if not condition:
        raise ContractViolation(message)


def require_json_value(payload):
    """Accept finite JSON values that can actually cross the UTF-8 boundary."""
    try:
        json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, OverflowError, RecursionError, UnicodeError):
        raise ContractViolation("Value cannot be represented as finite UTF-8 JSON.") from None
    # The encoder accepts tuples and numeric keys by coercing them. The shared
    # boundary must reject those Python-only values rather than changing them.
    pending = [payload]
    while pending:
        value = pending.pop()
        if type(value) is dict:
            require(all(type(key) is str for key in value), "JSON object keys must be strings.")
            pending.extend(value.values())
        elif type(value) is list:
            pending.extend(value)
        else:
            require(type(value) in (str, int, float, bool, type(None)), "Value must use JSON types.")


def validate(name, payload):
    require_json_value(payload)
    # Report a path only; jsonschema messages can contain the complete raw input.
    try:
        error = next(validator(name).iter_errors(payload), None)
    except RecursionError:
        raise ContractViolation("JSON nesting exceeds the validation boundary.") from None
    if error:
        raise ContractViolation(f"Invalid {name} at /{'/'.join(map(str, error.absolute_path))}")
    if isinstance(payload, dict) and payload.get("schema_version") == "evaluation.v1":
        require(all(type(score) is int for score in payload["scores"].values()), "Judge scores must be integers.")


def decision_reasons(decision):
    reasons = list(decision["uncertainty_reasons"])
    if decision["needs_clarification"] or decision["missing_information"] or decision["next_action"] == "request_clarification":
        reasons.append("Decision requires clarification.")
    if "unknown" in (decision["issue_type"], decision["customer_intent"]):
        reasons.append("Decision contains an unknown label.")
    return list(dict.fromkeys(reasons))


def validate_request(operation, payload):
    validate(f"{operation}.request", payload)
    artifact = payload.get("artifact")
    if artifact:
        require(artifact["source_ticket_id"] == payload["ticket"]["support_ticket_id"], "Artifact source ticket mismatch.")


def validate_result(operation, request, payload):
    validate_request(operation, request)
    validate(f"{operation}.result", payload)
    require(payload["request_id"] == request["request_id"], "Result request ID mismatch.")
    require(payload["support_ticket_id"] == request["ticket"]["support_ticket_id"], "Result ticket ID mismatch.")
    data = payload["data"]
    if data is None:
        return
    family = data["schema_version"].split(".")[0]
    validate(family, data)
    if family == "generation":
        require(data["source_ticket_id"] == request["ticket"]["support_ticket_id"], "Generation source ticket mismatch.")
        # A usable but uncertain decision must retain its review signal downstream.
        if decision_reasons(request["decision"]):
            require(payload["review"]["required"], "Decision review signal was lost.")
    if family == "evaluation":
        require(data["artifact_id"] == request["artifact"]["artifact_id"], "Evaluation artifact ID mismatch.")
        require(data["target"] == request["artifact"]["kind"], "Evaluation target mismatch.")
        require(payload["review"]["required"] == (data["verdict"] == "needs_review"), "Evaluation review/verdict mismatch.")
    elif family == "decision" and decision_reasons(data):
        require(payload["status"] == "needs_review", "Decision uncertainty must require review.")
    if payload["status"] == "completed" and family != "evaluation":
        require(not payload["review"]["required"], "Completed component cannot discard required review.")


def ids(payload):
    if not isinstance(payload, dict):
        return None, None
    def nonblank(value):
        if isinstance(value, str) and value.strip():
            try:
                value.encode("utf-8")
            except UnicodeError:
                return None
            return value
        return None
    ticket = payload.get("ticket")
    return nonblank(payload.get("request_id")), nonblank(ticket.get("support_ticket_id")) if isinstance(ticket, dict) else None


def failure(request, code, message=None):
    rid, tid = ids(request)
    return {"schema_version": "result.v1", "request_id": rid, "support_ticket_id": tid,
            "status": "refused" if code == "PROVIDER_REFUSED" else "failed", "data": None,
            "error": {"code": code, "message": message or {
                "INVALID_INPUT": "Request does not conform to contract v1.",
                "UNSUPPORTED_VERSION": "Schema version is not supported.",
                "PROVIDER_TIMEOUT": "Component timed out.", "PROVIDER_UNAVAILABLE": "Component unavailable.",
                "PROVIDER_REFUSED": "Provider declined this request.",
                "INVALID_PROVIDER_OUTPUT": "Component output does not conform to contract v1.",
                "INTERNAL_ERROR": "Component could not complete this request.",
            }[code], "retryable": code in ("PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE")},
            "review": {"required": True, "reasons": [code]}}


def http_status(result):
    return HTTP_ERRORS[result["error"]["code"]] if result["error"] else 200


def unsupported_version(payload):
    if not isinstance(payload, dict):
        return False
    for value, version in [(payload, "request.v1"), (payload.get("ticket"), "ticket.v1"),
                           (payload.get("decision"), "decision.v1"), (payload.get("artifact"), "generation.v1")]:
        if isinstance(value, dict) and "schema_version" in value and value["schema_version"] != version:
            return True
    return False


def route(result):
    if result["error"]:
        return "rejected_invalid_input" if result["error"]["code"] in ("INVALID_INPUT", "UNSUPPORTED_VERSION") else "review_technical_failure"
    return "review_required" if result["review"]["required"] else "draft_ready_for_agent"
