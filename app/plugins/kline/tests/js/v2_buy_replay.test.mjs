import test from 'node:test';
import assert from 'node:assert/strict';

import { MAIN_KEYS, createDefaultMain, createDefaultSettings, createKlineStore, mergeSettingsInto } from '../../frontend/v2/store.js?v=0.9.80';
import { createIndPanel } from '../../frontend/v2/ind_panel.js?v=0.9.80';
import {
  HORIZONS, baseVars, buildBuyEpisodes, calcBuyReplay, calcBuySignals,
  computeB1, computeB234, computeBrickSeries, formatBuyReplaySummary,
  isHaltedBar, isOneWordLimitUp, limitUpBoardThr, summarizeEpisodes,
} from '../../frontend/v2/buy_replay_calc.js?v=0.9.80';
import { buildBuyReplayTipHtml, createBuyReplayPrimitive, createBuyReplayTooltip } from '../../frontend/v2/buy_replay_render.js?v=0.9.80';

function mkBar(i, o, h, l, c, v = 100000) {
  const d = new Date(Date.UTC(2026, 0, 1) + i * 86400000);
  const p = (n) => (n < 10 ? '0' + n : String(n));
  const t8 = `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}`;
  return { time: Math.floor(d.getTime() / 1000), t8, open: o, high: h, low: l, close: c, volume: v, amount: v * c };
}

function buildBullWarmup(n = 126) {
  const bars = [];
  for (let i = 0; i < n - 2; i += 1) {
    const c = Number((20 + i * 0.12).toFixed(4));
    bars.push(mkBar(i, Number((c - 0.06).toFixed(4)), Number((c + 0.18).toFixed(4)), Number((c - 0.16).toFixed(4)), c, 120000));
  }
  // 2 pre-dip bars with high volume so K/D cool down toward J < 16 while VM10 stays high
  const top = bars[bars.length - 1].close;
  bars.push(mkBar(n - 2, Number((top - 0.05).toFixed(4)), Number((top + 0.05).toFixed(4)), Number((top - 0.42).toFixed(4)), Number((top - 0.36).toFixed(4)), 135000));
  bars.push(mkBar(n - 1, Number((top - 0.36).toFixed(4)), Number((top - 0.25).toFixed(4)), Number((top - 0.72).toFixed(4)), Number((top - 0.66).toFixed(4)), 125000));
  return bars;
}

function mockCanvasCtx(log) {
  return {
    globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1, font: '', textAlign: '', textBaseline: '',
    save() {}, restore() {}, setLineDash() {}, beginPath() {}, closePath() {},
    moveTo(x, y) { log.moves += 1; }, lineTo(x, y) { log.lines += 1; },
    quadraticCurveTo(cx, cy, x, y) { log.quads += 1; }, rect(x, y, w, h) { log.rects += 1; },
    arc(x, y, r) { log.arcs.push({ x, y, r }); },
    fill() { log.fills += 1; }, stroke() { log.strokes += 1; },
    fillText(txt, x, y) { log.texts.push({ txt, x, y }); },
    measureText(txt) { return { width: String(txt).length * 7 }; },
  };
}

function runPrimitiveDraw(prim, bars) {
  const log = { moves: 0, lines: 0, quads: 0, rects: 0, arcs: [], fills: 0, strokes: 0, texts: [] };
  const ctx = mockCanvasCtx(log);
  const chart = {
    panes: () => [{ getHeight: () => 360 }],
    timeScale: () => ({
      logicalToCoordinate: (idx) => 16 + idx * 9,
      getVisibleLogicalRange: () => ({ from: 0, to: Math.max(10, bars.length - 1) }),
    }),
  };
  const series = { priceToCoordinate: (p) => (Number.isFinite(p) ? 300 - (p - 15) * 8 : null) };
  prim.attached({ chart, series, requestUpdate() {} });
  for (const pv of prim.paneViews()) {
    pv.renderer().draw({
      useBitmapCoordinateSpace(fn) {
        fn({ context: ctx, horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 1200, height: 360 } });
      },
    });
  }
  return log;
}

