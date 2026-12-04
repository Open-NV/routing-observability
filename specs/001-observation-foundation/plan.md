# Implementation plan · Offline IPv4 replay

Approved [Spec 001](spec.md) and constitution at 1a6def8. Implement on branch 001-offline-replay.

## Technical context

Use Python 3.11+ and the standard library, a bounded JSON file and a module CLI. A versioned document contains an inventory, per-view checkpoints and a capture journal. Validate file integrity and identities before reduction. Reduce each selected partition independently through its inclusive cutoff. Emit a sorted path view and a reproducible manifest.

## Constitution check

Human approval covers both normative documents. The CLI uses local regular files and requires no daemon, network, secrets or socket permissions. Test all stories with synthetic data, an independent expected-state oracle and a network-disabled runner. Submit the code and tests to all three reviewers at the same base and head. The optional live network follows a separate spec.

## Structure and sequence

Implement input and query validation in routing_replay/format.py, transitions in routing_replay/replay.py and the command in routing_replay/__main__.py. Store cases in fixtures/ and executable evidence in tests/. Run tests in CI as an unprivileged process with networking disabled. Derive compatibility from explicit format and reducer versions. No third-party runtime packages are required.

Research and design artifacts: [decisions](research.md), [data model](data-model.md), [CLI and format](contracts/replay.md), [quickstart](quickstart.md).
