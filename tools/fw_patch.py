#!/usr/bin/env python3
"""Which of our own firmware patches a watch runs, read from the watch itself.

The watch keeps a 2-byte checksum of its program at 0x87FFE. Reading it is the 0x0500
memory read (address, length) that every patched flash in this project has used to check its
result on real watches (Peak 2026-11-12 and 2026-12-16, Sport 2026-11-27, Vertical
2026-12-15). Read only. Each patched build gives a known value; the original firmware and
anything unknown give None, so the app shows nothing for them.
"""

import struct

CMD_MEMORY_READ = 0x0500
CHECKSUM_ADDRESS = 0x87FFE

# (model codename, checksum) -> patch name. Only builds we made and flashed ourselves.
PATCHES = {
    ("Emu", 0xCCA0): "v5", ("Emu", 0xC83F): "v6", ("Emu", 0x034A): "v7",
    ("Finch", 0xCCA0): "v5", ("Finch", 0xC83F): "v6", ("Finch", 0x034A): "v7",
    ("Kaka", 0x0062): "v7",
}
MODELS = {m for m, _ in PATCHES}


def patch_name(model, checksum):
    """The patch name for this model's checksum, or None (original or unknown firmware)."""
    return PATCHES.get((model, checksum))


def read_patch(link, model):
    """Read the checksum and name the patch. None for other models, the bootloader, or any
    read problem: this must never get in the way of the rest of the watch info."""
    if model not in MODELS:
        return None
    try:
        req = struct.pack("<II", CHECKSUM_ADDRESS, 2)
        reply = link.command(CMD_MEMORY_READ, req)
        if len(reply) < 10 or reply[:8] != req:
            return None
        return patch_name(model, struct.unpack("<H", reply[8:10])[0])
    except Exception:  # noqa: BLE001 - optional extra, never fatal
        return None
