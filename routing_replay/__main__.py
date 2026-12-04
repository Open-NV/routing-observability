import argparse
import json
import sys

from .format import EvidenceError, read_json
from .replay import replay


def main():
    parser = argparse.ArgumentParser(description="Replay a local IPv4 observation bundle at an inclusive cutoff.")
    parser.add_argument("bundle")
    parser.add_argument("request")
    args = parser.parse_args()
    try:
        result = replay(read_json(args.bundle), read_json(args.request))
        print(json.dumps(result, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, RecursionError) as exc:
        code = exc.code if isinstance(exc, EvidenceError) else "invalid_evidence"
        print(json.dumps({"error": code, "message": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
