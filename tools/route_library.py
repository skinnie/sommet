#!/usr/bin/env python3
"""The saved-route library behind the Routes page's library menu (André, 2026-09-26: "2 yes" -
routes you import or plan are kept, so they're still there next time).

    ./tools/route_library.py list   <dir>
    ./tools/route_library.py save   <dir> <name> <gpx-file>      -> {ok, id, existed}
    ./tools/route_library.py get    <dir> <id>                   -> {ok, name, gpx}
    ./tools/route_library.py rename <dir> <id> <new name>
    ./tools/route_library.py delete <dir> <id>

Storage: one <id>.gpx per route plus index.json [{id, name, created, distanceMeters,
ascentMeters, sha1}] in <dir> (the backend passes ~/SommetBackups/Routes). Saving the same GPX
again (same content hash) doesn't add a second copy - it returns the existing entry (renamed if a
new name is given), so importing a file twice never duplicates it. stdlib only.

For the library shared through Sommet Sync (tools/library_sync.py, 2026-11-22): an entry carries
`updated` (seconds; set when it is renamed, else its `created`), and deleted.json next to the
index remembers what was deleted here ([{id, at}]) until the server knows.
"""

import hashlib
import json
import math
import os
import re
import sys
import tempfile
import time

import ambit_format
import library_file

INDEX = "index.json"
DELETED = "deleted.json"
# How ascentMeters/descentMeters were worked out. Entries saved with an older rule are
# recomputed on the next list (only those numbers change; names and files stay as they are).
CLIMB_RULE = "route_elevation_m"


def _rows_ok(items):
    """Every row a dict with a string id: an index with one bad row is damaged as a whole and
    kept aside, never trimmed on the next save (Codex round 2, #15)."""
    return all(isinstance(r, dict) and isinstance(r.get("id"), str) for r in items)


def _index(d):
    """The Library's routes; [] when there is no index yet (library_file.read_json)."""
    return library_file.read_json(os.path.join(d, INDEX), list, _rows_ok)


def _write_index(d, items):
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(d, INDEX))


PREVIEW_POINTS = 200


def _points(gpx):
    pts = []
    for m in re.finditer(r'<(?:trk|rte)pt[^>]*\blat="([-\d.]+)"[^>]*\blon="([-\d.]+)"(.*?)(?:</(?:trk|rte)pt>|/>)',
                         gpx, re.DOTALL):
        ele = re.search(r"<ele>([-\d.]+)</ele>", m.group(3) or "")
        pts.append((float(m.group(1)), float(m.group(2)), float(ele.group(1)) if ele else None))
    return pts


def _stats(gpx):
    """(distance m, ascent m, descent m, point count, preview track) from the GPX's points
    (haversine; no smoothing). Ascent/descent are the figures the watch shows for the route once
    sent (ambit_format.route_elevation_m, SuuntoLink's rule), the same the planner shows. The
    preview is <= 200 points, for the Library's map cards."""
    pts = _points(gpx)
    dist = 0.0
    for a, b in zip(pts, pts[1:]):
        p1, p2 = math.radians(a[0]), math.radians(b[0])
        x = (math.sin((p2 - p1) / 2) ** 2
             + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2)
        dist += 2 * 6371000 * math.asin(min(1.0, math.sqrt(x)))
    asc, desc = ambit_format.route_elevation_m(pts)
    step = max(1, len(pts) // PREVIEW_POINTS)
    track = [{"lat": round(p[0], 5), "lon": round(p[1], 5)} for p in pts[::step]]
    return round(dist), asc, desc, len(pts), track


def _with_stats(d, r):
    """Fill in stats/preview for an entry saved before they existed, or saved when the climb
    used another rule (persisted by the caller)."""
    if "track" in r and r.get("climbRule") == CLIMB_RULE:
        return False
    try:
        with open(os.path.join(d, r["id"] + ".gpx"), encoding="utf-8") as f:
            dist, asc, desc, n, track = _stats(f.read())
    except OSError:
        return False
    r.update({"distanceMeters": dist, "ascentMeters": asc, "descentMeters": desc,
              "pointCount": n, "track": track, "climbRule": CLIMB_RULE})
    return True


def list_routes(d):
    with library_file.locked(d):
        items = _index(d)
        if any([_with_stats(d, r) for r in items]):
            _write_index(d, items)
    return sorted(items, key=lambda r: r.get("created", 0), reverse=True)


def save(d, name, gpx):
    with library_file.locked(d):
        return _save(d, name, gpx)


def _save(d, name, gpx):
    items = _index(d)
    sha = hashlib.sha1(gpx.encode("utf-8")).hexdigest()
    name = (name or "Route").strip()[:80] or "Route"
    for r in items:
        if r.get("sha1") == sha:                       # same file again: no duplicate
            return {"ok": True, "id": r["id"], "existed": True}
    rid = f"{int(time.time())}-{sha[:8]}"
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, rid + ".gpx"), "w", encoding="utf-8") as f:
        f.write(gpx)
    dist, asc, desc, n, track = _stats(gpx)
    items.append({"id": rid, "name": name, "created": int(time.time()),
                  "distanceMeters": dist, "ascentMeters": asc, "descentMeters": desc,
                  "pointCount": n, "track": track, "climbRule": CLIMB_RULE, "sha1": sha})
    _write_index(d, items)
    return {"ok": True, "id": rid, "existed": False}


