// The Traverse Alpha ("Loon") reads and writes with its OWN settings table and write templates,
// never with the Traverse's (André, 2026-12-02: "each one it's thing..let's not mix stuff", then
// "lift it"). Same as the desktop's settings_write.TRAVERSE_ALPHA_SETTINGS / _WRITE_TEMPLATES.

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
  TRAVERSE_ALPHA_SETTINGS_FIELDS, TRAVERSE_SETTINGS_FIELDS, VERTICAL_SETTINGS_FIELDS,
} from '../AmbitSettingsReader';
import { WRITE_TEMPLATES, KEY_SCREEN } from '../AmbitSettingsTemplates';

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

test('an Alpha reads with its own table and writes with its own templates', async () => {
  const { done, fields } = await readAs('Loon', 'Suunto Traverse Alpha');
  expect(fields).toBe(TRAVERSE_ALPHA_SETTINGS_FIELDS);
  expect(done.readOnly).toBeFalsy();
  expect(done.writeDevice).toBe('traverse_alpha');
  expect(WRITE_TEMPLATES.traverse_alpha).not.toBe(WRITE_TEMPLATES.traverse);
  expect(KEY_SCREEN.traverse_alpha.tones).toBe('general');
  expect(WRITE_TEMPLATES.traverse_alpha.general).toContain(0x02);   // Audio.Mode, its own number
});

test('an Alpha with an empty model is still the Alpha, by its name (review before 0.2.69)', async () => {
  const { done, fields } = await readAs('', 'Suunto Traverse Alpha');
  expect(fields).toBe(TRAVERSE_ALPHA_SETTINGS_FIELDS);
  expect(done.writeDevice).toBe('traverse_alpha');
});

test('a Vertical reads and writes with its own table and templates', async () => {
  const { done, fields } = await readAs('Kaka', 'Suunto Ambit3 Vertical');
  expect(fields).toBe(VERTICAL_SETTINGS_FIELDS);
  expect(done.readOnly).toBeFalsy();
  expect(done.writeDevice).toBe('vertical');
  expect(KEY_SCREEN.vertical.display_dark).toBe('general');
  expect(WRITE_TEMPLATES.vertical.general).toContain(0x27);   // Display.Invert, its own number
  expect(WRITE_TEMPLATES.vertical.general).toContain(0x43);   // Pods, as in its own reply
});

test('a Traverse still reads with the Traverse table and stays writable', async () => {
  const { done, fields } = await readAs('Jabiru', 'Suunto Traverse');
  expect(fields).toBe(TRAVERSE_SETTINGS_FIELDS);
  expect(done.writeDevice).toBe('traverse');
});
