// The Traverse Alpha ("Loon") reads with its OWN settings table, read only, and never with the
// Traverse's (André, 2026-12-02: "each one it's thing..let's not mix stuff"). Same rule as the
// desktop's settings_write.TRAVERSE_ALPHA_SETTINGS / _WRITES_UNVERIFIED.

const mockInfo = { model: 'Loon', name: 'Suunto Traverse Alpha' };
jest.mock('../../native/AmbitUsbModule', () => ({
  connect: jest.fn(async () => ({ name: mockInfo.name, vendorId: 0x1493, productId: 0x002d })),
  disconnect: jest.fn(async () => {}),
  getDeviceInfo: jest.fn(async () => mockInfo),
  readSettingsRaw: jest.fn(async () => new Uint8Array(0)),
  readPersonalSettings: jest.fn(async () => new Uint8Array(0)),
  isBleTransportActive: jest.fn(() => false),
}));

// Only the table choice is under test: the services the read reports to are stubbed.
jest.mock('../CoachService', () => ({ rememberHrProfile: jest.fn(async () => {}) }));
jest.mock('../ScaleService', () => ({ rememberWatchBody: jest.fn(async () => {}) }));
jest.mock('../IntervalsStats', () => ({ computeActivityClass: jest.fn(() => 0) }));

const mockDecode = jest.fn((_raw: Uint8Array, _fields: unknown) => []);
jest.mock('../AmbitSettingsReader', () => ({
  ...jest.requireActual('../AmbitSettingsReader'),
  decodeSettings: (raw: Uint8Array, fields: unknown) => mockDecode(raw, fields),
}));

import { readAmbitSettings } from '../AmbitSettingsService';
import {
  TRAVERSE_ALPHA_SETTINGS_FIELDS, TRAVERSE_SETTINGS_FIELDS,
} from '../AmbitSettingsReader';

async function readAs(model: string, name: string) {
  mockInfo.model = model;
  mockInfo.name = name;
  mockDecode.mockClear();
  const states: any[] = [];
  await readAmbitSettings(s => states.push(s));
  return { done: states.find(s => s.phase === 'done'), fields: mockDecode.mock.calls[0]?.[1] };
}

test('the Alpha has its own table', () => {
  expect(TRAVERSE_ALPHA_SETTINGS_FIELDS).not.toBe(TRAVERSE_SETTINGS_FIELDS);
  expect(TRAVERSE_ALPHA_SETTINGS_FIELDS.length).toBeGreaterThan(0);
});

test('an Alpha reads with its own table, read only', async () => {
  const { done, fields } = await readAs('Loon', 'Suunto Traverse Alpha');
  expect(fields).toBe(TRAVERSE_ALPHA_SETTINGS_FIELDS);
  expect(done.readOnly).toBe(true);
  expect(done.writeDevice).toBeUndefined();
});

test('a Traverse still reads with the Traverse table and stays writable', async () => {
  const { done, fields } = await readAs('Jabiru', 'Suunto Traverse');
  expect(fields).toBe(TRAVERSE_SETTINGS_FIELDS);
  expect(done.writeDevice).toBe('traverse');
});