def deleted(d):
    """[{id, at}] of the routes deleted here (seconds)."""
    return library_file.read_json(os.path.join(d, DELETED), list,
                                  lambda v: all(isinstance(t, dict) for t in v))


def write_deleted(d, items):
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(items, f)
    os.replace(tmp, os.path.join(d, DELETED))


def _find(d, rid):
    # Letters too: a route that came from the tablet through Sommet Sync keeps the id it was
    # given there (base 36). Still nothing that could leave the folder.
    if not re.fullmatch(r"[0-9a-z-]{1,64}", rid or ""):
        raise ValueError("bad id")
    items = _index(d)
    for r in items:
        if r["id"] == rid:
            return items, r
    raise ValueError("no such route")


def get(d, rid):
    _items, r = _find(d, rid)
    with open(os.path.join(d, rid + ".gpx"), encoding="utf-8") as f:
        return {"ok": True, "name": r["name"], "gpx": f.read()}


def rename(d, rid, name):
    with library_file.locked(d):
        return _rename(d, rid, name)


def _rename(d, rid, name):
    items, r = _find(d, rid)
    new = (name or r["name"]).strip()[:80] or r["name"]
    if new != r["name"]:
        r["name"] = new
        r["updated"] = int(time.time())
        _write_index(d, items)
    return {"ok": True}


def delete(d, rid):
    with library_file.locked(d):
        return _delete(d, rid)


def _delete(d, rid):
    # The deletion history first: if it can't be read, nothing is removed (Codex round 2, N6).
    gone = deleted(d)
    items, r = _find(d, rid)
    _write_index(d, [x for x in items if x["id"] != rid])
    try:
        write_deleted(d, gone + [{"id": rid, "at": int(time.time())}])
    except OSError:
        # Keep the Route accessible so a failed deletion can be retried.
        _write_index(d, items)
        raise
    try:                         # the GPX goes last: a failure above leaves it in place
        os.remove(os.path.join(d, rid + ".gpx"))
    except OSError:
        pass
    return {"ok": True}


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    try:
        cmd, d = a[0], a[1]
        if cmd == "list":
            out = {"ok": True, "routes": list_routes(d)}
        elif cmd == "save":
            with open(a[3], encoding="utf-8", errors="replace") as f:
                out = save(d, a[2], f.read())
        elif cmd == "get":
            out = get(d, a[2])
        elif cmd == "rename":
            out = rename(d, a[2], a[3])
        elif cmd == "delete":
            out = delete(d, a[2])
        else:
            raise ValueError(f"unknown command {cmd}")
    except (IndexError, ValueError, OSError) as exc:
        out = {"ok": False, "error": str(exc)}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
