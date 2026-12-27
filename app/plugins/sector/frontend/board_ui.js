// sector 卡片 · 工具条、三模导航、全量排行双榜/宽表工作台、五维快筛带、一级大类目录折叠与主舞台编排
import { el, seg, buildPanel, renderDirectory, esc, SORT_TITLE_CN, passRkFilter, passRkQuery } from './board.js';
import { LEVEL_NAME } from './compute.js';
import { renderMainlineView } from './mainline_view.js';
import { renderMigrationView } from './migration_view.js';
import { renderRankingWorkbench } from './ranking_view.js';
import { ensureSectorV2Css } from './sector_v2_css.js';
import { ensureRankingCss } from './ranking_css.js';
import { createValidityTriggerBtn, mountValidityDrawerIfOpen, syncValidityTriggerBtn } from './validity_drawer.js';
import { ensureConceptMap, syncConceptCatalog, conceptMatchesFor } from './detail_render.js';

const FOOT_HTML = '<b>口径</b>：板块 = 同花顺 THS 行业（二级 / 三级）+ 概念；活跃市值涨跌幅 = 0AMV 引擎（<b>不复权</b>）环比；真实涨跌幅 = THS 板块指数 `board_flow.pct` 序列（<b>沪深全A 例外</b>：走通达信 <b>880008 全A等权</b>日线）。<b>权重</b> = 板块活跃市值 ÷ 大盘活跃市值；<b>权重变化</b> 单位 <b>pp</b>（百分点）；<b>在榜</b> = 近 30 交易日进入同侧榜（前 / 后 10%）天数。<br><b>0–100 同层分位跃迁</b>：二级行业、三级行业、概念层<b>分层独立计算</b> 0–100 横截面强度百分位（消除概念与行业规模量纲混排失真）；横轴为前两日平均分位，纵轴为所选日分位，<b>45° 对角线左上方</b>（前 &lt; 75 → 今 ≥ 75）为<b>新晋突围区</b>，<b>右下方</b>（前 ≥ 75 → 今 &lt; 50）为<b>高位退潮区</b>，外圈琥珀金环代表<b>0AMV 量价潜伏</b>（分位 ≥ 75 但当日涨幅温和尚未高潮）。<br><b>4×4 档位迁移矩阵</b>：按 ≤25 / 25–50 / 50–75 / ≥75 切分前档（行）× 今档（列）；<b>对角线上方</b>为升档加速格（暖红渐染），<b>对角线下方</b>为降档退潮格（青绿渐染），<b>对角线</b>为维持格；点击任意格子可双向联动筛选散点图与明细表（再点同一格取消）。<br><b>近 60 日效度抽屉与概念消歧</b>：右上角「近60日效度」严格基于成分稳定的二/三级行业与 `board_flow.pct` 因果累乘做零穿越统计（未满前向窗口样本自动剔除，防后视偏差）；如需查看题材催化演进与<b>上游→中游→下游产业链映射</b>，请点行内「图谱 ›」直达「题材图谱 · 产业链追踪」。';
const LV_TAG = { L1: '一级', L2: '二级', L3: '三级', CONCEPT: '概念' };
const GROUP_ORDER = ['题材', '风格', '政策区域', '自建'];
const TABLE_MODES = [{ v: 'split', t: '前/后10%双榜对照' }, { v: 'full', t: '全量宽表工作台' }];

