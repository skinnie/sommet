#!/usr/bin/env python3
"""Install a structured interval workout into the Ambit3's native WORKOUT menu — the guided-
workout feature Movescount owned and Suunto retired. One tool, the whole flow, backed up and
reversible.

  ./tools/guided_workout.py my_workout.json --mode Running --write
  ./tools/guided_workout.py --list                      # show installed workouts on the watch
  ./tools/guided_workout.py --restore backup.bin --write

On the watch: sport mode -> hold [Next] 3s -> WORKOUT -> pick it -> [Start Stop]. The workout
runs its phases and beeps at every step transition (audio interval guidance).

WHAT MAKES A WORKOUT APPEAR NATIVELY (the two keys this project reverse-engineered from the
Movescount Android app's libkomposti, both previously thought impossible/AES-locked):
  1. A GUIDANCE DISPLAY on the sport mode: EXERCISE_MODES_DISPLAY whose DISP_SETTING is
     [u16 Template=0x127=295][u16 Type=0x0f=15]. Template 295 is
     BluebirdCustomModeConverter::createCustomModeGuidanceDisplay's TEMPLATE value.
  2. The workout's Apps-region entry header BYTE 0 = 1 (guidance), not 0 (generic) —
     BinaryAreaAppsConverter::typeMapping = {"generic":0, "guidance":1}.
That's it - NO rule in the mode's RULES list. A rule there is an ACTIVE engine slot, so the
workout would run on every recording and beep even unselected; dropping it makes the workout
DORMANT until picked from the menu (hardware-confirmed 2026-08-19). The IAMRULE binary itself is
the SAME format for guidance and generic; only these two markers differ.

FULL NATIVE VISUAL (hardware-proven 2026-08-19): the on-screen TARGET BAND, step TEXT, step
progression and end-of-workout all render natively - the real Movescount interval screen. The key
was feeding the community/Komposti compiler the workout JSON directly (see compile_workout): it
returns the genuine ~2.3 KB guidance binary with the per-step target bands encoded. (The earlier
"visual can't render" belief came from compiling our own hand-written app-zone source instead, which
produced a beeps-only binary with no band.)

WORKOUT JSON (see tools/workout.py for the full schema; durations in seconds):
  {"name": "Test 5-10-5",
   "steps": [{"type": {"typeName": "warmup"},   "duration": {"durationName": "time", "value": 5},
              "target": {"targetName": "none"}},
             {"type": {"typeName": "interval"}, "duration": {"durationName": "time", "value": 10},
              "target": {"targetName": "none"}},
             {"type": {"typeName": "cooldown"}, "duration": {"durationName": "time", "value": 5},
              "target": {"targetName": "none"}}]}
The guidance binary is compiled from this JSON by the community/Komposti compiler (compile_workout),
which needs its key set (env COMPILE_KEY / tools/.compile_key / ~/.config/sommet/compile_key).
"""
import argparse
import datetime
import json
import sys
import time
import urllib.request
import urllib.error

import ambit_format as F
import custom_modes as cm
import custom_modes_write as cmw
import workout_install as WI
from ambit_pcap import FlashImage
from write_nav import (CMD_DEVICE_INFO, Link, is_ambit12, read_flash, read_memory_map,
                       send_plan, pre_write_backup_path)

GUIDANCE_TEMPLATE = 295   # 0x127, PID_RUNNER_GPS_TEMPLATE_GUIDANCE
GUIDANCE_DISP_TYPE = 15   # 0x0f
GUIDANCE_ENTRY_TYPE = 1   # Apps-entry byte0: 1=guidance, 0=generic
# The WORKOUT menu lists only the FIRST 5 native workouts (byte0 == 1) in Apps-directory order -
# HW-confirmed on André's Peak 2026-09-26, matching the firmware's 5-entry collector
# (FUN_00053c02). A 6th installs fine but can never be picked, so nothing here adds one.
WORKOUT_MENU_MAX = 5


class MenuFull(Exception):
    """The WORKOUT menu already holds WORKOUT_MENU_MAX native workouts."""
    def __init__(self, workouts):
        super().__init__(f"the WORKOUT menu is full ({len(workouts)} of {WORKOUT_MENU_MAX}): "
                         f"{workouts}")
        self.workouts = workouts


