"""sport_mode_manage.py --copy-from: the copy engine's result, written as one region image.
André, 2026-12-16: the Vertical should end up matching the Peak ("delete what is on vertical
so it matches peak"), and the Alpha gets Peak modes only. Uses the demo Peak and, when present,
the private Vertical/Alpha files (skipped otherwise)."""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import custom_modes as cm  # noqa: E402
import custom_modes_write as cmw  # noqa: E402
import sport_mode_manage as sm  # noqa: E402

PEAK = HERE.parent / "desktop" / "backend" / "demo_data" / "custommodes.bin"
PRIVATE = HERE.parent.parent / "sommet-builds"
VERTICAL = PRIVATE / "sportmode-fixtures" / "vertical-factory-custommodes.bin"
ALPHA = PRIVATE / "p5q-cap" / "alpha-custommodes-before.bin"
NOW = 1790000000


def names(decoded):
    return [s["Name"] for s in decoded["sport_modes"]]


def roundtrip(decoded):
    body = cmw.build_custom_modes_body(decoded, format_type=decoded.get("format_type", 2))
    return cm.decode(body + b"\xff" * (12288 - len(body)))


class CopyInto(unittest.TestCase):
    def setUp(self):
        self.peak_blob = PEAK.read_bytes()
        self.peak = cm.decode(self.peak_blob)

    def test_peak_onto_peak_exact_is_the_peak(self):
        out = roundtrip(sm.copy_into(cm.decode(self.peak_blob), self.peak_blob, "peak", "peak",
                                     exact=True, now=NOW))
        self.assertEqual(names(out), names(self.peak))

    @unittest.skipUnless(VERTICAL.exists(), "no Vertical file (private)")
    def test_vertical_exact_matches_peak_or_names_what_cannot(self):
        vert = cm.decode(VERTICAL.read_bytes())
        try:
            out = roundtrip(sm.copy_into(vert, self.peak_blob, "peak", "vertical", exact=True,
                                         now=NOW))
        except sm.LimitError as exc:              # more Peak modes than the Vertical holds
            self.assertIn("untick", str(exc))
            return
        self.assertEqual(names(out), names(self.peak))
        self.assertFalse(set(names(vert)) - set(names(self.peak)) & set(names(out)))

    @unittest.skipUnless(ALPHA.exists(), "no Alpha file (private)")
    def test_alpha_exact_takes_only_ticked_peak_modes(self):
        alpha = cm.decode(ALPHA.read_bytes())
        singles = [s["Name"] for s in self.peak["sport_modes"] if not sm.is_multisport(s)][:5]
        out = roundtrip(sm.copy_into(alpha, self.peak_blob, "peak", "alpha", names=singles,
                                     exact=True, now=NOW))
        self.assertEqual(sorted(names(out)), sorted(n[:16] for n in singles))

    def test_multisport_on_alpha_is_refused_by_name(self):
        multi = [s["Name"] for s in self.peak["sport_modes"] if sm.is_multisport(s)]
        if not multi:
            self.skipTest("demo Peak has no multisport")
        with self.assertRaises(sm.LimitError) as ctx:
            sm.copy_into(self.peak, self.peak_blob, "peak", "alpha", names=multi[:1],
                         exact=True, now=NOW)
        self.assertIn(multi[0], str(ctx.exception))


    def test_a_name_not_on_the_source_is_refused(self):
        # Codex review #1: with --exact, a typo left a watch with no sport modes at all.
        with self.assertRaises(sm.LimitError) as ctx:
            sm.copy_into(cm.decode(self.peak_blob), self.peak_blob, "peak", "peak",
                         names=["Runing"], exact=True, now=NOW)
        self.assertIn("Runing", str(ctx.exception))
        with self.assertRaises(sm.LimitError):
            sm.copy_into(cm.decode(self.peak_blob), self.peak_blob, "peak", "peak",
                         names=["Running", "Cyclng"], exact=True, now=NOW)

    def test_nothing_to_copy_is_refused(self):
        with self.assertRaises(sm.LimitError):
            sm.copy_into(cm.decode(self.peak_blob), self.peak_blob, "peak", "peak",
                         names=[], exact=True, now=NOW)


class SharedSports(unittest.TestCase):
    """Codex review #3: a multisport's legs are placed by name, so copying one replaced a
    target sport mode of the same name that nobody ticked."""

    def setUp(self):
        self.peak_blob = PEAK.read_bytes()

    def source_with_new_triathlon(self):
        src = cm.decode(self.peak_blob)
        sm.find_sport_mode(src, "Triathlon")[1]["Name"] = "Triathlon 2"
        return src

    def test_a_new_multisport_may_not_replace_an_unticked_mode(self):
        import sport_mode_copy as smc
        plan = smc.plan_copy(self.source_with_new_triathlon(), cm.decode(self.peak_blob),
                             "peak", names=["Triathlon 2"])
        e = next(m for m in plan["modes"] if m["name"] == "Triathlon 2")
        self.assertEqual(e["action"], "skip")
        self.assertIn("Openwater swim", e["blocked"])

    def test_ticking_every_mode_it_touches_lets_it_go(self):
        import sport_mode_copy as smc
        src = cm.decode(self.peak_blob)
        plan = smc.plan_copy(src, cm.decode(self.peak_blob), "peak",
                             names=["Triathlon", "Openwater swim", "Cycling", "Running"])
        e = next(m for m in plan["modes"] if m["name"] == "Triathlon")
        self.assertEqual((e["action"], e["blocked"]), ("replace", None))

    def test_a_single_mode_says_which_multisport_it_also_changes(self):
        import sport_mode_copy as smc
        plan = smc.plan_copy(cm.decode(self.peak_blob), cm.decode(self.peak_blob), "peak",
                             names=["Running"])
        e = next(m for m in plan["modes"] if m["name"] == "Running")
        self.assertEqual(e["action"], "replace")
        self.assertIn("also changes the 'Running' sport inside 'Triathlon'", e["changes"])

if __name__ == "__main__":
    unittest.main()
