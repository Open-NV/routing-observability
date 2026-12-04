import os
import socket
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import run as lab


class EndpointTests(unittest.TestCase):
    def test_remote_context_rejected_before_deployment(self):
        reply = subprocess.CompletedProcess([], 0, stdout="ssh://remote-host")
        with patch.dict(os.environ, {}, clear=True), patch.object(subprocess, "run", return_value=reply) as runner:
            with self.assertRaisesRegex(RuntimeError, "local Docker Unix socket"):
                lab.local_endpoint()
            self.assertEqual(runner.call_args.args[0][:3], ["docker","context","inspect"])
            self.assertEqual(runner.call_count, 1)

    def test_remote_host_and_conflicting_context_rejected(self):
        with patch.dict(os.environ, {"DOCKER_HOST":"tcp://127.0.0.1:2375"}, clear=True):
            with self.assertRaises(RuntimeError):
                lab.local_endpoint()
            with patch.dict(os.environ, {"DOCKER_CONTEXT":"alternate"}):
                with self.assertRaisesRegex(RuntimeError, "both DOCKER_HOST"):
                    lab.local_endpoint()

    def test_pinned_socket_survives_ambient_context_change(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as sock:
            path = Path(tmp)/"d.sock"
            sock.bind(str(path))
            uri = "unix://" + str(path)
            with patch.dict(os.environ, {"DOCKER_HOST":uri}, clear=True):
                self.assertEqual(lab.local_endpoint(), uri)
            with patch.object(lab,"endpoint",uri), patch.dict(os.environ, {"DOCKER_CONTEXT":"remote"}):
                with patch.object(subprocess,"run") as runner:
                    lab.run(lab.COMPOSE + ["ps"])
                    self.assertEqual(runner.call_args.args[0][:3], ["docker","--host",uri])
                    env = runner.call_args.kwargs["env"]
                    self.assertNotIn("DOCKER_CONTEXT", env)
                    self.assertEqual(env["DOCKER_HOST"], uri)

    def test_old_engine_rejected_before_creating_runtime(self):
        with patch.object(lab,"output",return_value="1.47"), patch.object(lab,"run") as runner:
            with self.assertRaisesRegex(RuntimeError, "API 1.48"):
                lab.up()
            runner.assert_not_called()
