# HQ45: Reusable Git Governance

## Current scope — October 18, 2026

The current authority is [HQ45 — Git Governance Story](https://github.com/decision-inference-research/HQ/issues/45), under HQ48/WS5. Its child [HQ43 — foundation Task](https://github.com/decision-inference-research/HQ/issues/43) covers PR12's policy, schema, procedures, validator and offline tests. Child [HQ44 — deferred pilot Task](https://github.com/decision-inference-research/HQ/issues/44) covers repository workflow/instruction integration, automated pilot and adoption/merge evidence after HQ42 coordination.

HQ43 can be accepted against its own Task criteria after review and merge; HQ45 remains open until both Tasks are accepted. These are management-only items with no classroom milestone or acceptance gate. Earlier single-PR recommendations below are historical and superseded by Richard's explicit Task/Task/Story split. Existing filenames and links are retained for continuity.

## Problem

Work across repositories is harder to scan when branch names are generic or generated names such as `codex/...` persist, and PR titles are inconsistent. The goal is orderly, recognizable collaboration for people and coding agents. No specific incident or broken workflow was reported; this is a consistency improvement.

## Desired outcome

Define one strict Git Governance policy for every repository in the organization, with no per-repository profiles. Prove the policy and its checks in one bounded pilot before a wider enforcement rollout.

## Decisions carried forward

- Use one policy everywhere; do not introduce repository-specific policy profiles.
- Every PR must identify its primary issue in either the PR title or body.
- Branch names do not need an issue ID.
- Branches should be recognizable by a change-type prefix and a short kebab-case topic, for example `docs/git-governance-policy` or `fix/missing-ticket-data`. The issue ID may be included when useful.
- Conventional Commit formatting applies to commit messages. It is not an official Git branch-name standard; the branch pattern is a project convention. See [Git branch](https://git-scm.com/docs/git-branch/) and [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/).
- Keep one primary issue per PR; allow multiple PRs for an issue when needed. Use a non-closing issue reference unless the issue is explicitly complete and the human owner intends to close it.
- Keep HQ01's contract and harness work separate from HQ43.

## Approaches considered — historical

### A. One HQ43 PR: portable policy plus bounded pilot — original recommendation

The PR defines the uniform policy, reusable agent guidance, a configuration/checking contract, and passing/failing examples, then pilots enforcement in `shopnest-poc` after coordination with HQ42. The same policy is intended for every repository, but this PR validates it in only the pilot repository.

This matched HQ43's acceptance criteria before the scope split and keeps the work reviewable in one PR. It also avoids prematurely rolling changes across repositories before the pilot shows what needs adjustment.

### B. Split policy and pilot across two PRs — current delivery structure

The first PR lands the portable standard; a later PR integrates the pilot after HQ42 coordination. Richard subsequently selected this split: HQ43 owns the foundation and HQ44 owns the deferred pilot, under Story HQ45.

### C. Enforce the policy in every repository in this PR

This provides immediate broad adoption but expands beyond the combined Story's bounded pilot. It also couples the PR to repository ownership, CI, and branch-protection differences that have not been inventoried. Treat broad rollout as a follow-up adoption step after the pilot, unless HQ45 is explicitly expanded.

## Recommended scope

Deliver the foundation through HQ43/PR12 and the deferred pilot through HQ44 after HQ42 coordination. Both Tasks roll up to HQ45; the original single-PR recommendation is superseded.

The PR should define and demonstrate:

1. **Branch names:** `<type>/<short-kebab-topic>`, with a small, documented vocabulary aligned with common Conventional Commit types where useful (for example `feat`, `fix`, `docs`, `refactor`, `test`, `ci`, and `chore`). Branch issue IDs are optional. Names such as `codex/<opaque-id>` should be renamed before PR submission if they do not communicate the change type and topic.
2. **Commit messages:** Conventional Commit format, such as `feat(router): add provider selection`.
3. **Pull requests:** an issue reference in the title or body, one primary issue per PR, a focused PR summary, and a clear human review/acceptance step. Avoid auto-closing keywords by default; do not infer issue completion from a merge alone.
4. **Agent workflow:** inspect repository status and existing changes before editing; use a focused branch; preserve unrelated work; check naming and issue linkage before opening a PR; stop for human review rather than merging autonomously.
5. **Deterministic validation:** checks for branch format and issue association, with explicit passing and failing examples. Keep checks limited to rules that can be evaluated reliably from branch and PR metadata.
6. **Reusable distribution:** document a single policy/configuration contract that repositories consume unchanged. Do not add repository-specific exception profiles. The pilot should show how a repository adopts it and how it behaves when a rule fails.

## Pilot boundary and ownership

- HQ44 owns the pilot in `shopnest-poc`, after coordinating with HQ42 and Adam's integration. HQ42 owns the current repository setup, contributor workflow, and minimal CI reconciliation; HQ43 owns the portable standard and validation design.
- Keep the pilot to the governance files and checks required to demonstrate the policy. Do not mix in HQ01 contract/harness changes.
- Do not roll the enforcement changes into every repository in this PR. Wider adoption, organization-wide rulesets, and paid-capability-dependent protections remain a later reviewed step.
- Do not make merge alone close HQ43. Link the issue without an auto-close keyword unless all HQ43 acceptance criteria are complete and the human owner intends to close it.

## Acceptance signals

- A human or agent can choose a valid branch name without an issue ID and can tell its change type and topic from the name.
- A branch named only `codex/<opaque-id>` fails the documented naming check or is renamed before PR submission.
- PR validation passes when the issue ID appears in either title or body, and fails when it appears in neither.
- Examples cover valid and invalid branch names, missing issue references, and issue references that do not accidentally close an issue.
- Under HQ44, the pilot CI reports clear pass/fail results without changing the existing HQ01 contract checks.
- The policy has no repository-specific profile mechanism, and the pilot documents a path for later adoption by other repositories.

## Risks and constraints

- Git itself does not define a branch naming standard; the project must choose and document one.
- A policy can be uniform while enforcement capabilities differ between repositories. This pilot should prove the rule set and reusable checks, not claim that all repositories have already adopted them.
- HQ42 coordination is a dependency for modifying the current `shopnest-poc` instructions and CI.
- The exact distribution mechanism for the reusable validator (shared action/tool versus a versioned template) should be chosen during implementation based on the organization's repository and CI setup, without introducing per-repository policy variants.

## Out of scope

- Immediate installation or enforcement across every repository.
- Repository-specific policy profiles or exceptions.
- Automatic issue closure on PR merge alone.
- Automatic PR merging, force-push policy automation, or organization-wide branch protection rollout.
- Changes to HQ01's contract, fixtures, tests, or harness.
