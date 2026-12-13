#!/usr/bin/env python3
"""A lost 0x0b17 reply no longer ends a whole Bluetooth move download (#27).

read_flash() reads 1024 bytes per 0x0b17. Over Bluetooth a full ExerciseLog is thousands of
round trips; before 2026-12-13 one lost or mismatched reply raised and the whole read failed
(desktop: 502). 0x0b17 only reads, so the same piece is asked again, a bounded number of times.

    ./tools/test_read_flash_retry.py
"""
import struct
import unittest

import ble_activities
import write_nav


class FakeLink:
    """Answers 0x0b17 from a byte image; fails the listed call numbers once each."""

    def __init__(self, image, base, fail_calls=(), how="timeout"):
        self.image, self.base = image, base
        self.fail_calls, self.how = set(fail_calls), how
        self.calls = 0

    def command(self, cmd, payload=b"", quiet=False, **_):
        assert cmd == write_nav.CMD_FLASH_READ
        self.calls += 1
        addr, n = struct.unpack("<II", payload)
        if self.calls in self.fail_calls:
            if self.how == "timeout":
                raise TimeoutError("no reply")
            if self.how == "bridge":
                raise RuntimeError("command timed out")   # BleBridgeError is a RuntimeError
            return struct.pack("<II", addr + 1024, n)    # a reply for another piece
        off = addr - self.base
        return struct.pack("<II", addr, n) + self.image[off:off + n]


IMAGE = bytes(range(256)) * 40   # 10240 B = 10 pieces


class ReadFlashRetry(unittest.TestCase):
    def test_default_still_fails_fast(self):
        link = FakeLink(IMAGE, 0x1000, fail_calls={3})
        with self.assertRaises(TimeoutError):
            write_nav.read_flash(link, 0x1000, len(IMAGE))

    def test_lost_reply_is_asked_again(self):
        for how in ("timeout", "bridge", "mismatch"):
            link = FakeLink(IMAGE, 0x1000, fail_calls={3, 7}, how=how)
            got = write_nav.read_flash(link, 0x1000, len(IMAGE), retries=2)
            self.assertEqual(got, IMAGE, how)
            self.assertEqual(link.calls, 12, how)

    def test_gives_up_after_the_retries(self):
        link = FakeLink(IMAGE, 0x1000, fail_calls={3, 4, 5})
        with self.assertRaises(TimeoutError):
            write_nav.read_flash(link, 0x1000, len(IMAGE), retries=2)

    def test_bluetooth_log_reads_use_retries(self):
        self.assertGreaterEqual(ble_activities.CHUNK_RETRIES, 1)
        seen = []
        orig = ble_activities.read_flash
        try:
            ble_activities.read_flash = lambda *a, **k: seen.append(k.get("retries")) or b"\0" * a[2]
            buf = bytearray(4096)
            ble_activities._read_logical(object(), 0, 4096, 0, 4096, buf)
        finally:
            ble_activities.read_flash = orig
        self.assertTrue(seen)
        self.assertTrue(all(r == ble_activities.CHUNK_RETRIES for r in seen))


if __name__ == "__main__":
    unittest.main()
