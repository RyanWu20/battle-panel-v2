import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { MAIN_KEYS, createDefaultSettings, createKlineStore, mergeSettingsInto } from '../../frontend/v2/store.js?v=0.9.80';
import { createIndPanel } from '../../frontend/v2/ind_panel.js?v=0.9.80';
import { buildCandleHudIndicators } from '../../frontend/v2/sub_legend.js?v=0.9.80';
import { createStructPrimitive } from '../../frontend/v2/primitives.js?v=0.9.80';
import {
  calcCausalAtr, calcStructLines, detectKeyLevels,
  detectUnfilledGaps, extractCausalPivots, fuseSkeletonStruct,
} from '../../frontend/v2/struct_calc.js?v=0.9.80';
import { detectConsensusTargets } from '../../frontend/v2/consensus_targets.js?v=0.9.80';
import { buildSkeletonCardModel } from '../../frontend/v2/skeleton_section.js?v=0.9.80';
import { calcSkeleton } from '../../frontend/v2/skeleton_calc.js?v=0.9.80';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const V2_DIR = path.resolve(HERE, '../../frontend/v2');

function mkBar(i, o, h, l, c, v = 100000, a = null) {
  return { time: 1700000000 + i * 86400, open: o, high: h, low: l, close: c, volume: v, amount: a != null ? a : v * c };
}

test('struct_calc: unfilled gaps shrink causally, remove closed gaps, and respect 0.001 ETF ticks', () => {
  const bars = [
    mkBar(0, 10.0, 10.2, 9.9, 10.1),
    mkBar(1, 10.6, 10.9, 10.5, 10.8),
    mkBar(2, 10.8, 11.0, 10.35, 10.9),
    mkBar(3, 11.3, 11.6, 11.2, 11.5),
    mkBar(4, 11.4, 11.5, 10.95, 11.1),
  ];
  const atr = calcCausalAtr(bars, 14);
  const gaps = detectUnfilledGaps(bars, atr, { isEtf: false });
  assert.equal(gaps.length, 1);
  assert.equal(gaps[0].dir, 'up');
  assert.ok(Math.abs(gaps[0].lo - 10.2) < 1e-6);
  assert.ok(Math.abs(gaps[0].hi - 10.35) < 1e-6);
  assert.ok(gaps[0].fillPct > 0.4 && gaps[0].fillPct < 0.6);

  const etfBars = [
    mkBar(0, 1.000, 1.002, 0.998, 1.001),
    mkBar(1, 1.007, 1.010, 1.006, 1.009),
  ];
  const etfGaps = detectUnfilledGaps(etfBars, calcCausalAtr(etfBars), { isEtf: true });
  assert.equal(etfGaps.length, 1);
  assert.ok(Math.abs(etfGaps[0].lo - 1.002) < 1e-6);
});

test('struct_calc: monotonic-stack N日破 / N日未破 & post-climax-volume defense floor (including .TI zero-vol amount fallback)', () => {
  const bars = [];
  for (let i = 0; i < 60; i += 1) {
    let h = 22.2 + Math.sin(i * 0.3) * 0.25, l = h - 0.45, c = h - 0.15, v = 100000;
    if (i === 5) { h = 26.0; l = 24.5; c = 25.2; }
    if (i === 15) { h = 23.0; l = 22.0; c = 22.6; }
    if (i === 44) { h = 22.6; l = 21.8; c = 22.4; v = 420000; }
    if (i === 47) { h = 21.5; l = 20.8; c = 21.1; }
    if (i === 50) { h = 23.5; l = 22.4; c = 23.3; }
    if (i > 50) { h = 23.2; l = 22.5; c = 22.9; }
    bars.push(mkBar(i, c - 0.1, h, l, c, v));
  }
  const levels = detectKeyLevels(bars, { minBreak: 20 });
  assert.ok(levels.some((lv) => lv.kind === 'unbroken' && lv.price === 26.0 && lv.label === '54日未破'));
  assert.ok(levels.some((lv) => lv.kind === 'broken' && lv.price === 23.0 && lv.label === '35日破'));
  assert.ok(levels.some((lv) => lv.kind === 'climaxFloor' && Math.abs(lv.price - 20.8) < 1e-6));

  const tiBars = bars.map((b) => ({ ...b, volume: 0, amount: b.amount }));
  const tiLevels = detectKeyLevels(tiBars, { minBreak: 20 });
  assert.ok(tiLevels.some((lv) => lv.kind === 'climaxFloor' && Math.abs(lv.price - 20.8) < 1e-6));
});

