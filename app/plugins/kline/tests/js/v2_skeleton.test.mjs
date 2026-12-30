import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { createDataCache } from '../../frontend/v2/data_cache.js?v=0.9.80';
import { MAIN_KEYS, createDefaultSettings, createKlineStore, mergeSettingsInto } from '../../frontend/v2/store.js?v=0.9.80';
import { createIndPanel } from '../../frontend/v2/ind_panel.js?v=0.9.80';
import { buildCandleHudIndicators, resolveDefaultTrendVis } from '../../frontend/v2/sub_legend.js?v=0.9.80';
import { createHostChrome } from '../../frontend/v2/host_chrome.js?v=0.9.80';
import { createSkeletonPrimitive, layoutAnchorCallouts, syncScalePillsDom } from '../../frontend/v2/skeleton_render.js?v=0.9.80';
import { fuseSkeletonStruct } from '../../frontend/v2/struct_calc.js?v=0.9.80';
import { buildSkeletonCardModel, mountSkeletonSection } from '../../frontend/v2/skeleton_section.js?v=0.9.80';
import { mountScoreDrawer } from '../../frontend/v2/drawer_score.js?v=0.9.80';
import { calcNecklineAnchors } from '../../frontend/v2/anchor_math.js?v=0.9.80';
import { FAST_CANDIDATES, MA_CANDIDATES, MIN_PERIOD_RATIO, MIN_VALID_BARS, SLOW_CANDIDATES, calcSkeleton, limitPctOf, summarizeSkeletonHud } from '../../frontend/v2/skeleton_calc.js?v=0.9.80';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const V2_DIR = path.resolve(HERE, '../../frontend/v2');

function mkBar(i, o, h, l, c, v = 120000) {
  const d = new Date(Date.UTC(2026, 0, 1) + i * 86400000);
  const p = (n) => (n < 10 ? '0' + n : String(n));
  const t8 = `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}`;
  return { time: Math.floor(d.getTime() / 1000), t8, open: o, high: h, low: l, close: c, volume: v, amount: v * c };
}

function makeTrendMaSeries(n = 140, pullbackTail = false) {
  const bars = [];
  for (let i = 0; i < n; i += 1) {
    const base = 20 + i * 0.22;
    const cyc = i % 16;
    let c = base + 0.85, l = c - 0.35, h = c + 0.42;
    if (cyc === 8) {
      const maApprox = base - 1.95;
      l = maApprox - 0.05;
      c = maApprox + 0.18;
      h = c + 0.38;
    } else if (cyc === 9) {
      c = base + 0.35; l = base - 1.3; h = c + 0.45;
    }
    bars.push(mkBar(i, c - 0.12, h, l, c));
  }
  if (pullbackTail && n >= 40) {
    [0.0, 0.9, 2.95].forEach((dip, k) => {
      const idx = n - 3 + k, nc = bars[idx].close - dip;
      bars[idx] = mkBar(idx, nc + 0.22, nc + 0.35, nc - 0.25, nc);
    });
  }
  return bars;
}

function makeBoxSeries(n = 120) {
  const bars = [];
  for (let i = 0; i < n; i += 1) {
    const ph = Math.sin((i * 2 * Math.PI) / 14);
    const c = 15.0 + 1.05 * ph;
    const h = c + (ph > 0.75 ? 0.32 : 0.20);
    const l = c - (ph < -0.75 ? 0.32 : 0.20);
    bars.push(mkBar(i, c - 0.05 * ph, h, l, c));
  }
  return bars;
}

function makeLogChannelSeries(n = 130, slopePerBar = 0.0038) {
  const bars = [];
  for (let i = 0; i < n; i += 1) {
    const mid = 25.0 * Math.exp(slopePerBar * i);
    const wave = Math.sin((i * 2 * Math.PI) / 11);
    const c = mid * Math.exp(0.044 * wave);
    bars.push(mkBar(i, c * 0.998, c * 1.015, c * 0.985, c));
  }
  return bars;
}

function makeBollBandSeries(n = 110) {
  const bars = [];
  for (let i = 0; i < n; i += 1) {
    const zig = ((i % 2 === 0) ? 1 : -1) * (1.25 + (i % 5) * 0.35);
    const drift = Math.sin(i * 0.93) * 0.8 + Math.cos(i * 1.71) * 0.7;
    const c = 30.0 + zig + drift;
    bars.push(mkBar(i, 30.0 - zig * 0.4, c + 1.6, c - 1.6, c));
  }
  return bars;
}

function makeNoisyWhipSeries(n = 120) {
  const bars = [];
  let prev = 30.0;
  for (let i = 0; i < n; i += 1) {
    const cyc = i % 24;
    let c;
    if (cyc < 9) c = 26 + cyc * 1.35;
    else if (cyc < 12) c = 38 + (cyc - 8) * 1.8;
    else if (cyc < 21) c = 43 - (cyc - 12) * 1.95;
    else c = 25 - (cyc - 20) * 1.6;
    c += (i % 2 === 0 ? 0.4 : -0.4);
    bars.push(mkBar(i, prev, Math.max(prev, c) + 0.35, Math.min(prev, c) - 0.35, c));
    prev = c;
  }
  return bars;
}