export function buildCardDom(c) {
  const doc = typeof document !== 'undefined' ? document : null;
  ensureSectorV2Css(doc); ensureRankingCss(doc);
  const root = (c.root = el('div', { class: 'sector-card' }));
  c.controls = el('div', { class: 'controls' });
  const row1 = el('div', { class: 'ctrl-row sec-topbar' }), topL = el('div', { class: 'sec-top-l' });
  topL.append((c.viewSeg = el('span')), (c.levelSeg = el('span')));
  c.boardCtrls = el('div', { class: 'sec-board-ctrls' }); c.searchBox = el('div', { class: 'searchbox' });
  c.searchInput = el('input', { type: 'search', placeholder: '搜索板块 / 概念…', 'aria-label': '搜索板块或概念', autocomplete: 'off', oninput: () => c._onSearch(), onfocus: () => c._onSearch(), onblur: () => setTimeout(() => { if (c.searchDrop) c.searchDrop.hidden = true; }, 140) });
  c.searchBox.append(c.searchInput, (c.searchDrop = el('div', { class: 'search-drop', hidden: '' })));
  c.advOpen = false;
  c.boardCtrls.append(
    c.searchBox, (c.periodSeg = el('span')),
    (c.btnPrev = el('button', { type: 'button', class: 'step', 'aria-label': '前一交易日', title: '前一交易日', onclick: () => c._stepDay(-1) }, '◀')),
    (c.dateAEl = el('span', { class: 'rr-date' }, '—')), (c.dateArrow = el('span', { class: 'rr-arrow' }, '→')), (c.dateBEl = el('span', { class: 'rr-date cur' }, '—')),
    (c.btnNext = el('button', { type: 'button', class: 'step', 'aria-label': '后一交易日', title: '后一交易日', onclick: () => c._stepDay(1) }, '▶')),
    (c.btnAdv = el('button', { type: 'button', class: 'sec-qbtn', title: '展开或收起双滑块日期区间微调', onclick: () => { c.advOpen = !c.advOpen; if (c.adv) c.adv.hidden = !c.advOpen; c.btnAdv.classList.toggle('on', c.advOpen); } }, '微调')),
  );
  const topR = el('div', { class: 'sec-top-r' });
  c.valBtn = createValidityTriggerBtn(c);
  topR.append((c.metaInline = el('span', { class: 'sec-meta-inline', hidden: '' }, '')), (c.topRegimeBtn = el('button', { type: 'button', class: 'sec-regime-pill', hidden: '', title: '点击进入 0AMV 主线雷达查看主升/回调与右侧解剖舱', onclick: () => { c.view = 'mainline'; c._paintControls(); c._render(); } })), c.valBtn);
  row1.append(topL, c.boardCtrls, topR);

  c.adv = el('div', { class: 'advbox', hidden: '' });
  const advRow = el('div', { class: 'adv-body' }), dual = el('div', { class: 'dual' });
  dual.append((c.dualTrack = el('div', { class: 'track' })), (c.dualFill = el('div', { class: 'fill' })), (c.dualGrab = el('div', { class: 'grab', role: 'slider', tabindex: '0' })), (c.rangeA = el('input', { type: 'range', 'aria-label': '基准日（区间起点）', oninput: () => c._onRange('A') })), (c.rangeB = el('input', { type: 'range', 'aria-label': '当前日（区间终点）', oninput: () => c._onRange('B') })));
  advRow.append((c.btnFirst = el('button', { type: 'button', class: 'step', title: '最早交易日', onclick: () => c._jumpEdge(false) }, '⏮')), dual, (c.btnLast = el('button', { type: 'button', class: 'step', title: '最新交易日', onclick: () => c._jumpEdge(true) }, '⏭')));
  c.adv.append(advRow); c.controls.append(row1, c.adv);

  if (!c.mlTableFilter) c.mlTableFilter = 'all';
  if (!c.tableLayout) c.tableLayout = 'split';
  if (c.rkQuery == null) c.rkQuery = '';
  const tbRow = el('div', { class: 'rk-toolbar' }), filterWrap = el('div', { class: 'rk-filter-wrap' });
  c.stSeg = el('span', { class: 'st-seg rk-tb-l' }); c.rkTbRight = el('div', { class: 'rk-tb-r' });
  c.rkSearchInput = el('input', { type: 'search', class: 'rk-filter-inp', 'data-rk-search': '1', autocomplete: 'off', placeholder: '筛选本榜板块 / 大类…', 'aria-label': '筛选本榜板块或一级大类', value: c.rkQuery, oninput: () => { c.rkQuery = c.rkSearchInput.value; c.rkPage = 0; if (c.rkClearBtn) c.rkClearBtn.hidden = !c.rkQuery; c._render(); } });
  c.rkClearBtn = el('button', { type: 'button', class: 'rk-filter-clr', hidden: c.rkQuery ? null : '', title: '清空本表关键词过滤', onclick: () => { c.rkQuery = ''; c.rkSearchInput.value = ''; c.rkClearBtn.hidden = true; c.rkPage = 0; c._render(); c.rkSearchInput.focus(); } }, '×');
  filterWrap.append(c.rkSearchInput, c.rkClearBtn);
  c.l1FoldBtn = el('button', { type: 'button', class: 'sec-qbtn', 'data-rk-l1-toggle': '1', hidden: '', onclick: () => { c.l1FoldOpen = !c.l1FoldOpen; c._renderDir?.(); syncTopAux(c); } }, '大类目录 ▾');
  c.rkTbRight.append(filterWrap, c.l1FoldBtn); tbRow.append(c.stSeg, c.rkTbRight);

  c.l1Box = el('div', { class: 'l1box rk-l1-fold', hidden: '' });
  const l1Body = el('div', { class: 'l1-body' }); l1Body.append((c.l1Dir = el('div', { class: 'dir' }))); c.l1Box.append(l1Body);
  c.subBar = el('div', { class: 'sec-subbar', hidden: '' }); c.subBar.append(tbRow, c.l1Box);
  c.status = el('div', { class: 'meta' }, '加载中…'); c.body = el('div', { class: 'sec-stage' });
  c.note = el('div', { class: 'foot', html: FOOT_HTML }); c.noteFold = el('details', { class: 'sec-foot-fold' });
  c.noteFold.append(el('summary', null, '口径、0–100 分位跃迁与 4×4 迁移矩阵说明'), c.note);
  root.append(c.controls, c.subBar, c.status, c.body, c.noteFold); c.host.append(root); c._paintControls();
}

