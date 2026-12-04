# Prototype artifact contract

`manifest.json` identifies format version 1, a run, pre-action byte positions and boundaries for the five fixed phases, original input hashes and derived output hashes. `stream.bmp` contains the single captured BMP connection. `frr-PHASE-PEER.json` stores the unmodified FRR responses. The verifier derives `bundle.json`, `request-PHASE.json` and `report.json` in a new output directory. Reports include missing and extra prefixes, both attribute values for mismatches and a per-peer coverage result. Nonzero exit indicates invalid evidence or disagreement.
