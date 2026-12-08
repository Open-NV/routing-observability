# BGP churn lab

Run from the repository root using Python 3.11+, a local Linux Docker engine with server API 1.48+, a Docker CLI supporting `image save --platform`, Docker Compose v2 supporting `up --wait --wait-timeout` and enough disk space for a temporary FRR image archive and the nested engine. Linux amd64 and arm64 image variants are available. The verified run used Docker Desktop's Linux arm64 VM on macOS. The offline replay command works independently of this lab.

The driver resolves the active Docker context once, accepts only a local Unix socket, and pins every outer Docker and Compose command to that socket. Check `docker version --format '{{.Server.APIVersion}}'`, `docker image save --help` and `docker compose up --help` to verify capabilities. Startup checks them before creating the privileged runtime.

## Topology

| Router | Private ASN | Lab link | Baseline advertisement |
| --- | --- | --- | --- |
| a | 64513 | 10.77.1.2/30 to obs at .1 | 192.0.2.0/24 |
| b | 64514 | 10.77.2.2/30 to obs at .1 | 198.51.100.0/24 |
| obs | 64512 | One link to each peer | Empty export policy |

Compose builds a **privileged** Docker-in-Docker service. Use a dedicated development machine or VM. The outer service has network mode `none`, exposes no ports and receives no host Docker socket, physical interface or production credential. Containerlab creates the FRR containers, private management bridge and veth links inside that engine. Host Docker downloads the pinned images before the local image transfer. Node network configuration and FRR policy are baked into the runner image.

## Test plans

```sh
python3 lab/run.py up
python3 lab/run.py check
python3 lab/run.py exercise
python3 lab/run.py stage-a
python3 lab/run.py restore
python3 lab/run.py exercise
python3 lab/run.py down
```

**Convergence.** Startup loads the verified FRR image into the nested engine and deploys the containerlab topology. Both eBGP sessions must reach Established, with the expected remote AS and zero paths sent by obs. Each peer must advertise exactly its baseline prefix. The runner polls FRR JSON for up to 60 seconds per checkpoint and reports the last observed state on failure.

**Churn and path diversity.** The exercise adds and removes the test prefix through live vtysh configuration. Each step asserts the entire per-peer received-prefix set, next hop and AS path. Both sessions must stay established throughout the sampled checkpoints.

| Checkpoint | Who advertises 203.0.113.0/24 |
| --- | --- |
| Initial baseline | Neither peer |
| Announce on A | A |
| Announce on B | A and B |
| Withdraw on A | B |
| Restore | Neither peer |

**Recovery and repeatability.** The stage-a command deliberately leaves the lab in the first changed state. Restore removes the temporary advertisement from either peer and verifies the baseline. Exercise restores configuration on exit. After a killed process, use restore or down. Re-run exercise to verify the same sequence on the recovered lab.

**Teardown.** Down removes this Compose project's runtime and volumes, which also removes all nested routers, networks and links. The runner checks for remaining project-labelled runtime resources. Downloaded host image caches remain available for subsequent runs. Use down after a partially failed deployment before retrying up.

Each output line records the observed per-peer routes. These are samples of FRR's retained received routes, not BMP captures or hardware forwarding observations. The replay fixtures have their own independent reference states. For manual inspection, read the observer table with:

```sh
docker compose -f lab/compose.yaml exec -T engine docker exec clab-churn-obs vtysh -c 'show bgp ipv4 unicast summary'
```

The [topology](topology.clab.yml) and [configuration files](configs/) define the lab. The [containerlab Linux node documentation](https://containerlab.dev/manual/kinds/linux/) and [FRR BGP manual](https://docs.frrouting.org/en/latest/bgp.html) describe the upstream tools.

## Passive BMP prototype

From the repository root, run the prototype against a fresh lab. Each capture
and offline replay takes a new directory. Use the Docker and Python
prerequisites above.

```sh
python3 -m lab.bmp_lab ./bmp-run
python3 lab/run.py down
python3 -m routing_replay.bmp_artifact ./bmp-run ./bmp-replayed
python3 -m routing_replay ./bmp-replayed/bundle.json ./bmp-replayed/request-both-advertise.json
```

The receiver uses the isolated lab management network. It drops all
capabilities, runs as an unprivileged user, and checks that the connection
comes from the observer's lab address. The exporter sends pre-policy IPv4
unicast monitoring from the observer. Each churn step records the receiver byte position before issuing the change,
waits for the expected next BMP route operation, then saves the observer's received-routes JSON for
both peers. If the BMP boundary times out, capture exits unsuccessfully and
writes a `report.json` naming the unverified checkpoint and the missing peer
End-of-RIB or route operation.

The capture directory contains the original BMP bytes and FRR JSON,
`manifest.json`, a Spec 001 bundle, one request per checkpoint and
`report.json`. The report compares every peer's prefixes, next hops and ordered
AS paths and shows coverage and state digests. Offline verification
reproduces the derived files. If capture is interrupted, use `down` and start
a fresh run. The default scenario qualifies one healthy BMP connection.

### BMP disconnect and resynchronization

Use the same entry point with `--gap` to run the real FRR acceptance scenario.

```sh
python3 -m lab.bmp_lab --gap /tmp/bmp-gap
python3 lab/run.py down
python3 -m routing_replay.bmp_artifact /tmp/bmp-gap /tmp/bmp-gap-replayed
python3 -m routing_replay /tmp/bmp-gap-replayed/bundle.json /tmp/bmp-gap-replayed/request-during-gap.json
python3 -m routing_replay /tmp/bmp-gap-replayed/bundle.json /tmp/bmp-gap-replayed/request-recovered.json
```

The runner closes the receiver's BMP connection while both BGP peers are
established. It withdraws the churn prefix at A and enables it at B while the
exporter target is disabled. The next receiver closes TCP after the first
complete Route Monitoring frame. A third connection stays up through both
peers' End-of-RIB markers. This gives reproducible outage, partial-dump,
first-peer recovery and full recovery cutoffs.

The report includes FRR's BGP connection counters and independent
received-route comparisons. During the outage and partial dump, the old paths
remain stale, so the report can show differences from the live FRR table even
when the gap test qualifies. A peer becomes complete only at its own End-of-RIB.
At full recovery both peers must match FRR, and the original outage cutoff
remains queryable as incomplete. Use `python3 lab/run.py down` after a failed or
interrupted run to clean up the disposable lab.
