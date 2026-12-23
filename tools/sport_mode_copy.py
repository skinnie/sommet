#!/usr/bin/env python3
"""Copy sport modes from one watch to another, model to model. Stage 1: the engine, no UI.

    ./tools/sport_mode_copy.py --source PEAK.bin --target ALPHA.bin --target-model alpha
    ./tools/sport_mode_copy.py --source PEAK.bin --target VERT.bin --target-model vertical \
        --names Running,Trekking --json

The CLI prints the PLAN only: what each mode becomes on the target watch. It never opens a
watch and never writes one. apply_copy() builds the target's new CustomModes (decoded form,
for custom_modes_write.build_custom_modes_body); writing it is the caller's job, through the
same backup + write + read-back path as Create.

Where the rules come from (ticket traverse-alpha-vertical/11, research in
sommet-builds/sportmode-models/FINDINGS.md, section (c) "Copy adaptations"):

  * limits, name length, alti-baro profile, new-mode displays and HR limits: each model's own
    entry in sport_mode_manage / assets/sportmode_rows.json (SuuntoLink 4.1.15's own tables);
  * which display rows a model offers: SuuntoLink's getDisplayRows() and its helpers
    (isTraverse, hasEnvironment, hasSwimming, hasBikePower, hasCadence, hasRunningPerformance,
    supportsMultisportModes, getGraphDisplayRows; js/ambit_sport_mode.pretty.txt 290-345),
    written out below per model, one entry each;
  * the accelerometer bit (UseHw 0x0004): SuuntoLink's getFusedSpeedActivities() (pretty:317),
    one entry per model;
  * numbering: sport_mode_manage._next_slot_order (never clashes with SuuntoLink's own).

What is NOT copied, by design: Suunto Apps inside a mode (they point at the SOURCE watch's
Apps region, so they mean nothing on another watch) - each one is listed in the plan.
A multisport combo needs every leg on the target; its legs come along with it.
"""

import argparse
import copy
import json
import pathlib
import sys
import time

import custom_modes as cm
import row_bridge
import sport_mode_manage as sm

# --- the models this engine knows -------------------------------------------------------
MODEL_NAMES = {
    "Emu": "Ambit3 Peak", "Finch": "Ambit3 Sport", "Ibisbill": "Ambit3 Run",
    "Kaka": "Ambit3 Vertical", "Jabiru": "Traverse", "Loon": "Traverse Alpha",
}
ALIASES = {
    "peak": "Emu", "sport": "Finch", "run": "Ibisbill", "vertical": "Kaka",
    "traverse": "Jabiru", "alpha": "Loon", "traverse alpha": "Loon",
}
AMBIT3 = {"Emu", "Finch", "Ibisbill", "Kaka"}
TRAVERSE_FAMILY = {"Jabiru", "Loon"}

# SuuntoLink getFusedSpeedActivities(), pretty:317. One entry per model, as SuuntoLink lists
# them (the four Ambit3 share one case there).
FUSED_SPEED_ACTIVITIES = {
    "Emu": [0x3, 0x19, 0x4b, 0x52, 0x5d, 0xb, 0xc, 0x54, 0x60, 0x4a, 0x41, 0x40, 0x55, 0x42, 0x5e],
    "Finch": [0x3, 0x19, 0x4b, 0x52, 0x5d, 0xb, 0xc, 0x54, 0x60, 0x4a, 0x41, 0x40, 0x55, 0x42, 0x5e],
    "Ibisbill": [0x3, 0x19, 0x4b, 0x52, 0x5d, 0xb, 0xc, 0x54, 0x60, 0x4a, 0x41, 0x40, 0x55, 0x42,
                 0x5e],
    "Kaka": [0x3, 0x19, 0x4b, 0x52, 0x5d, 0xb, 0xc, 0x54, 0x60, 0x4a, 0x41, 0x40, 0x55, 0x42, 0x5e],
    "Jabiru": [0x3, 0x19, 0x1c, 0x28, 0x4b, 0x51, 0x52, 0x5d, 0xb, 0xc, 0x54, 0x60],
    "Loon": [0x3, 0x19, 0x1c, 0x28, 0x4b, 0x51, 0x52, 0x5d, 0xb, 0xc, 0x54, 0x60, 0x61, 0x62],
}

