# Verify offline replay

From the repository root run `python3 -m routing_replay fixtures/incident.json fixtures/request.json`. At the requested cutoff the original route has moved from peer A to peer C, and peer B still advertises its baseline prefix. The output includes the inclusive cutoff, per-view coverage and the digest of the complete selected state.

Run `python3 -m unittest discover -s tests -v` for the independent oracle, error and CLI cases. On a Docker host run the same suite using the network-disabled command in README.md.
