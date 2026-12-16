"""The Type/Shortcut safety check lets Suunto Link's "Empty" row through (Type 0, no
shortcuts) and still refuses a nonzero Type WITH shortcuts - the case that broke a real watch."""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import custom_modes as cm  # noqa: E402
import custom_modes_write as cmw  # noqa: E402

PEAK = HERE.parent / "desktop" / "backend" / "demo_data" / "custommodes.bin"


def first_field(decoded):
    for m in decoded["exercise_modes"]:
        for d in m.get("Displays", []):
            for f in d.get("Fields", d.get("fields", [])):
                return f
    raise AssertionError("no field in the demo Peak")


def body(decoded):
    return cmw.build_custom_modes_body(decoded, format_type=decoded.get("format_type", 2))


class Invariant(unittest.TestCase):
    def setUp(self):
        self.d = cm.decode(PEAK.read_bytes())

    def test_demo_peak_passes(self):
        self.assertIsNone(cm.check_field_type_shortcut_invariant(body(self.d)))

    def test_suunto_link_empty_row_passes(self):
        f = first_field(self.d)
        f["Type"], f["Shortcuts"] = 0, []
        self.assertIsNone(cm.check_field_type_shortcut_invariant(body(self.d)))

    def test_type_with_shortcuts_is_refused(self):
        f = first_field(self.d)
        f["Type"], f["Shortcuts"] = 5, [1]
        self.assertIsNotNone(cm.check_field_type_shortcut_invariant(body(self.d)))


if __name__ == "__main__":
    unittest.main()
