"""Seal and verify the timing sidecar and the original portable BMP evidence."""
import argparse
import hashlib
from pathlib import Path
import tempfile
import sys

from routing_replay.bmp_artifact import read_bytes, verify as verify_bmp
from routing_replay.format import require
from .model import atomic_json, from_capture, read_json, validate_run

BOUND_FILES = ("manifest.json", "timing.tsv", "run.json")


def checksum_manifest(directory):
    return {"version": 1, "sha256": {name: hashlib.sha256(read_bytes(directory / name)).hexdigest()
                                    for name in BOUND_FILES}}


def rebuild(directory, job, timing):
    return validate_run(from_capture(job, read_json(directory / "bundle.json"),
                                     read_bytes(directory / "stream.bmp"), timing,
                                     read_json(directory / "manifest.json"), read_json(directory / "report.json")))


def seal_timed(directory, job, timing):
    size = (directory / "stream.bmp").stat().st_size
    reads = []
    for line in timing.splitlines(keepends=True):
        end = int(line.split()[0])
        if end > size:
            break
        reads.append(line)
    timing = b"".join(reads)
    document = rebuild(directory, job, timing)
    (directory / "timing.tsv").write_bytes(timing)
    atomic_json(directory / "run.json", document)
    atomic_json(directory / "prototype-manifest.json", checksum_manifest(directory))


def verify_timed(directory):
    require(read_json(directory / "prototype-manifest.json") == checksum_manifest(directory),
            "Timed evidence SHA-256 mismatch")
    with tempfile.TemporaryDirectory() as temp:
        require(verify_bmp(directory, Path(temp) / "replay"), "BMP evidence did not match FRR")
    document = read_json(directory / "run.json")
    require(document == rebuild(directory, document["job"], read_bytes(directory / "timing.tsv")),
            "Timed evidence disagrees with the BMP capture")
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    try:
        verify_timed(args.capture)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        print(f"Invalid timed capture: {exc}", file=sys.stderr)
        return 1
    print("Timed journal, portable BMP evidence and FRR comparison verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
