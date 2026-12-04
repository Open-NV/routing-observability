"""Operate the dedicated, disposable OpenNV containerlab network."""
import argparse
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
COMPOSE = ["docker", "compose", "-p", "opennv-bgp-churn", "-f", str(ROOT / "compose.yaml")]
ENGINE = COMPOSE + ["exec", "-T", "engine"]
FRR = "quay.io/frrouting/frr:10.7.1@sha256:e995beaa50fdc9edb35eadcfefa29b7f062cc06f2b812613789b68fa541554d2"
PEERS = {"a": ("10.77.1.2", 64513, "192.0.2.0/24"), "b": ("10.77.2.2", 64514, "198.51.100.0/24")}
TEST_PREFIX = "203.0.113.0/24"


def local_endpoint():
    endpoint = os.environ.get("DOCKER_HOST")
    if endpoint and os.environ.get("DOCKER_CONTEXT"):
        raise RuntimeError("Choose one local Docker endpoint; both DOCKER_HOST and DOCKER_CONTEXT are set.")
    if not endpoint:
        endpoint = subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            check=True, timeout=10, capture_output=True, text=True).stdout.strip()
    url = urlsplit(endpoint)
    if url.scheme != "unix" or url.netloc or url.query or url.fragment or not Path(url.path).is_absolute():
        raise RuntimeError("The churn lab requires a local Docker Unix socket.")
    if not stat.S_ISSOCK(Path(url.path).stat().st_mode):
        raise RuntimeError("The Docker endpoint must be a Unix socket.")
    return endpoint


# main resolves the endpoint once before dispatch. Every host command, including
# Compose plugin subprocesses, uses that same explicit local socket.
endpoint = None


def run(command, timeout=30, *, check=True, **options):
    if not endpoint or command[0] != "docker":
        raise RuntimeError("Missing pinned local Docker endpoint.")
    env = dict(os.environ, DOCKER_HOST=endpoint)
    env.pop("DOCKER_CONTEXT", None)
    return subprocess.run(["docker", "--host", endpoint, *command[1:]], check=check,
                          timeout=timeout, env=env, **options)


def output(command, timeout=30):
    return run(command, timeout=timeout, capture_output=True, text=True).stdout.strip()


def vty(node, *commands, deadline=None, raw=False):
    args = [item for command in commands for item in ("-c", command)]
    timeout = 30 if deadline is None else max(0.01, min(30, deadline - time.monotonic()))
    command = ENGINE + ["docker", "exec", "clab-churn-" + node, "vtysh", *args]
    if raw:
        return run(command, timeout=timeout, capture_output=True).stdout
    return output(command, timeout)


def announce(node, enabled):
    _, asn, _ = PEERS[node]
    configured = {line.strip() for line in vty(node, "show running-config").splitlines()}
    statement = "network " + TEST_PREFIX
    if (statement in configured) != enabled:
        vty(node, "configure terminal", f"router bgp {asn}", "address-family ipv4 unicast",
            statement if enabled else "no " + statement)


def checkpoint(label, advertisers, *, include_summary=False):
    deadline = time.monotonic() + 60
    observed = {}
    while time.monotonic() < deadline:
        try:
            summary = vty("obs", "show bgp ipv4 unicast summary json", deadline=deadline, raw=True)
            peers = json.loads(summary)["peers"]
            observed, snapshots = {}, {}
            ok = set(peers) == {address for address, _, _ in PEERS.values()}
            for node, (address, asn, baseline) in PEERS.items():
                peer = peers.get(address, {})
                snapshots[node] = vty("obs", f"show bgp ipv4 unicast neighbors {address} received-routes json",
                                      deadline=deadline, raw=True)
                routes = json.loads(snapshots[node])["receivedRoutes"]
                expected = {baseline} | ({TEST_PREFIX} if node in advertisers else set())
                observed[node] = {"session": peer.get("state"), "routes": sorted(routes)}
                ok &= (peer.get("state") == "Established" and peer.get("remoteAs") == asn
                       and peer.get("pfxSnt") == 0 and set(routes) == expected
                       and all(route["path"] == str(asn) and route["nextHop"] == address for route in routes.values()))
            if ok:
                print(json.dumps({"checkpoint": label, "observed": observed}, sort_keys=True), flush=True)
                return {**snapshots, "summary": summary} if include_summary else snapshots
        except (KeyError, ValueError, subprocess.CalledProcessError) as exc:
            observed = {"waiting": str(exc), "diagnostic": str(getattr(exc, "stderr", "") or "")[:500]}
        time.sleep(max(0, min(1, deadline - time.monotonic())))
    raise RuntimeError(f"Timed out waiting for {label}: {observed}")


