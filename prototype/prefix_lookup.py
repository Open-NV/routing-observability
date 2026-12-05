"""Investigate a prefix at a saved BGP observation cutoff."""
from collections import deque
from ipaddress import IPv4Address, IPv4Network
import re

from routing_replay.bmp import OBSERVER_ASN, ROUTER_ID
from routing_replay.format import require

from .as_scope import peer_asns, route_events
from .model import PROFILE, replay_at

RESULT_LIMIT = 100


def parse_target(value):
    require(isinstance(value, str) and 0 < len(value) <= 32, "Enter an IPv4 prefix or address")
    try:
        if "/" in value:
            require(re.fullmatch(r"[0-9.]+/[0-9]{1,2}", value), "Use an IPv4 prefix in CIDR notation")
            return IPv4Network(value)
        return IPv4Address(value)
    except ValueError as error:
        raise ValueError("Enter an IPv4 network such as 203.0.113.0/24 or an address such as 203.0.113.10") from error


def origin_asn(path):
    return path["as_path"][-1] if path and path["as_path"] else None


def investigate(document, value, *, at=None, sequence=None):
    require(document["job"]["config"]["profile"] == PROFILE, "Prefix search uses BGP captures")
    target = parse_target(value)
    address_query = isinstance(target, IPv4Address)

    def matches(prefix):
        return target in IPv4Network(prefix) if address_query else prefix == str(target)

    payload = document["bundle"]["payload"]
    result = replay_at(document, at=at, sequence=sequence)
    peers = peer_asns(payload)
    coverage = {scope["partition"]: scope for scope in result["coverage"]}
    observations = [
        {"partition": part["id"], "observer_ip": part["view"]["router"], "peer_ip": part["view"]["peer"],
         "observer_asn": OBSERVER_ASN if part["view"]["router"] == ROUTER_ID else None,
         "peer_asn": peers[part["id"]], "coverage": coverage[part["id"]]["status"],
         "vrf": part["view"]["vrf"], "stage": part["view"]["stage"]}
        for part in payload["partitions"]
    ]
    scopes = {observation["partition"]: observation for observation in observations}
    paths = [{**scopes[row["partition"]], "prefix": row["prefix"], "next_hop": row["next_hop"],
              "as_path": row["as_path"], "origin_asn": origin_asn(row), "stale": row["stale"]}
             for row in result["paths"] if matches(row["prefix"])]
    paths.sort(key=lambda row: (-IPv4Network(row["prefix"]).prefixlen, row["prefix"],
                                row["observer_ip"], row["peer_ip"]))
    observed = [row for row in paths if not row["stale"]]
    history = deque(maxlen=RESULT_LIMIT)
    event_count = 0
    times = document["events_ms"]
    for index, event in route_events(payload, with_prior_path=True):
        if index > result["sequence"]:
            break
        prefix = event["path"]["prefix"] if event["op"] == "upsert" else event["prefix"]
        if not matches(prefix):
            continue
        path = event.get("path") or event.get("prior_path")
        history.append({**scopes[event["partition"]], "sequence": index, "at_ms": times[index],
                        "op": event["op"], "prefix": prefix, "origin_asn": origin_asn(path),
                        "as_path": path["as_path"] if path else None})
        event_count += 1
    return {"target": str(target), "match": "covering" if address_query else "exact",
            "at_ms": result["at_ms"], "sequence": result["sequence"], "observations": observations,
            "origin_asns": sorted({row["origin_asn"] for row in observed if row["origin_asn"] is not None}),
            "observing_asns": sorted({row["observer_asn"] for row in observed if row["observer_asn"] is not None}),
            "paths": paths[:RESULT_LIMIT], "path_count": len(paths),
            "events": list(reversed(history)), "event_count": event_count}
