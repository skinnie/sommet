"""Kailash sharing with a simulated USB handle. No watch is opened."""
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import kailash_share as K
import sbem_schema as sbem
import settings_write as S


class Watch:
    opened_product_id = K.PID

    def __init__(self, serial, home):
        self.opened_serial = serial
        self.record = struct.pack("<ii", *(round(x * K.SCALE) for x in home))
        self.writes = []
        self.ignore = False

    def command(self, cmd, payload):
        if cmd == K.CMD_DEVICE_INFO:
            return b"Hoopoe".ljust(16, b"\0") + self.opened_serial.encode().ljust(16, b"\0") + bytes(8)
        if cmd == K.CMD_SETTINGS_READ:
            return (bytes(6) + sbem.MAGIC + S._encode_entry(4, b"other settings")
                    + S._encode_entry(54, self.record))
        if cmd == S.CMD_SETTINGS_WRITE:
            self.writes.append(payload)
            if not self.ignore:
                self.record = payload[-8:]
            return b""
        raise AssertionError(cmd)


class KailashShare(unittest.TestCase):
    def setUp(self):
        fields = {i: sbem.Field(i, "sml.DeviceSettings.HomeLocation." + axis, "int32", "")
                  for i, axis in enumerate(("Latitude", "Longitude"), 40)}
        self.schema = SimpleNamespace(fields=fields, groups={54: [40, 41]})
        for module, name, value in [(sbem, "for_link", "fixture"), (sbem, "load", self.schema),
                                    (K.kailash_history, "read_history",
                                     {"ok": True, "visited_places": [{"lat": 3, "lon": 4}]})]:
            mock = patch.object(module, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_four_watches_one_group_write_only_when_different(self):
        home = [41.1234567, -8.7654321]
        source = Watch("A", home)
        saved = K.share(source, "A")["home"]
        self.assertEqual(saved, home)
        self.assertEqual(source.writes, [])
        for serial in "BCD":
            watch = Watch(serial, [0, 0])
            self.assertTrue(K.share(watch, serial, saved, True)["changed"])
            self.assertFalse(K.share(watch, serial, saved, True)["changed"])
            self.assertEqual(watch.writes, [bytes(6) + sbem.MAGIC + S._encode_entry(54, source.record)])

    def test_unset_and_bad_coordinates(self):
        watch = Watch("A", [0, 0])
        self.assertIsNone(K.share(watch, "A")["home"])
        for bad in ([float("nan"), 1], [91, 4], [1, -181], [True, 1], [3]):
            with self.assertRaises(ValueError):
                K.share(watch, "A", bad, True)
        self.assertFalse(watch.writes)

    def test_wrong_watch_or_missing_confirmation(self):
        watch = Watch("A", [1, 2])
        for serial, confirm in [("B", True), ("A", False)]:
            with self.assertRaises(ValueError):
                K.share(watch, serial, [3, 4], confirm)
        watch.opened_product_id = 0x001B
        with self.assertRaises(ValueError):
            K.share(watch, "A", [3, 4], True)
        self.assertFalse(watch.writes)

    def test_failed_verification_preserves_places(self):
        watch = Watch("A", [1, 2])
        watch.ignore = True
        result = K.share(watch, "A", [3, 4], True)
        self.assertFalse(result["changed"])
        self.assertIn("did not confirm", result["warning"])
        self.assertEqual(result["places"], [{"lat": 3, "lon": 4}])

    def test_unsupported_format_never_written(self):
        watch = Watch("A", [1, 2])
        self.schema.groups[54].reverse()
        self.assertIn("format", K.share(watch, "A", [3, 4], True)["warning"])
        self.assertFalse(watch.writes)


if __name__ == "__main__":
    unittest.main()
