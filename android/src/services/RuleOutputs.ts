// Logged Suunto App outputs of a move (ruleoutput1..5, periodic sample types 0x64-0x68) - the
// Android side of the desktop's per-app charts (André, 2026-12-13, "4 a": Android showed none).
//
// The native read (jni_bridge.cpp buildRuleOutputsJson) hands back, per move, the raw series
// and the move's sport mode id. This module names each slot the way tools/exercise_log.py's
// resolve_rule_labels() does: slot N = the Nth rule with LogRule on, in order, of the sport mode
// whose CustomModeID the move carries; that rule's RuleIdx is the app's place in the Apps
// region. Any mismatch (mode edited since, no regions) keeps the plain "ruleoutputN" names.
// The result has the desktop's shape, {name: {label, times, values}}, kept next to the move's
// GPX as <id>.rules.json (the desktop's cable read writes move{n}.rules.json the same way).

import { decode as decodeModes } from './SportModeCodec';
import { decodeApps } from './AppsCodec';

export interface RuleSeries { label: string; times: number[]; values: number[] }
export type RuleOutputMap = Record<string, RuleSeries>;

/** What the native read gives per move ("" = nothing logged). */
interface NativeRules {
  sportmode: number | null;
  series: Record<string, { times: number[]; values: number[] }>;
}

export function parseNativeRules(json: string): NativeRules | null {
  if (!json) return null;
  try {
    const o = JSON.parse(json);
    if (!o || typeof o !== 'object' || !o.series || typeof o.series !== 'object') return null;
    const names = Object.keys(o.series).filter(k => /^ruleoutput[1-5]$/.test(k)
      && Array.isArray(o.series[k]?.values) && o.series[k].values.length > 0);
    if (!names.length) return null;
    const series: NativeRules['series'] = {};
    for (const k of names) {
      const v: number[] = o.series[k].values;
      const t: number[] = Array.isArray(o.series[k].times) ? o.series[k].times : [];
      series[k] = { times: t, values: v };
    }
    return { sportmode: typeof o.sportmode === 'number' ? o.sportmode : null, series };
  } catch {
    return null;
  }
}

/** {ruleoutputN -> app name}, best-effort; {} on any mismatch. Port of resolve_rule_labels(). */
export function resolveRuleLabels(sportmode: number | null, customModes: Uint8Array | null,
                                  apps: Uint8Array | null): Record<string, string> {
  if (sportmode === null || !customModes || !apps) return {};
  try {
    const decoded = decodeModes(customModes);
    const mode = decoded.exercise_modes.find(m => m.Settings.CustomModeID === sportmode);
    if (!mode) return {};
    const names = decodeApps(apps).map(e => e.name);
    const labels: Record<string, string> = {};
    mode.Rules.filter(r => r.LogRule).forEach((r, i) => {
      if (r.RuleIdx >= 0 && r.RuleIdx < names.length && names[r.RuleIdx]) {
        labels[`ruleoutput${i + 1}`] = names[r.RuleIdx];
      }
    });
    return labels;
  } catch {
    return {};                     // names are a nicety - never fail a sync over one
  }
}

/** The stored shape: {name: {label, times, values}}; null when the move logged nothing. */
export function buildRuleOutputs(json: string, customModes: Uint8Array | null,
                                 apps: Uint8Array | null): RuleOutputMap | null {
  const n = parseNativeRules(json);
  if (!n) return null;
  const labels = resolveRuleLabels(n.sportmode, customModes, apps);
  const out: RuleOutputMap = {};
  for (const name of Object.keys(n.series)) {
    out[name] = { label: labels[name] || name, times: n.series[name].times, values: n.series[name].values };
  }
  return out;
}

/** Whether any move of this sync logged an app output (so the label regions are worth reading). */
export function anyRuleOutputs(jsons: string[]): boolean {
  return jsons.some(j => parseNativeRules(j) !== null);
}

/** The series to chart, slot order, only those with values (ActivityDetail.qml's _ruleSeries). */
export function ruleSeriesList(map: RuleOutputMap | null | undefined): RuleSeries[] {
  if (!map) return [];
  return Object.keys(map).sort().map(k => map[k]).filter(s => s && Array.isArray(s.values) && s.values.length > 0);
}