test('skeleton_calc v2: pure A-share consensus fast/slow pools (3x4), INSUFFICIENT (<35 bars), and clean NOISY zero-line refusal', () => {
  assert.deepEqual(FAST_CANDIDATES.map((c) => c[0]), ['ma5', 'ma10', 'ma20']);
  assert.deepEqual(SLOW_CANDIDATES.map((c) => c[0]), ['ma30', 'ma60', 'ma120', 'ma250']);
  assert.equal(MA_CANDIDATES.length, 7);
  assert.equal(limitPctOf('600519.SH'), 0.10);
  assert.equal(limitPctOf('300750.SZ'), 0.20);
  assert.equal(limitPctOf('688981.SH'), 0.20);
  assert.equal(limitPctOf('830799.BJ'), 0.30);

  const shortBars = makeTrendMaSeries(MIN_VALID_BARS - 1);
  const ins = calcSkeleton(shortBars, { code: '600519.SH' });
  assert.equal(ins.available, false);
  assert.equal(ins.regime, 'INSUFFICIENT');
  assert.equal(ins.fastLine, null);
  assert.equal(ins.slowLine, null);
  assert.equal(ins.dynamicLine.length, shortBars.length);

  const noisy = calcSkeleton(makeNoisyWhipSeries(110), { code: '000001.SZ' });
  assert.equal(noisy.available, true);
  assert.equal(noisy.regime, 'NOISY');
  assert.equal(noisy.pairState, 'NOISY_WAIT');
  assert.equal(noisy.confidence, 'none');
  assert.equal(noisy.winnerLabel, '股性散乱');
  assert.equal(noisy.fastLine, null);
  assert.equal(noisy.slowLine, null);
  assert.ok(noisy.dynamicLine.every((v) => v === null), 'NOISY must draw zero moving-average lines');
});

