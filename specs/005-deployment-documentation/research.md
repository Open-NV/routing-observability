# Spec 005 design decisions

## Reuse the existing replay model and UI

The standalone example loads validated portable run documents at startup and
reuses the prototype read endpoints. The existing verifier and history views
already preserve the observed router, cutoff, synchronization coverage and
FRR comparison. Sharing them keeps the single-container experience comparable
with both live backends. A separate UI or embedded database would add another
data path and more behavior to qualify.

The Dockerfile pins the Python base by digest and applies the available
Alpine security fixes at explicit package versions. Build validation should
check the installed versions on both architectures. Update the digest and
review the package pins together when the upstream image incorporates the
patches or Alpine retires a pinned version.

## Keep live capture in the containerlab profiles

The existing profiles already capture and compare controlled BGP and OSPF
changes. Teach both paths in one runbook and use same-capture API comparisons
to check backend parity. Keeping the standalone image focused on saved evidence
avoids the privileged worker and database services in the quickstart.

## Document production inputs as a reference

Split the proposed workload along the browser, API, BMP ingestion and OSPF
polling boundaries. Keep router BMP changes under the network owner's
approval. Use a cluster-internal Service in the reference and a site overlay
for private external exporter access. Scope management egress to OSPF pollers
where the platform supports it. The production adapters, renderer and
reconciliation workflow require their own qualification.
