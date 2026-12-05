import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from prototype import worker
from prototype.as_scope import ASFilter, as_inventory
from prototype.evidence import seal_timed, verify_timed
from prototype.prefix_lookup import investigate
from prototype.model import (PROFILE, atomic_json, event_history, from_capture, make_job,
                             read_json, received_times, replay_at, validate_run)
from routing_replay.bmp import decode
from routing_replay.bmp_artifact import reproduce, seal
from routing_replay.format import EvidenceError, digest
from test_bmp import fixture


class PrototypeHistoryTests(unittest.TestCase):
    def setUp(self):
        files, boundaries = fixture()
        frontiers = dict(zip(boundaries, [0, *list(boundaries.values())[:-1]]))
        job = make_job({"label": "FRR two peers", "profile": PROFILE, "pace": 1})
        raw = files["stream.bmp"]
        bundle, journal = decode(raw, job["id"])
        witnesses = sorted({end for end, _ in journal})
        timing = b"".join(f"{end} {1700000000000000000 + step * 1000000000}\n".encode()
                          for step, end in enumerate(witnesses))
        passed, outputs = reproduce(files, job["id"], boundaries, frontiers)
        self.assertTrue(passed)
        self.run = from_capture(job, bundle, raw, timing, {"boundaries": boundaries},
                                json.loads(outputs["report.json"]))
        self.evidence = files, boundaries, frontiers, timing

    def test_time_drill_replays_both_advertisements_and_later_withdrawal(self):
        doc = validate_run(self.run)
        history = event_history(doc)
        self.assertEqual(history["total"], 4)
        self.assertEqual(sum(b["upsert"] for b in history["buckets"]), 2)
        self.assertEqual(sum(b["withdraw"] for b in history["buckets"]), 2)
        overlap = doc["checkpoints"]["both-advertise"]
        view = replay_at(doc, at=overlap["at_ms"])
        self.assertEqual([r["partition"] for r in view["paths"] if r["prefix"] == "203.0.113.0/24"], ["a", "b"])
        self.assertEqual(view, replay_at(doc, sequence=overlap["sequence"]))
        withdrawn = doc["checkpoints"]["a-withdraws"]
        events = event_history(doc, withdrawn["at_ms"], withdrawn["at_ms"])["events"]
        self.assertEqual([(r["partition"], r["op"]) for r in events], [("a", "withdraw")])
        view = replay_at(doc, sequence=events[0]["sequence"])
        self.assertEqual([r["partition"] for r in view["paths"] if r["prefix"] == "203.0.113.0/24"], ["b"])

    def test_as_filter_keeps_chart_events_and_replay_in_scope(self):
        doc = validate_run(self.run)
        self.assertEqual(as_inventory(doc["bundle"]["payload"]),
                         {"peer_asns": {"a": 64513, "b": 64514}, "asns": [64513, 64514]})
        scope = ASFilter(64513, "peer")
        history = event_history(doc, as_filter=scope)
        self.assertEqual([(e["partition"], e["op"]) for e in history["events"]],
                         [("a", "upsert"), ("a", "withdraw")])
        self.assertEqual(sum(bucket["upsert"] + bucket["withdraw"] for bucket in history["buckets"]), 2)
        sequence = doc["checkpoints"]["both-advertise"]["sequence"]
        full = replay_at(doc, sequence=sequence)
        filtered = replay_at(doc, sequence=sequence, as_filter=scope)
        self.assertEqual({p["partition"] for p in filtered["paths"]}, {"a"})
        self.assertEqual(filtered["coverage"], full["coverage"])
        self.assertEqual(filtered["manifest"],
                         {**full["manifest"], "filters": {"asn": 64513, "as_match": "peer"}})

    def test_path_and_origin_withdrawals_use_the_path_before_the_selected_range(self):
        doc = self.run
        prior = next(e for e in doc["bundle"]["payload"]["events"]
                     if e["partition"] == "a" and e["op"] == "upsert")
        prior["path"]["as_path"] = [64513, 64520, 64521]
        at = doc["checkpoints"]["a-withdraws"]["at_ms"]
        for asn, mode, count in ((64520, "path", 1), (64520, "origin", 0),
                                 (64521, "origin", 1), (64514, "peer", 0)):
            history = event_history(doc, at, at, as_filter=ASFilter(asn, mode))
            self.assertEqual(history["total"], count, (asn, mode))
            if count:
                self.assertEqual(history["events"][0]["op"], "withdraw")
                self.assertEqual(history["buckets"][0]["withdraw"], 1)

    def test_as_query_rejects_invalid_scope_and_unknown_as_has_no_results(self):
        from prototype.server import as_query
        for query in ({"as_match": ["origin"]}, {"asn": ["0"]}, {"asn": ["4294967296"]},
                      {"asn": ["64513"], "as_match": ["ospf"]}, {"asn": ["64513", "64514"]}):
            with self.assertRaises(ValueError):
                as_query(query)
        self.assertEqual(event_history(self.run, as_filter=ASFilter(64496, "peer"))["events"], [])
        self.assertEqual(replay_at(self.run, as_filter=ASFilter(64496, "peer"))["paths"], [])

    def test_prefix_lookup_reports_origin_peer_and_direct_observer_separately(self):
        sequence = self.run["checkpoints"]["both-advertise"]["sequence"]
        result = investigate(self.run, "203.0.113.0/24", sequence=sequence)
        self.assertEqual(result["origin_asns"], [64513, 64514])
        self.assertEqual(result["observing_asns"], [64512])
        self.assertEqual([(p["peer_ip"], p["peer_asn"], p["as_path"], p["observer_ip"])
                          for p in result["paths"]],
                         [("10.77.1.2", 64513, [64513], "10.77.0.1"),
                          ("10.77.2.2", 64514, [64514], "10.77.0.1")])
        self.assertEqual(result["event_count"], 2)
        self.assertEqual({p["prefix"] for p in investigate(self.run, "203.0.113.42", sequence=sequence)["paths"]},
                         {"203.0.113.0/24"})
        self.assertEqual(investigate(self.run, "203.0.113.0/25", sequence=sequence)["paths"], [])

    def test_transit_as_in_a_path_is_not_a_direct_observer(self):
        payload = self.run["bundle"]["payload"]
        announce = next(event for event in payload["events"]
                        if event["op"] == "upsert" and event["partition"] == "a")
        announce["path"]["as_path"] = [64513, 64520, 64530]
        self.run["bundle"]["sha256"] = digest(payload)
        result = investigate(self.run, "203.0.113.0/24",
                             sequence=self.run["checkpoints"]["both-advertise"]["sequence"])
        self.assertEqual(result["observing_asns"], [64512])
        self.assertEqual(result["origin_asns"], [64514, 64530])
        self.assertEqual(result["paths"][0]["as_path"], [64513, 64520, 64530])

    def test_prefix_lookup_preserves_prior_path_at_withdrawal_and_excludes_future_events(self):
        sequence = self.run["checkpoints"]["a-withdraws"]["sequence"]
        result = investigate(self.run, "203.0.113.0/24", sequence=sequence)
        self.assertEqual(result["origin_asns"], [64514])
        self.assertEqual([p["peer_asn"] for p in result["paths"]], [64514])
        self.assertEqual((result["events"][0]["op"], result["events"][0]["as_path"]), ("withdraw", [64513]))
        self.assertTrue(all(event["sequence"] <= sequence for event in result["events"]))
        restored = investigate(self.run, "203.0.113.0/24")
        self.assertEqual(restored["paths"], [])
        self.assertEqual(restored["observing_asns"], [])
        self.assertEqual(restored["event_count"], 4)

    def test_prefix_lookup_rejects_non_ipv4_and_host_bits_in_cidr(self):
        for invalid in ("0", "2001:db8::/32", "203.0.113.42/24", "203.0.113.0/255.255.255.0"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "IPv4"):
                investigate(self.run, invalid)

    def test_prefix_lookup_rejects_invalid_or_out_of_window_cutoffs(self):
        from prototype.server import number
        for value in ("typo", "-5", ""):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Invalid sequence"):
                number({"sequence": [value]}, "sequence")
        with self.assertRaisesRegex(ValueError, "Unknown event sequence"):
            investigate(self.run, "203.0.113.0/24", sequence=len(self.run["events_ms"]))

    def test_ingestion_timing_preserves_frame_order_and_missing_evidence_fails(self):
        journal = [(10, {}), (15, {}), (25, {})]
        self.assertEqual(received_times(journal, b"16 2000000\n25 1000000\n", 25), [2, 2, 2])
        with self.assertRaisesRegex(EvidenceError, "does not cover exactly"):
            received_times(journal, b"16 2000000\n", 25)

    def test_bad_configuration_and_invalid_cursor_cannot_be_saved(self):
        for config in ({"label": "Lab", "profile": "production", "pace": 1},
                       {"label": "Lab", "profile": PROFILE, "pace": True},
                       {"label": "Lab", "profile": PROFILE, "pace": 1, "command": "arbitrary"}):
            with self.assertRaises(EvidenceError):
                make_job(config)
        self.run["checkpoints"]["both-advertise"]["cutoff"]["a"] = 100
        with self.assertRaisesRegex(EvidenceError, "cursor differs"):
            validate_run(self.run)

    def test_import_rejects_swapped_checkpoints_and_missing_frr_report(self):
        marks = self.run["checkpoints"]
        marks["both-advertise"], marks["restored"] = marks["restored"], marks["both-advertise"]
        with self.assertRaisesRegex(EvidenceError, "cursor differs"):
            validate_run(self.run)
        self.run["report"] = {"passed": True}
        with self.assertRaisesRegex(EvidenceError, "missing FRR comparisons"):
            validate_run(self.run)

    def test_offline_timeline_verification_rejects_tampered_timing(self):
        files, boundaries, frontiers, timing = self.evidence
        job = self.run["job"]
        with TemporaryDirectory() as temp:
            directory = Path(temp) / "capture"
            self.assertTrue(seal(directory, files, job["id"], boundaries, "172.30.251.2", frontiers))
            seal_timed(directory, job, timing)
            self.assertEqual(verify_timed(directory), self.run)
            (directory / "timing.tsv").write_bytes(timing + b"99999 1700000000000000000\n")
            with self.assertRaisesRegex(EvidenceError, "Timed evidence SHA-256 mismatch"):
                verify_timed(directory)


class WorkerQueueTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        for name in ("pending", "status", "artifacts"):
            (root / name).mkdir()
        self.root = root
        patches = patch.multiple(worker, PENDING=root / "pending", STATUS=root / "status",
                                 ARTIFACTS=root / "artifacts")
        patches.start()
        self.addCleanup(patches.stop)

    def job(self):
        job = make_job({"label": "Lab", "profile": PROFILE, "pace": 1})
        path = self.root / "pending" / f"{job['id']}.json"
        atomic_json(path, job)
        return path

    def test_shutdown_leaves_active_work_queued(self):
        path = self.job()
        with patch.object(worker, "record", side_effect=SystemExit), self.assertRaises(SystemExit):
            worker.run_job(path)
        self.assertTrue(path.exists())
        with patch.object(worker, "record", side_effect=lambda _job, _work, evidence: evidence.mkdir()):
            worker.process_queue()
        self.assertFalse(path.exists())
        self.assertEqual(read_json(self.root / "status" / path.name)["state"], "complete")

    def test_malformed_queue_item_does_not_block_valid_work(self):
        directory = self.root / "pending" / (("0" * 32) + ".json")
        directory.mkdir()
        invalid = self.root / "pending" / (("1" * 32) + ".json")
        invalid.write_text("[" * 1500)
        path = self.job()
        with patch.object(worker, "record", side_effect=lambda _job, _work, evidence: evidence.mkdir()):
            worker.process_queue()
        self.assertEqual(read_json(self.root / "status" / path.name)["state"], "complete")
        self.assertEqual(read_json(self.root / "status" / invalid.name)["state"], "failed")


