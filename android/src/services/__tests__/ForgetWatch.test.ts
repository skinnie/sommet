import { forgetOneWatch, PairedWatch } from '../ForgetWatch';

const vertical: PairedWatch = { address: 'AA:00:00:00:00:01', name: 'Suunto Ambit3 Vertical' };
const alpha: PairedWatch = { address: 'AA:00:00:00:00:02', name: 'Suunto Traverse Alpha' };

function fakeAndroid(start: PairedWatch[]) {
  let bonded = [...start];
  const asked: string[] = [];
  return {
    asked,
    deps: {
      forget: async (address: string) => {
        asked.push(address);
        if (!bonded.some(w => w.address === address)) {
          throw Object.assign(new Error('That watch is not paired here'), { code: 'NOT_PAIRED' });
        }
        bonded = bonded.filter(w => w.address !== address);
        return true;
      },
      list: async () => [...bonded],
    },
  };
}

describe('Forget Bluetooth device (one watch only)', () => {
  test('forgetting the Vertical keeps the Alpha paired', async () => {
    const a = fakeAndroid([vertical, alpha]);
    const r = await forgetOneWatch(vertical, null, a.deps);
    expect(r.ok).toBe(true);
    expect(a.asked).toEqual([vertical.address]);           // only that watch was asked to unpair
    expect(r.remaining).toEqual([alpha]);
    expect(r.dropLink).toBe(false);
  });

  test('the linked watch is forgotten: its link is dropped, the other stays paired', async () => {
    const a = fakeAndroid([vertical, alpha]);
    const r = await forgetOneWatch(vertical, vertical.address.toLowerCase(), a.deps);
    expect(r.dropLink).toBe(true);
    expect(r.remaining).toEqual([alpha]);
  });

  test('another watch is linked: forgetting this one leaves that link alone', async () => {
    const a = fakeAndroid([vertical, alpha]);
    const r = await forgetOneWatch(vertical, alpha.address, a.deps);
    expect(r.dropLink).toBe(false);
  });

  test('Android refuses or it was already gone: not ok, the list is still refreshed', async () => {
    const a = fakeAndroid([alpha]);
    const r = await forgetOneWatch(vertical, null, a.deps);
    expect(r).toMatchObject({ ok: false, code: 'NOT_PAIRED', remaining: [alpha], dropLink: false });
  });
});
