#!/usr/bin/env python3
"""garmin_export_weight: one reading per day from a Garmin export, only new days are sent.
Synthetic entries in the export's own layout (DI-Connect-Wellness/<id>_userBioMetrics.json)."""

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import garmin_export_weight as gew  # noqa: E402


def entry(date, grams, source, ts, **extra):
    w = {"weight": grams, "sourceType": source, "timestampGMT": ts}
    w.update(extra)
    return {"metaData": {"calendarDate": date}, "weight": w}


class ReadSeries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = pathlib.Path(self.tmp.name) / "DI_CONNECT" / "DI-Connect-Wellness"
        d.mkdir(parents=True)
        data = [
            entry("2021-03-01", 70000.0, "MANUAL", "2021-03-01T20:00:00.0"),
            entry("2021-03-01", 71000.0, "INDEX_SCALE", "2021-03-01T07:00:00.0",
                  bodyFat=20.0, muscleMass=30000.0, boneMass=3000.0, bodyWater=55.0, bmi=22.0),
            entry("2021-03-02", 70500.0, "INDEX_SCALE", "2021-03-02T07:00:00.0"),
            entry("2021-03-02", 70400.0, "INDEX_SCALE", "2021-03-02T08:00:00.0"),
            {"metaData": {"calendarDate": "2021-03-03"}, "height": 180},   # no weight
            entry("2021-03-04", None, "INDEX_SCALE", "2021-03-04T07:00:00.0"),
        ]
        (d / "1_userBioMetrics.json").write_text(json.dumps(data))
        self.root = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_reading_per_day_scale_first_then_latest(self):
        s = gew.read_series(gew.find_files(self.root))
        self.assertEqual([r["date"] for r in s], ["2021-03-01", "2021-03-02"])
        self.assertEqual(s[0]["weightKg"], 71.0)            # scale beats a later typed one
        self.assertEqual(s[0]["muscleMassKg"], 30.0)
        self.assertEqual(s[0]["boneMassKg"], 3.0)
        self.assertEqual(s[0]["bodyFatPct"], 20.0)
        self.assertEqual(s[1]["weightKg"], 70.4)            # latest scale reading of the day
        self.assertTrue(all(r["source"] == "garmin" for r in s))
        self.assertNotIn("bmi", s[1])                       # absent fields left out

    def test_days_on_the_server_are_never_sent(self):
        s = gew.read_series(gew.find_files(self.root))
        self.assertEqual([r["date"] for r in gew.plan(s, {"2021-03-01"})], ["2021-03-02"])


if __name__ == "__main__":
    unittest.main()