function l1ListOf(c) {
  const isConcept = c.level === 'CONCEPT', counts = {};
  for (const m of (c.catalog?.[c._catKey?.()] || [])) if (m?.l1 && !m.exclude) counts[m.l1] = (counts[m.l1] || 0) + 1;
  const l1s = Object.keys(counts).sort((a, b) => (isConcept ? (GROUP_ORDER.indexOf(a) + 1 || 99) - (GROUP_ORDER.indexOf(b) + 1 || 99) : a.localeCompare(b, 'zh')));
  return { l1s, counts, isConcept };
}

const isMlAligned = (c) => {
  const ml = c.mainline, d = c.rankRecent?.dates?.[c.dayB] || '';
  return !!(ml?.available && (!d ? !ml.asof : (!!ml.asof && ml.asof === d)));
};

function syncTopAux(c) {
  const isMl = c.view === 'mainline', isMig = c.view === 'migration', isTbl = c.view === 'table';
  if (c.levelSeg) c.levelSeg.hidden = isMl || isMig;
  if (c.boardCtrls) c.boardCtrls.hidden = isMl;
  if (c.adv) c.adv.hidden = isMl || !c.advOpen;
  if (c.metaInline) c.metaInline.hidden = isMl || isMig || !c.metaInline.textContent;
  if (c.rkTbRight) c.rkTbRight.hidden = !isTbl;
  if (c.l1Box) c.l1Box.hidden = !(isTbl && c._hasL1?.() && l1ListOf(c).l1s.length > 0) || (c.level !== 'CONCEPT' && !c.l1FoldOpen);
  syncValidityTriggerBtn(c);
  if (c.topRegimeBtn) {
    const ml = c.mainline;
    if (isMl || !ml?.available) c.topRegimeBtn.hidden = true;
    else {
      const mkt3 = ml.mkt_state3 || '', bull = mkt3 ? mkt3 === '多' : (ml.amv_regime?.state === '多'), trans = mkt3 === '转换';
      const hasThemes = ml.version === 'v3' || (Array.isArray(ml.macro_themes) && (ml.macro_themes.length > 0 || !!mkt3));
      const tail = hasThemes ? `主线${(ml.macro_themes || []).length}条` : `主升${(ml.sectors || []).filter((s) => s.badge_key === 'accel').length}`;
      c.topRegimeBtn.hidden = false;
      c.topRegimeBtn.className = 'sec-regime-pill ' + (bull ? 'bull' : (trans ? 'trans' : 'bear'));
      c.topRegimeBtn.innerHTML = `<i></i>${bull ? '大盘多头' : (trans ? '大盘转换' : '大盘空头')} · ${tail}`;
    }
  }
  if (c.subBar) c.subBar.hidden = !isTbl;
}

