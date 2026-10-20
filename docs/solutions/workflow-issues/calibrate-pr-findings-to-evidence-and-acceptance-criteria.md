---
title: Calibrate PR findings to evidence and acceptance criteria
date: 2026-10-20
category: workflow-issues
module: PR review decision-making
problem_type: workflow_issue
component: development_workflow
severity: medium
applies_when:
  - A synthetic input reproduces a possible behavior gap
  - A reviewer must decide whether a confirmed behavior blocks merge
  - Acceptance criteria, shared contracts, or prior feedback may set the gate
tags:
  - code-review
  - evidence-calibration
  - acceptance-criteria
  - merge-decision
---

# Calibrate PR findings to evidence and acceptance criteria

## Context

While reviewing [PR #4](https://github.com/decision-inference-research/shopnest-poc/pull/4) against [HQ issue #29](https://github.com/decision-inference-research/HQ/issues/29), a constructed burn-and-fire ticket exposed a safety-summary behavior gap. A focused check against the reviewed PR head reproduced the behavior: a summary could mention the fire without triggering the injury-specific omission check. The wording was synthetic; neither the review nor the available fixture established that this case occurred in the ticket data.

The same review identified a separate artifact-ID collision for distinct values allowed by the shared contract. That finding was grounded in the identifier construction and contract, so its validity did not depend on a fixture demonstrating a real collision. The review process needed to distinguish whether a behavior was reproducible from whether it violated a merge gate.

The summary prompt says to mention “every safety or injury concern,” which covers a reported burn. The unresolved judgment was whether full coverage for this unrepresented ticket shape should block this pass; neither the synthetic example nor the prompt established that the shape occurred in the evaluated data.

## Guidance

Assess each finding in four steps:

1. **Reproduce the behavior.** Tie the claim to the current PR head and show the input and observed result. Label constructed inputs as synthetic.
2. **Establish data incidence separately.** Inspect available fixtures or representative data before saying a shape occurs in real tickets. A synthetic reproduction proves the code path, not prevalence.
3. **Ground requirement status.** Identify the acceptance criterion, shared contract, or still-applicable prior review request that the behavior violates. A broad goal can motivate a concern, but an interpretation of that goal should not silently become a new acceptance gate.
4. **Set merge impact.** A confirmed behavior can be a valid finding and still be a follow-up when no explicit gate requires it. A contract defect can be actionable even if no current fixture exercises it. Keep open product, rubric, or approval decisions distinct from code findings.

Describe uncertainty precisely: what the check demonstrated, what data was inspected, what requirement applies, and what remains undecided. Do not dismiss a reproducible defect solely because it is rare, or imply that a synthetic case is observed customer data.

## Why This Matters

Without these distinctions, a review can turn a plausible edge case into an unsupported claim about the dataset or treat an undefined completeness expectation as a settled merge blocker. That creates avoidable back-and-forth and can push authors to expand a heuristic beyond the agreed scope. Conversely, separating merge priority from defect validity preserves real contract issues even when existing examples do not exercise them.

## When to Apply

- Reviewing regexes, heuristics, or other behavior over irregular natural-language inputs.
- Using an invented example to probe a code path.
- Deciding whether a confirmed edge case is required by the ticket, a shared contract, prior feedback, or an external rubric.
- Reviewing a contract-level issue whose triggering values are not present in fixtures.

## Examples

- **Reproducible, but data incidence unproven:** A synthetic burn-and-fire input shows that the summary check can accept a fire mention while omitting the burn. Report that code-path result. Do not claim the ticket corpus contains such a case unless corpus evidence supports it. If a broad criterion such as “every safety or injury concern” applies but its scope for unrepresented ticket shapes is undecided, surface that scope decision instead of assuming the answer or claiming no criterion exists.
- **Contract defect without a corpus example:** If a shared contract allows delimiter-containing identifiers and the ID builder concatenates fields with that delimiter, demonstrate the collision from valid inputs. The contract violation can be actionable without claiming a production collision was observed.
- **Prior review feedback:** Carry a previous request forward only after checking that it remains applicable and unresolved at the current head.
- **Open rubric or approval question:** Report it as an undecided gate, separately from code severity.

## Related

- [PR #4: HQ29 grounded agent summary](https://github.com/decision-inference-research/shopnest-poc/pull/4)
- [HQ issue #29](https://github.com/decision-inference-research/HQ/issues/29)
- [Avoid redundant reviewer fanout during PR review](reduce-redundant-code-review-passes.md)
