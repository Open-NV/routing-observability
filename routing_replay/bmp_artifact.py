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

from .bmp import (DECODER_VERSION, PEERS, PHASES, PREFIX, SOURCE_VERSION, decode,
                  next_boundary, request_at)
from .format import MAX_BYTES, fields, path_record, require, unique_pairs
from .replay import replay

RECEIVER_VERSION = "opennv-bmp-receiver 1"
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


def compare(result, phase, snapshots):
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
        scenario = {baseline} | ({PREFIX} if peer in ADVERTISERS[phase] else set())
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


def publish(directory, files):
    directory.mkdir()
    for name, raw in files.items():
        (directory / name).write_bytes(raw)


def seal(directory, raw_inputs, run_id, boundaries, sender, frontiers):
    passed, outputs = reproduce(raw_inputs, run_id, boundaries, frontiers)
    manifest = {"version": 1, "run": run_id, "sender": sender, "connection": 1,
                "versions": {"source": SOURCE_VERSION, "decoder": DECODER_VERSION, "receiver": RECEIVER_VERSION},
                "boundaries": boundaries, "pre_action": frontiers, "inputs": hashes(raw_inputs), "outputs": hashes(outputs)}
    publish(directory, {**raw_inputs, **outputs, "manifest.json": json_bytes(manifest)})
    return passed


def verify(directory, output_directory):
    manifest = parse(read_bytes(directory / "manifest.json"))
    fields(manifest, ("version", "run", "sender", "connection", "versions", "boundaries", "pre_action", "inputs", "outputs"))
    require(type(manifest["version"]) is int and manifest["version"] == 1 and
            manifest["connection"] == 1, "Unsupported artifact version or connection count")
    expected = {"stream.bmp"} | {snapshot_name(phase, peer) for phase in PHASES for peer in PEERS}
    require(isinstance(manifest["inputs"], dict) and set(manifest["inputs"]) == expected,
            "Unexpected artifact inputs")
    ipaddress.IPv4Address(manifest["sender"])
    require(manifest["versions"] == {"source": SOURCE_VERSION, "decoder": DECODER_VERSION,
                                     "receiver": RECEIVER_VERSION}, "Unsupported evidence versions")
    raw_inputs = {name: read_bytes(directory / name) for name in expected}
    require(hashes(raw_inputs) == manifest["inputs"], "Artifact input SHA-256 mismatch")
    passed, outputs = reproduce(raw_inputs, manifest["run"], manifest["boundaries"], manifest["pre_action"])
    require(hashes(outputs) == manifest["outputs"], "Regenerated evidence differs from manifest")
    saved_outputs = {name: read_bytes(directory / name) for name in outputs}
    require(hashes(saved_outputs) == manifest["outputs"], "Stored output SHA-256 mismatch")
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