export function paintControls(c, { LEVEL_IDS, LEVEL_SHORT, PERIODS, VIEWS }) {
  if (c.view === 'quad' || c.view === 'grid') c.view = 'migration';
  const mountSeg = (slot, items, cur, onPick) => { slot.textContent = ''; slot.append(seg(items, cur, onPick)); };
  mountSeg(c.levelSeg, LEVEL_IDS.map((id) => ({ v: id, t: LEVEL_SHORT[id] })), c.level, (v) => { c.level = v; c.drillL1 = null; c.rkPage = 0; c._paintControls(); c._loadAll(); });
  mountSeg(c.periodSeg, PERIODS.map((n) => ({ v: n, t: n + '天' })), c.winN, (v) => c._setWindow(v));
  mountSeg(c.viewSeg, VIEWS, c.view, (v) => { c.view = (v === 'quad' || v === 'grid') ? 'migration' : v; c._paintControls(); c._render(); if (c.body) { c.body.classList.remove('is-enter'); void c.body.offsetWidth; c.body.classList.add('is-enter'); } });
  c._paintStFilter(); syncTopAux(c);
}

export function paintStFilter(c, lists, allPoolRows) {
  if (!c.stSeg) return;
  const hidden = c.view !== 'table';
  c.stSeg.hidden = hidden; c.stSeg.textContent = ''; if (hidden) return;
  if (c.rkSearchInput && (typeof document === 'undefined' || document.activeElement !== c.rkSearchInput) && c.rkSearchInput.value !== (c.rkQuery || '')) {
    c.rkSearchInput.value = c.rkQuery || '';
  }
  if (c.rkClearBtn) c.rkClearBtn.hidden = !c.rkQuery;
  c.stSeg.append(seg(TABLE_MODES, c.tableLayout || 'split', (mode) => { c.tableLayout = mode; c.rkPage = 0; c._render(); }));

  const hasMl = isMlAligned(c);
  if (!hasMl && (c.mlTableFilter === 'active' || c.mlTableFilter === 'no_broken')) c.mlTableFilter = 'all';
  const mlMap = hasMl ? (c.mainline?.by_code || {}) : {}, fmMap = c.flowMap || {};
  const rawPool = c.tableLayout === 'full' && Array.isArray(allPoolRows) ? allPoolRows : (lists ? [...(lists.topIn || []), ...(lists.topOut || [])] : []);
  const sampleRows = rawPool.filter((r) => passRkQuery(r, c.rkQuery)), hasSample = sampleRows.length > 0 || rawPool.length > 0;
  const countFor = (fk) => sampleRows.filter((r) => passRkFilter(r, fk, mlMap, fmMap, '')).length;

  const mkBtn = (label, cnt, active, onCls, tip, key) => {
    const toggle = () => { c.mlTableFilter = (key === 'all' || c.mlTableFilter === key) ? 'all' : key; c.rkPage = 0; c._render(); };
    const b = el('button', {
      type: 'button', class: 'sec-qbtn' + (active ? ' ' + onCls : ''), 'data-rk-filter': key, 'aria-pressed': String(active), title: tip,
      onclick: toggle,
      oncontextmenu: (ev) => { ev.preventDefault(); toggle(); },
    });
    b.append(document.createTextNode(label)); if (hasSample) b.append(el('span', { class: 'qn' }, String(cnt))); return b;
  };

  c.stSeg.append(mkBtn('全部', sampleRows.length, c.mlTableFilter === 'all', 'on', '显示当前层级全部有效板块', 'all'));
  if (hasMl) c.stSeg.append(mkBtn('仅主线', countFor('active'), c.mlTableFilter === 'active', 'on-ml', '只看 0AMV 主线池主升/回调/起势观察板块', 'active'));
  c.stSeg.append(
    mkBtn('双轨多头', countFor('bull_only'), c.mlTableFilter === 'bull_only', 'on-bull', 'AMV 站上 MA10 双轨确认多头板块', 'bull_only'),
    mkBtn('暗中吸筹', countFor('diverge_in'), c.mlTableFilter === 'diverge_in', 'on-div', '活跃市值涨幅 > 0 且跑赢板块真实指数涨幅 ≥ 1.2pp', 'diverge_in'),
  );
  if (hasMl) c.stSeg.append(mkBtn('剔走坏', countFor('no_broken'), c.mlTableFilter === 'no_broken', 'on-warn', '一键剔除 C 级走坏/退潮出池板块', 'no_broken'));
  if (sampleRows.some((r) => fmMap[r.code]?.v3?.s_dual != null || fmMap[r.code]?.v3?.ex_top1_yi != null)) {
    c.stSeg.append(mkBtn('主升黄金区', countFor('golden_zone'), c.mlTableFilter === 'golden_zone', 'on-bull', '0AMV≥75 × 双锚未过热 × 去首位主力净额>0 且广度达标（左/右键均可点亮或熄灭）', 'golden_zone'));
  }
  if (c.mlTableFilter !== 'all' || c.rkQuery || c.drillL1) {
    c.stSeg.append(el('button', {
      type: 'button', class: 'sec-qbtn is-reset', 'data-rk-reset': '1', title: '清空当前快筛、大类与关键词，恢复全榜单',
      onclick: () => {
        c.mlTableFilter = 'all'; c.rkQuery = ''; c.rkPage = 0;
        if (c.rkSearchInput) c.rkSearchInput.value = ''; if (c.rkClearBtn) c.rkClearBtn.hidden = true;
        if (c.drillL1) { c.drillL1 = null; c._renderDir?.(); c._setStatus?.(); }
        c._render();
      },
    }, '× 重置'));
  }

  if (c.l1FoldBtn) {
    const { l1s, isConcept } = l1ListOf(c), showBtn = !isConcept && !!c._hasL1?.() && l1s.length > 0;
    c.l1FoldBtn.hidden = !showBtn;
    if (showBtn) {
      const open = !!c.l1FoldOpen;
      c.l1FoldBtn.className = 'sec-qbtn' + ((open || c.drillL1) ? ' on' : '');
      c.l1FoldBtn.textContent = '';
      c.l1FoldBtn.append(document.createTextNode(c.drillL1 ? `大类: ${c.drillL1} ${open ? '▴' : '▾'}` : `大类目录 ${open ? '▴' : '▾'}`), el('span', { class: 'qn' }, String(l1s.length)));
    }
  }
}

