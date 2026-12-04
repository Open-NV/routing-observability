# Implementation plan · Passive BMP replay prototype

Approved through [PR #9](https://github.com/Open-NV/routing-observability/pull/9) at `f548b809b9da40bae35b866c7b3067ee04aff117`. [Spec](spec.md)

## Technical context

Python 3.11 standard library, existing pinned FRR and containerlab, and the pinned Python image used for the offline test. Use bounded local files. Qualify one lab observer and two IPv4 peers with unittest and the real churn lab.

## Constitution check

- Keep the approved spec unchanged and track outstanding acceptance work in tasks.
- Use the existing isolated lab and a dedicated unprivileged receiver. Keep the offline command independent of Docker.
- Preserve original stream bytes, frame offsets, coverage and separate FRR snapshots.
- Keep the implementation PR open for prototype feedback. The three independent reviews apply to a code merge.

## Phases

1. Live healthy-stream prototype. Capture one BMP connection and wait for both peer dumps. Gate each churn action on the next BMP route operation, record its raw byte cutoff, then save FRR's original per-peer JSON.
2. Decode and compare offline. Produce the existing replay schema and verify all ten peer/checkpoint results. Validate artifact hashes before using inputs.
3. Capture a deliberate TCP close, interrupt the first replacement dump after its first Route Monitoring frame, and qualify per-peer recovery after each End-of-RIB. Run another fresh lab instance and negative acceptance cases. Record open work explicitly.

## Project structure

`lab/bmp_lab.py` operates the lab and `lab/bmp_collect.py` receives TCP. `routing_replay/bmp.py` decodes and reconstructs journals. `routing_replay/bmp_artifact.py` verifies and compares portable evidence. The existing replay command is the reducer.
