// "Forget Bluetooth device" on Home (desktop parity: HomePage.qml forgetBtDevice). Removes ONE
// watch's pairing from this phone or tablet; every other paired watch stays paired, and the
// Bluetooth adapter itself is never switched off or reset (a forgotten watch must not cost the
// others their link - P5Q Windows, 2026-12-13, where forgetting one unpaired them all).

export interface PairedWatch { address: string; name: string }

export interface ForgetDeps {
  /** Native removeBond of exactly this address (AmbitBleModule.forgetBondedWatch). */
  forget: (address: string) => Promise<boolean>;
  /** The watches still paired afterwards (AmbitBleModule.listBondedWatches). */
  list: () => Promise<PairedWatch[]>;
}

export interface ForgetResult {
  ok: boolean;
  /** NOT_PAIRED (already gone) or NOT_AVAILABLE (Android refused: its own settings can do it). */
  code?: string;
  error?: string;
  /** The paired watches after the attempt. */
  remaining: PairedWatch[];
  /** The forgotten watch was the one linked now: Home drops that link (and only that one). */
  dropLink: boolean;
}

export async function forgetOneWatch(watch: PairedWatch, connectedAddress: string | null,
                                     deps: ForgetDeps): Promise<ForgetResult> {
  const same = (a: string | null | undefined) => !!a && a.toUpperCase() === watch.address.toUpperCase();
  let ok = false; let code: string | undefined; let error: string | undefined;
  try {
    await deps.forget(watch.address);
    ok = true;
  } catch (e: any) {
    code = e?.code; error = e?.message ?? String(e);
  }
  let remaining: PairedWatch[] = [];
  try { remaining = await deps.list(); } catch { remaining = []; }
  return { ok, code, error, remaining, dropLink: ok && same(connectedAddress) };
}
