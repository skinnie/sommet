#!/usr/bin/env python3
"""The Ambit3 Vertical: Sommet writes what SuuntoLink 4.1.15 wrote to André's Vertical.

Captured 2026-12-13 on the P5Q's Windows (USBPcap): units metric -> imperial -> metric, tones
"Buttons off" and back, activity class +1 and back, and a sport mode created, edited and
deleted. Every settings write (0x1101) must equal Sommet's own template for that screen, built
from the watch's next reply. Before this, the general template lacked Vibration.Mode (entry
0x03), which SuuntoLink sends on every general save.

A new sport mode on the Vertical gets AltiBaroMode 0: SuuntoLink only shows the alti-baro
field when supportsAltiBaroProfile(variant) is true, and it is false for "Kaka".

The captures are private (assets/ is not in git): skipped without them.

    ./tools/test_vertical_suuntolink_writes.py
"""
import copy
import pathlib
import unittest

import ambit_pcap
import custom_modes
import custom_modes_write
import settings_write as S
import sport_mode_manage as smm
from custom_modes_roundtrip import region_images

REPO = pathlib.Path(__file__).resolve().parent.parent
CAP = REPO / "assets" / "pcap" / "vertical-suuntolink-20261213"
DESCR = REPO / "assets" / "descr+FROM-FIRMWARE-Kaka+1.1.22"
VERTICAL = 0x002C


def _same(got, want):
    return want[:len(got)] == got and all(b == 0xFF for b in want[len(got):])


class VerticalTables(unittest.TestCase):
    def test_general_screen_carries_vibration(self):
        self.assertEqual(S.VERTICAL_SETTINGS["vibration"], "Vibration.Mode")
        self.assertEqual(S.VERTICAL_KEY_TEMPLATE["vibration"], "general")
        self.assertIn("Vibration.Mode", S.VERTICAL_WRITE_TEMPLATES["general"])

    def test_new_mode_alti_baro_follows_the_variant(self):
        rows = smm.load_catalogue()[1]
        self.assertFalse(smm.supports_alti_baro_profile(rows, "Kaka"))
        self.assertTrue(smm.supports_alti_baro_profile(rows, "Emu"))
        self.assertTrue(smm.supports_alti_baro_profile(rows, "Loon"))


@unittest.skipUnless(CAP.is_dir() and DESCR.exists(), "private Vertical captures not present")
class VerticalReplay(unittest.TestCase):
    def test_every_settings_write_is_byte_exact(self):
        import sbem_schema
        schema = sbem_schema.load(str(DESCR))
        seen = {}
        for name in ("vertical-unitsmetrictoimperialtometric", "vertical-generaltonestoggleandback",
                     "vertical-personalactivityclassbumpandback"):
            ms = ambit_pcap.messages(str(CAP / f"{name}.pcap"))
            for i, m in enumerate(ms):
                if m.incoming or m.command != 0x1101:
                    continue
                # the reply after the write; the units capture ends on a write, so the last
                # reply before it (taken after the matching Units.Mode write) stands in
                reply = next((r for r in ms[i:] if r.incoming and r.command == 0x1100), None) \
                    or [r for r in ms[:i] if r.incoming and r.command == 0x1100][-1]
                hits = [screen for screen, rows in S.write_templates(VERTICAL).items()
                        if S.build_write_payload(schema, reply.payload, rows)[0] == m.payload]
                self.assertTrue(hits, f"{name} write {m.index}")
                for h in hits:
                    seen[h] = seen.get(h, 0) + 1
        self.assertEqual(seen, {"units_mode": 2, "units": 2, "general": 2, "personal": 2})

    def test_create_and_delete_are_byte_exact(self):
        add = region_images(str(CAP / "vertical-sportmode-add.pcap"))
        dec = [custom_modes.decode(i) for i in add]
        pre = copy.deepcopy(dec[0])
        new = pre["exercise_modes"].pop()
        now = new["AppMeta"]["Timestamp1"]
        out = smm.create_sport_mode(
            pre, new["Settings"]["Name"], new["Settings"]["ActivityID"], variant="Kaka",
            now=now, link_now=dec[2]["sport_modes"][-1]["AppMeta"],
            commit_gap=dec[1]["exercise_modes"][-1]["AppMeta"]["Timestamp2"] - now)
        for i in range(3):
            got = custom_modes_write.build_custom_modes_body(
                out[i], format_type=out[i].get("format_type", 2))
            self.assertTrue(_same(got, add[i]), f"create write {i + 1}")
        # a 30-character name is kept whole on the Vertical (63 allowed; 16 on the Traverse family)
        self.assertEqual(len(new["Settings"]["Name"]), 30)

        edited = region_images(str(CAP / "vertical-sportmode-edit-autopauseon.pcap"))[-1]
        want = region_images(str(CAP / "vertical-sportmode-remove.pcap"))[-1]
        gone = smm.delete_sport_mode(custom_modes.decode(edited), new["Settings"]["Name"])[-1]
        got = custom_modes_write.build_custom_modes_body(gone, format_type=gone.get("format_type", 2))
        self.assertTrue(_same(got, want))


if __name__ == "__main__":
    unittest.main()
