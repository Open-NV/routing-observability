# Prototype artifact contract

`manifest.json` identifies format version 1, a run, pre-action byte positions and boundaries for the five fixed phases, original input hashes and derived output hashes. `stream.bmp` contains the single captured BMP connection. `frr-PHASE-PEER.json` stores the unmodified FRR responses. The verifier derives `bundle.json`, `request-PHASE.json` and `report.json` in a new output directory. Reports include missing and extra prefixes, both attribute values for mismatches and a per-peer coverage result. Nonzero exit indicates invalid evidence or disagreement.

Version 2 carries the three-connection gap scenario. `stream-1.bmp` through
`stream-3.bmp` are ordered by connection. The hashed `closed-1.json` and
`closed-2.json` record collector-confirmed closures and the byte lengths at
closure. Each closure contributes a loss event to both replay partitions.
Frame identity includes the connection number. Offsets remain contiguous per
partition across all three epochs. The manifest records the pre-gap
announcement and recovered End-of-RIB boundaries.

FRR summary snapshots accompany the received-route snapshots so the verifier
can reject BGP session resets during the BMP interruption. Gap and partial
checkpoints compare last-known stale state with the pre-gap replay and report
differences from the independently saved FRR table. The first peer to
resynchronize must match FRR while the other remains stale. Full recovery
requires both peers to match FRR with complete coverage and retain the
historical loss interval.
