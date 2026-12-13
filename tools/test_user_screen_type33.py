"""Type 33 is a user screen too (Traverse/Alpha factory Hiking), not a built-in view.

Real, 2026-12-13: Suunto Link 4.1.15 on the Alpha lists "Hiking, 2 screens" and its editor
shows "Displays 2/4" - screen 1 Chrono/Distance/views, screen 2 Chrono/Heart rate/views. In the
region it read (assets/pcap/alpha-suuntolink-20261213/alpha-sportmodes-open.pcap) Hiking's
displays are Type 10 then Type 33, both on template 260. Sommet counted Type 10 only and hid
the second screen as built-in. Across 337 saved regions Type 33 appears only on Hiking (96).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import custom_modes as cm  # noqa: E402
import custom_modes_edit as cme  # noqa: E402
from test_sport_mode_create_traverse_family import _region_read  # noqa: E402

PCAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "pcap",
                    "alpha-suuntolink-20261213", "alpha-sportmodes-open.pcap")


@unittest.skipUnless(os.path.exists(PCAP), "Alpha capture not present")
class Type33IsAUserScreen(unittest.TestCase):
    def setUp(self):
        self.decoded = cm.decode(_region_read(PCAP))
        self.modes = {m["Settings"]["Name"]: m for m in self.decoded["exercise_modes"]}

    def test_counts_match_suunto_link(self):
        # Suunto Link's list: Aero 4 screens, Hiking 2 screens, Hunting 1 screens.
        counts = {n: cm.user_display_count(m["Displays"]) for n, m in self.modes.items()}
        self.assertEqual(counts, {"Aero": 4, "Hiking": 2, "Hunting": 1})

    def test_json_numbers_the_second_hiking_screen(self):
        shown = cm._displays_to_json(self.modes["Hiking"]["Displays"])
        self.assertEqual([d["isBuiltIn"] for d in shown[:3]], [False, False, True])
        self.assertEqual([d["screenNumber"] for d in shown[:2]], [1, 2])

    def test_editor_can_reach_it(self):
        self.assertEqual([i for i, _ in cme.user_displays(self.modes["Hiking"])], [0, 1])


if __name__ == "__main__":
    unittest.main()
