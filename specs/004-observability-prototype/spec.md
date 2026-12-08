# Spec 004 — Routing observability lab prototype

## User Scenarios & Testing

An operator starts either database profile with Docker Compose. From the dashboard they name an observation source, select the FRR IPv4 unicast lab profile and deploy it. The worker configures the disposable observer, runs real BGP churn and saves the BMP capture with FRR reference snapshots. The operator can follow the deployment status and open the completed run.

An operator selects a time range and drills into an activity bucket, a routing event or a point-in-time view. They can see the announced and withdrawn prefixes, peer, next hop and AS path, plus the replayed table and per-peer coverage at the selected cutoff. Restarting the application preserves the saved run.

## Requirements

- P004-01. Compose offers independent PostgreSQL and ClickHouse profiles. Each supports the same run storage, query and replay API. Keep database-specific operations in adapters.
- P004-02. A typed lab configuration deploys via the dashboard and a dedicated worker. Limit changes to the synthetic containerlab observer and predefined churn plans. Keep the web service away from Docker sockets and expose the web port on loopback.
- P004-03. Persist verified capture metadata, the immutable replay journal, receipt times and the FRR comparison. Use observed time to select a cursor vector and retain partition order. Preserve per-peer coverage in replay results.
- P004-04. Present historical activity grouped by time, drill into events and reconstruct per-peer state at a selected time or event. Show acquisition and fixture test status visibly.
- P004-05. Validate both profiles by running live containerlab captures and comparing replay to FRR. Import the same portable capture on both profiles to verify matching replay and history outputs.
- P004-06. Filter BGP churn and replayed paths by peer, origin, or AS path membership. Apply the same filter to chart and event totals. Keep the capture's journal cutoff and coverage intact. Attribute a withdrawal by the preceding covered observation for origin or path queries.

- P004-07. Record Router-LSA snapshots in two independent OSPFv2 areas through read-only FRR observation. Verify each held test change against the observer's FRR SPF routes. Filter link-state changes and past snapshots by observed area. Mark the result as sampled and an absent area as uncovered.

- P004-08. Investigate an exact IPv4 prefix or the recorded prefixes covering an IPv4 address at the selected BGP capture cutoff. Show the observed origin ASN, directly observing router and AS, peer IP and AS, ordered AS path, next hop and prior withdrawal evidence. Link from routing events and replayed routes with the exact capture and sequence.

## Success Criteria

Each profile starts from Compose and completes a deploy request with actual FRR traffic and ten matching peer checkpoints. An identical capture produces the same historical drill-down and replay digests on both databases. The dashboard can move between baseline, overlap and withdrawal as the selected time changes.

## Scope

Lab prototype for fixed synthetic IPv4 topologies. The OSPF view covers sampled Type 1 LSAs from the two-area lab. Agent configuration controls the lab source identity and bounded capture choices. The UI submits an on-demand run. Qualification covers the existing FRR BMP stream and does not establish production scale, credentials management or authorization for external devices.