test('struct_calc: >=3 touch causal downward resistance line (with NECK anti-needle + 1-day false-breakout tolerance) & polarity flip', () => {
  const lineAt = (i) => 30.0 - 0.10 * (i - 10);
  const makeSeries = (endBar, breakoutAt = -1, addNeedle = false) => {
    const arr = [];
    for (let i = 0; i <= endBar; i += 1) {
      const y = lineAt(i);
      let h = y - 1.2 - 0.4 * Math.abs(Math.sin(i * 0.5)), c = h - 0.3, o = c - 0.1, l = c - 0.4;
      if (i === 10 || i === 28 || i === 46) { h = y; c = y - 0.12; o = y - 0.38; l = y - 0.55; }
      if (addNeedle && i === 28) { o = y - 0.35; c = y - 0.35; h = y + 1.40; l = y - 0.70; }
      if (addNeedle && i === 35) { o = y - 0.20; c = y + 0.28; h = y + 0.42; l = y - 0.30; }
      if (breakoutAt > 0 && i >= breakoutAt) { c = y + 0.65; o = c - 0.15; h = c + 0.3; l = y + 0.1; }
      arr.push(mkBar(i, o, h, l, c));
    }
    return arr;
  };

  const resActive = calcStructLines(makeSeries(60, -1, false));
  const nearR = resActive.lines.find((l) => l.kind === 'nearRes');
  assert.ok(nearR, 'must detect >=3 touch active nearRes');
  assert.equal(nearR.touches.length, 3);
  assert.ok(Math.abs(nearR.projPrice - lineAt(60)) < 1e-4);

  const resNeedle = calcStructLines(makeSeries(60, -1, true));
  const needleR = resNeedle.lines.find((l) => l.kind === 'nearRes');
  assert.ok(needleR, 'isolated upper needle at i=28 + 1-day false breakout at i=35 must still preserve NECK nearRes');
  assert.ok(Math.abs(needleR.projPrice - lineAt(60)) < 0.05, `NECK damped needle keeps projPrice near ${lineAt(60)}, got ${needleR.projPrice}`);

  const resFlip = calcStructLines(makeSeries(68, 62, false));
  const flipL = resFlip.lines.find((l) => l.kind === 'flip');
  assert.ok(flipL, 'must convert 2-day confirmed broken >=3 touch resistance into polarity flip support');
  assert.equal(flipL.breakIdx, 62);
  assert.ok(Math.abs(flipL.projPrice - lineAt(68)) < 1e-4);
  assert.equal(resFlip.summary.supLabel, '转撑');
});

test('struct_calc: strict replay causality (append-only confirmed pivots, zero lookahead)', () => {
  const full = [];
  for (let i = 0; i < 90; i += 1) {
    const base = 50 - i * 0.08 + Math.sin(i * 0.55) * 2.4;
    full.push(mkBar(i, base, base + 0.8, base - 0.7, base + 0.2));
  }
  let prevHighIds = [];
  for (let m = 25; m <= 90; m += 1) {
    const { highs } = extractCausalPivots(full.slice(0, m), 3, 240, 36);
    const ids = highs.map((p) => `${p.i}:${p.p.toFixed(4)}`);
    for (const oldId of prevHighIds) assert.ok(ids.includes(oldId), `confirmed pivot ${oldId} vanished at bar ${m}`);
    prevHighIds = ids;
  }
});

