"""Decode bounded FRR IPv4 unicast BMP captures into Spec 001 journals."""
import ipaddress
import json
import struct

from .format import MAX_BYTES, digest, path_record, require

PEERS = {"a": ("10.77.1.2", 64513, "192.0.2.0/24"), "b": ("10.77.2.2", 64514, "198.51.100.0/24")}
PREFIX = "203.0.113.0/24"
ROUTER_ID = "10.77.0.1"
OBSERVER_ASN = 64512
LOCAL_PEER = struct.pack("!BB8x16xI4s", 3, 0, OBSERVER_ASN, ipaddress.IPv4Address(ROUTER_ID).packed)
PHASES = {"baseline": None, "a-announces": ("a", "upsert"), "both-advertise": ("b", "upsert"),
          "a-withdraws": ("a", "withdraw"), "restored": ("b", "withdraw")}
TENANT = "opennv-lab"
SOURCE_VERSION = "FRR 10.7.1 / BMP v3"
DECODER_VERSION = "1"
MAX_FRAME = 65535
MAX_EVENTS = 10000
# Leave room for the two partition headers, provenance and bundle envelope.
MAX_JOURNAL_BYTES = MAX_BYTES - 16 * 1024


class Reader:
    def __init__(self, raw):
        self.raw = memoryview(raw)
        self.pos = 0

    def take(self, size):
        end = self.pos + size
        require(end <= len(self.raw), "Truncated BMP or BGP field")
        value = self.raw[self.pos:end]
        self.pos = end
        return value

    def integer(self, width):
        return int.from_bytes(self.take(width))

    def __bool__(self):
        return self.pos < len(self.raw)


