"""settings_write.ensure_plans_source: a card write turns the watch's "use training program" flag
on when it is off, and leaves it alone when it is on.

Real case, 2026-12-15: André's Ambit3 Vertical had the flag at 0, so the Today card Sommet wrote
was never shown; set to 1, the card appeared. Needs the Vertical's own descriptor in assets/
(not in the public repository), so it skips without it.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import sbem_schema  # noqa: E402
import settings_write as S  # noqa: E402

VERTICAL = 0x2C
DESCRIPTOR = sbem_schema.ASSETS / "descr+FROM-FIRMWARE-Kaka+1.1.22"


class FakeVertical:
    """Answers the settings read with the given entries; a write updates them."""

    def __init__(self, plans_source):
        schema = sbem_schema.load(DESCRIPTOR)
        self.entries = {}
        for rows in S.VERTICAL_WRITE_TEMPLATES.values():
            for suffix in rows:
                field = S._find_field(schema, suffix)
                group = S._group_containing(schema, field.fid)
                eid = group if group is not None else field.fid
                size = (sum(schema.fields[m].size for m in schema.groups[group])
                        if group is not None else field.size)
                self.entries[eid] = bytes(size) if size is not None else b"en"
        self.plans_id = S._find_field(schema, "Sports.Plans.Source").fid
        self.entries[self.plans_id] = bytes([plans_source])
        self.writes = []
        self.opened_product_id = VERTICAL

    def command(self, cmd, payload=b""):
        if cmd == S.CMD_SETTINGS_WRITE:
            self.writes.append(payload)
            self.entries.update(S._split_entries(payload)[1])
            return b""
        body = b"".join(S._encode_entry(e, d) for e, d in sorted(self.entries.items()))
        return bytes(6) + sbem_schema.MAGIC + body


@unittest.skipUnless(DESCRIPTOR.exists(), "no Vertical descriptor on this machine (assets/)")
class EnsurePlansSource(unittest.TestCase):
    def setUp(self):
        self._orig = S.schema_for_link
        S.schema_for_link = lambda link: DESCRIPTOR

    def tearDown(self):
        S.schema_for_link = self._orig

    def test_off_is_turned_on(self):
        watch = FakeVertical(plans_source=0)
        res = S.ensure_plans_source(watch)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["changed"])
        self.assertEqual(res["previous"], 0)
        self.assertEqual(len(watch.writes), 1)
        self.assertEqual(watch.entries[watch.plans_id], b"\x01")

    def test_on_is_left_alone(self):
        watch = FakeVertical(plans_source=1)
        res = S.ensure_plans_source(watch)
        self.assertEqual(res, {"ok": True, "changed": False, "previous": 1})
        self.assertEqual(watch.writes, [])


if __name__ == "__main__":
    unittest.main()