export function syncSliders(c) {
  const rr = c.rankRecent; if (!rr) return;
  const lo = 0, hi = rr.dates.length - 1, pct = (v) => ((v - lo) / (hi - lo)) * 100, l = pct(c.dayA), r = pct(c.dayB);
  c.rangeA.min = c.rangeB.min = String(lo); c.rangeA.max = c.rangeB.max = String(hi);
  c.rangeA.value = String(c.dayA); c.rangeB.value = String(c.dayB);
  c.dateAEl.textContent = rr.dates[c.dayA] || '—'; c.dateBEl.textContent = rr.dates[c.dayB] || '—';
  c.dualFill.style.left = l + '%'; c.dualFill.style.width = Math.max(0, r - l) + '%';
  c.dualGrab.style.left = (r - l < 1.2) ? `calc(${l}% - 6px)` : `${l}%`; c.dualGrab.style.width = (r - l < 1.2) ? '12px' : `${r - l}%`;
  c.dualGrab.setAttribute('aria-valuemin', String(lo)); c.dualGrab.setAttribute('aria-valuemax', String(hi)); c.dualGrab.setAttribute('aria-valuenow', String(c.dayA));
  c.btnPrev.disabled = c.dayB <= lo; c.btnNext.disabled = c.dayB >= hi; c.btnFirst.disabled = c.dayB === lo && c.dayA === lo; c.btnLast.disabled = c.dayB === hi;
}

