import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { MAIN_KEYS, createDefaultSettings, createKlineStore, mergeSettingsInto } from '../../frontend/v2/store.js?v=0.9.73';
import { createIndPanel } from '../../frontend/v2/ind_panel.js?v=0.9.73';
import { buildCandleHudIndicators } from '../../frontend/v2/sub_legend.js?v=0.9.73';
import { createSkeletonPrimitive } from '../../frontend/v2/primitives.js?v=0.9.73';
import { buildSkeletonCardModel, mountSkeletonSection } from '../../frontend/v2/skeleton_section.js?v=0.9.73';
import { mountScoreDrawer } from '../../frontend/v2/drawer_score.js?v=0.9.73';
import { MA_CANDIDATES, MIN_VALID_BARS, calcSkeleton, limitPctOf, summarizeSkeletonHud } from '../../frontend/v2/skeleton_calc.js?v=0.9.73';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const V2_DIR = path.resolve(HERE, '../../frontend/v2');

function mkBar(i, o, h, l, c, v = 120000) {
  const d = new Date(Date.UTC(2026, 0, 1) + i * 86400000);
  const p = (n) => (n < 10 ? '0' + n : String(n));
  const t8 = `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}`;
  return { time: Math.floor(d.getTime() / 1000), t8, open: o, high: h, low: l, close: c, volume: v, amount: v * c };
}

