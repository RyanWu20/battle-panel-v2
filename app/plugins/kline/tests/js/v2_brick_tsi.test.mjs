import test from 'node:test';
import assert from 'node:assert/strict';
import { calcBrick } from '../../frontend/v2/indicators_calc.js?v=0.9.80';
import { createBrickCraftPrimitive } from '../../frontend/v2/sub_render.js?v=0.9.80';
import { buildSubLegendRows } from '../../frontend/v2/sub_legend.js?v=0.9.80';

function makeMockCanvas(w = 320, h = 120) {
  const ops = [];
  let depth = 0, alpha = 1;
  const stack = [];
  const ctx = {
    fillStyle: '', strokeStyle: '', lineWidth: 1, lineCap: 'butt', lineJoin: 'miter',
    get globalAlpha() { return alpha; },
    set globalAlpha(v) { alpha = v; },
    save() { depth += 1; stack.push(alpha); },
    restore() { depth -= 1; alpha = stack.pop() ?? 1; },
    beginPath() { ops.push({ op: 'beginPath' }); },
    closePath() { ops.push({ op: 'closePath' }); },
    moveTo(x, y) { ops.push({ op: 'moveTo', x, y }); },
    lineTo(x, y) { ops.push({ op: 'lineTo', x, y }); },
    quadraticCurveTo(cx, cy, x, y) { ops.push({ op: 'quad', cx, cy, x, y }); },
    rect(x, y, rw, rh) { ops.push({ op: 'rect', x, y, rw, rh }); },
    fill() { ops.push({ op: 'fill', style: ctx.fillStyle, alpha }); },
    stroke() { ops.push({ op: 'stroke', style: ctx.strokeStyle, alpha, lw: ctx.lineWidth }); },
    fillRect(x, y, rw, rh) { ops.push({ op: 'fillRect', x, y, rw, rh, style: ctx.fillStyle, alpha }); },
    createLinearGradient(_x0, y0, _x1, y1) {
      const g = { y0, y1, stops: [], addColorStop(t, c) { this.stops.push([t, c]); } };
      ops.push({ op: 'grad', g });
      return g;
    },
  };
  return { ops, getContext: () => ctx, stackDepth: () => depth, finalAlpha: () => alpha, w, h };
}

