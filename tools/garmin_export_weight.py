#!/usr/bin/env python3
"""Weight history from a Garmin "Export your data" archive, onto the Sommet Sync server.

Garmin Connect's export (Account > Data management > Export your data) holds every weigh-in in
DI_CONNECT/DI-Connect-Wellness/<user id>_userBioMetrics.json: weight in grams, bmi, body fat %,
body water %, muscle and bone mass in grams, a GMT timestamp, the local calendar date and where
the reading came from (INDEX_SCALE, MANUAL, USER_SETTING, CHANGE_LOG). The Weight page only asks
Garmin Connect for the last 365 days, so older years exist only in the export (weight-sources/05).

One reading per day: an Index scale reading beats a typed or settings one, then the latest of
the day wins. Records have the same shape as tools/garmin_weight.py's series (source "garmin"),
so the desktop and Android Weight pages merge them as they merge Garmin Connect's.

Only days the server does not have yet are sent: a day already there (scale, typed, intervals.icu,
Garmin Connect) is never replaced. Dry run unless --write.

    python3 tools/garmin_export_weight.py EXPORT_DIR_OR_JSON [--url URL --token TOKEN] [--write]

Without --url/--token it reads the desktop app's Sommet Sync settings (Sommet.conf). It prints
counts only, never a weight.
"""

import argparse
import configparser
import datetime
import json
import os
import pathlib
import sys
import time
import urllib.parse
import urllib.request

SOURCE_RANK = {"INDEX_SCALE": 3, "MANUAL": 2, "USER_SETTING": 1, "CHANGE_LOG": 0}


def _num(v, scale=1.0):
    try:
        return round(float(v) * scale, 2)
    except (TypeError, ValueError):
        return None


def find_files(path):
    p = pathlib.Path(path)
    if p.is_file():
        return [p]
    return sorted(p.rglob("*_userBioMetrics.json"))


def read_series(files):
    """-> list of one reading per day, sorted by date (same shape as garmin_weight.py)."""
    best = {}
    for f in files:
        for e in json.loads(pathlib.Path(f).read_text(encoding="utf-8")):
            w = e.get("weight")
            if not isinstance(w, dict):
                continue
            kg = _num(w.get("weight"), 0.001)
            if not kg or kg <= 0:
                continue
            date = (e.get("metaData") or {}).get("calendarDate") or (w.get("timestampGMT") or "")[:10]
            if not date:
                continue
            date = date[:10]
            key = (SOURCE_RANK.get(w.get("sourceType"), 0), w.get("timestampGMT") or "")
            reading = {"date": date, "weightKg": kg, "bmi": _num(w.get("bmi")),
                       "bodyFatPct": _num(w.get("bodyFat")),
                       "bodyWaterPct": _num(w.get("bodyWater")),
                       "muscleMassKg": _num(w.get("muscleMass"), 0.001),
                       "boneMassKg": _num(w.get("boneMass"), 0.001)}
            reading = {k: v for k, v in reading.items() if v is not None}
            reading["source"] = "garmin"
            if date not in best or key > best[date][0]:
                best[date] = (key, reading)
    return [best[d][1] for d in sorted(best)]


def app_sync_settings():
    """Sommet Sync url + token from the desktop app's settings file (never printed)."""
    conf = pathlib.Path(os.path.expanduser("~/.config/Sommet/Sommet.conf"))
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read(conf, encoding="utf-8")
    sec = "connections"
    if not cp.has_section(sec):
        return None, None
    return (cp.get(sec, "sommet_sync\\url", fallback=None),
            cp.get(sec, "sommet_sync\\token", fallback=None))


def _http(url, token, method="GET", params=None, body=None):
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url + q, data=data, method=method)
    req.add_header("X-Sommet-Token", token)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode() or "{}")


def server_days(url, token):
    root = _http(url, token, params={"c": "weight", "since": "0"})
    return {r.get("date") for r in root.get("records", []) if r.get("date")}


def plan(series, have):
    return [r for r in series if r["date"] not in have]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("export", help="the export folder (or the userBioMetrics.json file)")
    ap.add_argument("--url")
    ap.add_argument("--token")
    ap.add_argument("--write", action="store_true", help="send the new days (else dry run)")
    ap.add_argument("--batch", type=int, default=100)
    a = ap.parse_args(argv)

    files = find_files(a.export)
    if not files:
        print("no *_userBioMetrics.json in that export", file=sys.stderr)
        return 2
    series = read_series(files)
    url, token = a.url, a.token
    if not (url and token):
        url, token = app_sync_settings()
    if not (url and token):
        print("Sommet Sync is not set up (no url/token)", file=sys.stderr)
        return 2
    have = server_days(url, token)
    todo = plan(series, have)
    years = {}
    for r in todo:
        years[r["date"][:4]] = years.get(r["date"][:4], 0) + 1
    print(f"export: {len(series)} day(s), {series[0]['date'][:7]} .. {series[-1]['date']}" if series
          else "export: no weight readings")
    print(f"server: {len(have)} day(s) already; to add: {len(todo)} "
          f"(skipped, already there: {len(series) - len(todo)})")
    print("to add per year: " + ", ".join(f"{y}: {n}" for y, n in sorted(years.items())))
    if not a.write:
        print("dry run: pass --write to send")
        return 0
    now = int(time.time() * 1000)
    sent = 0
    for i in range(0, len(todo), a.batch):
        recs = [dict(r, uid=r["date"], updated_at=now) for r in todo[i:i + a.batch]]
        _http(url, token, "POST", {"c": "weight"}, {"records": recs, "deleted": []})
        sent += len(recs)
    after = server_days(url, token)
    missing = [r["date"] for r in todo if r["date"] not in after]
    print(f"sent {sent}; server now {len(after)} day(s); missing after write: {len(missing)}")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
