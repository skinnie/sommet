// Firmware file checks before the tablet flashes (Codex review #10), against the official
// files in assets/Firmware (skipped when absent), the same files the desktop test uses.
declare const require: (m: string) => any;
declare const __dirname: string;
const fs = require('fs');
const path = require('path');

jest.mock('react-native-fs', () => ({}));
jest.mock('../../native/AmbitUsbModule', () => ({}));
// eslint-disable-next-line import/first
import { containerModel, containerProblem } from '../FirmwareService';

const DIR = path.join(__dirname, '../../../../assets/Firmware');
const FILES: Record<string, string> = {
  Emu: 'ambit3peak_Emu-fw_2.4.17-70.2.17414.zip',
  Kaka: 'ambit3vertical_Kaka-fw_1.1.22-72.1.0.zip',
  Hoopoe: 'kaylash_Hoopoe-fw_2.0.5-72.1.0.zip',
};
const read = (m: string) => new Uint8Array(fs.readFileSync(path.join(DIR, FILES[m])));
const have = fs.existsSync(path.join(DIR, FILES.Emu));
const maybe = have ? it : it.skip;

describe('firmware file checks', () => {
  maybe('each file names its own model and passes', () => {
    for (const m of Object.keys(FILES)) {
      if (!fs.existsSync(path.join(DIR, FILES[m]))) continue;
      const buf = read(m);
      expect(containerModel(buf)).toBe(m);
      expect(containerProblem(buf, m)).toBeNull();
    }
  });
  maybe('a file for another model is refused', () => {
    expect(containerProblem(read('Emu'), 'Finch')).toContain('for Emu');
  });
  maybe('rejects a last page in the wrong memory bank', () => {
    const bad = read('Emu');
    bad[bad.length - 612 + 20] ^= 0x0c;
    expect(containerProblem(bad, 'Emu')).not.toBeNull();
  });
  maybe('a cut-off or damaged file is refused', () => {
    const buf = read('Emu');
    expect(containerProblem(buf.slice(0, buf.length / 2 + 5), 'Emu')).toContain('cut off');
    expect(containerProblem(buf.slice(0, 32), 'Emu')).not.toBeNull();
    const bad = buf.slice();
    bad[bad.length - 612] ^= 0xff;
    expect(containerProblem(bad, 'Emu')).toContain('damaged block');
    expect(containerProblem(buf.slice(0, buf.length - 612), 'Emu')).toContain('last block');
    const cut = buf.length - 612 * 3531 + 612 * 100;
    const gap = new Uint8Array([...buf.slice(0, cut), ...buf.slice(cut + 612 * 4)]);
    expect(containerProblem(gap, 'Emu')).toContain('missing blocks');
  });
});
