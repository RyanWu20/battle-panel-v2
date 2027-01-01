// sector 工作台 v2.0 · 视角二「分位迁移」全市场轮动扫描仪（状态编排、4×4 迁移矩阵与 25 行分页联动表，<= 480 行）
import { el, esc, seg } from './board.js';
import { ensureSectorV2Css } from './sector_v2_css.js';
import { mlBadgeHtml } from './mainline_view.js';
import { conceptMatchesFor, LV_TAG } from './detail_render.js';
import { openConceptJump } from './board_ui.js';
import { renderMigrationPlot, modeFields, STATE_META } from './migration_plot.js';
import { ensureSectorV3Css, crowdBadgeEl, exTop1BadgesEl } from './sector_v3_cells.js';

export const MIG_LEVELS = ['ALL', 'L2', 'L3', 'CONCEPT'];
const LEVEL_TABS = [{ v: 'ALL', t: '全部层级' }, { v: 'L2', t: '二级行业' }, { v: 'L3', t: '三级行业' }, { v: 'CONCEPT', t: '概念' }];
const ENGINE_TABS = [{ v: 'amv', t: '0AMV 强度' }, { v: 'flow', t: '主力资金' }];
const STATE_FILTERS = [['all', '全部'], ['new_main', '新晋主线'], ['keep_strong', '持续强势'], ['latent', '0AMV潜伏'], ['exit_main', '退出主线']];
const BUCKET_LABELS = ['≤25', '25–50', '50–75', '≥75'];
const PAGE_SIZE = 25;

const fmtNum = (v, d = 1) => (v == null || !isFinite(Number(v)) ? '—' : Number(v).toFixed(d));
const fmtSigned = (v, d = 2, u = '') => (v == null || !isFinite(Number(v)) ? '—' : `${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(d)}${u}`);
const clsNum = (v) => (v == null || !isFinite(Number(v)) ? 'flat' : (Number(v) > 0 ? 'up' : (Number(v) < 0 ? 'dn' : 'flat')));

function ensureMigState(c) {
  if (!MIG_LEVELS.includes(c.migLevel)) c.migLevel = 'ALL';
  if (c.migEngine !== 'amv' && c.migEngine !== 'flow') c.migEngine = 'amv';
  if (!c.migStateFilter) c.migStateFilter = 'all';
  if (!c.migSortKey) { c.migSortKey = 'delta'; c.migSortDir = -1; }
  if (!Number.isInteger(c.migPage) || c.migPage < 0) c.migPage = 0;
}

function summarizeLocal(rows, engine) {
  const counts = { all: rows.length, new_main: 0, keep_strong: 0, latent: 0, exit_main: 0 };
  const mat = [[0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]];
  const newStrong = [], keepStrong = [], turnWeak = [];
  for (const r of rows) {
    const mf = modeFields(r, engine);
    if (mf.tag === 'new_main' || (engine === 'amv' && r.is_new_main)) counts.new_main++;
    if (mf.tag === 'keep_strong' || (engine === 'amv' && r.is_keep_strong)) counts.keep_strong++;
    if (mf.latent) counts.latent++;
    if (mf.tag === 'exit_main') counts.exit_main++;
    if (mf.pb != null && mf.cb != null) mat[mf.pb][mf.cb]++;
    if (mf.prev != null && mf.cur != null) {
      const drv = engine === 'flow' ? r.flow_main : r.amv_pct;
      if (mf.prev < 75 && mf.cur >= 75 && (drv == null || drv > 0)) newStrong.push({ r, mf });
      else if (mf.prev >= 75 && mf.cur >= 75) keepStrong.push({ r, mf });
      else if (mf.prev >= 75 && mf.cur < 50) turnWeak.push({ r, mf });
    }
  }
  newStrong.sort((a, b) => (b.mf.delta || 0) - (a.mf.delta || 0));
  keepStrong.sort((a, b) => (b.mf.cur || 0) - (a.mf.cur || 0));
  turnWeak.sort((a, b) => (a.mf.delta || 0) - (b.mf.delta || 0));
  return { counts, mat, newStrong, keepStrong, turnWeak };
}

