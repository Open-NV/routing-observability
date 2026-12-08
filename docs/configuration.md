# Agent configuration and delivery

## Available in the lab

The dashboard deploy form accepts a source label, the built-in BGP or OSPF
profile and a bounded churn cadence. The frontend submits a typed
`POST /api/jobs`. The local API writes a deployment request to the private
lab queue, and the containerlab worker validates and applies the fixed
profile to isolated routers. The job API reports queued, running, complete
or failed. Completion includes the saved FRR comparison.

An equivalent local job can be submitted from the shell after starting the
containerlab Compose profile.

```sh
curl --fail-with-body -H 'Content-Type: application/json' \
  --data '{"label":"BMP churn example","profile":"frr-bmp-ipv4","pace":2}' \
  http://127.0.0.1:8040/api/jobs
```

Use `frr-ospfv2-lsdb` for the OSPF lab. The response supplies an ID for
`GET /api/jobs/ID`. Use port 8041 for the ClickHouse profile. [Lab runbook](deploy/lab.md)

## Production configuration model

This section defines the proposed handoff for a production renderer and
deploy controller. The lab UI supports the local queue workflow. Production
GitOps, human-readable configuration export and manual application use the
same desired-state model once the production components are implemented
and qualified.

Use the [example site configuration](examples/production/site.yaml) as a
review template. It separates BGP listener settings, router-side BMP
export, and OSPF management sources. Choose site-owned IDs, approved
endpoints and secret references. A production platform team owns IP
allocation, service identities and allowed devices. Credentials, tokens and
private captures belong in the site's secret and evidence stores.

| Input | BGP receiver | OSPF poller |
| --- | --- | --- |
| Stable scope | Tenant, domain, source, router ID, VRF, address family, table stage and peer scope | Tenant, domain, source, router ID, instance, VRF, area and LSA types |
| Network direction | Router to private TCP listener | Poller to router management interface |
| Credential reference | Approved exporter identity, transport and journal credentials | Read-only management identity and journal credentials |
| Behavior | Per-exporter connection limit, receive limits, queue limits, per-peer synchronization | Poll cadence, timeout, maximum concurrency, per-target ownership and coverage on a missed poll |
| Evidence | Session epoch, byte/record ordering and End-of-RIB | Observed timestamp, raw LSDB response and phase/area coverage |

## Frontend to GitOps repository

1. In the target UI, an authorized operator chooses a device from the approved
   source inventory and selects **Passive BMP** or **Read-only OSPFv2**. The
   editor accepts structured fields and secret references. The API validates
   schema, scope uniqueness, supported decoder, profile, access and endpoints.
2. Preview the delivery plan. For BMP it contains the receiver declaration,
   the expected exporter inventory and a separate reviewable router snippet
   with inverse commands. For OSPF it contains the polling target, credential
   reference, area/instance scope and readiness queries. The preview records
   defaults and current revision so the operator can review the effective
   configuration.
3. **Propose in Git** creates a change on a branch of the site's allowed
   repository. Store desired state and rendered workloads under an
   environment-scoped directory, for example
   `sites/lab-west/routing-observability/`. Keep stable IDs in the paths and
   files. Commit and review the generated diff, topology assertions and
   rollback. Publish from an integration identity with branch-scoped
   permissions. The application and the Git integration use separate
   credentials.
4. After approval and merge, the authorized controller reconciles the
   rendered Kubernetes configuration. Pin the reconciled Git revision and
   image digests, then check observed health and rollout status. A separate
   network change system or router operator applies the approved BMP router
   snippet after the receiver is ready. Read-only OSPF follows existing
   router adjacencies.
5. Record desired, rendered, applied and verified revisions for each source.
   Compare live received routes or OSPF snapshots with independent router
   output before showing verified coverage. Page the operator if the
   applied revision drifts or an expected source remains uncovered.

Argo CD can reconcile the Kubernetes layer from reviewed Git changes.
Production router changes still follow the network owner's authorization
and change process. Configure the controller to use the approved repo and
paths, resource scope and sync policy. The [reference Argo CD application](examples/production/gitops-application.yaml)
starts with manual sync. Substitute the approved repository, AppProject and
full reviewed commit SHA after its rendered workloads exist. Promote by
reviewing and updating the pinned SHA for the destination environment. Cluster-scoped EgressIP is owned by the
platform administrator through its own deployment path. [Argo CD sync policy](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/)

## Generate and apply manually

Use **Download config** in the target frontend or run the same renderer
outside the frontend. Both delivery routes yield the same effective
configuration for a pinned input and renderer revision. Check the
source against the device inventory, then save the effective receiver or
poller config, any site-specific Kubernetes values and the human-readable
router commands. Run a dry-run or equivalent platform validation of
rendered resources. Inspect the diff, secret references, default policies
and target labels before applying in the approved environment.

For BMP, bring up the receiver and apply
[the exporter procedure](agents/bgp.md#configure-manually) through the
router's network change process. For OSPF, verify
[the read-only query set](agents/ospf.md#configure-a-source-manually) and
enable only the configured polling target. Validate transport, coverage and
journal watermarks. Record the applied revision, deployment identity and
reference evidence so the UI can display the same provenance as a GitOps
deployment.

To roll back, revert the desired revision and reconcile or reapply it
through the same delivery path. Pause the affected source during takeover,
reconcile against the current applied state, and preserve history and
coverage intervals. Reverse the separate BMP router change if needed. See
[the production qualification steps](deploy/production.md#rollout-and-qualification).
