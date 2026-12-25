#!/usr/bin/env python3
"""Firmware file checks before the bootloader (Codex review #10) and the restart of a stalled
transfer per watch family (Codex review #12). No watch: the official files in
assets/Firmware (skipped when absent) and fake links.

    python3 tools/test_firmware_file_checks.py
"""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import firmware_flash as FF  # noqa: E402
import firmware_write as FW  # noqa: E402

FIRMWARE = HERE.parent / "assets" / "Firmware"
FILES = {
    "Emu": "ambit3peak_Emu-fw_2.4.17-70.2.17414.zip",
    "Finch": "ambit3sport_Finch-fw_2.4.17-70.2.17414.zip",
    "Ibisbill": "ambit3run_Ibisbill-fw_2.4.17-70.2.17414.zip",
    "Kaka": "ambit3vertical_Kaka-fw_1.1.22-72.1.0.zip",
    "Hoopoe": "kaylash_Hoopoe-fw_2.0.5-72.1.0.zip",
    "Bluebird": "Bluebird-fw_2.5.7-69.1.18948.zip",
}


def have(name):
    return (FIRMWARE / FILES[name]).exists()


@unittest.skipUnless(FIRMWARE.exists(), "no assets/Firmware")
class FileChecks(unittest.TestCase):
    def test_each_file_names_its_own_model_and_passes(self):
        for model, name in FILES.items():
            if not have(model):
                continue
            header, payload = FF.parse_container(FIRMWARE / name)
            self.assertEqual(FF.container_model(header), model, name)
            self.assertIsNone(FF.container_problem(header, payload), name)

    def test_an_empty_payload_is_refused(self):
        for model, name in FILES.items():
            if have(model):
                header, _ = FF.parse_container(FIRMWARE / name)
                self.assertIn("cut off", FF.container_problem(header, b""))

    @unittest.skipUnless(have("Emu"), "no Emu file")
    def test_a_cut_off_ambit3_file_is_refused(self):
        header, payload = FF.parse_container(FIRMWARE / FILES["Emu"])
        self.assertIsNotNone(FF.container_problem(header, payload[:len(payload) // 2 + 5]))
        self.assertIsNotNone(FF.container_problem(header, payload[:5000]))

    def test_wrong_last_page_bank_is_refused(self):
        for model in ("Emu", "Bluebird"):
            if not have(model):
                continue
            with self.subTest(model=model):
                header, payload = FF.parse_container(FIRMWARE / FILES[model])
                bad = bytearray(payload)
                bad[-612 + 20] ^= 0x0C  # swap banks 4 and 8, keeping the low word
                self.assertIsNotNone(FF.container_problem(header, bad))

    def test_a_file_cut_at_a_block_boundary_is_refused(self):
        # Codex round 2, #10: whole trailing blocks could go missing unnoticed.
        for model in ("Emu", "Kaka", "Hoopoe", "Bluebird"):
            if not have(model):
                continue
            header, payload = FF.parse_container(FIRMWARE / FILES[model])
            self.assertIn("last block", FF.container_problem(header, payload[:len(payload) - 612]),
                          model)

    @unittest.skipUnless(have("Emu"), "no Emu file")
    def test_a_missing_block_in_the_middle_is_refused(self):
        header, payload = FF.parse_container(FIRMWARE / FILES["Emu"])
        start = len(payload) - 612 * 3531           # where the block table starts
        cut = start + 612 * 100
        # 4 blocks (2448 bytes, a whole number of key turns) so the rest still decodes
        self.assertIn("missing blocks", FF.container_problem(header, payload[:cut] + payload[cut + 612 * 4:]))
        self.assertIsNotNone(FF.container_problem(header, payload[:cut] + payload[cut + 612:]))

    @unittest.skipUnless(have("Emu"), "no Emu file")
    def test_a_damaged_block_is_refused(self):
        header, payload = FF.parse_container(FIRMWARE / FILES["Emu"])
        bad = bytearray(payload)
        bad[len(bad) - 612] ^= 0xFF               # the signature of the last block
        self.assertIn("damaged block", FF.container_problem(header, bytes(bad)))

    @unittest.skipUnless(have("Bluebird"), "no Bluebird file")
    def test_a_damaged_ambit1_header_is_refused(self):
        header, payload = FF.parse_container(FIRMWARE / FILES["Bluebird"])
        bad = header[:20] + b"X" + header[21:]
        self.assertIn("checksum", FF.container_problem(bad, payload))
        self.assertIn("too short", FF.container_problem(header, payload[:1000]))


class NoWatch(Exception):
    pass


@unittest.skipUnless(have("Bluebird") and have("Emu"), "no firmware files")
class WrongFileStopsBeforeTheWatch(unittest.TestCase):
    def setUp(self):
        def no_link(*a, **k):
            raise NoWatch("a watch was opened")
        self.addCleanup(setattr, FW, "Link", FW.Link)
        FW.Link = no_link

    def test_an_ambit1_file_for_an_ambit3_is_refused_first(self):
        with self.assertRaises(SystemExit) as ctx:
            FW.flash(FIRMWARE / FILES["Bluebird"], "Emu", do_commit=True, stream_only=False)
        self.assertIn("'Bluebird'", str(ctx.exception))

    def test_another_ambit3_models_file_is_refused_first(self):
        with self.assertRaises(SystemExit):
            FW.flash(FIRMWARE / FILES["Emu"], "Finch", do_commit=True, stream_only=False)

    def test_the_right_file_goes_on_to_open_the_watch(self):
        with self.assertRaises(NoWatch):
            FW.flash(FIRMWARE / FILES["Emu"], "Emu", do_commit=False, stream_only=False)


class FakeLink:
    def __init__(self, pid):
        self.opened_product_id = pid
        self.closed = False

        class Dev:
            def close(dev):
                self.closed = True
        self.device = Dev()


@unittest.skipUnless(have("Bluebird") and have("Emu"), "no firmware files")
class ResumeInBsl(unittest.TestCase):
    """An Ambit1 left in its bootloader answers on its own USB id (0x0011, "AmbitBSL"); the
    model check then refused its own firmware file, so it could never be resumed."""

    def resume(self, model, expect, pid, usb_model):
        link = FakeLink(pid)
        link.open = lambda: None
        import watch_registry
        for obj, name, value in (
                (FW, "Link", lambda **k: link), (FW, "initial_pid_for_flash", lambda p: pid),
                (watch_registry, "lookup", lambda serial: None),
                (FW, "read_device_info", lambda l: {
                    "model": model, "serial": "TESTSERIAL", "fw_version": "1", "hw_version": "1",
                    "usb_model": usb_model})):
            self.addCleanup(setattr, obj, name, getattr(obj, name))
            setattr(obj, name, value)
        return FW.flash(FIRMWARE / FILES[expect], expect, do_commit=False, stream_only=False)

    def test_an_ambit1_in_its_bootloader_takes_its_own_file(self):
        self.assertEqual(self.resume("Bluebird", "Bluebird", 0x0011, "AmbitBSL"), 0)

    def test_another_models_file_is_still_refused_in_the_bootloader(self):
        with self.assertRaises(SystemExit) as ctx:
            self.resume("BSL", "Emu", 0x001C, "Finch")
        self.assertIn("'Finch'", str(ctx.exception))


class RestartPerFamily(unittest.TestCase):
    def setUp(self):
        self.calls = []
        for name, value in (
                ("poll_pid_reopen", lambda pid, **k: (self.calls.append(("pid", pid))
                                                      or (FakeLink(pid), {}))),
                ("poll_model_reopen", lambda link, want, **k: (self.calls.append(("model", want))
                                                               or (link, {}))),
                ("read_device_info", lambda link: {"model": self.model})):
            self.addCleanup(setattr, FW, name, getattr(FW, name))
            setattr(FW, name, value)
        self.model = "BSL"

    def test_bluebird_back_in_its_bsl_is_used_as_is(self):
        link = FakeLink(0x0011)
        self.model = "Bluebird"                    # never "BSL" on this family
        self.assertIs(FW.back_in_bsl(link, 0x0010), link)
        self.assertEqual(self.calls, [])

    def test_bluebird_reopened_at_its_app_id_waits_for_the_bsl_id(self):
        link = FakeLink(0x0010)
        out = FW.back_in_bsl(link, 0x0010)
        self.assertEqual((out.opened_product_id, self.calls), (0x0011, [("pid", 0x0011)]))
        self.assertTrue(link.closed)

    def test_ambit3_still_waits_for_model_bsl(self):
        self.model = "Emu"
        FW.back_in_bsl(FakeLink(0x001B), 0x001B)
        self.assertEqual(self.calls, [("model", "BSL")])
        self.calls.clear()
        self.model = "BSL"
        FW.back_in_bsl(FakeLink(0x001B), 0x001B)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
