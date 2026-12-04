# Feature Specification — Replay an observed IPv4 route offline

**Branch** `001-observation-foundation`

**Created** 2026-12-03

**Status** Draft for human review. Implementation begins after approval.

**Input** OpenNV routing observability design review. The project owner selected synthetic IPv4 unicast fixtures for the first increment and deferred exporter selection to qualification.

## User scenarios and testing

### Story 1 · Recover what the observer saw (P1)

During an incident, an operator selects an observation scope and a fixed journal cutoff. They need the paths that observer knew at that point, together with the evidence supporting the answer.

**Independent test.** A completed baseline contains X via peer A and Y via peer B. At offset 11 A withdraws X, at 12 peer C advertises X, and at 13 B withdraws Y. At offset 12 an offline replay returns exactly X via C and Y via B. It reports its scope, cursor, versions and completeness. Replaying through 13 removes Y.

### Story 2 · Distinguish silence from withdrawal (P1)

An incident responder must see when collection stopped and which evidence survived. A collector outage can hide changes in either direction.

**Independent test.** Interrupt a complete feed, start a new baseline and interrupt it again. Previously observed paths remain last-known and stale. In epoch 1, peers A and B each have one path. The interrupted epoch-2 baseline for A is empty. Keep both paths until A completes its empty baseline, then remove only A’s old path. B’s path survives unchanged. A query inside the original gap still reports incomplete history.

### Story 3 · Compare two observation points (P2)

Two observers can legitimately disagree about the same prefix. An operator needs to compare their recorded views at a reproducible cutoff.

**Independent test.** Supply two synthetic sources with overlapping peer addresses and prefixes, then vary the input interleaving while preserving each partition's order and fixed cutoff. The scope-specific state and coverage for each source are identical between runs.

## Functional requirements

| ID | Testable behavior |
| --- | --- |
| FR-001 | An offline consumer accepts a versioned synthetic baseline and event bundle plus a scope and inclusive cursor vector. It produces machine-readable state, evidence and coverage with no network access, privileged sockets, external accounts or service dependencies. |
| FR-002 | A stable observation view comprises tenant, routing domain, source, VRF, reporting router, peer, AFI/SAFI and table stage. Identify each path by view and IPv4 NLRI. Attach the capture session epoch as provenance and reject updates from a superseded epoch. This slice supports IPv4 unicast, pre-policy Adj-RIB-In, and one path per peer/NLRI. Reject unsupported families, Add-Path or unknown scope/schema explicitly. |
| FR-003 | Preserve stable capture identity for delivery retries and canonical stream generation, partition and offset for order. Apply an exact retry once, retain a later distinct observation with identical content, and report conflicting identity or cursor contents as invalid evidence. Include baseline, upsert, withdrawal and lifecycle records in scope replay. |
| FR-004 | Load a complete baseline with scope, versions and applied cursor. Apply events strictly after the baseline and through the inclusive cutoff per partition. Reject incompatible generations, unresolved cursors and corrupted bundles. An initial partial baseline yields incomplete coverage. |
| FR-005 | Track capture loss, session epochs and scoped sync begin/end. Retain last-known state as stale during observation loss. Only a completed replacement baseline reconciles absent paths across epochs for the same stable view. A definite monitored-peer down may withdraw paths only for a supported, explicitly non-graceful session. Unknown restart semantics produce uncertainty. |
| FR-006 | Return typed coverage for complete, incomplete and uncovered results with reason and range where known. Distinguish a complete empty view from missing evidence. Preserve historical gaps after recovery. Assess continuity on the full scoped journal before applying a prefix display filter. |
| FR-007 | Return a manifest with the input bundle digest, source/decoder and reducer versions, scope, cutoff vector and a canonical state digest. Repeating the same request produces the same state digest and coverage. Presentation uses a stable ordering across partitions while preserving each partition's order. |
| FR-008 | Each fixture set contains expected checkpoint states and coverage authored independently of the reducer. Include positive, negative and retry cases. Ship only synthetic data in the public repository. |

## Key entities and edge cases

An **observation** records who saw a mutation and in which routing view. A **partition cursor** locates an immutable journal position. A **baseline** records state and its inclusive applied cursor. A **coverage interval** records what can be established for its scope. An **incident manifest** identifies everything needed to repeat a query.

Check exact-boundary events, repeated deliveries, equal timestamps, overlapping peer identities, interrupted synchronization, generation mismatch, and a target earlier than any available baseline. A query before the first baseline returns uncovered with its reason. Corrupt input yields an explicit failure. Mixed-tenant inputs require an explicit tenant selection and must never leak records into another tenant's answer.

## Success criteria

- SC-001 · Every independently authored checkpoint matches the expected path set and coverage, including the three story examples.
- SC-002 · Three runs of each fixture yield identical state digests, cutoff vectors and coverage, including equivalent interleavings across partitions.
- SC-003 · Every injected observation gap remains visible for its historical interval. Zero implicit withdrawals occur on transport loss or partial resync.
- SC-004 · All acceptance cases run with network access disabled. Unsupported input and corrupt evidence yield distinguishable outcomes.
- SC-005 · An implementation PR maps every requirement and success criterion to executable evidence and passes the three independent reviews.

## Scope and decisions for review

Approve or amend the narrow first slice: offline observed-state replay, exact cursor queries, one synthetic BGP table stage and one path per peer and prefix. Unobserved OSPFv2 areas are reportable as uncovered; LSDB ingestion and OSPF replay require their own spec. Wall-clock lookup, live BMP, active speakers, databases, GUI, packaging for production and forwarding simulation belong to later specifications.

The bootstrap accompanying this spec contains only contributor documentation, licensing and the initialized Spec Kit tooling. The human spec approval must cover this document and the project constitution. Exporter selection and performance targets can wait until their qualification specs.