function matchStateFilter(r, mf, filterKey, engine) {
  if (!filterKey || filterKey === 'all') return true;
  if (filterKey === 'latent') return !!mf.latent;
  if (filterKey === 'new_main') return mf.tag === 'new_main' || (engine === 'amv' && !!r.is_new_main);
  if (filterKey === 'keep_strong') return mf.tag === 'keep_strong' || (engine === 'amv' && !!r.is_keep_strong);
  return mf.tag === filterKey;
}

function sortMigrationRows(list, engine, sortKey, sortDir) {
  const valOf = (r) => {
    const mf = modeFields(r, engine);
    if (sortKey === 'cur') return mf.cur;
    if (sortKey === 'prev') return mf.prev;
    if (sortKey === 'amv_pct') return r.amv_pct;
    if (sortKey === 'real_pct') return r.real_pct;
    if (sortKey === 'flow_main') return r.flow_main_yi;
    return mf.delta;
  };
  return list.slice().sort((a, b) => {
    const va = valOf(a), vb = valOf(b);
    if (va == null && vb == null) return 0;
    if (va == null) return 1;
    if (vb == null) return -1;
    return sortDir < 0 ? (vb - va) : (va - vb);
  });
}

function renderMiniCard(c, selRow, trailDates) {
  const card = el('div', { class: 'mig-mini-card', 'data-mig-mini': '1' });
  if (!selRow) {
    card.append(el('div', { class: 'rb-empty' }, '点击左侧散点气泡或下方列表行，查看板块近 5 日分位阶梯跃迁'));
    return card;
  }
  const mf = modeFields(selRow, c.migEngine);
  const st = STATE_META[mf.tag] || STATE_META.normal;
  const hd = el('div', { class: 'mig-mini-hd' });
  hd.append(
    el('span', { class: 'mig-mini-nm' }, selRow.name || selRow.code),
    el('span', { class: `sd-lv lv-${String(selRow.level || '').toLowerCase()}` }, LV_TAG[selRow.level] || selRow.level),
    el('span', { class: `mig-st-pill st-${mf.tag}` }, st.cn),
  );
  if (mf.latent && mf.tag !== 'latent') hd.append(el('span', { class: 'mig-st-pill st-latent' }, '0AMV潜伏'));
  const cwMini = crowdBadgeEl(selRow, false);
  if (cwMini) hd.append(cwMini);
  const exMini = exTop1BadgesEl(selRow);
  if (exMini) hd.append(exMini);
  const cpHit = conceptMatchesFor(selRow.code, selRow.name)[0];
  if (cpHit) {
    hd.append(el('button', { type: 'button', class: 'sec-cp-pill', 'data-sec-concept': cpHit.slug, title: `直达题材图谱 · 产业链追踪：${cpHit.name}`, onclick: (ev) => { ev.stopPropagation(); openConceptJump({ slug: cpHit.slug, name: cpHit.name, sectorCode: selRow.code, sectorName: selRow.name, focusChain: true }); } }, '图谱 ›'));
  }
  hd.append(el('button', { type: 'button', class: 'ml-dive-btn', style: 'margin-left:auto', 'data-mig-open-detail': selRow.code, onclick: () => c._openDetail(selRow.code, selRow.name, selRow.level) }, '打开详情深潜 ›'));

  const jump = el('div', { class: 'mig-hero-jump' });
  jump.append(
    el('span', { class: 'mig-hj-main' }, `${fmtNum(mf.prev, 1)} → ${fmtNum(mf.cur, 1)}`),
    el('span', { class: `mig-hj-delta ${clsNum(mf.delta)}` }, `(${fmtSigned(mf.delta, 1)})`),
    el('span', { class: 'svd-meta', style: 'margin-left:auto' }, c.migEngine === 'flow' ? '主力资金同层分位' : '0AMV 强度同层分位'),
  );

  const kpis = el('div', { class: 'mig-mini-kpis' });
  const addKpi = (k, v, cls) => kpis.append(el('div', { class: 'isp-kv', html: `<span class="isp-k">${esc(k)}</span><span class="isp-v ${cls || ''}">${esc(v)}</span>` }));
  addKpi('活跃涨跌', fmtSigned(selRow.amv_pct, 2, '%'), clsNum(selRow.amv_pct));
  addKpi('真实涨跌', fmtSigned(selRow.real_pct, 2, '%'), clsNum(selRow.real_pct));
  addKpi('主力净额', fmtSigned(selRow.flow_main_yi, 2, '亿'), clsNum(selRow.flow_main_yi));

  const stairWrap = el('div', { class: 'mig-stair-wrap' });
  stairWrap.append(el('div', { class: 'isp-sec-hd', html: '<span>近 5 日同层分位高度阶梯</span><span class="isp-sec-sub">0 → 100</span>' }));
  const stair = el('div', { class: 'mig-stair-5d' });
  const trail = Array.isArray(mf.trail) && mf.trail.length === 5 ? mf.trail : [null, null, null, mf.prev, mf.cur];
  trail.forEach((pv, idx) => {
    const hPct = pv == null ? 8 : Math.max(12, Math.round(Number(pv)));
    const barCls = pv == null ? '' : (pv >= 75 ? ' hi' : (pv < 30 ? ' lo' : ''));
    const dLbl = trailDates?.[idx] ? String(trailDates[idx]).slice(5) : (idx === 4 ? '当日' : `T-${4 - idx}`);
    stair.append(el('div', {
      class: 'mig-scol',
      html: `<span class="isp-pval">${pv == null ? '—' : Number(pv).toFixed(0)}</span>`
        + `<div class="mig-strack"><i class="mig-sbar${barCls}" style="height:${hPct}%"></i></div>`
        + `<span class="isp-pdt">${esc(dLbl)}</span>`,
    }));
  });
  stairWrap.append(stair);
  card.append(hd, jump, kpis, stairWrap);
  return card;
}

