import unittest

from prototype import ospf
from prototype.model import event_history, make_job, validate_run
from routing_replay.format import EvidenceError


def lsa(router, phase, prefix=None):
    links = {"link0": {"linkType": "another Router (point-to-point)", "neighborRouterId": "10.77.0.254"}}
    if prefix is not None:
        links["link1"] = {"linkType": "Stub Network", "networkAddress": prefix.split("/")[0],
                          "networkMask": "255.255.255.255"}
    return {"advertisingRouter": router, "linkStateId": router, "lsaAge": phase + 1,
            "lsaType": "router-LSA", "lsaSeqNumber": f"{0x80000001 + phase:x}",
            "flags": 0, "options": "E", "numOfLinks": len(links), "routerLinks": links}


class OSPFAreaHistoryTests(unittest.TestCase):
    def setUp(self):
        samples = []
        for index, (phase, active) in enumerate(ospf.PHASES.items()):
            areas, routes, neighbors = {}, {}, {}
            for area, (_, router, prefix) in ospf.AREAS.items():
                areas[area] = [lsa(ospf.OBSERVER, index), lsa(router, index, prefix if area in active else None)]
                if area in active:
                    routes[prefix] = {"area": area, "routeType": "N", "nexthops": [{"advertisedRouter": router}]}
                neighbors[router] = [{"converged": "Full"}]
            samples.append({"phase": phase, "at_ms": (index + 1) * 1000,
                            "lsdb": {"routerId": ospf.OBSERVER, "routerLinkStates": {"areas": areas}},
                            "routes": routes, "neighbors": {"neighbors": neighbors}})
        self.document = {"job": make_job({"label": "OSPF two-area fixture", "profile": ospf.PROFILE, "pace": 1}),
                         "samples": samples, "report": ospf.summarize(samples)}

    def test_area_history_hides_other_area_and_refresh_only_changes(self):
        validate_run(self.document)
        for area, (_, router, prefix) in ospf.AREAS.items():
            with self.subTest(area=area):
                result = event_history(self.document, area=area)
                self.assertEqual(result["total"], 2)
                self.assertEqual([e["lsa"]["router"] for e in result["events"]], [router, router])
                self.assertEqual(result["events"][0]["added"], [prefix])
                self.assertEqual(result["events"][1]["removed"], [prefix])
                self.assertEqual(sum(b["upsert"] + b["withdraw"] for b in result["buckets"]), 2)

    def test_area_replay_uses_latest_snapshot_before_cutoff_and_keeps_uncovered_distinct(self):
        result = ospf.replay_at(self.document, "0.0.0.0", at=2500)
        self.assertEqual(result["sampled_at_ms"], 2000)
        self.assertEqual(result["coverage"], [{"area": "0.0.0.0", "status": "sampled"}])
        self.assertTrue(any("192.0.2.250/32" in row["link_labels"] for row in result["lsas"]))
        gap = ospf.replay_at(self.document, "0.0.0.7", at=2500)
        self.assertEqual(gap["lsas"], [])
        self.assertEqual(gap["coverage"][0]["status"], "uncovered")

    def test_frr_spf_disagreement_rejects_the_capture(self):
        self.document["samples"][1]["routes"].clear()
        with self.assertRaisesRegex(EvidenceError, "FRR SPF route disagrees"):
            validate_run(self.document)
