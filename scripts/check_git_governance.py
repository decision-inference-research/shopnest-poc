"""Validate one pull request against the shared Git Governance policy."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "docs/governance/git-governance-policy.json"
REFERENCE = re.compile(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#\d+\b")
ANY_ISSUE_REFERENCE = re.compile(r"(?<![A-Za-z0-9_-])(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#\d+\b")
CLOSING_REFERENCE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolv(?:e[sd])?)\s*:?[ \t]+"
    r"(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#\d+\b",
    re.IGNORECASE,
)
BASE_PR_DEPENDENCY = re.compile(r"(?im)^\s*Depends on #\d+\s*$")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def load_policy(path: Path = POLICY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(
    branch: str,
    title: str,
    body: str,
    *,
    current_pr_number: int | None = None,
    current_head_repo: str | None = None,
    open_pull_requests: list[dict[str, Any]] | None = None,
    policy: dict[str, Any] | None = None,
) -> list[str]:
    """Return policy violations for supplied PR data; do not access the network."""
    policy = policy or load_policy()
    errors: list[str] = []
    branch_types = policy["branch_types"]
    branch_type, separator, topic = branch.partition("/")
    if not separator or branch_type not in branch_types or not re.fullmatch(policy["branch_topic_pattern"], topic):
        allowed = ", ".join(branch_types)
        errors.append(f"Invalid branch '{branch}'; use <type>/<lowercase-kebab-topic> with type: {allowed}.")

    title = title or ""
    body = body or ""
    combined = f"{title}\n{body}"
    # A declared base-PR dependency is metadata, not a second primary issue.
    # Keep all other references in the body in the primary-reference count.
    primary_body = BASE_PR_DEPENDENCY.sub("", body)
    primary_text = f"{title}\n{primary_body}"
    references = ANY_ISSUE_REFERENCE.findall(primary_text)
    qualified = REFERENCE.findall(primary_text)
    if len(references) != 1 or len(qualified) != 1:
        errors.append("Pull request must contain exactly one qualified primary issue reference in its title or body.")
    if CLOSING_REFERENCE.search(combined):
        errors.append("Use a non-closing issue reference; closing keywords are forbidden by default.")

    if open_pull_requests is None:
        errors.append("Branch uniqueness is unavailable because the open pull request list was not supplied.")
    elif current_pr_number is None or not current_head_repo:
        errors.append("Branch uniqueness is unavailable because pull request identity is incomplete.")
    else:
        for other in open_pull_requests:
            if (
                not isinstance(other, dict)
                or type(other.get("number")) is not int
                or other.get("number") <= 0
                or not isinstance(other.get("head_repo"), str)
                or not isinstance(other.get("head_ref"), str)
            ):
                errors.append("Branch uniqueness is unavailable because open pull request metadata is incomplete.")
                break
            if other.get("number") == current_pr_number:
                continue
            if other.get("head_repo") == current_head_repo and other.get("head_ref") == branch:
                errors.append(f"Branch '{branch}' is already used by open pull request #{other.get('number')}.")
                break
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", default=os.environ.get("GITHUB_HEAD_REF"))
    parser.add_argument("--title", default=os.environ.get("PR_TITLE"))
    parser.add_argument("--body", default=os.environ.get("PR_BODY"))
    parser.add_argument("--pr-number", type=int, default=os.environ.get("PR_NUMBER"))
    parser.add_argument("--head-repo", default=os.environ.get("PR_HEAD_REPO"))
    parser.add_argument("--open-prs-json", type=Path, default=os.environ.get("OPEN_PRS_JSON"))
    args = parser.parse_args(argv)
    missing = [name for name, value in (("branch", args.branch), ("title", args.title), ("body", args.body), ("PR number", args.pr_number), ("head repository", args.head_repo), ("open PR list", args.open_prs_json)) if value is None]
    if missing:
        print("Governance check unavailable: missing " + ", ".join(missing) + ".", file=sys.stderr)
        return 2
    try:
        open_prs = json.loads(Path(args.open_prs_json).read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
        if (
            not isinstance(open_prs, dict)
            or set(open_prs) != {"complete", "pull_requests"}
            or open_prs.get("complete") is not True
            or not isinstance(open_prs.get("pull_requests"), list)
        ):
            raise ValueError("open PR data must be a complete envelope with a pull_requests array")
        errors = validate(
            args.branch,
            args.title,
            args.body,
            current_pr_number=int(args.pr_number),
            current_head_repo=args.head_repo,
            open_pull_requests=open_prs["pull_requests"],
        )
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"Governance check unavailable: cannot read pull request metadata ({error}).", file=sys.stderr)
        return 2
    if errors:
        for error in errors:
            print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print("PASS: branch and pull request metadata follow Git Governance.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
