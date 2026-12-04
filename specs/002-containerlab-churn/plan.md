# Plan · Isolated BGP churn

Build one Compose service containing containerlab and a disposable Docker engine. Give the outer container a private network namespace with no uplink. Load a pinned FRR image through the engine's Unix socket using the Compose CLI. Containerlab creates three Linux nodes and two point-to-point links entirely inside this environment. Reserve privileged operation for this opt-in test harness.

Run two eBGP peers against one observer. Use FRR's JSON per-neighbor table as the oracle, waiting for established sessions, a baseline, overlapping announcements, withdrawal and baseline restoration. Perform an interrupted-run restore and a second full exercise before teardown. Record verified platforms and limitations in lab/README.md.
