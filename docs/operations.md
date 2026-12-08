# Operations and evidence

## Health and common checks

| Check | What to inspect |
| --- | --- |
| Local dashboard | Open the loopback URL and call `GET /api/health` to identify the active profile or standalone file store. |
| Local capture | Call `GET /api/jobs/ID` and check the worker logs. A completed job publishes a run ID and its reference comparison. |
| Missing run | Call `GET /api/runs` on the selected backend. Check the profile's durable database and evidence volume. |
| BGP gap | Inspect per-peer coverage and capture intervals. Compare the first replacement End-of-RIB with the cutoff where confidence returns. |
| Empty OSPF area | Check the observer's area inventory, poll timestamps and raw LSDB. A sampled area with zero changes and an uncovered area are distinct. |
| Misaligned prefix results | Check capture ID and sequence in the deep link. The observer AS identifies the direct observation. The origin and transit ASes describe the recorded AS path. |

Example local log commands:

```sh
docker compose -f compose.prototype.yml --profile postgres ps
docker compose -f compose.prototype.yml --profile postgres logs --tail=80 web-postgres lab-postgres
docker logs --tail=80 opennv-standalone
```

Use the corresponding ClickHouse profile and service names as needed. If
a web port is occupied, choose another loopback port. For a failed live job,
inspect the worker and FRR state before retrying. Allow the worker to clean
up its lab topology. After an interrupted CLI exercise, use
`python3 lab/run.py down`.

## API examples

The stable handle within a capture is its sequence/cursor, rather than the
timestamp alone. Query the run's metadata to obtain its checkpoint sequence
and, for OSPF, its observed areas. These routes use the local prototype API.

| Request | Returns |
| --- | --- |
| `GET /api/runs` | Saved runs and protocol profile |
| `GET /api/runs/ID` | Run metadata, time range, checkpoints and scope inventory |
| `GET /api/runs/ID/history?from=MS&to=MS` | BGP chart buckets and observed changes in a UTC millisecond interval |
| `GET /api/runs/ID/replay?sequence=N` | BGP view at an exact event sequence with state digest and coverage |
| `GET /api/runs/ID/prefix?q=203.0.113.0%2F24&sequence=N` | Prefix, origins, direct observers, per-peer paths and associated historical changes |
| `GET /api/runs/ID/history?area=0.0.0.1` | OSPF changes restricted to the specified area |
| `GET /api/runs/ID/replay?area=0.0.0.1&sequence=N` | OSPF snapshot and sampled or uncovered status for the specified area |
| `GET /api/runs/ID/comparison` | Saved qualification against the FRR reference |

BGP history and replay accept `asn` with `as_match=peer`, `origin`, or
`path`. This projection leaves the historical cutoff and replay digest
intact. Time values use UTC epoch milliseconds. A BGP prefix link records
the exact capture and event cutoff to avoid ambiguity across repeated path
changes. [Replay contract](../specs/001-observation-foundation/contracts/replay.md)

## Export and verify

Copy a completed lab artifact to a new directory. The example uses
PostgreSQL. Use `web-clickhouse` and the ClickHouse profile for the other
backend.

```sh
docker compose -f compose.prototype.yml --profile postgres cp \
  web-postgres:/spool/artifacts/RUN_ID ./capture-RUN_ID
```

For a timed BGP capture, verify both the portable BMP evidence and timing
sidecar. The second command reproduces its independent reference report
in a fresh directory.

```sh
python3 -m prototype.evidence ./capture-RUN_ID
python3 -m routing_replay.bmp_artifact ./capture-RUN_ID /tmp/verified-RUN_ID
```

For an OSPF capture, reproduce its qualification against saved FRR snapshots.

```sh
python3 -c 'import json,sys; from prototype.model import validate_run; print(validate_run(json.load(sys.stdin))["report"])' \
  < ./capture-RUN_ID/run.json
```

Copy an accepted `run.json` into the [standalone import directory](deploy/lab.md#single-container-replay)
to review it without starting a database or lab router.

## Retention and recovery

For lab use, keep the profile's database volume and its separate artifact
volume together. Keep exported incident artifacts with the immutable capture
ID, generation, versions, checksums and owner. Avoid comparing two wall
clocks when an exact saved cursor exists.

For the production target, define independent journal, history and archive
retention windows. Restrict raw evidence and device identity to the matching
tenant. Exercise restore from the archive against the history adapter and
validate both replay digest and coverage. Record journaling lag, decode
errors, last successful poll, active collector generation and historical
coverage. A retry must use the same observation identity before it can be
deduplicated, and an interrupted capture retains a gap even after a new
baseline restores the current view. [Production rollout](deploy/production.md#rollout-and-qualification)
