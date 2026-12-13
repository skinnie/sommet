#!/usr/bin/env python3
"""Creating a sport mode on a Traverse or a Traverse Alpha writes what SuuntoLink writes.

Before 2026-12-13 every model got the Peak's new-mode display set (1 screen + 7 built-in
views) and HR limits 0/0. The Traverse's own capture and André's Alpha (SuuntoLink 4.1.15,
2026-12-13) both create modes with 15 built-in views and HR limits 170/120. Each test
replays its own model's capture through create_sport_mode() and needs all three writes
byte for byte. The captures are private (assets/pcap is not in git): skipped without them.

    ./tools/test_sport_mode_create_traverse_family.py
"""
import copy
import pathlib
import struct
import unittest

import ambit_pcap
import custom_modes
import custom_modes_write
import sport_mode_manage as smm
from custom_modes_roundtrip import region_images

PCAP = pathlib.Path(__file__).resolve().parent.parent / "assets" / "pcap"
TRAVERSE = PCAP / "traversesportsmodes"
ALPHA = PCAP / "alpha-suuntolink-20261213"


def _same(got, want):
    return want[:len(got)] == got and all(b == 0xFF for b in want[len(got):])


def _region_read(path):
    """The CustomModes region SuuntoLink read (0x0b17 replies) when the page opened."""
    flash = {}
    for m in ambit_pcap.messages(str(path)):
        if m.command == 0x0B17 and m.incoming and len(m.payload) >= 8:
            addr, n = struct.unpack("<II", m.payload[:8])
            for i, b in enumerate(m.payload[8:8 + n]):
                flash[addr + i] = b
    base = 0x2000
    size = 0
    while base + size in flash:
        size += 1
    return bytes(flash[base + i] for i in range(size))


class CreateReplay(unittest.TestCase):
    def _replay(self, pre, images, name, activity, variant):
        new0 = custom_modes.decode(images[0])["exercise_modes"][-1]
        new1 = custom_modes.decode(images[1])["exercise_modes"][-1]
        now = new0["AppMeta"]["Timestamp1"]
        link = custom_modes.decode(images[2])["sport_modes"][-1]["AppMeta"]
        out = smm.create_sport_mode(pre, name, activity, variant=variant, now=now,
                                    link_now=link,
                                    commit_gap=new1["AppMeta"]["Timestamp2"] - now)
        for i in range(3):
            got = custom_modes_write.build_custom_modes_body(
                out[i], format_type=out[i].get("format_type", 2))
            self.assertTrue(_same(got, images[i]), f"{variant} write {i + 1}")

    @unittest.skipUnless(TRAVERSE.exists(), "private Traverse capture not present")
    def test_traverse_create(self):
        images = region_images(str(TRAVERSE))
        first = custom_modes.decode(images[0])
        new = first["exercise_modes"][-1]
        pre = copy.deepcopy(first)
        pre["exercise_modes"].pop()
        self._replay(pre, images, new["Settings"]["Name"], new["Settings"]["ActivityID"],
                     "Jabiru")

    @unittest.skipUnless(ALPHA.exists(), "private Alpha captures not present")
    def test_alpha_create(self):
        before = _region_read(ALPHA / "alpha-sportmodes-open.pcap")
        images = region_images(str(ALPHA / "alpha-sportmode-add.pcap"))
        self._replay(custom_modes.decode(before), images, "ABCDEFGHIJKLMNOP", 1, "Loon")

    @unittest.skipUnless(ALPHA.exists(), "private Alpha captures not present")
    def test_alpha_delete(self):
        edited = region_images(str(ALPHA / "alpha-sportmode-edit-autopauseon.pcap"))[-1]
        want = region_images(str(ALPHA / "alpha-sportmode-remove.pcap"))[-1]
        out = smm.delete_sport_mode(custom_modes.decode(edited), "ABCDEFGHIJKLMNOP")[-1]
        got = custom_modes_write.build_custom_modes_body(
            out, format_type=out.get("format_type", 2))
        self.assertTrue(_same(got, want))

    def test_each_model_its_own_entry(self):
        self.assertIn("Jabiru", smm.NEW_MODE_DISPLAYS_BY_VARIANT)
        self.assertIn("Loon", smm.NEW_MODE_DISPLAYS_BY_VARIANT)
        self.assertEqual(len(smm.new_mode_displays("Loon")), 16)
        self.assertEqual(len(smm.new_mode_displays("Emu")), 8)
        self.assertEqual(smm.NEW_MODE_HR_LIMITS_BY_VARIANT["Loon"], (170, 120))


if __name__ == "__main__":
    unittest.main()
