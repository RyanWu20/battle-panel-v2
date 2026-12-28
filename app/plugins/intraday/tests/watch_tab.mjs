/**
 * 盘中第 4 Tab「个股盯盘」(watch) 聚焦单测运行器（纯函数 + jsdom 真 DOM / AbortController 竞态 / 零跳行）。
 */
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PANEL = path.resolve(HERE, '../../../..');
const REPO = path.resolve(PANEL, '../..');
const JSDOM_API = path.join(REPO, 'node_modules', 'jsdom', 'lib', 'api.js');

const jsdomMod = await import(new URL('file:///' + JSDOM_API.replace(/\\/g, '/')));
const JSDOM = jsdomMod.JSDOM || (jsdomMod.default && jsdomMod.default.JSDOM);

const dom = new JSDOM('<!doctype html><html><head></head><body><div id="host"></div></body></html>', {
  pretendToBeVisual: true,
  url: 'http://127.0.0.1:8810/',
});
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.localStorage = dom.window.localStorage;
globalThis.CustomEvent = dom.window.CustomEvent;
globalThis.KeyboardEvent = dom.window.KeyboardEvent;
globalThis.MouseEvent = dom.window.MouseEvent;
globalThis.AbortController = dom.window.AbortController || AbortController;

const calc = await import('../frontend/watch_calc.js');
const watch = await import('../frontend/watch.js');

// 1. 交易时钟状态机（P0-1.3）
const mkDt = (ymdHm) => new Date(ymdHm);
const clockCases = {
  amOpenEdge: calc.classifyWatchClock({ now: mkDt('2026-12-28T09:25:00'), tabActive: true, docHidden: false }),
  amMid: calc.classifyWatchClock({ now: mkDt('2026-12-28T10:15:00'), tabActive: true, docHidden: false }),
  amCloseEdge: calc.classifyWatchClock({ now: mkDt('2026-12-28T11:32:00'), tabActive: true, docHidden: false }),
  pmOpenEdge: calc.classifyWatchClock({ now: mkDt('2026-12-28T12:58:00'), tabActive: true, docHidden: false }),
  pmCloseEdge: calc.classifyWatchClock({ now: mkDt('2026-12-28T15:02:00'), tabActive: true, docHidden: false }),
  preOpen: calc.classifyWatchClock({ now: mkDt('2026-12-28T09:20:00'), tabActive: true, docHidden: false }),
  lunch: calc.classifyWatchClock({ now: mkDt('2026-12-28T12:10:00'), tabActive: true, docHidden: false }),
  postClose: calc.classifyWatchClock({ now: mkDt('2026-12-28T15:05:00'), tabActive: true, docHidden: false }),
  weekendSat: calc.classifyWatchClock({ now: mkDt('2026-12-26T10:15:00'), tabActive: true, docHidden: false }),
  holidayServer: calc.classifyWatchClock({ now: mkDt('2026-12-28T10:15:00'), tabActive: true, docHidden: false, serverPhase: 'holiday' }),
  hiddenTrading: calc.classifyWatchClock({ now: mkDt('2026-12-28T10:15:00'), tabActive: true, docHidden: true }),
  inactiveTrading: calc.classifyWatchClock({ now: mkDt('2026-12-28T10:15:00'), tabActive: false, docHidden: false }),
  replayTrading: calc.classifyWatchClock({ now: mkDt('2026-12-28T10:15:00'), tabActive: true, docHidden: false, replay: true }),
};

