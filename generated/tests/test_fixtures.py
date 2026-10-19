import pytest
from generated.fixtures.mock_pack import FIXTURE_PACK_V1, FIXTURE_PACK_JSON_V1
import json
from pathlib import Path


def test_fixture_pack_metadata():
    assert "meta" in FIXTURE_PACK_V1
    assert FIXTURE_PACK_V1["meta"]["pack_version"] == "1.0.0"
    assert FIXTURE_PACK_V1["meta"]["schema_version"] == "mock_pack.v1"
    assert FIXTURE_PACK_V1["meta"]["publication_status"] == "human_reviewed_pre_walkthrough"
    assert FIXTURE_PACK_V1["meta"]["classroom_pack"] is True
    assert len(FIXTURE_PACK_V1["fixtures"]) == 8
    assert len(FIXTURE_PACK_V1["injected_failures"]) == 2
    assert "fixture_set" in FIXTURE_PACK_V1["meta"]
    assert "source_reference" in FIXTURE_PACK_V1["meta"]
    assert FIXTURE_PACK_JSON_V1
    # The pack should also be published as a versioned JSON artifact in the fixtures package
    import importlib
    mp = importlib.import_module("generated.fixtures.mock_pack")
    json_file = Path(mp.__file__).resolve().parent / "mock_pack.v1.json"
    assert json_file.exists()
    # ensure the published JSON matches the in-memory dict
    assert json.loads(json_file.read_text(encoding="utf-8")) == FIXTURE_PACK_V1


def test_referential_id_and_schema_alignment():
    for f in FIXTURE_PACK_V1["fixtures"]:
        ticket = f["ticket"]
        decision = f["decision"]

        assert ticket["schema_version"] == "ticket.v1"
        assert decision["schema_version"] == "decision.v1"

        if "positive_summary" in f:
            pos_sum = f["positive_summary"]
            neg_sum = f["negative_summary"]
            pos_res = f["positive_response"]
            neg_res = f["negative_response"]

            assert pos_sum["schema_version"] == "generation.v1"
            assert neg_sum["schema_version"] == "generation.v1"
            assert pos_res["schema_version"] == "generation.v1"
            assert neg_res["schema_version"] == "generation.v1"

            assert pos_sum["kind"] == "agent_summary"
            assert neg_sum["kind"] == "agent_summary"
            assert pos_res["kind"] == "customer_response"
            assert neg_res["kind"] == "customer_response"

            assert pos_sum["generator"]
            assert neg_sum["generator"]
            assert pos_res["generator"]
            assert neg_res["generator"]

            tkt_id = ticket["support_ticket_id"]
            assert pos_sum["source_ticket_id"] == tkt_id
            assert neg_sum["source_ticket_id"] == tkt_id
            assert pos_res["source_ticket_id"] == tkt_id
            assert neg_res["source_ticket_id"] == tkt_id

        if "generation" in f:
            gen = f["generation"]
            assert gen["schema_version"] == "generation.v1"
            assert gen["kind"] == "agent_summary"
            assert gen["generator"]
            assert gen["prompt_version"]


def test_decision_enum_and_routing_matrix():
    # Contract-aware checks: decision fields must be non-empty strings following token pattern.
    import re
    token_re = re.compile(r"^[A-Za-z0-9_\-]+$")

    # Prefer canonical enums from contracts/v1 when available; otherwise fall back to token pattern checks.
    # locate contracts/v1 relative to repo root
    schema_dir = None
    p = Path(__file__).resolve()
    for parent in p.parents:
        candidate = parent / "contracts" / "v1"
        if candidate.exists():
            schema_dir = candidate
            break

    decision_enum = None
    if schema_dir is not None:
        try:
            decision_schema = json.loads((schema_dir / "decision.schema.json").read_text(encoding="utf-8"))
            decision_enum = decision_schema.get("properties", {}).get("issue_type", {}).get("enum")
        except Exception:
            decision_enum = None

    for f in FIXTURE_PACK_V1["fixtures"]:
        decision = f["decision"]
        if decision_enum:
            assert decision["issue_type"] in decision_enum
        else:
            assert isinstance(decision["issue_type"], str) and token_re.match(decision["issue_type"]) is not None

        if decision_enum:
            # customer_intent and next_action often are controlled vocab; keep pattern fallback
            assert isinstance(decision["customer_intent"], str)
            assert isinstance(decision["next_action"], str)
        else:
            assert isinstance(decision["customer_intent"], str) and token_re.match(decision["customer_intent"]) is not None
            assert isinstance(decision["next_action"], str) and token_re.match(decision["next_action"]) is not None

        # Incomplete records must set needs_clarification True
        if f["expected_outcome"]["validity"] == "valid_incomplete":
            assert decision["needs_clarification"] is True
        if f["id"] == "FX-INVALID-SCHEMA":
            assert not isinstance(f["ticket"]["support_ticket_desc"], str)


