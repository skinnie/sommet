import React, { useEffect, useState } from 'react';
import {
  View, Text, ScrollView, TextInput, TouchableOpacity, Pressable, StyleSheet, ActivityIndicator, Alert, Linking,
} from 'react-native';
import { useRoute } from '@react-navigation/native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Card } from '../components/ui/Card';
import { useV3Theme } from '../theme/v3';
import { t, fmtDate } from '../i18n';
import { Workout } from '../services/WorkoutSource';
import { parseCompiledApp, CompiledApp, COMPILE_SITE_URL } from '../services/IntervalsService';
import { pickFile, copyText } from '../services/CatalogService';
import { CompiledPasteBox } from '../components/CompiledPasteBox';
import { readCustomModes } from '../services/CustomModesService';
import { ExerciseMode } from '../services/CustomModesReader';
import { syncCalendar, CalendarPlanEntry, SyncState, SyncResult } from '../services/TrainingCalendar';
import { withDefaultLabels, withSiUnits } from '../services/GuidedWorkoutCore';
import { readWatchMaxRestHr } from '../services/AmbitSettingsService';
import { fetchIntervalsWorkouts } from '../services/IntervalsWorkouts';
import { connectBryton, sendSchemaWorkout } from '../services/BrytonUsb';
import { sendWorkout as sendMageneWorkout } from '../services/MageneWorkout';
import { sendEdgeWorkout } from '../services/Edge500Usb';
import { ActionMenu } from '../components/ui/ActionMenu';
import { loadPlan, savePlan } from '../services/WorkoutPlanStore';
import { pushEntry, deleteEvent, newUid } from '../services/IntervalsEvents';
import {
  WorkoutStepsEditor, StepRow, PlanDevice, DEVICE_LABELS, defaultSteps, fromSchema, toWorkout,
  repeatsBalanced, fitsDevice, swimKind, fitRows,
} from '../components/WorkoutStepsEditor';

// One plan for every device (André, 2026-09-25 - desktop Training Program parity): an entry is
// made FOR a device (the step editor offers only what that device takes), and a long press on a
// plan row opens Edit / Send to <connected bike computer> / Compile for watch / Remove. Home
// passes which devices are around; opened without params it behaves as before (watch only).
// uid = permanent identity; icuEventId = its intervals.icu event; icuOwned = made in Sommet (only
// those are pushed / deleted on intervals.icu - imported ones are never deleted there).
// modePicked = the sport mode was chosen in the editor (it then wins over the mode matching the
// entry's intervals.icu sport); poolLength = the pool a swim workout's lengths were counted in.
type PlanEntry = CalendarPlanEntry & { device?: PlanDevice; uid?: string; icuEventId?: number; icuOwned?: boolean; sport?: string;
  modePicked?: boolean; poolLength?: number };
// Workout Calendar - André's locked design (2026-08-21): dated native guided workouts named
// "dd/mm_name" in the WORKOUT menu, sidestepping the unreachable native TrainingProgram flash
// region entirely (assets/Firmware/re-out/training_program_CONCLUSION.md on desktop has the
// full RE writeup). Same manual compile-and-import policy as IntervalsScreen (no compiler key
// shipped, no automated API call - TrainingCalendar.ts's own header comment has the "why").
//
// Flow: build a workout -> "Generate & open compiler" shows its JSON and opens the community
// compiler site -> paste the JSON there, compile, download the result -> "Import compiled
// workout" -> pick a date + sport mode -> "Add to Calendar". The Plan below is this screen's
// own state, saved on the phone (WorkoutPlanStore) so it survives restarts. "Sync to Watch" reads what's
// actually on the watch, erases anything dated before today, and installs whatever's next.
const SWIM_PREFS_KEY = 'workoutCalendar.swimPrefs';

