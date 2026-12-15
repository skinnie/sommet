// After Today cards are written, the watch's "use training program" flag is turned on if it is
// off - André's Vertical had it at 0 on 2026-12-15 and hid the card. Same as the desktop's
// settings_write.ensure_plans_source (tools/test_plans_source.py).

const mockInfo = { model: 'Kaka', name: 'Suunto Ambit3 Vertical' };
jest.mock('../../native/AmbitUsbModule', () => ({
  connect: jest.fn(async () => ({})),
  disconnect: jest.fn(async () => {}),
  getDeviceInfo: jest.fn(async () => mockInfo),
  readSettingsRaw: jest.fn(async () => ''),
  readPersonalSettings: jest.fn(async () => new Uint8Array(0)),
  isBleTransportActive: jest.fn(() => false),
}));
jest.mock('../CoachService', () => ({ rememberHrProfile: jest.fn(async () => {}) }));
jest.mock('../ScaleService', () => ({ rememberWatchBody: jest.fn(async () => {}) }));
jest.mock('../IntervalsStats', () => ({ computeActivityClass: jest.fn(() => 0) }));

let mockFlag: number | null = 0;
jest.mock('../AmbitSettingsReader', () => ({
  ...jest.requireActual('../AmbitSettingsReader'),
  decodeSettings: (_raw: string, fields: Array<{ key: string }>) =>
    mockFlag === null ? [] : fields.map(f => ({ key: f.key, value: mockFlag })),
}));
const mockWrite = jest.fn(async (key: string, value: number, _fields: unknown, _device: string) =>
  ({ ok: true, key, previousValue: 0, requestedValue: value, confirmedValue: value }));
jest.mock('../AmbitSettingsWriter', () => ({
  writeSetting: (k: string, v: number, f: unknown, d: string) => mockWrite(k, v, f, d),
}));

import { ensurePlansSourceOn } from '../AmbitSettingsService';
import { PLANS_SOURCE_FIELDS } from '../AmbitSettingsTemplates';

beforeEach(() => { mockWrite.mockClear(); });

test('a Vertical with the flag off gets it turned on, with its own entry number', async () => {
  mockInfo.model = 'Kaka'; mockInfo.name = 'Suunto Ambit3 Vertical'; mockFlag = 0;
  const res = await ensurePlansSourceOn();
  expect(res).toEqual({ ok: true, changed: true, error: undefined });
  expect(mockWrite).toHaveBeenCalledTimes(1);
  const [key, value, fields, device] = mockWrite.mock.calls[0];
  expect([key, value, device]).toEqual(['plans_source', 1, 'vertical']);
  expect(fields).toEqual([PLANS_SOURCE_FIELDS.vertical]);
  expect(PLANS_SOURCE_FIELDS.vertical?.entryId).toBe(0x2c);   // read on André's Vertical
});

test('a flag already on is left alone', async () => {
  mockInfo.model = 'Kaka'; mockFlag = 1;
  expect(await ensurePlansSourceOn()).toEqual({ ok: true, changed: false });
  expect(mockWrite).not.toHaveBeenCalled();
});

test('a Kailash (no cards) is never touched', async () => {
  mockInfo.model = 'Hoopoe'; mockInfo.name = 'Suunto Kailash'; mockFlag = 0;
  expect(await ensurePlansSourceOn()).toEqual({ ok: true, changed: false });
  expect(mockWrite).not.toHaveBeenCalled();
});

test('a Traverse Alpha writes with its own table', async () => {
  mockInfo.model = 'Loon'; mockInfo.name = 'Suunto Traverse Alpha'; mockFlag = 0;
  await ensurePlansSourceOn();
  expect(mockWrite.mock.calls[0][3]).toBe('traverse_alpha');
  expect(mockWrite.mock.calls[0][2]).toEqual([PLANS_SOURCE_FIELDS.traverse_alpha]);
});
