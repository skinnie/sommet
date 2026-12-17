/**
 * Which of our own firmware patches a watch runs, from its program checksum (read over the
 * cable by the native getDeviceInfo, 0x0500 at 0x87FFE). Same table as desktop
 * tools/fw_patch.py. Original or unknown firmware gives undefined, so nothing is shown.
 */
const PATCHES: Record<string, Record<number, string>> = {
  Emu: { 0xcca0: 'v5', 0xc83f: 'v6', 0x034a: 'v7' },
  Finch: { 0xcca0: 'v5', 0xc83f: 'v6', 0x034a: 'v7' },
  Kaka: { 0x0062: 'v7' },
};

export function firmwarePatchName(model?: string, checksum?: number): string | undefined {
  if (!model || checksum == null) return undefined;
  return PATCHES[model]?.[checksum];
}
