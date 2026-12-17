#!/usr/bin/env python3
"""Copying sport modes between models (tools/sport_mode_copy.py), ticket traverse-alpha-vertical/11.

The source is the public demo Peak region (desktop/backend/demo_data/custommodes.bin, a factory
Ambit3 Peak with a Triathlon). Targets: an empty watch of each model, plus the real private
Vertical/Alpha/Sport regions when present (sommet-builds/, skipped otherwise).

    python3 tools/test_sport_mode_copy.py
"""
import copy
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import custom_modes as cm  # noqa: E402
import custom_modes_write as cmw  # noqa: E402
import sport_mode_copy as smc  # noqa: E402
import sport_mode_manage as sm  # noqa: E402

PEAK = HERE.parent / "desktop" / "backend" / "demo_data" / "custommodes.bin"
PRIVATE = HERE.parent.parent / "sommet-builds"
VERTICAL = PRIVATE / "sportmode-fixtures" / "vertical-factory-custommodes.bin"
ALPHA = PRIVATE / "p5q-cap" / "alpha-custommodes-before.bin"
SPORT = PRIVATE / "p5q-cap" / "sport-original-custommodes.bin"
ROWS = sm.load_catalogue()[1]
FT = {n: i for i, n in cm.FIELD_TYPES.items()}
NOW = 1790000000


def peak():
    return cm.decode(PEAK.read_bytes())


def empty():
    return {"exercise_modes": [], "sport_modes": [], "format_type": 2}


def roundtrip(decoded):
    body = cmw.build_custom_modes_body(decoded)
    return cm.decode(body + b"\xff" * (12288 - len(body)))


def mode(decoded, name):
    return sm.find_exercise(decoded, name)[1]


def entry(plan, name):
    return next(m for m in plan["modes"] if m["name"] == name)


def peak_with_barograph():
    """The demo Peak, with a Barograph graph screen and an air-pressure row added to Trekking."""
    d = peak()
    tr = mode(d, "Trekking")
    graph = {"Template": 257, "TemplateName": "PID_RUNNER_GPS_TEMPLATE_1G_GRAPH", "Type": 10,
             "Fields": [{"Index": 1, "IndexName": "FT_TIME", "Type": FT["FT_BARO"], "Shortcuts": []},
                        {"Index": 2, "IndexName": "FT_TIME_SEC", "Type": FT["FT_BARO_GRAPH"],
                         "Shortcuts": []},
                        {"Index": 3, "IndexName": "FT_DATE", "Type": FT["FT_TIMER"],
                         "Shortcuts": []}]}
    users = [x for x in tr["Displays"] if cm.is_user_display(x)]
    tail = [x for x in tr["Displays"] if not cm.is_user_display(x)]
    tr["Displays"] = users[:3] + [graph] + tail
    return d


class PeakToVertical(unittest.TestCase):
    def test_barograph_dropped_air_pressure_kept_profile_zero(self):
        src = peak_with_barograph()
        plan = smc.plan_copy(src, empty(), "vertical", ["Trekking"])
        e = entry(plan, "Trekking")
        self.assertEqual(e["action"], "copy")
        self.assertTrue(any("screen 4 dropped" in c and "Barograph" in c for c in e["changes"]))
        out = roundtrip(smc.apply_copy(plan, src, empty(), "vertical", now=NOW))
        m = mode(out, "Trekking")
        self.assertEqual(m["Settings"]["AltiBaroMode"], 0)
        ids = {f["Type"] for x in m["Displays"] for f in x["Fields"]}
        self.assertNotIn(FT["FT_BARO_GRAPH"], ids)
        self.assertEqual(sum(cm.is_user_display(x) for x in m["Displays"]), 3)

    @unittest.skipUnless(VERTICAL.exists(), "no Vertical fixture (private)")
    def test_real_vertical_all_modes(self):
        src, tgt = peak(), cm.decode(VERTICAL.read_bytes())
        plan = smc.plan_copy(src, tgt, "vertical")
        t = plan["totals"]
        self.assertLessEqual(t["sportModes"], 10)
        out = roundtrip(smc.apply_copy(plan, src, tgt, "vertical", now=NOW))
        self.assertEqual(len(out["sport_modes"]), t["sportModes"])
        tri = sm.find_sport_mode(out, "Triathlon")[1]
        legs = [out["exercise_modes"][i]["Settings"]["Name"] for i in tri["Exercises"]]
        self.assertEqual(legs, ["Openwater swim", "Transition", "Cycling", "Transition", "Running"])
        # replaced modes keep their slot number; new ones never clash with Suunto Link's
        before = {s["Name"]: s.get("Order") for s in tgt["sport_modes"]}
        for s in out["sport_modes"]:
            if s["Name"] in before:
                self.assertEqual(s.get("Order"), before[s["Name"]])
            else:
                self.assertGreater(s["Order"], len(tgt["sport_modes"]))


