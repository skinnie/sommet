#!/usr/bin/env python3
"""Sommet (desktop)'s Python backend bridge - wraps this repo's existing, hardware-proven CLI
tools (`tools/write_nav.py`, `tools/exercise_log.py`, `tools/sgee.py`) behind a local
HTTP/JSON API, so the Qt/QML app's C++ Services layer never needs to know Python exists.
See `../README.md`'s "Architecture decision" section for why the backend stays Python
rather than being ported to C++: everything here is already hardware-tested, and
re-deriving it in C++ would mean redoing real reverse-engineering work for no gain.

Same stdlib-only, no-framework style as `tools/workout_gui.py` - `BaseHTTPRequestHandler`,
`ThreadingHTTPServer`, JSON in/out, nothing else to install.

**Every endpoint that can write to the watch runs its underlying tool WITHOUT `--write`
unless the request body explicitly sets `"confirm": true`.** That is not this file's own
idea of caution - it mirrors `write_nav.py`/`sgee.py`'s own default-safe CLI design (dry-run
unless told otherwise) exactly, on purpose: a bug in this bridge should fail the same safe
way those tools already do.

**Deliberately calls the real CLI tools via subprocess, not their internal functions
directly.** Reuses the exact, already-tested entry point (argument validation, dry-run
default, POI preservation dance, all of it) instead of re-wiring internals here in a way
that could subtly diverge from what real hardware has actually verified - the same
reasoning behind this project's own "bounds-check before write" lesson (a real out-of-bounds
flash write happened once, from code that skipped the tool that already got this right).

**Untested against real hardware as of 2026-08-07.** Written by reading the actual CLI
tools' argparse interfaces and output shapes directly (not guessed), but this sandbox has no
watch attached to verify against - a real device test is still owed before trusting this
with an actual write.

    ./backend/server.py                 # serves http://127.0.0.1:8766
    ./backend/server.py --port 9000
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

import ble_bridge

# When frozen by PyInstaller (the packaged desktop download - see
# tools/packaging/sommet_backend.spec), __file__ lives inside a temporary extraction dir, not
# the repo, so the repo-relative paths below don't exist. The spec bundles tools/, the app
# catalog and the demo data as data files under sys._MEIPASS instead; use those when frozen.
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    _RES = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    _BACKEND_DIR = _RES / "backend"
    TOOLS_DIR = _RES / "tools"
    CATALOG_DIR = _RES / "data" / "suunto_apps"
else:
    _BACKEND_DIR = Path(__file__).resolve().parent
    TOOLS_DIR = _BACKEND_DIR.parent.parent / "tools"
    # Real, 2026-08-09 (App Slot picker) - extract_apps_catalog.py's own real, distributable
    # output (data/suunto_apps/{catalog.json,catalog.bin}), tracked in the repo (unlike
    # assets/, gitignored research-only) since this actually ships with the app.
    CATALOG_DIR = _BACKEND_DIR.parent.parent / "data" / "suunto_apps"
PYTHON = sys.executable

# Step 10 (Backup). write_nav.py's own `nav --save PREFIX` / `restore PREFIX --write` is a
# real, hardware-tested backup/restore mechanism (see that file's own run_nav()/
# build_restore() - "the backup that milestone 4 asked for and never had") - this just picks
# a real place on disk for PREFIX to live, one directory per timestamped backup.
if str(TOOLS_DIR) not in sys.path:
    sys.path.append(str(TOOLS_DIR))          # appended, so no tool shadows a library
import sommet_paths  # noqa: E402

# Up to 0.2.66 the app's folders carried its old name (AmbitApp): move them once, here, before
# anything below reads them. The desktop app does the same before it starts this backend.
BACKUP_DIR = sommet_paths.backups_dir()
FIRMWARE_DIR = BACKUP_DIR / "firmware"

# Training Program (2026-08-12, "movescount era called them training program") - saved plans
# are user documents (authored offline, kept across sessions, re-installable as dates roll
# by), so they live in the user's home like backups do, not inside the repo. One JSON file
# per plan, the same schema tools/training_plan.py documents.
PLANS_DIR = Path.home() / "SommetPlans"

# Planned-move fallback: Movescount ActivityID by DEFAULT sport-mode name, for when the watch
# isn't connected to read its own CustomModes (the authoritative source - user-renamed modes
# resolve there). Values are the ones read off real watches in this project (Ambit3 Peak
# English defaults, Ambit3 Sport French defaults, 2026-09-02/03 CustomModes decodes).
PLANNED_MOVE_ACTIVITY_BY_MODE_NAME = {
    "running": 3, "course": 3, "run a route": 3, "trail running": 3,
    "cycling": 4, "cyclisme": 4, "mountain biking": 4,
    "pool swimming": 6, "natat. piscine": 6, "swimming": 6,
    "openwater swim": 83, "natat. eau libre": 83, "open water swimming": 83,
    "trekking": 11, "hiking": 11, "walking": 12,
    "indoor training": 95, "indoor training - cardio": 95, "entraîn. salle": 95,
    "randonnée": 96, "triathlon": 19, "transition": 1,
    "mountaineering": 10, "meditation": 10, "yoga hr": 10, "breathing": 10,
}
# Ember (fasting/food/coffee/water) log store - so the desktop can LOG, not just display
# (André, 2026-08-25: "on the desktop side we miss to add coffee, water etc"). One JSON file,
# the same file-backed pattern as LEGACY_SPORT_MODES_FILE. Phone<->desktop convergence (one
# shared store on the NAS) is a later step; this makes the desktop a real logging surface now.
EMBER_DIR = PLANS_DIR / "ember"
EMBER_FILE = EMBER_DIR / "log.json"
# Phone<->desktop convergence (André, 2026-08-25): the NAS holds one shared per-day store
# (ember-YYYY-MM-DD.json via sync.php); both this desktop and the phone PWA push+pull+merge it,
# deduping events by a stable `uid`. Sync target lives OUTSIDE the repo (holds the token) in
# ember/sync.json = {"url": "http://192.168.1.102/ember/sync.php", "token": "..."}; absent = no
# sync (local-only, unchanged). Coffee-family drink ids so a phone "drink" counts as a coffee
# here too - mirrors the phone's own COFFEE_IDS list.
EMBER_SYNC_FILE = EMBER_DIR / "sync.json"
EMBER_COFFEE_IDS = {"black_coffee", "espresso", "americano", "coffee_milk", "latte", "cappuccino"}

# GPS Track Pod (2026-08-12, "just blind, as experimental") - retrieved GPX tracks and
# diagnostic log bundles both land here, same "a real place in the user's home" reasoning as
# BACKUP_DIR/PLANS_DIR above. See tools/gps_track_pod.py's own module docstring for why this
# whole feature is marked experimental: built without a real device to test against.
# Legacy (Ambit1/2) sport modes (2026-08-23). This family's protocol has NO sport-mode read -
# not in this project, not in openambit, not in openambit2 (verified exhaustively: the driver
# struct has no read slot, sport_mode_serialize has serialize but no deserialize, and
# PMEM20_SPORT_MODE_START is referenced only by the write). So the watch cannot be the source
# of truth for these - the HOST has to hold the master copy, which is exactly how the real
# thing always worked: openambit pulled the authoritative set from the Movescount cloud
# (syncGET /userdevices/<serial>) and wrote it wholesale; openambit2, post-shutdown, swapped
# that cloud for a local ~/.openambit/sport_modes.json. Same architecture here, same "a real
# place in the user's home" reasoning as PLANS_DIR above: this file IS the user's sport modes,
# editable offline, pushed to the watch on demand.
LEGACY_SPORT_MODES_FILE = Path.home() / "SommetPlans" / "legacy_sport_modes.json"

GPSTRACKPOD_DIR = Path.home() / "SommetBackups" / "gpstrackpod"

# Suunto T6 (2026-08-14, "implement Suunto t6 ... only as experimental") - exported heart-rate
# logs (FIT + a JSON sample sidecar for the merge) land here; merged GPS+HR activities land in
# the sibling folder. Same built-blind, no-real-device-to-test-against reasoning as the GPS
# Track Pod above - see tools/suunto_t6.py's own module docstring.
SUUNTOT6_DIR = Path.home() / "SommetBackups" / "suuntot6"
SUUNTOX6HR_DIR = Path.home() / "SommetBackups" / "suuntox6hr"
LEGACYMERGE_DIR = Path.home() / "SommetBackups" / "legacy-merged"
# Persistent on-disk cache of decoded legacy route tracks (André 2026-08-29). The full route
# read is ~79s on macOS (data volume: ~13.5KB of track points at the ~90ms/report floor), and
# the in-memory read cache dies on reconnect/app restart. Keyed by the route region's head
# checksum (crc16 over info+points -> changes on any route edit), so a hit is correct; only a
# miss pays the full read. Survives restart AND replug, keeps full-track map previews.
ROUTE_CACHE_DIR = Path.home() / "SommetBackups" / "routecache"

# Live sleep-recording (Polar PMD PPI) state: the detached tools/polar_sleep.py process + its
# output file, so record/status and record/stop can find it. None = no recording in flight.
_SLEEP_REC = None

# Wahoo ELEMNT map job (tools/wahoo_maps.py setup / update, detached - a tile build can take an
# hour): {"kind", "proc", "progress" (the tool's progress JSON), "log", "started"}. One at a time.
_WAHOO_MAPS_JOB = None

# Confirmed live and fully unauthenticated, 2026-08-05 (docs/sgee_andre.md) - no AppKey/account
# needed, unlike the rest of that host's API surface.
GPS_ORBIT_URL = "https://devices.suunto-operations.com/devices/gpsorbit/binary"
# Real, 2026-08-10 (sgee_andre.md's "GLONASS on the Kailash"): the same service serves
# GLONASS ephemeris, equally unauthenticated, and SuuntoLink's own movescount.js downloads
# BOTH for the SGEE format. Suunto only ever WRITES it to three models because Devices.xml
# lists three - a hardcoded allowlist that forgot the Kailash, which has both a GLONASS
# receiver and its own GlonassSGEE region. We deliberately do not copy that pattern: the
# watch is asked whether it declares the region (see sgee.py's glonass_status()), so any
# device that supports it gets the data, including ones this project has never seen.
GLONASS_ORBIT_URL = "https://devices.suunto-operations.com/devices/glonassorbit/binary"

# Place search - real request, 2026-08-11 (André, for the POI and Kailash-home map pickers:
# "add a search on the map so the user can search for a place"). Nominatim, chosen and
# confirmed with him: it is the same OpenStreetMap data the app's own tiles come from, works
# worldwide, and needs no API key or account. IGN's own geocoder was considered and rejected
# for this - it is France-only by design, so a search box built on it would silently fail
# everywhere else.
#
# Deliberately here rather than in QML. Nominatim's usage policy requires an identifying
# User-Agent and at most one request per second, and both are things a single choke point can
# actually guarantee - a QML XMLHttpRequest per keystroke could not. The UI searches on Enter,
# not per keystroke, for the same reason.
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "Sommet/1.0 (open-source Suunto Ambit companion; place search)"
_NOMINATIM_LOCK = threading.Lock()
_NOMINATIM_LAST = [0.0]


def _serial_label(serial):
    """A stand-in for a watch serial in diagnostics: the same watch gets the same label for
    this run, and the serial itself never reaches the console (Codex review #22)."""
    if not serial:
        return "none"
    import hashlib  # noqa: PLC0415
    return "w-" + hashlib.sha256((_SERIAL_SALT + str(serial)).encode()).hexdigest()[:6]


_SERIAL_SALT = __import__("secrets").token_hex(8)


def _flag(body, key):
    """A write/confirm flag from a request body: only a real JSON true counts. bool() made
    the string "false" (or any non-empty value) a go-ahead to write (Codex review #13)."""
    return isinstance(body, dict) and body.get(key) is True


# ThreadingHTTPServer gives every incoming request its own thread, and the QML app fires
# several independent requests close together in real use (Home's device+weather refresh,
# a page's own onCompleted, a Backup/Firmware check) - each run_tool() call opens the watch's
# USB connection fresh in its own subprocess, and only one process can hold it at a time.
# Without this lock those threads race each other for the device and the loser sees a real,
# correctly-reported "none openable" error, even though nothing was actually wrong with the
# watch or the connection - confirmed live, 2026-08-07, see V3_CHANGELOG.md. write_nav.py's
# own retry (Link.open(), 5 tries/2s) only covers the reconnect-permission race, not two of
# this backend's own requests overlapping - that needs serializing here instead.

class _WatchLock:
    """WATCH_LOCK with a front of the queue (André, 2026-11-20: Sport modes and Settings waited
    behind the background reads that start when the watch is plugged in). A request the window
    marks as being for the page on screen (header X-Sommet-Foreground: 1) is let in before every
    waiting background request. A read already running is never interrupted."""

    def __init__(self):
        self._cond = threading.Condition()
        self._held = False
        self._waiting_fg = 0
        self._owner = None     # re-entrant per thread: a Bluetooth job holds it around the
        self._depth = 0        # tools it runs (with_watch_lock below), which take it again

    def acquire(self):
        me = threading.get_ident()
        fg = getattr(_REQUEST_CTX, "foreground", False)
        with self._cond:
            if self._held and self._owner == me:
                self._depth += 1
                return True
            if fg:
                self._waiting_fg += 1
            try:
                while self._held or (not fg and self._waiting_fg > 0):
                    self._cond.wait()
            finally:
                if fg:
                    self._waiting_fg -= 1
            self._held, self._owner, self._depth = True, me, 1
        return True

    def try_acquire(self):
        """Takes the lock only when it is free right now (or already this thread's)."""
        me = threading.get_ident()
        with self._cond:
            if self._held and self._owner == me:
                self._depth += 1
                return True
            if self._held or self._waiting_fg > 0:
                return False
            self._held, self._owner, self._depth = True, me, 1
            return True

    def release(self):
        with self._cond:
            self._depth -= 1
            if self._depth > 0:
                return
            self._held, self._owner = False, None
            self._cond.notify_all()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()
        return False


_REQUEST_CTX = threading.local()   # per request thread: .foreground
WATCH_LOCK = _WatchLock()
_BLE_LAST_BATTERY = [None]
_BLE_ROUTE_PROGRESS = [None]  # {stage, done, total (bytes)} while a route goes to the watch over Bluetooth
# The good answers of the last Bluetooth activities reads, for the requests right after them
# (_handle_activities_ble): {(known_count, mark_synced): {"at": time, "payload": answer}}, each
# kept BLE_ACTIVITIES_REUSE_S. One read at a time: a second request waits for the first.
_BLE_ACTIVITIES_LOCK = threading.Lock()
_BLE_ACTIVITIES_LAST = {}
BLE_ACTIVITIES_REUSE_S = 120
_BLE_MOVES_PROGRESS = [None]  # {done, total (bytes), moves} while new moves come in over Bluetooth   # the last battery the watch gave over Bluetooth (_handle_device_ble)
_STATIC_ANSWERS = {}   # catalogues that never change while the backend runs

# Per watch, the ExerciseLog index signature of its last full read, so a read with nothing new
# can skip the log (exercise_log.py --known-master). Kept across restarts: the first read after
# plugging the watch in is the one that was slow (13.5 s on the P5Q).
_LOG_SIG_FILE = Path.home() / "SommetBackups" / "watch-log-index.json"
_LOG_SIG_LOCK = threading.Lock()


def _log_signature(device, sig=None):
    """Read (sig=None) or store the last full read's index signature for `device`."""
    with _LOG_SIG_LOCK:
        try:
            sigs = json.loads(_LOG_SIG_FILE.read_text())
        except (OSError, ValueError):
            sigs = {}
        if sig is None:
            return sigs.get(str(device), "")
        sigs[str(device)] = sig
        try:
            _LOG_SIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            _LOG_SIG_FILE.write_text(json.dumps(sigs))
        except OSError:
            pass
        return sig
MAGENE_LOCK = threading.Lock()   # one BLE connection to the C406 at a time (see run_tool)

# --- USB keep-alive handle (Ambit1/2 "connecting/disconnecting" chime fix) -------------
# The Ambit1/2 re-presents on the USB bus every time the LAST open HID handle to it closes -
# Windows announces each of those with the device connect/disconnect chime. Every watch
# command in this backend is a short-lived subprocess (device_info.py, write_nav.py, the
# legacy CLI) that opens and closes its OWN handle, so the watch chimed on every single one -
# the Home page's ~10s heartbeat alone was enough to make it cycle endlessly (real, Windows
# Ambit2, 2026-09-05). Suunto Link never does this because it keeps one handle open the whole
# time; do the same here. We hold ONE idle "keep-alive" HID handle open to the connected
# watch so its handle count never drops to zero and it stays claimed on the bus, so the
# subprocess tools' own open/close cycles no longer make it re-present.
#
# Two things make this safe where Suunto Link's own hold is NOT (it blocks everyone else):
#  * hidapi opens shared (FILE_SHARE_READ|FILE_SHARE_WRITE on Windows), so this keep-alive
#    does not stop the subprocess tools from opening their own handles to the same watch.
#  * it does zero I/O - it never reads or writes, it only stays open - so it cannot interfere
#    with the request/response a tool is doing on its own handle (each HID handle has its own
#    input queue). Handles are reconciled to the set of watches actually on the bus each poll.
#
# One handle per PLUGGED watch, not just the selected one (2026-09-05, two watches at once):
# with an Ambit2 and an Ambit3 both connected, list_watches/hid_enumerate opens EVERY watch to
# read its product/serial strings on every /api/devices poll, so an UNSELECTED watch with no
# keep-alive still re-presented and chimed on each of those. Holding a handle for every watch
# on the bus keeps them all claimed. _KEEPALIVE maps a watch's USB serial -> its held handle.
_KEEPALIVE = {}                        # serial -> open hid handle, one per plugged watch
_KEEPALIVE_LOCK = threading.Lock()


def drop_keepalive_handles():
    """Close and forget every held keep-alive handle. Called by run_tool while it owns
    WATCH_LOCK, right before it spawns a watch tool: on a system where hidapi uses the LIBUSB
    backend (no /dev/hidraw node for the watch - e.g. usbhid isn't bound to it), an open CLAIMS
    the USB interface EXCLUSIVELY, so a keep-alive handle we're still holding makes the tool's
    own open fail with "open failed" - which surfaces to the user as "watch not connected" even
    though the watch is right there (André, 2026-09-12, hardware-seen). Dropping the handle here
    lets the tool claim the device; the next /api/devices poll's keepalive_sync re-acquires it
    (that re-open blocks on WATCH_LOCK until the tool is done, so it can't race the tool). On a
    hidraw-backend system two opens coexist fine and this is simply a harmless close/re-open.
    Best-effort: a keep-alive hiccup must never fail a real watch read. Caller MUST hold
    WATCH_LOCK so keepalive_sync can't re-open mid-tool."""
    with _KEEPALIVE_LOCK:
        for serial in list(_KEEPALIVE.keys()):
            try:
                _KEEPALIVE[serial].close()
            except Exception:  # noqa: BLE001 - closing a handle must never propagate
                pass
            _KEEPALIVE.pop(serial, None)

# --- Testing mode ---------------------------------------------------------------------
# Real request, 2026-08-11 (André): "add on feature on settings: testing mode, where it
# simulates that an ambit 3 is connected, so people can test it without the watch."
#
# When on, every endpoint that would touch USB answers from desktop/backend/demo_data
# instead. The CustomModes fixture is a GENUINE flash image lifted from a capture, so the
# real decoder, encoder and round-trip check all run exactly as they do against hardware -
# a hand-built blob would prove nothing and would drift from the format. See
# tools/gen_demo_data.py for what is scrubbed and why.
#
# Deliberately in-memory and off by default: it is a way to look around the app, not a
# state anyone should end up in without asking for it. Every reply it produces carries
# "demo": true so a UI can say so rather than quietly showing fiction.
DEMO_DIR = _BACKEND_DIR / "demo_data"
DEMO = {"enabled": False, "custommodes": None, "variant": "Emu"}

# Which devices Testing mode can pretend to be. Everything here is cross-linked from real
# data - the capability record comes from SuuntoLink's own module and the product name from
# its Devices.xml - so the list stays right as devices are added, rather than being a
# hand-kept copy. Dive computers are excluded: this app does not support them, and offering
# one would be pretending harder than the data allows.
DEMO_DEVICE_PREFIXES = ("Suunto Ambit", "Suunto Traverse", "Kailash")


# Testing mode: (firmware, hardware) per sample watch, from Suunto's own firmware file names
# (e.g. kaylash_Hoopoe-fw_2.0.5-72.1.0.zip); Ambit2 S / R from Suunto's update service
# (tools/firmware_check.py: Colibri-/Greentit-fw_2.0.16-75.3.19201, 2026-11-12).
DEMO_FIRMWARE = {
    "Emu": ("2.4.17", "70.2.17414"), "Finch": ("2.4.17", "70.2.17414"),
    "Ibisbill": ("2.4.17", "70.2.17414"), "Kaka": ("1.1.22", "72.1.0"),
    "Hoopoe": ("2.0.5", "72.1.0"), "Jabiru": ("2.0.22", "71.2.0"),
    # Traverse Alpha, its own entry: its own firmware file is Loon-fw_2.0.22-72.2.0 (the one
    # André's Alpha takes, assets/Firmware/traversealpha_Loon-fw_2.0.22-72.2.0.sfi), not the
    # Traverse's 71.2.0.
    "Loon": ("2.0.22", "72.2.0"),
    "Bluebird": ("2.5.7", "69.1.18948"), "Duck": ("2.0.16", "75.3.19201"),
    "Colibri": ("2.0.16", "75.3.19201"), "Greentit": ("2.0.16", "75.3.19201"),
}
# Testing mode: sample watches that number POI types in the Traverse's 48 (sample POIs are
# turned into that list). Each model its own entry, as ambit_format.TRAVERSE_NUMBERED_MODELS.
DEMO_TRAVERSE_POI_NUMBERED = {
    "Jabiru",   # Traverse: its 2.0.22 program's 48-type table (tracker ticket 02)
    "Loon",     # Traverse Alpha: its own firmware file holds the same table; its own picker in
                # the emulator showed the 48 (2026-11-12). Not yet seen on an Alpha.
}


def demo_ambit():
    """True when Testing mode is standing in for a WATCH.

    The simulated Garmin is not one: it is a mass-storage device, handled entirely on the Qt
    side by pointing GarminService at a folder tree. If these Ambit paths answered while the
    eTrex was selected, the app would show a watch and a Garmin plugged in at once - which
    cannot happen, and which was the whole reason the Qt side substitutes rather than adds.
    """
    return DEMO["enabled"] and DEMO["variant"] != "GarminEtrex"


# Testing mode stands in for a watch, but these requests would write to - or read the whole of -
# a REAL watch plugged in alongside the sample, despite Testing mode's promise that "nothing is
# written to a real one" (2026-10-22 audit: watch settings, POIs, routes, installs, restore,
# firmware flash all reached USB). Refused while it's on. The sport-mode edits that already
# work on the sample (/api/customodes/displays, /mode, /multisport) are not in this list.
DEMO_REFUSED_POSTS = {
    "/api/kailash/share",
    "/api/settings", "/api/pois", "/api/routes", "/api/time/sync",
    "/api/pois/remove", "/api/routes/remove",
    "/api/restore", "/api/backup", "/api/firmware/flash", "/api/sync/apply",
    "/api/apps/install", "/api/apps/logging", "/api/hrv/install",
    "/api/workout/install", "/api/trainingprogram/install",
    "/api/trainingprogram/sync-calendar", "/api/trainingprogram/planned-moves",
    "/api/customodes/rename", "/api/customodes/field", "/api/customodes/interval-timer",
    "/api/customodes/display-field",
    "/api/legacy/sport-modes/write", "/api/legacy/sport-modes/write-presets",
    "/api/watch/lend", "/api/swim-styles/restore", "/api/bryton/ee/update",
}
# Lending the watch to the local browser tools (2026-10-22, a Linux Mint user: the Workout
# Builder's "Install to Watch" always said "couldn't read the watch's sport modes"). This backend
# keeps an idle handle on every watch (_KEEPALIVE); with libusb-backed hidapi (Ubuntu/Mint's
# python3-hid) that claim is EXCLUSIVE, so a tool started by the Workout Builder, App Builder or
# Training Calendar - separate processes - couldn't open the watch while Sommet ran. Reproduced
# on André's Peak: custom_modes.py --json "open failed" after a GET /api/device, fine without it.
# POST /api/watch/lend takes WATCH_LOCK in a holder thread, drops the keep-alive handles and keeps
# the lock (so this backend touches no watch) until POST /api/watch/return or the time is up.
_WATCH_LENDS = {}                      # token -> threading.Event that ends the loan
_WATCH_LENDS_LOCK = threading.Lock()


def lend_watch(seconds):
    """Returns a token once the watch is free for another process, or None if it stayed busy."""
    import secrets
    ready, done = threading.Event(), threading.Event()

    def hold():
        with WATCH_LOCK:
            drop_keepalive_handles()
            ready.set()
            done.wait(seconds)

    threading.Thread(target=hold, name="watch-lend", daemon=True).start()
    if not ready.wait(60):
        done.set()          # if the holder gets the lock later, it lets go straight away
        return None
    token = secrets.token_hex(8)
    with _WATCH_LENDS_LOCK:
        _WATCH_LENDS[token] = done
    return token


def return_watch(token):
    with _WATCH_LENDS_LOCK:
        done = _WATCH_LENDS.pop(token, None)
    if done is not None:
        done.set()
    return done is not None


DEMO_REFUSED_MSG = ("Testing mode is on, so this wasn't sent to a watch - the sample watch can't "
                    "take it, and a real one is never touched. Turn Testing mode off in Settings "
                    "to use your own watch.")
# The browser tools (Workout Builder, App Builder, Training Calendar) borrow the watch to READ
# it too - opening the Install picker is a read - so "wasn't sent" would be wrong there.
DEMO_LEND_REFUSED_MSG = ("Testing mode is on, so this page can't use a watch - Sommet is showing "
                         "its sample watch, and a real one is never touched. Turn Testing mode "
                         "off in Settings to use your own watch.")


# A tool that found no watch fails with a Python traceback in stderr; say it plainly instead
# (2026-10-22 audit: the app showed "settings_write.py --json produced no parseable JSON").
# The raw fields stay in the reply for diagnosis.
_NO_WATCH_HINTS = ("no supported Suunto watch on the USB bus", "still not openable after")


def _friendly_watch_error(payload):
    text = " ".join(str(payload.get(k) or "") for k in ("error", "stderr", "raw_output"))
    if not any(h in text for h in _NO_WATCH_HINTS):
        return payload
    out = dict(payload)
    out["error"] = ("The watch isn't connected - plug it in with the cable, on its time screen, "
                    "and try again.")
    out["noWatch"] = True
    return out


def demo_custom_modes_path():
    """The demo region on disk, copied to a scratch file the first time it is needed so
    edits in Testing mode behave like edits on a watch - they persist for the session and
    are thrown away when the backend restarts."""
    import tempfile
    if DEMO["custommodes"] is None:
        src = DEMO_DIR / "custommodes.bin"
        fd, path = tempfile.mkstemp(prefix="sommet-demo-", suffix=".bin")
        with os.fdopen(fd, "wb") as out:
            out.write(src.read_bytes())
        DEMO["custommodes"] = path
    return DEMO["custommodes"]


def demo_json(name):
    with open(DEMO_DIR / name) as fh:
        return json.load(fh)

# Real, 2026-08-09 (App Slot picker's own catalog search) - loaded once and cached rather
# than shelled out to a subprocess per keystroke: this is a pure local-file lookup (no watch
# involved at all, doesn't need WATCH_LOCK), and the metadata file alone is 5MB - reparsing
# that JSON on every search request would make the picker feel sluggish for no reason.
# threading.Lock, not WATCH_LOCK: guards the lazy-load race between request threads, nothing
# to do with the watch.
_CATALOG_LOCK = threading.Lock()
_catalog_entries = None


def load_catalog_entries():
    global _catalog_entries
    with _CATALOG_LOCK:
        if _catalog_entries is None:
            with open(CATALOG_DIR / "catalog.json") as f:
                _catalog_entries = json.load(f)["entries"]
        return _catalog_entries


def search_catalog(query="", variant=None, category_id=None, limit=50):
    """Metadata-only search (name substring, optionally filtered to a real watch variant
    codename via compatibleVariants - see extract_apps_catalog.py's own module docstring
    for where that field comes from) - never touches catalog.bin, so this stays fast
    regardless of how large the binary blob is."""
    entries = load_catalog_entries()
    query = query.strip().lower()
    results = []
    for e in entries:
        if query and query not in e["name"].lower():
            continue
        if variant and variant not in e.get("compatibleVariants", []):
            continue
        if category_id is not None and e.get("categoryId") != category_id:
            continue
        results.append({k: v for k, v in e.items()
                         if k not in ("binaryOffset", "binaryLength")})
        if len(results) >= limit:
            break
    return results


def ambit3_delete_flags(info):
    """Marks what SuuntoLink lets the Sport Modes page delete on an Ambit3, Vertical or Traverse,
    in place on custom_modes.py's read (the Ambit1/2 read carries the same two fields): its
    ui/sport_mode_editor.js addSportMode greys the bin when the watch menu has one entry left or the
    mode has no entry of its own, and refuses a mode a multisport uses
    (TXT_SPORT_MODE_NOT_DELETABLE); a multisport may go unless it is the last entry. The delete is
    tools/sport_mode_manage.py --delete / --delete-multisport (/api/customodes/mode, /multisport),
    replayed byte for byte against SuuntoLink's capture removeandaddsportsmodeandmultisport."""
    entries = [m for m in info.get("sportModes") or [] if m.get("name")]
    last = len(entries) <= 1
    for mode in info.get("exerciseModes") or []:
        if last:
            reason = "the watch keeps at least one sport mode"
        elif mode.get("usedByMultisport"):
            reason = "a multisport uses this sport mode: delete that first"
        elif not mode.get("inWatchMenu"):
            reason = "this sport mode has no entry of its own in the watch menu"
        else:
            reason = ""
        mode["deletable"] = not reason
        mode["deleteReason"] = reason
    for entry in entries:
        if entry.get("isMultisport"):
            entry["deletable"] = not last
    return info


def catalog_entry_binary(rule_id):
    """The one real entry's own compiled bytecode, sliced straight out of catalog.bin by
    its real offset/length (extract_apps_catalog.py's own doing) - never loads the whole
    9.4MB blob into memory for a single install."""
    entries = load_catalog_entries()
    entry = next((e for e in entries if e["ruleId"] == rule_id), None)
    if entry is None:
        return None, None
    with open(CATALOG_DIR / "catalog.bin", "rb") as f:
        f.seek(entry["binaryOffset"])
        binary = f.read(entry["binaryLength"])
    return entry, binary


# The watch the user picked in the Home watch-switcher (its USB product_id), or None for
# "whichever is plugged". Set by POST /api/device/select, read by run_tool() which hands it to
# every tool via the AMBIT_PRODUCT_ID env var so all of them target the same one watch even
# when several Suunto watches share the USB bus (2026-08-16, porting the Android multi-watch
# picker; before this, every tool independently grabbed whichever product_id enumerated first,
# so two plugged watches raced and pages loaded inconsistently).
SELECTED_PRODUCT_ID = None
# ...and WHICH physical watch of that model (its USB serial), or None. Product id alone can't
# tell two Ambit3 Peaks apart (both 0x1b) - André, 2026-09-26, two Peaks plugged: "fix it".
# run_tool() hands it to every tool as AMBIT_SERIAL (write_nav.Link filters hid.enumerate by it).
SELECTED_SERIAL = None

# Real, 2026-08-22 (André's Ambit1, serial 1614984607001600): these product IDs speak the
# older, pre-SBEM PMEM 2.0 protocol - write_nav.py's own SBEM queries (settings 0x1100,
# memory map 0x0b21, POIs 0x0b24) come back empty on them, not an error, confirmed live. Only
# device identity/battery (0x0000/0x0306) are common to the whole family - /api/device and
# /api/devices already work for these unmodified. Settings/waypoints/training-logs route
# through tools/legacy_link.py instead - see that file and tools/vendor/ambit_legacy_cli/.
LEGACY_PRODUCT_IDS = {0x0010, 0x0019, 0x001A, 0x001D}  # Bluebird, Duck, Colibri, Greentit
# The watches that get direction pins on their routes: Ambit3 Peak / Sport / Run / Vertical and
# Traverse / Traverse Alpha (route waypoints of 54 bytes there; write_nav.py writes that layout).
AMBIT3_PIN_PRODUCT_IDS = {0x001B, 0x001C, 0x001E, 0x002C, 0x002B, 0x002D}
# The product id of each model as the Bluetooth hello names it (Peak, Sport, Run, Vertical,
# Traverse, Traverse Alpha): over Bluetooth there is no USB product id to read.
BLE_MODEL_PRODUCT_IDS = {"Emu": 0x001B, "Finch": 0x001C, "Ibisbill": 0x001E, "Kaka": 0x002C,
                         "Jabiru": 0x002B, "Loon": 0x002D}


def device_key():
    """A stable per-watch identity for tagging activities, so the desktop cache can keep
    several watches' histories side by side instead of one watch's index-N clobbering
    another's (André, 2026-08-26 - "can we interchange watches?"). The pinned product id
    (hex) distinguishes different models, which is the real fleet here (Ambit1/2/3/Traverse/
    Kailash); two watches of the SAME model would still share it - the serial would be the
    fully-unique key, a cheap future upgrade. "watch" when nothing is pinned."""
    return hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else "watch"


# Linux: a watch paired here gets this computer's identity afterwards, written into its pairing
# record (tools/ble_bond_fix.py, watch-protocol/09). Linux gives the watch no identity while
# pairing unless Bluetooth privacy is on, and turning privacy on switches the adapter off,
# dropping every other Bluetooth device. Until 0.2.67 Sommet did that, with a password prompt;
# André, 2026-11-25: "linking a watch should never affect the system", then "b" (the Settings
# switch, privacy kept on for good, stays as the fallback). ble_bond_fix.AfterPairing decides
# when; this file only feeds it the helper's status, the code box and the cable.
_PAIRING_FIX = [None]
_PAIRING_FIX_LOCK = threading.Lock()
PAIRING_FIX_FILE = Path.home() / ".config" / "Sommet" / "ble-pairing-fix.json"


def _ble_log(message):
    """One line in the Bluetooth daemon's log, stamped like the daemon's own lines."""
    try:
        with open(ble_bridge.bridge._log_path, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%m-%d %H:%M:%S')}   {message}\n")
    except OSError:
        pass


def _pairing_fix():
    """The one AfterPairing of this backend, or None off Linux (or if it could not load: the
    status poll and the code box must keep working whatever happens here)."""
    if not sys.platform.startswith("linux"):
        return None
    with _PAIRING_FIX_LOCK:
        if _PAIRING_FIX[0] is None:
            try:
                sys.path.insert(0, str(TOOLS_DIR))
                import ble_bond_fix                          # noqa: PLC0415
                _PAIRING_FIX[0] = ble_bond_fix.AfterPairing(PAIRING_FIX_FILE, _pairing_fix_run,
                                                            log=_ble_log)
            except Exception as exc:                         # noqa: BLE001 - said once, then off
                _ble_log(f"pairing fix: not available ({exc.__class__.__name__})")
                _PAIRING_FIX[0] = False
        return _PAIRING_FIX[0] or None


def _pairing_fix_run(address, serial, over_ble):
    """One try of tools/ble_bond_fix.py --write, from a thread of its own. Ahead of the
    background jobs waiting for the watch (the watch lock's front of the queue): the link may
    not last, and the pairing only holds once this is done."""
    _REQUEST_CTX.foreground = True
    if over_ble and not use_ble():
        return {"ok": False, "error": "the watch was no longer linked by Bluetooth"}
    if not over_ble and use_ble():
        return {"ok": False, "error": "the watch was no longer on the cable"}
    _code, out, _err = run_tool("ble_bond_fix.py", ["--json", "--address", address, "--write"],
                                timeout=240, serial=None if over_ble else serial,
                                timeout_msg="the watch did not answer in 4 minutes")
    return Handler._parse_last_json_line(None, out) or {"ok": False, "error": "no answer"}


def _pairing_fix_on_status(status):
    """From GET /api/ble/status: starts a try over Bluetooth when one is due."""
    fix = _pairing_fix()
    try:
        if fix is not None and fix.due_over_ble(status, USB_WATCH_PRESENT):
            threading.Thread(target=fix.try_now, args=(True,), daemon=True).start()
    except Exception as exc:                                 # noqa: BLE001 - never the poll
        _ble_log(f"pairing fix: skipped ({exc.__class__.__name__})")


def _pairing_fix_on_usb(watches):
    """From the cable's watch list: starts a try over the cable when that watch is plugged in."""
    fix = _pairing_fix()
    try:
        serial = fix.due_over_cable(watches) if fix is not None else None
        if serial:
            threading.Thread(target=fix.try_now, args=(False, serial), daemon=True).start()
    except Exception as exc:                                 # noqa: BLE001 - never the list
        _ble_log(f"pairing fix: skipped ({exc.__class__.__name__})")


# Which Bluetooth watch each list on screen was read from. The daemon links whichever watch
# calls next, so a list read from one watch must not drive a removal on another.
_BLE_LIST_FROM = {"pois": None, "routes": None}


def _ble_other_watch(kind):
    """An error text when the Bluetooth watch now linked is not the one `kind`'s list was read
    from, else None (also None when that list was never read over Bluetooth here)."""
    read_from, now = _BLE_LIST_FROM.get(kind), ble_device_key()
    if read_from and now and read_from != now:
        return (f"Another watch is connected now ({now}); this list was read from {read_from}. "
                "Open the list again, then remove.")
    return None


def ble_device_key():
    """The watch on the Bluetooth link, named the way the cable names it: the serial from its
    hello (8A153C5111000900 on the Peak), which is also the serial the Android app uses over
    Bluetooth. So a move read over Bluetooth lands on the same row as the same move read by
    cable, instead of a second "watch" in the list. device_key() when the hello had none."""
    info = ble_bridge.bridge.status().get("device_info") or {}
    return (info.get("serial") or "").strip() or device_key()


# ---- Per-connection read cache -----------------------------------------------------------
# Ambit1/2 flash reads over USB are slow on macOS (~30s for a 16KB region): Apple's IOHIDManager
# hands over each 64-byte input report ~100ms apart, vs ~1ms on Linux's libusb, and that pacing
# is the IOKit floor - not our code. libusb can't replace it on macOS (the kernel HID driver
# claims the device) and the linked hidapi is already the newest (0.15.0), so the transport can't
# be made faster. Instead we cache each slow watch read and reuse it, so the user pays the ~30s
# ONCE per connection rather than on every page navigation. Correctness: the cache belongs to the
# connected watch's identity (refreshed from /api/device, which the desktop polls) so a hot-swap
# never serves the previous watch's data; it is cleared on any watch-mutating write; and a
# ?force=1 query (the pages' manual Refresh) bypasses it. Linux stays fast either way.
_READ_CACHE = {}                       # tag -> last successful response payload
_READ_CACHE_DEVICE = None              # identity of the watch _READ_CACHE currently belongs to
_READ_CACHE_LOCK = threading.Lock()


# ---- Two-watch sync ("freefly") ---------------------------------------------------------
# Snapshot a watch's syncable state into a slot (A/B), diff two slots, and apply the diff to
# whichever watch is plugged in. Deliberately reuses the SAME per-category read/write the
# individual pages already use (settings_write.py today; add_poi/customodes as they are wired
# in) - no new watch-write mechanism is invented here, so a category is offered only once its
# own write path is hardware-proven. Only one watch connects at a time over the cable, so the
# flow is inherently sequential: snapshot A, swap the cable, snapshot B, preview, swap to the
# target, apply. The connected watch's real serial is re-checked before every write, so a plan
# built against watch B can never be applied to watch A by accident (SYNC_TARGET_MISMATCH).
# Kailash "countries visited" is NOT a category here: it is a firmware-computed 0x1200 query
# object with no writable region - see docs/explanation/kailash-history-write-probe.md.
_SYNC_SNAPSHOTS = {}                    # "A"/"B" -> snapshot dict (see _handle_sync_snapshot)
_SYNC_LOCK = threading.Lock()


def _sync_display_name(model):
    """Friendly product name for a device codename ("Emu" -> "Suunto Ambit 3 Peak",
    "Hoopoe" -> "Kailash"), reusing the same row_bridge table the Firmware card uses so the
    Sync page names a watch identically to Home. Falls back to the codename."""
    if not model:
        return "Watch"
    try:
        sys.path.insert(0, str(TOOLS_DIR))
        import row_bridge                                    # noqa: PLC0415
        row = row_bridge.load_rows().get("variants", {}).get(model, {})
        return row.get("productName") or model
    except Exception:                                        # noqa: BLE001 - name is cosmetic
        return model


def _backup_restore_contents(prefix):
    """(route names, POI count) an Ambit3-family backup's Restore puts back, read from the
    backup files the same way write_nav.py's restore reads them. POI count is None when the
    backup kept no POI list (Restore then keeps the watch's own); (None, None) if unreadable."""
    sys.path.insert(0, str(TOOLS_DIR))
    try:
        import write_nav                                     # noqa: PLC0415
        names = write_nav.backup_route_names(prefix)
        kind, pois = write_nav.backup_poi_list(prefix)
    except Exception:                                        # noqa: BLE001 - only a label
        return None, None
    count = (write_nav.poi_restore_count(pois) if kind == "reply"
             else len(pois) if kind == "list" else None)
    return names, count


def _restore_summary(info, ember):
    """The one line Restore shows: what went back on the watch (write_nav.py restore --json)."""
    parts = []
    if info:
        n = len(info.get("routes") or [])
        parts.append("no routes" if n == 0 else "1 route" if n == 1 else f"{n} routes")
        if info.get("poisFrom") == "backup":
            p = int(info.get("pois") or 0)
            parts.append("1 POI" if p == 1 else f"{p} POIs")
    text = ("Restored " + " and ".join(parts) + " from the backup.") if parts else ""
    if info and info.get("poisFrom") != "backup":
        text += " This backup has no POI list, so the watch kept its own POIs."
    if ember and not ember.get("error"):
        text += " Ember data restored too."
    return text.strip() or "Restored."


def _sync_summary(snap):
    """A slot summary without the heavy per-item dicts - identity plus per-category counts,
    for /api/sync/state and a plan's source/target headers."""
    cats = {}
    for name, cat in (snap.get("categories") or {}).items():
        cats[name] = {k: v for k, v in cat.items() if k != "items"}
    return {
        "slot": snap.get("slot"),
        "serial": snap.get("serial"),
        "model": snap.get("model"),
        "displayName": snap.get("displayName"),
        "fw_version": snap.get("fw_version"),
        "capturedAt": snap.get("capturedAt"),
        "fromBackup": snap.get("fromBackup"),
        "categories": cats,
    }


def _sync_choice_text(meta, value):
    """Human label for a setting value - the enum's own choice text when the field is an enum,
    else the raw value as-is. `meta` is one snapshot settings item (with its `choices`)."""
    for pair in (meta or {}).get("choices") or []:
        if pair and pair[0] == value:
            return pair[1]
    if (meta or {}).get("kind") == "bool":
        return "On" if value else "Off"
    return str(value)


def _sync_setting_label(key):
    """A readable label for a setting key ("backlight_mode" -> "Backlight mode")."""
    return key.replace("_", " ").capitalize()


def _sync_diff_settings(src, tgt):
    """Changes that would make TARGET's settings match SOURCE. Only a writable key present on
    both watches whose value differs becomes a change; a key the target cannot write (or does
    not have) is reported in `skipped` with the reason. Settings is a scalar set, so "mirror"
    and "merge" collapse to the same operation - there is no union of a single-valued field."""
    s_items = ((src.get("categories") or {}).get("settings") or {}).get("items") or {}
    t_items = ((tgt.get("categories") or {}).get("settings") or {}).get("items") or {}
    changes, skipped = [], []
    for key, s in s_items.items():
        t = t_items.get(key)
        if t is None:
            skipped.append({"key": key, "reason": "target watch has no such setting"})
            continue
        if s.get("value") == t.get("value"):
            continue
        if not t.get("writable"):
            skipped.append({"key": key, "reason": "read-only on target"})
            continue
        changes.append({
            "key": key,
            "label": _sync_setting_label(key),
            "from": t.get("value"),
            "to": s.get("value"),
            "fromText": _sync_choice_text(s, t.get("value")),
            "toText": _sync_choice_text(s, s.get("value")),
        })
    return changes, skipped


# --- POIs: an item-list category ----------------------------------------------------------
# The Ambit3/Traverse POI read comes back as write_nav.py's own printed text (server.py's
# _handle_pois_read keeps it raw on purpose - the field names come from the real SuuntoLink
# descriptor, decoded live), so the WayPoint records are parsed out of it here. \bName avoids
# matching the "Name" inside "RouteName"; a record with a non-empty RouteName is a route
# turn-point, not a standalone POI, so it is skipped - the same split /api/nav and the app use.
# Fields are emitted in a fixed order (Name, RouteName, ..., Type, ..., Location.Latitude,
# .Longitude), so the non-greedy spans stay within one record.
_POI_RE = re.compile(
    r"\bName='([^']*)'\s+RouteName='([^']*)'.*?\bType=(\d+).*?"
    r"Location\.Latitude=(-?\d+)\s+Location\.Longitude=(-?\d+)(?:[ \t]+Altitude=(-?\d+))?", re.S)


def _sync_parse_pois(raw):
    """Standalone POIs as [{name, type, lat, lon}] from write_nav.py's `pois` text output."""
    pois = []
    for m in _POI_RE.finditer(raw or ""):
        name, route_name, typ, lat, lon, altitude = m.groups()
        if route_name:            # a route turn-point, not a standalone POI
            continue
        poi = {"name": name, "type": int(typ), "lat": int(lat) / 1e7, "lon": int(lon) / 1e7}
        if altitude is not None:  # a Traverse POI carries an altitude (metres, 30000 = none)
            poi["altitude"] = int(altitude)
        pois.append(poi)
    return pois


def _sync_poi_key(poi):
    """A POI's identity for diffing: name plus coordinates rounded to ~1 m. Two POIs match only
    when both name and position line up, so a renamed or moved POI reads as a new one rather
    than being silently merged onto a different place."""
    return (str(poi.get("name", "")).strip().lower(),
            round(float(poi.get("lat", 0.0)), 5), round(float(poi.get("lon", 0.0)), 5))


def _sync_diff_pois(src, tgt):
    """POIs on the source the target lacks (by identity) - the add-missing set. POIs are an item
    list, so this is a union: two-way merge and mirror both add what's missing, and neither
    deletes (the watch's POI writer only ever appends). Returns (changes, skipped)."""
    s_items = ((src.get("categories") or {}).get("pois") or {}).get("items") or []
    t_items = ((tgt.get("categories") or {}).get("pois") or {}).get("items") or []
    have = {_sync_poi_key(p) for p in t_items}
    # The POI type is a number in the SOURCE watch's own list. An Ambit3 and a Traverse number
    # their types differently (2 is "Camp" on one, "Car" on the other), so the type is carried
    # over by its icon (tools/ambit_format.py waypoint_type_between).
    sys.path.insert(0, str(TOOLS_DIR))
    import ambit_format                                      # noqa: PLC0415
    changes = []
    for p in s_items:
        if _sync_poi_key(p) in have:
            continue
        changes.append({
            "key": "poi:" + "|".join(str(x) for x in _sync_poi_key(p)),
            "label": p.get("name") or "(unnamed POI)",
            "poi": {"name": p.get("name"), "lat": p.get("lat"), "lon": p.get("lon"),
                    "type": ambit_format.waypoint_type_between(
                        p.get("type", 0), src.get("model"), tgt.get("model")),
                    **({"altitude": p["altitude"]} if "altitude" in p else {}),
                    # An Ambit1/2 POI's stored time, kept when it goes onto another one.
                    **({"ctime": p["ctime"]} if "ctime" in p else {})},
            "from": None, "to": p.get("name"),
            "fromText": "—",  # em dash: not present on the target
            "toText": "%.5f, %.5f" % (float(p.get("lat", 0.0)), float(p.get("lon", 0.0))),
        })
    return changes, []


# --- Routes: an item-list category (add-missing; the route writer preserves existing) -----
def _sync_diff_routes(src, tgt):
    """Routes on the source the target lacks, by name (case-insensitive). An item list, so this
    is a union: two-way merge and mirror both add what's missing, and neither deletes (the route
    writer reads the existing routes and keeps them - the 2026-08-11 fix). Returns (changes,[])."""
    s_items = ((src.get("categories") or {}).get("routes") or {}).get("items") or []
    t_items = ((tgt.get("categories") or {}).get("routes") or {}).get("items") or []
    have = {str(r.get("name", "")).strip().lower() for r in t_items}
    changes = []
    for r in s_items:
        if str(r.get("name", "")).strip().lower() in have:
            continue
        changes.append({
            "key": "route:" + str(r.get("name", "")).strip().lower(),
            "label": r.get("name") or "(unnamed route)",
            "route": {"name": r.get("name"), "gpx": r.get("gpx")},
            "from": None, "to": r.get("name"),
            "fromText": "—",
            "toText": "%d points" % (r.get("pointCount") or 0),
        })
    return changes, []


# --- Sport modes: a whole-region MIRROR (not an item list) --------------------------------
# Ambit3/Traverse sport modes live in the CustomModes flash region (cross-linked to Apps). A
# merged region can't be re-encoded safely, so sport modes are mirrored whole: the target's
# region becomes byte-identical to the source's (proven, reversible - sync_write_sportmodes.py
# backs the target up and verifies the readback). Only meaningful between the SAME model - the
# byte layout is model-specific - and only in mirror mode; "two-way merge" has no meaning for a
# whole region and is skipped with a note. The heavy region bytes live under "items" so
# _sync_summary strips them from every /state and /plan response.
def _sync_diff_sportmodes(src, tgt, mode):
    s = (src.get("categories") or {}).get("sportModes") or {}
    t = (tgt.get("categories") or {}).get("sportModes") or {}
    if not s.get("supported") or not t.get("supported"):
        return [], []
    if src.get("model") != tgt.get("model"):
        return [], [{"key": "sportModes",
                     "reason": "different watch models - sport modes can't be mirrored"}]
    if mode == "merge":
        return [], [{"key": "sportModes",
                     "reason": "sport modes can only be mirrored, not merged"}]
    # Compare the content signature (a hash over each region's USED extent), NOT the full
    # padded region base64 - the bytes past the used data are undefined and differ between
    # watches even when the sport modes are identical, which produced a false "differs".
    if s.get("signature") and s.get("signature") == t.get("signature"):
        return [], []
    return [{
        "key": "sportModes:mirror",
        "label": "All sport modes (screens, sports & data fields)",
        "from": t.get("count"), "to": s.get("count"),
        "fromText": "the watch's current %d sport modes" % (t.get("count") or 0),
        "toText": "the base's %d sport modes" % (s.get("count") or 0),
    }], []


def _swim_styles_of(snap):
    """The swim styles a snapshot (or backup -sync.json) carries: [{id, style, vectors}]."""
    cat = (snap.get("categories") or {}).get("swimStyles") or {}
    return ((cat.get("items") or {}).get("styles") or []) if cat.get("supported") else []


def _sync_diff_swimstyles(src, tgt):
    """One change per stroke whose learned numbers differ. Allowed across models (they are the
    swimmer's calibration, not hardware): swim_styles.py itself refuses a watch whose records
    don't have the same shape. A stroke the base never learned isn't copied over one the target
    did learn - copying "not taught" would only erase the target's teaching."""
    s, t = _swim_styles_of(src), _swim_styles_of(tgt)
    if not s or not t:
        return [], []
    tgt_by_id = {r.get("id"): r for r in t}
    changes, skipped = [], []
    for r in s:
        cur = tgt_by_id.get(r.get("id"))
        name = r.get("style") or "Style %s" % r.get("id")
        if cur is None:
            skipped.append({"key": "swim:%s" % r.get("id"),
                            "reason": "%s is not on the target watch" % name})
            continue
        if cur.get("vectors") == r.get("vectors"):
            continue
        if not any(r.get("vectors") or []):
            continue
        changes.append({
            "key": "swim:%s" % r.get("id"), "label": "Swim style: %s" % name,
            "from": cur.get("vectors"), "to": r.get("vectors"), "style": r,
            "fromText": "taught" if any(cur.get("vectors") or []) else "not taught",
            "toText": "the base's %s" % name.lower(),
        })
    return changes, skipped


def _read_cache_device_identity(info):
    """A stable identity for the connected watch from a device_info dict: its serial if it
    reports one, else model/product id. When this changes, the cache is dropped."""
    if not info:
        return None
    pid = info.get("product_id")
    return info.get("serial") or info.get("model") or (hex(pid) if pid is not None else None)


def read_cache_note_device(info):
    """Point the cache at the currently-connected watch, dropping it if the watch changed.
    Called from /api/device (polled by the desktop), so a hot-swap invalidates within one poll."""
    global _READ_CACHE_DEVICE
    ident = _read_cache_device_identity(info)
    if ident is None:
        return
    with _READ_CACHE_LOCK:
        if ident != _READ_CACHE_DEVICE:
            _READ_CACHE.clear()
            _READ_CACHE_DEVICE = ident


def read_cache_get(tag):
    with _READ_CACHE_LOCK:
        return _READ_CACHE.get(tag)


def read_cache_put(tag, payload):
    with _READ_CACHE_LOCK:
        _READ_CACHE[tag] = payload


def read_cache_clear():
    """Drop the cached reads (keeps the device identity - same watch, just stale data now)."""
    with _READ_CACHE_LOCK:
        _READ_CACHE.clear()


def _open_hid_path(hid, path):
    """Open one HID device by path, across both `hid` packagings this project supports (see
    tools/write_nav.open_hid for the same two-API dance)."""
    if hasattr(hid, "Device"):
        return hid.Device(path=path)
    dev = hid.device()
    dev.open_path(path)
    return dev


def keepalive_sync():
    """Hold one idle HID handle open to EVERY Suunto watch currently on the bus, so none of them
    re-present (and chime) when a tool - or hid_enumerate itself, which opens each watch to read
    its strings - opens and closes its own handle. See _KEEPALIVE's comment. Reconciles each
    call: opens a handle for any newly-plugged watch, closes the one held for any that's gone.
    Keyed on USB serial. Best-effort: a failure here only means the chime isn't suppressed,
    never that a request fails.

    LOCK ORDER (critical): the WHOLE body runs under WATCH_LOCK, and _KEEPALIVE_LOCK is taken
    NESTED inside it - always WATCH_LOCK -> _KEEPALIVE_LOCK, the SAME order run_tool uses when it
    calls drop_keepalive_handles(). The earlier version took _KEEPALIVE_LOCK first and then
    WATCH_LOCK per-open, the opposite order, which deadlocked against a tool run that overlapped a
    device poll (André, 2026-09-13: a Copy froze for minutes - one thread held WATCH_LOCK waiting
    for _KEEPALIVE_LOCK while this one held _KEEPALIVE_LOCK waiting for WATCH_LOCK). Callers never
    hold WATCH_LOCK when calling this (both call sites are in _handle_device after run_tool has
    already released it), so taking it here can't re-enter.

    Not on a Mac (GitHub #28, 2026-12-16): the Mac user's logs show the helper crashing
    (signal 5, once 11) seconds after each watch pick, five times, until the app gave up. This
    handle is the only USB handle the helper process itself holds; it is closed and re-opened
    around every tool, every Home poll, inside Apple's USB framework in this process. It exists
    for the Windows connect chime, so a Mac goes without it (test_keepalive_macos.py)."""
    if sys.platform == "darwin":
        return
    try:
        import hid  # only imported once a watch has actually been seen
    except Exception:  # noqa: BLE001
        return
    SUUNTO_VENDOR_ID = 0x1493
    with WATCH_LOCK:
        present = {}  # serial -> path, for every watch on the bus right now
        try:
            for entry in hid.enumerate(SUUNTO_VENDOR_ID, 0):
                serial = entry.get("serial_number")
                if serial and serial not in present:
                    present[serial] = entry.get("path")
        except Exception:  # noqa: BLE001 - enumeration hiccup; try again next poll
            return
        with _KEEPALIVE_LOCK:
            for serial in list(_KEEPALIVE.keys()):        # let go of watches no longer plugged
                if serial not in present:
                    try:
                        _KEEPALIVE[serial].close()
                    except Exception:  # noqa: BLE001 - closing a stale handle must never propagate
                        pass
                    _KEEPALIVE.pop(serial, None)
            for serial, path in present.items():          # claim watches we're not already holding
                if serial in _KEEPALIVE or not path:
                    continue
                try:
                    _KEEPALIVE[serial] = _open_hid_path(hid, path)
                except Exception:  # noqa: BLE001 - keep-alive is comfort, never critical
                    pass


def selected_is_legacy():
    """True when the pinned watch (or, with none pinned, whichever is plugged) is an
    Ambit1/2. Falls back to a real device_info.py query when nothing is pinned - cheap (one
    0x0000/0x0306 round trip, already needed for /api/device) and correct even with the
    default "whichever is plugged" selection, unlike guessing from SELECTED_PRODUCT_ID alone."""
    if SELECTED_PRODUCT_ID is not None:
        return SELECTED_PRODUCT_ID in LEGACY_PRODUCT_IDS
    code, out, err = run_tool("device_info.py", ["--json"])
    info = None
    try:
        info = json.loads(out.strip().splitlines()[-1]) if out.strip() else None
    except Exception:  # noqa: BLE001 - not parseable means "don't know", not legacy
        info = None
    return bool(info) and info.get("model") in ("Bluebird", "Duck", "Colibri", "Greentit")


LEGACY_VARIANT_BY_PID = {0x0010: "Bluebird", 0x0019: "Duck", 0x001A: "Colibri", 0x001D: "Greentit"}


def selected_legacy_variant():
    """The pinned (or plugged) Ambit1/2's codename, which picks its sport-mode record format and
    the settings SuuntoLink gives a new mode on it; None when it is not one of the four."""
    if SELECTED_PRODUCT_ID is not None:
        return LEGACY_VARIANT_BY_PID.get(SELECTED_PRODUCT_ID)
    code, out, err = run_tool("device_info.py", ["--json"])
    try:
        info = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
    except Exception:  # noqa: BLE001 - not parseable means "don't know"
        info = {}
    model = (info or {}).get("model")
    return model if model in LEGACY_VARIANT_BY_PID.values() else None


# Kailash (Hoopoe). Its product id is the one this project had to add a fallback bucket for
# ([[sommet_kailash_usb_crash_root_cause]]); named here so backup can dispatch on it the
# same way selected_is_legacy() does for Ambit1/2.
KAILASH_PRODUCT_IDS = {0x002A}


def selected_is_kailash():
    """True when the pinned watch (or, with none pinned, whichever is plugged) is a Kailash.
    Same shape and same fallback as selected_is_legacy() above - one cheap device_info.py
    round trip when nothing is pinned, rather than guessing from SELECTED_PRODUCT_ID alone."""
    if SELECTED_PRODUCT_ID is not None:
        return SELECTED_PRODUCT_ID in KAILASH_PRODUCT_IDS
    code, out, err = run_tool("device_info.py", ["--json"])
    try:
        info = json.loads(out.strip().splitlines()[-1]) if out.strip() else None
    except Exception:  # noqa: BLE001 - not parseable means "don't know", not Kailash
        info = None
    return bool(info) and info.get("model") == "Hoopoe"


def kailash_steps_reply(info, pc_today):
    """tools/kailash_steps.py's result -> the /api/watch/steps shape: {"ok", "days": [today]}.
    Today's count is dated by the watch's own clock; a clock more than a day away from the PC's
    (a Kailash that has not had a GPS fix since its battery ran out reads 2015) is refused
    rather than stored under a wrong day."""
    if not info.get("ok"):
        return {"ok": False, "error": info.get("error") or "the Kailash step read failed"}
    today = info.get("today") or {}
    try:
        watch_day = datetime.strptime(str(today.get("date"))[:10], "%Y-%m-%d").date()
    except ValueError:
        return {"ok": False, "error": "the Kailash sent no date with today's steps"}
    if abs((watch_day - pc_today).days) > 1:
        return {"ok": False, "error": "the Kailash's clock is not set (it reads "
                f"{watch_day.isoformat()}); its steps are read once it has the right date"}
    if today.get("steps") is None:
        return {"ok": True, "days": []}
    return {"ok": True, "days": [{"date": watch_day.isoformat(), "steps": int(today["steps"]),
                                  "today": True}]}


def linked_is_kailash():
    """True when the watch these requests go to is a Kailash: the Bluetooth one while the link
    is in use (its hello names the model), else the cable's (selected_is_kailash)."""
    if use_ble():
        return (ble_bridge.bridge.status().get("device_info") or {}).get("model") == "Hoopoe"
    return selected_is_kailash()


# A Kailash has no training plans: its memory map declares no TrainingProgram region
# (DeviceCapabilities.qml, 2026-08-27), and on 2026-11-26 André's Kailash refused the App Zone
# read and the card write over Bluetooth that the automatic plan sync sent it.
KAILASH_NO_PLANS = "The Kailash has no training plans, so nothing was sent to it."


# Is a Suunto watch on USB right now? Updated by every enumeration (/api/devices, the stale-pin
# heal) - the app polls /api/devices, so it stays fresh without an extra USB round trip here.
USB_WATCH_PRESENT = False


def use_ble():
    """Talk to the watch over Bluetooth? Only when a BLE watch is connected AND no watch is on
    the cable - the cable wins (André, 2026-09-26: a Peak on USB read "no watch" for 30 s while
    the Bluetooth-paired one dropped in and out, because every endpoint preferred BLE)."""
    return bool(ble_bridge.bridge.status().get("handshake_done")) and not USB_WATCH_PRESENT


def _log_pin(why):
    """One stderr line per change of the pinned watch - two same-model watches make a silent
    re-pin easy to miss and costly (a write lands on the other Peak)."""
    print(f"[pin] {why}: product={SELECTED_PRODUCT_ID} watch={_serial_label(SELECTED_SERIAL)}",
          file=sys.stderr, flush=True)


def autopin_if_needed():
    """Pin whichever Suunto watch is actually on the bus, when nothing has pinned one yet.

    Without this the backend is only correct while the desktop app is driving it. Every tool
    falls back to the Ambit3 Peak when no AMBIT_PRODUCT_ID is set - so with an Ambit1 plugged
    in and nothing pinned, /api/device answers "no Ambit3 Peak (Emu) on the USB bus" and every
    page built on it comes up empty. André, 2026-08-27: "ambit 1 doesn't show settings on
    desktop... i believe that was ok" - it was, and what changed was that the backend had been
    restarted underneath a running app, losing the pin it had been given.

    The app's own DeviceService re-pins when it next polls /api/devices, so this is not a
    replacement for that - it just means the API is right on its own, immediately, rather than
    only after a client happens to correct it.

    Silent and best-effort: a failure here leaves the pin unset, which is exactly where it was.
    """
    global SELECTED_PRODUCT_ID, SELECTED_SERIAL
    if SELECTED_PRODUCT_ID is not None:
        return
    try:
        proc = subprocess.run([PYTHON, str(TOOLS_DIR / "list_watches.py")],
                              capture_output=True, text=True, timeout=60)
        watches = json.loads(proc.stdout.strip().splitlines()[-1]).get("watches") or []
        global USB_WATCH_PRESENT
        USB_WATCH_PRESENT = bool(watches)
        # Re-check: list_watches takes ~1s, and a /api/device/select (the app's pin) can land
        # meanwhile - several request threads race in here at startup. Only fill an EMPTY pin,
        # never overwrite a real choice (seen live: select 1A00, then autopins after it).
        if watches and SELECTED_PRODUCT_ID is None:
            # Deterministic: USB enumeration order isn't stable, so "the first one" could be
            # either of two same-model watches from one call to the next. Lowest serial wins -
            # the app's own fallback pin (DeviceService) uses the same rule, so they agree.
            w = sorted(watches, key=lambda x: (x.get("serial") or ""))[0]
            SELECTED_PRODUCT_ID = int(w["productId"])
            SELECTED_SERIAL = w.get("serial") or None
            _log_pin("autopin")
    except Exception:  # noqa: BLE001 - never let auto-pinning break the call it precedes
        pass


# Ambit3 tools that also run over Bluetooth (🟣79, 2026-10-27): with the watch on Bluetooth and
# not on the cable, run_tool() gives them AMBIT_TRANSPORT=ble and write_nav.Link talks to the
# Bluetooth daemon instead of USB (refusing any watch other than the pinned one). Sport modes,
# Apps and guided workouts: the same region reads and send_plan() writes the plan sync and the
# route/POI writes already do over Bluetooth. Never firmware, never the Ambit1/2 tools.
BLE_LINK_TOOLS = {
    "custom_modes.py", "sport_mode_manage.py", "custom_modes_rename_test.py",
    "custom_modes_field_write_test.py", "interval_timer.py",
    "custom_modes_display_field_write_test.py", "custom_modes_edit.py",
    "apps.py", "app_logging.py", "guided_workout.py", "workout_install.py", "training_plan.py",
    "ble_bond_fix.py",
}


# The tools that reach a device through the system's Bluetooth (BlueZ) themselves, besides
# every magene_*.py. The watch tools are not here: they go through the Bluetooth daemon.
BLUEZ_TOOLS = frozenset({"bryton_ble.py", "hrv_strap.py", "smart_sensor.py", "wahoo_ble_files.py",
                         "wahoo_pages.py", "wahoo_profile.py", "wahoo_settings.py"})


def run_tool(script, args, timeout=180, stdin=None, product_id=None, serial=None,
             timeout_msg=None):
    """Runs one of tools/*.py exactly as a person at a terminal would. Returns
    (returncode, stdout, stderr); never raises for a nonzero exit, the caller decides what
    that means for the specific tool. Serialized across all callers via WATCH_LOCK - see its
    own comment for why. `stdin`, when given, is a string fed to the tool's stdin.

    `product_id` (optional, 2026-09-04): pin THIS call to a specific watch on the bus without
    touching the global SELECTED_PRODUCT_ID. Used to read a second connected watch (e.g. a Peak
    and a Sport plugged at once) without changing which watch the rest of the UI is pinned to.
    When None, behaves exactly as before (uses the global pin).

    `serial` (optional, 2026-09-04): pin THIS call to one physical watch by its USB serial, so
    two watches of the SAME model (two Ambit3 Peaks) can be driven individually - product_id
    alone can't tell them apart. Passed to the tool as AMBIT_SERIAL; None means don't filter by
    serial."""
    # A tool that talks to the system's Bluetooth: not started while that service answers
    # nothing. Each would wait out its own timeout (the Magene read: 90 s, asked again every
    # 90 s by Home) and add one more unanswered request to a stuck service.
    if (script.startswith("magene_") or script in BLUEZ_TOOLS) and ble_bridge.bluetooth_silent():
        hint = ble_bridge.silent_hint()
        return 1, json.dumps({"ok": False, "error": hint, "bluetooth_silent": True}), hint
    if script != "list_watches.py" and product_id is None and serial is None:
        autopin_if_needed()
    effective_pid = product_id if product_id is not None else SELECTED_PRODUCT_ID
    # The pinned serial applies only to a plain pinned call; an explicit product_id without a
    # serial means "that model, whichever one" (don't narrow it to the pinned watch's serial).
    if serial is None and product_id is None:
        serial = SELECTED_SERIAL
    env = os.environ.copy()
    if effective_pid is not None:
        env["AMBIT_PRODUCT_ID"] = hex(effective_pid)
    else:
        env.pop("AMBIT_PRODUCT_ID", None)
    if serial:
        env["AMBIT_SERIAL"] = serial
    else:
        env.pop("AMBIT_SERIAL", None)
    env.pop("AMBIT_TRANSPORT", None)
    over_ble = script in BLE_LINK_TOOLS and use_ble()
    if over_ble:
        env["AMBIT_TRANSPORT"] = "ble"
        # Pin to the watch on the Bluetooth link: its hello's serial, so Link refuses any other.
        hello = (ble_bridge.bridge.status().get("device_info") or {})
        if hello.get("serial"):
            env["AMBIT_SERIAL"] = hello["serial"]
    # WATCH_LOCK serialises access to the watch's USB HID bus. The MTP tools (Edge/Karoo import
    # and FIT decoding) don't touch that bus at all - they read the phone/gvfs filesystem - so
    # holding the watch lock across a multi-minute ride pull needlessly blocked every watch poll
    # behind it, which surfaced as "server didn't reply" with several devices plugged (André,
    # 2026-09-04). Run those tools WITHOUT the watch lock so watch traffic keeps flowing.
    NO_WATCH_LOCK = {"mtp_import.py", "fit_decode.py", "magene_import.py", "bt_bonds.py", "bryton_ble.py",
                     "bryton_profile.py", "bryton_from_intervals.py", "bryton_workout.py",
                     "bryton_info.py", "bryton_track.py", "bryton_ee.py", "intervals_athlete.py",
                     "magene_device.py", "magene_route.py", "magene_workout.py",
                     "magene_pages.py", "bryton_grid.py", "bryton_backup.py", "intervals_events.py",
                     "route_library.py", "bryton_tracks.py", "wahoo_pages.py",
                     "wahoo_settings.py", "wahoo_profile.py", "wahoo_routes.py",
                     "wahoo_ble_files.py", "wahoo_workout.py", "wahoo_maps.py",
                     "edge500_profile.py", "edge500_course.py", "edge500_workout.py"}
    lock = WATCH_LOCK if script not in NO_WATCH_LOCK else None
    # The Magene tools each open a BLE connection to the one C406; the server is threaded, so
    # the Home status read, the profile dialog and a route/workout send could otherwise race.
    # Two concurrent connects left a ghost link in the laptop's Broadcom controller (2026-09-25,
    # dmesg "ACL packet for unknown connection handle") and the C406 went silent - serialize them.
    if script.startswith("magene_"):
        lock = MAGENE_LOCK
    if lock is not None:
        lock.acquire()
    if lock is WATCH_LOCK:
        # Now that we own the bus, let go of any keep-alive handle so this tool can open the
        # watch - critical on a libusb-backend host where a held handle claims the interface
        # exclusively (see drop_keepalive_handles). Safe under the lock: keepalive_sync's
        # re-open blocks on WATCH_LOCK until we release, so it can't re-grab mid-tool.
        drop_keepalive_handles()
    try:
        # In a normal checkout PYTHON is the real interpreter, so it runs tools/<script>
        # directly. In the frozen download PYTHON is this same helper's own executable (there
        # is no separate python), so it can't run a .py file - instead it re-invokes itself
        # with a "--tool" sentinel (frozen_entry.py) that runpy-runs the requested script.
        cmd = ([PYTHON, "--tool", str(TOOLS_DIR / script), *args] if FROZEN
               else [PYTHON, str(TOOLS_DIR / script), *args])
        if over_ble:
            ble_bridge.bridge.set_dry_run(False)   # the tool's own --write decides what is sent
        try:
            proc = subprocess.run(
                cmd, cwd=TOOLS_DIR, capture_output=True, text=True, timeout=timeout, env=env,
                input=stdin)
        except subprocess.TimeoutExpired:
            # Returned, not raised (#27, 2026-12-03): no handler caught it, so the request died
            # without a reply and the app said "Sommet's watch helper isn't running - close
            # Sommet and open it again" while the helper was fine (an Ambit 3 Sport's first
            # move download ran past 180 s). Exit code 124, like timeout(1).
            # `timeout_msg`: the caller's own sentence (the moves read names the watch and the
            # cable). Otherwise a plain one that fits any device, with the real limit.
            if timeout_msg:
                msg = timeout_msg
            elif timeout < 90:
                msg = f"No answer within {timeout:g} seconds. Check the device is connected and try again."
            else:
                msg = (f"No answer within {round(timeout / 60)} minutes. Check the device is "
                       "connected and try again.")
            return 124, json.dumps({"ok": False, "error": msg, "timed_out": True}), msg
        return proc.returncode, proc.stdout, proc.stderr
    finally:
        if over_ble:
            try:
                ble_bridge.bridge.set_dry_run(True)
            except Exception:  # noqa: BLE001 - best effort back to the safe default
                pass
        if lock is not None:
            lock.release()


_SCALE_LISTENER = None


def scale_listener():
    """The one local-scale listener (tools/scale_service.py), created on first use."""
    global _SCALE_LISTENER
    if _SCALE_LISTENER is None:
        sys.path.insert(0, str(TOOLS_DIR))
        import scale_service                                   # noqa: PLC0415
        _SCALE_LISTENER = scale_service.ScaleListener()
    return _SCALE_LISTENER


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # keep stdout clean; errors still surface via response bodies

    def _send_json(self, status, payload):
        if status >= 400 and isinstance(payload, dict):
            payload = _friendly_watch_error(payload)
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        # If this response is being served under _cached_get, store a SUCCESSFUL read so the
        # next visit to that page is instant (see the per-connection read cache above). Only
        # ok:true 200s are cached - an error/empty read must not be remembered as the answer.
        tag = getattr(self, "_cache_store_tag", None)
        if tag and status == 200 and isinstance(payload, dict) and payload.get("ok"):
            read_cache_put(tag, payload)

    def _cached_get(self, tag, handler):
        """Serve a slow watch read from the per-connection cache when we have one; otherwise run
        `handler` and let _send_json remember its successful response. ?force=1 (the pages' manual
        Refresh) skips the cache and forces a fresh read."""
        force = "force=1" in (urllib.parse.urlparse(self.path).query or "")
        if not force:
            cached = read_cache_get(tag)
            if cached is not None:
                self._send_json(200, cached)
                return
        self._cache_store_tag = tag
        try:
            handler()
        finally:
            self._cache_store_tag = None

    @staticmethod
    def _post_mutates_watch(path):
        """True for POSTs that change what's on the watch, so the read cache must be dropped.
        Every sport-mode edit (/api/customodes/*) plus the other on-watch writers. Deliberately
        errs toward clearing (a re-read is cheap); pure cloud/phone posts (ember, intervals,
        garmin, ble/*) are left out so they don't needlessly discard a good cache."""
        p = path.split("?", 1)[0]
        if p.startswith("/api/customodes/"):
            return True
        return p in {
            "/api/pois", "/api/routes", "/api/settings", "/api/device/select",
            "/api/pois/remove", "/api/routes/remove",
            "/api/time/sync", "/api/apps/install", "/api/apps/logging", "/api/apps/import",
            "/api/hrv/install", "/api/workout/install", "/api/restore",
            "/api/firmware/flash", "/api/gpstrackpod/retrieve", "/api/suuntot6/retrieve",
            "/api/watch/return", "/api/kailash/share",
        }

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(length)) if length else {}

    # --- Ember log store (fasting/food/coffee/water) ---------------------------------
    @staticmethod
    def _ember_load():
        try:
            data = json.loads(EMBER_FILE.read_text())
        except Exception:
            data = {"entries": [], "fasts": []}
        data.setdefault("deleted", [])  # tombstones: uids removed here or on the phone
        return data

    @staticmethod
    def _ember_save(data):
        EMBER_DIR.mkdir(parents=True, exist_ok=True)
        EMBER_FILE.write_text(json.dumps(data, indent=2))

    # ---- phone<->desktop sync (shared NAS store) --------------------------------------------
    # Throttle: GET /api/ember pulls, but we don't want a pull on every rapid refresh. Class-level
    # so it's shared across the per-request handler instances.
    _ember_last_pull = 0.0

    @staticmethod
    def _ember_sync_cfg():
        try:
            cfg = json.loads(EMBER_SYNC_FILE.read_text())
            return cfg if isinstance(cfg, dict) and cfg.get("url") else None
        except Exception:
            return None

    @staticmethod
    def _ember_daykey(ts):
        return datetime.fromtimestamp((ts or 0) / 1000).strftime("%Y-%m-%d")

    @staticmethod
    def _ember_ensure_uids(data):
        # Stable, device-tagged ids so a re-push of the same local event dedupes, and a pulled
        # event keeps its origin device's id (so it never gets re-tagged or duplicated).
        changed = False
        for e in data.get("entries", []):
            if not e.get("uid"):
                e["uid"] = "dt-%s-%s" % (e.get("ts"), e.get("type", ""))
                changed = True
        for f in data.get("fasts", []):
            if not f.get("uid"):
                f["uid"] = "dtf-%s" % (f.get("start"),)
                changed = True
        return changed

    @staticmethod
    def _ember_norm_remote_entry(e):
        # A phone "drink" from the coffee family counts as a coffee here too.
        t = e.get("type")
        if t == "drink" and e.get("drinkId") in EMBER_COFFEE_IDS:
            t = "coffee"
        return {"uid": e.get("uid"), "ts": e.get("ts"), "type": t, "name": e.get("name", "Drink"),
                "kcal": int(e.get("kcal", 0) or 0), "caffeineMg": int(e.get("caffeineMg", 0) or 0),
                "volumeMl": int(e.get("volumeMl", 0) or 0), "drinkId": e.get("drinkId")}

    @staticmethod
    def _ember_http(url, token, method, params=None, body=None):
        import urllib.request
        import urllib.parse
        import urllib.error
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url + q, data=data, method=method)
        if token:
            req.add_header("X-Ember-Token", token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=6) as r:
                raw = r.read().decode()
            return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as ex:
            # 404 (no file yet) is normal on first GET; anything else we just skip this round.
            return {} if ex.code == 404 else None
        except Exception:
            return None

    @classmethod
    def _ember_sync(cls, data):
        """Two-way merge with the NAS store for today+yesterday. Mutates & saves `data`."""
        cfg = cls._ember_sync_cfg()
        if not cfg:
            return False
        url, token = cfg["url"], cfg.get("token", "")
        changed = cls._ember_ensure_uids(data)
        now = int(time.time() * 1000)
        days = sorted({cls._ember_daykey(now), cls._ember_daykey(now - 86400 * 1000)})
        deleted = set(data.get("deleted", []))  # tombstones: uids that must stay gone everywhere
        seen_e = {e["uid"] for e in data["entries"]}
        seen_f = {f["uid"] for f in data["fasts"]}
        for day in days:
            remote = cls._ember_http(url, token, "GET", {"date": day})
            if remote is None:
                continue  # endpoint unreachable this round; leave local untouched
            deleted |= set(remote.get("deleted", []))  # absorb tombstones from the other device
            for e in remote.get("entries", []):
                uid = e.get("uid")
                if uid and uid not in seen_e and uid not in deleted:
                    data["entries"].append(cls._ember_norm_remote_entry(e))
                    seen_e.add(uid)
                    changed = True
            for f in remote.get("fasts", []):
                uid = f.get("uid")
                if not uid or uid in deleted:
                    continue
                if uid not in seen_f:
                    data["fasts"].append({"uid": uid, "start": f.get("start"), "end": f.get("end"),
                                          "goalHours": f.get("goalHours", 16)})
                    seen_f.add(uid)
                    changed = True
                else:
                    for lf in data["fasts"]:  # a fast ended on the other device
                        if lf.get("uid") == uid and lf.get("end") is None and f.get("end"):
                            lf["end"] = f["end"]
                            changed = True
            # a tombstone from the other device drops the matching local item
            before = len(data["entries"]) + len(data["fasts"])
            data["entries"] = [e for e in data["entries"] if e.get("uid") not in deleted]
            data["fasts"] = [f for f in data["fasts"] if f.get("uid") not in deleted]
            if len(data["entries"]) + len(data["fasts"]) != before:
                changed = True
            # push the union for this day back up (tombstoned uids excluded from entries/fasts,
            # carried in `deleted` so the other device drops them too)
            day_e = [{"uid": e["uid"], "ts": e.get("ts"), "type": e.get("type"), "name": e.get("name"),
                      "kcal": e.get("kcal", 0), "caffeineMg": e.get("caffeineMg", 0),
                      "volumeMl": e.get("volumeMl", 0), "drinkId": e.get("drinkId")}
                     for e in data["entries"] if cls._ember_daykey(e.get("ts", 0)) == day]
            day_f = [{"uid": f["uid"], "start": f.get("start"), "end": f.get("end"),
                      "goalHours": f.get("goalHours", 16)}
                     for f in data["fasts"] if cls._ember_daykey(f.get("start", 0)) == day]
            cls._ember_http(url, token, "POST", None,
                            {"source": "ember", "date": day, "updated": now,
                             "entries": day_e, "fasts": day_f, "deleted": sorted(deleted)})
        if set(data.get("deleted", [])) != deleted:
            changed = True
        data["deleted"] = sorted(deleted)
        if changed:
            cls._ember_save(data)
        return changed

    @staticmethod
    def _ember_summary(data):
        now = int(time.time() * 1000)
        t0 = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
        since = now - 14 * 86400 * 1000
        entries = data.get("entries", [])
        fasts = data.get("fasts", [])
        today = [e for e in entries if e.get("ts", 0) >= t0]
        active = next((f for f in fasts if f.get("end") is None), None)
        perday = {}
        for e in entries:
            if e.get("ts", 0) < since:
                continue
            k = datetime.fromtimestamp(e["ts"] / 1000).strftime("%Y-%m-%d")
            r = perday.setdefault(k, {"date": k, "kcal": 0, "coffee": 0, "waterL": 0.0})
            r["kcal"] += e.get("kcal", 0)
            r["waterL"] += e.get("volumeMl", 0) / 1000.0
            if e.get("type") == "coffee":
                r["coffee"] += 1
        for r in perday.values():
            r["waterL"] = round(r["waterL"], 2)
        done = [{"start": f["start"], "end": f["end"], "hours": round((f["end"] - f["start"]) / 3600000, 1)}
                for f in fasts if f.get("end") and f["end"] >= since]
        return {
            "today": {
                "kcal": sum(e.get("kcal", 0) for e in today),
                "coffees": sum(1 for e in today if e.get("type") == "coffee"),
                "waterMl": sum(e.get("volumeMl", 0) for e in today),
                "fastActive": bool(active),
                "fastStart": active["start"] if active else None,
                "fastGoalHours": active.get("goalHours", 16) if active else 16,
            },
            "days": [perday[k] for k in sorted(perday)],
            "fasts": done,
        }

    def _handle_ember_get(self):
        data = self._ember_load()
        # Pull+merge from the NAS (throttled), so phone-logged items appear here.
        try:
            if time.time() - self.__class__._ember_last_pull > 5:
                self._ember_sync(data)
                self.__class__._ember_last_pull = time.time()
        except Exception:
            pass
        self._send_json(200, self._ember_summary(data))

    def _handle_ember_log(self, body):
        data = self._ember_load()
        typ = body.get("type")
        now = int(time.time() * 1000)
        if typ == "coffee":
            data["entries"].append({"ts": now, "type": "coffee", "name": "Coffee", "kcal": 2, "caffeineMg": 95})
        elif typ == "coffee-undo":
            for i in range(len(data["entries"]) - 1, -1, -1):
                if data["entries"][i].get("type") == "coffee":
                    uid = data["entries"][i].get("uid")
                    if uid:  # already synced -> tombstone it so the delete propagates
                        data.setdefault("deleted", []).append(uid)
                    del data["entries"][i]
                    break
        elif typ == "water":
            data["entries"].append({"ts": now, "type": "water", "name": "Water", "volumeMl": int(body.get("volumeMl", 250))})
        elif typ == "meal":
            data["entries"].append({"ts": now, "type": "meal", "name": body.get("name", "Meal"),
                                    "kcal": int(body.get("kcal", 0)), "protein": int(body.get("protein", 0)),
                                    "carbs": int(body.get("carbs", 0)), "fat": int(body.get("fat", 0))})
            # Eating ends a fast (the meal dialog says so first) - same rule as a fast-breaking drink.
            if body.get("breaksFast"):
                for f in data["fasts"]:
                    if f.get("end") is None:
                        f["end"] = now
        elif typ == "drink":
            # a specific beverage from the fast-aware drinks list; counts as a coffee/water where
            # relevant, and ends the fast if it breaks it (same behaviour as the phone app).
            et = "coffee" if body.get("isCoffee") else ("water" if body.get("volumeMl") else "drink")
            data["entries"].append({"ts": now, "type": et, "name": body.get("name", "Drink"),
                                    "kcal": int(body.get("kcal", 0)), "caffeineMg": int(body.get("caffeineMg", 0)),
                                    "volumeMl": int(body.get("volumeMl", 0))})
            if body.get("breaksFast"):
                for f in data["fasts"]:
                    if f.get("end") is None:
                        f["end"] = now
        elif typ == "fast-start":
            for f in data["fasts"]:
                if f.get("end") is None:
                    f["end"] = now
            data["fasts"].append({"start": now, "end": None, "goalHours": int(body.get("goalHours", 16))})
        elif typ == "fast-end":
            for f in data["fasts"]:
                if f.get("end") is None:
                    f["end"] = now
        else:
            self._send_json(400, {"error": "unknown type"})
            return
        self._ember_save(data)
        # Push this new log up to the shared store immediately.
        try:
            self._ember_sync(data)
        except Exception:
            pass
        self._send_json(200, self._ember_summary(data))

    def _guard_local(self):
        """Reject cross-origin / DNS-rebinding requests. This backend is a localhost-only
        bridge that can read and WRITE the watch and touch the filesystem, so a web page the
        user merely visits must not be able to drive it (drive-by CSRF), and a hostname an
        attacker resolves to 127.0.0.1 must not either (DNS rebinding). The app's own callers
        - Qt's QNetworkAccessManager and QML XMLHttpRequest - send neither a web (http/https)
        Origin nor a foreign Host, and OAuth loopback callbacks are top-level navigations with
        no Origin, so all of them pass untouched. Returns True to proceed, else answers 403."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip().lower().strip("[]")
        if host and host not in ("127.0.0.1", "localhost", "::1"):
            self._send_json(403, {"ok": False, "error": "forbidden host"})
            return False
        origin = (self.headers.get("Origin") or "").strip().lower()
        if origin.startswith(("http://", "https://")) \
                and not origin.startswith(("http://127.0.0.1", "http://localhost")):
            self._send_json(403, {"ok": False, "error": "forbidden origin"})
            return False
        return True

    def do_GET(self):
        _REQUEST_CTX.foreground = self.headers.get("X-Sommet-Foreground") == "1"
        if not self._guard_local():
            return
        if self.path == "/api/health":
            self._send_json(200, {"ok": True})
        elif self.path == "/api/ember":
            self._handle_ember_get()
        elif self.path == "/api/nav" or self.path.startswith("/api/nav?"):
            self._cached_get("nav", self._handle_nav)   # keep the read cache (v0.2.x)
        elif self.path == "/api/activities" or self.path.startswith("/api/activities?"):
            self._handle_activities()
        elif self.path == "/api/mtp/devices":
            self._handle_mtp_devices()
        elif self.path == "/api/mtp/import" or self.path.startswith("/api/mtp/import?"):
            self._handle_mtp_import()
        elif self.path == "/api/bryton/grid":
            self._handle_bryton_grid(None)
        elif self.path == "/api/bryton/backups":
            self._handle_bryton_backup("list", None)
        elif self.path == "/api/wahoo/pages" or self.path.startswith("/api/wahoo/pages?"):
            self._handle_wahoo_pages(None)
        elif self.path == "/api/wahoo/settings" or self.path.startswith("/api/wahoo/settings?"):
            self._handle_wahoo_settings(None)
        elif self.path == "/api/wahoo/routes" or self.path.startswith("/api/wahoo/routes?"):
            self._handle_wahoo_routes("list", None)
        elif self.path == "/api/wahooble/rides":
            self._handle_wahooble_rides()
        elif self.path == "/api/wahoo/maps":
            self._handle_wahoo_maps()
        elif self.path == "/api/wahoo/maps/job":
            self._handle_wahoo_maps_job()
        elif self.path == "/api/wahoo/workouts" or self.path.startswith("/api/wahoo/workouts?"):
            self._handle_wahoo_workouts("list", None)
        elif self.path == "/api/library":
            self._handle_library("list", {})
        elif self.path == "/api/poilibrary" or self.path.startswith("/api/poilibrary?"):
            self._handle_poi_library("list", {})
        elif self.path == "/api/bryton/tracks":
            self._handle_bryton_tracks("list", {})
        elif self.path == "/api/bryton/info":
            self._handle_bryton_info()
        elif self.path == "/api/edge500/info":
            mount = self._edge_mass_mount()
            self._send_json(200 if mount else 404, {"ok": bool(mount), "mount": mount})
        elif self.path == "/api/bryton/ee":
            self._handle_bryton_ee(False, {})
        elif self.path == "/api/magene/fields":
            self._handle_magene_fields()
        elif self.path == "/api/magene/devices":
            self._handle_magene_devices()
        elif self.path == "/api/brytonble/devices":
            self._handle_brytonble_devices()
        elif self.path.startswith("/api/brytonble/rides"):
            self._handle_brytonble_rides()
        elif self.path == "/api/bt/paired":
            self._handle_bt_paired()
        elif self.path.startswith("/api/magene/rides"):
            self._handle_magene_rides()
        elif self.path == "/api/magene/import" or self.path.startswith("/api/magene/import?"):
            self._handle_magene_import()
        elif self.path == "/api/garmin/weight" or self.path.startswith("/api/garmin/weight?"):
            self._handle_garmin_weight()
        elif self.path == "/api/scale/status":
            self._send_json(200, scale_listener().status())
        elif self.path == "/api/scale/weighins" or self.path.startswith("/api/scale/weighins?"):
            self._handle_scale_weighins()
        elif self.path.startswith("/api/garmin/activities"):
            self._handle_garmin_sync("activities")
        elif self.path.startswith("/api/garmin/health"):
            self._handle_garmin_sync("health")
        elif self.path.startswith("/api/garmin/sleep"):
            self._handle_garmin_sync("sleep")
        elif self.path == "/api/pois" or self.path.startswith("/api/pois?"):
            self._cached_get("pois", self._handle_pois_read)
        elif self.path == "/api/backups":
            self._handle_backups_list()
        elif self.path == "/api/device":
            self._handle_device()
        elif self.path == "/api/devices":
            self._handle_devices_list()
        elif self.path == "/api/ble/status":
            self._handle_ble_status()
        elif self.path == "/api/ble/privacy":
            self._handle_ble_privacy(None)
        elif self.path == "/api/ble/logs/summary":
            self._handle_ble_logs_summary()
        elif self.path == "/api/suuntolink/status":
            self._handle_suuntolink_status()
        elif self.path == "/api/firmware":
            self._handle_firmware_check()
        elif self.path == "/api/firmware/known":
            self._handle_firmware_known()
        elif self.path == "/api/kailash/history":
            self._handle_kailash_history()
        elif self.path == "/api/watch/steps" or self.path.startswith("/api/watch/steps?"):
            self._handle_watch_steps()
        elif self.path == "/api/kailash/tracklog":
            self._handle_kailash_tracklog()
        elif self.path == "/api/settings" or self.path.startswith("/api/settings?"):
            self._handle_settings_read()
        elif self.path == "/api/sync/state":
            self._handle_sync_state()
        elif self.path == "/api/legacy/settings" or self.path.startswith("/api/legacy/settings?"):
            self._cached_get("legacy_settings", self._handle_legacy_settings)
        elif self.path == "/api/customodes" or self.path.startswith("/api/customodes?"):
            self._cached_get("customodes", self._handle_customodes_read)
        elif self.path == "/api/customodes/field-types":
            self._handle_customodes_field_types()
        elif self.path.startswith("/api/customodes/row-menu"):
            self._handle_customodes_row_menu()
        elif self.path.startswith("/api/customodes/capabilities"):
            self._handle_customodes_capabilities()
        elif self.path == "/api/customodes/activities":
            self._handle_customodes_activities()
        elif self.path.startswith("/api/geocode"):
            self._handle_geocode()
        elif self.path == "/api/demo/devices":
            self._handle_demo_devices()
        elif self.path == "/api/demo":
            self._send_json(200, self._demo_state())
        elif self.path == "/api/agps/status":
            self._handle_agps_status()
        elif self.path == "/api/apps":
            self._handle_apps_read()
        elif self.path == "/api/apps/logging":
            self._handle_apps_logging_read()
        elif self.path == "/api/apps/catalog_status":
            self._handle_apps_catalog_status()
        elif self.path.startswith("/api/apps/catalog"):
            self._handle_apps_catalog()
        elif self.path == "/api/time/zones":
            self._handle_time_zones()
        elif self.path == "/api/gpstrackpod/status":
            self._handle_gpstrackpod_status()
        elif self.path == "/api/gpstrackpod/tracks":
            self._handle_gpstrackpod_tracks()
        elif self.path == "/api/suuntot6/status":
            self._handle_suuntot6_status()
        elif self.path == "/api/suuntot6/logs":
            self._handle_suuntot6_logs()
        elif self.path == "/api/suuntox6hr/status":
            self._handle_suuntox6hr_status()
        elif self.path == "/api/suuntox6hr/logs":
            self._handle_suuntox6hr_logs()
        elif self.path == "/api/legacywatch/status":
            self._handle_legacywatch_status()
        elif self.path == "/api/legacymerge/sources":
            self._handle_legacymerge_sources()
        elif self.path == "/api/legacymerge/devices":
            self._handle_legacymerge_devices()
        elif self.path == "/api/smartsensor/status":
            self._handle_smartsensor_status()
        elif self.path == "/api/trainingprogram":
            self._handle_trainingprogram_list()
        elif self.path == "/api/legacy/sport-modes":
            self._handle_legacy_sport_modes_read()
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        _REQUEST_CTX.foreground = self.headers.get("X-Sommet-Foreground") == "1"
        if not self._guard_local():
            return
        try:
            body = self._read_json_body()
        except json.JSONDecodeError as e:
            self._send_json(400, {"error": f"invalid JSON body: {e}"})
            return

        # A write that changes what's ON the watch makes the cached reads stale - drop them so the
        # next page read reflects the change (André writes sport modes; a stale cache would show
        # the pre-write mode). Coarse by design: an extra re-read after a write is cheap safety.
        if demo_ambit() and self.path.split("?", 1)[0] in DEMO_REFUSED_POSTS:
            msg = (DEMO_LEND_REFUSED_MSG if self.path.split("?", 1)[0] == "/api/watch/lend"
                   else DEMO_REFUSED_MSG)
            self._send_json(409, {"ok": False, "demo": True, "error": msg})
            return

        if self._post_mutates_watch(self.path):
            read_cache_clear()
        # A route write also invalidates the PERSISTENT on-disk route-track cache (the in-memory
        # clear above doesn't reach it) so the next /api/nav re-reads the watch, not stale tracks.
        _p = self.path.split("?", 1)[0]
        if _p in ("/api/routes", "/api/routes/export", "/api/routes/remove") or _p.startswith("/api/nav"):
            try:
                for _f in ROUTE_CACHE_DIR.glob("*.json"):
                    _f.unlink(missing_ok=True)
            except OSError:
                pass

        if self.path == "/api/ble/connect":
            self._handle_ble_connect(body)
        elif self.path == "/api/ble/disconnect":
            self._handle_ble_disconnect()
        elif self.path == "/api/ble/passkey":
            self._handle_ble_passkey(body)
        elif self.path == "/api/ble/forget":
            self._handle_ble_forget()
        elif self.path == "/api/ble/privacy":
            self._handle_ble_privacy(body or {})
        elif self.path == "/api/ble/fix-pairing":
            self._handle_ble_fix_pairing(body or {})
        elif self.path == "/api/bt/forget":
            self._handle_bt_forget(body)
        elif self.path == "/api/kailash/share":
            self._handle_kailash_share(body)
        elif self.path == "/api/routes":
            self._handle_route_write(body)
        elif self.path == "/api/routes/export":
            self._handle_route_export(body)
        elif self.path == "/api/routes/remove":
            self._handle_route_remove(body)
        elif self.path == "/api/router/color":
            self._handle_router_color(body)
        elif self.path == "/api/route/slice":
            self._handle_route_slice(body)
        elif self.path == "/api/route/etrex":
            self._handle_route_etrex(body)
        elif self.path == "/api/weather/route":
            self._handle_weather_route(body)
        elif self.path == "/api/race/plan/create":
            self._handle_race_plan_create(body)
        elif self.path == "/api/race/timeline":
            self._handle_race_timeline(body)
        elif self.path == "/api/race/weather":
            self._handle_race_weather(body)
        elif self.path == "/api/race/sleep":
            self._handle_race_sleep(body)
        elif self.path == "/api/race/pois":
            self._handle_race_pois(body)
        elif self.path == "/api/race/alerts":
            self._handle_race_alerts(body)
        elif self.path == "/api/race/days":
            self._handle_race_days(body)
        elif self.path == "/api/race/sleep-options":
            self._handle_race_sleep_options(body)
        elif self.path == "/api/race/calibrate":
            self._handle_race_calibrate(body)
        elif self.path == "/api/race/roadbook":
            self._handle_race_roadbook(body)
        elif self.path == "/api/race/stop-suggest":
            self._handle_race_stopmem(body, "suggest")
        elif self.path == "/api/race/stop-record":
            self._handle_race_stopmem(body, "record")
        elif self.path == "/api/race/scenario-save":
            self._handle_race_scenarios(body, "save")
        elif self.path == "/api/race/scenario-list":
            self._handle_race_scenarios(body, "list")
        elif self.path == "/api/race/scenario-get":
            self._handle_race_scenarios(body, "get")
        elif self.path == "/api/race/scenario-delete":
            self._handle_race_scenarios(body, "delete")
        elif self.path == "/api/race/plan/list":
            self._handle_race_plan_list(body)
        elif self.path == "/api/race/plan/get":
            self._handle_race_plan_get(body)
        elif self.path == "/api/agps/update":
            self._handle_agps_update(body)
        elif self.path == "/api/firmware/download":
            self._handle_firmware_download(body)
        elif self.path == "/api/suuntolink/quit":
            self._handle_suuntolink_quit()
        elif self.path == "/api/firmware/flash":
            self._stream_firmware_flash(body)
        elif self.path == "/api/backup":
            self._handle_backup_create(body)
        elif self.path == "/api/restore":
            self._handle_restore(body)
        elif self.path == "/api/settings":
            self._handle_settings_write(body)
        elif self.path == "/api/sync/snapshot":
            self._handle_sync_snapshot(body)
        elif self.path == "/api/sync/snapshot-from-backup":
            self._handle_sync_snapshot_from_backup(body)
        elif self.path == "/api/sync/plan":
            self._handle_sync_plan(body)
        elif self.path == "/api/sync/apply":
            self._handle_sync_apply(body)
        elif self.path == "/api/sync/clear":
            self._handle_sync_clear(body)
        elif self.path == "/api/swim-styles/restore":
            self._handle_swim_styles_restore(body)
        elif self.path == "/api/intervals/activity-level":
            self._handle_intervals_activity_level(body)
        elif self.path == "/api/intervals/stats-to-watch":
            self._handle_intervals_stats_to_watch(body)
        elif self.path == "/api/intervals/upload":
            self._handle_intervals_upload(body)
        elif self.path == "/api/intervals/activity-fit":
            self._handle_intervals_activity_fit(body)
        elif self.path == "/api/activity/streams":
            self._handle_activity_streams(body)
        elif self.path == "/api/fit/times":
            self._handle_fit_times(body)
        elif self.path == "/api/fit/split":
            self._handle_fit_split(body)
        elif self.path == "/api/intervals/zones":
            self._handle_intervals_zones(body)
        elif self.path == "/api/intervals/planned":
            self._handle_intervals_planned(body)
        elif self.path == "/api/intervals/plan/upsert":
            self._handle_intervals_plan("upsert", body)
        elif self.path == "/api/intervals/plan/delete":
            self._handle_intervals_plan("delete", body)
        elif self.path == "/api/intervals/workouts":
            self._handle_intervals_workouts(body)
        elif self.path == "/api/ember/log":
            self._handle_ember_log(body)
        elif self.path == "/api/garmin/weight/login":
            self._handle_garmin_weight_login(body)
        elif self.path == "/api/scale/start":
            self._handle_scale_control("start", body)
        elif self.path == "/api/scale/stop":
            self._handle_scale_control("stop", body)
        elif self.path == "/api/scale/want":
            self._handle_scale_control("want", body)
        elif self.path == "/api/scale/forget":
            self._handle_scale_control("forget", body)
        elif self.path == "/api/scale/find":
            self._handle_scale_find(body)
        elif self.path == "/api/garmin/upload":
            self._handle_garmin_upload(body)
        elif self.path == "/api/device/select":
            self._handle_device_select(body)
        elif self.path == "/api/mtp/import":
            self._handle_mtp_import(body)
        elif self.path == "/api/wahoo/pages":
            self._handle_wahoo_pages(body)
        elif self.path == "/api/wahoo/settings":
            self._handle_wahoo_settings(body)
        elif self.path == "/api/wahoo/route":
            self._handle_wahoo_routes("send", body)
        elif self.path == "/api/wahoo/routes/delete":
            self._handle_wahoo_routes("delete", body)
        elif self.path == "/api/wahoo/workout":
            self._handle_wahoo_workouts("send", body)
        elif self.path == "/api/wahooble/import":
            self._handle_wahooble_import(body)
        elif self.path == "/api/wahoo/maps/tiles":
            self._handle_wahoo_maps_tiles(body)
        elif self.path == "/api/wahoo/maps/update":
            self._handle_wahoo_maps_start("update", body)
        elif self.path == "/api/wahoo/maps/setup":
            self._handle_wahoo_maps_start("setup", body)
        elif self.path == "/api/wahoo/maps/restore":
            self._handle_wahoo_maps_restore(body)
        elif self.path == "/api/wahoo/workouts/delete":
            self._handle_wahoo_workouts("delete", body)
        elif self.path == "/api/edge500/route":
            self._handle_edge500_route(body)
        elif self.path == "/api/edge500/workout":
            self._handle_edge500_workout(body)
        elif self.path == "/api/bryton/backup":
            self._handle_bryton_backup("create", body)
        elif self.path == "/api/bryton/restore":
            self._handle_bryton_backup("restore", body)
        elif self.path in ("/api/edge500/profile/compare", "/api/edge500/profile/apply"):
            self._handle_edge500_profile(self.path.rsplit("/", 1)[1], body)
        elif self.path == "/api/bryton/profile/compare":
            self._handle_bryton_profile_compare(body)
        elif self.path == "/api/bryton/profile/apply":
            self._handle_bryton_profile_apply(body)
        elif self.path == "/api/bryton/workout":
            self._handle_bryton_workout(body)
        elif self.path == "/api/bryton/workout/native":
            self._handle_bryton_workout_native(body)
        elif self.path == "/api/bryton/grid":
            self._handle_bryton_grid(body)
        elif self.path == "/api/library/sync":
            self._handle_library_sync(body or {})
        elif self.path in ("/api/library/save", "/api/library/get", "/api/library/rename",
                           "/api/library/delete"):
            self._handle_library(self.path.rsplit("/", 1)[1], body or {})
        elif self.path in ("/api/poilibrary/save", "/api/poilibrary/rename",
                           "/api/poilibrary/delete"):
            self._handle_poi_library(self.path.rsplit("/", 1)[1], body or {})
        elif self.path in ("/api/bryton/tracks/gpx", "/api/bryton/tracks/rename",
                           "/api/bryton/tracks/delete"):
            self._handle_bryton_tracks(self.path.rsplit("/", 1)[1], body or {})
        elif self.path == "/api/bryton/route":
            self._handle_bryton_route(body)
        elif self.path == "/api/bryton/ee/update":
            self._handle_bryton_ee(True, body or {})
        elif self.path == "/api/magene/import":
            self._handle_magene_import(body)
        elif self.path == "/api/brytonble/device":
            self._handle_brytonble_device(body)
        elif self.path == "/api/brytonble/import":
            self._handle_brytonble_import(body)
        elif self.path == "/api/brytonble/profile/compare":
            self._handle_brytonble_profile_compare(body)
        elif self.path == "/api/brytonble/profile/apply":
            self._handle_brytonble_profile_apply(body)
        elif self.path == "/api/wahoo/profile/compare":
            self._handle_wahoo_profile_compare(body)
        elif self.path == "/api/wahoo/profile/apply":
            self._handle_wahoo_profile_apply(body)
        elif self.path == "/api/magene/device":
            self._handle_magene_device(body)
        elif self.path == "/api/magene/profile/compare":
            self._handle_magene_profile_compare(body)
        elif self.path == "/api/magene/profile/apply":
            self._handle_magene_profile_apply(body)
        elif self.path == "/api/magene/route":
            self._handle_magene_route(body)
        elif self.path == "/api/magene/workout":
            self._handle_magene_workout(body)
        elif self.path == "/api/magene/workout/native":
            self._handle_magene_workout(body, native=True)
        elif self.path == "/api/watch/lend":
            self._handle_watch_lend(body)
        elif self.path == "/api/watch/return":
            ok = return_watch(str((body or {}).get("token") or ""))
            self._send_json(200 if ok else 404, {"ok": ok})
        elif self.path == "/api/time/sync":
            self._handle_time_sync(body)
        elif self.path == "/api/demo":
            self._handle_demo(body)
        elif self.path == "/api/customodes/rename":
            self._handle_customodes_rename(body)
        elif self.path == "/api/customodes/field":
            self._handle_customodes_field(body)
        elif self.path == "/api/customodes/interval-timer":
            self._handle_customodes_interval_timer(body)
        elif self.path == "/api/customodes/display-field":
            self._handle_customodes_display_field(body)
        elif self.path == "/api/customodes/displays":
            self._handle_customodes_displays(body)
        elif self.path == "/api/customodes/mode":
            self._handle_customodes_mode(body)
        elif self.path == "/api/customodes/multisport":
            self._handle_customodes_multisport(body)
        elif self.path == "/api/apps/install":
            self._handle_apps_install(body)
        elif self.path == "/api/apps/logging":
            self._handle_apps_logging_write(body)
        elif self.path == "/api/hrv/install":
            self._handle_hrv_install(body)
        elif self.path == "/api/hrv/strap":
            self._handle_hrv_strap(body)
        elif self.path == "/api/sleep/process":
            self._handle_sleep_process(body)
        elif self.path == "/api/sleep/record/start":
            self._handle_sleep_record_start(body)
        elif self.path == "/api/sleep/record/stop":
            self._handle_sleep_record_stop(body)
        elif self.path == "/api/sleep/record/status":
            self._handle_sleep_record_status(body)
        elif self.path == "/api/apps/import":
            self._handle_apps_import(body)
        elif self.path == "/api/workout/compile":
            self._handle_workout_compile(body)
        elif self.path == "/api/workout/install":
            self._handle_workout_install(body)
        elif self.path == "/api/pois":
            self._handle_poi_add(body)
        elif self.path == "/api/pois/remove":
            self._handle_poi_remove(body)
        elif self.path == "/api/gpstrackpod/retrieve":
            self._handle_gpstrackpod_retrieve(body)
        elif self.path == "/api/gpstrackpod/logs":
            self._handle_gpstrackpod_logs()
        elif self.path == "/api/suuntot6/retrieve":
            self._handle_suuntot6_retrieve(body)
        elif self.path == "/api/suuntox6hr/retrieve":
            self._handle_suuntox6hr_retrieve(body)
        elif self.path == "/api/legacymerge/run":
            self._handle_legacymerge_run(body)
        elif self.path == "/api/legacymerge/live":
            self._handle_legacymerge_live(body)
        elif self.path == "/api/smartsensor/forget":
            self._handle_smartsensor_forget()
        elif self.path == "/api/trainingprogram":
            self._handle_trainingprogram_save(body)
        elif self.path == "/api/trainingprogram/delete":
            self._handle_trainingprogram_delete(body)
        elif self.path == "/api/trainingprogram/install":
            self._handle_trainingprogram_install(body)
        elif self.path == "/api/trainingprogram/sync-calendar":
            self._handle_trainingprogram_sync_calendar(body)
        elif self.path == "/api/trainingprogram/planned-moves":
            self._handle_trainingprogram_planned_moves(body)
        elif self.path == "/api/legacy/sport-modes/write-presets":
            self._handle_legacy_sport_mode_write_presets(body)
        elif self.path == "/api/legacy/sport-modes":
            self._handle_legacy_sport_modes_save(body)
        elif self.path == "/api/legacy/sport-modes/write":
            self._handle_legacy_sport_modes_write(body)
        else:
            self.send_response(404)
            self.end_headers()

    # --- read-only: always safe, no --write anywhere below this line ---

    def _handle_nav(self):
        """Routes and POIs currently on the watch. Returns raw CLI output (still used for
        the summary line RouteService.cpp's own regex already parses) plus, since 2026-08-08
        ("add a map for each gpx"), real per-route point tracks via `nav --json` - one
        already-existing JSON line appended after the human-readable output, decoded from
        the exact same flash data already read for the summary, no extra USB round trip."""
        if demo_ambit():
            self._send_json(200, demo_json("nav.json"))
            return
        if use_ble():
            self._handle_nav_ble()
            return
        if selected_is_legacy():
            self._handle_nav_legacy()
            return
        code, out, err = run_tool("write_nav.py", ["nav", "--json"])
        routes = self._parse_last_json_line(out)  # same "last JSON line" convention
        self._send_json(200 if code == 0 else 502, {
            "ok": code == 0, "raw_output": out, "stderr": err,
            "routes": (routes or {}).get("routes", [])})

    @staticmethod
    def _legacy_route_groups(waypoints):
        """Ambit1/2 routes are waypoints sharing a route_name; libambit reads them as waypoints
        and never fills routes (so /api/nav's SBEM path shows 0). Group them: a route_name with
        >=2 waypoints is a route (its turn-points ordered by index); the rest stay POIs. Same
        rule as the Android NavigationService/PoiService port. Returns (routes, loose_waypoints).
        """
        import math
        groups = {}
        loose = []
        for w in waypoints:
            rn = str(w.get("route_name", "")).strip()
            if rn:
                groups.setdefault(rn, []).append(w)
            else:
                loose.append(w)
        routes = []
        for name, pts in groups.items():
            if len(pts) < 2:
                loose.extend(pts)
                continue
            pts.sort(key=lambda w: w.get("index", 0))
            track = [{"lat": w.get("lat", 0.0), "lon": w.get("lon", 0.0), "ele": None} for w in pts]
            dist = 0.0
            for a, b in zip(track, track[1:]):
                R, r = 6371000.0, math.radians
                dlat, dlon = r(b["lat"] - a["lat"]), r(b["lon"] - a["lon"])
                h = (math.sin(dlat / 2) ** 2
                     + math.cos(r(a["lat"])) * math.cos(r(b["lat"])) * math.sin(dlon / 2) ** 2)
                dist += 2 * R * math.asin(min(1.0, math.sqrt(h)))
            routes.append({"name": name, "pointCount": len(track), "waypointCount": len(track),
                           "distanceMeters": round(dist), "ascentMeters": 0, "descentMeters": 0,
                           "track": track})
        return routes, loose

    def _handle_nav_legacy(self):
        """GET /api/nav for Ambit1/2: the SBEM route region is empty on this family. Read the
        legacy waypoints (tools/legacy_link.py settings, which now carries each waypoint's
        route_name) and reconstruct routes from them - so the desktop matches the Android app
        (both showed 0 legacy routes before, 2026-08-27)."""
        # The REAL route region first (0x041EB0). Until 2026-08-27 nothing could read it -
        # openambit writes routes but has no reader - so this endpoint inferred routes from
        # route-tagged waypoints instead, which only ever recovers the A/B markers, never the
        # track. Hardware-confirmed on André's Ambit1 the same day: 3 routes, 1695 points,
        # region CRC matching, "Gare du Nord" decoding to 48.88097,2.35613.
        # Persistent on-disk route cache (option C, André 2026-08-29). The full route read is
        # ~79-93s on macOS: the route region sits at a HIGH flash offset (0x41EB0 ≈ 270KB) and a
        # 0x0b17 read there costs ~45s to REACH regardless of length (measured: even a 32-byte
        # head read = 45s), so there is no cheap head-probe to key on. Instead cache the decoded
        # tracks on disk per WATCH IDENTITY and reuse WITHOUT re-reading: the first read pays ~79s
        # once, every read after is ~instant and survives app restart AND replug (unlike the
        # in-memory cache). Invalidated when routes are written through the app (do_POST clears
        # ROUTE_CACHE_DIR on /api/routes) and by ?force=1 (manual Refresh). A route edited ON THE
        # WATCH itself needs a manual Refresh - rare, and the auto-detect (a head checksum probe)
        # would cost 45s, defeating the whole point. Keeps full-track map previews.
        force = "force=1" in (urllib.parse.urlparse(self.path).query or "")
        _ident = str(_READ_CACHE_DEVICE or device_key())
        _safe = "".join(c if (c.isalnum() or c in "._-") else "_" for c in _ident) or "watch"
        cache_file = ROUTE_CACHE_DIR / (_safe + ".json")
        if not force and cache_file.is_file():
            try:
                self._send_json(200, json.loads(cache_file.read_text()))
                return
            except (OSError, ValueError):
                pass  # unreadable -> fall through to a fresh read

        code, out, err = run_tool("legacy_link.py", ["routes"], timeout=900)
        info = self._parse_last_json_line(out)
        if info and info.get("ok") and info.get("routes"):
            routes = [{
                "name": r["name"].strip(),
                "pointCount": r["point_count"],
                "waypointCount": r["point_count"],
                "distanceMeters": r["distance_m"],
                "ascentMeters": 0, "descentMeters": 0,
                "track": [{"lat": la, "lon": lo, "ele": None} for la, lo in r["points"]],
            } for r in info["routes"]]
            resp = {"ok": True, "routes": routes,
                    "raw_output": "legacy Ambit1/2 - %d route(s) read from the route region\n"
                    % len(routes)}
            try:  # persist for instant reads after restart/replug
                ROUTE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(json.dumps(resp))
            except OSError:
                pass
            self._send_json(200, resp)
            return

        # Fall back to the waypoint reconstruction - a watch whose route region was never
        # written has no magic there, and its route-tagged waypoints are still worth showing.
        code, out, err = run_tool("legacy_link.py", ["settings"])
        info = self._parse_last_json_line(out)
        if info is None or not info.get("ok"):
            self._send_json(502, {"ok": False, "error": "legacy_link.py settings produced no "
                                   "parseable JSON", "raw_output": out, "stderr": err})
            return
        routes, _loose = self._legacy_route_groups(info.get("waypoints", []))
        self._send_json(200, {"ok": True, "routes": routes,
                               "raw_output": "legacy Ambit1/2 - %d route(s) reconstructed from "
                               "route-tagged waypoints\n" % len(routes)})

    def _handle_nav_ble(self):
        """The BLE path for GET /api/nav - tools/ble_routes.py's read_nav_summary(). Real
        gap, found live 2026-08-11: route WRITES worked over BLE the same night this was
        added, but the Routes page itself showed nothing/"failed" because this endpoint -
        what actually lists on-watch routes - was still USB-only. `raw_output` is left
        empty; RouteService.cpp's own regex fallback only runs when "routes" is empty,
        which it deliberately isn't here."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_routes                                    # noqa: PLC0415
        try:
            ble_bridge.bridge.set_dry_run(False)
            summary = ble_routes.read_nav_summary(ble_bridge.bridge)
            _BLE_LIST_FROM["routes"] = ble_device_key()
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200, {"ok": True, "transport": "ble", "raw_output": "",
                              "routes": summary.get("routes", [])})

    def _handle_activities(self):
        """Recorded moves, as GPX and FIT. Read-only by construction - exercise_log.py's
        `nav` equivalent never has a --write flag, it only reads flash.

        Query: ?known_count=N - real, 2026-08-11 (desktop Activities page perf audit found
        this endpoint decoded and returned the watch's ENTIRE recorded history on every
        single call, even though desktop's own ActivityService already has the older ones
        cached). N is how many oldest activities the caller already has (ActivityService's
        own local index count) - passed straight to exercise_log.py's own --known-count,
        which skips decoding (not re-reading flash for) that many. Omitted/0 behaves exactly
        as before: every activity, same as a fresh cache. total_entries in the response is
        the watch's real current count (from exercise_log.py's own master.json sidecar) -
        the caller compares it against what it thinks it knows; if the watch's log ever
        shrank (wrapped/reset) since the caller's known_count was recorded, old cached
        indices no longer mean the same activity, and the caller has to ask again with 0."""
        if demo_ambit():
            # Tagged "demo" so the app keeps these sample moves apart from real ones (and hides
            # them outside Testing mode) - untagged they were saved with no device, 14 times over.
            sample = demo_json("activities.json")
            if DEMO["variant"] == "Loon":
                # A sample Traverse Alpha also has a Hunting move with counted shots (a made-up
                # loop, demo_data/hunting_traverse_alpha.gpx), so the Shots tile, column and
                # map pins can be looked at without that watch.
                moves = list(sample.get("activities", []))
                moves.append({"index": len(moves), "fit_base64": None,
                              "gpx": (DEMO_DIR / "hunting_traverse_alpha.gpx").read_text()})
                sample = {**sample, "activities": moves, "total_entries": len(moves)}
            self._send_json(200, {**sample, "device": "demo"})
            return
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        known_count = query.get("known_count", ["0"])[0]
        # Experimental "mark synced workouts as synced" toggle (Settings, OFF by default).
        # The desktop DeviceService appends ?mark_synced=1 when the user has it on; the
        # backend never marks on its own. See tools/mark_synced.py.
        mark_synced = query.get("mark_synced", ["0"])[0] in ("1", "true")
        # ?device=<pid> & ?serial=<serial> (2026-09-04): read a SPECIFIC connected watch, not the
        # globally pinned one, so several watches plugged at once each import. `device` (product
        # id, hex "0x001b" or decimal) narrows the USB open to that model; `serial` picks the one
        # physical watch when two share a model (two Ambit3 Peaks). When a serial is given the
        # activities are tagged by SERIAL - the only identity that tells same-model watches apart
        # - so their histories never clobber. Only the modern exercise_log path honours these; a
        # legacy/BLE override isn't needed and isn't offered.
        device_pid = None
        raw_device = query.get("device", [None])[0]
        if raw_device:
            try:
                device_pid = int(raw_device, 16) if raw_device.lower().startswith("0x") \
                    else int(raw_device)
            except ValueError:
                device_pid = None
        device_serial = (query.get("serial", [None])[0] or "").strip() or None
        if device_pid is None and device_serial is None:
            if use_ble():
                self._handle_activities_ble(int(known_count), mark_synced=mark_synced)
                return
            if selected_is_legacy():
                self._handle_activities_legacy()
                return
        # Tag by serial when we have one (unique per physical watch); else by product id; else
        # the global device_key() for the plain pinned read.
        response_device = (device_serial if device_serial is not None
                           else hex(device_pid) if device_pid is not None
                           else device_key())
        with tempfile.TemporaryDirectory() as tmpdir:
            tool_args = ["--gpx-out", tmpdir, "--fit-out", tmpdir, "--known-count", known_count]
            known_sig = _log_signature(response_device)
            if known_sig:
                tool_args += ["--known-master", known_sig]
            if mark_synced:
                tool_args.append("--mark-synced")
            # Optional per-app native-stream mapping for logged Suunto App outputs (off by
            # default). The desktop sends ?map=APP=STREAM (repeatable); pass each straight to
            # exercise_log.py's own --map. Values are user-chosen app names + a fixed stream
            # allowlist enforced by the tool, so this is safe to forward verbatim.
            for m in query.get("map", []):
                if "=" in m:
                    tool_args += ["--map", m]
            _t_read = time.monotonic()
            # 15 minutes, not run_tool's 180 s (#27, 2026-12-03): the cable reads the move log at
            # about 34 KB/s (real Ambit 3 Sport: 135,653 bytes in 4.0 s), and a full log is
            # 5,526,464 bytes - about 163 s of reading before any move is decoded. A well-used
            # watch's first download ran out of time. The app sets no time limit of its own here.
            code, out, err = run_tool("exercise_log.py", tool_args, timeout=900,
                                      product_id=device_pid, serial=device_serial,
                                      timeout_msg="The watch took more than 15 minutes to "
                                                  "answer. Keep it plugged in on its time "
                                                  "screen and try again.")
            read_ms = int((time.monotonic() - _t_read) * 1000)
            if code != 0:
                reply = {"ok": False, "raw_output": out, "stderr": err}
                if code == 124:
                    reply["error"] = err   # run_tool's plain timeout sentence (#27)
                self._send_json(502, reply)
                return
            activities = []
            tmp = Path(tmpdir)
            for gpx_path in sorted(tmp.glob("move*.gpx")):
                n = gpx_path.stem[len("move"):]
                fit_path = tmp / f"move{n}.fit"
                # Logged Suunto App outputs (LogRule=1), if this move has any: exercise_log.py
                # writes a per-move move{n}.rules.json sidecar {slot: {label, times, values}}.
                rules_path = tmp / f"move{n}.rules.json"
                rule_outputs = (json.loads(rules_path.read_text())
                                if rules_path.exists() else None)
                activities.append({
                    "index": int(n),
                    "gpx": gpx_path.read_text(),
                    "fit_base64": (base64.b64encode(fit_path.read_bytes()).decode("ascii")
                                   if fit_path.exists() else None),
                    "rule_outputs": rule_outputs,
                })
            master_path = tmp / "master.json"
            master_info = json.loads(master_path.read_text()) if master_path.exists() else {}
            total_entries = master_info.get("total_entries", len(activities))
            if master_info.get("signature") and not master_info.get("skipped"):
                _log_signature(response_device, master_info["signature"])
            _t_clock = time.monotonic()
            clock_set = self._sync_clock_usb(device_pid, device_serial)
            clock_ms = int((time.monotonic() - _t_clock) * 1000)
            # Speed test (desktop-ui/04): the read tool vs the clock set, in ms.
            self._send_json(200, {"ok": True, "activities": activities,
                                   "total_entries": total_entries, "device": response_device,
                                   "raw_output": out, "clock_set": clock_set,
                                   "timing": {"read_ms": read_ms, "clock_ms": clock_ms}})

    def _handle_mtp_devices(self):
        """GET /api/mtp/devices - bike computers reachable over USB right now (Garmin Edge and
        Hammerhead Karoo over MTP; Bryton Aero 60 as a mounted mass-storage drive), with how many
        recorded rides each has. tools/mtp_import.py --list. Linux-only in practice (MTP uses
        gvfs/gio); returns an empty list elsewhere, not an error."""
        code, out, err = run_tool("mtp_import.py", ["--list"])
        try:
            payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {"ok": False}
        except (json.JSONDecodeError, IndexError):
            payload = {"ok": False, "error": "mtp_import.py produced no JSON", "stderr": err}
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_mtp_import(self, body=None):
        """Pull ride .fit files off the connected bike computer(s) and decode each to a summary +
        GPX track (tools/mtp_import.py + fit_decode.py). Returns activities ready for the local
        library, tagged by device kind ('edge'/'karoo'/'bryton'), external_id = the .fit filename
        (unique per ride). Read-only on the device (André, 2026-09-04).

        GET /api/mtp/import[?since=NAME]  - pull ALL rides (optionally newer than NAME).
        POST /api/mtp/import {"files":[{"kind","name"}]} - pull ONLY those files (incremental
        sync: the client already knows the device's file list and which it has processed, so it
        asks for just the new ones instead of re-pulling everything every time)."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        since = query.get("since", [None])[0]
        stdin = None
        with tempfile.TemporaryDirectory() as tmpdir:
            pull_args = ["--pull", tmpdir]
            if body and isinstance(body.get("files"), list):
                pull_args.append("--only-stdin")
                stdin = json.dumps({"files": body["files"]})
            elif since:
                pull_args += ["--since", since]
            code, out, err = run_tool("mtp_import.py", pull_args, timeout=600, stdin=stdin)
            try:
                pulled = (json.loads(out.strip().splitlines()[-1]).get("copied", [])
                          if out.strip() else [])
            except (json.JSONDecodeError, IndexError):
                self._send_json(502, {"ok": False, "error": "MTP pull failed",
                                       "raw_output": out, "stderr": err})
                return
            activities = []
            for item in pulled:
                fit_path = item["path"]
                gpx_path = fit_path + ".gpx"
                dcode, dout, _derr = run_tool("fit_decode.py", [fit_path, "--gpx", gpx_path])
                if dcode != 0 or not dout.strip():
                    continue
                try:
                    summary = json.loads(dout.strip().splitlines()[-1])
                except (json.JSONDecodeError, IndexError):
                    continue
                gpx_text = ""
                if summary.get("trackPoints"):
                    try:
                        with open(gpx_path) as fh:
                            gpx_text = fh.read()
                    except OSError:
                        pass
                try:
                    with open(fit_path, "rb") as fh:
                        fit_b64 = base64.b64encode(fh.read()).decode("ascii")
                except OSError:
                    fit_b64 = ""
                activities.append({
                    "kind": item["kind"],           # 'edge'|'karoo'|'bryton' - library source tag
                    "external_id": item["name"],    # the .fit filename, unique per ride
                    "sport": summary.get("sport"),
                    "subSportCode": summary.get("subSportCode"),
                    "startTime": summary.get("startTime"),
                    "durationSeconds": summary.get("durationSeconds"),
                    "movingSeconds": summary.get("movingSeconds"),   # timer time (sync/06)
                    "distanceMeters": summary.get("distanceMeters"),
                    "ascentMeters": summary.get("ascentMeters"),
                    "energyKcal": summary.get("energyKcal"),
                    "gpx": gpx_text,                 # empty for indoor/no-GPS rides
                    "fit": fit_b64,                  # the device's own FIT, for intervals.icu upload
                })
            self._send_json(200, {"ok": True, "activities": activities, "count": len(activities)})

    # ── Bryton Aero 60 athlete-profile reconciliation ────────────────────────────────────────
    # The Aero 60 keeps FTP/LTHR/MaxHR/MAP/weight/... in System/Profile.bin (tools/bryton_profile.py,
    # HW-proven writable). intervals.icu is André's source of truth for FTP/LTHR/MaxHR/weight
    # (tools/intervals_athlete.py). "compare" diffs the two;
    # "apply" writes intervals.icu's values to the device - one way only (André 2026-10-27).
    # map = Maximal Aerobic Power: Bryton-only, estimated from intervals.icu (intervals_athlete
    # .estimate_map); one-way (intervals -> device), like gender/height/age. The Magene has no MAP,
    # so its compare skips it (the device side is missing).
    _BRYTON_COMPARE_FIELDS = ("ftp", "lthr", "max_hr", "map", "weight", "height", "gender", "age")

    def _bryton_mount(self):
        """The mounted Bryton's path right now, or None. Reads the same discovery the device list
        uses (tools/mtp_import.py --list), picking the kind == 'bryton' entry."""
        code, out, _err = run_tool("mtp_import.py", ["--list"])
        try:
            payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
        except (json.JSONDecodeError, IndexError):
            return None
        for dev in payload.get("devices", []) or []:
            if dev.get("kind") == "bryton" and dev.get("mount"):
                return dev["mount"]
        return None

    def _edge_mass_mount(self):
        """The mounted mass-storage Garmin Edge (Edge 500 & co.) right now, or None. Same discovery
        as the device list (tools/mtp_import.py --list): kind 'edge' with transport 'mass'. MTP
        Edges (1040 etc.) keep their profile in Garmin Connect and are not handled here."""
        code, out, _err = run_tool("mtp_import.py", ["--list"])
        try:
            payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
        except (json.JSONDecodeError, IndexError):
            return None
        for dev in payload.get("devices", []) or []:
            if dev.get("kind") == "edge" and dev.get("transport") == "mass" and dev.get("mount"):
                return dev["mount"]
        return None

    _EDGE500_COMPARE_FIELDS = ("ftp", "lthr", "max_hr", "weight", "height", "gender", "age")

    def _handle_edge500_profile(self, action, body):
        """POST /api/edge500/profile/compare {athlete_id?, api_key?} -> {device, intervals, diff}.
        POST /api/edge500/profile/apply {direction:'to_device', fields} -> patched copies of
        Settings.fit / Sports/Cycling.fit dropped into Garmin/NewFiles (tools/edge500_profile.py);
        the Edge reads them when it leaves USB mode. Devices never write to intervals.icu."""
        body = body or {}
        mount = self._edge_mass_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Garmin Edge 500 connected"})
            return
        if action == "compare":
            code, out, err = run_tool("edge500_profile.py", ["read", mount])
            if code != 0:
                self._send_json(502, {"ok": False, "error": "could not read device profile", "stderr": err})
                return
            device = json.loads(out)
            intervals = None
            aid, akey = body.get("athlete_id"), body.get("api_key")
            if aid and akey:
                c2, o2, _e2 = run_tool("intervals_athlete.py", ["get", str(aid), str(akey)])
                if c2 == 0:
                    intervals = json.loads(o2)
            diff = []
            if intervals:
                for f in self._EDGE500_COMPARE_FIELDS:
                    dv, iv = device.get(f), intervals.get(f)
                    if dv is None or iv is None:
                        continue
                    same = abs(dv - iv) < 0.5 if f == "weight" else dv == iv
                    if not same:
                        diff.append({"field": f, "device": dv, "intervals": iv})
            self._send_json(200, {"ok": True, "mount": mount, "device": device,
                                  "intervals": intervals, "diff": diff})
            return
        if body.get("direction") != "to_device":
            self._send_json(400, {"ok": False, "error": "Sommet doesn't write device values to intervals.icu"})
            return
        fields = body.get("fields") or {}
        args = ["write", mount]
        for name in ("ftp", "lthr", "max_hr", "weight", "height", "gender", "age", "rest_hr"):
            if fields.get(name) is not None:
                args += [f"--{name.replace('_', '-')}", str(int(round(float(fields[name]))) if name != "weight"
                                                             else fields[name])]
        if len(args) == 2:
            self._send_json(400, {"ok": False, "error": "no fields to apply"})
            return
        code, out, err = run_tool("edge500_profile.py", args)
        if code != 0:
            self._send_json(502, {"ok": False, "error": err.strip() or "device write failed"})
            return
        try:
            res = json.loads(out.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            res = {}
        self._send_json(200, {"ok": True, **res})

    def _handle_edge500_route(self, body):
        """POST /api/edge500/route {gpx, name?} -> a TCX course in the Edge 500's Garmin/NewFiles
        (tools/edge500_course.py); the Edge turns it into a course when it leaves USB mode."""
        body = body or {}
        gpx = body.get("gpx")
        if not gpx or "<gpx" not in gpx or ("<trkpt" not in gpx and "<rtept" not in gpx):
            self._send_json(400, {"ok": False, "error": "a GPX with track/route points is required"})
            return
        mount = self._edge_mass_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Garmin Edge 500 connected"})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False, encoding="utf-8") as tf:
            tf.write(gpx)
            tmp = tf.name
        try:
            code, out, err = run_tool("edge500_course.py", ["send", tmp, mount, "--name", body.get("name") or "Route"])
        finally:
            os.unlink(tmp)
        try:
            res = json.loads(out.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            res = {"ok": False, "error": err.strip() or "course write failed"}
        self._send_json(200 if res.get("ok") else 502, res)

    def _handle_edge500_workout(self, body):
        """POST /api/edge500/workout {workout, name?} -> a FIT workout (absolute watts/bpm/rpm, so
        no threshold conversion) in the Edge 500's Garmin/NewFiles (tools/edge500_workout.py)."""
        body = body or {}
        workout = body.get("workout")
        if not workout:
            self._send_json(400, {"ok": False, "error": "no workout"})
            return
        mount = self._edge_mass_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Garmin Edge 500 connected"})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(workout, tf)
            tmp = tf.name
        try:
            code, out, err = run_tool("edge500_workout.py",
                                      ["send", tmp, mount, "--name", body.get("name") or workout.get("name") or "Workout"])
        finally:
            os.unlink(tmp)
        try:
            res = json.loads(out.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError):
            res = {"ok": False, "error": err.strip() or "workout write failed"}
        self._send_json(200 if res.get("ok") else 502, res)

    ROUTE_LIBRARY_DIR = str(BACKUP_DIR / "Routes")

    def _handle_library(self, action, body):
        """The Routes page's saved-route library (tools/route_library.py, ~/SommetBackups/Routes).
        GET /api/library -> {routes}; POST /api/library/save {name, gpx} -> {id, existed} (same GPX
        twice = one entry); /get {id} -> {name, gpx}; /rename {id, name}; /delete {id}."""
        d = self.ROUTE_LIBRARY_DIR
        tmp = None
        try:
            if action == "list":
                args = ["list", d]
            elif action == "save":
                if not body.get("gpx"):
                    self._send_json(400, {"ok": False, "error": "no gpx"})
                    return
                with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False, encoding="utf-8") as tf:
                    tf.write(body["gpx"])
                    tmp = tf.name
                args = ["save", d, str(body.get("name") or "Route"), tmp]
            elif action == "rename":
                args = ["rename", d, str(body.get("id") or ""), str(body.get("name") or "")]
            else:
                args = [action, d, str(body.get("id") or "")]
            _c, out, err = run_tool("route_library.py", args)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        info = self._parse_last_json_line(out) or {"ok": False, "error": (err or "no output").strip()[:200]}
        self._send_json(200 if info.get("ok") else 400, info)

    POI_LIBRARY_DIR = str(BACKUP_DIR / "Pois")

    def _handle_library_sync(self, body):
        """POST /api/library/sync {url, token}: the route library and the POI library against
        Sommet Sync (tools/library_sync.py). The app passes the address and the token it keeps;
        nothing of them is stored or printed here. Never touches a watch.
        -> {ok, routes: {changed, sent, deleted_sent, older_server?}, pois: {...}} or {ok: false,
        error}. An older server (no `routes`/`pois` yet) is ok with older_server: true."""
        sys.path.insert(0, str(TOOLS_DIR))
        import library_sync                                  # noqa: PLC0415
        info = library_sync.sync_all(self.ROUTE_LIBRARY_DIR, self.POI_LIBRARY_DIR,
                                     str(body.get("url") or ""), str(body.get("token") or ""))
        self._send_json(200, info)

    def _handle_poi_library(self, action, body):
        """The POIs page's library (tools/poi_library.py, ~/SommetBackups/Pois). It is Sommet's
        own list: nothing here reads or writes a watch.
        GET /api/poilibrary[?for=ambit|traverse] -> {pois}; with `for`, each POI also carries
        `typeHere`, its type as a number in that kind of watch's list.
        POST /api/poilibrary/save {pois: [{name, lat, lon, ele?, type?, typeList?}]} (or one POI's
        fields directly) -> {results: [{ok, id, existed} | {ok: false, error}], saved, existed};
        /rename {id, name}; /delete {id}."""
        sys.path.insert(0, str(TOOLS_DIR))
        import poi_library                                   # noqa: PLC0415
        d = self.POI_LIBRARY_DIR
        try:
            if action == "list":
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                info = {"ok": True, "pois": poi_library.list_pois(d, (query.get("for") or [None])[0])}
            elif action == "save":
                items = body.get("pois") if isinstance(body.get("pois"), list) else [body]
                results = poi_library.save_pois(d, [i for i in items if isinstance(i, dict)])
                failed = [r for r in results if not r.get("ok")]
                info = {"ok": bool(results) and not failed, "results": results,
                        "saved": sum(1 for r in results if r.get("ok") and not r.get("existed")),
                        "existed": sum(1 for r in results if r.get("existed"))}
                if failed:
                    info["error"] = failed[0].get("error", "")
                elif not results:
                    info["error"] = "no POI given"
            elif action == "rename":
                info = poi_library.rename_poi(d, str(body.get("id") or ""), body.get("name"))
            else:
                info = poi_library.delete_poi(d, str(body.get("id") or ""))
        except OSError as exc:
            info = {"ok": False, "error": f"couldn't write the POI library: {exc}"}
        self._send_json(200 if info.get("ok") else 400, info)

    def _handle_bryton_tracks(self, action, body):
        """The Bryton's Follow Track list (tools/bryton_tracks.py): GET /api/bryton/tracks;
        POST /api/bryton/tracks/gpx {name}; /rename {name, newName}; /delete {name}."""
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        args = [action, mount]
        if action != "list":
            args.append(str(body.get("name") or ""))
        if action == "rename":
            args.append(str(body.get("newName") or ""))
        _c, out, err = run_tool("bryton_tracks.py", args)
        info = self._parse_last_json_line(out) or {"ok": False, "error": (err or "no output").strip()[:200]}
        self._send_json(200 if info.get("ok") else 400, info)

    def _handle_bryton_grid(self, body):
        """GET /api/bryton/grid - the Aero 60's data screens (System/Grid.ini) + the field catalogue
        and layout geometry. POST {"pages": [{page, count?, fields?, enabled?}]} - change them
        (validated, atomic, one-time Grid.ini.bak). tools/bryton_grid.py."""
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        _c, out, _e = run_tool("bryton_grid.py", ["fields"])
        cat = self._parse_last_json_line(out) or {}
        if body is None:
            code, out, err = run_tool("bryton_grid.py", ["read", mount])
        else:
            code, out, err = run_tool("bryton_grid.py", ["write", mount, json.dumps(body.get("pages") or [])])
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "bryton_grid.py failed"}
        payload["groups"] = cat.get("groups", [])
        payload["gridTable"] = cat.get("gridTable", {})
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_bryton_backup(self, action, body):
        """Back up / restore the Bryton's configuration (currently its data screens, System/Grid.ini).
        GET  /api/bryton/backups          -> {ok, backups:[manifest...]}  (no device needed to list)
        POST /api/bryton/backup           -> create a backup of the plugged device
        POST /api/bryton/restore {path}   -> restore the given backup folder onto the plugged device
        tools/bryton_backup.py. Sensors (BLE) are a separate step that adds to the same backup."""
        if action == "list":
            code, out, err = run_tool("bryton_backup.py", ["list"])
            payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "list failed"}
            self._send_json(200 if payload.get("ok") else 502, payload)
            return
        mount = self._bryton_mount()
        if action == "create":
            # Sensors live on the device, not the USB drive: read them over Bluetooth when the
            # caller knows the Bryton's address. Best-effort — a BLE failure doesn't block the
            # screens backup, it's reported as sensorsError.
            # only: "screens" = cable only (ignore Bluetooth), "sensors" = Bluetooth only (ignore the
            # USB drive). André, 2026-11-08: "for screens use cable, for sensors use bluetooth".
            only = (body or {}).get("only") or ""
            address = "" if only == "screens" else ((body or {}).get("address") or "")
            if only == "sensors":
                if not address:
                    self._send_json(400, {"ok": False, "error": "sensors backup needs the Bryton's Bluetooth address"})
                    return
                mount = None
            sensors_file, sensors_error = None, None
            if address:
                fd, sensors_file = tempfile.mkstemp(prefix="bryton-sensors-", suffix=".json")
                os.close(fd)
                c, o, e = run_tool("bryton_ble.py", ["sensors", "--address", address, "--out", sensors_file])
                res = self._parse_last_json_line(o) or {}
                if not res.get("ok"):
                    sensors_error = res.get("error") or e.strip() or "couldn't read the sensors over Bluetooth"
                    os.unlink(sensors_file); sensors_file = None
            if mount:
                args = ["backup", mount] + (["--sensors", sensors_file] if sensors_file else [])
            elif sensors_file:
                args = ["backup-ble", "--address", address, "--sensors", sensors_file]
            else:
                if sensors_file: os.unlink(sensors_file)
                self._send_json(404, {"ok": False, "error": sensors_error or "no Bryton connected"})
                return
            code, out, err = run_tool("bryton_backup.py", args)
            if sensors_file:
                os.unlink(sensors_file)
            payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "bryton_backup.py failed"}
            if sensors_error:
                payload["sensorsError"] = sensors_error
            self._send_json(200 if payload.get("ok") else 502, payload)
            return
        # restore (screens): needs the Bryton plugged in over USB
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        backup_dir = (body or {}).get("path") or ""
        if not backup_dir:
            self._send_json(400, {"ok": False, "error": "restore needs a backup 'path'"})
            return
        code, out, err = run_tool("bryton_backup.py", ["restore", mount, backup_dir])
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "bryton_backup.py failed"}
        self._send_json(200 if payload.get("ok") else 502, payload)

    WAHOO_PAGES_LOCK = threading.Lock()

    def _handle_wahoo_pages(self, body):
        """GET /api/wahoo/pages[?via=auto|usb|ble] - the Wahoo ELEMNT's whole page layout (built-in
        and custom pages) + the field catalogue. POST {"pages": [...], "via": ...} - write a new
        layout (display order; built-in pages keep their field count, custom pages are free),
        read back and verified. "auto" uses the USB cable when the ELEMNT is on adb, else
        Bluetooth. tools/wahoo_pages.py. One edit at a time."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        via = (body or {}).get("via") or query.get("via", ["auto"])[0]
        if via not in ("auto", "usb", "ble"):
            via = "auto"
        _c, out, _e = run_tool("wahoo_pages.py", ["fields"])
        cat = self._parse_last_json_line(out) or {}
        with self.WAHOO_PAGES_LOCK:
            if body is None:
                code, out, err = run_tool("wahoo_pages.py", ["list", "--via", via], timeout=120)
            elif body.get("reset"):
                code, out, err = run_tool("wahoo_pages.py", ["reset", "--via", via], timeout=180)
            else:
                code, out, err = run_tool("wahoo_pages.py", ["set", "--via", via], timeout=180,
                                          stdin=json.dumps({"pages": body.get("pages") or []}))
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "wahoo_pages.py failed"}
        payload["groups"] = cat.get("groups", [])
        payload["maxFields"] = cat.get("maxFields", 11)
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_wahoo_settings(self, body):
        """GET /api/wahoo/settings[?via=] - the ELEMNT's device settings (backlight, LEDs, sounds,
        auto pause/lap, ...) + their schema. POST {"settings": {key: value}, "via": ...} - write
        only those keys and read everything back. tools/wahoo_settings.py. Shares the pages lock:
        both talk to the one ELEMNT over the same links."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        via = (body or {}).get("via") or query.get("via", ["auto"])[0]
        if via not in ("auto", "usb", "ble"):
            via = "auto"
        _c, out, _e = run_tool("wahoo_settings.py", ["schema"])
        schema = self._parse_last_json_line(out) or {}
        with self.WAHOO_PAGES_LOCK:
            if body is None:
                code, out, err = run_tool("wahoo_settings.py", ["get", "--via", via], timeout=120)
            else:
                code, out, err = run_tool("wahoo_settings.py", ["set", "--via", via], timeout=180,
                                          stdin=json.dumps(body.get("settings") or {}))
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "wahoo_settings.py failed"}
        payload["schema"] = schema.get("settings", {})
        payload["autoPauseOn"] = schema.get("autoPauseOn", 0.447)
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_wahoo_routes(self, action, body):
        """Routes on the ELEMNT (tools/wahoo_routes.py). GET /api/wahoo/routes[?via=] - list;
        POST /api/wahoo/route {name, gpx, via?} - send (USB: imported and confirmed; Bluetooth:
        the file is on the ELEMNT, the rider presses SYNC on its Routes screen);
        POST /api/wahoo/routes/delete {name} - delete (USB only: edits the ELEMNT's database)."""
        body = body or {}
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        via = body.get("via") or query.get("via", ["auto"])[0]
        if via not in ("auto", "usb", "ble"):
            via = "auto"
        with self.WAHOO_PAGES_LOCK:
            if action == "list":
                code, out, err = run_tool("wahoo_routes.py", ["list", "--via", via], timeout=240)
            elif action == "delete":
                code, out, err = run_tool("wahoo_routes.py", ["delete", "--via", via, str(body.get("name") or "")],
                                          timeout=300)
            else:
                gpx = body.get("gpx") or ""
                if "<gpx" not in gpx:
                    self._send_json(400, {"ok": False, "error": "no GPX to send"})
                    return
                with tempfile.TemporaryDirectory() as tmp:
                    path = os.path.join(tmp, "route.gpx")
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(gpx)
                    code, out, err = run_tool("wahoo_routes.py",
                                              ["send", "--via", via, path, str(body.get("name") or "Sommet route")],
                                              timeout=300)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "wahoo_routes.py failed"}
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_wahoo_workouts(self, action, body):
        """Planned workouts on the ELEMNT (tools/wahoo_workout.py). POST /api/wahoo/workout
        {workout, name?, via?} - same body as /api/magene/workout (project schema); over USB it is
        imported and confirmed, over Bluetooth it imports when the ELEMNT next refreshes its
        workouts. GET /api/wahoo/workouts[?via=] - list; POST /api/wahoo/workouts/delete {name}
        (USB only, Sommet's own workouts)."""
        body = body or {}
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        via = body.get("via") or query.get("via", ["auto"])[0]
        if via not in ("auto", "usb", "ble"):
            via = "auto"
        with self.WAHOO_PAGES_LOCK:
            if action == "list":
                code, out, err = run_tool("wahoo_workout.py", ["list", "--via", via], timeout=240)
            elif action == "delete":
                code, out, err = run_tool("wahoo_workout.py", ["delete", "--via", via, str(body.get("name") or "")],
                                          timeout=300)
            else:
                workout = body.get("workout")
                if not workout:
                    self._send_json(400, {"ok": False, "error": "no workout"})
                    return
                with tempfile.TemporaryDirectory() as tmp:
                    path = os.path.join(tmp, "workout.json")
                    with open(path, "w", encoding="utf-8") as fh:
                        json.dump(workout, fh)
                    args = ["send", "--via", via, path]
                    if body.get("name"):
                        args += ["--name", str(body["name"])]
                    code, out, err = run_tool("wahoo_workout.py", args, timeout=300)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "wahoo_workout.py failed"}
        self._send_json(200 if payload.get("ok") else 502, payload)

    # ---- Wahoo ELEMNT maps (tools/wahoo_maps.py): OSM tiles built here with wahooMapsCreator and
    # installed over the cable. Building is long (downloads + rendering), so setup / update run
    # detached and the app polls /api/wahoo/maps/job. ----------------------------------------------

    @staticmethod
    def _wahoo_tiles(value):
        tiles = [str(t) for t in (value or []) if re.fullmatch(r"\d{1,3}/\d{1,3}", str(t))]
        return tiles[:40]

    def _handle_wahoo_maps(self):
        """GET /api/wahoo/maps - {ready (toolchain installed), missing, tiles (the ELEMNT's, when
        it's on the cable; `sommet` = built by Sommet), usb}."""
        _c, out, err = run_tool("wahoo_maps.py", ["check"], timeout=30)
        check = self._parse_last_json_line(out) or {"ok": False, "error": err.strip()}
        payload = {"ok": bool(check.get("ok")), "ready": check.get("ready", False),
                   "missing": check.get("missing", []), "tiles": [], "usb": False}
        with self.WAHOO_PAGES_LOCK:
            _c, out, err = run_tool("wahoo_maps.py", ["status"], timeout=180)
        st = self._parse_last_json_line(out) or {}
        if st.get("ok"):
            payload.update(tiles=st.get("tiles", []), usb=True)
        else:
            payload["deviceError"] = st.get("error") or err.strip()
        self._send_json(200, payload)

    def _handle_wahoo_maps_tiles(self, body):
        """POST /api/wahoo/maps/tiles {gpx, marginKm?} - the zoom-8 tiles a route needs."""
        body = body or {}
        gpx = body.get("gpx") or ""
        if "<gpx" not in gpx:
            self._send_json(400, {"ok": False, "error": "no GPX"})
            return
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "route.gpx")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(gpx)
            _c, out, err = run_tool("wahoo_maps.py", ["tiles", path, "--margin-km",
                                                       str(float(body.get("marginKm") or 10))], timeout=60)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip()}
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_wahoo_maps_start(self, kind, body):
        """POST /api/wahoo/maps/update {tiles: ["130/86", ...]} - build + install, detached.
        POST /api/wahoo/maps/setup - install the map toolchain, detached."""
        global _WAHOO_MAPS_JOB
        job = _WAHOO_MAPS_JOB
        if job and job["proc"].poll() is None:
            self._send_json(409, {"ok": False, "error": "a map job is already running", "kind": job["kind"]})
            return
        # The packaged helper is its own Python: it runs a tool only behind "--tool" (run_tool).
        args = [PYTHON, *(["--tool"] if FROZEN else []), str(TOOLS_DIR / "wahoo_maps.py"), kind]
        tiles = []
        if kind == "update":
            tiles = self._wahoo_tiles((body or {}).get("tiles"))
            if not tiles:
                self._send_json(400, {"ok": False, "error": "no tiles"})
                return
            # Said now: the job runs detached, and its error only shows in GPS settings.
            _code, out, err = run_tool("wahoo_maps.py", ["cable"], timeout=60)
            cable = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "no answer"}
            if not cable.get("ok"):
                self._send_json(502, {"ok": False, "error": cable.get("error")})
                return
            args += tiles
        out_dir = Path.home() / "SommetBackups" / "wahoo"
        out_dir.mkdir(parents=True, exist_ok=True)
        progress, log = out_dir / "maps-job.json", out_dir / "maps-job.log"
        for f in (progress, log):
            try:
                f.unlink()
            except OSError:
                pass
        args += ["--progress", str(progress)]
        try:
            with open(log, "w") as lf:
                proc = subprocess.Popen(args, cwd=str(TOOLS_DIR), stdin=subprocess.DEVNULL, stdout=lf,
                                        stderr=subprocess.STDOUT, start_new_session=True)
        except Exception as e:  # noqa: BLE001
            self._send_json(500, {"ok": False, "error": "could not start: %s" % e})
            return
        _WAHOO_MAPS_JOB = {"kind": kind, "proc": proc, "progress": str(progress), "log": str(log),
                           "started": int(time.time()), "tiles": tiles}
        self._send_json(200, {"ok": True, "kind": kind, "tiles": tiles})

    def _handle_wahoo_maps_job(self):
        """GET /api/wahoo/maps/job - {running, kind, stage, tiles, error, step (latest log line)}."""
        job = _WAHOO_MAPS_JOB
        if not job:
            self._send_json(200, {"ok": True, "running": False})
            return
        running = job["proc"].poll() is None
        out = {"ok": True, "running": running, "kind": job["kind"], "tiles": job["tiles"],
               "started": job["started"]}
        try:
            with open(job["progress"]) as fh:
                out.update(json.load(fh))
        except (OSError, ValueError):
            pass
        step, result = "", None
        try:
            with open(job["log"], errors="replace") as fh:
                lines = [ln.strip() for ln in fh.readlines()[-200:]]
            for ln in lines:
                if ln.startswith("{") and ln.endswith("}"):
                    try:
                        result = json.loads(ln)
                    except ValueError:
                        pass
                elif ln.startswith(("INFO:# ", "INFO:+ ", "wahoo_maps:")):
                    step = ln.split(":", 1)[1].lstrip("#+ ").strip()
        except OSError:
            pass
        out["step"] = step
        if not running and result is not None:
            out["result"] = result
            if not result.get("ok"):
                out.setdefault("error", result.get("error"))
                out["stage"] = "error"
            elif job["kind"] == "setup":
                out["stage"] = "done"
        self._send_json(200, out)

    def _handle_wahoo_maps_restore(self, body):
        """POST /api/wahoo/maps/restore {tiles} - put Wahoo's original tiles back."""
        tiles = self._wahoo_tiles((body or {}).get("tiles"))
        if not tiles:
            self._send_json(400, {"ok": False, "error": "no tiles"})
            return
        with self.WAHOO_PAGES_LOCK:
            _c, out, err = run_tool("wahoo_maps.py", ["restore"] + tiles, timeout=120)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip()}
        self._send_json(200 if payload.get("ok") else 502, payload)

    # The ELEMNT keeps FTP / max HR / weight / height (no LTHR, no MAP); gender and birthday
    # aren't wired yet (see tools/wahoo_profile.py).
    _WAHOO_COMPARE_FIELDS = ("ftp", "max_hr", "weight", "height")

    def _handle_wahoo_profile_compare(self, body):
        """POST /api/wahoo/profile/compare {athlete_id?, api_key?} - {device, intervals, diff} like
        the Bryton / Magene ones, the ELEMNT read over the cable or Bluetooth (wahoo_profile.py)."""
        body = body or {}
        with self.WAHOO_PAGES_LOCK:
            code, out, err = run_tool("wahoo_profile.py", ["read"], timeout=120)
        prof = self._parse_last_json_line(out) or {}
        if not prof.get("ok"):
            self._send_json(502, {"ok": False, "error": prof.get("error") or err.strip() or "could not read the ELEMNT"})
            return
        device = {f: prof.get(f) for f in self._WAHOO_COMPARE_FIELDS}
        intervals = None
        aid, akey = body.get("athlete_id"), body.get("api_key")
        if aid and akey:
            c2, o2, _e2 = run_tool("intervals_athlete.py", ["get", str(aid), str(akey)])
            if c2 == 0:
                intervals = json.loads(o2)
        diff = []
        if intervals:
            for f in self._WAHOO_COMPARE_FIELDS:
                dv, iv = device.get(f), intervals.get(f)
                if dv is None or iv is None:
                    continue
                same = abs(dv - iv) < 0.5 if f in ("weight", "height") else dv == iv
                if not same:
                    diff.append({"field": f, "device": dv, "intervals": iv})
        self._send_json(200, {"ok": True, "device": device, "intervals": intervals, "diff": diff,
                              "via": prof.get("via")})

    def _handle_wahoo_profile_apply(self, body):
        """POST /api/wahoo/profile/apply {direction, fields, athlete_id?, api_key?} - 'to_device'
        writes FTP / max HR / weight / height to the ELEMNT (zone ceilings scaled with FTP / max
        HR). 'to_intervals' is refused: devices never write to intervals.icu."""
        body = body or {}
        direction = body.get("direction")
        fields = {k: v for k, v in (body.get("fields") or {}).items()
                  if k in self._WAHOO_COMPARE_FIELDS and v is not None}
        if not fields:
            self._send_json(400, {"ok": False, "error": "no fields to apply"})
            return
        if direction == "to_device":
            with self.WAHOO_PAGES_LOCK:
                code, out, err = run_tool("wahoo_profile.py", ["write"], timeout=180,
                                          stdin=json.dumps(fields))
            res = self._parse_last_json_line(out) or {}
            if not res.get("ok"):
                self._send_json(502, {"ok": False, "error": res.get("error") or err.strip() or "device write failed"})
                return
            self._send_json(200, {"ok": True, "written": fields, "via": res.get("via")})
            return
        if direction == "to_intervals":
            # One direction only (André, 2026-10-27): intervals.icu writes to devices, a device
            # never writes to intervals.icu.
            self._send_json(400, {"ok": False, "error": "Sommet doesn't write device values to intervals.icu"})
            return
        self._send_json(400, {"ok": False, "error": f"unknown direction {direction!r}"})

    def _handle_bryton_info(self):
        """GET /api/bryton/info - the connected Bryton's identity, firmware versions and lifetime
        totals, read from its on-disk System/*.ini (tools/bryton_info.py). Read-only; 404 when no
        Bryton is mounted. Same _bryton_mount() discovery as the profile/workout handlers."""
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        code, out, err = run_tool("bryton_info.py", ["read", mount])
        try:
            payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {"ok": False}
        except (json.JSONDecodeError, IndexError):
            payload = {"ok": False, "error": "bryton_info.py produced no JSON", "stderr": err}
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_bryton_ee(self, update, body):
        """The Bryton's GPS prediction data (System/AssitOff.alp + date.txt, tools/bryton_ee.py).
        GET /api/bryton/ee -> what the device holds and until when. POST /api/bryton/ee/update
        {"confirm": bool} -> downloads u-blox's 14-day file and, with confirm, writes it and its
        date (backup first; refused unless the device already holds the same kind of file)."""
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        args = ["status", "--mount", mount] if not update else \
            ["update", "--mount", mount] + (["--write"] if _flag(body, "confirm") else [])
        code, out, err = run_tool("bryton_ee.py", args, timeout=90)
        try:
            payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {"ok": False}
        except (json.JSONDecodeError, IndexError):
            payload = {"ok": False, "error": "bryton_ee.py produced no JSON", "stderr": err}
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_bryton_profile_compare(self, body):
        """POST /api/bryton/profile/compare {athlete_id?, api_key?}. Returns the device profile,
        the intervals.icu thresholds (when creds are given), and the list of fields that differ."""
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        code, out, err = run_tool("bryton_profile.py", ["read", mount])
        if code != 0:
            self._send_json(502, {"ok": False, "error": "could not read device profile", "stderr": err})
            return
        device = json.loads(out)

        intervals = None
        aid, akey = (body or {}).get("athlete_id"), (body or {}).get("api_key")
        if aid and akey:
            c2, o2, _e2 = run_tool("intervals_athlete.py", ["get", str(aid), str(akey)])
            if c2 == 0:
                intervals = json.loads(o2)

        diff = []
        if intervals:
            for f in self._BRYTON_COMPARE_FIELDS:
                dv, iv = device.get(f), intervals.get(f)
                if dv is None or iv is None:
                    continue
                # weight is a float; treat <0.5 kg apart as equal so 91.2 vs 92 can still show
                same = abs(dv - iv) < 0.5 if f == "weight" else dv == iv
                if not same:
                    diff.append({"field": f, "device": dv, "intervals": iv})
        self._send_json(200, {"ok": True, "mount": mount, "device": device,
                              "intervals": intervals, "diff": diff})

    def _handle_bryton_profile_apply(self, body):
        """POST /api/bryton/profile/apply {direction, fields, athlete_id?, api_key?}.
        direction 'to_device' writes fields into Profile.bin; 'to_intervals' is refused (devices
        never write to intervals.icu). `fields` is {name: value}."""
        body = body or {}
        direction = body.get("direction")
        fields = body.get("fields") or {}
        if not fields:
            self._send_json(400, {"ok": False, "error": "no fields to apply"})
            return

        if direction == "to_device":
            mount = self._bryton_mount()
            if not mount:
                self._send_json(404, {"ok": False, "error": "no Bryton connected"})
                return
            args = ["write", mount]
            for name in ("ftp", "lthr", "max_hr", "map", "weight", "height", "gender", "age", "rest_hr"):
                if name in fields and fields[name] is not None:
                    args += [f"--{name.replace('_', '-')}", str(fields[name])]
            code, out, err = run_tool("bryton_profile.py", args)
            if code != 0:
                self._send_json(502, {"ok": False, "error": err.strip() or "device write failed"})
                return
            self._send_json(200, {"ok": True, "written": out.strip()})
            return

        if direction == "to_intervals":
            # One direction only (André, 2026-10-27): intervals.icu writes to devices, a device
            # never writes to intervals.icu.
            self._send_json(400, {"ok": False, "error": "Sommet doesn't write device values to intervals.icu"})
            return

        self._send_json(400, {"ok": False, "error": f"unknown direction {direction!r}"})

    @staticmethod
    def _bryton_plan_path(mount: str, name: str) -> str:
        """Sanitise a workout name into a .fit path under the device's planned-workout folder."""
        safe = "".join(c for c in (name or "Workout") if c.isalnum() or c in " -_").strip()[:40]
        folder = os.path.join(mount, "System", "Plan", "Cycling")
        return os.path.join(folder, (safe or "Workout") + ".fit")

    def _handle_bryton_route(self, body):
        """POST /api/bryton/route {gpx, name?}. Install a route into the connected Bryton's
        "Follow Track" list by writing the device's own binary track trio into <mount>/Tracks:
        <name>.track + <name>.smy + empty <name>.tinfo (tools/bryton_track.py). Reverse-engineered
        and HARDWARE-CONFIRMED on an Aero 60 (2026-09-24) - a raw GPX in PlanTrip does NOT register;
        the device reads Tracks/*.track for Follow Track. Sibling of /api/bryton/workout (same
        _bryton_mount discovery), read-only elsewhere on the device."""
        body = body or {}
        gpx = body.get("gpx")
        if not gpx or "<gpx" not in gpx or ("<trkpt" not in gpx and "<rtept" not in gpx):
            self._send_json(400, {"ok": False, "error": "a GPX with track/route points is required"})
            return
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        name = body.get("name") or "Route"
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False, encoding="utf-8") as tf:
            tf.write(gpx)
            tmp = tf.name
        try:
            code, out, err = run_tool("bryton_track.py",
                                      [tmp, "--out-dir", os.path.join(mount, "Tracks"),
                                       "--name", str(name)])
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if code != 0:
            self._send_json(502, {"ok": False, "error": err.strip() or "could not build track"})
            return
        # bryton_track.py sanitises the name the same way, so echo the file it wrote.
        safe = "".join(c for c in name if c.isalnum() or c in " -_").strip()[:40] or "Route"
        self._send_json(200, {"ok": True, "file": safe + ".track",
                              "detail": out.strip(),
                              "note": "power-cycle the Aero 60, then find it under Follow Track"})

    def _handle_bryton_workout(self, body):
        """POST /api/bryton/workout {workout, name?}. Convert one workout in the project schema
        (absolute watts/bpm) to a Bryton .fit and write it to System/Plan/Cycling. The watts/bpm ->
        % conversion uses the DEVICE'S OWN FTP/Max HR/LTHR (read from Profile.bin) so the target the
        watch computes matches what was planned. tools/bryton_from_intervals.py + bryton_workout.py."""
        body = body or {}
        workout = body.get("workout")
        if not workout:
            self._send_json(400, {"ok": False, "error": "no workout"})
            return
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        code, out, _err = run_tool("bryton_profile.py", ["read", mount])
        prof = json.loads(out) if code == 0 else {}
        name = body.get("name") or workout.get("name") or "Workout"
        out_path = self._bryton_plan_path(mount, name)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(workout, tf)
            tmp = tf.name
        try:
            args = [tmp, "-o", out_path]
            for flag, key in (("--ftp", "ftp"), ("--max-hr", "max_hr"), ("--lthr", "lthr")):
                if prof.get(key):
                    args += [flag, str(prof[key])]
            code, out, err = run_tool("bryton_from_intervals.py", args)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if code != 0:
            self._send_json(502, {"ok": False, "error": err.strip() or "conversion failed"})
            return
        self._send_json(200, {"ok": True, "file": os.path.basename(out_path), "detail": out.strip()})

    def _handle_bryton_workout_native(self, body):
        """POST /api/bryton/workout/native {workout}. `workout` is already a Bryton-native dict
        ({name, unit, based_on, interval_mode, steps:[{intensity,duration,low,high}]}) - what the
        Bryton Workout Builder produces (targets typed straight in %/rpm/km-h). Encoded as-is and
        written to System/Plan/Cycling. tools/bryton_workout.py encode."""
        body = body or {}
        workout = body.get("workout")
        if not workout or not workout.get("steps"):
            self._send_json(400, {"ok": False, "error": "empty workout"})
            return
        mount = self._bryton_mount()
        if not mount:
            self._send_json(404, {"ok": False, "error": "no Bryton connected"})
            return
        out_path = self._bryton_plan_path(mount, workout.get("name"))
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(workout, tf)
            tmp = tf.name
        try:
            code, out, err = run_tool("bryton_workout.py", ["encode", tmp, out_path])
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        if code != 0:
            self._send_json(502, {"ok": False, "error": err.strip() or "encode failed"})
            return
        self._send_json(200, {"ok": True, "file": os.path.basename(out_path)})

    def _handle_magene_fields(self):
        """GET /api/magene/fields - the C406 data-field catalogue, grouped like the OneLap picker
        ({group, fields:[{code, name}]}), for the data-screen editor. Pure data, no BLE:
        tools/magene_pages.py fields."""
        code, out, err = run_tool("magene_pages.py", ["fields"], timeout=15)
        try:
            groups = json.loads(out)
        except json.JSONDecodeError:
            self._send_json(502, {"ok": False, "error": err.strip() or "no field catalogue"})
            return
        self._send_json(200, {"ok": True, "groups": groups})

    def _handle_magene_devices(self):
        """GET /api/magene/devices - Magene C406 (Pro) bike computers advertising over BLE right
        now. tools/magene_import.py --list (a ~6s BLE scan; the C406 has no USB data mode, so BLE
        is the only import path). Returns {ok, devices:[{kind:"c406", name, address, rssi}]} - no
        ride count here (that needs a connect; the client fetches /api/magene/rides for that)."""
        code, out, err = run_tool("magene_import.py", ["--list"], timeout=30)
        try:
            payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {"ok": False}
        except (json.JSONDecodeError, IndexError):
            payload = {"ok": False, "error": "magene_import.py produced no JSON", "stderr": err}
        # Tag each with the library source kind so the client's model matches the MTP one.
        for d in payload.get("devices", []):
            d["kind"] = "c406"
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_magene_rides(self):
        """GET /api/magene/rides?address=ADDR - ride files stored on that C406 (a BLE connect +
        ride-list). Returns {ok, files:[NAME]} using the same timestamp filenames the MTP path
        uses (YYYY-MM-DD-HH-MM-SS.fit), so the client's sync-history/dedup logic is identical."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        address = query.get("address", [None])[0]
        if not address:
            self._send_json(400, {"ok": False, "error": "address required"})
            return
        code, out, err = run_tool("magene_import.py", ["--rides", address], timeout=60)
        try:
            payload = json.loads(out.strip().splitlines()[-1]) if out.strip() else {"ok": False}
        except (json.JSONDecodeError, IndexError):
            self._send_json(502, {"ok": False, "error": "magene_import.py produced no JSON",
                                   "stderr": err})
            return
        files = [r.get("name") for r in payload.get("rides", []) if r.get("name")]
        self._send_json(200 if payload.get("ok") else 502,
                        {"ok": payload.get("ok", False), "files": files})

    def _bike_activities_from_fits(self, pulled, kind):
        """Decode pulled ride .fit files ({name, path}) into the library's bike-activity shape
        (summary + GPX track + the FIT itself), tagged `kind`. Shared by the Bluetooth bike
        computers (Magene C406, Bryton Aero 60)."""
        activities = []
        for item in pulled:
            fit_path = item["path"]
            gpx_path = fit_path + ".gpx"
            dcode, dout, _derr = run_tool("fit_decode.py", [fit_path, "--gpx", gpx_path])
            if dcode != 0 or not dout.strip():
                continue
            try:
                summary = json.loads(dout.strip().splitlines()[-1])
            except (json.JSONDecodeError, IndexError):
                continue
            gpx_text = ""
            if summary.get("trackPoints"):
                try:
                    with open(gpx_path) as fh:
                        gpx_text = fh.read()
                except OSError:
                    pass
            try:
                with open(fit_path, "rb") as fh:
                    fit_b64 = base64.b64encode(fh.read()).decode("ascii")
            except OSError:
                fit_b64 = ""
            activities.append({
                "kind": kind,                     # the library source tag
                "external_id": item["name"],      # the .fit filename, unique per ride
                "sport": summary.get("sport"),
                "subSportCode": summary.get("subSportCode"),
                "startTime": summary.get("startTime"),
                "durationSeconds": summary.get("durationSeconds"),
                "movingSeconds": summary.get("movingSeconds"),     # timer time (sync/06)
                "distanceMeters": summary.get("distanceMeters"),
                "ascentMeters": summary.get("ascentMeters"),
                "energyKcal": summary.get("energyKcal"),
                "gpx": gpx_text,                   # empty for indoor/no-GPS rides
                "fit": fit_b64,                    # the device's own FIT, for intervals.icu upload
            })
        return activities

    def _handle_brytonble_rides(self):
        """GET /api/brytonble/rides?address=ADDR - rides on the Aero 60 the phone hasn't synced
        yet, as {ok, files:[yyMMddHHmmss.fit]} - the same names a cable import uses."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        address = query.get("address", [None])[0]
        if not address:
            self._send_json(400, {"ok": False, "error": "address required"})
            return
        payload = self._magene_run("bryton_ble.py", ["rides", "--address", address], timeout=90)
        files = [r.get("name") for r in payload.get("rides", []) if r.get("name")]
        self._send_json(200 if payload.get("ok") else 502,
                        {"ok": payload.get("ok", False), "files": files, "error": payload.get("error")})

    def _handle_wahooble_rides(self):
        """GET /api/wahooble/rides - the ride files on the Wahoo ELEMNT, read over Bluetooth
        ({ok, files}), the same names the cable import sees (/sdcard/exports)."""
        with self.WAHOO_PAGES_LOCK:
            _c, out, err = run_tool("wahoo_ble_files.py", ["rides"], timeout=120)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "no answer"}
        self._send_json(200 if payload.get("ok") else 502,
                        {"ok": payload.get("ok", False), "files": payload.get("files", []),
                         "error": payload.get("error")})

    def _handle_wahooble_import(self, body=None):
        """POST /api/wahooble/import {files:[{name}]} - pull those rides off the ELEMNT over
        Bluetooth and decode them, tagged "wahoo" like the cable import (one sync history)."""
        body = body or {}
        files = body.get("files")
        if not isinstance(files, list) or not files:
            self._send_json(400, {"ok": False, "error": "no files"})
            return
        with tempfile.TemporaryDirectory() as tmpdir:
            with self.WAHOO_PAGES_LOCK:
                code, out, err = run_tool("wahoo_ble_files.py", ["fetch", tmpdir, "--only-stdin"],
                                          timeout=1800, stdin=json.dumps({"files": files}))
            res = self._parse_last_json_line(out) or {}
            if not res.get("ok"):
                self._send_json(502, {"ok": False, "error": res.get("error") or "ELEMNT pull failed",
                                       "stderr": (err or "")[-400:]})
                return
            activities = self._bike_activities_from_fits(res.get("copied", []), "wahoo")
            self._send_json(200, {"ok": True, "activities": activities, "count": len(activities)})

    def _handle_brytonble_import(self, body=None):
        """POST /api/brytonble/import {address, files:[{name}]} - pull those rides over Bluetooth
        and decode them (tagged "bryton", like a cable import, so each ride is imported once)."""
        body = body or {}
        address = body.get("address")
        if not address:
            self._send_json(400, {"ok": False, "error": "address required"})
            return
        with tempfile.TemporaryDirectory() as tmpdir:
            args = ["pull", "--address", address, "--dest", tmpdir]
            stdin = None
            if isinstance(body.get("files"), list):
                args.append("--only-stdin")
                stdin = json.dumps({"files": body["files"]})
            code, out, err = run_tool("bryton_ble.py", args, timeout=600, stdin=stdin)
            res = self._parse_last_json_line(out) or {}
            if not res.get("ok"):
                self._send_json(502, {"ok": False, "error": res.get("error") or "Bryton pull failed",
                                       "stderr": (err or "")[-400:]})
                return
            activities = self._bike_activities_from_fits(res.get("copied", []), "bryton")
            self._send_json(200, {"ok": True, "activities": activities, "count": len(activities)})

    def _handle_magene_import(self, body=None):
        """Pull ride .fit files off a Magene C406 over BLE and decode each to a summary + GPX
        track (tools/magene_import.py + fit_decode.py). Same activity shape and source tag
        ("c406") as the MTP bike-computer import - see _handle_mtp_import - so the client's library
        insert/dedup path is shared. The BLE address is required (rides live behind a connect).

        POST /api/magene/import {"address":ADDR, "files":[{"name"}]} - pull ONLY those files
        (incremental sync). Omit "files" to pull every ride on the device.
        GET  /api/magene/import?address=ADDR[&since=NAME] - pull all (optionally newer than NAME)."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        address = (body or {}).get("address") or query.get("address", [None])[0]
        since = query.get("since", [None])[0]
        if not address:
            self._send_json(400, {"ok": False, "error": "address required"})
            return
        stdin = None
        with tempfile.TemporaryDirectory() as tmpdir:
            pull_args = ["--pull", tmpdir, "--address", address]
            if body and isinstance(body.get("files"), list):
                pull_args.append("--only-stdin")
                stdin = json.dumps({"files": body["files"]})
            elif since:
                pull_args += ["--since", since]
            code, out, err = run_tool("magene_import.py", pull_args, timeout=600, stdin=stdin)
            try:
                pulled = (json.loads(out.strip().splitlines()[-1]).get("copied", [])
                          if out.strip() else [])
            except (json.JSONDecodeError, IndexError):
                self._send_json(502, {"ok": False, "error": "Magene pull failed",
                                       "raw_output": out, "stderr": err})
                return
            activities = self._bike_activities_from_fits(pulled, "c406")
            self._send_json(200, {"ok": True, "activities": activities, "count": len(activities)})

    def _magene_address(self, body):
        """The C406's BLE address: the one the client passes (it scanned already), else a fresh
        scan picks the first C406 in range. None when nothing is advertising."""
        addr = (body or {}).get("address")
        if addr:
            return addr
        _code, out, _err = run_tool("magene_import.py", ["--list"], timeout=30)
        info = self._parse_last_json_line(out) or {}
        devices = info.get("devices") or []
        return devices[0]["address"] if devices else None

    def _magene_run(self, script, args, timeout=90):
        code, out, err = run_tool(script, args, timeout=timeout)
        payload = self._parse_last_json_line(out)
        if payload is None:
            payload = {"ok": False, "error": f"{script} produced no JSON",
                       "stderr": (err or "")[-400:]}
        return payload

    def _magene_no_device(self):
        self._send_json(404, {"ok": False, "error": "No Magene found - wake the C406 and keep it "
                                                    "close (it must not be connected to a phone)."})

    def _handle_magene_device(self, body):
        """POST /api/magene/device {"action", "address"?, ...params} - device control over BLE,
        decoded from the OneLap app (tools/magene_device.py): battery / info / status (+syncClock)
        / set-time / set-timezone / altitude / read-profile / set-profile / read-settings /
        set-settings. set-profile takes sex/age/height/maxHr/lthr/ftp/weight/bikeWeight and changes
        only the fields given; set-settings takes {"settings": {name: value}} likewise."""
        body = body or {}
        action = body.get("action")
        if not action:
            self._send_json(400, {"ok": False, "error": "action required"})
            return
        address = self._magene_address(body)
        if not address:
            self._magene_no_device()
            return
        args = [action, "--address", address]
        if body.get("syncClock"):
            args.append("--sync-clock")
        flagmap = {"offsetSeconds": "--offset-seconds", "sex": "--sex", "age": "--age",
                   "height": "--height", "maxHr": "--max-hr", "lthr": "--lthr", "ftp": "--ftp",
                   "weight": "--weight", "bikeWeight": "--bike-weight"}
        for key, flag in flagmap.items():
            if body.get(key) is not None:
                args += [flag, str(body[key])]
        # set-settings: {"settings": {name: value}} - only these change (read-modify-write).
        for name, value in (body.get("settings") or {}).items():
            args += ["--set", f"{name}={int(value)}"]
        # write-pages: {"pages": [[code, ...], ...]} (tools/magene_pages.py validates).
        if body.get("pages") is not None:
            args += ["--pages", json.dumps(body["pages"])]
        payload = self._magene_run("magene_device.py", args)
        payload["address"] = address
        self._send_json(200 if payload.get("ok") else 502, payload)

    # Magene profile -> the Bryton dialog's field names, so BrytonProfileDialog is reused as-is
    # (same 1 = male / 0 = female gender encoding on both devices and intervals_athlete.py).
    _MAGENE_TO_COMMON = {"sex": "gender", "age": "age", "height": "height", "maxHr": "max_hr",
                         "lthr": "lthr", "ftp": "ftp", "weight": "weight"}

    def _handle_magene_profile_compare(self, body):
        """POST /api/magene/profile/compare {address?, athlete_id?, api_key?} - same response
        shape as /api/bryton/profile/compare: {device, intervals, diff}. `device_profile` (the
        profile the client already read in its one-connection `hello`) skips the BLE read - every
        extra connection shows on the C406 as a drop/reconnect (André, 2026-09-25)."""
        body = body or {}
        prof = body.get("device_profile")
        address = body.get("address")
        if not prof:
            address = self._magene_address(body)
            if not address:
                self._magene_no_device()
                return
            read = self._magene_run("magene_device.py", ["read-profile", "--address", address])
            prof = read.get("profile")
            if not read.get("ok") or not prof:
                self._send_json(502, {"ok": False, "error": "could not read the Magene profile"})
                return
        device = {common: prof.get(mk) for mk, common in self._MAGENE_TO_COMMON.items()}
        intervals = None
        aid, akey = body.get("athlete_id"), body.get("api_key")
        if aid and akey:
            c2, o2, _e2 = run_tool("intervals_athlete.py", ["get", str(aid), str(akey)])
            if c2 == 0:
                intervals = json.loads(o2)
        diff = []
        if intervals:
            for f in self._BRYTON_COMPARE_FIELDS:
                dv, iv = device.get(f), intervals.get(f)
                if dv is None or iv is None:
                    continue
                same = abs(dv - iv) < 0.5 if f == "weight" else dv == iv
                if not same:
                    diff.append({"field": f, "device": dv, "intervals": iv})
        self._send_json(200, {"ok": True, "address": address, "device": device,
                              "intervals": intervals, "diff": diff})

    def _handle_magene_profile_apply(self, body):
        """POST /api/magene/profile/apply {direction, fields, address?, athlete_id?, api_key?} -
        same contract as the Bryton one. 'to_device' writes only the given fields to the C406;
        any other direction goes to the Bryton handler, which refuses it."""
        body = body or {}
        fields = body.get("fields") or {}
        if not fields:
            self._send_json(400, {"ok": False, "error": "no fields to apply"})
            return
        if body.get("direction") != "to_device":
            self._handle_bryton_profile_apply(body)
            return
        address = self._magene_address(body)
        if not address:
            self._magene_no_device()
            return
        args = ["set-profile", "--address", address]
        flag = {"gender": "--sex", "age": "--age", "height": "--height", "max_hr": "--max-hr",
                "lthr": "--lthr", "ftp": "--ftp", "weight": "--weight"}
        for name, value in fields.items():
            if name in flag and value is not None:
                args += [flag[name], str(value)]
        payload = self._magene_run("magene_device.py", args)
        self._send_json(200 if payload.get("ok") else 502, payload)

    # --- Bryton Aero 60 over Bluetooth (tools/bryton_ble.py; André, 2026-09-26). Same shapes as
    # the Magene endpoints so Home's profile-sync flow is shared. The device only advertises
    # while it isn't connected to the phone app.
    def _handle_brytonble_devices(self):
        """GET /api/brytonble/devices - Aero 60s advertising now (~8 s scan)."""
        payload = self._magene_run("bryton_ble.py", ["scan"], timeout=40)
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_brytonble_device(self, body):
        """POST /api/brytonble/device {action: "hello", address} - ONE connection: battery,
        profile (height/weight/birthday/FTP/MHR/LTHR/MAP) and settings."""
        body = body or {}
        address = body.get("address")
        action = body.get("action")
        if action not in ("hello", "set-settings") or not address:
            self._send_json(400, {"ok": False, "error": "need action hello|set-settings and an address"})
            return
        if action == "set-settings":
            code, out, err = run_tool("bryton_ble.py", ["set-settings", "--address", address],
                                      timeout=90, stdin=json.dumps(body.get("settings") or {}))
            payload = self._parse_last_json_line(out) or {"ok": False, "error": (err or "no answer")[-300:]}
        else:
            payload = self._magene_run("bryton_ble.py", ["hello", "--address", address], timeout=90)
        self._send_json(200 if payload.get("ok") else 502, payload)

    _BRYTONBLE_FIELDS = ("ftp", "lthr", "max_hr", "map", "weight", "height")

    def _handle_brytonble_profile_compare(self, body):
        """POST /api/brytonble/profile/compare {address, device_profile, athlete_id, api_key} -
        {device, intervals, diff} like the Magene/Bryton ones. `device_profile` is the profile the
        card's hello already read (no second connection). Age/gender aren't compared: the Aero 60
        stores a birthday, and writing it isn't wired yet."""
        body = body or {}
        prof = body.get("device_profile") or {}
        if not prof and body.get("address"):
            read = self._magene_run("bryton_ble.py", ["hello", "--address", body["address"]], timeout=90)
            if not read.get("ok"):
                self._send_json(502, {"ok": False, "error": read.get("error") or "could not read the Bryton"})
                return
            prof = read.get("profile") or {}
        device = {f: prof.get(f) for f in self._BRYTONBLE_FIELDS}
        intervals = None
        aid, akey = body.get("athlete_id"), body.get("api_key")
        if aid and akey:
            c2, o2, _e2 = run_tool("intervals_athlete.py", ["get", str(aid), str(akey)])
            if c2 == 0:
                intervals = json.loads(o2)
        diff = []
        if intervals:
            for f in self._BRYTONBLE_FIELDS:
                dv, iv = device.get(f), intervals.get(f)
                if dv is None or iv is None:
                    continue
                same = abs(dv - iv) < 0.5 if f in ("weight", "height") else dv == iv
                if not same:
                    diff.append({"field": f, "device": dv, "intervals": iv})
        self._send_json(200, {"ok": True, "address": body.get("address"), "device": device,
                              "intervals": intervals, "diff": diff})

    def _handle_brytonble_profile_apply(self, body):
        """POST /api/brytonble/profile/apply {direction, fields, address} - 'to_device' writes the
        given fields over Bluetooth (bounds-checked in the tool); any other direction goes to the
        Bryton handler, which refuses it."""
        body = body or {}
        fields = body.get("fields") or {}
        if not fields:
            self._send_json(400, {"ok": False, "error": "no fields to apply"})
            return
        if body.get("direction") != "to_device":
            self._handle_bryton_profile_apply(body)
            return
        address = body.get("address")
        if not address:
            self._send_json(400, {"ok": False, "error": "no Bryton address"})
            return
        args = ["set-profile", "--address", address]
        flag = {"ftp": "--ftp", "lthr": "--lthr", "max_hr": "--max-hr", "map": "--map",
                "weight": "--weight", "height": "--height"}
        for name, value in fields.items():
            if name in flag and value is not None:
                args += [flag[name], str(int(round(value)) if name in ("ftp", "lthr", "max_hr", "map") else value)]
        payload = self._magene_run("bryton_ble.py", args, timeout=90)
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_magene_route(self, body):
        """POST /api/magene/route {gpx, name?, address?} - send a GPX to the C406 as its (single)
        navigation route (tools/magene_route.py; replaces whatever route it held)."""
        body = body or {}
        gpx = body.get("gpx")
        if not gpx:
            self._send_json(400, {"ok": False, "error": "no gpx"})
            return
        address = self._magene_address(body)
        if not address:
            self._magene_no_device()
            return
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as tf:
            tf.write(gpx)
            tmp = tf.name
        try:
            payload = self._magene_run("magene_route.py",
                                       ["send", "--address", address, "--gpx", tmp,
                                        "--name", body.get("name") or "Route"], timeout=600)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_magene_workout(self, body, native=False):
        """POST /api/magene/workout {workout, name?, address?} - same body as /api/bryton/workout
        (project schema, watts); the TSS shown on the C406 uses the device's own FTP.
        POST /api/magene/workout/native - same, but `workout` is the workout builder's own payload
        (the one it posts to /api/bryton/workout/native): %FTP or cadence, time steps only.
        tools/magene_workout.py."""
        body = body or {}
        workout = body.get("workout")
        if not workout:
            self._send_json(400, {"ok": False, "error": "no workout"})
            return
        address = self._magene_address(body)
        if not address:
            self._magene_no_device()
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(workout, tf)
            tmp = tf.name
        try:
            args = ["send", tmp, "--address", address]
            if native:
                args.append("--native")
            if body.get("name"):
                args += ["--name", body["name"]]
            payload = self._magene_run("magene_workout.py", args, timeout=300)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_activities_legacy(self):
        """The Ambit1/2 path for GET /api/activities - tools/legacy_link.py's `logs`
        (openambit's PMEM 2.0 log read, the only implementation of this older protocol in
        the project - see tools/vendor/ambit_legacy_cli/). Real, hardware-tested 2026-08-22
        against André's Ambit1 (0 logs currently on that watch - the code path runs clean,
        content itself is unverified beyond that). GPX only for now: no FIT encoder exists
        yet for this family's log format, so fit_base64 is always null - same "real GPS
        track, no FIT" shape ActivityService already tolerates from tools/gps_track_pod.py.
        known_count/mark_synced (query params on the SBEM path above) don't apply here: the
        legacy log read has no partial-skip or synced-flag mechanism in this project yet.

        The whole-watch log read scales with activity count (a real Ambit2 with 32 moves
        outran the old 120s inner timeout, 2026-08-26); legacy_link.py's logs() now allows
        30 min, so give run_tool a matching outer budget, not the 180s default."""
        with tempfile.TemporaryDirectory() as tmpdir:
            code, out, err = run_tool("legacy_link.py", ["logs", tmpdir], timeout=1830)
            if code != 0:
                self._send_json(502, {"ok": False, "raw_output": out, "stderr": err})
                return
            info = self._parse_last_json_line(out)
            if info is None or not info.get("ok"):
                self._send_json(502, {"ok": False, "error": "legacy_link.py logs produced "
                                       "no parseable JSON", "raw_output": out, "stderr": err})
                return
            activities = []
            for entry in info.get("logs", []):
                gpx_path = Path(entry["gpx_file"])
                gpx = gpx_path.read_text() if gpx_path.exists() else ""
                activities.append({
                    "index": entry["index"],
                    "gpx": self._enrich_legacy_gpx(gpx, entry),
                    "fit_base64": None,
                })
            clock_set = self._sync_clock_usb()
            self._send_json(200, {"ok": True, "activities": activities,
                                   "total_entries": info.get("total_entries", len(activities)),
                                   "device": device_key(), "raw_output": out,
                                   "clock_set": clock_set})

    @staticmethod
    def _enrich_legacy_gpx(gpx, entry):
        """The legacy CLI writes a bare lat/lon/time GPX, but ActivityService.parseGpx reads
        every summary stat (distance/duration/ascent/...) from a GPX <extensions> block -
        that's how the Ambit3/exercise_log.py path populates them. Without it an Ambit1/2
        activity shows a track but ZERO distance/duration/etc. (found 2026-08-26 on a real
        Ambit2 walk: 2.2 km / 26 min on the watch, blank in the app). The legacy `logs` index
        already carries all those numbers, so inject the same extensions here. Inserted before
        <trkseg> (a schema-valid trk position parseGpx reads regardless); no-op on an empty
        GPX or one that already has extensions."""
        if not gpx or "<extensions>" in gpx or "<trkseg>" not in gpx:
            return gpx
        fields = []
        dur = int(round(entry.get("duration_ms", 0) / 1000))
        if dur:
            fields.append("<duration>%d</duration>" % dur)
        for tag, key in (("distance", "distance_m"), ("ascent", "ascent_m"),
                          ("descent", "descent_m"), ("energy", "energy_consumption_kcal"),
                          ("sport_type", "activity_type"), ("avg_hr", "heartrate_avg_bpm"),
                          ("max_hr", "heartrate_max_bpm")):
            v = entry.get(key, 0)
            if v:
                fields.append("<%s>%s</%s>" % (tag, v, tag))
        if not fields:
            return gpx
        ext = "<extensions>" + "".join(fields) + "</extensions>"
        return gpx.replace("<trkseg>", ext + "<trkseg>", 1)

    def _handle_legacy_settings(self):
        """GET /api/legacy/settings - Ambit1/2 personal settings + waypoints, real read via
        tools/legacy_link.py's `settings` (openambit's PMEM 2.0 personal_settings_get).
        Deliberately a separate endpoint from /api/settings, not a branch inside it: that
        endpoint's schema (settings_write.py's Ambit3/Kailash field tables) doesn't apply to
        this much smaller, differently-shaped struct, and this family has no write path yet
        either (see the sommet-ambit12-settings-write memory) - hijacking the existing
        read+write Settings page would invite a write UI this protocol can't back up.
        Real, hardware-tested 2026-08-22 against André's Ambit1 (weight/birthyear/HR/etc
        all read correctly; 0 waypoints/routes currently on that watch)."""
        if not selected_is_legacy():
            self._send_json(409, {"ok": False, "error": "the selected/connected watch is "
                                   "not an Ambit1/2 - use /api/settings instead"})
            return
        code, out, err = run_tool("legacy_link.py", ["settings"])
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "legacy_link.py settings produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        # Reconstruct routes the same way _handle_nav_legacy() does. libambit never fills
        # `routes` on this family - it returns every point as a waypoint carrying a
        # route_name - so the CLI's own routes list is always empty and this endpoint used
        # to hand the Routes page routes:[] no matter what was on the watch. The page's
        # legacy card reads THIS endpoint (not /api/nav), so the reconstruction added for
        # /api/nav never reached the UI: a watch with two real routes still showed none.
        # Only fills a genuinely empty list, so a future firmware that does populate it wins.
        if info.get("ok") and not info.get("routes"):
            routes, _loose = self._legacy_route_groups(info.get("waypoints", []))
            if routes:
                # _legacy_route_groups() emits /api/nav's camelCase shape, which
                # RouteService::parseOnWatchRoutesJson() consumes. THIS endpoint has a
                # different contract: its routes[] come straight from ambit_legacy_cli, and
                # RoutesPage.qml's legacy card binds to those native snake_case names
                # (points_count / distance_m / altitude_asc_m / altitude_dec_m / points).
                # Handing it the camelCase shape left every field undefined in the delegate,
                # so a watch with two real routes still rendered nothing. Translate.
                info["routes"] = [{
                    "name": r["name"],
                    "waypoint_count": r["waypointCount"],
                    "points_count": r["pointCount"],
                    "distance_m": int(round(r["distanceMeters"])),
                    "altitude_asc_m": int(round(r["ascentMeters"])),
                    "altitude_dec_m": int(round(r["descentMeters"])),
                    "points": [{"lat": p["lat"], "lon": p["lon"],
                                "altitude_m": int(p["ele"] or 0)} for p in r["track"]],
                } for r in routes]
                info["routes_count"] = len(info["routes"])
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_legacy_sport_mode_write_presets(self, body):
        """POST /api/legacy/sport-modes/write-presets - Ambit1/2 only. Blind-overwrites the
        watch's sport modes with the same 19 factory presets openambit2 ships (see
        ambit_legacy_cli.c's own header comment: this family's driver has no sport-mode READ
        function in openambit OR openambit2, so there is nothing to preserve first - every
        write here replaces whatever is currently on the watch, no undo). body:
        {"confirm": true} required for a real write; omitted/false runs --dry-run instead,
        which reports the payload shape without touching the watch - same confirm-gate
        convention as /api/trainingprogram/install."""
        if not selected_is_legacy():
            self._send_json(409, {"ok": False, "error": "the selected/connected watch is "
                                   "not an Ambit1/2"})
            return
        confirm = _flag(body, "confirm")
        code, out, err = run_tool(
            "legacy_link.py",
            ["sport-mode-write-presets"] + ([] if confirm else ["--dry-run"]))
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {
                "ok": False, "error": "legacy_link.py sport-mode-write-presets produced no "
                "parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    # The factory starting point, offered when the user has no master copy yet. Same 10 the
    # CLI's own preset table ships (openambit2's first 10, capped to this family's real
    # getMaxSportModes()) - kept here too so the UI can show/seed them without a watch present.
    LEGACY_FACTORY_SPORT_MODES = [
        {"name": "Running", "activityId": 10, "modeId": 1, "gpsInterval": 1,
         "recordingInterval": 1, "altiBaroMode": 0, "hrBelt": True, "footPod": False,
         "bikePod": False, "cadencePod": False, "autolapM": 1000},
        {"name": "Trail Running", "activityId": 13, "modeId": 2, "gpsInterval": 1,
         "recordingInterval": 1, "altiBaroMode": 1, "hrBelt": True, "footPod": False,
         "bikePod": False, "cadencePod": False, "autolapM": 5000},
        {"name": "Cycling", "activityId": 11, "modeId": 3, "gpsInterval": 1,
         "recordingInterval": 1, "altiBaroMode": 0, "hrBelt": True, "footPod": False,
         "bikePod": True, "cadencePod": True, "autolapM": 5000},
        {"name": "Mountain Biking", "activityId": 3, "modeId": 4, "gpsInterval": 1,
         "recordingInterval": 1, "altiBaroMode": 1, "hrBelt": True, "footPod": False,
         "bikePod": True, "cadencePod": False, "autolapM": 0},
        {"name": "Hiking", "activityId": 8, "modeId": 5, "gpsInterval": 5,
         "recordingInterval": 5, "altiBaroMode": 1, "hrBelt": False, "footPod": False,
         "bikePod": False, "cadencePod": False, "autolapM": 0},
        {"name": "Trekking", "activityId": 9, "modeId": 6, "gpsInterval": 10,
         "recordingInterval": 10, "altiBaroMode": 1, "hrBelt": False, "footPod": False,
         "bikePod": False, "cadencePod": False, "autolapM": 0},
        {"name": "Nordic Walking", "activityId": 14, "modeId": 7, "gpsInterval": 5,
         "recordingInterval": 5, "altiBaroMode": 0, "hrBelt": True, "footPod": True,
         "bikePod": False, "cadencePod": False, "autolapM": 0},
        {"name": "Rock Climbing", "activityId": 25, "modeId": 8, "gpsInterval": 30,
         "recordingInterval": 15, "altiBaroMode": 1, "hrBelt": True, "footPod": False,
         "bikePod": False, "cadencePod": False, "autolapM": 0},
        {"name": "Ski (Downhill)", "activityId": 26, "modeId": 9, "gpsInterval": 2,
         "recordingInterval": 2, "altiBaroMode": 1, "hrBelt": True, "footPod": False,
         "bikePod": False, "cadencePod": False, "autolapM": 0},
        {"name": "Ski Touring", "activityId": 27, "modeId": 10, "gpsInterval": 5,
         "recordingInterval": 5, "altiBaroMode": 1, "hrBelt": True, "footPod": False,
         "bikePod": False, "cadencePod": False, "autolapM": 0},
    ]
    LEGACY_MAX_SPORT_MODES = 10   # SuuntoLink's own getMaxSportModes(AMBIT/AMBIT2*) - verified

    def _handle_legacy_sport_modes_read(self):
        """GET /api/legacy/sport-modes - the HOST's master copy of the user's Ambit1/2 sport
        modes, plus whether it has ever been saved. This family's protocol has no sport-mode
        read (verified against openambit AND openambit2 - see LEGACY_SPORT_MODES_FILE's own
        comment), so this file is the source of truth, exactly as the Movescount cloud was for
        the real thing. Never touches the watch - it is a plain local read."""
        modes, saved = None, True
        try:
            modes = json.loads(LEGACY_SPORT_MODES_FILE.read_text())
        except (OSError, json.JSONDecodeError):
            modes, saved = None, False
        if not isinstance(modes, list):
            modes, saved = None, False
        if saved:
            self._send_json(200, {
                "ok": True, "saved": True, "source": "file",
                "maxModes": self.LEGACY_MAX_SPORT_MODES, "modes": modes})
            return

        # No master copy yet. Seed it from the WATCH's own real modes rather than a factory
        # table - the whole point of the 2026-08-23 Ambit1 work is that this family CAN be
        # read (docs/ambit1_sport_mode_format.md), so showing invented presets next to a
        # connected watch would be showing data that isn't there. When nothing readable is
        # there, it's an error, not factory presets (GitHub #17).
        if selected_is_legacy():
            try:
                sys.path.insert(0, str(TOOLS_DIR))
                import legacy_link                              # noqa: PLC0415
                env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
                old = os.environ.get("AMBIT_PRODUCT_ID")
                if env_pid:
                    os.environ["AMBIT_PRODUCT_ID"] = env_pid
                try:
                    with WATCH_LOCK:
                        info = legacy_link.ambit1_sport_mode_read()
                finally:
                    if env_pid:
                        if old is None:
                            os.environ.pop("AMBIT_PRODUCT_ID", None)
                        else:
                            os.environ["AMBIT_PRODUCT_ID"] = old
                if info.get("ok") and info.get("modes"):
                    self._send_json(200, {
                        "ok": True, "saved": False, "source": "watch",
                        "maxModes": self.LEGACY_MAX_SPORT_MODES,
                        "modes": info["modes"]})
                    return
            except (RuntimeError, OSError):
                pass    # not an Ambit1, or the read failed - try the 90-byte reader next

        # Ambit2 (and the rest of the Bluebird family): the ambit1_sport_mode_read above is
        # 0x0010-only. tools/legacy_sport_modes.py reads region 0x2000's 90-byte layout and
        # decodes the real modes incl. the hrbelt/pods bitfield (solved from a real capture,
        # 2026-08-26 - docs/ambit2_protocol_findings.md), so the page shows the watch's own
        # modes rather than invented presets. Falls through to factory if nothing decodes.
        if selected_is_legacy():
            try:
                sys.path.insert(0, str(TOOLS_DIR))
                import legacy_sport_modes                       # noqa: PLC0415
                env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
                old = os.environ.get("AMBIT_PRODUCT_ID")
                if env_pid:
                    os.environ["AMBIT_PRODUCT_ID"] = env_pid
                try:
                    with WATCH_LOCK:
                        modes = legacy_sport_modes.read_app_modes()
                finally:
                    if env_pid:
                        if old is None:
                            os.environ.pop("AMBIT_PRODUCT_ID", None)
                        else:
                            os.environ["AMBIT_PRODUCT_ID"] = old
                if modes:
                    self._send_json(200, {
                        "ok": True, "saved": False, "source": "watch",
                        "maxModes": self.LEGACY_MAX_SPORT_MODES,
                        "modes": modes})
                    return
            except (RuntimeError, OSError):
                pass    # reader unavailable or read failed - reported below, never faked

        # No factory presets on a failed read (GitHub #17): they looked exactly like the watch's
        # own modes, and a write is a full replace - saving them erased the user's real modes.
        # Factory presets stay available only through the explicit write-presets action.
        self._send_json(502, {
            "ok": False, "saved": False,
            "error": "couldn't read the sport modes off the watch - replug it and try again"})

    def _handle_legacy_sport_modes_save(self, body):
        """POST /api/legacy/sport-modes - replaces the host master copy. Local only; writing to
        the watch is the separate /write below, so editing and pushing stay distinct actions
        (the same split openambit2 has between its editor's Save and Write to Watch)."""
        modes = (body or {}).get("modes")
        if not isinstance(modes, list) or not modes:
            self._send_json(400, {"ok": False, "error": "body needs a non-empty \"modes\" list"})
            return
        if len(modes) > self.LEGACY_MAX_SPORT_MODES:
            self._send_json(400, {
                "ok": False,
                "error": f"this watch holds at most {self.LEGACY_MAX_SPORT_MODES} sport modes"})
            return
        LEGACY_SPORT_MODES_FILE.parent.mkdir(parents=True, exist_ok=True)
        LEGACY_SPORT_MODES_FILE.write_text(json.dumps(modes, indent=2))
        self._send_json(200, {"ok": True, "count": len(modes)})

    def _handle_legacy_sport_modes_write(self, body):
        """POST /api/legacy/sport-modes/write - pushes the host master copy to the watch.
        Ambit1/2 only. body {"confirm": true} for a real write; otherwise --dry-run. Writes
        whatever is in the request's own "modes" if given (so the UI can push unsaved edits),
        else the saved master copy, else refuses (never the factory set - GitHub #17)."""
        if not selected_is_legacy():
            self._send_json(409, {"ok": False, "error": "the selected/connected watch is "
                                   "not an Ambit1/2"})
            return
        modes = (body or {}).get("modes")
        if not isinstance(modes, list) or not modes:
            try:
                modes = json.loads(LEGACY_SPORT_MODES_FILE.read_text())
            except (OSError, json.JSONDecodeError):
                modes = None
            if not isinstance(modes, list) or not modes:
                # Nothing real to write: refuse rather than push factory presets over the
                # watch's own modes (GitHub #17). write-presets is the deliberate way to do that.
                self._send_json(400, {"ok": False, "error": "no sport modes to write - read the "
                                       "watch first (factory presets: use write-presets)"})
                return
        if len(modes) > self.LEGACY_MAX_SPORT_MODES:
            self._send_json(400, {
                "ok": False,
                "error": f"this watch holds at most {self.LEGACY_MAX_SPORT_MODES} sport modes"})
            return

        confirm = _flag(body, "confirm")
        sys.path.insert(0, str(TOOLS_DIR))
        import legacy_link                                    # noqa: PLC0415
        env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
        old = os.environ.get("AMBIT_PRODUCT_ID")
        if env_pid:
            os.environ["AMBIT_PRODUCT_ID"] = env_pid
        try:
            with WATCH_LOCK:
                info = legacy_link.sport_mode_write(modes, dry_run=not confirm)
        except RuntimeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        finally:
            if env_pid:
                if old is None:
                    os.environ.pop("AMBIT_PRODUCT_ID", None)
                else:
                    os.environ["AMBIT_PRODUCT_ID"] = old
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_activities_ble(self, known_count, mark_synced=False):
        """GET /api/activities over Bluetooth: one read of the watch serves the page visits that
        follow it closely.

        Home, Activities, Calendar and Totals each ask for the activities when they open. On the
        cable that costs little. Over Bluetooth each one was a whole sync - clock set, the
        watch's sync lock, the log header - and at launch six of them ran within a minute, with
        every other job waiting behind them (P5Q, 2026-11-22: clock set six times in 55 s, and the
        GPS data check failed meanwhile). So a good answer is given again when the same
        question comes back within BLE_ACTIVITIES_REUSE_S, on the same link, and the watch has
        not asked to sync since ("Sync now" on the watch always gets a real read). Requests that
        arrive together wait for the first one and then get its answer.

        One answer is kept per question, not only the last one (2026-11-22, P5Q Linux): on a
        first sync three pages each asked "everything" (known_count 0) while the first read ran,
        five minutes for 535 KB. The app asked "anything new?" (known_count N) in between, which
        replaced the one answer kept, so the second and third "everything" each read the whole
        log again: 16 minutes, with POIs and routes waiting behind."""
        key = (int(known_count), bool(mark_synced))
        with _BLE_ACTIVITIES_LOCK:
            kept = _BLE_ACTIVITIES_LAST
            now = time.time()
            for old in [k for k, v in kept.items() if now - v["at"] >= BLE_ACTIVITIES_REUSE_S]:
                del kept[old]
            status = ble_bridge.bridge.status()
            asked_at = status.get("last_sync_notice_at") or 0
            last = kept.get(key)
            if last is not None and status.get("handshake_done") and asked_at <= last["at"]:
                self._send_json(200, {**last["payload"], "reused": True})
                return
            sent = []
            send = self._send_json

            def remember(code, payload):
                sent.append((code, payload))
                return send(code, payload)
            self._send_json = remember
            try:
                self._read_activities_ble(known_count, mark_synced)
            finally:
                self._send_json = send
            if sent and sent[-1][0] == 200 and isinstance(sent[-1][1], dict) and sent[-1][1].get("ok"):
                kept[key] = {"at": time.time(), "payload": sent[-1][1]}
            else:
                kept.pop(key, None)

    def _read_activities_ble(self, known_count, mark_synced=False):
        """The BLE path for GET /api/activities - tools/ble_activities.py. Same real
        decode as USB (to_gpx()/to_fit(), unchanged), the ExerciseLog region read directly
        via the driver-path command() proven reliable for routes tonight - no temp
        directory needed since this calls the encode functions in-process instead of
        shelling out to exercise_log.py's own file-writing CLI mode.

        Real note from live testing: this region can be large and the read is currently
        slow over BLE (many small round trips - confirmed correct, CRC-clean throughout,
        just not fast yet). No client-facing timeout added here on purpose - better to let
        it finish than fail a real read; a caller that wants a bound should set its own."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_activities                                # noqa: PLC0415
        # The watch's sync lock is held for the read and the synced marks, as the Suunto app
        # and the tablet do (ble_activities.sync_lock); released however the sync ends.
        locked = False
        try:
            try:
                ble_bridge.bridge.set_dry_run(False)
                # The battery first: a first read of the log takes minutes, Home asks for the
                # battery meanwhile and can only be given the last value known, and there was
                # none yet ("battery not available yet" for the whole first sync, P5Q Linux,
                # 2026-11-22). One short read that changes nothing on the watch.
                if _BLE_LAST_BATTERY[0] is None:
                    try:
                        status_reply = ble_bridge.bridge.command(0x0306, b"")
                        if len(status_reply) >= 2:
                            _BLE_LAST_BATTERY[0] = status_reply[1]
                    except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError):
                        pass                      # the sync itself will say what is wrong
                locked = ble_activities.sync_lock(ble_bridge.bridge, True)

                def progress(done, total, moves):
                    _BLE_MOVES_PROGRESS[0] = {"done": done, "total": total, "moves": moves}
                master, entries = ble_activities.read_activities(ble_bridge.bridge, known_count,
                                                                 progress=progress)
            except ble_bridge.BleBridgeError as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            except (RuntimeError, TimeoutError) as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            clock_set = self._sync_clock_ble()
            self._send_activities_ble(ble_activities, master, entries, known_count, mark_synced,
                                      clock_set)
        finally:
            _BLE_MOVES_PROGRESS[0] = None
            if locked:
                ble_activities.sync_lock(ble_bridge.bridge, False)

    def _send_activities_ble(self, ble_activities, master, entries, known_count, mark_synced,
                             clock_set=False):
        """The rest of GET /api/activities over Bluetooth: decode, mark synced, reply."""
        from exercise_log import (                          # noqa: PLC0415
            resolve_rule_labels, ruleoutput_series, ruleoutput_times)
        activities = []
        count = known_count
        label_regions = None              # (CustomModes, Apps) bytes, read once, only if needed
        for header, samples in entries:
            count += 1
            # Logged Suunto App outputs (LogRule=1): named after their apps and sent with the
            # move, as the cable read does (exercise_log.py's move{n}.rules.json). Until
            # 2026-12-13 Bluetooth moves had neither (GitHub #27 question 3).
            rules = ruleoutput_series(samples)
            rule_labels = {}
            if rules:
                if label_regions is None:
                    label_regions = self._read_rule_label_regions_ble()
                rule_labels = resolve_rule_labels(samples, *label_regions)
            fit_bytes = None
            try:
                fit_bytes = ble_activities.to_fit(header, samples, rule_labels=rule_labels)
            except Exception:                                # noqa: BLE001 - GPX is the primary format; a FIT-encode edge case shouldn't fail the whole activity
                pass
            rule_outputs = None
            if rules:
                times = ruleoutput_times(samples)
                rule_outputs = {name: {"label": rule_labels.get(name, name),
                                       "times": times.get(name, []), "values": rules[name]}
                                for name in rules}
            activities.append({
                "index": count,
                "gpx": ble_activities.to_gpx(header, samples),
                "fit_base64": (base64.b64encode(fit_bytes).decode("ascii")
                               if fit_bytes else None),
                "rule_outputs": rule_outputs,
            })
        # Experimental synced write-back over BLE (unverified - see mark_synced.mark_ble's
        # own docstring). Only the moves decoded this run. Best-effort: a write failure here
        # must not fail the read the user actually asked for.
        if mark_synced and entries:
            try:
                import mark_synced as mark_synced_mod         # noqa: PLC0415
                mark_synced_mod.mark_ble(ble_bridge.bridge, entries)
            except Exception as exc:                          # noqa: BLE001
                print(f"mark-synced (BLE) failed, activities still returned: {exc}")
        self._send_json(200, {"ok": True, "transport": "ble", "activities": activities,
                               "total_entries": master["entries"], "device": ble_device_key(),
                               "clock_set": clock_set})

    def _read_rule_label_regions_ble(self):
        """The CustomModes and Apps regions over Bluetooth, for resolve_rule_labels(): the same
        two read-only 0x0b17 reads the cable read makes (exercise_log.py). (None, None) when
        they fail or on a Kailash, which has no apps; the moves then keep ruleoutputN names."""
        if linked_is_kailash():
            return (None, None)
        import apps as apps_mod                              # noqa: PLC0415
        import custom_modes                                  # noqa: PLC0415
        from write_nav import read_flash                     # noqa: PLC0415
        try:
            cm = read_flash(ble_bridge.bridge, custom_modes.CUSTOM_MODES_BASE,
                            custom_modes.CUSTOM_MODES_SIZE, label="CustomModes")
            apps_bytes = apps_mod.read_apps_region(ble_bridge.bridge)
            return (cm, apps_bytes)
        except Exception as exc:                             # noqa: BLE001 - names are a nicety
            print(f"app names for logged outputs not read over Bluetooth: {exc}")
            return (None, None)

    def _handle_pois_read(self):
        """POIs currently on the watch. Raw output, deliberately - unlike routes'
        `show_navigation()`, `pois`'s own `show_entries()` prints fields using whatever the
        real SuuntoLink schema descriptor names them, not a fixed f-string this project can
        read and confirm ahead of time (see write_nav.py's own show_entries()). Guessing a
        parser for that without a real watch to check the actual field names against risks
        silently showing wrong data - same reasoning as /api/nav, applied honestly rather
        than skipped."""
        if demo_ambit():
            sample = demo_json("pois.json")
            if DEMO["variant"] in DEMO_TRAVERSE_POI_NUMBERED:
                # The sample POIs carry Ambit3 type numbers. A Traverse numbers its types
                # differently (tools/ambit_format.py), so a sample Traverse shows each one as
                # the Traverse type with the same icon.
                sys.path.insert(0, str(TOOLS_DIR))
                import ambit_format                              # noqa: PLC0415
                to_traverse = ambit_format.AMBIT_TO_TRAVERSE_WAYPOINT_TYPE
                sample["raw_output"] = re.sub(
                    r"\bType=(\d+)",
                    lambda m: "Type=%d" % to_traverse.get(int(m.group(1)), int(m.group(1))),
                    sample.get("raw_output", ""))
            self._send_json(200, sample)
            return
        if use_ble():
            self._handle_pois_read_ble()
            return
        if selected_is_legacy():
            self._handle_pois_read_legacy()
            return
        code, out, err = run_tool("write_nav.py", ["pois"])
        self._send_json(200 if code == 0 else 502, {
            "ok": code == 0, "raw_output": out, "stderr": err})

    def _handle_pois_read_legacy(self):
        """The Ambit1/2 path for GET /api/pois. write_nav.py's `pois` (SBEM 0x0b24) comes
        back EMPTY on this family - they predate SBEM (see legacy_link.py) - so an Ambit2
        with real waypoints showed none in the app (found 2026-08-26 against a 14-waypoint
        Ambit2; the 2026-08-22 Ambit1 test had 0 waypoints, so this gap was never hit). The
        waypoints ARE read by legacy_link.py's `waypoints` - 0x0b02 count + 0x0b03 per-waypoint,
        the fast structured sequence SuuntoLink itself uses (confirmed in André's own capture,
        tools/ambit_pcap.py). It skips the slow personal_settings_get PMEM region read that made
        this endpoint ~30s on macOS, so a legacy POI read is now single-digit seconds. Re-emit
        them in the exact `Name='..' Location.Latitude=.. Location.Longitude=..` text (lat/lon as
        1e7 integers) that PoiService::parseOnWatchPois already parses, so the same on-watch POI
        card works unchanged - same raw_output contract as the SBEM and BLE branches above."""
        # The waypoints read occasionally aborts mid-output inside libambit under the tight
        # per-read timeout (intermittent SIGABRT ~1/7, a cold-start/first-open race), truncating
        # the JSON. It's transient, so retry once before surfacing a 502 - a clean re-read almost
        # always follows. stdout is pure JSON now (libambit INFO logging moved to stderr), so a
        # non-parseable result really is a crash, not debug noise.
        info = out = err = None
        for _attempt in range(2):
            _code, out, err = run_tool("legacy_link.py", ["waypoints"])
            info = self._parse_last_json_line(out)
            if info is not None and info.get("ok"):
                break
        if info is None or not info.get("ok"):
            self._send_json(502, {"ok": False, "error": "legacy_link.py waypoints produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        # Route turn-points (route_name shared by >=2 waypoints) belong to the Routes page,
        # not here - keep only the standalone POIs, same split as /api/nav and the Android app.
        _routes, waypoints = self._legacy_route_groups(info.get("waypoints", []))
        lines = [f"  watch: legacy Ambit1/2 - {len(waypoints)} waypoint(s) via PMEM 2.0"]
        for wp in waypoints:
            name = str(wp.get("name", "")).replace("'", "")
            lat = int(round(float(wp.get("lat", 0.0)) * 1e7))
            lon = int(round(float(wp.get("lon", 0.0)) * 1e7))
            lines.append(f"  Name='{name}'  Location.Latitude={lat}  "
                         f"Location.Longitude={lon}")
        self._send_json(200, {"ok": True, "raw_output": "\n".join(lines) + "\n"})

    def _handle_pois_read_ble(self):
        """The BLE path for GET /api/pois - tools/ble_pois.py's read_pois_summary(). Real
        gap, found live 2026-08-13 (André: POIs suspected of never having been ported to
        BLE, same as routes-listing before it) - confirmed true: this endpoint had no BLE
        branch at all until now."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_pois                                      # noqa: PLC0415
        try:
            ble_bridge.bridge.set_dry_run(False)
            raw_output = ble_pois.read_pois_summary(ble_bridge.bridge)
            _BLE_LIST_FROM["pois"] = ble_device_key()
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200, {"ok": True, "transport": "ble", "raw_output": raw_output})

    def _handle_route_export(self, body):
        """Body: {"index": int}. Real request 2026-08-07 ("replicate the function from our
        android app: export as gpx") - read-only (0x0b17, same as /api/nav), never writes.
        `index` matches the order write_nav.py's `nav` already lists on-watch routes in
        (RouteService.onWatchRoutes' own array position), not a separate lookup."""
        try:
            index = int(body.get("index"))
        except (TypeError, ValueError):
            self._send_json(400, {"error": "missing/invalid \"index\""})
            return

        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
            gpx_path = f.name
        try:
            code, out, err = run_tool(
                "write_nav.py", ["nav", "--route-gpx", str(index), "--route-gpx-out", gpx_path])
            gpx_text = Path(gpx_path).read_text(encoding="utf-8") if code == 0 else ""
        finally:
            Path(gpx_path).unlink(missing_ok=True)

        self._send_json(200 if code == 0 and gpx_text else 502, {
            "ok": code == 0 and bool(gpx_text), "gpx": gpx_text,
            "raw_output": out, "stderr": err})

    # --- route weather + climb colouring (from an uploaded GPX) -------------------------
    # Read-only: they colour/forecast a GPX the user drew in any planner and never touch the
    # watch. The offline BRouter route-planner + POI-DB search were removed 2026-08-31 (André:
    # online planners/Basecamp already draw routes; the real need was weather along a route -
    # see docs/offline-routing.md). track_color.py is pure computation; weather_route.py needs
    # network. Both are called via run_tool (not imported) to keep the one dispatch convention
    # and the frozen (--tool) path working like every other endpoint.

    def _handle_router_color(self, body):
        """Body: {"gpx": str  OR  "points": [{lat,lon,ele?}] (>=2), "step"?, "window"?, "hgt"?}.
        Colours a track by climb gradient - the Plan page hands it an uploaded GPX (drawn in any
        planner), so it accepts either the raw GPX text or an explicit point list. track_color.py
        parses GPX itself, so a GPX just goes to it via a temp file. Never touches the watch."""
        gpx = body.get("gpx")
        if gpx:
            self._send_json(200, self._color_gpx(gpx, body))
            return
        pts = body.get("points") or []
        if not isinstance(pts, list) or len(pts) < 2:
            self._send_json(400, {"error": '"gpx" or "points" (>=2 {lat,lon}) is required'})
            return
        self._send_json(200, self._color_points(pts, body))

    def _color_gpx(self, gpx, body):
        """Colour a raw GPX string by climb: hand it straight to track_color.py (which parses
        GPX) via a temp .gpx file, return its JSON. Mirrors _color_points for the point path."""
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
            f.write(gpx)
            path = f.name
        try:
            args = [path, "--step", str(body.get("step", 30)),
                    "--window", str(body.get("window", 100))]
            if body.get("hgt"):
                args += ["--hgt", str(body["hgt"])]
            if body.get("reverse"):
                args += ["--reverse"]
            code, out, err = run_tool("track_color.py", args)
        finally:
            Path(path).unlink(missing_ok=True)
        return self._parse_last_json_line(out) or {"ok": False, "error": err.strip()}

    def _color_points(self, points, body):
        """Shared: hand a point list to track_color.py via a temp file, return its JSON."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"points": points}, f)
            path = f.name
        try:
            args = [path, "--step", str(body.get("step", 30)),
                    "--window", str(body.get("window", 100))]
            if body.get("hgt"):
                args += ["--hgt", str(body["hgt"])]
            if body.get("reverse"):
                args += ["--reverse"]
            code, out, err = run_tool("track_color.py", args)
        finally:
            Path(path).unlink(missing_ok=True)
        return self._parse_last_json_line(out) or {"ok": False, "error": err.strip()}

    def _handle_route_slice(self, body):
        """Body: {"gpx": str, "start_km": float, "end_km": float, "reverse"?, "name"?}. Returns
        {ok, gpx} - the sub-route for that distance range, for the multi-day day export."""
        gpx = body.get("gpx")
        if not gpx or body.get("end_km") is None:
            self._send_json(400, {"error": '"gpx" and "end_km" are required'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
            f.write(gpx)
            path = f.name
        try:
            args = [path, "--start-km", str(body.get("start_km", 0)),
                    "--end-km", str(body["end_km"]), "--name", str(body.get("name") or "Day")]
            if body.get("reverse"):
                args += ["--reverse"]
            code, out, err = run_tool("route_slice.py", args)
        finally:
            Path(path).unlink(missing_ok=True)
        if code != 0 or not out.strip():
            self._send_json(502, {"ok": False, "error": err.strip() or "slice failed"})
            return
        self._send_json(200, {"ok": True, "gpx": out})

    def _handle_route_etrex(self, body):
        """Body: {"gpx": str, "mode"?: "track"|"route", "name"?, "max_via"?: int, "reverse"?}. Returns {ok, gpx,
        stats} - the GPX rebuilt for a Garmin eTrex 30/30x/32x: the untouched track + direction pins
        where the route meets itself ("track", rules in tools/route_pins.py), or a <=50-point route
        with the via points placed at those spots ("route")."""
        gpx = body.get("gpx")
        if not gpx:
            self._send_json(400, {"error": '"gpx" is required'})
            return
        mode = body.get("mode") or "track"
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
            f.write(gpx)
            path = f.name
        try:
            args = [path, "--mode", str(mode), "--json"]
            if body.get("name"):
                args += ["--name", str(body["name"])]
            if body.get("max_via"):
                args += ["--max-via", str(int(body["max_via"]))]
            if body.get("reverse"):
                args += ["--reverse"]
            code, out, err = run_tool("etrex_export.py", args)
        finally:
            Path(path).unlink(missing_ok=True)
        res = self._parse_last_json_line(out)
        if not res:
            self._send_json(502, {"ok": False, "error": err.strip() or "eTrex export failed"})
            return
        self._send_json(200 if res.get("ok") else 400, res)

    def _handle_weather_route(self, body):
        """Body: {"points":[{lat,lon,ele?}] (>=2) OR "gpx": str, "start"?:"HH:MM",
        "date"?:"YYYY-MM-DD", "pace"?:float km/h, "tz"?:float UTC-offset-hours}. Forecasts
        weather + sun/moon along the planned route at the ETA of each point (weather_route.py).
        This one talks to Open-Meteo, so unlike the router/POI tools it needs network."""
        gpx = body.get("gpx")
        pts = body.get("points") or []
        if not gpx and (not isinstance(pts, list) or len(pts) < 2):
            self._send_json(400, {"error": '"points" (>=2 {lat,lon}) or "gpx" is required'})
            return
        tz = body.get("tz")
        if tz is None:
            off = datetime.now().astimezone().utcoffset()
            tz = (off.total_seconds() / 3600.0) if off else 0.0
        if gpx:
            with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
                f.write(gpx)
                path = f.name
        else:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                json.dump({"points": pts}, f)
                path = f.name
        try:
            args = [path, "--start", str(body.get("start") or "09:00"),
                    "--pace", str(body.get("pace") or 4.5), "--tz", str(tz)]
            if body.get("date"):
                args += ["--date", str(body["date"])]
            if body.get("reverse"):
                args += ["--reverse"]
            code, out, err = run_tool("weather_route.py", args)
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "weather failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_plan_create(self, body):
        """Body: {"event": {...}, "athlete": {...}, "bike": {...}}. Compute a baseline race plan
        and persist it via RaceService. Mirrors _handle_weather_route's pattern: call run_tool for
        baseline_plan logic, then delegate persistence to the QML-facing service."""
        event = body.get("event")
        if not event or not event.get("name"):
            self._send_json(400, {"error": '"event" with "name" is required'})
            return

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name

        try:
            code, out, err = run_tool("race_event.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)

        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "plan failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_timeline(self, body):
        """Body: {"event": {...} (with gpx or points, start_dt, cutoffs), "athlete"?, "bike"?,
        "stops_s"?: [sec per leg]}. Assembles the full race timeline (race_timeline.py):
        control segmentation -> per-leg moving times via the engine seam -> moving/elapsed split
        with planned stops -> per-control arrival + cutoff margins. Offline (no network)."""
        event = body.get("event")
        if not event or not (event.get("gpx") or event.get("points")):
            self._send_json(400, {"error": '"event" with "gpx" or "points" is required'})
            return

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name

        try:
            code, out, err = run_tool("race_timeline.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)

        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "timeline failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_weather(self, body):
        """Body: {"gpx"|"points", "controls":[{label,distance_km,arrival_dt}], "tz"?}. Weather +
        daylight at each control's real arrival time (race_weather.py). Talks to Open-Meteo, so
        unlike the timeline it needs network."""
        if not (body.get("gpx") or body.get("points")) or not body.get("controls"):
            self._send_json(400, {"error": '"gpx"/"points" and "controls" are required'})
            return
        if body.get("tz") is None:
            off = datetime.now().astimezone().utcoffset()
            body["tz"] = (off.total_seconds() / 3600.0) if off else 0.0
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("race_weather.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "weather failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_sleep(self, body):
        """Body: {"gpx"|"points", "controls":[{distance_km,arrival_dt,margin_s}], "start_dt",
        "tz"?, "suggested_total_s"?, "weather"?:[{km,temp_c}]}. Circadian sleep-window plan
        (race_sleep.py): where/when to sleep by darkness + moonlight + body clock (+ cold),
        cutoff-safe. Offline (astro is local)."""
        if not (body.get("gpx") or body.get("points")) or not body.get("controls") or not body.get("start_dt"):
            self._send_json(400, {"error": '"gpx"/"points", "controls" and "start_dt" are required'})
            return
        if body.get("tz") is None:
            off = datetime.now().astimezone().utcoffset()
            body["tz"] = (off.total_seconds() / 3600.0) if off else 0.0
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("race_sleep.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "sleep plan failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_pois(self, body):
        """Body: {"gpx"|"points" (the route), "poi_gpx" (a PitStopper GPX export), "water_l_per_100km"?,
        "carry_l"?, "custom_tag"? (what the rider's PitStopper custom tag means: cemetery|water|food|other)}.
        Reads the exported POI waypoints and returns the resupply-gap analysis (race_pois.py). Offline
        and instant - the old live Overpass search was removed. With {"pois": <that result>, "eta":
        [{km, dt}]} instead, returns the gaps counting only places open at the planned ETAs."""
        if not (body.get("gpx") or body.get("points") or (body.get("pois") and body.get("eta"))):
            self._send_json(400, {"error": '"gpx" or "points" is required'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("race_pois.py", [path], timeout=60)
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "poi search failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_sleep_options(self, body):
        """Body: the /api/race/timeline body + {"habit": {"bed_h", "wake_h"}, "pois"?}. Tries many nightly
        sleep plans on the ride with the two-process alertness model and returns them ranked
        (race_sleepopt.py). Offline."""
        if not (body.get("event") and body.get("habit")):
            self._send_json(400, {"error": '"event" and "habit" are required'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("race_sleepopt.py", [path], timeout=150)
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "sleep options failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_days(self, body):
        """Body: {"timeline": <race_timeline result>, "pois"?: <race_pois result>, "reach_km"?}. The nights
        (forced rests + planned sleep), the days between them, the equal-split comparison and the
        accommodation near each night (race_days.py). Offline."""
        if not body.get("timeline"):
            self._send_json(400, {"error": '"timeline" is required'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("race_days.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "days failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_alerts(self, body):
        """Body: {"gpx"|"points", "timeline"?, "weather"?, "pois"?}. Consolidated critical-points
        list (race_alerts.py): climbs from the route + cutoff/water/food/darkness folded in and
        severity-ranked. Offline (all inputs precomputed)."""
        if not (body.get("gpx") or body.get("points")):
            self._send_json(400, {"error": '"gpx" or "points" is required'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("race_alerts.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "alerts failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_calibrate(self, body):
        """Body: {"fit_path": "/abs/path.fit"}. Back-solve the rider's base_speed from one ride
        (race_calibrate.py -> race_calibration). Returns a speed_profile for athlete.speed_profile.
        Offline (reads a local FIT)."""
        if not body.get("fit_path"):
            self._send_json(400, {"error": '"fit_path" is required'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("race_calibrate.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "calibration failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_roadbook(self, body):
        """Body: {"text": "<roadbook table>"} or {"pdf": "/abs/path.pdf"}. Parse a brevet roadbook
        into controls with their official closing times (roadbook_import.py) -> [{label,name,km,
        open,close}], ready to populate the control list. Offline (text) / poppler (pdf)."""
        if not (body.get("text") or body.get("pdf")):
            self._send_json(400, {"error": '"text" or "pdf" is required'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(body, f)
            path = f.name
        try:
            code, out, err = run_tool("roadbook_import.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "roadbook import failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_stopmem(self, body, mode):
        """Learned per-distance stop-time memory (race_stopmem.py). suggest: {distance_km} ->
        {hours, source}. record: {distance_km, hours}. Offline (a small JSON in the home dir)."""
        payload = dict(body)
        payload["mode"] = mode
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(payload, f)
            path = f.name
        try:
            code, out, err = run_tool("race_stopmem.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "stop memory failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_scenarios(self, body, mode):
        """Save/list/get/delete named race scenarios (race_scenarios.py). Offline JSON store."""
        payload = dict(body)
        payload["mode"] = mode
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(payload, f)
            path = f.name
        try:
            code, out, err = run_tool("race_scenarios.py", [path])
        finally:
            Path(path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "scenarios failed"}
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_race_plan_list(self, body):
        """Stub: list all saved race plans. Currently returns empty; RaceService (QML-side)
        owns the SQLite persistence (mirrors GearService pattern)."""
        self._send_json(200, {"ok": True, "plans": []})

    def _handle_race_plan_get(self, body):
        """Stub: retrieve a specific race plan by ID. Currently returns 404; RaceService owns it."""
        plan_id = body.get("id")
        if not plan_id:
            self._send_json(400, {"error": '"id" is required'})
            return
        self._send_json(404, {"error": "plan not found"})

    # --- writes: dry-run unless the caller explicitly confirms ---

    def _handle_poi_add(self, body):
        """Body: {"name": str, "lat": float, "lon": float, "type"?: str/int}. This was an honest 501 until
        2026-08-11: the working implementation existed only in the Android app's native
        ambit3_add_poi_to_watch() (confirmed on real hardware 2026-08-06, Milestone 6).
        write_nav.py's `addpoi` sends only the new record through 0x0b25, which appends it,
        and checks the count (0x0b02) went up by one, never touching the Waypoints/Routes
        flash regions and needing no commit. Sending the whole list again, as it once did,
        doubled every POI, since 0x0b25 appends (see run_addpoi)."""
        name = (body.get("name") or "").strip()
        try:
            lat = float(body.get("lat"))
            lon = float(body.get("lon"))
        except (TypeError, ValueError):
            self._send_json(400, {"error": "missing/invalid \"lat\"/\"lon\""})
            return
        if not name:
            self._send_json(400, {"error": "a POI needs a name - the watch lists them by it"})
            return
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            self._send_json(400, {"error": f"{lat}, {lon} is not a coordinate on Earth"})
            return

        if use_ble():
            self._handle_poi_add_ble(name, lat, lon, body.get("type"), body.get("ele"))
            return

        if selected_is_legacy():
            # Real write, 2026-08-22: openambit's libambit_navigation_write, preserves
            # existing waypoints (read-append-write, same discipline as write_nav.py's own
            # addpoi above) - see tools/legacy_link.py and the sommet-hardware-fleet-check
            # memory for the live test this was validated against before being wired here.
            code, out, err = run_tool("legacy_link.py", ["poi-add", name, str(lat), str(lon)])
            info = self._parse_last_json_line(out)
            if info is None or not info.get("ok"):
                self._send_json(502, {"ok": False, "error": (info or {}).get(
                    "error", "legacy_link.py poi-add produced no parseable JSON"),
                    "raw_output": out, "stderr": err})
                return
            self._send_json(200, {"ok": True, "raw_output": out})
            return

        # POI type (icon) - optional; default "Waypoint" (17) if omitted. addpoi validates
        # the id/name and errors cleanly, so no need to pre-check it here.
        args = ["addpoi", "--name", name, "--lat", f"{lat:.7f}", "--lon", f"{lon:.7f}", "--write"]
        poi_type = body.get("type")
        if poi_type not in (None, ""):
            args += ["--type", str(poi_type)]
        # "ele": the elevation of a POI imported from a GPX (metres); a Traverse keeps it.
        try:
            if body.get("ele") is not None:
                args += ["--ele", str(float(body.get("ele")))]
        except (TypeError, ValueError):
            pass
        code, out, err = run_tool("write_nav.py", args)
        if code != 0:
            self._send_json(502, {"ok": False, "error": (err or out or "").strip()
                                  or "POI write failed", "raw_output": out})
            return
        self._send_json(200, {"ok": True, "raw_output": out})

    def _handle_poi_add_ble(self, name, lat, lon, poi_type=None, elevation=None):
        """The BLE path for POST /api/pois - tools/ble_pois.py's add_poi(). Same gap as
        the read side (found live 2026-08-13): never ported despite routes/settings/
        activities all having their own BLE write paths already."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_pois                                      # noqa: PLC0415
        try:
            ble_bridge.bridge.set_dry_run(False)
            # The picked type goes too (it was dropped until 2026-11-13: a POI added over
            # Bluetooth always got the plain icon).
            result = ble_pois.add_poi(ble_bridge.bridge, name, lat, lon,
                                      None if poi_type in (None, "") else poi_type, elevation)
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200, {"ok": True, "transport": "ble", **result})

    def _handle_poi_remove(self, body):
        """Body: {"name", "lat", "lon"}, the POI as /api/pois lists it. Removes that one POI and
        keeps every other one byte for byte (write_nav.remove_pois: a copy of the list goes to
        BACKUP_DIR/POIs/<serial>/ first, 0x0b04 empties the list, the rest goes back and the
        count is checked; a failed write puts the copy back). Never touches the routes. Ambit1/2:
        legacy_link.poi_remove, the same whole-list write SuuntoLink uses."""
        name = body.get("name") or ""
        try:
            lat = float(body.get("lat"))
            lon = float(body.get("lon"))
        except (TypeError, ValueError):
            self._send_json(400, {"ok": False, "error": "missing/invalid \"lat\"/\"lon\""})
            return
        if not name.strip():
            self._send_json(400, {"ok": False, "error": "which POI? \"name\" is empty"})
            return

        if use_ble():
            other = _ble_other_watch("pois")
            if other:
                self._send_json(409, {"ok": False, "error": other})
                return
            sys.path.insert(0, str(TOOLS_DIR))
            import ble_pois                                  # noqa: PLC0415
            try:
                ble_bridge.bridge.set_dry_run(False)
                result = ble_pois.remove_poi(ble_bridge.bridge, name, lat, lon, BACKUP_DIR)
            except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError) as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            self._send_json(200 if result.get("ok") else 502, {"transport": "ble", **result})
            return

        if selected_is_legacy():
            # Ambit1/2: the whole list is rewritten without that POI, as SuuntoLink does
            # (legacy_link.poi_remove: copy first, re-read check, copy back on failure).
            sys.path.insert(0, str(TOOLS_DIR))
            import legacy_link                               # noqa: PLC0415
            try:
                result = legacy_link.poi_remove(name, lat, lon, BACKUP_DIR)
            except (RuntimeError, OSError, ValueError) as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            self._send_json(200, result)
            return
        code, out, err = run_tool("write_nav.py", [
            "delpoi", "--name", name, "--lat", f"{lat:.7f}", "--lon", f"{lon:.7f}",
            "--backup-dir", str(BACKUP_DIR), "--write"])
        result = self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "POI removal failed"}
        self._send_json(200 if code == 0 and result.get("ok") else 502,
                        {**result, "raw_output": out})

    def _handle_route_remove(self, body):
        """Body: {"name"}, the route as /api/nav lists it. Rewrites the routes database with every
        other route, or resets it when none is left, and puts back the POIs that write erases
        (write_nav.remove_route). Ambit1/2: legacy_link.route_remove (below). Same as the Android
        twin NavigationService.removeRouteFromWatch()."""
        name = body.get("name") or ""
        if not name.strip():
            self._send_json(400, {"ok": False, "error": "which route? \"name\" is empty"})
            return

        if use_ble():
            other = _ble_other_watch("routes")
            if other:
                self._send_json(409, {"ok": False, "error": other})
                return
            sys.path.insert(0, str(TOOLS_DIR))
            import ble_routes                                # noqa: PLC0415
            try:
                ble_bridge.bridge.set_dry_run(False)
                result = ble_routes.delete_route(ble_bridge.bridge, name,
                                                 serial=ble_device_key(), backup_dir=BACKUP_DIR)
            except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError) as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            self._send_json(200 if result.get("ok") else 502, {"transport": "ble", **result})
            return

        if selected_is_legacy():
            # Ambit1/2 (watch-protocol/10 L6): the route region rebuilt without it, the other
            # routes byte for byte, then the waypoint list without its waypoints - route-send's
            # two writes in reverse (legacy_link.route_remove; Android AmbitLegacyNav.
            # removeLegacyRoute). Copies of both go to backups first. The last route may go too (an empty region, Q12 b).
            code, out, err = run_tool("legacy_link.py", ["route-remove", name, "--write"],
                                      timeout=900)
            result = self._parse_last_json_line(out) or {
                "ok": False, "error": (err or out or "").strip() or "route removal failed"}
            self._send_json(200 if result.get("ok") else 502, {**result, "raw_output": out})
            return
        code, out, err = run_tool("write_nav.py", ["delroute", "--name", name, "--write"],
                                  timeout=300)
        result = self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "route removal failed"}
        self._send_json(200 if code == 0 and result.get("ok") else 502,
                        {**result, "raw_output": out})

    def _handle_route_write(self, body):
        """Body: {"name": str, "gpx": "<gpx xml text>", "confirm": bool}. Without `confirm`,
        runs the exact same rehearsal `write_nav.py route FILE` (no --write) already does -
        real validation, nothing emitted - so a client can sanity-check before committing to
        an actual write.

        **Real incident, 2026-08-11**: this endpoint (and its BLE sibling) only ever sent
        the ONE new route to `write_nav.py route`, which rebuilds the ENTIRE on-watch
        Routes region from exactly the paths it's given - the CLI's own documented
        contract, never honoured by this app's own upload flow. A real BLE test that
        night wiped two of André's existing routes; the exact same bug existed here too,
        just never triggered. Fixed: with `confirm:true`, existing on-watch routes are now
        read first (`_existing_route_gpx_paths()`) and included alongside the new one, so
        an add-a-route tap can no longer silently delete every other route. Skipped for a
        rehearsal (`confirm:false`) - nothing is written either way, so there is nothing to
        preserve, and reading the whole Routes region first would only slow the preview
        down for no safety benefit."""
        gpx_text = body.get("gpx")
        if not gpx_text:
            self._send_json(400, {"error": "missing \"gpx\" (GPX file text)"})
            return
        confirm = _flag(body, "confirm")
        # Direction pins are added automatically (André, 2026-10-06: "for the desktop do it
        # automatically"): waypoints where the route meets itself (tools/route_pins.py, Ambit
        # rules: names <= 15 bytes, pins < 30 m apart merged). The watch announces waypoints in
        # route order ("Approaching <name>"). A route with no such spot comes back unchanged
        # apart from its Start/End. "pins": false sends the GPX exactly as given. If the pins
        # cannot be worked out (too many for the watch, odd file) the route still goes, without.
        self._route_pin_count, self._route_pin_note = None, None
        # On the Ambit3 family and the Traverse / Traverse Alpha (AMBIT3_PIN_PRODUCT_IDS). The
        # Traverse keeps route waypoints in 54-byte records (an altitude added), which
        # write_nav.py now writes (2026-10-19, from SuuntoLink's own WaypointsAreaConverter).
        # Ambit1/2 and Kailash never come here (no routes on this path).
        autopin_if_needed()
        target_pid = body.get("productId")
        target_pid = int(target_pid) if str(target_pid or "").isdigit() else SELECTED_PRODUCT_ID
        # Over Bluetooth the app sends no product id and none is pinned, so an Ambit3 lost its
        # pins on that path only (found 2026-10-27), and a Traverse or Traverse Alpha still did
        # (2026-11-20, GitHub #25 audit). The hello names the model: each gets its own id, like on
        # the cable; Kailash (no routes) as before.
        if target_pid is None and use_ble() and not body.get("productId"):
            model = ((ble_bridge.bridge.status().get("device_info") or {}).get("model") or "").strip()
            target_pid = BLE_MODEL_PRODUCT_IDS.get(model)
        def route_pins(extra):
            with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
                f.write(gpx_text)
                src_path = f.name
            try:
                args = [src_path, "--target", "ambit", "--json"] + extra
                if body.get("name"):
                    args += ["--name", str(body["name"])]
                if body.get("reverse"):
                    args += ["--reverse"]
                _c, out_, err_ = run_tool("route_pins.py", args)
            finally:
                Path(src_path).unlink(missing_ok=True)
            return self._parse_last_json_line(out_) or {"ok": False, "error": err_.strip()}

        # Ambit1/2: routes go to their own route region (legacy_link.py route-send), with the
        # same pins as route waypoints in the watch's waypoint list (2026-10-19).
        legacy = (target_pid in LEGACY_PRODUCT_IDS) if target_pid is not None else selected_is_legacy()
        if body.get("pins", True) and (target_pid in AMBIT3_PIN_PRODUCT_IDS or legacy):
            pinned = route_pins([])
            if pinned.get("ok"):
                gpx_text = pinned["gpx"]
                self._route_pin_count = pinned["stats"]["pins"]
            else:
                self._route_pin_note = pinned.get("error") or "could not work out the pins"
        if self._route_pin_count is None and body.get("pins", True) and "<rtept" not in gpx_text:
            # No pins (a Traverse, or too many for the watch): still send the route. A track-only
            # GPX (a Komoot export) is not something write_nav.py accepts as it is, so it goes as
            # a plain route with a Start/End.
            plain = route_pins(["--plain"])
            if plain.get("ok"):
                gpx_text = plain["gpx"]
        # Optional target (2026-09-26, "imagine I have 3 suunto watches plugged"): one specific
        # USB watch, for this write only - product id + serial, so two Ambit3 Peaks are told
        # apart. The read-back of its existing routes uses the SAME pin, so they're that watch's.
        pid = body.get("productId")
        pid = int(pid) if isinstance(pid, int) or (isinstance(pid, str) and pid.isdigit()) else None
        serial = (body.get("serial") or "").strip() or None
        targeted = pid is not None or serial is not None

        if legacy:
            # Ambit1/2: the route region is rebuilt with the existing routes kept byte for
            # byte, then the waypoint list rewritten with the new route's waypoints; both are
            # saved to backups/ first. Rehearsal (no "confirm") reads the watch, writes nothing.
            with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
                f.write(gpx_text)
                gpx_path = f.name
            try:
                code, out, err = run_tool("legacy_link.py",
                                          ["route-send", gpx_path] + (["--write"] if confirm else []),
                                          timeout=900, product_id=pid, serial=serial)
            finally:
                Path(gpx_path).unlink(missing_ok=True)
            res = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "route send failed"}
            self._send_json(200 if res.get("ok") else 502, {
                "ok": bool(res.get("ok")), "wrote": bool(res.get("wrote")),
                "routes_kept": res.get("routes_kept", 0), "pins": self._route_pin_count,
                "pins_note": self._route_pin_note, "error": res.get("error"),
                "raw_output": out, "stderr": err})
            return

        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
            f.write(gpx_text)
            gpx_path = f.name
        existing_paths = []
        try:
            if not targeted and use_ble():
                self._handle_route_write_ble(gpx_path, confirm)
                return
            if confirm:
                try:
                    existing_paths = self._existing_route_gpx_paths(pid, serial)
                except RuntimeError as exc:
                    self._send_json(502, {"ok": False, "error": str(exc), "stderr": str(exc)})
                    return
            args = ["route", *existing_paths, gpx_path]
            if confirm:
                args.append("--write")
            code, out, err = run_tool("write_nav.py", args, product_id=pid, serial=serial)
        finally:
            Path(gpx_path).unlink(missing_ok=True)
            for p in existing_paths:
                Path(p).unlink(missing_ok=True)

        self._send_json(200 if code == 0 else 502, {
            "ok": code == 0, "wrote": confirm and code == 0,
            "routes_kept": len(existing_paths), "pins": self._route_pin_count,
            "pins_note": self._route_pin_note,
            "raw_output": out, "stderr": err})

    def _existing_route_gpx_paths(self, product_id=None, serial=None):
        """Every route currently on the watch, each exported to its own temp GPX file -
        the USB-path counterpart to `write_nav.existing_routes_as_gpx()` (BLE calls that
        directly; USB's own architecture is subprocess-per-tool, so this shells out to the
        same already-tested `nav --route-gpx`/`--json` CLI surface `/api/routes/export`
        already uses, once per existing route, rather than importing write_nav.py's
        internals here). Caller is responsible for deleting the returned paths."""
        code, out, err = run_tool("write_nav.py", ["nav", "--json"], product_id=product_id, serial=serial)
        summary = self._parse_last_json_line(out)
        # A failed read must NOT look like "no routes": the write rebuilds the whole Routes
        # region from these paths, so an empty list here would wipe every existing route.
        if code != 0 or not isinstance(summary, dict) or "routes" not in summary:
            raise RuntimeError("couldn't read the watch's existing routes - nothing was written "
                               "(they'd have been lost). Check the watch is on the time screen "
                               "and try again.")
        route_count = len(summary.get("routes", []))
        paths = []
        for index in range(route_count):
            with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
                gpx_path = f.name
            code, out, err = run_tool(
                "write_nav.py", ["nav", "--route-gpx", str(index),
                                 "--route-gpx-out", gpx_path], product_id=product_id, serial=serial)
            if code == 0 and Path(gpx_path).stat().st_size > 0:
                paths.append(gpx_path)
            else:
                Path(gpx_path).unlink(missing_ok=True)
                for p in paths:
                    Path(p).unlink(missing_ok=True)
                raise RuntimeError(f"couldn't read existing route {index + 1} of {route_count} off "
                                   "the watch - nothing was written (it would have been lost).")
        return paths

    def _handle_route_write_ble(self, gpx_path, confirm):
        """The BLE path for route writes - tools/ble_routes.py. Same rehearsal-first
        contract as the USB path: confirm=false leaves ble_bridge in its default dry_run
        state (nothing sent), confirm=true is a REAL flash write over BLE - unverified
        against any real capture this project has (see ble_routes.py's own docstring), so
        a first real attempt should be small and cautious. WATCH_LOCK isn't needed here the
        way it is for USB - the BLE connection is inherently single-session, not something
        two subprocesses can race for."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_routes                                    # noqa: PLC0415
        def progress(stage, done, total):
            # For GET /api/ble/status ("writing_route"): the Routes page shows it while it waits.
            _BLE_ROUTE_PROGRESS[0] = {"stage": stage, "done": done, "total": total}

        try:
            ble_bridge.bridge.set_dry_run(not confirm)
            result = ble_routes.write_route(ble_bridge.bridge, [gpx_path],
                                            serial=ble_device_key(), backup_dir=BACKUP_DIR,
                                            progress=progress if confirm else None)
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (ValueError, OSError) as exc:   # a GPX it can't read (no points, odd file)
            self._send_json(400, {"ok": False, "error": f"couldn't read this GPX: {exc}"})
            return
        except Exception as exc:               # noqa: BLE001 - always an answer for the page
            # A route the builder cannot pack ended the request with no answer, and the page
            # showed nothing (2026-11-22, a point at -1 m). Whatever it is, say it.
            self._send_json(502, {"ok": False,
                                  "error": f"couldn't send this route: {type(exc).__name__}: {exc}"})
            return
        finally:
            _BLE_ROUTE_PROGRESS[0] = None
        self._send_json(200, {"transport": "ble", "wrote": confirm, **result})

    def _parse_last_json_line(self, out):
        """Shared by every tool invocation that prints human-readable progress lines (real
        commands, real byte counts) *and* a machine-readable summary - sgee.py --status
        --json and write_nav.py nav --json both end with exactly one JSON line after their
        own diagnostic output, not at a fixed position, so lines are tried in order and the
        last successfully-parsed one wins rather than assuming line count/position."""
        parsed = None
        for line in out.strip().splitlines():
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
        return parsed

    def _handle_agps_status(self):
        """GET /api/agps/status - real, read-only 0x0b15 query, no network fetch and
        nothing written. What HomeViewModel shows before any Update tap, and what
        /api/agps/update's offline fallback also reports."""
        if demo_ambit():
            self._send_json(200, demo_json("agps_status.json"))
            return
        status, error = self._read_orbit_status()
        if status is None:
            self._send_json(502, {"ok": False, "error": error})
            return
        self._send_json(200, {"ok": True, **status})

    def _read_orbit_status(self):
        """Shared by /api/agps/status and /api/agps/update's own initial freshness check -
        real bug, found live 2026-08-11: /api/agps/update had its OWN hardcoded USB-only
        `run_tool("sgee.py", ["--status", "--json"])` call, never updated when the BLE path
        was added to /api/agps/status - so a BLE-connected watch's Home page could show a
        perfectly correct GPS orbit status, then immediately show "Failed" again the moment
        the once-per-connection auto-update (DeviceService::fetchDeviceInfo(), matching
        syncTime()'s own auto-sync) ran and hit this exact same status read a second time
        via the wrong path. Returns (status_dict, None) or (None, error_message)."""
        if use_ble():
            sys.path.insert(0, str(TOOLS_DIR))
            import ble_sgee                                   # noqa: PLC0415
            try:
                ble_bridge.bridge.set_dry_run(False)
                return ble_sgee.read_status(ble_bridge.bridge), None
            except ble_bridge.BleBridgeError as exc:
                return None, str(exc)
            except (RuntimeError, TimeoutError) as exc:
                return None, str(exc)
        # Ambit1/2 ("Bluebird" family) predate SBEM entirely - sgee.py's --status below is
        # the SBEM path (0x0b21 memory map + an SBEM CMD_DEVICE_INFO probe) and simply
        # doesn't work on this family (same fact every other legacy-branched endpoint in this
        # file already accounts for). Real bug, found live 2026-09-04: this was the one AGPS
        # code path with no selected_is_legacy() branch at all, so the Home page's "GPS
        # orbit" card just showed "Failed" for every Ambit1/2, unconditionally. Route to
        # legacy_link.py's own gps-orbit-status instead (ambit_legacy_cli.c, built on the
        # exact libambit_gps_orbit_header_read() call gps-orbit-write already exercises live
        # for this family - see that command's own docstring). UNVERIFIED against real
        # Ambit1/2 hardware as its own standalone read - device_info/gps-orbit-write are
        # HW-proven, this specific status decode is not yet.
        if selected_is_legacy():
            code, out, err = run_tool("legacy_link.py", ["gps-orbit-status"])
            status = self._parse_last_json_line(out)
            if status is None or not status.get("ok"):
                return None, (status or {}).get("error") or err.strip() or out.strip() \
                    or "couldn't read orbit status from the watch"
            return status, None
        code, out, err = run_tool("sgee.py", ["--status", "--json"])
        status = self._parse_last_json_line(out)
        if status is None:
            return None, "couldn't read orbit status from the watch"
        return status, None

    def _handle_agps_status_ble(self):
        """The BLE path for GET /api/agps/status - tools/ble_sgee.py. Real, read-only
        0x0b15 (+ a GlonassSGEE flash read if the watch declares that region)."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_sgee                                       # noqa: PLC0415
        try:
            ble_bridge.bridge.set_dry_run(False)
            status = ble_sgee.read_status(ble_bridge.bridge)
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200, {"ok": True, "transport": "ble", **status})

    def _handle_agps_update(self, body):
        """Body: {"confirm": bool}. Real request 2026-08-07 ("it is not validity, it is
        update - if it's less than one day, say No update needed, otherwise download if
        online, otherwise just read the watch's own date"):

        1. Always reads the watch's own current orbit date first (0x0b15, real but
           read-only, same call as /api/agps/status) - this needs no network at all.
        2. If that's under a day old, skips the network fetch and the write entirely -
           "no update needed" is a real state this reports, not just a UI label.
        3. Otherwise tries the live download; if that fails (most likely: no internet),
           falls back to reporting the watch's already-known current date rather than
           erroring outright - genuinely nothing more can be done without a network, and
           that is not the same situation as a bug.
        4. If the download succeeds, runs sgee.py against it - with --write only if
           confirmed, same rehearsal-first pattern as routes.
        """
        if demo_ambit():
            # Testing mode: no watch and no network write. The sample watch's stored orbit
            # (agps_status.json) is yesterday's, so an update would fetch+write - simulate a
            # successful update so the Update button demonstrates its "Updated" outcome.
            self._send_json(200, {"ok": True, "wrote": True,
                                  "watch_date": demo_json("agps_status.json").get("date"),
                                  "gps": {"wrote": True},
                                  "glonass": {"supported": False}})
            return
        confirm = _flag(body, "confirm")
        # Real, 2026-08-10 (André: "on kailash settings, give the option to disable it,
        # name it ephemeris gps only"). An APP preference, not a field on the watch - the
        # UI owns and persists it and passes it here; nothing about it is stored on the
        # device. Default false, i.e. we send GLONASS too wherever the watch supports it.
        gps_only = bool(body.get("gps_only", False))

        watch_status, error = self._read_orbit_status()
        if watch_status is None:
            self._send_json(502, {
                "ok": False, "error": error or "couldn't read the watch's current orbit status"})
            return

        def fresh(date_str, time_str="00:00:00"):
            """Under a day old? Same rule for both constellations."""
            try:
                dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M:%S") \
                    .replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                return False
            return (datetime.now(timezone.utc) - dt).total_seconds() < 86400

        def fetch_and_write(url, glonass=False):
            """Download one ephemeris file and hand it to sgee.py (USB) or
            ble_sgee.write_orbit() (BLE, tools/ble_sgee.py - same bounds-checked
            build_sgee_for_region()/send_plan() sgee.py itself uses, unchanged). Returns a
            small result dict; never raises for an offline network, which is a real state
            rather than an error (see this method's own docstring)."""
            try:
                with urllib.request.urlopen(url, timeout=30) as resp:
                    data = resp.read()
            except urllib.error.URLError as e:
                return {"wrote": False, "offline": True,
                        "error": f"couldn't reach the orbital data server: {e}"}
            if use_ble():
                sys.path.insert(0, str(TOOLS_DIR))
                import ble_sgee                                # noqa: PLC0415
                try:
                    ble_bridge.bridge.set_dry_run(not confirm)
                    result = ble_sgee.write_orbit(ble_bridge.bridge, data, glonass=glonass)
                    return {**result, "fetched_bytes": len(data)}
                except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError) as exc:
                    return {"ok": False, "wrote": False, "error": str(exc),
                            "fetched_bytes": len(data)}
            with tempfile.NamedTemporaryFile("wb", suffix=".bin", delete=False) as f:
                f.write(data)
                bin_path = f.name
            try:
                # Ambit1/2 speak the legacy PMEM 2.0 protocol (no GpsSGEE flash region for
                # sgee.py's SBEM write to find - see ambit_legacy_cli.c's own
                # cmd_gps_orbit_write() docstring); glonass is never reached for this family
                # since _read_orbit_status()'s legacy branch always reports
                # glonass.supported=false, so this only needs to handle the GPS case.
                if selected_is_legacy():
                    if confirm:
                        code, out, err = run_tool("legacy_link.py",
                                                   ["gps-orbit-write", bin_path])
                    else:
                        code, out, err = 0, json.dumps(
                            {"ok": True, "dry_run": True, "bytes": Path(bin_path).stat().st_size}
                        ), ""
                else:
                    args = [bin_path] + (["--glonass"] if glonass else [])
                    if confirm:
                        args.append("--write")
                    code, out, err = run_tool("sgee.py", args)
            finally:
                Path(bin_path).unlink(missing_ok=True)
            return {"ok": code == 0, "wrote": confirm and code == 0,
                    "fetched_bytes": len(data), "raw_output": out, "stderr": err}

        result = {"ok": True, "watch_date": watch_status.get("date"),
                  "watch_valid": watch_status.get("valid", False)}

        # --- GPS ---
        if watch_status.get("valid") and fresh(watch_status.get("date"),
                                                watch_status.get("time", "00:00:00")):
            result["gps"] = {"skipped": True, "reason": "No update needed",
                             "watch_date": watch_status.get("date")}
        else:
            result["gps"] = fetch_and_write(GPS_ORBIT_URL)

        # --- GLONASS ---
        # Capability comes from the WATCH (does it declare a GlonassSGEE region), never
        # from a model list - see GLONASS_ORBIT_URL's own comment. Note there is no 0x0b15
        # equivalent for GLONASS, so freshness is read out of the region's own header.
        glo = watch_status.get("glonass") or {}
        if not glo.get("supported"):
            result["glonass"] = {"supported": False}
        elif gps_only:
            result["glonass"] = {"supported": True, "skipped": True,
                                 "reason": "Ephemeris GPS only is on"}
        elif glo.get("valid") and fresh(glo.get("date")):
            result["glonass"] = {"supported": True, "skipped": True,
                                 "reason": "No update needed",
                                 "watch_date": glo.get("date")}
        else:
            result["glonass"] = {"supported": True, **fetch_and_write(
                GLONASS_ORBIT_URL, glonass=True)}

        failed = [k for k in ("gps", "glonass")
                  if result[k].get("ok") is False]
        result["ok"] = not failed
        result["wrote"] = any(result[k].get("wrote") for k in ("gps", "glonass"))
        self._send_json(200 if not failed else 502, result)

    @staticmethod
    def _backup_hint(prefix):
        """A device FAMILY guess for a backup with no -device.json - i.e. every backup made
        before 2026-08-27. Not a serial and not pretending to be one, but enough to stop the
        UI offering to restore an Ambit3's regions onto a Kailash, which is the actual risk
        André pointed at. Keyed on files only one family ever produces:
          kailash-*.json         only the Kailash archive path writes these
          custommodes/apps/
          trainingprogram .bin   SBEM regions a Kailash does not declare at all
        Returns "kailash", "ambit", or "" when neither is decidable."""
        if (Path(f"{prefix}-kailash-history.json").exists()
                or Path(f"{prefix}-kailash-tracklog.json").exists()):
            return "kailash"
        if Path(f"{prefix}-legacy-settings.json").exists():
            return "legacy"
        for region in ("custommodes", "apps", "trainingprogram"):
            if Path(f"{prefix}-{region}.bin").exists():
                return "ambit"
        return ""

    @staticmethod
    def _backup_device(prefix):
        """The watch a backup was taken from: {"model","serial"} from its -device.json, or
        empty strings when it predates that stamp (2026-08-27) - "unknown", not "mine"."""
        try:
            d = json.loads(Path(f"{prefix}-device.json").read_text())
            return str(d.get("model") or ""), str(d.get("serial") or "")
        except Exception:  # noqa: BLE001 - missing or unreadable both mean "unknown"
            return "", ""

    def _handle_backups_list(self):
        """Every backup made so far - just a directory listing, real prefixes `nav --save`/
        `restore` already understand, nothing invented here."""
        BACKUP_DIR.mkdir(exist_ok=True)
        backups = []
        seen_prefixes = set()
        for routes_file in sorted(BACKUP_DIR.glob("*-routes.bin"), reverse=True):
            prefix = str(routes_file)[:-len("-routes.bin")]
            waypoints_file = Path(f"{prefix}-waypoints.bin")
            if not waypoints_file.exists():
                continue  # an incomplete save - both files always get written together
            backups.append({
                "prefix": prefix,
                "label": Path(prefix).name,
                "createdAt": routes_file.stat().st_mtime,
                "hasEmber": Path(f"{prefix}-ember.json").exists(),
                "hasRoutes": True,
                "hasKailash": Path(f"{prefix}-kailash-history.json").exists()
                              or Path(f"{prefix}-kailash-tracklog.json").exists(),
                "deviceModel": self._backup_device(prefix)[0],
                "deviceSerial": self._backup_device(prefix)[1],
                "deviceHint": self._backup_hint(prefix),
                "hasLegacy": Path(f"{prefix}-legacy-settings.json").exists(),
            })
            seen_prefixes.add(prefix)
        # Ember-only backups (no watch connected when the backup was made - a Garmin owner, or
        # no watch at all) have no -routes.bin, so the loop above never finds them. List them
        # too, or they'd be made successfully but then invisible forever.
        for ember_file in sorted(BACKUP_DIR.glob("*-ember.json"), reverse=True):
            prefix = str(ember_file)[:-len("-ember.json")]
            if prefix in seen_prefixes:
                continue
            backups.append({
                "prefix": prefix,
                "label": Path(prefix).name,
                "createdAt": ember_file.stat().st_mtime,
                "hasEmber": True,
                "hasRoutes": False,
                "hasKailash": Path(f"{prefix}-kailash-history.json").exists()
                              or Path(f"{prefix}-kailash-tracklog.json").exists(),
                "deviceModel": self._backup_device(prefix)[0],
                "deviceSerial": self._backup_device(prefix)[1],
                "deviceHint": self._backup_hint(prefix),
                "hasLegacy": Path(f"{prefix}-legacy-settings.json").exists(),
            })
            seen_prefixes.add(prefix)
        # Kailash archives have neither -routes.bin nor -ember.json, so neither loop above
        # finds them - they would be written successfully and then be invisible forever, the
        # same trap the Ember-only loop exists to avoid.
        # Ambit1/2 archives, same reason as the Kailash loop below: no -routes.bin, no
        # -ember.json, so nothing above would ever list them.
        for lg_file in sorted(BACKUP_DIR.glob("*-legacy-settings.json"), reverse=True):
            prefix = str(lg_file)[:-len("-legacy-settings.json")]
            if prefix in seen_prefixes:
                continue
            model, serial = self._backup_device(prefix)
            backups.append({
                "prefix": prefix, "label": Path(prefix).name,
                "createdAt": lg_file.stat().st_mtime,
                "hasEmber": False, "hasRoutes": False, "hasKailash": False, "hasLegacy": True,
                "deviceModel": model, "deviceSerial": serial, "deviceHint": "legacy",
            })
            seen_prefixes.add(prefix)
        for kail_file in sorted(BACKUP_DIR.glob("*-kailash-history.json"), reverse=True):
            prefix = str(kail_file)[:-len("-kailash-history.json")]
            if prefix in seen_prefixes:
                continue
            backups.append({
                "prefix": prefix,
                "label": Path(prefix).name,
                "createdAt": kail_file.stat().st_mtime,
                "hasEmber": False,
                "hasRoutes": False,
                "hasKailash": True,
                "deviceModel": self._backup_device(prefix)[0],
                "deviceSerial": self._backup_device(prefix)[1],
                "deviceHint": self._backup_hint(prefix),
                "hasLegacy": Path(f"{prefix}-legacy-settings.json").exists(),
            })
            seen_prefixes.add(prefix)
        # A backup that captured a sync snapshot (-sync.json, from 2026-09-12 on) can be a Copy
        # SOURCE. Tag each entry with hasSettings + a lightweight per-category summary (counts
        # only, never the heavy items) so the Copy page can list "choose a backup" and show what
        # it holds. Older backups simply lack the file and read hasSettings:false.
        for b in backups:
            snap_file = Path(f"{b['prefix']}-sync.json")
            b["hasSettings"] = snap_file.exists()
            b["sync"] = None
            b["restoreSwimStyles"] = 0
            if snap_file.exists():
                try:
                    snap = json.loads(snap_file.read_text())
                    b["sync"] = _sync_summary(snap)
                    b["restoreSwimStyles"] = sum(1 for r in _swim_styles_of(snap)
                                                 if any(r.get("vectors") or []))
                except Exception:  # noqa: BLE001 - a bad snapshot just isn't offered as a source
                    b["hasSettings"] = False
            # What Restore puts back, for its confirmation: the routes the backup lists and
            # how many POIs (None: the backup kept no POI list, the watch keeps its own).
            b["restoreRoutes"], b["restorePois"] = None, None
            if b.get("hasRoutes") and b.get("deviceHint") not in ("kailash", "legacy"):
                b["restoreRoutes"], b["restorePois"] = _backup_restore_contents(b["prefix"])
        backups.sort(key=lambda b: b["createdAt"], reverse=True)
        self._send_json(200, {"ok": True, "backups": backups})

    def _handle_ble_status(self):
        """GET /api/ble/status - read-only, safe to poll like DeviceService's own USB
        heartbeat. "subscribed" is the real "transport is live" signal (the watch has
        subscribed to our notify characteristic) - same meaning as
        AmbitBleModule.kt's nativeInitStarted gate on the Android side."""
        status = ble_bridge.bridge.status()
        # Linux: a watch paired here gets this computer's identity in its first session
        # (_pairing_fix_on_status); "notice" puts a line on Home: "failed" until it has
        # worked, "unsupported" (settings with no pairing list) or "no_key" until the next
        # pairing or Forget.
        _pairing_fix_on_status(status)
        fix = _pairing_fix()
        self._send_json(200, {**status,
                              "pairing_fix": {"pending": bool(fix and fix.pending),
                                              "failed": bool(fix and fix.failed()),
                                              "notice": fix.notice() if fix else ""},
                              "reading_moves": _BLE_MOVES_PROGRESS[0],
                              "writing_route": _BLE_ROUTE_PROGRESS[0]})

    def _handle_ble_logs_summary(self):
        """GET /api/ble/logs/summary - the first real post-handshake 0x1200 request in the
        activity-log sequence (tools/ble_logs.py). Deliberately NOT the full activity list:
        that needs a pagination loop this project hasn't verified against a live watch yet
        (see ble_logs.py's own docstring for exactly what's missing and why it isn't
        guessed). Returns the raw reply as hex - real, tested plumbing, not a parsed
        result - so this is honest about being a first slice, not the finished feature."""
        if not ble_bridge.bridge.status().get("handshake_done"):
            self._send_json(409, {"ok": False, "error": "no BLE connection with a "
                                   "completed handshake - connect first"})
            return
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_logs                                      # noqa: PLC0415
        try:
            ble_bridge.bridge.set_dry_run(False)
            reply = ble_logs.fetch_log_summary(ble_bridge.bridge)
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200, {"ok": True, "payload_hex": reply.hex(), "len": len(reply)})

    def _handle_ble_connect(self, body):
        """POST /api/ble/connect {"forget": bool} - starts the ble_server.py daemon (a
        no-op if one is already running) and returns as soon as it's reachable. `forget`
        mirrors ble_server.py's own --forget: NOT the default, since a bond just
        established is what lets a reconnect work - only opt in when pairing is stuck,
        same guidance PROJECT_RULES.md gives for the watch's own "always unpair" menu
        action, not something to do on every connect tap.

        Deliberately does NOT block waiting for the watch to subscribe (an earlier version
        did, up to 25s) - a fresh pairing needs a human to read a passkey off the watch and
        report it back via /api/ble/passkey (HANDOFF.md Milestone 7 item 16), which can
        easily take longer than any bounded wait here would allow, and blocking this
        request would leave the UI with nothing to poll while that's happening. The caller
        polls GET /api/ble/status instead - "subscribed"/"handshake_done"/
        "pending_passkey_device" are exactly the states a connect UI needs to show."""
        status = ble_bridge.bridge.status()
        # A press on Pair with a helper already up but no watch session: a fresh start, so a
        # stuck helper is replaced (X230, 2026-11-25: it answered status and did nothing).
        if status.get("running") and not body.get("auto") and not status.get("handshake_done"):
            ble_bridge.bridge.stop()
            status = ble_bridge.bridge.status()
        fresh = not status.get("running")
        if fresh:
            # Can this computer run the Bluetooth daemon at all? (The Linux download, P5Q,
            # 2026-11-22: python3-dbus / python3-gi missing.)
            try:
                ble_bridge.daemon_command("")
            except ble_bridge.BleBridgeError as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            # Does Bluetooth on this computer answer at all? Asked fresh: no use starting a
            # helper against a service that answers nothing (X230, 2026-11-23).
            if ble_bridge.bluetooth_silent(max_age=0):
                self._send_json(502, {"ok": False, "error": ble_bridge.silent_hint(),
                                      "bluetooth_silent": True})
                return
        # Nothing here touches the computer's Bluetooth settings: no password, no privacy
        # change, no adapter switched off (André, 2026-11-25). A Linux pairing is completed on
        # the watch afterwards (_pairing_fix_on_status).
        try:
            ble_bridge.bridge.start(forget=bool(body.get("forget", False)))
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200, {"ok": True, **ble_bridge.bridge.status()})

    def _handle_ble_privacy(self, body):
        """Linux: the system's own Bluetooth privacy setting (tools/bt_privacy.py), the
        Settings switch "Keep Bluetooth privacy on": the fallback for a watch that still
        forgets this computer after pairing (watch-protocol/09). Off by default.
        GET -> {ok, linux, always}: whether privacy is always on (`Privacy = device` in
        /etc/bluetooth/main.conf).
        POST {always: bool} -> {ok, always, error?}: changes it; the system asks for the
        password once (pkexec) and Bluetooth restarts. Blocks while that prompt is up."""
        sys.path.insert(0, str(TOOLS_DIR))
        import bt_privacy                                    # noqa: PLC0415
        linux = sys.platform.startswith("linux")
        if body is None:
            self._send_json(200, {"ok": True, "linux": linux,
                                  "always": bool(linux and bt_privacy.always_on())})
            return
        self._send_json(200, {"linux": linux, **bt_privacy.set_always(bool(body.get("always")))})

    def _handle_ble_fix_pairing(self, body):
        """POST /api/ble/fix-pairing {"write": bool} - Linux (watch-protocol/09): puts this
        computer's Bluetooth address and an identity key into the watch's pairing record
        (tools/ble_bond_fix.py), over the Bluetooth link, or the cable when the watch is on it.
        Sommet does this by itself after a pairing (_pairing_fix_on_status); this is the same
        by hand, for testing. Without "write" it only reports the record's state: "fix"
        (needs it), "fine", or "no_phone"."""
        status = ble_bridge.bridge.status()
        address = status.get("adapter_address")
        if not address:
            self._send_json(409, {"ok": False, "error": "Sommet's Bluetooth helper is not "
                                  "running, so this computer's Bluetooth address is not known."})
            return
        if status.get("adapter_address_type") not in (None, "public"):
            self._send_json(409, {"ok": False, "error": "This computer's Bluetooth adapter "
                                  "has no fixed address; this fix does not cover it yet."})
            return
        args = ["--json", "--address", address] + (["--write"] if _flag(body, "write") else [])
        _code, out, err = run_tool("ble_bond_fix.py", args, timeout=240)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip()[-300:] or "no answer"}
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_ble_disconnect(self):
        """POST /api/ble/disconnect - tears the daemon down. Leaves the watch's bond alone;
        see ble_bridge.BleBridge.stop()'s own comment."""
        ble_bridge.bridge.stop()
        self._send_json(200, {"ok": True})

    def _handle_bt_paired(self):
        """GET /api/bt/paired - Suunto watches + Magene C406s this computer is paired with
        (tools/bt_bonds.py list), for Home's "Forget Bluetooth device". Nothing else paired
        (mouse, headset) is ever listed."""
        _code, out, err = run_tool("bt_bonds.py", ["list"], timeout=60)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "no answer"}
        self._send_json(200, payload)

    def _handle_bt_forget(self, body):
        """POST /api/bt/forget {"address"} - unpair ONE Suunto watch or Magene (bt_bonds.py
        re-checks it's one of those before removing). Removing the bond sends a C406 back to
        its pair screen; a Suunto watch has to be paired again from its own menu."""
        address = (body or {}).get("address") or ""
        _code, out, err = run_tool("bt_bonds.py", ["forget", address], timeout=60)
        payload = self._parse_last_json_line(out) or {"ok": False, "error": err.strip() or "no answer"}
        self._send_json(200 if payload.get("ok") else 502, payload)

    def _handle_ble_forget(self):
        """POST /api/ble/forget - real request 2026-08-13 ("we need to add a button to
        forget the watch"), for exactly the recovery dance PROJECT_RULES.md already
        recommends for a stuck pairing (always Unpair, never Replace) but that, until now,
        only the watch's own menu could do - the Linux side of the same bond had no UI
        equivalent. ble_bridge.BleBridge.forget() reaches the daemon over its control
        socket regardless of which process spawned it (or if a person started it by hand),
        unlike stop()+start(forget=True) which only works when this backend is the one
        that spawned it. No daemon running at all is not an error here - "already
        forgotten" is a fine outcome for a forget request."""
        fix = _pairing_fix()
        if fix is not None:
            fix.forgotten()            # that pairing is gone: nothing left to complete
        if not ble_bridge.bridge.status().get("running"):
            self._send_json(200, {"ok": True, "removed": 0})
            return
        try:
            removed = ble_bridge.bridge.forget()
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200, {"ok": True, "removed": removed})

    def _handle_ble_passkey(self, body):
        """POST /api/ble/passkey {"passkey": 123456} - a fresh pairing needs this: the
        watch (LE Legacy Passkey Entry, HANDOFF.md Milestone 7 item 16) shows a 6-digit
        code with no way for this app to read it directly, so the UI has to ask the person
        in front of the watch and relay it here. /api/ble/status's own
        "pending_passkey_device" tells the UI when to show that prompt at all."""
        passkey = body.get("passkey")
        if not isinstance(passkey, int):
            self._send_json(400, {"ok": False, "error": "passkey must be an integer"})
            return
        status = ble_bridge.bridge.status()
        try:
            ok = ble_bridge.bridge.submit_passkey(passkey)
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        fix = _pairing_fix()
        if ok and fix is not None:
            # Linux: this pairing gives the watch no identity of this computer; its first
            # session completes the watch's pairing record (watch-protocol/09). Unless the
            # system keeps Bluetooth privacy on (Settings), which gave it one already.
            try:
                import bt_privacy                                # noqa: PLC0415
                privacy_on = bt_privacy.always_on()
            except Exception:                                    # noqa: BLE001 - read-only
                privacy_on = False
            fix.paired(status.get("pending_passkey_device"), status.get("adapter_address"),
                       status.get("adapter_address_type"), privacy_on=privacy_on)
        self._send_json(200 if ok else 409,
                        {"ok": ok, **({} if ok else {"error": "no passkey request pending"})})

    def _handle_device(self):
        """Model/serial/firmware/hardware/battery - tools/device_info.py, added 2026-08-07.
        Real commands write_nav.py already sends (0x0000) or already names from captures but
        never sent (0x0306) - see that file's own docstring for exactly where the reply
        layout came from (openambit's real implementation) and how it was cross-checked
        (hw_version matched HANDOFF.md's independently-documented value exactly once a real
        parsing bug was fixed). Confirmed working against real hardware in this same
        session, unlike most of this backend."""
        if demo_ambit():
            info = demo_json("device.json")
            sys.path.insert(0, str(TOOLS_DIR))
            import row_bridge                                # noqa: PLC0415
            row = row_bridge.load_rows().get("variants", {}).get(DEMO["variant"], {})
            info["model"] = DEMO["variant"]
            if row.get("productName"):
                info["name"] = row["productName"]
            # The sample's firmware/hardware numbers follow the chosen watch: taken from the names
            # of Suunto's own firmware files for each model. A model with no file on record shows
            # none rather than another model's.
            fw_hw = DEMO_FIRMWARE.get(DEMO["variant"])
            if fw_hw:
                info["fw_version"], info["hw_version"] = fw_hw
            else:
                info.pop("fw_version", None)
                info.pop("hw_version", None)
            self._send_json(200, info)
            return
        if use_ble():
            self._handle_device_ble()
            return
        # Read identity first, enumerate+heal only if that FAILS. The Home page re-reads this
        # endpoint every 10s, and it used to enumerate the whole bus (list_watches.py) AND read
        # device_info.py on every one of those polls - two USB open/close cycles per heartbeat.
        # On an Ambit1/2, whose USB link drops and re-presents on each handle close, that doubled
        # churn showed as the watch constantly "connecting/disconnecting" and left the status on
        # "Checking..." for the length of two reads instead of one (Windows Ambit2, 2026-09-04).
        # The enumerate+heal exists only for the hot-swap/stale-pin case (issue #16): the pinned
        # watch was unplugged, so device_info can't open its pid and comes back not-ok. That is
        # exactly - and only - when we now pay for it: enumerate, heal the pin to whatever IS
        # plugged, and read once more. The common steady state (pinned watch still present, no
        # swap) does a single open per poll, matching how snappy the Ambit3 path already felt.
        def _parse_info(raw):
            line = raw.strip().splitlines()[-1] if raw.strip() else ""
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                return None

        code, out, err = run_tool("device_info.py", ["--json"])
        info = _parse_info(out) if code == 0 else None
        if info is None:
            # Likely a stale pin after a hot-swap (the model/connected source the UI uses to
            # decide whether to show the legacy Routes/POIs cards). Heal to whatever is on the
            # bus now, then read again so this same poll already reports the right watch.
            try:
                _lc, _lo, _le = run_tool("list_watches.py", [])
                _ll = _lo.strip().splitlines()[-1] if _lo.strip() else ""
                self._heal_stale_pin(json.loads(_ll).get("watches", []))
            except (json.JSONDecodeError, IndexError, ValueError):
                pass  # enumeration hiccup - fall through to the retry, which self-reports if it fails
            code, out, err = run_tool("device_info.py", ["--json"])
            info = _parse_info(out) if code == 0 else None
        if info is None:
            # Looking on the cable takes seconds on a slow PC. A Bluetooth link that came up
            # meanwhile is the answer, not "no watch" (P5Q, 2026-11-22: POIs left the side bar
            # for a second right after the link).
            if use_ble():
                self._handle_device_ble()
                return
            keepalive_sync()  # reconcile handles (this or another watch may have unplugged)
            self._send_json(502, {"ok": False, "raw_output": out, "stderr": err})
            return
        # Tie the per-connection read cache to whichever watch is actually on the bus now; if it
        # changed since the last poll (hot-swap), this drops the previous watch's cached reads.
        read_cache_note_device(info)
        # Hold one idle HID handle open to every watch on the bus so none of them re-present (and
        # chime) on a tool's - or hid_enumerate's - open/close. See keepalive_sync / _KEEPALIVE.
        # Already-held watches are a no-op, so the steady state opens nothing new each poll.
        keepalive_sync()
        self._send_json(200, {"ok": True, **info})

    def _handle_devices_list(self):
        """GET /api/devices - every Suunto watch on the USB bus, for the Home watch-switcher
        (2026-08-16, porting the Android multi-watch picker). tools/list_watches.py mirrors
        write_nav.Link's own enumerate walk, so the list is exactly the set Link could open.
        Includes `selected` (the product_id currently pinned via /api/device/select, or null)."""
        global SELECTED_PRODUCT_ID
        code, out, err = run_tool("list_watches.py", [])
        last_line = out.strip().splitlines()[-1] if out.strip() else ""
        try:
            info = json.loads(last_line)
        except (json.JSONDecodeError, IndexError):
            self._send_json(502, {"ok": False, "error": "list_watches.py produced no parseable "
                                   "JSON", "raw_output": out, "stderr": err})
            return
        # Self-heal a stale pin (issue #16) - see _heal_stale_pin(). Polled by the Home
        # switcher, so a swap heals on the next refresh; _handle_device heals too (below) so
        # the model/connected signal the UI's legacy-card visibility depends on never spends
        # a poll cycle reporting "not an Ambit1/2" and blanking Routes/POIs after a swap.
        self._heal_stale_pin(info.get("watches", []))
        # Linux: a Bluetooth pairing still to complete is completed over the cable too.
        _pairing_fix_on_usb(info.get("watches", []))
        info["selected"] = SELECTED_PRODUCT_ID
        info["selectedSerial"] = SELECTED_SERIAL
        # A watch linked over Bluetooth, or Testing mode's sample watch, is not on this USB list
        # but still answers /api/activities. Saying so lets the app tell "no watch at all" (show
        # what's saved, skip the read - audit 2026-10-29) from "read it another way".
        info["readsWithoutUsb"] = bool(use_ble() or demo_ambit())
        self._send_json(200, info)

    @staticmethod
    def _heal_stale_pin(watches):
        """Clear the pin if the pinned watch is no longer on the bus; adopt the sole remaining
        watch if exactly one is present. Idempotent and cheap when the pin is already valid.
        Central to issue #16: a stale pin makes every watch endpoint fail ("no <that watch> on
        the USB bus") until it heals. `watches` = list_watches.py entries (productId, serial) -
        the pinned SERIAL must be present too, not just its model (two Peaks, one unplugged)."""
        global SELECTED_PRODUCT_ID, SELECTED_SERIAL, USB_WATCH_PRESENT
        watches = [w if isinstance(w, dict) else {"productId": w} for w in (watches or [])]
        USB_WATCH_PRESENT = bool(watches)
        present = [(w.get("productId"), w.get("serial") or None) for w in watches]
        if SELECTED_PRODUCT_ID is None:
            return
        ok = any(pid == SELECTED_PRODUCT_ID and (SELECTED_SERIAL is None or ser == SELECTED_SERIAL)
                 for pid, ser in present)
        if not ok:
            if len(present) == 1:
                SELECTED_PRODUCT_ID, SELECTED_SERIAL = present[0]
            else:
                SELECTED_PRODUCT_ID, SELECTED_SERIAL = None, None
            _log_pin("heal (bus: "
                     f"{[(pid, _serial_label(ser)) for pid, ser in present]})")  # no serials (#22)

    def _handle_device_select(self, body):
        """POST /api/device/select {"productId": int|null, "serial": str?} - pin which watch
        every subsequent tool targets when several share the USB bus (or null to go back to
        "whichever is plugged"). run_tool() hands the choice to the tools via AMBIT_PRODUCT_ID
        and, when given, AMBIT_SERIAL (the one physical watch among same-model ones)."""
        global SELECTED_PRODUCT_ID, SELECTED_SERIAL
        pid = body.get("productId")
        serial = (body.get("serial") or "").strip() or None
        if pid is None:
            SELECTED_PRODUCT_ID, SELECTED_SERIAL = None, None
            self._send_json(200, {"ok": True, "selected": None, "selectedSerial": None})
            return
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            self._send_json(400, {"ok": False, "error": f"productId must be an integer, got {pid!r}"})
            return
        SELECTED_PRODUCT_ID, SELECTED_SERIAL = pid, serial
        _log_pin("select")
        read_cache_clear()          # a different physical watch: nothing cached belongs to it
        self._send_json(200, {"ok": True, "selected": pid, "selectedSerial": serial})

    def _handle_device_ble(self):
        """The BLE path for /api/device, taken once ble_bridge reports the bootstrap
        handshake is done.

        Real bug, caught live on hardware, 2026-08-11: this originally called
        device_info.py's read_device_info() unchanged, on the assumption that
        `ble_bridge.bridge` presenting the same `.command()` shape as a USB `Link` was
        enough. It isn't - that function SENDS a 0x0000 request and waits for a reply,
        which is the USB (phone-drives) pattern. Over BLE the watch drives the opening
        exchange instead (see ServerLink's own handshake code and HANDOFF.md Milestone 7
        items 9-10, ported from Android's real fix for the identical bug) - the phone
        answers the watch's pushed 0x1201/0x0002, it never gets to ask. Model/serial/fw/hw
        therefore come from `ble_bridge`'s status(), populated by that handshake, not from
        a request made here.

        Battery is different: 0x0306 is a genuine phone-driven request in the flow that
        runs AFTER the handshake (protocol_ble.c's driver path, flags=0x05) - `command()`
        now refuses to run before handshake_done for exactly this reason, so calling it
        here is safe once we already know the handshake completed."""
        status = ble_bridge.bridge.status()
        info = dict(status.get("device_info") or {})
        # Home asks every few seconds. While another Bluetooth job holds the link (a move read
        # takes minutes), answer from what is known instead of queueing behind it: queued, the
        # answer came too late and Home showed the watch gone and back (P5Q, 2026-11-21).
        if not WATCH_LOCK.try_acquire():
            if _BLE_LAST_BATTERY[0] is not None:
                info["battery_percent"] = _BLE_LAST_BATTERY[0]
            self._send_json(200, {"ok": True, "transport": "ble", "busy": True, **info})
            return
        try:
            ble_bridge.bridge.set_dry_run(False)
            battery_reply = ble_bridge.bridge.command(0x0306, b"")
            if len(battery_reply) >= 2:
                info["battery_percent"] = battery_reply[1]
                _BLE_LAST_BATTERY[0] = battery_reply[1]
            # The serial stays the hello's (the cable's and the Android app's serial for this
            # watch). The short number 0x0b1e returns ("1849100781", also in the watch's
            # Bluetooth name) used to replace it, so the same watch had two names (2026-10-26).
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        finally:
            WATCH_LOCK.release()
        self._send_json(200, {"ok": True, "transport": "ble", **info})

    def _handle_firmware_check(self):
        """Latest firmware available for the connected watch + a real download URL -
        tools/firmware_check.py, added 2026-08-07 (see V3_CHANGELOG.md). Read-only: this
        only asks Suunto's own device-info service what's available, nothing is downloaded
        or written to the watch here."""
        if demo_ambit():
            # The sample answer is the Peak's; name the sample watch actually picked in Testing
            # mode (2026-10-22: a sample Ambit3 Sport read "Suunto Ambit 3 Peak" here).
            info = demo_json("firmware.json")
            sys.path.insert(0, str(TOOLS_DIR))
            import row_bridge                                    # noqa: PLC0415
            row = row_bridge.load_rows().get("variants", {}).get(DEMO["variant"], {})
            if row.get("productName"):
                info["model"] = DEMO["variant"]
                info["product"] = row["productName"]
            self._send_json(200, info)
            return
        code, out, err = run_tool("firmware_check.py", ["--json"])
        if code != 0:
            self._send_json(502, {"ok": False, "raw_output": out, "stderr": err})
            return
        last_line = out.strip().splitlines()[-1] if out.strip() else ""
        try:
            info = json.loads(last_line)
        except json.JSONDecodeError:
            self._send_json(502, {"ok": False, "error": "firmware_check.py --json produced "
                                   "no parseable JSON", "raw_output": out})
            return
        # firmware_check.py reports the model as a codename ("Emu", "Jabiru", ...); add the
        # friendly product name so the Firmware page reads "Suunto Ambit 3 Peak", consistent
        # with Home and Watch settings, instead of falling back to the codename.
        if info.get("model") and not info.get("product"):
            sys.path.insert(0, str(TOOLS_DIR))
            import row_bridge                                    # noqa: PLC0415
            row = row_bridge.load_rows().get("variants", {}).get(info["model"], {})
            if row.get("productName"):
                info["product"] = row["productName"]
        self._send_json(200, info)

    def _handle_smartsensor_status(self):
        """GET /api/smartsensor/status - Suunto Smart Sensor (the HR belt) identity/
        battery/heart-rate, tools/smart_sensor.py, added 2026-08-13. Entirely independent
        of DeviceService's watch (this is a second, unrelated BLE peripheral) - read-only,
        real hardware-confirmed. Generous timeout: a just-forgotten belt reconnecting from
        scratch (no cached GATT database) can genuinely take ~35-45s real BLE discovery
        time on this hardware; an already-known/connected belt (the common case) is much
        faster, well under 20s."""
        code, out, err = run_tool("smart_sensor.py", ["--status", "--json"], timeout=70)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "smart_sensor.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_smartsensor_forget(self):
        """POST /api/smartsensor/forget - unpairs/removes the belt from BlueZ entirely
        (org.bluez.Adapter1.RemoveDevice), tools/smart_sensor.py --forget. Real request,
        2026-08-13 (André, after testing the paired flow end to end): a way back to a
        clean slate to re-exercise Pair, with no terminal needed. Not destructive to the
        belt - it holds no bond secret worth losing (Just Works pairing) - so this is a
        safely repeatable Bluetooth-side reset, not a real device action."""
        code, out, err = run_tool("smart_sensor.py", ["--forget", "--json"], timeout=20)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "smart_sensor.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_kailash_share(self, body):
        serial = body.get("serial") if isinstance(body, dict) else None
        if (not isinstance(serial, str) or not serial or "\0" in serial
                or SELECTED_PRODUCT_ID not in (None, 0x002A)
                or (SELECTED_SERIAL and serial != SELECTED_SERIAL)):
            self._send_json(409, {"ok": False, "error": "Select the connected Kailash again."})
            return
        if body.get("home") is not None and not _flag(body, "confirm"):
            self._send_json(400, {"ok": False, "error": "Home write requires confirmation."})
            return
        # The tool checks both the USB identity and the watch's hello on the same handle.
        code, out, err = run_tool("kailash_share.py", [], stdin=json.dumps(body),
                                  product_id=0x002A, serial=serial)
        result = self._parse_last_json_line(out) or {"ok": False, "error": "Kailash did not reply."}
        if result.get("changed"):
            read_cache_clear()
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_kailash_history(self):
        """GET /api/kailash/history - Kailash only. Real, read-only 0x1200
        sml.DeviceHistory query (tools/kailash_history.py --json, added 2026-08-08): visited
        cities/countries, travel stats, and the "activity mode" logbook, all bundled in the
        same reply - see that tool's own docstring for how the query and its two real unit
        conversions (Duration=raw/10, Location=float32 radians) were found and confirmed
        against real hardware. Live-verified end to end this same session against André's own
        watch (1 city/country - matches the watch's own "7R" screen exactly)."""
        if demo_ambit():
            _dp = [
                (50.63,3.06,"France"),(45.92,6.87,"France"),(46.02,7.75,"Switzerland"),
                (46.69,7.86,"Switzerland"),(42.88,-8.54,"Spain"),(31.63,-7.99,"Morocco"),
                (64.15,-21.94,"Iceland"),(69.65,18.96,"Norway"),(27.72,85.32,"Nepal"),
                (28.00,86.85,"Nepal"),(29.65,91.14,"China"),(34.16,77.58,"India"),
                (35.68,139.65,"Japan"),(-33.92,18.42,"South Africa"),(-13.16,-72.54,"Peru"),
                (-49.33,-72.89,"Argentina"),(-54.80,-68.30,"Argentina"),(-51.00,-73.00,"Chile"),
                (51.18,-115.57,"Canada"),(63.07,-151.00,"United States"),(38.57,-109.55,"United States"),
                (-45.03,168.66,"New Zealand"),(-43.60,170.14,"New Zealand"),(-3.07,37.35,"Tanzania"),
            ]
            self._send_json(200, {
                "ok": True, "cities_visited": len(_dp), "countries_visited": 15,
                "last_known_country": "France", "last_known_time": "2026-08-29T18:42:00",
                "travelling_days": 168, "travelled_distance_m": 128000000.0,
                "furthest_from_home_m": 19100000.0, "last_known_location": [50.63, 3.06],
                "sessions": [],
                "visited_places": [{"lat": a, "lon": b, "country": c} for (a, b, c) in _dp],
            })
            return
        code, out, err = run_tool("kailash_history.py", ["--json"])
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "kailash_history.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_watch_steps(self):
        """GET /api/watch/steps[?device=PID&serial=S] - the Ambit3's own daily step counts,
        the last 30 days, oldest first, the last one being today so far (tools/ambit_steps.py,
        read-only 0x1200 DeviceHistory query, read off André's Peak over USB 2026-10-18).
        Reply {"ok", "days": [{"date", "steps", "today"}], "timestamp", ...}. Peak, Sport, Run,
        Vertical and Traverse (Alpha): each model's ids by name from its own descriptor
        (ambit_steps.ids_from_schema). The Ambit1/2 have no step counter: {"ok": false,
        "unsupported": true}. The Kailash keeps its steps as timeline samples: today's count only
        (_send_kailash_steps, tools/kailash_steps.py)."""
        if demo_ambit():
            import datetime as _dt                           # noqa: PLC0415 - module-level name is the class
            today = _dt.date.today()
            counts = [8412, 11250, 6930, 15402, 9876, 4210, 7650, 12034, 9120, 3480]
            self._send_json(200, {"ok": True, "demo": True, "days": [
                {"date": (today - _dt.timedelta(days=len(counts) - 1 - i)).isoformat(),
                 "steps": n, "today": i == len(counts) - 1} for i, n in enumerate(counts)]})
            return
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        device_pid = None
        raw_device = query.get("device", [None])[0]
        if raw_device:
            try:
                device_pid = int(raw_device, 16) if raw_device.lower().startswith("0x") \
                    else int(raw_device)
            except ValueError:
                device_pid = None
        device_serial = (query.get("serial", [None])[0] or "").strip() or None
        if device_pid in KAILASH_PRODUCT_IDS or (device_pid is None and device_serial is None
                                                 and linked_is_kailash()):
            self._send_kailash_steps(device_pid, device_serial)
            return
        if device_pid is None and device_serial is None:
            if selected_is_legacy():
                self._send_json(200, {"ok": False, "unsupported": True,
                                      "error": "this watch has no step counter"})
                return
            if use_ble():
                sys.path.insert(0, str(TOOLS_DIR))
                import ambit_steps                           # noqa: PLC0415
                try:
                    ble_bridge.bridge.set_dry_run(False)
                    info = ambit_steps.read_steps(ble_bridge.bridge)
                except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError,
                        ValueError) as exc:
                    self._send_json(502, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, {**info, "transport": "ble", "device": ble_device_key()})
                return
        code, out, err = run_tool("ambit_steps.py", ["--json"],
                                  product_id=device_pid, serial=device_serial)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "ambit_steps.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _send_kailash_steps(self, device_pid, device_serial):
        """The Kailash's steps for /api/watch/steps: today's count only (tools/kailash_steps.py).
        Its 30 stored days carry wrong dates on 29 days in 30, so they are not sent; each sync
        stores today's count, and a day's last sync keeps that day's total. Same reply shape as
        the Ambit3's, one day with "today": true."""
        if use_ble() and device_pid is None and device_serial is None:
            sys.path.insert(0, str(TOOLS_DIR))
            import kailash_steps                             # noqa: PLC0415
            try:
                ble_bridge.bridge.set_dry_run(False)
                info = kailash_steps.read_steps(ble_bridge.bridge)
            except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError, ValueError) as exc:
                self._send_json(502, {"ok": False, "error": str(exc)})
                return
            extra = {"transport": "ble", "device": ble_device_key()}
        else:
            code, out, err = run_tool("kailash_steps.py", ["--json"],
                                      product_id=device_pid, serial=device_serial)
            info = self._parse_last_json_line(out)
            if info is None:
                self._send_json(502, {"ok": False, "error": "kailash_steps.py --json produced "
                                       "no parseable JSON", "raw_output": out, "stderr": err})
                return
            extra = {}
        reply = kailash_steps_reply(info, datetime.now().date())
        self._send_json(200 if reply.get("ok") else 502, {**reply, **extra})

    def _handle_kailash_tracklog(self):
        """GET /api/kailash/tracklog - Kailash only. Real, read-only flash read of the
        TrackLog region (tools/kailash_tracklog.py --json, added 2026-08-08), reshaped into
        a JSON array `activities` of the same activity shape ActivityService/GarminService
        already use (name/startTime/distanceMeters/durationSeconds/track/gpxText) so the
        existing ActivityCard/MapView QML needs no new code to show them. Real, 2026-08-09:
        each real DeviceHistory session (the "activity mode" logbook) gets its own real GPS
        segment, correlated by timestamp against these TrackLog points (see
        kailash_tracklog.py's own split_into_activities() docstring) - falls back to one
        bundled activity if nothing correlates. No ascent/FIT here - TrackLog carries no
        confirmed altitude field and there's no FIT writer for this format (see that tool's
        own docstring). A real ~1.3MB flash read over USB, not a short SBEM query - slower
        than most endpoints here, hence the longer timeout. Live-verified this same session:
        56 real points, distance/track matching the watch's known location."""
        code, out, err = run_tool("kailash_tracklog.py", ["--json"], timeout=300)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "kailash_tracklog.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    # Ambit1 settings, mapped onto the SAME schema the Ambit3 page consumes so one Watch
    # settings screen serves both. André, 2026-08-23: "ambit setting just show like before,
    # not at all like ambit 3...please solve it, matching device capabilities".
    #
    # (key, label, screen, control, choices, unit) - labels/controls/screens deliberately
    # reuse settings_write.py's own AMBIT3_DISPLAY wording so a field is named identically on
    # both watches. Only fields the Ambit1 actually reports are listed; anything the device
    # has no field for is simply absent rather than shown greyed or faked.
    LEGACY_SETTING_SPECS = [
        # --- General -------------------------------------------------------------------
        ("language",             "Language",              "general",  "dropdown",
         [[0,"Dansk"],[1,"Deutsch"],[2,"English"],[3,"Espanol"],[4,"Francais"],[5,"Italiano"],
          [6,"Nederlands"],[7,"Norsk"],[8,"Portugues"],[9,"Suomi"],[10,"Svenska"],
          [11,"Chinese"],[12,"Japanese"],[13,"Korean"],[14,"Cestina"],[15,"Polski"],
          [16,"Russian"]], None),
        ("backlight_mode",       "Backlight mode",        "general",  "dropdown",
         [[0,"Normal"],[1,"Off"],[2,"Night"],[3,"Toggle"]], None),
        ("backlight_brightness", "Backlight brightness",  "general",  "slider", None, "%"),
        ("display_brightness",   "Display contrast",      "general",  "slider", None, "%"),
        ("display_is_negative",  "Display",               "general",  "radio",
         [[0,"Light"],[1,"Dark"]], None),
        ("tones_mode",           "Tones",                 "general",  "radio",
         [[0,"Off"],[1,"On"]], None),
        ("timemode_button_lock", "Button lock, time mode","general",  "radio",
         [[0,"Actions only"],[1,"All buttons"]], None),
        ("sportmode_button_lock","Button lock, sport mode","general", "radio",
         [[0,"Actions only"],[1,"All buttons"]], None),
        ("sync_time_w_gps",      "GPS time keeping",      "general",  "radio",
         [[0,"Off"],[1,"On"]], None),
        ("gps_position_format",  "GPS position format",   "general",  "dropdown",
         [[0,"WGS84 hd.d"],[1,"WGS84 hd m.m"],[2,"WGS84 hd m s.s"],[3,"UTM"],[4,"MGRS"]], None),
        ("alti_baro_mode",       "Alti-baro profile",     "general",  "radio",
         [[0,"Automatic"],[1,"Altimeter"],[2,"Barometer"]], None),
        # storm_alarm / fused_alti_disabled are NOT listed on purpose. They exist in
        # libambit's shared struct, but across BOTH of André's captures - in which he
        # deliberately exercised every settings control - SuuntoLink never wrote either byte
        # (@61, @62). Neither appears in the Ambit1's Devices.xml options. The "Storm alarm"
        # on this watch is an installed App, not a built-in setting. Showing them would be
        # exposing struct padding as features.
        ("compass_declination_dir", "Compass declination", "general", "dropdown",
         [[0,"Off"],[1,"East"],[2,"West"]], None),
        ("compass_declination_deg", "Declination degrees", "general", "number", None, "deg"),
        ("time_format",          "Time format",           "general",  "radio",
         [[0,"24h"],[1,"12h"]], None),
        ("date_format",          "Date format",           "general",  "dropdown",
         [[0,"dd.mm.yy"],[1,"mm/dd/yy"],[2,"yy-mm-dd"]], None),
        # alarm_enable / alarm hour+minute are NOT listed. André: "I see alarm on watch
        # settings...never seen on suunto link..I believe it is only on the watch no?" -
        # correct. SuuntoLink has no clock-alarm control at all: its only "alarm" strings are
        # getSunriseAlarmTime / createSunAlertInput (sunrise-sunset alerts) and
        # TXT_STORM_ALARM. And across both captures it never wrote bytes 26-28. So the alarm
        # is set on the watch itself; offering a bare On/Off here - with no time, and with a
        # write nothing has ever demonstrated - would be inventing a control.
        # Same for dual_time (@31-32), never written either.
        # --- Units ---------------------------------------------------------------------
        ("units_mode",           "Units",                 "units",    "radio",
         [[0,"Metric"],[1,"Imperial"],[2,"Advanced"]], None),
        # --- Personal ------------------------------------------------------------------
        ("weight_kg",            "Weight",                "personal", "number", None, "kg"),
        ("length_cm",            "Height",                "personal", "number", None, "cm"),
        ("birthyear",            "Birth year",            "personal", "number", None, None),
        ("is_male",              "Gender",                "personal", "radio",
         [[0,"Female"],[1,"Male"]], None),
        ("max_hr",               "Max HR",                "personal", "number", None, "bpm"),
        ("rest_hr",              "Rest HR",               "personal", "number", None, "bpm"),
        ("fitness_level",        "Activity level",        "personal", "number", None, None),
        # Bike POD calibration. The wire stores a FACTOR x10000; SuuntoLink shows the wheel
        # circumference in mm and prints the factor underneath (André's own screenshot:
        # "2050 mm" with "1.000" below it). 2050 never appears in any settings write, so the
        # mm figure is derived: mm = factor * 2050. His min/max probes land exactly on the
        # ends of SuuntoLink's own input range - factor 0.02 -> 41 mm, factor 2.0 -> 4100 mm.
        # Shown in mm here for the same reason SuuntoLink does: a circumference is meaningful,
        # a bare 1.0 is not.
        ("bikepod_calibration",  "Bike POD 1 calibration","general",  "number", None, "mm"),
        ("bikepod_calibration2", "Bike POD 2 calibration","general",  "number", None, "mm"),
    ]
    # The per-unit choices only apply when units_mode is Advanced - same rule as the Ambit3.
    LEGACY_UNIT_SPECS = [
        ("distance",     "Distance",      [[0,"km"],[1,"mi"]]),
        ("altitude",     "Altitude",      [[0,"m"],[1,"ft"]]),
        ("height",       "Height",        [[0,"cm"],[1,"ft"]]),
        ("weight",       "Weight",        [[0,"kg"],[1,"lbs"]]),
        ("temperature",  "Temperature",   [[0,"C"],[1,"F"]]),
        ("pressure",     "Air pressure",  [[0,"hPa"],[1,"inHg"]]),
        ("speed",        "Speed",         [[0,"km/h"],[1,"mph"]]),
        ("verticalspeed","Vertical speed",[[0,"m/s"],[1,"ft/min"]]),
        ("heartrate",    "Heart rate",    [[0,"bpm"],[1,"%"]]),
        ("compass",      "Compass",       [[0,"degrees"],[1,"mils"]]),
    ]

    # Fields safe to offer as editable: their wire meaning is confirmed and the UI value maps
    # 1:1 onto the stored byte. weight_kg is deliberately absent - the UI shows kg while the
    # wire field is a scaled u16.
    LEGACY_WRITABLE = {
        "language", "backlight_mode", "backlight_brightness", "display_brightness",
        "display_is_negative", "tones_mode", "timemode_button_lock", "sportmode_button_lock",
        "sync_time_w_gps", "gps_position_format", "alti_baro_mode",
        "time_format", "date_format", "units_mode",
        "birthyear", "max_hr", "rest_hr", "fitness_level", "is_male", "length_cm",
        "compass_declination_dir", "compass_declination_deg", "navigation_style",
        # Scaled fields - editable now that the conversion is known and confirmed against the
        # capture (weight x100: a real write of 25000 read back as 250.0 kg; calibration
        # x10000: 10000/200/20000 in the capture are the factors 1.0 / 0.02 / 2.0).
        "weight_kg", "bikepod_calibration", "bikepod_calibration2",
    }
    # The Ambit2 S (Colibri) and Ambit2 R (Greentit) have no barometer: SuuntoLink 4.1.15's
    # supportsAltiBaroProfile is false for both (ambit/sport_mode.js, run per codename,
    # watch-protocol/10), true for the Ambit1 and Ambit2. Their alti-baro row is left out and a
    # write is refused, as for any field a watch doesn't have.
    LEGACY_NO_BAROMETER = {0x001A, 0x001D}
    # UI key -> the CLI's own field name where they differ.
    LEGACY_WRITE_KEY = {"length_cm": "length", "weight_kg": "weight"}
    # UI value -> wire value. The watch stores these scaled; the UI edits the real quantity.
    LEGACY_WRITE_SCALE = {"weight_kg": 100}
    # Wheel circumference that corresponds to a calibration factor of exactly 1.000, taken
    # from SuuntoLink's own display. Used only to convert between the mm the user edits and
    # the factor the watch stores.
    BIKEPOD_REFERENCE_MM = 2050

    def _handle_settings_write_ambit1(self, body):
        """The Ambit1 half of POST /api/settings - one field per call, read-modify-write."""
        fields = (body or {}).get("fields") or []
        confirm = _flag(body, "confirm")
        results = []
        sys.path.insert(0, str(TOOLS_DIR))
        import legacy_link                                      # noqa: PLC0415
        env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
        old_env = os.environ.get("AMBIT_PRODUCT_ID")
        if env_pid:
            os.environ["AMBIT_PRODUCT_ID"] = env_pid
        try:
            for f in fields:
                results.append(self._legacy_setting_write(legacy_link, f.get("field"),
                                                          f.get("value"), confirm))
        finally:
            if env_pid:
                if old_env is None:
                    os.environ.pop("AMBIT_PRODUCT_ID", None)
                else:
                    os.environ["AMBIT_PRODUCT_ID"] = old_env
        ok = all(r.get("ok") for r in results) and bool(results)
        self._send_json(200 if ok else 502,
                        {"ok": ok, "wrote": confirm and ok, "fields": results})

    def _legacy_setting_write(self, legacy_link, key, value, confirm):
        """One Ambit1/2 settings field through ambit_legacy_cli settings-write (0x0b01, a
        read-modify-write of the watch's own record), as the Watch Settings page writes it; the
        caller sets AMBIT_PRODUCT_ID. Returns that field's result."""
        if key and key.startswith("unit_"):
            cli_key = "units." + key[len("unit_"):]
        elif key == "alti_baro_mode" and SELECTED_PRODUCT_ID in self.LEGACY_NO_BAROMETER:
            return {"field": key, "ok": False, "error": "this watch has no barometer"}
        elif key in self.LEGACY_WRITABLE:
            cli_key = self.LEGACY_WRITE_KEY.get(key, key)
        else:
            return {"field": key, "ok": False, "error": "not writable on this watch"}
        try:
            scale = self.LEGACY_WRITE_SCALE.get(key)
            if scale:
                value = int(round(float(value) * scale))
            elif key.startswith("bikepod_calibration"):
                # mm back to the stored factor x10000
                value = int(round(float(value) / self.BIKEPOD_REFERENCE_MM * 10000))
            with WATCH_LOCK:
                r = legacy_link.settings_write(cli_key, value, dry_run=not confirm)
            r["field"] = key
            return r
        except (RuntimeError, ValueError, TypeError) as exc:
            return {"field": key, "ok": False, "error": str(exc)}

    def _handle_settings_read_ambit1(self):
        """The Ambit1 half of GET /api/settings - its real settings in the Ambit3's schema.

        Writable as of 2026-08-23: the settings WRITE format was solved from André's own USB
        capture (command 0x0b01 carrying the same 132-byte struct the read returns - see
        ambit_legacy_cli.c's cmd_settings_write). Only the fields whose meaning is confirmed
        are marked writable. Scaled fields (weight x100, bike POD calibration x10000) are
        converted by LEGACY_WRITE_SCALE on the way out, so the UI edits the real quantity."""
        out, failed = self._legacy_settings_read()
        if failed is not None:
            self._send_json(502, failed)
            return
        self._send_json(200, {"ok": True, "variant": "Bluebird", "settings": out})

    def _legacy_settings_read(self):
        """The Ambit1/2's settings as the Watch Settings page shows them: ({key: entry}, None),
        or (None, the error reply). Shared with the Copy page (watch-protocol/10 L14)."""
        sys.path.insert(0, str(TOOLS_DIR))
        import legacy_link                                      # noqa: PLC0415
        env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
        old_env = os.environ.get("AMBIT_PRODUCT_ID")
        if env_pid:
            os.environ["AMBIT_PRODUCT_ID"] = env_pid
        try:
            with WATCH_LOCK:
                raw = legacy_link.settings()
        except RuntimeError as exc:
            return None, {"ok": False, "error": str(exc)}
        finally:
            if env_pid:
                if old_env is None:
                    os.environ.pop("AMBIT_PRODUCT_ID", None)
                else:
                    os.environ["AMBIT_PRODUCT_ID"] = old_env
        if not raw.get("ok"):
            return None, raw

        # Calibration factor -> the circumference SuuntoLink shows.
        for ck in ("bikepod_calibration", "bikepod_calibration2"):
            if ck in raw:
                raw[ck] = round(float(raw[ck]) * self.BIKEPOD_REFERENCE_MM)

        # Split the declination u16 back into the two bytes the watch really stores.
        if "compass_declination" in raw:
            v = int(raw["compass_declination"] or 0)
            raw["compass_declination_dir"] = v & 0xff
            raw["compass_declination_deg"] = (v >> 8) & 0xff

        out = {}
        for key, label, screen, control, choices, unit in self.LEGACY_SETTING_SPECS:
            if key not in raw:
                continue
            if key == "alti_baro_mode" and SELECTED_PRODUCT_ID in self.LEGACY_NO_BAROMETER:
                continue
            entry = {"ok": True, "value": raw[key], "path": key,
                     "writable": key in self.LEGACY_WRITABLE, "screen": screen,
                     "label": label, "control": control}
            if choices:
                entry["choices"] = choices
            if unit:
                entry["unit"] = unit
            if key == "weight_kg":
                entry["decimals"] = 2
            if key.startswith("bikepod_calibration"):
                entry["decimals"] = 0
            # Declination degrees only mean anything once a direction is chosen - André:
            # "if compass declination if off, no declination degrees, if west or east then
            # this menu can appear down it". Same dependency SuuntoLink's own control has.
            if key == "compass_declination_deg":
                entry["showWhen"] = {"field": "compass_declination_dir", "notValue": 0}
            out[key] = entry

        units = raw.get("units") or {}
        for key, label, choices in self.LEGACY_UNIT_SPECS:
            if key not in units:
                continue
            out[f"unit_{key}"] = {
                "ok": True, "value": units[key], "path": f"units.{key}", "writable": True,
                "screen": "units", "label": label, "control": "radio", "choices": choices}
        return out, None

    def _handle_settings_read(self):
        """GET /api/settings[?device=kailash] - Ambit3/Traverse by default; pass
        ?device=kailash for Kailash's own smaller, separately-curated table (added
        2026-08-08, same day as the Ambit3 one - see
        tools/settings_write.py's own docstring for both tables' real sources: SuuntoLink's
        screenshots for the Ambit3, the real 7R iOS app's own screenshots for Kailash).
        Real, read-only 0x1100 DeviceSettings query - see custom_modes_andre.md for how
        entry IDs were confirmed to only ever be looked up fresh per-device, after a real
        bug where a hardcoded ID from one watch's schema silently hit a different field on
        another. Every value in both tables live-verified against real screenshots."""
        if demo_ambit():
            self._send_json(200, demo_json("settings.json"))
            return
        if use_ble():
            self._handle_settings_read_ble()
            return
        # Ambit1: same endpoint and same schema, different reader - settings_write.py speaks
        # SBEM/0x1100, which this family predates.
        if selected_is_legacy():
            self._handle_settings_read_ambit1()
            return
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        device = query.get("device", [None])[0]
        args = ["--json"]
        if device:
            args += ["--device", device]
        code, out, err = run_tool("settings_write.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "settings_write.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_settings_read_ble(self):
        """The BLE path for GET /api/settings - tools/ble_settings.py. Real 0x1100 read,
        never simulated (matches settings_write.py's own CLI, which reads for real even in
        its dry-run mode - only the write step there is optional). Device family comes from
        the handshake's own model string (ble_settings.product_id_from_model()), not a
        `?device=` query param - there's no USB descriptor to override it with, and the
        watch already told us what it is."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_settings                                  # noqa: PLC0415
        status = ble_bridge.bridge.status()
        model = status.get("device_info", {}).get("model")
        try:
            ble_bridge.bridge.set_dry_run(False)
            info = ble_settings.read_settings(ble_bridge.bridge, model)
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200 if info.get("ok") else 502, {"transport": "ble", **info})

    def _handle_intervals_activity_level(self, body):
        """POST /api/intervals/activity-level. Body: {athlete_id, api_key, confirm, device?}.
        Recompute the Suunto activity class from the athlete's last 4 weeks of intervals.icu
        training and write it to Personal.ActivityLevel. The app calls this on every sync (USB
        or BLE) so the class stays current with real training load (André, 2026-08-18); only
        the activity class is refreshed here - weight/height/HR are static. Reuses the shared
        settings-write path, so it works over both transports; without confirm:true it's a
        dry-run (computes + shows current vs new, writes nothing)."""
        athlete_id = body.get("athlete_id")
        api_key = body.get("api_key")
        if not athlete_id or not api_key:
            self._send_json(400, {"ok": False, "error": "missing athlete_id/api_key"})
            return
        if demo_ambit():
            self._send_json(200, {"ok": True, "activity_class": 6.0, "wrote": False, "demo": True})
            return
        confirm = _flag(body, "confirm")
        if not use_ble():
            # USB: stats_to_watch computes the class AND only writes when it actually differs
            # from the watch (idempotent - safe to fire on every connect).
            args = [str(athlete_id), str(api_key), "--only", "activity_level", "--json"]
            if body.get("device"):
                args += ["--device", body["device"]]
            if confirm:
                args.append("--write")
            code, out, err = run_tool("stats_to_watch.py", args)
            info = self._parse_last_json_line(out)
            if info is None:
                self._send_json(502, {"ok": False, "error": ("stats_to_watch produced no JSON: "
                                       + (err or out or "")).strip()[:200]})
                return
            self._send_json(200 if info.get("ok") else 502, info)
            return
        # BLE: compute the class (network only), then write it through the BLE settings path.
        code, out, err = run_tool("intervals_stats.py",
                                  [str(athlete_id), str(api_key), "--activity-class"])
        lines = (out or "").strip().splitlines()
        try:
            cls_val = float(lines[-1]) if lines else None
        except ValueError:
            cls_val = None
        if cls_val is None:
            self._send_json(502, {"ok": False, "error": ("could not compute activity class: "
                                   + (err or out or "no output")).strip()[:200]})
            return
        if confirm:
            self._handle_settings_write_ble("activity_level", cls_val, True)
        else:
            self._send_json(200, {"ok": True, "activity_class": cls_val, "wrote": False,
                                  "dry_run": True, "transport": "ble"})

    def _handle_intervals_stats_to_watch(self, body):
        """POST /api/intervals/stats-to-watch. Body: {athlete_id, api_key, confirm, device?}.
        Write the FULL personal profile (weight, height, gender, max/rest HR, and the derived
        activity class) from intervals.icu to the watch - the "Import my stats -> watch" sync
        toggle (André, 2026-08-18). Cable: stats_to_watch.py's Personal.* write path
        (idempotent, dry-run without confirm). Bluetooth (🟣78, 2026-10-27): the same fields
        through stats_to_watch.sync_over_link on ble_bridge.bridge - one settings read, then a
        confirmed write only for each field that differs."""
        athlete_id = body.get("athlete_id")
        api_key = body.get("api_key")
        if not athlete_id or not api_key:
            self._send_json(400, {"ok": False, "error": "missing athlete_id/api_key"})
            return
        if demo_ambit():
            self._send_json(200, {"ok": True, "wrote": False, "demo": True})
            return
        confirm = _flag(body, "confirm")
        if use_ble():
            sys.path.insert(0, str(TOOLS_DIR))
            import intervals_stats                           # noqa: PLC0415
            import stats_to_watch                            # noqa: PLC0415
            try:
                stats = intervals_stats.fetch_watch_stats(str(athlete_id), str(api_key))
            except Exception as exc:  # noqa: BLE001 - network / intervals.icu errors
                self._send_json(502, {"ok": False, "error": f"intervals.icu: {exc}"[:200]})
                return
            model = ble_bridge.bridge.status().get("device_info", {}).get("model")
            try:
                ble_bridge.bridge.set_dry_run(False)
                info = stats_to_watch.sync_over_link(ble_bridge.bridge, model, stats, confirm)
            except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError, OSError) as exc:
                self._send_json(502, {"ok": False, "transport": "ble", "error": str(exc)})
                return
            finally:
                try:
                    ble_bridge.bridge.set_dry_run(True)
                except Exception:  # noqa: BLE001 - best effort back to the safe default
                    pass
            self._send_json(200 if info.get("ok") else 502, {"transport": "ble", **info})
            return
        # No --only: stats_to_watch considers every mapped field and writes just the ones that
        # differ from the watch. --json gives the app the machine-readable preview/result.
        args = [str(athlete_id), str(api_key), "--json"]
        if body.get("device"):
            args += ["--device", body["device"]]
        if confirm:
            args.append("--write")
        code, out, err = run_tool("stats_to_watch.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": ("stats_to_watch produced no JSON: "
                                   + (err or out or "")).strip()[:200]})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_fit_split(self, body):
        """POST /api/fit/split {fit_base64, at_s} -> {ok, parts: [{fit, startTime, durationSeconds,
        movingSeconds, distanceMeters, ascentMeters, energyKcal, sport, gpx}, x2]} - sync/06 "Split
        here": tools/fit_split.py cuts the file at the long stop starting at_s seconds in, and
        each half is read like any bike-computer ride (tools/fit_decode.py). The original FIT is
        not touched; the app keeps it."""
        sys.path.insert(0, str(TOOLS_DIR))
        import fit_split
        try:
            data = base64.b64decode((body or {}).get("fit_base64") or "", validate=False)
            at_s = body.get("at_s")
            halves = fit_split.split_fit(data, None if at_s is None else int(at_s))
        except (ValueError, TypeError, struct.error, IndexError) as e:
            self._send_json(422, {"ok": False, "error": str(e)})
            return
        parts = []
        with tempfile.TemporaryDirectory() as tmp:
            for n, half in enumerate(halves, 1):
                fit_path = os.path.join(tmp, f"part{n}.fit")
                gpx_path = fit_path + ".gpx"
                with open(fit_path, "wb") as fh:
                    fh.write(half)
                code, out, _err = run_tool("fit_decode.py", [fit_path, "--gpx", gpx_path])
                try:
                    summary = json.loads(out.strip().splitlines()[-1]) if code == 0 else {}
                except (json.JSONDecodeError, IndexError):
                    summary = {}
                if not summary.get("ok"):
                    self._send_json(422, {"ok": False, "error": f"part {n} of the split can't be read back"})
                    return
                gpx_text = ""
                if summary.get("trackPoints") and os.path.exists(gpx_path):
                    with open(gpx_path) as fh:
                        gpx_text = fh.read()
                parts.append({
                    "fit": base64.b64encode(half).decode("ascii"),
                    "sport": summary.get("sport"),
                    "startTime": summary.get("startTime"),
                    "durationSeconds": summary.get("durationSeconds"),
                    "movingSeconds": summary.get("movingSeconds"),
                    "distanceMeters": summary.get("distanceMeters"),
                    "ascentMeters": summary.get("ascentMeters"),
                    "energyKcal": summary.get("energyKcal"),
                    "gpx": gpx_text,
                })
        self._send_json(200, {"ok": True, "parts": parts})

    def _handle_fit_times(self, body):
        """POST /api/fit/times {fits: [base64, ...]} -> {ok, times: [{elapsed_s, timer_s}, ...]},
        one entry per FIT, in order; null fields for a file that can't be read (sync/06: the
        desktop fills moving_s of moves stored before it was kept)."""
        sys.path.insert(0, str(TOOLS_DIR))
        import activity_streams
        times = []
        for b64 in (body or {}).get("fits") or []:
            entry = {"elapsed_s": None, "timer_s": None}
            try:
                sm = activity_streams.streams_from_fit(base64.b64decode(b64 or "", validate=False), 100)["summary"]
                entry = {"elapsed_s": sm.get("elapsed_s"), "timer_s": sm.get("timer_s")}
            except (ValueError, TypeError, struct.error, IndexError, KeyError):
                pass
            times.append(entry)
        self._send_json(200, {"ok": True, "times": times})

    def _handle_activity_streams(self, body):
        """POST /api/activity/streams {fit_base64, points?} -> tools/activity_streams.py output:
        the chart streams (time, distance, heart rate, power, cadence, speed, altitude, position,
        temperature), laps (+ whether they were pressed or automatic), pool lengths and sets, and
        the session totals. Decoded in-process (no watch involved, so no WATCH_LOCK)."""
        fit_b64 = (body or {}).get("fit_base64") or ""
        points = int((body or {}).get("points") or 2000)
        try:
            data = base64.b64decode(fit_b64, validate=False)
        except (ValueError, TypeError):
            self._send_json(400, {"ok": False, "error": "fit_base64 is not base64"})
            return
        if not data:
            self._send_json(400, {"ok": False, "error": "need fit_base64"})
            return
        sys.path.insert(0, str(TOOLS_DIR))
        import activity_streams
        try:
            out = activity_streams.streams_from_fit(data, max(100, min(points, 10000)))
        except (ValueError, struct.error, IndexError) as e:
            self._send_json(422, {"ok": False, "error": f"couldn't read this FIT ({e})"})
            return
        self._send_json(200, out)

    _zones_cache = {}   # api_key -> (fetched_at, groups)

    def _handle_intervals_zones(self, body):
        """POST /api/intervals/zones {athlete_id, api_key} -> {ok, groups:[{types, ftp,
        power_zones (% of FTP), power_zone_names, hr_zones (bpm upper bounds), hr_zone_names, lthr,
        max_hr, threshold_pace, pace_zones}]}. intervals.icu's per-sport settings, which the
        activity screen's zone bars and zone colours use. Cached for an hour per key."""
        aid, key = (body or {}).get("athlete_id"), (body or {}).get("api_key")
        if not aid or not key:
            self._send_json(400, {"ok": False, "error": "need athlete_id and api_key"})
            return
        hit = Handler._zones_cache.get(key)
        if hit and time.time() - hit[0] < 3600:
            self._send_json(200, {"ok": True, "groups": hit[1], "cached": True})
            return
        auth = base64.b64encode(b"API_KEY:" + str(key).encode()).decode()
        req = urllib.request.Request(
            f"https://intervals.icu/api/v1/athlete/{urllib.parse.quote(str(aid))}/sport-settings",
            headers={"Authorization": "Basic " + auth, "User-Agent": "Sommet/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            self._send_json(502, {"ok": False, "error": f"intervals.icu: HTTP {e.code}"})
            return
        except (urllib.error.URLError, OSError, ValueError) as e:
            self._send_json(502, {"ok": False, "error": f"couldn't reach intervals.icu ({e})"})
            return
        keep = ("types", "ftp", "power_zones", "power_zone_names", "hr_zones", "hr_zone_names",
                "lthr", "max_hr", "threshold_pace", "pace_zones", "pace_zone_names")
        groups = [{k: g.get(k) for k in keep} for g in (raw if isinstance(raw, list) else [])]
        Handler._zones_cache[key] = (time.time(), groups)
        self._send_json(200, {"ok": True, "groups": groups})

    def _handle_intervals_planned(self, body):
        """POST /api/intervals/planned {athlete_id, api_key, date: "YYYY-MM-DD"} -> {ok, workouts:
        [{name, type, workout_doc}]}: the structured workouts planned on intervals.icu for that day
        (category WORKOUT, with steps). The activity screen draws their power targets behind an
        indoor ride's power line (shared ActivityViewLogic.workoutBlocks)."""
        aid, key, day = (body or {}).get("athlete_id"), (body or {}).get("api_key"), (body or {}).get("date")
        if not aid or not key or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(day or "")):
            self._send_json(400, {"ok": False, "error": "need athlete_id, api_key and date"})
            return
        auth = base64.b64encode(b"API_KEY:" + str(key).encode()).decode()
        req = urllib.request.Request(
            f"https://intervals.icu/api/v1/athlete/{urllib.parse.quote(str(aid))}/events"
            f"?oldest={day}&newest={day}&category=WORKOUT",
            headers={"Authorization": "Basic " + auth, "User-Agent": "Sommet/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                events = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            self._send_json(502, {"ok": False, "error": f"intervals.icu: HTTP {e.code}"})
            return
        except (urllib.error.URLError, OSError, ValueError) as e:
            self._send_json(502, {"ok": False, "error": f"couldn't reach intervals.icu ({e})"})
            return
        out = [{"name": e.get("name"), "type": e.get("type"), "workout_doc": e.get("workout_doc")}
               for e in (events if isinstance(events, list) else [])
               if (e.get("workout_doc") or {}).get("steps")]
        self._send_json(200, {"ok": True, "workouts": out})

    def _handle_intervals_activity_fit(self, body):
        """POST /api/intervals/activity-fit {api_key, id} -> {ok, fit_base64, origin}. The FIT of an
        activity imported from intervals.icu, fetched on demand for Export (the import only keeps
        the summary + map track). Prefers the file originally uploaded (the device's own FIT -
        e.g. a Suunto app sync); when that isn't a FIT (an eTrex GPX, a TCX) falls back to the FIT
        intervals.icu generates from the activity's streams. Checked live 2026-09-27: both return
        a real FIT for an Ambit3 run (45 KB original, 44 KB generated)."""
        import gzip
        key, act = (body or {}).get("api_key"), (body or {}).get("id")
        if not key or not act or not re.fullmatch(r"i?\d+", str(act)):
            self._send_json(400, {"ok": False, "error": "need api_key and an activity id"})
            return
        auth = base64.b64encode(b"API_KEY:" + str(key).encode()).decode()

        def fetch(kind):
            req = urllib.request.Request(
                f"https://intervals.icu/api/v1/activity/{act}/{kind}",
                headers={"Authorization": "Basic " + auth, "User-Agent": "Sommet/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data

        def is_fit(data):
            return len(data) > 12 and data[8:12] == b".FIT"

        try:
            data, origin = fetch("file"), "original"
            if not is_fit(data):
                data, origin = fetch("fit-file"), "intervals"
        except urllib.error.HTTPError as e:
            self._send_json(502, {"ok": False, "error": f"intervals.icu: HTTP {e.code}"})
            return
        except (urllib.error.URLError, OSError) as e:
            self._send_json(502, {"ok": False, "error": f"couldn't reach intervals.icu ({e})"})
            return
        if not is_fit(data):
            self._send_json(502, {"ok": False, "error": "intervals.icu returned no FIT for it"})
            return
        self._send_json(200, {"ok": True, "origin": origin,
                              "fit_base64": base64.b64encode(data).decode("ascii")})

    def _handle_intervals_plan(self, action, body):
        """POST /api/intervals/plan/upsert {athlete_id, api_key, entry:{uid, date, workout, device?,
        mode?, icuEventId?}} -> {ok, eventId}: create or update the entry's planned workout on the
        athlete's intervals.icu calendar (external_id "sommet:<uid>"; update when icuEventId is
        known, so never a duplicate). POST /api/intervals/plan/delete {athlete_id, api_key,
        eventId}. tools/intervals_events.py."""
        body = body or {}
        aid, akey = body.get("athlete_id"), body.get("api_key")
        if not aid or not akey:
            self._send_json(400, {"ok": False, "error": "intervals.icu not connected"})
            return
        if action == "upsert":
            args = ["upsert", str(aid), str(akey), json.dumps(body.get("entry") or {})]
        else:
            if not body.get("eventId"):
                self._send_json(400, {"ok": False, "error": "no eventId"})
                return
            args = ["delete", str(aid), str(akey), str(body["eventId"])]
        code, out, err = run_tool("intervals_events.py", args)
        info = self._parse_last_json_line(out) or {"ok": False, "error": (err or "no output").strip()[:200]}
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_intervals_workouts(self, body):
        """POST /api/intervals/workouts. Body: {athlete_id, api_key, start, end, mode}. Pull the
        athlete's PLANNED workouts from intervals.icu in [start, end] and return them as dated plan
        entries [{date, mode, workout}] for the Training Program calendar. Reuses
        intervals_workout.py --from-intervals (the same tool a terminal user runs): it reconstructs
        each workout's HR bands from the athlete's own zones and, when the watch is on the cable,
        resolves them to the watch's max/rest (Karvonen) - otherwise it returns the intervals.icu
        bands. Read-only against the watch; nothing is written here (install is the calendar's own
        Install step)."""
        athlete_id = body.get("athlete_id")
        api_key = body.get("api_key")
        start = body.get("start")
        end = body.get("end")
        mode = body.get("mode")
        missing = [k for k, v in (("athlete_id", athlete_id), ("api_key", api_key),
                                  ("start", start), ("end", end), ("mode", mode)) if not v]
        if missing:
            self._send_json(400, {"ok": False, "error": "missing: " + ", ".join(missing)})
            return
        args = ["--from-intervals", "--json",
                "--athlete-id", str(athlete_id), "--api-key", str(api_key),
                "--start", str(start), "--end", str(end), "--mode", str(mode)]
        code, out, err = run_tool("intervals_workout.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": ("intervals_workout produced no JSON: "
                                   + (err or out or "")).strip()[:200]})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_intervals_upload(self, body):
        """POST /api/intervals/upload. Body: {athlete_id, api_key, name?, fit_base64? | gpx?}.
        Push one activity file to intervals.icu via tools/intervals_upload.py (reuses the same
        HTTP-Basic API-key auth as every other intervals call here). Watch moves send fit_base64
        (the FIT carries the logged Suunto App streams that intervals gets from nowhere else);
        eTrex moves are GPX-only, so they send gpx. The desktop's export-scope selector decides
        which activities this is called for - the backend just uploads whatever it's handed."""
        athlete_id = body.get("athlete_id")
        api_key = body.get("api_key")
        if not athlete_id or not api_key:
            self._send_json(400, {"ok": False, "error": "missing athlete_id/api_key"})
            return
        fit_b64 = body.get("fit_base64")
        gpx = body.get("gpx")
        if not fit_b64 and not gpx:
            self._send_json(400, {"ok": False, "error": "no fit_base64 or gpx to upload"})
            return
        suffix = ".fit" if fit_b64 else ".gpx"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(base64.b64decode(fit_b64) if fit_b64 else gpx.encode("utf-8"))
            path = f.name
        try:
            args = [str(athlete_id), str(api_key), path, "--json"]
            if body.get("name"):
                args += ["--name", str(body["name"])]
            code, out, err = run_tool("intervals_upload.py", args)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        info = self._parse_last_json_line(out)
        if info is None:
            # intervals_upload prints a human line on success even without a JSON body; treat a
            # clean exit as success, a non-zero exit (e.g. a real duplicate/401) as the error.
            if code == 0:
                self._send_json(200, {"ok": True, "raw_output": out})
            else:
                self._send_json(502, {"ok": False, "error": (err or out or "upload failed")
                                      .strip()[:300]})
            return
        self._send_json(200 if info.get("ok", True) else 502, info)

    # Garmin Connect body-composition (Garmin Index scale) for the Weight page's "Garmin"
    # source. tools/garmin_weight.py owns the OAuth (garminconnect/garth) + the fetch; here we
    # just shell out. The token store lives under SommetBackups so a login persists.
    GARMIN_TOKENS = str(BACKUP_DIR / "garmin_tokens")

    def _handle_garmin_weight(self):
        """GET /api/garmin/weight?days=N - body composition from Garmin Connect (cached login)."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        days = query.get("days", ["365"])[0]
        code, out, err = run_tool("garmin_weight.py",
                                  ["--days", days, "--tokens", self.GARMIN_TOKENS, "--json"],
                                  timeout=120)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": (err or out or
                                  "garmin_weight produced no JSON").strip()[:300]})
            return
        self._send_json(200 if info.get("ok") else 200, info)  # needLogin is a 200 with ok:false

    def _handle_scale_weighins(self):
        """GET /api/scale/weighins?height=CM&sex=M|F&offset=PCT - one reading per day from the local
        Bluetooth scale (tools/scale_service.py). Body fat / water are ESTIMATED from the impedance
        (Sun et al. 2003) and only present when height, sex and impedance are all known."""
        import scale_service                                   # noqa: PLC0415
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)

        def num(name):
            try:
                return float(q.get(name, [""])[0])
            except ValueError:
                return None
        sex = q.get("sex", [None])[0]
        self._send_json(200, {"ok": True, "source": "scale",
                              "series": scale_service.series(num("height"), sex, num("offset") or 0.0)})

    def _handle_scale_control(self, what, body):
        """POST /api/scale/{start,stop,want,forget}. start takes an optional {address} to pin the
        scale. want {seconds?}: scan for that long from now; the Weight page sends it while it
        is open. It starts nothing: a listener the user stopped stays stopped."""
        listener = scale_listener()
        if what == "start":
            listener.start((body or {}).get("address"))
        elif what == "want":
            listener.want((body or {}).get("seconds"))
        elif what == "stop":
            listener.stop()
        else:
            listener.stop()
            import scale_service                               # noqa: PLC0415
            scale_service.forget()
        self._send_json(200, listener.status())

    def _handle_scale_find(self, body):
        """POST /api/scale/find {seconds?} - listen for scales for the set-up wizard (blocks)."""
        import scale_service                                   # noqa: PLC0415
        if not scale_service.ScaleListener.available():
            self._send_json(200, {"ok": False, "error": "bleak is not installed (pip install bleak)"})
            return
        listener = scale_listener()
        was_listening = listener.listening()
        listener.stop()                                        # one scanner at a time
        try:
            seconds = max(3, min(int((body or {}).get("seconds", 15)), 60))
            found = scale_service.find_scales(seconds)
            self._send_json(200, {"ok": True, "found": found})
        except Exception as e:                                 # noqa: BLE001 - Bluetooth off, busy ...
            self._send_json(200, {"ok": False, "error": str(e) or e.__class__.__name__})
        finally:
            if was_listening:
                listener.start()

    def _handle_garmin_sync(self, what):
        """GET /api/garmin/{activities,health}?days=N via tools/garmin_sync.py (cached login)."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        days = query.get("days", ["30"])[0]
        code, out, err = run_tool("garmin_sync.py",
                                  [f"--{what}", "--days", days,
                                   "--tokens", self.GARMIN_TOKENS, "--json"], timeout=180)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": (err or out or
                                  "garmin_sync produced no JSON").strip()[:300]})
            return
        self._send_json(200, info)  # ok:false + needLogin is still a normal 200

    def _handle_garmin_upload(self, body):
        """POST /api/garmin/upload. Body: {fit_base64? | gpx?, name?}. Upload one activity to
        Garmin Connect (garmin_sync.py --upload). Garmin dedups by start time, so a re-upload is
        reported as a duplicate rather than an error."""
        fit_b64 = body.get("fit_base64")
        gpx = body.get("gpx")
        if not fit_b64 and not gpx:
            self._send_json(400, {"ok": False, "error": "no fit_base64 or gpx to upload"})
            return
        suffix = ".fit" if fit_b64 else ".gpx"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
            f.write(base64.b64decode(fit_b64) if fit_b64 else gpx.encode("utf-8"))
            path = f.name
        try:
            code, out, err = run_tool("garmin_sync.py",
                                      ["--upload", path, "--tokens", self.GARMIN_TOKENS,
                                       "--json"], timeout=120)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": (err or out or
                                  "garmin upload produced no JSON").strip()[:300]})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_garmin_weight_login(self, body):
        """POST /api/garmin/weight/login. Body: {email, password, mfa?}. One-time Garmin login;
        the password is used once, only the OAuth token store is kept."""
        email = body.get("email")
        password = body.get("password")
        if not email or not password:
            self._send_json(400, {"ok": False, "error": "missing email/password"})
            return
        args = ["--login", str(email), str(password), "--tokens", self.GARMIN_TOKENS, "--json"]
        if body.get("mfa"):
            args += ["--mfa", str(body["mfa"])]
        code, out, err = run_tool("garmin_weight.py", args, timeout=120)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": (err or out or
                                  "garmin login produced no JSON").strip()[:300]})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_settings_write(self, body):
        # Ambit1: its own 0x0b01 read-modify-write, not the SBEM 0x1101 path.
        if selected_is_legacy():
            self._handle_settings_write_ambit1(body)
            return

        """POST /api/settings. Body: {"key": str, "value": number, "confirm": bool,
        "device": str (optional, e.g. "kailash")}. Same rehearsal-first pattern as every
        other write in this backend: without confirm:true, runs settings_write.py's own
        --set dry-run (shows current value and what would be written, sends nothing); with
        confirm:true, adds --write for a real 0x1101 send, confirmed by settings_write.py's
        own re-read (its own `ok` is only true if the watch's re-read actually reflects the
        new value - see that file's own write_one())."""
        key = body.get("key")
        value = body.get("value")
        if key is None or value is None:
            self._send_json(400, {"error": "missing \"key\" or \"value\""})
            return
        confirm = _flag(body, "confirm")
        if use_ble():
            self._handle_settings_write_ble(key, value, confirm)
            return
        device = body.get("device")
        args = ["--set", f"{key}={value}", "--json"]
        if device:
            args += ["--device", device]
        if confirm:
            args.append("--write")
        code, out, err = run_tool("settings_write.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "settings_write.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_settings_write_ble(self, key, value, confirm):
        """The BLE path for POST /api/settings - tools/ble_settings.py. Without confirm,
        shows the current value only (a real 0x1100 read - settings_write.py's own dry-run
        never simulates that part either). With confirm, a real 0x1101 (or Kailash's
        single-entry push) write via write_one(), unverified over BLE until tested against
        real hardware the same careful way route writes need to be (see ble_settings.py's
        own docstring)."""
        sys.path.insert(0, str(TOOLS_DIR))
        import ble_settings                                  # noqa: PLC0415
        status = ble_bridge.bridge.status()
        model = status.get("device_info", {}).get("model")
        try:
            ble_bridge.bridge.set_dry_run(False)
            if not confirm:
                current = ble_settings.read_settings(ble_bridge.bridge, model)
                info = {"ok": True, "dry_run": True, "key": key,
                        "current": current.get("settings", {}).get(key),
                        "would_write": value}
            else:
                info = ble_settings.write_setting(ble_bridge.bridge, key, value, model)
        except ble_bridge.BleBridgeError as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        except (RuntimeError, TimeoutError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        self._send_json(200 if info.get("ok") else 502, {"transport": "ble", **info})

    def _sync_clock_usb(self, product_id=None, serial=None):
        """Every sync sets the watch's clock to this computer's time (🟣35), after the
        activities, as the Android app does (🟣26). set_time.py picks the command for the
        watch (the date + time pair, or the Kailash/Traverse 0x1201 push). Best-effort: a
        clock the watch refuses never fails the sync. True when it was set."""
        code, out, err = run_tool("set_time.py", ["--write", "--json"],
                                  product_id=product_id, serial=serial)
        info = self._parse_last_json_line(out) or {}
        if not info.get("ok"):
            print(f"clock not set, the sync goes on: {info.get('error') or err.strip()[-200:]}")
        return bool(info.get("ok"))

    def _sync_clock_ble(self):
        """_sync_clock_usb() over Bluetooth, through the bridge: the watch's model comes from
        its hello. Called inside the sync lock, as the Suunto app does."""
        sys.path.insert(0, str(TOOLS_DIR))
        import set_time                                      # noqa: PLC0415
        model = (ble_bridge.bridge.status().get("device_info") or {}).get("model")
        try:
            set_time.set_clock(ble_bridge.bridge, set_time.clock_family(model))
            return True
        except Exception as exc:                             # noqa: BLE001 - never fails the sync
            print(f"clock not set over Bluetooth, the sync goes on: {exc}")
            return False

    def _handle_time_sync(self, body):
        """POST /api/time/sync. Body: {} (this device's own local time) or
        {"timezone": "Area/City"} (a real IANA name, from /api/time/zones - "from a
        different timezone", real 2026-08-10 request). No rehearsal step here unlike every
        other write in this backend - set_time.py's own docstring explains why (two plain,
        always-safe clock-set commands, no flash/PMEM involved) - this always sends --write
        for real. Over Bluetooth (2026-10-27) the same set_time.set_clock() runs on the bridge,
        as the activity sync's _sync_clock_ble() already does."""
        tz = body.get("timezone")
        if use_ble():
            sys.path.insert(0, str(TOOLS_DIR))
            import set_time                                  # noqa: PLC0415
            try:
                now = datetime.now(ZoneInfo(tz)) if tz else datetime.now().astimezone()
            except ZoneInfoNotFoundError:
                self._send_json(400, {"ok": False, "error": f"unknown timezone {tz!r}"})
                return
            model = (ble_bridge.bridge.status().get("device_info") or {}).get("model")
            try:
                ble_bridge.bridge.set_dry_run(False)
                when = set_time.set_clock(ble_bridge.bridge, set_time.clock_family(model), now)
            except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError, OSError) as exc:
                self._send_json(502, {"ok": False, "transport": "ble", "error": str(exc)})
                return
            finally:
                try:
                    ble_bridge.bridge.set_dry_run(True)
                except Exception:  # noqa: BLE001 - best effort back to the safe default
                    pass
            self._send_json(200, {"ok": True, "dry_run": False, "time": when, "transport": "ble"})
            return
        args = ["--write", "--json"]
        if tz:
            args += ["--timezone", tz]
        code, out, err = run_tool("set_time.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "set_time.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_time_zones(self):
        """GET /api/time/zones - the real IANA tz database names, from Python's own bundled
        zoneinfo (no network fetch, no separate data file - see set_time.py's own docstring
        on why this is genuinely offline already, not a scoped-down version of an online
        list)."""
        self._send_json(200, {"ok": True, "zones": sorted(available_timezones())})

    # ---- Two-watch sync ("freefly") -----------------------------------------------------
    # See the _SYNC_SNAPSHOTS block near the top for the design. Snapshot A, swap the cable,
    # snapshot B, /plan (dry diff), swap to the target, /apply (serial-guarded write).
    def _sync_connected_device(self):
        """The connected watch's real {model, serial, displayName, fw_version} or None. One
        cheap device_info.py query - the same read /api/device uses."""
        code, out, err = run_tool("device_info.py", ["--json"])
        info = self._parse_last_json_line(out)
        if not info or not info.get("serial"):
            return None
        model = info.get("model") or info.get("usb_model")
        return {
            "model": model,
            "serial": info.get("serial"),
            "displayName": _sync_display_name(model),
            "fw_version": info.get("fw_version"),
        }

    def _sync_read_settings(self, model):
        """The connected watch's DeviceSettings as {key: item}, reusing the exact
        settings_write.py --json the Watch Settings page reads (Kailash via its own curated
        --device kailash table). Fields this watch's schema does not have are dropped, not
        errors. Returns (items_dict, error_or_None). An Ambit1/2 reads through the Watch Settings
        page's own legacy reader (watch-protocol/10 L14)."""
        if model in LEGACY_VARIANT_BY_PID.values():
            out, failed = self._legacy_settings_read()
            if failed is not None:
                return None, failed.get("error") or "settings read failed"
            # The 2S and 2R have no barometer, whichever watch the app is pinned to.
            no_baro = model in ("Colibri", "Greentit")
            return {key: {"value": e.get("value"), "writable": bool(e.get("writable")),
                          "kind": e.get("control"), "choices": e.get("choices"),
                          "path": e.get("path")}
                    for key, e in out.items()
                    if not (no_baro and key == "alti_baro_mode")}, None
        args = ["--json"]
        if model == "Hoopoe":
            args += ["--device", "kailash"]
        code, out, err = run_tool("settings_write.py", args)
        info = self._parse_last_json_line(out)
        if not info or not info.get("ok"):
            return None, (info or {}).get("error") or err or "settings read failed"
        items = {}
        for key, meta in (info.get("settings") or {}).items():
            if not meta.get("ok"):
                continue  # a field this watch's schema doesn't declare - skip, not an error
            items[key] = {
                "value": meta.get("value"),
                "writable": bool(meta.get("writable")),
                "kind": meta.get("kind"),
                "choices": meta.get("choices"),
                "path": meta.get("path"),
            }
        return items, None

    def _sync_write_setting(self, model, key, value):
        """One real settings write via settings_write.py --set key=value --write (the exact
        0x1101 the Watch Settings page uses; Kailash through its own table). Returns the tool's
        own JSON, whose `ok` is only true when its re-read confirms the new value took. An
        Ambit1/2 writes through the Watch Settings page's own legacy writer (0x0b01)."""
        if model in LEGACY_VARIANT_BY_PID.values():
            if key == "alti_baro_mode" and model in ("Colibri", "Greentit"):
                return {"field": key, "ok": False, "error": "this watch has no barometer"}
            sys.path.insert(0, str(TOOLS_DIR))
            import legacy_link                                  # noqa: PLC0415
            env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
            old_env = os.environ.get("AMBIT_PRODUCT_ID")
            if env_pid:
                os.environ["AMBIT_PRODUCT_ID"] = env_pid
            try:
                return self._legacy_setting_write(legacy_link, key, value, True)
            finally:
                if env_pid:
                    if old_env is None:
                        os.environ.pop("AMBIT_PRODUCT_ID", None)
                    else:
                        os.environ["AMBIT_PRODUCT_ID"] = old_env
        args = ["--set", f"{key}={value}", "--json", "--write"]
        if model == "Hoopoe":
            args += ["--device", "kailash"]
        code, out, err = run_tool("settings_write.py", args)
        info = self._parse_last_json_line(out)
        if not info:
            return {"ok": False, "error": err or "no JSON from settings_write.py"}
        return info

    def _sync_read_pois(self, model):
        """The connected watch's standalone POIs as [{name, type, lat, lon}], parsed from the
        same write_nav.py `pois` text /api/pois returns. Kailash has no POI region, so it is an
        empty list rather than an error. Returns (items_list, error_or_None). An Ambit1/2: its
        waypoint list (legacy_link.py waypoints) without the route waypoints, each POI with the
        type as that family numbers it and its stored time, so a copy onto another Ambit1/2
        carries the record as it was."""
        if model == "Hoopoe":
            return [], None
        if model in LEGACY_VARIANT_BY_PID.values():
            code, out, err = run_tool("legacy_link.py", ["waypoints"])
            info = self._parse_last_json_line(out)
            if not info or not info.get("ok"):
                return None, (info or {}).get("error") or err or "POI read failed"
            _routes, loose = self._legacy_route_groups(info.get("waypoints", []))
            keys = ("ctime_year", "ctime_month", "ctime_day", "ctime_hour", "ctime_minute",
                    "ctime_second")
            return [{"name": w.get("name", ""), "type": int(w.get("type", 0)),
                     "lat": float(w.get("lat", 0.0)), "lon": float(w.get("lon", 0.0)),
                     "ctime": {k: int(w.get(k, 0)) for k in keys}} for w in loose], None
        code, out, err = run_tool("write_nav.py", ["pois"])
        if code != 0:
            return None, (err or out or "POI read failed").strip()
        return _sync_parse_pois(out), None

    def _sync_write_pois(self, pois):
        """SET the target's whole POI list to `pois` via the clear-then-set sequence, the
        SuuntoLink poiimport flow (reverse-engineered 2026-08-30, hardware-verified): a bare
        0x0b25 only APPENDS, but a nav-region rewrite + 0x0b04 commit FIRST clears the POI
        region, so the following 0x0b25 SETS the whole list. That is write_nav.py's route/reset
        path with --set-pois-json. The current routes are rewritten so they are preserved (a
        watch with no routes uses reset - same commit, nothing to lose). `pois` is the full
        desired list (target's existing POIs + additions, de-duplicated). Returns {ok}."""
        pois = [{k: v for k, v in p.items() if k != "ctime"} for p in pois]
        # Capture the target's current routes so the nav rewrite preserves them.
        rcode, rout, rerr = run_tool("write_nav.py", ["nav", "--routes-gpx-json"])
        rinfo = self._parse_last_json_line(rout)
        routes = (rinfo.get("routes", []) if rinfo and rinfo.get("ok") else [])
        gpx_paths = []
        for r in routes:
            if not r.get("gpx"):
                continue
            with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
                f.write(r["gpx"])
                gpx_paths.append(f.name)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as pf:
            pf.write(json.dumps(pois))
            pois_path = pf.name
        try:
            if gpx_paths:
                args = ["route", *gpx_paths, "--set-pois-json", pois_path, "--write"]
            else:
                args = ["reset", "--set-pois-json", pois_path, "--write"]
            code, out, err = run_tool("write_nav.py", args, timeout=300)
        finally:
            for p in gpx_paths:
                Path(p).unlink(missing_ok=True)
            Path(pois_path).unlink(missing_ok=True)
        if code != 0:
            return {"ok": False, "error": (err or out or "POI set failed").strip()}
        return {"ok": True}

    def _sync_write_pois_legacy(self, new_pois):
        """Add POIs to the plugged-in Ambit1/2 (legacy_link.py pois-add: its whole waypoint list
        rewritten with them, route waypoints kept, a copy first and a read-back after)."""
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as pf:
            pf.write(json.dumps(new_pois))
            path = pf.name
        try:
            code, out, err = run_tool("legacy_link.py",
                                      ["pois-add", path, "--write", "--backup-dir",
                                       str(BACKUP_DIR / "legacy_nav")], timeout=600)
        finally:
            Path(path).unlink(missing_ok=True)
        return self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "POI write failed"}

    def _sync_read_routes(self, model):
        """The connected watch's routes as [{name, pointCount, gpx}], captured now so the
        snapshot can be written to the OTHER watch later without the source replugged. ONE flash
        read for all of them via write_nav.py nav --routes-gpx-json (not one slow USB read per
        route - the Mac-speed fix, André 2026-08-30). Kailash has no routes -> []. An Ambit1/2:
        its route region (legacy_link.py routes), each route as a GPX of its points."""
        if model == "Hoopoe":
            return [], None
        if model in LEGACY_VARIANT_BY_PID.values():
            code, out, err = run_tool("legacy_link.py", ["routes"], timeout=900)
            info = self._parse_last_json_line(out)
            if info is None or not info.get("ok"):
                return None, (info or {}).get("error") or err or "route read failed"
            items = []
            for r in info.get("routes", []) or []:
                pts = r.get("points") or []
                if not pts:
                    continue
                name = str(r.get("name", "")).strip()
                esc = name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                         '<gpx version="1.1" creator="Sommet legacy_link.py">',
                         '  <rte><name>%s</name>' % esc]
                lines += ['    <rtept lat="%.7f" lon="%.7f"/>' % (float(lat), float(lon))
                          for lat, lon in pts]
                lines += ['  </rte>', '</gpx>']
                items.append({"name": name, "pointCount": len(pts), "gpx": "\n".join(lines)})
            return items, None
        code, out, err = run_tool("write_nav.py", ["nav", "--routes-gpx-json"])
        info = self._parse_last_json_line(out)
        if info is None or not info.get("ok"):
            return None, (info or {}).get("error") or err or "route read failed"
        items = []
        for r in info.get("routes", []) or []:
            if not r.get("gpx"):
                continue
            items.append({"name": r.get("name"), "pointCount": r.get("pointCount") or 0,
                          "gpx": r.get("gpx")})
        return items, None

    def _sync_write_route(self, gpx_text, model=None):
        """Add one route via the same writer the Routes page uses - it reads the watch's
        existing routes first and includes them, so an add never deletes the others (the
        2026-08-11 fix). Returns {ok}. An Ambit1/2 takes it as the Routes page sends one there:
        its direction pins worked out by route_pins.py (Start/End when it finds none), then
        legacy_link.py route-send (existing routes and POIs kept, copies first)."""
        if model in LEGACY_VARIANT_BY_PID.values():
            return self._sync_write_route_legacy(gpx_text)
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
            f.write(gpx_text)
            gpx_path = f.name
        try:
            existing = self._existing_route_gpx_paths()
        except RuntimeError as exc:
            Path(gpx_path).unlink(missing_ok=True)
            return {"ok": False, "error": str(exc)}
        try:
            code, out, err = run_tool("write_nav.py", ["route", *existing, gpx_path, "--write"])
        finally:
            Path(gpx_path).unlink(missing_ok=True)
            for p in existing:
                Path(p).unlink(missing_ok=True)
        if code != 0:
            return {"ok": False, "error": (err or out or "route write failed").strip()}
        return {"ok": True}

    def _sync_write_route_legacy(self, gpx_text):
        def pins(extra):
            with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
                f.write(gpx_text)
                src = f.name
            try:
                _c, out_, err_ = run_tool("route_pins.py", [src, "--target", "ambit", "--json"] + extra)
            finally:
                Path(src).unlink(missing_ok=True)
            return self._parse_last_json_line(out_) or {"ok": False, "error": (err_ or "").strip()}
        pinned = pins([])
        if not pinned.get("ok"):
            pinned = pins(["--plain"])
        if not pinned.get("ok"):
            return {"ok": False, "error": pinned.get("error") or "could not prepare the route"}
        with tempfile.NamedTemporaryFile("w", suffix=".gpx", delete=False) as f:
            f.write(pinned["gpx"])
            path = f.name
        try:
            code, out, err = run_tool("legacy_link.py", ["route-send", path, "--write"], timeout=900)
        finally:
            Path(path).unlink(missing_ok=True)
        return self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "route send failed"}

    def _sync_read_sportmodes(self, model):
        """The connected watch's sport modes as the raw CustomModes + Apps region bytes
        (base64), captured now via dump_sportmode_regions.py so the whole region can be mirrored
        onto the other watch later. Kailash/legacy have no CustomModes region -> unsupported.
        Returns ({count, items:{appsB64, customModesB64}}, error_or_None). An Ambit1/2: its
        sport-mode region (0x2000, SuuntoLink's 10240 bytes) as read, items {legacyRegionB64};
        refused when its displays show a Suunto App (no Apps writer for this family yet)."""
        if model == "Hoopoe":
            return None, "Kailash has no custom sport modes"
        if model in LEGACY_VARIANT_BY_PID.values():
            return self._sync_read_sportmodes_legacy()
        with tempfile.NamedTemporaryFile(suffix="-apps.bin", delete=False) as fa, \
                tempfile.NamedTemporaryFile(suffix="-cm.bin", delete=False) as fc:
            apath, cpath = fa.name, fc.name
        try:
            code, out, err = run_tool("dump_sportmode_regions.py",
                ["--apps-out", apath, "--custom-modes-out", cpath, "--json"])
            info = self._parse_last_json_line(out)
            if not info or not info.get("ok"):
                return None, (info or {}).get("error") or err or "sport-mode region dump failed"
            apps_b64 = base64.b64encode(Path(apath).read_bytes()).decode()
            cm_b64 = base64.b64encode(Path(cpath).read_bytes()).decode()
        finally:
            Path(apath).unlink(missing_ok=True)
            Path(cpath).unlink(missing_ok=True)
        return {"count": info.get("modeCount", 0), "signature": info.get("signature"),
                "items": {"appsB64": apps_b64, "customModesB64": cm_b64}}, None

    def _sync_read_sportmodes_legacy(self):
        sys.path.insert(0, str(TOOLS_DIR))
        import hashlib                                          # noqa: PLC0415
        import legacy_sport_modes                               # noqa: PLC0415
        env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
        old = os.environ.get("AMBIT_PRODUCT_ID")
        if env_pid:
            os.environ["AMBIT_PRODUCT_ID"] = env_pid
        try:
            with WATCH_LOCK:
                region = legacy_sport_modes.read_region_live(legacy_sport_modes.REGION_WRITE_BYTES)
            used = legacy_sport_modes.region_used(region)
            links = legacy_sport_modes.app_links(region)
            count = len(legacy_sport_modes.named_blobs(region))
        except (RuntimeError, OSError, ValueError) as exc:
            return None, str(exc)
        finally:
            if env_pid:
                if old is None:
                    os.environ.pop("AMBIT_PRODUCT_ID", None)
                else:
                    os.environ["AMBIT_PRODUCT_ID"] = old
        if links:
            return None, ("its sport modes show Suunto Apps (" + ", ".join(sorted(links))
                          + "), and apps are not copied on an Ambit1 or Ambit2 yet")
        return {"count": count, "signature": hashlib.sha1(bytes(region[:used])).hexdigest(),
                "items": {"legacyRegionB64": base64.b64encode(bytes(region[:used])).decode()}}, None

    def _sync_write_sportmodes_legacy(self, region_b64):
        """Make the plugged-in Ambit1/2's sport modes the source's (same model, checked by the
        plan): legacy_link.py sport-mode-mirror, a copy of the target's region first, read-back
        after."""
        if not region_b64:
            return {"ok": False, "error": "source sport-mode snapshot is missing"}
        with tempfile.NamedTemporaryFile(suffix="-sportmodes.bin", delete=False) as f:
            f.write(base64.b64decode(region_b64))
            path = f.name
        try:
            code, out, err = run_tool("legacy_link.py",
                                      ["sport-mode-mirror", path, "--write", "--backup-dir",
                                       str(BACKUP_DIR / "legacy_sport_modes")], timeout=300)
        finally:
            Path(path).unlink(missing_ok=True)
        return self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "the sport-mode write failed"}

    def _sync_write_sportmodes(self, apps_b64, cm_b64):
        """Mirror the source's CustomModes + Apps regions onto the connected watch via
        sync_write_sportmodes.py --write (backs the target up first, verifies byte-exact
        readback). Returns the tool's own {ok, ..., backup} JSON."""
        if not apps_b64 or not cm_b64:
            return {"ok": False, "error": "source sport-mode snapshot is missing"}
        with tempfile.NamedTemporaryFile(suffix="-apps.bin", delete=False) as fa, \
                tempfile.NamedTemporaryFile(suffix="-cm.bin", delete=False) as fc:
            fa.write(base64.b64decode(apps_b64))
            fc.write(base64.b64decode(cm_b64))
            apath, cpath = fa.name, fc.name
        try:
            code, out, err = run_tool("sync_write_sportmodes.py",
                ["--apps", apath, "--custom-modes", cpath, "--write", "--json"], timeout=300)
            info = self._parse_last_json_line(out)
        finally:
            Path(apath).unlink(missing_ok=True)
            Path(cpath).unlink(missing_ok=True)
        if not info:
            return {"ok": False, "error": err or "sync_write_sportmodes.py produced no JSON"}
        return info

    def _sync_read_swimstyles(self, model=None):
        """The connected watch's learned swim styles via swim_styles.py --json (read-only 0x1100).
        Returns (items, error); items None when the watch has no swim style settings."""
        if model in LEGACY_VARIANT_BY_PID.values():
            # No capture shows where an Ambit1/2 keeps them (watch-protocol/10 L12), and its
            # settings are not the 0x1100 record swim_styles.py reads.
            return None, "Sommet does not read swim styles on an Ambit1 or Ambit2"
        code, out, err = run_tool("swim_styles.py", ["--json"])
        info = self._parse_last_json_line(out)
        if not info or not info.get("ok"):
            return None, (info or {}).get("error") or err or "swim styles read failed"
        if not info.get("supported"):
            return None, "this watch has no swim style settings"
        styles = info.get("styles") or []
        return {"styles": styles, "taught": sum(1 for r in styles if any(r.get("vectors") or []))}, None

    def _sync_write_swimstyles(self, styles, serial):
        """Put `styles` ([{id, style, vectors}]) on the connected watch: swim_styles.py --restore
        --write, which saves the watch's current settings first, writes only the swim style
        entries and confirms by reading back. Strokes not listed keep the watch's own values."""
        if not styles:
            return {"ok": False, "error": "no swim styles to write"}
        with tempfile.NamedTemporaryFile("w", suffix="-swim.json", delete=False) as f:
            json.dump({"kind": "sommet-swim-styles", "version": 1, "styles": styles}, f)
            path = f.name
        try:
            args = ["--restore", path, "--write", "--json"]
            if serial:
                args += ["--expect-serial", serial]
            code, out, err = run_tool("swim_styles.py", args)
            info = self._parse_last_json_line(out)
        finally:
            Path(path).unlink(missing_ok=True)
        if not info:
            return {"ok": False, "error": err or "swim_styles.py produced no JSON"}
        return info

    def _handle_swim_styles_restore(self, body):
        """POST /api/swim-styles/restore {"prefix", "confirm"}: put a backup's swim styles on the
        plugged-in watch (the same watch, or another one that learns swim styles). Without
        confirm:true it only says what would change."""
        prefix = body.get("prefix")
        snap_file = Path(f"{prefix}-sync.json") if prefix else None
        if not snap_file or not snap_file.exists():
            self._send_json(404, {"ok": False, "error": "this backup has no swim styles"})
            return
        try:
            styles = _swim_styles_of(json.loads(snap_file.read_text()))
        except Exception as exc:  # noqa: BLE001
            self._send_json(502, {"ok": False, "error": f"backup unreadable: {exc}"})
            return
        if not styles:
            self._send_json(404, {"ok": False, "error": "this backup has no swim styles"})
            return
        dev = self._sync_connected_device()
        if not dev:
            self._send_json(502, {"ok": False, "error": "no watch detected - plug in the watch"})
            return
        if not _flag(body, "confirm"):
            self._send_json(200, {"ok": True, "dryRun": True, "target": dev,
                                  "taught": sum(1 for r in styles if any(r.get("vectors") or []))})
            return
        r = self._sync_write_swimstyles(styles, dev["serial"])
        n = len(r.get("changes") or [])
        if r.get("ok"):
            read_cache_clear()
            text = ("The watch already had these swim styles." if not n else
                    "Restored %d swim style%s on %s." % (n, "" if n == 1 else "s", dev["displayName"]))
        else:
            text = r.get("error") or "swim styles restore failed"
        self._send_json(200 if r.get("ok") else 502,
                        {"ok": bool(r.get("ok")), "text": text, "changes": r.get("changes"),
                         "backup": r.get("backup"), "target": dev})

    def _sync_capture(self, dev, categories, slot=None):
        """Read the CONNECTED watch's syncable state for `categories` into one snapshot dict -
        the exact shape _SYNC_SNAPSHOTS[slot] holds, so it can be stored in a sync slot OR
        written to a backup file and loaded back later. `dev` is a _sync_connected_device()
        result. Any category not wired / not on this watch is recorded as unsupported rather
        than failing the whole snapshot, so the UI can show it greyed. Shared by the live
        snapshot endpoint and the backup writer."""
        snap = {
            "slot": slot, "serial": dev["serial"], "model": dev["model"],
            "displayName": dev["displayName"], "fw_version": dev.get("fw_version"),
            "capturedAt": int(time.time()), "categories": {},
        }
        for cat in categories:
            if cat == "settings":
                items, err = self._sync_read_settings(dev["model"])
                if err:
                    snap["categories"][cat] = {"supported": False, "error": err}
                else:
                    snap["categories"][cat] = {
                        "supported": True, "count": len(items),
                        "writableCount": sum(1 for v in items.values() if v["writable"]),
                        "items": items,
                    }
            elif cat == "pois":
                items, err = self._sync_read_pois(dev["model"])
                if err:
                    snap["categories"][cat] = {"supported": False, "error": err}
                else:
                    snap["categories"][cat] = {"supported": True, "count": len(items),
                                               "items": items}
            elif cat == "routes":
                items, err = self._sync_read_routes(dev["model"])
                if err:
                    snap["categories"][cat] = {"supported": False, "error": err}
                else:
                    snap["categories"][cat] = {"supported": True, "count": len(items),
                                               "items": items}
            elif cat == "sportModes":
                data, err = self._sync_read_sportmodes(dev["model"])
                if err:
                    snap["categories"][cat] = {"supported": False, "error": err}
                else:
                    snap["categories"][cat] = {"supported": True, "count": data["count"],
                                               "signature": data.get("signature"),
                                               "items": data["items"]}
            elif cat == "swimStyles":
                items, err = self._sync_read_swimstyles(dev["model"])
                if err:
                    snap["categories"][cat] = {"supported": False, "error": err}
                else:
                    snap["categories"][cat] = {"supported": True, "count": items["taught"],
                                               "items": items}
            else:
                snap["categories"][cat] = {"supported": False,
                                           "error": f"category \"{cat}\" not wired yet"}
        return snap

    # Every category a copy source can carry: "everything available" (André, 2026-09-12).
    SYNC_ALL_CATEGORIES = ["settings", "pois", "routes", "sportModes", "swimStyles"]

    def _handle_sync_snapshot(self, body):
        """POST /api/sync/snapshot. Body {"slot":"A"|"B", "categories":[...]}. Reads the
        CONNECTED watch's syncable state into that slot and returns its summary. Any category
        not wired / not on this watch is recorded as unsupported rather than failing the whole
        snapshot, so the UI can already show it greyed."""
        slot = (body.get("slot") or "").upper()
        if slot not in ("A", "B"):
            self._send_json(400, {"ok": False, "error": "slot must be \"A\" or \"B\""})
            return
        categories = body.get("categories") or ["settings"]
        dev = self._sync_connected_device()
        if not dev:
            self._send_json(502, {"ok": False, "error": "no watch detected - plug in the "
                                  "watch to snapshot and try again"})
            return
        snap = self._sync_capture(dev, categories, slot=slot)
        with _SYNC_LOCK:
            _SYNC_SNAPSHOTS[slot] = snap
        self._send_json(200, {"ok": True, "snapshot": _sync_summary(snap)})

    def _handle_sync_snapshot_from_backup(self, body):
        """POST /api/sync/snapshot-from-backup. Body {"slot":"A"|"B", "prefix": str}. Loads a
        backup's stored sync snapshot (the -sync.json written at backup time) into that slot,
        so a Copy can use a saved backup as its SOURCE without the source watch replugged
        (André, 2026-09-12: "choose a backup ... or plug in the watch to base your copy on")."""
        slot = (body.get("slot") or "").upper()
        if slot not in ("A", "B"):
            self._send_json(400, {"ok": False, "error": "slot must be \"A\" or \"B\""})
            return
        prefix = body.get("prefix")
        if not prefix:
            self._send_json(400, {"ok": False, "error": "missing \"prefix\""})
            return
        snap_file = Path(f"{prefix}-sync.json")
        if not snap_file.exists():
            self._send_json(404, {"ok": False, "error": "this backup has no saved settings - "
                                  "it was made before backups captured them. Make a fresh "
                                  "backup, or plug in the watch to copy from instead."})
            return
        try:
            snap = json.loads(snap_file.read_text())
        except Exception as exc:  # noqa: BLE001
            self._send_json(502, {"ok": False, "error": f"backup snapshot unreadable: {exc}"})
            return
        snap["slot"] = slot
        snap["fromBackup"] = Path(prefix).name
        with _SYNC_LOCK:
            _SYNC_SNAPSHOTS[slot] = snap
        self._send_json(200, {"ok": True, "snapshot": _sync_summary(snap)})

    def _handle_sync_state(self):
        """GET /api/sync/state - the two stored slot summaries plus the currently connected
        watch, so the page can label which slot the plugged watch matches (or that it is a
        third, not-yet-snapshotted watch)."""
        dev = self._sync_connected_device()
        with _SYNC_LOCK:
            slots = {s: _sync_summary(_SYNC_SNAPSHOTS[s]) for s in ("A", "B")
                     if s in _SYNC_SNAPSHOTS}
        self._send_json(200, {"ok": True, "slots": slots, "connected": dev})

    def _handle_sync_clear(self, body):
        """POST /api/sync/clear. Body {"slot":"A"|"B"} clears one slot, {} clears both."""
        slot = (body.get("slot") or "").upper()
        with _SYNC_LOCK:
            if slot in ("A", "B"):
                _SYNC_SNAPSHOTS.pop(slot, None)
            else:
                _SYNC_SNAPSHOTS.clear()
        self._send_json(200, {"ok": True})

    def _sync_build_plan(self, body):
        """Shared by /plan and /apply: build the per-category change list for the chosen mode/
        direction from the two stored slots. Returns (plan_dict, error_or_None). Pure - reads
        no watch, writes nothing."""
        mode = body.get("mode") or "mirror"
        direction = body.get("direction") or "AtoB"
        categories = body.get("categories") or ["settings"]
        if direction not in ("AtoB", "BtoA"):
            return None, "direction must be \"AtoB\" or \"BtoA\""
        src_slot, tgt_slot = ("A", "B") if direction == "AtoB" else ("B", "A")
        with _SYNC_LOCK:
            src = _SYNC_SNAPSHOTS.get(src_slot)
            tgt = _SYNC_SNAPSHOTS.get(tgt_slot)
        if not src or not tgt:
            missing = src_slot if not src else tgt_slot
            return None, f"snapshot both watches first - slot {missing} is empty"
        # Model policy (André 2026-08-30). SETTINGS and SPORT MODES are sensor/hardware-specific
        # and must NEVER cross models - only an identical model pair (Ambit3 Peak -> Ambit3 Peak,
        # Ambit3 Sport -> Ambit3 Sport, ...). POIS and ROUTES are plain geographic data, so they
        # sync across models too, as long as both watches support them. Model identity is the
        # codename (Emu/Finch/Ibisbill/Kaka/Hoopoe/...); a case material like "Sapphire" is the
        # same codename.
        same_model = src.get("model") == tgt.get("model")
        SAME_MODEL_ONLY = {"settings", "sportModes"}

        def supports(slot, cat):
            return bool((slot.get("categories") or {}).get(cat, {}).get("supported"))

        cats_out, total = [], 0
        for cat in categories:
            # Both watches must actually have the category.
            if not supports(src, cat) or not supports(tgt, cat):
                cats_out.append({"category": cat, "changes": [],
                                 "skipped": [{"key": cat,
                                              "reason": "not supported on both watches"}]})
                continue
            # Settings / sport modes are refused across different models.
            if cat in SAME_MODEL_ONLY and not same_model:
                cats_out.append({"category": cat, "changes": [],
                    "skipped": [{"key": cat, "reason": "different models (%s vs %s) - %s "
                        "can't be synced, sensors/hardware differ"
                        % (src.get("displayName"), tgt.get("displayName"),
                           "settings" if cat == "settings" else "sport modes")}]})
                continue
            if cat == "settings":
                changes, skipped = _sync_diff_settings(src, tgt)
            elif cat == "pois":
                changes, skipped = _sync_diff_pois(src, tgt)
            elif cat == "routes":
                changes, skipped = _sync_diff_routes(src, tgt)
            elif cat == "sportModes":
                changes, skipped = _sync_diff_sportmodes(src, tgt, mode)
            elif cat == "swimStyles":
                changes, skipped = _sync_diff_swimstyles(src, tgt)
            else:
                cats_out.append({"category": cat, "changes": [], "skipped": [],
                                 "error": f"category \"{cat}\" not wired yet"})
                continue
            cats_out.append({"category": cat, "changes": changes, "skipped": skipped})
            total += len(changes)
        return {
            "mode": mode, "direction": direction,
            "source": _sync_summary(src), "target": _sync_summary(tgt),
            "categories": cats_out, "changeCount": total,
        }, None

    def _handle_sync_plan(self, body):
        """POST /api/sync/plan. Body {"mode","direction","categories"}. Pure dry-run: the
        per-category changes /apply would make to the target slot. Nothing is written."""
        plan, err = self._sync_build_plan(body)
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return
        self._send_json(200, {"ok": True, **plan})

    def _handle_sync_apply(self, body):
        """POST /api/sync/apply. Body: /plan's fields plus {"confirm": bool, "keys":[...]?}.
        Applies the plan to the CONNECTED watch, which must be the target slot's own serial -
        a plan built for one watch is refused (409 SYNC_TARGET_MISMATCH) against any other, so
        the wrong watch can never be written. Without confirm:true it re-previews (writes
        nothing). "keys" optionally restricts to a chosen subset of the planned changes."""
        plan, err = self._sync_build_plan(body)
        if err:
            self._send_json(400, {"ok": False, "error": err})
            return
        confirm = _flag(body, "confirm")
        selection = body.get("keys")  # optional list of setting keys to include
        dev = self._sync_connected_device()
        if not dev:
            self._send_json(502, {"ok": False, "error": "no watch detected - plug in the "
                                  "target watch and try again"})
            return
        target_serial = plan["target"]["serial"]
        if dev["serial"] != target_serial:
            self._send_json(409, {"ok": False, "error": "SYNC_TARGET_MISMATCH",
                "detail": f"this plan targets {plan['target']['displayName']} "
                          f"({target_serial}) but {dev['displayName']} ({dev['serial']}) is "
                          f"plugged in - connect the target watch to apply",
                "connected": dev, "target": plan["target"]})
            return
        results, applied = [], 0

        def selected(ch):
            return selection is None or ch["key"] in selection

        # POIs are written as ONE bulk set (never per-POI - see _sync_write_pois): the final
        # list is the target's existing POIs plus the ones being added, de-duplicated. Handled
        # before the per-change loop so it is a single write regardless of how many POIs.
        poi_changes = [ch for cat in plan["categories"] if cat["category"] == "pois"
                       for ch in cat["changes"] if selected(ch)]
        if poi_changes:
            def pbase(ch):
                return {"category": "pois", "key": ch["key"], "label": ch["label"],
                        "from": ch.get("from"), "to": ch.get("to"), "toText": ch.get("toText")}
            if not confirm:
                results += [{**pbase(ch), "dryRun": True, "ok": True} for ch in poi_changes]
            elif dev["model"] in LEGACY_VARIANT_BY_PID.values():
                r = self._sync_write_pois_legacy([ch["poi"] for ch in poi_changes])
                ok = bool(r.get("ok"))
                results += [{**pbase(ch), "ok": ok,
                             "error": None if ok else r.get("error")} for ch in poi_changes]
                if ok:
                    applied += len(poi_changes)
            else:
                existing, rerr = self._sync_read_pois(dev["model"])
                if rerr:
                    results += [{**pbase(ch), "ok": False, "error": rerr} for ch in poi_changes]
                else:
                    final, seen = [], set()
                    for p in (existing or []) + [ch["poi"] for ch in poi_changes]:
                        k = (str(p.get("name", "")).strip().lower(),
                             round(float(p.get("lat", 0.0)), 5), round(float(p.get("lon", 0.0)), 5))
                        if k in seen:
                            continue
                        seen.add(k)
                        final.append(p)
                    r = self._sync_write_pois(final)
                    ok = bool(r.get("ok"))
                    results += [{**pbase(ch), "ok": ok,
                                 "error": None if ok else r.get("error")} for ch in poi_changes]
                    if ok:
                        applied += len(poi_changes)

        swim_changes = [ch for cat in plan["categories"] if cat["category"] == "swimStyles"
                        for ch in cat["changes"] if selected(ch)]
        if swim_changes:
            def sbase(ch):
                return {"category": "swimStyles", "key": ch["key"], "label": ch["label"],
                        "from": ch.get("from"), "to": ch.get("to"), "toText": ch.get("toText")}
            if not confirm:
                results += [{**sbase(ch), "dryRun": True, "ok": True} for ch in swim_changes]
            else:
                r = self._sync_write_swimstyles([ch["style"] for ch in swim_changes], dev["serial"])
                ok = bool(r.get("ok"))
                results += [{**sbase(ch), "ok": ok, "error": None if ok else r.get("error")}
                            for ch in swim_changes]
                if ok:
                    applied += len(swim_changes)

        for cat in plan["categories"]:
            category = cat["category"]
            if category not in ("settings", "routes", "sportModes"):
                continue
            for ch in cat["changes"]:
                if not selected(ch):
                    continue
                base = {"category": category, "key": ch["key"], "label": ch["label"],
                        "from": ch.get("from"), "to": ch.get("to"), "toText": ch.get("toText")}
                if not confirm:
                    results.append({**base, "dryRun": True, "ok": True})
                    continue
                if category == "settings":
                    r = self._sync_write_setting(dev["model"], ch["key"], ch["to"])
                elif category == "routes":  # add the missing route (existing routes preserved)
                    r = self._sync_write_route(ch["route"]["gpx"], dev["model"])
                else:  # sportModes - whole-region mirror; bytes come from the source slot,
                       # kept server-side and never round-tripped through the client
                    src_slot = "A" if plan["direction"] == "AtoB" else "B"
                    with _SYNC_LOCK:
                        src_snap = _SYNC_SNAPSHOTS.get(src_slot) or {}
                    sm_items = ((src_snap.get("categories") or {}).get("sportModes")
                                or {}).get("items") or {}
                    if dev["model"] in LEGACY_VARIANT_BY_PID.values():
                        r = self._sync_write_sportmodes_legacy(sm_items.get("legacyRegionB64"))
                    else:
                        r = self._sync_write_sportmodes(sm_items.get("appsB64"),
                                                        sm_items.get("customModesB64"))
                results.append({**base, "ok": bool(r.get("ok")),
                                "error": None if r.get("ok") else r.get("error")})
                if r.get("ok"):
                    applied += 1
        if confirm and applied:
            # The target watch changed - drop any now-stale snapshot of it plus the read cache.
            with _SYNC_LOCK:
                for s in ("A", "B"):
                    if _SYNC_SNAPSHOTS.get(s, {}).get("serial") == dev["serial"]:
                        _SYNC_SNAPSHOTS.pop(s, None)
            read_cache_clear()
        self._send_json(200, {"ok": True, "confirmed": confirm, "applied": applied,
                              "results": results, "target": plan["target"]})

    def _handle_customodes_read(self):
        """GET /api/customodes - Ambit3's real sport modes (CustomModes flash region),
        added 2026-08-08 alongside the first hardware-confirmed CustomModes content edits
        (see custom_modes_andre.md). Real, read-only 0x0b17 flash read, decoded through
        tools/custom_modes.py's own to_json() - field names there already match what the
        write endpoints below expect (SETTING_FIELDS' own names, FIELD_TYPES' own names),
        so this needs no separate name-mapping layer."""
        # Ambit1: same endpoint, same JSON shape, different decoder. André, 2026-08-23:
        # "all watches should look like ambit 3, but for sure with adapted features" - so the
        # Ambit1 feeds the SAME list/detail page instead of getting a bespoke screen of its
        # own. Its region is a different format entirely (76-byte blob, pre-SBEM - see
        # docs/ambit1_sport_mode_format.md), so ONLY the decoder differs; every consumer
        # above this line is shared.
        if selected_is_legacy() and not demo_ambit():
            # Ambit1 and Ambit2/2S/2R: one region read, decoded the same way for all four
            # (watch-protocol/10 L5, 2026-11-26) - see _customodes_read_legacy.
            self._customodes_read_legacy()
            return

        # Testing mode decodes the fixture through the SAME tool, via its own --from, so
        # this path is the real one minus the USB read.
        args = ["--json"] + (["--from", demo_custom_modes_path()] if demo_ambit() else [])
        code, out, err = run_tool("custom_modes.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "custom_modes.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        if info.get("ok"):
            ambit3_delete_flags(info)
        self._send_json(200 if info.get("ok") else 502, info)

    # Bit values for the Ambit2 hrbelt_and_pods field, matching tools/legacy_sport_modes.POD_BITS
    # and SportModesPage.qml's podBits - so useHw round-trips through the same rich editor.
    _AMBIT2_POD_BITS = (("hrBelt", 0x0001), ("powerPod", 0x0040), ("cadencePod", 0x0080),
                        ("footPod", 0x0100), ("bikePod", 0x0800))

    def _customodes_read_legacy(self):
        """The Ambit1/2 half of GET /api/customodes, in the exerciseModes/sportModes shape
        tools/custom_modes.py gives the Ambit3, so the one list/detail page renders all of them
        (André, 2026-08-23: "all watches should look like ambit 3, but for sure with adapted
        features").

        Region 0x2000 is the same nested format as the Ambit3's CustomModes region (root 0x0003
        -> modes 0x0100 -> mode 0x0101 -> settings 0x0102 + displays 0x0105-0x010a, groups
        0x0200), so one region read is split between two decoders: legacy_sport_modes for the
        settings (the 90-byte Ambit2 and 76-byte Ambit1 blobs, which custom_modes.py mis-reads)
        and the sport-mode menu (its 0x0200 groups: the multisports), custom_modes.py for the
        DISPLAYS (HW-confirmed against André's Ambit2, 2026-08-28), matched by each mode's place
        in the 0x0100 list.

        Until 2026-11-26 the Ambit1 went through ambit_legacy_cli ambit1-sport-mode-read, which
        found its own screens by the longest run of displays common to the end of every mode.
        Its screens are now the ones whose display type is 10, as on the Ambit2 and Ambit3 and
        as the display writer (legacy_sport_modes.patch_displays) counts them; the two rules
        agree on every captured Ambit1 region (tools/test_legacy_display_edit.py).

        Ambit1 only: the interval timer and auto pause, decoded at the 76-byte blob's offsets
        (docs/ambit1_sport_mode_format.md 4-5a, its SuuntoLink capture), and the apps' names on
        the rows that show one. The Ambit1 has no use_heartrate_limits field: limits of 0/0 are
        its "off"."""
        sys.path.insert(0, str(TOOLS_DIR))
        import legacy_sport_modes                               # noqa: PLC0415
        env_pid = hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None
        old = os.environ.get("AMBIT_PRODUCT_ID")
        if env_pid:
            os.environ["AMBIT_PRODUCT_ID"] = env_pid
        cm_modes = []
        try:
            with WATCH_LOCK:
                region = legacy_sport_modes.read_region_live()  # ONE region-dump off the watch
            # Both decoders off the same bytes, no second watch read (custom_modes.py --from
            # decodes a file without touching USB).
            with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as tf:
                tf.write(region)
                tmp = tf.name
            try:
                app_modes = legacy_sport_modes.read_app_modes(from_file=tmp)
                raw = [m for m in legacy_sport_modes.parse_region(region) if m.get("activity_name")]
                cm_code, cm_out, cm_err = run_tool("custom_modes.py", ["--json", "--from", tmp])
                cm = self._parse_last_json_line(cm_out)
                if cm and cm.get("ok"):
                    cm_modes = cm.get("exerciseModes") or []
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            groups = legacy_sport_modes.sport_mode_groups(region)
            places = legacy_sport_modes.named_mode_places(region)
            # The Ambit1's app links (0x010C), one app per mode (watch-protocol/10 L1).
            import legacy_apps                                  # noqa: PLC0415
            app_links = {p: len(refs) for p, (_h, refs) in legacy_apps.mode_links(region).items()}
            # What may be deleted, with SuuntoLink's reason when not, and its 10-mode count
            # (watch-protocol/10 L3). The rules are the same on the four models; only the
            # record length (76 = Ambit1) tells them apart here.
            try:
                lens = {n for _o, n in legacy_sport_modes.named_blobs(region)}
                menu = legacy_sport_modes.menu(
                    region, "Bluebird" if lens == {legacy_sport_modes.AMBIT1_BLOB_LEN} else "Duck")
            except ValueError:
                menu = None
        except (RuntimeError, OSError, ValueError) as exc:
            self._send_json(502, {"ok": False, "error": str(exc)})
            return
        finally:
            if env_pid:
                if old is None:
                    os.environ.pop("AMBIT_PRODUCT_ID", None)
                else:
                    os.environ["AMBIT_PRODUCT_ID"] = old

        ambit1 = any(m.get("_blob_len") == legacy_sport_modes.AMBIT1_BLOB_LEN for m in raw)
        app_names = self._ambit1_app_names() if ambit1 else None
        in_multisport = {leg for g in groups if g["isMultisport"] for leg in g["legs"]}
        in_menu = {leg for g in groups if not g["isMultisport"] for leg in g["legs"]}
        modes = []
        for i, m in enumerate(app_modes or []):
            # The raw pods field, not one rebuilt from the five checkboxes: rebuilt, bits no
            # checkbox names (0x0002 with the HR belt, 0x0004) were lost, and a pod toggle then
            # wrote that loss to the watch (2026-11-26). Same for the HR limits, read as stored.
            use_hw = m.get("useHw")
            if use_hw is None:
                use_hw = 0
                for key, bit in self._AMBIT2_POD_BITS:
                    if m.get(key):
                        use_hw |= bit
            # custom_modes.py lists every 0x0101, named or not: take the one this mode is in.
            place = places[i] if i < len(places) else None
            at = place if place is not None else i
            displays = cm_modes[at].get("displays", []) if at < len(cm_modes) else []
            if ambit1:
                # An app's row says "Suunto App Slot N" until it is named from the Apps region.
                displays = self._ambit1_label_displays(displays, app_names)
            settings = raw[i] if i < len(raw) else {}
            timer = {"enabled": False, "type": "time", "high": 0, "low": 0, "repetitions": 0}
            auto_pause = timer_flags = 0
            if settings.get("_blob_len") == legacy_sport_modes.AMBIT1_BLOB_LEN:
                timer_flags = settings.get("use_interval_timer", 0)
                timer = {"enabled": settings.get("use_interval_timer", 0) == 1,
                         # 0x0100 = time (seconds), 0x0000 = distance (metres) - confirmed both
                         # ways against SuuntoLink's own writes, see the format doc.
                         "type": "time" if settings.get("interval_timer_max_unit") == 0x0100
                         else "distance",
                         "high": settings.get("interval_timer_max", 0),
                         "low": settings.get("interval_timer_min", 0),
                         "repetitions": settings.get("interval_repetitions", 0)}
                auto_pause = settings.get("auto_pause", 0)
            modes.append({
                "name": m.get("name", ""),
                "activityId": m.get("activityId", 0),
                "appCount": app_links.get(place, 0),
                "customModeId": i,
                "useHw": use_hw,
                "altiBaroMode": m.get("altiBaroMode", 0),
                "recordingInterval": m.get("recordingInterval", 0),
                "gpsInterval": m.get("gpsInterval", 0),
                "autolap": m.get("autolapM", 0),
                "hrHigh": m.get("hrMax", 0), "hrLow": m.get("hrMin", 0),
                "hrLimitsUse": 1 if m.get("useHrLimits") else 0,
                "autoStart": 0, "autoPause": auto_pause, "autoScrolling": 0,
                "intTimerFlags": timer_flags,
                "intTimerCount": timer["repetitions"],
                "intervalTimer": timer,
                "backlightMode": 0, "displayMode": 0, "quickNavigation": 0,
                "displays": displays, "rules": [],
                # As custom_modes.py marks an Ambit3's modes: a multisport's leg (SuuntoLink will
                # not delete one), and whether the mode has an entry of its own in the menu.
                "usedByMultisport": place in in_multisport,
                "inWatchMenu": place in in_menu,
                "deletable": bool(menu and i < len(menu["modes"]) and menu["modes"][i]["deletable"]),
                "deleteReason": (menu["modes"][i]["reason"] if menu and i < len(menu["modes"])
                                 else "the sport-mode list could not be checked"),
            })
        # The menu's entries, the multisports among them (Ambit2/2S capture: Triathlon). Created
        # and deleted as SuuntoLink does; no capture shows it editing one.
        multi_del = {m["name"]: m for m in (menu or {}).get("multisports", [])}
        sport_modes = [{"name": g["name"], "activityId": g["activityId"], "legs": g["legs"],
                        "legNames": g["legNames"], "isMultisport": g["isMultisport"],
                        "deletable": bool(multi_del.get(g["name"], {}).get("deletable")),
                        "deleteReason": multi_del.get(g["name"], {}).get("reason", "")}
                       for g in groups]
        self._send_json(200, {
            "ok": True, "formatType": "ambit1" if ambit1 else "ambit2",
            "exerciseModes": modes, "sportModes": sport_modes,
            "usage": {k: menu[k] for k in ("used", "max", "multisport")} if menu else None})

    # Ambit1 Apps region. Base/size come from SuuntoLink's own Devices.xml per-device record
    # (rulestorelocation / rulestoresize), NOT libambit's PMEM20_APP_START - that constant is
    # the Ambit3's 600000 and reads back nothing at all on an Ambit1.
    LEGACY_APPS_ADDR = 160000
    LEGACY_APPS_SIZE = 20000

    def _ambit1_app_names(self):
        """Names of the Suunto Apps installed on an Ambit1, in slot order.

        Why this exists: a display row that holds an app shows "Suunto App Slot 1" because on
        this device the Apps directory has NO per-entry header - unlike the Ambit3, whose
        entry block carries the name, the Ambit1's IAMRULE binary starts directly at the
        entry offset. So the name has to come out of the binary itself.

        Directory: [u16 count][u8 count^2][u32 entry_offset x (count+1)], header_len =
        3 + 4*(count+1); the last table entry is the used extent. (The Ambit3 stores that
        second field as a u16, which is why tools/apps.py's directory check rejects this
        region rather than mis-parsing it.)

        Inside a binary, a u16 table at +28 (0-terminated) lists that app's symbol-name
        offsets - the name sits at value+1 for '?'-prefixed symbols and value+2 otherwise.
        Every other printable run is a data constant, and the app's title is the first of
        them. Verified against the real region: "Storm alarm" and "Sunrise/Sunset", each
        matching a real SuuntoLink catalogue entry by name.

        Best-effort by design: any parse failure returns {} and the UI falls back to the
        generic slot label rather than showing a guess."""
        import re                                              # noqa: PLC0415
        try:
            sys.path.insert(0, str(TOOLS_DIR))
            import legacy_link                                  # noqa: PLC0415
            with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
                path = f.name
            try:
                with WATCH_LOCK:
                    info = legacy_link.run(["region-dump", hex(self.LEGACY_APPS_ADDR),
                                             path, str(self.LEGACY_APPS_SIZE)])
                if not info.get("ok"):
                    return {}
                data = Path(path).read_bytes()
            finally:
                Path(path).unlink(missing_ok=True)

            count = struct.unpack_from("<H", data, 0)[0]
            if count == 0 or count > 64:
                return {}
            table = struct.unpack_from(f"<{count + 1}I", data, 3)
            if table[0] != 3 + 4 * (count + 1):
                return {}                                        # not this format
            names = {}
            for i in range(count):
                blob = data[table[i]:table[i + 1]]
                if blob[:7] != b"IAMRULE":
                    continue
                sym, p = set(), 28
                while p + 2 <= len(blob):
                    v = struct.unpack_from("<H", blob, p)[0]
                    p += 2
                    if v == 0:
                        break
                    sym.update((v + 1, v + 2))
                consts = [(m.start(), m.group().decode("latin-1"))
                          for m in re.finditer(rb"[\x20-\x7e]{3,}", blob)
                          if m.start() not in sym and m.start() != 0]
                if consts:
                    names[i] = consts[0][1]
            return names
        except Exception:                                        # noqa: BLE001 - best effort
            return {}

    _FIELD_LABELS = None

    def _ambit1_label_displays(self, displays, app_names=None):
        """Attach a `label` to every display-row value.

        The page renders a row as `values.map(v => v.label)`, and the Ambit3 decoder already
        supplies those. The Ambit1 decoder emits only the numeric field id, so without this
        every data row rendered BLANK - caught on screen, not in the JSON, since the ids
        themselves were correct all along. Labels come from the SAME FIELD_TYPES catalog the
        field-types endpoint serves, so both devices name a field identically. Cached: it is
        a static dict, and this runs per display row."""
        if Handler._FIELD_LABELS is None:
            code, out, err = run_tool("custom_modes.py", ["--list-field-types"])
            info = self._parse_last_json_line(out) or {}
            Handler._FIELD_LABELS = {
                int(f["value"]): f.get("label", "")
                for f in (info.get("fieldTypes") or []) if "value" in f}
        labels = Handler._FIELD_LABELS
        for disp in displays:
            for field in disp.get("fields") or []:
                for v in field.get("values") or []:
                    t = v.get("type")
                    label = labels.get(t, "0x%x" % t if isinstance(t, int) else "")
                    # An app-slot row: name the app rather than saying "Suunto App Slot N".
                    if app_names and isinstance(label, str) and "Suunto App Slot" in label:
                        slot = label.rsplit(" ", 1)[-1]
                        if slot.isdigit() and (int(slot) - 1) in app_names:
                            label = app_names[int(slot) - 1]
                    v["label"] = label
        return displays

    def _handle_customodes_field_types(self):
        """GET /api/customodes/field-types - the real FIELD_TYPES catalog (95 entries),
        for a UI's own data-field picker when editing a display row's "type". No watch
        touched at all - custom_modes.py --list-field-types just dumps a static dict.

        Answered in-process and kept (2026-11-20): it used to start the helper, which waited
        for WATCH_LOCK behind any watch read and cost a tool start on every Sport modes visit
        (seconds on an old PC, André: "reading of sports modes ... still slow")."""
        info = _STATIC_ANSWERS.get("field-types")
        if info is None:
            sys.path.insert(0, str(TOOLS_DIR))
            import custom_modes                              # noqa: PLC0415
            info = {"ok": True, "fieldTypes": [
                {"value": k, "name": v, "label": custom_modes.field_type_label(v)}
                for k, v in sorted(custom_modes.FIELD_TYPES.items())]}
            _STATIC_ANSWERS["field-types"] = info
        self._send_json(200, info)

    def _handle_customodes_row_menu(self):
        """GET /api/customodes/row-menu?activity=<id>&template=<n>&row=<TOP|CENTER|BOTTOM>

        What the row editor is allowed to offer, exactly as SuuntoLink would offer it: the
        values grouped into its own categories, in its own order, with its own labels. The
        catalogue is generated from SuuntoLink's own module (tools/gen_sportmode_rows.js ->
        assets/sportmode_rows.json), so this endpoint is a lookup, not a judgement.

        Values this project cannot write are dropped rather than shown and then failing -
        `row_bridge` maps 54 of SuuntoLink's 60 rows to a watch field id, and a row we cannot
        write is better absent from the menu than wrong in it.

        No watch is touched: it is a static file plus a lookup.
        """
        from urllib.parse import urlparse, parse_qs
        query = parse_qs(urlparse(self.path).query)

        def one(name, default=None):
            values = query.get(name)
            return values[0] if values else default

        sys.path.insert(0, str(TOOLS_DIR))
        import row_bridge                                    # noqa: PLC0415 - tools are lazy
        import custom_modes                                  # noqa: PLC0415

        catalogue = row_bridge.load_rows()
        try:
            activity = int(one("activity", "1"))
            template = int(one("template", "260"))
        except ValueError:
            self._send_json(400, {"ok": False,
                                  "error": "activity and template must be integers"})
            return
        row = (one("row", "TOP") or "TOP").upper()
        if row not in ("TOP", "CENTER", "BOTTOM"):
            self._send_json(400, {"ok": False, "error": f"unknown row {row!r}"})
            return

        per_type = catalogue["availability"].get(str(activity), {})
        index = per_type.get(row_bridge.TEMPLATE_TO_DISPLAY_TYPE.get(template, ""), {}).get(row)
        if index is None:
            self._send_json(200, {"ok": True, "categories": [], "multiValue": False,
                                  "maxValues": 1,
                                  "note": "this display type has no such row"})
            return

        categories = []
        for category_id, row_ids in catalogue["menus"][index]:
            values = []
            for rid in row_ids:
                entry = catalogue["rows"][str(rid)]
                field_id = row_bridge.row_to_field_id(entry["name"])
                if field_id is None:
                    continue                                 # not writable by us - omit it
                values.append({"fieldId": field_id, "label": entry["label"],
                               "name": entry["name"]})
            if values:
                categories.append({
                    "id": category_id,
                    "label": catalogue["categories"][str(category_id)]["label"],
                    "values": values,
                })

        multi = row_bridge.row_is_multi_value(template, row)
        self._send_json(200, {
            "ok": True,
            "categories": categories,
            "multiValue": multi,
            "maxValues": catalogue["limits"]["maxValuesPerMultiRow"] if multi else 1,
            "maxSuuntoApps": catalogue["limits"]["maxSuuntoApps"],
        })

    def _handle_geocode(self):
        """GET /api/geocode?q=... - find a place by name.

        Rate limited to Nominatim's stated one request per second, enforced here rather than
        trusted to the UI: exceeding it is how a free service gets an app blocked, and no
        amount of care in the QML could guarantee it once more than one picker exists.
        """
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        text = (query.get("q") or [""])[0].strip()
        if not text:
            self._send_json(400, {"ok": False, "error": "missing q"})
            return

        with _NOMINATIM_LOCK:
            wait = 1.0 - (time.time() - _NOMINATIM_LAST[0])
            if wait > 0:
                time.sleep(wait)
            _NOMINATIM_LAST[0] = time.time()

        url = NOMINATIM_URL + "?" + urllib.parse.urlencode({
            "q": text, "format": "jsonv2", "limit": 8,
        })
        request = urllib.request.Request(url, headers={
            "User-Agent": NOMINATIM_USER_AGENT,
            "Accept-Language": "en",
        })
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                raw = json.loads(reply.read().decode("utf-8"))
        except (urllib.error.URLError, ValueError, TimeoutError) as exc:
            # A search failing must never look like "no such place" - the map picker still
            # works by hand, and saying which it was is the difference between retrying and
            # giving up.
            self._send_json(502, {"ok": False, "error": f"place search failed: {exc}"})
            return

        results = [{
            "name": entry.get("display_name", ""),
            "lat": float(entry["lat"]),
            "lon": float(entry["lon"]),
        } for entry in raw if entry.get("lat") and entry.get("lon")]
        self._send_json(200, {"ok": True, "results": results})

    def _demo_state(self):
        """What Testing mode is currently pretending to be.

        garminRoot is handed to the Qt side rather than resolved there: the fixture lives
        next to this file, and the app should not have to guess where the backend keeps it.
        """
        return {
            "ok": True,
            "enabled": DEMO["enabled"],
            "variant": DEMO["variant"],
            "deviceName": self._demo_device_name(DEMO["variant"]),
            "garminRoot": str(DEMO_DIR / "garmin")
                          if (DEMO["enabled"] and DEMO["variant"] == "GarminEtrex") else "",
        }

    def _demo_device_name(self, variant):
        """The friendly name for a simulated device, from the same source the picker uses."""
        if variant == "GarminEtrex":
            return "Garmin eTrex 30"
        sys.path.insert(0, str(TOOLS_DIR))
        import row_bridge                                    # noqa: PLC0415
        row = row_bridge.load_rows().get("variants", {}).get(variant, {})
        return row.get("productName") or variant

    def _handle_demo_devices(self):
        """GET /api/demo/devices - what Testing mode can pretend to be.

        Names and capabilities both come from the generated table, so a device this project
        has never physically seen still appears with its own real limits.
        """
        sys.path.insert(0, str(TOOLS_DIR))
        import row_bridge                                    # noqa: PLC0415
        catalogue = row_bridge.load_rows()

        devices = []
        for code, row in catalogue.get("variants", {}).items():
            name = row.get("productName")
            if not name or not name.startswith(DEMO_DEVICE_PREFIXES):
                continue
            devices.append({
                "variant": code,
                "name": name,
                "maxSportModes": row.get("maxSportModes"),
                "maxDisplays": row.get("maxDisplays"),
                "maxMultisportModes": row.get("maxMultisportModes"),
                # Kailash has no CustomModes region at all, so it has no sport modes to show -
                # the app already detects that on real hardware and the demo must not pretend
                # otherwise.
                "hasSportModes": code != "Hoopoe",
                "kind": "suunto",
            })
        devices.sort(key=lambda d: d["name"])
        # The eTrex is not in SuuntoLink's table for obvious reasons - its record comes from
        # this project's own hardware notes (GARMIN_USB_IMPORT_SPEC.md, André's eTrex 30).
        # It is a mass-storage device with no sport modes at all, so none of the Suunto
        # ceilings apply to it.
        devices.append({
            "variant": "GarminEtrex",
            "name": "Garmin eTrex 30",
            "maxSportModes": 0, "maxDisplays": 0, "maxMultisportModes": 0,
            "hasSportModes": False,
            "kind": "garmin",
        })
        self._send_json(200, {"ok": True, "devices": devices})

    def _handle_demo(self, body):
        """POST /api/demo {"enabled": bool} - turn Testing mode on or off.

        Turning it OFF throws away the scratch copy of the demo region, so a later session
        starts from the shipped fixture again rather than from whatever was left behind.
        """
        enabled = bool(body.get("enabled"))
        variant = body.get("variant")
        if variant:
            DEMO["variant"] = variant
            # A different device means a different sample watch: drop the scratch region so
            # the next read starts from the fixture rather than the previous device's edits.
            if DEMO["custommodes"]:
                try:
                    os.unlink(DEMO["custommodes"])
                except OSError:
                    pass
                DEMO["custommodes"] = None
        if not enabled and DEMO["custommodes"]:
            try:
                os.unlink(DEMO["custommodes"])
            except OSError:
                pass                       # best effort - a stale scratch file harms nothing
            DEMO["custommodes"] = None
        DEMO["enabled"] = enabled
        self._send_json(200, self._demo_state())

    def _handle_customodes_capabilities(self):
        """GET /api/customodes/capabilities?variant=<codename>

        What THIS watch can do - how many sport modes, displays, apps and multisport modes it
        holds, plus SuuntoLink's own supports* flags. Generated for all 46 variants it knows
        (tools/gen_sportmode_rows.js), so a device this project has never seen still gets the
        right UI instead of the reference watch's numbers.

        Real request, 2026-08-11 (André, item 24): "make it adaptable so we don't have to
        workout this stuff device per device when a new device is added."

        Static-file lookup; no watch touched.
        """
        from urllib.parse import urlparse, parse_qs
        query = parse_qs(urlparse(self.path).query)
        # The fallback follows Testing mode when it is on, so a caller that asks without
        # naming a variant gets the simulated device's limits rather than the reference
        # watch's - the picker would otherwise look like it had done nothing.
        default = DEMO["variant"] if demo_ambit() else "Emu"
        variant = (query.get("variant") or [default])[0]

        sys.path.insert(0, str(TOOLS_DIR))
        import row_bridge                                    # noqa: PLC0415

        catalogue = row_bridge.load_rows()
        row = catalogue.get("variants", {}).get(variant)
        if row is None:
            # Unknown watch: say so rather than quietly handing back the Ambit3's numbers.
            self._send_json(200, {"ok": False, "variant": variant,
                                  "error": f"no capability record for variant {variant!r}"})
            return
        self._send_json(200, {"ok": True, "variant": variant, **row})

    def _handle_customodes_activities(self):
        """GET /api/customodes/activities

        The sports a mode can be, for the "Select activity" picker - all 84 from
        assets/activity_types.json, each flagged with whether it is one of the three that
        can hold several legs (Multisport, Triathlon, Adventure racing) and whether it is in
        SuuntoLink's own create list (ui/input.js movescountActivity, `suuntoLinkCreate`: what
        an Ambit1/2 create offers, the three multisport sports included, as SuuntoLink creates
        an Adventure Racing mode in both captures), plus the 2-6 leg bounds. All of it
        SuuntoLink's own, via tools/sport_mode_manage.py --activities.

        Static-file lookup; no watch touched.
        """
        # In-process and kept (2026-11-20). The helper's --activities prints a text table even
        # with --json, so this endpoint always answered 502 and the "Select activity" picker
        # stayed empty, after a tool start that waited behind any watch read.
        parsed = _STATIC_ANSWERS.get("activities")
        if parsed is None:
            sys.path.insert(0, str(TOOLS_DIR))
            try:
                import sport_mode_manage                     # noqa: PLC0415
                activities, rows = sport_mode_manage.load_catalogue()
            except (OSError, ValueError, ImportError) as e:
                self._send_json(502, {"ok": False, "error": f"activity catalogue: {e}"})
                return
            import legacy_sport_modes                        # noqa: PLC0415
            multi = set(rows.get("multisportActivities") or [])
            offered = legacy_sport_modes.SELECTABLE_ACTIVITIES
            limits = rows.get("limits") or {}
            parsed = {"ok": True,
                      "activities": [{"id": a["id"], "name": a["name"], "color": a.get("color", ""),
                                      "isMultisport": a["id"] in multi,
                                      "suuntoLinkCreate": a["id"] in offered}
                                     for a in sorted(activities.values(), key=lambda x: x["name"])],
                      "minLegs": limits.get("minMultisportLegs", 2),
                      "maxLegs": limits.get("maxMultisportLegs", 6)}
            _STATIC_ANSWERS["activities"] = parsed
        self._send_json(200, parsed)

    def _sport_mode_manage(self, args, body):
        """Shared plumbing for the two endpoints below.

        Same rehearsal-first contract as every other write here: without confirm:true the
        tool is dry-run and reports what WOULD change, including the counts the UI shows.
        In Testing mode the same tool edits the demo region image through the same
        round-trip guard, so trying the app out behaves exactly like real hardware and the
        change persists for the session.
        """
        args = list(args) + ["--json"]
        if _flag(body, "confirm"):
            args.append("--write")
            if not demo_ambit():
                # The region as read, before it is changed (the delete dialog says so).
                args += ["--backup-dir", str(BACKUP_DIR / "sport_modes")]
        if demo_ambit():
            args += ["--from", demo_custom_modes_path(), "--variant", DEMO["variant"]]
        elif isinstance((body or {}).get("variant"), str) and body["variant"].isalpha():
            # The page sends the watch's codename with a create: the Traverse's 5 modes and
            # 16-byte names are its own limits, not the Ambit3 Peak's the tool falls back to.
            args += ["--variant", body["variant"]]
        code, out, err = run_tool("sport_mode_manage.py", args)
        parsed = self._parse_last_json_line(out)
        if parsed is None:
            self._send_json(502, {"ok": False,
                                   "error": "sport_mode_manage.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        # A refusal (over the limit, a mode a multisport still uses, a bad leg count) is a
        # real answer the UI shows as-is, not a server fault - 200 with ok:false, so the
        # message reaches the user instead of an HTTP error page.
        self._send_json(200, parsed)

    def _handle_customodes_mode(self, body):
        """POST /api/customodes/mode - create or delete ONE single-sport mode.

        Body: {"action": "create"|"delete", "name": str, "activityId": int, "confirm": bool}

        Creating is three region writes and deleting is one; the tool handles both, along
        with the renumbering that deleting forces (SPORT_MODES legs address modes by
        position). It refuses to delete a mode a multisport combo still uses, which is what
        SuuntoLink does. See tools/sport_mode_manage.py and custom_modes_andre.md's
        2026-08-12 section for where every rule comes from.
        """
        action = (body or {}).get("action")
        name = (body or {}).get("name")
        if not name or action not in ("create", "delete"):
            self._send_json(400, {"ok": False,
                                   "error": 'need a name and action "create" or "delete"'})
            return
        legacy = selected_is_legacy() and not demo_ambit()
        if action == "delete":
            if legacy:
                self._legacy_sport_mode_manage(["sport-mode-delete", name], body)
                return
            self._sport_mode_manage(["--delete", name], body)
            return
        activity = (body or {}).get("activityId")
        if not isinstance(activity, int):
            self._send_json(400, {"ok": False,
                                   "error": "creating a sport mode needs an activityId"})
            return
        if legacy:
            self._legacy_sport_mode_manage(["sport-mode-create", name, str(activity)], body)
            return
        self._sport_mode_manage(["--create", name, "--activity", str(activity)], body)

    def _legacy_sport_mode_manage(self, args, body):
        """Ambit1/2 create and delete (watch-protocol/10 L3): one read-modify-write of the
        sport-mode region through tools/legacy_link.py, as SuuntoLink creates and deletes a mode
        (tools/legacy_sport_modes.py create_mode / delete_mode / delete_multisport say which
        capture each byte comes from). Without confirm:true the watch is read and nothing is
        written. A refusal (10/10 used, a multisport's leg, the last mode) is 200 with ok:false,
        as on the Ambit3, so the page shows SuuntoLink's reason."""
        variant = selected_legacy_variant()
        if not variant:
            self._send_json(409, {"ok": False, "error": "could not tell which Ambit1 or Ambit2 "
                                  "this is: plug it in again"})
            return
        args = list(args) + ["--variant", variant]
        if _flag(body, "confirm"):
            args += ["--write", "--backup-dir", str(BACKUP_DIR / "legacy_sport_modes")]
        code, out, err = run_tool("legacy_link.py", args, timeout=300)
        info = self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "the sport-mode write failed"}
        if info.get("wrote"):
            read_cache_clear()
        self._send_json(200, info)

    def _handle_customodes_multisport(self, body):
        """POST /api/customodes/multisport - create, edit or delete a multisport combo.

        Body: {"action": "create"|"edit"|"delete", "name": str, "activityId": int,
               "legs": [str, ...], "rename": str, "confirm": bool}

        One region write in every case: a combo is purely a SPORT_MODES entry naming
        existing sport modes in order, with no mode and no displays of its own. `legs` is
        that order, by mode name, and repeats are allowed - that is how a triathlon gets
        two transitions.
        """
        action = (body or {}).get("action")
        name = (body or {}).get("name")
        legs = (body or {}).get("legs") or []
        activity = (body or {}).get("activityId")
        if not name or action not in ("create", "edit", "delete"):
            self._send_json(400, {"ok": False,
                                   "error": 'need a name and action "create", "edit" or '
                                            '"delete"'})
            return
        if selected_is_legacy() and not demo_ambit():
            # Ambit2 / 2S: the captured delete (SuuntoLink's Triathlon, with the Transition only
            # it used) and the captured create (write 1 -> 2 of the same capture, legs in the
            # order picked; tools/legacy_sport_modes.py create_multisport). Changing one is in no
            # capture (watch-protocol/10 L2).
            if action == "delete":
                self._legacy_sport_mode_manage(["sport-mode-delete", name, "--multisport"], body)
                return
            if action == "create":
                if not isinstance(activity, int) or not isinstance(legs, list) \
                        or not all(isinstance(x, str) for x in legs):
                    self._send_json(400, {"ok": False, "error": "a multisport needs an "
                                          "activityId and legs (a list of mode names)"})
                    return
                self._legacy_sport_mode_manage(
                    ["multisport-create", name, str(activity), json.dumps(legs)], body)
                return
            self._send_json(200, {"ok": False, "error": "Sommet does not change a multisport "
                                  "on an Ambit2 yet (no capture shows SuuntoLink doing it); it "
                                  "can create and delete one."})
            return
        if action == "delete":
            self._sport_mode_manage(["--delete-multisport", name], body)
            return
        if not isinstance(legs, list) or not all(isinstance(x, str) for x in legs):
            self._send_json(400, {"ok": False, "error": "legs must be a list of mode names"})
            return
        flag = "--create-multisport" if action == "create" else "--edit-multisport"
        args = [flag, name]
        if isinstance(activity, int):
            args += ["--activity", str(activity)]
        if legs:
            args += ["--legs", ",".join(legs)]
        if action == "edit" and (body or {}).get("rename"):
            args += ["--rename", body["rename"]]
        self._sport_mode_manage(args, body)

    def _handle_customodes_rename(self, body):
        """POST /api/customodes/rename. Body: {"from": str, "to": str, "confirm": bool}.
        Same rehearsal-first pattern as every other write here - without confirm:true, a
        dry-run (real offsets found, nothing sent); with it, a real write confirmed by
        tools/custom_modes_rename_test.py's own re-read. Real, hardware-confirmed
        2026-08-08: renames both the mode's own name and its multisport-slot name in one
        write - see that tool's own docstring for why both are needed."""
        from_name = body.get("from")
        to_name = body.get("to")
        if not from_name or not to_name:
            self._send_json(400, {"error": "missing \"from\" or \"to\""})
            return
        confirm = _flag(body, "confirm")
        if selected_is_legacy():
            self._legacy_sport_mode_edit(from_name, {"name": str(to_name).strip()}, confirm)
            return
        args = ["--from", from_name, "--to", to_name, "--json"]
        if confirm:
            args.append("--write")
        code, out, err = run_tool("custom_modes_rename_test.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "custom_modes_rename_test.py --json "
                                   "produced no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_customodes_field(self, body):
        """POST /api/customodes/field. Body: {"mode": str, "fields": {name: value, ...},
        "confirm": bool}. Writes any of a mode's own flat SETTING_FIELDS values (Autolap,
        HrHigh/HrLow/HrLimitsUse, UseHw, etc. - see tools/custom_modes.py's own
        SETTING_FIELDS list for the complete real set), one or many at once via
        tools/custom_modes_field_write_test.py's own --set (repeatable). Same rehearsal-
        first pattern as every other write here."""
        mode = body.get("mode")
        fields = body.get("fields")
        if not mode or not fields:
            self._send_json(400, {"error": "missing \"mode\" or \"fields\""})
            return
        confirm = _flag(body, "confirm")
        if selected_is_legacy():
            unknown = sorted(set(fields) - set(self.LEGACY_FIELD_PATCH))
            if unknown:
                self._send_json(400, {"ok": False, "error": "on an Ambit1/2 Sommet writes "
                                      + ", ".join(self.LEGACY_FIELD_PATCH) + "; not "
                                      + ", ".join(unknown)})
                return
            try:
                patch = {self.LEGACY_FIELD_PATCH[k]: (bool(int(v)) if k == "HrLimitsUse" else int(v))
                         for k, v in fields.items()}
            except (TypeError, ValueError):
                self._send_json(400, {"ok": False, "error": "field values must be numbers"})
                return
            self._legacy_sport_mode_edit(mode, patch, confirm)
            return
        args = ["--mode", mode]
        for name, value in fields.items():
            args += ["--set", f"{name}={value}"]
        args.append("--json")
        if confirm:
            args.append("--write")
        code, out, err = run_tool("custom_modes_field_write_test.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "custom_modes_field_write_test.py "
                                   "--json produced no parseable JSON", "raw_output": out,
                                   "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    # The Sport Modes page's field names -> tools/legacy_sport_modes.patch_region's (the Android
    # writer's LegacyModePatch names).
    LEGACY_FIELD_PATCH = {"Autolap": "autolapM", "HrHigh": "heartrateMax", "HrLow": "heartrateMin",
                          "HrLimitsUse": "useHrLimits", "UseHw": "useHw"}

    def _legacy_sport_mode_edit(self, mode, patch, confirm):
        """Ambit1/2 rename and field edits (watch-protocol/10 L4): one read-modify-write of the
        sport-mode region through tools/legacy_link.py sport-mode-edit, the same bytes the Android
        app writes (AmbitLegacySportModes.writeLegacySportMode). Without `confirm` the watch is
        read and nothing is written. The SBEM tools the other watches use cannot reach this
        family."""
        if "name" in patch and not patch["name"]:
            self._send_json(400, {"ok": False, "error": "the new name is empty"})
            return
        args = ["sport-mode-edit", mode, json.dumps(patch)]
        if confirm:
            args += ["--write", "--backup-dir", str(BACKUP_DIR / "legacy_sport_modes")]
        code, out, err = run_tool("legacy_link.py", args, timeout=300)
        info = self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "the sport-mode write failed"}
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_customodes_interval_timer(self, body):
        """POST /api/customodes/interval-timer. Body: {"mode": str, "enabled": bool,
        "type": "time"|"distance", "high": int, "low": int, "repetitions": int,
        "confirm": bool}. Sets a mode's on-watch Interval Timer via tools/interval_timer.py -
        high/low are raw stored units (seconds for time, meters for distance), the same as the
        writer and the decoder expose. Same rehearsal-first (--json without --write) pattern as
        every other write here; only writes when confirm is true."""
        mode = body.get("mode")
        if not mode or "enabled" not in body:
            self._send_json(400, {"error": "missing \"mode\" or \"enabled\""})
            return
        if selected_is_legacy():
            # Not written on this family yet, on desktop or Android: the Ambit1's bytes are in its
            # capture (docs/ambit1_sport_mode_format.md 5a), the Ambit2's are not.
            self._send_json(409, {"ok": False, "error": "Sommet does not change the interval "
                                  "timer of an Ambit1 or Ambit2 yet."})
            return
        args = ["--mode", mode]
        args.append("--enable" if body.get("enabled") else "--disable")
        if body.get("enabled"):
            args += ["--type", str(body.get("type", "time")),
                     "--high", str(int(body.get("high", 0))),
                     "--low", str(int(body.get("low", 0)))]
        if body.get("repetitions") is not None:
            args += ["--reps", str(int(body.get("repetitions")))]
        args.append("--json")
        if _flag(body, "confirm"):
            args.append("--write")
        code, out, err = run_tool("interval_timer.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "interval_timer.py --json produced no "
                                   "parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_customodes_display_field(self, body):
        """POST /api/customodes/display-field. Body: {"mode": str, "display": int,
        "field": int, "index": str (optional), "type": str (optional), "confirm": bool} -
        at least one of "index"/"type" required. Real, hardware-confirmed finding,
        2026-08-08 (custom_modes_andre.md): for the common Index=FT_TIME case seen on every
        real display, "type" - not "index" - is what actually selects the rendered content
        (e.g. type: "FT_HEART_RATE_CURR"). Both are exposed since the underlying tool
        supports either, but a UI built on this should default to changing "type" unless
        it has independent evidence a given display slot works differently."""
        mode = body.get("mode")
        display = body.get("display")
        field = body.get("field")
        index = body.get("index")
        new_type = body.get("type")
        if mode is None or display is None or field is None:
            self._send_json(400, {"error": "missing \"mode\", \"display\", or \"field\""})
            return
        if index is None and new_type is None:
            self._send_json(400, {"error": "give \"index\" and/or \"type\""})
            return
        confirm = _flag(body, "confirm")
        args = ["--mode", mode, "--display", str(display), "--field", str(field)]
        if index is not None:
            args += ["--to", str(index)]
        if new_type is not None:
            args += ["--type", str(new_type)]
        args.append("--json")
        if confirm:
            args.append("--write")
        code, out, err = run_tool("custom_modes_display_field_write_test.py", args)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "custom_modes_display_field_write_test.py "
                                   "--json produced no parseable JSON", "raw_output": out,
                                   "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_apps_read(self):
        """GET /api/apps - real apps currently installed on the watch (the Apps flash
        region's own directory, tools/apps.py's own already-reverse-engineered format -
        see that module's docstring). ruleIdx in the response is confirmed to be exactly
        the RuleIdx a sport mode's own RULE record references, and an app is shown by
        appending that rule's engine slot (51/52/53) as a display-field SHORTCUT the row
        cycles to (training_program_andre.md Finding 44, hardware-confirmed) - so a UI can
        label that cycling value with the real app name by matching this ruleIdx. Real,
        read-only 0x0b17 flash read, using apps.read_apps_region()'s own fast path (probes
        the region's real directory instead of a blind 200,000-byte read - see that
        function's own docstring)."""
        if selected_is_legacy() and not demo_ambit():
            # Ambit1/2: the Ambit3's Apps directory reader does not speak to this family. The
            # Ambit1's apps come off its own store (tools/legacy_link.py apps-list, the layout
            # SuuntoLink's captures write; ruleIdx = the app's place in that store); the Ambit2
            # family's are not read (no capture of its store holding one).
            if selected_legacy_variant() != "Bluebird":
                self._send_json(200, {"ok": True, "entries": []})
                return
            args = ["apps-list"] + (["--catalog", str(CATALOG_DIR)]
                                    if (CATALOG_DIR / "catalog.json").exists() else [])
            code, out, err = run_tool("legacy_link.py", args, timeout=300)
            info = self._parse_last_json_line(out) or {"ok": False, "error": (err or out).strip()}
            if info.get("ok"):
                info["entries"] = [{"ruleIdx": e["storePlace"], "name": e.get("name") or "",
                                    "mode": e["mode"], "ruleId": e.get("ruleId")}
                                   for e in info.get("entries", [])]
            self._send_json(200 if info.get("ok") else 502, info)
            return
        code, out, err = run_tool("apps.py", ["--json"], timeout=60)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "apps.py --json produced no "
                                   "parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_apps_logging_read(self):
        """GET /api/apps/logging - the per-app "log this app's output into recorded Moves"
        state (the EXERCISE_MODES_RULE.LogRule flag) for every Suunto App on every sport mode.
        Read-only 0x0b17 CustomModes read via tools/app_logging.py --json; app names come from
        the Apps region in the same call. Each entry: {mode, mode_name, slot, rule_idx, app,
        use_rule, log_rule}. use_rule=1 means the app is actually activated on that mode (the
        rows a user cares about); the UI shows those with a logging toggle."""
        code, out, err = run_tool("app_logging.py", ["--json"], timeout=60)
        rules = self._parse_last_json_line(out)
        if rules is None:
            self._send_json(502, {"ok": False, "error": "app_logging.py --json produced no "
                                   "parseable JSON (is the watch connected?)",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200, {"ok": True, "rules": rules})

    def _handle_apps_logging_write(self, body):
        """POST /api/apps/logging  Body: {"mode": int, "slot": int, "on": bool}. Flips ONE
        app's LogRule on the watch via tools/app_logging.py --write. That tool's own safety
        gate refuses the write unless it's exactly one single-byte LogRule change and nothing
        else moved, so a garbled encode never reaches flash. Success/refusal is read from the
        exit code (0 = written or already in the wanted state; nonzero = the tool aborted),
        not from JSON - the write path prints a human summary, and the UI re-reads state via
        GET afterwards. This is the desktop equivalent of the CLI toggle André asked for."""
        mode = body.get("mode")
        slot = body.get("slot")
        if mode is None or slot is None or "on" not in body:
            self._send_json(400, {"ok": False,
                                   "error": "missing \"mode\", \"slot\", or \"on\""})
            return
        args = ["--mode", str(int(mode)), "--slot", str(int(slot)),
                "--log", "on" if bool(body.get("on")) else "off", "--write"]
        code, out, err = run_tool("app_logging.py", args)
        if code != 0:
            self._send_json(502, {"ok": False, "error": "app_logging.py refused or failed the "
                                   "write", "raw_output": out, "stderr": err})
            return
        self._send_json(200, {"ok": True, "mode": int(mode), "slot": int(slot),
                              "on": bool(body.get("on"))})

    def _handle_apps_catalog_status(self):
        """GET /api/apps/catalog_status - whether a Suunto Apps catalog is present and how many
        entries it has, so the UI can show the "Import from SuuntoLink" prompt vs. the browser.
        No watch access, no --write - a local file check."""
        try:
            exists = (CATALOG_DIR / "catalog.json").exists() and (CATALOG_DIR / "catalog.bin").exists()
            count = len(load_catalog_entries()) if exists else 0
        except OSError:
            exists, count = False, 0
        self._send_json(200, {"ok": True, "hasCatalog": exists, "count": count})

    def _handle_apps_import(self, body):
        """POST /api/apps/import  Body: {"path": "<the user's SuuntoLink suunto-apps/index.json>"}.
        Extracts that real, user-supplied index.json into this app's compact catalog.json +
        catalog.bin (extract_apps_catalog.extract), exactly the split the bundled copy uses.
        This is how the catalog is meant to be supplied everywhere now (André, 2026-08-14): the
        App Zone catalog is Suunto's proprietary content and the service is dead, so nothing is
        shipped/hosted - each user imports their own licensed copy. Local file surgery only, no
        watch access."""
        path = body.get("path")
        if not path:
            self._send_json(400, {"error": "missing \"path\" to the SuuntoLink index.json"})
            return
        src = Path(path)
        if not src.exists():
            self._send_json(404, {"ok": False, "error": f"file not found: {path}"})
            return
        try:
            import extract_apps_catalog
            _, _, count, _ = extract_apps_catalog.extract(src, CATALOG_DIR)
        except Exception as exc:  # noqa: BLE001 - report, never mask
            self._send_json(502, {"ok": False, "error": f"import failed: {exc}"})
            return
        # Drop the metadata cache so the next search reads the freshly imported catalog.
        global _catalog_entries
        with _CATALOG_LOCK:
            _catalog_entries = None
        self._send_json(200, {"ok": True, "count": count})

    def _handle_apps_catalog(self):
        """GET /api/apps/catalog?q=&variant=&category=&limit= - real, 2026-08-09 ("2
        bigger. Let's ship the full catalog"). Metadata-only search over this app's own
        real, bundled copy of SuuntoLink's Suunto Apps catalog (data/suunto_apps/ -
        extract_apps_catalog.py's own doing, a real SuuntoLink installation asset,
        13,104 real apps). No watch access at all - a local file search, doesn't touch
        WATCH_LOCK. `variant` is a real device codename (Emu, Hoopoe is never present -
        Kailash has no Suunto App concept at all - see compatibleVariants' own real
        values) to filter to what the actually-connected watch can use."""
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        q = query.get("q", [""])[0]
        variant = query.get("variant", [None])[0]
        category = query.get("category", [None])[0]
        limit = int(query.get("limit", ["50"])[0])
        try:
            results = search_catalog(query=q, variant=variant,
                                      category_id=int(category) if category else None,
                                      limit=limit)
        except OSError:
            self._send_json(502, {"ok": False, "error": "catalog not found under "
                                   f"{CATALOG_DIR} - run tools/extract_apps_catalog.py first"})
            return
        self._send_json(200, {"ok": True, "results": results})

    # The display edits the Ambit1/2 writer takes (legacy_sport_modes.patch_displays).
    LEGACY_DISPLAY_OPS = ("add", "remove", "setType", "setRow")

    def _handle_customodes_displays_legacy(self, mode, edits, confirm):
        """The Ambit1/2 half of POST /api/customodes/displays (watch-protocol/10 L5): the staged
        edits (add, remove, setType, setRow) applied in order and written once, through
        tools/legacy_link.py sport-mode-displays - a read-modify-write of the sport-mode region
        with the extent, chunks and 0x0b18 commit tail SuuntoLink uses, a copy first and a
        read-back after, the same writer as the settings edits. Every byte follows a SuuntoLink
        capture (legacy_sport_modes.patch_displays says which); the Android app writes the same
        bytes for a row change. Display indices count the mode's own screens, as the page does.

        Until 2026-11-26 this was the Ambit1 only, through ambit_legacy_cli
        ambit1-sport-mode-patch: 8192 bytes and no commit tail (lost after a reconnect, Android's
        2026-08-27 notes), a new display cloned from another one on the watch rather than
        SuuntoLink's, and the Ambit2/2S/2R refused. Without `confirm` nothing is written."""
        unknown = sorted({str(e.get("op")) if isinstance(e, dict) else repr(e) for e in edits}
                         - set(self.LEGACY_DISPLAY_OPS))
        if unknown:
            self._send_json(400, {"ok": False, "error": "on an Ambit1/2 the display edits are "
                                  + ", ".join(self.LEGACY_DISPLAY_OPS) + "; not "
                                  + ", ".join(unknown)})
            return
        args = ["sport-mode-displays", mode, json.dumps(edits)]
        if confirm:
            args += ["--write", "--backup-dir", str(BACKUP_DIR / "legacy_sport_modes")]
        code, out, err = run_tool("legacy_link.py", args, timeout=300)
        info = self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "the display write failed"}
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_customodes_displays(self, body):
        """POST /api/customodes/displays - structural display edits, applied as ONE write.

        Body: {"mode": "Running", "edits": [...], "confirm": bool}. `edits` is the staged
        list the UI has built up - add/remove a display, change its type, set a row's values
        - and they are applied in order and written once. That is deliberate: the watch has
        no "change one field" command for sport modes, so every save rewrites the whole
        ~7.5 KB region. Writing per click would mean a full region write per click; staging
        and saving once is also what SuuntoLink does.

        Without confirm:true this is a rehearsal - tools/custom_modes_edit.py is dry-run by
        default and reports what would change, same rehearsal-first pattern as routes and
        settings. The tool additionally refuses any real write unless it can first reproduce
        the watch's CURRENT region byte-for-byte (see its own docstring).
        """
        mode = (body or {}).get("mode")
        edits = (body or {}).get("edits")
        if not mode or not isinstance(edits, list) or not edits:
            self._send_json(400, {"ok": False,
                                   "error": "need a mode name and a non-empty edits list"})
            return
        # Ambit1/2: their own region writer (legacy_link.py sport-mode-displays).
        # custom_modes_edit.py is the SBEM/CustomModes tool and does not apply. Testing mode
        # edits the demo image below, never a real Ambit1/2 that is plugged in or pinned.
        if selected_is_legacy() and not demo_ambit():
            self._handle_customodes_displays_legacy(mode, edits,
                                                    _flag(body, "confirm"))
            return

        args = ["--mode", mode, "--edits", json.dumps(edits), "--json"]
        if _flag(body, "confirm"):
            args.append("--write")
        # Testing mode edits the demo region image instead of a watch, through the same tool
        # and the same round-trip guard - so an edit made while trying the app out behaves
        # exactly like one made on hardware, and persists for the session.
        if demo_ambit():
            args += ["--from", demo_custom_modes_path()]
        code, out, err = run_tool("custom_modes_edit.py", args)
        parsed = self._parse_last_json_line(out)
        if parsed is None:
            self._send_json(502, {"ok": False,
                                   "error": "custom_modes_edit.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if parsed.get("ok") else 502, parsed)

    def _handle_workout_compile(self, body):
        """POST /api/workout/compile. Body: {"workout": {...}}. Compiles the workout JSON into
        the native guidance binary via tools/guided_workout.py --compile-only (no watch needed),
        so the UI can show "compiled, N bytes" before an install."""
        workout = body.get("workout")
        if not workout:
            self._send_json(400, {"ok": False, "error": 'missing "workout"'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(workout, f)
            path = f.name
        try:
            code, out, err = run_tool("guided_workout.py", [path, "--compile-only"], timeout=60)
        finally:
            os.unlink(path)
        info = self._parse_last_json_line(out)
        if info is None or not info.get("ok"):
            self._send_json(502, {"ok": False, "error": "couldn't compile the workout "
                                   "(community compiler / network?)", "raw_output": out,
                                   "stderr": err})
            return
        self._send_json(200, info)

    def _handle_watch_lend(self, body):
        """POST /api/watch/lend {"seconds": n} -> {"ok", "token", "productId", "serial"}. Frees
        the watch for a local browser tool (see lend_watch) and tells it which watch this backend
        is pinned to, so the tool drives the same one (AMBIT_PRODUCT_ID / AMBIT_SERIAL, as
        run_tool passes them). Testing mode refuses it (DEMO_REFUSED_POSTS)."""
        try:
            seconds = max(10, min(int((body or {}).get("seconds") or 240), 900))
        except (TypeError, ValueError):
            seconds = 240
        autopin_if_needed()
        token = lend_watch(seconds)
        if token is None:
            self._send_json(503, {"ok": False, "error": "Sommet is busy with the watch right now "
                                  "- wait for it to finish (a sync or a backup), then try again."})
            return
        self._send_json(200, {"ok": True, "token": token, "seconds": seconds,
                              "productId": hex(SELECTED_PRODUCT_ID) if SELECTED_PRODUCT_ID is not None else None,
                              "serial": SELECTED_SERIAL})

    def _handle_workout_install(self, body):
        """POST /api/workout/install. Body: {"workout": {...}, "mode": "<mode name>"}. Installs
        the workout as a native guided workout into the named sport mode's WORKOUT menu via
        tools/guided_workout.py --append --write (Apps entry byte0=1 + guidance display 295, no
        rule - dormant until picked from [Next]->WORKOUT). Not slotted onto a display field."""
        workout = body.get("workout")
        mode = body.get("mode")
        if not workout or not mode:
            self._send_json(400, {"ok": False, "error": 'need "workout" and "mode"'})
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(workout, f)
            path = f.name
        args = [path, "--mode", str(mode), "--append", "--json", "--write"]
        if body.get("replace"):   # menu full ("menuFull" in the reply): swap this one out
            args += ["--replace", str(body["replace"])]
        try:
            code, out, err = run_tool("guided_workout.py", args, timeout=180)
        finally:
            os.unlink(path)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "guided_workout.py produced no "
                                   "parseable JSON - is the watch connected and on the time "
                                   "screen?", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_apps_install(self, body):
        """POST /api/apps/install. Body: {"mode": int, "display": int, "field": int,
        "ruleId": int, "confirm": bool}. Real, 2026-08-09, hardware-confirmed - installs one
        real catalog app (by its real ruleId) and makes it render on a sport mode's chosen
        display field, via tools/workout_install.py's own write path (build_apps_region()/
        install_app_into_mode()). That path appends the app's engine slot as a
        DISP_FIELD_SHORTCUT the row cycles to (Finding 44) and strips the catalog binary's
        leading IAMRULE magic so it isn't doubled (Finding 45) - the two fixes that took a
        self-installed app from "--" to actually rendering; nothing here has to handle
        either. `mode`/`display`/`field` are the same 0-based indices the /api/customodes
        response's own arrays use - a UI already holding that data knows a mode's own array
        position without a second lookup here.

        Real, deliberate difference from this project's usual rehearsal-first pattern:
        workout_install.py itself only opens a real connection when --write is given (see
        that file's own main(), and its comment on why this wasn't changed to match
        settings_write.py's own "always read for real" pattern - real flash-write code,
        not something to restructure without hardware to verify every flag combination
        against). So rather than ask that tool for a live dry-run it isn't built to give,
        confirm:false here never calls it at all - the preview (wouldBeRuleIdx) is built
        from /api/apps' own already-safe, already-read-only data instead (next_rule_idx()
        is exactly len(existing entries), confirmed in workout_install.py's own module
        docstring). confirm:true is the only path that ever touches the watch's flash."""
        mode = body.get("mode")
        display = body.get("display")
        field = body.get("field")
        rule_id = body.get("ruleId")
        if mode is None or display is None or field is None or rule_id is None:
            self._send_json(400, {"error": "missing \"mode\", \"display\", \"field\", "
                                   "or \"ruleId\""})
            return
        if selected_is_legacy() and not demo_ambit():
            self._legacy_apps_install(body, mode, display, field, rule_id)
            return
        try:
            entry, binary = catalog_entry_binary(int(rule_id))
        except OSError:
            self._send_json(502, {"ok": False, "error": "catalog not found under "
                                   f"{CATALOG_DIR} - run tools/extract_apps_catalog.py first"})
            return
        if entry is None:
            self._send_json(404, {"ok": False, "error": f"no catalog entry with ruleId={rule_id}"})
            return

        if not _flag(body, "confirm"):
            code, out, err = run_tool("apps.py", ["--json"], timeout=60)
            info = self._parse_last_json_line(out)
            if info is None or not info.get("ok"):
                self._send_json(502, {"ok": False, "error": "couldn't read the watch's "
                                       "current Apps region for a preview", "raw_output": out,
                                       "stderr": err})
                return
            self._send_json(200, {
                "ok": True, "dryRun": True, "wouldBeRuleIdx": len(info["entries"]),
                "name": entry["name"], "ruleId": entry["ruleId"],
            })
            return

        compiled = {"name": entry["name"], "activityId": entry["activityId"],
                    "binary": list(binary)}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(compiled, f)
            compiled_path = f.name
        try:
            args = [compiled_path, "--mode", str(mode), "--display", str(display),
                     "--field", str(field), "--json", "--write"]
            # A real install writes two real flash regions (Apps + CustomModes) - the
            # default 180s run_tool() timeout already covers this, no override needed.
            code, out, err = run_tool("workout_install.py", args)
        finally:
            Path(compiled_path).unlink(missing_ok=True)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "workout_install.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _legacy_apps_install(self, body, mode, display, field, rule_id):
        """POST /api/apps/install on an Ambit1/2 (watch-protocol/10 L1): the Ambit1 only, through
        tools/legacy_link.py app-install - the mode's link and row value, then the Apps store at
        160000, as SuuntoLink's two captured installs (tools/legacy_apps.py says where each byte
        comes from). The app's bytes are the catalogue's, as SuuntoLink stores them. Without
        confirm:true the watch is read and checked and nothing is written. The Ambit2 family is
        refused: no capture writes its Apps store."""
        sys.path.insert(0, str(TOOLS_DIR))
        import legacy_apps                                      # noqa: PLC0415
        if selected_legacy_variant() != "Bluebird":
            self._send_json(200, {"ok": False, "error": legacy_apps.AMBIT1_ONLY})
            return
        try:
            entry, binary = catalog_entry_binary(int(rule_id))
        except OSError:
            self._send_json(502, {"ok": False, "error": "catalog not found under "
                                   f"{CATALOG_DIR} - import SuuntoLink's catalogue first"})
            return
        if entry is None:
            self._send_json(404, {"ok": False, "error": f"no catalog entry with ruleId={rule_id}"})
            return
        if "Bluebird" not in (entry.get("compatibleVariants") or []):
            self._send_json(200, {"ok": False, "error": f"SuuntoLink's catalogue does not list "
                                  f"{entry['name']} for the Ambit1"})
            return
        confirm = _flag(body, "confirm")
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as f:
            f.write(binary)
            app_path = f.name
        try:
            args = ["app-install", f"@{int(mode)}", str(int(display)), str(int(field)), app_path,
                    "--catalog", str(CATALOG_DIR)]
            if confirm:
                args += ["--write", "--backup-dir", str(BACKUP_DIR / "legacy_apps")]
            code, out, err = run_tool("legacy_link.py", args, timeout=600)
        finally:
            Path(app_path).unlink(missing_ok=True)
        info = self._parse_last_json_line(out) or {
            "ok": False, "error": (err or out or "").strip() or "the app install failed"}
        if info.get("wrote"):
            read_cache_clear()
        info.update(name=entry["name"], ruleId=entry["ruleId"], dryRun=not confirm)
        self._send_json(200, info)

    def _handle_hrv_install(self, body):
        """POST /api/hrv/install - one-tap setup for the Health page's morning-HRV test:
        ensure an "HRV" sport mode exists and the community "5+5 HRV" Suunto App
        (ruleId 10069694) is wired onto its first display, so the user can record a guided
        HRV test. Orchestrates the existing create-mode + app-install tools, and runs INSIDE
        the backend so it serialises with the app's own watch access - the concurrent USB
        access that garbled an earlier CustomModes write (workout_install.py's read-back guard
        would now roll that back, but serialising avoids it in the first place).

        Body: {"confirm": bool}. confirm:false previews (does the mode exist? is the app
        already on it?); confirm:true creates the mode if missing and installs+wires the app.
        Idempotent: if the HRV mode already carries an app it reports alreadyInstalled and
        writes nothing, so re-tapping never duplicates the app."""
        HRV_RULE_ID = 10069694          # the "5+5 HRV" community app in SuuntoLink's catalog
        HRV_MODE_NAME = "HRV"
        HRV_MODE_ACTIVITY = 95          # Indoor training: HR belt on, GPS off (stationary test)
        confirm = _flag(body, "confirm")

        def read_modes():
            code, out, err = run_tool("custom_modes.py", ["--json"], timeout=60)
            info = self._parse_last_json_line(out)
            return (info.get("exerciseModes") if info and info.get("ok") else None), out, err

        modes, out, err = read_modes()
        if modes is None:
            self._send_json(502, {"ok": False, "error": "couldn't read the watch's sport modes",
                                   "raw_output": out, "stderr": err})
            return
        hrv_idx = next((i for i, m in enumerate(modes) if m.get("name") == HRV_MODE_NAME), None)
        already = hrv_idx is not None and (modes[hrv_idx].get("appCount") or 0) > 0

        if not confirm:
            self._send_json(200, {"ok": True, "dryRun": True,
                                   "modeExists": hrv_idx is not None, "alreadyInstalled": already})
            return
        if already:
            self._send_json(200, {"ok": True, "alreadyInstalled": True, "hrvModeIndex": hrv_idx,
                                   "message": "The HRV app is already on your HRV mode."})
            return

        # Create the HRV mode if the watch doesn't have one yet, then find its index.
        if hrv_idx is None:
            code, out, err = run_tool("sport_mode_manage.py",
                                      ["--create", HRV_MODE_NAME, "--activity",
                                       str(HRV_MODE_ACTIVITY), "--write"], timeout=180)
            created = self._parse_last_json_line(out)
            modes, out2, err2 = read_modes()
            hrv_idx = next((i for i, m in enumerate(modes or [])
                            if m.get("name") == HRV_MODE_NAME), None)
            if hrv_idx is None:
                self._send_json(502, {"ok": False, "error": "created the HRV mode but could not "
                                       "find it afterwards", "raw_output": out, "stderr": err})
                return

        # Install + wire the app (workout_install.py, whose write now self-verifies + rolls back).
        try:
            entry, binary = catalog_entry_binary(HRV_RULE_ID)
        except OSError:
            self._send_json(502, {"ok": False, "error": "app catalog not found under "
                                   f"{CATALOG_DIR} - run tools/extract_apps_catalog.py first"})
            return
        if entry is None:
            self._send_json(404, {"ok": False, "error": "the 5+5 HRV app is not in the catalog"})
            return
        compiled = {"name": entry["name"], "activityId": entry["activityId"],
                    "binary": list(binary)}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(compiled, f)
            compiled_path = f.name
        try:
            args = [compiled_path, "--mode", str(hrv_idx), "--display", "0", "--field", "0",
                     "--json", "--write"]
            code, out, err = run_tool("workout_install.py", args)
        finally:
            Path(compiled_path).unlink(missing_ok=True)
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "the app install did not confirm - it "
                                   "may have been rolled back (a safe failure); try again",
                                   "raw_output": out, "stderr": err})
            return
        result["hrvModeIndex"] = hrv_idx
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_hrv_strap(self, body):
        """POST /api/hrv/strap - read a morning-HRV spot reading straight from a BLE heart-rate
        strap that streams R-R (Polar Verity Sense, COOSPO HW9, or any strap with the RR flag) and
        return the computed HRV. No watch involved. Body: {"mac": str} or {"name": str} to target a
        specific strap, else any peripheral advertising the Heart Rate service (0x180D) is used;
        optional {"seconds": int, default 120}. Runs tools/hrv_strap.py (bleak) and returns its
        JSON: {ok, mac, seconds, rr_ms, rmssd_ms, sdnn_ms, mean_hr_bpm, pnn50_pct, ...}. The app's
        HealthService stores the rmssd on the Morning-HRV line (health/watchHrv)."""
        body = body or {}
        mac = body.get("mac")
        name = body.get("name")
        seconds = int(body.get("seconds", 120))
        seconds = max(20, min(600, seconds))   # sane bounds
        args = ["--json", "--seconds", str(seconds)]
        if mac:
            args += ["--mac", str(mac)]
        elif name:
            args += ["--name", str(name)]
        # else: no --mac/--name -> hrv_strap.py picks any peripheral advertising the HR service,
        # so a Polar Verity Sense / COOSPO / any RR-capable strap is discovered without config.
        # BLE scan + capture can take the whole window; give run_tool headroom over `seconds`.
        code, out, err = run_tool("hrv_strap.py", args, timeout=seconds + 60)
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "hrv_strap.py produced no parseable JSON "
                                   "(is the strap on/worn and in range?)", "raw_output": out,
                                   "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _handle_sleep_process(self, body):
        """POST /api/sleep/process - turn one Polar Verity Sense overnight offline recording into
        a night of HRV + resting HR. No watch involved. Body is the recording JSON the PolarSleep
        Android module produces: {start_time, ppg_hz, acc_hz, ppg:[[ch..]..], acc:[[x,y,z]..]}.
        Runs tools/sleep_stage.py (PPG->R-R via the shared physiologic bounds -> hrv.py) and returns
        its result: {ok, overnight:{overnight_rmssd_ms, resting_hr_bpm, ...}, overall_hrv, windows}.
        The overnight recording is large, so it's written to a temp file and passed by path rather
        than through argv."""
        body = body or {}
        if not body.get("ppg") and not body.get("rr_ms"):
            self._send_json(400, {"ok": False, "error": "no PPG or R-R samples in recording"})
            return
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix="verity_night_", suffix=".json")
            with os.fdopen(fd, "w") as f:
                json.dump(body, f)
            # A full night of PPG can take a while to peak-pick; give it generous headroom.
            code, out, err = run_tool("sleep_stage.py", [tmp], timeout=600)
            try:
                info = json.loads(out.strip()) if out.strip() else None
            except json.JSONDecodeError:
                info = None
            if info is None:
                self._send_json(502, {"ok": False, "error": "sleep_stage.py produced no parseable "
                                      "JSON", "raw_output": out[-2000:], "stderr": err[-2000:]})
                return
            self._send_json(200 if info.get("ok") else 422, info)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    # --- Sleep RECORDING (tools/polar_sleep.py): the desktop twin of the phone's PolarSleep.
    # The band is optical, so HRV needs Polar PMD PPI (no R-R over 0x180D). record/start spawns a
    # DETACHED recorder that streams PPI and flushes each interval to a JSON file (so stopping any
    # time leaves a valid file); record/stop terminates it and analyses the file with sleep_stage;
    # record/status reports whether it's running and the interval count so far. -----------------

    def _handle_sleep_record_start(self, body):
        """POST /api/sleep/record/start - begin a live PMD PPI recording from a Polar band. Body:
        optional {"device": mac-or-name, "minutes": int}. Spawns tools/polar_sleep.py detached and
        remembers the process + output path. Only one recording at a time."""
        global _SLEEP_REC
        if _SLEEP_REC and _SLEEP_REC["proc"].poll() is None:
            self._send_json(409, {"ok": False, "error": "a sleep recording is already running",
                                  "started": _SLEEP_REC["started"]})
            return
        body = body or {}
        out_dir = Path.home() / "SommetBackups" / "sleep"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"verity_ppi_{int(time.time())}.json"
        args = [PYTHON, str(TOOLS_DIR / "polar_sleep.py"), "record", "--out", str(out_path),
                "--minutes", str(int(body.get("minutes", 600)))]
        dev = body.get("device")
        if dev:
            args += ["--device", str(dev)]
        try:
            proc = subprocess.Popen(args, cwd=str(TOOLS_DIR), stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
        except Exception as e:  # noqa: BLE001
            self._send_json(500, {"ok": False, "error": f"could not start recorder: {e}"})
            return
        _SLEEP_REC = {"proc": proc, "out": str(out_path), "started": int(time.time())}
        self._send_json(200, {"ok": True, "started": _SLEEP_REC["started"], "out": str(out_path)})

    @staticmethod
    def _sleep_rec_count(path):
        try:
            with open(path) as f:
                return len(json.load(f).get("rr_ms", []))
        except (OSError, json.JSONDecodeError):
            return 0

    def _handle_sleep_record_status(self, _body):
        """POST /api/sleep/record/status - is a recording running, and how many intervals so far."""
        rec = _SLEEP_REC
        if not rec:
            self._send_json(200, {"ok": True, "recording": False})
            return
        running = rec["proc"].poll() is None
        self._send_json(200, {"ok": True, "recording": running, "started": rec["started"],
                              "intervals": self._sleep_rec_count(rec["out"])})

    def _handle_sleep_record_stop(self, _body):
        """POST /api/sleep/record/stop - stop the recorder (SIGTERM -> the tool finalizes its file),
        then analyse the recording with sleep_stage.py and return the night's HRV result."""
        global _SLEEP_REC
        rec = _SLEEP_REC
        if not rec:
            self._send_json(404, {"ok": False, "error": "no recording to stop"})
            return
        proc = rec["proc"]
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=15)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        out_path = rec["out"]
        _SLEEP_REC = None
        if not os.path.exists(out_path) or self._sleep_rec_count(out_path) < 20:
            self._send_json(422, {"ok": False, "error": "too few PPI intervals recorded - was the "
                                  "band worn with good skin contact? (it warms up ~25 s)",
                                  "intervals": self._sleep_rec_count(out_path)})
            return
        code, out, err = run_tool("sleep_stage.py", [out_path], timeout=600)
        try:
            info = json.loads(out.strip()) if out.strip() else None
        except json.JSONDecodeError:
            info = None
        if info is None:
            self._send_json(502, {"ok": False, "error": "sleep_stage.py produced no parseable JSON",
                                  "raw_output": out[-2000:], "stderr": err[-2000:]})
            return
        info["recording_file"] = out_path
        self._send_json(200 if info.get("ok") else 422, info)

    # --- Training Program (tools/training_plan.py - see its docstring for the whole
    # design: workouts scheduled on calendar dates as date-gated Suunto Apps, the
    # from-scratch replacement for Movescount's own "Training programs") -----------------

    @staticmethod
    def _plan_id(name):
        slug = "".join(c if c.isalnum() else "-" for c in (name or "").lower()).strip("-")
        while "--" in slug:
            slug = slug.replace("--", "-")
        return slug or datetime.now(timezone.utc).strftime("plan-%Y%m%d-%H%M%S")

    def _handle_trainingprogram_list(self):
        """GET /api/trainingprogram - saved plans, newest-edited first. Pure local disk,
        no watch, no network."""
        plans = []
        if PLANS_DIR.is_dir():
            for path in PLANS_DIR.glob("*.json"):
                try:
                    with open(path) as f:
                        plan = json.load(f)
                except (OSError, json.JSONDecodeError):
                    continue  # an unreadable file shouldn't hide every other plan
                plans.append({"id": path.stem, "name": plan.get("name", path.stem),
                              "entries": plan.get("entries", []),
                              "updatedAt": plan.get("updatedAt", "")})
        plans.sort(key=lambda p: p["updatedAt"], reverse=True)
        self._send_json(200, {"ok": True, "plans": plans})

    def _handle_trainingprogram_save(self, body):
        """POST /api/trainingprogram - body {"plan": {name, entries}}. Same name = same
        file, so re-saving an edited plan updates it rather than multiplying copies."""
        plan = body.get("plan") or {}
        if not isinstance(plan.get("entries"), list):
            self._send_json(400, {"ok": False, "error": "plan needs an \"entries\" list"})
            return
        plan_id = self._plan_id(plan.get("name"))
        plan["updatedAt"] = datetime.now(timezone.utc).isoformat()
        PLANS_DIR.mkdir(parents=True, exist_ok=True)
        with open(PLANS_DIR / f"{plan_id}.json", "w") as f:
            json.dump(plan, f, indent=2)
        self._send_json(200, {"ok": True, "id": plan_id})

    def _handle_trainingprogram_delete(self, body):
        plan_id = body.get("id") or ""
        path = PLANS_DIR / f"{plan_id}.json"
        # resolve() guard: an id like "../foo" must never reach outside PLANS_DIR
        if not plan_id or PLANS_DIR.resolve() not in path.resolve().parents:
            self._send_json(400, {"ok": False, "error": "bad plan id"})
            return
        path.unlink(missing_ok=True)
        self._send_json(200, {"ok": True})

    def _handle_trainingprogram_sync_calendar(self, body):
        """POST /api/trainingprogram/sync-calendar. Body: {entries:[{date,mode,workout}], write}.
        Install the plan as native guided workouts in each entry's sport-mode WORKOUT menu,
        rotating by date (upcoming installed, past erased) via tools/training_calendar.py --sync -
        the current design (2026-08-21) that supersedes the date-gated App-Zone install. write:false
        is a real dry-run (compile + diff, no watch write). Same shell-the-tool shape as the
        standalone calendar GUI's own sync handler. An empty list syncs too and only cleans up:
        past dated workouts and this computer's own go, another device's upcoming ones and
        hand-installed ones stay (André, 2026-11-02)."""
        entries = body.get("entries")
        if not isinstance(entries, list):
            self._send_json(400, {"ok": False, "error": 'need an "entries" list'})
            return
        if linked_is_kailash():
            self._send_json(200, {"ok": False, "unsupported": True, "rotation": True,
                                  "dryRun": not _flag(body, "write"),
                                  "error": KAILASH_NO_PLANS})
            return
        # A missing sport mode is filled from the watch itself (training_calendar.fill_default_mode):
        # the app sends "" until it has read the watch's sport modes (P5Q 2026-12-17).
        missing = [i for i, e in enumerate(entries)
                   if not (e.get("date") and e.get("workout"))]
        if missing:
            self._send_json(400, {"ok": False,
                                   "error": f"entries {missing} are missing date/workout"})
            return
        plan = {"name": body.get("name", "Calendar"), "entries": entries}
        auto_start = bool(body.get("autoStart"))
        if use_ble():
            self._sync_calendar_ble(plan, _flag(body, "write"), auto_start)
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(plan, f)
            plan_path = f.name
        try:
            args = [plan_path, "--sync", "--json"]
            if _flag(body, "write"):
                args.append("--write")
            if auto_start:
                # The sport mode each entry names (plain "Running") runs every upcoming workout,
                # each gated on its date, so the Today card's Start -> Running -> the day's steps
                # run by themselves (training_calendar.auto_start_rules). Off = such rules removed.
                args.append("--auto-start")
            code, out, err = run_tool("training_calendar.py", args, timeout=300)
        finally:
            try:
                os.unlink(plan_path)
            except OSError:
                pass
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False,
                                   "error": ("training_calendar produced no JSON: "
                                             + (err or out or "")).strip()[:200],
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if info.get("ok") else 502, info)

    def _sync_calendar_ble(self, plan, write, auto_start):
        """The Bluetooth path of sync-calendar (training-calendar/04): the same
        training_calendar.sync() the cable runs as a subprocess, here in this process on
        ble_bridge.bridge, because the Bluetooth link lives here. Same reads, writes and
        CustomModes read-back/rollback; write=false still reads the watch (the Bluetooth
        daemon's dry-run would block reads too) but sync() itself sends no write. Proven on
        the emulated watch over the phone link (Apps + TrainingProgram byte-exact, 2026-10-20);
        not yet on a real watch over Bluetooth."""
        sys.path.insert(0, str(TOOLS_DIR))
        import training_calendar                             # noqa: PLC0415
        try:
            ble_bridge.bridge.set_dry_run(False)
            result = training_calendar.sync(ble_bridge.bridge, plan, datetime.now().date(),
                                            write, True, auto_start=auto_start)
        except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError, ValueError,
                OSError, SystemExit) as exc:
            self._send_json(502, {"ok": False, "transport": "ble", "error": str(exc)})
            return
        finally:
            try:
                ble_bridge.bridge.set_dry_run(True)
            except Exception:  # noqa: BLE001 - best effort back to the safe default
                pass
        self._send_json(200 if result.get("ok") else 502, {**result, "transport": "ble"})

    def _write_planned_moves_ble(self, plan):
        """The Bluetooth path of a planned-moves WRITE (training-calendar/04): builds the same
        TrainingProgram region as `training_program.py --plan/--clear` and sends it on
        ble_bridge.bridge, then reads it back (training_program.write_and_verify). Returns the
        tool's usual {ok, written, count, ...} dict. plan=None clears the region."""
        sys.path.insert(0, str(TOOLS_DIR))
        import training_program                              # noqa: PLC0415
        try:
            if plan is None:
                flash, layout = training_program.clear_layout()
                info = {"count": 0, "dates": [], "cleared": True}
            else:
                flash, layout, info = training_program.build_plan(
                    *training_program.parse_plan(plan))
            ble_bridge.bridge.set_dry_run(False)
            # A watch with no Today-card area (Traverse, Alpha) gets nothing; a misplaced or
            # too small one is an error (training_program.card_region_problem, Codex #6).
            problem = training_program.card_region_problem(
                training_program.read_memory_map(ble_bridge.bridge), len(layout[0][2]))
            if problem:
                if problem[0] == "absent":
                    # count 0: the page then says nothing is on the time screen and the
                    # workouts are in the WORKOUT menu - exactly the case here.
                    return {"ok": True, "written": False, "noCardRegion": True, "count": 0,
                            "dates": [], "note": problem[1], "transport": "ble"}
                return {"ok": False, "written": False, "transport": "ble",
                        "error": problem[1]}
            # Same as the cable tool: cards the watch already holds are not written again on
            # every connection (training_program.watch_holds, desktop audit 2026-10-29).
            if training_program.watch_holds(ble_bridge.bridge, "TrainingProgram",
                                            layout[0][1], layout[0][2]):
                return {"ok": True, "written": False, "unchanged": True, "transport": "ble",
                        **info, **self._plans_on_ble(plan)}
            error = training_program.write_and_verify(ble_bridge.bridge, flash, layout)
            if error is None:
                info.update(self._plans_on_ble(plan))
        except (ble_bridge.BleBridgeError, RuntimeError, TimeoutError, ValueError,
                KeyError, SystemExit) as exc:
            return {"ok": False, "written": False, "transport": "ble", "error": str(exc)}
        finally:
            try:
                ble_bridge.bridge.set_dry_run(True)
            except Exception:  # noqa: BLE001 - best effort back to the safe default
                pass
        result = {"ok": error is None, "written": True, "transport": "ble", **info}
        if error:
            result["error"] = error
        return result

    def _plans_on_ble(self, plan):
        """After cards are written or found already there over Bluetooth: make sure the
        watch shows them (its "use training program" flag on), as the cable tool's _plans_on
        does. Never fails the card write, only reports. {} when clearing or already on."""
        if plan is None:
            return {}
        import ble_settings                                  # noqa: PLC0415
        model = (ble_bridge.bridge.status().get("device_info") or {}).get("model")
        try:
            res = ble_settings.ensure_plans_source(ble_bridge.bridge, model)
        except Exception as exc:  # noqa: BLE001 - the cards are written; only report
            res = {"ok": False, "changed": False, "error": str(exc)}
        if res.get("changed") or not res.get("ok"):
            return {"plansSourceTurnedOn": bool(res.get("ok")),
                    "plansSourceError": res.get("error")}
        return {}

    def _handle_trainingprogram_planned_moves(self, body):
        """POST /api/trainingprogram/planned-moves. Body: {entries:[{date, mode, workout,
        intensity?}], write}. Writes the plan as NATIVE planned moves - the Movescount-era
        "Today 1/2" card the watch shows in TIME mode -> [Next] (Movescount-era user guide
        §3.39) - into the Ambit3's TrainingProgram region via tools/training_program.py --plan.
        Hardware-confirmed 2026-09-03 (Ambit3 Sport fw 2.4.17) once the header signature
        3C 46 50 5A was written; the reader and display gate are decompiled from the watch's
        MSP430X firmware (assets/Firmware/re-out, git-ignored).

        Without "autoStart" only PLAIN sessions get a card - "run 30 min", one step with
        no target, or no steps at all. A workout with steps is a guided workout and lives in
        its mode's WORKOUT menu only (the sync-calendar endpoint): on Movescount these were two
        separate things made in two
        separate places - a Planned move was "a training session with a set date, activity type,
        duration, and intensity" (Suunto's Training programs tutorial, 2015-02-24), a workout
        was built in the app's Workout planner, and the tutorials note there was no link
        between the two. Writing both for the same session was ours alone, and a trap - real,
        2026-10-05 (André, Couch to 5k W6.1): the watch said "today you have a workout", he
        pressed Start on the card and got the card's own mode - one HR-zone target and the
        50 % / 100 % marks, none of his steps. With no plain session left in the plan the
        region is cleared, so cards from an earlier sync go too. write:false is a real dry-run
        (the tool builds and logs the exact bytes, opens no device).

        WITH "autoStart" (the same flag the sync-calendar call got) every entry gets a card,
        because the card's Start now leads somewhere: the entry's sport mode (plain "Running") runs
        the day's workout by itself (training_calendar.auto_start_rules). The card then only points at
        the workout, so its own HR target must stay out of the way - the firmware always turns
        the mode's HR limits on for a planned move (FUN_00026a36), the band being
        zone%[i]..zone%[i+1] of max HR (FUN_0003ed3e); intensity 0 with header zones
        97/98/99/100 gives rest HR .. 97 % of max, the widest the watch allows. Hardware,
        André's Peak, 2026-10-16: card -> Start -> "Running workout" runs the day's workout by
        itself with the step pop-ups ("Brisk Walk 0'30", "Jog", "Walk 0'30"), the card's own
        50 % / 100 % screens in between; 2026-10-18 the same from plain "Running". A step change
        gives the pop-up and the light; the workout's only beep is its HR-zone alarm (HR outside
        the step's zone), so a step whose zone the HR is already in changes silently. (On 2026-10-14 the
        pop-ups were empty and every step lasted a second: the date gate had left the step
        natives' references one slot too low - iamrule_code.native_ref_sites, fixed 2026-10-15.
        Only the fixed guidance display, sport-mode display type 15, stays WORKOUT-menu only.)

        Per entry: name = the workout's name (the card shows it; 23 bytes), duration = the sum
        of its time steps (repeat blocks expanded; rounded up to whole minutes), distance = the
        sum of its distance steps (metres), intensity = entry.intensity or derived from the
        workout's targets (the watch's 0-based level, 0 Easy .. 4 Maximal), activityId = the watch's own ActivityID for the entry's
        sport-mode NAME (one custom_modes.py --json read, so user-named modes like "Running
        Couch25k -W1" resolve correctly), falling back to workout.activityId, then 3 (Running).
        The response says which activityIds were resolved from the watch and which fell back.
        An empty list (a sync of an empty plan) clears the cards, as a plan with no plain
        session does."""
        entries = body.get("entries")
        if not isinstance(entries, list):
            self._send_json(400, {"ok": False, "error": 'need an "entries" list'})
            return
        if linked_is_kailash():
            self._send_json(200, {"ok": False, "unsupported": True, "rotation": True,
                                  "dryRun": not _flag(body, "write"),
                                  "error": KAILASH_NO_PLANS})
            return
        # No sport mode (the app hasn't read the watch's modes yet): the card's sport then
        # comes from the workout, else Running (3), below - not a reason to refuse.
        missing = [i for i, e in enumerate(entries)
                   if not (e.get("date") and isinstance(e.get("workout"), dict))]
        if missing:
            self._send_json(400, {"ok": False,
                                   "error": f"entries {missing} are missing date/workout"})
            return
        if len(entries) > 60:
            self._send_json(400, {"ok": False,
                                   "error": "the watch stores at most 60 planned moves"})
            return

        # Mode name -> the watch's ActivityID. Best effort: a watch that isn't connected (or a
        # dry-run on a desk with no watch) still gets a plan, from the workout/default ids.
        mode_activity = {}
        activity_source = "default"
        if use_ble():
            # Same read as custom_modes.py --json, on the Bluetooth link (training-calendar/04).
            sys.path.insert(0, str(TOOLS_DIR))
            import custom_modes                              # noqa: PLC0415
            from write_nav import read_flash                 # noqa: PLC0415
            try:
                ble_bridge.bridge.set_dry_run(False)
                data = read_flash(ble_bridge.bridge, custom_modes.CUSTOM_MODES_BASE,
                                  custom_modes.CUSTOM_MODES_SIZE, label="CustomModes")
                info = custom_modes.to_json(custom_modes.decode(data))
            except Exception:  # noqa: BLE001 - best effort, as the cable read below
                info = None
            finally:
                try:
                    ble_bridge.bridge.set_dry_run(True)
                except Exception:  # noqa: BLE001
                    pass
        else:
            code, out, err = run_tool("custom_modes.py", ["--json"], timeout=120)
            info = self._parse_last_json_line(out) if code == 0 else None
        # custom_modes.to_json names the list "exerciseModes" (it never had "modes": until
        # 2026-10-20 this lookup always fell back to the default ids).
        modes = (info.get("exerciseModes") or info.get("modes")) if isinstance(info, dict) else None
        watch_modes = []
        if isinstance(modes, list):
            for m in modes:
                if m.get("name") and m.get("activityId") is not None:
                    mode_activity[str(m["name"]).strip().lower()] = int(m["activityId"])
                    watch_modes.append((str(m["name"]).strip(), int(m["activityId"])))
            if mode_activity:
                activity_source = "watch"

        sys.path.insert(0, str(TOOLS_DIR))
        import workout as W  # noqa: E402  (tools/workout.py: expand_steps)

        auto_start = bool(body.get("autoStart"))
        items, resolution, guided, deferred = [], [], [], []
        for e in entries:
            wk = e["workout"]
            try:
                steps = W.expand_steps(wk) if wk.get("steps") else []
            except (KeyError, ValueError, NotImplementedError, IndexError) as exc:
                self._send_json(400, {"ok": False,
                                       "error": f"entry {e.get('date')}: bad workout steps ({exc})"})
                return
            if not auto_start and (len(steps) > 1 or any(
                    str((s.get("target") or {}).get("targetName") or "none") not in ("none", "")
                    for s in steps)):
                guided.append(e["date"])   # has steps: WORKOUT menu only, no card
                continue
            seconds = sum(int(s["duration"]["value"]) for s in steps
                          if s.get("duration", {}).get("durationName") == "time")
            metres = sum(int(s["duration"]["value"]) for s in steps
                         if s.get("duration", {}).get("durationName") == "distance")
            mode_name = str(e.get("mode") or "").strip().lower()
            if not mode_name and not watch_modes:
                # No sport named and the watch's modes could not be read: the calendar sync
                # may put this workout on another sport than its own, so no card is guessed
                # (Codex round 2, #18). The next sync with the modes read makes it.
                deferred.append(e["date"])
                continue
            if not mode_name and watch_modes:
                # No sport named: the same default the calendar sync gives the workout itself
                # (training_calendar.pick_default_mode), so the card and the rule agree (#18).
                import training_calendar  # noqa: PLC0415
                try:
                    wanted = int(wk["activityId"]) if wk.get("activityId") is not None else None
                except (TypeError, ValueError):
                    wanted = None
                mode_name = (training_calendar.pick_default_mode(watch_modes, wanted) or "").lower()
            if mode_name in mode_activity:
                activity_id, how = mode_activity[mode_name], "watch"
            elif wk.get("activityId") is not None:
                activity_id, how = int(wk["activityId"]), "workout"
            elif mode_name in PLANNED_MOVE_ACTIVITY_BY_MODE_NAME:
                activity_id, how = PLANNED_MOVE_ACTIVITY_BY_MODE_NAME[mode_name], "table"
            else:
                activity_id, how = 3, "default"
            # Intensity, André's rule 2026-09-04: derived from the workout's targets unless the
            # entry sets it. Work steps (interval/active/work) with an HR or power target ->
            # hard; any other target (pace/speed/cadence) on a work step -> moderate; no targets
            # at all -> easy if the workout is only warmup/recovery/cooldown-type steps, else
            # moderate. The byte is the watch's 0-based level (training_program.INTENSITY_LEVELS:
            # 0 Easy .. 4 Maximal). This used to send 2/3/4 for easy/moderate/hard, one scale
            # too high twice over - real, 2026-10-05 (André: "now my watch has all workouts on
            # 'maximal'"): every HR-targeted run went out as 4.
            if auto_start:
                intensity = 0   # Easy: with zones 97/98/99/100 the widest band (see above)
            elif e.get("intensity") is not None:
                intensity = max(0, min(4, int(e["intensity"])))
            else:
                easy_types = {"warmup", "cooldown", "recovery", "rest"}
                work_targets = [str((s.get("target") or {}).get("targetName") or "none")
                                for s in steps
                                if str((s.get("type") or {}).get("typeName")) not in easy_types]
                if any(t in ("hr", "power") for t in work_targets):
                    intensity = 2   # Hard
                elif work_targets:
                    intensity = 1   # Moderate
                else:
                    intensity = 0   # Easy
            items.append({
                "date": e["date"],
                "activityId": activity_id,
                "durationMinutes": -(-seconds // 60) if seconds else 0,
                "distance": metres,
                "intensity": intensity,
                "name": str(wk.get("name") or e.get("mode") or "Move"),
            })
            resolution.append({"date": e["date"], "mode": e.get("mode") or "", "activityId": activity_id,
                               "activityIdFrom": how})

        if deferred:
            # A card waits for the sport modes. A write replaces the whole list, so sending the
            # others would erase the card already there for this one: nothing is written.
            self._send_json(200, {"ok": True, "written": False, "count": 0, "dates": [],
                                  "items": [], "guided": guided, "cardDeferred": deferred})
            return
        # A preview opens no watch at all, so only a real write takes the Bluetooth path.
        ble_write = _flag(body, "write") and use_ble()
        if ble_write:
            plan = None
            if items:
                plan = {"items": items}
                if auto_start:
                    plan["hrZones"] = [97, 98, 99, 100]
            result = self._write_planned_moves_ble(plan)
            out = err = ""
        elif items:
            plan = {"items": items}
            if auto_start:
                plan["hrZones"] = [97, 98, 99, 100]
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                json.dump(plan, f)
                plan_path = f.name
            try:
                args = ["--plan", plan_path, "--json"]
                if _flag(body, "write"):
                    args.append("--write")
                code, out, err = run_tool("training_program.py", args, timeout=180)
            finally:
                try:
                    os.unlink(plan_path)
                except OSError:
                    pass
        else:
            args = ["--clear", "--json"] + (["--write"] if _flag(body, "write") else [])
            code, out, err = run_tool("training_program.py", args, timeout=180)
        if not ble_write:
            result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False,
                                   "error": ("training_program.py produced no JSON: "
                                             + (err or out or "")).strip()[:200],
                                   "raw_output": out, "stderr": err})
            return
        result["items"] = items
        result["guided"] = guided
        result["autoStart"] = auto_start
        result["activityIdSource"] = activity_source
        result["resolution"] = resolution
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_trainingprogram_install(self, body):
        """POST /api/trainingprogram/install. Body: {"plan": {...}, "mode": int,
        "display": int, "field": int, "confirm": bool}.

        confirm:false compiles only (live community compiler - internet, no watch) and
        returns the real packing: which dates land in which app and each compiled size.
        That IS the honest dry-run here: compilation is the step that can fail on content
        (workout too long for one app slot), and it touches no flash.

        confirm:true compiles then installs each app in sequence onto the SAME
        mode/display/field via workout_install.py - the row then cycles through the
        program's apps the same way SuuntoLink's own multi-shortcut rows work (Finding 44).
        Every hardware-proven fix in that tool (used-extent hash, no 0x0b04, Type/Shortcut
        invariant, single IAMRULE magic) applies unchanged. Stops at the first failed
        install and reports how far it got - the watch is left with N valid installed apps,
        not half of one."""
        plan = body.get("plan") or {}
        mode, display, field = body.get("mode"), body.get("display"), body.get("field")
        confirm = _flag(body, "confirm")
        if not isinstance(plan.get("entries"), list) or not plan["entries"]:
            self._send_json(400, {"ok": False, "error": "plan has no entries"})
            return
        if confirm and (mode is None or display is None or field is None):
            self._send_json(400, {"ok": False, "error": "missing \"mode\", \"display\", "
                                   "or \"field\""})
            return

        out_dir = Path(tempfile.mkdtemp(prefix="sommet-plan-"))
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(plan, f)
            plan_path = f.name
        try:
            # Compiles go to the live community compiler - one HTTP round-trip per app plus
            # the packing back-off's retries, so give it longer than run_tool's default.
            code, out, err = run_tool(
                "training_plan.py",
                [plan_path, "--compile", "--out-dir", str(out_dir), "--json"], timeout=600)
            info = self._parse_last_json_line(out)
            if info is None or not info.get("ok"):
                self._send_json(502, {"ok": False, "error": (info or {}).get(
                    "error", "training_plan.py produced no parseable JSON"),
                    "raw_output": out, "stderr": err})
                return
            apps = info["apps"]
            if not confirm:
                self._send_json(200, {"ok": True, "dryRun": True, "apps": apps})
                return

            installed = []
            for app in apps:
                code, out, err = run_tool(
                    "workout_install.py",
                    [app["path"], "--mode", str(mode), "--display", str(display),
                     "--field", str(field), "--json", "--write"])
                result = self._parse_last_json_line(out)
                if result is None or not result.get("ok"):
                    self._send_json(502, {
                        "ok": False, "installed": installed, "failedApp": app["name"],
                        "error": (result or {}).get("error",
                                                     "workout_install.py gave no JSON"),
                        "raw_output": out, "stderr": err})
                    return
                installed.append({"name": app["name"], "dates": app["dates"],
                                  "binaryLength": app["binaryLength"]})
            self._send_json(200, {"ok": True, "installed": installed})
        finally:
            Path(plan_path).unlink(missing_ok=True)
            for p in out_dir.glob("*.json"):
                p.unlink(missing_ok=True)
            out_dir.rmdir()

    # --- GPS Track Pod (2026-08-12, "just blind, as experimental") - see
    # tools/gps_track_pod.py's own module docstring for why this whole feature is marked
    # experimental and read-only: nobody on this project owns the hardware, so none of it
    # has ever been checked against a real device. WATCH_LOCK still applies (via run_tool())
    # even though this is a different physical device from "the watch" everywhere else -
    # no reason two USB operations should ever run concurrently through this backend. ---

    def _handle_gpstrackpod_status(self):
        """GET /api/gpstrackpod/status - device info + status, or a clean "not connected"
        rather than a stack trace if nothing is plugged in."""
        code, out, err = run_tool("gps_track_pod.py", ["--status", "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False,
                                   "error": "gps_track_pod.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200, result)

    def _handle_gpstrackpod_tracks(self):
        """GET /api/gpstrackpod/tracks - every track currently on the device."""
        code, out, err = run_tool("gps_track_pod.py", ["--list", "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False,
                                   "error": "gps_track_pod.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200, result)

    def _handle_gpstrackpod_retrieve(self, body):
        """POST /api/gpstrackpod/retrieve. Body: {"index": int} (-1 for every track).
        Writes GPX file(s) into GPSTRACKPOD_DIR and returns their paths - same
        write-to-a-real-folder-in-the-user's-home shape as backups/plans elsewhere."""
        index = body.get("index")
        if not isinstance(index, int):
            self._send_json(400, {"ok": False, "error": "missing \"index\" (int, -1 for all)"})
            return
        GPSTRACKPOD_DIR.mkdir(parents=True, exist_ok=True)
        code, out, err = run_tool(
            "gps_track_pod.py",
            ["--retrieve", str(index), "--out-dir", str(GPSTRACKPOD_DIR), "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False,
                                   "error": "gps_track_pod.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_gpstrackpod_logs(self):
        """POST /api/gpstrackpod/logs - the "Send logs" button. Runs a real diagnostic
        session (status, tracks, the device's own internal log if it offers one) through
        gpspod's own raw-USB-packet recorder and writes the result into GPSTRACKPOD_DIR.
        Nothing is sent anywhere automatically - this only writes a local file for the user
        to attach by hand, same shape as LogService::reportProblem() elsewhere in this app."""
        GPSTRACKPOD_DIR.mkdir(parents=True, exist_ok=True)
        log_path = GPSTRACKPOD_DIR / time.strftime("gpstrackpod-log-%Y%m%d-%H%M%S.json.gz")
        code, out, err = run_tool(
            "gps_track_pod.py", ["--send-logs", str(log_path), "--json"], timeout=300)
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False,
                                   "error": "gps_track_pod.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    # Suunto T6 + legacy merge (2026-08-14, "implement Suunto t6 ... only as experimental").
    # Same thin pass-through shape as the gpstrackpod handlers above: run the tool with --json,
    # forward its final JSON line. See tools/suunto_t6.py / tools/legacy_merge.py docstrings for
    # why this whole corner is built blind (nobody on this project owns a T6).

    def _handle_suuntot6_status(self):
        """GET /api/suuntot6/status - device info, or a clean "not present"."""
        code, out, err = run_tool("suunto_t6.py", ["--status", "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "suunto_t6.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200, result)

    def _handle_suuntot6_logs(self):
        """GET /api/suuntot6/logs - training logs on the device."""
        code, out, err = run_tool("suunto_t6.py", ["--list", "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "suunto_t6.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_suuntot6_retrieve(self, body):
        """POST /api/suuntot6/retrieve. Body: {"index": int, "format": "fit"|"xml"}. Writes the
        export (+ a JSON sample sidecar, for the merge) into SUUNTOT6_DIR."""
        index = body.get("index")
        fmt = body.get("format", "fit")
        if not isinstance(index, int):
            self._send_json(400, {"ok": False, "error": "missing \"index\" (int)"})
            return
        if fmt not in ("fit", "xml"):
            self._send_json(400, {"ok": False, "error": "format must be \"fit\" or \"xml\""})
            return
        SUUNTOT6_DIR.mkdir(parents=True, exist_ok=True)
        out_path = SUUNTOT6_DIR / f"suunto_t6_{index}.{fmt}"
        args = ["--retrieve", str(index), "--out", str(out_path), "--format", fmt, "--json"]
        if fmt == "fit":
            args += ["--samples-out", str(SUUNTOT6_DIR / f"suunto_t6_{index}.json")]
        code, out, err = run_tool("suunto_t6.py", args)
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "suunto_t6.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    # ── Suunto X6HR (experimental legacy wristop, serial/IR - see tools/suunto_x6hr.py) ──

    def _handle_suuntox6hr_status(self):
        """GET /api/suuntox6hr/status - serial number + units, or a clean "not present"."""
        code, out, err = run_tool("suunto_x6hr.py", ["--status", "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "suunto_x6hr.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200, result)

    def _handle_suuntox6hr_logs(self):
        """GET /api/suuntox6hr/logs - chrono + hiking logs on the device."""
        code, out, err = run_tool("suunto_x6hr.py", ["--list", "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "suunto_x6hr.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_suuntox6hr_retrieve(self, body):
        """POST /api/suuntox6hr/retrieve. Body: {"index": int, "format": "gpx"|"csv"|"json"}.
        Writes the export + a JSON sample sidecar (for the merge) into SUUNTOX6HR_DIR - the same
        sidecar shape suunto_t6.py emits, so legacy_merge consumes it identically."""
        index = body.get("index")
        fmt = body.get("format", "gpx")
        if not isinstance(index, int):
            self._send_json(400, {"ok": False, "error": "missing \"index\" (int)"})
            return
        if fmt not in ("gpx", "csv", "json"):
            self._send_json(400, {"ok": False, "error": "format must be gpx, csv or json"})
            return
        SUUNTOX6HR_DIR.mkdir(parents=True, exist_ok=True)
        out_path = SUUNTOX6HR_DIR / f"suunto_x6hr_{index}.{fmt}"
        args = ["--retrieve", str(index), "--out", str(out_path), "--format", fmt, "--json",
                "--samples-out", str(SUUNTOX6HR_DIR / f"suunto_x6hr_{index}.json")]
        code, out, err = run_tool("suunto_x6hr.py", args)
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "suunto_x6hr.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_legacywatch_status(self):
        """GET /api/legacywatch/status - detect whichever legacy Suunto wristop is connected:
        the T6 first (it announces its FTDI USB cable), then the X6HR (probed on a plain serial
        port). Returns {ok, device: "t6"|"x6hr", status} so one page can auto-detect and then
        pull that device's own logs. Neither present -> {ok:false, device:null}."""
        for device, script in (("t6", "suunto_t6.py"), ("x6hr", "suunto_x6hr.py")):
            code, out, err = run_tool(script, ["--status", "--json"])
            st = self._parse_last_json_line(out)
            if st and st.get("ok"):
                self._send_json(200, {"ok": True, "device": device, "status": st})
                return
        self._send_json(200, {"ok": False, "device": None,
                              "error": "No Suunto T6 or X6HR detected. Connect it with its "
                                       "PC-interface cable (T6: FTDI USB cradle; X6HR: the "
                                       "serial/IR pod via a USB-serial adapter)."})

    def _handle_legacymerge_sources(self):
        """GET /api/legacymerge/sources - the GPS Track Pod tracks (GPSTRACKPOD_DIR/*.gpx) and
        T6 exports (SUUNTOT6_DIR/*.json) already on disk, for the merge picker."""
        def _listing(directory, pattern):
            if not directory.exists():
                return []
            return [{"name": p.name, "path": str(p)}
                    for p in sorted(directory.glob(pattern), reverse=True)]
        # "t6" is really "any legacy wristop sidecar" - the X6HR emits the same {points} shape,
        # so its exports merge with a Pod track through the identical path.
        self._send_json(200, {"ok": True,
                              "pod": _listing(GPSTRACKPOD_DIR, "*.gpx"),
                              "t6": _listing(SUUNTOT6_DIR, "*.json")
                                    + _listing(SUUNTOX6HR_DIR, "*.json")})

    def _handle_legacymerge_devices(self):
        """GET /api/legacymerge/devices - what's plugged in RIGHT NOW, for the device-first
        merge. Someone with both a T6 and a GPS Track Pod plugs them at the same time (they
        use different USB transports, so they don't conflict); this reads both live so they
        can pick a T6 log and a Pod track directly instead of exporting to files first."""
        _, t6_out, _ = run_tool("suunto_t6.py", ["--status", "--json"])
        t6_status = self._parse_last_json_line(t6_out) or {}
        t6_present = bool(t6_status.get("present"))
        t6_logs = []
        if t6_present:
            _, out, _ = run_tool("suunto_t6.py", ["--list", "--json"])
            t6_logs = (self._parse_last_json_line(out) or {}).get("logs", [])

        _, pod_out, _ = run_tool("gps_track_pod.py", ["--status", "--json"])
        pod_status = self._parse_last_json_line(pod_out) or {}
        pod_present = bool(pod_status.get("ok"))
        pod_tracks = []
        if pod_present:
            _, out, _ = run_tool("gps_track_pod.py", ["--list", "--json"])
            pod_tracks = (self._parse_last_json_line(out) or {}).get("tracks", [])

        self._send_json(200, {"ok": True,
                              "t6": {"present": t6_present, "logs": t6_logs},
                              "pod": {"present": pod_present, "tracks": pod_tracks}})

    def _handle_legacymerge_live(self, body):
        """POST /api/legacymerge/live. Body: {"t6_index": int, "pod_index": int,
        "format": "gpx"|"fit"}. Retrieves the chosen T6 log and Pod track live off both
        devices, then merges them in one action - the device-first path (André, 2026-08-15:
        "if the gps pod is connected, just read and select directly the activity we want to
        merge"). Written into LEGACYMERGE_DIR."""
        t6_index = body.get("t6_index")
        pod_index = body.get("pod_index")
        fmt = body.get("format", "gpx")
        if not isinstance(t6_index, int) or not isinstance(pod_index, int):
            self._send_json(400, {"ok": False,
                                   "error": "need integer \"t6_index\" and \"pod_index\""})
            return
        if fmt not in ("gpx", "fit"):
            self._send_json(400, {"ok": False, "error": "format must be \"gpx\" or \"fit\""})
            return
        SUUNTOT6_DIR.mkdir(parents=True, exist_ok=True)
        GPSTRACKPOD_DIR.mkdir(parents=True, exist_ok=True)
        LEGACYMERGE_DIR.mkdir(parents=True, exist_ok=True)

        # 1) T6 log -> a JSON sample sidecar the merge reads.
        t6_json = SUUNTOT6_DIR / f"suunto_t6_{t6_index}.json"
        _, out, err = run_tool("suunto_t6.py", [
            "--retrieve", str(t6_index), "--out", str(SUUNTOT6_DIR / f"suunto_t6_{t6_index}.fit"),
            "--format", "fit", "--samples-out", str(t6_json), "--json"])
        r = self._parse_last_json_line(out)
        if r is None or not r.get("ok"):
            self._send_json(502, {"ok": False, "error": "reading the T6 log failed",
                                   "detail": r, "stderr": err})
            return

        # 2) Pod track -> GPX.
        pod_gpx = GPSTRACKPOD_DIR / f"gpstrackpod_{pod_index}.gpx"
        _, out, err = run_tool("gps_track_pod.py", [
            "--retrieve", str(pod_index), "--out", str(pod_gpx), "--json"])
        r = self._parse_last_json_line(out)
        if r is None or not r.get("ok"):
            self._send_json(502, {"ok": False, "error": "reading the GPS Track Pod failed",
                                   "detail": r, "stderr": err})
            return

        # 3) Merge the two.
        out_path = LEGACYMERGE_DIR / f"suunto_t6_{t6_index}+pod_{pod_index}.{fmt}"
        _, out, err = run_tool("legacy_merge.py", [
            "--pod-gpx", str(pod_gpx), "--t6-json", str(t6_json),
            "--out", str(out_path), "--format", fmt, "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "legacy_merge.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_legacymerge_run(self, body):
        """POST /api/legacymerge/run. Body: {"pod_gpx": path, "t6_json": path,
        "format": "gpx"|"fit"}. Aligns the two on time (auto-align default) and writes a merged
        GPS+HR activity into LEGACYMERGE_DIR."""
        pod_gpx = body.get("pod_gpx")
        t6_json = body.get("t6_json")
        fmt = body.get("format", "gpx")
        if not pod_gpx or not t6_json:
            self._send_json(400, {"ok": False, "error": "need \"pod_gpx\" and \"t6_json\""})
            return
        if fmt not in ("gpx", "fit"):
            self._send_json(400, {"ok": False, "error": "format must be \"gpx\" or \"fit\""})
            return
        LEGACYMERGE_DIR.mkdir(parents=True, exist_ok=True)
        out_path = LEGACYMERGE_DIR / (Path(t6_json).stem + f"-merged.{fmt}")
        code, out, err = run_tool("legacy_merge.py", [
            "--pod-gpx", str(pod_gpx), "--t6-json", str(t6_json),
            "--out", str(out_path), "--format", fmt, "--json"])
        result = self._parse_last_json_line(out)
        if result is None:
            self._send_json(502, {"ok": False, "error": "legacy_merge.py produced no JSON",
                                   "raw_output": out, "stderr": err})
            return
        self._send_json(200 if result.get("ok") else 502, result)

    def _handle_firmware_download(self, body=None):
        """POST /api/firmware/download - downloads the official firmware image and returns
        its local path, which the Firmware page then hands to /api/firmware/flash. With no
        body it reads the connected (healthy) watch; for recovering a watch already stuck in
        the bootloader - which reports model "BSL" and can't identify itself - pass
        {"model": codename, "hw": hw_version} (from the watch registry) so the right image is
        fetched anyway. The image is a real SFI2ST firmware container, flashed by
        firmware_write.py - see FIRMWARE_FLASHER_DESIGN.md."""
        body = body or {}
        FIRMWARE_DIR.mkdir(parents=True, exist_ok=True)
        base = ["--json"]
        if body.get("model") and body.get("hw"):
            base += ["--model", body["model"], "--hw", body["hw"]]
        code, out, err = run_tool("firmware_check.py", base)
        if code != 0:
            self._send_json(502, {"ok": False, "raw_output": out, "stderr": err})
            return
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "firmware_check.py --json produced "
                                   "no parseable JSON", "raw_output": out})
            return

        version = info.get("latest_firmware_version") or "unknown"
        hw = info.get("hw_version") or "unknown"
        dest = FIRMWARE_DIR / f"{info.get('model', 'watch')}-fw_{version}-{hw}.bin"
        code, out, err = run_tool("firmware_check.py", base + ["--download", str(dest)])
        ok = code == 0 and dest.exists()
        self._send_json(200 if ok else 502, {
            "ok": ok, "path": str(dest) if ok else None,
            "size_bytes": dest.stat().st_size if ok else None,
            "raw_output": out, "stderr": err, **info})

    def _handle_firmware_known(self):
        """GET /api/firmware/known - the watches we've recorded (tools/watch_registry.py),
        for the recovery picker: a watch stuck in BSL can't name itself, so the user chooses
        which previously-connected watch to restore. See FIRMWARE_FLASHER_DESIGN.md."""
        code, out, err = run_tool("watch_registry.py", ["--json"])
        info = self._parse_last_json_line(out)
        if info is None:
            self._send_json(502, {"ok": False, "error": "watch_registry.py --json produced "
                                   "no parseable JSON", "raw_output": out, "stderr": err})
            return
        self._send_json(200, info)

    @staticmethod
    def _suuntolink_guard():
        sys.path.insert(0, str(TOOLS_DIR))
        import suuntolink_guard
        return suuntolink_guard

    def _handle_suuntolink_status(self):
        """GET /api/suuntolink/status - is Suunto's own desktop app installed / running / set to
        auto-launch? It grabs the watch's USB (and relaunches itself mid-flash on a Mac), so the
        app warns on open and the Firmware page always warns (André, 2026-09-28)."""
        self._send_json(200, self._suuntolink_guard().status())

    def _handle_suuntolink_quit(self):
        """POST /api/suuntolink/quit - close SuuntoLink (politely, then by force)."""
        g = self._suuntolink_guard()
        r = g.quit_app()
        r.update(g.status())
        self._send_json(200, r)

    def _stream_firmware_flash(self, body):
        """POST /api/firmware/flash - runs the REAL flasher and streams its --json progress
        as newline-delimited JSON (one event per line) so the Firmware page shows live
        progress across the ~10-minute flash. Body: {"file": path, "expect_model": codename}.
        Holds WATCH_LOCK for the whole flash (only one process can own the USB). This is the
        one irreversible write; the flasher itself carries the safety guards (model/battery
        checks, abort-before-commit, watchdog+restart) - see firmware_write.py."""
        file = (body or {}).get("file")
        model = (body or {}).get("expect_model")
        if not file or not model:
            self._send_json(400, {"error": "file and expect_model are required"})
            return
        if not Path(file).is_file():
            self._send_json(404, {"error": f"firmware file not found: {file}"})
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        # Invoke exactly the way run_tool() does. In the frozen download PYTHON is this
        # helper's own executable and cannot run a .py file: without the "--tool" sentinel
        # frozen_entry.main() falls through to `import server; server.main()` and boots a
        # SECOND backend instead of the flasher, so the stream stays empty and the watch is
        # never touched. Only reproducible in the packaged build - a source checkout has a
        # real interpreter here, which is why this survived to v0.2.2.
        tool = str(TOOLS_DIR / "firmware_write.py")
        args = ([PYTHON, "--tool", tool] if FROZEN else [PYTHON, tool])
        args += [file, "--expect-model", model, "--commit", "--json"]
        # Two same-model watches: flash exactly the pinned one, and abort if another opens.
        if SELECTED_SERIAL:
            args += ["--expect-serial", SELECTED_SERIAL]
        env = os.environ.copy()
        if SELECTED_PRODUCT_ID is not None:
            env["AMBIT_PRODUCT_ID"] = hex(SELECTED_PRODUCT_ID)
        else:
            env.pop("AMBIT_PRODUCT_ID", None)
        if SELECTED_SERIAL:
            env["AMBIT_SERIAL"] = SELECTED_SERIAL
        else:
            env.pop("AMBIT_SERIAL", None)
        events = 0
        noise = []
        # SuuntoLink must not touch the USB during the flash: on a Mac its launch agents restart
        # it the moment the watch re-enumerates into its bootloader, and that seized the USB and
        # killed a real flash at 23.7% (old issue #14). Close it now, and keep closing it for as
        # long as the flash runs; every closure is reported in the progress stream.
        write_lock = threading.Lock()

        def emit(obj):
            with write_lock:
                try:
                    self.wfile.write((json.dumps(obj) + "\n").encode("utf-8"))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass

        guard = self._suuntolink_guard()
        if guard.status()["running"]:
            r = guard.quit_app()
            emit({"phase": "suuntolink",
                  "message": "SuuntoLink was running and has been closed for the flash"
                             + (" - but it is STILL running; quit it before continuing" if r["stillRunning"] else ""),
                  "stillRunning": r["stillRunning"]})
        watchdog = guard.Watchdog(on_event=emit)
        watchdog.start()
        with WATCH_LOCK:
            proc = subprocess.Popen(args, cwd=TOOLS_DIR, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)
            try:
                for line in proc.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    try:  # forward only real JSON events; keep the tools' own log lines
                        json.loads(line)
                    except json.JSONDecodeError:
                        noise.append(line)      # keep a bounded tail for diagnosis
                        del noise[:-40]
                        continue
                    events += 1
                    try:
                        with write_lock:
                            self.wfile.write((line + "\n").encode("utf-8"))
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        proc.kill()
                        break
                proc.wait()
            finally:
                watchdog.stop()
                if proc.poll() is None:
                    proc.kill()

        # A 200 carrying an empty stream is indistinguishable from success to the client,
        # which is exactly how the bug above stayed invisible. If the flasher emitted no
        # events, or exited nonzero, report it in-band as a phase the page understands.
        if events == 0 or proc.returncode not in (0, None):
            detail = "\n".join(noise[-20:])
            try:
                self.wfile.write((json.dumps({
                    "phase": "error",
                    "message": f"the flasher produced no progress (exit {proc.returncode})",
                    "detail": detail,
                }) + "\n").encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _handle_backup_create(self, body=None):
        """Read-only against the watch (`nav` never writes), safe to call any time - the
        only actual disk write is the two .bin files themselves, not the watch.

        Body may carry an optional "dir" - the folder to write the backup into instead of the
        default ~/SommetBackups (André, 2026-08-16: "save to a folder... your favourite cloud
        folder, so it can be synced"). Pointing it at a Dropbox/OneDrive/Drive sync folder is how
        the app does keyless cloud backup now, no OAuth."""
        body = body or {}
        target = BACKUP_DIR
        if body.get("dir"):
            target = Path(os.path.expanduser(str(body["dir"]))).resolve()
        target.mkdir(parents=True, exist_ok=True)
        label = time.strftime("%Y%m%d-%H%M%S")
        prefix = str(target / label)

        # Which watch this backup came off, written alongside it (André, 2026-08-27: "I see
        # various backups, be sure that they are not from other device"). Nothing recorded it
        # before, so an Ambit3's nav regions and a Kailash's archive sat in one undifferentiated
        # list - and Restore would happily push either at whatever happened to be plugged in.
        # Serial is the genuinely unique key (device_key()'s own comment says so); model is
        # what the UI shows. Best-effort: a backup must not fail because identity didn't answer.
        dev_model = dev_serial = ""
        di = None
        try:
            di_code, di_out, di_err = run_tool("device_info.py", ["--json"])
            di = self._parse_last_json_line(di_out)
            # device_info.py's own JSON carries no "ok" key - /api/device adds that wrapper
            # itself. Gate on the identity actually being there instead (caught 2026-08-27:
            # checking .get("ok") here silently stamped nothing at all).
            if di and (di.get("serial") or di.get("model")):
                dev_model = str(di.get("model") or "")
                dev_serial = str(di.get("serial") or "")
                Path(f"{prefix}-device.json").write_text(json.dumps({
                    "model": dev_model, "serial": dev_serial,
                    "fw_version": di.get("fw_version"), "hw_version": di.get("hw_version"),
                }, indent=2))
        except Exception:  # noqa: BLE001 - identity is a label, never a reason to lose a backup
            pass
        # A copy source lives in a backup now (André, 2026-09-12: "Add settings to Backups" +
        # "everything available"). Capture the same sync snapshot /api/sync/snapshot reads -
        # settings + POIs + routes + sport modes, exactly the shape a sync slot holds - and
        # write it as -sync.json so the Copy page can load this backup as its SOURCE without
        # the source watch replugged. Best-effort: only when a watch answered identity, and
        # never a reason to lose the backup (a read that fails is just an absent category).
        # Skipped on legacy Ambit1/2: their settings/nav live in a different region the SBEM
        # readers here don't speak (that family has its own -legacy-settings.json below), so
        # the calls would only cost failed USB round-trips.
        has_settings = False
        if (dev_serial or dev_model) and not selected_is_legacy():
            try:
                snap = self._sync_capture(
                    {"model": dev_model, "serial": dev_serial,
                     "displayName": _sync_display_name(dev_model),
                     "fw_version": (di or {}).get("fw_version")},
                    self.SYNC_ALL_CATEGORIES)
                if any(c.get("supported") for c in snap["categories"].values()):
                    Path(f"{prefix}-sync.json").write_text(json.dumps(snap, indent=2))
                    has_settings = True
            except Exception:  # noqa: BLE001 - a copy source is a bonus, never a backup failure
                pass
        # Skipped entirely on a Kailash - see the branch below for what its regions actually
        # contain. This is a ~250 KB flash read over USB that comes back blank on that watch,
        # so it costs real seconds to produce three useless files.
        is_kailash = selected_is_kailash()
        # Ambit1/2 skip it for the same reason, one family earlier: their routes and POIs are
        # real, they just live in the legacy PMEM waypoint region rather than the SBEM object
        # model write_nav.py speaks (André, 2026-08-27: "the ambit 1 has routes... it is just
        # legacy not sbem.. same for ambit 2"). `nav --save` against one is a 502, not a backup.
        is_legacy = selected_is_legacy()
        if is_kailash or is_legacy:
            code, out, err = 0, "", ""
            routes_ok = False
        else:
            code, out, err = run_tool("write_nav.py", ["nav", "--save", prefix])
            routes_ok = code == 0 and Path(f"{prefix}-routes.bin").exists()
        # Ember rides along in the same backup (André, 2026-08-26: "afaik there is zero GUI
        # service to backup it somewhere" - this closes that gap the same keyless way, no new
        # mechanism). Best-effort and silent if Ember was never used (no log.json yet).
        #
        # Independent of the watch call above on purpose: someone using Ember without a
        # connected/supported watch (a Garmin owner, or no watch at all) must still get a
        # successful backup, not a 502 because `nav --save` had nothing to talk to.
        has_ember = False
        try:
            if EMBER_FILE.exists():
                Path(f"{prefix}-ember.json").write_text(EMBER_FILE.read_text())
                has_ember = True
        except Exception:
            pass
        # A Kailash's backup is a different thing entirely, and this is the whole reason it
        # gets its own branch (André, 2026-08-27: "try it" - so we did, against his watch).
        # `nav --save` above is meaningless here: its routes region came back 129,968 of
        # 130,000 bytes 0xFF with a header magic of 0x3008 against the 0x340c expected, and
        # waypoints 16,380 of 16,384 bytes 0xFF - both simply blank, which is consistent,
        # because this watch has no routes or POIs feature to fill them. CustomModes, Apps
        # and TrainingProgram are not declared or short-reply. The only region with real
        # bytes was GlonassSGEE, the GPS ephemeris, which expires and re-downloads itself.
        #
        # What IS irreplaceable on a Kailash is its DeviceHistory (visited cities/countries,
        # travel stats, the activity-mode logbook) and its TrackLog (the passive GPS track) -
        # and those are exactly what a firmware flash wipes
        # ([[sommet_kailash_desktop_home_fix]]). Neither is touched by `nav --save`, so a
        # Kailash backup that captured nothing is what this replaces.
        #
        # This is an ARCHIVE, not a restore point: there is no proven write path for either
        # region and this project does not invent one. Written as JSON (the tools' own
        # output, losslessly) plus a .gpx of the track so the data is usable outside this app
        # at all - which is the actual point of keeping it.
        has_kailash = False
        kailash_err = ""
        if is_kailash:
            hist_code, hist_out, hist_err = run_tool("kailash_history.py", ["--json"])
            hist = self._parse_last_json_line(hist_out)
            if hist and hist.get("ok"):
                Path(f"{prefix}-kailash-history.json").write_text(
                    json.dumps(hist, indent=2))
                has_kailash = True
            else:
                kailash_err = (hist_err or hist_out or "kailash_history.py produced no JSON")

            # ~1.3 MB flash read over USB - the same longer timeout /api/kailash/tracklog uses.
            trk_code, trk_out, trk_err = run_tool("kailash_tracklog.py", ["--json"], timeout=300)
            trk = self._parse_last_json_line(trk_out)
            if trk and trk.get("ok"):
                Path(f"{prefix}-kailash-tracklog.json").write_text(
                    json.dumps(trk, indent=2))
                has_kailash = True
                # Every correlated segment the tool already produced a GPX for, concatenated
                # one file per activity. Skipped silently when a segment has no track (a
                # session predating TrackLog's coverage) rather than writing an empty file.
                for i, act in enumerate(trk.get("activities") or []):
                    gpx = act.get("gpxText")
                    if gpx:
                        Path(f"{prefix}-kailash-track-{i + 1}.gpx").write_text(gpx)
            elif not kailash_err:
                kailash_err = (trk_err or trk_out or "kailash_tracklog.py produced no JSON")

        # The Ambit1/2 archive: their waypoints ARE their navigation database - a route is
        # simply the waypoints sharing a route_name (see _legacy_route_groups) - and
        # legacy_link.py settings returns them alongside the watch's settings in one reply.
        # Saved verbatim, plus a .gpx of every waypoint so the data is usable outside this app,
        # matching what the Kailash archive above does for its own regions.
        #
        # A RESTORABLE backup for this family now (2026-08-27): its waypoints (POIs) go back via
        # the command path and its route region via a chunked flash-write + commit tail, both in
        # tools/legacy_link.py, HW-proven first on the Android port. Still saves the same JSON+GPX
        # archive so the data is readable outside the app; adds -legacy-routes.bin so Restore can
        # rewrite the route region byte-for-byte.
        has_legacy = False
        legacy_err = ""
        if is_legacy:
            lg_code, lg_out, lg_err = run_tool("legacy_link.py", ["settings"])
            lg = self._parse_last_json_line(lg_out)
            if lg and lg.get("ok"):
                Path(f"{prefix}-legacy-settings.json").write_text(json.dumps(lg, indent=2))
                has_legacy = True
                # The route region as raw bytes, for a byte-exact restore (waypoints restore
                # from the settings JSON above). Best-effort: a watch with no routes just skips
                # it, and a route read that fails must not lose the waypoint archive.
                try:
                    rr_code, rr_out, rr_err = run_tool(
                        "legacy_link.py", ["route-region-save", f"{prefix}-legacy-routes.bin"],
                        timeout=900)
                    rr = self._parse_last_json_line(rr_out)
                    if not (rr and rr.get("ok")):
                        legacy_err = (rr_err or rr_out or "route-region-save produced no JSON")
                except Exception:  # noqa: BLE001 - routes are a bonus; never drop the archive
                    pass
                wpts = lg.get("waypoints") or []
                if wpts:
                    routes_g, loose = self._legacy_route_groups(wpts)
                    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                             '<gpx version="1.1" creator="Sommet legacy_link.py">']
                    for w in wpts:
                        nm = str(w.get("name", "")).replace("&", "&amp;").replace("<", "&lt;")
                        lines.append('  <wpt lat="%s" lon="%s"><name>%s</name></wpt>'
                                     % (w.get("lat", 0.0), w.get("lon", 0.0), nm))
                    for r in routes_g:
                        rn = str(r.get("name", "")).replace("&", "&amp;").replace("<", "&lt;")
                        lines.append('  <rte><name>%s</name>' % rn)
                        for pt in r.get("track", []):
                            lines.append('    <rtept lat="%s" lon="%s"/>'
                                         % (pt.get("lat", 0.0), pt.get("lon", 0.0)))
                        lines.append('  </rte>')
                    lines.append('</gpx>')
                    Path(f"{prefix}-legacy-nav.gpx").write_text("\n".join(lines))
            else:
                legacy_err = (lg_err or lg_out or "legacy_link.py settings produced no JSON")

        ok = routes_ok or has_ember or has_kailash or has_legacy or has_settings
        self._send_json(200 if ok else 502, {
            "ok": ok, "prefix": prefix, "label": label, "hasEmber": has_ember,
            "hasRoutes": routes_ok, "hasKailash": has_kailash,
            "deviceModel": dev_model, "deviceSerial": dev_serial,
            "hasLegacy": has_legacy, "legacyError": legacy_err, "hasSettings": has_settings,
            "kailashError": kailash_err, "raw_output": out, "stderr": err})

    def _handle_restore(self, body):
        """Body: {"prefix": str, "confirm": bool}. Real hardware write when confirmed - same
        rehearsal-first pattern as everything else here, and the exact mechanism
        HANDOFF.md documents as "the backup that milestone 4 asked for and never had"."""
        prefix = body.get("prefix")
        if not prefix:
            self._send_json(400, {"error": "missing \"prefix\""})
            return
        has_routes_backup = (Path(f"{prefix}-routes.bin").exists()
                              and Path(f"{prefix}-waypoints.bin").exists())
        # A Kailash archive can carry -routes.bin/-waypoints.bin if it was taken before
        # `nav --save` was skipped on that watch (2026-08-27) - but those files are the blank
        # 0xFF regions that started this whole thread, and writing them back is meaningless.
        # Treat the archive as having no nav half at all; its Ember half still restores.
        if self._backup_hint(prefix) in ("kailash", "legacy"):
            has_routes_backup = False
        has_ember_backup = Path(f"{prefix}-ember.json").exists()
        # Ambit1/2 legacy nav restore (2026-08-27): waypoints (POIs) via the command path +
        # the route region via chunked flash-write + commit tail (tools/legacy_link.py). A
        # legacy backup always has -legacy-settings.json (its waypoints); -legacy-routes.bin
        # rides along when the watch had routes.
        has_legacy_backup = Path(f"{prefix}-legacy-settings.json").exists()
        if not (has_routes_backup or has_ember_backup or has_legacy_backup):
            # A Kailash archive is deliberately one-way: this project has no proven write
            # path for DeviceHistory or TrackLog and does not invent one for a restore.
            # Say that, rather than the generic "no backup found" it would otherwise get.
            if (Path(f"{prefix}-kailash-history.json").exists()
                    or Path(f"{prefix}-kailash-tracklog.json").exists()):
                self._send_json(400, {"error": "This is a Kailash archive - travel history "
                                       "and GPS track, kept so a firmware flash cannot lose "
                                       "them. There is no write path back to the watch for "
                                       "either, so it cannot be restored."})
                return
            self._send_json(400, {"error": f"no backup found at prefix {prefix!r}"})
            return

        # Never push one watch's regions at a different watch. This project's standing rule
        # is to verify the device before any flash write ([[sommet_verify_device_before_write]]).
        #
        # The authority is the MODEL, not a family (André, 2026-08-27: "I would say the safe
        # side, back up by model... by family may be risky no?" - and he is right: "Ambit"
        # covers Ambit1, Ambit2, Ambit3 and Traverse, which do NOT share layouts. Traverse's
        # waypoint descriptor alone differs from Peak's and decodes to garbage
        # ([[sommet_traverse_waypoint_decode]]), and the region bases differ too
        # ([[sommet_native_region_base_hardcoding]]). A family check would have called that
        # pairing safe.) The contents hint is kept for LABELLING only and never authorises.
        #
        # So: serial must match when the backup records one, model must match always, and a
        # backup that records neither - i.e. anything saved before this stamp existed
        # (2026-08-27) - cannot be restored at all. Refusing an old backup is recoverable
        # (connect the watch, take a fresh one); writing the wrong watch's flash is not.
        want_model, want_serial = self._backup_device(prefix)
        if not want_model and not want_serial:
            self._send_json(400, {"error": (
                "This backup was saved before backups recorded which watch they came from, "
                "so there is no way to confirm it belongs to the watch connected now. "
                "Restoring the wrong watch's data cannot be undone, so it is refused. "
                "Connect that watch and take a fresh backup to have a restorable one.")})
            return

        di_code, di_out, di_err = run_tool("device_info.py", ["--json"])
        di = self._parse_last_json_line(di_out)
        have_model = str((di or {}).get("model") or "")
        have_serial = str((di or {}).get("serial") or "")
        if not have_model and not have_serial:
            self._send_json(400, {"error": "Couldn't identify the connected watch, so the "
                                   "backup cannot be matched to it. Refusing to restore."})
            return
        if want_model and have_model and want_model != have_model:
            self._send_json(400, {"error": (
                f"That backup was taken from a {want_model}; the watch connected now is a "
                f"{have_model}. Restoring one model's data onto another is refused.")})
            return
        if want_serial and have_serial and want_serial != have_serial:
            self._send_json(400, {"error": (
                f"That backup was taken from a different {want_model or 'watch'} "
                f"(serial {want_serial}); the one connected now is serial {have_serial}. "
                "Two watches of the same model are still different watches - refusing.")})
            return

        confirm = _flag(body, "confirm")
        # An Ember-only backup (no watch data alongside it) has nothing for write_nav.py to
        # restore - skip that call entirely rather than have it fail on files that were never
        # written in the first place.
        info = None
        if has_legacy_backup:
            code, out, err, ok = self._restore_legacy(prefix, confirm)
        elif has_routes_backup:
            # The backup's own routes and POIs (write_nav.py restore, 2026-10-29): before, it
            # rebuilt the routes from whatever was left in the saved region, deleted ones too,
            # and kept the POIs the watch held at restore time.
            args = ["restore", prefix, "--json"]
            if confirm:
                args.append("--write")
            code, out, err = run_tool("write_nav.py", args)
            info = self._parse_last_json_line(out)
            ok = code == 0 and bool(info and info.get("ok"))
        else:
            code, out, err, ok = 0, "", "", True

        # Ember restores alongside the watch data if this backup has it - same rehearsal-first
        # confirm=false/true pattern, so a dry-run reports what WOULD happen without touching
        # anything. Full overwrite (not merged), matching what "restore a backup" means
        # everywhere else here: older backups made before Ember existed just have nothing to
        # restore, silently.
        ember_backup = Path(f"{prefix}-ember.json")
        ember_result = None
        if ember_backup.exists():
            try:
                data = json.loads(ember_backup.read_text())
                ember_result = {"entries": len(data.get("entries", [])), "fasts": len(data.get("fasts", []))}
                if confirm and ok:      # never half a restore: the watch part failed
                    self._ember_save(data)
            except Exception as ex:
                ember_result = {"error": str(ex)}

        # One readable line for the page; the tool's full output stays in "log".
        text, error = out, err
        if has_routes_backup and not has_legacy_backup:
            if ok:
                text = _restore_summary(info, ember_result)
                if not confirm:
                    text = text.replace("Restored", "Would restore", 1)
            else:
                last = next((ln.strip() for ln in reversed((err or out or "").splitlines())
                             if ln.strip()), "")
                m = re.match(r"^[A-Za-z_.]*(?:Error|Exception): (.+)$", last)
                error = ("Restore failed: " + (m.group(1) if m else last)) if last \
                    else "Restore failed."
        self._send_json(200 if ok else 502, {
            "ok": ok, "wrote": confirm and ok, "raw_output": text, "stderr": error,
            "log": (out or "") + (err or ""), "ember": ember_result})

    def _restore_legacy(self, prefix, confirm):
        """Restore an Ambit1/2 nav backup: waypoints (POIs) then the route region. Returns
        (code, out, err, ok) to match the write_nav.py branch. confirm=False rehearses (reports
        the plan, writes nothing); confirm=True performs the real writes.

        Order matches the Android port: waypoints FIRST (their write's nav_memory_delete clears
        the waypoint list but NOT the route flash region), then the route region - so a restore
        rebuilds exactly what was saved and never leaves routes half-written."""
        settings_path = Path(f"{prefix}-legacy-settings.json")
        routes_bin = Path(f"{prefix}-legacy-routes.bin")
        try:
            saved = json.loads(settings_path.read_text())
        except Exception as ex:  # noqa: BLE001
            return 1, "", f"cannot read {settings_path.name}: {ex}", False
        wpts = saved.get("waypoints") or []
        has_routes = routes_bin.exists() and routes_bin.stat().st_size > 0

        if not confirm:
            # Rehearsal: describe what a real restore would write, touch nothing.
            plan = f"Would restore {len(wpts)} POI(s)"
            plan += f" and the route region ({routes_bin.stat().st_size} bytes)" if has_routes \
                else " (no routes in this backup)"
            return 0, plan + "\n", "", True

        out_lines = []
        # 1. Waypoints (POIs) - clears the on-device list and writes the backed-up set.
        wp_code, wp_out, wp_err = run_tool(
            "legacy_link.py", ["nav-restore-json", str(settings_path)], timeout=600)
        wp = self._parse_last_json_line(wp_out)
        if not (wp and wp.get("ok")):
            return 1, "\n".join(out_lines), (wp_err or wp_out or "waypoint restore failed"), False
        out_lines.append(f"POIs restored: {wp.get('wrote', len(wpts))}")
        # 2. Route region - byte-exact rewrite + commit tail.
        if has_routes:
            rr_code, rr_out, rr_err = run_tool(
                "legacy_link.py", ["route-region-restore", str(routes_bin)], timeout=900)
            rr = self._parse_last_json_line(rr_out)
            if not (rr and rr.get("ok")):
                return 1, "\n".join(out_lines), (rr_err or rr_out or "route restore failed"), False
            out_lines.append(f"Route region restored: {rr.get('written', 0)} bytes")
        return 0, "\n".join(out_lines) + "\n", "", True


# One Bluetooth job at a time (P5Q, 2026-11-21): the request threads ran the move read, the POI
# read and the device read at once over the one link, each block got read three times, the
# waits passed the bridge's 20 s and the sync was given up half way. Every in-process
# Bluetooth handler now holds WATCH_LOCK, the same lock the cable tools take (re-entrant, so
# the tools a handler runs take it again without waiting), with its foreground-first queue.
def _with_watch_lock(fn):
    def run(self, *args, **kwargs):
        with WATCH_LOCK:
            return fn(self, *args, **kwargs)
    run.__name__, run.__doc__ = fn.__name__, fn.__doc__
    return run


# ... and every single Bluetooth command sent from this process waits for that lock too. A
# dozen handlers talk to the watch without "_ble" in their name (time sync, steps, orbit
# status, the 0x1200 summary, removals): on the P5Q their requests still ran in the middle of
# a move read (2026-11-21, 22:55). A job that holds the lock passes straight through.
def _serialize_bridge(bridge):
    send = bridge.command

    def command(*args, **kwargs):
        with WATCH_LOCK:
            return send(*args, **kwargs)
    bridge.command = command


_serialize_bridge(ble_bridge.bridge)

for _name in [n for n in vars(Handler) if n.startswith("_handle_") and n.endswith("_ble")
              and n != "_handle_device_ble"]:          # takes it only when free (its own doc)
    setattr(Handler, _name, _with_watch_lock(getattr(Handler, _name)))

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8766)
    args = ap.parse_args()

    try:                                                  # a scale set up earlier listens from the start
        sys.path.insert(0, str(TOOLS_DIR))
        import scale_service                              # noqa: PLC0415
        if scale_service.load_config().get("address") and scale_service.ScaleListener.available():
            scale_listener().start()
    except Exception as exc:                              # noqa: BLE001 - never block the backend
        print(f"scale listener not started: {exc}")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Sommet backend bridge running at http://{args.host}:{args.port}/ "
          f"(Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
