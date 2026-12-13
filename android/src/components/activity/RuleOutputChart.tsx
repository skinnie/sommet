import React, { useMemo, useState } from 'react';
import { View, Text } from 'react-native';
import Svg, { Path, Line, Circle, Text as SvgText } from 'react-native-svg';
import { V3Colors } from '../../theme/v3';
import type { RuleSeries } from '../../services/RuleOutputs';

// One logged Suunto App output (a ruleoutput series {label, times[], values[]}) as a line chart -
// the Android counterpart of the desktop's RuleOutputChart.qml: the app's name in bold, a plot
// on the card colour with min / middle / max lines, 0:00 and the end time underneath, the line
// in the accent colour, and a touch shows that sample's time and value.

function clock(s: number): string {
  const m = Math.floor(s / 60), ss = Math.round(s % 60);
  return `${m}:${ss < 10 ? '0' : ''}${ss}`;
}

export default function RuleOutputChart({ series, t, height = 200 }: { series: RuleSeries; t: V3Colors; height?: number }) {
  const [w, setW] = useState(0);
  const [hover, setHover] = useState(-1);
  const vals = series.values || [];
  const times = series.times || [];
  const hasData = vals.length > 1;
  const H = height - 24;
  const W = w || 300;
  const padL = 46, padR = 10, padT = 12, padB = 22;

  const g = useMemo(() => {
    if (!hasData) return null;
    let vMin = vals[0], vMax = vals[0];
    for (const v of vals) { if (v < vMin) vMin = v; if (v > vMax) vMax = v; }
    if (vMax === vMin) vMax = vMin + 1;
    const tMin = times.length ? times[0] : 0;
    let tMax = times.length ? times[times.length - 1] : vals.length - 1;
    if (tMax === tMin) tMax = tMin + 1;
    const px = (tt: number) => padL + (tt - tMin) / (tMax - tMin) * (W - padL - padR);
    const py = (v: number) => padT + (1 - (v - vMin) / (vMax - vMin)) * (H - padT - padB);
    const pts = vals.map((v, k) => ({ x: px(times.length ? times[k] : k), y: py(v) }));
    const d = pts.map((p, k) => `${k === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
    return { vMin, vMax, tMax, py, pts, d };
  }, [vals, times, W, H, hasData]);

  const pick = (x: number) => {
    if (!g) return;
    let best = -1, bestD = 1e9;
    g.pts.forEach((p, i) => { const dx = Math.abs(p.x - x); if (dx < bestD) { bestD = dx; best = i; } });
    setHover(bestD > 24 ? -1 : best);
  };

  return (
    <View style={{ marginTop: 10 }}>
      <Text style={{ color: t.text, fontSize: 13, fontWeight: '700', marginBottom: 4 }}>
        {series.label}{hasData ? '' : ' — no samples'}
      </Text>
      <View
        onLayout={e => setW(Math.round(e.nativeEvent.layout.width))}
        onStartShouldSetResponder={() => true}
        onMoveShouldSetResponder={() => true}
        onResponderGrant={e => pick(e.nativeEvent.locationX)}
        onResponderMove={e => pick(e.nativeEvent.locationX)}
        style={{ height: H, borderRadius: 8, borderWidth: 1, borderColor: t.border, backgroundColor: t.card, overflow: 'hidden' }}>
        {g && (
          <Svg width="100%" height={H} viewBox={`0 0 ${W} ${H}`}>
            {[0, 1, 2].map(k => {
              const v = g.vMin + (g.vMax - g.vMin) * k / 2;
              return (
                <React.Fragment key={k}>
                  <Line x1={padL} y1={g.py(v)} x2={W - padR} y2={g.py(v)} stroke={t.mutedText} strokeOpacity={0.18} strokeWidth={1} />
                  <SvgText x={padL - 6} y={g.py(v) + 3} fill={t.mutedText} fontSize={10} textAnchor="end">{String(Math.round(v))}</SvgText>
                </React.Fragment>
              );
            })}
            <Path d={`M${padL},${padT} L${padL},${H - padB} L${W - padR},${H - padB}`} stroke={t.mutedText} strokeOpacity={0.5} strokeWidth={1} fill="none" />
            <SvgText x={padL} y={H - padB + 14} fill={t.mutedText} fontSize={10} textAnchor="middle">0:00</SvgText>
            <SvgText x={W - padR} y={H - padB + 14} fill={t.mutedText} fontSize={10} textAnchor="end">{clock(g.tMax)}</SvgText>
            <Path d={g.d} stroke={t.accent} strokeWidth={2} strokeLinejoin="round" fill="none" />
            {hover >= 0 && hover < g.pts.length && (
              <Circle cx={g.pts[hover].x} cy={g.pts[hover].y} r={5} fill={t.text} />
            )}
          </Svg>
        )}
        {g && hover >= 0 && hover < g.pts.length && (
          <View pointerEvents="none" style={{
            position: 'absolute', top: Math.max(2, g.pts[hover].y - 44),
            left: Math.max(2, Math.min(W - 72, g.pts[hover].x - 35)), minWidth: 70,
            paddingHorizontal: 8, paddingVertical: 5, borderRadius: 8, borderWidth: 1,
            borderColor: t.border, backgroundColor: t.cardNested, alignItems: 'center' }}>
            <Text style={{ color: t.mutedText, fontSize: 10 }}>{clock(times.length ? times[hover] : hover)}</Text>
            <Text style={{ color: t.accent, fontSize: 12, fontWeight: '700' }}>{String(vals[hover])}</Text>
          </View>
        )}
      </View>
    </View>
  );
}