class PeakToAlpha(unittest.TestCase):
    def test_four_screens_name_16_multisport_blocked(self):
        src = peak()
        long = "Cycling with a long name"
        sm.find_sport_mode(src, "Cycling")[1]["Name"] = long
        mode(src, "Cycling")["Settings"]["Name"] = long
        plan = smc.plan_copy(src, empty(), "alpha")
        tri = entry(plan, "Triathlon")
        self.assertEqual(tri["action"], "skip")
        self.assertIn("one by one", tri["blocked"])
        cyc = entry(plan, long)
        self.assertEqual(cyc["targetName"], long.encode()[:16].decode().rstrip())
        # 5 screens: the power one goes (nothing of it exists on the Alpha), the rest fit in 4.
        self.assertTrue(any("screen 4 dropped" in c and "none of its rows" in c
                            for c in cyc["changes"]), cyc["changes"])
        out = roundtrip(smc.apply_copy(plan, src, empty(), "alpha", now=NOW))
        self.assertLessEqual(len(out["sport_modes"]), 5)
        m = mode(out, cyc["targetName"])
        s = m["Settings"]
        self.assertLessEqual(len(s["Name"].encode()), 16)
        self.assertEqual(sum(cm.is_user_display(x) for x in m["Displays"]), 4)
        self.assertEqual((s["HrHigh"], s["HrLow"], s["HrLimitsUse"]), (170, 120, 0))
        self.assertEqual((s["IntTimerFlags"], s["IntTimerCount"], s["AutoScrolling"]), (0, 99, 0))
        self.assertEqual((s["BacklightMode"], s["DisplayMode"], s["QuickNavigation"]), (255, 255, 0))
        self.assertEqual(s["UseHw"] & ~(sm.HW_HR_BELT | sm.HW_SENSOR_SEARCH | sm.HW_ACCELEROMETER), 0)
        tail = [x["Type"] for x in m["Displays"] if not cm.is_user_display(x)]
        self.assertEqual(tail, [x["Type"] for x in sm.TRAVERSE_FAMILY_NEW_MODE_DISPLAYS[1:]])
        lacks = smc.dropped_field_ids("Loon")
        ids = {i for x in m["Displays"] if cm.is_user_display(x) for f in x["Fields"]
               for i in [f["Type"], *f["Shortcuts"]]}
        self.assertFalse(ids & set(lacks))

    @unittest.skipUnless(ALPHA.exists(), "no Alpha fixture (private)")
    def test_real_alpha_limit(self):
        src, tgt = peak(), cm.decode(ALPHA.read_bytes())
        plan = smc.plan_copy(src, tgt, "alpha")
        self.assertEqual(plan["totals"]["sportModes"], 5)
        self.assertTrue(any("no room" in (m["blocked"] or "") for m in plan["modes"]))
        out = roundtrip(smc.apply_copy(plan, src, tgt, "alpha", now=NOW))
        self.assertEqual(len(out["sport_modes"]), 5)


class SportToPeak(unittest.TestCase):
    @unittest.skipUnless(SPORT.exists(), "no Sport fixture (private)")
    def test_profile_from_default_apps_not_copied(self):
        src, tgt = cm.decode(SPORT.read_bytes()), peak()
        plan = smc.plan_copy(src, tgt, "peak", source_model="sport")
        run = entry(plan, "Running")
        self.assertTrue(any("Suunto App" in c for c in run["changes"]))
        out = roundtrip(smc.apply_copy(plan, src, tgt, "peak", source_model="sport", now=NOW))
        m = mode(out, "Running")
        self.assertEqual(m["Rules"], [])
        self.assertEqual(m["Settings"]["AltiBaroMode"],
                         sm.activity_defaults(ROWS, 3, "Emu")["altiBaroProfile"])


class PeakToPeak(unittest.TestCase):
    def test_no_changes(self):
        src, tgt = peak(), peak()
        plan = smc.plan_copy(src, tgt, "peak")
        for e in plan["modes"]:
            self.assertEqual((e["action"], e["changes"], e["blocked"]), ("replace", [], None),
                             e["name"])
        out = roundtrip(smc.apply_copy(plan, src, tgt, "peak", now=NOW))
        self.assertEqual([(s["Name"], s["Exercises"], s["Order"]) for s in out["sport_modes"]],
                         [(s["Name"], s["Exercises"], s["Order"]) for s in tgt["sport_modes"]])
        for a, b in zip(out["exercise_modes"], tgt["exercise_modes"]):
            if not any(b["Settings"]["Name"] == s["Name"] or
                       tgt["exercise_modes"].index(b) in s["Exercises"]
                       for s in tgt["sport_modes"]):
                continue                     # an orphan the copy never touches
            self.assertEqual(a["Settings"], b["Settings"])
            self.assertEqual(a["Displays"], b["Displays"])


