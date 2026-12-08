"""Project an AS filter over recorded BGP observations."""
from dataclasses import dataclass

from routing_replay.bmp import PEERS
from routing_replay.format import require
from routing_replay.replay import ViewState

MAX_ASN = 4294967295
AS_MATCHES = ("peer", "origin", "path")


@dataclass(frozen=True)
class ASFilter:
    asn: int
    match: str

    def __post_init__(self):
        require(type(self.asn) is int and 1 <= self.asn <= MAX_ASN,
                "ASN must be between 1 and 4294967295")
        require(self.match in AS_MATCHES, "AS match must be peer, origin or path")

    def includes(self, peer_asn, path):
        if self.match == "peer":
            return self.asn == peer_asn
        if not path:
            return False
        sequence = path["as_path"]
        if self.match == "origin":
            return bool(sequence and self.asn == sequence[-1])
        return self.asn in sequence


def peer_asns(payload):
    # The lab decoder validates the remote ASN against the BMP peer header.
    by_address = {address: asn for address, asn, _ in PEERS.values()}
    return {part["id"]: by_address.get(part["view"]["peer"]) for part in payload["partitions"]}


def as_inventory(payload):
    peers = peer_asns(payload)
    path_asns = {asn for part in payload["partitions"] for path in part["baseline"]["paths"]
                 for asn in path["as_path"]}
    path_asns.update(asn for event in payload["events"] for asn in event.get("path", {}).get("as_path", ()))
    return {"peer_asns": peers, "asns": sorted(path_asns | {asn for asn in peers.values() if asn is not None})}


def route_events(payload, as_filter=None, *, with_prior_path=False):
    """Yield original sequence numbers and attribute withdrawals to the preceding observed path."""
    peers = peer_asns(payload)
    track_paths = with_prior_path or (as_filter is not None and as_filter.match != "peer")
    # The timed capture contract requires contiguous per-peer journals.
    parts = {part["id"]: part for part in payload["partitions"]}
    states = {key: ViewState(part["baseline"]) for key, part in parts.items()} if track_paths else {}
    seen = set()
    for index, event in enumerate(payload["events"]):
        peer = event["partition"]
        operation = event["op"]
        path = event.get("path")
        if track_paths:
            state = states[peer]
            if operation == "withdraw" and not state.stale:
                previous = state.paths.get(event["prefix"])
                path = previous[0] if previous else None
            identity = (peer, event["capture"])
            if identity not in seen and event["offset"] > parts[peer]["baseline"]["offset"]:
                state.apply(event)
            seen.add(identity)
        if operation in ("upsert", "withdraw") and (as_filter is None or as_filter.includes(peers[peer], path)):
            if with_prior_path and operation == "withdraw":
                event = {**event, "prior_path": path}
            yield index, event
