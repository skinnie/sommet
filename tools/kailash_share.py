"""One USB Kailash at a time. Read 7R pins and optionally update only HomeLocation."""
import json
import math
import os
import struct
import sys

import kailash_history
import sbem_schema
import settings_write as settings
from write_nav import CMD_DEVICE_INFO, CMD_SETTINGS_READ, Link, serial_from_device_info

PID = 0x002A
SCALE = 10_000_000


def location(pair):
    return (isinstance(pair, list) and len(pair) == 2
            and all(type(v) in (float, int) and math.isfinite(v) and abs(v) <= limit
                    for v, limit in zip(pair, (90, 180))))


def home_record(payload, group):
    prefix, entries = settings._split_entries(payload)
    records = [data for eid, data in entries if eid == group]
    if len(records) != 1 or len(records[0]) != 8:
        raise ValueError("Could not read a single Home location from this watch.")
    return prefix, records[0]


def sync_home(link, desired):
    schema = sbem_schema.load(sbem_schema.for_link(link))
    fields = [settings._find_field(schema, "HomeLocation." + axis)
              for axis in ("Latitude", "Longitude")]
    group = settings._group_containing(schema, fields[0].fid)
    if (group is None or list(schema.groups[group]) != [f.fid for f in fields]
            or any(f.fmt != "<i" for f in fields)):
        raise ValueError("Unrecognised Kailash Home location format.")
    prefix, record = home_record(link.command(CMD_SETTINGS_READ, bytes(4)), group)
    current = [v / SCALE for v in struct.unpack("<ii", record)]
    if desired is None:
        # Never spread an unset location to the other watches.
        return (current if location(current) and any(current) else None), False
    wanted = struct.pack("<ii", *(round(v * SCALE) for v in desired))
    if wanted == record:
        return current, False
    # Send the two coordinates together. No other settings or history entries are echoed.
    link.command(settings.CMD_SETTINGS_WRITE, prefix + sbem_schema.MAGIC
                 + settings._encode_entry(group, wanted))
    _, check = home_record(link.command(CMD_SETTINGS_READ, bytes(4)), group)
    if check != wanted:
        raise RuntimeError("The watch did not confirm the shared Home. Check Watch settings.")
    return desired, True


def share(link, serial, desired=None, confirm=False):
    if desired is not None and (confirm is not True or not location(desired)):
        raise ValueError("A valid, confirmed Home location is required.")
    info = link.command(CMD_DEVICE_INFO, b"\x02\x48\x03\x00")
    if (not serial or link.opened_product_id != PID or link.opened_serial != serial
            or info[:16].split(b"\0")[0] != b"Hoopoe" or serial_from_device_info(info) != serial):
        raise ValueError("The selected Kailash changed. Reconnect it and try again.")
    result = dict(ok=True, serial=serial, places=[], home=None, changed=False)
    warnings = []
    try:
        history = kailash_history.read_history(link, warn=lambda _: None)
        if not history.get("ok") or history.get("serial") not in (serial, None):
            raise ValueError("History unavailable")
        result["places"] = [p for p in history["visited_places"]
                            if location([p["lat"], p["lon"]])]
    except Exception:
        warnings.append("Could not read visited places. Saved places are unchanged.")
    try:
        result["home"], result["changed"] = sync_home(link, desired)
    except Exception as exc:
        warnings.append(f"Could not sync Home. {exc}")
    result["warning"] = " ".join(warnings)
    return result


def main():
    request = json.load(sys.stdin)
    serial = os.environ.get("AMBIT_SERIAL")
    if not serial or serial != request.get("serial") or os.environ.get("AMBIT_TRANSPORT") == "ble":
        raise ValueError("Select a Kailash connected by USB.")
    link = Link(dry_run=False, product_id=PID, serial=serial)
    link.open()
    return share(link, serial, request.get("home"), request.get("confirm"))


if __name__ == "__main__":
    try:
        print(json.dumps(main(), allow_nan=False))
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error)}))
        sys.exit(1)
