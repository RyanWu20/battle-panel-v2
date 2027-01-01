import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { evalFormula, evalIndicatorSpec, EVAL_LIMITS } from '../../frontend/v2/custom_ind_eval.js';
import { createCustomIndStore } from '../../frontend/v2/custom_ind_store.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const V2_DIR = path.resolve(HERE, '../../frontend/v2');

const BARS = [
  { open: 10, high: 11, low: 9, close: 10, volume: 100, amount: 1000 },
  { open: 10, high: 13, low: 10, close: 12, volume: 150, amount: 1800 },
  { open: 12, high: 15, low: 11, close: 14, volume: 200, amount: 2800 },
  { open: 14, high: 14, low: 10, close: 11, volume: 180, amount: 1980 },
  { open: 11, high: 16, low: 11, close: 15, volume: 250, amount: 3750 },
];

test('static security check: zero eval / new Function / dynamic import', () => {
  for (const name of ['custom_ind_eval.js', 'custom_ind_store.js', 'custom_ind_render.js']) {
    const src = fs.readFileSync(path.join(V2_DIR, name), 'utf8');
    assert.equal(/\beval\s*\(/.test(src), false, `${name} contains eval(`);
    assert.equal(/\bnew\s+Function\b/.test(src), false, `${name} contains new Function`);
    assert.equal(/\bimport\s*\(/.test(src), false, `${name} contains dynamic import(`);
  }
});

test('math accuracy: MA, EMA, SMA, REF, HHV, LLV, SUM, CROSS, IF', () => {
  const ma = evalFormula('MA(C, 3)', BARS);
  assert.equal(ma.ok, true);
  assert.deepEqual(ma.values, [null, null, 12, 37 / 3, 40 / 3]);

  const ema = evalFormula('EMA(C, 3)', BARS);
  assert.equal(ema.ok, true);
  assert.equal(ema.values[0], 10);
  assert.equal(ema.values[1], 11);
  assert.equal(ema.values[2], 12.5);

  const sma = evalFormula('SMA(C, 3, 1)', BARS);
  assert.equal(sma.ok, true);
  assert.equal(sma.values[0], 10);
  assert.ok(Math.abs(sma.values[1] - (12 + 20) / 3) < 1e-9);

  const ref = evalFormula('REF(C, 1)', BARS);
  assert.equal(ref.ok, true);
  assert.deepEqual(ref.values, [null, 10, 12, 14, 11]);

  const hhv = evalFormula('HHV(H, 3)', BARS);
  assert.equal(hhv.ok, true);
  assert.deepEqual(hhv.values, [null, null, 15, 15, 16]);

  const llv = evalFormula('LLV(L, 3)', BARS);
  assert.equal(llv.ok, true);
  assert.deepEqual(llv.values, [null, null, 9, 10, 10]);

  const cross = evalFormula('CROSS(C, 13)', BARS);
  assert.equal(cross.ok, true);
  assert.deepEqual(cross.values, [null, 0, 1, 0, 1]);

  const cond = evalFormula('IF(C > O, 1, -1)', BARS);
  assert.equal(cond.ok, true);
  assert.deepEqual(cond.values, [-1, 1, 1, -1, 1]);
});

test('rejects future functions and negative REF offset', () => {
  for (const expr of ['ZIG(C, 5)', 'PEAK(H, 5, 1)', 'TROUGH(L, 5, 1)', 'BACKSET(C > O, 2)', 'REFX(C, 1)', 'XMA(C, 5)', 'FFT(C, 4)', 'REF(C, -1)']) {
    const res = evalFormula(expr, BARS);
    assert.equal(res.ok, false, `expected rejection for ${expr}`);
  }
});

test('sanitizes division by zero, NaN and Infinity to null', () => {
  const res = evalFormula('C / (C - C)', BARS);
  assert.equal(res.ok, true);
  assert.deepEqual(res.values, [null, null, null, null, null]);
});

test('enforces AST node limit against DoS', () => {
  const expr = Array.from({ length: EVAL_LIMITS.maxAstNodes + 10 }, () => 'C').join('+');
  const res = evalFormula(expr, BARS);
  assert.equal(res.ok, false);
});

test('evalIndicatorSpec evaluates multi-output spec with params', () => {
  const res = evalIndicatorSpec({
    params: { n: 2 },
    outputs: [
      { key: 'm', label: 'MA', expr: 'MA(C, n)', type: 'line', colorToken: 'accent' },
      { key: 'd', label: 'Diff', expr: 'C - MA(C, n)', type: 'hist', colorToken: 'warn' },
    ],
  }, BARS);
  assert.equal(res.ok, true);
  assert.equal(res.series.length, 2);
  assert.deepEqual(res.series[0].values, [null, 11, 13, 12.5, 13]);
  assert.deepEqual(res.series[1].values, [null, 1, 1, -1.5, 2]);
});

test('regression: failed custom indicator load does not loop on subscriber re-entry', async () => {
  let calls = 0;
  let notified = 0;
  const store = createCustomIndStore({
    fetchJson: async () => {
      calls += 1;
      throw { detail: 'Not Found' };
    },
  });
  store.subscribe(() => {
    notified += 1;
    // Simulate a panel subscriber trying to trigger load() again on notify
    if (!store.getState().loaded && !store.getState().loading) {
      store.load().catch(() => {});
    }
  });
  await store.load();
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(calls, 1, 'auto-load must respect error TTL and never spin');
  assert.equal(notified, 1);
  assert.equal(store.getState().loaded, false);
  assert.ok(store.getState().loadError);

  // Explicit force refresh must bypass TTL
  await store.load({ force: true });
  assert.equal(calls, 2);

  // Static check: ind_panel never calls ciStore.load() inside RENDERERS.indicators
  const panelSrc = fs.readFileSync(path.join(V2_DIR, 'ind_panel.js'), 'utf8');
  const indStart = panelSrc.indexOf('indicators(pop)');
  const intraStart = panelSrc.indexOf('intraday(pop)', indStart);
  assert.ok(indStart > 0 && intraStart > indStart);
  assert.equal(panelSrc.slice(indStart, intraStart).includes('ciStore.load'), false, 'RENDERERS.indicators must not trigger ciStore.load()');
  assert.ok(panelSrc.includes('data-ci-box'), 'ind_panel must isolate custom indicator DOM updates');
});
