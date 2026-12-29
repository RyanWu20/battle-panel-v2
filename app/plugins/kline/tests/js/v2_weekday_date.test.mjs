import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { WEEKDAYS_CN, fmtDateWeek, isDailyPlusPeriod, weekdayCn } from '../../frontend/v2/theme.js?v=0.9.80';
import { createKlineStore } from '../../frontend/v2/store.js?v=0.9.80';
import { createHostChrome } from '../../frontend/v2/host_chrome.js?v=0.9.80';
import { createCandleChart } from '../../frontend/v2/chart_candle.js?v=0.9.80';
import { buildBuyReplayTipHtml } from '../../frontend/v2/buy_replay_render.js?v=0.9.80';
import { renderEvidenceCardHtml } from '../../frontend/v2/dna_evidence.js?v=0.9.80';
import { renderQuoteAndReadout } from '../../frontend/compare_render.js?v=0.9.80';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const V2_DIR = path.resolve(__dirname, '../../frontend/v2');

test('weekdayCn & fmtDateWeek: YYYY-MM-DD / YYYYMMDD / BusinessDay / cross-year & leap-year boundaries', () => {
  assert.deepEqual(WEEKDAYS_CN, ['周日', '周一', '周二', '周三', '周四', '周五', '周六']);

  // Format parity: YYYY-MM-DD, YYYYMMDD, YYYY/MM/DD, LightweightCharts BusinessDay object
  assert.equal(weekdayCn('2026-12-29'), '周二');
  assert.equal(weekdayCn('20261229'), '周二');
  assert.equal(weekdayCn('2026/12/29'), '周二');
  assert.equal(weekdayCn({ year: 2026, month: 12, day: 29 }), '周二');
  assert.equal(fmtDateWeek('2026-12-29'), '2026-12-29 周二');
  assert.equal(fmtDateWeek('20261229'), '2026-12-29 周二');
  assert.equal(fmtDateWeek('20261229', true), '12-29 周二');
  assert.equal(fmtDateWeek({ year: 2026, month: 12, day: 29 }, true), '12-29 周二');

  // Full 7-day cycle across 2026 -> 2027 cross-year boundary
  const cross2627 = [
    ['2026-12-27', '20261227', '周日'],
    ['2026-12-28', '20261228', '周一'],
    ['2026-12-29', '20261229', '周二'],
    ['2026-12-30', '20261230', '周三'],
    ['2026-12-31', '20261231', '周四'],
    ['2027-01-01', '20270101', '周五'],
    ['2027-01-02', '20270102', '周六'],
  ];
  for (const [iso, d8, wk] of cross2627) {
    assert.equal(fmtDateWeek(iso), `${iso} ${wk}`);
    assert.equal(fmtDateWeek(d8), `${iso} ${wk}`);
    assert.equal(fmtDateWeek(d8, true), `${iso.slice(5)} ${wk}`);
  }

  // Additional cross-year & leap-year boundaries
  assert.equal(fmtDateWeek('2025-12-31'), '2025-12-31 周三');
  assert.equal(fmtDateWeek('20260101'), '2026-01-01 周四');
  assert.equal(fmtDateWeek('20271231'), '2027-12-31 周五');
  assert.equal(fmtDateWeek('2028-01-01'), '2028-01-01 周六');
  assert.equal(fmtDateWeek('2024-02-28'), '2024-02-28 周三');
  assert.equal(fmtDateWeek('20240229'), '2024-02-29 周四');
  assert.equal(fmtDateWeek('2024-03-01'), '2024-03-01 周五');

  // Invalid calendar dates must not roll over into next month's weekday
  assert.equal(weekdayCn('2026-02-29'), '');
  assert.equal(weekdayCn('20260230'), '');
  assert.equal(weekdayCn('20261301'), '');
  assert.equal(fmtDateWeek('2026-02-29'), '2026-02-29');
  assert.equal(fmtDateWeek(''), '');
});