def test_evaluation_verdicts_and_statuses_are_contract_aligned():
    for f in FIXTURE_PACK_V1["fixtures"]:
        if "expected_evaluation" not in f:
            continue

        summary_eval = f["expected_evaluation"]["summary"]
        response_eval = f["expected_evaluation"]["response"]

        for target in (summary_eval, response_eval):
            if "positive" in target:
                pos = target["positive"]
                assert pos["verdict"] == "pass"
                assert pos.get("execution_status") == "completed"
            if "negative" in target:
                neg = target["negative"]
                assert neg["verdict"] == "needs_review"
                # evaluation execution may have completed; the verdict signals review requirement
                assert "execution_status" in neg
                assert len(neg["critical_flags"]) > 0


def test_response_and_summary_bad_cases_are_reviewed():
    for f in FIXTURE_PACK_V1["fixtures"]:
        if "expected_evaluation" not in f:
            continue
        if "positive" not in f["expected_evaluation"]["summary"]:
            continue

        eval_summary = f["expected_evaluation"]["summary"]
        eval_response = f["expected_evaluation"]["response"]

        for section in (eval_summary, eval_response):
            neg = section["negative"]
            assert neg["verdict"] == "needs_review"
            assert "execution_status" in neg
            assert len(neg["critical_flags"]) > 0

        assert eval_summary["positive"]["execution_status"] == "completed"
        assert eval_summary["positive"]["verdict"] == "pass"
        assert eval_response["positive"]["execution_status"] == "completed"
        assert eval_response["positive"]["verdict"] == "pass"


def test_injected_failures_are_result_v1_envelopes():
    for failure in FIXTURE_PACK_V1["injected_failures"]:
        assert failure["schema_version"] == "result.v1"
        assert failure["status"] == "failed"
        assert failure["data"] is None
        assert failure.get("correlation_id")
        assert failure.get("timestamp")
        assert failure["error"].get("schema_version") == "error.v1"
        # canonical error codes per HQ27
        assert failure["error"]["code"] in {"PROVIDER_TIMEOUT", "INVALID_PROVIDER_OUTPUT"}
        assert failure["error"]["message"]
        assert "review" in failure
        assert failure["review"]["required"] is True


def test_full_acceptance_matrix_coverage():
    expected_ids = {
        "FX-01-NORMAL",
        "FX-02-OVERLOADED",
        "FX-03-SHORTHAND",
        "FX-04-INCOMPLETE",
        "FX-05-CONTRADICTORY",
        "FX-06-MULTI_ISSUE",
        "FX-INVALID-SCHEMA",
        "FX-INCOMPLETE-VALID",
    }
    actual_ids = {f["id"] for f in FIXTURE_PACK_V1["fixtures"]}
    assert actual_ids == expected_ids

    valid_routes = {"summary_and_response", "needs_clarification", "reject_before_judge", "route_to_review"}
    assert {f["expected_outcome"]["route"] for f in FIXTURE_PACK_V1["fixtures"]} <= valid_routes


