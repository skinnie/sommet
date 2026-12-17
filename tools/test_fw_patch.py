#!/usr/bin/env python3
"""fw_patch: names only our own patched builds, never breaks the watch info."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fw_patch  # noqa: E402


class FakeLink:
    def __init__(self, checksum=None, fail=False):
        self.checksum, self.fail, self.sent = checksum, fail, []

    def command(self, cmd, payload):
        self.sent.append((cmd, payload))
        if self.fail:
            raise OSError("no reply")
        return payload + struct.pack("<H", self.checksum)


class FwPatchTest(unittest.TestCase):
    def test_known_patches(self):
        self.assertEqual(fw_patch.read_patch(FakeLink(0x034A), "Emu"), "v7")
        self.assertEqual(fw_patch.read_patch(FakeLink(0x034A), "Finch"), "v7")
        self.assertEqual(fw_patch.read_patch(FakeLink(0x0062), "Kaka"), "v7")
        self.assertEqual(fw_patch.read_patch(FakeLink(0xC83F), "Emu"), "v6")

    def test_original_firmware_shows_nothing(self):
        self.assertIsNone(fw_patch.read_patch(FakeLink(0xC09D), "Emu"))
        self.assertIsNone(fw_patch.read_patch(FakeLink(0xFB69), "Kaka"))
        # A Peak checksum on a Vertical is not a Vertical patch.
        self.assertIsNone(fw_patch.read_patch(FakeLink(0x034A), "Kaka"))

    def test_other_models_are_not_asked(self):
        for model in ("Hoopoe", "Loon", "Jabiru", "Ibisbill", "BSL", "", None):
            link = FakeLink(0x034A)
            self.assertIsNone(fw_patch.read_patch(link, model))
            self.assertEqual(link.sent, [])

    def test_read_problem_shows_nothing(self):
        self.assertIsNone(fw_patch.read_patch(FakeLink(fail=True), "Emu"))

    def test_request_is_the_checksum_read(self):
        link = FakeLink(0x034A)
        fw_patch.read_patch(link, "Emu")
        self.assertEqual(link.sent, [(0x0500, struct.pack("<II", 0x87FFE, 2))])


if __name__ == "__main__":
    unittest.main()
