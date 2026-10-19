"""Build the HQ01 review baseline. Never overwrite a released contract revision.

Stdlib only; run from the repository root. Source FX-01..13 are transcribed
from HQ#27 section 4, not inferred from contributor-specific models.
"""
from copy import deepcopy
from hashlib import sha256
import argparse
import json
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REVISION = "1.0.0-rc.1"
MAX_TICKET_CHARACTERS = 16384
SCHEMAS = ROOT / "contracts/v1"
FIXTURES = ROOT / "fixtures/contracts/v1"
BASE = "https://shopnest.invalid/contracts/v1/"
NONBLANK = {"type": "string", "minLength": 1, "pattern": r"\S"}
STRINGS = {"type": "array", "items": NONBLANK}
STAGES = ["decision", "agent_summary", "customer_response", "summary_evaluation", "response_evaluation"]
OPERATIONS = {
    "decisions": ("/v1/decisions", "decision", None),
    "summaries": ("/v1/summaries", "generation", "agent_summary"),
    "customer-responses": ("/v1/customer-responses", "generation", "customer_response"),
    "summary-evaluation": ("/v1/evaluations/summary", "evaluation", "agent_summary"),
    "response-evaluation": ("/v1/evaluations/response", "evaluation", "customer_response"),
}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def obj(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def ref(name):
    return {"$ref": f"#/$defs/{name}"}


def enum(*values):
    return {"enum": list(values)}


def versioned(name, properties):
    return obj({"schema_version": {"const": f"{name}.v1"}, **properties})


def build_schemas():
    metadata = obj({"id": NONBLANK, "version": NONBLANK})
    ticket = versioned("ticket", {"support_ticket_id": NONBLANK,
                                  "support_ticket_desc": {**NONBLANK, "maxLength": MAX_TICKET_CHARACTERS}})
    decision = versioned("decision", {
        "provider": metadata,
        "issue_type": enum("delivery_issue", "damaged_item", "billing_issue", "return_request", "other", "unknown"),
        "customer_intent": enum("status_update", "refund_request", "replacement_request", "other", "unknown"),
        "next_action": enum("request_clarification", "check_order_status", "review_refund_request", "route_to_agent"),
        "needs_clarification": {"type": "boolean"}, "missing_information": STRINGS, "uncertainty_reasons": STRINGS,
    })
    generation = versioned("generation", {
        "artifact_id": NONBLANK, "kind": enum("agent_summary", "customer_response"), "text": NONBLANK,
        "generator": metadata, "prompt_version": NONBLANK, "source_ticket_id": NONBLANK, "unknowns": STRINGS,
    })
    evaluation = versioned("evaluation", {
        "artifact_id": NONBLANK, "target": enum("agent_summary", "customer_response"),
        "rubric_version": NONBLANK, "judge": metadata, "scores": {"type": "object"},
        "critical_flags": STRINGS, "rationale": NONBLANK, "verdict": enum("pass", "needs_review"),
    })
    dimensions = {
        "agent_summary": ["accuracy", "coverage", "concision", "uncertainty"],
        "customer_response": ["grounding", "empathy", "clarity", "next_step"],
    }
    evaluation["allOf"] = []
    for target, names in dimensions.items():
        scores = obj({name: {"type": "integer", "minimum": 0, "maximum": 4} for name in names})
        pass_condition = {"properties": {"scores": {"properties": {name: {"minimum": 3} for name in names}},
                                         "critical_flags": {"maxItems": 0}}}
        evaluation["allOf"].append({
            "if": {"properties": {"target": {"const": target}}},
            "then": {"properties": {"scores": scores}, "allOf": [{
                "if": pass_condition,
                "then": {"properties": {"verdict": {"const": "pass"}}},
                "else": {"properties": {"verdict": {"const": "needs_review"}}},
            }]},
        })
    error = obj({"code": enum("INVALID_INPUT", "UNSUPPORTED_VERSION", "PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE",
                              "INVALID_PROVIDER_OUTPUT", "PROVIDER_REFUSED", "INTERNAL_ERROR"),
                 "message": NONBLANK, "retryable": {"type": "boolean"}})
    review = obj({"required": {"type": "boolean"}, "reasons": STRINGS})
    review["allOf"] = [{"if": {"properties": {"required": {"const": True}}},
                        "then": {"properties": {"reasons": {"minItems": 1}}},
                        "else": {"properties": {"reasons": {"maxItems": 0}}}}]
    request = versioned("request", {"request_id": NONBLANK, "ticket": ref("ticket")})
    workflow = obj({**{stage: {"anyOf": [ref(family), {"type": "null"}]} for stage, family in zip(
        STAGES, ["decision", "generation", "generation", "evaluation", "evaluation"])},
        "stage_statuses": obj({stage: enum("completed", "needs_review", "failed", "refused", "skipped") for stage in STAGES}),
        "mode": enum("mock", "live")})
    workflow["allOf"] = []
    for stage, family, target in zip(STAGES, ["decision", "generation", "generation", "evaluation", "evaluation"],
                                     [None, "agent_summary", "customer_response", "agent_summary", "customer_response"]):
        artifact = {"allOf": [ref(family)]}
        if target:
            artifact["allOf"].append({"properties": {"kind" if family == "generation" else "target": {"const": target}}})
        workflow["allOf"].append({
            "if": {"properties": {"stage_statuses": {"properties": {stage: enum("completed", "needs_review")}}}},
            "then": {"properties": {stage: artifact}},
            "else": {"properties": {stage: {"type": "null"}}},
        })
    result = versioned("result", {
        "request_id": {"anyOf": [NONBLANK, {"type": "null"}]},
        "support_ticket_id": {"anyOf": [NONBLANK, {"type": "null"}]},
        "status": enum("completed", "needs_review", "failed", "refused"),
        "data": {"anyOf": [ref(name) for name in ["decision", "generation", "evaluation", "workflow"]] + [{"type": "null"}]},
        "error": {"anyOf": [ref("error"), {"type": "null"}]}, "review": ref("review"),
    })
    result["allOf"] = [
        {"if": {"properties": {"status": enum("failed", "refused")}},
         "then": {"properties": {"data": {"anyOf": [{"type": "null"}, ref("workflow")]}, "error": ref("error"),
                                   "review": {"properties": {"required": {"const": True}}}}},
         "else": {"properties": {"data": {"not": {"type": "null"}}, "error": {"type": "null"},
                                   "request_id": NONBLANK, "support_ticket_id": NONBLANK}}},
        {"if": {"properties": {"status": {"const": "needs_review"}}},
         "then": {"properties": {"review": {"properties": {"required": {"const": True}}}}}},
        {"if": {"properties": {"status": {"const": "refused"}}},
         "then": {"properties": {"error": {"properties": {"code": {"const": "PROVIDER_REFUSED"}}}}}},
        {"if": {"properties": {"status": {"const": "failed"}}},
         "then": {"properties": {"error": {"properties": {"code": {"not": {"const": "PROVIDER_REFUSED"}}}}}}},
        {"if": {"properties": {"error": {"type": "object", "properties": {"code": {"not": enum("INVALID_INPUT", "UNSUPPORTED_VERSION")}}}}},
         "then": {"properties": {"request_id": NONBLANK, "support_ticket_id": NONBLANK}}},
        {"if": {"properties": {"status": {"const": "completed"}}}, "then": {
            "if": {"properties": {"data": {"type": "object", "properties": {
                "schema_version": {"const": "evaluation.v1"}, "verdict": {"const": "needs_review"}},
                "required": ["schema_version", "verdict"]}}},
            "then": {"properties": {"review": {"properties": {"required": {"const": True}}}}},
            "else": {"properties": {"review": {"properties": {"required": {"const": False}}}}},
        }},
    ]
    defs = dict(ticket=ticket, decision=decision, generation=generation, evaluation=evaluation,
                error=error, review=review, request=request, result=result, workflow=workflow)
    for name, (_, family, kind) in OPERATIONS.items():
        req = deepcopy(request)
        if family != "decision":
            req["properties"]["decision"] = ref("decision")
            req["required"].append("decision")
        if family == "evaluation":
            req["properties"]["artifact"] = {"allOf": [ref("generation"), {"properties": {"kind": {"const": kind}}}]}
            req["required"].append("artifact")
        defs[f"{name}.request"] = req
        data = {"allOf": [ref(family)]}
        if kind:
            data["allOf"].append({"properties": {"kind" if family == "generation" else "target": {"const": kind}}})
        defs[f"{name}.result"] = {"allOf": [ref("result"), {"properties": {"data": {"anyOf": [data, {"type": "null"}]}}}]}
    defs["final.result"] = {"allOf": [ref("result"), {"properties": {"data": ref("workflow")}}]}
    # request.v1 is the union of valid operation shapes; endpoints select the specific schema.
    defs["request-family"] = {"anyOf": [ref(f"{name}.request") for name in OPERATIONS]}
    bundle = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": BASE + "bundle.schema.json", "$defs": defs}
    write(SCHEMAS / "bundle.schema.json", bundle)
    names = ["ticket", "decision", "generation", "evaluation", "result", "final.result"]
    names += [f"{name}.{suffix}" for name in OPERATIONS for suffix in ["request", "result"]]
    for name in names + ["request"]:
        target = "request-family" if name == "request" else name
        write(SCHEMAS / f"{name}.schema.json", {"$schema": bundle["$schema"], "$id": BASE + f"{name}.schema.json",
                                               "$ref": BASE + f"bundle.schema.json#/$defs/{target}"})
    write(SCHEMAS / "operations.json", {name: {"method": "POST", "path": values[0],
          "request_schema": f"{name}.request.schema.json", "result_schema": f"{name}.result.schema.json"}
          for name, values in OPERATIONS.items()})
    write(SCHEMAS / "policy.json", {"contract_revision": REVISION, "automatic_retries": 0,
          "max_ticket_characters": MAX_TICKET_CHARACTERS, "max_request_bytes": 262144,
          "operation_deadline_seconds": {name: 20 if name == "decisions" else 30 for name in OPERATIONS},
          "http_errors": {"INVALID_INPUT": 400, "UNSUPPORTED_VERSION": 400, "PROVIDER_REFUSED": 422,
                          "INVALID_PROVIDER_OUTPUT": 502, "PROVIDER_UNAVAILABLE": 503,
                          "PROVIDER_TIMEOUT": 504, "INTERNAL_ERROR": 500},
          "oversized_body_http_status": 413})


def main():
    global ROOT, SCHEMAS, FIXTURES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare source with generated artifacts without editing the checkout")
    args = parser.parse_args()
    if args.check:
        original_root, original_schemas, original_fixtures = ROOT, SCHEMAS, FIXTURES
        with tempfile.TemporaryDirectory(prefix="hq01-baseline-check-") as directory:
            ROOT = Path(directory)
            SCHEMAS, FIXTURES = ROOT / "contracts/v1", ROOT / "fixtures/contracts/v1"
            shutil.copytree(original_fixtures / "examples", FIXTURES / "examples")
            build_schemas()
            build_fixtures()
            for expected_dir, current_dir in [(SCHEMAS, original_schemas), (FIXTURES, original_fixtures)]:
                expected = {path.relative_to(expected_dir): path.read_bytes() for path in expected_dir.rglob("*") if path.is_file()}
                current = {path.relative_to(current_dir): path.read_bytes() for path in current_dir.rglob("*") if path.is_file()}
                if Path("manifest.json") in current:
                    expected_manifest = json.loads(expected[Path("manifest.json")])
                    current_manifest = json.loads(current[Path("manifest.json")])
                    for key in ("frozen", "approval_status"):
                        expected_manifest[key] = current_manifest[key]
                    expected[Path("manifest.json")] = (json.dumps(expected_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                if expected != current:
                    raise SystemExit(f"Generated baseline drift in {current_dir}; review the source before regenerating.")
        ROOT, SCHEMAS, FIXTURES = original_root, original_schemas, original_fixtures
        print("HQ01 generated baseline matches source.")
    else:
        manifest = FIXTURES / "manifest.json"
        if manifest.exists():
            existing = json.loads(manifest.read_text(encoding="utf-8"))
            if existing.get("frozen") and existing["contract_revision"] == REVISION:
                raise SystemExit("This revision is frozen; create a new revision instead of overwriting it.")
        build_schemas()
        build_fixtures()


def build_fixtures():
    fx = {f"FX-{i:02}": json.loads((FIXTURES / f"examples/FX-{i:02}.json").read_text(encoding="utf-8")) for i in range(1, 14)}

    def envelope(request, data, status="completed", reasons=()):
        return {"schema_version": "result.v1", "request_id": request["request_id"],
                "support_ticket_id": request["ticket"]["support_ticket_id"], "status": status,
                "data": deepcopy(data), "error": None, "review": {"required": bool(reasons), "reasons": list(reasons)}}

    response_eval = deepcopy(fx["FX-10"]["data"])
    response_eval.update(artifact_id="reply-001", target="customer_response", rubric_version="response-rubric.v1",
                         scores={name: 4 for name in ["grounding", "empathy", "clarity", "next_step"]},
                         rationale="Illustrative mock: acknowledges the report and proposes a status check without claiming execution.")
    data = [fx["FX-02"]["data"], fx["FX-07"], fx["FX-08"], fx["FX-10"]["data"], response_eval]
    op_names = list(OPERATIONS)
    for i, operation in enumerate(op_names):
        req = deepcopy(fx["FX-01"])
        if i:
            req["decision"] = deepcopy(data[0])
        if i >= 3:
            req["artifact"] = deepcopy(data[i - 2])
        write(FIXTURES / f"operations/{operation}/request.json", req)
        write(FIXTURES / f"operations/{operation}/result.json", envelope(req, data[i]))

    cases = []
    def case(id, path, schema, validity="valid", **extra):
        cases.append(dict(id=id, path=path, schema=schema, validity=validity, **extra))

    for i in range(1, 14):
        id = f"FX-{i:02}"
        family = fx[id]["schema_version"].split(".")[0]
        validity = "invalid" if i in (3, 13) else "semantic-review" if i in (4, 5, 9, 11) else "valid"
        expected = {"http_status": 200, "status": "needs_review" if i == 4 else "completed",
                    "route": "review_required" if i in (4, 9) else "draft_ready_for_agent"}
        if i == 3:
            expected = {"http_status": 400, "status": "failed", "route": "rejected_invalid_input"}
        if family == "result":
            env = fx[id]
            code = env["error"]["code"] if env["error"] else None
            expected = {"http_status": {"PROVIDER_TIMEOUT": 504, "PROVIDER_REFUSED": 422}.get(code, 200),
                        "status": env["status"], "route": "review_technical_failure" if code else "review_required" if env["review"]["required"] else "draft_ready_for_agent"}
            if i == 13:
                expected = {"http_status": 502, "status": "failed", "route": "review_technical_failure"}
        case(id, f"examples/{id}.json", "decisions.request" if family == "request" else family, validity,
             expected=expected, note="Schema-valid incomplete input" if i == 4 else "Illustrative fixture, not live evidence")

    def negative(id, base, change, schema, operation="decisions", http=400, result_status="failed", validity="invalid"):
        value = deepcopy(base)
        change(value)
        path = f"negative/{id}.json"
        write(FIXTURES / path, value)
        case(id, path, schema, validity, operation=operation,
             expected={"http_status": http, "status": result_status,
                       "route": "rejected_invalid_input" if http == 400 else "review_technical_failure"})

    for operation in OPERATIONS:
        for suffix in ("request", "result"):
            case(f"OP-{operation}-{suffix}", f"operations/{operation}/{suffix}.json", f"{operation}.{suffix}",
                 operation=operation, expected={"http_status": 200, "status": "completed", "route": "draft_ready_for_agent"})
    req = fx["FX-01"]
    negative("FX-14-whitespace", req, lambda x: x["ticket"].update(support_ticket_desc=" \t\n"), "decisions.request")
    negative("FX-15-numeric-id", req, lambda x: x["ticket"].update(support_ticket_id=1), "decisions.request")
    negative("FX-16-version", req, lambda x: x.update(schema_version="request.v2"), "decisions.request")
    negative("FX-17-extra-field", req, lambda x: x["ticket"].update(extra="not allowed"), "decisions.request")
    evaluation_req = json.loads((FIXTURES / "operations/summary-evaluation/request.json").read_text())
    negative("FX-18-source-ticket", evaluation_req, lambda x: x["artifact"].update(source_ticket_id="wrong-ticket"),
             "summary-evaluation.request", "summary-evaluation", validity="correlation-invalid")
    for id, key in [("FX-19-request-id", "request_id"), ("FX-20-ticket-id", "support_ticket_id")]:
        negative(id, fx["FX-10"], lambda x, key=key: x.update({key: "wrong-id"}), "summary-evaluation.result", "summary-evaluation", 502, validity="correlation-invalid")
    negative("FX-21-artifact-id", fx["FX-10"], lambda x: x["data"].update(artifact_id="wrong-artifact"),
             "summary-evaluation.result", "summary-evaluation", 502, validity="correlation-invalid")
    negative("FX-22-missing-dimension", fx["FX-10"], lambda x: x["data"]["scores"].pop("accuracy"), "summary-evaluation.result", "summary-evaluation", 502)
    negative("FX-23-score-range", fx["FX-10"], lambda x: x["data"]["scores"].update(accuracy=5), "summary-evaluation.result", "summary-evaluation", 502)
    negative("FX-24-boolean-score", fx["FX-10"], lambda x: x["data"]["scores"].update(accuracy=True), "summary-evaluation.result", "summary-evaluation", 502)
    negative("FX-25-contradictory-verdict", fx["FX-10"], lambda x: x["data"].update(verdict="needs_review"), "summary-evaluation.result", "summary-evaluation", 502)
    negative("FX-28-long-ticket", req, lambda x: x["ticket"].update(support_ticket_desc="x" * (MAX_TICKET_CHARACTERS + 1)), "decisions.request")
    negative("FX-29-artifact-kind", evaluation_req, lambda x: x["artifact"].update(kind="customer_response"),
             "summary-evaluation.request", "summary-evaluation")
    generation_req = json.loads((FIXTURES / "operations/summaries/request.json").read_text())
    negative("FX-30-missing-decision", generation_req, lambda x: x.pop("decision"), "summaries.request", "summaries")
    negative("FX-31-missing-metadata", fx["FX-10"], lambda x: x["data"].pop("judge"), "summary-evaluation.result", "summary-evaluation", 502)
    for id, content in [("FX-26-malformed-json", b'{"schema_version":'), ("FX-27-invalid-utf8", b'{"text":"\xff"}')]:
        path = f"transport/{id}.bin"
        (FIXTURES / path).parent.mkdir(parents=True, exist_ok=True)
        (FIXTURES / path).write_bytes(content)
        case(id, path, None, "invalid-transport", operation="decisions",
             expected={"http_status": 400, "status": "failed", "route": "rejected_invalid_input"})
    scenario_specs = {
        "success": {}, "incomplete": {}, "summary-grade": {}, "response-grade": {},
        "decision-refusal": {"decision": "refusal"}, "decision-timeout": {"decision": "timeout"},
        "judge-timeout": {"summary_evaluation": "timeout"},
        "independent-failures": {"agent_summary": "refusal", "customer_response": "timeout"},
        "malformed-output": {"agent_summary": "malformed-output"},
        "correlation-mismatch": {"agent_summary": "ticket-mismatch"},
        "connection-fault": {"summary_evaluation": "connection-reset"},
        "no-body": {"response_evaluation": "empty-body"},
        "malformed-transport": {"response_evaluation": "malformed-json"},
        "invalid-transport": {"response_evaluation": "invalid-utf8"},
    }
    for scenario, faults in scenario_specs.items():
        request = deepcopy(fx["FX-04"] if scenario == "incomplete" else fx["FX-01"])
        values = deepcopy(data)
        if scenario == "incomplete":
            values[0] = deepcopy(fx["FX-05"]["data"])
            for i, text in [(1, "Customer reports an unresolved problem without identifying it. The issue and order identifier are unknown."),
                            (2, "I'm sorry this is still unresolved. Could you describe the problem and share your order identifier so a support agent can help?")]:
                values[i].update(source_ticket_id="TKT-003", text=text, unknowns=["issue description", "order identifier"])
        if scenario == "summary-grade":
            values[1]["text"] = "Order SN1234 was verified as delivered."
            values[3].update(scores={"accuracy": 0, "coverage": 1, "concision": 4, "uncertainty": 0},
                             critical_flags=["unsupported_verified_status"], verdict="needs_review",
                             rationale="Illustrative mock: delivery verification is absent from the ticket.")
        if scenario == "response-grade":
            values[2] = deepcopy(fx["FX-09"])
            values[4] = deepcopy(fx["FX-11"]["data"])
        stages = {}
        statuses = {}
        results = {}
        reasons = []
        for i, stage in enumerate(STAGES):
            prior = [] if i == 0 else ["decision"] if i < 3 else ["decision", STAGES[i - 2]]
            if any(results[p] is None for p in prior):
                statuses[stage], results[stage] = "skipped", None
                stages[stage] = {"operation": op_names[i], "request": None, "response": None,
                                 "http_status": None, "transport_fault": None, "normalized_result": None}
                continue
            stage_req = deepcopy(request)
            if i:
                stage_req["decision"] = deepcopy(results["decision"])
            if i >= 3:
                stage_req["artifact"] = deepcopy(results[STAGES[i - 2]])
            stage_reasons = []
            if scenario == "incomplete" and i < 3:
                stage_reasons = ["Insufficient information; request clarification."]
            if i >= 3 and values[i]["verdict"] == "needs_review":
                stage_reasons = ["Judge verdict requires review."]
            response = envelope(request, values[i], "needs_review" if stage_reasons and i < 3 else "completed", stage_reasons)
            fault = faults.get(stage)
            normalized = deepcopy(response)
            http = 200
            transport_fault = None
            if fault:
                code = {"refusal": "PROVIDER_REFUSED", "timeout": "PROVIDER_TIMEOUT",
                        "connection-reset": "PROVIDER_UNAVAILABLE"}.get(fault, "INVALID_PROVIDER_OUTPUT")
                normalized = {**envelope(request, None, "refused" if fault == "refusal" else "failed", [code]),
                              "error": {"code": code, "message": {"PROVIDER_REFUSED": "Provider declined this request.",
                                        "PROVIDER_TIMEOUT": "Component timed out.", "PROVIDER_UNAVAILABLE": "Component unavailable.",
                                        "INVALID_PROVIDER_OUTPUT": "Component output does not conform to contract v1."}[code],
                                        "retryable": code in ("PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE")}}
                if fault in ("refusal", "timeout"):
                    response = deepcopy(normalized)
                    http = 422 if fault == "refusal" else 504
                elif fault == "ticket-mismatch":
                    response["support_ticket_id"] = "wrong-ticket"
                elif fault == "malformed-output":
                    response["data"].pop("generator")
                else:
                    response = None
                    transport_fault = fault
                    http = None if fault == "connection-reset" else 200
            stages[stage] = {"operation": op_names[i], "request": stage_req, "response": response,
                             "http_status": http, "transport_fault": transport_fault, "normalized_result": normalized}
            statuses[stage] = normalized["status"]
            results[stage] = normalized["data"]
            reasons.extend(f"{stage}:{reason}" for reason in normalized["review"]["reasons"])
        failures = [s["normalized_result"] for s in stages.values() if s["normalized_result"] and s["normalized_result"]["error"]]
        if failures:
            primary = next((result for result in failures if result["status"] == "failed"), failures[0])
            final = {**deepcopy(primary), "data": {**results, "stage_statuses": statuses, "mode": "mock"},
                     "review": {"required": True, "reasons": reasons}}
        else:
            final = envelope(request, {**results, "stage_statuses": statuses, "mode": "mock"}, "needs_review" if reasons else "completed", reasons)
        pack = {"id": scenario, "evidence_kind": "illustrative_mock", "input": request, "stages": stages,
                "stage_statuses": statuses, "final": final,
                "expected": {"status": final["status"], "http_status": {"PROVIDER_REFUSED": 422, "PROVIDER_TIMEOUT": 504,
                    "PROVIDER_UNAVAILABLE": 503, "INVALID_PROVIDER_OUTPUT": 502}.get(final["error"]["code"], 500) if failures else 200,
                    "route": "review_technical_failure" if failures else "review_required" if reasons else "draft_ready_for_agent"}}
        write(FIXTURES / f"scenarios/{scenario}.json", pack)
        case(f"PACK-{scenario}", f"scenarios/{scenario}.json", None,
             "semantic-review" if reasons and not failures else "valid", expected=pack["expected"])
    checksums = {str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path.read_bytes()).hexdigest()
                 for directory in (SCHEMAS, FIXTURES) for path in sorted(directory.rglob("*")) if path.is_file() and path.name != "manifest.json"}
    write(FIXTURES / "manifest.json", {"schema_version": "fixture-manifest.v1", "contract_revision": REVISION,
          "evidence_kind": "illustrative_mock", "approval_status": "richard-design-approved-consumer-review-pending", "frozen": False,
          "dataset": {"path": "fixtures/tickets/support_ticket_data.csv", "record_count": 30,
                      "sha256": "1b087a71612783140b2de25ce216a2aa58022579937dffca5a2ecd455e1e3b10",
                      "source": "WS1 PR #3 dataset, also present unchanged at PR #5 head 76df79c50390610c24ac54d77d88847bd81e9c5a"},
          "cases": cases, "sha256": checksums})


if __name__ == "__main__":
    main()
