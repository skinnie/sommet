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



class RestartWaitsForTheStuckCall(unittest.TestCase):
    """Codex round 2, N4: after a Windows watchdog timeout the restart closed the device while
    the old call was still inside the driver, and could start a second transfer."""

    def setUp(self):
        p = mock.patch.object(fw, "HAVE_ALARM", False)
        p.start()
        self.addCleanup(p.stop)
        fw._LEFT_BEHIND.clear()
        self.addCleanup(fw._LEFT_BEHIND.clear)

    def stuck_call(self):
        import threading
        release = threading.Event()
        with self.assertRaises(fw.ChunkStall):
            fw.watched(0.2, release.wait)
        self.addCleanup(release.set)
        return release

    def test_a_call_still_stuck_stops_the_restart_before_closing(self):
        self.stuck_call()
        closed = []

        class Dev:
            def close(self):
                closed.append(1)

        class L:
            device = Dev()
        with mock.patch.object(fw, "SETTLE_S", 0.2), self.assertRaises(fw.StillBusy):
            fw.reopen(L())
        self.assertEqual(closed, [])

    def test_a_call_that_came_back_lets_the_restart_go_on(self):
        release = self.stuck_call()
        release.set()
        fw.settle_left_behind(wait=2)
        self.assertEqual(fw._LEFT_BEHIND, [])

class WatchdogWithAlarm(unittest.TestCase):
    @unittest.skipUnless(fw.HAVE_ALARM, "no SIGALRM on this platform")
    def test_hang_becomes_chunk_stall(self):
        fw.install_watchdog()
        with self.assertRaises(fw.ChunkStall):
            fw.watched(1, time.sleep, 5)


if __name__ == "__main__":
    unittest.main()