def restore():
    for node in PEERS:
        announce(node, False)
    checkpoint("baseline restored", set())


def exercise():
    checkpoint("baseline", set())
    try:
        announce("a", True)
        checkpoint("A announces", {"a"})
        announce("b", True)
        checkpoint("both advertise", {"a", "b"})
        announce("a", False)
        checkpoint("A withdraws", {"b"})
    finally:
        restore()


def stage_a():
    announce("a", True)
    checkpoint("interrupted after A announces", {"a"})


def preflight():
    version = output(["docker", "version", "--format", "{{.Server.APIVersion}}"])
    if tuple(map(int, version.split("."))) < (1, 48):
        raise RuntimeError("Docker server API 1.48 or newer is required for platform-specific image export.")
    if "--platform" not in output(["docker", "image", "save", "--help"]):
        raise RuntimeError("The Docker CLI must support image save --platform.")
    if "--wait-timeout" not in output(COMPOSE + ["up", "--help"]):
        raise RuntimeError("Docker Compose must support up --wait and --wait-timeout.")


def load_image(image):
    image_id = output(["docker", "image", "inspect", image, "--format", "{{.Id}}"])
    platform = output(["docker", "image", "inspect", image, "--format", "{{.Os}}/{{.Architecture}}"])
    with tempfile.TemporaryFile() as archive:
        run(["docker", "image", "save", "--platform", platform, image], stdout=archive, timeout=180)
        archive.seek(0)
        run(ENGINE + ["docker", "image", "load"], stdin=archive, timeout=180)
    return image_id


def up(*, bmp=False):
    preflight()
    if output(COMPOSE + ["ps", "-aq"]):
        raise RuntimeError("A lab runtime already exists. Use restore or down before a new deployment.")
    run(["docker", "pull", FRR], timeout=240)
    run(COMPOSE + ["up", "--build", "--wait", "--wait-timeout", "120"], timeout=600)
    image_id = load_image(FRR)
    run(ENGINE + ["docker", "image", "tag", image_id, "opennv-lab/frr:10.7.1"])
    if bmp:
        run(ENGINE + ["sed", "-i", '/^bgpd_options=/s/"$/ -M bmp"/', "configs/daemons"])
        # Let the advertisers initiate the peering. A simultaneous TCP open
        # can leave the pinned exporter without one of the real BGP OPENs.
        run(ENGINE + ["sed", "-i", "-E", r"s/^ neighbor ([0-9.]+) remote-as [0-9]+$/&\n neighbor \1 passive/",
                      "configs/obs.conf"])
    run(ENGINE + ["containerlab", "deploy", "-t", "topology.clab.yml"], timeout=180)
    checkpoint("initial convergence", set())


def down():
    run(COMPOSE + ["down", "--volumes"], timeout=120)
    for resource in ("container", "volume", "network"):
        remaining = output(["docker", resource, "ls", *(["-a"] if resource == "container" else []),
                            "-q", "--filter", "label=com.docker.compose.project=opennv-bgp-churn"])
        if remaining:
            raise RuntimeError(f"Compose {resource} resources remain: {remaining}")
    print("Teardown verified: the nested runtime, lab topology and Compose volumes are gone.")


def main():
    global endpoint
    actions = {"up": up, "check": lambda: checkpoint("baseline", set()), "exercise": exercise,
               "stage-a": stage_a,
               "restore": restore, "down": down}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=actions)
    args = parser.parse_args()
    try:
        endpoint = local_endpoint()
        actions[args.action]()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Lab operation failed: {exc}", file=sys.stderr)
        if getattr(exc, "stderr", None):
            print(exc.stderr, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