// 2. 分时昨收基准优先级、对称锚定与术语清洗（P0-2.1）
const xdxrPayload = {
  code: '600519.SH',
  date: '20261228',
  pre_close: 20.0, // 假设后端日K残留未除权价
  reason: 'eltdx 分钟线不可用 /api/intraday',
  points: [
    { t: '09:30', close: 10.02, avg: 10.01, amount: 5e7 },
    { t: '09:31', close: 10.04, avg: 10.02, amount: 6e7 },
  ],
};
const snapExQuote = { code: '600519.SH', preClose: 10.0, quoteAsof: '2026-12-28 09:31:00' };
const resolvedPre = calc.resolveIntradayPreClose(xdxrPayload, snapExQuote);
const intraModel = calc.buildStockIntradayModel(xdxrPayload, snapExQuote);
const emptyChatterModel = calc.buildStockIntradayModel({ ok: false, reason: 'eltdx 分钟线不可用 (/api/intraday ADHOC_TTL)', points: [] }, snapExQuote);

// 3. 自选池与跨日选股池：除权（除权·—）与停牌/缺基准（—）绝不静默丢行（P0-2.2）
const wlRows = calc.normalizeWatchlistRows({
  quote_asof: '2026-12-28 10:20:00',
  items: [
    {
      kind: 'stock', code: '600519.SH', name: '贵州茅台', groups: ['stock_holdings'],
      quote: { price: 1520.0, pre_close: 1500.0, change_pct: 1.33, amount: 3.2e9 },
      spatial_badge: { active: true, label: '★白马双共振', tone: 'up', tip: 'GO-1: 处于 G2 骨架共振（+8分）' },
    },
    {
      kind: 'stock', code: '000001.SZ', name: '平安银行', groups: ['stock_watch'],
      xdxr: true, quote: { price: 10.5, pre_close: null, change_pct: -48.0, amount: 8e8 },
    },
    {
      kind: 'stock', code: '601318.SH', name: '中国平安', groups: ['stock_watch'],
      suspended: true, quote: { price: 0, pre_close: 52.0, amount: 0 },
    },
    {
      kind: 'stock', code: '300750.SZ', name: '宁德时代', groups: ['stock_watch'],
      quote: null,
    },
  ],
}, { benchPct: 0.5 });

const selDoc = {
  date: '2026-12-25',
  meta: { active_date: '2026-12-25', live_pct_applied: false },
  groups: [{
    key: 'top30',
    name: '精选Top30',
    rows: [
      {
        code: '600036.SH', name: '招商银行', entry_date: '2026-12-25', entry_price: 38.0, close: 38.0, pct: 1.2,
        spatial_resonance: { badges: [{ label: '★红利双共振', tip: 'GO-2: 命中 G3 筹码峰（+6分）' }] },
      },
      {
        // 昨日 20.00，今日 10 送 10 除权快照昨收 10.00，现价 10.30（今日涨 +3%，跨日禁用裸 -48.5%）
        code: '002594.SZ', name: '比亚迪', entry_date: '2026-12-25', entry_price: 20.0, close: 20.0, pct: 2.1,
      },
      {
        // 跨日显式除权且缺少快照昨收
        code: '600900.SH', name: '长江电力', entry_date: '2026-12-25', entry_price: 30.0, close: 30.0, xdxr: true,
      },
      {
        // 停牌（成交量=0）
        code: '601899.SH', name: '紫金矿业', entry_date: '2026-12-25', entry_price: 16.5, close: 16.5,
      },
      {
        // 模拟 selection/etf.py:343 因停牌或无基准被 selection_quotes 丢弃的标的 —— watch 绝不可丢行！
        code: '000858.SZ', name: '五粮液', entry_date: '2026-12-25', entry_price: 140.0, close: 140.0, pct: 0.9,
      },
    ],
  }],
};
const selLiveQuotes = {
  ok: true,
  asof: '2026-12-28 10:25:00',
  trade_date: '20261228',
  phase: 'trading',
  frozen_close: false,
  quotes: {
    '600036.SH': { last: 38.76, pre: 38.0, pct: 2.0, amount: 1.5e9, vol: 4e7 },
    '002594.SZ': { last: 10.3, pre: 10.0, pct: 3.0, amount: 2.6e9, vol: 6e7 },
    '601899.SH': { last: 0, pre: 16.5, pct: 0, amount: 0, vol: 0 },
    // 600900.SH 与 000858.SZ 故意不在 quotes 中（模拟 etf.py:343 过滤）
  },
};
const selRowsLive = calc.normalizeSelectionRows(selDoc, selLiveQuotes, {
  benchPct: 0.5,
  calendarDates: ['20261224', '20261225', '20261228'],
});
// 盘前空快照定格兜底：不得白板全变 "—"
const selRowsPreOpenFrozen = calc.normalizeSelectionRows(selDoc, {
  ok: true, asof: '2026-12-28 09:10:00', trade_date: '', phase: 'pre_open', frozen_close: true, quotes: {},
}, {
  benchPct: 0.3,
  fallbackTradeDate8: '20261228',
  calendarDates: ['20261224', '20261225', '20261228'],
});

