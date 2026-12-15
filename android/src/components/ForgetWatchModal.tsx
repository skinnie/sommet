import React, { useEffect, useState } from 'react';
import { Modal, View, Text, TouchableOpacity, StyleSheet, Linking } from 'react-native';
import { useV3Theme, v3Radius, v3Spacing, v3Type } from '../theme/v3';
import { StatusNote } from './ui/primitives';
import { t } from '../i18n';
import { PairedWatch, ForgetResult } from '../services/ForgetWatch';

// "Forget Bluetooth device": the Android twin of desktop/qml/pages/HomePage.qml's forgetDialog +
// forgetConfirm. Every Suunto watch paired with this device, one Forget each; the question is
// asked here in the sheet (no system alert), and only the chosen watch is unpaired.

const pillName = (name: string) => name.replace(/^Suunto\s+/i, '');

export function ForgetWatchModal({ visible, load, forget, onClose }: {
  visible: boolean;
  load: () => Promise<PairedWatch[]>;
  forget: (w: PairedWatch) => Promise<ForgetResult>;
  onClose: () => void;
}) {
  const th = useV3Theme();
  const [watches, setWatches] = useState<PairedWatch[]>([]);
  const [loading, setLoading] = useState(false);
  const [confirm, setConfirm] = useState<PairedWatch | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; tone: 'success' | 'error'; settings?: boolean } | null>(null);

  useEffect(() => {
    if (!visible) return;
    setConfirm(null); setMsg(null); setLoading(true);
    load().then(setWatches).catch(() => setWatches([])).finally(() => setLoading(false));
  }, [visible, load]);

  async function doForget(w: PairedWatch) {
    setBusy(true);
    const r = await forget(w);
    setBusy(false); setConfirm(null); setWatches(r.remaining);
    if (r.ok) setMsg({ text: t.homeForgetWatchDone(pillName(w.name)), tone: 'success' });
    else if (r.code === 'NOT_PAIRED') setMsg({ text: r.error || t.homeForgetWatchFailed, tone: 'error' });
    else setMsg({ text: t.homeForgetWatchFailed, tone: 'error', settings: true });
  }

  const btn = [styles.button, { backgroundColor: th.cardNested, borderColor: th.border, borderRadius: v3Radius.small }];
  const txt = { color: th.text, fontSize: v3Type.body, fontWeight: '600' as const };
  // Forget: the calm red of a delete (desktop picks #5, RoundedButton.danger).
  const dangerBtn = [styles.button, { backgroundColor: th.error + '1A', borderColor: th.error, borderRadius: v3Radius.small }];
  const dangerTxt = { color: th.error, fontSize: v3Type.body, fontWeight: '700' as const };
  const body = { color: th.text, fontSize: v3Type.body, marginBottom: v3Spacing.small };
  const muted = { color: th.mutedText, fontSize: v3Type.body, marginBottom: v3Spacing.small };

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.scrim}>
        <View style={[styles.sheet, { backgroundColor: th.card, borderColor: th.border, borderRadius: v3Radius.card }]}>
          <Text style={{ color: th.text, fontSize: v3Type.bodyLarge, fontWeight: '700', marginBottom: v3Spacing.small }}>
            {t.homeForgetWatchBtn}
          </Text>

          {confirm ? (<>
            <Text style={body}>{t.homeForgetWatchConfirm(pillName(confirm.name))}</Text>
            <TouchableOpacity style={dangerBtn} disabled={busy} onPress={() => doForget(confirm)}>
              <Text style={dangerTxt}>{busy ? '…' : t.homeForgetWatchPill}</Text>
            </TouchableOpacity>
            <TouchableOpacity style={btn} disabled={busy} onPress={() => setConfirm(null)}>
              <Text style={txt}>{t.cancel}</Text>
            </TouchableOpacity>
          </>) : (<>
            {msg && <StatusNote text={msg.text} tone={msg.tone} style={{ marginTop: 0, marginBottom: v3Spacing.small }} />}
            {msg?.settings && (
              <TouchableOpacity style={btn} onPress={() => { Linking.sendIntent('android.settings.BLUETOOTH_SETTINGS').catch(() => {}); }}>
                <Text style={txt}>{t.homeForgetWatchSettings}</Text>
              </TouchableOpacity>
            )}
            {loading && <Text style={muted}>{t.homeForgetWatchReading}</Text>}
            {!loading && watches.length === 0 && <Text style={muted}>{t.homeForgetWatchNone}</Text>}
            {!loading && watches.map(w => (
              <View key={w.address} style={[styles.row, { borderColor: th.border }]}>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text style={txt} numberOfLines={1}>{w.name || 'Suunto watch'}</Text>
                  <Text style={{ color: th.mutedText, fontSize: v3Type.caption }}>Bluetooth</Text>
                </View>
                <TouchableOpacity style={[dangerBtn, { marginBottom: 0 }]} onPress={() => { setMsg(null); setConfirm(w); }}>
                  <Text style={dangerTxt}>{t.homeForgetWatchPill}</Text>
                </TouchableOpacity>
              </View>
            ))}
            <TouchableOpacity style={[btn, { marginTop: v3Spacing.small }]} onPress={onClose}>
              <Text style={txt}>{t.close}</Text>
            </TouchableOpacity>
          </>)}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  scrim: { flex: 1, backgroundColor: 'rgba(0,0,0,0.55)', justifyContent: 'center', alignItems: 'center', padding: v3Spacing.medium },
  sheet: { width: '100%', maxWidth: 420, borderWidth: 1, padding: v3Spacing.medium },
  button: { borderWidth: 1, paddingVertical: 10, paddingHorizontal: v3Spacing.medium, alignItems: 'center', marginBottom: v3Spacing.small },
  row: { flexDirection: 'row', alignItems: 'center', borderTopWidth: StyleSheet.hairlineWidth, paddingVertical: v3Spacing.small, gap: v3Spacing.small },
});
