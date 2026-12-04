import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from prototype import worker
from prototype.evidence import seal_timed, verify_timed
from prototype.model import (PROFILE, atomic_json, event_history, from_capture, make_job,
                             read_json, received_times, replay_at, validate_run)
from routing_replay.bmp import decode
from routing_replay.bmp_artifact import reproduce, seal
from routing_replay.format import EvidenceError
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