function renderMatrix4x4(c, mat, repaint) {
  const card = el('div', { class: 'mig-mat-card', 'data-mig-matrix': '1' });
  const hd = el('div', { class: 'mig-mat-hd' });
  hd.append(el('span', null, '4×4 档位迁移矩阵（前档 × 今档）'));
  if (c.migBucket) {
    const [rb, cb] = c.migBucket;
    hd.append(el('button', {
      type: 'button',
      class: 'sec-qbtn is-reset',
      onclick: () => { c.migBucket = null; c.migPage = 0; repaint(); },
    }, `已筛 ${BUCKET_LABELS[rb]}→${BUCKET_LABELS[cb]} ×`));
  } else {
    hd.append(el('span', { class: 'svd-meta' }, '点格子联动筛选'));
  }
  const grid = el('div', { class: 'mig-mat-grid', role: 'grid', 'aria-label': '4乘4档位迁移矩阵' });
  grid.append(el('div', { class: 'mig-mat-lbl' }, '前 \\ 今'));
  for (const lb of BUCKET_LABELS) grid.append(el('div', { class: 'mig-mat-lbl' }, lb));

  for (let r = 0; r < 4; r++) {
    grid.append(el('div', { class: 'mig-mat-lbl' }, `前 ${BUCKET_LABELS[r]}`));
    for (let col = 0; col < 4; col++) {
      const cnt = mat[r]?.[col] ?? 0;
      const diff = col - r;
      const tone = diff > 0 ? `up-${diff}` : (diff < 0 ? `dn-${-diff}` : 'diag');
      const isOn = !!(c.migBucket && c.migBucket[0] === r && c.migBucket[1] === col);
      const tagTxt = diff > 0 ? `升${diff}档` : (diff < 0 ? `降${-diff}档` : '维持');
      const cell = el('button', {
        type: 'button',
        class: `mig-mat-cell ${tone}${isOn ? ' is-on' : ''}`,
        'data-mat-r': String(r),
        'data-mat-c': String(col),
        'aria-pressed': String(isOn),
        title: `前两日分位 ${BUCKET_LABELS[r]} → 所选日分位 ${BUCKET_LABELS[col]}（${tagTxt}：${cnt} 个板块），点击筛选/取消`,
        onclick: () => {
          c.migBucket = isOn ? null : [r, col];
          c.migPage = 0;
          repaint();
        },
        html: `<b>${cnt}</b><small>${tagTxt}</small>`,
      });
      grid.append(cell);
    }
  }
  card.append(hd, grid);
  return card;
}