def native_names(entries):
    """Names of the native workouts among decoded Apps entries, in menu order."""
    return [e.get("name") for e in entries if e.get("reserved") == GUIDANCE_ENTRY_TYPE]


def without_native(entries, name):
    """`entries` minus the native workout `name`. Only native entries go, and only when no generic
    Suunto App sits after them: sport-mode App displays point at generic apps by position, so
    removing an entry in front of one would re-point that display at a different app."""
    idx = next((i for i, e in enumerate(entries) if e.get("name") == name), None)
    if idx is None:
        raise ValueError(f"no workout named {name!r} on the watch")
    if entries[idx].get("reserved") != GUIDANCE_ENTRY_TYPE:
        raise ValueError(f"{name!r} is a Suunto App, not a native workout - not removed")
    later_apps = [e.get("name") for e in entries[idx + 1:]
                  if e.get("reserved") != GUIDANCE_ENTRY_TYPE]
    if later_apps:
        raise ValueError(f"Suunto Apps after {name!r} would shift position ({later_apps}) - "
                         "not removed")
    return entries[:idx] + entries[idx + 1:]

def remap_rules(decoded, before, after):
    """Make every sport mode's rules follow their workout by name after the Apps list changed:
    a RULE points at an app by POSITION (RuleIdx), so taking one workout out moves the ones
    after it up and the rule would run another workout (Codex review #8, 2026-12-18: replacing
    a workout when the menu is full). A rule whose workout is gone is dropped; a rule whose
    position we can't name is left as it was. Same idea as training_calendar.auto_start_rules."""
    old_names = {i: e.get("name") for i, e in enumerate(before)}
    now_at = {}
    for i, e in enumerate(after):
        now_at.setdefault(e.get("name"), i)
    for mode in decoded["exercise_modes"]:
        rules = []
        for r in mode.get("Rules") or []:
            name = old_names.get(r.get("RuleIdx"))
            if name is None:
                rules.append(r)
            elif name in now_at:
                rules.append(dict(r, RuleIdx=now_at[name]))
        if mode.get("Rules") is not None or rules:
            mode["Rules"] = rules


# The native guidance screen only prints a step label when the step carries a `text` - a step
# with no text renders blank (hardware-confirmed 2026-08-20: a no-text workout showed no words).
# So fill any blank step with its phase word, giving every step a visible label by default -
# matching how Movescount filled it: the step's own name.
#
# Localized: the labels are a variable keyed by the watch's own language (Units.Language) so a
# watch set to e.g. Portuguese shows native phase words, not hardcoded English. English is the
# fallback for any language not yet in the table; add a language by dropping in its four words.
# Units.Language enum (watch setting) -> short code (android AmbitPersonalSettingsReader.ts).
UNITS_LANGUAGE_CODES = {0: "da", 1: "de", 2: "en", 3: "es", 4: "fr", 5: "it", 6: "nl", 7: "no",
                        8: "pt", 9: "fi", 10: "sv", 11: "zh", 12: "ja", 13: "ko", 14: "cs",
                        15: "pl", 16: "ru"}

PHASE_LABELS_BY_LANG = {
    # Same words as the editors' step types (Warm up / Cool down), so what you pick is what shows.
    "en": {"warmup": "Warm up", "interval": "Interval", "recovery": "Recovery",
           "rest": "Rest", "cooldown": "Cool down"},
    # Add a language's four exact Suunto words to localize it, e.g.
    #   "pt": {"warmup": "Aquecimento", "interval": "Intervalo", "recovery": "Recuperacao",
    #          "rest": "Descanso", "cooldown": "Arrefecimento"},
    # until then any non-English watch falls back to English (safe, just not localized).
}
DEFAULT_LANG = "en"


def phase_labels(lang=None):
    """The phase-word label set for a watch language code, English if it's not in the table."""
    return PHASE_LABELS_BY_LANG.get(lang or DEFAULT_LANG, PHASE_LABELS_BY_LANG[DEFAULT_LANG])


