"""Typed lab deployments and deterministic historical views."""
import json
import re
import stat
from pathlib import Path
import time
import uuid

from routing_replay.bmp import PEERS, PHASES, decode, request_at
from routing_replay.format import fields, require, unpack
from routing_replay.replay import replay

SPOOL = Path("/spool")
HISTORY_LIMIT = 8 * 1024 * 1024
OPERATIONS = {"upsert", "withdraw"}
PROFILE = "frr-bmp-ipv4"
DETAIL_LIMIT = 200
MAX_RUNS = 100


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def make_job(config):
    fields(config, ("label", "pace", "profile"), ())
    require(isinstance(config["label"], str) and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}", config["label"]),
            "Enter a source name of 1–40 letters, numbers, spaces, dots, hyphens or underscores")
    require(type(config["pace"]) is int and 1 <= config["pace"] <= 5, "Select a cadence of 1–5 seconds")
    require(config["profile"] == PROFILE, "Unsupported lab profile")
    return {"id": uuid.uuid4().hex, "created_ms": time.time_ns() // 1_000_000, "config": config}


def run_id(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{32}", value), "Invalid run ID")
    return value


def job_paths(directory):
    entries = []
    for path in directory.glob("*.json"):
        try:
            run_id(path.stem)
            if stat.S_ISREG(path.lstat().st_mode):
                entries.append(path)
        except (OSError, ValueError):
            continue
    return entries


def inspect_job(job):
    fields(job, ("id", "created_ms", "config"))
    run_id(job["id"])
    require(type(job["created_ms"]) is int and 0 < job["created_ms"] < 2**53, "Invalid creation time")
    make_job(job["config"])
    return job


def read_json(path):
    from routing_replay.bmp_artifact import read_bytes
    return json.loads(read_bytes(path))


def atomic_json(path, value):
    raw = json_bytes(value)
    require(len(raw) <= HISTORY_LIMIT, "Run exceeds the prototype storage limit")
    temp = path.parent / f".{uuid.uuid4().hex}.tmp"
    try:
        with temp.open("xb") as file:
            file.write(raw)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def received_times(journal, timing, stream_size):
    """Resolve frame ends to the time the receiver read their final bytes."""
    previous_offset = 0
    previous_time = 0
    records = []
    for line in timing.splitlines():
        offset, ns = map(int, line.split())
        require(offset > previous_offset and ns > 0, "Invalid receive timing")
        previous_time = max(previous_time, ns)
        previous_offset = offset
        records.append((offset, previous_time // 1_000_000))
    require(previous_offset == stream_size, "Receive timing does not cover exactly the saved BMP stream")
    samples = iter(records)
    end, at = 0, 0
    times = []
    for witness, _ in journal:
        while end < witness:
            record = next(samples, None)
            require(record is not None, "Missing receive timing for BMP event")
            end, at = record
        times.append(at)
    return times


def from_capture(job, bundle, raw, timing, manifest, report):
    decoded, journal = decode(raw, job["id"])
    require(bundle == decoded and report["passed"], "Capture failed verified FRR comparison")
    events_ms = received_times(journal, timing, len(raw))
    marks = {}
    for phase in PHASES:
        end = manifest["boundaries"][phase]
        last = max(index for index, (witness, _) in enumerate(journal) if witness <= end)
        marks[phase] = {"sequence": last, "at_ms": events_ms[last], "cutoff": request_at(job["id"], journal, end)["cutoff"]}
    return {"job": job, "bundle": bundle, "events_ms": events_ms, "checkpoints": marks, "report": report}


def validate_run(document):
    fields(document, ("job", "bundle", "events_ms", "checkpoints", "report"))
    job = inspect_job(document["job"])
    payload, _, _ = unpack(document["bundle"])
    require(payload["generation"] == job["id"], "Capture generation differs from deployment ID")
    events = payload["events"]
    times = document["events_ms"]
    require(isinstance(times, list) and len(times) == len(events) and len(times) > 0
            and all(type(at) is int and 0 < at < 2**53 for at in times)
            and times == sorted(times), "Invalid observation times")
    require(isinstance(document["report"], dict) and document["report"].get("passed") is True,
            "Run has no passing FRR comparison")
    require(isinstance(document["checkpoints"], dict) and set(document["checkpoints"]) == set(PHASES),
            "Run has missing or unexpected checkpoints")
    comparisons = document["report"].get("checkpoints")
    require(isinstance(comparisons, dict) and set(comparisons) == set(PHASES),
            "Run has missing FRR comparisons")
    require({part["id"] for part in payload["partitions"]} == set(PEERS), "Unexpected replay peers")
    offsets = dict.fromkeys(PEERS, 0)
    marks = {}
    previous = -1
    for phase in PHASES:
        mark = document["checkpoints"][phase]
        fields(mark, ("sequence", "at_ms", "cutoff"))
        index = mark["sequence"]
        require(type(index) is int and 0 <= index < len(events) and mark["at_ms"] == times[index],
                "Invalid checkpoint observation time")
        require(index > previous, "Checkpoints must follow capture order")
        previous = index
        comparison = comparisons[phase]
        require(mark["cutoff"] == comparison["cutoff"], "Checkpoint cursor differs from FRR comparison")
        peers = comparison["peers"]
        require(set(peers) == set(PEERS) and all(
            peer["passed"] is True and peer["scenario_matches"] is True
            and peer["coverage"]["status"] == "complete"
            and not (peer["missing"] or peer["extra"] or peer["attribute_differences"])
            for peer in peers.values()), "Incomplete FRR comparisons")
        require(replay_at(document, sequence=index)["manifest"]["state_sha256"] == comparison["state_sha256"],
                "Checkpoint state digest differs from FRR comparison")
        marks[index] = mark["cutoff"]
    require(len(marks) == len(PHASES), "Checkpoints must identify distinct events")
    for index, event in enumerate(events):
        key = event["partition"]
        require(event["offset"] == offsets[key] + 1, "Run has a discontinuous journal")
        offsets[key] = event["offset"]
        if index in marks:
            require(marks[index] == offsets, "Checkpoint cursor differs from recorded events")
    require(len(json_bytes(document)) <= HISTORY_LIMIT, "Run exceeds the prototype storage limit")
    return document


def metadata(document):
    return {"id": document["job"]["id"], "label": document["job"]["config"]["label"],
            "created_ms": document["job"]["created_ms"], "from_ms": document["events_ms"][0],
            "to_ms": document["events_ms"][-1]}


def event_history(document, start=None, end=None, *, page=0):
    times = document["events_ms"]
    start = times[0] if start is None else start
    end = times[-1] if end is None else end
    require(0 <= start <= end < 2**53 and start <= times[-1] and end >= times[0], "Invalid history range")
    width = max(250, (end - start + 12) // 12)
    buckets = [{"from_ms": lo, "to_ms": min(lo + width - 1, end), "upsert": 0, "withdraw": 0}
               for lo in range(start, end + 1, width)]
    events = []
    for sequence, (at, event) in enumerate(zip(times, document["bundle"]["payload"]["events"])):
        if at < start or at > end:
            continue
        if event["op"] in OPERATIONS:
            buckets[(at - start) // width][event["op"]] += 1
            events.append({"sequence": sequence, "at_ms": at, **event})
    offset = page * DETAIL_LIMIT
    return {"buckets": buckets, "events": events[offset:offset + DETAIL_LIMIT],
            "total": len(events), "from_ms": start, "to_ms": end}


def replay_at(document, *, at=None, sequence=None):
    from bisect import bisect_right
    bundle = document["bundle"]
    payload = bundle["payload"]
    times = document["events_ms"]
    require(at is None or sequence is None, "Choose a timestamp or a specific event")
    if sequence is None:
        at = times[-1] if at is None else at
        require(times[0] <= at <= times[-1], "Replay time is outside the indexed observation window")
        sequence = bisect_right(times, at) - 1
    else:
        require(0 <= sequence < len(times), "Unknown event sequence")
        at = times[sequence]
    cutoff = {part["id"]: part["baseline"]["offset"] for part in payload["partitions"]}
    for event in payload["events"][:sequence + 1]:
        cutoff[event["partition"]] = event["offset"]
    tenant = payload["partitions"][0]["view"]["tenant"]
    return {"at_ms": at, "sequence": sequence, **replay(bundle, {"generation": payload["generation"],
                                                               "tenant": tenant, "cutoff": cutoff})}
