import unittest

from prototype.model import PROFILE, event_history, from_capture, make_job, received_times, replay_at, validate_run
from routing_replay.bmp import decode
from routing_replay.bmp_artifact import reproduce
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
        passed, _ = reproduce(files, job["id"], boundaries, frontiers)
        self.run = from_capture(job, bundle, raw, timing, {"boundaries": boundaries}, {"passed": passed})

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
        self.assertEqual(received_times(journal, b"16 2000000\n25 1000000\n"), [2, 2, 2])
        with self.assertRaisesRegex(EvidenceError, "Missing receive timing"):
            received_times(journal, b"16 2000000\n")

    def test_bad_configuration_and_invalid_cursor_cannot_be_saved(self):
        for config in ({"label": "Lab", "profile": "production", "pace": 1},
                       {"label": "Lab", "profile": PROFILE, "pace": True},
                       {"label": "Lab", "profile": PROFILE, "pace": 1, "command": "arbitrary"}):
            with self.assertRaises(EvidenceError):
                make_job(config)
        self.run["checkpoints"]["both-advertise"]["cutoff"]["a"] = 100
        with self.assertRaisesRegex(EvidenceError, "cursor differs"):
            validate_run(self.run)
