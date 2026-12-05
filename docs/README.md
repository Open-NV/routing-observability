# OpenNV Routing Observability documentation

OpenNV reconstructs what a router had observed at a specific cutoff. BGP
views track peer routes, origin AS, AS path and observation coverage. OSPF
views show sampled Router-LSA changes and per-area snapshots. The dashboard
offers a churn timeline, event drill-down, prefix investigation and replay.

## Choose a deployment

| Path | Start here | What you can exercise |
| --- | --- | --- |
| Single-container lab | [Standalone replay](deploy/lab.md#single-container-replay) | Dashboard and API against bundled or imported BGP and OSPF recordings |
| Experimental network | [Containerlab](deploy/lab.md#experimental-containerlab) | Live FRR BMP capture, BGP churn, sampled OSPF link-state changes and database parity |
| Production design | [Split deployment](deploy/production.md) | Frontend, API and independent collectors, including platform prerequisites and qualification criteria |

The runnable images in this checkout are lab prototypes. The production
guide describes the target architecture and identifies the components that
require implementation and qualification.

## Configure and operate

- [BGP collector and router exporter](agents/bgp.md)
- [Read-only OSPF collector](agents/ospf.md)
- [Manual configuration and GitOps](configuration.md)
- [Evidence, API, data retention and troubleshooting](operations.md)
- [Open-source release preparation](releasing.md)

## Code and specifications

| Component | Source or contract |
| --- | --- |
| Browser dashboard and local API | [Static dashboard](../prototype/static/index.html), [API](../prototype/server.py) |
| BGP wire decoding and replay | [BMP decoder](../routing_replay/bmp.py), [reducer](../routing_replay/replay.py), [replay contract](../specs/001-observation-foundation/contracts/replay.md) |
| OSPF snapshots and area history | [Lab polling](../prototype/ospf_lab.py), [OSPF view](../prototype/ospf.py) |
| Lab orchestration | [Compose](../compose.prototype.yml), [worker](../prototype/worker.py), [containerlab topology](../lab/topology.clab.yml) |
| Database adapters and artifacts | [PostgreSQL and ClickHouse](../prototype/store.py), [timed evidence](../prototype/evidence.py), [BMP artifact contract](../specs/003-passive-bmp-replay/contracts/artifact.md) |
| Architecture and tests | [Design review](design-review.md), [prototype specification](../specs/004-observability-prototype/spec.md), [deployment documentation spec](../specs/005-deployment-documentation/spec.md), [test suite](../tests/) |

BGP records preserve the observer, peer, VRF, family, table stage, generation
and per-peer offset. OSPF snapshots preserve the observer and area. The
current view follows the saved observation cutoff. It carries coverage so
that capture gaps, sampled history and an empty observed table are distinct.