def nlri(raw):
    reader = Reader(raw)
    while reader:
        length = reader.integer(1)
        require(length <= 32, "Unsupported IPv4 NLRI")
        value = bytes(reader.take((length + 7) // 8)).ljust(4, b"\0")
        yield str(ipaddress.IPv4Network((ipaddress.IPv4Address(value), length)))


def update(raw, as_width):
    reader = Reader(raw)
    require(reader.take(16) == b"\xff" * 16 and
            reader.integer(2) == len(raw) and reader.integer(1) == 2, "Expected BGP UPDATE")
    withdrawn = tuple(nlri(reader.take(reader.integer(2))))
    attributes = Reader(reader.take(reader.integer(2)))
    announced = tuple(nlri(reader.take(len(raw) - reader.pos)))
    if not withdrawn and not attributes and not announced:
        return [("sync_end", {})]
    values = {}
    while attributes:
        flags, code = attributes.integer(1), attributes.integer(1)
        data = attributes.take(attributes.integer(2 if flags & 16 else 1))
        require(code not in values, "Duplicate BGP attribute")
        require(code not in (14, 15, 17, 18), "Unsupported multiprotocol or AS4 encoding")
        values[code] = data
    if announced:
        require(all(code in values for code in (1, 2, 3)) and len(values[3]) == 4
                and len(values[1]) == 1 and values[1][0] <= 2,
                "Missing mandatory IPv4 announcement attributes")
        next_hop = str(ipaddress.IPv4Address(bytes(values[3])))
        segments = Reader(values[2])
        as_path = []
        while segments:
            require(segments.integer(1) == 2, "Unsupported AS path segment")
            width = segments.integer(1)
            require(width > 0, "Empty AS path segment")
            as_path.extend(segments.integer(as_width) for _ in range(width))
    changes = [("withdraw", {"prefix": prefix}) for prefix in withdrawn]
    for prefix in announced:
        path = {"prefix": prefix, "as_path": as_path, "next_hop": next_hop}
        path_record(path)
        changes.append(("upsert", {"path": path}))
    require(changes, "Unexpected empty UPDATE with attributes")
    return changes


def peer_for(header):
    require(header[0] == 0 and not header[1] & 0xc0 and header[2:22] == bytes(20),
            "Unsupported BMP peer type, family or table stage")
    address = str(ipaddress.IPv4Address(bytes(header[22:26])))
    asn = int.from_bytes(header[26:30])
    for name, (expected, expected_asn, _) in PEERS.items():
        if (address, asn) == (expected, expected_asn):
            return name
    raise ValueError(f"Unexpected BMP peer {address} AS {asn}")


def check_tlvs(reader, count=None):
    seen = 0
    while reader:
        reader.take(2)
        reader.take(reader.integer(2))
        seen += 1
    require(count is None or seen == count, "Invalid BMP statistics count")


def check_peer_up(body, *, local=False):
    # The pinned exporter includes both OPEN PDUs. Add-Path would make plain
    # IPv4 NLRI ambiguous, so reject it at capability negotiation.
    reader = Reader(body)
    reader.take(20)
    modes = []
    for _ in range(2):
        ipv4_mode = 0
        require(reader.take(16) == b"\xff" * 16, "Invalid BGP OPEN marker")
        length = reader.integer(2)
        require(29 <= length <= 4096 and reader.integer(1) == 1, "Invalid BGP OPEN")
        opened = Reader(reader.take(length - 19))
        require(opened.integer(1) == 4, "Unsupported BGP version")
        opened.take(8)
        options = Reader(opened.take(opened.integer(1)))
        require(not opened, "Unsupported BGP OPEN encoding")
        while options:
            require(options.integer(1) == 2, "Unsupported BGP OPEN parameter")
            capabilities = Reader(options.take(options.integer(1)))
            while capabilities:
                code = capabilities.integer(1)
                data = capabilities.take(capabilities.integer(1))
                if code == 69 and (data or not local):
                    require(len(data) > 0 and len(data) % 4 == 0, "Invalid BGP Add-Path capability")
                    for afi, safi, mode in struct.iter_unpack("!HBB", data):
                        require(1 <= mode <= 3, "Invalid BGP Add-Path mode")
                        if (afi, safi) == (1, 1):
                            ipv4_mode |= mode
        modes.append(ipv4_mode)
    require(not ((modes[0] & 2 and modes[1] & 1) or (modes[1] & 2 and modes[0] & 1)),
            "Unsupported negotiated BGP Add-Path")
    check_tlvs(reader)


def decode(raw, run_id, *, allow_partial=False, connection=1):
    require(len(raw) <= MAX_BYTES, "BMP stream exceeds 8 MiB")
    counts = dict.fromkeys(PEERS, 0)
    pending = set()
    completed = set()
    events, journal = [], []
    cursor = 0
    journal_bytes = 0
    while cursor < len(raw):
        if len(raw) - cursor < 6 and allow_partial:
            break
        require(len(raw) - cursor >= 6, "Truncated BMP header")
        version, length, kind = struct.unpack_from("!BIB", raw, cursor)
        require(version == 3 and 6 <= length <= MAX_FRAME, "Invalid BMP version or frame length")
        end = cursor + length
        if end > len(raw) and allow_partial:
            break
        require(end <= len(raw), "Truncated BMP frame")
        body = memoryview(raw)[cursor + 6:end]
        # FRR emits a local-instance Peer Up for its own router on connect.
        # Preserve the bytes but never treat that notification as a peer view.
        if kind == 3 and len(body) >= 42 and body[:34] == LOCAL_PEER:
            check_peer_up(body[42:], local=True)
            cursor = end
            continue
        if kind in (0, 1, 2, 3):
            require(len(body) >= 42, "Truncated BMP peer header")
            peer = peer_for(body[:42])
            data = body[42:]
            changes = []
            if kind == 3:
                require(peer not in pending and peer not in completed, "Unexpected repeated Peer Up")
                check_peer_up(data)
                pending.add(peer)
                changes = [("sync_begin", {})]
            elif kind == 1:
                reader = Reader(data)
                check_tlvs(reader, reader.integer(4))
            elif kind == 2:
                raise ValueError(f"BGP session down for peer {peer}; qualification incomplete")
            elif kind == 0:
                require(not body[1] & 0x10, "Unsupported BMP Adj-RIB-Out table stage")
                require(peer in pending or peer in completed, "Route Monitoring before Peer Up")
                changes = update(data, 2 if body[1] & 32 else 4)
            for index, (op, extra) in enumerate(changes):
                if op == "sync_end":
                    require(peer in pending, "Unexpected IPv4 End-of-RIB")
                    pending.remove(peer)
                    completed.add(peer)
                if op == "upsert" and peer in pending:
                    op = "sync_row"
                counts[peer] += 1
                require(len(events) < MAX_EVENTS, "BMP journal exceeds event limit")
                event = {"capture": f"{run_id}:{connection}:{cursor}:{index}", "partition": peer,
                         "offset": counts[peer], "epoch": connection, "op": op, **extra}
                journal_bytes += len(json.dumps(event, ensure_ascii=False).encode()) + 1
                require(journal_bytes <= MAX_JOURNAL_BYTES, "Expanded BMP journal exceeds byte limit")
                events.append(event)
                journal.append((end, event))
        elif kind == 4:
            check_tlvs(Reader(body))
        else:
            raise ValueError(f"Unsupported BMP message type {kind}; qualification incomplete")
        cursor = end
    partitions = []
    for name, (address, _, _) in PEERS.items():
        view = {"tenant": TENANT, "domain": "churn", "source": "bmp-obs", "vrf": "default",
                "router": ROUTER_ID, "peer": address, "family": "ipv4-unicast",
                "stage": "pre-policy-adj-rib-in"}
        partitions.append({"id": name, "end": counts[name], "view": view,
                           "baseline": {"offset": 0, "epoch": 0, "complete": False, "paths": []}})
    payload = {"schema": 1, "generation": run_id, "source_version": SOURCE_VERSION,
               "decoder_version": DECODER_VERSION, "partitions": partitions, "events": events}
    return {"sha256": digest(payload), "payload": payload}, journal


def next_boundary(journal, phase, start, pre_action):
    subsequent = ((end, event) for end, event in journal if end > start)
    if phase == "baseline":
        completed = set()
        for end, event in subsequent:
            if event["op"] == "sync_end":
                completed.add(event["partition"])
                if completed == set(PEERS):
                    return end
        return None
    first = next(subsequent, None)
    if first is None:
        return None
    end, event = first
    frame_start = int(event["capture"].rsplit(":", 2)[1])
    require(start <= pre_action <= frame_start, f"BMP operation preceded command for {phase}")
    prefix = event.get("prefix") or event.get("path", {}).get("prefix")
    require((event["partition"], event["op"]) == PHASES[phase] and prefix == PREFIX,
            f"Unexpected BMP operation before {phase}: {event['partition']} {event['op']} {prefix}")
    require(not any(other_end == end for other_end, _ in subsequent),
            f"Ambiguous BMP frame at {phase}")
    return end


def request_at(run_id, journal, boundary):
    cutoff = dict.fromkeys(PEERS, 0)
    for end, event in journal:
        if end > boundary:
            break
        cutoff[event["partition"]] = event["offset"]
    return {"generation": run_id, "tenant": TENANT, "cutoff": cutoff}