function renderDetailTable(c, filteredRows, repaint) {
  const card = el('div', { class: 'mig-tbl-card', 'data-mig-table': '1' });
  const total = filteredRows.length;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (c.migPage >= totalPages) c.migPage = totalPages - 1;
  const start = c.migPage * PAGE_SIZE;
  const pageRows = filteredRows.slice(start, start + PAGE_SIZE);
  const mlMap = c.mainline?.by_code || {};

  const hd = el('div', { class: 'mig-tbl-hd' });
  hd.append(
    el('span', { class: 'mig-plot-title' }, `联动板块明细（匹配 ${total} 个 · 每页 ${PAGE_SIZE} 行瞬切）`),
    el('span', { class: 'svd-meta' }, '单击行高亮散点与迷你跃迁卡 · 点右侧详情深潜成分股'),
  );
  card.append(hd);

  const winCur = Math.max(2, Math.min(20, Number(c._effectiveWin?.() || c.winN || 3)));
  const prevColLbl = winCur <= 2 ? '前日分位' : (winCur === 3 ? '前两日分位' : `前${winCur - 1}日均分`);
  const cols = [
    ['name', '板块', false], ['level', '层级', false], ['tag', '迁移信号', false],
    ['prev', prevColLbl, true], ['cur', '当日分位', true], ['delta', '分位差', true],
    ['amv_pct', '活跃涨跌', true], ['real_pct', '指数涨跌', true], ['flow_main', '主力净额', true], ['act', '详情', false],
  ];
  const wrap = el('div', { class: 'mig-tbl-wrap' });
  const tbl = el('table', { class: 'mig-tbl' });
  const theadTr = el('tr');
  for (const [k, label, sortable] of cols) {
    const isOn = sortable && c.migSortKey === k;
    const th = el('th', {
      class: (sortable ? 'is-sort' : '') + (isOn ? ' is-on' : ''),
      'data-sort-k': sortable ? k : null,
      onclick: sortable ? () => {
        if (c.migSortKey === k) c.migSortDir = -c.migSortDir;
        else { c.migSortKey = k; c.migSortDir = -1; }
        c.migPage = 0;
        repaint();
      } : null,
    }, label + (isOn ? (c.migSortDir < 0 ? ' ▾' : ' ▴') : ''));
    theadTr.append(th);
  }
  const thead = el('thead'); thead.append(theadTr);
  const tbody = el('tbody');

  if (!pageRows.length) {
    tbody.innerHTML = `<tr><td colspan="10" class="rb-empty" style="text-align:center">当前筛选组合下暂无匹配板块</td></tr>`;
  } else {
    for (const r of pageRows) {
      const mf = modeFields(r, c.migEngine);
      const st = STATE_META[mf.tag] || STATE_META.normal;
      const isSel = r.code === c.migSelCode;
      const cpHit = conceptMatchesFor(r.code, r.name)[0];
      const tr = el('tr', {
        class: 'mig-row' + (isSel ? ' is-sel' : ''),
        tabindex: '0',
        'data-ctx': 'sector',
        'data-code': r.code,
        'data-name': r.name || r.code,
        onclick: (ev) => {
          if (ev.target?.closest?.('[data-sec-concept],[data-mig-detail-btn]')) return;
          c.migSelCode = r.code;
          repaint();
        },
      });
      const nmTd = el('td');
      const nmBox = el('div', { class: 'mig-nm-cell' });
      nmBox.append(el('b', { title: r.code }, r.name || r.code));
      const mlHtml = mlBadgeHtml(mlMap[r.code]);
      if (mlHtml) nmBox.insertAdjacentHTML('beforeend', mlHtml);
      const cwRow = crowdBadgeEl(r, true);
      if (cwRow) nmBox.append(cwRow);
      const exRow = exTop1BadgesEl(r, { showProxy: false });
      if (exRow) nmBox.append(exRow);
      if (cpHit) {
        nmBox.append(el('button', {
          type: 'button',
          class: 'sec-cp-pill',
          'data-sec-concept': cpHit.slug,
          title: `直达题材图谱 · 产业链追踪：${cpHit.name}`,
          onclick: (ev) => { ev.stopPropagation(); openConceptJump({ slug: cpHit.slug, name: cpHit.name, sectorCode: r.code, sectorName: r.name, focusChain: true }); },
        }, '图谱 ›'));
      }
      nmTd.append(nmBox);

      tr.append(
        nmTd,
        el('td', { html: `<span class="sd-lv lv-${esc(String(r.level || '').toLowerCase())}">${esc(LV_TAG[r.level] || r.level)}</span>` }),
        el('td', { html: `<span class="mig-st-pill st-${esc(mf.tag)}">${esc(st.cn)}</span>${mf.latent && mf.tag !== 'latent' ? ' <span class="mig-st-pill st-latent">潜伏</span>' : ''}` }),
        el('td', null, fmtNum(mf.prev, 1)),
        el('td', null, fmtNum(mf.cur, 1)),
        el('td', { class: clsNum(mf.delta) }, fmtSigned(mf.delta, 1)),
        el('td', { class: clsNum(r.amv_pct) }, fmtSigned(r.amv_pct, 2, '%')),
        el('td', { class: clsNum(r.real_pct) }, fmtSigned(r.real_pct, 2, '%')),
        el('td', { class: clsNum(r.flow_main_yi) }, fmtSigned(r.flow_main_yi, 2, '亿')),
        el('td', null),
      );
      tr.lastChild.append(el('button', {
        type: 'button',
        class: 'ml-dive-btn',
        'data-mig-detail-btn': r.code,
        onclick: (ev) => { ev.stopPropagation(); c._openDetail(r.code, r.name, r.level); },
      }, '详情 ›'));
      tbody.append(tr);
    }
  }
  tbl.append(thead, tbody);
  wrap.append(tbl);
  card.append(wrap);

  const pager = el('div', { class: 'mig-pager' });
  pager.append(el('span', null, `显示 ${total ? start + 1 : 0}–${Math.min(total, start + PAGE_SIZE)} / 共 ${total} 个板块（第 ${c.migPage + 1} / ${totalPages} 页）`));
  const btns = el('div', { class: 'mig-pg-btns' });
  btns.append(
    el('button', { type: 'button', class: 'step', disabled: c.migPage <= 0 ? '' : null, onclick: () => { if (c.migPage > 0) { c.migPage--; repaint(); } } }, '◀ 上一页'),
    el('button', { type: 'button', class: 'step', disabled: c.migPage >= totalPages - 1 ? '' : null, onclick: () => { if (c.migPage < totalPages - 1) { c.migPage++; repaint(); } } }, '下一页 ▶'),
  );
  pager.append(btns);
  card.append(pager);
  return card;
}

