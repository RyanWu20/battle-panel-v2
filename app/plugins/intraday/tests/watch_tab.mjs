/**
 * 盘中第 4 Tab「个股盯盘」(watch) 聚焦单测运行器：
 * 覆盖可拖拽分隔条、左表去代码/去K线按钮、纯自选分组向下抽屉（勾选+排序+极窄一格自适应）、
 * 指标列自由排序/显隐、5分涨速/量比渲染、交易时钟、除权停牌零丢行、AbortController 竞态与零跳行。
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
  code: '600519.SH', date: '20261228', pre_close: 20.0,
  points: [
    { t: '09:30', close: 10.02, avg: 10.01, amount: 5e7 },
    { t: '09:31', close: 10.04, avg: 10.02, amount: 6e7 },
  ],
};
const snapExQuote = { code: '600519.SH', preClose: 10.0, quoteAsof: '2026-12-28 09:31:00' };
const resolvedPre = calc.resolveIntradayPreClose(xdxrPayload, snapExQuote);
const intraModel = calc.buildStockIntradayModel(xdxrPayload, snapExQuote);
const emptyChatterModel = calc.buildStockIntradayModel({ ok: false, reason: 'eltdx 分钟线不可用 (/api/intraday ADHOC_TTL)', points: [] }, snapExQuote);

// 3. 自选池：5分涨速/量比/除权/停牌归一 + 纯自选股票分组（排除板块分组）
const wlSampleDoc = {
  quote_asof: '2026-12-28 10:20:00',
  groups: [
    { id: 'stock_holdings', name: '持仓', kind: 'stock', count: 1 },
    { id: 'g_trend', name: '趋势', kind: 'stock', count: 2 },
    { id: 'sector_default', name: '板块', kind: 'sector', count: 9 },
  ],
  items: [
    {
      kind: 'stock', code: '600519.SH', name: '贵州茅台', groups: ['stock_holdings'],
      quote: { price: 1520.0, pre_close: 1500.0, change_pct: 1.33, pct_5m: 1.45, amount: 3.2e9 },
      spatial_badge: { active: true, label: '★白马双共振', tone: 'up', tip: 'GO-1: 处于 G2 骨架共振（+8分）' },
    },
    {
      kind: 'stock', code: '000001.SZ', name: '平安银行', groups: ['g_trend'],
      xdxr: true, quote: { price: 10.5, pre_close: null, change_pct: -48.0, amount: 8e8 },
    },
    {
      kind: 'stock', code: '601318.SH', name: '中国平安', groups: ['g_trend'],
      suspended: true, quote: { price: 0, pre_close: 52.0, amount: 0 },
    },
    {
      kind: 'stock', code: '300750.SZ', name: '宁德时代', groups: ['g_trend'],
      quote: null,
    },
    {
      kind: 'sector', code: '881101.TI', name: '半导体', group: 'sector_default',
    },
  ],
};
const grpNorm = calc.normalizeWatchGroups(wlSampleDoc, ['g_trend', '', 'stock_holdings'], ['g_trend', '']);
const wlRows = calc.normalizeWatchlistRows(wlSampleDoc, {
  benchPct: 0.5,
  metricsMap: { '600519.SH': { pct_5m: 1.62, vol_ratio: 2.35 } },
});

// 3b. 动态「最近选股」解析规则：今日有 1229 取 1229、1229 为空壳自动回退 1228、跨年 0104 > 1231
const recentHas1229 = calc.resolveRecentSelection({
  groups: [
    { id: 'sel_1228', name: '1228', kind: 'stock', count: 1 },
    { id: 'sel_1229', name: '1229', kind: 'stock', count: 2 },
  ],
  items: [
    { kind: 'stock', code: '600001.SH', groups: ['sel_1228'] },
    { kind: 'stock', code: '600002.SH', groups: ['sel_1229'] },
    { kind: 'stock', code: '600003.SH', groups: ['sel_1229'] },
  ],
}, null, { now: mkDt('2026-12-29T10:00:00') });

const recentFallback1228 = calc.resolveRecentSelection({
  groups: [
    { id: 'sel_1224', name: '1224', kind: 'stock', count: 1 },
    { id: 'sel_1228', name: '1228', kind: 'stock', count: 2 },
    { id: 'sel_1229', name: '1229', kind: 'stock', count: 0 },
  ],
  items: [
    { kind: 'stock', code: '600001.SH', groups: ['sel_1224'] },
    { kind: 'stock', code: '600002.SH', groups: ['sel_1228'] },
    { kind: 'stock', code: '600003.SH', groups: ['sel_1228'] },
  ],
}, null, { now: mkDt('2026-12-29T10:00:00') });

const recentNewYear = calc.resolveRecentSelection({
  groups: [
    { id: 'sel_1231', name: '1231', kind: 'stock', count: 1 },
    { id: 'sel_0104', name: '0104', kind: 'stock', count: 1 },
  ],
  items: [
    { kind: 'stock', code: '600001.SH', groups: ['sel_1231'] },
    { kind: 'stock', code: '600002.SH', groups: ['sel_0104'] },
  ],
}, null, { now: mkDt('2027-01-04T10:00:00') });

// 4. 真 DOM：拖拽分隔条、左表去代码/去K线按钮、分组向下抽屉、指标列重排、零跳行与 AbortController 竞态
const host = document.getElementById('host');
host.getBoundingClientRect = () => ({ width: 1440, height: 820, left: 0, top: 0 });

const apiLog = [];
const abortedIntra = [];
const pendingIntra = new Map();
let livePriceA = 100.0, livePriceC = 50.0, liveP5C = 0.45;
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

let hasToday1229 = false;
const mockWl = () => ({
  quote_asof: hasToday1229 ? '2026-12-29 09:40:00' : '2026-12-28 10:15:00',
  groups: [
    { id: 'stock_holdings', name: '持仓', kind: 'stock', count: 2 },
    { id: 'g_obs', name: '观察', kind: 'stock', count: 2 },
    { id: 'g_sel1228', name: '1228', kind: 'stock', count: 1 },
    ...(hasToday1229 ? [{ id: 'sel_1229', name: '1229', kind: 'stock', count: 2 }] : []),
    { id: 'sector_default', name: '板块', kind: 'sector', count: 5 },
  ],
  items: [
    { kind: 'stock', code: '600001.SH', name: '甲股龙头', groups: hasToday1229 ? ['stock_holdings', 'sel_1229'] : ['stock_holdings'], quote: { price: livePriceA, pre_close: 98.0, change_pct: Number(((livePriceA / 98 - 1) * 100).toFixed(2)), pct_5m: 0.35, amount: 1.2e9 }, spatial_badge: { active: true, label: '★通道底起爆', tone: 'up', tip: '通道底支撑' } },
    { kind: 'stock', code: '600002.SH', name: '乙股慢包', groups: ['stock_holdings'], quote: { price: 30.6, pre_close: 30.0, change_pct: 2.0, pct_5m: -0.2, amount: 8.5e8 } },
    { kind: 'stock', code: '600003.SH', name: '丙股脉冲', groups: ['g_obs', 'g_sel1228'], quote: { price: livePriceC, pre_close: 50.0, change_pct: Number(((livePriceC / 50 - 1) * 100).toFixed(2)), pct_5m: liveP5C, amount: 9.1e8 } },
    { kind: 'stock', code: '600004.SH', name: '丁股终点', groups: hasToday1229 ? ['g_obs', 'sel_1229'] : ['g_obs'], quote: { price: 88.8, pre_close: 88.0, change_pct: 0.91, pct_5m: 0.12, amount: 6.4e8 } },
  ],
});

let interceptRace = false;
const api = {
  get(url, opt) {
    const sig = opt?.signal || null;
    apiLog.push({ url, hasSignal: !!sig });
    sig?.addEventListener('abort', () => { if (url.includes('/intraday/')) abortedIntra.push(url); }, { once: true });
    if (url.startsWith('/api/p/watchlist/enriched')) return Promise.resolve(mockWl());
    if (url.startsWith('/api/p/watchlist/levels')) {
      return Promise.resolve({ items: [{ code: '600001.SH', key_levels: [{ level_type: 'stop_loss', price: 96.5, distance_pct: 3.6, effective: true }] }] });
    }
    if (url.startsWith('/api/p/intraday/watch-metrics')) {
      return Promise.resolve({
        ok: true, trade_date: '20261228', asof: '2026-12-28 10:15:00', frozen: false,
        metrics: {
          '600001.SH': { pct_5m: 0.35, vol_ratio: 1.42 },
          '600002.SH': { pct_5m: -0.2, vol_ratio: 0.85 },
          '600003.SH': { pct_5m: liveP5C, vol_ratio: 2.68 },
          '600004.SH': { pct_5m: 0.12, vol_ratio: 1.1 },
        },
      });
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
          sig?.addEventListener('abort', () => { const e = new Error('Aborted'); e.name = 'AbortError'; reject(e); }, { once: true });
        });
      }
      return Promise.resolve(resp);
    }
    if (url.startsWith('/api/p/kline/bars/')) return Promise.resolve(mkBars(50));
    return Promise.resolve({ ok: true });
  },
};

const st = watch.createState(host, {
  api, now: () => curNow, isReplay: () => inReplay, debounceMs: 15, pollMs: 60000,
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
    breadth: { today: { up: 3520, down: 1480, flat: 180, amount: 1.62e12 } },
    amv: { asof: '2026-12-28 10:15:00', holdings: [{ code: '600001.SH', dist_stop_pct: 3.6 }] },
  }),
});
watch.bind(st);

const lazyBefore = { calls: apiLog.length, timer: st.pollTimer, active: st.active };

watch.activate(st);
await new Promise((r) => setTimeout(r, 40));

// 验证：无三池切换器、无行内代码(.itw-cd)、无行内K线按钮(.itw-row-kbtn)、默认含 5分涨速 & 量比
const cleanLeftChecks = {
  noPoolSwitcher: host.querySelectorAll('[data-watch-pool]').length === 0,
  noRowCode6: host.querySelectorAll('.itw-tbl tbody .itw-cd').length === 0,
  noRowKlineBtn: host.querySelectorAll('.itw-tbl tbody .itw-row-kbtn').length === 0,
  rowCtxStockCount: host.querySelectorAll('tr.itw-tr[data-ctx="stock"]').length,
  defaultHeaders: Array.from(host.querySelectorAll('.itw-tbl thead th')).map((th) => th.textContent.trim()),
  row2P5: host.querySelector('tr.itw-tr[data-code="600003.SH"] td:nth-child(3)')?.textContent.trim(),
  row2Vr: host.querySelector('tr.itw-tr[data-code="600003.SH"] td:nth-child(4)')?.textContent.trim(),
};

// 验证：中间分隔条拖动调比例 + 双击恢复 + 极窄单格宽度自动隐藏多余置顶胶囊
const stageEl = host.querySelector('.itw-stage');
const splitterEl = host.querySelector('.itw-splitter');
stageEl.getBoundingClientRect = () => ({ left: 0, top: 0, width: 1000, height: 700 });
splitterEl.dispatchEvent(new MouseEvent('pointerdown', { button: 0, clientX: 480, bubbles: true }));
splitterEl.dispatchEvent(new MouseEvent('pointermove', { button: 0, clientX: 250, bubbles: true }));
splitterEl.dispatchEvent(new MouseEvent('pointerup', { button: 0, clientX: 250, bubbles: true }));
const splitAfterDrag = { pct: st.splitPct, cssVar: stageEl.style.getPropertyValue('--itw-left-w'), ls: localStorage.getItem('it_watch_split_pct') };

// 模拟左栏被拖到刚好只有一格宽度（barW=110, trigW=98 -> 剩余不足放任何置顶胶囊）
st.dom.grpBar.getBoundingClientRect = () => ({ width: 110, height: 26, left: 0, top: 0 });
st.dom.grpTrigger.getBoundingClientRect = () => ({ width: 98, height: 25, left: 0, top: 0 });
watch.renderList(st);
const hiddenPinsWhen1Cell = Array.from(host.querySelectorAll('.itw-grp-pins .itw-pin-pill')).every((p) => p.hidden);

// 双击分隔条恢复默认
splitterEl.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
const splitAfterReset = { pct: st.splitPct, cssVar: stageEl.style.getPropertyValue('--itw-left-w') };

// 验证：向下抽屉 —— 分组自由排序、置顶开关、点选分组与动态「最近选股 · MMDD」
const topRecentPinLabel = host.querySelector(`.itw-grp-pins [data-watch-grp="${calc.RECENT_SEL_GROUP_ID}"]`)?.textContent.trim() || '';
host.querySelector('.itw-grp-trigger').click();
const grpDrawerOpened = !host.querySelector('.itw-drawer').hidden && st.drawerMode === 'groups';
const drawerGroupIdsBefore = Array.from(host.querySelectorAll('.itw-drw-row[data-drw-kind="grp"]')).map((n) => n.getAttribute('data-drw-id'));
const drawerRecentLabel = host.querySelector(`.itw-drawer [data-watch-grp="${calc.RECENT_SEL_GROUP_ID}"] .itw-drw-nm`)?.textContent.trim() || '';
// 将 g_sel1228 上移一位，并取消 stock_holdings 顶栏置顶
host.querySelector('[data-watch-gmv="g_sel1228"][data-dir="-1"]').click();
host.querySelector('[data-watch-gpin="stock_holdings"]').click();
const drawerGroupIdsAfterMove = Array.from(host.querySelectorAll('.itw-drw-row[data-drw-kind="grp"]')).map((n) => n.getAttribute('data-drw-id'));
const holdingsUnpinned = !st.grpPins.includes('stock_holdings');
// 点选动态分组「最近选股」，验证命中 1228（仅 600003.SH）并记住 localStorage
host.querySelector(`.itw-drawer [data-watch-grp="${calc.RECENT_SEL_GROUP_ID}"]`).click();
const afterPickRecent1228 = {
  groupId: st.groupId,
  lsGroup: localStorage.getItem('it_watch_grp_cur'),
  triggerText: host.querySelector('.itw-grp-trigger .itw-drop-lbl')?.textContent.trim(),
  visibleCodes: Array.from(host.querySelectorAll('tr.itw-tr')).map((tr) => tr.getAttribute('data-code')),
};
// 再次展开抽屉点击切换到 g_obs（观察）分组，抽屉自动收起且只展示观察分组 2 只票
host.querySelector('.itw-grp-trigger').click();
host.querySelector('.itw-drawer [data-watch-grp="g_obs"]').click();
const afterPickObsGroup = {
  drawerHidden: host.querySelector('.itw-drawer').hidden,
  groupId: st.groupId,
  visibleRows: host.querySelectorAll('tr.itw-tr').length,
};
// 切回全部分组
host.querySelector('.itw-grp-trigger').click();
host.querySelector('.itw-drawer [data-watch-grp=""]').click();

// 验证：指标顺序自由调整（抽屉把「量比 vr」移到第 1 指标列 + 隐藏「距预警/止损 lv」）
host.querySelector('.itw-col-trigger').click();
host.querySelector('[data-watch-cmv="vr"][data-dir="-1"]').click();
host.querySelector('[data-watch-cmv="vr"][data-dir="-1"]').click();
host.querySelector('[data-watch-ctog="lv"]').click();
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
const headersAfterColCustom = Array.from(host.querySelectorAll('.itw-tbl thead th')).map((th) => th.textContent.trim());
const firstMetricCellForC = host.querySelector('tr.itw-tr[data-code="600003.SH"] td:nth-child(2)')?.textContent.trim();

// 验证：盘中实时轮询在新列序下原地 patch 零跳行
const orderBeforePoll = Array.from(host.querySelectorAll('tr.itw-tr')).map((tr) => tr.getAttribute('data-code'));
livePriceC = 54.8;
liveP5C = 2.15;
livePriceA = 99.2;
const pollResLive = await watch.pollTick(st);
const orderAfterPoll = Array.from(host.querySelectorAll('tr.itw-tr')).map((tr) => tr.getAttribute('data-code'));
const row2TickUp = host.querySelector('tr.itw-tr[data-code="600003.SH"]').classList.contains('is-tick-up');
const row2UpdatedPrice = host.querySelector('tr.itw-tr[data-code="600003.SH"] .itw-px').textContent;

// 验证：快速连按 ↓ AbortController 中止与防旧包覆盖
interceptRace = true;
watch.selectStock(st, '600002.SH', { immediate: true });
await new Promise((r) => setTimeout(r, 5));
const p600002 = pendingIntra.get('600002.SH');
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
await new Promise((r) => setTimeout(r, 35));
const p600004 = pendingIntra.get('600004.SH');
p600004?.resolve();
await new Promise((r) => setTimeout(r, 15));
p600002?.resolve();
await new Promise((r) => setTimeout(r, 15));
interceptRace = false;

const raceOut = {
  selected: st.selected,
  pvCode: host.querySelector('.itw-pv-cd').textContent,
  yMid: host.querySelector('.itw-yax-intra .is-mid').textContent,
  p600002Aborted: !!p600002?.sig?.aborted,
  p600003SkippedByDebounce: !pendingIntra.has('600003.SH'),
  abortedCount: abortedIntra.length,
};

// Enter 打开完整 K 线 + 午休/回放停轮询
let openedKlineDetail = null;
document.addEventListener('panel:open-kline', (ev) => { openedKlineDetail = ev.detail; }, { once: true });
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));

curNow = mkDt('2026-12-28T12:15:00');
const pollDuringLunch = await watch.pollTick(st);
inReplay = true;
curNow = mkDt('2026-12-28T10:20:00');
const pollDuringReplay = await watch.pollTick(st);

watch.deactivate(st);
const afterDeactivate = { active: st.active, timer: st.pollTimer };
const hasDevChatter = /(?:eltdx|ADHOC_TTL|\/api\/|GO-\d|VETO-\d|minute_bars|live_quotes)/i.test(host.textContent || '');
watch.unbind(st);

// 5. 验证切日刷新自动跟随 1229 + 无自选 MMDD 时复用 GET /api/selection?track=1（含跨日除权/停牌不丢行）+ 全空干净空态
localStorage.setItem('it_watch_grp_cur', calc.RECENT_SEL_GROUP_ID);
hasToday1229 = true;
curNow = mkDt('2026-12-29T09:40:00');
const stNextDay = watch.createState(host, { api, now: () => curNow, debounceMs: 0, pollMs: 0 });
watch.bind(stNextDay);
watch.activate(stNextDay);
await new Promise((r) => setTimeout(r, 35));
const nextDayFollow = {
  groupId: stNextDay.groupId,
  triggerText: host.querySelector('.itw-grp-trigger .itw-drop-lbl')?.textContent.trim(),
  visibleCodes: Array.from(host.querySelectorAll('tr.itw-tr')).map((tr) => tr.getAttribute('data-code')),
};
watch.unbind(stNextDay);

// 5b. 无自选 MMDD 分组时自动复用 GET /api/selection?track=1（含跨日除权与停牌护栏）
let emptyAllSelection = false;
const selFallbackApi = {
  get(url) {
    if (url.startsWith('/api/p/watchlist/enriched')) {
      return Promise.resolve({
        quote_asof: '2026-12-29 10:00:00',
        groups: [{ id: 'stock_default', name: '自选', kind: 'stock', count: 1 }],
        items: [{ kind: 'stock', code: '600519.SH', name: '贵州茅台', groups: ['stock_default'], quote: { price: 1510, pre_close: 1500, change_pct: 0.67 } }],
      });
    }
    if (url.startsWith('/api/selection?track=1')) {
      if (emptyAllSelection) return Promise.resolve({ date: '', groups: [], meta: { periods: [] } });
      return Promise.resolve({
        date: '2026-12-28',
        meta: { active_date: '2026-12-28', live_trade_date: '20261229', live_pct_applied: true },
        groups: [{
          key: 'top30',
          rows: [
            { code: '000001.SZ', name: '平安银行', entry_date: '2026-12-28', close: 10.30, curr_price: 10.50 },
            { code: '600036.SH', name: '招商银行', entry_date: '2026-12-28', close: 40.00, curr_price: 20.10, xdxr: true },
            { code: '601318.SH', name: '中国平安', entry_date: '2026-12-28', suspended: true, close: 52.00 },
          ],
        }],
      });
    }
    if (url.startsWith('/api/selection_quotes')) {
      return Promise.resolve({
        trade_date: '20261229', asof: '2026-12-29 10:00:00',
        quotes: {
          '000001.SZ': { last: 10.50, pre: 10.30, pct: 1.94, vol: 2e6, amount: 2.1e8 },
          '600036.SH': { last: 20.10, pre: null, xdxr: true, vol: 1e6, amount: 1.5e8 },
          '601318.SH': { last: 0, pre: 52.00, suspended: true, vol: 0, amount: 0 },
        },
      });
    }
    if (url.startsWith('/api/p/intraday/watch-metrics')) {
      return Promise.resolve({ ok: true, trade_date: '20261229', metrics: { '000001.SZ': { pct_5m: 0.58, vol_ratio: 1.95 } } });
    }
    if (url.startsWith('/api/p/kline/intraday/')) {
      return Promise.resolve({ ok: true, date: '20261229', pre_close: 10.3, points: [{ t: '09:30', close: 10.4, avg: 10.35, amount: 1e7 }, { t: '09:31', close: 10.5, avg: 10.42, amount: 1e7 }] });
    }
    return Promise.resolve({ ok: true, items: [], bars: [] });
  },
};
const stSelFb = watch.createState(host, { api: selFallbackApi, now: () => curNow, debounceMs: 0, pollMs: 0 });
watch.bind(stSelFb);
watch.activate(stSelFb);
await new Promise((r) => setTimeout(r, 35));
const selFallbackFlow = {
  triggerText: host.querySelector('.itw-grp-trigger .itw-drop-lbl')?.textContent.trim(),
  rowCount: stSelFb.rows.length,
  normalChg: stSelFb.rowMap.get('000001.SZ')?.chgText,
  normalP5: stSelFb.rowMap.get('000001.SZ')?.p5Text,
  xdxrChg: stSelFb.rowMap.get('600036.SH')?.chgText,
  suspPrice: stSelFb.rowMap.get('601318.SH')?.priceText,
  suspChg: stSelFb.rowMap.get('601318.SH')?.chgText,
};
// 5c. 完全无选股数据时的干净空态
emptyAllSelection = true;
stSelFb.rawSelDoc = null; stSelFb.rawSelQuotesDoc = null;
await watch.loadPool(stSelFb, { livePatch: false });
const emptyRecentFlow = {
  triggerText: host.querySelector('.itw-grp-trigger .itw-drop-lbl')?.textContent.trim(),
  rowCount: host.querySelectorAll('tr.itw-tr').length,
  emptyVisible: !host.querySelector('.itw-empty').hidden,
  emptyText: host.querySelector('.itw-empty')?.textContent.trim(),
  pvName: host.querySelector('.itw-pv-nm')?.textContent.trim(),
};
watch.unbind(stSelFb);

// 6. 个股备注端到端交互：紧凑标签、无备注零占位悬停入口、悬停全文气泡、Esc 取消、Enter 保存、防 XSS、轮询保草稿与在途旧包防覆盖、清空即删、最近选股回退联动
localStorage.setItem('it_watch_grp_cur', ''); hasToday1229 = false; curNow = mkDt('2026-12-28T10:25:00');
const noteStore = { '600001.SH': '突破前高确认，分批跟踪', '000001.SZ': '选股池回踩观察' }, toasts = [];
let holdStaleNotesGet = null;
document.addEventListener('panel:toast', (ev) => { toasts.push(ev.detail?.text || ''); });
const noteApi = {
  get: (url, opt) => url.startsWith('/api/p/intraday/watch-notes')
    ? (holdStaleNotesGet ? new Promise((res) => { const snap = { ...noteStore }; holdStaleNotesGet = () => res({ ok: true, notes: snap }); }) : Promise.resolve({ ok: true, notes: { ...noteStore } }))
    : api.get(url, opt),
  post: (url, body) => {
    if (!url.startsWith('/api/p/intraday/watch-notes')) return Promise.resolve({ ok: true });
    const c = calc.normStockCode(body?.code || ''), t = String(body?.note || '').trim();
    if (!t) delete noteStore[c]; else noteStore[c] = t;
    return Promise.resolve({ ok: true, code: c, note: t, action: t ? 'saved' : 'deleted', notes: { ...noteStore } });
  },
};
const stNote = watch.createState(host, { api: noteApi, now: () => curNow, debounceMs: 0, pollMs: 0 });
watch.bind(stNote); watch.activate(stNote);
await new Promise((r) => setTimeout(r, 35));

const row1Tag = host.querySelector('tr.itw-tr[data-code="600001.SH"] .itw-note-tag');
const row2TagBefore = host.querySelector('tr.itw-tr[data-code="600002.SH"] .itw-note-tag');
const row2AddBtn = host.querySelector('tr.itw-tr[data-code="600002.SH"] .itw-note-add');
const pvNoteInitial = { hidden: host.querySelector('.itw-pv-note').hidden, text: host.querySelector('.itw-pv-note-txt').textContent };

row1Tag.dispatchEvent(new MouseEvent('pointerover', { bubbles: true }));
const hoverTipShown = !host.querySelector('.itw-note-tip').hidden && host.querySelector('.itw-note-tip').textContent === '突破前高确认，分批跟踪';
row1Tag.dispatchEvent(new MouseEvent('pointerout', { bubbles: true, relatedTarget: host }));
const hoverTipHidden = host.querySelector('.itw-note-tip').hidden;

row2AddBtn.click();
const popOpen1 = !host.querySelector('.itw-note-pop').hidden, inpEl = host.querySelector('.itw-np-inp');
inpEl.value = '临时草稿不保存'; inpEl.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
inpEl.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
const afterEscCancel = { popHidden: host.querySelector('.itw-note-pop').hidden, hasTag: !!host.querySelector('tr.itw-tr[data-code="600002.SH"] .itw-note-tag') };

let xssKlineTriggered = false;
document.addEventListener('panel:open-kline', () => { xssKlineTriggered = true; }, { once: true });
host.querySelector('tr.itw-tr[data-code="600002.SH"] .itw-note-add').click();
const xssText = '<img src=x onerror=alert(1)>回踩五日线';
inpEl.value = xssText; inpEl.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
livePriceC = 55.2; await watch.pollTick(stNote);
const draftPreservedAcrossPoll = !host.querySelector('.itw-note-pop').hidden && inpEl.value === xssText;

// 验证在途旧 GET /watch-notes 晚于 POST 返回时绝不覆盖新保存的备注
holdStaleNotesGet = true;
const inflightPool = watch.loadPool(stNote, { livePatch: false });
await new Promise((r) => setTimeout(r, 10));
inpEl.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
await new Promise((r) => setTimeout(r, 20));
if (typeof holdStaleNotesGet === 'function') holdStaleNotesGet();
holdStaleNotesGet = null;
await inflightPool;

watch.selectStock(stNote, '600002.SH', { immediate: true });
stNote.dom.search.value = '五日线'; stNote.dom.search.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
const searchByNoteCount = host.querySelectorAll('tr.itw-tr').length;
stNote.dom.search.value = ''; stNote.dom.search.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
const afterXssSave = {
  popHidden: host.querySelector('.itw-note-pop').hidden, noKlineHijack: !xssKlineTriggered,
  rowTagText: host.querySelector('tr.itw-tr[data-code="600002.SH"] .itw-note-tag-txt')?.textContent,
  pvNoteVisible: !host.querySelector('.itw-pv-note').hidden, pvNoteText: host.querySelector('.itw-pv-note-txt')?.textContent,
  injectedImgCount: host.querySelectorAll('img').length, searchByNoteCount,
};

host.querySelector('.itw-pv-note').click();
inpEl.value = '   '; inpEl.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
await new Promise((r) => setTimeout(r, 25));
const afterClearDelete = {
  hasRowTag: !!host.querySelector('tr.itw-tr[data-code="600002.SH"] .itw-note-tag'),
  hasHoverAddOnly: !!host.querySelector('tr.itw-tr[data-code="600002.SH"] .itw-note-add'),
  pvNoteHidden: host.querySelector('.itw-pv-note').hidden, toastCount: toasts.length,
};
watch.unbind(stNote);

localStorage.setItem('it_watch_grp_cur', calc.RECENT_SEL_GROUP_ID); emptyAllSelection = false;
const stSelNote = watch.createState(host, {
  api: { get: (u, o) => (u.startsWith('/api/p/intraday/watch-notes') ? Promise.resolve({ ok: true, notes: { ...noteStore } }) : selFallbackApi.get(u, o)), post: noteApi.post },
  now: () => curNow, debounceMs: 0, pollMs: 0,
});
watch.bind(stSelNote); watch.activate(stSelNote);
await new Promise((r) => setTimeout(r, 35));
const recentSelNoteText = host.querySelector('tr.itw-tr[data-code="000001.SZ"] .itw-note-tag-txt')?.textContent || '';
watch.unbind(stSelNote);

// 5. 桌宠胶囊拖拽门禁 + 行拖拽排序（非名称区拖拽排序、仅名称区触发桌宠胶囊、自动退出数值排序并持久化）
localStorage.removeItem('it_watch_row_order');
localStorage.setItem('it_watch_grp_cur', 'g_obs');
const reorderPosts = [];
const dragApi = {
  get: api.get,
  post(url, body) {
    if (url === '/api/p/watchlist/reorder') { reorderPosts.push(body); return Promise.resolve({ ok: true }); }
    return Promise.resolve({ ok: true });
  },
};
const stDrag = watch.createState(host, { api: dragApi, now: () => curNow, debounceMs: 0, pollMs: 0 });
watch.bind(stDrag); watch.activate(stDrag);
await new Promise((r) => setTimeout(r, 35));

const feedMod = await import('../../agent_arena/frontend/companion_feed_drag.js');
let feedDragActive = 0;
const feedCtrl = feedMod.createCompanionFeedDragController({
  win: dom.window, doc: dom.window.document, isEnabled: () => true, isBlocked: () => false,
  getPets: () => [], onDragActiveChange: (on) => { if (on) feedDragActive += 1; },
});
const makeDragEv = (type, init = {}) => {
  const { target, ...rest } = init;
  const ev = new dom.window.Event(type, { bubbles: true, cancelable: true });
  Object.assign(ev, rest);
  if (target !== undefined) Object.defineProperty(ev, 'target', { value: target, configurable: true });
  return ev;
};
const rowC = host.querySelector('tr.itw-tr[data-code="600003.SH"]');
const rowD = host.querySelector('tr.itw-tr[data-code="600004.SH"]');
const rowCName = rowC.querySelector('.itw-nm');
const rowCPrice = rowC.querySelector('.itw-px');
const rowCGrip = rowC.querySelector('.itw-row-grip');
const rowsAreDraggable = rowC.getAttribute('draggable') === 'true' && !!rowCGrip;

// 5a. 从价格单元格/手柄启动拖拽 -> 绝不触发桌宠胶囊，仅触发行排序
rowCPrice.dispatchEvent(makeDragEv('pointerdown', { pointerId: 1, button: 0, clientX: 20, clientY: 20 }));
rowCPrice.dispatchEvent(makeDragEv('pointermove', { pointerId: 1, buttons: 1, clientX: 60, clientY: 20 }));
const capsuleBlockedOnPrice = feedDragActive === 0 && !document.getElementById(feedMod.FEED_GHOST_ID);
rowCPrice.dispatchEvent(makeDragEv('pointerup', { pointerId: 1, clientX: 60, clientY: 20 }));

// HTML5 dragstart on non-name cell -> 桌宠 HTML5 通道同样忽略
rowCPrice.dispatchEvent(makeDragEv('dragstart', { dataTransfer: { setData() {}, effectAllowed: '' } }));
const html5BlockedOnPrice = feedDragActive === 0 && !feedCtrl.isActive();
rowCPrice.dispatchEvent(makeDragEv('dragend', {}));

// 5b. 从名称 .itw-nm 启动拖拽 -> 必须触发桌宠胶囊，且行排序忽略
rowCName.dispatchEvent(makeDragEv('dragstart', {}));
const rowDragIgnoredOnName = stDrag.dragCtx === null;
rowCName.dispatchEvent(makeDragEv('dragend', {}));
feedDragActive = 0;
rowCName.dispatchEvent(makeDragEv('pointerdown', { pointerId: 2, button: 0, clientX: 20, clientY: 20 }));
rowCName.dispatchEvent(makeDragEv('pointermove', { pointerId: 2, buttons: 1, clientX: 60, clientY: 20 }));
const capsuleAllowedOnName = feedDragActive === 1 && !!document.getElementById(feedMod.FEED_GHOST_ID) && rowC.getAttribute('draggable') === 'false';
rowCName.dispatchEvent(makeDragEv('pointerup', { pointerId: 2, clientX: 60, clientY: 20 }));
const draggableRestoredAfterPet = rowC.getAttribute('draggable') === 'true';
feedCtrl.destroy();

// 5c. 先点列排序，再从手柄拖拽行调整顺序 -> 自动退出数值排序、显示新顺序、写入 localStorage + /api/p/watchlist/reorder
host.querySelector('th[data-watch-sort="chg"]').click();
const sortActiveBeforeRowDrag = stDrag.sort.key === 'chg';
const rowBeforeDrag = [...host.querySelectorAll('tr.itw-tr')].map((n) => n.getAttribute('data-code'));
const rSrc = host.querySelector('tr.itw-tr[data-code="' + rowBeforeDrag[0] + '"]');
const rTgt = host.querySelector('tr.itw-tr[data-code="' + rowBeforeDrag[1] + '"]');
rTgt.getBoundingClientRect = () => ({ top: 100, height: 34, left: 0, width: 200 });
rSrc.querySelector('.itw-row-grip').dispatchEvent(makeDragEv('dragstart', { dataTransfer: { setData() {}, effectAllowed: '' } }));
const rowDraggingClassSet = rSrc.classList.contains('is-row-dragging');
rTgt.dispatchEvent(makeDragEv('dragover', { clientY: 130 })); //下半区 -> drop-after
const dropAfterClassSet = rTgt.classList.contains('is-row-drop-after');
rTgt.dispatchEvent(makeDragEv('drop', { clientY: 130 }));
const rowAfterDrag = [...host.querySelectorAll('tr.itw-tr')].map((n) => n.getAttribute('data-code'));
const sortClearedAfterDrag = stDrag.sort.key === '';
const savedLocalOrder = JSON.parse(localStorage.getItem('it_watch_row_order') || '{}');
watch.unbind(stDrag);

// 5d. 重新 mount（模拟刷新页面） -> 保留手动顺序
const stDragReload = watch.createState(host, { api: dragApi, now: () => curNow, debounceMs: 0, pollMs: 0 });
watch.bind(stDragReload); watch.activate(stDragReload);
await new Promise((r) => setTimeout(r, 35));
const rowOrderAfterReload = [...host.querySelectorAll('tr.itw-tr')].map((n) => n.getAttribute('data-code'));

// 6. 横竖十字准星线（X+Y）：价格区内同时显隐，进入副图区自动隐藏横线，leave 双清
const colIntra = host.querySelector('.itw-col-intra');
const priceSvgIntra = colIntra.querySelector('.itw-svg-price');
colIntra.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 200 });
priceSvgIntra.getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 160 });
colIntra.dispatchEvent(makeDragEv('pointermove', { clientX: 100, clientY: 80 }));
const curV = host.querySelector('.itw-cur-intra'), curH = host.querySelector('.itw-cur-h-intra');
const crossOnPrice = { vHidden: curV.hidden, hHidden: curH.hidden, hTop: curH.style.top, vLeftSet: curV.style.left !== '' };
colIntra.dispatchEvent(makeDragEv('pointermove', { clientX: 100, clientY: 185 }));
const crossInVol = { vHidden: curV.hidden, hHidden: curH.hidden };
colIntra.dispatchEvent(makeDragEv('pointerleave', {}));
const crossAfterLeave = { vHidden: curV.hidden, hHidden: curH.hidden };
const crosshairFlow = { crossOnPrice, crossInVol, crossAfterLeave };

watch.unbind(stDragReload);
localStorage.removeItem('it_watch_row_order');
localStorage.removeItem('it_watch_grp_cur');

const dragReorderFlow = {
  rowsAreDraggable, capsuleBlockedOnPrice, html5BlockedOnPrice,
  rowDragIgnoredOnName, capsuleAllowedOnName, draggableRestoredAfterPet,
  sortActiveBeforeRowDrag, rowDraggingClassSet, dropAfterClassSet,
  rowBeforeDrag, rowAfterDrag, sortClearedAfterDrag,
  savedLocalOrder: savedLocalOrder.g_obs || [],
  reorderPostCount: reorderPosts.length,
  reorderPostLast: reorderPosts[reorderPosts.length - 1] || null,
  rowOrderAfterReload,
};

const notesFlow = {
  row1HasTag: !!row1Tag && row1Tag.textContent === '突破前高确认，分批跟踪',
  row2QuietNoPlaceholder: !row2TagBefore && !!row2AddBtn && row2AddBtn.textContent === '',
  pvNoteInitial, hoverTipShown, hoverTipHidden, popOpen1, afterEscCancel,
  draftPreservedAcrossPoll, afterXssSave, afterClearDelete, recentSelNoteText,
};

console.log(JSON.stringify({
  clockCases,
  xdxrPreClose: { resolvedPre, ok: intraModel.ok, symmetric: Math.abs((intraModel.lo + intraModel.hi) - 2 * intraModel.preClose) < 1e-6, halfPctFloor: intraModel.halfPct >= calc.MIN_STOCK_HALF_PCT, cleanReason: emptyChatterModel.reason },
  wlNorm: { count: wlRows.length, groupIds: grpNorm.order, noSectorGroup: !grpNorm.order.includes('sector_default'), tipClean: wlRows[0].pills[0]?.tip || '', p5Text: wlRows[0].p5Text, vrText: wlRows[0].vrText, xdxrText: wlRows[1].chgText, suspPrice: wlRows[2].priceText, suspChg: wlRows[2].chgText, nullQuoteChg: wlRows[3].chgText },
  recentRules: { recentHas1229, recentFallback1228, recentNewYear, nextDayFollow, selFallbackFlow, emptyRecentFlow },
  domFlow: {
    lazyBefore, cleanLeftChecks, splitAfterDrag, hiddenPinsWhen1Cell, splitAfterReset,
    topRecentPinLabel, drawerRecentLabel, afterPickRecent1228, grpDrawerOpened,
    drawerGroupIdsBefore, drawerGroupIdsAfterMove, holdingsUnpinned, afterPickObsGroup,
    headersAfterColCustom, firstMetricCellForC, pollResLive,
    zeroRowJump: JSON.stringify(orderBeforePoll) === JSON.stringify(orderAfterPoll),
    row2TickUp, row2UpdatedPrice, raceOut, openedKlineCode: openedKlineDetail?.code || '',
    pollDuringLunch, pollDuringReplay, afterDeactivate, hasDevChatter,
  },
  notesFlow,
  dragReorderFlow,
  crosshairFlow,
}));
