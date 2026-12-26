#!/usr/bin/env python3
"""The sport-mode mirror (sync_write_sportmodes.py) checks both payloads and both areas before
either is written, and a read-back that fails puts both back together (Codex review #5).
A fake watch; the source is the public demo Peak's sport modes."""
import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ambit_format as F  # noqa: E402
import custom_modes as cm  # noqa: E402
import sync_write_sportmodes as SW  # noqa: E402
from test_training_calendar import region  # noqa: E402

PEAK = HERE.parent / "desktop" / "backend" / "demo_data" / "custommodes.bin"


def padded(blob, size):
    return bytes(blob) + b"\xff" * (size - len(blob))


class FakeWatch:
    def __init__(self, apps_bytes, cm_bytes):
        self.mem = {F.APPS_BASE: bytearray(padded(apps_bytes, F.APPS_REGION_SIZE)),
                    F.CUSTOM_MODES_BASE: bytearray(padded(cm_bytes, F.CUSTOM_MODES_REGION_SIZE))}
        self.map = {"Apps": (F.APPS_BASE, F.APPS_REGION_SIZE),
                    "CustomModes": (F.CUSTOM_MODES_BASE, F.CUSTOM_MODES_REGION_SIZE)}
        self.writes = []
        self.garble_cm = 0
        self.stop_cm = 0

    def send_plan(self, link, flash, layout, commit=True):
        for name, base, blob in layout:
            if blob is None:
                continue
            if name == "CustomModes" and self.stop_cm:
                self.stop_cm -= 1
                raise RuntimeError("no reply from the watch")
            data = bytearray(blob)
            if name == "CustomModes" and self.garble_cm:
                self.garble_cm -= 1
                data[0] ^= 0xFF
            self.mem[base][:len(data)] = data
            self.writes.append(name)

    def read_flash(self, link, base, size, label=None):
        return bytes(self.mem[base][:size])


class FakeLink:
    def __init__(self, **kw):
        pass

    def open(self):
        pass

    def command(self, *a, **k):
        return b""