test('skeleton_calc v2: continuous dual-rail TREND_MA (>=2.2x period ratio, 4-quadrant states, sub-new fallback) & envelopes', () => {
  const tr = calcSkeleton(makeTrendMaSeries(140, false), { code: '300750.SZ' });
  assert.equal(tr.regime, 'TREND_MA');
  assert.equal(tr.pairState, 'BULL_RESONANCE');
  assert.equal(tr.pairStateCn, '多头共振');
  assert.ok(tr.fastLine && tr.slowLine);
  assert.ok(tr.slowLine.effPeriod / tr.fastLine.effPeriod >= MIN_PERIOD_RATIO - 1e-9);
  assert.notDeepEqual(new Set([tr.fastLine.key, tr.slowLine.key]), new Set(['ma20', 'ma30']));
  assert.equal('segments' in tr, false, 'piecewise cliff-stitched segments must be retired in v2');
  assert.deepEqual(tr.dynamicLine, tr.slowLine.values);
  assert.ok(tr.anchors.length >= 2 && tr.anchors.length <= 5);
  assert.ok(tr.anchors.every((a) => typeof a.swingPct === 'number' && /^(快踩|慢撑|快压|慢压)/.test(a.tag)));

  const trPb = calcSkeleton(makeTrendMaSeries(140, true), { code: '300750.SZ' });
  assert.equal(trPb.regime, 'TREND_MA');
  assert.equal(trPb.pairState, 'BULL_PULLBACK');
  assert.equal(trPb.pairStateCn, '多头回档');

  // 320-bar MA250 annual support + BBI(3,6,12,24) pulse consolidation advantage over MA10
  const ma250Bars = [], cs250 = [];
  for (let i = 0; i < 320; i += 1) {
    let c, l, h;
    if (i < 250) { c = 18 + 0.032 * i; l = c - 0.20; h = c + 0.24; }
    else {
      const k = i - 250, ma250Cur = (cs250.slice(-249).reduce((a, b) => a + b, 0) + cs250[cs250.length - 1]) / 250;
      c = ma250Cur + 1.15 + 0.028 * k; l = c - 0.22; h = c + 0.30;
      if (k === 14 || k === 34 || k === 54) { l = ma250Cur - 0.03; c = ma250Cur + 0.22; h = ma250Cur + 0.68; }
      else if (k === 15 || k === 35 || k === 55) { l = ma250Cur + 0.30; c = ma250Cur + 1.05; h = ma250Cur + 1.38; }
    }
    cs250.push(c); ma250Bars.push(mkBar(i, c - 0.08, h, l, c));
  }
  const sk250 = calcSkeleton(ma250Bars, { code: '000568.SZ', mode: 'ma_only' });
  assert.equal(sk250.regime, 'TREND_MA');
  assert.equal(sk250.slowLine.key, 'ma250');

  const ma10Bars = [], csM = [];
  for (let i = 0; i < 120; i += 1) {
    const base = 20 + i * 0.24, cyc = i % 13;
    let c = base + ((cyc === 1 || cyc === 2) ? 2.10 : 0.75), l = c - 0.24, h = c + 0.30;
    if (i >= 25 && cyc === 10) {
      const ma10Cur = (csM.slice(-9).reduce((a, b) => a + b, 0) + base) / 10;
      l = ma10Cur - 0.04; c = ma10Cur + 0.10; h = ma10Cur + 0.42;
    } else if (i >= 25 && (cyc === 11 || cyc === 12)) { c = base + 0.85; l = c - 0.20; h = c + 0.45; }
    csM.push(c); ma10Bars.push(mkBar(i, c - 0.08, h, l, c));
  }
  const skMa10 = calcSkeleton(ma10Bars, { code: '300308.SZ' });
  assert.equal(skMa10.regime, 'TREND_MA');
  assert.equal(skMa10.fastLine.key, 'ma10');
  assert.equal(skMa10.slowLine.key, 'ma30');
  assert.equal(skMa10.stats.periodRatio, 3.0);

  // Sub-new short parabolic sample (46 bars: MA60 / sys_yellow not warmed up yet, pairs valid slow MA30/EMA34 at >=2.2x)
  const subNewBars = Array.from({ length: 46 }, (_, i) => {
    const base = 18 + 0.14 * i + 0.0065 * (i ** 2), cyc = i % 9;
    let c = base + 0.45, l = base + 0.18, h = base + 0.78;
    if (cyc === 5) { const dipP = base - (0.65 + 0.025 * i); l = dipP - 0.04; c = dipP + 0.16; h = dipP + 0.48; }
    return mkBar(i, c - 0.08, h, l, c);
  });
  const subNew = calcSkeleton(subNewBars, { code: '688981.SH' });
  assert.equal(subNew.regime, 'TREND_MA');
  assert.ok(subNew.fastLine && subNew.slowLine);
  assert.ok(subNew.slowLine.effPeriod / subNew.fastLine.effPeriod >= MIN_PERIOD_RATIO - 1e-9);

  const assertCleanEnvelope = (sk, isPivotRail) => {
    assert.ok(sk.envelope, `${sk.regime} must emit envelope`);
    for (const ac of sk.anchors) {
      assert.ok(ac.i >= sk.envelope.startIdx && ac.i <= sk.envelope.endIdx - 3, `${sk.regime} anchor ${ac.i} outside span`);
      const railPx = ac.kind === 'res' ? sk.envelope.upper[ac.i] : sk.envelope.lower[ac.i];
      assert.equal(ac.linePrice, railPx, `${sk.regime} anchor must sit strictly on drawn rail`);
    }
    if (isPivotRail) {
      assert.ok(sk.stats.winCount >= 4, `${sk.regime} requires >= 4 (2+2) verified swing touches`);
      assert.deepEqual(new Set(sk.anchors.map((a) => a.kind)), new Set(['sup', 'res']));
    }
  };

  const boxBars = makeBoxSeries(120);
  const box = calcSkeleton(boxBars, { code: '601398.SH' });
  assert.equal(box.regime, 'BOX_RANGE');
  assert.equal(box.pairState, 'RANGE_OSC');
  assert.equal(box.levels?.upperLabel, '箱顶');
  assert.equal(box.levels?.lowerLabel, '箱底');
  assertCleanEnvelope(box, true);

  // Blow-off spike inside span must not be quantile-clipped into a lower-ceiling fake box
  const spikedBox = boxBars.map((b, idx) => (idx === boxBars.length - 14 ? mkBar(idx, 16.2, 18.85, 16.0, 18.40) : b));
  const skSpiked = calcSkeleton(spikedBox, { code: '601398.SH' });
  if (skSpiked.regime === 'BOX_RANGE') assert.ok(skSpiked.envelope.startIdx > spikedBox.length - 14 || skSpiked.envelope.upperPrice >= 18.20);

  const boll = calcSkeleton(makeBollBandSeries(110), { code: '600036.SH' });
  assert.equal(boll.regime, 'NOISY', 'retired BOLL_BAND catch-all must fall back honestly to NOISY');
  assert.equal(boll.envelope, null);
  assert.ok(boll.candidates.every((c) => c.key !== 'boll20' && c.regime !== 'BOLL_BAND'));

  const upCh = calcSkeleton(makeLogChannelSeries(130, 0.0038), { code: '600519.SH' });
  assert.equal(upCh.regime, 'SLOPE_CHANNEL');
  assert.equal(upCh.direction, 'bull');
  assert.equal(upCh.winnerLabel, '上升通道');
  assertCleanEnvelope(upCh, true);

  const dnCh = calcSkeleton(makeLogChannelSeries(130, -0.0038), { code: '002594.SZ' });
  assert.equal(dnCh.regime, 'SLOPE_CHANNEL');
  assert.equal(dnCh.direction, 'bear');
  assert.equal(dnCh.winnerLabel, '下降通道');
  assertCleanEnvelope(dnCh, true);
});

test('skeleton_calc v2: Sim Replay PIT swingPct anti-lookahead & one-word locked-board + ETF 3-dec handling', () => {
  const base = makeTrendMaSeries(140, false);
  const cut = 85;
  const prefixPure = calcSkeleton(base.slice(0, cut), { code: '300750.SZ' });
  const mutatedFuture = base.map((b, idx) => (idx < cut ? { ...b } : mkBar(idx, b.open * 1.6, b.high * 1.8, b.low * 1.5, b.close * 1.7)));
  const prefixFromMutated = calcSkeleton(mutatedFuture.slice(0, cut), { code: '300750.SZ' });
  assert.deepEqual(prefixPure.anchors, prefixFromMutated.anchors, 'swingPct must strictly clamp at <= lastI with zero future leakage');
  assert.ok(prefixPure.anchors.every((a) => a.i <= cut - 4));

  const etfBars = makeTrendMaSeries(90, false).map((b) => ({
    ...b,
    open: Number((b.open * 0.05).toFixed(4)),
    high: Number((b.high * 0.05).toFixed(4)),
    low: Number((b.low * 0.05).toFixed(4)),
    close: Number((b.close * 0.05).toFixed(4)),
  }));
  const p0 = etfBars[69].close;
  for (let j = 1; j <= 3; j += 1) {
    const lim = Number((p0 * (1.10 ** j)).toFixed(3));
    etfBars[69 + j] = mkBar(69 + j, lim, lim, lim, lim, 15000);
  }
  const etfSk = calcSkeleton(etfBars, { code: '510300.SH' });
  assert.equal(etfSk.available, true);
  for (const ac of etfSk.anchors) {
    assert.ok(ac.i < 70 || ac.i > 72, `locked one-word board at ${ac.i} must never receive fake touch anchor credit`);
  }
});

