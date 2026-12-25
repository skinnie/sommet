#!/usr/bin/env python3
"""Codex review #18 and round 2: a workout with no sport mode and its Today card get the same
sport (training_calendar.pick_default_mode), and when the watch's sport modes can't be read the
card is not guessed (and the cards already there are not cleared). No watch."""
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

RIDE = {"entries": [{"date": "2026-12-20", "mode": "",
                     "workout": {"name": "Ride", "activityId": 4, "steps": []}}], "write": True}


class CardSport(unittest.TestCase):
    def setUp(self):
        self.sent, self.plans, self.tools = [], [], []
        self.modes_ok = True
        self.saved = (server.run_tool, server.use_ble, server.selected_is_kailash)
        server.use_ble = lambda: False
        server.selected_is_kailash = lambda: False

        def run_tool(name, args, **k):
            self.tools.append(name)
            if name == "custom_modes.py":
                if not self.modes_ok:
                    return 1, "", "no watch"
                return 0, json.dumps({"exerciseModes": [
                    {"name": "Running", "activityId": 3}, {"name": "Trail", "activityId": 3}]}), ""
            if name == "training_program.py":
                if "--plan" in args:
                    self.plans.append(json.loads(pathlib.Path(args[args.index("--plan") + 1]).read_text()))
                return 0, '{"ok": true, "count": 1}', ""
            return 0, "{}", ""
        server.run_tool = run_tool
        self.h = server.Handler.__new__(server.Handler)
        self.h._send_json = lambda code, obj: self.sent.append((code, obj))

    def tearDown(self):
        server.run_tool, server.use_ble, server.selected_is_kailash = self.saved

    def test_no_cycling_mode_means_the_card_follows_the_workout_to_running(self):
        self.h._handle_trainingprogram_planned_moves(json.loads(json.dumps(RIDE)))
        (code, obj), = self.sent
        self.assertEqual(code, 200)
        self.assertEqual(self.plans[0]["items"][0]["activityId"], 3)   # Running, like the workout

    def test_modes_not_read_defers_the_card_and_clears_nothing(self):
        self.modes_ok = False
        self.h._handle_trainingprogram_planned_moves(json.loads(json.dumps(RIDE)))
        (code, obj), = self.sent
        self.assertEqual((code, obj["written"], obj["cardDeferred"]), (200, False, ["2026-12-20"]))
        self.assertNotIn("training_program.py", self.tools)              # no write, no clear

    def test_one_deferred_card_keeps_every_card_already_there(self):
        # A card write replaces the whole list: sending only the workout with a named sport
        # erased the card of the one still waiting for the sport modes.
        self.modes_ok = False
        body = json.loads(json.dumps(RIDE))
        body["entries"].append({"date": "2026-12-21", "mode": "Running",
                                "workout": {"name": "Run", "activityId": 3, "steps": []}})
        self.h._handle_trainingprogram_planned_moves(body)
        (code, obj), = self.sent
        self.assertEqual((code, obj["written"], obj["cardDeferred"]), (200, False, ["2026-12-20"]))
        self.assertNotIn("training_program.py", self.tools)


if __name__ == "__main__":
    unittest.main()
