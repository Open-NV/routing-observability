"""Run the passive BMP prototype in a new Spec 002 lab."""
import argparse
import ipaddress
from pathlib import Path
import subprocess
import sys
import time
import uuid

from lab import run as lab
from routing_replay.bmp import PHASES, decode, next_boundary
from routing_replay.bmp_artifact import ADVERTISERS, seal, snapshot_name

PYTHON = "python:3.11-alpine@sha256:7fbad8e4652eae0186429a6f26cf5b23e27e8c6fd7ac4d0cfd7a6988cdeea1e1"
DOCKER = lab.ENGINE + ["docker"]
NETWORK = "churn-mgmt"
RECEIVER = "opennv-bmp-receiver"
OBSERVER = "clab-churn-obs"


def network_ip(node):
    return str(ipaddress.IPv4Address(lab.output(DOCKER + [
        "inspect", "--format", '{{(index .NetworkSettings.Networks "churn-mgmt").IPAddress}}', node])))


def start_receiver():
    lab.run(["docker", "pull", PYTHON], timeout=240)
    image = lab.load_image(PYTHON)
    sender = network_ip(OBSERVER)
    lab.run(DOCKER + ["run", "-d", "--name", RECEIVER, "--network", NETWORK,
                     "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
                     "--user", "65534:65534", "--pids-limit", "32", "--memory", "64m",
                     "--tmpfs", "/capture:rw,noexec,nosuid,nodev,size=9m,uid=65534,gid=65534",
                     "--mount", "type=bind,source=/opt/lab/bmp_collect.py,dst=/receiver.py,readonly",
                     image, "python", "-B", "/receiver.py", sender])
    for _ in range(50):
        ready = lab.run(DOCKER + ["exec", RECEIVER, "test", "-f", "/capture/ready"],
                        timeout=5, check=False, capture_output=True)
        if ready.returncode == 0:
            return sender
        time.sleep(0.1)
    raise RuntimeError("BMP receiver failed to start")


def capture_bytes():
    result = lab.run(DOCKER + ["exec", RECEIVER, "cat", "/capture/stream.bmp"],
                     timeout=5, capture_output=True, check=False)
    if result.returncode:
        running = lab.output(DOCKER + ["inspect", "--format", "{{.State.Running}}", RECEIVER])
        if running != "true":
            raise RuntimeError("BMP receiver disconnected: " + lab.output(DOCKER + ["logs", RECEIVER]))
        if b"No such file" not in result.stderr:
            raise RuntimeError("Cannot read BMP stream: " + result.stderr.decode(errors="replace"))
        return b""
    return result.stdout


def wait_boundary(run_id, phase, start, pre_action):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        _, journal = decode(capture_bytes(), run_id, allow_partial=True)
        boundary = next_boundary(journal, phase, start, pre_action)
        if boundary is not None:
            return boundary
        time.sleep(0.15)
    raise RuntimeError(f"No verified BMP boundary for {phase}")


def capture(destination):
    if destination.exists() or destination.is_symlink():
        raise RuntimeError("Choose a new artifact directory")
    lab.endpoint = lab.local_endpoint()
    lab.up(bmp=True)
    sender = start_receiver()
    lab.vty("obs", "configure terminal", "router bgp 64512", "bmp targets lab",
            f"bmp connect {network_ip(RECEIVER)} port 11019 min-retry 500 max-retry 5000", "bmp monitor ipv4 unicast pre-policy")
    run_id = uuid.uuid4().hex
    raw_inputs, boundaries, frontiers = {}, {}, {"baseline": 0}
    start = 0
    for phase, change in PHASES.items():
        if change:
            peer, operation = change
            before = capture_bytes()
            _, journal = decode(before, run_id, allow_partial=True)
            if any(end > start for end, _ in journal):
                raise RuntimeError(f"Unexpected BMP operation before issuing {phase}")
            frontiers[phase] = len(before)
            lab.announce(peer, operation == "upsert")
        start = boundaries[phase] = wait_boundary(run_id, phase, start, frontiers[phase])
        for peer, snapshot in lab.checkpoint(phase, ADVERTISERS[phase]).items():
            raw_inputs[snapshot_name(phase, peer)] = snapshot
    raw_inputs["stream.bmp"] = capture_bytes()
    return seal(destination, raw_inputs, run_id, boundaries, sender, frontiers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        return 0 if capture(args.destination) else 1
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"BMP capture failed: {exc}", file=sys.stderr)
        if getattr(exc, "stderr", None):
            print(exc.stderr, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
