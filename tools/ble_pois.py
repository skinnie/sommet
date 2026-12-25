#!/usr/bin/env python3
"""POIs over BLE, phone-driven, post-handshake.

Own file, this project's own "one file per format" convention - see `ble_routes.py`'s own
docstring for the fuller explanation of that rule and of why no USB-specific warm-up ping
is sent here either.

Real gap, found live 2026-08-13 (André: "just check regarding POIs if they are following
what was used for USB...because I believe that last time they were not working also"):
unlike routes/settings/activities, `server.py`'s `_handle_pois_read`/`_handle_poi_add` had
NO BLE branch at all - they always ran `write_nav.py` over USB, so POIs never worked over
BLE despite everything else in this file's family having been ported. Reuses
`write_nav.py`'s own `read_pois`/`show_entries`/`build_poi_record`/`poi_write_payload_add`
unchanged - none of that logic is re-derived here, only assembled against a
`ble_bridge.BleBridge` instead of a USB `Link`.
"""

import contextlib
import io
import sys

import ambit_format as F
from write_nav import (
    CMD_POI_WRITE, POI_COUNT_UNKNOWN_WORDS, POI_UNCHECKED_WORDS,
    _pid, build_poi_record, poi_count, poi_count_settled, poi_format,
    poi_write_payload_add, read_pois,
    remove_pois, show_entries,
)


def descriptor_for_ble(link):
    """The schema that names this watch's SBEM entries, over Bluetooth: the stored copy for
    the serial + firmware of the watch's hello, else read from the watch itself (0x1104) and
    cached. None when neither works; the caller then falls back to what it used before.

    Until 2026-11-21 the Bluetooth readers only looked in SuuntoLink's data folder, so on a
    computer without SuuntoLink (the P5Q's Windows) POIs came back as "CANNOT DECIDE: the
    SuuntoLink descriptor is missing" and the POIs page stayed empty, while the cable path
    (write_nav.schema_for_link) had read the watch's own since 2026-10-05."""
    import sbem_schema                                       # noqa: PLC0415
    info = getattr(link, "device_info", None)
    if info is None and hasattr(link, "status"):
        try:
            info = link.status().get("device_info")
        except Exception:                                    # noqa: BLE001
            info = None
    info = info or {}
    path = sbem_schema.stored(info.get("serial"), info.get("fw_version"))
    if path is not None:
        return path
    if getattr(link, "dry_run", False):
        return None
    try:
        return sbem_schema.for_link(link)
    except Exception as exc:                                 # noqa: BLE001
        print(f"  note: schema not readable from the watch over Bluetooth ({exc})",
              file=sys.stderr)
        return None


def read_pois_summary(link):
    """The BLE path for GET /api/pois. `show_entries()` prints rather than returns, same
    as the USB path's `write_nav.py pois` output that `_handle_pois_read` already forwards
    as `raw_output` - captured here the same way so both transports render identically on
    the Routes/POIs page, which does its own regex parsing of that text."""
    reply = read_pois(link)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        show_entries(reply, F.POI_ENTRIES, descriptor=descriptor_for_ble(link))
    return buf.getvalue()


# Vertical 1.1.22 over Bluetooth, 2026-12-19: 0x0b25 refused (error flags 0x01) with the
# count unchanged, while reads went on working; four later adds that day were accepted.
WATCH_BUSY_WORDS = ("The watch is busy and didn't store the POI. Nothing changed. "
                    "Try again in a minute.")


def add_poi(link, name, lat, lon, type_=None, elevation=None):
    """The BLE path for POST /api/pois - same algorithm as `write_nav.run_addpoi()`: send
    only the new record (0x0b25 appends) and check the count (0x0b02) went up by one.
    Never touches Waypoints/Routes flash and needs no commit."""
    before = poi_count_settled(link)
    if before is None and not link.dry_run:          # see write_nav.run_addpoi
        return {"ok": False, "dry_run": False, "error": POI_COUNT_UNKNOWN_WORDS}
    if before is not None and before >= F.POI_MAX:
        return {"ok": False, "dry_run": link.dry_run, "error": F.poi_full_words(before)}
    # The entry number, the plain type and the altitude field are the watch's own (a Traverse
    # differs from an Ambit3, see write_nav.poi_format).
    # `type_` is the picked POI type (number or name) in that watch's list; None = its plain one.
    entry, with_altitude = poi_format(link)
    try:
        poi_type = F.waypoint_type_id(type_, _pid(link))
    except ValueError as exc:
        return {"ok": False, "dry_run": link.dry_run, "error": str(exc)}
    record = build_poi_record(name, lat, lon, type_=poi_type,
                              altitude=F.poi_altitude(elevation) if with_altitude else None)
    # Only the new record: 0x0b25 appends (see write_nav.poi_write_payload_add), and acks
    # even when it stored nothing, so the count decides.
    try:
        link.command(CMD_POI_WRITE, poi_write_payload_add(b"", record, entry))
    except RuntimeError as exc:
        # Over Bluetooth a refusal arrives as an error (ble_server.WatchRefused, or
        # BleBridgeError through the bridge). The count says whether anything was kept;
        # never sent again on its own, a second append could double the POI.
        if "the watch refused" not in str(exc):
            raise
        after = poi_count_settled(link)
        if before is not None and after == before:
            return {"ok": False, "dry_run": link.dry_run, "error": WATCH_BUSY_WORDS}
    else:
        after = poi_count_settled(link)
    if not link.dry_run and after is None:
        # A short count reply turned the check off and the add read as done (Codex #20).
        return {"ok": False, "dry_run": False,
                "error": POI_UNCHECKED_WORDS}
    if before is not None and after != before + 1:
        return {"ok": False, "dry_run": link.dry_run,
                "error": f"the watch did not keep the POI ({before} -> {after} POIs)"}
    return {"ok": True, "dry_run": link.dry_run, "count": after}



def remove_poi(link, name, lat, lon, backup_dir):
    """The BLE path for POST /api/pois/remove: write_nav.remove_pois() against the bridge, the
    same steps the USB path runs through `write_nav.py delpoi`."""
    return remove_pois(link, [(name, lat, lon)], backup_dir)


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--add", nargs=3, metavar=("NAME", "LAT", "LON"))
    ap.add_argument("--write", action="store_true",
                     help="actually emits over the already-connected ble_server.py daemon; "
                          "without this, a rehearsal only (nothing sent)")
    args = ap.parse_args()

    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent
                           / "desktop" / "backend"))
    import ble_bridge                                        # noqa: PLC0415

    bridge = ble_bridge.BleBridge()
    status = bridge.status()
    if not status.get("handshake_done"):
        print("no BLE connection with a completed handshake - connect first")
        return 1
    bridge.set_dry_run(not args.write)

    if args.add:
        name, lat, lon = args.add
        result = add_poi(bridge, name, float(lat), float(lon))
        print(result)
        return 0 if result.get("ok") else 1

    print(read_pois_summary(bridge))
    return 0


if __name__ == "__main__":
    sys.exit(main())