def read_watch_language(link):
    """Read the watch's Units.Language so default step labels match its language. Returns a code
    like 'en'/'pt' (or None if it can't be read - callers fall back to English)."""
    try:
        import settings_write as SW
        from write_nav import schema_for_link
        pid = getattr(link, "opened_product_id", None)
        descriptor = schema_for_link(link)
        r = SW.read_all(link.command(SW.CMD_SETTINGS_READ, b"\0\0\0\0"), descriptor, pid)
        value = r.get("settings", {}).get("language", {}).get("value")
        return UNITS_LANGUAGE_CODES.get(value)   # int enum -> "en"/"pt"/... (None if unknown)
    except Exception:
        return None


def with_default_labels(workout, lang=None):
    """Return a copy of the workout where every real (non-repeat) step that has no `text` gets
    its phase word (in the watch's language) as the on-watch label, so no step renders blank."""
    import copy
    labels = phase_labels(lang)
    wk = copy.deepcopy(workout)
    for s in wk.get("steps", []):
        t = (s.get("type") or {}).get("typeName")
        if t in ("repeatStart", "repeatEnd"):
            continue
        if not (s.get("text") or "").strip():
            s["text"] = labels.get(t, (t or "Step").capitalize())
    return wk


# Our workout JSON's target units (the Suunto App-Zone script units - builder, editors, app-based
# workouts, intervals.icu import) -> the SI units the compiled guidance program compares against.
# Read from its bytecode (2026-09-26): it converts the live value raw -> display -> SI, e.g.
# SUUNTO_HR * 1/60, SUUNTO_PACE (raw s/km) * 1/60 * 0.06, SUUNTO_SPEED (raw m/s) * 3.6 / 3.6.
SI_FACTOR = {
    "hr": 1 / 60,        # bpm -> beats per second
    "cadence": 1 / 60,   # rpm -> revolutions per second
    "speed": 1 / 3.6,    # km/h -> m/s
    "pace": 0.06,        # min/km (decimal) -> s/m
    # "power": watts either way
}
# Step ends too (same bytecode read): energy compared in joules, HR thresholds per second (the
# compiler itself negates the value for "hr_below"). Time (s), distance (m), lap: already SI.
SI_DURATION_FACTOR = {
    "energy": 4184.0,    # kcal -> J
    "hr_above": 1 / 60,  # bpm -> beats per second
    "hr_below": 1 / 60,
}


def with_si_units(workout):
    """Copy with every target range and step-end value converted to the SI units the compiled
    guidance program compares against (SI_FACTOR, SI_DURATION_FACTOR). Sent unconverted, HR went in 60x too high - the live value was always
    "below min", the alarm fired all run and the band showed nonsense (André, 2026-09-26: "134-204"
    for a 126-157 walk, "255" for a 158-166 jog); pace, speed and cadence had the same class of bug.
    Real captured Suunto workout JSON (marguslt gist) carries HR the same way (124 bpm = 2.0667)."""
    import copy
    wk = copy.deepcopy(workout)
    for s in wk.get("steps", []):
        target = s.get("target") or {}
        factor = SI_FACTOR.get(target.get("targetName"))
        if factor and "valueRange" in target:
            rng = target["valueRange"]
            rng["min"] = rng["min"] * factor
            rng["max"] = rng["max"] * factor
        duration = s.get("duration") or {}
        # A lap step counts Lap presses: the program ends it once the lap count has risen by
        # `value`. With no value (what the editors sent) that is 0 presses, so the step ended
        # by itself - real, 2026-10-04 (André's pool swim): every "until Lap" step lasted about
        # 1 s. One press is what "until Lap" means - hardware-confirmed the same day on his
        # Ambit3 Sport ("crawl 50m appears, press lap, descanso 45 appears").
        if duration.get("durationName") == "lap" and not duration.get("value"):
            duration["value"] = 1
        dfactor = SI_DURATION_FACTOR.get(duration.get("durationName"))
        if dfactor and "value" in duration:
            duration["value"] = duration["value"] * dfactor
    return wk


def step_sequence(workout):
    """The workout's real steps in the order the watch runs them, repeat blocks expanded - the
    same numbering the compiled program's step counter uses."""
    seq, stack = [], []
    for step in workout.get("steps", []):
        t = (step.get("type") or {}).get("typeName")
        if t == "repeatStart":
            stack.append((int(step["type"].get("value", 1)), []))
        elif t == "repeatEnd":
            count, block = stack.pop()
            (stack[-1][1] if stack else seq).extend(block * count)
        else:
            (stack[-1][1] if stack else seq).append(step)
    return seq


