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
        self.assertEqual(route_library.deleted(self.d), [])      # a reader leaves it
        self.assertEqual(len(self.aside()), 0)
        with library_file.locked(self.d):                        # a writer keeps it aside
            self.assertEqual(route_library.deleted(self.d), [])
        self.assertEqual(len(self.aside()), 1)

    def test_a_reader_without_the_lock_leaves_a_damaged_index_in_place(self):
        # Codex round 2, N7: an unlocked reader moved a just-repaired index out of service.
        self.write("index.json", "[{oops")
        self.assertEqual(route_library._index(self.d), [])
        self.assertEqual(self.aside(), [])
        self.assertTrue(os.path.exists(os.path.join(self.d, "index.json")))

    def test_history_write_failure_keeps_route_accessible(self):
        from unittest.mock import patch
        rid = route_library.save(self.d, "Keep", GPX.format(n=1))["id"]
        with patch.object(route_library, "write_deleted", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                route_library.delete(self.d, rid)
        self.assertEqual(route_library.get(self.d, rid)["gpx"], GPX.format(n=1))
        self.assertTrue(route_library.delete(self.d, rid)["ok"])

    def test_damaged_poi_and_deletion_rows_are_preserved(self):
        for key, row in (("pois", None), ("pois", {"id": "missing-fields"}),
                         ("deleted", {}), ("deleted", {"id": "old", "at": "bad"})):
            with self.subTest(key=key, row=row):
                raw = json.dumps({key: [row]})
                self.write("index.json", raw)
                self.assertEqual(poi_library.list_pois(self.d), [])
                self.assertTrue(any(pathlib.Path(self.d, f).read_text() == raw for f in self.aside()))

    def test_invalid_route_deletion_is_kept_for_recovery(self):
        self.write("deleted.json", "[{}]")
        with library_file.locked(self.d):
            self.assertEqual(route_library.deleted(self.d), [])
        self.assertEqual(len(self.aside()), 1)

    def test_one_bad_row_keeps_the_whole_index_aside(self):
        self.write("index.json", json.dumps([{"id": "1-a", "name": "Old"}, {"name": "no id"}]))
        route_library.save(self.d, "New", GPX.format(n=1))
        self.assertEqual(len(self.aside()), 1)

    def test_a_poi_list_of_the_wrong_type_is_kept_aside(self):
        self.write("index.json", json.dumps({"version": 1, "pois": {"a": 1}, "deleted": []}))
        poi_library.save_poi(self.d, "Gare", 50.63, 3.07)
        self.assertEqual(len(self.aside()), 1)

    def test_two_copies_aside_in_one_second_both_stay(self):
        for _ in range(2):
            self.write("index.json", "[{oops")
            with library_file.locked(self.d):
                route_library._index(self.d)
        self.assertEqual(len(self.aside()), 2)

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs file permissions")
    def test_an_unreadable_deletion_history_stops_a_delete_before_anything_goes(self):
        # Codex round 2, N6: the GPX and its index row went, then the history read failed.
        rid = route_library.save(self.d, "Keep", GPX.format(n=1))["id"]
        self.write("deleted.json", "[]")
        os.chmod(os.path.join(self.d, "deleted.json"), 0)
        self.addCleanup(os.chmod, os.path.join(self.d, "deleted.json"), 0o600)
        with self.assertRaises(PermissionError):
            route_library.delete(self.d, rid)
        self.assertTrue(os.path.exists(os.path.join(self.d, rid + ".gpx")))
        self.assertEqual([r["id"] for r in route_library._index(self.d)], [rid])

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

    def test_a_lock_held_by_a_dead_process_is_free_again(self):
        code = ("import sys, os; sys.path.insert(0, %r); import library_file as L; "
                "cm = L.locked(sys.argv[1]); cm.__enter__(); os._exit(0)" % str(HERE))
        self.assertEqual(subprocess.run([sys.executable, "-c", code, self.d], timeout=30).returncode, 0)
        with library_file.locked(self.d, timeout=2):
            pass

    def test_a_slow_writer_keeps_its_lock(self):
        # Codex round 2, N5: the old lock was taken over after 120 s from a live writer.
        code = ("import sys, time; sys.path.insert(0, %r); import library_file as L\n"
                "with L.locked(sys.argv[1]):\n    print('in', flush=True); time.sleep(3)"
                % str(HERE))
        p = subprocess.Popen([sys.executable, "-c", code, self.d], stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "in")
        lock = os.path.join(self.d, library_file.LOCK_NAME)
        os.utime(lock, (0, 0))                         # however old the file looks
        with self.assertRaises(TimeoutError):
            with library_file.locked(self.d, timeout=0.5):
                pass
        p.wait(timeout=30)

    def test_lock_io_error_is_not_contention(self):
        import errno
        from unittest.mock import patch
        with patch.object(library_file, "_try_lock", side_effect=OSError(errno.EIO, "disk error")):
            with self.assertRaises(OSError) as caught:
                with library_file.locked(self.d, timeout=0):
                    self.fail("unexpected lock")
        self.assertEqual(caught.exception.errno, errno.EIO)

    def test_unlock_failure_releases_poi_mutex(self):
        from unittest.mock import patch
        with patch.object(library_file, "_unlock", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                with poi_library.edit(self.d):
                    pass
        try:
            self.assertFalse(poi_library._LOCK.locked())
        finally:
            if poi_library._LOCK.locked():
                poi_library._LOCK.release()

    def test_a_busy_library_times_out_instead_of_writing(self):
        with library_file.locked(self.d):
            with self.assertRaises(TimeoutError):
                with library_file.locked(self.d, timeout=0.2):
                    pass


if __name__ == "__main__":
    unittest.main()