# Display rows SuuntoLink does NOT offer on a model, from getDisplayRows() and helpers.
_LAP = ["LapSpeed", "LapPace", "LapDistance", "Lap", "LapTime", "BikePowerLap", "BikePowerLapMax"]
_SWIM = [r for r in row_bridge.ROW_TO_FIELD if r.startswith("Swimming")]
_POWER = ["BikePower", "BikePowerAvg", "BikePowerMax", "BikePower3sAvg", "BikePower10sAvg",
          "BikePower30sAvg", "BikePowerLap", "BikePowerLapMax"]
_MULTISPORT = ["CurrentActivityDistance", "CurrentActivityDuration", "CurrentActivityAvgSpeed",
               "CurrentActivityAvgPace"]
_TRAVERSE_LACKS = (_LAP + ["PeakTrainingEffect"] + _SWIM + _POWER + ["Cadence"]
                   + ["RunningPerformance"] + _MULTISPORT)
ROWS_NOT_OFFERED = {
    "Emu": [],                                               # everything
    "Kaka": ["Barograph"],                                   # getGraphDisplayRows: no AMBIT3_V
    "Finch": ["AirPressure", "Temperature", "Barograph"],    # hasEnvironment: no AMBIT3_S
    "Ibisbill": ["AirPressure", "Temperature", "Barograph"],  # hasEnvironment: no AMBIT3_R
    "Jabiru": list(_TRAVERSE_LACKS),
    "Loon": list(_TRAVERSE_LACKS),
}
# Plain words for the plan.
_ROW_WORDS = {
    "Barograph": "Barograph", "AirPressure": "air pressure", "Temperature": "temperature",
    "PeakTrainingEffect": "Peak training effect", "Cadence": "cadence",
    "RunningPerformance": "Running performance",
}
# A graph's second field is generated from its value; these are the ones of dropped rows.
_GRAPH_OF = {"RunningPerformance": "FT_RUNNING_PERFORMANCE_GRAPH"}

# Suunto App fields (row_bridge._NOT_ROWS: picked from the app list, not the row list).
APP_FIELD_IDS = {fid for fid, n in cm.FIELD_TYPES.items() if n.startswith("FT_RULE_ENGINE")}
EMPTY_FIELD = 0          # FT_SHORTCUT with no values = SuuntoLink's "Empty" row (row_bridge)
GRAPH_TEMPLATE = 257

# A row the target lacks gets the closest row it has (André 2026-12-17, "b"), first one that
# the target's Suunto Link offers on that spot and that isn't already on the screen; else Empty.
SUBSTITUTES = {
    "PeakTrainingEffect": ["AverageHeartRate"],
    "Lap": ["Stopwatch"], "LapTime": ["Stopwatch"], "LapDistance": ["Distance"],
    "LapPace": ["AveragePace", "Pace"], "LapSpeed": ["AverageSpeed", "Speed"],
    "Cadence": ["Speed"],
    **{r: ["Speed"] for r in _POWER},
    "CurrentActivityDistance": ["Distance"], "CurrentActivityDuration": ["Stopwatch"],
    "CurrentActivityAvgSpeed": ["AverageSpeed", "Speed"],
    "CurrentActivityAvgPace": ["AveragePace", "Pace"],
}
SUBSTITUTES_IDS = {row_bridge.row_to_field_id(k): [row_bridge.row_to_field_id(r) for r in v]
                   for k, v in SUBSTITUTES.items() if row_bridge.row_to_field_id(k) is not None}
_ROW_OF_ID = {row_bridge.row_to_field_id(r): r for r in row_bridge.ROW_TO_FIELD}
_ROW_SLOT = ("TOP", "CENTER", "BOTTOM")      # a field's Index, as sport_mode.js FieldId


def _plain(row):
    """Lower-case words for a row name: AverageHeartRate -> average heart rate."""
    import re
    return re.sub(r"(?<!^)(?=[A-Z])", " ", row).lower()


def resolve_model(name):
    if name in MODEL_NAMES:
        return name
    code = ALIASES.get(str(name).strip().lower())
    if code is None:
        raise sm.LimitError(f"unknown model {name!r} (copy works between: "
                            f"{', '.join(MODEL_NAMES.values())})")
    return code