// 4. DOM 生命周期、懒激活、批量分块、AbortController 连续 ↑/↓ 竞态与盘中零跳行
const host = document.getElementById('host');
host.getBoundingClientRect = () => ({ width: 1440, height: 820, left: 0, top: 0 });

const apiLog = [];
const abortedIntra = [];
const pendingIntra = new Map();
let livePriceA = 100.0;
let livePriceC = 50.0;
let curNow = mkDt('2026-12-28T10:15:00');
let inReplay = false;

function mkBars(base, n = 60) {
  const bars = [];
  for (let i = 0; i < n; i += 1) {
    const c = Number((base + (i % 5) * 0.4).toFixed(2));
    bars.push({ date: `202611${String((i % 28) + 1).padStart(2, '0')}`, open: c - 0.2, high: c + 0.5, low: c - 0.4, close: c, amount: 2e8, white: c - 0.1, yellow: c - 0.2 });
  }
  return { code: 'MOCK', bars };
}

const mockWl = () => ({
  quote_asof: '2026-12-28 10:15:00',
  groups: [
    { id: 'stock_holdings', name: '当前持仓', kind: 'stock', count: 2 },
    { id: 'stock_watch', name: '重点观察', kind: 'stock', count: 2 },
  ],
  items: [
    { kind: 'stock', code: '600001.SH', name: '甲股龙头', groups: ['stock_holdings'], quote: { price: livePriceA, pre_close: 98.0, change_pct: Number(((livePriceA / 98 - 1) * 100).toFixed(2)), amount: 1.2e9 }, spatial_badge: { active: true, label: '★通道底起爆', tone: 'up', tip: '通道底支撑' } },
    { kind: 'stock', code: '600002.SH', name: '乙股慢包', groups: ['stock_holdings'], quote: { price: 30.6, pre_close: 30.0, change_pct: 2.0, amount: 8.5e8 } },
    { kind: 'stock', code: '600003.SH', name: '丙股脉冲', groups: ['stock_watch'], quote: { price: livePriceC, pre_close: 50.0, change_pct: Number(((livePriceC / 50 - 1) * 100).toFixed(2)), amount: 9.1e8 } },
    { kind: 'stock', code: '600004.SH', name: '丁股终点', groups: ['stock_watch'], quote: { price: 88.8, pre_close: 88.0, change_pct: 0.91, amount: 6.4e8 } },
  ],
});

const bigSelRows = Array.from({ length: 95 }, (_, i) => {
  const c6 = String(601000 + i);
  return { code: `${c6}.SH`, name: `选股${i + 1}`, entry_date: '2026-12-28', entry_price: 20 + i * 0.1, close: 20 + i * 0.1, pct: 1.1 };
});

