#!/usr/bin/env python3
"""The Route and POI Libraries keep a damaged index instead of starting over on top of it
(Codex review #15), and two saves at once both land (Codex review #14)."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import library_file  # noqa: E402
import poi_library  # noqa: E402
import route_library  # noqa: E402

GPX = ('<gpx><trk><trkseg><trkpt lat="50.6{n}" lon="3.0{n}"><ele>20</ele></trkpt>'
       '<trkpt lat="50.7{n}" lon="3.1{n}"><ele>30</ele></trkpt></trkseg></trk></gpx>')


class Damaged(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
        self.addCleanup(shutil.rmtree, self.d)

    def write(self, name, text):
        pathlib.Path(self.d, name).write_text(text, encoding="utf-8")

    def aside(self):
        return sorted(p.name for p in pathlib.Path(self.d).glob("*.damaged-*"))

    def test_no_file_is_empty_and_nothing_is_moved(self):
        self.assertEqual(library_file.read_json(os.path.join(self.d, "index.json"), list), [])
        self.assertEqual(self.aside(), [])

    def test_a_damaged_route_index_is_kept_before_a_save(self):
        self.write("index.json", '[{"id": "1-abc", "name": "Old"')   # cut off
        route_library.save(self.d, "New", GPX.format(n=1))
        [kept] = self.aside()
        self.assertTrue(kept.startswith("index.json.damaged-"))
        self.assertIn('"Old"', pathlib.Path(self.d, kept).read_text(encoding="utf-8"))
        self.assertEqual([r["name"] for r in route_library._index(self.d)], ["New"])

    def test_a_damaged_poi_index_is_kept_before_a_save(self):
        self.write("index.json", '["not", "a", "library"]')            # wrong shape
        poi_library.save_poi(self.d, "Gare", 50.63, 3.07)
        self.assertEqual(len(self.aside()), 1)
        self.assertEqual([p["name"] for p in poi_library.list_pois(self.d)], ["Gare"])

    def test_a_damaged_deleted_list_is_kept(self):
        self.write("deleted.json", "{oops")
        self.assertEqual(route_library.deleted(self.d), [])
        self.assertEqual(len(self.aside()), 1)

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs file permissions")
    def test_an_unreadable_index_stops_the_save(self):
        self.write("index.json", "[]")
        os.chmod(os.path.join(self.d, "index.json"), 0)
        self.addCleanup(os.chmod, os.path.join(self.d, "index.json"), 0o600)
        with self.assertRaises(PermissionError):
            route_library.save(self.d, "New", GPX.format(n=1))


class TwoSavesAtOnce(unittest.TestCase):
    """Each backend request runs route_library.py as its own process."""

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
        self.addCleanup(shutil.rmtree, self.d)

    def test_every_route_saved_at_once_is_in_the_library(self):
        code = ("import sys; sys.path.insert(0, %r); import route_library as R; "
                "R.save(sys.argv[1], 'Route ' + sys.argv[2], %r.format(n=sys.argv[2]))"
                % (str(HERE), GPX))
        procs = [subprocess.Popen([sys.executable, "-c", code, self.d, str(n)])
                 for n in range(8)]
        self.assertEqual([p.wait(timeout=60) for p in procs], [0] * 8)
        names = sorted(r["name"] for r in route_library._index(self.d))
        self.assertEqual(names, sorted(f"Route {n}" for n in range(8)))
        self.assertFalse(os.path.exists(os.path.join(self.d, library_file.LOCK_NAME)))

    def test_a_lock_left_by_a_dead_process_is_taken_over(self):
        lock = os.path.join(self.d, library_file.LOCK_NAME)
        pathlib.Path(lock).touch()
        os.utime(lock, (0, 0))
        with library_file.locked(self.d):
            pass

    def test_a_busy_library_times_out_instead_of_writing(self):
        with library_file.locked(self.d):
            with self.assertRaises(TimeoutError):
                with library_file.locked(self.d, timeout=0.2):
                    pass


if __name__ == "__main__":
    unittest.main()
