#!/usr/bin/env python3
"""A plan entry with no sport mode gets the watch's running mode (P5Q 2026-12-17: the app sent
"" before it had read the watch's modes, and the sync was refused)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import training_calendar as TC  # noqa: E402


def mode(name, act):
    return {"Settings": {"Name": name, "ActivityID": act}}


DECODED = {"exercise_modes": [mode("Cycling", 4), mode("Running", 3), mode("Run a route", 3)]}


class DefaultMode(unittest.TestCase):
    def test_empty_mode_gets_first_running_mode(self):
        entries = [{"date": "2026-12-18", "mode": "", "workout": {}},
                   {"date": "2026-12-19", "workout": {}},
                   {"date": "2026-12-20", "mode": "Cycling", "workout": {}}]
        TC.fill_default_mode(entries, DECODED)
        self.assertEqual([e["mode"] for e in entries], ["Running", "Running", "Cycling"])

    def test_no_running_mode_takes_the_first(self):
        e = [{"date": "2026-12-18", "mode": " ", "workout": {}}]
        TC.fill_default_mode(e, {"exercise_modes": [mode("Trekking", 11)]})
        self.assertEqual(e[0]["mode"], "Trekking")

    def test_no_modes_leaves_it(self):
        e = [{"date": "2026-12-18", "mode": "", "workout": {}}]
        TC.fill_default_mode(e, {"exercise_modes": []})
        self.assertEqual(e[0]["mode"], "")

    def test_no_modes_and_no_mode_key_still_gives_a_mode_key(self):
        # Code review 2026-12-23: sync() reads e["mode"]; an entry sent with no "mode" at all to
        # a watch whose modes decode to none raised KeyError (no JSON reply) instead of listing
        # that workout as failed.
        e = [{"date": "2026-12-18", "workout": {}}]
        TC.fill_default_mode(e, {"exercise_modes": []})
        self.assertEqual(e[0]["mode"], "")


if __name__ == "__main__":
    unittest.main()