def light_choices(workout):
    """Per-step backlight choices from each step's `notify` (the builder's per-step checkboxes):
    `light` - flash when the step starts (default on), `limitLight` - flash together with the
    out-of-limits alarm while outside the step's target (default off). The finish screen flashes
    if any step start does. Beeps aren't configurable: Suunto's own (melody on step change and
    finish, two quick beeps when out of limits)."""
    seq = step_sequence(workout)
    start = [i for i, s in enumerate(seq) if (s.get("notify") or {}).get("light", True)]
    limits = [i for i, s in enumerate(seq)
              if (s.get("notify") or {}).get("limitLight", False)
              and (s.get("target") or {}).get("targetName", "none") != "none"]
    return {"on_step_start": start, "on_limits": limits, "on_finish": bool(start),
            "expected_total": len(seq)}


def with_lights(binary, workout):
    """(binary, flashes): the compiled guidance binary with the backlight flashes the workout asks
    for (light_choices) - the compiler emits only beeps, easy to miss with headphones on (André,
    2026-09-26). If the binary isn't the template iamrule_code.py knows, it's returned unchanged
    with a warning - never an unvalidated patch."""
    import iamrule_code
    # iamrule_code reads the IAMRULE header, so give it the magic when the compiler left it off
    # (it did until 2026-10-05; by 2026-10-09 the same compiler returned the magic itself).
    binary = bytes(binary)
    if binary[:8] != b"IAMRULE\0":
        binary = b"IAMRULE\0" + binary
    try:
        patched, flashes = iamrule_code.add_lights(binary, **light_choices(workout))
    except ValueError as e:
        print(f"guided_workout: backlight flashes skipped ({e}); using the compiler's binary",
              file=sys.stderr)
        patched, flashes = binary, 0
    # Steps keep running with no heart rate (no belt, a dry belt, a dropout) - see
    # iamrule_code.tolerate_missing_hr.
    try:
        patched, _ = iamrule_code.tolerate_missing_hr(patched)
    except ValueError as e:
        print(f"guided_workout: no-HR fallback skipped ({e})", file=sys.stderr)
    return list(patched), flashes


def compile_workout(workout, lang=None):
    """Workout JSON -> compiled {name, activityId, binary, ruleId} = the GENUINE native guidance
    binary, by POSTing the workout JSON straight to the community/Komposti compiler.

    This is the real Movescount guidance-compilation path (hardware-proven 2026-08-19): the compiler
    parses the workout JSON and returns a ~2.3 KB IAMRULE guidance binary with `INTERVAL_DURATION_
    ELAPSED` and every per-step TARGET BAND encoded, so the firmware draws the native interval step
    screen - target band + step text + step progression + end-of-workout - not just beeps. It is the
    SAME compiler WorkoutSyncer.java uploaded to (<Type>guidance</Type>, <Source>=workout JSON); we
    just feed it JSON instead of our old hand-written app-zone source (which produced a tiny
    beeps-only binary and no band - that was the whole miss). Needs the compiler key (env COMPILE_KEY
    / tools/.compile_key / ~/.config/sommet/compile_key, all gitignored)."""
    import workout as W
    if not W.COMPILE_KEY or W.COMPILE_KEY == "***REMOVED***":
        raise SystemExit(
            "no compiler key. The guidance binary is produced by the community/Komposti compiler; "
            "provide its x-functions-key via env COMPILE_KEY, tools/.compile_key, or "
            "~/.config/sommet/compile_key (all gitignored - never commit it).")
    activity_id = workout.get("activityId", 3)
    workout = with_default_labels(workout, lang)  # blank step -> phase word in the watch's language
    workout = with_si_units(workout)  # target/step-end units -> the SI units the program compares
    req = urllib.request.Request(
        W.COMPILE_URL, data=json.dumps(workout).encode("utf-8"), method="POST",
        headers={"Content-Type": "text/plain", "x-functions-key": W.COMPILE_KEY})
    # 45 s: the compiler is an Azure function that can take a while to wake up.
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            j = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise SystemExit(f"guidance compile failed: HTTP {e.code}: "
                         f"{e.read().decode('utf-8', 'replace')[:200]}") from None
    except urllib.error.URLError as e:
        raise SystemExit("couldn't reach the compiler (ambitappscompiler.azurewebsites.net) - "
                         f"the guidance binary needs an internet connection. ({e.reason})") from None
    except (TimeoutError, OSError) as e:
        # A timeout while READING the answer is not a URLError (2026-10-22): it used to escape,
        # and the Workout Builder page waited forever.
        raise SystemExit("the compiler (ambitappscompiler.azurewebsites.net) didn't answer in "
                         f"time - try again in a minute. ({e})") from None
    except ValueError as e:
        raise SystemExit(f"the compiler sent back something that isn't a compiled workout ({e})") from None
    if not isinstance(j, dict) or not j.get("binary"):
        raise SystemExit("the compiler sent back something that isn't a compiled workout: "
                         f"{str(j)[:200]}")
    binary, light_sites = with_lights(j["binary"], workout)
    return {"name": workout["name"][:apps_name_len()], "activityId": activity_id,
            "binary": binary, "ruleId": j.get("ruleId"), "lightSites": light_sites}