test('A1: default off, zero pixel draw when disabled, and boundary silence on intraday/minute/index', () => {
  assert.ok(MAIN_KEYS.includes('buyReplay'));
  const defMain = createDefaultMain();
  assert.deepEqual(defMain.buyReplay, { enabled: false, showFailed: true, horizon: 10 });
  const settings = createDefaultSettings();
  assert.equal(settings.main.buyReplay.enabled, false);
  assert.equal(settings.tpl.saved.every((s) => s.main.buyReplay.enabled === false), true);

  const merged = mergeSettingsInto(createDefaultSettings(), { main: { buyReplay: { enabled: true, horizon: 99, showFailed: false } } });
  assert.equal(merged.main.buyReplay.enabled, true);
  assert.equal(merged.main.buyReplay.horizon, 10, 'invalid horizon falls back to 10');
  assert.equal(merged.main.buyReplay.showFailed, false);

  const bars = buildBullWarmup(135);
  assert.equal(calcBuyReplay(bars, { period: 'm15' }).available, false);
  assert.equal(calcBuyReplay(bars, { period: 't' }).available, false);
  assert.equal(calcBuyReplay(bars, { period: 'd', isTi: true }).available, false);
  assert.equal(calcBuyReplay(bars, { period: 'd', isMarketIndex: true }).available, false);
  assert.equal(calcBuyReplay(bars.slice(0, 80), { period: 'w' }).available, false);

  const prim = createBuyReplayPrimitive({ enabled: false });
  const replay = calcBuyReplay(bars, { period: 'd' });
  prim.update({ enabled: false, bars, replay });
  const log = runPrimitiveDraw(prim, bars);
  assert.equal(log.fills, 0);
  assert.equal(log.strokes, 0);
  assert.equal(log.texts.length, 0);
  assert.equal(prim.hitTest(50, 50, 120), null);
});

test('A3: 4 consecutive rawB1 bars merge into 1 single Episode with only 1 B1·首 marker', () => {
  const bars = buildBullWarmup(126);
  const lastC = bars[bars.length - 1].close;
  // 4 consecutive pullback shrink-volume days keeping J < 16 and above LT_T1 * 0.95
  const pullCloses = [lastC - 0.55, lastC - 0.72, lastC - 0.80, lastC - 0.76];
  pullCloses.forEach((c, k) => {
    bars.push(mkBar(126 + k, Number((c - 0.04).toFixed(4)), Number((c + 0.06).toFixed(4)), Number((c - 0.08).toFixed(4)), Number(c.toFixed(4)), 42000 - k * 2000));
  });
  const sigs = calcBuySignals(bars);
  // Ensure 4 consecutive rawB1 triggers at 126..129
  for (let idx = 126; idx <= 129; idx += 1) {
    assert.equal(Boolean(sigs.b1.B1_Y[idx] || sigs.b1.B1_W[idx]), true, `bar ${idx} must trigger rawB1`);
  }
  const res = calcBuyReplay(bars, { period: 'd', code: '600519.SH' });
  assert.equal(res.episodes.length, 1);
  assert.deepEqual(res.episodes[0].rawDays, [126, 127, 128, 129]);
  assert.equal(res.episodes[0].startIdx, 126);
  assert.equal(res.episodes[0].outcome, 'open');

  const prim = createBuyReplayPrimitive({ enabled: true, palette: { isDark: true, warn: 'var(--warn)', warnBg: 'var(--warn-bg)', warnInk: 'var(--warn-ink)', up: 'var(--up)', upBg: 'var(--up-bg)', upInk: 'var(--up-ink)', dim: 'var(--dim)', card: 'var(--card)', card2: 'var(--card2)' } });
  prim.update({ enabled: true, bars, replay: res, showFailed: true, horizon: 10 });
  const log = runPrimitiveDraw(prim, bars);
  assert.deepEqual(log.texts.map((t) => t.txt), ['B1·首']);
});