def _row_words(row):
    if row in _ROW_WORDS:
        return _ROW_WORDS[row]
    if row in _LAP:
        return "lap rows"
    if row in _SWIM:
        return "swimming rows"
    if row in _POWER:
        return "power rows"
    if row in _MULTISPORT:
        return "multisport rows"
    return row


def dropped_field_ids(model):
    """{field id: plain words} for the rows this model doesn't offer."""
    out = {}
    for row in ROWS_NOT_OFFERED[model]:
        fid = row_bridge.row_to_field_id(row)
        if fid is not None:
            out[fid] = _row_words(row)
        g = _GRAPH_OF.get(row)
        if g:
            gid = row_bridge._BY_NAME.get(g)
            if gid is not None:
                out[gid] = _row_words(row)
    return out


def cut_name(name, max_bytes):
    raw = name.encode("utf-8")
    if len(raw) <= max_bytes:
        return name
    return raw[:max_bytes].decode("utf-8", "ignore").rstrip()


# --- turning one source mode into the target's form --------------------------------------

def _adapt_screen(disp, drop, model_name, rows=None, activity=None, variant=None):
    """(new display or None if the whole screen goes, [change notes])."""
    notes = []
    d = copy.deepcopy(disp)
    if d.get("Template") == GRAPH_TEMPLATE:
        ids = [f["Type"] for f in d["Fields"]] + [s for f in d["Fields"] for s in f["Shortcuts"]]
        if any(i in APP_FIELD_IDS for i in ids) or (d["Fields"] and d["Fields"][0]["Type"] in
                                                     APP_FIELD_IDS | {109, 111, 113}):
            return None, ["a graph of a Suunto App"]
        gone = sorted({drop[i] for i in ids if i in drop})
        if gone:
            return None, [f"a {', '.join(gone)} graph: the {model_name} doesn't show it"]
        return d, notes
    on_screen = {i for f in d["Fields"] for i in [f["Type"], *f["Shortcuts"]] if i}

    def closest(fid, f):
        """The substitute for a lacking row on this spot, or None (stays Empty)."""
        slot = f.get("Index")
        allowed = None
        if rows is not None and isinstance(slot, int) and slot < len(_ROW_SLOT):
            allowed = row_bridge.allowed_field_ids(rows, activity, d.get("Template"),
                                                   _ROW_SLOT[slot], variant=variant)
        for cand in SUBSTITUTES_IDS.get(fid, []):
            if cand is None or cand in drop:
                continue
            if allowed is not None and cand not in allowed:
                continue
            if cand in on_screen:
                # Already in another row's cycling list: move it up into this single spot,
                # if that list keeps at least one value the target has (values it lacks go
                # later anyway). Otherwise leave this spot Empty.
                donor = next((g for g in d["Fields"] if g is not f and g["Type"] == 0
                              and cand in g["Shortcuts"]
                              and len([x for x in g["Shortcuts"] if x not in drop
                                       and x not in APP_FIELD_IDS]) > 1), None)
                if f["Type"] == 0 or donor is None:
                    continue
                donor["Shortcuts"].remove(cand)
            on_screen.add(cand)
            notes.append(("sub", drop[fid] if fid in drop else str(fid),
                          _ROW_OF_ID.get(fid, ""), _ROW_OF_ID.get(cand, "")))
            return cand
        notes.append(drop[fid])
        return None

    for f in d["Fields"]:
        if f["Type"] in APP_FIELD_IDS:
            notes.append("app")
            f["Type"], f["Shortcuts"] = EMPTY_FIELD, []
        elif f["Type"] in drop:
            sub = closest(f["Type"], f)
            f["Type"], f["Shortcuts"] = (sub, []) if sub else (EMPTY_FIELD, [])
        kept = []
        for s in f["Shortcuts"]:
            if s in APP_FIELD_IDS:
                notes.append("app")
            elif s in drop:
                sub = closest(s, f)
                if sub:
                    kept.append(sub)
            else:
                kept.append(s)
        f["Shortcuts"] = kept
    return d, notes


def _all_lacking(disp, drop):
    """Every row the screen shows is one the target lacks. Suunto App rows don't count: they
    are emptied on every copy, the target lacks nothing there (code review 2026-12-23: a
    screen of App rows was dropped even Peak to Peak, as rows the Peak "doesn't have")."""
    ids = [i for f in disp["Fields"] for i in [f["Type"], *f["Shortcuts"]]
           if i and i not in APP_FIELD_IDS]
    return bool(ids) and all(i in drop for i in ids)


