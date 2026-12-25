import { connect, disconnect, readRegion, readCustomModesRaw, writeRegion, writeCustomModesRaw, isBleTransportActive, getDeviceInfo } from '../native/AmbitUsbModule';
import { base64ToBytes, bytesToBase64 } from './Base64';
import { decode as decodeCM, encodeRegion } from './SportModeCodec';
import { decodeApps, buildAppsRegion, CompiledApp, AppEntry } from './AppsCodec';
import { resolveRegion } from './MemoryMap';
import { findModeIndex, ensureGuidanceDisplay, GUIDANCE_ENTRY_TYPE, modeActivityId, withLights } from './GuidedWorkoutCore';
import { entryLabel, installRecord, isManaged, planDiff, rebuildAppsRegion, staleKept, CalendarEntry } from './TrainingCalendarCore';
import { ANY_MODE_ACTIVITY, freeRuleId, restampRuleIds, ruleIdOf, withRuleId } from './WorkoutRuleIds';
import { backupApps } from './AppsBackup';
import { loadInstalled, saveInstalled } from './CalendarRecord';
import { t } from '../i18n';

// Orchestration for the Calendar feature (native I/O) - the Android counterpart to
// tools/training_calendar.py's sync(), reusing the same read/write/verify shape as
// AppInstall.installCompiledApp. On sync: every managed "...dd/mm..." entry dated before today
// is erased, and every plan entry dated today or later that already has a compiled binary
// attached gets installed, all in one Apps-region rewrite + one CustomModes rewrite (adding a
// guidance display to any newly-used mode). A dated workout another device (the PC) put there
// whose day is still to come stays: each erases only its own (CalendarRecord, 2026-11-01).
//
// MANUAL COMPILE, DELIBERATELY (André, 2026-08-21 direction, matching IntervalsService.ts's
// existing policy from 2026-08-14): this app ships no compiler key and makes no automated
// compile call - the community compiler endpoint's owner flagged that as legally sensitive,
// and an earlier version that did POST automatically was removed for that reason ("do not
// reintroduce either" - see IntervalsService.ts). So a CalendarPlanEntry only carries a
// `compiled` binary once the USER has pasted the workout JSON into the compiler site
// themselves and imported the result back (IntervalsService.parseCompiledApp handles that
// import already, reused as-is here). An entry with no `compiled` yet is real and stays in the
// plan, just not synced - reported back as `pendingCompile`, not an error.

const CUSTOM_MODES_SIZE = 12288;

export interface CalendarPlanEntry extends CalendarEntry {
  compiled?: CompiledApp; // set once the user has pasted-and-imported the compiled result
  // The structured workout: lets a pending entry regenerate its compiler JSON (IntervalsWorkouts),
  // and gives syncCalendar each step's backlight choices (notify.light / notify.limitLight), which
  // it splices into `compiled` at install time (GuidedWorkoutCore.withLights).
  workout?: import('./WorkoutSource').Workout;
}

export interface SyncState {
  phase: 'idle' | 'connecting' | 'reading' | 'writingApps' | 'writingModes' | 'verifying' | 'done' | 'error';
  error?: string;
}

export interface SyncResult {
  removed: string[];
  added: string[];
  pendingCompile: string[]; // plan entries that are due but have no compiled binary yet
  displaysAdded: string[];
  waiting: string[];        // upcoming plan entries past the WORKOUT menu's 5 slots
  othersKept: string[];     // another device's upcoming workouts, left on the watch
  failed: { name: string; error: string }[]; // not installed: names a mode this watch lacks
}

function u16(b: Uint8Array, o: number) { return b[o] | (b[o + 1] << 8); }
function u32(b: Uint8Array, o: number) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }
function appsUsedLength(probe: Uint8Array): number {
  if (probe.length < 8) return 0;
  const n = u16(probe, 0);
  const tableLen = 4 + 4 * (n + 1);
  if (n === 0 || n > 1000 || tableLen > probe.length) return 0;
  return u32(probe, 4 + 4 * n);
}
function bytesEqualPrefix(a: Uint8Array, b: Uint8Array, len: number): boolean {
  for (let i = 0; i < len; i++) if (a[i] !== b[i]) return false;
  return true;
}

