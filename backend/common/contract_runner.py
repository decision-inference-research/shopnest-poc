"""Offline scenario consumer, not a replacement for WS2's n8n workflow.

The transport is injected. This module never creates a network connection.
Final failures retain stage diagnostics; individual component failures have null
data. All executed stage requests and results are retained.
"""
import asyncio
from copy import deepcopy

import httpx

from .contract_http import parse_json_bytes
from .contract_v1 import (
    POLICY, STAGES, STAGE_OPERATIONS, failure, http_status, require, route,
    validate, validate_request, validate_result,
)

def dependencies(index):
    return [] if index == 0 else ["decision"] if index < 3 else ["decision", STAGES[index - 2]]


def stage_request(request, data, index):
    result = deepcopy(request)
    if index:
        result["decision"] = deepcopy(data["decision"])
    if index >= 3:
        result["artifact"] = deepcopy(data[STAGES[index - 2]])
    return result


async def consume(operation, request, send):
    """Validate a remote result independently of the producer's validation."""
    validate_request(operation, request)
    baseline = deepcopy(request)
    try:
        response = await asyncio.wait_for(
            send(operation, deepcopy(baseline)), timeout=POLICY["operation_deadline_seconds"][operation],
        )
        result = parse_json_bytes(response.content)
        validate_result(operation, baseline, result)
        allowed = {http_status(result)}
        if result["error"] and result["error"]["code"] == "INVALID_INPUT":
            allowed.add(413)  # Body-size rejection is a documented boundary mapping.
        require(response.status_code in allowed, "HTTP status and result disagree.")
        return result
    except (httpx.TimeoutException, TimeoutError):
        return failure(baseline, "PROVIDER_TIMEOUT")
    except (httpx.TransportError, ConnectionError):
        return failure(baseline, "PROVIDER_UNAVAILABLE")
    except ValueError:
        return failure(baseline, "INVALID_PROVIDER_OUTPUT")


async def run_pack(request, send):
    """Run a fixture scenario with no retries; every reached stage is recorded."""
    validate_request("decisions", request)
    request = deepcopy(request)
    records, data, statuses, reasons = {}, {}, {}, []
    errors = []
    for index, (stage, operation) in enumerate(STAGE_OPERATIONS.items()):
        if any(data[dependency] is None for dependency in dependencies(index)):
            records[stage], data[stage], statuses[stage] = None, None, "skipped"
            continue
        current_request = stage_request(request, data, index)
        result = await consume(operation, current_request, send)
        records[stage] = {"request": deepcopy(current_request), "result": deepcopy(result)}
        data[stage], statuses[stage] = deepcopy(result["data"]), result["status"]
        reasons.extend(f"{stage}:{reason}" for reason in result["review"]["reasons"])
        if result["error"]:
            errors.append(result)
    primary = next((result for result in errors if result["status"] == "failed"), errors[0] if errors else None)
    final = {
        "schema_version": "result.v1", "request_id": request["request_id"],
        "support_ticket_id": request["ticket"]["support_ticket_id"],
        "status": primary["status"] if primary else "needs_review" if reasons else "completed",
        "data": {**deepcopy(data), "stage_statuses": deepcopy(statuses), "mode": "mock"},
        "error": deepcopy(primary["error"]) if primary else None,
        "review": {"required": bool(reasons), "reasons": reasons},
    }
    validate_final(request, final, records=records)
    return {"final": final, "stage_statuses": statuses, "records": records,
            "route": route(final), "http_status": http_status(final)}


def validate_final(request, result, records=None):
    """Validate aggregation; failed/refused results require full stage evidence."""
    validate_request("decisions", request)
    validate("final.result", result)
    require(result["request_id"] == request["request_id"], "Final request ID mismatch.")
    require(result["support_ticket_id"] == request["ticket"]["support_ticket_id"], "Final ticket ID mismatch.")
    data = result["data"]
    statuses = data["stage_statuses"]
    require(records is not None or not {"failed", "refused"}.intersection(statuses.values()),
            "Failed/refused final validation requires complete stage records.")
    if records is not None:
        require(type(records) is dict and set(records) == set(STAGES), "Complete stage records are required.")
    reasons, errors = [], []
    needs_review = False
    for index, (stage, operation) in enumerate(STAGE_OPERATIONS.items()):
        value, status = data[stage], statuses[stage]
        blocked = any(data[dependency] is None for dependency in dependencies(index))
        require((status == "skipped") == blocked, "Skipped stage must match an unavailable dependency.")
        request_for_stage = stage_request(request, data, index)
        if records is not None:
            record = records[stage]
            if blocked:
                require(record is None, "Skipped stage must have no execution record.")
            else:
                require(type(record) is dict and set(record) == {"request", "result"}, "Executed stage must have a request and result.")
                validate_request(operation, record["request"])
                require(record["request"] == request_for_stage, "Recorded request disagrees with workflow inputs.")
                stage_result = record["result"]
                validate_result(operation, record["request"], stage_result)
                require(stage_result["data"] == value and stage_result["status"] == status,
                        "Recorded result disagrees with final stage data or status.")
                reasons.extend(f"{stage}:{reason}" for reason in stage_result["review"]["reasons"])
                if stage_result["error"]:
                    errors.append(stage_result)
        if value is None:
            continue
        review = status == "needs_review" or (index >= 3 and value["verdict"] == "needs_review")
        validate_result(operation, request_for_stage, {
            "schema_version": "result.v1", "request_id": request["request_id"],
            "support_ticket_id": request["ticket"]["support_ticket_id"], "status": status,
            "data": value, "error": None,
            "review": {"required": review, "reasons": ["Stage review"] if review else []},
        })
        needs_review |= review
    expected_status = (
        "failed" if "failed" in statuses.values() else
        "refused" if "refused" in statuses.values() else
        "needs_review" if needs_review else "completed"
    )
    require(result["status"] == expected_status, "Final status must preserve all stage outcomes.")
    require(result["review"]["required"] == (expected_status != "completed"), "Final review signal mismatch.")
    if records is not None:
        primary = next((stage for stage in errors if stage["status"] == "failed"), errors[0] if errors else None)
        require(result["error"] == (primary["error"] if primary else None), "Final error must preserve the primary stage error.")
        require(result["review"] == {"required": bool(reasons), "reasons": reasons},
                "Final review must preserve every stage review reason in execution order.")
