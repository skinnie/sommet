#!/usr/bin/env python3
"""Desktop backend: a tool that runs out of time gets a reply, not a dropped request.

GitHub #27 (2026-12-03): on an Ambit 3 Sport the move download stayed on loading, then the app
showed no moves and "Sommet's watch helper isn't running - close Sommet and open it again".
run_tool let subprocess.TimeoutExpired escape; no handler caught it, so the request closed with
no reply and the app read that as a dead helper. Checked here, no watch: a timed-out tool comes
back as exit code 124 with one plain sentence, and GET /api/activities answers 502 with that
sentence as its "error".

    python3 tools/test_backend_tool_timeout.py
"""
import io
import json
import pathlib
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "desktop" / "backend"))
sys.path.insert(0, str(HERE))
import server  # noqa: E402
import no_live_bluetooth  # noqa: E402
no_live_bluetooth.cut_off(server)


def _times_out(cmd, timeout=None, **_kw):
    raise subprocess.TimeoutExpired(cmd, timeout)


class ToolTimeout(unittest.TestCase):
    def setUp(self):
        self.saved_run = server.subprocess.run
        server.subprocess.run = _times_out

    def tearDown(self):
        server.subprocess.run = self.saved_run

    def test_run_tool_returns_a_plain_sentence(self):
        code, out, err = server.run_tool("exercise_log.py", ["--known-count", "0"], timeout=180)
        self.assertEqual(code, 124)
        self.assertEqual(err, "No answer within 3 minutes. Check the device is connected and "
                              "try again.")
        self.assertEqual(json.loads(out), {"ok": False, "error": err, "timed_out": True})
        # Under 90 s in seconds (a 15 s Magene read is not "more than 1 minute"), and a
        # caller's own sentence wins.
        self.assertIn("within 15 seconds", server.run_tool("magene_pages.py", [], timeout=15)[2])
        self.assertEqual(server.run_tool("x.py", [], timeout=5, timeout_msg="Mine.")[2], "Mine.")

    def test_activities_answers_instead_of_dropping_the_request(self):
        sent = []
        handler = server.Handler.__new__(server.Handler)
        handler.path = "/api/activities?known_count=0&device=0x001b"
        handler.wfile = io.BytesIO()
        handler._send_json = lambda status, body: sent.append((status, body))
        saved_demo = server.demo_ambit
        server.demo_ambit = lambda: False
        try:
            handler._handle_activities()
        finally:
            server.demo_ambit = saved_demo
        self.assertEqual(len(sent), 1)
        status, body = sent[0]
        self.assertEqual(status, 502)
        self.assertIn("more than 15 minutes", body["error"])


if __name__ == "__main__":
    unittest.main()