class Limits(unittest.TestCase):
    def test_target_full_is_blocked_and_nothing_written_past_it(self):
        tgt = peak()
        for i in range(10 - len(tgt["sport_modes"])):
            tgt = sm.create_sport_mode(tgt, f"Filler {i}", 3, rows=ROWS, now=NOW)[-1]
        src = peak()
        mode(src, "Trekking")["Settings"]["Name"] = "Trekking 2"
        sm.find_sport_mode(src, "Trekking")[1]["Name"] = "Trekking 2"
        plan = smc.plan_copy(src, tgt, "peak", ["Trekking 2", "Running"])
        self.assertIn("no room", entry(plan, "Trekking 2")["blocked"])
        self.assertEqual(entry(plan, "Running")["action"], "replace")   # replacing needs no room
        out = smc.apply_copy(plan, src, tgt, "peak", now=NOW)
        self.assertEqual(len(out["sport_modes"]), 10)

    def test_unticked_modes_are_skipped(self):
        plan = smc.plan_copy(peak(), empty(), "vertical", ["Running"])
        self.assertEqual([m["name"] for m in plan["modes"] if m["action"] != "skip"], ["Running"])

    def test_cli_prints_a_plan(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = smc.main(["--source", str(PEAK), "--target", str(PEAK), "--target-model",
                           "peak", "--json"])
        self.assertEqual(rc, 0)
        self.assertIn('"ok": true', buf.getvalue())


class AlphaGetsClosestRows(unittest.TestCase):
    """André 2026-12-17 ("b"): a row the Alpha lacks gets the closest row it has, not Empty."""

    def _user(self, m):
        return [x for x in m["Displays"] if cm.is_user_display(x)]

    def test_lacking_rows_become_closest_rows(self):
        src = peak()
        plan = smc.plan_copy(src, empty(), "alpha", ["Cycling"])
        out = roundtrip(smc.apply_copy(plan, src, empty(), "alpha", now=NOW))
        lacks = set(smc.dropped_field_ids("Loon"))
        before = [x for x in self._user(mode(src, "Cycling"))
                  if not smc._all_lacking(x, lacks)][:4]
        after = self._user(mode(out, "Cycling"))
        subbed = 0
        for b, a in zip(before, after):
            seen = []
            for fb, fa in zip(b["Fields"], a["Fields"]):
                ids = [fa["Type"], *fa["Shortcuts"]]
                self.assertFalse(set(ids) & lacks)
                if fb["Type"] in lacks and fa["Type"] != 0:
                    want = smc.SUBSTITUTES_IDS[fb["Type"]]
                    self.assertIn(fa["Type"], want)
                    subbed += 1
                seen += [i for i in ids if i]
            self.assertEqual(b["Template"], a["Template"])
            self.assertEqual(len(seen), len(set(seen)), "a row shown twice on one screen")
        c = entry(plan, "Cycling")["changes"]
        self.assertTrue(any(" shown as " in x for x in c), c)
        self.assertGreater(subbed, 0)

    def test_substitute_already_on_screen_stays_empty(self):
        src = peak()
        cyc = mode(src, "Cycling")
        d = self._user(cyc)[0]
        d["Fields"][0]["Type"], d["Fields"][0]["Shortcuts"] = FT["FT_TE"], []
        d["Fields"][1]["Type"], d["Fields"][1]["Shortcuts"] = FT["FT_HEART_RATE_AVG"], []
        plan = smc.plan_copy(src, empty(), "alpha", ["Cycling"])
        out = roundtrip(smc.apply_copy(plan, src, empty(), "alpha", now=NOW))
        a = self._user(mode(out, "Cycling"))[0]
        self.assertEqual((a["Fields"][0]["Type"], a["Fields"][0]["Shortcuts"]), (0, []))
        self.assertEqual(a["Fields"][1]["Type"], FT["FT_HEART_RATE_AVG"])

    def test_same_family_copy_unchanged(self):
        src = peak()
        plan = smc.plan_copy(src, empty(), "peak", ["Cycling"])
        self.assertFalse(any(" shown as " in x for x in entry(plan, "Cycling")["changes"]))


if __name__ == "__main__":
    unittest.main()
