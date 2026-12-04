# Spec 002 — Disposable BGP churn lab

Draft for human review. The lab exercises real eBGP sessions with synthetic IPv4 unicast prefixes. The Spec 001 replay command continues to work with networking disabled.

## User scenarios

1. A contributor starts an opt-in Docker Compose environment on a supported Linux Docker engine. Containerlab creates point-to-point links between an observer and two FRRouting peers with private ASNs. The runner can identify the peers, their baseline prefixes and established sessions.
2. The contributor announces a documentation prefix from peer A, adds a path via B, withdraws A's path and restores the baseline. At each checkpoint the test plan states exactly which peers should advertise each prefix and verifies the observer's actual BGP tables. Changes are bounded, reversible and confined to named lab routers.
3. After teardown, the runner verifies that the lab's routers, links and isolated runtime have been removed. Rerunning the scenario starts from a known baseline.

## Requirements and acceptance

- LAB-01. Ship a Compose entry point, pinned images, a containerlab topology, complete FRR sample configurations, prerequisites and runnable deploy, verify, churn, restore and teardown instructions.
- LAB-02. Use synthetic documentation ranges and private ASNs. Limit protocol peers to the private topology. Publish no routing ports, attach no physical interfaces and require no production credentials or external routing targets.
- LAB-03. Prefer a disposable nested Docker engine for containerlab. Keep privileged execution opt-in on a dedicated lab host; disclose the privilege boundary. The offline consumer never receives the engine socket or lab privileges.
- LAB-04. Bound convergence polling by a timeout. Fail with diagnostics on a missing session or incorrect per-peer path. Demonstrate announce, overlapping paths, withdrawal and restoration with real FRR observations, independently of any replay fixture.
- LAB-05. Provide repeatable test plans with expected observations, cleanup after interruption and a second run. Distinguish FRR RIB evidence from a passive pre-policy BMP capture. This stage qualifies the test network only.

The lab adds no production deployment, live replay importer, BMP exporter certification or OSPF adjacency. Submit a separate spec before adding such collection.