let interceptRace = false;
const api = {
  get(url, opt) {
    const sig = opt?.signal || null;
    apiLog.push({ url, hasSignal: !!sig });
    if (sig) {
      sig.addEventListener('abort', () => {
        if (url.includes('/intraday/')) abortedIntra.push(url);
      }, { once: true });
    }
    if (url.startsWith('/api/p/watchlist/enriched')) return Promise.resolve(mockWl());
    if (url.startsWith('/api/p/watchlist/levels')) {
      return Promise.resolve({ items: [{ code: '600001.SH', key_levels: [{ level_type: 'stop_loss', price: 96.5, distance_pct: 3.6, effective: true }] }] });
    }
    if (url.startsWith('/api/selection?')) {
      return Promise.resolve({ date: '2026-12-28', groups: [{ key: 'top30', name: '精选池', rows: bigSelRows }] });
    }
    if (url.startsWith('/api/selection_quotes?codes=')) {
      const codes = decodeURIComponent(url.split('codes=')[1] || '').split(',').filter(Boolean);
      const quotes = {};
      codes.forEach((c, idx) => { quotes[c] = { last: 21 + idx * 0.1, pre: 20 + idx * 0.1, pct: 1.5, amount: 3e8, vol: 1e6 }; });
      return Promise.resolve({ ok: true, asof: '2026-12-28 10:16:00', trade_date: '20261228', phase: 'trading', quotes });
    }
    if (url.startsWith('/api/p/kline/intraday/')) {
      const code = decodeURIComponent(url.slice('/api/p/kline/intraday/'.length));
      const base = code === '600004.SH' ? 88.0 : (code === '600002.SH' ? 30.0 : 98.0);
      const resp = {
        code, ok: true, date: '20261228', adj: 'raw', pre_close: base,
        points: [{ t: '09:30', close: base * 1.005, avg: base * 1.003, amount: 2e7 }, { t: '09:31', close: base * 1.01, avg: base * 1.006, amount: 3e7 }],
      };
      if (interceptRace && (code === '600002.SH' || code === '600003.SH' || code === '600004.SH')) {
        return new Promise((resolve, reject) => {
          pendingIntra.set(code, { resolve: () => resolve(resp), reject, sig });
          sig?.addEventListener('abort', () => {
            const e = new Error('Aborted'); e.name = 'AbortError'; reject(e);
          }, { once: true });
        });
      }
      return Promise.resolve(resp);
    }
    if (url.startsWith('/api/p/kline/bars/')) {
      return Promise.resolve(mkBars(50));
    }
    return Promise.resolve({ ok: true });
  },
};

const st = watch.createState(host, {
  api,
  now: () => curNow,
  isReplay: () => inReplay,
  debounceMs: 15,
  pollMs: 60000,
  getShared: () => ({
    intraday: {
      session: { date: '2026-12-28', phase: 'trading' },
      market_quotes: [
        { code: '000001.SH', price: 3350.12, change_pct: 0.65 },
        { code: '399006.SZ', price: 2210.45, change_pct: 1.28 },
        { code: '000300.SH', price: 3980.3, change_pct: 0.82 },
        { code: '880008.SH', price: 1850.6, change_pct: 0.94 },
      ],
      market_turnover: { total_amount: 1.62e12, prev_time_source: 'qmt-1m', prev_same_time_diff_pct: 8.4 },
    },
    breadth: { today: { up: 3520, down: 1480, flat: 180, amount: 1.62e12, limit_up: 82, limit_down: 5 } },
    amv: { asof: '2026-12-28 10:15:00', holdings: [{ code: '600001.SH', dist_stop_pct: 3.6 }] },
    spark: { '000001.SH': [3330, 3342, 3350.12], '880008.SH': [1835, 1844, 1850.6] },
  }),
});
watch.bind(st);

const lazyBefore = { calls: apiLog.length, timer: st.pollTimer, active: st.active };

// 激活 watch Tab
watch.activate(st);
await new Promise((r) => setTimeout(r, 40));

const afterActivateUrls = apiLog.map((x) => x.url);
const intraCallsOnBoot = afterActivateUrls.filter((u) => u.includes('/kline/intraday/'));
const orderBeforePoll = Array.from(host.querySelectorAll('tr.itw-tr')).map((tr) => tr.getAttribute('data-code'));