test('auto-hide default Yellow-White lines when skeleton.enabled is true & restore cleanly with zero store dirty write', () => {
  let writes = 0;
  const store = createKlineStore({
    storage: { getItem: () => null, setItem: () => { writes += 1; } },
    remoteSync: false,
    readUserPrefsOnce: true,
  });
  const s0 = store.get().settings;
  assert.equal(s0.main.defaultTrend.enabled, true);
  assert.deepEqual(resolveDefaultTrendVis(s0.main), { showY: true, showW: true });

  // Turning skeleton.enabled on hides Yellow & White in chart_candle & host_chrome HUD without mutating defaultTrend.enabled
  const mainWithSkel = { ...s0.main, skeleton: { ...s0.main.skeleton, enabled: true } };
  assert.deepEqual(resolveDefaultTrendVis(mainWithSkel), { showY: false, showW: false });
  assert.equal(s0.main.defaultTrend.enabled, true, 'store.settings.main.defaultTrend.enabled must stay untouched');
  assert.equal(writes, 0);

  // Turning skeleton.enabled off immediately restores Yellow & White visibility
  const mainRestored = { ...mainWithSkel, skeleton: { ...mainWithSkel.skeleton, enabled: false } };
  assert.deepEqual(resolveDefaultTrendVis(mainRestored), { showY: true, showW: true });

  // Verify legacy showTactical: false migrates smoothly to showFast: false
  const mig = mergeSettingsInto(createDefaultSettings(), {
    ts: 1700000005,
    tpl: { active: 0, saved: [{ enabled: true, main: { skeleton: { enabled: true, showTactical: false } }, sub: {} }] },
  });
  assert.equal(mig.main.skeleton.showFast, false);

  // Verify host_chrome.renderCandleHud hides 黄线/白线 when skeleton.enabled is true and restores them when false
  const mkSimpleEl = () => {
    const e = { hidden: false, innerHTML: '', textContent: '', className: '', style: { setProperty() {} }, dataset: {}, attributes: {}, children: [], classList: { toggle() {}, add() {}, remove() {}, contains: () => false }, setAttribute(k, v) { e.attributes[k] = v; }, appendChild(c) { e.children.push(c); return c; }, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {} };
    return e;
  };
  const elMap = new Proxy({}, { get: (t, k) => (t[k] || (t[k] = mkSimpleEl())) });
  const dataEls = ['prog', 'nameEl', 'codeEl', 'metaBadge', 'priceEl', 'chgEl', 'histPill', 'histTxt', 'minLbl', 'body', 'drawRail', 'listDrawer', 'listCnt', 'listBody', 'stage', 'candleHud', 'candleHudLine1', 'candleHudLine2', 'candleHudScore', 'candleBoards', 'resizer', 'splitRight', 'splitInfo', 'vResizer', 'splitIntraHd', 'splitIntraTitle', 'intraHud', 'intraHudLine1', 'intraBoards', 'intraHudScore', 'footNote', 'notice', 'rightDrawer', 'customDrawerBody'].map((k) => { const e = elMap[k]; e.dataset.el = k; return e; });
  const rootEl = Object.assign(mkSimpleEl(), { querySelector: (s) => elMap[s], querySelectorAll: (s) => (s === '[data-el]' ? dataEls : []) });
  const stubDoc = { body: mkSimpleEl(), defaultView: null, createElement: () => rootEl, getElementById: () => null, addEventListener() {}, removeEventListener() {} };
  const chrome = createHostChrome(store, null, { doc: stubDoc, embedded: true });
  const bars = makeTrendMaSeries(140, false);
  const sk = calcSkeleton(bars, { code: '300750.SZ' });
  const hudInd = buildCandleHudIndicators({ closes: bars.map((b) => b.close), yellow: bars.map((b) => b.close - 1), white: bars.map((b) => b.close - 0.5), skeleton: sk }, bars.length - 1);
  chrome.renderCandleHud(bars[bars.length - 1], bars[bars.length - 2], hudInd, { main: mainWithSkel });
  const line2On = chrome.els.candleHudLine2.innerHTML;
  assert.ok(!line2On.includes('>黄线<') && !line2On.includes('>白线<'), 'HUD must hide fixed 黄线/白线 when skeleton is enabled');
  assert.ok(line2On.includes(`快·${sk.fastLine.label}`) && line2On.includes(`慢·${sk.slowLine.label}`) && line2On.includes('多头共振'));

  chrome.renderCandleHud(bars[bars.length - 1], bars[bars.length - 2], hudInd, { main: mainRestored });
  const line2Off = chrome.els.candleHudLine2.innerHTML;
  assert.ok(line2Off.includes('黄线') && line2Off.includes('白线'), 'HUD must immediately restore 黄线/白线 when skeleton is disabled');
  assert.equal(writes, 0);
});

