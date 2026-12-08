# OpenNV Routing Observability

Find out what a router saw when reachability changed. OpenNV captures routing evidence so network operators can start with a spike in churn, drill into the announcements or withdrawals, and replay the paths visible to an observer at that moment. Each replay identifies its source, cutoff and coverage so you can see where collection was interrupted.

![BGP dashboard showing churn over time, four routing events and two received paths for the same prefix](docs/screenshots/bgp-replay.png)

## Try it with Docker

Run from the repository root to open the read-only dashboard with two recordings from a synthetic FRR network.

```sh
docker build -f docs/examples/standalone/Dockerfile -t opennv/observe-standalone:lab .
docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges \
  -p 127.0.0.1:8039:8080 opennv/observe-standalone:lab
```

Open the [local dashboard](http://127.0.0.1:8039/) once the container finishes loading its recordings. Press Ctrl+C in the terminal to stop it. The [lab guide](docs/deploy/lab.md) also shows how to load your own verified recordings.

## Investigate an incident

### Trace a BGP prefix

Choose **Both peers advertise**, then search for `203.0.113.0/24`. The prefix view shows both origin ASes, the AS that directly observed the prefix, and the peer IP, next hop and AS path for each received route. Use a prefix link in the event table to open the same investigation at that event's cutoff. You can also filter the BGP timeline by peer AS, origin AS or AS path membership.

![Prefix investigation for 203.0.113.0/24 showing two origin ASes, one observing AS and both received paths](docs/screenshots/bgp-prefix-investigation.png)

### Inspect OSPF changes by area

Switch to **OSPF**, choose area `0.0.0.1`, and select **Both area links present**. The timeline shows when FRR snapshots recorded the addition and removal of `198.51.100.250/32`. Select an event to inspect the Type 1 Router-LSAs at that sample. Coverage is marked **sampled** because changes between snapshots may be missed.

![OSPF dashboard filtered to area 0.0.0.1 showing the stub link changes and sampled Router-LSAs](docs/screenshots/ospf-area-history.png)

## Capture your own lab evidence

The [containerlab prototype](docs/deploy/lab.md#experimental-containerlab) runs an isolated FRR network with either PostgreSQL or ClickHouse. Launch a BGP or OSPF lab job from the dashboard to introduce controlled churn and compare the recorded replay with FRR. BGP uses passive BMP, and OSPF uses sampled FRR link-state databases.

The standalone replay and containerlab modes are working lab prototypes. The [production deployment reference](docs/deploy/production.md) describes the proposed frontend, API, and collector split and its qualification requirements.

## Replay the sample incident from the CLI

With Python 3.11 or newer, run the standard-library CLI from the checkout with the local JSON fixtures.

```sh
python3 -m routing_replay fixtures/incident.json fixtures/request.json
```

At this cutoff the observer still has `198.51.100.0/24` via peer B and now sees `192.0.2.0/24` via peer C. The result identifies the view, epoch and staleness of each path, coverage for each selected partition, and the digests needed to repeat the query.

Run `python3 -m unittest discover -s tests -v` for the fixture suite. Verify operation with networking disabled using Docker.

```sh
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --tmpfs /tmp -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/work:ro" -w /work \
  python:3.11-alpine@sha256:7fbad8e4652eae0186429a6f26cf5b23e27e8c6fd7ac4d0cfd7a6988cdeea1e1 \
  python -m unittest discover -s tests -v
```

## Project resources

- [Deployment and operations guide](docs/README.md)
- [CLI containerlab churn and BMP resync runbook](lab/README.md)
- [Replay contract and acceptance criteria](specs/001-observation-foundation/spec.md)
- [Architecture review and roadmap](docs/design-review.md)
- [Contributing and review workflow](CONTRIBUTING.md)
- [Security policy](SECURITY.md)

OpenNV-owned work uses [Apache License 2.0](LICENSE). Bundled GitHub Spec Kit scripts, templates, workflow and agent skills retain the [upstream MIT license](third_party/spec-kit-LICENSE).