/** A region that legitimately holds no apps: unwritten flash (all 0xFF header) or a valid
 * num_entries==0 directory. Any other probe that yields no decodable entries is a suspect read. */
function isCleanEmpty(probe: Uint8Array): boolean {
  if (probe.length < 4) return true;
  if (probe[0] === 0xff && probe[1] === 0xff) return true; // unwritten flash
  return u16(probe, 0) === 0;                              // a real empty directory
}

/** Read + decode the App Zone, re-reading when a read decodes to empty but the region does NOT
 * look genuinely empty - a glitchy read must never be believed, because syncCalendar rewrites the
 * WHOLE region and an empty "existing" would wipe apps that are really on the watch. `raw` is
 * the bytes read (the used extent, or the first block when there is none), for the copy taken
 * before the write. */
async function readExistingAppsStable(base: number): Promise<{ existing: AppEntry[]; raw: Uint8Array }> {
  let last: { existing: AppEntry[]; raw: Uint8Array } = { existing: [], raw: new Uint8Array(0) };
  for (let attempt = 0; attempt < 3; attempt++) {
    const probe = base64ToBytes(await readRegion(base, 8192));
    const usedLen = appsUsedLength(probe);
    const region = usedLen > 0 ? base64ToBytes(await readRegion(base, usedLen)) : new Uint8Array(0);
    const existing = decodeApps(region);
    last = { existing, raw: usedLen > 0 ? region : probe };
    if (existing.length > 0 || isCleanEmpty(probe)) return last;     // trustworthy result
    await new Promise<void>((r) => setTimeout(() => r(), 300));     // suspect empty - re-read
  }
  return last;
}

/** Diffs `plan` against what's on the watch and, if `write` is true, applies it: erases every
 * expired managed entry and installs every due entry that already has a compiled binary. A
 * dry-run (write=false) still reads the watch and computes the real diff, just doesn't write -
 * same "always a real dry-run" shape as guided_workout.py's --write gate. */
