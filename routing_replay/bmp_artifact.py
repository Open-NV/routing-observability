"""Verify a portable lab capture and reproduce its replay without networking."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import sys

from .bmp import (DECODER_VERSION, MAX_EVENTS, MAX_JOURNAL_BYTES, PEERS, PHASES, PREFIX, SOURCE_VERSION, TENANT, decode,
                  next_boundary, request_at)
from .format import MAX_BYTES, digest, fields, path_record, require, unique_pairs
from .replay import replay

RECEIVER_VERSION = "opennv-bmp-receiver 1"
GAP_ADVERTISERS = {"before-gap": {"a"}, "during-gap": {"b"}, "partial-dump": {"b"}, "recovered": {"b"}}
VERSIONS = {"source": SOURCE_VERSION, "decoder": DECODER_VERSION, "receiver": RECEIVER_VERSION}

ADVERTISERS = {"baseline": set(), "a-announces": {"a"}, "both-advertise": {"a", "b"},
               "a-withdraws": {"b"}, "restored": set()}


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def read_bytes(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), f"Expected regular file: {path.name}")
        raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, f"Evidence exceeds 8 MiB: {path.name}")
    return raw


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique_pairs)


def hashes(files):
    return {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}


def snapshot_name(phase, peer):
    return f"frr-{phase}-{peer}.json"


def expected_paths(raw):
    routes = parse(raw)["receivedRoutes"]
    require(isinstance(routes, dict), "Invalid FRR received-routes snapshot")
    paths = {}
    for prefix, value in routes.items():
        path = {"prefix": prefix, "next_hop": value["nextHop"],
                "as_path": [int(n) for n in value["path"].split()]}
        path_record(path)
        require(value.get("prefix", prefix) == prefix, "FRR snapshot prefix mismatch")
        paths[prefix] = path
    return paths


def compare(result, phase, snapshots, advertisers=ADVERTISERS):
    reports = {}
    coverage = {c["partition"]: c for c in result["coverage"]}
    for peer, (address, asn, baseline) in PEERS.items():
        expected = expected_paths(snapshots[snapshot_name(phase, peer)])
        actual = {p["prefix"]: {field: p[field] for field in ("prefix", "as_path", "next_hop")}
                  for p in result["paths"] if p["partition"] == peer}
        missing = sorted(expected.keys() - actual.keys())
        extra = sorted(actual.keys() - expected.keys())
        differences = {p: {"expected": expected[p], "actual": actual[p]}
                       for p in sorted(expected.keys() & actual.keys()) if expected[p] != actual[p]}
        scenario = {baseline} | ({PREFIX} if peer in advertisers[phase] else set())
        scenario_matches = expected == {prefix: {"prefix": prefix, "next_hop": address, "as_path": [asn]}
                                        for prefix in scenario}
        status = coverage[peer]["status"]
        reports[peer] = {"missing": missing, "extra": extra, "attribute_differences": differences,
                         "scenario_matches": scenario_matches, "coverage": coverage[peer],
                         "passed": bool(scenario_matches and status == "complete" and
                                        not (missing or extra or differences))}
    return reports


def reproduce(raw_inputs, run_id, boundaries, frontiers):
    require(isinstance(run_id, str) and re.fullmatch("[a-f0-9]{32}", run_id), "Invalid capture identity")
    require(isinstance(boundaries, dict) and set(boundaries) == PHASES.keys(),
            "Missing or unexpected checkpoint boundary")
    require(isinstance(frontiers, dict) and set(frontiers) == PHASES.keys()
            and all(type(n) is int for n in frontiers.values()) and frontiers["baseline"] == 0,
            "Missing or invalid pre-action byte positions")
    bundle, journal = decode(raw_inputs["stream.bmp"], run_id)
    outputs = {"bundle.json": json_bytes(bundle)}
    require(len(outputs["bundle.json"]) <= MAX_BYTES, "Derived replay bundle exceeds 8 MiB")
    report = {}
    start = 0
    for phase in PHASES:
        boundary = boundaries[phase]
        require(type(boundary) is int and boundary == next_boundary(journal, phase, start, frontiers[phase]),
                f"Unverified BMP boundary for {phase}")
        request = request_at(run_id, journal, boundary)
        outputs[f"request-{phase}.json"] = json_bytes(request)
        result = replay(bundle, request)
        report[phase] = {"cutoff": request["cutoff"], "pre_action_byte": frontiers[phase],
                         "witness_end_byte": boundary, "state_sha256": result["manifest"]["state_sha256"],
                         "peers": compare(result, phase, raw_inputs)}
        start = boundary
    require(not any(end > start for end, _ in journal), "Extra BMP operations after final boundary")
    passed = all(p["passed"] for phase in report.values() for p in phase["peers"].values())
    outputs["report.json"] = json_bytes({"passed": passed, "checkpoints": report})
    require(all(len(raw) <= MAX_BYTES for raw in outputs.values()), "Derived evidence exceeds 8 MiB")
    return passed, outputs


def gap_inputs():
    return ({f"stream-{n}.bmp" for n in (1, 2, 3)} |
            {f"closed-{n}.json" for n in (1, 2)} |
            {snapshot_name(phase, peer) for phase in GAP_ADVERTISERS for peer in (*PEERS, "summary")})


def check_gap_sessions(raw_inputs):
    counts = {}
    for phase in GAP_ADVERTISERS:
        sessions = parse(raw_inputs[snapshot_name(phase, "summary")])["peers"]
        require(set(sessions) == {address for address, _, _ in PEERS.values()}, "Unexpected FRR peers")
        for peer, (address, asn, _) in PEERS.items():
            state = sessions[address]
            counters = tuple(state[k] for k in ("connectionsEstablished", "connectionsDropped"))
            require(all(type(n) is int and n >= 0 for n in counters)
                    and counters[0] >= 1 and state["state"] == "Established"
                    and state["remoteAs"] == asn and state["pfxSnt"] == 0,
                    f"Invalid FRR session evidence for {peer} at {phase}")
            require(counts.setdefault(peer, counters) == counters,
                    f"BGP session changed for {peer} during BMP interruption")
    return {peer: dict(zip(("connections_established", "connections_dropped"), row))
            for peer, row in counts.items()}


def gap_journal(raw_inputs, run_id, boundaries, frontiers):
    require(isinstance(boundaries, dict) and set(boundaries) == {"before-gap", "recovered"}
            and all(type(n) is int for n in boundaries.values()), "Missing or invalid gap boundaries")
    require(isinstance(frontiers, dict) and set(frontiers) == {"a-announces"}
            and type(frontiers["a-announces"]) is int, "Missing pre-gap command boundary")

    events = []
    size = 0

    def append(event):
        nonlocal size
        size += len(json_bytes(event))
        require(size <= MAX_JOURNAL_BYTES and len(events) < MAX_EVENTS, "Combined BMP journal exceeds limit")
        events.append(event)

    offsets = dict.fromkeys(PEERS, 0)
    epochs = dict.fromkeys(PEERS, 0)
    cutoffs = {}
    for n in (1, 2, 3):
        raw = raw_inputs[f"stream-{n}.bmp"]
        bundle, journal = decode(raw, run_id, connection=n)
        if n == 1:
            baseline = next_boundary(journal, "baseline", 0, 0)
            require(baseline is not None, "Missing pre-gap baseline")
            witness = next_boundary(journal, "a-announces", baseline, frontiers["a-announces"])
            require(witness == boundaries["before-gap"], "Unverified pre-gap announcement")
        elif n == 2:
            rows = [(end, event["op"]) for end, event in journal if event["op"] != "sync_begin"]
            require(rows == [(len(raw), "sync_row")], "Interrupted dump must end at its first sync row before EOR")
            witness = len(raw)
        else:
            witness = next_boundary(journal, "baseline", 0, 0)
            require(witness == boundaries["recovered"], "Unverified recovery End-of-RIB markers")
            require(all(event["op"] in ("sync_begin", "sync_row", "sync_end") for _, event in journal),
                    "Unexpected route change during replacement dump")
        require(all(end <= witness for end, _ in journal), "Unexpected route operations beyond gap checkpoint")
        first_eor = False
        for _, event in journal:
            peer = event["partition"]
            offsets[peer] += 1
            epochs[peer] = n
            append({**event, "offset": offsets[peer]})
            if n == 3 and event["op"] == "sync_end" and not first_eor:
                cutoffs["first-peer-resynced"] = offsets.copy()
                first_eor = True
        cutoffs[{1: "before-gap", 2: "partial-dump", 3: "recovered"}[n]] = offsets.copy()
        if n in (1, 2):
            marker = parse(raw_inputs[f"closed-{n}.json"])
            fields(marker, ("reason", "bytes"))
            reason = "requested-disconnect" if n == 1 else "first-route-frame"
            require(marker["reason"] == reason and type(marker["bytes"]) is int and marker["bytes"] == len(raw),
                    f"Unverified BMP connection {n} closure")
            for peer in PEERS:
                offsets[peer] += 1
                append({"capture": f"{run_id}:closed-{n}:{peer}", "partition": peer,
                        "offset": offsets[peer], "epoch": epochs[peer], "op": "loss"})
            if n == 1:
                cutoffs["during-gap"] = offsets.copy()
    payload = bundle["payload"]
    payload["events"] = events
    for partition in payload["partitions"]:
        partition["end"] = offsets[partition["id"]]
    return {"payload": payload, "sha256": digest(payload)}, cutoffs


def reproduce_gap(raw_inputs, run_id, boundaries, frontiers):
    require(isinstance(run_id, str) and re.fullmatch("[a-f0-9]{32}", run_id), "Invalid capture identity")
    require(set(raw_inputs) == gap_inputs(), "Unexpected gap artifact inputs")
    require(sum(len(raw_inputs[f"stream-{n}.bmp"]) for n in (1, 2, 3)) <= MAX_BYTES,
            "Combined BMP streams exceed 8 MiB")
    bundle, cutoffs = gap_journal(raw_inputs, run_id, boundaries, frontiers)
    outputs = {"bundle.json": json_bytes(bundle)}
    require(len(outputs["bundle.json"]) <= MAX_BYTES, "Derived replay bundle exceeds 8 MiB")
    sessions = check_gap_sessions(raw_inputs)
    report = {}
    baseline_paths = []
    qualified = []
    for phase, cutoff in cutoffs.items():
        request = {"generation": run_id, "tenant": TENANT, "cutoff": cutoff}
        outputs[f"request-{phase}.json"] = json_bytes(request)
        result = replay(bundle, request)
        statuses = {c["partition"]: c["status"] for c in result["coverage"]}
        if phase == "before-gap":
            baseline_paths = [{**p, "stale": True} for p in result["paths"]]
        checkpoint = {"cutoff": cutoff, "state_sha256": result["manifest"]["state_sha256"],
                      "coverage": result["coverage"]}
        if phase == "first-peer-resynced":
            complete = {peer for peer, status in statuses.items() if status == "complete"}
            pending = set(PEERS) - complete
            # The held FRR state is the same at both EOR boundaries.
            peers = compare(result, "recovered", raw_inputs, GAP_ADVERTISERS)
            stale = [p for p in result["paths"] if p["partition"] in pending]
            passed = (len(complete) == 1 and all(peers[p]["passed"] for p in complete)
                      and stale == [p for p in baseline_paths if p["partition"] in pending])
            checkpoint["peers"] = peers
        else:
            peers = compare(result, phase, raw_inputs, GAP_ADVERTISERS)
            checkpoint["peers"] = peers
            if phase in ("during-gap", "partial-dump"):
                stale = result["paths"] == baseline_paths
                passed = (stale and set(statuses.values()) == {"incomplete"}
                          and all(p["scenario_matches"] and not p["passed"] for p in peers.values()))
                checkpoint["stale_matches_pre_gap"] = stale
            else:
                passed = all(p["passed"] for p in peers.values())
                if phase == "recovered":
                    passed = passed and all(
                        any(i["reason"] == "capture_loss" and i["start"] <= cutoffs["during-gap"][c["partition"]]
                            <= i["end"] for i in c["intervals"] if i["end"] is not None)
                        for c in result["coverage"])
        checkpoint["qualification_passed"] = passed
        report[phase] = checkpoint
        qualified.append(passed)
    passed = all(qualified)
    outputs["report.json"] = json_bytes({"passed": passed, "bgp_sessions": sessions, "checkpoints": report})
    require(all(len(raw) <= MAX_BYTES for raw in outputs.values()), "Derived evidence exceeds 8 MiB")
    return passed, outputs


def publish(directory, files):
    directory.mkdir()
    for name, raw in files.items():
        (directory / name).write_bytes(raw)


def seal(directory, raw_inputs, run_id, boundaries, sender, frontiers, *, gap=False):
    reproduce_artifact = reproduce_gap if gap else reproduce
    passed, outputs = reproduce_artifact(raw_inputs, run_id, boundaries, frontiers)
    manifest = {"version": 2 if gap else 1, "run": run_id, "sender": sender, "connection": 3 if gap else 1,
                "versions": VERSIONS,
                "boundaries": boundaries, "pre_action": frontiers, "inputs": hashes(raw_inputs), "outputs": hashes(outputs)}
    publish(directory, {**raw_inputs, **outputs, "manifest.json": json_bytes(manifest)})
    return passed


def verify(directory, output_directory=None):
    manifest = parse(read_bytes(directory / "manifest.json"))
    fields(manifest, ("version", "run", "sender", "connection", "versions", "boundaries", "pre_action", "inputs", "outputs"))
    version, count = manifest["version"], manifest["connection"]
    require(type(version) is int and type(count) is int and (version, count) in ((1, 1), (2, 3)),
            "Unsupported artifact version or connection count")
    expected = gap_inputs() if version == 2 else (
        {"stream.bmp"} | {snapshot_name(phase, peer) for phase in PHASES for peer in PEERS})
    require(isinstance(manifest["inputs"], dict) and set(manifest["inputs"]) == expected,
            "Unexpected artifact inputs")
    ipaddress.IPv4Address(manifest["sender"])
    require(manifest["versions"] == VERSIONS, "Unsupported evidence versions")
    raw_inputs = {name: read_bytes(directory / name) for name in expected}
    require(hashes(raw_inputs) == manifest["inputs"], "Artifact input SHA-256 mismatch")
    reproduce_artifact = reproduce_gap if version == 2 else reproduce
    passed, outputs = reproduce_artifact(raw_inputs, manifest["run"], manifest["boundaries"], manifest["pre_action"])
    require(hashes(outputs) == manifest["outputs"], "Regenerated evidence differs from manifest")
    saved_outputs = {name: read_bytes(directory / name) for name in outputs}
    require(hashes(saved_outputs) == manifest["outputs"], "Stored output SHA-256 mismatch")
    if output_directory is not None:
        publish(output_directory, outputs)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        return 0 if verify(args.artifact, args.output) else 1
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        print(f"Invalid BMP artifact: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
