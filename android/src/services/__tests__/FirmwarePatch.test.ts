import { firmwarePatchName } from '../FirmwarePatch';

describe('firmwarePatchName', () => {
  it('names our patched builds', () => {
    expect(firmwarePatchName('Emu', 0x034a)).toBe('v7');
    expect(firmwarePatchName('Finch', 0x034a)).toBe('v7');
    expect(firmwarePatchName('Kaka', 0x0062)).toBe('v7');
    expect(firmwarePatchName('Emu', 0xc83f)).toBe('v6');
  });
  it('shows nothing for original or unknown firmware', () => {
    expect(firmwarePatchName('Emu', 0xc09d)).toBeUndefined();
    expect(firmwarePatchName('Kaka', 0xfb69)).toBeUndefined();
    expect(firmwarePatchName('Kaka', 0x034a)).toBeUndefined();
    expect(firmwarePatchName('Hoopoe', 0x034a)).toBeUndefined();
    expect(firmwarePatchName('Emu', undefined)).toBeUndefined();
  });
});
