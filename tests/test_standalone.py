from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from docs.examples.standalone import server as standalone


class StandaloneDeploymentTests(unittest.TestCase):
    def test_health_declares_deployment_capability_explicitly(self):
        live = object.__new__(standalone.server.Handler)
        saved = object.__new__(standalone.ReadOnlyHandler)
        live.json = Mock()
        saved.json = Mock()
        with patch.object(standalone.server, "STORE", Mock(name="history")):
            live.read_api("/api/health", {})
        saved.read_api("/api/health", {})
        self.assertIs(live.json.call_args.args[0]["deploy_enabled"], True)
        self.assertIs(saved.json.call_args.args[0]["deploy_enabled"], False)

    def test_bundled_captures_and_read_only_job_api(self):
        fixtures = Path(standalone.__file__).with_name("captures")
        store = standalone.SavedRuns((fixtures,))
        self.assertEqual({run["profile"] for run in store.runs()},
                         {"frr-bmp-ipv4", "frr-ospfv2-lsdb"})
        handler = object.__new__(standalone.ReadOnlyHandler)
        handler.json = Mock()
        with patch.object(standalone.server, "STORE", store):
            handler.read_api("/api/runs", {})
            handler.json.assert_called_once_with({"runs": store.runs()})
        handler.deploy("/api/jobs", "127.0.0.1")
        self.assertEqual(handler.json.call_args.args[1], 405)
        with self.assertRaises(FileNotFoundError):
            store.get("a" * 32)
