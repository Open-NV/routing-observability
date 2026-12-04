import ipaddress
import json
from pathlib import Path
import struct
import tempfile
import unittest

from routing_replay.bmp import PEERS, PHASES, PREFIX, check_peer_up, decode, next_boundary
from routing_replay.bmp_artifact import ADVERTISERS, json_bytes, seal, snapshot_name, verify
from routing_replay.format import EvidenceError

RUN = "0" * 32


def pdu(kind, body):
    return b"\xff" * 16 + struct.pack("!HB", len(body) + 19, kind) + body


def bmp(kind, body):
    return struct.pack("!BIB", 3, len(body) + 6, kind) + body


def peer_header(peer):
    address, asn, _ = PEERS[peer]
    packed = ipaddress.IPv4Address(address).packed
    return bytes(22) + packed + struct.pack("!I", asn) + packed + bytes(8)


def route(peer, operation, prefix=None):
    address, asn, _ = PEERS[peer]
    if operation == "up":
        code = pdu(1, struct.pack("!BHH4sB", 4, asn, 180, bytes(4), 0))
        return bmp(3, peer_header(peer) + bytes(20) + code * 2)
    if operation == "eor":
        payload = bytes(4)
    else:
        network = ipaddress.IPv4Network(prefix)
        nlri = bytes([network.prefixlen]) + network.network_address.packed[:3]
        if operation == "withdraw":
            payload = struct.pack("!H", len(nlri)) + nlri + bytes(2)
        else:
            attrs = (b"\x40\x01\x01\x00\x40\x02\x06\x02\x01" + struct.pack("!I", asn) +
                     b"\x40\x03\x04" + ipaddress.IPv4Address(address).packed)
            payload = bytes(2) + struct.pack("!H", len(attrs)) + attrs + nlri
    return bmp(0, peer_header(peer) + pdu(2, payload))


def fixture():
    raw = bmp(4, b"")
    for peer, (_, _, baseline) in PEERS.items():
        raw += route(peer, "up") + route(peer, "upsert", baseline) + route(peer, "eor")
    boundaries = {"baseline": len(raw)}
    snapshots = {}
    for phase, action in PHASES.items():
        if action:
            raw += route(*action, PREFIX)
            boundaries[phase] = len(raw)
        for peer, (address, asn, baseline) in PEERS.items():
            prefixes = {baseline} | ({PREFIX} if peer in ADVERTISERS[phase] else set())
            snapshots[snapshot_name(phase, peer)] = json_bytes({
                "receivedRoutes": {prefix: {"nextHop": address, "path": str(asn)} for prefix in prefixes}
            })
    return {"stream.bmp": raw, **snapshots}, boundaries


class BMPTests(unittest.TestCase):
    def setUp(self):
        self.files, self.boundaries = fixture()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_complete_capture_replays_identically(self):
        self.assertTrue(seal(self.root / "artifact", self.files, RUN, self.boundaries, "172.30.251.2"))
        for name in ("offline1", "offline2"):
            self.assertTrue(verify(self.root / "artifact", self.root / name))
        for file in (self.root / "offline1").iterdir():
            self.assertEqual(file.read_bytes(), (self.root / "offline2" / file.name).read_bytes())

    def test_partial_frame_does_not_count_as_a_boundary(self):
        raw = self.files["stream.bmp"][:-1]
        _, journal = decode(raw, RUN, allow_partial=True)
        self.assertIsNone(next_boundary(journal, "restored", self.boundaries["a-withdraws"]))
        with self.assertRaisesRegex(EvidenceError, "Truncated BMP frame"):
            decode(raw, RUN)

    def test_integrity_fails_after_raw_byte_change(self):
        directory = self.root / "artifact"
        seal(directory, self.files, RUN, self.boundaries, "172.30.251.2")
        (directory / "stream.bmp").write_bytes(self.files["stream.bmp"] + b"x")
        with self.assertRaisesRegex(EvidenceError, "SHA-256 mismatch"):
            verify(directory, self.root / "offline")

    def test_valid_artifact_reports_frr_attribute_difference(self):
        name = snapshot_name("both-advertise", "b")
        snapshot = json.loads(self.files[name])
        snapshot["receivedRoutes"][PREFIX]["nextHop"] = "10.77.2.3"
        self.files[name] = json_bytes(snapshot)
        directory = self.root / "artifact"
        self.assertFalse(seal(directory, self.files, RUN, self.boundaries, "172.30.251.2"))
        target = self.root / "offline"
        self.assertFalse(verify(directory, target))
        report = json.loads((target / "report.json").read_text())
        diff = report["checkpoints"]["both-advertise"]["peers"]["b"]["attribute_differences"][PREFIX]
        self.assertEqual(diff["expected"]["next_hop"], "10.77.2.3")
        self.assertEqual(diff["actual"]["next_hop"], "10.77.2.2")

    def test_no_pass_when_boundary_missing_or_incorrect(self):
        for value in (None, self.boundaries["a-withdraws"]):
            self.boundaries["both-advertise"] = value
            with self.assertRaisesRegex(EvidenceError, "Unverified BMP boundary"):
                seal(self.root / "artifact", self.files, RUN, self.boundaries, "172.30.251.2")

    def test_negotiated_add_path_rejected_but_receive_only_is_valid(self):
        def opened(mode):
            capability = bytes([2, 6, 69, 4, 0, 1, 1, mode])
            return pdu(1, struct.pack("!BHH4sB", 4, 64512, 180, bytes(4), len(capability))
                       + capability)

        check_peer_up(bytes(20) + opened(1) + opened(1))
        with self.assertRaisesRegex(EvidenceError, "negotiated BGP Add-Path"):
            check_peer_up(bytes(20) + opened(1) + opened(2))

    def test_stored_derived_bundle_tampering_is_rejected(self):
        directory = self.root / "artifact"
        seal(directory, self.files, RUN, self.boundaries, "172.30.251.2")
        (directory / "bundle.json").write_bytes(b"{}")
        with self.assertRaisesRegex(EvidenceError, "Stored output SHA-256 mismatch"):
            verify(directory, self.root / "offline")