function makeTrendMaSeries(n = 140, overextendTail = false) {
  const bars = [];
  for (let i = 0; i < n; i += 1) {
    let base = 20 + i * 0.22;
    const cyc = i % 16;
    let c = base + 0.85, l = c - 0.35, h = c + 0.42;
    if (cyc === 8) {
      // Pullback touching ~20-bar mean, followed by bounce on cyc 9..11
      const maApprox = base - 1.95;
      l = maApprox - 0.05;
      c = maApprox + 0.18;
      h = c + 0.38;
    } else if (cyc === 9) {
      c = base + 0.35; l = base - 1.3; h = c + 0.45;
    }
    if (overextendTail && i >= n - 6) {
      const jump = (i - (n - 7)) * 1.95;
      c += jump; h = c + 0.5; l = c - 0.45;
    }
    bars.push(mkBar(i, c - 0.12, h, l, c));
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

test('skeleton_calc: INSUFFICIENT (<35 valid bars) and honest NOISY refusal on erratic whipsaws', () => {
  assert.equal(MA_CANDIDATES.length, 15);
  assert.equal(limitPctOf('600519.SH'), 0.10);
  assert.equal(limitPctOf('300750.SZ'), 0.20);
  assert.equal(limitPctOf('688981.SH'), 0.20);
  assert.equal(limitPctOf('830799.BJ'), 0.30);

  const shortBars = makeTrendMaSeries(MIN_VALID_BARS - 1);
  const ins = calcSkeleton(shortBars, { code: '600519.SH' });
  assert.equal(ins.available, false);
  assert.equal(ins.regime, 'INSUFFICIENT');
  assert.equal(ins.dynamicLine.length, shortBars.length);

  const noisy = calcSkeleton(makeNoisyWhipSeries(110), { code: '000001.SZ' });
  assert.equal(noisy.available, true);
  assert.equal(noisy.regime, 'NOISY');
  assert.equal(noisy.confidence, 'none');
  assert.equal(noisy.winnerLabel, '杂波散乱');
  assert.ok(noisy.verdict.includes('股性散乱'));
});

test('skeleton_calc: classifies TREND_MA (+ tactical trail on overextension), BOX_RANGE, and SLOPE_CHANNEL', () => {
  const tr = calcSkeleton(makeTrendMaSeries(140, false), { code: '300750.SZ' });
  assert.equal(tr.regime, 'TREND_MA');
  assert.equal(tr.direction, 'bull');
  assert.ok(tr.score >= 56, `expected strong TREND_MA score, got ${tr.score}`);
  assert.ok(tr.anchors.length >= 2, 'must record >=2 causal pullback bounce anchors');
  assert.ok(tr.levels?.primaryPrice > 0 && tr.levels?.defensePrice < tr.levels.primaryPrice);
  assert.equal(tr.stats.overextended, false);

  const trHot = calcSkeleton(makeTrendMaSeries(140, true), { code: '300750.SZ' });
  assert.equal(trHot.regime, 'TREND_MA');
  assert.equal(trHot.stats.overextended, true);
  assert.ok(trHot.tactical && trHot.tactical.price > trHot.levels.primaryPrice, 'must emit fast tactical trailing line when overextended');

  const box = calcSkeleton(makeBoxSeries(120), { code: '601398.SH' });
  assert.equal(box.regime, 'BOX_RANGE');
  assert.equal(box.envelope?.kind, 'box');
  assert.equal(box.levels?.upperLabel, '箱顶');
  assert.equal(box.levels?.lowerLabel, '箱底');
  assert.ok(box.envelope.upperPrice > box.envelope.lowerPrice);

  const boll = calcSkeleton(makeBollBandSeries(110), { code: '600036.SH' });
  assert.equal(boll.regime, 'BOLL_BAND');
  assert.equal(boll.envelope?.kind, 'boll');
  assert.equal(boll.levels?.upperLabel, '布林上轨');

  const upCh = calcSkeleton(makeLogChannelSeries(130, 0.0038), { code: '002594.SZ' });
  assert.equal(upCh.regime, 'SLOPE_CHANNEL');
  assert.equal(upCh.direction, 'bull');
  assert.equal(upCh.winnerLabel, '上升通道');
  assert.ok(upCh.envelope?.r2 >= 0.38);

  const dnCh = calcSkeleton(makeLogChannelSeries(130, -0.0038), { code: '002594.SZ' });
  assert.equal(dnCh.regime, 'SLOPE_CHANNEL');
  assert.equal(dnCh.direction, 'bear');
  assert.equal(dnCh.winnerLabel, '下降通道');
});

test('skeleton_calc: strict zero-lookahead prefix-append causal invariance & one-word limit-board + ETF 3-dec handling', () => {
  const mixed = makeBoxSeries(85).concat(
    makeTrendMaSeries(85, false).map((b, idx) => mkBar(85 + idx, b.open - 5, b.high - 5, b.low - 5, b.close - 5)),
  );
  const full = calcSkeleton(mixed, { code: '300750.SZ' });
  for (let k = MIN_VALID_BARS + 5; k <= mixed.length; k += 7) {
    const pre = calcSkeleton(mixed.slice(0, k), { code: '300750.SZ' });
    assert.equal(pre.dynamicLine[k - 1], full.dynamicLine[k - 1], `dynamicLine repainted at prefix k=${k}`);
  }

  // Inject 3 consecutive one-word 20% limit-up locked boards + ETF 3-decimal precision check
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

test('store, ind_panel, skeleton_render, sub_legend & drawer_score (stocks + ETFs) full integration', async () => {
  assert.ok(MAIN_KEYS.includes('skeleton'));
  const def = createDefaultSettings();
  assert.equal(def.tpl.saved[0].main.skeleton.enabled, false);
  assert.equal(def.tpl.saved[0].main.skeleton.mode, 'auto');

  let writes = 0;
  const roStore = createKlineStore({
    storage: { getItem: () => null, setItem: () => { writes += 1; } },
    remoteSync: false,
    readUserPrefsOnce: true,
  });
  assert.equal(writes, 0);

  // Legacy pre-skeleton snapshot migration preserves virgin template ③ struct preset
  const legacySnap = {
    ts: 1700000000,
    tpl: {
      active: 0,
      saved: [
        { enabled: true, main: { defaultTrend: { enabled: true } }, sub: { amount: true, kdj: true, macd: true } },
        { enabled: true, main: { defaultTrend: { enabled: true } }, sub: { amount: true, kdj: true, macd: true } },
        { enabled: false, main: { defaultTrend: { enabled: true } }, sub: { amount: true, kdj: true, macd: true } },
      ],
    },
  };
  const mig = mergeSettingsInto(createDefaultSettings(), legacySnap);
  assert.equal(mig.tpl.saved[2].main.struct.enabled, true);
  assert.equal(mig.tpl.saved[0].main.skeleton.lookback, 60);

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
    assert.ok(pop.innerHTML.includes('自适应骨架（均线/箱体/通道）'));
    pop.onclick({ stopPropagation() {}, target: { closest: () => ({ dataset: { act: 'param', k: 'skeleton' }, disabled: false }) } });
    assert.ok(pop.innerHTML.includes('全流派自动') && pop.innerHTML.includes('回踩实证锚点'));
    pop.onchange({ target: { dataset: { p: 'sksel', k: 'skeleton' }, value: 'ma_only' } });
    pop.onchange({ target: { dataset: { p: 'sknum', k: 'skeleton' }, value: '90' } });
    pop.onchange({ target: { dataset: { p: 'skck', k: 'skeleton', f: 'showAnchors' }, checked: false } });
    assert.equal(roStore.get().settings.main.skeleton.mode, 'ma_only');
    assert.equal(roStore.get().settings.main.skeleton.lookback, 90);
    assert.equal(roStore.get().settings.main.skeleton.showAnchors, false);
    assert.equal(writes, 0, 'readUserPrefsOnce + remoteSync:false must never write localStorage');
    panel.destroy();

    // Drawer Score mounts skeleton card even on ETFs (510300.SH) and toggles main.skeleton.enabled
    const trendBars = makeTrendMaSeries(140, true);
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
    const skelSlot = drawerRoot.children[1];
    assert.equal(skelSlot.hidden, false, 'skeleton diagnosis card must render for ETFs in score drawer');
    assert.ok(skelSlot.innerHTML.includes('自适应操盘骨架'));
    const toggleBtn = skelSlot.querySelector('[data-sk-toggle="1"]');
    assert.ok(toggleBtn?.onclick);
    toggleBtn.onclick({ stopPropagation() {} });
    assert.equal(st2.get().settings.main.skeleton.enabled, true);
    drawer.unmount();
  } finally {
    if (prevDoc === undefined) delete globalThis.document; else globalThis.document = prevDoc;
  }

  // Primitive rendering + chipsOpen / helperPrices / structPrices right-pill dodge + HUD historical isolation (P1-1/P2-2/P2-3)
  const bars = makeTrendMaSeries(180, true);
  const sk = calcSkeleton(bars, { code: '300750.SZ', lookback: 120 });
  assert.ok(sk.anchors.length <= 6 && sk.stats.winCount >= sk.anchors.length, 'stats.winCount must preserve true total win count even when anchors cap at 6');
  const hudWarm = buildCandleHudIndicators({ yellow: bars.map((b) => b.close), white: bars.map((b) => b.close), skeleton: sk }, 5);
  assert.equal(hudWarm.skeleton.isHist, true);
  assert.equal(hudWarm.skeleton.regime, 'INSUFFICIENT');
  assert.equal(hudWarm.skeleton.val, null, 'warmup bar HUD must never leak latest primaryPrice');
  const hudHist = buildCandleHudIndicators({ yellow: bars.map((b) => b.close), white: bars.map((b) => b.close), skeleton: sk }, 60);
  const hudNow = buildCandleHudIndicators({ yellow: bars.map((b) => b.close), white: bars.map((b) => b.close), skeleton: sk }, bars.length - 1);
  assert.equal(hudHist.skeleton.isHist, true);
  assert.equal(hudHist.skeleton.score, null);
  assert.equal(hudNow.skeleton.isHist, false);
  assert.ok(summarizeSkeletonHud(sk, bars.length - 1, bars.length).val > 0);
  assert.ok(buildSkeletonCardModel(bars, { code: '300750.SZ', period: 'd', lookback: 120 }).kvs.some(([, v]) => v.startsWith(`${sk.stats.winCount}次`)));

  const xsPlain = [], xsChips = [], xsHelper = [], xsStruct = [];
  const makeCtx = (xs) => ({
    globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1, font: '', textAlign: '', textBaseline: '',
    save() {}, restore() {}, beginPath() {}, closePath() {}, moveTo() {}, lineTo() {}, quadraticCurveTo() {}, bezierCurveTo() {}, rect() {}, arc() {},
    createLinearGradient: () => ({ addColorStop() {} }),
    setLineDash() {}, fill() {}, stroke() {}, fillText(txt, x) { if (String(txt).includes(sk.winnerLabel)) xs.push(x); },
    measureText: (s) => ({ width: s.length * 6 }),
  });
  const prim = createSkeletonPrimitive({ enabled: true });
  prim.attached({
    chart: { panes: () => [{ getHeight: () => 360 }], timeScale: () => ({ logicalToCoordinate: (i) => (i - 70) * 8, getVisibleLogicalRange: () => ({ from: 70, to: 180 }) }) },
    series: { priceToCoordinate: (p) => 300 - (p - 30) * 8 },
    requestUpdate() {},
  });
  const runDraw = (patch, xs) => {
    prim.update({ enabled: true, style: 'glass', bars, skeleton: sk, isEtf: false, chipsOpen: false, helperPrices: [], structPrices: [], ...patch });
    prim.paneViews().forEach((v) => v.renderer().draw({ useBitmapCoordinateSpace: (fn) => fn({ context: makeCtx(xs), horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 640, height: 360 } }) }));
  };
  runDraw({ chipsOpen: false, helperPrices: [], structPrices: [] }, xsPlain);
  runDraw({ chipsOpen: true, helperPrices: [], structPrices: [] }, xsChips);
  runDraw({ chipsOpen: false, helperPrices: [sk.levels.primaryPrice], structPrices: [] }, xsHelper);
  runDraw({ chipsOpen: false, helperPrices: [], structPrices: [sk.levels.primaryPrice] }, xsStruct);
  assert.ok(xsPlain.length >= 1 && xsChips.length >= 1 && xsHelper.length >= 1 && xsStruct.length >= 1);
  assert.ok(xsChips[0] < xsPlain[0] - 100, 'chipsOpen must shift skeleton pills left of daily chips wall');
  assert.ok(xsHelper[0] < xsPlain[0] - 70, 'helperPrices collision must shift skeleton pill left');
  assert.ok(xsStruct[0] < xsPlain[0] - 90, 'structPrices collision must shift skeleton pill left of struct pill');

  // P1-2 & P2-1: clear() cancels in-flight response & panel:sim-clock-change invalidates stale watermark cache
  const listeners = {};
  const simWin = {
    __simClock: { as_of_date: '20260401', as_of_time: '10:00:00' },
    addEventListener(ev, fn) { listeners[ev] = fn; },
    removeEventListener(ev, fn) { if (listeners[ev] === fn) delete listeners[ev]; },
  };
  const secHost = { hidden: true, innerHTML: '', textContent: '', ownerDocument: { ...fakeDoc, defaultView: simWin } };
  const simStore = createKlineStore({ storage: { getItem: () => null, setItem: () => {} }, remoteSync: false });
  simStore.set({ open: true, rightDrawerOpen: true, rightDrawerTab: 'score', code: '300750.SZ' });
  let resolveFirst = null, fetchCalls = 0, lastForce = false;
  const sec = mountSkeletonSection(secHost, simStore, {
    getCandle: (_c, _p, opts) => {
      fetchCalls += 1;
      lastForce = !!opts?.force;
      if (fetchCalls === 1) return new Promise((res) => { resolveFirst = res; });
      // Simulate un-invalidated LRU returning stale 90 bars when force === false, and fresh 130 bars when force === true
      return Promise.resolve({ code: '300750.SZ', bars: bars.slice(0, opts?.force ? 130 : 90) });
    },
    abortScope() {},
  });
  const p1 = sec.load('300750.SZ');
  sec.clear();
  resolveFirst({ code: '300750.SZ', bars });
  await p1;
  assert.equal(secHost.hidden, true, 'clear() must bump seq and block stale in-flight response');
  await sec.load('300750.SZ');
  assert.equal(fetchCalls, 2);
  assert.equal(lastForce, false);
  assert.equal(secHost.hidden, false);
  simWin.__simClock = { as_of_date: '20260402', as_of_time: '15:00:00' };
  listeners['panel:sim-clock-change']?.();
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(fetchCalls, 3, 'panel:sim-clock-change must invalidate cached bars and reload fresh PIT candle bars');
  assert.equal(lastForce, true, 'onSimClock must pass force:true so pre-invalidation dataCache LRU never poison-binds old bars');
  sec.unmount();
});

test('skeleton_calc: last-bar envelope matches dynamicLine and hardBrk bypasses SLOPE_CHANNEL/BOLL_BAND in 1 bar', () => {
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

  const blBars = makeBollBandSeries(110);
  const blBase = calcSkeleton(blBars, { code: '600036.SH' });
  assert.equal(blBase.regime, 'BOLL_BAND');
  const blBrk = blBase.envelope.upperPrice * 1.25;
  blBars.push(mkBar(blBars.length, blBrk * 0.99, blBrk * 1.01, blBrk * 0.98, blBrk));
  const blAfter = calcSkeleton(blBars, { code: '600036.SH' });
  assert.notEqual(blAfter.regime, 'BOLL_BAND');
});

test('static guards: skeleton_calc.js, skeleton_render.js & skeleton_section.js obey budgets and zero raw colors', () => {
  for (const [name, maxL] of [['skeleton_calc.js', 480], ['skeleton_render.js', 240], ['skeleton_section.js', 180]]) {
    const src = fs.readFileSync(path.join(V2_DIR, name), 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= maxL, `${name} exceeds ${maxL}L: ${lines}`);
    assert.deepEqual(src.match(/#[0-9a-fA-F]{3,8}\b/g) || [], [], `${name} must have zero raw hex`);
    assert.deepEqual(src.match(/rgba?\([^)]*\)/g) || [], [], `${name} must have zero raw rgb/rgba`);
    const imps = [...src.matchAll(/from\s+['"](\.[^'"]+)['"]/g)].map((m) => m[1]);
    for (const spec of imps) assert.ok(spec.endsWith('?v=0.9.73'), `${name} import ${spec} missing ?v=0.9.73`);
  }
});
