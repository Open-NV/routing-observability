# Production deployment reference

This guide describes the production target. The lab API currently binds
to a local dashboard profile, and its worker runs disposable jobs. A
production rollout requires separately qualified frontend, API, BMP receiver
and OSPF poller images, durable ingestion, workload identity and tenant access
controls. Treat the configuration examples as integration contracts while
those components are being implemented.

## Workloads and connections

```mermaid
flowchart LR
    Browser -->|HTTPS| UI[Frontend container]
    UI -->|same-origin /api| API[API containers]
    Router[Router BMP exporters] -->|TCP| LB[Private BMP listener address]
    LB --> BMP[BGP BMP receiver containers]
    OSPF[OSPF poller containers] -->|read-only management| Device[Existing OSPF routers]
    BMP --> Journal[Durable journal]
    OSPF --> Journal
    Journal --> Projector[State and history workers]
    Projector --> History[PostgreSQL or ClickHouse history]
    Projector --> Archive[Snapshot and raw evidence storage]
    API --> History
    API --> Archive
```

| Workload | Recommended layout | Required inputs and state |
| --- | --- | --- |
| Frontend | Replicated static web container behind the authenticated HTTPS gateway | Runtime API base path. No router, database or Git controller credentials. |
| API | Replicated service containers on the application network | Authenticated user identity, tenant-scoped authorization, history adapter, checkpoint and artifact access. Use a scoped database account. |
| BGP BMP receiver | Replicated listeners behind one router-reachable private TCP endpoint | Exporter identity, allowed source and families, durable append access and bounded per-stream buffers. Use one current stream owner per exporter scope. |
| OSPF poller | Replicated workers on the management egress path | Read-only endpoint and secret reference per target, collection cadence and area scope, target ownership and durable append access. |
| State and history | Independent consumers of the durable journal | Per-source offsets, rebuildable snapshots, backend credentials and independent watermarks. |

Route `/api` through the authenticated frontend origin to the API Service.
Terminate browser HTTPS at the approved gateway and enforce tenant and
action authorization in the API. Publish BMP through the private TCP
listener independently from HTTP. Use separate workload identities for API,
collectors, storage writers and deploy controllers. Apply default-deny
network policies, then permit the explicit flows in the diagram on the
ports selected by the platform team. [Kubernetes Network Policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/)

Use one supported history backend per deployment. PostgreSQL and ClickHouse
have equivalent lab history and replay behavior. Select a production backend
after schema, retention, throughput, recovery, and failover tests at the
intended volume. Persist authorized raw evidence and snapshots outside the
frontend and collector pods. Publish a checkpoint only after the data and
its manifest are durable. Restore from the checkpoint and resume from its
confirmed cursor. [Architecture review](../design-review.md)

## Kubernetes and OpenShift

- **BMP ingress.** Serve the exporter-facing TCP listener through a private
  `LoadBalancer` Service or approved external TCP load balancer. Spread
  receiver replicas across nodes. Confirm the observed source address and
  the exporter authentication strategy from the real router network. Where
  the implementation supports it, `externalTrafficPolicy: Local` preserves
  the client address at the Service hop. Keep a stable source inventory
  independent of pod IPs and authorize each receiver connection.
  [LoadBalancer source IP behavior](https://kubernetes.io/docs/tutorials/services/source-ip/)
- **OSPF egress.** Give the poller namespace or labeled pods one dedicated
  OpenShift OVN-Kubernetes `EgressIP` when the router management allowlist
  expects a fixed client address. Use at least two eligible nodes. The IP is
  hosted by one node at a time. On reassignment, new sessions must use the
  allowed source again. Where outbound NAT is provided by the platform
  rather than OVN, validate the corresponding gateway's behavior.
  [OpenShift EgressIP assignment and failover](https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/ovn-kubernetes_network_plugin/configuring-egress-ips-ovn)
- **Ownership.** Shard polling by router and instance. Use leases to coordinate
  a current collector for each source and require a generation or fencing
  token at the journal to reject writes from a stale owner. Allow new BMP
  connections to begin a new stream epoch. Mark paths stale through an
  interrupted stream and restore coverage per peer after End-of-RIB.
  [Kubernetes Leases](https://kubernetes.io/docs/concepts/architecture/leases/) · [Client-go fencing caveat](https://pkg.go.dev/k8s.io/client-go/tools/leaderelection#pkg-overview) · [BMP lifecycle](https://www.rfc-editor.org/rfc/rfc7854.html#section-3.3)
- **Network resources.** The [Service and EgressIP examples](../examples/production/networking.yaml)
  use documentation-only addresses and placeholder labels. Replace those
  with site-approved values. The base BMP Service is cluster-internal. A
  site overlay can expose a private TCP listener using the platform's
  internal load balancer configuration and explicit exporter source
  restrictions. Verify an authorized router can connect and a source
  outside the allowlist cannot. Egress traffic and advertised ingress
  addresses are separate contracts.

A production read-only OSPF agent polls an existing router's management
service. A raw OSPF adjacency is a separate protocol deployment with its
own interface, routing and safety qualification. Use the passive collection
profile as the initial production scope. [OSPF transport](https://www.rfc-editor.org/rfc/rfc2328.html#section-4.3) · [Routing safety requirements](../design-review.md)

## Rollout and qualification

1. Provision the journal, history database, artifact storage, service
   accounts and secret references. Verify backup and restore on a disposable
   target using the same adapter and supported versions.
2. Deploy the frontend and API. Verify authentication, tenant isolation,
   denied requests, readiness and replay from a known fixture. Check that
   API, history and archive watermarks are visible independently.
3. Stagger collector replicas and test source connectivity before enabling
   a live router. Onboard one BMP exporter and one read-only OSPF management
   endpoint from a controlled lab or canary domain. [Agent configuration](../configuration.md)
4. Compare BMP pre-policy IPv4 routes with the router's received routes and
   compare OSPF samples with independent LSDB, adjacency and SPF output.
   Confirm unsupported scope stays uncovered. Test read-only authorization
   and verify that collectors send no routing updates or hellos.
5. Kill a BMP receiver, interrupt its replacement dump, then recover. Verify
   source identity survives and the gap remains queryable. Kill an OSPF
   poller and the egress host separately. Check that the replacement uses the
   approved egress source, reject stale-owner writes, and mark missed samples.
6. Measure convergence, dropped data, catch-up latency, export capacity,
   query latency and backup restore against local objectives before expansion.
   Record platform versions, CNI, images, source families, table stages and
   recovery evidence with the rollout revision.

Roll back through the approved configuration revision. Quiesce the affected
source, confirm owner fencing and saved data, and use the router-specific
rollback in the [BGP](../agents/bgp.md) or [OSPF](../agents/ospf.md) runbook.
