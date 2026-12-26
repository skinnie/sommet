#!/usr/bin/env python3
"""The Wahoo ELEMNT tools' device-free parts: the .plan encoder (wahoo_workout), the zoom-8 tile
maths (wahoo_maps) and the Bluetooth folder listing parser (wahoo_ble_files)."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import wahoo_ble_files as B
import wahoo_maps as M
import wahoo_workout as W


def step(kind, secs=None, metres=None, target=None, lo=None, hi=None):
    st = {"type": {"typeName": kind},
          "duration": {"durationName": "distance", "value": metres} if metres
          else {"durationName": "time", "value": secs}}
    if target:
        st["target"] = {"targetName": target, "valueRange": {"min": lo, "max": hi}}
    return st


class PlanEncoding(unittest.TestCase):
    def test_repeat_becomes_interval_with_subintervals(self):
        text = W.encode({"name": "VO2", "steps": [
            step("warmup", 600, target="power", lo=130, hi=160),
            {"type": {"typeName": "repeatStart", "value": 3}},
            step("interval", 300, target="power", lo=270, hi=250),
            step("recovery", 180, target="cadence", lo=90, hi=90),
            {"type": {"typeName": "repeatEnd"}},
            step("cooldown", 600, target="hr", lo=110, hi=130)]})
        lines = text.splitlines()
        self.assertEqual(lines[:3], ["=HEADER=", "NAME=VO2", "DURATION=%d" % (600 + 3 * 480 + 600)])
        self.assertIn("=STREAM=", lines)
        self.assertEqual(lines.count("=INTERVAL="), 3)
        self.assertEqual(lines.count("=SUBINTERVAL="), 2)
        self.assertIn("REPEAT=3", lines)
        self.assertIn("PWR_LO=250", lines)               # a reversed range is put in order
        self.assertIn("PWR_HI=270", lines)
        self.assertIn("CAD_LO=90", lines)
        self.assertIn("HR_HI=130", lines)
        self.assertIn("MESG_DURATION_SEC>=300?EXIT", lines)

    def test_distance_step_and_no_duration_header(self):
        text = W.encode({"name": "x", "steps": [step("interval", metres=5000)]})
        self.assertIn("MESG_DISTANCE_M>=5000?EXIT", text)
        self.assertNotIn("DURATION=", text)

    def test_speed_target_is_dropped_not_guessed(self):
        text = W.encode({"name": "x", "steps": [step("interval", 60, target="speed", lo=8, hi=9)]})
        self.assertNotIn("SPD_", text)

    def test_nested_repeats_refused(self):
        with self.assertRaises(ValueError):
            W.encode({"name": "x", "steps": [{"type": {"typeName": "repeatStart", "value": 2}},
                                             {"type": {"typeName": "repeatStart", "value": 2}}]})

    def test_safe_name(self):
        self.assertEqual(W.safe_name(' 5x5 "VO2" / hard '), "5x5 VO2  hard")
        with self.assertRaises(ValueError):
            W.safe_name("///")


class Tiles(unittest.TestCase):
    def test_tile_of_known_point(self):
        # Chamonix (45.92 N, 6.87 E) is in the ELEMNT's tile 132/91.
        self.assertEqual(M.tile_of(45.92, 6.87), (132, 91))

    def test_bounds_contain_their_points(self):
        s, w, n, e = M.tile_bounds(132, 91)
        self.assertTrue(s < 45.92 < n and w < 6.87 < e)

    def test_margin_reaches_neighbour_tile(self):
        s, w, n, e = M.tile_bounds(132, 91)
        near_east = ((s + n) / 2, e - 0.05)
        self.assertEqual(M.tiles_for_points([near_east], margin_km=0), [(132, 91)])
        self.assertIn((133, 91), M.tiles_for_points([near_east], margin_km=10))

    def test_parse_tiles(self):
        self.assertEqual(M.parse_tiles(["130/86,131/86", " 129/85 "]), [(130, 86), (131, 86), (129, 85)])
        for bad in ("130", "300/1", "a/b"):
            with self.assertRaises(ValueError):
                M.parse_tiles([bad])


class BleListing(unittest.TestCase):
    def test_parse_listing(self):
        path = "/sdcard/exports/"
        body = b"\x00\x00\x00" + b"\x00\x03\x00" + path.encode() + b"\x00" + struct.pack("<H", 2)
        body += b"\x01" + b"ride.fit\x00" + struct.pack("<II", 1790000000, 7900)
        body += b"\x00" + b"sub\x00" + struct.pack("<II", 1790000001, 0)
        files = B._parse_listing(body, path)
        self.assertEqual(files[0], {"name": "ride.fit", "dir": False, "size": 7900, "time": 1790000000})
        self.assertTrue(files[1]["dir"])


class Cable(unittest.TestCase):
    """2026-12-25: the ELEMNT was on the cable, Sommet had no adb on PATH and the ELEMNT answered
    "unauthorized"; the app showed neither, only no cable option."""

    def setUp(self):
        import adb_find
        import tempfile
        self.A = adb_find
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.env)))
        for v in ("ANDROID_HOME", "ANDROID_SDK_ROOT", "APPDIR"):
            os.environ.pop(v, None)
        os.environ["PATH"] = self.tmp.name
        os.environ["HOME"] = self.tmp.name

    def put(self, *parts):
        path = os.path.join(self.tmp.name, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\n")
        os.chmod(path, 0o755)
        return path

    @unittest.skipIf(os.name == "nt", "PATH and file modes differ")
    def test_the_copy_in_the_appimage_is_found_and_path_wins(self):
        self.assertIsNone(self.A.find_adb())
        inside = self.put("app", "usr", "bin", "adb")
        os.environ["APPDIR"] = os.path.join(self.tmp.name, "app")
        self.assertEqual(self.A.find_adb(), inside)
        own = self.put("adb")
        self.assertEqual(self.A.find_adb(), own)

    def test_each_cable_problem_has_its_own_words(self):
        self.assertEqual(self.A.cable_problem(None, []), self.A.NO_ADB)
        self.assertEqual(self.A.cable_problem("adb", ["device", "unauthorized"]), self.A.REFUSED)
        self.assertEqual(self.A.cable_problem("adb", []), self.A.NOT_THERE)
        self.assertEqual(self.A.cable_problem("adb", ["no"]), self.A.NO_RIGHTS)     # "no permissions"
        self.assertEqual(self.A.cable_problem("adb", ["unauthorized"], wahoo_here=False),
                         self.A.NOT_THERE)                                          # a phone's

    def test_usb_enumeration_does_not_restart_the_shared_adb_server(self):
        from unittest.mock import patch, call
        import mtp_import as M
        import wahoo_pages as P

        empty = (0, "List of devices attached\n")
        with patch.object(M, "wahoo_on_usb_bus", return_value=True), \
                patch.object(M, "_adb", return_value=empty) as adb:
            self.assertEqual(M._adb_devices(), [])
            adb.assert_called_once_with("devices", timeout=15)

        replies = [empty, (0, "List of devices attached\nX\tdevice\n"),
                   (0, "package:" + P.WAHOO_PACKAGE + "\n")]
        with patch.object(P, "find_adb", return_value="adb"), \
                patch.object(P, "wahoo_on_usb_bus", return_value=True), \
                patch.object(P.time, "sleep"), patch.object(P, "_adb", side_effect=replies) as adb:
            self.assertEqual(P.find_serial(), "X")
            self.assertEqual(adb.call_args_list, [
                call("devices", timeout=15), call("devices", timeout=15),
                call("shell", "pm list packages " + P.WAHOO_PACKAGE, serial="X")])

    def test_a_phone_that_refuses_adb_is_not_a_wahoo(self):
        import mtp_import as M
        here = [False]
        for name, value in (("_adb_serials", lambda: [("X", "unauthorized")]),
                            ("wahoo_on_usb_bus", lambda: here[0])):
            self.addCleanup(setattr, M, name, getattr(M, name))
            setattr(M, name, value)
        self.assertEqual(M._adb_devices(), [])
        here[0] = True
        self.assertEqual([d["state"] for d in M._adb_devices()], ["unauthorized"])

    def test_a_send_over_a_refused_cable_says_so(self):
        import wahoo_routes
        P = wahoo_routes.P
        for name, value in (("find_serial", lambda *a, **k: None), ("find_adb", lambda: "adb"),
                            ("wahoo_on_usb_bus", lambda: True),     # whatever is plugged in here
                            ("_adb", lambda *a, **k: (0, "List of devices attached\nX\tunauthorized\n"))):
            self.addCleanup(setattr, P, name, getattr(P, name))
            setattr(P, name, value)
        with self.assertRaises(RuntimeError) as ctx:
            wahoo_routes._pick("usb")
        self.assertIn("does not accept this computer", str(ctx.exception))

    def test_an_adb_that_hangs_still_sends_through_the_drive(self):
        import subprocess
        import wahoo_routes as R

        def hang(*a, **k):
            raise subprocess.TimeoutExpired("adb", 15)
        res, files = self.send(copy=True, find=hang)
        self.assertEqual((res["ok"], res["via"], files), (True, "drive", ["Tour.gpx"]))

    def send(self, copy, find=lambda *a, **k: None):
        import contextlib, io, json                                        # noqa: E401
        import wahoo_routes as R
        gpx = self.put("in.gpx")
        with open(gpx, "w") as fh:
            fh.write('<gpx><trk><name>x</name><trkseg><trkpt lat="1" lon="2"/></trkseg></trk></gpx>')
        folder = os.path.join(self.tmp.name, "routes")
        os.makedirs(folder)

        os.environ["LD_LIBRARY_PATH"] = "/tmp/.mount_Sommet/usr/lib"
        os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        case = self

        class Run:
            def __getattr__(self, name):
                return getattr(__import__("subprocess"), name)

            def run(self, cmd, **k):
                import shutil
                case.assertNotIn("LD_LIBRARY_PATH", k["env"])
                if copy:
                    shutil.copy(cmd[2], cmd[3])
                return type("Done", (), {"returncode": 0})()
        for obj, name, value in ((R.P, "find_serial", find),
                                 (R, "_drive_routes", lambda: folder), (R, "subprocess", Run()),
                                 (sys, "argv", ["x", "send", "--via", "usb", gpx, "Tour"])):
            self.addCleanup(setattr, obj, name, getattr(obj, name))
            setattr(obj, name, value)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            R.main()
        return json.loads(out.getvalue()), os.listdir(folder)

    def test_a_refused_cable_still_sends_through_the_drive(self):
        res, files = self.send(copy=True)
        self.assertEqual((res["ok"], res["via"], files), (True, "drive", ["Tour.gpx"]))
        self.assertTrue(res["route"]["pendingSync"])

    def test_a_copy_that_did_not_arrive_is_an_error(self):
        res, files = self.send(copy=False)
        self.assertEqual((res["ok"], files), (False, []))


if __name__ == "__main__":
    unittest.main()