test('store, ind_panel & fuseSkeletonStruct: 模板③ fused preset, legacy struct->skeleton migration, zero chip-dodge & ★共振', () => {
  assert.ok(MAIN_KEYS.includes('struct') && MAIN_KEYS.includes('skeleton'));
  const def = createDefaultSettings();
  assert.deepEqual(def.tpl.saved.map((s) => s.enabled), [true, true, false]);
  assert.equal(def.tpl.saved[0].main.skeleton.enabled, false);
  assert.equal(def.tpl.saved[2].main.skeleton.enabled, true);
  assert.equal(def.tpl.saved[2].main.struct.enabled, false);
  assert.equal(def.tpl.saved[2].main.defaultTrend.enabled, false);
  assert.equal(def.tpl.saved[2].sub.kdj, false);

  const preStructSnap = {
    ts: 1700000000,
    tpl: {
      active: 0,
      saved: [
        { enabled: true, main: { defaultTrend: { enabled: true }, ma: { enabled: true } }, sub: { amount: true, kdj: true, macd: true } },
        { enabled: true, main: { defaultTrend: { enabled: true }, boll: { enabled: true } }, sub: { amount: true, kdj: true, macd: true } },
        { enabled: false, main: { defaultTrend: { enabled: true }, ma: { enabled: false }, boll: { enabled: false } }, sub: { amount: true, kdj: true, macd: true } },
      ],
    },
  };
  const migrated = mergeSettingsInto(createDefaultSettings(), preStructSnap);
  assert.equal(migrated.tpl.saved[2].enabled, false);
  assert.equal(migrated.tpl.saved[2].main.skeleton.enabled, true);
  assert.equal(migrated.tpl.saved[2].main.struct.enabled, false);
  assert.equal(migrated.tpl.saved[1].main.boll.enabled, true);

  const customPreSnap = JSON.parse(JSON.stringify(preStructSnap));
  customPreSnap.tpl.saved[2].main.defaultTrend.enabled = false;
  const keptCustom = mergeSettingsInto(createDefaultSettings(), customPreSnap);
  assert.equal(keptCustom.tpl.saved[2].main.skeleton.enabled, false);
  assert.equal(keptCustom.tpl.saved[2].main.struct.enabled, false);
  assert.equal(keptCustom.tpl.saved[2].sub.kdj, true);

  // Legacy saved snapshot with struct.enabled=true seamlessly migrates into fused skeleton (including partial showLines/showLevels flags)
  const legacyStructOn = {
    ts: 1700000100,
    tpl: {
      active: 0,
      saved: [
        { enabled: true, main: { struct: { enabled: true, showGaps: false, showLines: false, showLevels: false } }, sub: {} },
        { enabled: true, main: { struct: { enabled: true, showGaps: true, showLines: false, showLevels: true } }, sub: {} },
      ],
    },
  };
  const migLegacy = mergeSettingsInto(createDefaultSettings(), legacyStructOn);
  assert.equal(migLegacy.tpl.saved[0].main.skeleton.enabled, true);
  assert.equal(migLegacy.tpl.saved[0].main.skeleton.showGaps, false);
  assert.equal(migLegacy.tpl.saved[0].main.skeleton.showStruct, false);
  assert.equal(migLegacy.tpl.saved[0].main.struct.enabled, false);
  assert.equal(migLegacy.tpl.saved[1].main.skeleton.enabled, true);
  assert.equal(migLegacy.tpl.saved[1].main.skeleton.showStruct, true);
  assert.equal(migLegacy.tpl.saved[1].main.skeleton.showLines, false);
  assert.equal(migLegacy.tpl.saved[1].main.skeleton.showLevels, true);

  const userTurnedOffSnap = JSON.parse(JSON.stringify(migrated));
  userTurnedOffSnap.tpl.saved[2].main.skeleton.enabled = false;
  userTurnedOffSnap.tpl.saved[2].main.defaultTrend.enabled = true;
  const reloaded = mergeSettingsInto(createDefaultSettings(), userTurnedOffSnap);
  assert.equal(reloaded.tpl.saved[2].main.skeleton.enabled, false);
  assert.equal(reloaded.tpl.saved[2].main.defaultTrend.enabled, true);

  const prevDoc = globalThis.document;
  let pop = null;
  globalThis.document = {
    documentElement: {},
    body: { appendChild(el) { pop = el; return el; } },
    getElementById: (id) => (id === 'klv2-popover' ? pop : null),
    createElement: () => ({ id: '', className: '', hidden: true, innerHTML: '', style: {}, dataset: {}, setAttribute() {}, querySelector: () => null, querySelectorAll: () => [] }),
    addEventListener() {}, removeEventListener() {},
  };
  try {
    const store = createKlineStore({ storage: { getItem: () => null, setItem: () => {} }, remoteSync: false });
    store.setTplEnabled(2, true, { activate: true });
    assert.equal(store.get().activeTpl, 2);
    store.applySettings({ main: { ma: { enabled: true } } });
    assert.equal(store.get().settings.tpl.saved[2].main.ma.enabled, true);
    assert.equal(store.get().settings.tpl.saved[0].main.ma.enabled, false);

    const panel = createIndPanel(store);
    panel.openIndicators({ getBoundingClientRect: () => ({ left: 80, bottom: 36 }), contains: () => false });
    assert.ok(!pop.innerHTML.includes('结构划线（撑压/缺口）'), 'standalone struct menu row is retired into skeleton');
    pop.onclick({ stopPropagation() {}, target: { closest: () => ({ dataset: { act: 'param', k: 'skeleton' }, disabled: false }) } });
    assert.ok(pop.innerHTML.includes('未补缺口真空带') && pop.innerHTML.includes('斜压/天量底与★共振'));
    pop.onchange({ target: { dataset: { p: 'skck', k: 'skeleton', f: 'showGaps' }, checked: false } });
    pop.onchange({ target: { dataset: { p: 'skck', k: 'skeleton', f: 'showStruct' }, checked: false } });
    assert.equal(store.get().settings.main.skeleton.showGaps, false);
    assert.equal(store.get().settings.main.skeleton.showStruct, false);
    panel.destroy();
  } finally {
    if (prevDoc === undefined) delete globalThis.document; else globalThis.document = prevDoc;
  }

  const sampleBars = Array.from({ length: 70 }, (_, i) => mkBar(i, 20 - i * 0.05, 20.6 - i * 0.05, 19.4 - i * 0.05, 20.1 - i * 0.05));
  sampleBars[10].high = 24.0; sampleBars[28].high = 22.2; sampleBars[46].high = 20.4;
  sampleBars[64].close = 19.5; sampleBars[64].high = 19.8; sampleBars[64].low = 19.2;
  const stData = calcStructLines(sampleBars);
  const hudHist = buildCandleHudIndicators({ yellow: [20, 21], white: [20, 21], struct: stData }, 0);
  const hudLatest = buildCandleHudIndicators({ yellow: [20, 21], white: [20, 21], struct: stData }, 1);
  assert.equal(hudHist.struct.isHist, true);
  assert.equal(hudLatest.struct.isHist, false);

  // TREND_MA + unfilled gap edge resonance check
  const trBars = Array.from({ length: 120 }, (_, i) => {
    const base = 20 + i * 0.18, cyc = i % 14;
    let c = base + 0.7, l = c - 0.25, h = c + 0.35;
    if (cyc === 7) { l = base - 1.45; c = base - 1.25; h = c + 0.3; }
    return mkBar(i, c - 0.08, h, l, c);
  });
  const trSk = calcSkeleton(trBars, { code: '300750.SZ' });
  assert.equal(trSk.regime, 'TREND_MA');
  // Create an unfilled up-gap right around slowLine.price so subsequent bars never close below slowP - 0.04
  const slowP = trSk.slowLine.price;
  for (let k = 108; k < 120; k += 1) {
    if (k === 108) trBars[k] = mkBar(k, slowP - 0.35, slowP - 0.03, slowP - 0.45, slowP - 0.06);
    else trBars[k] = mkBar(k, slowP + 0.55, slowP + 0.95, slowP + 0.04, slowP + 0.75);
  }
  const trSk2 = calcSkeleton(trBars, { code: '300750.SZ', mode: 'ma_only' });
  const fusedTr = fuseSkeletonStruct(trBars, trSk2, { isEtf: false });
  assert.ok(fusedTr.lines.length <= 1 && fusedTr.lines.every((l) => l.side === 'res' || l.kind === 'flip'), 'TREND_MA allows <=1 downward/flip line and zero upward nearSup wedges');
  assert.ok(fusedTr.resonances.some((r) => r.structKind === 'gap' && r.tag.includes('×缺口撑')), 'must detect MA × unfilled gap cross-dimensional resonance');
  const fusedNoStruct = fuseSkeletonStruct(trBars, trSk2, { isEtf: false, showGaps: true, showStruct: false });
  assert.equal(fusedNoStruct.resonances.length, 0, 'showStruct=false must strictly suppress all ★共振 including gap resonance');
  assert.ok(fusedNoStruct.gaps.length >= 1, 'showGaps=true still keeps unfilled gap bands when showStruct=false');

  const textXsNoChips = [], textXsWithChips = [], textXsHidden = [];
  const makeCtx = (xs) => ({
    globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1, font: '', textAlign: '', textBaseline: '',
    save() {}, restore() {}, beginPath() {}, closePath() {}, moveTo() {}, lineTo() {}, quadraticCurveTo() {}, rect() {}, arc() {},
    setLineDash() {}, fill() {}, stroke() {}, fillText(txt, x) { if (/压|撑|未破|守低/.test(String(txt))) xs.push(x); },
    measureText: (s) => ({ width: s.length * 6 }),
  });
  const prim = createStructPrimitive({ enabled: true });
  prim.attached({
    chart: { panes: () => [{ getHeight: () => 360 }], timeScale: () => ({ logicalToCoordinate: (i) => (i - 25) * 12, getVisibleLogicalRange: () => ({ from: 25, to: 70 }) }) },
    series: { priceToCoordinate: (p) => 300 - (p - 15) * 20 },
    requestUpdate() {},
  });
  prim.update({ enabled: true, style: 'glass', bars: sampleBars, struct: stData, isEtf: false, chipsOpen: false, helperPrices: [] });
  prim.paneViews().forEach((v) => v.renderer().draw({ useBitmapCoordinateSpace: (fn) => fn({ context: makeCtx(textXsNoChips), horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 640, height: 360 } }) }));
  prim.update({ enabled: true, style: 'glass', bars: sampleBars, struct: stData, isEtf: false, chipsOpen: true, helperPrices: [] });
  prim.paneViews().forEach((v) => v.renderer().draw({ useBitmapCoordinateSpace: (fn) => fn({ context: makeCtx(textXsWithChips), horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 640, height: 360 } }) }));
  assert.ok(textXsNoChips.length >= 1 && textXsWithChips.length >= 1);
  assert.equal(textXsWithChips[0], textXsNoChips[0], 'chipsOpen must NOT shift struct pills left into K-lines');
  prim.update({ enabled: true, style: 'glass', bars: sampleBars, struct: stData, isEtf: false, chipsOpen: true, helperPrices: [], hidePills: true });
  prim.paneViews().forEach((v) => v.renderer().draw({ useBitmapCoordinateSpace: (fn) => fn({ context: makeCtx(textXsHidden), horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 640, height: 360 } }) }));
  assert.equal(textXsHidden.length, 0, 'hidePills delegates pill rendering cleanly to unified scale pills');
});

