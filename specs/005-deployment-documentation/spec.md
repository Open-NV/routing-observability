# Spec 005 — Deployment documentation and standalone replay example

**Status** Draft for review

## User scenarios

- A contributor can build one Docker image, start it on loopback, and
  inspect synthetic BGP and OSPF evidence without starting other containers.
- A contributor can start the optional containerlab worker with either lab
  history backend and capture fresh, independently verifiable evidence.
- An operator can distinguish working lab modes from the production
  architecture and follow the proposed manual or GitOps configuration
  workflow for each collector.

## Acceptance criteria

- DEP-01. The standalone example runs unprivileged with a read-only root
  filesystem. Its BGP and OSPF captures open in the dashboard. Mounting
  approved portable run files read-only adds them on startup. Mutating job
  requests return HTTP 405.
- DEP-02. The lab guide describes both Compose profiles, the live
  containerlab boundary, BGP and OSPF test scenarios, evidence export,
  parity checks and shutdown. Exercise the documented job requests on each
  backend and validate the evidence for both protocols.
- DEP-03. The production guide defines separate frontend, API, BMP and
  OSPF containers, ingress and egress, ownership, security and failover
  tests. BGP and OSPF procedures document manual configuration and
  verification. The frontend config export and GitOps workflows identify
  desired, reviewed, applied and verified revisions. Network examples
  use a cluster-internal BMP Service and deployment-specific egress.
- DEP-04. Public docs have a single index, release checklist and security
  reporting path. The standalone image ships the project's license.
  Examples use synthetic lab evidence and documentation-only addresses.

## Scope

Documentation and the executable lab example. The production reference
records the architecture and qualification requirements for future
production workloads.