export default function WorkoutCalendarScreen() {
  const theme = useV3Theme();
  const s = styles(theme);
  const route = useRoute<any>();
  const params: { watch?: boolean; bryton?: boolean; magene?: string | null; edge500?: boolean } = route.params ?? { watch: true };
  const available: PlanDevice[] = [
    ...(params.watch ? ['suunto' as const] : []),
    ...(params.bryton ? ['bryton' as const] : []),
    ...(params.magene ? ['magene' as const] : []),
    ...(params.edge500 ? ['edge500' as const] : []),
  ];
  const [device, setDevice] = useState<PlanDevice>(available[0] ?? '');
  const [rows, setRows] = useState<StepRow[]>(defaultSteps());
  const [editIndex, setEditIndex] = useState<number | null>(null);
  const [menuIndex, setMenuIndex] = useState<number | null>(null);
  const [sendMsg, setSendMsg] = useState('');
  const [sending, setSending] = useState(false);
  const isBike = device === 'bryton' || device === 'magene' || device === 'edge500';

  const [date, setDate] = useState(todayIso());
  const [modes, setModes] = useState<ExerciseMode[] | null>(null);
  const [modesLoading, setModesLoading] = useState(false);
  const [mode, setMode] = useState<string | null>(null);
  // Swimming (shared/swim_workout.js): "pool" / "open" when the chosen mode is a swim sport, the
  // pool's length, and the language of the stroke words - the last two remembered on the phone.
  const [poolLength, setPoolLength] = useState(25);
  const [swimWords, setSwimWords] = useState('en');
  useEffect(() => {
    AsyncStorage.getItem(SWIM_PREFS_KEY).then(v => {
      const p = v ? JSON.parse(v) : null;
      if (p?.poolLength > 0) setPoolLength(p.poolLength);
      if (p?.words) setSwimWords(p.words);
    }).catch(() => undefined);
  }, []);
  const saveSwimPrefs = (pool: number, words: string) =>
    AsyncStorage.setItem(SWIM_PREFS_KEY, JSON.stringify({ poolLength: pool, words })).catch(() => undefined);
  const swimOf = (modeName: string | null) => (device === 'suunto' || device === '')
    ? swimKind((modes ?? []).find(m => m.settings.name === modeName)?.settings.activityId) : '';
  const swim = swimOf(mode);
  // Picking a sport mode makes the steps fit it (a heart-rate target has no use in the pool).
  const pickMode = (modeName: string) => { setMode(modeName); setRows(r => fitRows(r, device, swimOf(modeName), poolLength)); };

  const [name, setName] = useState('My workout');

  const [generatedJson, setGeneratedJson] = useState<string | null>(null);
  const [sourceCopied, setSourceCopied] = useState(false);
  const [compiledPending, setCompiledPending] = useState<CompiledApp | null>(null);

  // intervals.icu import (a date range -> planned workouts) + which pending plan row a compile is for
  const [importStart, setImportStart] = useState(todayIso());
  const [importEnd, setImportEnd] = useState(plusDaysIso(14));
  const [importing, setImporting] = useState(false);
  const [compileTarget, setCompileTarget] = useState<number | null>(null);

  const [plan, setPlan] = useState<PlanEntry[]>([]);
  // Kept on the phone across restarts (WorkoutPlanStore); saved on every change once loaded.
  const [planLoaded, setPlanLoaded] = useState(false);
  useEffect(() => { loadPlan<PlanEntry>().then(p => { setPlan(p); setPlanLoaded(true); }); }, []);
  useEffect(() => { if (planLoaded) savePlan(plan); }, [plan, planLoaded]);
  const [brytonBusy, setBrytonBusy] = useState(false);
  const [brytonMsg, setBrytonMsg] = useState('');

  // Send the plan's intervals.icu-imported workouts (those carrying a workout schema) to a plugged
  // Bryton Aero 60 as native .fit, converted with the device's own thresholds (BrytonUsb).
  async function sendToBryton() {
    const withWorkout = plan.filter((e: any) => e.workout && e.device !== 'magene');
    if (withWorkout.length === 0) { setBrytonMsg('No intervals.icu workouts in the plan to send.'); return; }
    setBrytonBusy(true); setBrytonMsg('');
    try {
      await connectBryton();
      let ok = 0, fail = 0;
      for (const e of withWorkout) {
        try { await sendSchemaWorkout({ name: (e as any).workoutName, ...(e as any).workout }); ok++; }
        catch { fail++; }
      }
      setBrytonMsg(`Sent ${ok} to Bryton${fail ? `, ${fail} failed` : ''}.`);
    } catch (err: any) {
      setBrytonMsg(String(err?.message ?? err));
    } finally {
      setBrytonBusy(false);
    }
  }

  // intervals.icu calendar mirror (IntervalsEvents.ts = tools/intervals_events.py). Local first:
  // without intervals.icu these are no-ops. First push stores the event id; later edits update it.
  const [mirrorMsg, setMirrorMsg] = useState('');
  async function mirror(entry: PlanEntry) {
    if (!entry.icuOwned || !entry.uid || !entry.workout) return;
    try {
      const id = await pushEntry({ uid: entry.uid, date: entry.date, workout: entry.workout,
        device: entry.device, mode: entry.mode, icuEventId: entry.icuEventId });
      setMirrorMsg('');
      if (id && id !== entry.icuEventId) setPlan(p => p.map(e => (e.uid === entry.uid ? { ...e, icuEventId: id } : e)));
    } catch (e: any) { setMirrorMsg(`intervals.icu: ${e?.message ?? e}`); }
  }
  async function unmirror(entry?: PlanEntry) {
    if (!entry?.icuOwned || !entry.icuEventId) return;
    try { await deleteEvent(entry.icuEventId); setMirrorMsg(''); }
    catch (e: any) { setMirrorMsg(`intervals.icu: ${e?.message ?? e}`); }
  }
  // The entry's identity survives an edit (same uid + event -> update, never a second event).
  function identityFor(prev?: PlanEntry) {
    return { uid: prev?.uid ?? newUid(), icuOwned: prev ? prev.icuOwned !== false : true,
             ...(prev?.icuEventId ? { icuEventId: prev.icuEventId } : {}) };
  }

  // Send one plan entry (or all of them) to a bike computer - the long-press menu's "Send to …".
  async function sendEntry(target: 'bryton' | 'magene' | 'edge500', e: PlanEntry): Promise<boolean> {
    if (!e.workout) return false;
    // Garmin Edge 500: a FIT workout into Garmin/NewFiles (absolute targets, no conversion).
    if (target === 'edge500') { await sendEdgeWorkout(e.workout, e.workoutName); return true; }
    if (target === 'bryton') {
      await connectBryton();
      await sendSchemaWorkout({ name: e.workoutName, ...(e.workout as any) });
      return true;
    }
    const r = await sendMageneWorkout(params.magene!, e.workout, e.workoutName);
    if (!r.ok) throw new Error(r.error || 'send failed');
    return true;
  }
  async function sendOne(target: 'bryton' | 'magene' | 'edge500', e: PlanEntry) {
    setSending(true); setSendMsg(`Sending “${e.workoutName}” to ${DEVICE_LABELS[target]}…`);
    try { await sendEntry(target, e); setSendMsg(`Sent “${e.workoutName}” to ${DEVICE_LABELS[target]} ✓`); }
    catch (err: any) { setSendMsg(`${DEVICE_LABELS[target]}: ${String(err?.message ?? err)}`); }
    finally { setSending(false); }
  }
  async function sendAllToMagene() {
    const list = plan.filter(e => e.workout && e.device !== 'bryton' && e.device !== 'edge500' && e.date >= todayIso());
    if (!list.length) { setSendMsg('No upcoming workouts in the plan for the Magene.'); return; }
    // The C406 keeps the workouts it's sent; send the upcoming ones, oldest first.
    setSending(true);
    let ok = 0, fail = 0;
    for (const e of [...list].sort((a, b) => a.date.localeCompare(b.date))) {
      try { await sendEntry('magene', e); ok++; } catch { fail++; }
    }
    setSending(false);
    setSendMsg(`Sent ${ok} to Magene C406${fail ? `, ${fail} failed` : ''}.`);
  }

  // The creator: a workout for `device` on `date`. Bike computers take it straight away (no
  // compile step); the watch still goes through the community compiler below.
  function addBikeEntry(sendNow: boolean) {
    const workout = toWorkout(name, rows, poolLength);
    const prev = editIndex != null ? plan[editIndex] : undefined;
    const entry: PlanEntry = { date, mode: '', workoutName: workout.name!, workout, device, ...identityFor(prev) };
    setPlan(p => (editIndex != null ? p.map((e, i) => (i === editIndex ? entry : e)) : [...p, entry]));
    setEditIndex(null);
    mirror(entry);
    if (sendNow && isBike) sendOne(device as 'bryton' | 'magene' | 'edge500', entry);
  }

  function editEntry(i: number) {
    const e = plan[i];
    setEditIndex(i);
    setDate(e.date);
    setName(e.workoutName);
    setDevice(e.device ?? (available.includes('suunto') ? 'suunto' : available[0] ?? ''));
    // The entry's own sport mode: the one picked for it, else the one matching its sport.
    const entryMode = (e.modePicked && e.mode) || (e.sport && modeForSport(e.sport)) || e.mode || mode;
    const pool = e.poolLength && e.poolLength > 0 ? e.poolLength : poolLength;
    if (entryMode) setMode(entryMode);
    setPoolLength(pool);
    if (e.workout) setRows(e.workout.steps.map(st => fromSchema(st, e.device === 'bryton' || e.device === 'magene' || e.device === 'edge500' ? '' : swimOf(entryMode || null), pool)));
  }

  const editorOk = rows.length > 0 && repeatsBalanced(rows) && fitsDevice(rows, device, swim);

  const [syncState, setSyncState] = useState<SyncState | null>(null);
  const [syncResult, setSyncResult] = useState<SyncResult | null>(null);
  const [lastSyncWasWrite, setLastSyncWasWrite] = useState(false);
  const syncBusy = syncState != null && syncState.phase !== 'done' && syncState.phase !== 'error' && syncState.phase !== 'idle';

  useEffect(() => {
    if (!params.watch) return; // sport modes live on the watch; bike computers don't need them
    setModesLoading(true);
    readCustomModes(st => { if (st.modes) setModes(st.modes); if (st.phase === 'error') setModesLoading(false); })
      .finally(() => setModesLoading(false));
  }, []);

  function buildWorkout(): Workout {
    return toWorkout(name, rows, poolLength);
  }

  // The compiler site's editor just POSTs whatever text is in it as-is (same request shape
  // guided_workout.py's compile_workout uses) - pasting raw workout JSON there compiles it
  // through the real JSON->native-guidance path, not just the older App-Zone-source path
  // IntervalsScreen uses. Confirmed by reading the site's own bundled main.js, 2026-08-21.
  function handleGenerateAndOpen() {
    try {
      showSourceAndOpen(JSON.stringify(withSiUnits(withDefaultLabels(buildWorkout())), null, 2));
    } catch (e: any) {
      Alert.alert(t.error, e?.message ?? String(e));
    }
  }

  // Shows the source, puts it on the clipboard (the button says "Copy"), then the steps - and
  // the site opens on OK: raised after the browser opened, the message never showed.
  async function showSourceAndOpen(json: string) {
    setGeneratedJson(json);
    const copied = await copyText(json);
    setSourceCopied(copied);
    Alert.alert(t.experimentalWorkoutCalendar, copied ? t.intervalsSourceCopiedMsg : t.intervalsSourceShownMsg,
      [{ text: 'OK', onPress: () => { Linking.openURL(COMPILE_SITE_URL); } }]);
  }

  // Pull the athlete's planned workouts from intervals.icu for the date range and drop them into
  // the plan as pending entries (each carries its structured workout so it can be compiled below).
  async function handleImportFromIntervals() {
    // No sport to pick first (André, 2026-09-26): each workout keeps its own intervals.icu sport and
    // goes to that sport's watch mode at sync; the selected mode only covers sports without one.
    setImporting(true);
    try {
      // Resolve HR zones against the watch's own max/rest HR (walk floor = resting HR), like the
      // desktop import; bike computers and an absent watch keep intervals.icu's bands.
      const hr = params.watch ? await readWatchMaxRestHr() : { maxHr: null, restHr: null };
      const { entries, skipped } = await fetchIntervalsWorkouts(importStart, importEnd, mode ?? '', hr.maxHr, hr.restHr);
      if (entries.length === 0) {
        Alert.alert(t.experimentalWorkoutCalendar,
          skipped.length ? `${t.workoutCalendarImportNone} (${skipped.length} skipped)` : t.workoutCalendarImportNone);
      } else {
        // No duplicates: skip Sommet's own events (external_id "sommet:<uid>"), update an entry
        // already holding that intervals.icu event, and never add the same day+name twice.
        setPlan(p => {
          const next = [...p];
          const own = new Set(next.map(e => e.uid).filter(Boolean));
          for (const e of entries) {
            if (e.externalId?.startsWith('sommet:') && own.has(e.externalId.slice(7))) continue;
            const imported: PlanEntry = { date: e.date, mode: e.mode, workoutName: e.name, workout: e.workout,
              uid: newUid(), icuEventId: e.eventId, icuOwned: false, sport: e.sport };
            const same = next.findIndex(x => (e.eventId && x.icuEventId === e.eventId)
              || (x.date === e.date && x.workoutName === e.name));
            if (same >= 0) { if (!next[same].icuOwned) next[same] = { ...imported, uid: next[same].uid ?? imported.uid, compiled: next[same].compiled }; }
            else next.push(imported);
          }
          return next;
        });
        Alert.alert(t.experimentalWorkoutCalendar,
          `${t.workoutCalendarImportedPrefix} ${entries.length}${skipped.length ? ` (+${skipped.length} skipped)` : ''}. ${t.workoutCalendarImportCompileHint}`);
      }
    } catch (e: any) {
      Alert.alert(t.error, e?.message ?? String(e));
    } finally {
      setImporting(false);
    }
  }

  // Compile one pending imported entry: show its JSON, open the community compiler, and remember
  // which plan row the next "Import compiled workout" should attach to.
  function handleCompileEntry(i: number) {
    const e = plan[i];
    if (!e.workout) return;
    setCompileTarget(i);
    showSourceAndOpen(JSON.stringify(withSiUnits(withDefaultLabels(e.workout)), null, 2));
  }

  const compiledForName = compileTarget != null && plan[compileTarget]
    ? plan[compileTarget].workoutName : (name.trim() || 'Workout');

  async function handleImportCompiled() {
    try {
      const picked = await pickFile();
      acceptCompiled(parseCompiledApp(picked.base64, compiledForName));
    } catch (e: any) {
      if (e?.message !== 'CANCELLED' && e?.code !== 'CANCELLED') Alert.alert(t.error, e?.message ?? String(e));
    }
  }

  // A compiled result, from a picked file or pasted into the box.
  function acceptCompiled(compiled: CompiledApp) {
    if (compiled.binary.length === 0) { Alert.alert(t.error, 'Empty compiled app.'); return; }
    if (compileTarget != null) {
      // Attach to the imported plan row being compiled, rather than the manual add flow.
      setPlan(p => p.map((e, idx) => (idx === compileTarget ? { ...e, compiled } : e)));
      setCompileTarget(null);
      setGeneratedJson(null);
      Alert.alert(t.experimentalWorkoutCalendar, t.workoutCalendarAddedMsg);
    } else {
      setCompiledPending(compiled);
    }
  }

  function handleAddToPlan() {
    if (!mode) { Alert.alert(t.error, t.workoutCalendarPickModeFirst); return; }
    if (!compiledPending) { Alert.alert(t.error, t.intervalsImportBtn); return; }
    const workoutName = name.trim() || 'Workout';
    const workout = buildWorkout();
    const prev = editIndex != null ? plan[editIndex] : undefined;
    const entry: PlanEntry = { date, mode, modePicked: true, workoutName, compiled: compiledPending, workout, device: 'suunto',
      ...(prev?.sport ? { sport: prev.sport } : {}), ...(swim === 'pool' ? { poolLength } : {}), ...identityFor(prev) };
    setPlan(p => (editIndex != null ? p.map((e, i) => (i === editIndex ? entry : e)) : [...p, entry]));
    setEditIndex(null);
    mirror(entry);
    Alert.alert(t.experimentalWorkoutCalendar, t.workoutCalendarAddedMsg);
    setCompiledPending(null);
    setGeneratedJson(null);
    setName('My workout');
  }

  function removeFromPlan(i: number) {
    const gone = plan[i];
    setPlan(p => p.filter((_, idx) => idx !== i));
    unmirror(gone);
  }

  // The watch sport mode for an intervals.icu sport - same table as the desktop's modeForSport.
  function modeForSport(sport: string): string {
    const words: Record<string, string[]> = {
      Ride: ['cycl', 'bike', 'ride', 'vélo', 'velo'], VirtualRide: ['indoor', 'cycl', 'bike'],
      GravelRide: ['gravel', 'cycl', 'bike'], MountainBikeRide: ['mountain', 'mtb', 'cycl', 'bike'],
      Run: ['run'], VirtualRun: ['treadmill', 'run'], TrailRun: ['trail', 'run'],
      Walk: ['walk'], Hike: ['hik', 'trek', 'walk'], Rowing: ['row'], NordicSki: ['ski'],
      // A pool swim goes to the pool mode, an open-water one to the open-water mode - not to
      // whichever mode with "swim" in its name the watch lists first.
      Swim: ['pool', 'swim'], OpenWaterSwim: ['open', 'swim'],
    };
    const names = (modes ?? []).map(m => m.settings.name);
    for (const w of words[sport] ?? []) for (const n of names) if (n.toLowerCase().includes(w)) return n;
    return '';
  }

  async function doSync(write: boolean) {
    // An empty plan still syncs: it then only cleans up (past workouts and the tablet's own ones
    // taken out of the plan), so the tablet's last workout can be erased (André, 2026-11-02).
    setLastSyncWasWrite(write);
    setSyncResult(null);
    // Only the watch's entries: bike-computer ones are sent from their own menu.
    // Each in the watch sport mode matching its sport (desktop modeForSport), else its own mode.
    const watchPlan = plan.filter(e => e.device !== 'bryton' && e.device !== 'magene' && e.device !== 'edge500')
      .map(e => ({ ...e, mode: (e.modePicked && e.mode) || (e.sport && modeForSport(e.sport)) || e.mode || mode || '' }));
    const noMode = watchPlan.filter(e => !e.mode);
    if (noMode.length) {
      Alert.alert(t.error, `${t.workoutCalendarPickModeFirst} (${noMode.map(e => `${e.date} ${e.sport ?? ''}`.trim()).join(', ')})`);
      return;
    }
    const result = await syncCalendar(watchPlan, new Date(), write, setSyncState);
    if (result) setSyncResult(result);
  }

  return (
    <ScrollView style={s.root} contentContainerStyle={s.content}>
      {/* The warning is about the Ambit3 path (community-site compile, past entries cleared on
          sync). Bike computers get a plain FIT workout, checked on each device, so no warning. */}
      {!isBike && (
        <Card style={{ width: '100%' }}>
          <Text style={s.desc}>{t.workoutCalendarWarning}</Text>
        </Card>
      )}

      {/* ── Import from intervals.icu ── */}
      <Card style={{ width: '100%' }}>
        <Text style={s.title}>{t.workoutCalendarImportTitle}</Text>
        <Text style={s.desc}>{t.workoutCalendarImportDesc}</Text>
        <Row>
          <Field label={t.workoutCalendarImportFrom} value={importStart} onChangeText={setImportStart} s={s} theme={theme} />
          <Field label={t.workoutCalendarImportTo} value={importEnd} onChangeText={setImportEnd} s={s} theme={theme} />
        </Row>
        <TouchableOpacity
          style={[s.btn, s.primaryBtn, importing && { opacity: 0.5 }]}
          disabled={importing}
          onPress={handleImportFromIntervals}
        >
          {importing
            ? <ActivityIndicator size="small" color={theme.background} />
            : <Text style={s.primaryBtnText}>{t.workoutCalendarImportBtn}</Text>}
        </TouchableOpacity>
      </Card>

      {/* ── New calendar entry: a workout FOR one device (its step editor offers only what that
          device takes - desktop Training Program parity). ── */}
      <Card style={{ width: '100%' }}>
        {editIndex != null && <Text style={[s.desc, { color: theme.primary, marginTop: 0 }]}>Editing a plan entry</Text>}
        {available.length > 0 && (
          <>
            <Text style={s.fieldLabel}>Create for</Text>
            <View style={s.chipRow}>
              {available.map(d => (
                <TouchableOpacity key={d} style={[s.chip, device === d && s.chipActive]} onPress={() => setDevice(d)}>
                  <Text style={[s.chipText, device === d && s.chipTextActive]}>{DEVICE_LABELS[d as Exclude<PlanDevice, ''>]}</Text>
                </TouchableOpacity>
              ))}
            </View>
          </>
        )}
        <Row>
          <Field label={t.workoutCalendarDateLabel} value={date} onChangeText={setDate} s={s} theme={theme} />
          <Field label={t.intervalsName} value={name} onChangeText={setName} s={s} theme={theme} />
        </Row>

        {device === 'suunto' && (
          <>
            <Text style={[s.fieldLabel, { marginTop: 10 }]}>{t.workoutCalendarModeLabel}</Text>
            {modesLoading && <ActivityIndicator size="small" color={theme.primary} style={{ marginTop: 6, alignSelf: 'flex-start' }} />}
            {!modesLoading && (
              <View style={s.chipRow}>
                {/* One per sport: the watch lists a workout under every mode of its sport (desktop
                    TrainingProgramPage workoutModes), so e.g. "Running Couch25k -W1" isn't a choice. */}
                {(modes ?? []).filter((m, i, all) => all.findIndex(x => x.settings.activityId === m.settings.activityId) === i).map((m, i) => (
                  <TouchableOpacity key={i} style={[s.chip, mode === m.settings.name && s.chipActive]} onPress={() => pickMode(m.settings.name)}>
                    <Text style={[s.chipText, mode === m.settings.name && s.chipTextActive]}>{m.settings.name}</Text>
                  </TouchableOpacity>
                ))}
              </View>
            )}
          </>
        )}

        <WorkoutStepsEditor rows={rows} device={device} onChange={setRows} swim={swim} poolLength={poolLength}
          onPoolLength={m => { setPoolLength(m); saveSwimPrefs(m, swimWords); }}
          words={swimWords} onWords={w => { setSwimWords(w); saveSwimPrefs(poolLength, w); }} />

        {isBike && (
          <Row>
            <TouchableOpacity style={[s.btn, { flex: 1 }, !editorOk && { opacity: 0.5 }]} disabled={!editorOk} onPress={() => addBikeEntry(false)}>
              <Text style={s.btnText}>{editIndex != null ? 'Save' : t.workoutCalendarAddBtn}</Text>
            </TouchableOpacity>
            <TouchableOpacity style={[s.btn, s.primaryBtn, { flex: 1 }, (!editorOk || sending) && { opacity: 0.5 }]}
              disabled={!editorOk || sending} onPress={() => addBikeEntry(true)}>
              <Text style={s.primaryBtnText}>{`Save & send to ${DEVICE_LABELS[device as 'bryton' | 'magene' | 'edge500']}`}</Text>
            </TouchableOpacity>
          </Row>
        )}

        {!isBike && (
          <>
            <Text style={[s.desc, { marginTop: 12 }]}>{t.intervalsCompilerNote}</Text>
            <TouchableOpacity style={[s.btn, !editorOk && { opacity: 0.5 }]} disabled={!editorOk} onPress={handleGenerateAndOpen}>
              <Text style={s.btnText}>{t.intervalsGenerateBtn}</Text>
            </TouchableOpacity>
            {generatedJson != null && (
              <View style={{ marginTop: 10 }}>
                <Text style={s.fieldLabel}>{sourceCopied ? t.intervalsSourceCopiedLabel : t.intervalsSourceLabel}</Text>
                <TextInput
                  style={[s.input, { minHeight: 120, fontFamily: 'monospace', fontSize: 11 }]}
                  value={generatedJson}
                  editable={false}
                  multiline
                  selectTextOnFocus
                />
              </View>
            )}
            <TouchableOpacity style={[s.btn, { marginTop: 8 }]} onPress={handleImportCompiled}>
              <Text style={s.btnText}>{t.intervalsImportBtn}</Text>
            </TouchableOpacity>
            <CompiledPasteBox fallbackName={compiledForName} onCompiled={acceptCompiled} />
            {compiledPending != null && (
              <Text style={[s.desc, { color: theme.primary, marginTop: 6 }]}>
                {compiledPending.binary.length} B - {t.workoutCalendarAddBtn.toLowerCase()}?
              </Text>
            )}
            <TouchableOpacity
              style={[s.btn, s.primaryBtn, compiledPending == null && { opacity: 0.5 }]}
              disabled={compiledPending == null}
              onPress={handleAddToPlan}
            >
              <Text style={s.primaryBtnText}>{t.workoutCalendarAddBtn}</Text>
            </TouchableOpacity>
          </>
        )}
      </Card>

      {/* ── Plan ── */}
      <Card style={{ width: '100%' }}>
        <Text style={s.title}>{t.workoutCalendarPlanTitle}</Text>
        {plan.length === 0 && <Text style={s.desc}>{t.workoutCalendarPlanEmpty}</Text>}
        {[...plan]
          .map((e, i) => ({ e, i }))
          .sort((a, b) => a.e.date.localeCompare(b.e.date))
          .map(({ e, i }) => {
            const isPast = e.date < todayIso();
            const bike = e.device === 'bryton' || e.device === 'magene' || e.device === 'edge500';
            const sub = bike ? DEVICE_LABELS[e.device as 'bryton' | 'magene' | 'edge500']
              : e.sport && !/run/i.test(e.sport) ? `${e.sport} · from intervals.icu`
              : `${e.mode}${!e.compiled ? ` - ${compileTarget === i ? t.workoutCalendarCompilingRow : t.workoutCalendarPending}` : ''}`;
            return (
              // Long press = the desktop's right-click day menu; the ⋯ opens the same menu.
              <Pressable key={i} style={s.planRow} onLongPress={() => setMenuIndex(i)} delayLongPress={350}>
                <Text style={[s.planDate, isPast && { color: theme.error }]}>{fmtDate(e.date) || e.date}</Text>
                <View style={{ flex: 1 }}>
                  <Text style={s.planName}>{e.workoutName}</Text>
                  <Text style={s.desc}>{sub}</Text>
                </View>
                <TouchableOpacity onPress={() => setMenuIndex(i)} hitSlop={10}>
                  <Text style={[s.planName, { color: theme.mutedText, paddingHorizontal: 6 }]}>⋯</Text>
                </TouchableOpacity>
              </Pressable>
            );
          })}

        {syncBusy && (
          <View style={s.rowCenter}><ActivityIndicator size="small" color={theme.primary} />
            <Text style={[s.desc, { marginLeft: 8 }]}>{t.workoutCalendarSyncing}</Text></View>
        )}
        {syncState?.phase === 'error' && <Text style={[s.desc, { color: theme.error }]}>{syncState.error}</Text>}
        {syncResult != null && (
          <View style={{ marginTop: 8 }}>
            <Text style={s.desc}>Erase: {syncResult.removed.length ? syncResult.removed.join(', ') : '-'}</Text>
            <Text style={s.desc}>Install: {syncResult.added.length ? syncResult.added.join(', ') : '-'}</Text>
            {syncResult.waiting.length > 0 && (
              <Text style={s.desc}>{t.workoutCalendarWaiting}: {syncResult.waiting.length} - {syncResult.waiting[0]}</Text>
            )}
            {syncResult.pendingCompile.length > 0 && (
              <Text style={[s.desc, { color: theme.warning }]}>{t.workoutCalendarPending}: {syncResult.pendingCompile.join(', ')}</Text>
            )}
            {(syncResult.failed ?? []).length > 0 && (
              <Text style={[s.desc, { color: theme.warning }]}>{t.workoutCalendarNoMode}: {syncResult.failed.map((f) => f.name).join(', ')}</Text>
            )}
            {lastSyncWasWrite && <Text style={[s.desc, { color: theme.primary }]}>{t.workoutCalendarSyncedMsg}</Text>}
          </View>
        )}

        {/* #6 (André, 2026-09-02): single Sync button - dropped the separate Preview step for
            desktop parity. */}
        {params.watch && (
          <Row>
            <TouchableOpacity style={[s.btn, s.primaryBtn, { flex: 1 }, syncBusy && { opacity: 0.5 }]} disabled={syncBusy} onPress={() => doSync(true)}>
              <Text style={s.primaryBtnText}>{t.workoutCalendarSyncBtn}</Text>
            </TouchableOpacity>
          </Row>
        )}

        {/* Whole plan to a connected bike computer (one entry: long-press it). */}
        {plan.length > 0 && <Text style={[s.desc, { marginTop: 8 }]}>Long-press a workout to edit, send or remove it.</Text>}
        {brytonMsg ? <Text style={[s.desc, { marginTop: 8 }]}>{brytonMsg}</Text> : null}
        {sendMsg ? <Text style={[s.desc, { marginTop: 8 }]}>{sendMsg}</Text> : null}
        {mirrorMsg ? <Text style={[s.desc, { marginTop: 8, color: theme.warning }]}>{mirrorMsg}</Text> : null}
        <Row>
          {params.bryton && (
            <TouchableOpacity style={[s.btn, { flex: 1 }, brytonBusy && { opacity: 0.5 }]} disabled={brytonBusy} onPress={sendToBryton}>
              <Text style={s.btnText}>{brytonBusy ? 'Sending…' : 'Send all to Bryton'}</Text>
            </TouchableOpacity>
          )}
          {!!params.magene && (
            <TouchableOpacity style={[s.btn, { flex: 1 }, sending && { opacity: 0.5 }]} disabled={sending} onPress={sendAllToMagene}>
              <Text style={s.btnText}>{sending ? 'Sending…' : 'Send upcoming to Magene'}</Text>
            </TouchableOpacity>
          )}
        </Row>
      </Card>

      <ActionMenu
        visible={menuIndex != null}
        title={menuIndex != null && plan[menuIndex] ? `${plan[menuIndex].date} · ${plan[menuIndex].workoutName}` : undefined}
        onClose={() => setMenuIndex(null)}
        items={menuIndex == null || !plan[menuIndex] ? [] : (() => {
          const i = menuIndex, e = plan[i];
          return [
            { label: 'Edit', onPress: () => editEntry(i), visible: !!e.workout },
            { label: 'Send to Bryton', onPress: () => sendOne('bryton', e), visible: !!(params.bryton && e.workout), disabled: sending },
            { label: 'Send to Magene C406', onPress: () => sendOne('magene', e), visible: !!(params.magene && e.workout), disabled: sending },
            { label: 'Send to Garmin Edge 500', onPress: () => sendOne('edge500', e), visible: !!(params.edge500 && e.workout), disabled: sending },
            { label: t.intervalsGenerateBtn, onPress: () => handleCompileEntry(i),
              visible: !!(params.watch && e.workout && !e.compiled && e.device !== 'bryton' && e.device !== 'magene' && e.device !== 'edge500') },
            { label: 'Remove workout', onPress: () => removeFromPlan(i), tone: 'alert' as const },
          ];
        })()}
      />
    </ScrollView>
  );
}