export async function syncCalendar(
  plan: CalendarPlanEntry[], today: Date, write: boolean, onState: (s: SyncState) => void,
): Promise<SyncResult | null> {
  const overBle = isBleTransportActive();
  onState({ phase: overBle ? 'reading' : 'connecting' });
  if (!overBle) {
    try { await connect(); }
    catch (e: any) { onState({ phase: 'error', error: e?.message ?? 'Connection to the watch failed' }); return null; }
  }
  try {
    onState({ phase: 'reading' });
    // A Kailash has no training plans: its memory map declares no TrainingProgram region, and
    // on 2026-11-26 André's Kailash refused the App Zone read and the card write over Bluetooth
    // (the desktop's automatic sync had sent them). Nothing is read or written. Same rule as the
    // desktop's DeviceCapabilities.supportsTrainingPlans and server.py linked_is_kailash.
    let model = '';
    try { model = (await getDeviceInfo()).model ?? ''; } catch { /* unknown: the checks below decide */ }
    if (model === 'Hoopoe') {
      onState({ phase: 'error', error: t.workoutCalendarKailashNoPlans });
      return null;
    }
    const apps = await resolveRegion('Apps');
    if (!apps) { onState({ phase: 'error', error: 'This watch has no App Zone (Apps) region.' }); return null; }

    // Read the App Zone, guarding against a transient/garbled read: a glitchy read that decodes
    // to "empty" must never be trusted for a write, or the whole-region rewrite would WIPE apps
    // that are actually on the watch (observed once during a heavy multi-watch session, 2026-08-27).
    // A genuinely empty region is either unwritten flash (0xFF) or a valid num_entries==0 header;
    // anything else that fails to decode is suspect, so re-read before believing it.
    const { existing, raw: appsBefore } = await readExistingAppsStable(apps.base);

    // What this tablet put on this watch: only those, and past ones, are erased (CalendarRecord).
    let serial = '';
    try { serial = (await getDeviceInfo()).serial ?? ''; } catch { /* no record: nothing is its own */ }
    const mine = await loadInstalled(serial);
    const planLabels = new Set(plan.map((e) => entryLabel(e.date, e.workoutName)));

    const diff = planDiff(existing, plan, today, undefined, mine);
    const { waiting, othersKept } = diff;
    let { keptRawBlocks } = diff;
    const toAdd = [...diff.toAdd];
    let cmDecoded = decodeCM(base64ToBytes(await readCustomModesRaw()));

    // What the sync installs for an entry: its compiled workout under its label, with the
    // step backlight flashes (the compiler emits only beeps) and the any-mode sport byte - the
    // watch runs a pick by its slot, so a per-sport byte ran another sport's workout once two
    // sports were installed (WorkoutRuleIds). Its rule id is handed out at install.
    const prepared = (e: CalendarPlanEntry): CompiledApp => {
      const [binary] = e.workout ? withLights(e.compiled!.binary, e.workout) : [e.compiled!.binary];
      return { ...e.compiled!, binary, name: entryLabel(e.date, e.workoutName), activityId: ANY_MODE_ACTIVITY };
    };
    // The mode is still looked up: an unknown one fails here rather than on the watch.
    const installable = (e: CalendarPlanEntry): CompiledApp => {
      modeActivityId(cmDecoded, e.mode);
      return prepared(e);
    };
    // An entry edited under the same date and name keeps its label, so planDiff keeps the old
    // workout; replace every kept one whose bytes differ from what the plan now holds.
    const byLabel = new Map<string, CalendarPlanEntry>();
    for (const e of [...plan].sort((a, b) => a.date.localeCompare(b.date))) {
      const label = entryLabel(e.date, e.workoutName);
      if (!byLabel.has(label)) byLabel.set(label, e);
    }
    const hasMode = (name: string) => {
      try { findModeIndex(cmDecoded, name); return true; } catch { return false; }
    };
    // An edited workout whose new version can't go on (its sport mode isn't on this watch)
    // keeps the version already there: it used to be taken off first and then skipped, so the
    // watch lost it (Codex round 2, N2). The desktop puts the old block back the same way.
    const stale = staleKept(existing, keptRawBlocks, (label) => {
      const e = byLabel.get(label);
      return e?.compiled && hasMode(e.mode) ? installable(e).binary : null;
    });
    if (stale.length) {
      const goes = new Set(stale.map((e) => e.rawBlock));
      keptRawBlocks = keptRawBlocks.filter((b) => !goes.has(b));
      for (const e of stale) toAdd.push(byLabel.get(e.name)!);
    }
    const kept = new Set(keptRawBlocks);
    // Expired or removed from the plan; one moved back to waiting is reported under `waiting`.
    const removed = existing.filter((e) => isManaged(e.name) && !kept.has(e.rawBlock)
      && !waiting.includes(e.name)).map((e) => e.name);

    // A workout naming a sport mode this watch doesn't have (renamed, deleted, or a plan made
    // for another watch) is left out and reported; the others still go on (desktop
    // training_calendar: Codex review #19 - one such mode used to stop the whole sync).
    const failed: { name: string; error: string }[] = [];
    // The edits held back above: the old version stays, and the list says why the new one didn't go.
    // Only compared, so `prepared`: installable() throws on the missing mode and ended the sync.
    for (const e of staleKept(existing, keptRawBlocks, (label) => {
      const p = byLabel.get(label);
      return p?.compiled && !hasMode(p.mode) ? prepared(p).binary : null;
    })) {
      failed.push({ name: e.name,
        error: `edit not sent, no sport mode named ${JSON.stringify(byLabel.get(e.name)!.mode)} on this watch` });
    }
    const ready = toAdd.filter((e) => (e as CalendarPlanEntry).compiled).filter((e) => {
      if (hasMode(e.mode)) return true;
      failed.push({ name: entryLabel(e.date, e.workoutName),
        error: `no sport mode named ${JSON.stringify(e.mode)} on this watch` });
      return false;
    });
    const pendingCompile = toAdd.filter((e) => !(e as CalendarPlanEntry).compiled)
      .map((e) => entryLabel(e.date, e.workoutName));

    // Workouts installed before the any-mode byte and per-install rule ids get both now, as the
    // region is rewritten anyway (desktop guided_workout.restamp_rule_ids).
    let currentList = restampRuleIds(existing.filter((e) => kept.has(e.rawBlock))).entries;
    let newAppsBytes: Uint8Array | null = null;
    const added: string[] = [];
    for (const e of ready as CalendarPlanEntry[]) {
      const compiled = installable(e);
      const ruleId = freeRuleId(currentList.map((x) => ruleIdOf(x.binary)));
      if (ruleId == null) {
        onState({ phase: 'error', error: 'No free workout id (1-9) left on the watch.' }); return null;
      }
      compiled.binary = withRuleId(compiled.binary, ruleId);
      newAppsBytes = buildAppsRegion(currentList.map((x) => x.rawBlock), compiled, GUIDANCE_ENTRY_TYPE);
      currentList = decodeApps(newAppsBytes);
      added.push(compiled.name!);
    }
    if (newAppsBytes === null) newAppsBytes = rebuildAppsRegion(currentList.map((x) => x.rawBlock));
    if (newAppsBytes.length > apps.size) {
      onState({ phase: 'error', error: 'The Apps region would overflow - the plan has too much installed at once.' });
      return null;
    }

    // Ensure every mode named by a kept-or-added entry has the guidance display.
    const modesNeeded = new Set<string>();
    for (const e of plan) if (e.date >= isoDate(today)) modesNeeded.add(e.mode);
    for (const e of ready as CalendarPlanEntry[]) modesNeeded.add(e.mode);
    const displaysAdded: string[] = [];
    for (const modeName of [...modesNeeded].sort()) {
      if (!hasMode(modeName)) continue;   // reported in `failed` above
      const idx = findModeIndex(cmDecoded, modeName);
      const { decoded, added: wasAdded } = ensureGuidanceDisplay(cmDecoded, idx);
      cmDecoded = decoded;
      if (wasAdded) displaysAdded.push(modeName);
    }
    // Sport modes are written only when a guidance display was added (same as the desktop sync).
    const cmImage = displaysAdded.length ? encodeRegion(cmDecoded, CUSTOM_MODES_SIZE) : null;

    const result: SyncResult = { removed, added, pendingCompile, displaysAdded, waiting, othersKept, failed };
    if (!write) { onState({ phase: 'done' }); return result; }

    // A copy of the workout list first; no copy, no write (the sport modes get theirs in
    // writeCustomModesRaw).
    await backupApps(appsBefore);
    onState({ phase: 'writingApps' });
    if (!await writeRegion(apps.base, bytesToBase64(newAppsBytes), newAppsBytes.length)) {
      onState({ phase: 'error', error: 'Apps region write was not acknowledged.' }); return null;
    }
    if (cmImage) {
      onState({ phase: 'writingModes' });
      if (!await writeCustomModesRaw(bytesToBase64(cmImage))) {
        onState({ phase: 'error', error: 'Sport-mode write was not acknowledged.' }); return null;
      }
    }

    onState({ phase: 'verifying' });
    const appsBack = base64ToBytes(await readRegion(apps.base, newAppsBytes.length));
    if (!bytesEqualPrefix(appsBack, newAppsBytes, newAppsBytes.length)) {
      onState({ phase: 'error', error: 'Apps region read back different bytes than written.' }); return null;
    }
    // Record ownership only after the watch returns the expected Apps bytes.
    await saveInstalled(serial, installRecord(decodeApps(newAppsBytes).map((e) => e.name), planLabels, mine))
      .catch(() => { /* next sync: the plan's still count as its own */ });
    if (cmImage) {
      const cmBack = base64ToBytes(await readCustomModesRaw());
      if (!bytesEqualPrefix(cmBack, cmImage, cmImage.length)) {
        onState({ phase: 'error', error: 'Sport-mode region read back different bytes than written.' }); return null;
      }
    }

    onState({ phase: 'done' });
    return result;
  } catch (e: any) {
    onState({ phase: 'error', error: e?.message ?? 'Sync failed' });
    return null;
  } finally {
    if (!overBle) await disconnect().catch(() => {});
  }
}

function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
