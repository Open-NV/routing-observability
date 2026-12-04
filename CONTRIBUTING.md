# Contributing

## Start with a specification

Use GitHub Spec Kit CLI 1.4.7 with Python 3.11+ and the checked-in Codex integration. Install the matching CLI with `uv tool install 'specify-cli==1.4.7'`; verify it with `specify version`. The initialized project already includes the upstream skills and templates. Open it in Codex and invoke `$speckit-specify`, then `$speckit-clarify` for unresolved decisions.

Open a specification PR identifying the story, boundaries, expected failure behavior and independently testable acceptance criteria. The human spec owner reviews the proposed text. Record approval against the Git blob of the spec and any normative references it incorporates, with the approving identity and immutable revision. A changed normative input requires new human approval. A draft, a label added by the author, or an agent-generated comment cannot grant approval.

After approval use `$speckit-plan`, `$speckit-tasks`, `$speckit-analyze` and `$speckit-implement`. Agents perform the plan and task reviews. When using the bundled full-cycle workflow, its plan verdict comes from technical review. Each implementation PR links the approved revision, requirement IDs, tasks, tests and results. Keep fixes within approved scope or open a spec amendment. Use synthetic examples and describe new dependencies, compatibility changes and operational effects.

## Review every code PR

The coordinator runs three independent read-only agent sessions against the same base and head, separately from the writer. Review CI, scripts, fixtures, docs that affect behavior, generated files and dependency updates along with product code.

| Required check | Agent responsibilities |
| --- | --- |
| `review/open-source-hygiene` | Verify contribution and licensing requirements, repeatable setup, changed-behavior tests, documentation, dead code and unused dependencies. Record commands run and coverage gaps. |
| `review/security` | Inspect trust boundaries, parsing, resource limits, credentials, tenant isolation and routing safety. Check pinned dependencies, known advisories and available updates. Report affected versions and remediation. |
| `review/technical` | Trace behavior and tests to approved requirements. Check design choices, event identity, consistency, failure recovery and OpenNV compatibility. Flag unexplained scope changes. |

Each review records role, base/head SHAs, approved specification revision, evidence, findings with locations, and pass or changes-requested. The writer resolves blockers. All three review the new head. Missing test or advisory evidence material to a change blocks a pass. Agents may explicitly record checks inapplicable to a documentation or tooling change and explain why.

## GitHub enforcement

The target review service is an OpenNV-controlled GitHub App or CI identity. It authenticates spec-owner decisions, verifies the approved revision for `spec-approval` and posts the three role checks for the candidate head. Its configuration and credentials must be outside contributor control. It treats changes and PR content as untrusted input. Review workloads have read-only access. Only the coordinator publishes results. The implementation agent enables auto-merge after eligibility checks. No human code approval is required.

Bootstrap state: branch protection requires the four checks and locks main while the trusted publisher is provisioned. Before unlocking, bind the check sources, test stale, missing, spoofed and failing results on a disposable branch, and demonstrate automatic merge only for a passing head. For a spec-only PR the trusted publisher verifies human approval and checks that the diff only changes permitted specification text. A mixed PR, including this bootstrap with upstream scripts, receives the three full code reviews. A deployment is subject to its own environment's change process.

## Verify the skeleton

On the feature branch run:

```sh
specify version
SPECIFY_FEATURE_DIRECTORY=specs/001-observation-foundation \
  .specify/scripts/bash/check-prerequisites.sh --paths-only --json
git diff --check origin/main...HEAD
```

The example selects the bootstrap feature explicitly. For another feature, substitute its spec directory. The path check prints the resolved specification. Run `python3 -m unittest discover -s tests -v` and the network-disabled acceptance command in README.md. Record the exact commands and outcomes on each PR.
