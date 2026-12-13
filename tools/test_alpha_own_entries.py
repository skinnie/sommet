#!/usr/bin/env python3
"""The Traverse Alpha ("Loon", 0x002D) has its own entry, separate from the Traverse's, in every
place the code once grouped them (André, Q27 a, 2026-12-13), and each value matches the Alpha's
own settings list when assets/ holds it (skipped otherwise). No watch."""

import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import ambit_format as F  # noqa: E402
import sbem_schema  # noqa: E402
import set_time  # noqa: E402
import sport_mode_manage  # noqa: E402

failed = []


def check(label, ok):
    print(("ok    " if ok else "FAIL  ") + label)
    if not ok:
        failed.append(label)


def main():
    # Python tables: each has a "Loon" / 0x002D entry of its own.
    check("waypoint layout: 0x002D listed", 0x002D in F.WAYPOINT_ALT_PRODUCT_IDS)
    check("POI numbering: Loon listed", "Loon" in F.TRAVERSE_NUMBERED_MODELS)
    check("clock: Loon is its own family", set_time.clock_family("Loon") == "traverse_alpha"
          and set_time.clock_family("Traverse Alpha (Loon)") == "traverse_alpha"
          and set_time.clock_family("Jabiru") == "traverse")
    check("sport mode name length: Loon entry", "Loon" in sport_mode_manage._MAX_NAME_BYTES)

    # Desktop and Android: the same entries by name.
    qml_caps = (ROOT / "desktop/qml/DeviceCapabilities.qml").read_text()
    check("desktop POI list: Loon entry", re.search(r'"Loon": "traverse"', qml_caps) is not None)
    qml_modes = (ROOT / "desktop/qml/pages/SportModesPage.qml").read_text()
    check("desktop name length: Loon entry", re.search(r'"Loon": 16', qml_modes) is not None)
    poi_ts = (ROOT / "android/src/services/PoiTypes.ts").read_text()
    check("android POI list: loon entry", re.search(r"\n  loon: 'traverse'", poi_ts) is not None)
    codec_ts = (ROOT / "android/src/services/SportModeCodec.ts").read_text()
    check("android name length: Loon entry", re.search(r"\n  Loon: 16", codec_ts) is not None)
    native = (ROOT / "android/android/app/src/main/cpp/libambit/device_driver_ambit3.c").read_text()
    check("android clock: Loon has its own branch",
          re.search(r'strcmp\(object->device_info.model, "Loon"\) == 0\)\n', native) is not None)

    # Against the Alpha's own settings list (the one its firmware rebuilds, = André's Alpha's).
    descr = sbem_schema.ASSETS / "descr+FROM-FIRMWARE-Loon+2.0.22"
    if not descr.is_file():
        print("SKIP  the Alpha's own list is not in assets/ here")
    else:
        schema = sbem_schema.load(descr)
        entry, altitude = sbem_schema.waypoint_entry(schema)
        check("own list: POI group 0x53 with an altitude (54-byte records)",
              entry == 0x53 and altitude)
        time_ids = [fid for fid, f in schema.fields.items() if f.path.endswith("Time.TimeISO8601")]
        check("own list: clock entry = TRAVERSE_ALPHA_TIME_ENTRY_ID",
              time_ids == [set_time.TRAVERSE_ALPHA_TIME_ENTRY_ID])

    if failed:
        print(f"{len(failed)} check(s) failed")
        return 1
    print("alpha own entries: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