test('A4: B1 upgrading to B2 on 3rd post-B1 bar downgrades startIdx to dot and lights B2 only', () => {
  const bars = buildBullWarmup(126);
  const lastC = bars[bars.length - 1].close;
  // Bar 126: B1 pullback
  const c0 = Number((lastC - 0.65).toFixed(4));
  bars.push(mkBar(126, Number((c0 - 0.05).toFixed(4)), Number((c0 + 0.05).toFixed(4)), Number((c0 - 0.09).toFixed(4)), c0, 42000));
  // Bar 127 & 128: mild watching consolidation
  const c1 = Number((c0 - 0.12).toFixed(4));
  bars.push(mkBar(127, c1, Number((c1 + 0.08).toFixed(4)), Number((c1 - 0.08).toFixed(4)), c1, 40000));
  const c2 = Number((c1 + 0.04).toFixed(4));
  bars.push(mkBar(128, Number((c2 - 0.03).toFixed(4)), Number((c2 + 0.06).toFixed(4)), Number((c2 - 0.06).toFixed(4)), c2, 41000));
  // Bar 129 (3rd post-B1 bar): strong B2 confirmation (+4.6%, volume expansion, tiny upper wick, J turns up)
  const c3 = Number((c2 * 1.046).toFixed(4));
  bars.push(mkBar(129, Number((c2 * 1.002).toFixed(4)), Number((c3 + 0.04).toFixed(4)), Number((c2 * 0.999).toFixed(4)), c3, 96000));

  const res = calcBuyReplay(bars, { period: 'd', code: '600519.SH' });
  assert.equal(res.episodes.length, 1);
  const ep = res.episodes[0];
  assert.equal(ep.startIdx, 126);
  assert.equal(ep.b2Idx, 129);
  assert.equal(ep.outcome, 'confirmed_b2');
  assert.equal(ep.startMarker, 'dot');

  const prim = createBuyReplayPrimitive({ enabled: true, palette: { isDark: true, warn: 'var(--warn)', warnBg: 'var(--warn-bg)', warnInk: 'var(--warn-ink)', up: 'var(--up)', upBg: 'var(--up-bg)', upInk: 'var(--up-ink)', dim: 'var(--dim)', card: 'var(--card)', card2: 'var(--card2)' } });
  prim.update({ enabled: true, bars, replay: res, showFailed: true, horizon: 10 });
  const log = runPrimitiveDraw(prim, bars);
  assert.deepEqual(log.texts.map((t) => t.txt), ['B2'], 'startIdx must downgrade to dot, leaving only B2 text pill');
  assert.ok(log.arcs.length >= 2, 'startIdx dot rendered via arc');
  const hitDot = prim.hitTest(null, log.arcs[0].y, 126);
  const hitB2 = prim.hitTest(null, log.texts[0].y, 129);
  assert.equal(hitDot?.kind, 'b1_dot');
  assert.equal(hitB2?.kind, 'b2');
});

test('A5: breakdown and >15-bar timeout preserve B1✗ failure trace and enter denominator', () => {
  // 1) Breakdown failure
  const barsBrk = buildBullWarmup(126);
  const c0 = Number((barsBrk[125].close - 0.65).toFixed(4));
  barsBrk.push(mkBar(126, Number((c0 - 0.05).toFixed(4)), Number((c0 + 0.05).toFixed(4)), Number((c0 - 0.08).toFixed(4)), c0, 42000));
  // Drop below invalidPrice * 0.998 and keep volume expanded so no second shrink-vol B1 opens
  const crashC = Number((c0 * 0.82).toFixed(4));
  barsBrk.push(mkBar(127, c0, c0, Number((crashC - 0.1).toFixed(4)), crashC, 160000));
  for (let k = 1; k <= 12; k += 1) barsBrk.push(mkBar(127 + k, crashC, crashC + 0.1, crashC - 0.1, crashC, 165000));

  const resBrk = calcBuyReplay(barsBrk, { period: 'd', code: '000002.SZ' });
  assert.equal(resBrk.episodes.length, 1);
  assert.equal(resBrk.episodes[0].outcome, 'failed');
  assert.equal(resBrk.episodes[0].failReason, 'breakdown');
  assert.equal(resBrk.summary.total, 1);
  assert.equal(resBrk.summary.failed, 1);
  assert.equal(resBrk.summary.all.count, 1);

  // 2) Timeout failure (15 post-B1 bars without B2 or breakdown)
  const barsTo = buildBullWarmup(126);
  barsTo.push(mkBar(126, Number((c0 - 0.05).toFixed(4)), Number((c0 + 0.05).toFixed(4)), Number((c0 - 0.08).toFixed(4)), c0, 42000));
  for (let k = 1; k <= 16; k += 1) {
    const flatC = Number((c0 + 0.08).toFixed(4));
    barsTo.push(mkBar(126 + k, flatC, Number((flatC + 0.05).toFixed(4)), Number((flatC - 0.04).toFixed(4)), flatC, 39000));
  }
  const resTo = calcBuyReplay(barsTo, { period: 'd', code: '000002.SZ' });
  assert.equal(resTo.episodes[0].outcome, 'failed');
  assert.equal(resTo.episodes[0].failReason, 'timeout');
  assert.equal(resTo.episodes[0].failIdx, 126 + 15);

  const prim = createBuyReplayPrimitive({ enabled: true, palette: { isDark: true, warn: 'var(--warn)', warnBg: 'var(--warn-bg)', warnInk: 'var(--warn-ink)', up: 'var(--up)', upBg: 'var(--up-bg)', upInk: 'var(--up-ink)', dim: 'var(--dim)', card: 'var(--card)', card2: 'var(--card2)' } });
  prim.update({ enabled: true, bars: barsBrk, replay: resBrk, showFailed: true, horizon: 10 });
  assert.deepEqual(runPrimitiveDraw(prim, barsBrk).texts.map((t) => t.txt), ['B1✗']);
  prim.update({ enabled: true, bars: barsBrk, replay: resBrk, showFailed: false, horizon: 10 });
  assert.deepEqual(runPrimitiveDraw(prim, barsBrk).texts.map((t) => t.txt), [], 'showFailed=false hides B1✗ marker');
});

