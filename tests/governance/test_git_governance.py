import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("check_git_governance", ROOT / "scripts/check_git_governance.py")
if SPEC is None or SPEC.loader is None:
    raise ImportError("could not load scripts/check_git_governance.py")
GOVERNANCE = module_from_spec(SPEC)
SPEC.loader.exec_module(GOVERNANCE)
POLICY_PATH = GOVERNANCE.POLICY_PATH
load_policy = GOVERNANCE.load_policy
main = GOVERNANCE.main
check = GOVERNANCE.validate


def validate(branch, title, body, **kwargs):
    defaults = {
        "current_pr_number": 101,
        "current_head_repo": "decision-inference-research/shopnest-poc",
        "open_pull_requests": [],
    }
    return check(branch, title, body, **(defaults | kwargs))


def json_equal(left, right):
    """Compare JSON values, keeping booleans distinct from numbers."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(json_equal(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(json_equal(a, b) for a, b in zip(left, right))
    return type(left) is type(right) and left == right


def conforms_to_schema(value, schema):
    """Apply the JSON Schema keywords used by the checked-in policy schema."""
    if "type" in schema:
        expected = {"object": dict, "array": list}.get(schema["type"])
        if expected is None or not isinstance(value, expected):
            return False
    if "const" in schema and not json_equal(value, schema["const"]):
        return False
    if "enum" in schema and not any(json_equal(value, item) for item in schema["enum"]):
        return False
    if isinstance(value, dict):
        if any(name not in value for name in schema.get("required", [])):
            return False
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and any(name not in properties for name in value):
            return False
        return all(
            name not in properties or conforms_to_schema(item, properties[name])
            for name, item in value.items()
        )
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            return False
        if schema.get("uniqueItems") and any(
            json_equal(item, earlier)
            for index, item in enumerate(value)
            for earlier in value[:index]
        ):
            return False
        return all(conforms_to_schema(item, schema["items"]) for item in value) if "items" in schema else True
    return True


def test_policy_matches_closed_schema_and_has_no_repository_override_fields():
    policy = load_policy()
    schema = json.loads((POLICY_PATH.parent / "git-governance-policy.schema.json").read_text(encoding="utf-8"))
    assert conforms_to_schema(policy, schema)
    invalid_policies = []
    invalid = json.loads(json.dumps(policy))
    invalid["primary_issue_reference"]["required"] = False
    invalid_policies.append(invalid)
    invalid = json.loads(json.dumps(policy))
    invalid["stacked_pull_requests"]["dependency_required"] = False
    invalid_policies.append(invalid)
    invalid = json.loads(json.dumps(policy))
    del invalid["primary_issue_reference"]["locations"]
    invalid_policies.append(invalid)
    invalid = json.loads(json.dumps(policy))
    invalid["stacked_pull_requests"]["unexpected"] = True
    invalid_policies.append(invalid)
    invalid = json.loads(json.dumps(policy))
    invalid["branch_per_pull_request"] = 1
    invalid_policies.append(invalid)
    assert all(not conforms_to_schema(candidate, schema) for candidate in invalid_policies)
    assert "repositories" not in policy
    assert policy["policy_exceptions"]["repository_overrides"] is False


@pytest.mark.parametrize("example_name", ["valid-metadata.json", "invalid-metadata.json"])
def test_documented_metadata_examples_match_validator(example_name):
    example = json.loads((POLICY_PATH.parent / "examples" / example_name).read_text(encoding="utf-8"))
    pr = example["pull_request"]
    errors = validate(pr["branch"], pr["title"], pr["body"])
    assert ("pass" if not errors else "fail") == example["expected"]


def test_multiple_pull_requests_for_one_issue_example_uses_distinct_branches():
    example = json.loads((POLICY_PATH.parent / "examples" / "multiple-prs-one-issue.json").read_text(encoding="utf-8"))
    branches = [pr["branch"] for pr in example["pull_requests"]]
    assert len(branches) == len(set(branches))
    for index, pr in enumerate(example["pull_requests"], start=1):
        others = [
            {"number": other_index, "head_repo": "decision-inference-research/shopnest-poc", "head_ref": other["branch"]}
            for other_index, other in enumerate(example["pull_requests"], start=1)
            if other_index != index
        ]
        assert not validate(
            pr["branch"], pr["title"], pr["body"], current_pr_number=index,
            open_pull_requests=others,
        )


@pytest.mark.parametrize(
    "branch",
    [
        "feat/add-policy-schema",
        "fix/invalid-reference-message",
        "docs/governance-guide",
        "refactor/check-name",
        "test/pull-request-metadata",
        "ci/workflow-check",
        "chore/update-guidance",
    ],
)
def test_accepts_type_prefixed_kebab_case_branch(branch):
    assert validate(branch, "HQ43: Add governance", "Refs decision-inference-research/HQ#43") == []


@pytest.mark.parametrize("branch", ["codex/opaque-id", "feat/", "feat/Bad-Topic", "unknown/change"])
def test_rejects_branch_outside_policy(branch):
    errors = validate(branch, "HQ43: Add governance", "Refs decision-inference-research/HQ#43")
    assert any("branch" in error.lower() for error in errors)


@pytest.mark.parametrize(
    ("title", "body"),
    [
        ("HQ43: Add governance", "Refs decision-inference-research/HQ#43"),
        ("HQ43: Add governance", "Refs another-org/other-repo#17"),
    ],
)
def test_accepts_primary_issue_reference_in_title_or_body(title, body):
    assert validate("docs/add-governance", title, body) == []


def test_accepts_declared_base_pr_dependency_alongside_primary_issue_reference():
    assert validate(
        "docs/add-governance",
        "HQ43: Add governance",
        "Refs decision-inference-research/HQ#43\nDepends on #11",
    ) == []


def test_accepts_title_only_primary_issue_reference_with_empty_body():
    assert validate("docs/add-governance", "Refs decision-inference-research/HQ#43", "") == []


@pytest.mark.parametrize(
    ("title", "body"),
    [
        ("Add governance", "No issue link"),
        ("HQ43: Add governance", "Refs decision-inference-research/HQ#43 and #17"),
        ("HQ43: Add governance", "Closes decision-inference-research/HQ#43"),
    ],
)
def test_rejects_missing_ambiguous_or_closing_issue_references(title, body):
    assert validate("docs/add-governance", title, body)


def test_rejects_branch_already_used_by_another_open_pull_request():
    other_prs = [{"number": 12, "head_repo": "decision-inference-research/shopnest-poc", "head_ref": "docs/add-governance"}]
    errors = validate(
        "docs/add-governance",
        "HQ43: Add governance",
        "Refs decision-inference-research/HQ#43",
        current_pr_number=13,
        current_head_repo="decision-inference-research/shopnest-poc",
        open_pull_requests=other_prs,
    )
    assert any("already used" in error for error in errors)


def test_allows_current_pull_request_and_same_branch_name_from_another_fork():
    other_prs = [
        {"number": 13, "head_repo": "decision-inference-research/shopnest-poc", "head_ref": "docs/add-governance"},
        {"number": 12, "head_repo": "contributor/shopnest-poc", "head_ref": "docs/add-governance"},
    ]
    assert validate(
        "docs/add-governance",
        "HQ43: Add governance",
        "Refs decision-inference-research/HQ#43",
        current_pr_number=13,
        current_head_repo="decision-inference-research/shopnest-poc",
        open_pull_requests=other_prs,
    ) == []


def test_reports_missing_pull_request_identity_when_uniqueness_data_is_supplied():
    errors = validate(
        "docs/add-governance",
        "HQ43: Add governance",
        "Refs decision-inference-research/HQ#43",
        current_pr_number=None,
        open_pull_requests=[],
    )
    assert any("pull request identity" in error for error in errors)


def test_reports_incomplete_open_pull_request_metadata_instead_of_passing_uniqueness():
    errors = validate(
        "docs/add-governance",
        "HQ43: Add governance",
        "Refs decision-inference-research/HQ#43",
        open_pull_requests=[{"number": 12, "head_ref": "docs/add-governance"}],
    )
    assert any("metadata is incomplete" in error for error in errors)


def test_rejects_boolean_open_pull_request_number_even_when_it_matches_current_pr():
    errors = validate(
        "docs/add-governance",
        "HQ43: Add governance",
        "Refs decision-inference-research/HQ#43",
        current_pr_number=1,
        current_head_repo="decision-inference-research/shopnest-poc",
        open_pull_requests=[{
            "number": True,
            "head_repo": "decision-inference-research/shopnest-poc",
            "head_ref": "docs/add-governance",
        }],
    )
    assert any("metadata is incomplete" in error for error in errors)


def test_cli_passes_when_metadata_and_open_pr_list_are_available(capsys):
    open_prs = POLICY_PATH.parents[2] / "tests/governance/open-prs-empty.json"
    result = main([
        "--branch", "docs/git-governance",
        "--title", "HQ43: Document governance",
        "--body", "Refs decision-inference-research/HQ#43",
        "--pr-number", "101",
        "--head-repo", "decision-inference-research/shopnest-poc",
        "--open-prs-json", str(open_prs),
    ])
    assert result == 0
    assert "PASS:" in capsys.readouterr().out


def test_cli_reports_unavailable_when_required_context_is_missing(capsys):
    result = main(["--branch", "docs/git-governance", "--title", "HQ43: Document governance", "--body", ""])
    assert result == 2
    assert "unavailable" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("contents", "filename"),
    [
        ("{", "malformed-open-prs.json"),
        ('{"pull_requests": []}', "non-array-open-prs.json"),
    ],
)
def test_cli_reports_unavailable_when_open_pr_json_is_invalid(capsys, contents, filename):
    open_prs = ROOT / "tests/governance" / f".{uuid4().hex}-{filename}"
    open_prs.write_text(contents, encoding="utf-8")
    try:
        result = main([
            "--branch", "docs/git-governance",
            "--title", "HQ43: Document governance",
            "--body", "Refs decision-inference-research/HQ#43",
            "--pr-number", "101",
            "--head-repo", "decision-inference-research/shopnest-poc",
            "--open-prs-json", str(open_prs),
        ])
    finally:
        open_prs.unlink()
    assert result == 2
    assert "unavailable" in capsys.readouterr().err


def test_cli_reports_unavailable_when_open_pr_input_is_missing(capsys):
    missing_open_prs = ROOT / "tests/governance" / f".{uuid4().hex}-missing-open-prs.json"
    result = main([
        "--branch", "docs/git-governance",
        "--title", "HQ43: Document governance",
        "--body", "Refs decision-inference-research/HQ#43",
        "--pr-number", "101",
        "--head-repo", "decision-inference-research/shopnest-poc",
        "--open-prs-json", str(missing_open_prs),
    ])
    assert result == 2
    assert "unavailable" in capsys.readouterr().err
