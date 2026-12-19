import RNFS from 'react-native-fs';

export function validDeletions(rows: unknown): boolean {
  return Array.isArray(rows) && rows.every(row =>
    typeof row?.id === 'string' && row.id.length > 0 && Number.isInteger(row.at));
}

// Preserve the exact text we inspected. Moving the live path could remove a newer
// index written during the read. A failed read or backup must stop the save.
export async function readLibraryData(path: string, valid: (data: any) => boolean): Promise<any> {
  if (!(await RNFS.exists(path))) return null;
  const raw = await RNFS.readFile(path, 'utf8');
  let data;
  try { data = JSON.parse(raw); } catch { data = null; }
  if (valid(data)) return data;
  // Repeated reads of one damaged index need only one recovery copy.
  for (let n = 1; ; n++) {
    const copy = path + '.damaged-' + n;
    if (!(await RNFS.exists(copy))) {
      await RNFS.writeFile(copy, raw, 'utf8');
      break;
    }
    if (await RNFS.readFile(copy, 'utf8') === raw) break;
  }
  return null;
}
