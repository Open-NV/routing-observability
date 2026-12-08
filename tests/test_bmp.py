import ipaddress
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from lab.bmp_lab import wait_boundary
from routing_replay.bmp import LOCAL_PEER, PEERS, PHASES, PREFIX, check_peer_up, decode, next_boundary
from routing_replay.bmp_artifact import ADVERTISERS, GAP_ADVERTISERS, json_bytes, seal, snapshot_name, verify
from routing_replay.format import EvidenceError
from routing_replay.replay import replay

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
        self.frontiers = dict(zip(PHASES, [0, *list(self.boundaries.values())[:-1]]))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_complete_capture_replays_identically(self):
        self.assertTrue(seal(self.root / "artifact", self.files, RUN, self.boundaries, "172.30.251.2", self.frontiers))
        for name in ("offline1", "offline2"):
            self.assertTrue(verify(self.root / "artifact", self.root / name))
        for file in (self.root / "offline1").iterdir():
            self.assertEqual(file.read_bytes(), (self.root / "offline2" / file.name).read_bytes())

    def test_partial_frame_does_not_count_as_a_boundary(self):
        raw = self.files["stream.bmp"][:-1]
        _, journal = decode(raw, RUN, allow_partial=True)
        self.assertIsNone(next_boundary(journal, "restored", self.boundaries["a-withdraws"],
                                        self.frontiers["restored"]))
        with self.assertRaisesRegex(EvidenceError, "Truncated BMP frame"):
            decode(raw, RUN)

    def test_boundary_timeout_records_missing_end_of_rib(self):
        _, _, baseline = PEERS["a"]
        partial = route("a", "up") + route("a", "upsert", baseline) + route("a", "eor")
        destination = self.root / "partial"
        with patch("lab.bmp_lab.capture_bytes", return_value=partial), \
                patch("lab.bmp_lab.time.monotonic", side_effect=[0, 0, 46]), \
                patch("lab.bmp_lab.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "recovered: missing peer B End-of-RIB"):
                wait_boundary(destination, RUN, "baseline", 0, 0, checkpoint="recovered")
        report = json.loads((destination / "report.json").read_text())
        self.assertFalse(report["passed"])
        self.assertEqual(report["checkpoints"]["recovered"], {
            "status": "unverified", "missing_evidence": [{"peer": "b", "expected": "End-of-RIB"}],
        })
        self.assertFalse((destination / "manifest.json").exists())

    def test_boundary_timeout_records_missing_route_operation(self):
        baseline = self.boundaries["baseline"]
        raw = self.files["stream.bmp"][:baseline]
        destination = self.root / "incomplete"
        with patch("lab.bmp_lab.capture_bytes", return_value=raw), \
                patch("lab.bmp_lab.time.monotonic", side_effect=[0, 0, 46]), \
                patch("lab.bmp_lab.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "a-announces: missing peer A upsert"):
                wait_boundary(destination, RUN, "a-announces", baseline, baseline)
        report = json.loads((destination / "report.json").read_text())
        self.assertFalse(report["passed"])
        self.assertEqual(report["checkpoints"]["a-announces"], {
            "status": "unverified",
            "missing_evidence": [{"peer": "a", "expected": "upsert", "prefix": PREFIX}],
        })

    def test_integrity_fails_after_raw_byte_change(self):
        directory = self.root / "artifact"
        seal(directory, self.files, RUN, self.boundaries, "172.30.251.2", self.frontiers)
        (directory / "stream.bmp").write_bytes(self.files["stream.bmp"] + b"x")
        with self.assertRaisesRegex(EvidenceError, "SHA-256 mismatch"):
            verify(directory, self.root / "offline")

    def test_valid_artifact_reports_frr_attribute_difference(self):
        name = snapshot_name("both-advertise", "b")
        snapshot = json.loads(self.files[name])
        snapshot["receivedRoutes"][PREFIX]["nextHop"] = "10.77.2.3"
        self.files[name] = json_bytes(snapshot)
        directory = self.root / "artifact"
        self.assertFalse(seal(directory, self.files, RUN, self.boundaries, "172.30.251.2", self.frontiers))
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
                seal(self.root / "artifact", self.files, RUN, self.boundaries, "172.30.251.2", self.frontiers)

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
        seal(directory, self.files, RUN, self.boundaries, "172.30.251.2", self.frontiers)
        (directory / "bundle.json").write_bytes(b"{}")
        with self.assertRaisesRegex(EvidenceError, "Stored output SHA-256 mismatch"):
            verify(directory, self.root / "offline")

    def test_outbound_route_monitoring_is_rejected(self):
        outbound = bytearray(route("a", "upsert", PEERS["a"][2]))
        outbound[7] |= 0x10
        with self.assertRaisesRegex(EvidenceError, "Adj-RIB-Out"):
            decode(route("a", "up") + outbound, RUN)

    def test_journal_byte_budget_is_checked_during_decode(self):
        with patch("routing_replay.bmp.MAX_JOURNAL_BYTES", 1):
            with self.assertRaisesRegex(EvidenceError, "journal exceeds byte limit"):
                decode(self.files["stream.bmp"], RUN)

    def test_already_buffered_operation_cannot_witness_a_later_command(self):
        self.frontiers["both-advertise"] = self.boundaries["both-advertise"]
        with self.assertRaisesRegex(EvidenceError, "preceded command"):
            seal(self.root / "artifact", self.files, RUN, self.boundaries,
                 "172.30.251.2", self.frontiers)

    def test_malformed_control_payloads_are_rejected(self):
        samples = (bmp(4, bytes(3)), bmp(1, peer_header("a") + struct.pack("!I", 1)),
                   bmp(3, LOCAL_PEER + bytes(8)))
        for raw in samples:
            with self.subTest(raw=raw), self.assertRaises(EvidenceError):
                decode(raw, RUN)

    def test_outbound_stream_cannot_pass_artifact_comparison(self):
        stream = bytearray(self.files["stream.bmp"])
        cursor = 0
        while cursor < len(stream):
            _, size, kind = struct.unpack_from("!BIB", stream, cursor)
            if kind == 0:
                stream[cursor + 7] |= 0x10
            cursor += size
        self.files["stream.bmp"] = stream
        with self.assertRaisesRegex(EvidenceError, "Adj-RIB-Out"):
            seal(self.root / "artifact", self.files, RUN, self.boundaries,
                 "172.30.251.2", self.frontiers)


def gap_fixture():
    rows = {peer: route(peer, "upsert", baseline) for peer, (_, _, baseline) in PEERS.items()}
    initial = b"".join(route(peer, "up") + rows[peer] + route(peer, "eor") for peer in PEERS)
    first = initial + route("a", "upsert", PREFIX)
    partial = route("b", "up") + route("b", "upsert", PREFIX)
    replacement = (route("a", "up") + route("b", "up") + rows["a"] + rows["b"]
                   + route("b", "upsert", PREFIX) + route("a", "eor") + route("b", "eor"))
    inputs = {"stream-1.bmp": first, "stream-2.bmp": partial, "stream-3.bmp": replacement,
              "closed-1.json": json_bytes({"reason": "requested-disconnect", "bytes": len(first)}),
              "closed-2.json": json_bytes({"reason": "first-route-frame", "bytes": len(partial)})}
    for phase, advertisers in GAP_ADVERTISERS.items():
        sessions = {}
        for peer, (address, asn, baseline) in PEERS.items():
            paths = {baseline, PREFIX} if peer in advertisers else {baseline}
            inputs[snapshot_name(phase, peer)] = json_bytes({"receivedRoutes": {
                prefix: {"nextHop": address, "path": str(asn)} for prefix in paths}})
            sessions[address] = {"state": "Established", "remoteAs": asn, "pfxSnt": 0,
                                 "connectionsEstablished": 1, "connectionsDropped": 0}
        inputs[snapshot_name(phase, "summary")] = json_bytes({"peers": sessions})
    return inputs, {"before-gap": len(first), "recovered": len(replacement)}, {"a-announces": len(initial)}


class BMPGapTests(unittest.TestCase):
    def setUp(self):
        self.files, self.boundaries, self.frontiers = gap_fixture()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def seal(self):
        return seal(self.root / "artifact", self.files, RUN, self.boundaries,
                    "172.30.251.2", self.frontiers, gap=True)

    def test_offline_gap_recovery_preserves_stale_paths_until_per_peer_eor(self):
        self.assertTrue(self.seal())
        self.assertTrue(verify(self.root / "artifact", self.root / "offline"))
        directory = self.root / "offline"
        bundle = json.loads((directory / "bundle.json").read_text())

        def result(phase):
            return replay(bundle, json.loads((directory / f"request-{phase}.json").read_text()))

        for phase in ("during-gap", "partial-dump", "first-peer-resynced", "recovered"):
            output = result(phase)
            churn = [(p["partition"], p["stale"]) for p in output["paths"] if p["prefix"] == PREFIX]
            statuses = [(c["partition"], c["status"]) for c in output["coverage"]]
            if phase in ("during-gap", "partial-dump"):
                self.assertEqual(churn, [("a", True)])
                self.assertEqual(statuses, [("a", "incomplete"), ("b", "incomplete")])
            elif phase == "first-peer-resynced":
                self.assertEqual(churn, [])
                self.assertEqual(statuses, [("a", "complete"), ("b", "incomplete")])
            else:
                self.assertEqual(churn, [("b", False)])
                self.assertEqual(statuses, [("a", "complete"), ("b", "complete")])
                for scope in output["coverage"]:
                    self.assertTrue(any(i["reason"] == "capture_loss" and i["end"] is not None
                                        for i in scope["intervals"]))

    def test_incomplete_final_dump_cannot_qualify(self):
        raw = self.files["stream-3.bmp"][:-len(route("b", "eor"))]
        self.files["stream-3.bmp"] = raw
        self.boundaries["recovered"] = len(raw)
        with self.assertRaisesRegex(EvidenceError, "Unverified recovery"):
            self.seal()

    def test_partial_stream_requires_matching_receiver_close_record(self):
        self.files["closed-2.json"] = json_bytes({"reason": "first-route-frame", "bytes": 0})
        with self.assertRaisesRegex(EvidenceError, "Unverified BMP connection 2 closure"):
            self.seal()

    def test_recovered_paths_must_match_independent_frr_snapshot(self):
        name = snapshot_name("recovered", "b")
        value = json.loads(self.files[name])
        value["receivedRoutes"][PREFIX]["nextHop"] = "10.77.2.3"
        self.files[name] = json_bytes(value)
        self.assertFalse(self.seal())

    def test_bgp_peer_reset_invalidates_gap_qualification(self):
        name = snapshot_name("during-gap", "summary")
        snapshot = json.loads(self.files[name])
        snapshot["peers"][PEERS["a"][0]]["connectionsDropped"] += 1
        self.files[name] = json_bytes(snapshot)
        with self.assertRaisesRegex(EvidenceError, "BGP session changed"):
            self.seal()
