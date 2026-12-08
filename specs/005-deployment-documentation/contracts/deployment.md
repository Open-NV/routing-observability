# Deployment interfaces

## Standalone example

- Listen on container port 8080. The documented host mapping binds to loopback.
- Load the bundled captures from `/opt/captures` and optional portable JSON
  recordings from a read-only `/captures` mount. Reject invalid or conflicting
  records before serving history.
- Return `backend: replay-files` and `deploy_enabled: false` from
  `GET /api/health`. Return capture metadata and existing replay results
  from the corresponding read endpoints.
- Return an empty list from `GET /api/jobs` and HTTP 405 from
  `POST /api/jobs`. Startup and replay use a non-root identity and work
  with a read-only root filesystem.

## Live lab and production reference

The [lab guide](../../../docs/deploy/lab.md#experimental-containerlab)
describes the existing typed lab job workflow. Both Compose backends use that
interface. The [production guide](../../../docs/deploy/production.md) describes
the separate production ingress, egress and ownership model. Production
configuration examples are review inputs.