function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function plusDaysIso(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function Row({ children }: { children: React.ReactNode }) {
  return <View style={{ flexDirection: 'row', gap: 10 }}>{children}</View>;
}
function Field({ label, value, onChangeText, numeric, s, theme }: {
  label: string; value: string; onChangeText: (v: string) => void; numeric?: boolean;
  s: any; theme: ReturnType<typeof useV3Theme>;
}) {
  return (
    <View style={{ flex: 1, marginTop: 10 }}>
      <Text style={s.fieldLabel}>{label}</Text>
      <TextInput
        style={s.input}
        value={value}
        onChangeText={onChangeText}
        keyboardType={numeric ? 'numeric' : 'default'}
        placeholderTextColor={theme.mutedText}
      />
    </View>
  );
}

const styles = (th: ReturnType<typeof useV3Theme>) => StyleSheet.create({
  root: { flex: 1, backgroundColor: th.background },
  content: { padding: 16, gap: 14 },
  title: { fontSize: 16, fontWeight: '800', color: th.text },
  desc: { fontSize: 12.5, color: th.mutedText, marginTop: 6, lineHeight: 18 },
  fieldLabel: { fontSize: 12, color: th.mutedText, marginBottom: 4 },
  input: {
    backgroundColor: th.background, borderRadius: 8, borderWidth: 1, borderColor: th.mutedText + '33',
    paddingHorizontal: 12, paddingVertical: 9, color: th.text, fontSize: 14,
  },
  btn: {
    marginTop: 16, paddingVertical: 11, borderRadius: 10, alignItems: 'center',
    backgroundColor: th.primary + '1F', borderWidth: 1, borderColor: th.primary,
  },
  btnText: { color: th.primary, fontWeight: '700', fontSize: 13 },
  primaryBtn: { backgroundColor: th.primary },
  primaryBtnText: { color: th.background, fontWeight: '700', fontSize: 13 },
  rowCenter: { flexDirection: 'row', alignItems: 'center', marginTop: 10 },
  chipRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 6 },
  chip: {
    paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999,
    backgroundColor: th.card, borderWidth: 1, borderColor: th.mutedText + '33',
  },
  chipActive: { backgroundColor: th.primary + '1F', borderColor: th.primary },
  chipText: { fontSize: 13, color: th.mutedText },
  chipTextActive: { color: th.primary, fontWeight: '700' },
  planRow: {
    flexDirection: 'row', alignItems: 'center', gap: 10,
    paddingVertical: 10, borderTopWidth: 1, borderTopColor: th.mutedText + '22',
  },
  planDate: { fontSize: 13, fontWeight: '700', color: th.text, minWidth: 44 },
  planName: { fontSize: 14, color: th.text, fontWeight: '600' },
});