export function openConceptJump(args) {
  if (typeof document === 'undefined' || typeof CustomEvent !== 'function') return false;
  return document.dispatchEvent(new CustomEvent('panel:open-card', { detail: { cardId: 'concept.main', args: args || {} }, bubbles: true, cancelable: true }));
}

function primeConceptLinks(c) {
  if (c?.catalog) syncConceptCatalog(c.catalog);
  if (!c?.ctx?.api || typeof c.ctx.api.get !== 'function' || c._cpPrimed) return;
  c._cpPrimed = true;
  ensureConceptMap(c.ctx.api).then(() => {
    if (c.destroyed) return;
    if (c.catalog) syncConceptCatalog(c.catalog);
    if (c.level === 'CONCEPT') c._renderDir?.();
    c._render?.();
  }).catch(() => {});
}

function decorateConceptJumps(c) {
  const host = c?.body; if (!host?.querySelectorAll) return;
  const makeJumpArgs = (hit, code, name) => ({ slug: hit.slug, name: hit.name, sectorCode: code, sectorName: name, focusChain: true });
  const makeTip = (hit) => `直达题材图谱 · 产业链追踪：${hit.name}${hit.stage ? `（${hit.stage}）` : ''}${hit.chainTip ? ` ｜ ${hit.chainTip}` : ' ｜ 查看上游/中游/下游映射与多股并列看盘'}`;
  for (const rowNode of host.querySelectorAll('li.row[data-code], tr.rk-row[data-code]')) {
    if (rowNode.querySelector('[data-sec-concept]')) continue;
    const code = rowNode.dataset.code || '', name = rowNode.dataset.name || '', hit = conceptMatchesFor(code, name)[0];
    const nm = hit && rowNode.querySelector('.nm'); if (!nm) continue;
    const trigger = (ev) => { ev.preventDefault(); ev.stopPropagation(); c._tipHide?.(); openConceptJump(makeJumpArgs(hit, code, name)); };
    nm.append(el('span', {
      class: 'sec-cp-pill', role: 'button', tabindex: '0', 'data-sec-concept': hit.slug,
      style: 'padding:0 5px;font-size:0.6875rem;line-height:1.4', title: makeTip(hit),
      onclick: trigger, onkeydown: (ev) => { if (ev.key === 'Enter' || ev.key === ' ') trigger(ev); },
    }, '图谱 ›'));
  }
  for (const card of host.querySelectorAll('.ml-item[data-code]')) {
    if (card.querySelector('[data-sec-concept]')) continue;
    const code = card.dataset.code || '', name = card.dataset.name || '', hit = conceptMatchesFor(code, name)[0];
    const hd = hit && card.querySelector('.ml-hd'); if (!hd) continue;
    const btn = el('button', {
      type: 'button', class: 'sec-cp-pill', 'data-sec-concept': hit.slug,
      style: 'padding:0 6px;font-size:0.6875rem;line-height:1.45', title: makeTip(hit),
      onclick: (ev) => { ev.stopPropagation(); c._tipHide?.(); openConceptJump(makeJumpArgs(hit, code, name)); },
    }, '图谱·产业链 ›');
    const scWrap = hd.querySelector('.ml-sc-wrap');
    if (scWrap) hd.insertBefore(btn, scWrap); else hd.append(btn);
  }
}

