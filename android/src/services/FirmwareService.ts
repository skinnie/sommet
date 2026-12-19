import RNFS from 'react-native-fs';
import { connect, disconnect, getDeviceInfo } from '../native/AmbitUsbModule';
import { bytesToBase64 } from './Base64';

// SuuntoLink-style automatic firmware update: detect the connected watch, ask Suunto's own
// firmware service for the latest image for that model+hardware, and download it. The service
// + app key are the same the desktop's tools/firmware_check.py uses (confirmed live 2026-08-07,
// unauthenticated beyond the app key). The downloaded file is the SFI2ST container the flasher
// (firmware_flash_android.c) streams to the watch.

const BASE_URL = 'https://devices.suunto-operations.com/devices';
const APP_KEY = 'DbCBVqja20NKdrimBHQxtYIdczUJ56WHIWlC6A7vp6NPC0D0a8wA5d0ODyywFKe6';

// A watch in the bootloader reports its model as "BSL", but the USB product id still names the
// real model - so we map product id -> codename to fetch the right firmware even for a watch
// stuck in BSL (same trick the desktop's firmware_check.py uses). Codenames are what the
// Suunto firmware service expects.
const PID_CODENAME: Record<number, string> = {
  0x1b: 'Emu', 0x1c: 'Finch', 0x1e: 'Ibisbill', 0x19: 'Greyhound',
  0x2a: 'Hoopoe', 0x2b: 'Jabiru', 0x2c: 'Kaka', 0x2d: 'Loon',
};

export interface FirmwareCheck {
  model: string;
  hwVersion: string;
  serial: string;
  currentFw: string;
  battery: number;
  latestVersion: string;
  uploadDate: string;
  releaseType: string;
  downloadUrl: string;
}

/** Reads the connected watch (model/hw/fw/serial/battery) and asks Suunto's service for the
 * latest firmware for it. Read-only — sends nothing to the watch. Opens/closes the cable. */
export async function checkFirmware(): Promise<FirmwareCheck> {
  const conn: any = await connect();
  let info: any;
  try {
    info = await getDeviceInfo();
  } finally {
    await disconnect().catch(() => {});
  }
  // In BSL the device_info model reads "BSL"; resolve the real codename from the USB product id
  // so a watch stuck in the bootloader still fetches the right firmware and can be recovered.
  const inBsl = info.model === 'BSL';
  const model = inBsl ? (PID_CODENAME[conn?.productId] || '') : (info.model || '');
  const hwVersion = info.hwVersion || '';
  if (!model || !hwVersion) throw new Error(inBsl
    ? `watch is in bootloader (BSL) and its model could not be resolved from product 0x${(conn?.productId ?? 0).toString(16)}`
    : 'could not read the watch model/hardware');

  const url = `${BASE_URL}/${encodeURIComponent(model)}/${encodeURIComponent(hwVersion)}?appkey=${APP_KEY}`;
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`firmware check failed: HTTP ${resp.status}`);
  const j: any = await resp.json();

  return {
    model,
    hwVersion,
    serial: info.serial || '',
    currentFw: info.fwVersion || '',
    battery: typeof info.battery === 'number' ? info.battery : -1,
    latestVersion: j.LatestFirmwareVersion || '',
    uploadDate: j.FirmwareUploadDate || '',
    releaseType: j.ReleaseType || '',
    downloadUrl: j.LatestFirmwareURI || '',
  };
}

// Same checks as the desktop's tools/firmware_flash.py (container_model/container_problem,
// Codex review #10, 2026-12-19): the codename at header byte 14, under the payload's 16-byte
// key (byte j XOR KEY[(j + 12) % 16]); the payload is a table of 612-byte blocks that must
// come out whole and hold both parts (0x104 watch program, 0x107 serial-flash image).
const SFI_KEY = [0x52, 0x54, 0x6f, 0x74, 0xcd, 0x97, 0x60, 0x5c, 0x45, 0x84, 0xd6, 0x51, 0xbc, 0xcb, 0x2f, 0x3d];
const SFI2_BLOCK = 612;
const SFI2_SIG = [0x5d, 0x36, 0x0a, 0x00];

export function containerModel(buf: Uint8Array): string {
  let name = '';
  for (let j = 14; j < 30; j++) {
    const c = buf[j] ^ SFI_KEY[(j + 12) % 16];
    if (c === 0) break;
    name += String.fromCharCode(c);
  }
  return name;
}

/** Why this firmware file must not be sent to a `expectModel` watch, or null. */
export function containerProblem(buf: Uint8Array, expectModel?: string): string | null {
  if (buf.length <= 32 || String.fromCharCode(...buf.slice(0, 6)) !== 'SFI2ST') {
    return 'downloaded file is not an SFI2ST firmware container';
  }
  const dec = (i: number) => buf[32 + i] ^ SFI_KEY[i % 16];
  const n = buf.length - 32;
  const sigAt = (p: number) => p + 4 <= n && SFI2_SIG.every((b, k) => dec(p + k) === b);
  let start = -1;
  for (let p = 0; p < Math.min(n, 8192) && start < 0; p++) {
    let ok = true;
    for (let k = 0; k < 6 && ok; k++) ok = sigAt(p + k * SFI2_BLOCK);
    if (ok) start = p;
  }
  if (start < 0) return 'the firmware file has no block table: damaged or not a watch firmware';
  if ((n - start) % SFI2_BLOCK !== 0) return 'the firmware file ends inside a block: the download was cut off';
  const parts = new Set<number>();
  const u16 = (o: number) => dec(o) | (dec(o + 1) << 8);
  let seq = -1, lastPart = 0, lastAddress = 0;
  for (let off = start; off < n; off += SFI2_BLOCK) {
    if (!sigAt(off)) return `the firmware file has a damaged block at byte ${32 + off}`;
    const no = u16(off + 12);
    if (seq >= 0 && no !== seq + 1) return `the firmware file is missing blocks after block ${seq}`;
    seq = no;
    lastPart = u16(off + 6);
    lastAddress = u16(off + 18) + u16(off + 20) * 0x10000;
    parts.add(lastPart);
  }
  if (!parts.has(0x104) || !parts.has(0x107)) return 'the firmware file is missing part of the firmware';
  // Blocks numbered one after another, the last one the watch program's top page (part 0x104 at
  // 0x87E00) in every file on hand: a file cut at a block boundary is caught (Codex round 2, #10).
  if (lastPart !== 0x104 || lastAddress !== 0x87e00) return "the firmware file does not end with the watch program's last block: cut off?";
  const model = containerModel(buf);
  if (expectModel && model !== expectModel) return `this firmware file is for ${model}, not for ${expectModel}`;
  return null;
}

/** Downloads the .sfi at `url` to a local cache file and returns its path. Checks the whole
 * file (and, given `expectModel`, that it is for that watch) before returning, so a bad or
 * cut-off download never reaches the flasher. */
export async function downloadFirmware(url: string, expectModel?: string): Promise<string> {
  if (!url) throw new Error('no firmware download URL');
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`firmware download failed: HTTP ${resp.status}`);
  const buf = new Uint8Array(await resp.arrayBuffer());
  const problem = containerProblem(buf, expectModel);
  if (problem) throw new Error(problem);
  const name = url.split('/').pop() || `firmware_${Date.now()}.sfi`;
  const path = `${RNFS.CachesDirectoryPath}/${name}`;
  await RNFS.writeFile(path, bytesToBase64(buf), 'base64');
  return path;
}
