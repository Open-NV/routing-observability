# Spec 003 — Capture and replay the FRR observer’s received routes

**Feature branch** `003-passive-bmp-replay`

**Created** 2026-12-03

**Status** Draft for human review

## User Scenarios & Testing

### 1. Capture a real churn run (P1)

A contributor starts the disposable Spec 002 lab with collection enabled. The FRR observer (`obs`, AS 64512) exports its pre-policy IPv4 unicast Adj-RIB-In to a passive BMP receiver. Peers A and B continue to exchange BGP only with the observer. The contributor can take the resulting evidence off the lab before teardown.

**Independent test.** Start collection with both peers already established. Observe a complete initial table for each peer, then run the five checkpoints below. Confirm both BGP sessions stay established and the observer exports zero prefixes to either peer.

### 2. Compare an offline replay with FRR (P1)

After teardown, an investigator can answer which peer advertised a prefix at each checkpoint and inspect the original evidence for a difference. The comparison covers each peer’s full received table in the default VRF. At every checkpoint A advertises its baseline `192.0.2.0/24` and B advertises its baseline `198.51.100.0/24`. The only additional prefix is `203.0.113.0/24`.

| Checkpoint | Lab action | Peers advertising the additional prefix |
| --- | --- | --- |
| Baseline | Both sessions converge | Neither |
| A announces | Add the prefix on A | A |
| B announces | Add the same prefix on B | A and B |
| A withdraws | Remove it from A | B |
| Restored | Remove it from B | Neither |

**Independent test.** With networking disabled, replay a saved capture through each recorded cutoff. Compare the complete set of prefixes, IPv4 next hop and ordered AS path separately for A and B against the observer’s saved FRR output. A result containing only the selected best path fails the overlap checkpoint.

### 3. Explain a collection gap (P1)

An operator can distinguish a lost BMP connection from a BGP withdrawal. **Independent test.** Disconnect only BMP, change an advertisement while both BGP sessions remain established, then reconnect. Query during the gap, during an interrupted initial dump and after a completed replacement dump. Only the last query can regain complete coverage for the resynchronized peer.

## Requirements

| ID | Acceptance requirement |
| --- | --- |
| BMP-01 | Keep collection opt-in and inside the isolated Compose/containerlab runtime. Only the observer initiates BMP to the lab receiver. The receiver has no BGP adjacency, router configuration access, Docker socket or published host port. Preserve the existing offline and lab entry points. Record exporter, receiver and decoder versions. Qualify the pinned FRR image by demonstrating pre-policy Route Monitoring and initial synchronization for both peers. |
| BMP-02 | Preserve the original ordered BMP v3 stream bytes per connection, including lifecycle messages, with run, exporter and connection identities. Reassemble frames across TCP reads and handle multiple frames in one read. Identify a route observation by its source connection, frame position and route position within the frame. An exact retry of saved input reproduces the same records. Later observations of identical content remain distinct. |
| BMP-03 | From BMP evidence alone, produce a valid Spec 001 v1 bundle and checkpoint requests for the two peer views. Preserve the source, default VRF, router, peer, family, table stage, epochs and per-partition order. Represent announcements, replacements, withdrawals and scoped initial synchronization. Require per-peer IPv4 End-of-RIB evidence before declaring a baseline complete. Trace normalized events and baseline rows back to the raw input. |
| BMP-04 | Hold each churn phase while recording the observer’s original per-peer FRR `received-routes` JSON and a fixed inclusive replay cursor vector. Record how the harness knows the BMP stream reached that phase for each view, starting from its completed baseline and tracking the scripted changes in order. Freeze the vector before issuing the next change. Clock time, a quiet socket or finding a cutoff that matches FRR cannot establish alignment. A bounded timeout yields an unverified checkpoint with the missing evidence identified. |
| BMP-05 | Derive expected routes and attributes independently from the saved FRR output. Use neither snapshots nor expected route sets to generate the bundle or select a matching cutoff. Check FRR against the scenario and replay against FRR. Report each checkpoint and peer, coverage, missing and extra prefixes, and paired expected/actual attribute values for mismatches. Return a failing result for a mismatch, unverified boundary or incomplete evidence. |
| BMP-06 | On transport loss retain last-known paths as stale and record a gap. Start a new observation epoch on reconnect. Only a completed replacement baseline can reconcile absent paths for its own peer. Preserve historical uncertainty across recovery. Diagnose unsupported monitored views or path encodings, malformed or truncated input, integrity failures and exceeded size limits. None can produce a passing qualification for affected evidence. Bound input and output sizes, including the existing Spec 001 document limits. |
| BMP-07 | Export a self-contained artifact before teardown. Its versioned manifest identifies scope, software versions, raw capture, FRR snapshots, checkpoint boundaries, derived bundle, requests and comparison report. Record content digests and verify inputs before comparison. Document how to capture, interrupt, restore, tear down and regenerate results offline without router access, privileges, a container socket or external services. Use only synthetic lab data in public examples. |

## Success Criteria

- **SC-01** Two fresh lab runs each pass all ten peer/checkpoint comparisons with complete coverage and zero prefix or attribute differences.
- **SC-02** After teardown, two offline conversions of the same saved stream and recorded boundaries reproduce identical bundle and request digests. Running the existing Spec 001 replay command returns identical state digests and coverage. The saved FRR snapshots suffice to repeat the comparison.
- **SC-03** In the BMP-only disconnect test, the outage and partial replacement baseline cannot pass as complete. After both peers resynchronize, current replay agrees with FRR and a historical query inside the gap still reports incomplete coverage.
- **SC-04** Alter captured bytes without updating the manifest and verification rejects the artifact. Separately, supply an intact test artifact whose FRR reference differs by one next hop and verify the report identifies the checkpoint, peer, prefix and both values. Remove the boundary evidence from a checkpoint with matching route sets and verify that it cannot pass.

## Assumptions and scope

Qualification covers one FRR 10.7.1 observer, two single-path peers, synthetic IPv4 unicast and the held checkpoints above. It establishes what the observer reported at those boundaries. It makes no claim to recover every intermediate wire update during an arbitrary burst. Production exporters, post-policy or best-path views, Add-Path, other address families, OSPF and persistent storage services are outside this increment. Receiver selection and the concrete synchronization mechanism belong in the implementation plan.

The existing replay contract and lab scenario are recorded in [Spec 001](../001-observation-foundation/spec.md) and [Spec 002](../002-containerlab-churn/spec.md). Protocol and exporter references are [RFC 7854](https://www.rfc-editor.org/rfc/rfc7854.html) and the [FRR 10.7.1 BMP guide](https://github.com/FRRouting/frr/blob/frr-10.7.1/doc/user/bmp.rst).