test('timezone anti-shift: negative-UTC timezones never shift YYYY-MM-DD back one weekday', () => {
  const themeUrl = pathToFileURL(path.join(V2_DIR, 'theme.js')).href;
  const probe = `import(${JSON.stringify(themeUrl)}).then((m)=>console.log(JSON.stringify([m.fmtDateWeek('2026-12-29'),m.fmtDateWeek('20261229'),m.fmtDateWeek('2026-01-01'),m.fmtDateWeek('2027-01-01',true)])));`;
  for (const tz of ['America/Chicago', 'Pacific/Honolulu', 'Asia/Shanghai', 'UTC']) {
    const out = execFileSync(process.execPath, ['--input-type=module', '-e', probe], {
      env: { ...process.env, TZ: tz },
      encoding: 'utf8',
    }).trim();
    assert.deepEqual(JSON.parse(out), ['2026-12-29 周二', '2026-12-29 周二', '2026-01-01 周四', '01-01 周五'], `TZ=${tz}`);
  }

  for (const f of fs.readdirSync(V2_DIR).filter((x) => x.endsWith('.js'))) {
    const src = fs.readFileSync(path.join(V2_DIR, f), 'utf8');
    assert.equal(/new\s+Date\(\s*['"`]\d{4}-\d{2}-\d{2}['"`]\s*\)/.test(src), false, `${f} must not call new Date("YYYY-MM-DD")`);
  }
});

test('daily/weekly/monthly surfaces append weekday while intraday/minute remain clean', () => {
  for (const p of ['d', 'w', 'm', 'mo', 'month', '']) assert.equal(isDailyPlusPeriod(p), true, `daily+ ${p}`);
  for (const p of ['t', 't5', 'intraday', 'm1', 'm5', 'm15', 'm30', 'm60', '15m']) assert.equal(isDailyPlusPeriod(p), false, `sub-daily ${p}`);

  // 1. Top-bar OHLC HUD readout (daily/weekly vs minute/intraday/blindMask)
  const mkEl = () => {
    const e = { hidden: false, innerHTML: '', textContent: '', className: '', style: { setProperty() {} }, dataset: {}, attributes: {}, children: [], classList: { toggle() {}, add() {}, remove() {}, contains: () => false }, setAttribute(k, v) { e.attributes[k] = v; }, appendChild(c) { e.children.push(c); return c; }, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, removeEventListener() {} };
    return e;
  };
  const elMap = new Proxy({}, { get: (t, k) => (t[k] || (t[k] = mkEl())) });
  const dataKeys = ['prog', 'nameEl', 'codeEl', 'metaBadge', 'priceEl', 'chgEl', 'histPill', 'histTxt', 'minLbl', 'body', 'drawRail', 'listDrawer', 'listCnt', 'listBody', 'stage', 'candleHud', 'candleHudLine1', 'candleHudLine2', 'candleHudScore', 'candleBoards', 'resizer', 'splitRight', 'splitInfo', 'vResizer', 'splitIntraHd', 'splitIntraTitle', 'intraHud', 'intraHudLine1', 'intraBoards', 'intraHudScore', 'footNote', 'notice', 'rightDrawer', 'customDrawerBody'];
  const dataEls = dataKeys.map((k) => { const e = elMap[k]; e.dataset.el = k; return e; });
  const rootEl = Object.assign(mkEl(), { querySelector: (s) => elMap[s], querySelectorAll: (s) => (s === '[data-el]' ? dataEls : []) });
  const stubDoc = { body: mkEl(), defaultView: null, createElement: () => rootEl, getElementById: () => null, addEventListener() {}, removeEventListener() {} };
  const store = createKlineStore({ storage: { getItem: () => null, setItem() {} }, remoteSync: false });
  const chrome = createHostChrome(store, null, { doc: stubDoc, embedded: true });

  store.setPeriod('d');
  chrome.renderCandleHud({ t8: '20261229', open: 10, high: 10.5, low: 9.8, close: 10.2 }, { close: 10 }, null, {});
  assert.ok(chrome.els.candleHudLine1.innerHTML.includes('2026-12-29 周二'));

  store.setPeriod('w');
  chrome.renderCandleHud({ t8: '2026-12-31', open: 10, high: 10.5, low: 9.8, close: 10.2 }, { close: 10 }, null, {});
  assert.ok(chrome.els.candleHudLine1.innerHTML.includes('2026-12-31 周四'));

  store.setPeriod('m15');
  chrome.renderCandleHud({ t8: '20261229 14:45', open: 10, high: 10.5, low: 9.8, close: 10.2 }, { close: 10 }, null, {});
  assert.equal(/周[日一二三四五六]/.test(chrome.els.candleHudLine1.innerHTML), false, 'minute HUD must not append weekday');

  store.setPeriod('t5');
  chrome.renderIntradayHud({ date: '20261229', time: '10:30', price: 10.2, pct: 2.0, avg: 10.1, isMultiDay: true }, null, store.get());
  assert.equal(/周[日一二三四五六]/.test(chrome.els.intraHudLine1.innerHTML), false, 'intraday HUD must not append weekday');

  chrome.setBlindMask(true);
  store.setPeriod('d');
  chrome.renderCandleHud({ t8: '20261229', open: 10, high: 10.5, low: 9.8, close: 10.2 }, { close: 10 }, null, {});
  assert.ok(chrome.els.candleHudLine1.innerHTML.includes('盲测') && !/周[日一二三四五六]/.test(chrome.els.candleHudLine1.innerHTML));

  // 2. Crosshair floating pill in chart_candle.js (enabled on d/w, disabled on m15, X-axis tickMarkFormatter untouched)
  let lcOpts = null;
  const mergeOpts = (dst, src) => {
    for (const [k, v] of Object.entries(src || {})) {
      if (v && typeof v === 'object' && !Array.isArray(v)) dst[k] = mergeOpts({ ...(dst[k] || {}) }, v);
      else dst[k] = v;
    }
    return dst;
  };
  const fakeSeries = () => ({ applyOptions() {}, setData() {}, update() {}, attachPrimitive() {}, createPriceLine: () => ({ applyOptions() {} }), priceToCoordinate: () => 50, coordinateToPrice: () => 10 });
  const prevWin = globalThis.window;
  globalThis.window = {
    LightweightCharts: {
      CandlestickSeries: 'C', LineSeries: 'L', HistogramSeries: 'H', CrosshairMode: { Normal: 0 }, LineStyle: { Dashed: 2, SparseDotted: 4 },
      createChart: (_el, opts) => {
        lcOpts = mergeOpts({}, opts);
        return {
          applyOptions: (o) => mergeOpts(lcOpts, o), addSeries: fakeSeries, removeSeries() {}, panes: () => [{ getHeight: () => 300, setStretchFactor() {}, getSeries: () => [] }],
          removePane() {}, priceScale: () => ({ applyOptions() {}, width: () => 68 }),
          timeScale: () => ({ applyOptions: (o) => mergeOpts(lcOpts, { timeScale: o }), setVisibleLogicalRange() {}, getVisibleLogicalRange: () => ({ from: 0, to: 5 }), subscribeVisibleLogicalRangeChange() {}, timeToCoordinate: () => 40, logicalToCoordinate: () => 40, width: () => 720 }),
          subscribeCrosshairMove() {}, subscribeClick() {}, resize() {}, remove() {},
        };
      },
    },
  };
  try {
    const ctn = Object.assign(mkEl(), { clientWidth: 800, clientHeight: 420, ownerDocument: stubDoc, removeChild() {} });
    const cc = createCandleChart(ctn, store, null, {});
    cc.setData({ code: '600519.SH', period: 'd', bars: [{ t: '20261229', o: 1500, h: 1520, l: 1495, c: 1510, v: 1000 }] });
    assert.equal(lcOpts.crosshair.vertLine.labelVisible, true);
    assert.equal(typeof lcOpts.localization.timeFormatter, 'function');
    assert.equal(lcOpts.localization.timeFormatter({ year: 2026, month: 12, day: 29 }), '2026-12-29 周二');
    assert.equal(lcOpts.timeScale.tickMarkFormatter, undefined, 'X-axis tickMarkFormatter must stay untouched');

    cc.setData({ code: '600519.SH', period: 'm15', bars: [{ t: '20261229 14:45', o: 1500, h: 1520, l: 1495, c: 1510, v: 100 }] });
    assert.equal(lcOpts.crosshair.vertLine.labelVisible, false);
    assert.equal(lcOpts.localization.timeFormatter, undefined);
    cc.destroy();
  } finally {
    globalThis.window = prevWin;
  }

  // 3. Hover tooltips & compact compare readout
  const brTip = buildBuyReplayTipHtml({ kind: 'b2', item: { origin: 'standalone', d8: '20261229', forward: { 5: 3.2 } }, anchorIdx: 1 }, { total: 1 });
  assert.ok(brTip.includes('2026-12-29 周二'));
  const dnaTip = renderEvidenceCardHtml({ date8: '20261229', sDate8: '20261222', t: 'akill', label: '独立A杀', r5: -8.2, l2_r5: 1.1 }, { pinned: false });
  assert.ok(dnaTip.includes('12-22 周二 → 12-29 周二'));

  const cmpCell = { ready: true, qSig: '', quoteEl: { innerHTML: '' }, roEl: { innerHTML: '' }, data: { kind: 'daily', period: 'd', bars: [{ date: '20261229', open: 10, high: 11, low: 9.9, close: 10.5 }] } };
  renderQuoteAndReadout(cmpCell, null);
  assert.ok(cmpCell.roEl.innerHTML.includes('12-29 周二'));
  cmpCell.qSig = '';
  cmpCell.data = { kind: 'daily', period: 'm15', bars: [{ date: '20261229 14:45', open: 10, high: 11, low: 9.9, close: 10.5 }] };
  renderQuoteAndReadout(cmpCell, null);
  assert.ok(cmpCell.roEl.innerHTML.includes('12-29 14:45') && !/周[日一二三四五六]/.test(cmpCell.roEl.innerHTML));
});