class ProfileBoundaryTests(unittest.TestCase):
    def test_parity_refuses_two_connections_to_same_backend(self):
        from prototype.check_profiles import compare
        with patch("prototype.check_profiles.get", return_value={"backend": "postgres"}), \
                patch("prototype.check_profiles.lab.local_endpoint") as endpoint, \
                self.assertRaisesRegex(ValueError, "distinct PostgreSQL and ClickHouse"):
            compare(8040, 8040, "0" * 32)
        endpoint.assert_not_called()

    def test_web_lists_and_enqueues_with_ignored_queue_entries(self):
        from email.message import Message
        from io import BytesIO
        from unittest.mock import Mock
        from prototype import server
        with TemporaryDirectory() as temp:
            pending = Path(temp) / "pending"
            status = Path(temp) / "status"
            pending.mkdir()
            status.mkdir()
            for number in range(3):
                (pending / f"{number:032x}.json").mkdir()
            handler = object.__new__(server.Handler)
            handler.json = Mock()
            with patch.multiple(server, PENDING=pending, STATUS=status):
                handler.read_api("/api/jobs", {})
                handler.json.assert_called_once_with({"jobs": []})
                raw = b'{"label":"Lab","profile":"frr-bmp-ipv4","pace":1}'
                handler.headers = Message()
                handler.headers["Content-Type"] = "application/json"
                handler.headers["Content-Length"] = str(len(raw))
                handler.rfile = BytesIO(raw)
                handler.connection = Mock()
                handler.deploy("/api/jobs", "127.0.0.1:8040")
                self.assertEqual(handler.json.call_args.args[1], 202)
