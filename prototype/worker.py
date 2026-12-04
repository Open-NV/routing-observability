"""Run typed deployment jobs in the isolated nested containerlab engine."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tarfile
import tempfile
import time

from lab import bmp_lab
from lab import run as lab
from . import ospf_lab
from .ospf import PROFILE as OSPF_PROFILE
from .evidence import seal_timed
from .model import MAX_RUNS, SPOOL, atomic_json, inspect_job, job_paths, read_json, run_id, validate_run

APP_LAB = Path("/opt/app/lab")
PENDING = SPOOL / "pending"
STATUS = SPOOL / "status"
ARTIFACTS = SPOOL / "artifacts"
RECEIVER_IMAGE = "opennv-lab/receiver:prototype"


def archive_image(name, tag):
    path = f"/archives/{name}.tar"
    with tarfile.open(path) as archive:
        config = json.load(archive.extractfile("manifest.json"))[0]["Config"]
    image = "sha256:" + Path(config).stem.removeprefix("sha256:")
    lab.run(["docker", "load", "-i", path], timeout=180)
    lab.run(["docker", "tag", image, tag])


def start_engine():
    lab.endpoint = "unix:///var/run/docker.sock"
    lab.ENGINE = []
    bmp_lab.DOCKER = ["docker"]
    process = subprocess.Popen(["dockerd-entrypoint.sh", "dockerd", "--host=unix:///var/run/docker.sock",
                                "--storage-driver=vfs", "--iptables=false", "--ip6tables=false",
                                "--ip-forward=false", "--ip-masq=false"])

    for _ in range(60):
        if process.poll() is not None:
            raise RuntimeError("Nested Docker engine exited")
        if lab.run(["docker", "info"], check=False, capture_output=True, timeout=5).returncode == 0:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("Nested Docker engine did not become ready")
    archive_image("frr", "opennv-lab/frr:10.7.1")
    archive_image("python", RECEIVER_IMAGE)
    return process


def provision(work):
    shutil.copytree(APP_LAB / "configs", work / "configs")
    shutil.copyfile(APP_LAB / "topology.clab.yml", work / "topology.clab.yml")
    daemons = work / "configs/daemons"
    daemons.write_text(daemons.read_text().replace('bgpd_options="-A 127.0.0.1"',
                                                 'bgpd_options="-A 127.0.0.1 -M bmp"'))
    observer = work / "configs/obs.conf"
    contents = observer.read_text()
    for address, asn, _ in lab.PEERS.values():
        line = f" neighbor {address} remote-as {asn}"
        contents = contents.replace(line, f"{line}\n neighbor {address} passive")
    observer.write_text(contents)


def containerlab(action, work, *, check=True):
    args = ["containerlab", action, "-t", str(work / "topology.clab.yml")]
    if action == "destroy":
        args.append("--cleanup")
    subprocess.run(args, cwd=work, env={**os.environ, "DOCKER_HOST": lab.endpoint}, check=check, timeout=180)


def record(job, work, evidence):
    provision(work)
    ospf_mode = job["config"]["profile"] == OSPF_PROFILE
    if ospf_mode:
        ospf_lab.configure(work)
    try:
        containerlab("deploy", work)
        if ospf_mode:
            document = validate_run(ospf_lab.capture(job))
            evidence.mkdir()
            atomic_json(evidence / "run.json", document)
            return
        lab.checkpoint("initial convergence", set())
        sender = bmp_lab.network_ip(bmp_lab.OBSERVER)
        bmp_lab.start_receiver(RECEIVER_IMAGE, sender)
        bmp_lab.configure_exporter()
        if not bmp_lab.healthy_capture(evidence, sender, job["id"], pace_seconds=job["config"]["pace"]):
            raise RuntimeError("Replay did not match the independent FRR snapshots")
        timing = lab.run(["docker", "exec", bmp_lab.RECEIVER, "cat", "/capture/timing.tsv"],
                         timeout=5, capture_output=True).stdout
        seal_timed(evidence, job, timing)
    finally:
        lab.run(["docker", "rm", "--force", bmp_lab.RECEIVER], check=False, capture_output=True)
        containerlab("destroy", work, check=False)


def run_job(path):
    job_id = run_id(path.stem)
    result = STATUS / f"{job_id}.json"
    target = ARTIFACTS / job_id
    try:
        job = inspect_job(read_json(path))
        if job["id"] != job_id:
            raise ValueError("Deployment ID differs from queue filename")
        if not target.is_dir():
            if sum(1 for item in ARTIFACTS.iterdir() if not item.name.startswith("lab-")) >= MAX_RUNS:
                raise ValueError("Capture capacity reached")
            atomic_json(result, {**job, "state": "running"})
            with tempfile.TemporaryDirectory(prefix="lab-", dir=ARTIFACTS) as temp:
                root = Path(temp)
                work = root / "work"
                work.mkdir()
                evidence = root / "evidence"
                record(job, work, evidence)
                evidence.rename(target)
        atomic_json(result, {**job, "state": "complete"})
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        print(f"Deployment {job_id}: {exc}", flush=True)
        atomic_json(result, {"id": job_id, "state": "failed",
                             "error": "Lab deployment or FRR verification failed. See the Compose lab logs."})
    # A shutdown propagates through this function and leaves the job queued.
    path.unlink(missing_ok=True)


def process_queue():
    for path in sorted(job_paths(PENDING)):
        try:
            run_job(path)
        except (OSError, ValueError) as exc:
            print(f"Skipped invalid queue entry: {type(exc).__name__}", flush=True)


def terminate(_signal, _frame):
    raise SystemExit(0)


def main():
    for path in (PENDING, STATUS, ARTIFACTS):
        path.mkdir(exist_ok=True)
    os.chown(PENDING, 65534, 65534)
    PENDING.chmod(0o700)
    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGINT, terminate)
    process = start_engine()
    Path("/tmp/opennv-ready").touch()
    try:
        while process.poll() is None:
            process_queue()
            time.sleep(0.4)
    finally:
        process.terminate()
        process.wait(timeout=10)


if __name__ == "__main__":
    main()
