"""Shared by the Route and POI Libraries (tools/route_library.py, tools/poi_library.py):
reading their JSON files without ever mistaking a damaged one for an empty one, and one
writer at a time across processes.

Codex review #15 (2026-12-18): a read or JSON error was treated as "no entries", so the next
save replaced the whole index - every earlier POI, Route or deletion record gone. Now a file
that is there but can't be understood is moved aside (kept, next to it) before a new one is
started, and any other read error stops the save.

Codex review #14: the backend runs route_library.py as its own process for each request, so
two saves at once each read the old index, added their Route and wrote it back: one was lost.
`locked(d)` makes the read, change and write one step per Library folder."""
import contextlib
import json
import os
import sys
import time

LOCK_NAME = ".lock"


def read_json(path, kind):
    """The file's JSON when it is a `kind` (list or dict); kind() when there is no file.
    A file that is there but isn't valid JSON of that kind is renamed to
    <name>.damaged-<seconds> (never deleted) and kind() is returned. Any other read error
    (permissions, disk) is raised: never treated as empty."""
    try:
        f = open(path, encoding="utf-8")
    except FileNotFoundError:
        return kind()
    with f:
        try:
            data = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError):
            data = None
    if isinstance(data, kind):
        return data
    aside = f"{path}.damaged-{int(time.time())}"
    os.replace(path, aside)
    print(f"library: {os.path.basename(path)} could not be read; kept it as "
          f"{os.path.basename(aside)} and started a new one", file=sys.stderr)
    return kind()


@contextlib.contextmanager
def locked(d, timeout=30.0, stale=120.0):
    """One writer at a time in Library folder `d`, across threads and processes (a lock file
    created with O_EXCL works the same on Linux, Windows and macOS). A lock older than
    `stale` seconds is a leftover of a process that died and is taken over."""
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, LOCK_NAME)
    start = time.monotonic()
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) > stale:
                    os.remove(path)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() - start > timeout:
                raise TimeoutError("the Library is busy with another save; try again") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