class Mirror(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
        self.addCleanup(__import__("shutil").rmtree, self.tmp)
        self.src_cm = padded(PEAK.read_bytes(), F.CUSTOM_MODES_REGION_SIZE)
        self.src_apps = padded(region(("New app", 1)), F.APPS_REGION_SIZE)
        old = cm.decode(PEAK.read_bytes())
        old["exercise_modes"] = old["exercise_modes"][:3]
        old["sport_modes"] = [s for s in old["sport_modes"] if all(i < 3 for i in s["Exercises"])]
        import custom_modes_write as cmw
        self.old_cm = cmw.build_custom_modes_body(old, old.get("format_type", 2))
        self.old_apps = region(("Old one", 1), ("Old two", 1))
        self.watch = FakeWatch(self.old_apps, self.old_cm)
        for name, value in (("Link", FakeLink), ("send_plan", self.watch.send_plan),
                            ("read_flash", self.watch.read_flash),
                            ("read_memory_map", lambda link: dict(self.watch.map))):
            self.addCleanup(setattr, SW, name, getattr(SW, name))
            setattr(SW, name, value)
        for n, data in (("a.bin", self.src_apps), ("c.bin", self.src_cm)):
            pathlib.Path(self.tmp, n).write_bytes(data)

    def run_mirror(self):
        out = io.StringIO()
        argv = sys.argv
        sys.argv = ["x", "--apps", f"{self.tmp}/a.bin", "--custom-modes", f"{self.tmp}/c.bin",
                    "--backup-dir", self.tmp, "--write", "--json"]
        try:
            with contextlib.redirect_stdout(out):
                code = SW.main()
        finally:
            sys.argv = argv
        return code, json.loads(out.getvalue().strip().splitlines()[-1])

    def test_a_good_mirror_writes_both(self):
        code, res = self.run_mirror()
        self.assertEqual((code, res["ok"], self.watch.writes), (0, True, ["Apps", "CustomModes"]))

    def test_bad_sport_modes_stop_before_apps_is_written(self):
        def refuse(blob):
            raise ValueError("refusing to write CustomModes: field Type/Shortcut invariant broken")
        self.addCleanup(setattr, SW, "refuse_bad_custom_modes", SW.refuse_bad_custom_modes)
        SW.refuse_bad_custom_modes = refuse
        code, res = self.run_mirror()
        self.assertEqual((code, res["ok"], self.watch.writes), (1, False, []))

    def test_an_apps_area_too_small_or_missing_writes_nothing(self):
        self.watch.map["Apps"] = (F.APPS_BASE, 16)
        code, res = self.run_mirror()
        self.assertEqual((code, self.watch.writes), (1, []))
        self.assertIn("holds 16", res["error"])
        del self.watch.map["Apps"]
        code, res = self.run_mirror()
        self.assertEqual((code, self.watch.writes), (1, []))
        self.assertIn("does not declare", res["error"])

    def test_a_bad_read_back_puts_both_back(self):
        self.watch.garble_cm = 1
        code, res = self.run_mirror()
        self.assertEqual((code, res["ok"], res["rolledBack"]), (1, False, True))
        self.assertEqual(self.watch.writes, ["Apps", "CustomModes", "Apps", "CustomModes"])
        self.assertEqual(bytes(self.watch.mem[F.APPS_BASE][:len(self.old_apps)]), self.old_apps)
        self.assertEqual(bytes(self.watch.mem[F.CUSTOM_MODES_BASE][:len(self.old_cm)]), self.old_cm)

    def test_a_watch_without_apps_still_gets_its_sport_modes_back(self):
        # An erased Apps list can't be put back, and the sport modes were then left wrong too.
        self.watch.mem[F.APPS_BASE][:] = b"\xff" * F.APPS_REGION_SIZE
        self.watch.garble_cm = 1
        code, res = self.run_mirror()
        self.assertEqual((code, res["ok"], res["rolledBack"]), (1, False, True))
        self.assertEqual(bytes(self.watch.mem[F.CUSTOM_MODES_BASE][:len(self.old_cm)]), self.old_cm)
        self.assertIn("the copied apps stay", res["error"])

    def test_a_half_written_app_list_is_not_reported_as_put_back(self):
        # Nothing to put back for a watch without apps, so what is there now must be checked.
        self.watch.mem[F.APPS_BASE][:] = b"\xff" * F.APPS_REGION_SIZE
        real = self.watch.send_plan

        def half(link, flash, layout, commit=True):
            if layout[0][0] == "Apps":
                self.watch.mem[F.APPS_BASE][:8] = bytes(layout[0][2])[:8]
                raise RuntimeError("no reply from the watch")
            return real(link, flash, layout, commit)
        SW.send_plan = half
        code, res = self.run_mirror()
        self.assertEqual((code, res["ok"], res["rolledBack"]), (1, False, False))
        self.assertIn("could not be verified", res["error"])
        self.assertEqual(bytes(self.watch.mem[F.CUSTOM_MODES_BASE][:len(self.old_cm)]), self.old_cm)

    def test_a_write_that_stops_halfway_puts_both_back(self):
        self.watch.stop_cm = 1
        code, res = self.run_mirror()
        self.assertEqual((code, res["ok"], res["rolledBack"]), (1, False, True))
        self.assertEqual(bytes(self.watch.mem[F.APPS_BASE][:len(self.old_apps)]), self.old_apps)
        self.assertEqual(bytes(self.watch.mem[F.CUSTOM_MODES_BASE][:len(self.old_cm)]), self.old_cm)


class SportModeSize(unittest.TestCase):
    """Codex review #4: a body bigger than the watch's CustomModes area, or no area declared."""

    def test_region_problem(self):
        import write_nav as W
        found = {"CustomModes": (0x2000, 12288)}
        self.assertIsNone(W.region_problem(found, "CustomModes", 12288))
        self.assertIn("holds 12288", W.region_problem(found, "CustomModes", 12289))
        self.assertIn("does not declare", W.region_problem({}, "CustomModes", 10))
        self.assertIn("not 0x001000", W.region_problem(found, "CustomModes", 10, 0x1000))


if __name__ == "__main__":
    unittest.main()
