"""Run the passive BMP prototype in a new Spec 002 lab."""
import argparse
import ipaddress
from pathlib import Path
import subprocess
import sys
import time
import uuid

from lab import run as lab
from routing_replay.bmp import PEERS, PHASES, PREFIX, decode, next_boundary
from routing_replay.bmp_artifact import ADVERTISERS, GAP_ADVERTISERS, json_bytes, publish, seal, snapshot_name

PYTHON = "python:3.11-alpine@sha256:7fbad8e4652eae0186429a6f26cf5b23e27e8c6fd7ac4d0cfd7a6988cdeea1e1"
DOCKER = lab.ENGINE + ["docker"]
NETWORK = "churn-mgmt"
RECEIVER = "opennv-bmp-receiver"
OBSERVER = "clab-churn-obs"


def network_ip(node):
    return str(ipaddress.IPv4Address(lab.output(DOCKER + [
        "inspect", "--format", '{{(index .NetworkSettings.Networks "churn-mgmt").IPAddress}}', node])))


def start_receiver(image, sender, *, interrupt_dump=False):
    lab.run(DOCKER + ["run", "-d", "--name", RECEIVER, "--network", NETWORK,
                     "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
                     "--user", "65534:65534", "--pids-limit", "32", "--memory", "64m",
                     "--tmpfs", "/capture:rw,noexec,nosuid,nodev,size=9m,uid=65534,gid=65534",
                     "--mount", "type=bind,source=/opt/lab/bmp_collect.py,dst=/receiver.py,readonly",
                     image, "python", "-B", "/receiver.py", sender,
                     *(["interrupt-dump"] if interrupt_dump else [])])
    for _ in range(50):
        ready = lab.run(DOCKER + ["exec", RECEIVER, "test", "-f", "/capture/ready"],
                        timeout=5, check=False, capture_output=True)
        if ready.returncode == 0:
            return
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


def wait_boundary(destination, run_id, phase, start, pre_action, *, checkpoint=None):
    journal = []
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        _, journal = decode(capture_bytes(), run_id, allow_partial=True)
        boundary = next_boundary(journal, phase, start, pre_action)
        if boundary is not None:
            return boundary
        time.sleep(0.15)
    if phase == "baseline":
        completed = {event["partition"] for end, event in journal
                     if end > start and event["op"] == "sync_end"}
        missing = [{"peer": peer, "expected": "End-of-RIB"} for peer in PEERS if peer not in completed]
    else:
        peer, operation = PHASES[phase]
        missing = [{"peer": peer, "expected": operation, "prefix": PREFIX}]
    checkpoint = checkpoint or phase
    report = {"passed": False, "run": run_id,
              "checkpoints": {checkpoint: {"status": "unverified", "missing_evidence": missing}}}
    publish(destination, {"report.json": json_bytes(report)})
    detail = ", ".join(f"peer {item['peer'].upper()} {item['expected']}" +
                       (f" for {item['prefix']}" if "prefix" in item else "") for item in missing)
    raise RuntimeError(f"Unverified BMP checkpoint {checkpoint}: missing {detail}")


def configure_exporter():
    lab.vty("obs", "configure terminal", "router bgp 64512", "bmp targets lab",
            f"bmp connect {network_ip(RECEIVER)} port 11019 min-retry 500 max-retry 5000",
            "bmp monitor ipv4 unicast pre-policy")


def disconnect_exporter():
    lab.vty("obs", "configure terminal", "router bgp 64512", "no bmp targets lab")
    lab.run(DOCKER + ["rm", "--force", RECEIVER])


def closed_marker():
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        result = lab.run(DOCKER + ["exec", RECEIVER, "cat", "/capture/closed.json"],
                         timeout=5, capture_output=True, check=False)
        if result.returncode == 0:
            return result.stdout
        capture_bytes()  # Report an exited receiver immediately.
        time.sleep(0.15)
    raise RuntimeError("No BMP receiver closure evidence")


def announce_with_frontier(run_id, start, phase):
    before = capture_bytes()
    _, journal = decode(before, run_id, allow_partial=True)
    if any(end > start for end, _ in journal):
        raise RuntimeError(f"Unexpected BMP operation before issuing {phase}")
    peer, operation = PHASES[phase]
    lab.announce(peer, operation == "upsert")
    return len(before)


def gap_capture(destination, image, sender, run_id):
    raw = {}

    def snapshot(phase):
        for peer, value in lab.checkpoint(phase, GAP_ADVERTISERS[phase], include_summary=True).items():
            raw[snapshot_name(phase, peer)] = value

    baseline = wait_boundary(destination, run_id, "baseline", 0, 0)
    pre_action = announce_with_frontier(run_id, baseline, "a-announces")
    before_gap = wait_boundary(destination, run_id, "a-announces", baseline, pre_action, checkpoint="before-gap")
    snapshot("before-gap")
    lab.run(DOCKER + ["kill", "--signal", "USR1", RECEIVER])
    raw["closed-1.json"] = closed_marker()
    raw["stream-1.bmp"] = capture_bytes()
    disconnect_exporter()

    lab.announce("a", False)
    lab.announce("b", True)
    snapshot("during-gap")

    start_receiver(image, sender, interrupt_dump=True)
    configure_exporter()
    raw["closed-2.json"] = closed_marker()
    raw["stream-2.bmp"] = capture_bytes()
    snapshot("partial-dump")
    disconnect_exporter()

    start_receiver(image, sender)
    configure_exporter()
    recovered = wait_boundary(destination, run_id, "baseline", 0, 0, checkpoint="recovered")
    snapshot("recovered")
    raw["stream-3.bmp"] = capture_bytes()
    return seal(destination, raw, run_id, {"before-gap": before_gap, "recovered": recovered},
                sender, {"a-announces": pre_action}, gap=True)


def capture(destination, *, gap=False):
    if destination.exists() or destination.is_symlink():
        raise RuntimeError("Choose a new artifact directory")
    lab.endpoint = lab.local_endpoint()
    lab.up(bmp=True)
    lab.run(["docker", "pull", PYTHON], timeout=240)
    image = lab.load_image(PYTHON)
    sender = network_ip(OBSERVER)
    start_receiver(image, sender)
    configure_exporter()
    run_id = uuid.uuid4().hex
    if gap:
        return gap_capture(destination, image, sender, run_id)
    return healthy_capture(destination, sender, run_id)


def healthy_capture(destination, sender, run_id, *, pace_seconds=0):
    raw_inputs, boundaries, frontiers = {}, {}, {"baseline": 0}
    start = 0
    for phase, change in PHASES.items():
        if change:
            if pace_seconds:
                time.sleep(pace_seconds)
            frontiers[phase] = announce_with_frontier(run_id, start, phase)
        start = boundaries[phase] = wait_boundary(destination, run_id, phase, start, frontiers[phase])
        for peer, snapshot in lab.checkpoint(phase, ADVERTISERS[phase]).items():
            raw_inputs[snapshot_name(phase, peer)] = snapshot
    raw_inputs["stream.bmp"] = capture_bytes()
    return seal(destination, raw_inputs, run_id, boundaries, sender, frontiers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--gap", action="store_true", help="qualify BMP loss and resynchronization")
    args = parser.parse_args()
    try:
        return 0 if capture(args.destination, gap=args.gap) else 1
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"BMP capture failed: {exc}", file=sys.stderr)
        if getattr(exc, "stderr", None):
            print(exc.stderr, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