test('store, ind_panel, skeleton_render (callout collision + 3-way dodge + minimal density), sub_legend & drawer_score integration', async () => {
  assert.ok(MAIN_KEYS.includes('skeleton'));
  let writes = 0;
  const roStore = createKlineStore({
    storage: { getItem: () => null, setItem: () => { writes += 1; } },
    remoteSync: false,
    readUserPrefsOnce: true,
  });

  const prevDoc = globalThis.document;
  let pop = null;
  const makeEl = () => {
    const el = {
      id: '', className: '', hidden: false, innerHTML: '', textContent: '', style: {}, dataset: {}, children: [],
      ownerDocument: null,
      appendChild(ch) { ch.parentNode = el; el.children.push(ch); return ch; },
      setAttribute() {},
      classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
      querySelector(sel) {
        if (sel === '[data-sk-toggle="1"]' && el.innerHTML.includes('data-sk-toggle="1"')) {
          if (!el._skBtn) el._skBtn = { onclick: null };
          return el._skBtn;
        }
        return null;
      },
      querySelectorAll: () => [],
    };
    return el;
  };
  const fakeDoc = {
    documentElement: {},
    head: { appendChild(el) { return el; } },
    body: { appendChild(el) { pop = el; return el; } },
    getElementById: (id) => (id === 'klv2-popover' ? pop : null),
    createElement: () => { const e = makeEl(); e.ownerDocument = fakeDoc; return e; },
    addEventListener() {}, removeEventListener() {},
  };
  globalThis.document = fakeDoc;
  try {
    const panel = createIndPanel(roStore);
    panel.openIndicators({ getBoundingClientRect: () => ({ left: 80, bottom: 36 }), contains: () => false });
    assert.ok(pop.innerHTML.includes('自适应骨架（均线/箱体/结构）'));
    assert.ok(!pop.innerHTML.includes('data-k="struct"'), 'standalone struct toggle row must be fused into skeleton');
    pop.onclick({ stopPropagation() {}, target: { closest: () => ({ dataset: { act: 'param', k: 'skeleton' }, disabled: false }) } });
    assert.ok(pop.innerHTML.includes('快线（进攻节奏）') && pop.innerHTML.includes('触点实证微签'));
    assert.ok(pop.innerHTML.includes('未补缺口真空带') && pop.innerHTML.includes('斜压/天量底与★共振') && pop.innerHTML.includes('仅均线双轨'));
    pop.onchange({ target: { dataset: { p: 'skck', k: 'skeleton', f: 'showFast' }, checked: false } });
    assert.equal(roStore.get().settings.main.skeleton.showFast, false);
    assert.equal(writes, 0);
    panel.destroy();

    const trendBars = makeTrendMaSeries(140, false);
    const drawerRoot = fakeDoc.createElement('div');
    const st2 = createKlineStore({ storage: { getItem: () => null, setItem: () => {} }, remoteSync: false });
    st2.set({ open: true, rightDrawerOpen: true, rightDrawerTab: 'score' });
    st2.switchStock('510300.SH', '沪深300ETF');
    const drawer = mountScoreDrawer(drawerRoot, st2, {
      getScore: async () => null,
      getCandle: async () => ({ code: '510300.SH', bars: trendBars }),
      abortScope() {},
    });
    await new Promise((r) => setTimeout(r, 15));
    assert.ok(drawerRoot.children[0].className.includes('klv2-sc-slot'), 'drawer_score.js children[0] must remain scoreSlot');
    const skelSlot = drawerRoot.children[1];
    assert.equal(skelSlot.hidden, false);
    assert.ok(skelSlot.innerHTML.includes('快线池 Top-3') && skelSlot.innerHTML.includes('慢线池 Top-3'));
    const toggleBtn = skelSlot.querySelector('[data-sk-toggle="1"]');
    toggleBtn.onclick({ stopPropagation() {} });
    assert.equal(st2.get().settings.main.skeleton.enabled, true);
    drawer.unmount();
  } finally {
    if (prevDoc === undefined) delete globalThis.document; else globalThis.document = prevDoc;
  }

  // Verify continuous historical hover HUD (zero latest-bar leak during warmup, exact continuous fast/slow values on mid bars)
  const bars = makeTrendMaSeries(180, false);
  const sk = calcSkeleton(bars, { code: '300750.SZ', lookback: 120 });
  const closes = bars.map((b) => b.close);
  const hudWarm = buildCandleHudIndicators({ closes, yellow: closes, white: closes, skeleton: sk }, 1);
  assert.equal(hudWarm.skeleton.isHist, true);
  assert.equal(hudWarm.skeleton.val, null, 'early warmup bar before any MA must never leak latest price');
  const hudHist = buildCandleHudIndicators({ closes, yellow: closes, white: closes, skeleton: sk }, 125);
  assert.equal(hudHist.skeleton.isHist, true);
  assert.equal(hudHist.skeleton.fastPrice, sk.fastLine.values[125]);
  assert.equal(hudHist.skeleton.slowPrice, sk.slowLine.values[125]);
  assert.ok(summarizeSkeletonHud(sk, bars.length - 1, bars.length, closes[bars.length - 1]).val > 0);
  assert.ok(buildSkeletonCardModel(bars, { code: '300750.SZ', period: 'd', lookback: 120 }).kvs.some(([k]) => k === '快线（节奏）'));

  // Verify anchor callout collision staggers overlapping X tags and suppresses 3rd colliding tag to ring-only
  const laid = layoutAnchorCallouts([
    { ax: 100, ay: 180, baseY: 200, pw: 64, ph: 14, col: 'w', tag: '慢撑① +9.2%', role: 'slow', isRes: false },
    { ax: 112, ay: 180, baseY: 200, pw: 64, ph: 14, col: 'a', tag: '快踩① +6.1%', role: 'fast', isRes: false },
    { ax: 115, ay: 180, baseY: 200, pw: 64, ph: 14, col: 'a', tag: '快踩② +5.4%', role: 'fast', isRes: false },
  ], 6, 600, 6, 350, 4, 3);
  assert.equal(laid[0].showTag, true);
  assert.equal(laid[2].showTag, true, 'most recent fast anchor (rightmost X) is prioritized on tier 2');
  assert.notEqual(laid[0].ry, laid[2].ry, 'adjacent overlapping callouts must stagger vertically');
  assert.equal(laid[1].showTag, false, 'third overlapping callout must degrade cleanly to ring-only');

  // Verify right-edge dual pills + 3-way horizontal dodge + minimal density suppresses callout text
  const collectDraw = (patch) => {
    const slowXs = [], texts = [];
    const ctx = {
      globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1, font: '', textAlign: '', textBaseline: '',
      save() {}, restore() {}, beginPath() {}, closePath() {}, moveTo() {}, lineTo() {}, quadraticCurveTo() {}, bezierCurveTo() {}, rect() {}, arc() {},
      createLinearGradient: () => ({ addColorStop() {} }),
      setLineDash() {}, fill() {}, stroke() {},
      fillText(txt, x) { texts.push(String(txt)); if (String(txt).startsWith(`慢·${sk.slowLine.label}`)) slowXs.push(x); },
      measureText: (s) => ({ width: s.length * 6 }),
    };
    const prim = createSkeletonPrimitive({ enabled: true });
    prim.attached({
      chart: { panes: () => [{ getHeight: () => 360 }], timeScale: () => ({ logicalToCoordinate: (i) => (i - 70) * 8, getVisibleLogicalRange: () => ({ from: 70, to: 180 }) }) },
      series: { priceToCoordinate: patch.priceToCoordinate || ((p) => 300 - (p - 30) * 6) },
      requestUpdate() {},
    });
    prim.update({ enabled: true, style: 'glass', bars, skeleton: sk, isEtf: false, chipsOpen: false, helperPrices: [], structPrices: [], ...patch });
    prim.paneViews().forEach((v) => v.renderer().draw({ useBitmapCoordinateSpace: (fn) => fn({ context: ctx, horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 640, height: 360 } }) }));
    return { slowXs, texts };
  };
  const dPlain = collectDraw({});
  const dChips = collectDraw({ chipsOpen: true });
  const dHelper = collectDraw({ helperPrices: [sk.slowLine.price] });
  const dMinimal = collectDraw({ infoDensity: 'minimal' });
  assert.ok(dPlain.texts.some((t) => t.startsWith(`快·${sk.fastLine.label}`)) && dPlain.texts.some((t) => t.startsWith(`慢·${sk.slowLine.label}`)));
  assert.ok(dPlain.texts.some((t) => /^(快踩|慢撑)/.test(t)), 'standard density must render anchor evidence callout tags');
  assert.ok(!dMinimal.texts.some((t) => /^(快踩|慢撑)/.test(t)), 'minimal density must render rings only without callout text');
  assert.equal(dChips.slowXs[0], dPlain.slowXs[0], 'chipsOpen must never shove skeleton pills left into K-lines');
  assert.ok(dHelper.slowXs[0] < dPlain.slowXs[0] - 70);

  // Verify DOM price-scale pill projection (压在标尺上) & cross-dimensional ★共振 upgrade
  const pillLayer = {
    style: {}, children: [],
    ownerDocument: { createElement: () => ({ className: '', style: {}, dataset: {}, textContent: '' }) },
    appendChild(ch) { this.children.push(ch); return ch; },
  };
  const resBars = makeBoxSeries(120);
  const boxSk = calcSkeleton(resBars, { code: '601398.SH' });
  assert.equal(boxSk.regime, 'BOX_RANGE');
  // Inject a climax-volume defense low right at box lowerPrice to trigger ★箱底×天量底 resonance
  const resBarsClimax = resBars.map((b) => ({ ...b }));
  resBarsClimax[104].volume = 980000; resBarsClimax[104].amount = 980000 * resBarsClimax[104].close;
  resBarsClimax[107].low = boxSk.levels.lowerPrice + 0.02;
  const fusedBox = fuseSkeletonStruct(resBarsClimax, boxSk, { isEtf: false });
  assert.equal(fusedBox.lines.length, 0, 'envelope regimes must suppress diagonal trendlines (zero wedges)');
  assert.ok(fusedBox.resonances.some((r) => r.railRole === 'lower' && r.structKind === 'climaxFloor' && r.tag.includes('★箱底×天量底')));
  collectDraw({ bars: resBarsClimax, skeleton: boxSk, fusedStruct: fusedBox, pillLayer, priceToCoordinate: (p) => 240 - (p - 14) * 40 });
  const visPills = pillLayer.children.filter((el) => el.style.display !== 'none');
  assert.ok(visPills.length >= 2 && visPills.some((el) => el.className.includes('is-res') && el.textContent.includes('★箱底×天量底')));
  syncScalePillsDom(pillLayer, 0, []);
  assert.ok(pillLayer.children.every((el) => el.style.display === 'none'));

  // Verify Sim Replay clock invalidation in skeleton_section
  const listeners = {};
  const simWin = {
    __simClock: { as_of_date: '20260401', as_of_time: '10:00:00' },
    addEventListener(ev, fn) { listeners[ev] = fn; },
    removeEventListener(ev, fn) { if (listeners[ev] === fn) delete listeners[ev]; },
  };
  const secHost = { hidden: true, innerHTML: '', textContent: '', ownerDocument: { ...fakeDoc, defaultView: simWin } };
  const simStore = createKlineStore({ storage: { getItem: () => null, setItem: () => {} }, remoteSync: false });
  simStore.set({ open: true, rightDrawerOpen: true, rightDrawerTab: 'score', code: '300750.SZ' });
  let resolveFirst = null, fetchCalls = 0, lastForce = false, lastOpts = null;
  const sec = mountSkeletonSection(secHost, simStore, {
    getCandle: (_c, _p, opts) => {
      fetchCalls += 1; lastForce = !!opts?.force; lastOpts = opts || null;
      if (fetchCalls === 1) return new Promise((res) => { resolveFirst = res; });
      return Promise.resolve({ code: '300750.SZ', bars: bars.slice(0, opts?.force ? 130 : 90) });
    },
    abortScope() {},
  });
  const p1 = sec.load('300750.SZ');
  assert.equal(lastOpts?.limit, 320, 'skeleton_section must request 320 bars to warm up MA250 and coalesce with host.js');
  assert.equal(lastOpts?.includeChipsMeta, false);
  sec.clear();
  resolveFirst({ code: '300750.SZ', bars });
  await p1;
  assert.equal(secHost.hidden, true);
  await sec.load('300750.SZ');
  assert.equal(fetchCalls, 2);
  simWin.__simClock = { as_of_date: '20260402', as_of_time: '15:00:00' };
  listeners['panel:sim-clock-change']?.();
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(fetchCalls, 3);
  assert.equal(lastForce, true);

  // Verify weekly + chipsOn cache-key alignment & prefetchNeighbors 320/480 cache-key hit
  simStore.applySettings({ tools: { chips: true } });
  simStore.setPeriod('w');
  await sec.load('300750.SZ', { force: true });
  assert.equal(lastOpts?.limit, 320);
  assert.equal(lastOpts?.includeChipsMeta, true, 'weekly + chipsOn must align includeChipsMeta=true with host.js');
  sec.unmount();

  const dcUrls = [];
  const dc = createDataCache(async (url) => { dcUrls.push(url); return { ok: true, json: async () => ({ bars }) }; });
  dc.prefetchNeighbors(['600519.SH', '300750.SZ', '000001.SH'], 1, 'd', { includeMf: false, chipsTool: true });
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(dc.hasCandle('600519.SH', 'd', { limit: 480, includeMf: false, includeChipsMeta: true }), true, 'stock neighbor prefetch hits main 480+chips key');
  assert.equal(dc.hasCandle('000001.SH', 'd', { limit: 320, includeMf: false, includeChipsMeta: false }), true, 'market index neighbor prefetch hits main 320 non-chips key');
});