test('Package S3: 🎯一目 (2H-L washout target) & ½二分压 (bear steep bounce midpoint with MA60 > 1.03*mid guard) + ★共振', () => {
  // 1. Build clean institutional uptrend + shrinking-volume 11.6% washout pit + recent breakout -> 🎯一目 = 2H1 - L1 = 27.90
  const makePitSeries = ({ pitLow = 22.10, pitVol = 62000, hotSpec = false, hitTarget = false, addDownGapAtT1 = false } = {}) => {
    const arr = [];
    for (let i = 0; i < 95; i += 1) {
      let c, o, h, l, v = 100000;
      if (i < 60) { c = 17.5 + i * 0.055; o = c - 0.10; h = c + 0.18; l = c - 0.18; }
      else if (i <= 74) { c = 20.8 + (i - 60) * 0.30; o = c - 0.18; h = c + 0.14; l = c - 0.22; v = 185000; if (i === 74) { c = 24.88; h = 25.00; o = 24.55; l = 24.45; } }
      else if (i <= 84) {
        const frac = (i - 74) / 10, dip = Math.sin(frac * Math.PI);
        c = 24.65 - dip * (24.65 - (pitLow + 0.18)); o = c + 0.08; h = o + 0.12; l = i === 79 ? pitLow : Math.min(c - 0.10, o - 0.10); v = pitVol;
      } else if (i <= 90) { c = 23.4 + (i - 85) * 0.28; o = c - 0.12; h = c + 0.16; l = c - 0.16; v = 120000; }
      else { c = 25.20 + (i - 91) * 0.12; o = c - 0.15; h = c + 0.20; l = c - 0.18; v = 195000; }
      arr.push(mkBar(i, o, h, l, c, v));
    }
    if (hotSpec) {
      for (const k of [87, 88, 91]) {
        const p = arr[k - 1].close, lc = Number((p * 1.10).toFixed(2));
        arr[k] = mkBar(k, p * 1.02, lc, p * 1.01, lc, 260000);
      }
    }
    if (hitTarget) arr[93] = mkBar(93, 25.4, 28.05, 25.3, 25.6, 200000);
    if (addDownGapAtT1) {
      arr[15] = mkBar(15, 28.4, 28.5, 28.02, 28.1, 100000);
      arr[16] = mkBar(16, 27.6, 27.78, 27.3, 27.4, 100000);
    }
    return arr;
  };

  const pitBars = makePitSeries();
  const pitSk = calcSkeleton(pitBars, { code: '600036.SH' });
  const fusedPit = fuseSkeletonStruct(pitBars, pitSk, { isEtf: false });
  assert.equal(fusedPit.targets.length, 1, 'valid shrinking-vol washout pit breakout must activate 🎯一目');
  assert.equal(fusedPit.targets[0].kind, 'target1');
  assert.ok(Math.abs(fusedPit.targets[0].price - 27.90) < 0.05, `expected T1 ~ 2*25 - 22.10 = 27.90, got ${fusedPit.targets[0].price}`);
  assert.ok(fusedPit.pills.some((p) => p.text.startsWith('🎯一目 ')));
  const hudPit = buildCandleHudIndicators({ closes: pitBars.map((b) => b.close), skeleton: pitSk, fusedStruct: fusedPit }, pitBars.length - 1);
  assert.ok(hudPit.skeleton.resonances.some((r) => r.tag === '第一目标(1R分批锚)'));
  const cardPit = buildSkeletonCardModel(pitBars, { code: '600036.SH', period: 'd' });
  assert.ok(cardPit.kvs.some(([k, v, w]) => k === '第一目标(1R分批锚)' && w === true && v.includes('缩量过前高')));

  // Overhead unfilled down-gap coinciding with T1 upgrades capsule to ★一目×缺口压
  const pitGapBars = makePitSeries({ addDownGapAtT1: true });
  const fusedPitGap = fuseSkeletonStruct(pitGapBars, calcSkeleton(pitGapBars, { code: '600036.SH' }), { isEtf: false });
  assert.ok(fusedPitGap.resonances.some((r) => r.tag === '★一目×缺口压'), 'T1 inside overhead down-gap must upgrade to ★一目×缺口压');

  // Hard gates extinguish 🎯一目 on hot speculative streaks, deep broken pits (>22%), or once target is reached
  assert.equal(detectConsensusTargets(makePitSeries({ hotSpec: true }), pitSk, calcCausalAtr(pitBars), { code: '600036.SH' }).length, 0, 'LU20>=3 / 2-board streak must suppress 🎯一目');
  assert.equal(detectConsensusTargets(makePitSeries({ pitLow: 18.8 }), pitSk, calcCausalAtr(pitBars), { code: '600036.SH' }).length, 0, 'broken pit >22% must suppress 🎯一目');
  assert.equal(detectConsensusTargets(makePitSeries({ hitTarget: true }), pitSk, calcCausalAtr(pitBars), { code: '600036.SH' }).length, 0, 'already touched 0.992*T1 must extinguish 🎯一目');

  // 2. Build steep bear crash + weak rebound -> ½二分压 = (H0 + L0)/2 (gated by MA60 > 1.03 * mid)
  const makeBearBounce = ({ plateau = 34.0, h0 = 30.0, l0 = 20.0, curC = 23.6 } = {}) => {
    const arr = [];
    for (let i = 0; i < 95; i += 1) {
      let c, o, h, l;
      if (i < 62) { c = plateau - (i * 0.03); o = c + 0.10; h = o + 0.12; l = c - 0.12; }
      else if (i < 64) { c = h0 - 0.48 + (i - 62) * 0.14; o = c - 0.10; h = c + 0.12; l = o - 0.12; }
      else if (i === 64) { o = h0 - 0.24; c = h0 - 0.04; h = h0; l = h0 - 0.30; }
      else if (i < 86) { c = (h0 - 0.35) - ((i - 64) / 22) * (h0 - l0 - 0.65); o = c + 0.12; h = o + 0.12; l = c - 0.12; }
      else if (i === 86) { o = l0 + 0.24; c = l0 + 0.04; h = l0 + 0.30; l = l0; }
      else { c = (l0 + 0.35) + ((i - 86) / 8) * (curC - l0 - 0.35); o = c - 0.10; h = c + 0.12; l = o - 0.12; }
      arr.push(mkBar(i, o, h, l, c, 120000));
    }
    return arr;
  };
  const bearBars = makeBearBounce({ plateau: 34.0, h0: 30.0, l0: 20.0, curC: 24.2 });
  const bearSk = calcSkeleton(bearBars, { code: '601012.SH', mode: 'ma_only' });
  const fusedBear = fuseSkeletonStruct(bearBars, bearSk, { isEtf: false });
  assert.equal(fusedBear.targets.length, 1, 'steep bear bounce with MA60 > 1.03*mid must activate ½二分压');
  assert.equal(fusedBear.targets[0].kind, 'halfRebound');
  assert.ok(Math.abs(fusedBear.targets[0].price - 25.00) < 0.05);
  assert.ok(fusedBear.pills.some((p) => p.text.includes('二分压')) || fusedBear.resonances.some((r) => r.tag.includes('×二分压')));

  // Verify struct_render draws a short 3-bar forward tick (not a full-screen horizontal line) for active targets
  const segs = [];
  const tPrim = createStructPrimitive({ enabled: true });
  tPrim.attached({
    chart: { panes: () => [{ getHeight: () => 360 }], timeScale: () => ({ logicalToCoordinate: (i) => (i - 40) * 10, getVisibleLogicalRange: () => ({ from: 40, to: 98 }) }) },
    series: { priceToCoordinate: (p) => 300 - (p - 18) * 15 },
    requestUpdate() {},
  });
  let curMove = null;
  const segCtx = {
    globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1, font: '', textAlign: '', textBaseline: '',
    save() {}, restore() {}, beginPath() {}, closePath() {}, quadraticCurveTo() {}, rect() {}, arc() {}, setLineDash() {}, fill() {}, stroke() {}, fillText() {},
    moveTo(x, y) { curMove = [x, y]; },
    lineTo(x, y) { if (curMove) segs.push([curMove[0], curMove[1], x, y]); },
    measureText: (s) => ({ width: s.length * 6 }),
  };
  tPrim.update({ enabled: true, style: 'glass', bars: pitBars, struct: fusedPit, isEtf: false, hidePills: true });
  tPrim.paneViews().forEach((v) => v.renderer().draw({ useBitmapCoordinateSpace: (fn) => fn({ context: segCtx, horizontalPixelRatio: 1, verticalPixelRatio: 1, bitmapSize: { width: 640, height: 360 } }) }));
  const yT1 = 300 - (fusedPit.targets[0].price - 18) * 15, xLast = (94 - 40) * 10;
  const horizTargetSegs = segs.filter((s) => Math.abs(s[1] - yT1) < 1.5 && Math.abs(s[3] - yT1) < 1.5);
  assert.equal(horizTargetSegs.length, 1, 'target must draw exactly 1 short forward tick');
  assert.ok(horizTargetSegs[0][0] >= xLast && (horizTargetSegs[0][2] - horizTargetSegs[0][0]) <= 45, 'target tick must stay strictly forward of last bar (<= ~3.5 bars)');

  // Counter-intuitive empirical redline: when MA60 has drifted close to midpoint (MA60 <= 1.03 * mid), suppress ½二分压!
  const lateBearBars = makeBearBounce({ plateau: 25.8, h0: 28.0, l0: 21.0, curC: 23.5 });
  const lateTargets = detectConsensusTargets(lateBearBars, calcSkeleton(lateBearBars, { code: '601012.SH' }), calcCausalAtr(lateBearBars), { code: '601012.SH' });
  assert.equal(lateTargets.length, 0, 'MA60 <= 1.03 * R_half late-bear exhaustion must strictly suppress ½二分压');
});

test('static guards: struct_calc.js & struct_render.js obey line budgets, zero raw colors & ?v=0.9.80 imports', () => {
  for (const [name, maxL] of [['struct_calc.js', 355], ['struct_render.js', 210], ['store.js', 320]]) {
    const src = fs.readFileSync(path.join(V2_DIR, name), 'utf8');
    const lines = src.split(/\r?\n/).length;
    assert.ok(lines <= maxL, `${name} exceeds ${maxL}L: ${lines}`);
    assert.deepEqual(src.match(/#[0-9a-fA-F]{3,8}\b/g) || [], [], `${name} must have zero raw hex`);
    assert.deepEqual(src.match(/rgba?\([^)]*\)/g) || [], [], `${name} must have zero raw rgb/rgba`);
    const imps = [...src.matchAll(/from\s+['"](\.[^'"]+)['"]/g)].map((m) => m[1]);
    for (const spec of imps) assert.ok(spec.endsWith('?v=0.9.80'), `${name} import ${spec} missing ?v=0.9.80`);
  }
});
