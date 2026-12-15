#!/usr/bin/env python3
"""A new sport mode's number (Order) never clashes with the numbers SuuntoLink gives unnumbered
slots by itself.

André's Vertical (2026-12-13): factory modes carry no Order except Crosstrainer (1); SuuntoLink
numbers the unnumbered ones 1, 2, 3... when it shows them, so Edit on Crosstrainer opened Running.
Sommet's create used the lowest free number, so a mode it created would clash the same way.
Now: all numbered -> lowest free (SuuntoLink's own rule, unchanged); some unnumbered -> above the
slot count. The Vertical's real region is used when present (private, sommet-builds/).

    python3 tools/test_sport_mode_order.py
"""
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import custom_modes as cm  # noqa: E402
import custom_modes_write as cmw  # noqa: E402
import sport_mode_manage as sm  # noqa: E402

VERTICAL = pathlib.Path(os.environ.get(
    "SOMMET_VERTICAL_CUSTOMMODES",
    HERE.parent.parent / "sommet-builds" / "sportmode-fixtures" / "vertical-factory-custommodes.bin"))


def slots(*orders):
    return [{"Name": f"M{i}", "Order": o} for i, o in enumerate(orders)]


class Order(unittest.TestCase):
    def test_all_numbered_lowest_free_as_suunto_link(self):
        self.assertEqual(sm._next_slot_order(slots(1, 2, 4)), 3)
        self.assertEqual(sm._next_slot_order(slots(2, 3)), 1)

    def test_some_unnumbered_goes_above_the_slot_count(self):
        # the Vertical's shape: 7 unnumbered + Crosstrainer 1
        self.assertEqual(sm._next_slot_order(slots(*([None] * 7 + [1]))), 9)
        self.assertEqual(sm._next_slot_order(slots(None, 3, None)), 4)
        self.assertEqual(sm._next_slot_order(slots(None, 4, None)), 5)


@unittest.skipUnless(VERTICAL.exists(), "no Vertical CustomModes fixture (private)")
class RealVertical(unittest.TestCase):
    def test_create_on_the_factory_vertical(self):
        d = cm.decode(VERTICAL.read_bytes())
        before = [(s["Name"], s["Order"]) for s in d["sport_modes"]]
        self.assertIn(("Crosstrainer", 1), before)
        link = sm.create_sport_mode(d, "Test new", 3)[-1]
        self.assertEqual([(s["Name"], s["Order"]) for s in link["sport_modes"][:-1]], before)
        self.assertEqual(link["sport_modes"][-1]["Order"], 9)
        body = cmw.build_custom_modes_body(link)
        again = cm.decode(body + b"\xff" * (12288 - len(body)))
        self.assertEqual([s["Order"] for s in again["sport_modes"]], [o for _n, o in before] + [9])


if __name__ == "__main__":
    unittest.main()
