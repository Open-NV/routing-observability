# Lab deployment

## Single-container replay

Run from the repository root with Docker Desktop or a local Linux Docker
engine. The image includes the frontend, API and two synthetic FRR lab
recordings. It is a replay environment backed by local files. It runs as a
non-root user with a read-only filesystem and binds its host port to loopback.

```sh
docker build -f docs/examples/standalone/Dockerfile \
  -t opennv/observe-standalone:lab .
docker run -d --rm --name opennv-standalone \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  -p 127.0.0.1:8039:8080 opennv/observe-standalone:lab
curl --retry 10 --retry-delay 1 --retry-all-errors -fsS http://127.0.0.1:8039/api/health
curl -fsS http://127.0.0.1:8039/api/runs
```

Open [the standalone dashboard](http://127.0.0.1:8039/). Under BGP, choose
**Both peers advertise** and search `203.0.113.0/24`. You should see two
paths via AS64513 and AS64514, observed in AS64512. Under OSPF, choose
area `0.0.0.1` and **Both area links present** to see the sample stub link
`198.51.100.250/32`. The image serves saved evidence and rejects deployment
requests. The bundled recordings were captured from the synthetic FRR lab. The
health request retries while the container validates and loads its files.

To add recordings, put exported and verified `run.json` files with distinct
filenames in a local directory and mount it read-only at `/captures`. The
image loads the directory on startup. Keep the files readable by UID 65534
and use synthetic or approved evidence.

```sh
docker stop opennv-standalone
docker run -d --rm --name opennv-standalone \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  --mount "type=bind,src=$PWD/lab-captures,dst=/captures,readonly" \
  -p 127.0.0.1:8039:8080 opennv/observe-standalone:lab
```

Use [the export and verification commands](../operations.md#export-and-verify)
before importing a capture. Stop the container with
`docker stop opennv-standalone`. Mounted capture files persist on the host.

## Experimental containerlab

Use a dedicated development host with Docker Compose v2. The lab worker
uses privileged Docker-in-Docker with its own local Docker socket and outer
network mode `none`. Only the loopback dashboard port is published. Image
builds fetch the pinned software and stage the images used by the nested
lab. The database and raw artifact volumes are separate per profile.

| History store | Start | UI |
| --- | --- | --- |
| PostgreSQL | `docker compose -f compose.prototype.yml --profile postgres up --build -d --wait` | [Port 8040](http://127.0.0.1:8040/) |
| ClickHouse | `docker compose -f compose.prototype.yml --profile clickhouse up --build -d --wait` | [Port 8041](http://127.0.0.1:8041/) |

The profiles can run together. Override the loopback ports with
`OPENNV_POSTGRES_PORT` or `OPENNV_CLICKHOUSE_PORT`.

### Browser deployment

1. Pick **BGP** or **OSPF**. Choose **Deploy BGP agent** or **Deploy OSPF lab**.
2. Enter a lab source name and churn cadence. The prototype accepts two
   built-in profiles and a cadence from one to five seconds.
3. Follow the queued job to completion. The worker creates the topology,
   configures the isolated routers, captures evidence, compares against
   FRR and tears down the topology.
4. In BGP, click a churn bucket, then an event timestamp. A prefix link opens
   the same cutoff in prefix investigation. In OSPF, switch between areas
   `0.0.0.0` and `0.0.0.1`, then inspect the Router-LSAs at a saved checkpoint.

### CLI and failure exercises

Run `python3 -m lab.bmp_lab /tmp/opennv-capture` from the root with a new
destination and a free experimental lab. For a BMP-only disconnect and
resync, add `--gap`. After collection, run `python3 lab/run.py down` then
`python3 -m routing_replay.bmp_artifact /tmp/opennv-capture /tmp/opennv-replay`.
The gap exercise verifies that incomplete coverage survives in historical
queries after both peers recover. [CLI lab runbook](../../lab/README.md)

Use the default BGP scenario to check five checkpoints for both peers. Use
the OSPF scenario to check one stub addition and removal in each area against
FRR's LSDB and SPF routes. With both profiles running, use
`python3 -m prototype.check_profiles RUN_ID` with a verified PostgreSQL run
to compare the same replay data in ClickHouse.

To stop a profile and retain its history, run
`docker compose -f compose.prototype.yml --profile postgres stop` or the
ClickHouse equivalent. [Evidence and troubleshooting](../operations.md)