function paintMigrationDom(c, host, doc) {
  ensureSectorV3Css(typeof document !== 'undefined' ? document : null);
  host.textContent = '';
  if (!doc || doc.ok === false || !Array.isArray(doc.rows)) {
    host.append(el('div', { class: 'rb-empty' }, doc?.error ? `分位迁移加载失败：${doc.error}` : '暂无分位迁移数据'));
    return;
  }
  const levelRows = c.migLevel === 'ALL' ? doc.rows : doc.rows.filter((r) => r.level === c.migLevel);
  const { counts, mat, newStrong, keepStrong, turnWeak } = summarizeLocal(levelRows, c.migEngine);

  const fbar = el('div', { class: 'mig-filter-bar' }), fbL = el('div', { class: 'mig-fb-l' }), fbR = el('div', { class: 'mig-fb-r' });
  fbL.append(seg(LEVEL_TABS, c.migLevel, (lv) => { c.migLevel = lv; c.migPage = 0; paintMigrationDom(c, host, doc); }));
  for (const [k, label] of STATE_FILTERS) {
    const on = c.migStateFilter === k;
    const btn = el('button', {
      type: 'button',
      class: 'sec-qbtn' + (on ? ' on-ml' : ''),
      'data-mig-state': k,
      'aria-pressed': String(on),
      onclick: () => { c.migStateFilter = on && k !== 'all' ? 'all' : k; c.migPage = 0; paintMigrationDom(c, host, doc); },
    });
    btn.append(document.createTextNode(label), el('span', { class: 'qn' }, String(counts[k] ?? 0)));
    fbL.append(btn);
  }
  const searchInp = el('input', {
    type: 'search',
    class: 'ml-search',
    placeholder: '筛选板块名 / 代码…',
    'aria-label': '筛选分位迁移板块',
    value: c.migQuery || '',
  });
  fbR.append(searchInp);
  fbar.append(fbL, fbR);

  const bento = el('div', { class: 'sec-bento-strip', 'data-mig-bento': '1' });
  const bentoDefs = [
    ['new_main', '新强突围', 'tone-up', newStrong],
    ['keep_strong', '持续强势', 'tone-emerge', keepStrong],
    ['exit_main', '转弱退潮', 'tone-down', turnWeak],
  ];
  for (const [fk, title, tone, list] of bentoDefs) {
    const isOn = c.migStateFilter === fk;
    const bCard = el('button', {
      type: 'button',
      class: `sec-bento-card ${tone}${isOn ? ' is-on' : ''}`,
      'data-mig-banner': fk,
      onclick: () => { c.migStateFilter = isOn ? 'all' : fk; c.migPage = 0; paintMigrationDom(c, host, doc); },
    });
    bCard.append(
      el('div', { class: 'sb-hd', html: `<span class="sb-lbl">${esc(title)}</span><span class="sb-cnt">${list.length}</span>` }),
      el('div', { class: 'sb-chips', html: list.length ? list.slice(0, 3).map(({ r, mf }) => `<span class="sb-chip">${esc(r.name)} ${fmtSigned(mf.delta, 1)}</span>`).join('') : '<span class="sb-empty">当前无触发板块</span>' }),
    );
    bento.append(bCard);
  }

  const q = String(c.migQuery || '').trim().toLowerCase();
  const filtered = sortMigrationRows(
    levelRows.filter((r) => {
      const mf = modeFields(r, c.migEngine);
      if (!matchStateFilter(r, mf, c.migStateFilter, c.migEngine)) return false;
      if (c.migBucket && (mf.pb !== c.migBucket[0] || mf.cb !== c.migBucket[1])) return false;
      if (q && !String(r.name || '').toLowerCase().includes(q) && !String(r.code || '').toLowerCase().includes(q)) return false;
      return true;
    }),
    c.migEngine,
    c.migSortKey,
    c.migSortDir,
  );

  if (!c.migSelCode || !filtered.some((r) => r.code === c.migSelCode)) {
    c.migSelCode = filtered[0]?.code || levelRows[0]?.code || '';
  }
  const selRow = levelRows.find((r) => r.code === c.migSelCode) || filtered[0] || null;

  const stageGrid = el('div', { class: 'mig-stage-grid' });
  const plotCard = el('div', { class: 'mig-plot-card' });
  const plotHd = el('div', { class: 'mig-plot-hd' });
  plotHd.append(
    el('div', { class: 'mig-plot-title' }, `0–100 同层${c.migEngine === 'flow' ? '主力资金' : '0AMV强度'}分位 45° 对角跃迁图（${doc.date || '—'}${doc.real_pct_live ? ' · 涨跌实时' : ''}）`),
    seg(ENGINE_TABS, c.migEngine, (eng) => { c.migEngine = eng; c.migPage = 0; paintMigrationDom(c, host, doc); }),
  );
  plotCard.append(plotHd);

  const focusCands = [...newStrong.slice(0, 2), ...turnWeak.slice(0, 1)];
  if (focusCands.length) {
    const fRow = el('div', { class: 'mig-focus-bar' });
    fRow.append(el('span', { class: 'svd-meta' }, '异动焦点跳签：'));
    for (const { r, mf } of focusCands) {
      fRow.append(el('button', {
        type: 'button',
        class: 'sec-qbtn' + (c.migSelCode === r.code ? ' on' : ''),
        'data-mig-focus': r.code,
        onclick: () => { c.migSelCode = r.code; paintMigrationDom(c, host, doc); },
      }, `${r.name} ${fmtSigned(mf.delta, 1)}`));
    }
    plotCard.append(fRow);
  }

  plotCard.append(
    renderMigrationPlot({
      rows: filtered,
      engine: c.migEngine,
      selCode: c.migSelCode,
      bucketFilter: c.migBucket,
      onSelect: (code) => { c.migSelCode = code; paintMigrationDom(c, host, doc); },
      tipShow: (h, ev, m) => c._tipShow?.(h, ev, m),
      tipHide: () => c._tipHide?.(),
    }),
    el('div', {
      class: 'mig-leg-row',
      html: `<span><i class="mig-leg-dot" style="background:var(--up-solid)"></i>新晋主线</span>`
        + `<span><i class="mig-leg-dot" style="background:var(--accent-solid)"></i>持续强势</span>`
        + `<span><i class="mig-leg-ring"></i>0AMV量价潜伏（分位≥75 且涨幅温和）</span>`
        + `<span><i class="mig-leg-dot" style="background:var(--down-solid)"></i>高位退潮</span>`
        + `<span>气泡面积＝${c.migEngine === 'flow' ? '主力净额绝对值' : '板块活跃市值'}</span>`,
    }),
  );

  const sideCol = el('div', { class: 'mig-side-col' });
  const repaint = () => paintMigrationDom(c, host, doc);
  sideCol.append(renderMiniCard(c, selRow, doc.trail_dates), renderMatrix4x4(c, mat, repaint));
  stageGrid.append(plotCard, sideCol);

  const tblCard = renderDetailTable(c, filtered, repaint);
  host.append(fbar, bento, stageGrid, tblCard);

  searchInp.addEventListener('input', () => {
    c.migQuery = searchInp.value;
    c.migPage = 0;
    paintMigrationDom(c, host, doc);
    const nextInp = host.querySelector('.mig-filter-bar .ml-search');
    if (nextInp) { nextInp.focus(); nextInp.setSelectionRange(nextInp.value.length, nextInp.value.length); }
  });
}

