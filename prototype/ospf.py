"""Sampled OSPFv2 Router-LSA history and area-scoped state."""
from bisect import bisect_right
from ipaddress import IPv4Address, IPv4Network
import json

from routing_replay.format import digest, fields, require

PROFILE = "frr-ospfv2-lsdb"
OBSERVER = "10.77.0.1"
AREAS = {"0.0.0.0": ("a", "10.77.1.2", "192.0.2.250/32"),
         "0.0.0.1": ("b", "10.77.2.2", "198.51.100.250/32")}
PHASES = {"baseline": frozenset(), "area-zero-add": {"0.0.0.0"},
          "area-one-add": set(AREAS), "area-zero-remove": {"0.0.0.1"}, "restored": frozenset()}
MAX_AGE = 3600


def ospf_area(area):
    address = str(IPv4Address(area))
    require(area == address, "Use a dotted-decimal OSPF area ID")
    return address


def link_label(link):
    if link["linkType"] == "Stub Network":
        return str(IPv4Network((link["networkAddress"], link["networkMask"])))
    return link.get("neighborRouterId") or link.get("designatedRouterAddress") or link["linkType"]


def router_lsas(raw):
    require(raw["routerId"] == OBSERVER, "Unexpected OSPF observation router")
    result = {}
    for area, lsas in raw["routerLinkStates"]["areas"].items():
        ospf_area(area)
        rows = {}
        for lsa in lsas:
            require(lsa["lsaType"] == "router-LSA", "Unsupported OSPF LSA type")
            router = str(IPv4Address(lsa["advertisingRouter"]))
            lsid = str(IPv4Address(lsa["linkStateId"]))
            require(router == lsid, "Invalid Router-LSA identity")
            if lsa["lsaAge"] >= MAX_AGE:
                continue
            require(lsid not in rows, "Duplicate Router-LSA")
            links = sorted(lsa["routerLinks"].values(), key=lambda link: json.dumps(link, sort_keys=True))
            require(len(links) == lsa["numOfLinks"], "Incomplete Router-LSA links")
            rows[lsid] = {"area": area, "lsid": lsid, "router": router, "type": 1,
                         "sequence_number": lsa["lsaSeqNumber"], "flags": lsa["flags"],
                         "options": lsa["options"], "links": links,
                         "link_labels": sorted(link_label(link) for link in links)}
        result[area] = rows
    return result


def verify_sample(snapshot, expected):
    rows = router_lsas(snapshot["lsdb"])
    neighbors = snapshot["neighbors"]["neighbors"]
    routes = snapshot["routes"]
    require(set(rows) == set(AREAS), "Both OSPF areas must be observed")
    require(set(neighbors) == {peer for _, peer, _ in AREAS.values()}, "Unexpected OSPF neighbors")
    for area, (_, peer, prefix) in AREAS.items():
        require(len(neighbors[peer]) == 1 and neighbors[peer][0]["converged"] == "Full",
                f"Neighbor {peer} is not Full")
        require(set(rows[area]) == {OBSERVER, peer}, f"Unexpected Router-LSAs in area {area}")
        for scope, lsas in rows.items():
            origins = {lsa["router"] for lsa in lsas.values() if prefix in lsa["link_labels"]}
            require(origins == ({peer} if scope == area and area in expected else set()),
                    f"Unexpected stub link {prefix} in Router-LSAs for area {scope}")
        require((prefix in routes) == (area in expected), f"FRR SPF route disagrees for {prefix}")
        if area in expected:
            route = routes[prefix]
            require(route["area"] == area and route["routeType"] == "N" and
                    any(hop.get("advertisedRouter") == peer for hop in route["nexthops"]),
                    f"FRR SPF route is not intra-area from {peer}")
    return rows


def summarize(samples):
    require(isinstance(samples, list) and len(samples) == len(PHASES), "Incomplete OSPF capture")
    report = {}
    last_time = 0
    for (phase, expected), sample in zip(PHASES.items(), samples):
        fields(sample, ("phase", "at_ms", "lsdb", "neighbors", "routes"))
        require(sample["phase"] == phase and type(sample["at_ms"]) is int
                and last_time < sample["at_ms"] < 2**53, "Invalid OSPF checkpoint order or time")
        last_time = sample["at_ms"]
        rows = verify_sample(sample, expected)
        report[phase] = {"at_ms": last_time, "areas": {
            area: {"router_lsas": len(rows[area]), "stub_route_present": area in expected}
            for area in AREAS}}
    return {"passed": True, "scope": "sampled-ospfv2-router-lsa", "checkpoints": report}


def metadata(document):
    samples = document["samples"]
    return {"from_ms": samples[0]["at_ms"], "to_ms": samples[-1]["at_ms"]}


def catalog(document):
    return {"areas": sorted(router_lsas(document["samples"][0]["lsdb"])),
            "checkpoints": {sample["phase"]: {"at_ms": sample["at_ms"], "sequence": i}
                            for i, sample in enumerate(document["samples"])}}


def changes(document, area):
    previous = None
    for sequence, sample in enumerate(document["samples"]):
        observed = router_lsas(sample["lsdb"]).get(area)
        if observed is not None and previous is not None:
            for lsid in sorted(set(previous) | set(observed)):
                old, new = previous.get(lsid), observed.get(lsid)
                if old and new and all(old[key] == new[key] for key in ("flags", "options", "links")):
                    continue
                added = sorted(set(new["link_labels"] if new else ()) - set(old["link_labels"] if old else ()))
                removed = sorted(set(old["link_labels"] if old else ()) - set(new["link_labels"] if new else ()))
                row = new or old
                yield {"at_ms": sample["at_ms"], "sequence": sequence,
                       "op": "upsert" if new else "withdraw", "kind": "Update" if old and new else
                       ("Install" if new else "Remove"), "lsa": row,
                       "added": added, "removed": removed}
        previous = observed


def replay_at(document, area, *, at=None, sequence=None):
    samples = document["samples"]
    require(at is None or sequence is None, "Choose a time or a specific checkpoint")
    times = [sample["at_ms"] for sample in samples]
    if sequence is None:
        at = times[-1] if at is None else at
        require(times[0] <= at <= times[-1], "Replay time is outside the indexed observation window")
        sequence = bisect_right(times, at) - 1
    else:
        require(0 <= sequence < len(times), "Unknown OSPF checkpoint")
        at = times[sequence]
    observed = router_lsas(samples[sequence]["lsdb"]).get(area)
    rows = [observed[key] for key in sorted(observed)] if observed is not None else []
    return {"at_ms": at, "sequence": sequence, "sampled_at_ms": times[sequence],
            "lsas": rows, "coverage": [{"area": area, "status": "sampled" if observed is not None else "uncovered"}],
            "manifest": {"state_sha256": digest(rows), "scope": "sampled-ospfv2-router-lsa",
                         "area": area, "snapshot": samples[sequence]["phase"]}}