test('skeleton_calc v2: last-bar envelope matches dynamicLine, hardBrk bypasses SLOPE_CHANNEL in 1 bar, and BOLL_BAND is evicted', () => {
  const box = calcSkeleton(makeBoxSeries(120), { code: '601398.SH' });
  assert.equal(box.regime, 'BOX_RANGE');
  assert.equal(box.envelope.midPrice, box.dynamicLine[box.dynamicLine.length - 1]);

  const chBars = makeLogChannelSeries(130, -0.0038);
  const chBase = calcSkeleton(chBars, { code: '002594.SZ' });
  assert.equal(chBase.regime, 'SLOPE_CHANNEL');
  assert.equal(chBase.envelope.midPrice, chBase.dynamicLine[chBase.dynamicLine.length - 1]);
  const chBrk = chBase.envelope.upperPrice * 1.18;
  chBars.push(mkBar(chBars.length, chBrk * 0.99, chBrk * 1.01, chBrk * 0.98, chBrk));
  const chAfter = calcSkeleton(chBars, { code: '002594.SZ' });
  assert.notEqual(chAfter.regime, 'SLOPE_CHANNEL');

  const brokenBox = makeBoxSeries(90);
  for (let k = 0; k < 25; k += 1) {
    const idx = brokenBox.length, c = 12.2 + ((k % 2 === 0 ? 1 : -1) * (0.45 + (k % 4) * 0.22));
    brokenBox.push(mkBar(idx, c - 0.1, c + 0.55, c - 0.55, c));
  }
  const skBroken = calcSkeleton(brokenBox, { code: '000002.SZ' });
  assert.equal(skBroken.regime, 'NOISY');
  assert.equal(skBroken.envelope, null);
  assert.ok(skBroken.candidates.every((c) => c.key !== 'boll20' && c.regime !== 'BOLL_BAND'));
});

