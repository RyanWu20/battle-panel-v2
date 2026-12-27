// 后台「数据完整度日历」：默认折叠成「最近 5 个交易日」一行，展开后按月看行情 / AMV / 恐慌广度 / 快讯是否齐全，可多选数据不完整的交易日一并补数。
import { esc } from './pulse.js';

const STATE_LABEL = { complete: '完整', partial: '部分缺失', missing: '缺失', rest: '休市', future: '未到', pending: '未收盘', none: '无历史' };
const SYNCABLE = new Set(['partial', 'missing']);
const WEEK = ['一', '二', '三', '四', '五', '六', '日'];
const fmtDay = (d8) => `${d8.slice(0, 4)}-${d8.slice(4, 6)}-${d8.slice(6)}`;
const shiftMonth = (m, delta) => { const [y, mo] = m.split('-').map(Number), t = y * 12 + (mo - 1) + delta; return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, '0')}`; };

export function createDataCalendar(host, { api, isDead, onMsg }) {
  // picked 跨月保留；sync = 后端补数进度 {busy, current, queue, done, failed}
  const st = { open: false, month: '', doc: null, focus: '', picked: new Set(), sync: {}, error: '', poll: null, sawSync: false, sawRefresh: false };
  host.className = 'ops-sec ops-cal';
  const busy = () => Boolean(st.sync?.busy);
  const STEP_LABEL = { thermometer: '温度计', valuation: '估值', perfect_chart: '完美图', score: '打分', selection: '选股', etf: 'ETF', ops_snapshot: '后台快照', concept: '概念', daxiao: '大霄' };
  const STEP_TOTAL = 9;
  const gaps = () => (st.doc?.days || []).filter((d) => SYNCABLE.has(d.state)).map((d) => d.date);

  const layerCell = (lab, flag, n) => `<span class="ops-cal-layer ${flag === true ? 'is-ok' : flag === false ? 'is-bad' : 'is-na'}">${esc(lab)} ${flag === true ? '✓' : flag === false ? '✗' : '—'}${flag && n > 1 ? ` <i>${n}</i>` : ''}</span>`;

  function detailHtml(day) {
    if (!day) return '<div class="ops-cal-hint">点日期查看每层数据是否齐全；点数据不完整的交易日可勾选，勾选后统一补数。</div>';
    const layers = (st.doc.layers || []).map((l) => layerCell(l.label, day.layers[l.key], day.counts[l.key])).join('');
    const hint = SYNCABLE.has(day.state) ? (day.state === 'missing' ? '四层都没有数据：这天是交易日但数据还没补' : '') : `${STATE_LABEL[day.state] || day.state}：不需要补数`;
    return `<div class="ops-cal-detail"><b>${fmtDay(day.date)}</b><span class="ops-cal-st is-${day.state}">${esc(STATE_LABEL[day.state] || day.state)}</span>${layers}${hint ? `<span class="ops-cal-hint">${esc(hint)}</span>` : ''}</div>`;
  }

  function progressText() {
    const sy = st.sync || {}, rf = sy.refresh || {};
    if (rf.active) {
      const bad = (rf.failed || []).length ? `，失败 ${(rf.failed || []).map((k) => STEP_LABEL[k] || k).join('、')}` : '';
      const finished = (rf.done || []).length + (rf.failed || []).length;
      return rf.phase === 'daxiao' ? `大霄更新中（较慢），其他页面已可查看最新结果${bad}` : `重算中：${STEP_LABEL[rf.step] || '准备'}（已完成 ${finished}/${STEP_TOTAL}）${bad}`;
    }
    return `补数进行中：${sy.current ? fmtDay(sy.current) : '准备中'}，剩余 ${Math.max(0, (sy.queue || []).length - 1)} 天，已完成 ${(sy.done || []).length}${(sy.failed || []).length ? `，失败 ${sy.failed.length}` : ''}（每天需几分钟，完成后自动刷新）`;
  }

  function toolbarHtml() {
    const n = st.picked.size, inMonth = gaps().length, b = busy();
    const sy = st.sync || {};
    const prog = b ? `<span class="ops-cal-busy">${progressText()}</span>` : '';
    return `<div class="ops-cal-bar"><button type="button" class="ops-btn subtle" data-cal-all${inMonth && !b ? '' : ' disabled'}>全选本月缺口 (${inMonth})</button>`
      + `<button type="button" class="ops-btn subtle" data-cal-clear${n && !b ? '' : ' disabled'}>清空选择</button>`
      + `<button type="button" class="ops-btn" data-cal-sync${n && !b ? '' : ' disabled'}>${b ? (st.sync?.refresh?.active ? '刷新中…' : '补数中…') : `补数所选 (${n})`}</button>`
      + `<button type="button" class="ops-btn subtle" data-cal-refresh-all${b ? ' disabled' : ''} title="不补数，只重算温度计、估值、完美图、打分、选股、ETF、后台快照、概念预处理与大霄，并刷新所有页面">全部刷新</button>${prog}</div>`;
  }

  const shortDay = (d8) => `${d8.slice(4, 6)}-${d8.slice(6)}`;
  const toggleBtn = () => `<button type="button" class="ops-btn subtle" data-cal-toggle aria-expanded="${st.open}">${st.open ? '收起 ▴' : '展开日历 ▾'}</button>`;

  function recentHtml() {
    const recent = st.doc.recent || [], bad = recent.filter((d) => SYNCABLE.has(d.state)).length;
    const chips = recent.map((d) => {
      const dots = (st.doc.layers || []).map((l) => `<i class="ops-cal-mini ${d.layers[l.key] === true ? 'is-ok' : d.layers[l.key] === false ? 'is-bad' : 'is-na'}" title="${esc(l.label)}"></i>`).join('');
      const tip = (st.doc.layers || []).map((l) => `${l.label}${d.layers[l.key] === true ? '✓' : d.layers[l.key] === false ? '✗' : '—'}`).join(' ');
      return `<button type="button" class="ops-cal-chip is-${d.state}${st.picked.has(d.date) ? ' is-picked' : ''}" data-cal-recent="${d.date}" title="${esc(tip)}"><b>${shortDay(d.date)}</b><span>${esc(STATE_LABEL[d.state] || d.state)}</span><span class="ops-cal-minis">${dots}</span></button>`;
    }).join('');
    return `<div class="ops-cal-recent">${chips || '<span class="ops-cal-hint">暂无交易日数据</span>'}</div>`
      + `<div class="ops-cal-hint">${bad ? `最近 ${recent.length} 个交易日有 ${bad} 天数据不完整，点日期展开并选择补数` : `最近 ${recent.length} 个交易日数据完整`}</div>`
      + (busy() ? `<div class="ops-cal-busy">${progressText()}</div>` : '')
      + `<div class="ops-cal-bar"><button type="button" class="ops-btn subtle" data-cal-refresh-all${busy() ? ' disabled' : ''} title="不补数，只重算温度计、估值、完美图、打分、选股、ETF、后台快照、概念预处理与大霄，并刷新所有页面">全部刷新</button></div>`;
  }

  function render() {
    if (isDead()) return;
    const doc = st.doc;
    if (!doc) { host.innerHTML = `<div class="ops-sec-t"><b>数据完整度日历</b></div><div class="ops-cal-hint">${esc(st.error || '加载中…')}</div>`; return; }
    if (!st.open) { host.innerHTML = `<div class="ops-sec-t"><b>数据完整度日历 · 最近 ${(doc.recent || []).length} 个交易日</b>${toggleBtn()}</div>${recentHtml()}`; return; }
    const byDate = Object.fromEntries(doc.days.map((d) => [d.date, d]));
    const queued = new Set(st.sync?.queue || []);
    const cells = [...Array(doc.days[0].weekday).fill('<span class="ops-cal-cell is-blank"></span>'), ...doc.days.map((d) => {
      const cls = ['ops-cal-cell', `is-${d.state}`, st.focus === d.date && 'is-sel', st.picked.has(d.date) && 'is-picked', busy() && st.sync.current === d.date && 'is-syncing', busy() && queued.has(d.date) && 'is-queued'].filter(Boolean).join(' ');
      return `<button type="button" class="${cls}" data-cal-day="${d.date}" title="${esc(STATE_LABEL[d.state] || d.state)}">${Number(d.date.slice(6))}${st.picked.has(d.date) ? '<i class="ops-cal-tick">✓</i>' : ''}</button>`;
    })].join('');
    const legend = ['complete', 'partial', 'missing', 'rest', 'pending'].map((s) => `<span class="ops-cal-lg"><i class="ops-cal-dot is-${s}"></i>${STATE_LABEL[s]}</span>`).join('');
    host.innerHTML = `<div class="ops-sec-t"><b>数据完整度日历</b><span class="ops-cal-nav">${toggleBtn()}<button type="button" class="ops-btn subtle" data-cal-month="-1">‹</button><span class="ops-cal-month">${esc(st.month)}</span><button type="button" class="ops-btn subtle" data-cal-month="1">›</button></span></div>
      <div class="ops-cal-legend">${legend}</div>
      <div class="ops-cal-grid">${WEEK.map((w) => `<span class="ops-cal-wd">${w}</span>`).join('')}${cells}</div>
      ${toolbarHtml()}
      <div>${detailHtml(byDate[st.focus])}</div>`;
  }

  async function load(month) {
    if (isDead()) return;
    const was = busy();
    try {
      const doc = await api.get('/api/ops/data_calendar' + (month ? `?month=${encodeURIComponent(month)}` : ''));
      if (isDead()) return;
      st.doc = doc; st.month = doc.month; st.sync = doc.sync || {}; st.error = '';
      if ((st.sync.queue || []).length || st.sync.current) st.sawSync = true;
      if (st.sync.refresh?.active) st.sawRefresh = true;
      if (was && !busy()) {
        const { done = [], failed = [] } = doc.sync || {};
        const sawSync = st.sawSync, sawRefresh = st.sawRefresh;
        st.sawSync = false; st.sawRefresh = false;
        // 补完的日期从勾选里去掉；失败的保留，方便直接重试
        if (sawSync) done.forEach((d) => st.picked.delete(d));
        const bad = (doc.sync?.refresh?.failed || []).map((k) => STEP_LABEL[k] || k);
        if (bad.length) onMsg?.(`重算有失败：${bad.join('、')}，可点「全部刷新」重试`, 'err');
        if (sawSync) onMsg?.(failed.length ? `补数结束：成功 ${done.length} 天，失败 ${failed.length} 天（${failed.map(fmtDay).join('、')}），失败日期仍保持勾选` : `补数结束：已补 ${done.length} 天，日历已刷新`, failed.length ? 'err' : 'ok');
        else if (sawRefresh && !bad.length) onMsg?.('全部刷新结束，各页已可查看最新结果', 'ok');
      }
    } catch (e) {
      if (isDead()) return;
      st.error = '读取失败：' + (e?.message || e);
    }
    render();
    schedulePoll();
  }

  function schedulePoll() {
    clearTimeout(st.poll); st.poll = null;
    if (busy() && !isDead()) st.poll = setTimeout(() => load(st.month).catch(() => {}), 5000);
  }

  async function sync() {
    const dates = [...st.picked].sort();
    if (!dates.length || busy() || isDead()) return;
    if (!confirm(`确认补数 ${dates.length} 个交易日？\n${dates.map(fmtDay).join('、')}\n将依次拉取行情、快讯并重算 AMV / 恐慌广度（只写本地数据，可重复执行）。`)) return;
    st.sync = { busy: true, current: dates[0], queue: dates, done: [], failed: [] }; st.sawSync = true; render();
    try {
      await api.post('/api/ops/data_sync', { dates });
      onMsg?.(`已开始补数 ${dates.length} 天，完成后日历自动刷新`, 'ok');
    } catch (e) {
      st.sync = {}; onMsg?.('补数未启动：' + (e?.message || e), 'err');
    }
    await load(st.month);
  }

  async function refreshAll() {
    if (busy() || isDead()) return;
    st.sync = { ...(st.sync || {}), busy: true, refresh: { active: true, phase: 'refresh', step: '', done: [], failed: [] } }; st.sawRefresh = true; render();
    try {
      await api.post('/api/ops/refresh_all', {});
      onMsg?.('已开始全部刷新：依次重算各页数据，大霄最后', 'ok');
    } catch (e) {
      st.sawRefresh = false; st.sync = { ...(st.sync || {}), busy: false, refresh: { active: false } };
      onMsg?.('刷新未启动：' + (e?.message || e), 'err');
    }
    await load(st.month);
  }

  host.addEventListener('click', (ev) => {
    const hit = (s) => ev.target?.closest?.(s);
    let el;
    if ((el = hit('[data-cal-day]'))) {
      const d = el.getAttribute('data-cal-day'), cell = st.doc?.days.find((x) => x.date === d);
      st.focus = d;
      if (cell && SYNCABLE.has(cell.state) && !busy()) st.picked.has(d) ? st.picked.delete(d) : st.picked.add(d);
      return void render();
    }
    if (hit('[data-cal-toggle]')) { st.open = !st.open; return void render(); }
    if ((el = hit('[data-cal-recent]'))) {
      const d = el.getAttribute('data-cal-recent'), cell = (st.doc?.recent || []).find((x) => x.date === d);
      st.open = true; st.focus = d;
      if (cell && SYNCABLE.has(cell.state) && !busy()) st.picked.add(d);
      return void load(`${d.slice(0, 4)}-${d.slice(4, 6)}`).catch(() => {});
    }
    if ((el = hit('[data-cal-month]'))) return void load(shiftMonth(st.month, Number(el.getAttribute('data-cal-month')))).catch(() => {});
    if (hit('[data-cal-all]')) { gaps().forEach((d) => st.picked.add(d)); return void render(); }
    if (hit('[data-cal-clear]')) { st.picked.clear(); return void render(); }
    if (hit('[data-cal-sync]')) sync().catch(() => {});
    if (hit('[data-cal-refresh-all]')) refreshAll().catch(() => {});
  });

  render();
  return { load: () => load(st.month), destroy() { clearTimeout(st.poll); host.textContent = ''; } };
}