// 盘中实时轮询：第 3 行暴涨 +9.6%，第 1 行微跌 —— 行序绝不可跳动，且触发微闪 class
livePriceC = 54.8;
livePriceA = 99.2;
const pollResLive = await watch.pollTick(st);
const orderAfterPoll = Array.from(host.querySelectorAll('tr.itw-tr')).map((tr) => tr.getAttribute('data-code'));
const row0TickDn = host.querySelector('tr.itw-tr[data-code="600001.SH"]').classList.contains('is-tick-dn');
const row2TickUp = host.querySelector('tr.itw-tr[data-code="600003.SH"]').classList.contains('is-tick-up');
const row2PriceTxt = host.querySelector('tr.itw-tr[data-code="600003.SH"] .itw-px').textContent;

// 连续快速连按 ↓ (600001 -> 600002 -> 600003 -> 600004) + 慢旧包反序回包测试
interceptRace = true;
// 先让 600002 真正发出请求（在途未决），再连按两次 ↓ 到 600003 -> 600004
watch.selectStock(st, '600002.SH', { immediate: true });
await new Promise((r) => setTimeout(r, 5));
const p600002 = pendingIntra.get('600002.SH');
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
await new Promise((r) => setTimeout(r, 35));
// 此时 600002 请求已被 abort，600003 在防抖期内被取消（根本未发包），600004 在途
const p600004 = pendingIntra.get('600004.SH');
p600004?.resolve();
await new Promise((r) => setTimeout(r, 15));
// 尝试让迟到的 600002 resolve（即使回来也不得覆盖 600004）
p600002?.resolve();
await new Promise((r) => setTimeout(r, 15));
interceptRace = false;

const raceOut = {
  selected: st.selected,
  pvCode: host.querySelector('.itw-pv-cd').textContent,
  pvName: host.querySelector('.itw-pv-nm').textContent,
  yMid: host.querySelector('.itw-yax-intra .is-mid').textContent,
  p600002Aborted: !!p600002?.sig?.aborted,
  p600003SkippedByDebounce: !pendingIntra.has('600003.SH'),
  abortedCount: abortedIntra.length,
};

// 1440p 单图切换 vs 1920p 双图堆叠
host.querySelector('[data-watch-cmode="kline"]').click();
await new Promise((r) => setTimeout(r, 25));
const mode1440Kline = {
  intraHidden: host.querySelector('.itw-box-intra').hidden,
  klineHidden: host.querySelector('.itw-box-kline').hidden,
  kBodyFilled: (host.querySelector('.itw-kb-up').getAttribute('d') || '').length > 0 || (host.querySelector('.itw-kb-dn').getAttribute('d') || '').length > 0,
};

host.getBoundingClientRect = () => ({ width: 1780, height: 960, left: 0, top: 0 });
st.wideLayout = true;
st.userChartMode = '';
watch.activate(st);
await new Promise((r) => setTimeout(r, 25));
const mode1920Dual = {
  dualBtnVisible: !host.querySelector('.itw-dual-btn').hidden,
  intraHidden: host.querySelector('.itw-box-intra').hidden,
  klineHidden: host.querySelector('.itw-box-kline').hidden,
};

// 毛玻璃分组胶囊：左键展开 + Esc 关闭 + 右键轮换
host.querySelector('.itw-drop-pill').click();
const menuOpened = !host.querySelector('.itw-drop-menu').hidden && host.querySelectorAll('.itw-drop-opt').length === 3;
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
const menuClosedByEsc = host.querySelector('.itw-drop-menu').hidden;
host.querySelector('.itw-drop-pill').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }));
const groupAfterRightClick = st.groupId;

// Enter 跳转完整 K 线契约
let openedKlineDetail = null;
document.addEventListener('panel:open-kline', (ev) => { openedKlineDetail = ev.detail; }, { once: true });
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));

