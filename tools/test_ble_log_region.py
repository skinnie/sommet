#!/usr/bin/env python3
"""Over Bluetooth the move read takes the ExerciseLog address from the watch's memory map
(0x0b21), as the cable path does. Before 2026-12-13 it used the Peak's 0x27ac40 on every
watch, and André's Traverse Alpha refused the first read (0x0b17, error flags 0x01).

A fake watch declares its log at the Traverse's 0x2b7cd0 and refuses any read outside it."""
import contextlib
import io
import pathlib
import struct
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import ble_activities as B           # noqa: E402
import exercise_log as EL            # noqa: E402
import write_nav as W                # noqa: E402

BASE, SIZE = 0x2B7CD0, 0x10000


def memory_map_reply(regions):
    """0x0b21 reply as read_memory_map() parses it: per region a NUL-terminated name, a
    NUL-terminated hash in hexadecimal, then base and size."""
    out = b""
    for name, (base, size) in regions.items():
        out += name.encode() + b"\x00" + b"0a1b2c" + b"\x00" + struct.pack("<II", base, size)
    return out


class Refused(RuntimeError):
    pass


class FakeWatch:
    dry_run = False

    def __init__(self, log):
        self.log, self.reads = log, []

    def command(self, cmd, payload, quiet=False):
        if cmd == W.CMD_MEMORY_MAP:
            return memory_map_reply({"ExerciseLog": (BASE, SIZE)})
        assert cmd == 0x0B17
        a, n = struct.unpack("<II", payload)
        if not BASE <= a < BASE + SIZE:
            raise Refused("the watch refused 0x0b17 log_read (error flags 0x01)")
        self.reads.append(a)
        return payload + self.log[a - BASE:a - BASE + n]


def empty_log():
    """A log with no moves: master header at the base, next free right after it."""
    head = struct.pack("<IIII", 0, 0, 0, BASE + 16)
    return head + b"\xff" * (SIZE - len(head))


class LogRegion(unittest.TestCase):
    def test_memory_map_gives_the_traverse_address(self):
        watch = FakeWatch(empty_log())
        self.assertEqual(B.log_region(watch), (BASE, SIZE))

    def test_read_starts_at_the_watchs_own_log(self):
        watch = FakeWatch(empty_log())
        with contextlib.redirect_stdout(io.StringIO()):
            master, entries = B.read_activities(watch, known_count=0)
        self.assertEqual(watch.reads[0], BASE)
        self.assertEqual(entries, [])
        self.assertEqual(master, EL.parse_master_header(empty_log()[:1024]))


if __name__ == "__main__":
    unittest.main()
