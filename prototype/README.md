# Route Observatory prototype

The Compose file starts a browser dashboard, the chosen history database, and
an isolated containerlab worker. It builds the web and lab images and seeds the
pinned nested images during the build. Docker Desktop or a local Linux Docker
engine with Compose v2 is required. The lab worker runs privileged inside
Docker-in-Docker, with no external network interface or host Docker socket.
The web service is unprivileged and binds only to loopback.

## Start a database profile

Run from the repository root.

| History backend | Compose command | Dashboard |
| --- | --- | --- |
| PostgreSQL | `docker compose -f compose.prototype.yml --profile postgres up --build -d --wait` | [127.0.0.1:8040](http://127.0.0.1:8040/) |
| ClickHouse | `docker compose -f compose.prototype.yml --profile clickhouse up --build -d --wait` | [127.0.0.1:8041](http://127.0.0.1:8041/) |

Both profiles can run together. Each has its own worker, queue, evidence volume
and history database. Set `OPENNV_POSTGRES_PORT` or `OPENNV_CLICKHOUSE_PORT` to
choose a different host port. This is a local development stack with lab
credentials and synthetic routing data.

## Deploy and inspect

1. Open **Deploy BGP agent**, name the source and choose the churn cadence.
2. The worker creates two FRR BGP advertisers and an observer. It deploys
   pre-policy IPv4 unicast BMP on the observer, captures real BGP churn and
   verifies the per-peer views against FRR. The source runs for one capture
   and the worker tears down its topology.
3. Open the saved capture. Select a bar or enter a UTC time range, then select
   a routing event's time to replay its cursor. The checkpoint selector offers
   the baseline, overlapping paths, withdrawal and restored state.
4. A verified capture has two announcements and two withdrawals. At
   **Both peers advertise**, `203.0.113.0/24` appears via A and B.
   At **A withdraws**, only B carries it.

Use **Autonomous system** to filter the chart, events and routes for the
selected capture. **Peer AS** matches the immediate BGP neighbor. **Origin AS**
matches the last ASN in a recorded AS sequence. **Anywhere in AS path**
matches any ASN in that sequence. For path and origin filters, withdrawals
are attributed to the preceding path only when that path was known with
complete coverage. Filters keep the underlying replay cutoff, digest and
capture coverage intact and record the selected ASN and match mode in the replay manifest.

The timeline uses collector receipt time. Events received in the same read can
share a timestamp. Event and checkpoint selection use the exact journal
sequence, and time selection includes all events received through that time.
Historical views are scoped to the selected capture. Basic history and replay
work the same way on both profiles. The prototype stores each verified run as
one immutable database record and uses the existing replay reducer, with an
8 MiB cap per stored run and a bounded queue. The existing offline gap replay
remains available through the [BMP lab runbook](../lab/README.md).

## Investigate a BGP prefix

Select a BGP capture and a replay checkpoint. Search for an exact IPv4 CIDR
or enter an IPv4 address to show all recorded covering routes, most specific
first. Prefix links in **Routing events** and **Replayed routes** open the
investigation at the linked event or replay cutoff. The URL preserves the
capture, prefix and sequence. The investigation and replay share that cutoff.
Prefix results include every peer view at the chosen capture cutoff.

The results show the origin ASN from the recorded AS sequence, the observer
that directly received each path, and the peer IP, remote ASN, next hop and
ordered AS path. In this lab the observer is `10.77.0.1` in AS64512. The two
peer ASes advertise to that observer. A withdrawal lists its prior path
when known and removes that path from the active view at the same cutoff.
Change the selected capture to investigate a separate recording.

## Filter OSPF link-state history

Choose **OSPF** in the protocol selector, then pick an observed area. The
scope applies to the chart, event list and Router-LSAs at the selected time.
Switching areas keeps the selected checkpoint. A link in one area does not
appear in the other area's Router-LSA view.

**Deploy OSPF lab** starts the isolated FRR topology with area `0.0.0.0`
and area `0.0.0.1`. Lab routers add and remove a synthetic stub link in each
area. The worker reads Type 1 Router-LSAs through FRR, checks the corresponding
intra-area SPF route and saves both sources with neighbor state. The
collector has no OSPF adjacency. History represents held snapshots and
suppresses age-only or sequence-only refreshes. The state view shows the
latest saved observation at or before the selected time and labels its
coverage as sampled.

## Preserve and review evidence

The database and artifact directories persist across normal Compose restarts.
The database stores the timed replay journal and FRR comparison. Raw BMP,
receive timing, original FRR output, the portable bundle and replay requests
remain in the profile's evidence volume. To export a run from PostgreSQL:

```sh
docker compose -f compose.prototype.yml --profile postgres cp \
  web-postgres:/spool/artifacts/RUN_ID ./capture-RUN_ID
python3 -m prototype.evidence ./capture-RUN_ID
python3 -m routing_replay.bmp_artifact ./capture-RUN_ID /tmp/verified-RUN_ID
```

An OSPF capture exports the same way. Its `run.json` contains the original
structured FRR LSDB, neighbor and route snapshots and the qualification
report. To repeat the offline OSPF evidence check, use

```sh
python3 -c 'import json,sys; from prototype.model import validate_run; print(validate_run(json.load(sys.stdin))["report"])'   < ./capture-RUN_ID/run.json
```

For ClickHouse, substitute `--profile clickhouse` and `web-clickhouse`. Obtain
the run ID from `GET /api/runs` on the corresponding dashboard. A portable
capture can also be inspected with the existing offline CLI.

Stop a profile with `docker compose -f compose.prototype.yml --profile
postgres stop` or the ClickHouse equivalent. The volumes retain the data.

## Verify both profiles against the same capture

Start both profiles and deploy a capture from the PostgreSQL dashboard. The
parity command verifies the original BMP timing evidence or the saved OSPF
LSDB and SPF snapshots, imports that exact history into ClickHouse, and
compares metadata, history, FRR comparison and replay through both HTTP APIs.

```sh
python3 -m prototype.check_profiles RUN_ID
```

The command accepts either a BGP or OSPF capture and runs the corresponding verification. A mismatch returns a failing exit status. The dashboard shows the selected run's FRR
comparison beside the capture selector. **Verification details** shows the
fixture-test status separately. Run the offline
fixture suite from the repository root with
`python3 -m unittest discover -s tests -q`.
