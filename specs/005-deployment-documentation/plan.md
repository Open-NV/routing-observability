# Implementation plan for Spec 005

Branch `005-deployment-documentation` · December 7, 2026 · [Spec 005](spec.md)

## Summary

Deliver a single-container, read-only replay example first, document the two live
containerlab profiles second, and describe the production deployment and
configuration workflow as a reference. Use the existing prototype dashboard,
capture validator and replay endpoints in the standalone example.

## Technical context

- Python 3.11 standard library, existing JavaScript dashboard and digest-pinned
  Docker base image.
- Standalone history uses portable run files loaded during startup. The live lab
  uses the existing PostgreSQL or ClickHouse history store per Compose profile.
- The runnable scope covers the synthetic IPv4 BMP and OSPFv2 Router-LSA lab
  profiles. The production workloads and GitOps renderer are future work.
- Validation uses the offline unit suite, Docker startup and HTTP checks, a
  browser walkthrough and independent FRR evidence from the live lab.

## Constitution check

The standalone proof of concept and its implementation evidence predate spec
approval. Adopt that evidence under the approved spec and review the resulting PR
at its exact base and head. Keep the approved spec and upstream contracts pinned.
Use synthetic recordings, preserve source and coverage in replay, and keep the
standalone example unprivileged and bound to loopback. Privileged Docker runs only
inside the separate experimental lab workflow. Final integration requires
the spec-owner check and three independent reviews from the protected publisher.

## Project structure

| Surface | Location |
| --- | --- |
| Standalone image, adapter and example recordings | `docs/examples/standalone/` |
| Live profile and existing replay UI | `compose.prototype.yml`, `prototype/` |
| Operator and production reference | `docs/deploy/`, `docs/agents/`, `docs/examples/production/` |
| Entry points and regression coverage | `README.md`, `docs/README.md`, `tests/test_standalone.py` |

## Design and verification

- [Design decisions](research.md) document the reuse and deployment boundaries.
- [Data model](data-model.md) describes the standalone view over a portable run.
- [Deployment interface](contracts/deployment.md) identifies the supported
  standalone behavior and the live lab handoff.
- [Validation quickstart](quickstart.md) connects the existing runbooks to the
  acceptance criteria.
- [Tasks](tasks.md) link each deliverable and verification step to its criterion.
