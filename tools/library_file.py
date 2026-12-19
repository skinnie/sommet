"""Shared by the Route and POI Libraries (tools/route_library.py, tools/poi_library.py):
reading their JSON files without ever mistaking a damaged one for an empty one, and one
writer at a time across processes.

Codex review #15 (2026-12-18): a read or JSON error was treated as "no entries", so the next
save replaced the whole index - every earlier POI, Route or deletion record gone. Now a file
that is there but can't be understood is moved aside (kept, next to it) before a new one is
started, and any other read error stops the save.

Codex review #14: the backend runs route_library.py as its own process for each request, so
two saves at once each read the old index, added their Route and wrote it back: one was lost.
`locked(d)` makes the read, change and write one step per Library folder.

Codex round 2 (2026-12-19): the first lock was a file taken over after 120 s, so a writer
paused that long lost it (N5); it is now an operating-system lock on the file, which the
system drops only when its process ends. A damaged file is moved aside only by the holder of
that lock, after checking it is still the same damaged file (N7); a reader without the lock
just sees no entries and leaves the file where it is."""
import contextlib
import errno
import json
import os
import sys
import threading
import time

LOCK_NAME = ".lock"
_HELD = threading.local()          # folders this thread holds the lock of


def _held():
    if not hasattr(_HELD, "dirs"):
        _HELD.dirs = set()
    return _HELD.dirs


def valid_deletions(rows):
    """Sync needs each deleted item's ID and a timestamp in seconds."""
    return isinstance(rows, list) and all(
        isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]
        and type(row.get("at")) is int for row in rows)


def _parse(raw, kind, valid):
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, kind) or (valid is not None and not valid(data)):
        return None
    return data


def read_json(path, kind, valid=None):
    """The file's JSON when it is a `kind` (list or dict) and `valid(data)` holds; kind() when
    there is no file. A file that is there but isn't valid is, under this folder's lock,
    renamed to <name>.damaged-<time> (never deleted, never over an earlier copy) and kind() is
    returned; without the lock it is left in place and kind() is returned. Any other read
    error (permissions, disk) is raised: never treated as empty."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return kind()
    data = _parse(raw, kind, valid)
    if data is not None:
        return data
    if os.path.abspath(os.path.dirname(path)) not in _held():
        return kind()
    try:
        with open(path, "rb") as f:
            if f.read() != raw:              # changed since: not the file found damaged
                return read_json(path, kind, valid)
    except FileNotFoundError:
        return kind()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    aside, n = f"{path}.damaged-{stamp}", 1
    while os.path.exists(aside):
        n += 1
        aside = f"{path}.damaged-{stamp}-{n}"
    os.replace(path, aside)
    print(f"library: {os.path.basename(path)} could not be read; kept it as "
          f"{os.path.basename(aside)} and started a new one", file=sys.stderr)
    return kind()


def _try_lock(f):
    if os.name == "nt":
        import msvcrt  # noqa: PLC0415
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl  # noqa: PLC0415
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(f):
    if os.name == "nt":
        import msvcrt  # noqa: PLC0415
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl  # noqa: PLC0415
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def locked(d, timeout=30.0):
    """One writer at a time in Library folder `d`, across threads and processes: an
    operating-system lock on `d`/.lock (flock, or a byte-range lock on Windows), held as long
    as this block runs however long that is, and dropped by the system if the process dies.
    The .lock file itself stays. TimeoutError when another writer holds it past `timeout`."""
    os.makedirs(d, exist_ok=True)
    key = os.path.abspath(d)
    f = open(os.path.join(d, LOCK_NAME), "a+b")
    start = time.monotonic()
    try:
        while True:
            try:
                _try_lock(f)
                break
            except OSError as exc:
                # flock reports EAGAIN/EWOULDBLOCK, Windows byte locks can report EACCES.
                if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                    raise
                if time.monotonic() - start > timeout:
                    raise TimeoutError("the Library is busy with another save; try again") from None
                time.sleep(0.05)
        _held().add(key)
        try:
            yield
        finally:
            _held().discard(key)
            _unlock(f)
    finally:
        f.close()
