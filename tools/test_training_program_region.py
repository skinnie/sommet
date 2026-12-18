"""Today cards only go to a watch that declares a TrainingProgram area where we write it.

Codex review #6 (2026-12-18): the desktop wrote, or cleared with 0xFF, the Peak's 0x1000
area on a Traverse / Traverse Alpha, whose memory map declares no TrainingProgram area at
all (sommet-builds/re-ble-step2/FINDINGS.md Q1). No watch needed."""
import unittest
from unittest import mock

import ambit_format as F
import training_program as tp

BASE, SIZE = F.TRAINING_PROGRAM_BASE, F.TRAINING_PROGRAM_REGION_SIZE
OTHERS = {"CustomModes": (0x2000, 12288), "Apps": (0x0927C0, 200000)}


class CardRegion(unittest.TestCase):
    def test_peak_map_is_fine(self):
        self.assertIsNone(tp.card_region_problem({**OTHERS, "TrainingProgram": (BASE, SIZE)}, SIZE))

    def test_traverse_has_none(self):
        kind, why = tp.card_region_problem(dict(OTHERS), 100)
        self.assertEqual(kind, "absent")
        self.assertIn("no place for Today cards", why)

    def test_other_address_refused(self):
        kind, _ = tp.card_region_problem({"TrainingProgram": (BASE + 0x800, SIZE)}, 100)
        self.assertEqual(kind, "bad")

    def test_too_small_refused(self):
        kind, _ = tp.card_region_problem({"TrainingProgram": (BASE, 64)}, 100)
        self.assertEqual(kind, "bad")

    def test_clear_needs_the_whole_area(self):
        _, layout = tp.clear_layout()
        need = len(layout[0][2])
        self.assertIsNone(tp.card_region_problem({"TrainingProgram": (BASE, SIZE)}, need))
        self.assertIsNotNone(tp.card_region_problem({"TrainingProgram": (BASE, SIZE - 1)}, need))


class WriteAndVerifyRefuses(unittest.TestCase):
    def test_nothing_sent_without_area(self):
        flash, layout = tp.clear_layout()
        with mock.patch.object(tp, "read_memory_map", return_value=dict(OTHERS)), \
             mock.patch.object(tp, "send_plan") as send:
            err = tp.write_and_verify(object(), flash, layout)
        self.assertIn("no place for Today cards", err)
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