def _filled(disp):
    return sum(1 for f in disp["Fields"] if f["Type"] or f["Shortcuts"])


def adapt_mode(mode, source_model, target_model, rows, settings_only=False):
    """(new exercise mode, [plain-language changes]). CustomModeID/AppMeta set by the caller."""
    tname = MODEL_NAMES[target_model]
    tv = rows["variants"][target_model]
    sv = rows["variants"][source_model]
    m = copy.deepcopy(mode)
    s = m["Settings"]
    changes = []

    # Suunto Apps: never carried to another watch.
    if m.get("Rules"):
        n = len(m["Rules"])
        changes.append(f"{n} Suunto App{'s' if n > 1 else ''} not copied (apps belong to "
                       f"each watch)")
    m["Rules"] = []

    # Screens: user screens kept (rows the target lacks emptied), tail from the target family.
    drop = dropped_field_ids(target_model)
    user = [d for d in m["Displays"] if cm.is_user_display(d)]
    tail = [d for d in m["Displays"] if not cm.is_user_display(d)]
    new_user, row_notes, app_rows, graph_notes = [], set(), 0, []
    sub_notes = set()
    for i, d in enumerate(user, 1):
        nd, notes = _adapt_screen(d, drop, tname, rows, s.get("ActivityID"), target_model)
        if nd is None:
            graph_notes.append(f"screen {i} dropped: {notes[0]}")
            continue
        # Kept when the substitutes fill at least two rows, or every row of a smaller screen.
        if _all_lacking(d, drop) and _filled(nd) < min(2, len(nd["Fields"])):
            graph_notes.append(f"screen {i} dropped: none of its rows exist on the {tname}")
            continue
        app_rows += notes.count("app")
        row_notes.update(n for n in notes if n != "app" and not isinstance(n, tuple))
        sub_notes.update((n[2], n[3]) for n in notes if isinstance(n, tuple))
        new_user.append(nd)
    changes += graph_notes
    for old_row, new_row in sorted(sub_notes):
        changes.append(f"{_plain(old_row)} shown as {_plain(new_row)}: the {tname} doesn't "
                       f"offer {_plain(old_row)}")
    for words in sorted(row_notes):
        changes.append(f"{words} left empty: the {tname} doesn't offer "
                       f"{'it' if words in _ROW_WORDS.values() else 'them'}")
    if app_rows:
        changes.append("Suunto App rows left empty")
    max_disp = tv["maxDisplays"]
    if len(new_user) > max_disp:
        cut = (f"screen {max_disp + 1}" if len(new_user) == max_disp + 1
               else f"screens {max_disp + 1}-{len(new_user)}")
        changes.append(f"{cut} dropped: the {tname} shows {max_disp}")
        new_user = new_user[:max_disp]
    if not new_user:
        new_user = copy.deepcopy(sm.new_mode_displays(target_model)[:1])
        changes.append("no screen left: given the default first screen")
    if (source_model in TRAVERSE_FAMILY) != (target_model in TRAVERSE_FAMILY):
        tail = copy.deepcopy(sm.new_mode_displays(target_model)[1:])
    m["Displays"] = new_user + tail

    # Sensors: pods the target can't use go; accelerometer from the target's own list.
    hw = s["UseHw"]
    for bit, key, words in ((sm.HW_FOOT_POD, "supportsFootPod", "foot POD"),
                            (sm.HW_BIKE_POD, "supportsBikePod", "bike POD"),
                            (sm.HW_POWER_POD, "supportsPowerPod", "power POD")):
        if hw & bit and not tv.get(key):
            hw &= ~bit
            changes.append(f"{words} off: the {tname} has none")
    if target_model in TRAVERSE_FAMILY and hw & sm.HW_CADENCE_POD:
        hw &= ~sm.HW_CADENCE_POD                      # FINDINGS (b) 9; no checkbox anywhere
    if s["ActivityID"] in FUSED_SPEED_ACTIVITIES[target_model]:
        hw |= sm.HW_ACCELEROMETER
    else:
        hw &= ~sm.HW_ACCELEROMETER
    s["UseHw"] = hw

    # Alti-baro profile: kept where both have it; the activity's default where only the
    # target has it (Sport -> Peak); 0 where the target has none (Vertical, as SuuntoLink).
    if not tv.get("supportsAltiBaroProfile"):
        if s["AltiBaroMode"] != 0 and sv.get("supportsAltiBaroProfile"):
            changes.append(f"altitude/barometer profile not kept: the {tname} has no such "
                           f"setting")
        s["AltiBaroMode"] = 0
    elif not sv.get("supportsAltiBaroProfile"):
        try:
            s["AltiBaroMode"] = sm.activity_defaults(rows, s["ActivityID"],
                                                     target_model)["altiBaroProfile"]
            changes.append("altitude/barometer profile set to the sport's default")
        except sm.LimitError:
            pass

    # Settings the target has no editor for: SuuntoLink's defaults.
    if not tv.get("supportsHeartRateLimits"):
        if s["HrLimitsUse"]:
            changes.append(f"HR limits off: the {tname} has none")
        s["HrHigh"], s["HrLow"] = sm.NEW_MODE_HR_LIMITS_BY_VARIANT.get(target_model, (170, 120))
        s["HrLimitsUse"] = 0
    if not tv.get("supportsIntervalTimer"):
        if s["IntTimerFlags"]:
            changes.append(f"interval timer off: the {tname} has none")
        s["IntTimerFlags"], s["IntTimerCount"] = 0, 99
        s["IntervalSlots"] = copy.deepcopy(sm.NEW_MODE_INTERVAL_SLOTS)
    if not tv.get("supportsAutoscroll"):
        if s["AutoScrolling"]:
            changes.append(f"autoscroll off: the {tname} has none")
        s["AutoScrolling"] = 0
    if not tv.get("supportsBacklightMode"):
        if s["BacklightMode"] != 255:
            changes.append(f"backlight setting back to default: the {tname} has none per mode")
        s["BacklightMode"], s["BacklightModeName"] = 255, "DEFAULT"
    if not tv.get("supportsDisplay"):
        if s["DisplayMode"] != 255:
            changes.append(f"display invert back to default: the {tname} has none per mode")
        s["DisplayMode"], s["DisplayModeName"] = 255, "DEFAULT"
    if not tv.get("supportsQuickNavigation"):
        if s["QuickNavigation"]:
            changes.append(f"quick navigation off: the {tname} has none")
        s["QuickNavigation"], s["QuickNavigationName"] = 0, "OFF"

    m["_raw_children"] = []
    return m, changes