test('calcBrick: causal TSI(CLOSE,6,6), prefix anti-lookahead, fake lower-wick weak reversal & sub-zero trough resonance', () => {
  assert.deepEqual(calcBrick([]), { values: [], candles: [], reversals: [], streaks: [], tsi: [], tsiDelta: [], dcbp: [], revStates: [] });

  // Warm-up safety (<7 bars must never emit false boundary dcbp=true; flat closes yield tsi=0 without NaN)
  const flatBars = Array.from({ length: 12 }, (_, i) => ({ time: 1000 + i, open: 10, high: 10, low: 10, close: 10 }));
  const flatRes = calcBrick(flatBars);
  assert.equal(flatRes.tsi[0], null);
  for (let i = 1; i < 12; i += 1) assert.equal(flatRes.tsi[i], 0);
  assert.ok(flatRes.dcbp.every((v) => v === false));

  // 1) Sub-zero 6-bar trough bounce -> 'resonant' ('B+') at idx=15
  // 2) Shallow 1-bar dip in strong uptrend (tsi[i-1] > 0) followed by strong breakout -> 'normal' ('B') at idx=24
  // 3) Window-collapse / lower-shadow fake reversal while close still drops (tsiDelta <= 0, BYD 10/23 pattern) -> 'weak' ('b')
  const rawSeq = [
    [10.0, 10.3, 9.9, 10.2], [10.2, 10.6, 10.1, 10.5], [10.5, 10.9, 10.4, 10.8], [10.8, 11.2, 10.7, 11.1],
    [11.1, 11.5, 11.0, 11.4], [11.4, 11.7, 11.2, 11.6], [11.6, 11.9, 11.5, 11.8], [11.8, 12.1, 11.7, 12.0],
    [12.0, 12.0, 11.4, 11.5], [11.5, 11.6, 11.0, 11.1], [11.1, 11.2, 10.6, 10.7], [10.7, 10.8, 10.2, 10.3],
    [10.3, 10.4, 9.8, 9.9], [9.9, 10.0, 9.5, 9.6], [9.6, 9.7, 9.2, 9.3],
    [9.3, 10.0, 9.3, 9.95], // idx 15: resonant ('B+')
    [9.95, 10.5, 9.9, 10.45], [10.45, 11.0, 10.4, 10.95], [10.95, 11.6, 10.9, 11.55], [11.55, 12.2, 11.5, 12.15],
    [12.15, 12.8, 12.1, 12.75], [12.75, 13.4, 12.7, 13.35], [13.35, 14.0, 13.3, 13.95],
    [13.95, 13.95, 12.9, 13.0], // idx 23: 1-bar pullback (brick green, tsi remains > 0)
    [13.0, 14.6, 13.0, 14.55], // idx 24: strong breakout reversal while tsi[23] > 0 -> normal ('B')
    // Setup for lower-shadow / high-rolloff fake brick reversal while close still drops (BYD 10/23 mechanism):
    [14.55, 16.5, 14.4, 14.5],  // idx 25: high 16.5 anchor
    [14.5, 11.95, 11.2, 11.92], // idx 26: gap-down drop (window hi still 16.5 -> brick green)
    [11.92, 11.93, 10.9, 11.90], // idx 27: lower close, long lower wick (window hi still 16.5 -> brick green)
    [11.90, 11.91, 10.5, 11.89], // idx 28: lower close, deep lower wick 10.5 (window hi still 16.5 -> brick green)
    [11.6, 11.90, 11.2, 11.88],  // idx 29: 16.5 rolls out! window [26..29] hi=11.95, lo=10.5 -> C=11.88 sits at 95.2% of 4d range (Brick flips RED) while Close 11.89->11.88 & TSI still fall!
  ];
  const bars = rawSeq.map(([o, h, l, c], i) => ({ time: 2000 + i, open: o, high: h, low: l, close: c }));
  const res = calcBrick(bars);

  const rev15 = res.reversals.find((r) => r.idx === 15);
  assert.ok(rev15, 'Bar 15 must trigger Brick 1st-red-bar sub-zero trough resonance (even from 0->0->+ zero floor)');
  assert.equal(rev15.state, 'resonant');
  assert.equal(rev15.resonant, true);
  assert.equal(rev15.weak, false);
  assert.equal(rev15.label, 'B+');
  assert.equal(res.dcbp[15], true);
  assert.ok(res.tsi[14] < 0 && res.tsiDelta[15] > 0);
  // Explicitly verify multi-day 0-floor bottom (values[i-2]===0 && values[i-1]===0 -> values[i]>0, BYD 10/15 pattern) still triggers B+
  const deepZeroSeq = Array.from({ length: 16 }, (_, k) => ({
    time: 4000 + k, open: 20 - k * 0.4, high: 20.05 - k * 0.4, low: 19.58 - k * 0.4, close: 19.6 - k * 0.4,
  })).concat([{ time: 4016, open: 13.6, high: 14.5, low: 13.6, close: 14.45 }]);
  const resDeep = calcBrick(deepZeroSeq);
  assert.equal(resDeep.values[14], 0);
  assert.equal(resDeep.values[15], 0);
  assert.ok(resDeep.values[16] > 0);
  assert.equal(resDeep.revStates[16], 'resonant');
  assert.equal(resDeep.reversals.find((r) => r.idx === 16)?.label, 'B+');

  const rev24 = res.reversals.find((r) => r.idx === 24);
  assert.ok(rev24, 'Bar 24 shallow bull pullback bounce must trigger normal reversal');
  assert.equal(rev24.state, 'normal');
  assert.equal(rev24.label, 'B');
  assert.ok(res.tsi[23] > 0 && res.tsiDelta[24] > 0);

  const revWeak = res.reversals.find((r) => r.weak === true);
  assert.ok(revWeak, `expected weak fake reversal at idx 29, got reversals=${JSON.stringify(res.reversals)}`);
  assert.equal(revWeak.state, 'weak');
  assert.equal(revWeak.resonant, false);
  assert.equal(revWeak.label, 'b');
  assert.ok(revWeak.tsiDelta <= 0, `expected falling close TSI delta <= 0, got ${revWeak.tsiDelta}`);

  // Strict causal prefix invariance (anti-lookahead gate)
  const futureShock = bars.concat([
    { time: 3001, open: 11.5, high: 25.0, low: 5.0, close: 22.0 },
    { time: 3002, open: 22.0, high: 23.0, low: 3.0, close: 4.0 },
  ]);
  const resFuture = calcBrick(futureShock);
  assert.deepEqual(resFuture.values.slice(0, bars.length), res.values);
  assert.deepEqual(resFuture.tsi.slice(0, bars.length), res.tsi);
  assert.deepEqual(resFuture.dcbp.slice(0, bars.length), res.dcbp);
  assert.deepEqual(resFuture.revStates.slice(0, bars.length), res.revStates);
});

