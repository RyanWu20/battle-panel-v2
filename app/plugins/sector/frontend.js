// sector 卡片：板块轮动（状态、取数与编排 · v2.1 全量排行工作台升级）
import { createCompute } from './frontend/compute.js';
import { el, nextSort, HM_CSS } from './frontend/board.js';
import { openDetail } from './frontend/detail.js';
import { ensurePerfectChart } from './frontend/detail_render.js';
import { injectCardCss } from './frontend/legacy.css.js';
import { ensureMlCss } from './frontend/mainline_view.js';
import { ensureSectorV2Css } from './frontend/sector_v2_css.js';
import { ensureRankingCss } from './frontend/ranking_css.js';
import { ensureSectorV3Css, resolveV3Info } from './frontend/sector_v3_cells.js';
import { MIG_LEVELS } from './frontend/migration_view.js';
import {
  buildCardDom, paintControls, paintStFilter, syncSliders, renderDir,
  onSearch, renderMain, tipEnsure, tipShow, tipHide,
} from './frontend/board_ui.js';

export function openDetailStandalone(o) {
  injectCardCss(document); ensureMlCss(document); ensureRankingCss(document); ensureSectorV3Css(document);
  return openDetail(o);
}

const LEVEL_IDS = ['L2', 'L3', 'CONCEPT'];
const LEVEL_SHORT = { L2: '二级', L3: '三级', CONCEPT: '概念' };
const PERIODS = [1, 3, 5, 10, 20];
const RECENT_DAYS = 80;
const FLOW_CACHE_TTL_MS = 60000, RR_CACHE_TTL_MS = 300000;
const SORT_KEYS = new Set(['rank', 'score', 'weight', 'amv_pct', 'real_pct', 'main', 's_dual', 'ex_top1']);
const VIEWS = [{ v: 'mainline', t: '主线雷达' }, { v: 'migration', t: '分位迁移' }, { v: 'table', t: '全量排行' }];
const normView = (v) => ((v === 'quad' || v === 'grid' || v === 'migration') ? 'migration' : (v === 'table' ? 'table' : 'mainline'));
const normBoardName = (s) => String(s || '').replace(/[\s\u3000]+/g, '').replace(/\uff08/g, '(').replace(/\uff09/g, ')').replace(/[\u2160-\u216b]+$/, '');
const isSimReplay = () => !!(typeof window !== 'undefined' && window.__v2SimShell?.isReplay?.());

