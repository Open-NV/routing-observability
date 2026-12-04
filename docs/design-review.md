# Architecture review

The design can support incident reconstruction if every answer carries the observation point, the state boundary and evidence of coverage. Keep capture, journal, current state, history and snapshot/archive independently recoverable. Start by proving a reducer against known observations. A topology diagram, database benchmark or successful BMP session cannot establish replay correctness.

## Decisions that affect correctness

| Design concern | Proposed resolution and acceptance evidence |
| --- | --- |
| The guide defines per-partition order and later assumes recorded cross-source ingestion order. | Keep a cursor vector per incident. For later time lookup, define T against a persisted durable-append clock and resolve a contiguous prefix per partition. Specify clock regression, late arrivals and resolved-versus-pending watermarks before exposing wall-clock queries. A stable merge order is for presentation. Verify repeated resolution against an immutable manifest. |
| Reconnection and route withdrawal have different meanings. | Partition lifecycle markers with the state they affect. Distinguish collector loss, explicit peer-down, graceful restart and scoped baseline completion. Compare expected state before, during and after a disrupted baseline. |
| History database independence leaves checkpoint and metadata ownership open. | Specify five ports for history, live state, snapshots, archives and metadata. Require atomic state-plus-cursor and fenced ownership. Prove restore while writes continue and manifest-last publication after interruption. Test each history profile independently with a named transactional metadata implementation. |
| Route visibility depends on the exporter. | Qualify vendor, software, family, VRF, table stage, Add-Path, restart behavior and baseline semantics against reference outputs. Preserve observer identity. Show uncovered when an OSPF area lacks an approved read-only source. |
| Deployment scope can change through inventory membership. | Compile versioned intent into immutable target membership and artifacts. Bind independent safety evidence to the plan. Validate fail-closed activation, expiry, drift, restart and rollback on pinned versions. A successful development PR cannot activate a router. |
| Archives and hot history may overlap or disagree. | Check continuity before display filtering, verify identities across overlap, expose independent durable/visible/archive/applied watermarks, and report gaps explicitly. Test lag, corruption, ambiguous commits and expiry at a fixed cutoff. |
| Public APIs and raw routing evidence cross tenant boundaries. | Define identity mapping, authorize every query, scope continuation tokens and replay jobs, and define raw-data access and retention before introducing a shared service. Use synthetic fixtures throughout public CI. |

## Proposed delivery sequence

| Increment | Scope and exit evidence |
| --- | --- |
| 001 · Offline foundation | Synthetic IPv4 unicast fixtures, scoped baseline and mutation replay, historical gaps, exact cursor boundaries and reproducibility. |
| Safety and collection qualification | Apply the design guide's SAFE-01 through SAFE-12 as applicable in a versioned public safety specification. Strict passive BMP plus qualified read-only OSPFv2 or explicit missing coverage. Verify the absence of active speakers and forwarding paths, isolated management and replay, fail-closed startup, drift containment and release evidence before any live use. Active BGP/BGP-LS requires independently verified two-sided rejection. Active OSPF needs its own profile and qualification. |
| Durable capture and state | Compare spool and broker durability, partition ownership and recovery under outage. Validate baseline/live ordering, spool exhaustion and source-specific resynchronization. Kafka is proposed; JetStream requires equivalent evidence. |
| Backend and historical replay | PostgreSQL-only and ClickHouse-only history conformance. Prove stable pagination, independent state, archived replay, checkpoint integrity, schema upgrades and equivalent replay hashes at fixed cutoffs. |
| OpenNV integration and operations | Coordinate public schemas and API versions with opennv-contracts; compose versioned services in opennv-deploy. Keep optional Nautobot intent separate from core replay. Add bounded query authorization, observability, restore drills and measured capacity per profile. |
| Topology and explanation | Validate OSPFv2 LSDB aging, refreshes, flushes and area coverage before deriving historical SPF/ECMP. Preserve the distinction between observed RIB, inferred paths and measured forwarding. |

## Questions for the spec owner

1. For incident time T, should a late arrival be visible only after durable append, with source time available as a separate analytical view? The proposed fixture milestone accepts exact cursor vectors so this can be decided independently.
2. Which OpenNV tenant/domain and source IDs should become the public cross-repository contract, and which component owns authorization and historical identity mapping?
3. At qualification, which exporter/version and table stages matter first? Which read-only OSPFv2 source, areas and independent reference data can demonstrate coverage? Should an area stay uncovered whenever passive export is unavailable?
4. What are the baseline size, sustained and reconvergence-burst event rates, outage budget, indexed/archive retention and p95 incident replay time? These determine when each backend can be called supported.
5. Which broker, checkpoint store, object store and transactional metadata service should the first deployment profile qualify? Which deployment authority supplies isolation and independent watchdog evidence?

The owner selected synthetic IPv4 unicast fixtures first, with exporter selection at qualification, and an OpenNV-controlled identity for the three review attestations. Other entries above remain proposals. The source architecture guide includes deployment-specific context and is kept outside this public repository.
