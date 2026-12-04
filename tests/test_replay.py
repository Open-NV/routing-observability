import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from routing_replay.format import EvidenceError, digest
from routing_replay.replay import replay

FIX = Path(__file__).resolve().parents[1] / "fixtures"


def load(name):
    return json.loads((FIX / (name + ".json")).read_text())


def wrapped(payload):
    return {"payload": payload, "sha256": digest(payload)}


class ReplayTests(unittest.TestCase):
    def test_reference_checkpoints(self):
        for case in load("expected"):
            with self.subTest(case=case):
                doc = load(case["bundle"])
                request = dict(tenant="demo", generation="g1", cutoff=case["cutoff"])
                outputs = [replay(doc, request) for _ in range(3)]
                self.assertEqual(outputs[0], outputs[1])
                self.assertEqual(outputs[1], outputs[2])
                result = outputs[0]
                self.assertEqual(result["paths"], case["paths"])
                self.assertEqual([c["status"] for c in result["coverage"]], case["coverage"])
                self.assertEqual(result["manifest"]["cutoff"], case["cutoff"])
                self.assertEqual(result["manifest"]["bundle_sha256"], doc["sha256"])

    def test_cli(self):
        proc = subprocess.run([sys.executable, "-m", "routing_replay", FIX/"incident.json", FIX/"request.json"],
                              capture_output=True, check=True)
        self.assertEqual(json.loads(proc.stdout), replay(load("incident"), load("request")))

    def test_interleaving_and_equal_times(self):
        payload = load("observers")["payload"]
        for event in payload["events"]:
            event["observed_at"] = 123
        q = dict(tenant="demo", generation="g1", cutoff={"a":11,"d":11})
        a = replay(wrapped(payload), q)
        payload["events"].reverse()
        b = replay(wrapped(payload), q)
        self.assertEqual(a["manifest"]["state_sha256"], b["manifest"]["state_sha256"])
        self.assertEqual(a["paths"], b["paths"])
        self.assertEqual(a["coverage"], b["coverage"])

    def test_retry_and_distinct_equal_observation(self):
        p = load("incident")["payload"]
        q = load("request")
        expected = replay(wrapped(p), q)
        p["events"].append(copy.deepcopy(p["events"][1]))
        self.assertEqual(expected["coverage"], replay(wrapped(p), q)["coverage"])
        # The exact same B11 capture is delivered at another committed offset.
        p["events"][2] = {**p["events"][1], "offset":12}
        out = replay(wrapped(p), q)
        self.assertEqual(expected["paths"], out["paths"])
        self.assertEqual([s["observations"] for s in expected["coverage"]], [1,2,1])
        self.assertEqual([s["observations"] for s in out["coverage"]], [1,1,1])

    def test_conflicting_capture_and_cursor(self):
        for moved in [False, True]:
            p = load("incident")["payload"]
            event = copy.deepcopy(p["events"][1])
            event["path"]["next_hop"] = "10.0.0.9"
            if moved:
                event["offset"] = 12
                p["events"][2] = event
            else:
                p["events"].append(event)
            with self.assertRaisesRegex(EvidenceError, "Conflicting"):
                replay(wrapped(p), load("request"))

    def test_historical_gap_survives_completion_and_prefix_filter(self):
        p = load("resync")
        q = dict(tenant="demo", generation="g1", cutoff={"a":18,"b":10})
        complete = replay(p, q)
        filtered = replay(p, {**q, "prefix":"203.0.113.0/24"})
        self.assertEqual(filtered["paths"], [])
        self.assertEqual(filtered["manifest"]["filters"], {"prefix": "203.0.113.0/24"})
        self.assertEqual(complete["manifest"]["filters"], {})
        self.assertEqual(filtered["coverage"], complete["coverage"])
        self.assertEqual(filtered["manifest"]["state_sha256"], complete["manifest"]["state_sha256"])
        c = complete["coverage"][0]
        self.assertEqual(c["intervals"], [{"start":11,"end":17,"reason":"capture_loss"}])
        self.assertEqual(c["missing_offsets"], [[13,13]])
        self.assertEqual(c["status"], "complete")
        self.assertEqual(replay(p, {**q,"cutoff":{"a":13,"b":10}})["coverage"][0]["status"], "incomplete")

    def test_lifecycle_and_live_during_sync(self):
        p = load("resync")["payload"]
        old = p["partitions"][0]["baseline"]["paths"][0]
        new = {**old, "prefix":"203.0.113.0/24"}
        def ev(n, op, **extra):
            return dict(partition="a",offset=n,capture=str(n),epoch=2,op=op,**extra)
        p["events"] = [ev(11,"sync_begin"),ev(12,"sync_row",path=old),ev(13,"withdraw",prefix=old["prefix"]),
                       ev(14,"upsert",path=new),ev(15,"sync_end"),ev(16,"peer_down",restart="graceful"),
                       ev(17,"peer_down",restart="none")]
        for cutoff, want_paths, want_status in [(15,[new["prefix"]],"complete"),(16,[new["prefix"]],"incomplete"),
                                                 (17,[],"complete")]:
            q = dict(tenant="demo",generation="g1",cutoff={"a":cutoff},view={"peer":"10.0.0.1"})
            out = replay(wrapped(p),q)
            self.assertEqual([x["prefix"] for x in out["paths"]],want_paths)
            self.assertEqual(out["coverage"][0]["status"],want_status)
        p["events"][-1]["epoch"] = 1
        with self.assertRaises(EvidenceError):
            replay(wrapped(p),q)

    def test_scope_and_uncovered(self):
        p = load("incident")["payload"]
        p["partitions"][1]["view"]["tenant"] = "other"
        q = dict(tenant="demo",generation="g1",cutoff={"a":9,"c":11})
        out = replay(wrapped(p),q)
        self.assertEqual([c["status"] for c in out["coverage"]], ["uncovered","complete"])
        self.assertEqual(out["paths"],[])
        self.assertNotIn("other",json.dumps(out))
        p["partitions"][0]["baseline"]["complete"] = False
        q["cutoff"]["a"] = 10
        self.assertEqual(replay(wrapped(p),q)["coverage"][0]["status"],"incomplete")
        area = replay(wrapped(p),dict(tenant="demo",generation="g1",cutoff={},ospf_area="0.0.0.0"))
        self.assertEqual(area["coverage"][0]["reason"],"no_ospf_source")
        for change, code in [({"tenant":"nobody"},"unknown_scope"),({"cutoff":{"a":50,"c":11}},"unresolved_cursor"),
                             ({"cutoff":{"a":10}},"unresolved_cursor"),({"generation":"g2"},"unresolved_cursor"),
                             ({"view":{"family":"ipv6-unicast"}},"unsupported")]:
            with self.assertRaises(EvidenceError) as cm:
                replay(wrapped(p),{**q,**change})
            self.assertEqual(cm.exception.code,code)

    def test_admission_and_cli_error(self):
        p = load("incident")["payload"]
        bad = copy.deepcopy(p)
        bad["schema"] = 2
        with self.assertRaises(EvidenceError) as cm:
            replay(wrapped(bad),load("request"))
        self.assertEqual(cm.exception.code,"unsupported")
        bad = copy.deepcopy(p)
        bad["partitions"][0]["view"]["add_path"] = True
        with self.assertRaises(EvidenceError) as cm:
            replay(wrapped(bad),load("request"))
        self.assertEqual(cm.exception.code,"unsupported")
        with self.assertRaises(EvidenceError):
            replay({"sha256":"0"*64,"payload":p},load("request"))
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for raw in ('{"schema":1,"schema":2}', '{broken', 'NaN'):
                file = Path(tmp)/"bad.json"
                file.write_text(raw)
                proc = subprocess.run([sys.executable,"-m","routing_replay",file,FIX/"request.json"],capture_output=True)
                self.assertEqual((proc.returncode,proc.stdout), (2,b""))
                self.assertEqual(json.loads(proc.stderr)["error"], "invalid_evidence")

    def test_gap_hides_epoch_transition(self):
        p = load("resync")["payload"]
        p["events"] = [event for event in p["events"] if event["offset"] != 12]
        q = dict(tenant="demo", generation="g1", cutoff={"a":14,"b":10})
        partial = replay(wrapped(p), q)
        self.assertEqual([c["status"] for c in partial["coverage"]], ["incomplete","complete"])
        self.assertEqual([(r["partition"],r["stale"],r["epoch"]) for r in partial["paths"]],
                         [("a",True,1),("b",False,1)])
        repaired = replay(wrapped(p), {**q,"cutoff":{"a":18,"b":10}})
        self.assertEqual([c["status"] for c in repaired["coverage"]], ["complete","complete"])
        self.assertEqual([r["partition"] for r in repaired["paths"]], ["b"])