export function renderDir(c) {
  if (!c._hasL1() || c.view !== 'table') { c.l1Box.hidden = true; return; }
  primeConceptLinks(c);
  const { l1s, counts, isConcept } = l1ListOf(c);
  if (!l1s.length) { c.l1Box.hidden = true; return; }
  c.l1Box.hidden = !isConcept && !c.l1FoldOpen;
  renderDirectory(c.l1Dir, l1s, c.drillL1, (val) => { c.drillL1 = val; c.rkPage = 0; c._renderDir(); c._setStatus(); c._render(); }, isConcept ? null : counts);
  if (isConcept) {
    c.l1Dir.append(
      el('span', { class: 'sec-meta-inline', style: 'margin-left:auto' }, '同花顺概念资金异动榜'),
      el('button', {
        type: 'button', class: 'sec-cp-pill', 'data-sec-concept': '__all__',
        title: '切换到「题材图谱 · 产业链追踪」，查看手工维护的核心题材催化阶段、上游→中游→下游产业链映射与多股并列看盘',
        onclick: (ev) => { ev.stopPropagation(); c._tipHide?.(); openConceptJump({ view: 'active', from: 'sector.concept' }); },
      }, '题材图谱 · 产业链追踪 ›'),
    );
  }
}

export function onSearch(c) {
  const kw = (c.searchInput.value || '').trim();
  if (!kw) { c.searchDrop.hidden = true; c.searchDrop.innerHTML = ''; return; }
  primeConceptLinks(c);
  const cat = c.catalog || {};
  const hit = [].concat(cat.l2 || [], cat.l3 || [], cat.concept || [])
    .filter((m) => m && (String(m.name || '').includes(kw) || String(m.code || '').includes(kw))).slice(0, 12);
  c.searchDrop.innerHTML = hit.length ? hit.map((x) => {
    const cp = conceptMatchesFor(x.code, x.name)[0];
    const cpTag = cp ? `<span class="sec-cp-pill" role="button" tabindex="0" data-sec-concept="${esc(cp.slug)}" style="padding:0 5px;font-size:0.6875rem" title="${esc(`直达题材图谱 · 产业链追踪：${cp.name}${cp.stage ? `（${cp.stage}）` : ''}`)}">图谱 ›</span>` : '';
    return `<button class="sd-item" data-lv="${esc(x.level)}" data-code="${esc(x.code)}" data-name="${esc(x.name)}"><span class="sd-lv lv-${esc(String(x.level).toLowerCase())}">${LV_TAG[x.level] || x.level}</span><span class="sd-nm">${esc(x.name)}</span>${cpTag}<span class="sd-extra">${x.l1 ? esc(x.l1) : ''}${x.n_members != null ? ` · ${x.n_members}只` : ''}</span></button>`;
  }).join('') : '<div class="sd-empty">无匹配板块</div>';
  c.searchDrop.querySelectorAll('.sd-item').forEach((b) => {
    b.addEventListener('mousedown', (ev) => ev.preventDefault());
    b.querySelector('[data-sec-concept]')?.addEventListener('click', (ev) => {
      ev.preventDefault(); ev.stopPropagation(); c.searchDrop.hidden = true;
      openConceptJump({ slug: ev.currentTarget.dataset.secConcept, sectorCode: b.dataset.code, sectorName: b.dataset.name, focusChain: true });
    });
    b.addEventListener('click', () => { c.searchDrop.hidden = true; c.searchInput.value = b.dataset.name; c._openDetail(b.dataset.code, b.dataset.name, b.dataset.lv); });
  });
  c.searchDrop.hidden = false;
}

const panelBase = (c, C, extra) => ({
  C, state: { dayB: c.dayB, winN: c._effectiveWin(), drillL1: c.drillL1, sortKey: c.sortKey, sortDir: c.sortDir },
  flowMap: c.flowMap, flowMeta: c.flowMeta, onSort: (k) => c._onSort(k),
  tipShow: (t, ev, m, h) => c._tipShow(t, ev, m, h), tipHide: () => c._tipHide(), ...extra,
});

