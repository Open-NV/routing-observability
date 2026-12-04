# OpenNV Routing Observability Constitution

Proposed version 1.0.0 · 2026-12-03 · awaiting human specification review.

1. **Specify first.** Every code change, including tooling, CI and dependency changes, traces to a documented GitHub Spec Kit specification. Record human approval of the precise specification revision before implementing it. Changes to scope or acceptance criteria return to specification review. The bootstrap PR introduces this policy and the upstream toolkit for that review.
2. **Use pull requests.** Keep the default branch protected. After spec approval, agents plan, break down tasks, implement, test, address findings and merge eligible PRs. The sole human development decision is specification approval. Production change authority is separate.
3. **Require three independent reviewers.** A separate read-only agent reviews the same final commit for each persona in CONTRIBUTING.md. Blocking findings, missing evidence and stale verdicts prevent merge. Changing the commit invalidates all three reviews.
4. **Protect routing and data boundaries.** Strict, passive collection is the default. Require separately approved specifications and qualification evidence for live transport, privileged components or active observers. Replay and tests use isolated identities and synthetic data. Keep tenant and observation scope explicit.
5. **Preserve evidence.** Record immutable event identity, source provenance, ordering, synchronization state and gaps. A result claiming completeness must demonstrate coverage. Label inferred paths. Validate each supported backend against the same behavioral contract.
6. **Earn every dependency.** Include regression tests for changed behavior, inspect dependencies and advisories, remove dead code, and publish only reproducible claims. Document externally observable compatibility changes.

Amend the constitution through a specification PR. Record the effective revision and migration impact when ratified.
