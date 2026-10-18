---
title: "Git Governance Pilot - Plan"
type: feat
date: "2026-10-18"
origin: "docs/brainstorms/hq43-git-governance.md"
artifact_contract: "ce-unified-plan/v1"
artifact_readiness: implementation-ready
product_contract_source: ce-plan-bootstrap
execution: code
---

# Git Governance Pilot - Plan

## Current scope — October 18, 2026

The current authority is [HQ45 — Git Governance Story](https://github.com/decision-inference-research/HQ/issues/45), under HQ48/WS5. Its child [HQ43 — foundation Task](https://github.com/decision-inference-research/HQ/issues/43) covers PR12's policy, schema, procedures, validator and offline tests. Child [HQ44 — deferred pilot Task](https://github.com/decision-inference-research/HQ/issues/44) covers repository workflow/instruction integration, automated pilot and adoption/merge evidence after HQ42 coordination.

HQ43 can be accepted against its own Task criteria after review and merge; HQ45 remains open until both Tasks are accepted. These are management-only items with no classroom milestone or acceptance gate. Earlier single-PR recommendations below are historical and superseded by Richard's explicit Task/Task/Story split. Existing filenames and links are retained for continuity.

## Goal Capsule

**Objective:** Contributors can name work consistently and reviewers can trace every pull request to its primary issue.

**Means:** Define one portable governance contract, validate it deterministically in the `shopnest-poc` pilot, and defer pilot integration until HQ42's owner confirms its integration is ready (KTD1–KTD4).

**Authority:** HQ45 owns the combined Story; HQ43 owns foundation Task acceptance and HQ44 owns deferred pilot acceptance. Those issue scopes and the accepted decisions in `docs/brainstorms/hq43-git-governance.md` govern product scope. HQ42 owns the current repository's setup and workflow integration; its explicit blocked state takes precedence over the pilot timing. Preserve unrelated working-tree changes and HQ01 contract work.

**Stop conditions:** Do not edit pilot instructions or CI while HQ42 remains blocked or before its owner confirms coordination. Do not roll enforcement to another repository, alter branch protection, merge, or close an issue as part of this plan.

**Execution profile:** Two independently tracked Tasks under HQ45: HQ43/PR12 for the foundation (U1–U2), and HQ44 for the gated pilot/evidence (U3–U4). Uniform rules are intended for every repository.

**Tail ownership:** This plan defines code and verification only. The caller owns review, commit, push, and PR creation.

---

## Product Contract

### Summary

HQ45 establishes a single, strict Git Governance policy through HQ43 and validates it in one repository through HQ44. The policy makes branches recognizable, links each PR to one primary issue, and keeps review and issue completion under human control.

### Problem Frame

Branch names and PR titles are inconsistent, including generated names that do not communicate the work. No specific production incident was reported. HQ43 is a consistency and traceability improvement. The current pilot repository also has a separate HQ42 integration in progress, so its existing workflow ownership must be respected.

### Actors

- A1. Contributors, including coding agents, create branches, commits, and PRs under the policy.
- A2. Reviewers and issue owners verify the PR's primary issue, review the change, and decide when work is complete.
- A3. Repository maintainers adopt the same policy and configure its deterministic checks.

### Requirements

#### Uniform policy and names

- R1. Publish one strict policy for all repositories with no per-repository profiles or exceptions mechanism.
- R2. Require branch names to use a recognizable change-type prefix and short kebab-case topic; branch names do not require an issue ID.
- R3. Require Conventional Commit formatting for authored commit messages.
- R4. Require exactly one primary issue reference in every PR title or body; multiple PRs may reference the same issue.
- R5. Require a distinct branch for each PR and permit stacked PRs only when their dependency is explicit and the dependent PR is marked draft or otherwise not ready until its base is merged.

#### Validation and human control

- R6. Provide deterministic pilot validation for branch naming and PR issue association, with actionable pass/fail output and documented examples.
- R7. Treat merge strategy as one uniform policy choice and document the pilot's selected strategy; do not configure merge controls across the organization.
- R8. Keep issue completion explicit and human-controlled; merging a PR must not close an issue by default.
- R9. Require human review before merge and prohibit agent guidance from bypassing review or merging autonomously.
- R10. Integrate the pilot only after HQ42's owner confirms Adam's work is integrated and coordinates the shared instruction/CI changes.
- R11. Keep HQ01 contract/harness files and checks unchanged.

### Flows

- F1. Contributor starts work: selects a type-prefixed topic branch without needing an issue ID; authored commits follow Conventional Commits.
- F2. Contributor opens a PR: selects one primary issue, adds a non-closing reference in title or body, declares any stacked dependency, and requests human review.
- F3. Pilot validation: checks the branch and PR metadata, reports pass/fail clearly, and does not claim enforcement when the workflow is skipped or unavailable.
- F4. Completion: human reviewer approves and merges; issue owner explicitly closes the issue when its work is complete.
- F5. Pilot integration: HQ42 owner confirms readiness; governance changes are coordinated with existing repo instructions and CI, then validated in this repo only.

### Acceptance Examples

- AE1. Given `docs/git-governance-policy`, branch validation passes without an issue ID.
- AE2. Given `codex/opaque-id`, branch validation fails with a message identifying the expected type/topic form.
- AE3. Given a valid branch and an issue reference in the PR title or body, PR metadata validation passes.
- AE4. Given no issue reference in either PR title or body, validation fails; a non-closing reference is accepted and does not request automatic issue closure.
- AE5. Given two PRs for the same issue, both pass when each has its own branch and a primary issue reference.
- AE6. Given a dependent PR, it passes policy review only when its dependency is explicit and it remains draft/not-ready until the base is merged.
- AE7. Given a skipped or unavailable CI check, the result is reported as unavailable/skipped and is not represented as a passing enforcement check.
- AE8. Given a merged PR, the issue remains open unless its human owner explicitly completes it.
- AE9. Given HQ42 remains blocked or the owner has not confirmed readiness, pilot instruction and workflow files are not changed.

### Scope Boundaries

**In scope:** One portable policy, a documented config/validation contract, deterministic branch and PR metadata checks, passing and failing examples, one pilot in `shopnest-poc` after HQ42 coordination, and agent guidance that preserves human review and issue ownership.

**Out of scope:** Broad rollout; repository-specific profiles; organization rulesets or branch protection changes; paid-capability changes; issue-closing automation; autonomous merge; edits to HQ01's harness, tests, or CI; and implementation of HQ42's repository setup work.

### Dependencies

- HQ42 issue 42 is open and marked blocked while awaiting Adam's workstream integration. Its owner must confirm the integration and coordinate the pilot's shared instruction/CI surface before implementation touches those files.
- HQ45 issue 45 owns Story acceptance. HQ43 issue 43 owns policy/schema/validator acceptance; HQ44 issue 44 owns the bounded repository pilot and evidence, without duplicating or replacing HQ42.
- GitHub Actions reusable workflow access may require repository configuration when referenced across private repositories; pilot adoption cannot imply that future repositories have already enabled access.

---

## Planning Contract

### Key Technical Decisions

- KTD1. Use a single canonical policy and schema with no repository-specific profiles (session-settled: user-directed — chosen over per-repository profiles: the user wants one strict policy applied everywhere).
- KTD2. Require the primary issue reference in each PR title or body, while leaving branch issue IDs optional (session-settled: user-directed — chosen over mandatory branch IDs: the user wants flexible branch names and PR-level traceability).
- KTD3. Pilot the uniform policy in `shopnest-poc` under HQ44, gated on HQ42 owner coordination; do not claim multi-repository adoption (session-settled: user-approved — chosen over immediate all-repository enforcement: the user selected a one-repository pilot; the later scope split assigns it to HQ44 under HQ45).
- KTD4. Store the policy and deterministic checks as separate, additive governance artifacts; do not modify the existing HQ01 contract workflow. HQ42 owns repository setup/instructions and must coordinate any overlapping files.
- KTD5. Use `<type>/<short-kebab-topic>` branches from a finite common vocabulary; reject opaque generated names at PR validation. Assumption: vocabulary is `feat`, `fix`, `docs`, `refactor`, `test`, `ci`, and `chore`; add another type only if the documented governance acceptance requires it.
- KTD6. Apply Conventional Commits to authored commit messages. Do not assume the format determines branch naming; Git and Conventional Commits specify different concerns.
- KTD7. Allow multiple PRs per issue but require a unique branch per PR. Stacked PRs must state their base dependency and remain draft/not-ready until the base is merged.
- KTD8. Choose squash merge as the uniform default because it leaves one change commit per PR; document that this pilot cannot enforce the setting across other repositories. Assumption: if the governance owner identifies a repository constraint that makes this unsuitable, retain the policy contract but defer that platform setting for reviewed resolution rather than adding a per-repository profile.
- KTD9. Use plain, non-closing issue references by default and leave issue completion to the human owner. Do not add auto-close keywords or merge-driven issue closure.
- KTD10. Keep workflow checks read-only and deterministic. If a check is skipped, unavailable, or cannot inspect PR metadata, report that state and do not present it as passed enforcement.
- KTD11. Use a reusable GitHub Actions workflow for the pilot if repository access permits; pin cross-repository references to an immutable commit SHA. If private-repository access cannot be configured within the authorized pilot scope, use the same validator contract in a local pilot workflow and record reusable-workflow access as a future adoption prerequisite. Assumption: this avoids widening the governance Tasks into organization settings work.

### Assumptions

- HQ42 is still blocked at plan creation; its owner has not yet confirmed Adam's integration. This is an execution gate, not permission to bypass coordination.
- A branch type vocabulary aligned with common commit types is acceptable; the brainstorm recommended type-prefixed names but did not settle the exact vocabulary.
- Squash merge is the uniform default, subject to the documented feasibility check in KTD8.
- The pilot targets GitHub because HQ43 and HQ42 are GitHub Issues and the repo uses GitHub Actions.
- A reusable workflow is preferred for adoption, but a local workflow may be used for the pilot if private workflow access blocks the shared-call path.

### Open Questions

- Deferred (non-blocking): Which organization-owned repository will host the long-term reusable workflow, and what private-repository access settings will its maintainers allow? The one-repo pilot can use the policy contract without settling organization-wide distribution.
- Deferred (non-blocking): Which additional repositories adopt the policy after the pilot? Each adoption is a separately reviewed follow-up.

### High-Level Technical Design

```mermaid
flowchart LR
  Policy[Canonical policy and config contract] --> Validator[Read-only deterministic validator]
  Validator --> Pilot[shopnest-poc pilot workflow]
  Pilot --> Result[Pass, fail, skipped, or unavailable]
  HQ42[HQ42 owner readiness and coordination] -->|gate| Pilot
  Result --> Human[Human review and issue completion]
  Human -->|no automatic close or merge| Issue[Primary issue]
```

---

## Implementation Units

### U1. [HQ43 Task] Define the portable governance contract

**Goal:** Establish the single policy and validator inputs used by the pilot.

**Requirements:** R1–R5, R7–R9.

**Dependencies:** None.

**Files:** `docs/governance/git-governance.md`, `docs/governance/git-governance.schema.json`, `docs/governance/examples/`.

**Approach:**
1. Document branch, commit, PR, stacked dependency, merge, review, and completion rules by reference to their owning requirements/KTDs.
2. Define one schema for the policy's machine-readable values; do not include per-repository override fields.
3. Include concrete valid and invalid examples for branch names and primary issue references.

**Patterns to follow:** Preserve concise, reviewable repository documentation; keep normative policy in one canonical document.

**Test scenarios:**
- Schema validation rejects an unknown policy key and any repository-profile/override field.
- Examples accept type-prefixed kebab-case topics and reject empty topics, invalid type tokens, and opaque `codex/<id>` names.
- Issue-reference examples accept a single qualified primary issue reference without a closing keyword and reject absent or ambiguous primary references.
- Policy examples permit two distinct branches for two PRs linked to one issue and reject branch reuse across PRs.

**Verification:** Policy, schema, and examples express the same rules; no repository-specific policy profile can be represented.

### U2. [HQ43 Task] Implement deterministic metadata validation

**Goal:** Validate branch names and PR-to-issue association with stable actionable results.

**Requirements:** R2, R4, R5, R6, R10.

**Dependencies:** U1.

**Files:** `scripts/check_git_governance.py`, `tests/governance/test_git_governance.py`.

**Approach:**
1. Read branch name and PR title/body from explicit inputs supplied by the workflow.
2. Validate branch syntax and semantic type/topic form separately.
3. Require exactly one primary issue association in the title or body; recognize qualified GitHub issue references without calling GitHub APIs.
4. Return nonzero for invalid metadata and distinct, truthful output for missing inputs or unavailable event context.

**Patterns to follow:** Follow existing repository script and pytest conventions; keep checks isolated from HQ01 contract tooling.

**Test scenarios:**
- Valid branch and issue reference in title pass; issue reference in body alone also passes.
- Missing issue reference, invalid branch, malformed reference, or multiple primary references fail with a specific diagnostic.
- Multiple PRs sharing one issue pass when branch names differ; a reused branch is rejected by the policy example/check contract where event data can establish it.
- Missing PR event fields return an unavailable/error result rather than a false pass.

**Verification:** Validator behavior is covered by focused deterministic tests and emits the same result for the same inputs.

### U3. [HQ44 Task] Add the gated one-repository pilot

**Goal:** Wire the governance validator into the `shopnest-poc` PR workflow without changing HQ01 checks.

**Requirements:** R6, R9–R11.

**Dependencies:** U1, U2, and explicit HQ42 owner confirmation that Adam's integration is complete and the shared files are ready for coordinated edits.

**Files:** `.github/workflows/git-governance.yml`, `.github/workflows/` (only if HQ42 coordination requires an additive integration), `.github/` (only agent guidance files explicitly agreed with the HQ42 owner).

**Approach:**
1. Confirm readiness and inspect the integrated HQ42 instructions/workflow before choosing exact integration files.
2. Add a least-privilege PR workflow that passes event metadata to the validator and reports skipped/unavailable states truthfully.
3. Keep `.github/workflows/contracts.yml` and HQ01 contract files untouched.
4. Document the pilot's adoption and access prerequisites without changing organization-wide settings.

**Execution note:** Do not begin this unit while HQ42 remains blocked or before its owner coordinates overlapping edits.

**Patterns to follow:** Additive GitHub Actions workflow with minimal permissions; mirror existing repository CI conventions without editing its HQ01 workflow.

**Test scenarios:**
- Pull request with valid branch and title/body issue reference reports success.
- Invalid branch or missing issue reference fails the governance job with an actionable message.
- Workflow event without required PR metadata reports failure/unavailable and does not pass silently.
- Governance workflow changes do not alter the HQ01 contract workflow's behavior or files.
- Before HQ42 readiness confirmation, no pilot instruction or workflow changes are made.

**Verification:** The pilot workflow runs only the governance validation for PR metadata; existing HQ01 contract validation remains unchanged.

### U4. [HQ44 Task] Document pilot evidence and adoption boundary

**Goal:** Record what the pilot proves and what later repositories must configure to adopt the same policy.

**Requirements:** R1, R6–R11.

**Dependencies:** U3.

**Files:** `docs/governance/git-governance-pilot.md`.

**Approach:**
1. Record passing and failing cases, CI behavior, and known unavailable/skipped conditions.
2. Explain reuse of the same policy/config contract and any workflow access prerequisite.
3. State that other repositories, rulesets, and paid capabilities are not included or proven by this pilot.

**Test expectation:** none -- this unit records verified pilot behavior and adoption notes rather than adding runtime behavior.

**Verification:** A maintainer can reproduce the pilot examples and distinguish validated behavior from future adoption work.

---

## Verification Contract

- `uv run --locked --extra dev pytest -q -p no:cacheprovider` — run the repository's existing test suite, including governance validator coverage.
- Validate the policy schema and documented examples with the new governance tests.
- Review the diff to confirm `.github/workflows/contracts.yml`, HQ01 harness files, and unrelated staged/untracked work are unchanged and excluded.
- Confirm pilot results report skipped/unavailable conditions honestly and no check claims broad enforcement.
- Confirm no closing keyword or merge automation was added.

## Story Definition of Done — HQ45

- The policy is uniform and has no repository-specific profile mechanism.
- Each PR requires one primary issue reference in its title or body, while branches remain issue-ID optional.
- Branch, commit, PR, stacked dependency, merge, review, and issue completion rules have deterministic examples and actionable validation.
- One pilot in `shopnest-poc` passes its verification scenarios after HQ42 owner readiness and coordination.
- HQ01's contract workflow and harness are unchanged.
- No all-repository rollout, organization rulesets, auto-closure, or autonomous merging is included.
- HQ43/PR12 is reviewed, merged and accepted for U1–U2; HQ44 is separately reviewed, merged and accepted for U3–U4. Only then is HQ45 complete. HQ44 deferral does not keep HQ43 incomplete against the former Story scope.

## Appendix

### Sources & Research

- HQ45 Story: https://github.com/decision-inference-research/HQ/issues/45
- HQ43 foundation Task: https://github.com/decision-inference-research/HQ/issues/43
- HQ44 deferred pilot Task: https://github.com/decision-inference-research/HQ/issues/44
- HQ42 issue 42: https://github.com/decision-inference-research/HQ/issues/42
- Local brainstorm: `docs/brainstorms/hq43-git-governance.md`
- Git branch operations: https://git-scm.com/docs/git-branch/
- Git reference format: https://git-scm.com/docs/git-check-ref-format
- Conventional Commits 1.0.0: https://www.conventionalcommits.org/en/v1.0.0/
- GitHub reusable workflows: https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows
- Reusable workflow access/configuration: https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations
- GitHub linking PRs to issues: https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue
- GitHub Actions contexts: https://docs.github.com/en/actions/reference/workflows-and-actions/contexts

### Research notes

- Existing CI includes `.github/workflows/contracts.yml`, which owns the HQ01 contract baseline and tests. Governance validation must be separate/additive.
- Existing verification uses locked `uv` dependencies and pytest. No repo-local branch/commit/PR naming policy or governance validator was found.
- No relevant durable `docs/solutions` learning corpus or Compound Pack roots were found.
- The local checkout includes staged HQ01 work and user-owned untracked files; they must remain untouched and out of any HQ43 commit.