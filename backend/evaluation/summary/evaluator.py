import json
from .models import SummaryEvaluationContract
from .prompt_rubric import SUMMARY_RUBRIC_V1_PROMPT
from ...common.contract_v1 import POLICY

ERROR_CODES = {
    "INVALID_INPUT", "UNSUPPORTED_VERSION", "PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE",
    "INVALID_PROVIDER_OUTPUT", "PROVIDER_REFUSED", "INTERNAL_ERROR",
}
ERROR_MESSAGES = {
    "INVALID_INPUT": "Request does not conform to contract v1.",
    "UNSUPPORTED_VERSION": "Schema version is not supported.",
    "PROVIDER_TIMEOUT": "Judge provider timed out.",
    "PROVIDER_UNAVAILABLE": "Judge provider is unavailable.",
    "INVALID_PROVIDER_OUTPUT": "Judge provider output does not conform to contract v1.",
    "PROVIDER_REFUSED": "Provider declined this request.",
    "INTERNAL_ERROR": "Component could not complete this request.",
}
PROVIDER_TIMEOUT_SECONDS = POLICY["operation_deadline_seconds"]["summary-evaluation"] - 5

class SummaryEvaluator:
    def __init__(self, llm_transport_client, model_version: str):
        if llm_transport_client is None:
            raise ValueError("An explicit judge client is required.")
        if not isinstance(model_version, str) or not model_version.strip():
            raise ValueError("An explicit judge model version is required.")
        self.client = llm_transport_client
        self.model_version = model_version
        self.judge_id = "shopnest-summary-llm-judge"
        self.judge_version = model_version

    def _evaluate_validated_request(self, payload: dict) -> dict:
        request_id = payload.get("request_id", "unknown-id")
        if payload.get("schema_version") != "request.v1":
            return self._fail(request_id, "Invalid request schema_version", code="UNSUPPORTED_VERSION")

        ticket = payload.get("ticket", {})
        decision = payload.get("decision", {})
        artifact = payload.get("artifact", {})

        ticket_id = ticket["support_ticket_id"]
        if self.client:
            try:
                raw_res = self.client.generate(
                    SUMMARY_RUBRIC_V1_PROMPT, json.dumps(payload), timeout=PROVIDER_TIMEOUT_SECONDS
                )
            except Exception as e:
                message = getattr(e, "message", None) or str(e)

                # Exception messages describe transport failures as often as
                # judge decisions (for example, "Connection refused"). Only
                # an explicit refusal code can classify a raised exception.
                if self._is_refusal(getattr(e, "code", None), ""):
                    return self._fail(request_id, message, ticket_id, reasons=["PROVIDER_REFUSED"], status="refused", code="PROVIDER_REFUSED")
                error_code = self._transport_error_code(getattr(e, "code", None), message)
                return self._fail(request_id, message, ticket_id, reasons=[error_code], code=error_code)
        else:
            return self._fail(
                request_id,
                "LLM judge client not configured",
                ticket_id,
                reasons=["PROVIDER_UNAVAILABLE"],
                code="PROVIDER_UNAVAILABLE"
            )

        try:
            judge_data = json.loads(raw_res) if isinstance(raw_res, str) else raw_res
        except (json.JSONDecodeError, TypeError):
            return self._fail(
                request_id, "Judge returned malformed JSON", ticket_id,
                reasons=["INVALID_PROVIDER_OUTPUT"], code="INVALID_PROVIDER_OUTPUT"
            )

        if isinstance(judge_data, dict) and "error" in judge_data:
            err = judge_data["error"]
            if isinstance(err, str):
                supplied_code = None
                message = err
            elif isinstance(err, dict):
                supplied_code = err.get("code")
                message = err.get("message")
                retryable = err.get("retryable")
                if (
                    not isinstance(message, str) or not message.strip()
                    or ("code" in err and not isinstance(supplied_code, str))
                    or ("retryable" in err and not isinstance(retryable, bool))
                ):
                    return self._fail(
                        request_id,
                        "Provider returned an invalid error response",
                        ticket_id,
                        reasons=["INVALID_PROVIDER_OUTPUT"],
                        code="INVALID_PROVIDER_OUTPUT"
                    )
            else:
                return self._fail(
                    request_id,
                    "Provider returned an invalid error response",
                    ticket_id,
                    reasons=["INVALID_PROVIDER_OUTPUT"],
                    code="INVALID_PROVIDER_OUTPUT"
                )
            if not isinstance(message, str) or not message.strip():
                return self._fail(
                    request_id,
                    "Provider returned an invalid error response",
                    ticket_id,
                    reasons=["INVALID_PROVIDER_OUTPUT"],
                    code="INVALID_PROVIDER_OUTPUT"
                )
            if self._is_refusal(supplied_code, message):
                return self._fail(request_id, message, ticket_id, reasons=["PROVIDER_REFUSED"], status="refused", code="PROVIDER_REFUSED")
            # Provider error payloads cannot report caller-side request errors
            # (or component-internal errors) for a request already validated here.
            provider_codes = {"PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE", "INVALID_PROVIDER_OUTPUT"}
            code = supplied_code if supplied_code in provider_codes else "PROVIDER_UNAVAILABLE"
            return self._fail(request_id, message, ticket_id, reasons=[code], code=code)

        try:
            scores = judge_data["scores"]
            critical_flags = judge_data["critical_flags"]
            rationale = judge_data.get("rationale")
            if not isinstance(scores, dict):
                raise ValueError("scores must be an object")
            if not isinstance(critical_flags, list):
                raise ValueError("critical_flags must be a list")
            if not isinstance(rationale, str) or not rationale.strip():
                raise ValueError("rationale must be a non-empty string")
            for flag in critical_flags:
                if not isinstance(flag, str) or not flag.strip():
                    raise ValueError("critical_flags entries must be nonblank strings")
            SummaryEvaluationContract.validate_evaluation_scores(scores)
        except (KeyError, TypeError, ValueError) as e:
            return self._fail(
                request_id,
                f"LLM Judge returned invalid score structure: {str(e)}",
                ticket_id,
                reasons=["INVALID_PROVIDER_OUTPUT"],
                code="INVALID_PROVIDER_OUTPUT"
            )

        verdict = SummaryEvaluationContract.compute_verdict(scores, critical_flags)
        review_required = verdict == "needs_review" or bool(critical_flags)
        reasons = critical_flags if critical_flags else (["LOW_SCORE_THRESHOLD"] if verdict == "needs_review" else [])

        return {
            "schema_version": "result.v1",
            "request_id": request_id,
            "support_ticket_id": ticket_id,
            "status": "completed",
            "data": {
                "schema_version": "evaluation.v1",
                "artifact_id": artifact.get("artifact_id", f"eval-{request_id}"),
                "target": "agent_summary",
                "rubric_version": "summary-rubric.v1",
                "judge": {
                    "id": self.judge_id,
                    "version": self.judge_version
                },
                "scores": scores,
                "critical_flags": critical_flags,
                "rationale": judge_data.get("rationale", "No rationale logged."),
                "verdict": verdict
            },
            "error": None,
            "review": {
                "required": review_required,
                "reasons": reasons
            }
        }

    @staticmethod
    def _is_refusal(code, message: str) -> bool:
        return "refus" in str(code or "").lower() or any(term in message.lower() for term in ("refus", "policy", "forbid"))

    @staticmethod
    def _transport_error_code(code, message: str) -> str:
        text = f"{code or ''} {message}".lower()
        return "PROVIDER_TIMEOUT" if "timeout" in text or "timed out" in text else "PROVIDER_UNAVAILABLE"

    def _fail(self, req_id: str, msg: str, tkt_id: str = None, reasons: list = None, status: str = "failed", code: str = "INTERNAL_ERROR") -> dict:
        if code not in ERROR_CODES:
            code = "INTERNAL_ERROR"
        return {
            "schema_version": "result.v1",
            "request_id": req_id,
            "support_ticket_id": tkt_id or "UNKNOWN",
            "status": status,
            "data": None,
            "error": {"code": code, "message": ERROR_MESSAGES[code], "retryable": code in {"PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE"}},
            "review": {"required": True, "reasons": reasons or ["SYSTEM_ERROR"]}
        }
