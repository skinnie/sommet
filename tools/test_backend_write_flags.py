#!/usr/bin/env python3
"""Codex review #13: a request's "confirm"/"write" flag is a go-ahead to write only when it is
a real JSON true. bool("false") is True, so the string "false" used to write."""
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "desktop" / "backend"))
sys.path.insert(0, str(HERE))
import server  # noqa: E402
import no_live_bluetooth  # noqa: E402
no_live_bluetooth.cut_off(server)


class WriteFlags(unittest.TestCase):
    def test_only_true_counts(self):
        for value in ("false", "true", "0", 1, [1], {"x": 1}, None):
            self.assertFalse(server._flag({"confirm": value}, "confirm"), repr(value))
        self.assertTrue(server._flag({"confirm": True}, "confirm"))
        self.assertFalse(server._flag(None, "confirm"))
        self.assertFalse(server._flag("confirm", "confirm"))

    def test_no_handler_reads_the_flags_loosely(self):
        src = (HERE.parent / "desktop" / "backend" / "server.py").read_text(encoding="utf-8")
        loose = re.findall(r'.*\.get\(["\'](?:confirm|write)["\'].*', src)
        self.assertEqual([l.strip() for l in loose if "def _flag" not in l
                          and "body.get(key)" not in l], [])


class SerialNotLogged(unittest.TestCase):
    """Codex review #22: the pin log line printed the whole watch serial to stderr."""

    def test_label_hides_the_serial_and_is_stable(self):
        serial = "TESTSERIAL0123456789"
        label = server._serial_label(serial)
        self.assertNotIn(serial, label)
        self.assertNotIn(serial[-6:], label)
        self.assertEqual(label, server._serial_label(serial))
        self.assertNotEqual(label, server._serial_label("OTHERSERIAL9876543210"))
        self.assertEqual(server._serial_label(None), "none")

    def test_no_log_line_prints_the_selected_serial(self):
        src = (HERE.parent / "desktop" / "backend" / "server.py").read_text(encoding="utf-8")
        self.assertNotRegex(src, r"print\(.*\{SELECTED_SERIAL\}")
        self.assertNotIn("bus: {present}", src)   # Codex round 2: the heal line listed serials


if __name__ == "__main__":
    unittest.main()
