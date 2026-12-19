"""sport_mode_manage.py takes its limits from the CONNECTED watch's own model.

Codex review #2 (2026-12-18): the HRV button sends no --variant, so a Traverse (5 sport
modes) was judged by the Ambit3 Peak's limit of 10 and could get a 6th. A --variant that
disagrees with the watch is refused. Uses the demo Peak region; no watch needed."""
import contextlib
import io
import json
import pathlib
import sys
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import custom_modes as cm  # noqa: E402
import device_info  # noqa: E402
import sport_mode_manage as sm  # noqa: E402
import write_nav  # noqa: E402

PEAK = HERE.parent / "desktop" / "backend" / "demo_data" / "custommodes.bin"


class FakeLink:
    def __init__(self, *a, **k):
        self.sent = []

    def open(self):
        pass


def run(argv, model, memory_map=None):
    blob = PEAK.read_bytes()
    memory_map = {"CustomModes": (0x2000, 12288)} if memory_map is None else memory_map
    out = io.StringIO()
    with mock.patch.object(write_nav, "Link", FakeLink), \
         mock.patch.object(write_nav, "read_memory_map", lambda link: dict(memory_map)), \
         mock.patch.object(write_nav, "read_flash", lambda link, base, size, **k: blob), \
         mock.patch.object(write_nav, "send_plan") as send, \
         mock.patch.object(device_info, "read_device_info", lambda link: {"model": model}), \
         mock.patch.object(sys, "argv", ["sport_mode_manage.py"] + argv + ["--json"]), \
         contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = sm.main()
    last = [l for l in out.getvalue().splitlines() if l.startswith("{")][-1]
    return code, json.loads(last), send


class VariantFromWatch(unittest.TestCase):
    def setUp(self):
        self.count = len([s for s in cm.decode(PEAK.read_bytes())["sport_modes"]
                          if not sm.is_multisport(s)])

    def test_traverse_limit_applies_without_variant(self):
        self.assertGreaterEqual(self.count, 5)   # the demo already has 5 or more
        code, res, send = run(["--create", "HRV", "--activity", "3", "--write"], "Jabiru")
        self.assertFalse(res["ok"])
        send.assert_not_called()

    def test_conflicting_variant_refused(self):
        code, res, send = run(["--create", "X", "--activity", "3", "--variant", "Emu",
                               "--write"], "Jabiru")
        self.assertFalse(res["ok"])
        self.assertIn("Jabiru", res["error"])
        send.assert_not_called()

    def test_a_model_without_a_table_gets_no_write(self):
        # Codex round 2, #2: an unknown model fell back to the caller's or the Peak's limits.
        for model in ("Mystery", None):
            code, res, send = run(["--create", "X", "--activity", "3", "--write"], model)
            self.assertEqual((code, res["ok"]), (3, False))
            self.assertIn("no sport-mode table", res["error"])
            send.assert_not_called()
        code, res, send = run(["--create", "X", "--activity", "3"], "Mystery")   # dry run still fine
        self.assertNotEqual(code, 3)

class AreaSize(unittest.TestCase):
    """Codex review #4: a sport-mode body was sent past the watch's CustomModes area, and a
    watch with no area declared got a fixed address."""

    def test_a_body_larger_than_the_area_is_refused_before_sending(self):
        code, res, send = run(["--delete", "Trekking", "--write"], "Emu",
                              {"CustomModes": (0x2000, 100)})
        self.assertEqual((code, res["ok"]), (4, False))
        self.assertIn("holds 100", res["error"])
        send.assert_not_called()

    def test_no_area_declared_is_refused(self):
        code, res, send = run(["--delete", "Trekking", "--write"], "Emu", {})
        self.assertFalse(res["ok"])
        send.assert_not_called()

    def test_a_body_that_fits_is_sent(self):
        code, res, send = run(["--delete", "Trekking", "--write"], "Emu")
        self.assertEqual((code, res["ok"]), (0, True))
        send.assert_called()

if __name__ == "__main__":
    unittest.main()
