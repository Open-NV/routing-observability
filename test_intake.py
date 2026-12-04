import json
import tempfile
import unittest
import uuid
from pathlib import Path
from intake import load_session
from publisher import REPO


class IntakeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.session, self.parent = str(uuid.uuid4()), str(uuid.uuid4())
        self.directory = self.root / "2026/12/03"
        self.directory.mkdir(parents=True)
        self.path = self.directory / f"rollout-{self.session}.jsonl"
        self.origin = {"parent_thread_id": self.parent, "agent_path": "/root/security"}
        self.meta = {"payload": {"id": self.session, "source": {"subagent": {"thread_spawn": self.origin}}}}
        verdict = {"role": "security", "repository": REPO}
        self.final = {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": json.dumps(verdict)}}

    def write(self, *events):
        self.path.write_text("\n".join(map(json.dumps, [self.meta, *events])))

    def load(self):
        return load_session(self.root, self.parent, "security", self.session)

    def test_exact_final_output(self):
        self.write(self.final)
        self.assertEqual(self.load()["receipt"], {"role": "security", "repository": REPO})

    def test_wrong_origin(self):
        for key in ("parent_thread_id", "agent_path"):
            with self.subTest(key=key):
                original = self.origin[key]
                self.origin[key] = "wrong"
                self.write(self.final)
                with self.assertRaises(ValueError):
                    self.load()
                self.origin[key] = original

    def test_latest_turn_incomplete_or_aborted(self):
        for kind in ("task_started", "turn_aborted"):
            self.write(self.final, {"type": "event_msg", "payload": {"type": kind}})
            with self.assertRaises(ValueError):
                self.load()

    def test_missing_or_ambiguous_session(self):
        with self.assertRaises(ValueError):
            self.load()
        self.write(self.final)
        (self.directory / f"other-{self.session}.jsonl").write_bytes(self.path.read_bytes())
        with self.assertRaises(ValueError):
            self.load()