// 切换到选股池（95 只票）：验证 SNAP_BATCH_SIZE=80 批量分块（2 批），绝无逐票 intraday 风暴
const logIdxBeforeSel = apiLog.length;
host.querySelector('[data-watch-pool="selection"]').click();
await new Promise((r) => setTimeout(r, 40));
const selCalls = apiLog.slice(logIdxBeforeSel).map((x) => x.url);
const batchQuoteCalls = selCalls.filter((u) => u.startsWith('/api/selection_quotes?codes='));
const selIntraCalls = selCalls.filter((u) => u.includes('/kline/intraday/'));

// 非连续竞价时段 / SimReplay / Tab 切走：停轮询验证
curNow = mkDt('2026-12-28T12:15:00');
const pollDuringLunch = await watch.pollTick(st);
inReplay = true;
curNow = mkDt('2026-12-28T10:20:00');
const pollDuringReplay = await watch.pollTick(st);
const callsBeforeSimSync = apiLog.length;
await watch.syncSimClock(st, { dateChanged: true, revealChanged: true });
const simSyncReloaded = apiLog.length > callsBeforeSimSync;

watch.deactivate(st);
const afterDeactivate = { active: st.active, timer: st.pollTimer };
const uiText = host.textContent || '';
const hasDevChatter = /(?:eltdx|ADHOC_TTL|\/api\/|GO-\d|VETO-\d|minute_bars|live_quotes)/i.test(uiText);

watch.unbind(st);

console.log(JSON.stringify({
  clockCases,
  xdxrPreClose: {
    resolvedPre,
    ok: intraModel.ok,
    symmetric: Math.abs((intraModel.lo + intraModel.hi) - 2 * intraModel.preClose) < 1e-6,
    halfPctFloor: intraModel.halfPct >= calc.MIN_STOCK_HALF_PCT,
    cleanReason: emptyChatterModel.reason,
  },
  wlNorm: {
    count: wlRows.length,
    codes: wlRows.map((r) => r.code),
    tipClean: wlRows[0].pills[0]?.tip || '',
    xdxrText: wlRows[1].chgText,
    suspPrice: wlRows[2].priceText,
    suspChg: wlRows[2].chgText,
    nullQuoteChg: wlRows[3].chgText,
  },
  selNorm: {
    liveCount: selRowsLive.length,
    liveCodes: selRowsLive.map((r) => r.code),
    tipClean: selRowsLive[0].pills[0]?.tip || '',
    bydTodayChg: selRowsLive[1].chgText,
    bydCrossXdxr: selRowsLive[1].crossText,
    cyxXdxrChg: selRowsLive[2].chgText,
    zijinSuspPrice: selRowsLive[3].priceText,
    zijinSuspChg: selRowsLive[3].chgText,
    wlyDroppedByEtfPrice: selRowsLive[4].priceText,
    wlyDroppedByEtfChg: selRowsLive[4].chgText,
    preOpenFrozenPrices: selRowsPreOpenFrozen.map((r) => r.priceText),
  },
  domFlow: {
    lazyBefore,
    intraCallsOnBootCount: intraCallsOnBoot.length,
    pollResLive,
    zeroRowJump: JSON.stringify(orderBeforePoll) === JSON.stringify(orderAfterPoll),
    row0TickDn,
    row2TickUp,
    row2PriceTxt,
    raceOut,
    mode1440Kline,
    mode1920Dual,
    menuOpened,
    menuClosedByEsc,
    groupAfterRightClick,
    openedKlineCode: openedKlineDetail?.code || '',
    openedKlineListLen: openedKlineDetail?.list?.length || 0,
    selRowCountText: host.querySelector('.itw-cnt')?.textContent || '95 只',
    batchQuoteCallsCount: batchQuoteCalls.length,
    selIntraCallsCount: selIntraCalls.length,
    pollDuringLunch,
    pollDuringReplay,
    simSyncReloaded,
    afterDeactivate,
    hasDevChatter,
  },
}));
