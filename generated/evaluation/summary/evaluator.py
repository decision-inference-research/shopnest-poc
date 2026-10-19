import json
from .models import SummaryEvaluationContract
from .prompt_rubric import SUMMARY_RUBRIC_V1_PROMPT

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

class SummaryEvaluator:
    def __init__(self, llm_transport_client=None, model_version: str = "gpt-4o-2024-08-06"):
        self.client = llm_transport_client
        self.model_version = model_version
        self.judge_id = "shopnest-summary-llm-judge"
        self.judge_version = "1.0.0"

    def evaluate_summary_api(self, payload: dict) -> dict:
        request_id = payload.get("request_id", "unknown-id")
        if payload.get("schema_version") != "request.v1":
            return self._fail(request_id, "Invalid request schema_version", code="UNSUPPORTED_VERSION")

        ticket = payload.get("ticket", {})
        decision = payload.get("decision", {})
        artifact = payload.get("artifact", {})

        try:
            SummaryEvaluationContract.validate_ticket(ticket)
            SummaryEvaluationContract.validate_decision(decision)
            SummaryEvaluationContract.validate_artifact(artifact)
        except ValueError as e:
            return self._fail(request_id, f"Validation failure: {str(e)}", ticket.get("support_ticket_id"), code="INVALID_INPUT")

        ticket_id = ticket["support_ticket_id"]
        if artifact.get("source_ticket_id") != ticket_id:
            return self._fail(request_id, "Artifact mismatch", ticket_id, ["ARTIFACT_MISMATCH"], code="INVALID_INPUT")

        if self.client:
            try:
                raw_res = self.client.generate(SUMMARY_RUBRIC_V1_PROMPT, json.dumps(payload))
                judge_data = json.loads(raw_res) if isinstance(raw_res, str) else raw_res
            except Exception as e:
                message = getattr(e, "message", None) or str(e)

                if self._is_refusal(getattr(e, "code", None), message):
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
            # Provider error payloads are not trusted as contract error objects.
            # Only preserve a code after checking it against the published enum.
            code = supplied_code if isinstance(supplied_code, str) and supplied_code in ERROR_CODES else "PROVIDER_UNAVAILABLE"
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
                if not isinstance(flag, str):
                    raise ValueError("critical_flags entries must be strings")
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
