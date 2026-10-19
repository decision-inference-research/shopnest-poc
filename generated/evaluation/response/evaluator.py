import json
from .models import ResponseEvaluationContract
from .prompt_rubric import RESPONSE_RUBRIC_V1_PROMPT


class ResponseEvaluator:
    def __init__(self, llm_transport_client=None, model_version: str = "gpt-4o-2024-08-06"):
        self.client = llm_transport_client
        self.model_version = model_version
        self.judge_id = "shopnest-response-llm-judge"
        self.judge_version = "1.0.0"

    def _detect_prompt_injection(self, payload: dict) -> bool:
        text_targets = []
        ticket = payload.get("ticket") or {}
        artifact = payload.get("artifact") or payload.get("generation") or {}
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
        request_id = payload.get("request_id", "unknown-id")
        if payload.get("schema_version") != "request.v1":
            return self._fail(request_id, "Invalid request schema_version")

        ticket = payload.get("ticket", {})
        decision = payload.get("decision", {})
        artifact = payload.get("artifact") or payload.get("generation") or {}

        try:
            ResponseEvaluationContract.validate_ticket(ticket)
            ResponseEvaluationContract.validate_decision(decision)
            if not artifact:
                raise ValueError("artifact is required")
            ResponseEvaluationContract.validate_generation(artifact)
        except ValueError as e:
            return self._fail(request_id, f"Contract validation failure: {str(e)}", ticket.get("support_ticket_id"))

        support_ticket_id = ticket["support_ticket_id"]

        if artifact.get("source_ticket_id") != support_ticket_id:
            return self._fail(
                request_id,
                "Artifact mismatch: source_ticket_id mismatch",
                support_ticket_id,
                ["ARTIFACT_MISMATCH"],
            )

        if self.client:
            try:
                raw_res = self.client.generate(RESPONSE_RUBRIC_V1_PROMPT, json.dumps(payload))
                judge_data = json.loads(raw_res) if isinstance(raw_res, str) else raw_res
            except Exception as e:
                code = getattr(e, "code", None)
                retryable = getattr(e, "retryable", False)
                message = getattr(e, "message", None) or str(e)

                if code and ("refus" in str(code).lower() or "refusal" in str(code).lower()):
                    err_obj = {"code": str(code), "message": message, "retryable": bool(retryable)}
                    return self._fail(request_id, message, support_ticket_id, reasons=["PROVIDER_REFUSAL"], status="refused", error_obj=err_obj)
                if message and ("refus" in message.lower() or "policy" in message.lower() or "forbid" in message.lower()):
                    err_obj = {"code": "provider_refusal", "message": message, "retryable": False}
                    return self._fail(request_id, message, support_ticket_id, reasons=["PROVIDER_REFUSAL"], status="refused", error_obj=err_obj)

                err_obj = {"code": code or "transport_error", "message": message, "retryable": bool(retryable)}
                return self._fail(request_id, message, support_ticket_id, reasons=["TRANSPORT_ERROR"], status="failed", error_obj=err_obj)
        else:
            return self._fail(
                request_id,
                "LLM judge client not configured",
                support_ticket_id,
                reasons=["JUDGE_UNAVAILABLE"],
                status="failed",
                error_obj={"code": "judge_unavailable", "message": "LLM judge client not configured", "retryable": True},
            )

        if isinstance(judge_data, dict) and "error" in judge_data:
            err = judge_data["error"]
            if isinstance(err, str):
                err_obj = {"code": "provider_error", "message": err, "retryable": False}
            else:
                err_obj = {
                    "code": err.get("code", "provider_error"),
                    "message": err.get("message", str(err)),
                    "retryable": bool(err.get("retryable", False)),
                }
            if "refus" in err_obj["code"].lower() or "refus" in err_obj["message"].lower():
                return self._fail(request_id, err_obj["message"], support_ticket_id, reasons=["PROVIDER_REFUSAL"], status="refused", error_obj=err_obj)
            return self._fail(request_id, err_obj["message"], support_ticket_id, reasons=["PROVIDER_ERROR"], status="failed", error_obj=err_obj)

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
            ResponseEvaluationContract.validate_evaluation_scores(scores)
        except (KeyError, TypeError, ValueError) as e:
            return self._fail(
                request_id,
                f"LLM Judge returned invalid score structure: {str(e)}",
                support_ticket_id,
                reasons=["JUDGE_INVALID_RESPONSE"],
                status="failed",
                error_obj={"code": "invalid_judge_response", "message": f"LLM Judge returned invalid score structure: {str(e)}", "retryable": False},
            )

        if self._detect_prompt_injection(payload) and "PROMPT_INJECTION" not in critical_flags:
            critical_flags.append("PROMPT_INJECTION")

        verdict = ResponseEvaluationContract.compute_verdict(scores, critical_flags)
        status = "completed" if verdict == "pass" else "needs_review"
        review_required = verdict == "needs_review" or bool(critical_flags)
        reasons = critical_flags if critical_flags else (["LOW_SCORE_THRESHOLD"] if verdict == "needs_review" else [])

        return {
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
                    "model": self.model_version,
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

    def _fail(self, req_id: str, msg: str, tkt_id: str = None, reasons: list = None, status: str = "failed", error_obj: dict = None) -> dict:
        return {
            "schema_version": "result.v1",
            "request_id": req_id,
            "support_ticket_id": tkt_id or "UNKNOWN",
            "status": status,
            "data": None,
            "error": error_obj if error_obj is not None else {"code": "system_error", "message": msg, "retryable": False},
            "review": {"required": True, "reasons": reasons or ["SYSTEM_ERROR"]},
        }