const card = {
  id: 'sector.board', title: '板块', slot: 'main', order: 10,

  async mount(host, ctx) {
    Object.assign(this, {
      host, ctx, destroyed: false, level: 'L2', sortKey: 'd', sortDir: -1, winN: 3, vizTopQ: 10,
      dayA: null, dayB: null, drillL1: null, search: '', flowMap: {}, flowMeta: null,
      mainline: null, _mlAt: 0, mlFilter: 'active', mlScope: 'ALL', mlSort: 'score', mlQuery: '',
      advOpen: false, catalog: null, rankRecent: null, C: null, _seq: 0,
      migLevel: MIG_LEVELS[0], migEngine: 'amv', migStateFilter: 'all', migBucket: null, migPage: 0,
      tableLayout: 'split', rkQuery: '', rkPage: 0, rkShowAll: false, l1FoldOpen: false, _rkSelCode: '',
      valOpen: false, valHorizon: 3, valLevel: 'IND',
    });
    this.view = 'mainline';
    if (isSimReplay()) this.view = 'table';
    const rawArgView = ctx?.card?.args?.view ? String(ctx.card.args.view) : '';
    if (rawArgView) this.view = normView(rawArgView);
    injectCardCss(document); ensureMlCss(document); ensureSectorV2Css(document); ensureRankingCss(document); ensureSectorV3Css(document);
    if (!document.getElementById('sector-hm-css')) document.head.appendChild(el('style', { id: 'sector-hm-css' }, HM_CSS));
    this._build();
    this._onThemeChange = () => { if (!this.destroyed && (this.view === 'migration' || this.view === 'quad')) this._render(); };
    document.addEventListener('panel:theme-change', this._onThemeChange);
    await this._loadAll();
    const argInd = ctx?.card?.args?.industry ? String(ctx.card.args.industry) : '';
    if (argInd) await this._focusIndustry(argInd);
  },

  async unmount() {
    this.destroyed = true;
    if (this._onThemeChange) { document.removeEventListener('panel:theme-change', this._onThemeChange); this._onThemeChange = null; }
    this._tipHide(); this._focusLine?.remove(); this._tipEl?.remove();
    Object.assign(this, {
      _focusLine: null, _tipEl: null, host: null, ctx: null, C: null, catalog: null, rankRecent: null,
      flowMap: {}, flowMeta: null, mainline: null, _mlAt: 0, _rrCache: null, _flowCache: null,
      _migCache: null, _migDoc: null, _valCache: null, _ispCache: null, _ispInflight: null, _simBusy: false, _simPending: null,
    });
  },
  _clearCaches(all) {
    this._cacheEpoch = (this._cacheEpoch || 0) + 1;
    this._flowCache?.clear(); this._migCache?.clear(); this._migDoc = null;
    if (!all) return;
    this.mainline = this.flowMeta = null; this._mlAt = 0;
    this._rrCache?.clear(); this._valCache?.clear(); this._ispCache?.clear(); this._ispInflight?.clear();
  },
  async refresh() { this._clearCaches(true); await this._loadAll(); },

  async onSimClockChange(ev) {
    if (this.destroyed) return;
    if ((!!(ev?.session && !ev.prev) || (isSimReplay() && ev?.dateChanged && !this.mainline)) && this.view === 'mainline') { this.view = 'table'; this._paintControls(); }
    const next = { dateChanged: !!ev?.dateChanged, revealChanged: !!ev?.revealChanged };
    if (this._simBusy) { this._simPending = { dateChanged: !!(this._simPending?.dateChanged || next.dateChanged), revealChanged: !!(this._simPending?.revealChanged || next.revealChanged) }; return; }
    this._simBusy = true;
    try {
      for (let cur = next; cur && !this.destroyed; cur = this._simPending, this._simPending = null) {
        if (cur.dateChanged || cur.revealChanged || !this.rankRecent) { this._clearCaches(true); this.dayA = this.dayB = null; await this._loadAll({ silent: true }); }
        else { this._clearCaches(false); await this._recompute({ reloadFlow: true }); }
      }
    } finally { this._simBusy = false; }
  },

  async _focusIndustry(name) {
    if (this.destroyed || !name) return;
    const want = normBoardName(name), cat = this.catalog || {};
    const hit = [].concat(cat.l2 || [], cat.l3 || [], cat.concept || []).find((m) => m && normBoardName(m.name) === want) || null;
    if (!hit) {
      const idxHit = (cat.index || []).find((m) => m && normBoardName(m.name) === want);
      if (idxHit) {
        const msg = '宽基指数 AMV 已迁入『盘中 → 指数全景（AMV迁移）』';
        try { if (typeof document !== 'undefined' && typeof CustomEvent === 'function') document.dispatchEvent(new CustomEvent('panel:toast', { detail: { text: msg, level: 'info' } })); } catch { /* ignore */ }
        return this._focusNote(msg);
      }
      return this._focusNote(`未找到同名板块「${name}」（估值池行业名与板块目录口径不同，未定位）`);
    }
    const lv = String(hit.level || '').toUpperCase(), needLevel = LEVEL_IDS.includes(lv) && lv !== this.level;
    const nextDrill = (hit.level === 'L2' || hit.level === 'L3') ? (hit.l1 || null) : null, needView = this.view !== 'table';
    if (needView) this.view = 'table';
    if (nextDrill) this.l1FoldOpen = true;
    if (this.tableLayout === 'full') { this._rkSelCode = hit.code; this.rkShowAll = true; }
    if (needLevel || nextDrill !== this.drillL1 || needView) {
      if (needLevel) this.level = lv;
      this.drillL1 = nextDrill; this._paintControls(); await this._loadAll();
    } else this._render();
    if (this.destroyed) return;
    const row = this.body?.querySelector(`li.row[data-code="${hit.code}"], tr.rk-row[data-code="${hit.code}"]`);
    if (!row) {
      if (this.searchInput) { this.searchInput.value = hit.name; this._onSearch(); }
      return this._focusNote(`板块「${hit.name}」不在前/后 10% 榜单内${needLevel ? `（已切到${LEVEL_SHORT[lv] || lv}层）` : ''}，已在搜索框里列出，点结果可打开详情`);
    }
    try { row.scrollIntoView({ block: 'center' }); } catch { /* ignore */ }
    row.style.boxShadow = 'inset 0 0 0 2px var(--accent)';
    setTimeout(() => { try { row.style.boxShadow = ''; } catch { /* unmounted */ } }, 2400);
    this._focusNote(`已定位到板块「${hit.name}」`);
  },

  _focusNote(text) {
    if (!this.root) return;
    if (!this._focusLine) {
      this._focusLine = el('div', { style: 'font-size:0.75rem;color:var(--dim);padding:0 0 6px' });
      const anchor = this.controls?.parentNode ? this.controls : null;
      if (anchor) anchor.parentNode.insertBefore(this._focusLine, anchor.nextSibling);
      else this.root.insertBefore(this._focusLine, this.root.firstChild);
    }
    this._focusLine.textContent = text;
  },

  _build() { buildCardDom(this); },
  _paintControls() { paintControls(this, { LEVEL_IDS, LEVEL_SHORT, PERIODS, VIEWS }); },
  _catKey(level) { return { L2: 'l2', L3: 'l3', CONCEPT: 'concept' }[level || this.level] || null; },
  _hasL1() { return LEVEL_IDS.includes(this.level); },
  _paintStFilter() { paintStFilter(this); },
  async _api(path) { return this.ctx.api.get(path); },

  async _loadAll(opts) {
    const seq = ++this._seq, reqLevel = this.level, epoch = this._cacheEpoch || 0;
    let loadTimer = null;
    if (!opts?.silent) {
      this.status.hidden = false; this.status.textContent = '加载中…'; this.status.style.color = '';
      loadTimer = setTimeout(() => { if (!this.destroyed && seq === this._seq && this.body) this.body.classList.add('is-loading'); }, 150);
    }
    try {
      const mlP = (!this.mainline || (Date.now() - (this._mlAt || 0)) >= FLOW_CACHE_TTL_MS)
        ? this._api('/mainline').then((d) => { if (!this.destroyed && (this._cacheEpoch || 0) === epoch) { this.mainline = d; this._mlAt = Date.now(); } }).catch(() => { if (!this.destroyed && (this._cacheEpoch || 0) === epoch && !this.mainline) this.mainline = null; })
        : Promise.resolve();
      const pcP = ensurePerfectChart(this.ctx.api);
      if (!this.catalog) { const cat = await this._api('/catalog'); if (!this.destroyed) this.catalog = cat; }
      await Promise.all([mlP, pcP]);
      if (!this._rrCache) this._rrCache = new Map();
      const rrHit = this._rrCache.get(reqLevel);
      let rr = (rrHit && (Date.now() - rrHit.ts) < RR_CACHE_TTL_MS) ? rrHit.data : null, fetchedFreshRr = false;
      if (!rr) {
        rr = await this._api('/rank_recent?level=' + encodeURIComponent(reqLevel) + '&days=' + RECENT_DAYS);
        if (!rr?.dates?.length) {
          if (!this.destroyed && seq === this._seq) { this.status.hidden = false; this.status.textContent = '该层级暂无排行数据'; this.body.textContent = ''; }
          return;
        }
        fetchedFreshRr = true;
      }
      if (this.destroyed || seq !== this._seq || (this._cacheEpoch || 0) !== epoch || this.level !== reqLevel) return;
      if (fetchedFreshRr) this._rrCache.set(reqLevel, { data: rr, ts: Date.now() });
      this.rankRecent = rr;
      const last = rr.dates.length - 1;
      if (this.dayB == null || this.dayB > last) this.dayB = last;
      if (this.dayA == null || this.dayA > this.dayB) this.dayA = Math.max(0, this.dayB - this.winN);
      await this._loadFlow(seq, reqLevel, epoch);
      if (this.destroyed || seq !== this._seq || (this._cacheEpoch || 0) !== epoch || this.level !== reqLevel) return;
      this._setStatus(); this._syncSliders(); this._renderDir(); this._paintStFilter(); this._render();
    } catch (err) {
      if (this.destroyed || seq !== this._seq) return;
      this.status.hidden = false; this.status.textContent = '加载失败：' + (err?.message || err); this.status.style.color = 'var(--danger-ink)';
    } finally {
      if (loadTimer) clearTimeout(loadTimer);
      if (!this.destroyed && seq === this._seq && this.body) this.body.classList.remove('is-loading');
    }
  },

  async _loadFlow(seq, reqLevel, reqEpoch) {
    const lv = reqLevel || this.level, epoch = reqEpoch != null ? reqEpoch : (this._cacheEpoch || 0), date = this.rankRecent.dates[this.dayB];
    const period = this._effectiveWin();
    const key = `${lv}|${period}|${date || ''}`;
    if (!this._flowCache) this._flowCache = new Map();
    const hit = this._flowCache.get(key);
    if (hit && (Date.now() - hit.ts) < FLOW_CACHE_TTL_MS) { this.flowMap = hit.map; this.flowMeta = hit.meta; return; }
    const q = '/board_flow?period=' + period + '&level=' + encodeURIComponent(lv) + (date ? '&date=' + encodeURIComponent(date) : '');
    const qMig = '/migration_panel?level=' + encodeURIComponent(lv) + '&win=' + Math.max(2, Math.min(20, period)) + (date ? '&date=' + encodeURIComponent(date) : '');
    const [d, migDoc] = await Promise.all([
      this._api(q).catch(() => null),
      this._api(qMig).catch(() => null),
    ]);
    if (this.destroyed || (seq != null && seq !== this._seq) || (this._cacheEpoch || 0) !== epoch || this.level !== lv) return;
    this._flowDegraded = !d || !!d.error || !migDoc || !!migDoc.error;
    const migMap = {};
    if (Array.isArray(migDoc?.rows)) {
      for (const mr of migDoc.rows) if (mr?.code) migMap[mr.code] = mr;
    }
    const map = {};
    if (d && !d.error) {
      const fc = d.flow_calc || {}, fm = d.flow_main || {}, md = d.main_days || {}, rp = d.real_pct || {}, ap = d.amv_pct || {}, dv = d.diverge || {}, bl = d.bull || {}, st = d.st || {};
      const ex1 = d.flow_ex_top1_yi || {}, ex3 = d.flow_ex_top1_3d_yi || {}, br = d.inflow_breadth_pct || {}, fsrc = d.flow_source_map || {}, trap = d.is_single_leader_trap || {}, t1s = d.top1_share_pct || {};
      for (const k of new Set([...Object.keys(fc), ...Object.keys(bl), ...Object.keys(rp), ...Object.keys(st), ...Object.keys(migMap)])) {
        const bfV3 = (ex1[k] != null || fsrc[k]) ? {
          ex_top1_yi: ex1[k], ex_top1_3d_yi: ex3[k], inflow_breadth_pct: br[k],
          flow_source: fsrc[k], single_leader_trap: trap[k], is_single_leader_trap: trap[k], top1_share_pct: t1s[k],
        } : null;
        const v3 = resolveV3Info(migMap[k], bfV3);
        map[k] = { net: fc[k], main: fm[k], main_days: md[k], real_pct: rp[k], amv_pct: ap[k], diverge: dv[k], bull: bl[k], st: st[k], v3: Object.keys(v3).length ? v3 : null };
      }
    }
    const flowMeta = (d && !d.error && d.real_pct_live) ? { live: true, date: d.real_pct_date || '', phase: d.live_phase || '', asof: d.real_pct_asof || '' } : null;
    this.flowMap = map; this.flowMeta = flowMeta;
    if (map && Object.keys(map).length) { if (this._flowCache.size > 80) this._flowCache.clear(); this._flowCache.set(key, { map, meta: flowMeta, ts: Date.now() }); }
  },

  _effectiveWin() { return Math.max(1, this.dayB - this.dayA); },

  _setStatus() {
    const bits = [this.rankRecent.dates[this.dayB] || '—', `周期 ${this._effectiveWin()} 天`, `${this._poolSize()} 个板块`];
    if (this.drillL1) bits.push('已筛 ' + this.drillL1);
    if (this.flowMeta?.live) bits.push(`涨跌${this.flowMeta.phase === 'post_close_transition' ? '收盘实时' : '实时'}${this.flowMeta.date ? ' ' + this.flowMeta.date : ''}`);
    if (this._flowDegraded) bits.push('部分资金流暂缺');
    const msg = bits.join(' · ');
    this.status.textContent = msg; this.status.hidden = true;
    if (this.metaInline) { this.metaInline.textContent = msg; this.metaInline.hidden = this.view === 'mainline'; }
  },

  _poolSize() {
    if (!this.rankRecent?.codes) return 0;
    const key = this.level === 'CONCEPT' ? 'concept' : this.level.toLowerCase();
    const byCode = new Map((this.catalog?.[key] || []).map((m) => [m.code, m]));
    return this.rankRecent.codes.filter((c) => { const m = byCode.get(c); return !(m?.exclude) && !(this.drillL1 && m && m.l1 !== this.drillL1); }).length;
  },

  _syncSliders() { syncSliders(this); },
  _renderDir() { renderDir(this); },
  _setWindow(n) { this.winN = n; this.dayA = Math.max(0, this.dayB - n); this.rkPage = 0; this._paintControls(); this._syncSliders(); this._recompute({ reloadFlow: true }); },
  _onRange(which) {
    if (which === 'A') this.dayA = Math.min(Number(this.rangeA.value), this.dayB); else this.dayB = Math.max(Number(this.rangeB.value), this.dayA);
    this.winN = this._effectiveWin(); this.rkPage = 0; this._paintControls(); this._syncSliders(); this._recompute({ reloadFlow: true });
  },
  _stepDay(delta) {
    if (!this.rankRecent) return;
    const nb = Math.min(this.rankRecent.dates.length - 1, Math.max(0, this.dayB + delta));
    if (nb === this.dayB) return;
    this.dayB = nb; this.dayA = Math.max(0, nb - this.winN); this.rkPage = 0; this._syncSliders(); this._recompute({ reloadFlow: true });
  },
  _jumpEdge(toLast) {
    if (!this.rankRecent) return;
    this.dayB = toLast ? this.rankRecent.dates.length - 1 : 0; this.dayA = Math.max(0, this.dayB - this.winN);
    this.rkPage = 0; this._syncSliders(); this._recompute({ reloadFlow: true });
  },
  _onSearch() { onSearch(this); },
  _onSort(key) { const n = nextSort(this.sortKey, this.sortDir, key); this.sortKey = n.key; this.sortDir = n.dir; this.rkPage = 0; this._render(); },

  async _recompute(opts) {
    if (opts?.reloadFlow) { const seq = ++this._seq; await this._loadFlow(seq); if (this.destroyed || seq !== this._seq) return; }
    this._setStatus(); this._render();
  },

  _buildCompute() {
    return (this.C = createCompute({
      catalog: this.catalog, rankRecent: this.rankRecent, level: this.level, sortKey: SORT_KEYS.has(this.sortKey) ? this.sortKey : 'd',
      winN: this._effectiveWin(), drillL1: this.drillL1, flowMap: this.flowMap, divMap: this.flowMap, dayB: this.dayB,
    }));
  },

  _render() { renderMain(this); },
  _tip(fresh) { return tipEnsure(this, fresh); },
  _tipShow(p, ev, m, h) { tipShow(this, p, ev, m, h); },
  _tipHide() { tipHide(this); },

  _openDetail(code, name, level) {
    if (!code) return;
    this._tipHide();
    openDetail({
      api: this.ctx.api, code, name, level: level || this.level, winN: this._effectiveWin(),
      date: this.rankRecent ? this.rankRecent.dates[this.dayB] : null,
      onPeriod: (n) => this._setWindow(n), tipShow: (t, ev, m, h) => this._tipShow(t, ev, m, h), tipHide: () => this._tipHide(),
    });
  },
};

export default { cards: [card] };