test('createBrickCraftPrimitive & buildSubLegendRows: glass/obsidian/classic rendering & zero-clutter HUD tags', () => {
  const pal = { up: 'var(--up)', down: 'var(--down)', warn: 'var(--warn)', dim: 'var(--dim)', bg: 'var(--bg)', isDark: true };
  const candles = [
    { time: 10, open: 12, high: 12, low: 4, close: 4 },
    { time: 11, open: 4, high: 14, low: 4, close: 14 }, // weak ('b')
    { time: 12, open: 0, high: 16, low: 0, close: 16 }, // resonant ('B+')
  ];
  const revStates = [null, 'weak', 'resonant'];
  const mockChart = {
    timeScale: () => ({
      getVisibleLogicalRange: () => ({ from: 0, to: 3 }),
      logicalToCoordinate: (i) => 40 + i * 24,
    }),
  };
  const mockSeries = { priceToCoordinate: (v) => 96 - v * 3 };

  for (const style of ['glass', 'obsidian', 'classic']) {
    const cv = makeMockCanvas(240, 120);
    const target = { useBitmapCoordinateSpace(fn) { fn({ context: cv.getContext('2d'), horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 240, height: 120 } }); } };
    const prim = createBrickCraftPrimitive({ palette: pal, enabled: true, style, candles, revStates });
    prim.attached({ chart: mockChart, series: mockSeries, requestUpdate: () => {} });
    prim.paneViews()[0].renderer().draw(target);
    assert.equal(cv.stackDepth(), 0);
    assert.equal(cv.finalAlpha(), 1);
    const pedRects = cv.ops.filter((o) => o.op === 'fillRect' && o.style === pal.up && o.y >= 96 && o.y + o.rh <= 120);
    assert.ok(pedRects.length >= 1, `${style} must draw bottom zero-height resonance micro-pedestal inside bitmap bounds`);
  }

  // Sub-legend HUD rows emit state micro-tag ONLY on resonant / weak bars
  const ind = { brick: { values: [4, 14, 16], candles, revStates } };
  const kd = [{}, {}, {}];
  const rNorm = buildSubLegendRows({ panes: [240, 70], keys: ['brick'], solo: -1, kd, ind, idx: 0 });
  assert.deepEqual(rNorm[0].parts.map((p) => p.label), ['砖形图']);
  const rWeak = buildSubLegendRows({ panes: [240, 70], keys: ['brick'], solo: -1, kd, ind, idx: 1 });
  assert.deepEqual(rWeak[0].parts.map((p) => p.label), ['砖形图', '动量未拐']);
  assert.equal(rWeak[0].parts[1].color, 'var(--dim)');
  const rRes = buildSubLegendRows({ panes: [240, 70], keys: ['brick'], solo: -1, kd, ind, idx: 2 });
  assert.deepEqual(rRes[0].parts.map((p) => p.label), ['砖形图', '谷底共振']);
  assert.equal(rRes[0].parts[1].color, 'var(--up)');
});