test('Package S2: NECK isolated-wick damping (zero lookahead on k>t-2, double-needle kept), 1-day false-breakout exemption, 2-day true break & dual-zone buffer', () => {
  const os = [10, 10, 10, 10, 10, 10, 10], cs = [10.1, 10.1, 10.1, 10.1, 10.1, 10.1, 10.1];
  const hs = [10.2, 10.2, 11.5, 10.2, 10.2, 10.2, 11.6], ls = [9.9, 9.9, 8.6, 9.9, 9.9, 9.9, 8.5], atr = new Array(7).fill(0.4);
  const { hNeck, lNeck } = calcNecklineAnchors(os, hs, ls, cs, atr);
  assert.ok(Math.abs(hNeck[2] - (10.1 + 0.20 * 1.4)) < 1e-9, 'isolated upper needle at k<=t-2 damped to body+0.20*wick');
  assert.ok(Math.abs(lNeck[2] - (10.0 - 0.20 * 1.4)) < 1e-9, 'isolated lower needle at k<=t-2 damped to body-0.20*wick');
  assert.equal(hNeck[6], 11.6, 'k > t-2 must preserve raw high with zero lookahead');
  const hsTwin = [10.2, 10.2, 11.5, 11.46, 10.2, 10.2, 10.2];
  assert.equal(calcNecklineAnchors(os, hsTwin, ls, cs, atr).hNeck[2], 11.5, 'double-needle top must preserve full HL extreme');

  const wb = makeBoxSeries(120);
  wb[74] = mkBar(74, 15.88, 17.15, 15.72, 15.96);
  wb[82] = mkBar(82, 14.12, 14.25, 12.95, 14.05);
  wb[95] = mkBar(95, 16.05, 16.52, 15.95, 16.46);
  wb[96] = mkBar(96, 16.18, 16.24, 15.42, 15.55);
  const skWb = calcSkeleton(wb, { code: '601398.SH' });
  assert.equal(skWb.regime, 'BOX_RANGE', '1-day false breakout closing back inside next day + isolated wicks must keep BOX_RANGE');
  assert.ok(skWb.envelope.upperWickPrice > skWb.envelope.upperPrice && skWb.envelope.lowerWickPrice < skWb.envelope.lowerPrice);
  const cardM = buildSkeletonCardModel(wb, { code: '601398.SH', period: 'd' });
  assert.ok(cardM.kvs.some(([k, v, w]) => k.includes('试盘缓冲带') && w === true && v.includes('顶针')));

  const prim = createSkeletonPrimitive({ enabled: true });
  prim.attached({ chart: { panes: () => [{ getHeight: () => 360 }], timeScale: () => ({ logicalToCoordinate: (i) => i * 5, getVisibleLogicalRange: () => ({ from: 50, to: 120 }) }) }, series: { priceToCoordinate: (p) => 300 - (p - 12) * 30 }, requestUpdate() {} });
  prim.update({ enabled: true, style: 'glass', bars: wb, skeleton: skWb, showRails: true, showDefense: true });
  const asInfo = prim.autoscaleInfo(50, 119);
  assert.ok(asInfo && asInfo.priceRange.maxValue > skWb.envelope.upperWickPrice && asInfo.priceRange.minValue < skWb.envelope.lowerWickPrice);

  const twoDayBrk = wb.map((b) => ({ ...b }));
  twoDayBrk[95] = mkBar(95, 16.35, 17.15, 16.30, 17.05);
  twoDayBrk[96] = mkBar(96, 17.00, 17.25, 16.92, 17.12);
  const sk2d = calcSkeleton(twoDayBrk, { code: '601398.SH' });
  if (sk2d.regime === 'BOX_RANGE') assert.ok(sk2d.envelope.startIdx > 96, '2 consecutive closes outside rail must invalidate prior box');
});

test('static guards: skeleton_calc.js, skeleton_render.js, skeleton_section.js, anchor_math.js & consensus_targets.js obey budgets and zero raw colors', () => {
  for (const [name, maxL] of [['skeleton_calc.js', 565], ['skeleton_render.js', 330], ['skeleton_section.js', 200], ['anchor_math.js', 160], ['consensus_targets.js', 240]]) {
    const src = fs.readFileSync(path.join(V2_DIR, name), 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= maxL, `${name} exceeds ${maxL}L: ${lines}`);
    assert.deepEqual(src.match(/#[0-9a-fA-F]{3,8}\b/g) || [], [], `${name} must have zero raw hex`);
    assert.deepEqual(src.match(/rgba?\([^)]*\)/g) || [], [], `${name} must have zero raw rgb/rgba`);
    const imps = [...src.matchAll(/from\s+['"](\.[^'"]+)['"]/g)].map((m) => m[1]);
    for (const spec of imps) assert.ok(spec.endsWith('?v=0.9.80'), `${name} import ${spec} missing ?v=0.9.80`);
  }
});
