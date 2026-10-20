# Git Governance

This is the canonical Git workflow policy for decision-inference-research repositories. Repositories and supported coding harnesses follow the same rules. A repository may configure how it runs the shared checks, but it must not replace, weaken, or locally override this policy.

## Branches

Use `<type>/<short-kebab-topic>` for every branch that will back a pull request. Allowed types are `feat`, `fix`, `docs`, `refactor`, `test`, `ci`, and `chore`. The topic must be lowercase kebab-case and describe the change. Branch names do not need an issue ID. A branch may back only one pull request; use a new branch for another PR, including another PR for the same issue.

Examples: `feat/provider-selection`, `docs/git-governance`.

`codex/opaque-id`, `feature/`, and `Fix/repair-order` fail the policy because they omit an allowed type/topic or do not use the required form.

## Commits

Format authored commit messages as Conventional Commits: `<type>(optional-scope): <description>`. Use the same type vocabulary as branches where it applies. This is a commit-message convention; Git does not define a semantic branch-name standard.

## Pull requests and issue association

Every PR must have exactly one primary qualified issue reference in its title or body, such as `Refs decision-inference-research/HQ#43`. A branch does not need an issue ID. Multiple PRs may reference the same issue when work is staged; each PR must use a distinct branch.

Use a non-closing reference by default. Do not use GitHub closing keywords unless the human issue owner has explicitly designated that issue complete and intends this PR to close it. A merge alone does not prove that all planned PRs for an issue are complete.

Declare a base-PR dependency in the PR body with `Depends on #<PR number>`. This identifies the base PR and is separate from the primary issue reference. A dependent PR stays draft or otherwise marked not ready until its base is merged. Review and merge remain human decisions; coding agents do not bypass review or merge autonomously.

## Merge and completion

Use squash merge as the uniform default. The issue owner explicitly completes or closes the issue after all planned work is accepted. Do not automate issue closure from a PR merge.

## Policy changes and exceptions

There are no repository-specific policy profiles or local overrides. A repository that cannot meet a rule must not silently weaken it. Record the conflict and request a change to this canonical policy; an approved policy change applies to every adopting repository. Keep any temporary exception decision documented with its approver, reason, affected rule, and review date, and do not encode it as a local configuration override.

## Deterministic checks

The validator checks branch format, exactly one primary issue reference across the PR title and body, branch uniqueness among open PRs, and forbidden closing keywords. Its open-PR input is a closed JSON object with exactly `complete: true` and a `pull_requests` array. An explicitly complete empty array is valid; missing or false completeness, malformed input, and partial or unavailable data return unavailable and never pass. `complete: true` is a trusted caller attestation: the validator cannot verify that collection is complete. The CI adapter must fetch every API page before setting it and must report collection errors as unavailable or failed. If other required context or access is unavailable, report the check as unavailable or failed; never report it as a pass. Do not call external issue APIs to validate whether a referenced issue exists.

## Agent procedure

This procedure applies to Codex, Claude Code, Cursor, and other supported coding harnesses:

1. Inspect repository status and existing changes before editing. Preserve unrelated user work.
2. Create or use a branch that follows this policy and is dedicated to one PR.
3. Write Conventional Commit messages for authored commits.
4. Before opening a PR, confirm its branch format, unique branch, single primary issue reference, and any declared base dependency.
5. Ask a human to review and merge. Keep issue completion with the human issue owner.
6. If a policy conflict or validation context is unclear, surface it for human resolution rather than inventing a repository-specific exception.

Harness-specific instruction files may point to this procedure, but they must not redefine its rules.

## Adoption and maintenance

Use `git-governance-policy.json` as the machine-readable policy contract and validate it against `git-governance-policy.schema.json`. Pilot checks and examples live beside this specification. A repository adopting the policy wires the validator into its PR workflow with read-only metadata access and uses an immutable revision when calling a shared workflow across repositories. For private GitHub repositories, maintainers must enable the required reusable-workflow access. Updating this policy, schema, validator, and examples is a coordinated change; wider rollout requires a separately reviewed adoption decision.