# --- the plan ----------------------------------------------------------------------------

def _slot_by_name(decoded, name):
    for i, s in enumerate(decoded["sport_modes"]):
        if s["Name"] == name:
            return i, s
    return None, None


def _other_users(target_decoded, sport_names, own):
    """[(sport, mode, mode is a multisport)] for each target mode other than `own` that uses
    the target's sport of that name - the one apply_copy would replace (the first with it)."""
    ex = target_decoded["exercise_modes"]
    out = []
    for name in sport_names:
        hit = next((i for i, m in enumerate(ex) if m["Settings"]["Name"] == name), None)
        if hit is None:
            continue
        for s in target_decoded["sport_modes"]:
            if s["Name"] != own and hit in s["Exercises"]:
                out.append((name, s["Name"], sm.is_multisport(s)))
    return out


def plan_copy(source_decoded, target_decoded, target_model, names=None, source_model="Emu",
              rows=None):
    """What copying would do. Nothing is changed. Returns
    {"modes": [{name, targetName, kind, action, changes, blocked, legs?}], "totals": {...}}."""
    rows = rows or sm.load_catalogue()[1]
    target_model = resolve_model(target_model)
    source_model = resolve_model(source_model)
    tname = MODEL_NAMES[target_model]
    limits = sm.variant_limits(rows, target_model)
    used, multi = sm.counts(target_decoded)
    wanted = None if names is None else set(names)
    modes, names_seen = [], set()
    ticked = {cut_name(s["Name"], limits["maxNameLength"]) for s in source_decoded["sport_modes"]
              if wanted is None or s["Name"] in wanted}

    for slot in source_decoded["sport_modes"]:
        entry = {"name": slot["Name"], "kind": "multisport" if sm.is_multisport(slot)
                 else "single", "action": "skip", "changes": [], "blocked": None}
        modes.append(entry)
        if wanted is not None and slot["Name"] not in wanted:
            entry["changes"] = ["not ticked"]
            continue
        tgt_name = cut_name(slot["Name"], limits["maxNameLength"])
        entry["targetName"] = tgt_name
        if tgt_name != slot["Name"]:
            entry["changes"].append(f"name cut to {tgt_name!r}: the {tname} takes "
                                    f"{limits['maxNameLength']} letters")
        if tgt_name in names_seen:
            entry["blocked"] = f"after cutting, its name is the same as another copied mode"
            continue
        _ti, tslot = _slot_by_name(target_decoded, tgt_name)
        if tslot is not None and sm.is_multisport(tslot) != sm.is_multisport(slot):
            entry["blocked"] = ("the target has a mode with this name, but one of the two is "
                                "a multisport")
            continue
        action = "replace" if tslot is not None else "copy"

        if sm.is_multisport(slot):
            if not limits["supportsMultisportModes"]:
                entry["blocked"] = (f"the {tname} has no multisport: copy its sports one by "
                                    f"one")
                continue
            if action == "copy" and multi >= limits["maxMultisportModes"]:
                entry["blocked"] = (f"the {tname} already has {multi} multisport modes, the "
                                    f"most it takes")
                continue
            legs = []
            for ix in slot["Exercises"]:
                n = source_decoded["exercise_modes"][ix]["Settings"]["Name"]
                if n not in legs:
                    legs.append(n)
            entry["legs"] = legs                     # copied along with it
            for ix in sorted(set(slot["Exercises"])):
                _m, ch = adapt_mode(source_decoded["exercise_modes"][ix], source_model,
                                    target_model, rows)
                leg = source_decoded["exercise_modes"][ix]["Settings"]["Name"]
                entry["changes"] += [f"{leg}: {c}" for c in ch]
        else:
            ix = slot["Exercises"][0]
            _m, ch = adapt_mode(source_decoded["exercise_modes"][ix], source_model,
                                target_model, rows)
            entry["changes"] += ch

        # A sport is placed by its name (apply_copy's place()): when the target already has
        # one with that name, it is replaced in place, and every other mode of the target
        # using it changes too (Codex review #3). A multisport may not change another mode
        # nobody ticked; a single mode's own replacement is said in its changes.
        legs_cut = []
        for ix in slot["Exercises"]:
            n = cut_name(source_decoded["exercise_modes"][ix]["Settings"]["Name"],
                         limits["maxNameLength"])
            if n not in legs_cut:
                legs_cut.append(n)
        hit_by_others = [(leg, user, multi_user) for leg, user, multi_user
                         in _other_users(target_decoded, legs_cut, tgt_name)
                         if user not in ticked]
        if sm.is_multisport(slot) and hit_by_others:
            leg, user, _m = hit_by_others[0]
            entry["blocked"] = (f"its {leg!r} sport would also replace the {tname}'s own "
                                f"{user!r} mode, which is not ticked: tick {user!r} too, or "
                                f"rename one of them")
            continue
        entry["changes"] += [f"also changes the {leg!r} sport inside {user!r}"
                             for leg, user, _m in hit_by_others]

        if action == "copy" and used >= limits["maxSportModes"]:
            entry["blocked"] = (f"no room: the {tname} holds {limits['maxSportModes']} sport "
                                f"modes (a multisport counts as one)")
            continue
        entry["action"] = action
        names_seen.add(tgt_name)
        if action == "copy":
            used += 1
            if sm.is_multisport(slot):
                multi += 1

    return {
        "sourceModel": MODEL_NAMES[source_model], "targetModel": tname,
        "modes": modes,
        "totals": {"sportModes": used, "maxSportModes": limits["maxSportModes"],
                   "multisport": multi, "maxMultisport": limits["maxMultisportModes"],
                   "copy": sum(1 for m in modes if m["action"] == "copy"),
                   "replace": sum(1 for m in modes if m["action"] == "replace"),
                   "blocked": sum(1 for m in modes if m["blocked"])},
    }


