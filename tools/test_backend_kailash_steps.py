#!/usr/bin/env python3
"""Desktop backend: a Kailash's steps are read on every sync (today's count only).

/api/watch/steps used to answer "Sommet doesn't read this watch's steps yet" for a Kailash.
It now runs tools/kailash_steps.py (cable) and returns today's count in the Ambit3's reply shape,
so the desktop stores it per watch and adds it to the day's sum. The watch's 30 stored days carry
wrong dates (sommet-builds/kailash-steps-re/FINDINGS.md) and are not sent; a watch clock more
than a day away from the PC's is refused. Checked here, no watch.

    python3 tools/test_backend_kailash_steps.py
"""
import datetime
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "desktop" / "backend"))
sys.path.insert(0, str(HERE))
import server  # noqa: E402
import no_live_bluetooth  # noqa: E402
no_live_bluetooth.cut_off(server)

PC_TODAY = datetime.date(2026, 12, 15)


def tool_result(date="2026-12-15", steps=4321):
    return {"ok": True, "ids_from": "its own descriptor", "query": 0x91,
            "today": {"time": f"{date}T10:20:00", "date": date, "steps": steps},
            "history_raw": [100, None, 300], "history_labels": ["a", "b", "c"]}


class Reply(unittest.TestCase):
    def test_today_only(self):
        r = server.kailash_steps_reply(tool_result(), PC_TODAY)
        self.assertEqual(r, {"ok": True, "days": [{"date": "2026-12-15", "steps": 4321,
                                                   "today": True}]})

    def test_watch_a_day_ahead_or_behind_is_fine(self):
        for d in ("2026-12-14", "2026-12-16"):
            self.assertTrue(server.kailash_steps_reply(tool_result(d), PC_TODAY)["ok"])

    def test_clock_not_set_is_refused(self):
        r = server.kailash_steps_reply(tool_result("2015-11-12"), PC_TODAY)
        self.assertFalse(r["ok"])
        self.assertNotIn("days", r)

    def test_no_count_today_stores_nothing(self):
        self.assertEqual(server.kailash_steps_reply(tool_result(steps=None), PC_TODAY),
                         {"ok": True, "days": []})

    def test_tool_error_passes_through(self):
        r = server.kailash_steps_reply({"ok": False, "error": "no watch"}, PC_TODAY)
        self.assertEqual(r, {"ok": False, "error": "no watch"})


class Endpoint(unittest.TestCase):
    def setUp(self):
        self.calls, self.sent = [], []
        self.saved = (server.run_tool, server.use_ble, server.linked_is_kailash,
                      server.selected_is_legacy, server.demo_ambit)
        today = datetime.datetime.now().date().isoformat()
        server.run_tool = lambda *a, **k: self.calls.append((a, k)) or (
            0, json.dumps(tool_result(today)), "")
        server.use_ble = lambda: False
        server.selected_is_legacy = lambda: False
        server.demo_ambit = lambda: False
        self.h = server.Handler.__new__(server.Handler)
        self.h._send_json = lambda code, obj: self.sent.append((code, obj))

    def tearDown(self):
        (server.run_tool, server.use_ble, server.linked_is_kailash,
         server.selected_is_legacy, server.demo_ambit) = self.saved

    def get(self, path):
        self.h.path = path
        self.h._handle_watch_steps()
        return self.sent[-1]

    def test_cable_kailash_by_product_id(self):
        server.linked_is_kailash = lambda: False
        code, body = self.get("/api/watch/steps?device=42")
        self.assertEqual(code, 200)
        self.assertEqual(self.calls[0][0][0], "kailash_steps.py")
        self.assertEqual(body["days"][0]["steps"], 4321)

    def test_linked_kailash_without_params(self):
        server.linked_is_kailash = lambda: True
        code, body = self.get("/api/watch/steps")
        self.assertEqual(code, 200)
        self.assertEqual(self.calls[0][0][0], "kailash_steps.py")
        self.assertTrue(body["days"][0]["today"])

    def test_ambit3_still_uses_its_own_reader(self):
        server.linked_is_kailash = lambda: False
        server.run_tool = lambda *a, **k: self.calls.append((a, k)) or (0, '{"ok": true}', "")
        self.get("/api/watch/steps")
        self.assertEqual(self.calls[0][0][0], "ambit_steps.py")


if __name__ == "__main__":
    unittest.main()
