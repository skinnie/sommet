// Logged Suunto App outputs on Android (RuleOutputs.ts), against the desktop's own Python:
// the expected names below are what tools/exercise_log.py resolve_rule_labels() gives for the
// same CustomModes region (the real capture in appinstall_fixture.json, mode 0 given three rules)
// and the same real Apps dump (apps_fixture.json) - checked 2026-12-13.

import { decode, encodeBody } from '../SportModeCodec';
import { parseNativeRules, resolveRuleLabels, buildRuleOutputs, anyRuleOutputs, ruleSeriesList } from '../RuleOutputs';
import { appsUsedLength } from '../AppsCodec';
import cmFx from './appinstall_fixture.json';
import appsFx from './apps_fixture.json';

declare const Buffer: { from(data: string, encoding: string): Uint8Array };
const b64 = (s: string) => new Uint8Array(Buffer.from(s, 'base64'));

function regions() {
  const d = decode(b64(cmFx.before));
  const mode = d.exercise_modes[0];
  mode.Rules = [
    { RuleIdx: 2, UseRule: true, LogRule: false },   // shown, not logged: takes no slot
    { RuleIdx: 4, UseRule: true, LogRule: true },    // ruleoutput1
    { RuleIdx: 10, UseRule: true, LogRule: true },   // ruleoutput2
  ];
  return { cm: encodeBody(d), apps: b64(appsFx.dumpUsed), modeId: mode.Settings.CustomModeID };
}

const nativeJson = (sportmode: number | null) => JSON.stringify({
  sportmode,
  series: {
    ruleoutput1: { times: [0, 1, 2.5], values: [10, 11, 12] },
    ruleoutput2: { times: [0, 1], values: [-3, 4] },
  },
});

describe('RuleOutputs', () => {
  test('names the logged slots like resolve_rule_labels (Python oracle)', () => {
    const { cm, apps, modeId } = regions();
    expect(resolveRuleLabels(modeId, cm, apps)).toEqual({
      ruleoutput1: 'Half-marathon time',
      ruleoutput2: 'Current incline',
    });
  });

  test('a mode that is gone, or no regions, gives no names', () => {
    const { cm, apps } = regions();
    expect(resolveRuleLabels(12345, cm, apps)).toEqual({});
    expect(resolveRuleLabels(null, cm, apps)).toEqual({});
    expect(resolveRuleLabels(1, null, null)).toEqual({});
  });

  test('builds the desktop shape {name: {label, times, values}}', () => {
    const { cm, apps, modeId } = regions();
    expect(buildRuleOutputs(nativeJson(modeId), cm, apps)).toEqual({
      ruleoutput1: { label: 'Half-marathon time', times: [0, 1, 2.5], values: [10, 11, 12] },
      ruleoutput2: { label: 'Current incline', times: [0, 1], values: [-3, 4] },
    });
  });

  test('without names the slots keep ruleoutputN (Kailash, failed read)', () => {
    const out = buildRuleOutputs(nativeJson(7), null, null)!;
    expect(out.ruleoutput1.label).toBe('ruleoutput1');
    expect(out.ruleoutput2.label).toBe('ruleoutput2');
  });

  test('a move that logged nothing gives null, and is not worth a region read', () => {
    expect(buildRuleOutputs('', null, null)).toBeNull();
    expect(parseNativeRules('{"sportmode":1,"series":{}}')).toBeNull();
    expect(parseNativeRules('not json')).toBeNull();
    expect(anyRuleOutputs(['', ''])).toBe(false);
    expect(anyRuleOutputs(['', nativeJson(1)])).toBe(true);
  });

  test('the chart list is in slot order and skips empty series', () => {
    const list = ruleSeriesList({
      ruleoutput2: { label: 'B', times: [0], values: [1] },
      ruleoutput1: { label: 'A', times: [0], values: [2] },
      ruleoutput3: { label: 'C', times: [], values: [] },
    });
    expect(list.map(s => s.label)).toEqual(['A', 'B']);
    expect(ruleSeriesList(null)).toEqual([]);
  });

  test('appsUsedLength reads the real dump directory', () => {
    const apps = b64(appsFx.dumpUsed);
    expect(appsUsedLength(apps)).toBe(apps.length);
    expect(appsUsedLength(new Uint8Array(16).fill(0xff))).toBe(0);
  });
});