# The WORKOUT menu runs the picked ROW's position in the firmware's 5-slot table, but it LISTS
# only the rows of the current sport (FUN_000581da filters on the entry's sport byte; the
# executor does not). With two sports installed the two orders differ and a pick runs another
# workout - André, 2026-10-05 (Ambit3 Peak): "05/10_W6.1 Workout", first Running row, ran the
# swim test that sat first in storage ("1/3 1' easy swim"). It had worked until then only
# because every running workout happened to precede the swim. The filter treats a sport byte
# < 2 as "every mode" (FUN_000581da and FUN_000597a6 both test `< 2 || == mode`), so this is
# what every native workout gets: each mode lists all five in storage order, row == slot, and
# the user picks by name. Hardware-confirmed the same evening: W6.1 -> "Brisk Walk 1/6".
ANY_MODE_ACTIVITY = 1

# Every binary the community compiler returns carries ruleId 0 and the symbol "rule0" (a real
# Movescount compile carried a unique id, e.g. rule10058938). The watch resolves the workout picked
# Movescount compile carried a unique id, e.g. rule10058938). Stamping a unique id per installed
# workout was tried first for the swim-instead-of-run mix-up above and did NOT fix it (the watch
# picks by slot position, see ANY_MODE_ACTIVITY) - kept because a real install never shared an
# id and the exercise log records it (FUN_0003bba6 writes it to the log header). The symbol is
# rewritten in place, so the id must keep "rule<id>" the same length as "rule0": one digit,
# 1..9 - plenty for a WORKOUT menu of 5.
RULE_ID_OFFSET = 12   # u32 in the magic-less binary: ver(4) outFmtDiv(4) one(4) ruleId(4)


def with_rule_id(binary, rule_id):
    """The compiled binary, WITHOUT the IAMRULE magic, with its ruleId u32 and "rule<N>" symbol
    set to `rule_id` (1..9). Takes the binary with or without the magic: the community compiler
    returned it magic-less with ruleId 0 until 2026-10-05 and WITH the magic and a large ruleId
    (11000001, symbol still "rule0") by 2026-10-09 - the first plug-in sync crashed on the old
    "must be rule0, no magic" check. Whatever it carries, our own 1..9 id goes in (the installed
    set must stay unique, and apps.decode reads that u32 back). Raises if the symbol isn't the
    one-digit "rule<d>" shape the in-place rewrite needs."""
    import re
    import struct
    if not 1 <= int(rule_id) <= 9:
        raise ValueError(f"rule id {rule_id} must be 1..9 (the symbol is patched in place)")
    b = bytearray(binary)
    if b[:len(b"IAMRULE\0")] == b"IAMRULE\0":
        b = b[len(b"IAMRULE\0"):]
    symbols = re.findall(rb"rule\d\0", bytes(b))
    if len(symbols) != 1:
        raise ValueError("binary has no single one-digit rule<N> symbol - not patched")
    struct.pack_into("<I", b, RULE_ID_OFFSET, int(rule_id))
    return bytes(b).replace(symbols[0], b"rule%d\0" % int(rule_id))


def free_rule_id(entries):
    """The lowest id in 1..9 no entry on the watch uses (apps.decode's ruleId field). None if
    all nine are taken, which a 5-workout menu never reaches."""
    used = {e.get("ruleId") for e in entries}
    return next((i for i in range(1, 10) if i not in used), None)