# --- applying it -------------------------------------------------------------------------

def apply_copy(plan, source_decoded, target_decoded, target_model, source_model="Emu",
               rows=None, now=None):
    """The target's new CustomModes (decoded), with every copy/replace in the plan applied."""
    rows = rows or sm.load_catalogue()[1]
    target_model = resolve_model(target_model)
    source_model = resolve_model(source_model)
    max_name = sm.variant_limits(rows, target_model)["maxNameLength"]
    now = int(time.time() if now is None else now)
    out = copy.deepcopy(target_decoded)
    ex = out["exercise_modes"]
    ids = {m["Settings"]["CustomModeID"] for m in ex}
    placed = {}                                   # source exercise index -> target index

    def place(src_ix):
        if src_ix in placed:
            return placed[src_ix]
        new, _ch = adapt_mode(source_decoded["exercise_modes"][src_ix], source_model,
                              target_model, rows)
        name = cut_name(new["Settings"]["Name"], max_name)
        new["Settings"]["Name"] = name
        new["AppMeta"] = {"Timestamp1": now, "Timestamp2": now + sm.STAMP_GAP_SECONDS}
        hit = next((i for i, m in enumerate(ex) if m["Settings"]["Name"] == name), None)
        if hit is not None:                       # replace in place: legs keep pointing at it
            new["Settings"]["CustomModeID"] = ex[hit]["Settings"]["CustomModeID"]
            ex[hit] = new
            placed[src_ix] = hit
        else:
            mid = sm._next_free(ids)
            ids.add(mid)
            new["Settings"]["CustomModeID"] = mid
            ex.append(new)
            placed[src_ix] = len(ex) - 1
        return placed[src_ix]

    by_name = {s["Name"]: s for s in source_decoded["sport_modes"]}
    for entry in plan["modes"]:
        if entry["action"] not in ("copy", "replace") or entry["blocked"]:
            continue
        src = by_name[entry["name"]]
        legs = [place(ix) for ix in src["Exercises"]]
        stamp = now + sm.STAMP_GAP_SECONDS + sm.LINK_GAP_SECONDS
        if entry["action"] == "replace":
            _i, slot = _slot_by_name(out, entry["targetName"])
            slot.update({"ActivityID": src["ActivityID"], "Exercises": legs, "AppMeta": stamp})
        else:
            out["sport_modes"].append({
                "Name": entry["targetName"], "ActivityID": src["ActivityID"],
                "Exercises": legs, "Order": sm._next_slot_order(out["sport_modes"]),
                "AppMeta": stamp})
    return out


