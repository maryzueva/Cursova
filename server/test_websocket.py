"""Integration test for a running local TactiMap server."""

import json
import os
import unittest
from time import monotonic

from websockets.sync.client import connect


class SeaWebSocketTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("TACTIMAP_TEST_WS"), "Set TACTIMAP_TEST_WS to run against a local server")
    def test_initial_messages_and_pause(self):
        url = os.environ["TACTIMAP_TEST_WS"]
        with connect(url, open_timeout=10, close_timeout=2) as socket:
            initial = [json.loads(socket.recv(timeout=10)) for _ in range(4)]
            self.assertEqual([message["type"] for message in initial], ["hello", "snapshot", "btr", "status"])
            self.assertTrue(initial[1]["tracks"])
            self.assertIs(initial[3]["paused"], False)
            socket.send(json.dumps({"type": "pause"}))
            deadline = monotonic() + 5
            while (remaining := deadline - monotonic()) > 0:
                response = json.loads(socket.recv(timeout=remaining))
                if response["type"] == "status":
                    self.assertIs(response["paused"], True)
                    return
            self.fail("No status received after pause")
