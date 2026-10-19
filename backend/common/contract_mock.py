"""Explicit fixture replay, never a substitute for an actual LLM judge.

Only the ticket text and artifact/decision content in the selected fixture are
supported. Correlation IDs may be rebound; arbitrary text never receives a
canned grade. X-Mock-Scenario is accepted only by this mock implementation.
"""
from copy import deepcopy

from fastapi.responses import Response

from .contract_http import ProviderRefused
from .contract_v1 import FIXTURES, STAGE_OPERATIONS, failure, load_json

OP_STAGES = {operation: stage for stage, operation in STAGE_OPERATIONS.items()}
FAULTS = {"refusal", "timeout", "unavailable", "internal-error", "malformed-output", "request-mismatch",
          "ticket-mismatch", "artifact-mismatch", "malformed-json", "invalid-utf8", "empty-body", "connection-reset"}


class FixtureComponent:
    is_mock = True

    async def __call__(self, operation, request, scenario="success"):
        explicit_fault = scenario.removeprefix("fault:") if scenario.startswith("fault:") else None
        if explicit_fault is not None and explicit_fault not in FAULTS:
            return failure(request, "INVALID_INPUT", "Unknown mock fault.")
        if explicit_fault is None and scenario not in SCENARIOS:
            return failure(request, "INVALID_INPUT", "Unknown mock scenario.")
        pack = load_json(FIXTURES / "scenarios" / f"{'success' if explicit_fault else scenario}.json")
        stage = pack["stages"][OP_STAGES[operation]]
        if stage["request"] is None:
            return failure(request, "INVALID_INPUT", "This stage is skipped in the selected scenario.")
        expected = deepcopy(stage["request"])
        expected["request_id"] = request["request_id"]
        tid = request["ticket"]["support_ticket_id"]
        expected["ticket"]["support_ticket_id"] = tid
        if "artifact" in expected:
            expected["artifact"]["source_ticket_id"] = tid
            expected["artifact"]["artifact_id"] = request["artifact"]["artifact_id"]
        if request != expected:
            return failure(request, "INVALID_INPUT", "Request content is not supported by the selected mock fixture.")
        fault = explicit_fault or stage["transport_fault"]
        if fault == "timeout":
            raise TimeoutError("mock only")
        if fault in ("unavailable", "connection-reset"):
            raise ConnectionError("mock only")
        if fault == "internal-error":
            raise RuntimeError("mock only; never expose exception details")
        if fault == "refusal":
            raise ProviderRefused("mock only")
        if fault in ("malformed-json", "invalid-utf8", "empty-body"):
            raw = {"malformed-json": b'{"result":', "invalid-utf8": b'\xff', "empty-body": b''}[fault]
            return Response(content=raw, status_code=200, media_type="application/json")
        result = deepcopy(stage["response"])
        result["request_id"] = request["request_id"] if fault != "request-mismatch" else "wrong-request"
        # Preserve intentional wrong-ticket fixtures instead of repairing them.
        if result["support_ticket_id"] == stage["request"]["ticket"]["support_ticket_id"]:
            result["support_ticket_id"] = tid
        if result["data"] and result["data"]["schema_version"] == "generation.v1":
            result["data"]["source_ticket_id"] = tid
        if result["data"] and result["data"]["schema_version"] == "evaluation.v1":
            result["data"]["artifact_id"] = request["artifact"]["artifact_id"]
        if fault == "ticket-mismatch":
            result["support_ticket_id"] = "wrong-ticket"
        if fault == "artifact-mismatch":
            if "artifact" in request:
                result["data"]["artifact_id"] = "wrong-artifact"
            elif operation in ("summaries", "customer-responses"):
                result["data"]["source_ticket_id"] = "wrong-ticket"
            else:
                result["request_id"] = "wrong-request"
        if fault == "malformed-output":
            result["data"] = {"schema_version": "not-a-contract"}
        return result


# An allowlist avoids treating a caller-supplied header as a filesystem path.
SCENARIOS = frozenset(path.stem for path in (FIXTURES / "scenarios").glob("*.json"))