def restamp_rule_ids(entries):
    """(entries, repaired): the same decoded entries (with _raw_block) where every native
    workout gets the any-mode sport byte (ANY_MODE_ACTIVITY) and, if its rule id is 0 or shared
    with an earlier entry, a free one - its block rebuilt with a fresh marker. Repairs watches
    synced before 2026-10-05 (per-sport bytes, rule0 everywhere); a generic Suunto App is never
    touched. `repaired` lists (name, rule id)."""
    import apps
    import struct
    import workout_install as WI
    out, seen, renamed = [], set(), []
    for e in entries:
        e = dict(e)
        rid = e.get("ruleId")
        if e.get("reserved") == GUIDANCE_ENTRY_TYPE and e.get("activityId") != ANY_MODE_ACTIVITY:
            blk = e["_raw_block"]
            e["_raw_block"] = bytes([GUIDANCE_ENTRY_TYPE, ANY_MODE_ACTIVITY, blk[2]]) + blk[3:]
            e["activityId"] = ANY_MODE_ACTIVITY
            renamed.append((e.get("name"), rid))
        if e.get("reserved") == GUIDANCE_ENTRY_TYPE and (not rid or rid in seen):
            new = free_rule_id(out + entries[len(out):])
            if new is not None:
                try:
                    binary = with_rule_id(e["binary"], new)
                except ValueError:
                    binary = None
                if binary is not None:
                    blk = e["_raw_block"]
                    e["_raw_block"] = (bytes([GUIDANCE_ENTRY_TYPE, ANY_MODE_ACTIVITY,
                                              apps.entry_checksum(binary)])
                                       + blk[3:3 + apps.NAME_LEN] + apps.MAGIC + binary)
                    e["binary"], e["ruleId"], rid = binary, new, new
                    renamed.append((e.get("name"), new))
        if rid:
            seen.add(rid)
        out.append(e)
    return out, renamed


def apps_name_len():
    import apps
    return apps.NAME_LEN - 1


def guidance_display():
    """The native guided-workout display (no fields): its presence + the workout's guidance
    Apps flag surface the workout in the [Next]-3s WORKOUT menu, dormant until selected."""
    return {"Template": GUIDANCE_TEMPLATE, "TemplateName": "PID_RUNNER_GPS_TEMPLATE_GUIDANCE",
            "Type": GUIDANCE_DISP_TYPE, "Fields": []}


def mode_activity_id(decoded, mode_name):
    """The sport mode's ActivityID. Still read to fail fast on an unknown mode name; the entry
    header no longer carries it (ANY_MODE_ACTIVITY) - per-sport listing (HW 2026-09-26: Bike
    and Swim tests only under Cycling / Pool swimming) ran the wrong workout once two sports
    were installed, see the ANY_MODE_ACTIVITY note."""
    return decoded["exercise_modes"][find_mode_index(decoded, mode_name)]["Settings"]["ActivityID"]


def find_mode_index(decoded, name):
    for i, m in enumerate(decoded["exercise_modes"]):
        if (m.get("Settings", {}).get("Name") or "").lower() == name.lower():
            return i
    names = [m.get("Settings", {}).get("Name") for m in decoded["exercise_modes"]]
    raise SystemExit(f"no sport mode named {name!r}; this watch has: {names}")


