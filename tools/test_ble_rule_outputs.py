#!/usr/bin/env python3
"""Moves downloaded over Bluetooth carry their logged Suunto App outputs, named after the apps.

Until 2026-12-13 only the cable read did (exercise_log.py's move{n}.rules.json): a Bluetooth move
came without app names in its FIT and without the series the app charts are drawn from (GitHub
#27, question 3). The two regions the names come from are read once per download, only when a
move has an output, and never on a Kailash. No watch, no network.

    python3 tools/test_ble_rule_outputs.py
"""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "desktop" / "backend"))
sys.path.insert(0, str(HERE))
import server  # noqa: E402
import no_live_bluetooth  # noqa: E402
no_live_bluetooth.cut_off(server)
import exercise_log  # noqa: E402


def periodic(ms, value):
    return {"type": "periodic", "time": ms,
            "values": [{"type": 0x64, "name": "ruleoutput1", "value": value}]}


class FakeBle:
    def __init__(self):
        self.fit_labels = []

    def to_fit(self, header, samples, rule_labels=None):
        self.fit_labels.append(rule_labels)
        return b"FIT"

    def to_gpx(self, header, samples):
        return "<gpx/>"


class Case(unittest.TestCase):
    def setUp(self):
        self.saved = (server.Handler._read_rule_label_regions_ble, exercise_log.resolve_rule_labels)
        self.region_reads = 0
        case = self

        def regions(handler):
            case.region_reads += 1
            return (b"cm", b"apps")
        server.Handler._read_rule_label_regions_ble = regions
        exercise_log.resolve_rule_labels = (
            lambda samples, cm, apps: {"ruleoutput1": "Steps"} if (cm, apps) == (b"cm", b"apps") else {})

    def tearDown(self):
        server.Handler._read_rule_label_regions_ble, exercise_log.resolve_rule_labels = self.saved

    def send(self, entries):
        sent = []
        h = server.Handler.__new__(server.Handler)
        h._send_json = lambda code, obj: sent.append((code, obj))
        ble = FakeBle()
        h._send_activities_ble(ble, {"entries": len(entries)}, entries, 0, False)
        self.assertEqual(sent[0][0], 200)
        return sent[0][1]["activities"], ble

    def test_logged_outputs_are_named_and_sent(self):
        with_app = ({}, [{"type": "activity", "sportmode": 3}, periodic(1000, 5), periodic(2000, 7)])
        without = ({}, [{"type": "activity", "sportmode": 1}])
        acts, ble = self.send([with_app, without, with_app])
        self.assertEqual(self.region_reads, 1)                       # once per download
        self.assertEqual(acts[0]["rule_outputs"],
                         {"ruleoutput1": {"label": "Steps", "times": [1.0, 2.0], "values": [5, 7]}})
        self.assertIsNone(acts[1]["rule_outputs"])
        self.assertEqual(ble.fit_labels, [{"ruleoutput1": "Steps"}, {}, {"ruleoutput1": "Steps"}])

    def test_no_outputs_no_region_reads(self):
        acts, _ = self.send([({}, [{"type": "activity", "sportmode": 1}])])
        self.assertEqual(self.region_reads, 0)
        self.assertIsNone(acts[0]["rule_outputs"])

    def test_kailash_reads_nothing(self):
        server.Handler._read_rule_label_regions_ble = self.saved[0]
        saved = server.linked_is_kailash
        server.linked_is_kailash = lambda: True
        try:
            h = server.Handler.__new__(server.Handler)
            self.assertEqual(h._read_rule_label_regions_ble(), (None, None))
        finally:
            server.linked_is_kailash = saved


if __name__ == "__main__":
    unittest.main()