# --- CLI ---------------------------------------------------------------------------------

def _print_plan(plan):
    t = plan["totals"]
    print(f"{plan['sourceModel']} -> {plan['targetModel']}: {t['copy']} new, {t['replace']} "
          f"replaced, {t['blocked']} not possible; sport modes after: {t['sportModes']}/"
          f"{t['maxSportModes']}, multisport {t['multisport']}/{t['maxMultisport']}")
    for m in plan["modes"]:
        head = m["blocked"] and f"NOT COPIED - {m['blocked']}" or m["action"]
        print(f"  {m['name']} ({m['kind']}): {head}")
        if m.get("legs") and not m["blocked"]:
            print(f"      brings its sports along: {', '.join(m['legs'])}")
        for c in m["changes"]:
            print(f"      - {c}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--source", required=True, help="source watch's CustomModes region (.bin)")
    ap.add_argument("--target", required=True, help="target watch's CustomModes region (.bin)")
    ap.add_argument("--source-model", default="peak")
    ap.add_argument("--target-model", required=True,
                    help="peak, sport, run, vertical, traverse or alpha")
    ap.add_argument("--names", help="comma-separated sport modes to copy (default: all)")
    ap.add_argument("--json", action="store_true", help="one JSON line, for the apps")
    a = ap.parse_args(argv)
    src = cm.decode(pathlib.Path(a.source).read_bytes())
    tgt = cm.decode(pathlib.Path(a.target).read_bytes())
    names = [n.strip() for n in a.names.split(",")] if a.names else None
    try:
        plan = plan_copy(src, tgt, a.target_model, names, source_model=a.source_model)
    except sm.LimitError as e:
        if a.json:
            print(json.dumps({"ok": False, "error": str(e)}))
        else:
            print(f"error: {e}", file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps({"ok": True, **plan}))
    else:
        _print_plan(plan)
    return 0


if __name__ == "__main__":
    sys.exit(main())
