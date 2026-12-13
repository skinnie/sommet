// Creating a sport mode on a Traverse or a Traverse Alpha writes what SuuntoLink writes.
// Mirrors tools/test_sport_mode_create_traverse_family.py. The fixture holds, per model, the
// CustomModes region before the create and SuuntoLink's three writes, base64:
// - Loon (Traverse Alpha): André's Alpha, SuuntoLink 4.1.15, 2026-12-13;
// - Jabiru (Traverse): assets/pcap/traversesportsmodes (its "before" is its first write
//   with the new mode taken out, re-encoded).
// Before 2026-12-13 every model got the Peak's 8 new-mode displays and HR limits 0/0.

import { decode, encodeBody, createSportMode, newModeDisplays } from '../SportModeCodec';
import fixture from './sportmode_create_traverse_family.json';

declare const Buffer: { from(data: string, encoding: string): Uint8Array };
const bytes = (b64: string) => new Uint8Array(Buffer.from(b64, 'base64'));

interface Case { name: string; activity: number; now: number; commitGap: number; linkNow: number; before: string; writes: string[] }

function sameRegion(got: Uint8Array, want: Uint8Array): boolean {
  if (got.length > want.length) return false;
  for (let i = 0; i < got.length; i++) if (got[i] !== want[i]) return false;
  for (let i = got.length; i < want.length; i++) if (want[i] !== 0xff) return false;
  return true;
}

describe.each(['Loon', 'Jabiru'])('create sport mode on %s', (variant) => {
  const c = (fixture as Record<string, Case>)[variant];
  const before = decode(bytes(c.before));
  const out = createSportMode(before, c.name, c.activity, {
    variant, now: c.now, linkNow: c.linkNow, commitGap: c.commitGap,
  });
  it.each([0, 1, 2])('write %i is byte-exact', (i) => {
    const got = encodeBody(out[i]);
    expect(sameRegion(got, bytes(c.writes[i]))).toBe(true);
  });
});

test('each model its own new-mode displays', () => {
  expect(newModeDisplays('Loon')).toHaveLength(16);
  expect(newModeDisplays('Jabiru')).toHaveLength(16);
  expect(newModeDisplays('Emu')).toHaveLength(8);
});