def build_regions(current_custom_modes, current_apps, workout, mode_name, append=False, lang=None,
                  replace=None, ignore_menu_limit=False):
    """Returns (new_apps_bytes, new_custom_modes_bytes). Adds ONE guidance workout: the compiled
    binary into the Apps region (byte0=1) and a guidance display into the sport mode (no RULE -
    see the note below on why).

    append=False (default): the Apps region is reset to JUST this workout (the original, proven
    single-install recipe). append=True: keep every app already on the watch and add this workout
    to the end - so several guided workouts stack in the same mode's WORKOUT menu (the firmware
    lists them all) and existing apps survive. In append mode a guidance display that's already
    on the mode is reused, not duplicated.

    Append only installs a workout the menu can show: with WORKOUT_MENU_MAX natives already
    there it raises MenuFull (the caller asks which to replace) - `replace` names the native
    workout to take out first (without_native's guards apply)."""
    existing = WI.apps_entries_with_raw_blocks(current_apps) if append else []
    before = list(existing)
    if replace:
        existing = without_native(existing, replace)
    if append and not ignore_menu_limit and len(native_names(existing)) >= WORKOUT_MENU_MAX:
        raise MenuFull(native_names(existing))
    decoded = cm.decode(current_custom_modes)
    activity_id = mode_activity_id(decoded, mode_name)  # before the compile: fail fast on a bad mode
    compiled = compile_workout(workout, lang)
    compiled["activityId"] = ANY_MODE_ACTIVITY  # listed in every mode: row == slot (see above)
    rule_id = free_rule_id(existing)
    if rule_id is None:
        raise ValueError("no free rule id (1..9) left among the installed workouts")
    compiled["binary"] = with_rule_id(compiled["binary"], rule_id)
    new_apps = WI.build_apps_region(existing, compiled, entry_type=GUIDANCE_ENTRY_TYPE)

    if replace:
        remap_rules(decoded, before, WI.apps_entries_with_raw_blocks(new_apps))
    mode_index = find_mode_index(decoded, mode_name)
    mode = decoded["exercise_modes"][mode_index]
    has_guidance_display = any(d.get("Template") == GUIDANCE_TEMPLATE
                               for d in mode.get("Displays", []))
    if has_guidance_display and not append:
        raise SystemExit(f"{mode_name!r} already has a guidance display - restore first "
                         "(this tool installs one workout at a time), or use --append.")
    if has_guidance_display:
        pass  # append: the mode already surfaces the WORKOUT menu, just add the app
    # ONLY the guidance display goes into the mode - NO rule in the RULES list. That was the
    # gating bug (2026-08-19, hardware-confirmed): a rule in RULES is an ACTIVE engine slot, so
    # the workout ran on every recording and beeped even when unselected. Dropping it makes the
    # workout DORMANT until picked from the WORKOUT menu: the Apps-entry guidance flag (byte0=1)
    # + this display are what surface it; the firmware activates it only on selection - clean,
    # native, menu-gated audio guidance.
    if not has_guidance_display:
        mode.setdefault("Displays", []).append(guidance_display())
    new_custom_modes = cmw.build_custom_modes_body(decoded, decoded.get("format_type", 2))
    return new_apps, new_custom_modes, compiled["name"], mode_name


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workout", nargs="?", help="workout JSON file (see this file's docstring)")
    ap.add_argument("--mode", help="sport mode name to install into (e.g. Running)")
    ap.add_argument("--list", action="store_true", help="list guidance workouts on the watch")
    ap.add_argument("--restore", metavar="FILE", help="restore CustomModes from a backup .bin")
    ap.add_argument("--backup-to", metavar="FILE", help="where to save the pre-write backup")
    ap.add_argument("--append", action="store_true",
                    help="keep existing apps and add this workout to the mode's WORKOUT menu "
                         "(default: reset the Apps region to just this one workout)")
    ap.add_argument("--replace", metavar="NAME",
                    help="with --append: take this native workout out first (when the menu is full)")
    ap.add_argument("--ignore-menu-limit", action="store_true",
                    help="hardware experiments only: install past the 5 workouts the menu shows")
    ap.add_argument("--json", action="store_true", help="print a one-line JSON result (for the GUI)")
    ap.add_argument("--compile-only", action="store_true",
                    help="just compile the workout JSON and report the binary (no watch needed)")
    ap.add_argument("--write", action="store_true", help="actually write (else dry-run)")
    args = ap.parse_args()

    # --compile-only needs no watch at all: compile the JSON on the community compiler and report
    # the resulting guidance binary. Lets a UI show "compiled, N bytes" before an install.
    if args.compile_only:
        if not args.workout:
            ap.error("--compile-only needs a workout JSON file")
        compiled = compile_workout(json.load(open(args.workout)))
        print(json.dumps({"ok": True, "name": compiled["name"],
                          "activityId": compiled.get("activityId"),
                          "binaryBytes": len(compiled["binary"])}))
        return 0

    # Always a live link: we must READ the watch's current regions to build/list/restore. Only
    # the WRITES (send_plan, below) are gated on --write, so a no --write run is a real dry-run.
    link = Link(dry_run=False)
    link.open()
    # Poka-yoke (2026-09-02): guided workouts are an Ambit3-only feature. Ambit1/2 have no
    # native WORKOUT menu - their "workouts" are ordinary Apps the user runs - so this tool
    # would build a guidance display those watches don't understand. Refuse early with a
    # pointer to the right path rather than writing something that can't work.
    pid = getattr(link, "opened_product_id", None)
    if is_ambit12(pid):
        from write_nav import PRODUCT_IDS
        raise SystemExit(
            f"{PRODUCT_IDS.get(pid, 'this watch')} is an Ambit1/2-generation watch, which has "
            "no native WORKOUT menu. Guided workouts are Ambit3-only. On Ambit1/2 a workout is "
            "an ordinary App - install it as an app into a sport mode instead (the legacy path), "
            "not through guided_workout.py.")
    link.command(CMD_DEVICE_INFO, b"\x02\x48\x03\x00")
    mm = read_memory_map(link)
    cm_base, cm_size = mm["CustomModes"]
    apps_base, apps_size = mm["Apps"]
    current_cm = read_flash(link, cm_base, cm_size, label="CustomModes")
    current_apps = read_flash(link, apps_base, apps_size, label="Apps")

    if args.list:
        dec = cm.decode(current_cm)
        for m in dec["exercise_modes"]:
            gd = [d for d in m.get("Displays", []) if d.get("Template") == GUIDANCE_TEMPLATE]
            if gd:
                print(f"  {m['Settings']['Name']}: guidance workout installed "
                      f"({len(m.get('Rules', []))} rule(s))")
        return 0

    if args.restore:
        blob = open(args.restore, "rb").read()
        blob = blob[:cm.used_extent(blob)]   # backups are raw region reads; write only what's used
        print(f"restoring CustomModes from {args.restore} ({len(blob)} bytes)")
        if args.write:
            fi = FlashImage(); fi.write(cm_base, blob)
            send_plan(link, fi, [("CustomModes", cm_base, blob), ("t", cm_base, None)], commit=False)
            print("restored.")
        return 0

    if not args.workout or not args.mode:
        ap.error("a workout JSON and --mode are required (or use --list / --restore)")
    workout = json.load(open(args.workout))

    lang = read_watch_language(link)   # so default step labels match the watch's language
    try:
        new_apps, new_cm, wk_name, mode_name = build_regions(
            current_cm, current_apps, workout, args.mode, append=args.append, lang=lang,
            replace=args.replace, ignore_menu_limit=args.ignore_menu_limit)
    except (MenuFull, ValueError) as err:
        full = isinstance(err, MenuFull)
        if args.json:
            print(json.dumps({"ok": False, "error": str(err), "menuFull": full,
                              "workouts": err.workouts if full else [],
                              "menuMax": WORKOUT_MENU_MAX}))
            return 1
        raise SystemExit(f"{err}" + (" - pass --replace NAME to swap one out" if full else ""))

    def emit(ok, **extra):
        if args.json:
            print(json.dumps({"ok": ok, "name": wk_name, "mode": mode_name,
                              "binaryBytes": len(new_apps), **extra}))
        return 0

    if not args.json:
        print(f"workout {wk_name!r} -> {mode_name}'s WORKOUT menu "
              f"(audio-guided, dormant until selected)")
        print(f"  Apps: {len(new_apps)} B   CustomModes: {len(new_cm)} B")

    if not args.write:
        if not args.json:
            print("dry-run: pass --write to install (and --backup-to to save a restore point)")
        return emit(False, written=False, dryRun=True)

    import pathlib
    backup = str(args.backup_to or pre_write_backup_path("CustomModes_pre_workout", link))
    pathlib.Path(backup).parent.mkdir(parents=True, exist_ok=True)
    open(backup, "wb").write(current_cm)
    if not args.json:
        print(f"  backed up CustomModes -> {backup}")
    for name, base, blob in [("Apps", apps_base, new_apps), ("CustomModes", cm_base, new_cm)]:
        fi = FlashImage(); fi.write(base, blob)
        send_plan(link, fi, [(name, base, blob), ("t", base, None)], commit=False)
    if not args.json:
        print(f"installed. On the watch: {mode_name} -> [Next] 3s -> WORKOUT -> {wk_name!r}.")
    return emit(True, written=True, backup=backup)


if __name__ == "__main__":
    sys.exit(main())
