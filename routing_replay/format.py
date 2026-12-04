"""Validation for the version 1 local evidence format."""
import hashlib
import ipaddress
import json
import os
import stat

MAX_BYTES = 8 * 1024 * 1024
VIEW_KEYS = ("tenant", "domain", "source", "vrf", "router", "peer", "family", "stage")


class EvidenceError(ValueError):
    def __init__(self, message, code="invalid_evidence"):
        super().__init__(message)
        self.code = code


def require(condition, message, code="invalid_evidence"):
    if not condition:
        raise EvidenceError(message, code)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON field")
        result[key] = value
    return result


def read_json(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "Expected a regular file")
        raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES, "Document exceeds 8 MiB")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)


def digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def fields(obj, required, optional=()):
    require(isinstance(obj, dict), "Expected an object")
    require(set(required) <= obj.keys(), "Missing required field")
    require(obj.keys() <= set(required) | set(optional), "Unsupported field", "unsupported")


def number(value):
    require(type(value) is int and 0 <= value <= 2**63 - 1, "Expected an unsigned 63-bit integer")


def label(value):
    require(isinstance(value, str) and 0 < len(value) <= 256, "Expected a short nonempty string")


def address(value, network=False):
    label(value)
    try:
        parsed = ipaddress.IPv4Network(value) if network else ipaddress.IPv4Address(value)
    except ValueError as exc:
        raise EvidenceError("Invalid IPv4 network or address") from exc
    require(str(parsed) == value, "IPv4 value must be canonical")


def path_record(path):
    fields(path, ("prefix", "next_hop", "as_path"))
    address(path["prefix"], network=True)
    address(path["next_hop"])
    asns = path["as_path"]
    require(isinstance(asns, list) and len(asns) <= 255 and
            all(type(n) is int and 1 <= n <= 4294967295 for n in asns), "Invalid AS path")


def partition(part):
    fields(part, ("id", "view", "end", "baseline"))
    label(part["id"])
    view = part["view"]
    fields(view, VIEW_KEYS)
    for value in view.values():
        label(value)
    require(view["family"] == "ipv4-unicast" and view["stage"] == "pre-policy-adj-rib-in",
            "Unsupported BGP family or stage", "unsupported")
    address(view["router"])
    address(view["peer"])
    number(part["end"])
    baseline = part["baseline"]
    fields(baseline, ("offset", "epoch", "complete", "paths"))
    number(baseline["offset"])
    number(baseline["epoch"])
    require(baseline["offset"] <= part["end"], "Checkpoint is beyond partition end")
    require(type(baseline["complete"]) is bool and isinstance(baseline["paths"], list), "Invalid checkpoint")
    prefixes = set()
    for path in baseline["paths"]:
        path_record(path)
        require(path["prefix"] not in prefixes, "Duplicate baseline NLRI")
        prefixes.add(path["prefix"])


EXTRA = {"upsert": ("path",), "withdraw": ("prefix",), "loss": (), "sync_begin": (),
         "sync_row": ("path",), "sync_end": (), "peer_down": ("restart",)}


def journal_event(event):
    require(isinstance(event, dict), "Expected an event")
    op = event.get("op")
    require(isinstance(op, str) and op in EXTRA, "Unsupported event operation", "unsupported")
    fields(event, ("capture", "partition", "offset", "epoch", "op", *EXTRA[op]), ("observed_at",))
    label(event["partition"])
    label(event["capture"])
    number(event["offset"])
    number(event["epoch"])
    if "observed_at" in event:
        number(event["observed_at"])
    if op in ("upsert", "sync_row"):
        path_record(event["path"])
    if op == "withdraw":
        address(event["prefix"], network=True)
    if op == "peer_down":
        require(event["restart"] in ("none", "unknown", "graceful"), "Invalid restart mode")


def unpack(doc):
    fields(doc, ("sha256", "payload"))
    payload = doc["payload"]
    require(doc["sha256"] == digest(payload), "Bundle SHA-256 mismatch")
    fields(payload, ("schema", "generation", "source_version", "decoder_version", "partitions", "events"))
    require(type(payload["schema"]) is int and payload["schema"] == 1, "Unsupported schema", "unsupported")
    for key in ("generation", "source_version", "decoder_version"):
        label(payload[key])
    require(isinstance(payload["partitions"], list) and isinstance(payload["events"], list), "Expected arrays")
    inventory, views, journals = {}, set(), {}
    for part in payload["partitions"]:
        partition(part)
        pid = part["id"]
        identity = tuple(part["view"][key] for key in VIEW_KEYS)
        require(pid not in inventory and identity not in views, "Duplicate partition or stable view")
        inventory[pid] = part
        views.add(identity)
        journals[pid] = {}
    for event in payload["events"]:
        journal_event(event)
        pid, offset = event["partition"], event["offset"]
        require(pid in inventory and offset <= inventory[pid]["end"], "Event outside declared journal")
        by_offset = journals[pid]
        require(offset not in by_offset or by_offset[offset] == event, "Conflicting cursor contents")
        by_offset[offset] = event
    return payload, inventory, journals