def test_hq27_schema_conformance():
    """Validate fixtures and injected failures against HQ27 schemas in contracts/v1.

    Skips if `jsonschema` is not installed or schemas are missing.
    """
    try:
        import jsonschema
        from jsonschema import validate, RefResolver
    except Exception:
        pytest.skip("jsonschema not available; skipping HQ27 schema conformance checks")

    # locate contracts/v1 relative to repo root
    p = Path(__file__).resolve()
    schema_dir = None
    for parent in p.parents:
        candidate = parent / "contracts" / "v1"
        if candidate.exists():
            schema_dir = candidate
            break
    if schema_dir is None:
        pytest.skip("contracts/v1 schema directory not found; skipping HQ27 schema conformance checks")

    def _load(name: str):
        fp = schema_dir / name
        if not fp.exists():
            pytest.skip(f"Schema {name} not found; skipping")
        return json.loads(fp.read_text(encoding="utf-8"))

    ticket_schema = _load("ticket.schema.json")
    decision_schema = _load("decision.schema.json")
    generation_schema = _load("generation.schema.json")
    evaluation_schema = _load("evaluation.schema.json")
    result_schema = _load("result.schema.json")

    resolver = RefResolver(base_uri=f"file://{schema_dir}/", referrer=None)

    for f in FIXTURE_PACK_V1["fixtures"]:
        try:
            validate(instance=f["ticket"], schema=ticket_schema, resolver=resolver)
        except jsonschema.ValidationError as e:
            pytest.fail(f"Ticket schema invalid for {f['id']}: {e.message}")

        try:
            validate(instance=f["decision"], schema=decision_schema, resolver=resolver)
        except jsonschema.ValidationError as e:
            pytest.fail(f"Decision schema invalid for {f['id']}: {e.message}")

        for key in ("positive_summary", "negative_summary", "positive_response", "negative_response"):
            if key in f:
                try:
                    validate(instance=f[key], schema=generation_schema, resolver=resolver)
                except jsonschema.ValidationError as e:
                    pytest.fail(f"Generation artifact {key} invalid for {f['id']}: {e.message}")

        if "expected_evaluation" in f:
            try:
                validate(instance=f["expected_evaluation"], schema=evaluation_schema, resolver=resolver)
            except jsonschema.ValidationError as e:
                pytest.fail(f"Evaluation invalid for {f['id']}: {e.message}")

        # Construct and validate a simple per-stage `result.v1` envelope for the declared workflow.
        # This exercises the pack's declared route and ensures per-stage envelopes can validate
        # against the canonical `result.schema.json` when available.
        try:
            # ingest stage
            ingest_result = {
                "schema_version": "result.v1",
                "request_id": f"req-{f['id']}-ingest",
                "support_ticket_id": f["ticket"]["support_ticket_id"],
                "status": "completed",
                "correlation_id": f"corr-{f['id']}-ingest",
                "timestamp": "2026-10-19T00:00:00Z",
                "data": {"stage": "ingest", "ticket": f["ticket"]},
                "error": None,
                "review": {"required": False}
            }
            validate(instance=ingest_result, schema=result_schema, resolver=resolver)

            # decision stage
            decision_result = {
                "schema_version": "result.v1",
                "request_id": f"req-{f['id']}-decision",
                "support_ticket_id": f["ticket"]["support_ticket_id"],
                "status": "completed",
                "correlation_id": f"corr-{f['id']}-decision",
                "timestamp": "2026-10-19T00:00:01Z",
                "data": {"stage": "decision", "decision": f["decision"]},
                "error": None,
                "review": {"required": False}
            }
            validate(instance=decision_result, schema=result_schema, resolver=resolver)

            # generation stage(s): validate any provided generation artifacts
            for key in ("positive_summary", "negative_summary", "positive_response", "negative_response"):
                if key in f:
                    gen_res = {
                        "schema_version": "result.v1",
                        "request_id": f"req-{f['id']}-{key}",
                        "support_ticket_id": f["ticket"]["support_ticket_id"],
                        "status": "completed",
                        "correlation_id": f"corr-{f['id']}-{key}",
                        "timestamp": "2026-10-19T00:00:02Z",
                        "data": {"stage": "generation", "artifact": f[key]},
                        "error": None,
                        "review": {"required": False}
                    }
                    validate(instance=gen_res, schema=result_schema, resolver=resolver)

            # final evaluation aggregate: use the declared expected_evaluation
            if "expected_evaluation" in f:
                eval_res = f["expected_evaluation"]
                # validate the evaluation structure itself
                validate(instance=eval_res, schema=evaluation_schema, resolver=resolver)
        except jsonschema.ValidationError as e:
            pytest.fail(f"Workflow envelope invalid for {f['id']}: {e.message}")

    for failure in FIXTURE_PACK_V1.get("injected_failures", []):
        try:
            validate(instance=failure, schema=result_schema, resolver=resolver)
        except jsonschema.ValidationError as e:
            pytest.fail(f"Injected failure invalid for {failure.get('request_id')}: {e.message}")