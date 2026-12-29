// P2-3 除权误判与证券类型半幅判断定向回归单测（node --test）
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  MIN_ETF_HALF_PCT, MIN_STOCK_HALF_PCT, RECENT_SEL_GROUP_ID,
  buildStockIntradayModel, detectCrossDayXdxr, isEtfOrIndexCode, normalizeSelectionRows,
  normalizeWatchGroups, resolveRecentSelection,
} from '../../frontend/watch_calc.js';

test('detectCrossDayXdxr never treats entryPrice vs preClose gap as xdxr', () => {
  assert.equal(detectCrossDayXdxr({
    entryDate8: '20261228', tradeDate8: '20261229', prevTradeDate8: '20261228',
    entryPrice: 10.0, preClose: 10.30,
  }), false);
  assert.equal(detectCrossDayXdxr({
    entryDate8: '20261228', tradeDate8: '20261229', prevTradeDate8: '20261228',
    prevRawClose: 10.30, entryPrice: 10.0, preClose: 10.30,
  }), false);
  assert.equal(detectCrossDayXdxr({
    entryDate8: '20261228', tradeDate8: '20261229', prevTradeDate8: '20261228',
    prevRawClose: 20.0, entryPrice: 20.0, preClose: 10.0,
  }), true);
  assert.equal(detectCrossDayXdxr({
    entryDate8: '20261228', tradeDate8: '20261229', xdxrDates: ['20261229'],
  }), true);
  assert.equal(detectCrossDayXdxr({ explicitXdxr: true }), true);
});

test('normalizeSelectionRows keeps yesterday buy at 000001.SZ non-xdxr with +0.97% chg', () => {
  const rows = normalizeSelectionRows({
    date: '2026-12-28',
    meta: { active_date: '2026-12-28', live_pct_applied: true },
    groups: [{ key: 'top30', rows: [{ code: '000001.SZ', name: '平安银行', entry_date: '2026-12-28', entry_price: 10.0, close: 10.30 }] }],
  }, {
    trade_date: '20261229', asof: '2026-12-29 10:00:00',
    quotes: { '000001.SZ': { last: 10.40, pre: 10.30, pct: 0.97, vol: 1e6, amount: 1e7 } },
  }, { calendarDates: ['20261228', '20261229'] });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].crossXdxr, false);
  assert.equal(rows[0].xdxr, false);
  assert.equal(rows[0].crossText, '');
  assert.equal(rows[0].chgText, '+0.97%');
});

test('isEtfOrIndexCode and intraday halfPct distinguish 000xxx.SZ stock from ETF/index', () => {
  assert.equal(isEtfOrIndexCode('000001.SZ'), false);
  assert.equal(isEtfOrIndexCode('000001.SH'), true);
  assert.equal(isEtfOrIndexCode('399006.SZ'), true);
  assert.equal(isEtfOrIndexCode('510300.SH'), true);
  assert.equal(isEtfOrIndexCode('159915.SZ'), true);
  const mk = (code) => buildStockIntradayModel({
    code, date: '20261229', pre_close: 10.0,
    points: [{ t: '09:30', close: 10.01, avg: 10.0, amount: 1e6 }, { t: '09:31', close: 10.02, avg: 10.01, amount: 1e6 }],
  }, null);
  assert.equal(mk('000001.SZ').halfPct, MIN_STOCK_HALF_PCT);
  assert.equal(mk('510300.SH').halfPct, MIN_ETF_HALF_PCT);
  assert.equal(mk('000001.SH').halfPct, MIN_ETF_HALF_PCT);
});

test('resolveRecentSelection and normalizeWatchGroups prefer latest non-empty MMDD and expose hit date label', () => {
  const doc = {
    groups: [
      { id: 'sel_1228', name: '1228', kind: 'stock', count: 1 },
      { id: 'sel_1229', name: '1229', kind: 'stock', count: 0 },
    ],
    items: [
      { kind: 'stock', code: '600519.SH', name: '贵州茅台', groups: ['sel_1228'] },
    ],
  };
  const r = resolveRecentSelection(doc, null, { now: new Date('2026-12-29T10:00:00') });
  assert.equal(r.mmdd, '1228');
  assert.equal(r.targetGroupId, 'sel_1228');
  const g = normalizeWatchGroups(doc, [], null, r);
  const rec = g.groups.find((x) => x.id === RECENT_SEL_GROUP_ID);
  assert.equal(rec?.rawName, '最近选股 · 1228');
  assert.equal(rec?.name, '最近选股 · 1228 (1)');
  assert.equal(rec?.pinned, true);
});
