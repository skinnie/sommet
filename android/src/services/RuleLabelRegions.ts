// The two read-only flash reads that name a move's logged Suunto App outputs (RuleOutputs.ts):
// the CustomModes region (which rules each sport mode logs) and the Apps region (the apps' names,
// in RuleIdx order). Same reads as the desktop's (exercise_log.py on cable,
// server.py _read_rule_label_regions_ble over Bluetooth), on whichever link is open. Nothing is
// read on a Kailash (no apps; several flash reads are off-limits there) or an Ambit1/2 (no such
// regions); the moves then keep the plain ruleoutputN names.

import { getDeviceInfo, readRegion, readCustomModesRaw } from '../native/AmbitUsbModule';
import { base64ToBytes } from './Base64';
import { appsUsedLength } from './AppsCodec';
import { resolveRegion } from './MemoryMap';
import { isAmbit12 } from './AmbitSettingsService';

export async function readRuleLabelRegions(): Promise<{ customModes: Uint8Array; apps: Uint8Array } | null> {
  try {
    const info = await getDeviceInfo();
    if (info.model === 'Hoopoe' || /kailash/i.test(info.name || '') || isAmbit12(info.name)) return null;
    const region = await resolveRegion('Apps');
    if (!region) return null;
    const probe = base64ToBytes(await readRegion(region.base, 8192));
    const used = appsUsedLength(probe);
    if (used <= 0 || used > region.size) return null;
    const apps = used <= probe.length ? probe.subarray(0, used) : base64ToBytes(await readRegion(region.base, used));
    const customModes = base64ToBytes(await readCustomModesRaw());
    return { customModes, apps };
  } catch (e: any) {
    console.log('[rules] app names for logged outputs not read:', e?.message ?? e);
    return null;
  }
}
