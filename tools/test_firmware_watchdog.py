"""The firmware watchdog must work where SIGALRM is missing (native Windows Python).

Before 2026-12-18 install_watchdog() raised AttributeError on Windows right after the
watch entered its bootloader (0x0202), so every Windows flash stopped half way. Codex
review finding #11. No watch needed."""
import time
import unittest
from unittest import mock

import firmware_write as fw


class WatchdogWithoutAlarm(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(fw, "HAVE_ALARM", False)
        p.start()
        self.addCleanup(p.stop)

    def test_install_is_safe(self):
        fw.install_watchdog()  # must not touch signal.SIGALRM

    def test_returns_value(self):
        self.assertEqual(fw.watched(5, lambda a, b=0: a + b, 2, b=3), 5)

    def test_passes_errors_through(self):
        def boom():
            raise RuntimeError("bad ack")
        with self.assertRaises(RuntimeError):
            fw.watched(5, boom)

    def test_hang_becomes_chunk_stall(self):
        t0 = time.monotonic()
        with self.assertRaises(fw.ChunkStall):
            fw.watched(1, time.sleep, 5)
        self.assertLess(time.monotonic() - t0, 3)


class WatchdogWithAlarm(unittest.TestCase):
    @unittest.skipUnless(fw.HAVE_ALARM, "no SIGALRM on this platform")
    def test_hang_becomes_chunk_stall(self):
        fw.install_watchdog()
        with self.assertRaises(fw.ChunkStall):
            fw.watched(1, time.sleep, 5)


if __name__ == "__main__":
    unittest.main()