test('A6: strict PIT prefix invariance across all truncations k < n', () => {
  const bars = buildBullWarmup(126);
  // Segment 1: B1 at 126 -> B2 at 129
  let c = Number((bars[125].close - 0.65).toFixed(4));
  bars.push(mkBar(126, c - 0.05, c + 0.05, c - 0.08, c, 42000));
  bars.push(mkBar(127, c - 0.1, c + 0.02, c - 0.14, c - 0.1, 40000));
  bars.push(mkBar(128, c - 0.08, c + 0.04, c - 0.11, c - 0.06, 40500));
  const b2c = Number(((c - 0.06) * 1.046).toFixed(4));
  bars.push(mkBar(129, c - 0.04, b2c + 0.03, c - 0.06, b2c, 98000));
  // Segment 2: continue rising 18 bars, then B1 -> breakdown
  for (let i = 130; i < 148; i += 1) {
    const rc = Number((b2c + (i - 129) * 0.14).toFixed(4));
    bars.push(mkBar(i, rc - 0.05, rc + 0.15, rc - 0.12, rc, 115000));
  }
  const cMid = Number((bars[147].close - 0.7).toFixed(4));
  bars.push(mkBar(148, cMid - 0.05, cMid + 0.05, cMid - 0.08, cMid, 43000));
  bars.push(mkBar(149, cMid - 0.04, cMid + 0.03, cMid - 0.07, cMid - 0.03, 41000));
  const brkC = Number((cMid * 0.87).toFixed(4));
  bars.push(mkBar(150, cMid, cMid, brkC - 0.08, brkC, 125000));
  for (let i = 151; i < 165; i += 1) bars.push(mkBar(i, brkC, brkC + 0.1, brkC - 0.1, brkC + 0.02, 70000));

  const full = calcBuyReplay(bars, { period: 'd', code: '600519.SH' });
  assert.ok(full.episodes.length >= 2);

  for (let k = 120; k < bars.length; k += 1) {
    const sub = calcBuyReplay(bars.slice(0, k + 1), { period: 'd', code: '600519.SH' });
    const expectedEps = full.episodes.filter((e) => e.startIdx <= k);
    assert.equal(sub.episodes.length, expectedEps.length, `episode count mismatch at k=${k}`);
    for (let j = 0; j < expectedEps.length; j += 1) {
      const fe = expectedEps[j], se = sub.episodes[j];
      assert.equal(se.startIdx, fe.startIdx);
      assert.equal(se.firstKind, fe.firstKind);
      assert.ok(Math.abs(se.invalidPrice - fe.invalidPrice) <= 1e-12);
      assert.deepEqual(se.rawDays, fe.rawDays.filter((d) => d <= k));
      if (fe.b2Idx != null && fe.b2Idx <= k) {
        assert.equal(se.b2Idx, fe.b2Idx);
        assert.equal(se.outcome, 'confirmed_b2');
      } else if (fe.failIdx != null && fe.failIdx <= k) {
        assert.equal(se.failIdx, fe.failIdx);
        assert.equal(se.outcome, 'failed');
      } else if (fe.escapeIdx != null && fe.escapeIdx <= k) {
        assert.equal(se.escapeIdx, fe.escapeIdx);
        assert.equal(se.outcome, 'escaped');
      } else {
        assert.equal(se.status, 'OPEN');
        assert.equal(se.outcome, 'open');
        assert.equal(se.b2Idx, null);
        assert.equal(se.failIdx, null);
      }
    }
  }
});