export function renderMain(c) {
  if (c.destroyed || !c.rankRecent) return;
  if (c.view === 'quad' || c.view === 'grid') c.view = 'migration';
  primeConceptLinks(c); c.body.textContent = '';

  if (c.view === 'mainline') {
    paintStFilter(c, null); syncTopAux(c);
    if (typeof window !== 'undefined' && window.__v2SimShell?.isReplay?.() && (!c.mainline?.available || !c.mainline.sectors?.length)) {
      const box = el('div', { class: 'rb-empty' }), actRow = el('div', { style: 'display:flex;gap:0.5rem;flex-wrap:wrap;margin-top:0.5rem' });
      actRow.append(
        el('button', { type: 'button', class: 'sec-qbtn on', onclick: () => { c.view = 'table'; c._paintControls(); c._render(); } }, '前往「资金异动」· 全量排行'),
        el('button', { type: 'button', class: 'sec-qbtn', onclick: () => { c.view = 'migration'; c._paintControls(); c._render(); } }, '切「分位迁移」'),
      );
      box.append(el('div', null, '全景模拟回放态下当日主线作战快照暂缺，建议在「全量排行」或「分位迁移」查看当日实时活跃市值分位跃迁与资金流向。'), actRow);
      c.body.append(box); mountValidityDrawerIfOpen(c); return;
    }
    c.body.append(renderMainlineView(c)); mountValidityDrawerIfOpen(c); decorateConceptJumps(c); return;
  }

  if (c.view === 'migration') {
    paintStFilter(c, null); syncTopAux(c);
    c.body.append(renderMigrationView(c)); mountValidityDrawerIfOpen(c); decorateConceptJumps(c); return;
  }

  const C = c._buildCompute(), name = LEVEL_NAME[c.level] || c.level, lists = C.computeBoardLists(c.dayB);
  const isFull = c.tableLayout === 'full', allRes = isFull ? C.computeAllRows(c.dayB) : null;
  renderDir(c); paintStFilter(c, lists, allRes?.rows || null); syncTopAux(c);

  if (isFull) {
    c.body.append(renderRankingWorkbench(c, C, allRes?.rows || []));
  } else {
    const winN = c._effectiveWin(), sortLbl = SORT_TITLE_CN[c.sortKey] || '权重变化';
    const common = panelBase(c, C, {
      idxMode: false, mainlineMap: isMlAligned(c) ? (c.mainline?.by_code || {}) : {},
      onOpen: (code, nm) => c._openDetail(code, nm, c.level), mlTableFilter: c.mlTableFilter, rkQuery: c.rkQuery,
    });
    const wrap = el('div', { class: 'panels' });
    wrap.append(
      buildPanel({ ...common, side: 'in', title: `${name} · ${winN}日${sortLbl} 前10%` }),
      buildPanel({ ...common, side: 'out', title: `${name} · ${winN}日${sortLbl} 后10%` }),
    );
    c.body.append(wrap);
  }
  mountValidityDrawerIfOpen(c); decorateConceptJumps(c);
}

export function tipEnsure(c) {
  if (!c._tipEl) { c._tipEl = el('div', { class: 'sector-card-tip', hidden: '' }); document.body.append(c._tipEl); }
  return c._tipEl;
}

export function tipShow(c, payload, ev, moveOnly, hitTip) {
  const t = c._tip();
  if (!moveOnly && payload) {
    t.classList.toggle('hit-tip', !!hitTip); t.textContent = '';
    if (payload instanceof Node) t.append(payload); else t.innerHTML = String(payload);
    t.hidden = false;
  }
  if (t.hidden) return;
  const pad = 12, r = t.getBoundingClientRect();
  let x = ev.clientX + pad, y = ev.clientY + pad;
  if (x + r.width > window.innerWidth - 8) x = ev.clientX - r.width - pad;
  if (y + r.height > window.innerHeight - 8) y = ev.clientY - r.height - pad;
  t.style.left = x + 'px'; t.style.top = y + 'px';
}

export const tipHide = (c) => { if (c._tipEl) c._tipEl.hidden = true; };