export function renderMigrationView(c) {
  ensureSectorV2Css(typeof document !== 'undefined' ? document : null);
  ensureMigState(c);
  const host = el('div', { class: 'mig-wb', 'data-sec-migration-view': '1' });
  const seq = (c._migReqSeq = (c._migReqSeq || 0) + 1);
  const epoch = c._cacheEpoch || 0;
  const date = c.rankRecent?.dates?.[c.dayB] || '';
  const winN = Math.max(2, Math.min(20, Number(c._effectiveWin?.() || c.winN || 3)));
  const ck = `${date || 'latest'}|${winN}`;
  if (!c._migCache) c._migCache = new Map();

  const hit = c._migCache.get(ck);
  if (hit && (Date.now() - hit.ts) < 60000) {
    c._migDoc = hit.doc;
    c._migDocKey = ck;
    paintMigrationDom(c, host, hit.doc);
    return host;
  }
  if (c._migDoc && c._migDocKey === ck) {
    paintMigrationDom(c, host, c._migDoc);
    return host;
  }
  if (!c.ctx?.api || typeof c.ctx.api.get !== 'function') {
    host.append(el('div', { class: 'rb-empty' }, '未连接分位迁移接口'));
    return host;
  }

  host.append(el('div', { class: 'rb-empty' }, '正在加载全市场 700+ 板块同层分位跃迁矩阵…'));
  const q = `/migration_panel?level=ALL&win=${winN}${date ? '&date=' + encodeURIComponent(date) : ''}`;
  c.ctx.api.get(q).then((doc) => {
    if (c.destroyed || (c._cacheEpoch || 0) !== epoch || seq !== c._migReqSeq) return;
    if (doc && doc.ok !== false) c._migCache.set(ck, { doc, ts: Date.now() });
    c._migDoc = doc;
    c._migDocKey = ck;
    if (host.isConnected) paintMigrationDom(c, host, doc);
  }).catch((err) => {
    if (c.destroyed || seq !== c._migReqSeq) return;
    if (host.isConnected) paintMigrationDom(c, host, { ok: false, error: String(err?.message || err) });
  });
  return host;
}