test('A7: Episode-level statistics exclude halted bars, flag one-word limit-up across boards, and format tooltip/micro-panel', () => {
  assert.equal(limitUpBoardThr('600519.SH'), 9.5);
  assert.equal(limitUpBoardThr('300750.SZ'), 19.3);
  assert.equal(limitUpBoardThr('688981.SH'), 19.3);
  assert.equal(limitUpBoardThr('830799.BJ'), 29.3);

  assert.equal(isHaltedBar(mkBar(0, 10, 10, 10, 10, 0)), true);
  assert.equal(isOneWordLimitUp(mkBar(1, 11, 11, 11, 11, 50000), 10, '600519.SH'), true);
  assert.equal(isOneWordLimitUp(mkBar(1, 11, 11, 11, 11, 50000), 10, '300750.SZ'), false);
  assert.equal(isOneWordLimitUp(mkBar(1, 12, 12, 12, 12, 50000), 10, '300750.SZ'), true);

  const bars = [];
  for (let i = 0; i < 80; i += 1) bars.push(mkBar(i, 10, 10.2, 9.8, 10, 80000));
  // Ep 1 at idx 5: normal win (+10% at idx 15)
  bars[15] = mkBar(15, 10.8, 11.1, 10.7, 11.0, 90000);
  // Ep 2 at idx 20: next bar (21) is one-word limit-up (+10%)
  bars[21] = mkBar(21, 11.0, 11.0, 11.0, 11.0, 25000);
  bars[30] = mkBar(30, 11.4, 11.6, 11.2, 11.5, 90000);
  // Ep 3 at idx 40: bar 45 is halted (volume=0) -> excluded from T+10 denominator
  bars[45] = mkBar(45, 10, 10, 10, 10, 0);

  const fakeEps = [
    { id: 1, startIdx: 5, startD8: bars[5].t8, firstKind: 'Y', hasY: true, hasW: false, rawDays: [5, 6, 7], endBandIdx: 8, invalidPrice: 9.5, outcome: 'confirmed_b2', b2Idx: 8, b2D8: bars[8].t8 },
    { id: 2, startIdx: 20, startD8: bars[20].t8, firstKind: 'W', hasY: false, hasW: true, rawDays: [20], endBandIdx: 20, invalidPrice: 9.5, outcome: 'open', b2Idx: null },
    { id: 3, startIdx: 40, startD8: bars[40].t8, firstKind: 'W', hasY: false, hasW: true, rawDays: [40], endBandIdx: 43, invalidPrice: 9.5, outcome: 'failed', failReason: 'breakdown', failIdx: 43, failD8: bars[43].t8, b2Idx: null },
  ];
  const standalone = [{ origin: 'standalone', b2Idx: 55, d8: bars[55].t8, close: 10 }];
  const sum = summarizeEpisodes(fakeEps, bars, { code: '600519.SH', horizon: 10, adj: 'raw', standaloneB2: standalone });

  assert.equal(sum.total, 3, 'total strictly counts episodes, never raw days or standalone B2');
  assert.equal(sum.confirmedB2, 1);
  assert.equal(sum.failed, 1);
  assert.equal(sum.excluded, 1, 'halted episode excluded');
  assert.equal(sum.limitUpBlocked, 1, 'one-word limit-up episode flagged');
  assert.equal(sum.all.count, 2);
  assert.equal(sum.tradable.count, 1);
  assert.equal(sum.sufficient, false, 'tradable < 5 marks insufficient sample');
  assert.equal(sum.isQfq, false);

  const txt = formatBuyReplaySummary(sum, 10);
  assert.ok(txt.includes('共 3 次机会'));
  assert.ok(txt.includes('样本不足'));
  assert.ok(txt.includes('非前复权'));
  assert.ok(txt.includes('一字板剔1'));
  assert.ok(txt.includes('停牌剔1'));

  const tipHtml = buildBuyReplayTipHtml({ kind: 'b1_dot', item: fakeEps[0], anchorIdx: 5 }, sum, false);
  assert.ok(tipHtml.includes('连 3 日 B1 归并'));
  assert.ok(tipHtml.includes('防守位 9.50'));
  assert.ok(tipHtml.includes('非前复权'));
});
