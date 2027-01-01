/**
 * K线 v2 分时客观共识指标套件（09:35+ 截尾稳态量比、连续核浮套%、09:35 早盘颈线、14:45-55 尾盘带）单测。
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { readPalette } from '../../frontend/v2/theme.js?v=0.9.80';
import { defaultSlots } from '../../frontend/v2/data_cache.js?v=0.9.80';
import { createKlineStore } from '../../frontend/v2/store.js?v=0.9.80';
import { createIntradayChart, normalizeIntradayPayload, paintIntradayCanvas } from '../../frontend/v2/chart_intraday.js?v=0.9.80';
import { createHostChrome } from '../../frontend/v2/host_chrome.js?v=0.9.80';
import {
  STEADY_BURST_X, STEADY_SHRINK_X, STEADY_VOL_CAP,
  buildCausalKernelProfile, computeOrbNeckline, computeSteadyVolSeries, computeUnifiedOverhangPct, getStoreOverhangAt,
} from '../../frontend/v2/intraday_anchors.js?v=0.9.80';

function makePal(mode = 'dark') {
  const vars = {
    '--up': 'crimson', '--up-solid': 'red', '--up-bg': 'pink', '--up-on': 'maroon', '--up-ink': 'salmon',
    '--down': 'seagreen', '--down-solid': 'green', '--down-bg': 'lightgreen', '--down-on': 'darkgreen', '--down-ink': 'mediumseagreen',
    '--accent': 'royalblue', '--accent-solid': 'blue', '--accent-bg': 'lightblue', '--accent-on': 'navy', '--accent-ink': 'skyblue',
    '--warn': 'gold', '--warn-solid': 'orange', '--warn-bg': 'khaki', '--warn-on': 'olive', '--warn-ink': 'goldenrod',
    '--danger': 'tomato', '--danger-solid': 'firebrick', '--danger-bg': 'mistyrose', '--danger-on': 'darkred', '--danger-ink': 'coral',
    '--fg': 'white', '--fg-strong': 'snow', '--dim': 'gray',
    '--bg': 'black', '--card': 'dimgray', '--card2': 'darkgray', '--card3': 'silver', '--line': 'slategray', '--line-soft': 'lightgray',
    '--mf-orange': 'darkorange', '--mf-yellow': 'yellow',
    '--purple-300': 'mediumpurple', '--cyan-300': 'cyan', '--p-purple-300': 'orchid', '--p-purple-500': 'blueviolet', '--p-cyan-300': 'turquoise',
    '--signal-main': 'hotpink',
  };
  return readPalette({
    documentElement: { getAttribute: (k) => (k === 'data-theme' ? mode : '') },
    defaultView: { getComputedStyle: () => ({ getPropertyValue: (n) => vars[n] || '' }) },
  });
}

function makeMockCv(w = 840, h = 420) {
  const ops = [], stStack = [];
  let st = { globalAlpha: 1, fillStyle: '', strokeStyle: '', lineWidth: 1, dash: [] };
  const ctx = {
    get globalAlpha() { return st.globalAlpha; }, set globalAlpha(v) { st.globalAlpha = Number(v); },
    get fillStyle() { return st.fillStyle; }, set fillStyle(v) { st.fillStyle = v; },
    get strokeStyle() { return st.strokeStyle; }, set strokeStyle(v) { st.strokeStyle = v; },
    get lineWidth() { return st.lineWidth; }, set lineWidth(v) { st.lineWidth = v; },
    font: '11px sans-serif', textAlign: 'left', textBaseline: 'alphabetic',
    save() { stStack.push({ ...st }); },
    restore() { st = stStack.pop(); },
    setTransform() {}, clearRect() { ops.length = 0; }, beginPath() {}, closePath() {},
    moveTo() {}, lineTo() {}, quadraticCurveTo() {}, arc() {}, fill() {},
    stroke() { ops.push({ op: 'stroke', style: st.strokeStyle, alpha: st.globalAlpha, dash: st.dash.slice() }); },
    fillRect(x, y, rw, rh) { ops.push({ op: 'fillRect', x, y, w: rw, h: rh, style: st.fillStyle, alpha: st.globalAlpha }); },
    strokeRect() {},
    fillText(text, x, y) { ops.push({ op: 'fillText', text: String(text), x, y, style: st.fillStyle }); },
    measureText(t) { return { width: String(t).length * 6.5 }; },
    setLineDash(a) { st.dash = Array.isArray(a) ? a.slice() : []; },
    createLinearGradient() { return { addColorStop() {} }; },
  };
  return {
    width: w, height: h, clientWidth: w, clientHeight: h, style: {},
    getBoundingClientRect: () => ({ left: 0, top: 0, width: w, height: h }),
    getContext: (t) => (t === '2d' ? ctx : null),
    ops, stackDepth: () => stStack.length,
  };
}

test('computeSteadyVolSeries: 09:30-09:34 opening climax isolation & strict forward causality', () => {
  const slots = defaultSlots();
  const mkPayload = (n, afternoonMult = 1) => ({
    code: '003026.SZ', date: '20261229', prev_close: 20, session: { slots },
    points: slots.slice(0, n).map((t, i) => ({
      t,
      close: +(20 + (i % 7 === 0 ? -0.15 : 0.12)).toFixed(2),
      avg: 20.05,
      volume: i < 5 ? 500000 : (i >= 140 ? 10000 * afternoonMult : (i === 35 ? 5000 : (i === 50 ? 28000 : 10000))),
      amount: (i < 5 ? 500000 : (i >= 140 ? 10000 * afternoonMult : (i === 35 ? 5000 : (i === 50 ? 28000 : 10000)))) * 20,
    })),
  });

  const sMorning = normalizeIntradayPayload(mkPayload(100, 1));
  const sFullHuge = normalizeIntradayPayload(mkPayload(241, 45));
  const r1 = computeSteadyVolSeries(sMorning);
  const r2 = computeSteadyVolSeries(sFullHuge);

  // 1) Zero lookahead: massive afternoon volume (140..240) never alters morning ratios (0..99)
  for (let i = 0; i < 100; i += 1) {
    assert.equal(r1.ratio[i], r2.ratio[i], `lookahead leak at slot ${i}`);
  }
  // 2) 09:30-09:34 50x opening climax does NOT crush 09:35+ steady ratios
  assert.ok(r1.ratio[20] > 0.85 && r1.ratio[20] < 1.15, `expected ~1.0x steady ratio, got ${r1.ratio[20]}`);
  assert.ok(r1.ratio[35] <= STEADY_SHRINK_X, `slot 35 should be <=0.65x shrink pit: ${r1.ratio[35]}`);
  assert.ok(r1.ratio[50] >= STEADY_BURST_X, `slot 50 should be >=2.0x burst: ${r1.ratio[50]}`);
  assert.equal(STEADY_VOL_CAP, 4.5);
});

test('buildCausalKernelProfile: smooth continuous overhang eliminates 2%/4% bucket cliff jumps', () => {
  const slots = defaultSlots();
  const points = slots.slice(0, 90).map((t, i) => {
    const pct = 1.2 + (i / 89) * 1.8; // spans +1.2% .. +3.0% across the 2.0% boundary
    const c = i === 89 ? 10.33 : +(10 * (1 + pct / 100)).toFixed(3);
    return { t, close: c, high: i === 89 ? c : +(c + 0.02).toFixed(3), low: +(c - 0.02).toFixed(3), avg: 10.18, volume: 8000, amount: 80000 };
  });
  // Price gently pulls back across +2.02% -> +2.00% -> +1.98%
  [10.202, 10.200, 10.198].forEach((c, k) => {
    points.push({ t: slots[90 + k], close: c, high: c + 0.005, low: c - 0.005, avg: 10.19, volume: 4000, amount: 40000 });
  });
  const ser = normalizeIntradayPayload({ code: '600519.SH', date: '20261229', prev_close: 10, session: { slots }, points });
  const ov202 = buildCausalKernelProfile(ser, 90).overhangPct;
  const ov200 = buildCausalKernelProfile(ser, 91).overhangPct;
  const ov198 = buildCausalKernelProfile(ser, 92).overhangPct;
  assert.ok(ov198 >= ov200 && ov200 >= ov202, 'overhang increases monotonically as price dips');
  assert.ok((ov198 - ov202) < 6, `must vary smoothly across 2.00% boundary without 30%+ bucket cliff: ${ov202} -> ${ov200} -> ${ov198}`);

  // At session high (slot 89), overhang is strictly 0%
  const ovHigh = buildCausalKernelProfile(ser, 89).overhangPct;
  assert.equal(ovHigh, 0, 'session high must report 0% overhang (clear sky)');
});

test('Canvas rendering: down-bar shrink pit cyan fix, ORB neckline + limit-up fade, 14:45-55 tail band & click toggle', () => {
  const pal = makePal('dark'), slots = defaultSlots();
  const pts = slots.map((t, i) => ({
    t,
    close: i === 3 ? 10.35 : (i === 40 ? 10.08 : 10.16), // slot 3 sets ORB high = 10.35; slot 40 is a DOWN shrink bar!
    high: i === 3 ? 10.38 : 10.18,
    low: 10.05,
    avg: 10.14,
    volume: i < 5 ? 90000 : (i === 40 ? 2000 : (i === 80 ? 35000 : 10000)),
    amount: (i < 5 ? 90000 : (i === 40 ? 2000 : (i === 80 ? 35000 : 10000))) * 10.15,
  }));
  const payload = { code: '003026.SZ', date: '20261229', prev_close: 10, session: { slots }, points: pts };

  const cv = makeMockCv(860, 440);
  const res = paintIntradayCanvas(cv, payload, {
    palette: pal, width: 860, height: 440, code: '003026.SZ',
    volMode: 'steady', intraAnchors: true, showChips: true, chips: null,
  });
  assert.equal(cv.stackDepth(), 0);
  const texts = cv.ops.filter((o) => o.op === 'fillText').map((o) => o.text);
  assert.ok(texts.includes('14:45-55'), 'renders 14:45-55 tail execution clock band caption');
  assert.ok(texts.includes('早高 10.38'), `renders 09:30-09:35 ORB high neckline label, got: ${JSON.stringify(texts)}`);
  assert.ok(texts.includes('稳态量比 ⇄'), 'renders interactive steady volume ratio header');
  assert.ok(texts.includes('0.65x') && texts.includes('2.0x'), 'renders 0.65x and 2.0x steady scale labels');
  assert.ok(texts.some((t) => t.includes('获利 ') && t.includes('浮套 ') && t.includes('峰 ')), 'historical/fallback intraday chips pill renders overhang %');

  // Down-bar at slot 40 (2000 vs 10000 steady = 0.20x <= 0.65x) MUST paint in pal.cyan
  const cyanBars = cv.ops.filter((o) => o.op === 'fillRect' && o.style === pal.cyan && Math.abs(o.alpha - 0.54) < 0.02);
  assert.ok(cyanBars.length >= 1, 'downward shrink-pit bar <=0.65x must color in pal.cyan');

  // Sealed 10% limit-up stock auto-hides ORB neckline
  const ztPayload = { ...payload, points: pts.map((p, i) => (i === 240 ? { ...p, close: 11.00, high: 11.00 } : p)) };
  assert.equal(computeOrbNeckline(normalizeIntradayPayload(ztPayload), { code: '003026.SZ' }), null, 'sealed limit-up auto-fades ORB neckline');

  // Interactive click on volToggleRect switches store intraVolMode steady <-> raw
  const listeners = new Map();
  cv.addEventListener = (ev, fn) => { if (!listeners.has(ev)) listeners.set(ev, new Set()); listeners.get(ev).add(fn); };
  cv.removeEventListener = (ev, fn) => { listeners.get(ev)?.delete(fn); };
  const fakeDoc = { createElement: () => cv, documentElement: { getAttribute: () => 'dark' }, defaultView: { getComputedStyle: () => ({ getPropertyValue: () => '' }) } };
  const box = { ownerDocument: fakeDoc, appendChild() {}, removeChild() {} };
  const store = createKlineStore({ storage: { getItem: () => null, setItem: () => {} }, remoteSync: false });
  store.openStock({ code: '003026.SZ', name: '中晶科技', period: 't' });
  const chart = createIntradayChart(box, store);
  chart.setData(payload, { palette: pal, width: 860, height: 440 });
  assert.equal(store.get().settings.tools.intraVolMode, 'steady');
  const vr = res.volToggleRect;
  assert.ok(vr, 'volToggleRect returned');
  listeners.get('pointerdown').forEach((fn) => fn({ button: 0, clientX: vr.x + 12, clientY: vr.y + 6, preventDefault() {}, stopPropagation() {} }));
  assert.equal(store.get().settings.tools.intraVolMode, 'raw', 'clicking volume legend switches steady -> raw');

  // Tick-level intradayChips overhang parity with top HUD getStoreOverhangAt
  const tickChips = {
    vp: { buckets: [{ p: 10.10, v: 460 }, { p: 10.22, v: 540 }] },
    ticks: { rows: [[10, 10100, 460], [200, 10220, 540]] },
  };
  chart.setChips(tickChips.vp, tickChips.ticks);
  assert.equal(Math.round(getStoreOverhangAt(store)), 54, 'resting HUD overhang matches tick chips pill 54%');
  assert.equal(Math.round(computeUnifiedOverhangPct(normalizeIntradayPayload(payload), tickChips, 50)), 0, 'causal tick slice at slot 50 (price 10.16 > 10.10) has 0% overhang');
  chart.destroy();
  assert.equal(getStoreOverhangAt(store), null, 'destroy clears WeakMap store reference');
  assert.ok(cv.ops.some((o) => o.op === 'fillText' && o.text === '成交量 ⇄'), 'raw mode renders 成交量 ⇄ toggle label');
  chart.destroy();

  // HUD readout includes 偏均 and 浮套
  const mkEl = () => ({
    hidden: false, disabled: false, textContent: '', title: '', innerHTML: '', dataset: {}, style: { setProperty() {} },
    appendChild(c) { return c; }, removeChild() {}, setAttribute() {}, querySelector: () => null, querySelectorAll: () => [],
    addEventListener() {}, removeEventListener() {},
    classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
  });
  const elMap = new Proxy({}, { get: (t, k) => (t[k] || (t[k] = mkEl())) });
  const dataEls = ['prog', 'nameEl', 'codeEl', 'metaBadge', 'priceEl', 'chgEl', 'histPill', 'histTxt', 'minLbl', 'body', 'drawRail', 'listDrawer', 'listCnt', 'listBody', 'stage', 'candleHud', 'candleHudLine1', 'candleHudLine2', 'candleHudScore', 'candleBoards', 'resizer', 'splitRight', 'splitInfo', 'vResizer', 'splitIntraHd', 'splitIntraTitle', 'intraHud', 'intraHudLine1', 'intraBoards', 'intraHudScore', 'footNote', 'notice', 'rightDrawer', 'customDrawerBody'].map((k) => { const e = elMap[k]; e.dataset.el = k; return e; });
  const rootEl = Object.assign(mkEl(), { querySelector: (s) => elMap[s], querySelectorAll: (s) => (s === '[data-el]' ? dataEls : []) });
  const stubDoc = { body: mkEl(), defaultView: null, createElement: () => rootEl, getElementById: () => null, addEventListener() {}, removeEventListener() {} };
  const chrome = createHostChrome(store, null, { doc: stubDoc, embedded: true });
  chrome.renderIntradayHud({ inAuction: false, isMultiDay: false, slotIdx: 40, time: '10:10', price: 10.20, pct: 2.0, avg: 10.00, overhangPct: 0, cumAmt: 1.2e8 }, null, store.get());
  assert.ok(elMap.intraHudLine1.innerHTML.includes('偏均') && elMap.intraHudLine1.innerHTML.includes('+2.00%'), 'HUD displays 偏均 +2.00%');
  assert.ok(elMap.intraHudLine1.innerHTML.includes('浮套') && elMap.intraHudLine1.innerHTML.includes('0%'), 'HUD displays 浮套 0%');
  chrome.destroy();
});
