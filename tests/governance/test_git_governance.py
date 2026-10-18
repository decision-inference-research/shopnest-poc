import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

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


def test_policy_matches_closed_schema_and_has_no_repository_override_fields():
    policy = load_policy()
    schema = json.loads((POLICY_PATH.parent / "git-governance-policy.schema.json").read_text(encoding="utf-8"))
    required = set(schema["required"])
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == required == set(policy)
    for name, property_schema in schema["properties"].items():
        if "const" in property_schema:
            assert policy[name] == property_schema["const"]
    assert policy["branch_types"] == schema["properties"]["branch_types"]["items"]["enum"]
    assert set(policy["primary_issue_reference"]) == set(schema["properties"]["primary_issue_reference"]["required"])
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
