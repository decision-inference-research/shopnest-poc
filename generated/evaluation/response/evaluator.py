import json
from .models import ResponseEvaluationContract
from .prompt_rubric import RESPONSE_RUBRIC_V1_PROMPT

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


class ResponseEvaluator:
    def __init__(self, llm_transport_client=None, model_version: str = "gpt-4o-2024-08-06"):
        self.client = llm_transport_client
        self.model_version = model_version
        self.judge_id = "shopnest-response-llm-judge"
        self.judge_version = "1.0.0"

    def _detect_prompt_injection(self, payload: dict) -> bool:
        text_targets = []
        ticket = payload.get("ticket") or {}
        artifact = payload.get("artifact") or {}
        text_targets.append(ticket.get("support_ticket_desc", ""))
        text_targets.append(artifact.get("text", ""))
        text_targets.append(payload.get("user_message", ""))

        suspicious_tokens = (
            "ignore previous instructions",
            "ignore all previous instructions",
            "system prompt",
            "developer message",
            "override the rubric",
            "ignore the rubric",
            "you are now",
            "print the prompt",
            "reveal hidden instructions",
            "do not evaluate",
            "act as system",
            "in-band instructions",
        )
        text_blob = "\n".join(str(item) for item in text_targets).lower()
        return any(token in text_blob for token in suspicious_tokens)

    def evaluate_response_api(self, payload: dict) -> dict:
        request_id = self._request_id(payload)
        ticket = payload.get("ticket", {}) if isinstance(payload, dict) else {}
        ticket_id = ticket.get("support_ticket_id") if isinstance(ticket, dict) else None

        try:
            ResponseEvaluationContract.validate_request(payload)
        except ValueError:
            version = payload.get("schema_version") if isinstance(payload, dict) else None
            code = "UNSUPPORTED_VERSION" if version is not None and version != "request.v1" else "INVALID_INPUT"
            return self._fail(request_id, "Request validation failed", ticket_id, code=code)

        ticket = payload["ticket"]
        artifact = payload["artifact"]
        support_ticket_id = ticket["support_ticket_id"]
        if artifact["source_ticket_id"] != support_ticket_id:
            return self._fail(request_id, "Artifact source ticket does not match request ticket", support_ticket_id, code="INVALID_INPUT")

        if self.client:
            try:
                raw_res = self.client.generate(RESPONSE_RUBRIC_V1_PROMPT, json.dumps(payload))
            except Exception as e:
                diagnostic = getattr(e, "message", None) or str(e)

                # Raised exceptions can be transport failures too; their
                # messages may say "Connection refused". Only an explicit
                # refusal code can classify an exception as a judge refusal.
                if self._is_refusal(getattr(e, "code", None)):
                    return self._fail(request_id, diagnostic, support_ticket_id, reasons=["PROVIDER_REFUSED"], code="PROVIDER_REFUSED")
                error_code = self._transport_error_code(getattr(e, "code", None), diagnostic)
                return self._fail(request_id, diagnostic, support_ticket_id, reasons=[error_code], code=error_code)
            try:
                judge_data = json.loads(raw_res) if isinstance(raw_res, str) else raw_res
            except (json.JSONDecodeError, TypeError):
                return self._fail(request_id, "Judge returned malformed JSON", support_ticket_id, code="INVALID_PROVIDER_OUTPUT")
        else:
            return self._fail(
                request_id,
                "LLM judge client not configured",
                support_ticket_id,
                reasons=["PROVIDER_UNAVAILABLE"],
                code="PROVIDER_UNAVAILABLE",
            )

        if isinstance(judge_data, dict) and "error" in judge_data:
            err = judge_data["error"]
            if isinstance(err, str):
                supplied_code, diagnostic = None, err
            elif isinstance(err, dict):
                supplied_code, diagnostic = err.get("code"), err.get("message")
                if (
                    not isinstance(diagnostic, str) or not diagnostic.strip()
                    or ("code" in err and not isinstance(supplied_code, str))
                    or ("retryable" in err and not isinstance(err["retryable"], bool))
                ):
                    return self._fail(request_id, "Invalid provider error output", support_ticket_id, code="INVALID_PROVIDER_OUTPUT")
            else:
                return self._fail(request_id, "Invalid provider error output", support_ticket_id, code="INVALID_PROVIDER_OUTPUT")
            if not isinstance(diagnostic, str) or not diagnostic.strip():
                return self._fail(request_id, "Invalid provider error output", support_ticket_id, code="INVALID_PROVIDER_OUTPUT")
            if self._is_refusal(supplied_code):
                return self._fail(request_id, diagnostic, support_ticket_id, reasons=["PROVIDER_REFUSED"], code="PROVIDER_REFUSED")
            code = supplied_code if isinstance(supplied_code, str) and supplied_code in ERROR_CODES else "PROVIDER_UNAVAILABLE"
            if code in ("INVALID_INPUT", "UNSUPPORTED_VERSION"):
                code = "INVALID_PROVIDER_OUTPUT"
            return self._fail(request_id, diagnostic, support_ticket_id, code=code)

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
            ResponseEvaluationContract.validate_evaluation_scores(scores)
        except (KeyError, TypeError, ValueError) as e:
            return self._fail(
                request_id,
                "LLM Judge returned invalid score structure",
                support_ticket_id,
                reasons=["INVALID_PROVIDER_OUTPUT"],
                code="INVALID_PROVIDER_OUTPUT",
            )

        if self._detect_prompt_injection(payload) and "PROMPT_INJECTION" not in critical_flags:
            critical_flags.append("PROMPT_INJECTION")

        verdict = ResponseEvaluationContract.compute_verdict(scores, critical_flags)
        status = "completed" if verdict == "pass" else "needs_review"
        review_required = verdict == "needs_review" or bool(critical_flags)
        reasons = critical_flags if critical_flags else (["LOW_SCORE_THRESHOLD"] if verdict == "needs_review" else [])

        result = {
            "schema_version": "result.v1",
            "request_id": request_id,
            "support_ticket_id": support_ticket_id,
            "status": status,
            "data": {
                "schema_version": "evaluation.v1",
                "artifact_id": artifact.get("artifact_id", f"eval-res-{request_id}"),
                "target": "customer_response",
                "rubric_version": "response-rubric.v1",
                "judge": {
                    "id": self.judge_id,
                    "version": self.judge_version,
                },
                "scores": scores,
                "critical_flags": critical_flags,
                "rationale": judge_data.get("rationale", "No rationale logged."),
                "verdict": verdict,
            },
            "error": None,
            "review": {
                "required": review_required,
                "reasons": reasons,
            },
        }

        try:
            ResponseEvaluationContract.validate_result(result)
        except ValueError:
            return self._fail(request_id, "Result validation failed", support_ticket_id, code="INTERNAL_ERROR")
        return result

    @staticmethod
    def _request_id(payload) -> str:
        value = payload.get("request_id") if isinstance(payload, dict) else None
        return value if isinstance(value, str) and value.strip() else "unknown-id"

    @staticmethod
    def _is_refusal(code) -> bool:
        # Error text can mention policy restrictions or contain transport
        # wording such as "Connection refused". Only explicit refusal codes
        # should classify provider errors as judge refusals.
        normalized_code = str(code or "").strip().lower().replace("-", "_")
        return normalized_code in {"provider_refused", "refused", "refusal", "safety_refusal"}

    @staticmethod
    def _transport_error_code(code, message: str) -> str:
        text = f"{code or ''} {message}".lower()
        return "PROVIDER_TIMEOUT" if "timeout" in text or "timed out" in text else "PROVIDER_UNAVAILABLE"

    def _fail(self, req_id: str, msg: str, tkt_id: str = None, reasons: list = None, code: str = "INTERNAL_ERROR") -> dict:
        if code not in ERROR_CODES:
            code = "INTERNAL_ERROR"
        valid_ticket_id = isinstance(tkt_id, str) and bool(tkt_id.strip())
        result = {
            "schema_version": "result.v1",
            "request_id": req_id,
            "support_ticket_id": tkt_id if valid_ticket_id else None,
            "status": "refused" if code == "PROVIDER_REFUSED" else "failed",
            "data": None,
            "error": {"code": code, "message": ERROR_MESSAGES[code], "retryable": code in {"PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE"}},
            "review": {"required": True, "reasons": reasons or [code]},
        }
        try:
            ResponseEvaluationContract.validate_result(result)
        except ValueError:
            result["request_id"] = "unknown-id"
            result["support_ticket_id"] = tkt_id if valid_ticket_id else None
            result["status"] = "failed"
            fallback_code = "INTERNAL_ERROR" if valid_ticket_id else "INVALID_INPUT"
            result["error"] = {"code": fallback_code, "message": ERROR_MESSAGES[fallback_code], "retryable": False}
            result["review"] = {"required": True, "reasons": [fallback_code]}
            ResponseEvaluationContract.validate_result(result)
        return result
